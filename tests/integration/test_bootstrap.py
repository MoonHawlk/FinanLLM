import datetime
import importlib.util
import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

from finanllm import bootstrap
from finanllm.adapters.llm.fake import FakeLLM
from finanllm.adapters.llm.ollama import OllamaLLM
from finanllm.adapters.sources.csv_source import CsvSource
from finanllm.bootstrap import (
    build_context,
    build_llm,
    build_source,
    cache_path_for,
    load_initial_data,
    start_stream,
)
from finanllm.config import Settings
from finanllm.domain import Category, Transaction
from finanllm.errors import MissingExtraError

SAMPLE_CSV = Path(__file__).resolve().parents[2] / "data/sample/transactions_sample.csv"


def test_env_selects_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_LLM_PROVIDER", "ollama")
    assert isinstance(build_llm(Settings()), OllamaLLM)


def test_default_llm_is_fake_and_source_is_csv() -> None:
    settings = Settings()
    assert isinstance(build_llm(settings), FakeLLM)
    assert isinstance(build_source(settings), CsvSource)


def test_default_context_loads_sample_csv(tmp_path) -> None:
    ctx = build_context(Settings(csv_path=SAMPLE_CSV, cache_path=tmp_path / "cache.json"))
    report = load_initial_data(ctx)
    assert report is not None
    assert report.added == 5000
    assert report.classified == 0  # the sample is fully labeled
    assert len(ctx.repository.all()) == 5000
    assert start_stream(ctx) is None


def test_classify_on_ingest_false_has_no_classifier(tmp_path) -> None:
    ctx = build_context(Settings(cache_path=tmp_path / "c.json", classify_on_ingest=False))
    assert ctx.ingestion._classifier is None  # type: ignore[attr-defined]


def test_simulated_stream_fills_repository(tmp_path) -> None:
    settings = Settings(source="simulated", stream_interval_s=0.01, cache_path=tmp_path / "c.json")
    ctx = build_context(settings)
    assert load_initial_data(ctx) is None
    thread = start_stream(ctx)
    assert thread is not None
    try:
        assert thread.daemon
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not ctx.repository.all():
            time.sleep(0.02)
        assert ctx.repository.all(), "stream did not fill the repository within 2 s"
    finally:
        ctx.stop_event.set()
        thread.join(timeout=5)
    assert not thread.is_alive()
    assert isinstance(ctx.stop_event, threading.Event)


@pytest.mark.parametrize(("flag", "expected"), [(True, "Pix [CPF]"), (False, "Pix 123.456.789-09")])
def test_context_wires_redact_pii_flag(flag: bool, expected: str, tmp_path: Path) -> None:
    class Spy:
        name = "spy"

        def __init__(self) -> None:
            self.seen: list[str] = []
            self.inner = FakeLLM()

        def classify(self, descriptions, categories):
            self.seen.extend(descriptions)
            return self.inner.classify(descriptions, categories)

    spy = Spy()
    ctx = build_context(Settings(redact_pii=flag, cache_path=tmp_path / "c.json"))
    ctx.classification.llm = spy
    ctx.classification.classify_descriptions(["Pix 123.456.789-09"])
    assert spy.seen == [expected]


def _tx(n: int) -> Transaction:
    return Transaction(
        id=f"t{n}",
        date=datetime.date(2024, 1, n),
        amount=Decimal("-10.00"),
        description=f"Mercado {n}",
        category=Category.ALIMENTACAO,
        source="stub",
    )


class _IdleAfterThree:
    """Delivers three transactions, then idles (like a quiet Kafka topic) until stopped."""

    name = "stub"

    def subscribe(self, stop: threading.Event):
        for n in (1, 2, 3):
            yield _tx(n)
        stop.wait()


def test_stream_items_are_stored_while_the_stream_idles(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(bootstrap, "build_source", lambda settings: _IdleAfterThree())
    ctx = build_context(Settings(source="simulated", cache_path=tmp_path / "c.json"))
    thread = start_stream(ctx)
    assert thread is not None
    try:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and len(ctx.repository.all()) < 3:
            time.sleep(0.02)
        assert len(ctx.repository.all()) == 3, "idle stream held back a partial batch"
    finally:
        ctx.stop_event.set()
        thread.join(timeout=5)


class _Exploding:
    name = "boom"

    def subscribe(self, stop: threading.Event):
        raise RuntimeError("broker gone")
        yield  # pragma: no cover


def test_stream_thread_logs_its_failure(monkeypatch, tmp_path, caplog) -> None:
    monkeypatch.setattr(bootstrap, "build_source", lambda settings: _Exploding())
    ctx = build_context(Settings(source="simulated", cache_path=tmp_path / "c.json"))
    with caplog.at_level("ERROR", logger="finanllm.bootstrap"):
        thread = start_stream(ctx)
        assert thread is not None
        thread.join(timeout=5)
    assert "stream boom stopped" in caplog.text
    assert "broker gone" in caplog.text


def test_kafka_without_extra_fails_before_the_thread_starts(monkeypatch, tmp_path) -> None:
    real_find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a: None if name == "confluent_kafka" else real_find_spec(name, *a),
    )
    ctx = build_context(Settings(source="kafka", cache_path=tmp_path / "c.json"))
    with pytest.raises(MissingExtraError, match="kafka"):
        start_stream(ctx)


@pytest.mark.parametrize(
    ("overrides", "name"),
    [
        ({}, "predictions-fake-default.json"),
        ({"llm_provider": "ollama"}, "predictions-ollama-default.json"),
        (
            {"llm_provider": "ollama", "llm_model": "llama3.1:8b"},
            "predictions-ollama-llama3.1_8b.json",
        ),
        ({"llm_provider": "ollama", "llm_model": "../../x/y"}, "predictions-ollama-.._.._x_y.json"),
    ],
)
def test_cache_file_is_per_provider_and_model(overrides, name, tmp_path) -> None:
    base = tmp_path / ".cache" / "predictions.json"
    assert cache_path_for(Settings(cache_path=base, **overrides)) == base.with_name(name)


def test_contexts_with_different_providers_do_not_share_hits(tmp_path) -> None:
    base = tmp_path / "predictions.json"
    fake = build_context(Settings(cache_path=base))
    fake.classification.classify_descriptions(["Uber viagem"])
    ollama = build_context(Settings(cache_path=base, llm_provider="ollama"))
    assert fake.classification.is_cached("Uber viagem")
    assert not ollama.classification.is_cached("Uber viagem")
