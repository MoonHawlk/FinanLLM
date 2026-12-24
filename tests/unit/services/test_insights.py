from datetime import date
from decimal import Decimal

from finanllm.adapters.repository.memory import InMemoryRepository
from finanllm.domain import Category, Transaction, TransactionFilter
from finanllm.services import InsightsService


def _tx(tid: str, month: int, amount: str, category: Category, source: str = "csv") -> Transaction:
    return Transaction(
        id=tid,
        date=date(2024, month, 5),
        amount=Decimal(amount),
        description=tid,
        category=category,
        source=source,
    )


def _repo() -> InMemoryRepository:
    repo = InMemoryRepository()
    repo.add_many(
        [
            _tx("a", 1, "-100", Category.MERCADO),
            _tx("b", 2, "-50", Category.MERCADO, "api"),
            _tx("c", 2, "-30", Category.SAUDE),
            _tx("d", 2, "1000", Category.RECEITAS),
        ]
    )
    return repo


def test_filter_restricts_view_but_not_available_lists() -> None:
    view = InsightsService(_repo()).view(
        TransactionFilter(categories=frozenset({Category.MERCADO}))
    )
    assert {t.category for t in view.transactions} == {Category.MERCADO}
    assert view.summary.count == 2
    assert view.available_categories == [Category.RECEITAS, Category.MERCADO, Category.SAUDE]
    assert view.available_months == ["2024-01", "2024-02"]
    assert view.available_sources == ["api", "csv"]


def test_none_filter_means_everything_and_month_delta_uses_latest_month() -> None:
    view = InsightsService(_repo()).view()
    assert view.filters == TransactionFilter()
    assert len(view.transactions) == 4
    assert view.month_delta is not None
    assert view.month_delta.month == "2024-02"
    assert view.month_delta.previous_month == "2024-01"
    assert [t.id for t in view.top_expenses] == ["a", "b", "c"]
    assert [t.id for t in view.top_income] == ["d"]


def test_month_delta_uses_end_month_when_set() -> None:
    view = InsightsService(_repo()).view(TransactionFilter(end_month="2024-01"))
    assert view.month_delta is not None
    assert view.month_delta.month == "2024-01"


def test_empty_repository_yields_empty_view() -> None:
    view = InsightsService(InMemoryRepository()).view()
    assert view.transactions == []
    assert view.expenses_by_category == []
    assert view.monthly_trend == []
    assert view.top_income == [] and view.top_expenses == []
    assert view.month_delta is None
    assert view.available_months == []
    assert view.available_categories == []
    assert view.available_sources == []
    assert view.summary.count == 0


def test_filter_matching_nothing_is_safe() -> None:
    view = InsightsService(_repo()).view(TransactionFilter(text="zzz"))
    assert view.transactions == []
    assert view.month_delta is None
    assert view.available_months == ["2024-01", "2024-02"]


def test_month_delta_is_clamped_to_the_latest_month_with_data() -> None:
    view = InsightsService(_repo()).view(TransactionFilter(end_month="2024-03"))
    assert view.month_delta is not None
    assert view.month_delta.month == "2024-02"
    assert view.month_delta.previous_month == "2024-01"


def test_filtered_category_without_spend_in_end_month_still_compares_that_month() -> None:
    # MERCADO spends only in January; the data reaches February through SAUDE.
    repo = InMemoryRepository()
    repo.add_many([_tx("a", 1, "-100", Category.MERCADO), _tx("b", 2, "-50", Category.SAUDE)])
    flt = TransactionFilter(end_month="2024-02", categories=frozenset({Category.MERCADO}))
    delta = InsightsService(repo).view(flt).month_delta
    assert delta is not None
    assert delta.month == "2024-02"
    assert delta.previous_month == "2024-01"
    assert delta.expenses_pct == -100.0
