import json
import threading
import time
from typing import Any

import pytest

from finanllm.adapters.sources.kafka_stream import KafkaStream
from finanllm.adapters.sources.simulated_stream import SimulatedStream
from finanllm.errors import MissingExtraError


def test_simulated_is_deterministic_with_unique_ids() -> None:
    first = list(SimulatedStream(seed=1, limit=5).read())
    second = list(SimulatedStream(seed=1, limit=5).read())
    assert [t.description for t in first] == [t.description for t in second]
    assert [t.id for t in first] == [t.id for t in second]
    assert len({t.id for t in SimulatedStream(seed=1, limit=200).read()}) == 200


def test_simulated_signs_and_mixed_labels() -> None:
    txs = list(SimulatedStream(seed=3, limit=200).read())
    assert any(t.category is None for t in txs)
    assert any(t.category is not None for t in txs)
    for t in txs:
        if t.category is not None and t.category.value == "Receitas":
            assert t.amount > 0
        elif t.category is not None:
            assert t.amount < 0


def test_simulated_read_requires_limit() -> None:
    with pytest.raises(ValueError, match="limit"):
        list(SimulatedStream().read())


def test_simulated_subscribe_stops_promptly() -> None:
    stop = threading.Event()
    threading.Timer(0.1, stop.set).start()
    started = time.monotonic()
    emitted = list(SimulatedStream(interval_s=0).subscribe(stop))
    assert time.monotonic() - started < 1.0
    assert emitted


def test_simulated_stop_interrupts_long_interval() -> None:
    stop = threading.Event()
    threading.Timer(0.1, stop.set).start()
    started = time.monotonic()
    list(SimulatedStream(interval_s=30).subscribe(stop))
    assert time.monotonic() - started < 1.0


class _Msg:
    def __init__(self, value: bytes, error: object = None) -> None:
        self._value = value
        self._error = error

    def value(self) -> bytes:
        return self._value

    def error(self) -> object:
        return self._error


class _FakeConsumer:
    def __init__(self, messages: list[_Msg], stop: threading.Event) -> None:
        self.messages = messages
        self.stop = stop
        self.closed = False
        self.topics: list[str] = []

    def subscribe(self, topics: list[str]) -> None:
        self.topics = topics

    def poll(self, timeout: float) -> _Msg | None:
        if self.messages:
            return self.messages.pop(0)
        self.stop.set()
        return None

    def close(self) -> None:
        self.closed = True


def _json(**kw: Any) -> _Msg:
    return _Msg(json.dumps(kw).encode())


def test_kafka_maps_messages_and_skips_malformed() -> None:
    stop = threading.Event()
    messages = [
        _json(
            date="2024-05-01", amount="12.50", description="Café", category="Alimentação", id="a"
        ),
        _Msg(b"not json"),
        _json(date="2024-05-02", amount=-40, description="Uber"),
    ]
    consumer = _FakeConsumer(messages, stop)
    stream = KafkaStream("tx", "localhost:9092", consumer_factory=lambda _cfg: consumer)
    txs = list(stream.subscribe(stop))
    assert [t.description for t in txs] == ["Café", "Uber"]
    assert txs[0].id == "a"
    assert txs[1].id  # generated
    assert txs[0].source == "kafka"
    assert stream.skipped == 1
    assert consumer.closed
    assert consumer.topics == ["tx"]


def test_kafka_closes_consumer_when_stopped_early() -> None:
    stop = threading.Event()
    consumer = _FakeConsumer([_json(date="2024-05-01", amount=1, description="x")], stop)
    stream = KafkaStream("tx", "h", consumer_factory=lambda _cfg: consumer)
    gen = stream.subscribe(stop)
    next(gen)
    gen.close()
    assert consumer.closed


def test_kafka_missing_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "confluent_kafka", None)
    with pytest.raises(MissingExtraError, match=r"finanllm\[kafka\]"):
        list(KafkaStream("tx", "h").subscribe(threading.Event()))


def test_kafka_missing_extra_fails_at_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    # Eager: the install hint must surface on the caller's thread, not inside the
    # stream's daemon thread.
    monkeypatch.setitem(__import__("sys").modules, "confluent_kafka", None)
    with pytest.raises(MissingExtraError, match=r"finanllm\[kafka\]"):
        KafkaStream("tx", "h")


class _ErrorMsg(_Msg):
    def __init__(self) -> None:
        super().__init__(b"", error="broker down")


def test_kafka_errors_are_logged_and_counted(caplog: pytest.LogCaptureFixture) -> None:
    stop = threading.Event()
    consumer = _FakeConsumer([_ErrorMsg()], stop)
    stream = KafkaStream("tx", "h", consumer_factory=lambda _cfg: consumer)
    with caplog.at_level("WARNING"):
        assert list(stream.subscribe(stop)) == []
    assert stream.skipped == 1
    assert "broker down" in caplog.text
