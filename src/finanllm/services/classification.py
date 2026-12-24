"""Classification service: dedupe, cache, batch, bounded retries, safe degradation."""

import contextlib
import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from finanllm.domain import Category, Transaction, classifiable_categories
from finanllm.ports.llm import LLMClient, Prediction
from finanllm.services.redaction import redact

logger = logging.getLogger(__name__)

_DATE = re.compile(r"\d{2}/\d{2}")
_TIME = re.compile(r"\d{2}:\d{2}")
_LONG_DIGITS = re.compile(r"\d{4,}")
_SPACES = re.compile(r"\s+")


def normalize_description(text: str) -> str:
    """Canonical form used for cache keys and dedupe (accents are kept)."""
    text = text.casefold()
    for pattern in (_DATE, _TIME, _LONG_DIGITS):
        text = pattern.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


class PredictionCache:
    """Normalized description -> Prediction, optionally persisted as JSON.

    Thread-safe: the stream thread, API workers, MCP tools and Dash callbacks share it.
    """

    def __init__(self, path: Path | None) -> None:
        self._path = path
        self._items: dict[str, Prediction] = {}
        self._lock = threading.Lock()  # guards _items and _dirty
        self._dirty = False  # True when _items holds entries not yet written to disk
        self._save_lock = threading.Lock()  # serializes snapshot + write + replace
        if path is not None and path.exists():
            self._load(path)

    def _load(self, path: Path) -> None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            self._items = {key: Prediction.model_validate(value) for key, value in raw.items()}
        except (OSError, ValueError, AttributeError, ValidationError) as exc:
            logger.warning("Ignoring unreadable prediction cache %s: %s", path, exc)
            self._items = {}

    def get(self, key: str) -> Prediction | None:
        with self._lock:
            return self._items.get(key)

    def put(self, key: str, prediction: Prediction) -> None:
        with self._lock:
            self._items[key] = prediction
            self._dirty = True

    def save(self) -> None:
        """Write a snapshot atomically (unique temp file, then ``os.replace``).

        A no-op when nothing was ``put`` since the last successful save, so a stream that
        hits the cache item by item does not rewrite the whole file each time.
        """
        if self._path is None:
            return
        # Holding the save lock across snapshot and replace keeps an older snapshot from
        # overwriting a newer one, and avoids concurrent replaces of the same file.
        with self._save_lock:
            with self._lock:
                if not self._dirty:
                    return
                items = dict(self._items)
                self._dirty = False
            payload = {key: p.model_dump(mode="json") for key, p in items.items()}
            tmp = self._path.with_name(f"{self._path.name}.{uuid.uuid4().hex}.tmp")
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(tmp, self._path)
            except OSError as exc:
                logger.warning("Could not save prediction cache %s: %s", self._path, exc)
                with self._lock:
                    self._dirty = True  # retry on the next save
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)


class ClassificationService:
    def __init__(
        self,
        llm: LLMClient,
        cache: PredictionCache | None = None,
        categories: Sequence[Category] | None = None,
        batch_size: int = 20,
        max_retries: int = 1,
        redact_pii: bool = True,
    ) -> None:
        self.llm = llm
        self._cache = cache if cache is not None else PredictionCache(None)
        self._categories = list(categories) if categories is not None else classifiable_categories()
        self._allowed = {*self._categories, Category.UNCATEGORIZED}
        self._batch_size = max(1, batch_size)
        self._max_retries = max(0, max_retries)
        self._redact_pii = redact_pii

    def prepare_for_llm(self, description: str) -> str:
        """Exactly the text that would be sent to the LLM (redacted when `redact_pii`)."""
        return redact(description) if self._redact_pii else description

    def _cache_key(self, prepared: str) -> str:
        """Key on the text the model would see, so the disk cache holds no raw PII."""
        return normalize_description(prepared)

    def is_cached(self, description: str) -> bool:
        """True when a valid cached prediction exists, i.e. classifying sends nothing."""
        cached = self._cache.get(self._cache_key(self.prepare_for_llm(description)))
        return cached is not None and cached.category in self._allowed

    def classify_descriptions(self, descriptions: Sequence[str]) -> list[Prediction]:
        prepared = [self.prepare_for_llm(d) for d in descriptions]
        keys = [self._cache_key(text) for text in prepared]
        representative: dict[str, str] = {}
        for key, text in zip(keys, prepared, strict=True):
            representative.setdefault(key, text)

        results: dict[str, Prediction] = {}
        missing: list[str] = []
        for key in representative:
            cached = self._cache.get(key)
            if cached is not None and cached.category in self._allowed:
                results[key] = cached
            else:
                missing.append(key)

        for start in range(0, len(missing), self._batch_size):
            batch_keys = missing[start : start + self._batch_size]
            texts = [representative[k] for k in batch_keys]
            predictions, reason = self._call_with_retries(texts)
            for i, key in enumerate(batch_keys):
                if predictions is None:
                    results[key] = Prediction(
                        category=Category.UNCATEGORIZED, confidence=0.0, rationale=reason
                    )
                else:
                    results[key] = predictions[i]
                    self._cache.put(key, predictions[i])

        self._cache.save()
        return [results[key] for key in keys]

    def _call_with_retries(self, texts: list[str]) -> tuple[list[Prediction] | None, str]:
        reason = ""
        for attempt in range(self._max_retries + 1):
            try:
                predictions = self.llm.classify(texts, self._categories)
                reason = self._validate(predictions, len(texts))
                if not reason:
                    return list(predictions), ""
            except Exception as exc:  # any provider failure must degrade safely
                # The exception text can hold internal URLs or request ids: log it for the
                # operator, but return only a generic rationale to API and MCP callers.
                logger.warning("Classification attempt %d failed: %r", attempt + 1, exc)
                reason = f"LLM call failed ({type(exc).__name__})"
                continue
            logger.warning("Classification attempt %d failed: %s", attempt + 1, reason)
        return None, reason

    def _validate(self, predictions: object, expected: int) -> str:
        if not isinstance(predictions, list | tuple):
            return f"LLM returned {type(predictions).__name__}, expected a list"
        if not all(isinstance(p, Prediction) for p in predictions):
            return "LLM returned non-Prediction elements"
        if len(predictions) != expected:
            return f"LLM returned {len(predictions)} predictions for {expected} inputs"
        for p in predictions:
            if p.category not in self._allowed:
                return f"LLM returned category outside the allowed set: {p.category}"
        return ""

    def classify_transactions(self, txs: Sequence[Transaction]) -> list[Transaction]:
        pending = [tx for tx in txs if tx.category is None]
        if not pending:
            return list(txs)
        predictions = self.classify_descriptions([tx.description for tx in pending])
        by_id = {tx.id: p for tx, p in zip(pending, predictions, strict=True)}
        return [
            tx
            if tx.category is not None
            else tx.with_category(by_id[tx.id].category, by_id[tx.id].confidence)
            for tx in txs
        ]
