import threading
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal

import pytest

from finanllm.adapters.repository.memory import InMemoryRepository
from finanllm.domain import Category, Transaction
from finanllm.services import IngestionService, IngestReport


def _tx(tid: str, category: Category | None = None) -> Transaction:
    return Transaction(
        id=tid, date=date(2024, 1, 5), amount=Decimal("-10"), description=tid, category=category
    )


class _StubClassifier:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def classify_transactions(self, txs: Sequence[Transaction]) -> list[Transaction]:
        self.seen.extend(t.id for t in txs)
        return [t.with_category(Category.MERCADO, 0.9) for t in txs]


class _ListSource:
    name = "list"

    def __init__(self, txs: list[Transaction]) -> None:
        self._txs = txs

    def read(self) -> Iterator[Transaction]:
        return iter(self._txs)


class _FiniteStream:
    name = "fake"

    def __init__(self, txs: list[Transaction]) -> None:
        self._txs = txs

    def subscribe(self, stop: threading.Event) -> Iterator[Transaction]:
        yield from self._txs


class _EndlessStream:
    name = "endless"

    def subscribe(self, stop: threading.Event) -> Iterator[Transaction]:
        i = 0
        while not stop.is_set():
            i += 1
            yield _tx(f"s{i}")
            if i == 7:
                stop.set()


def test_only_uncategorized_goes_to_classifier() -> None:
    repo = InMemoryRepository()
    classifier = _StubClassifier()
    service = IngestionService(repo, classifier)
    source = _ListSource([_tx("a", Category.SAUDE), _tx("b"), _tx("c", Category.COMPRAS)])
    report = service.ingest(source)
    assert report == IngestReport(read=3, added=3, classified=1)
    assert classifier.seen == ["b"]
    by_id = {t.id: t.category for t in repo.all()}
    assert by_id == {"a": Category.SAUDE, "b": Category.MERCADO, "c": Category.COMPRAS}


def test_without_classifier_items_stay_uncategorized() -> None:
    repo = InMemoryRepository()
    report = IngestionService(repo).ingest_items([_tx("a")])
    assert report == IngestReport(read=1, added=1, classified=0)
    assert repo.all()[0].category is None


def test_ingesting_twice_adds_nothing_new() -> None:
    repo = InMemoryRepository()
    service = IngestionService(repo)
    items = [_tx("a"), _tx("b")]
    service.ingest_items(items)
    assert service.ingest_items(items).added == 0
    assert len(repo.all()) == 2


def test_consume_finite_stream_flushes_everything() -> None:
    repo = InMemoryRepository()
    stream = _FiniteStream([_tx(f"t{i}") for i in range(25)])
    IngestionService(repo).consume_stream(stream, threading.Event(), batch_size=10)
    assert len(repo.all()) == 25


def test_consume_stops_on_event_and_flushes_remainder() -> None:
    repo = InMemoryRepository()
    IngestionService(repo).consume_stream(_EndlessStream(), threading.Event(), batch_size=3)
    assert len(repo.all()) == 7


class _CountingClassifier(_StubClassifier):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def classify_transactions(self, txs: Sequence[Transaction]) -> list[Transaction]:
        self.calls += 1
        return super().classify_transactions(txs)


class _FailingClassifier:
    def __init__(self) -> None:
        self.calls = 0

    def classify_transactions(self, txs: Sequence[Transaction]) -> list[Transaction]:
        self.calls += 1
        raise RuntimeError("boom")


class _IgnoresStopStream:
    name = "ignores-stop"

    def subscribe(self, stop: threading.Event) -> Iterator[Transaction]:
        for i in range(100):
            if i == 4:
                stop.set()
            yield _tx(f"i{i}")


def test_reingest_does_not_reclassify_duplicates() -> None:
    repo = InMemoryRepository()
    classifier = _CountingClassifier()
    service = IngestionService(repo, classifier)
    items = [_tx("a"), _tx("b"), _tx("a")]
    first = service.ingest_items(items)
    assert first == IngestReport(read=3, added=2, classified=2)
    second = service.ingest_items(items)
    assert second == IngestReport(read=3, added=0, classified=0)
    assert classifier.seen == ["a", "b"]
    assert classifier.calls == 1


def test_stream_error_propagates_once_without_retry() -> None:
    repo = InMemoryRepository()
    classifier = _FailingClassifier()
    stream = _FiniteStream([_tx(f"t{i}") for i in range(5)])
    service = IngestionService(repo, classifier)
    with pytest.raises(RuntimeError, match="boom"):
        service.consume_stream(stream, threading.Event(), batch_size=2)
    assert classifier.calls == 1


def test_consume_breaks_when_stream_ignores_stop() -> None:
    repo = InMemoryRepository()
    IngestionService(repo).consume_stream(_IgnoresStopStream(), threading.Event(), batch_size=3)
    assert len(repo.all()) == 5


class _SkippingSource:
    name = "skipping"

    def __init__(self, txs: list[Transaction], skipped: int) -> None:
        self._txs = txs
        self._skipped = skipped
        self.skipped = 0

    def read(self) -> Iterator[Transaction]:
        self.skipped = 0
        yield from self._txs
        self.skipped = self._skipped  # known only once the iterator is exhausted


def test_ingest_reports_and_logs_rows_the_source_skipped(caplog: pytest.LogCaptureFixture) -> None:
    service = IngestionService(InMemoryRepository())
    with caplog.at_level("WARNING"):
        report = service.ingest(_SkippingSource([_tx("a")], skipped=2))
    assert report == IngestReport(read=1, added=1, classified=0, skipped=2)
    assert "skipped 2" in caplog.text


def test_source_without_skipped_counter_reports_zero() -> None:
    report = IngestionService(InMemoryRepository()).ingest(_ListSource([_tx("a")]))
    assert report.skipped == 0
