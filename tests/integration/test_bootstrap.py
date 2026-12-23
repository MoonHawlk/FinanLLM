import threading
import time
from pathlib import Path

import pytest

from finanllm.adapters.llm.fake import FakeLLM
from finanllm.adapters.llm.ollama import OllamaLLM
from finanllm.adapters.sources.csv_source import CsvSource
from finanllm.bootstrap import (
    build_context,
    build_llm,
    build_source,
    load_initial_data,
    start_stream,
)
from finanllm.config import Settings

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
