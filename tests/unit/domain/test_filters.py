from datetime import date
from decimal import Decimal

from finanllm.domain import Category, Transaction, TransactionFilter


def _tx(
    month: int = 1,
    category: Category | None = None,
    source: str = "csv",
    description: str = "Mercado Extra",
) -> Transaction:
    return Transaction(
        id=f"{month}{category}{source}{description}",
        date=date(2024, month, 10),
        amount=Decimal("-5"),
        description=description,
        category=category,
        source=source,
    )


def test_empty_filter_matches_everything() -> None:
    assert TransactionFilter().matches(_tx())


def test_month_bounds_are_inclusive() -> None:
    flt = TransactionFilter(start_month="2024-02", end_month="2024-03")
    assert flt.matches(_tx(month=2))
    assert flt.matches(_tx(month=3))
    assert not flt.matches(_tx(month=1))
    assert not flt.matches(_tx(month=4))


def test_category_filter_and_uncategorized() -> None:
    flt = TransactionFilter(categories=frozenset({Category.MERCADO}))
    assert flt.matches(_tx(category=Category.MERCADO))
    assert not flt.matches(_tx(category=Category.SAUDE))
    assert not flt.matches(_tx(category=None))
    unc = TransactionFilter(categories=frozenset({Category.UNCATEGORIZED}))
    assert unc.matches(_tx(category=None))
    assert unc.matches(_tx(category=Category.UNCATEGORIZED))


def test_source_filter() -> None:
    flt = TransactionFilter(sources=frozenset({"ofx"}))
    assert flt.matches(_tx(source="ofx"))
    assert not flt.matches(_tx(source="csv"))


def test_text_is_casefold_substring() -> None:
    flt = TransactionFilter(text="MERCADO")
    assert flt.matches(_tx(description="Supermercado Extra"))
    assert not flt.matches(_tx(description="Farmácia"))
