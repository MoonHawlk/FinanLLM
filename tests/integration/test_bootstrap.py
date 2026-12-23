import threading
import time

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


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch):
    import os

    for key in list(os.environ):
        if key.startswith("FINANLLM_"):
            monkeypatch.delenv(key)


def test_env_selects_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_LLM_PROVIDER", "ollama")
    assert isinstance(build_llm(Settings()), OllamaLLM)


def test_default_llm_is_fake_and_source_is_csv() -> None:
    settings = Settings()
    assert isinstance(build_llm(settings), FakeLLM)
    assert isinstance(build_source(settings), CsvSource)


def test_default_context_loads_sample_csv(tmp_path) -> None:
    ctx = build_context(Settings(cache_path=tmp_path / "cache.json"))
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
        # Batches of 10 are flushed on stop at the latest.
    finally:
        ctx.stop_event.set()
        thread.join(timeout=5)
    assert not thread.is_alive()
    assert len(ctx.repository.all()) > 0
    assert isinstance(ctx.stop_event, threading.Event)
