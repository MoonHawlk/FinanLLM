"""Ingestion: read from a source or stream, classify what is missing, store."""

import logging
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from finanllm.domain import Transaction
from finanllm.ports import TransactionRepository, TransactionSource, TransactionStream

logger = logging.getLogger(__name__)


class TransactionClassifier(Protocol):
    def classify_transactions(self, txs: Sequence[Transaction]) -> list[Transaction]: ...


@dataclass(frozen=True)
class IngestReport:
    read: int
    added: int
    classified: int
    skipped: int = 0


class IngestionService:
    def __init__(
        self, repo: TransactionRepository, classifier: TransactionClassifier | None = None
    ) -> None:
        self._repo = repo
        self._classifier = classifier

    def ingest(self, source: TransactionSource) -> IngestReport:
        report = self.ingest_items(source.read())
        # Read the counter only now: sources fill it while their iterator is consumed.
        skipped = int(getattr(source, "skipped", 0) or 0)
        if skipped:
            logger.warning("%s: skipped %d malformed rows", source.name, skipped)
            report = replace(report, skipped=skipped)
        return report

    def ingest_items(self, txs: Iterable[Transaction]) -> IngestReport:
        items = list(txs)
        seen: set[str] = set()
        fresh: list[Transaction] = []
        for tx in items:
            if tx.id in seen or self._repo.contains(tx.id):
                continue
            seen.add(tx.id)
            fresh.append(tx)
        pending = [tx for tx in fresh if tx.category is None]
        classified: dict[str, Transaction] = {}
        if self._classifier is not None and pending:
            for original, result in zip(
                pending, self._classifier.classify_transactions(pending), strict=True
            ):
                classified[original.id] = result
            sent = len(pending)
        else:
            sent = 0
        added = self._repo.add_many(classified.get(tx.id, tx) for tx in fresh)
        return IngestReport(read=len(items), added=added, classified=sent)

    def consume_stream(
        self, stream: TransactionStream, stop: threading.Event, batch_size: int = 10
    ) -> None:
        batch: list[Transaction] = []
        for tx in stream.subscribe(stop):
            batch.append(tx)
            if len(batch) >= batch_size:
                self.ingest_items(batch)
                batch = []
            if stop.is_set():
                break
        if batch:
            self.ingest_items(batch)
