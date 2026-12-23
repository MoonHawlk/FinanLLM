from datetime import date
from decimal import Decimal

from finanllm.adapters.repository.memory import InMemoryRepository
from finanllm.domain import Category, Transaction, TransactionFilter


def _tx(tid: str, day: int, category: Category | None = None) -> Transaction:
    return Transaction(
        id=tid, date=date(2024, 1, day), amount=Decimal("-10"), description=tid, category=category
    )


def test_adding_same_transactions_twice_does_not_duplicate() -> None:
    repo = InMemoryRepository()
    txs = [_tx("a", 1), _tx("b", 2), _tx("c", 3)]
    assert repo.add_many(txs) == 3
    assert repo.add_many(txs) == 0
    assert len(repo.all()) == 3


def test_later_add_with_same_id_does_not_overwrite() -> None:
    repo = InMemoryRepository()
    repo.add_many([_tx("a", 1, Category.MERCADO)])
    repo.add_many([_tx("a", 1, Category.SAUDE)])
    assert repo.all()[0].category is Category.MERCADO


def test_query_filters_and_sorts_by_date_desc() -> None:
    repo = InMemoryRepository()
    repo.add_many([_tx("a", 1, Category.MERCADO), _tx("b", 9, Category.MERCADO), _tx("c", 5)])
    result = repo.query(TransactionFilter(categories=frozenset({Category.MERCADO})))
    assert [t.id for t in result] == ["b", "a"]


def test_clear_empties_repository() -> None:
    repo = InMemoryRepository()
    repo.add_many([_tx("a", 1)])
    repo.clear()
    assert repo.all() == []


def test_contains_reports_known_ids() -> None:
    repo = InMemoryRepository()
    repo.add_many([_tx("a", 1)])
    assert repo.contains("a")
    assert not repo.contains("z")
