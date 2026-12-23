import threading
from collections.abc import Iterator, Sequence
from datetime import date
from decimal import Decimal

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
