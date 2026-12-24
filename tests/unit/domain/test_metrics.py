from datetime import date
from decimal import Decimal

import pytest

from finanllm.domain import (
    Category,
    Transaction,
    by_category,
    group_small_into_other,
    month_over_month,
    monthly_trend,
    summary,
    top_n,
)


def _tx(
    amount: str, category: Category | None = None, month: int = 1, tid: str | None = None
) -> Transaction:
    return Transaction(
        id=tid or f"{amount}-{category}-{month}",
        date=date(2024, month, 5),
        amount=Decimal(amount),
        description="d",
        category=category,
    )


BASIC = [
    _tx("1000", Category.RECEITAS),
    _tx("-200", Category.MERCADO),
    _tx("-300", Category.MORADIA),
]


def test_summary() -> None:
    s = summary(BASIC)
    assert (s.income, s.expenses, s.balance) == (Decimal(1000), Decimal(500), Decimal(500))
    assert s.savings_rate == 0.5
    assert s.count == 3


def test_summary_empty_has_no_division_by_zero() -> None:
    s = summary([])
    assert (s.income, s.expenses, s.balance, s.count) == (0, 0, 0, 0)
    assert s.savings_rate is None


def test_by_category_expense_sorted_desc_with_uncategorized() -> None:
    txs = [*BASIC, _tx("-50", None, tid="u")]
    assert by_category(txs) == [
        (Category.MORADIA, Decimal(300)),
        (Category.MERCADO, Decimal(200)),
        (Category.UNCATEGORIZED, Decimal(50)),
    ]


def test_by_category_income() -> None:
    assert by_category(BASIC, kind="income") == [(Category.RECEITAS, Decimal(1000))]


def test_by_category_empty() -> None:
    assert by_category([]) == []


def test_group_small_into_other() -> None:
    items = [("A", Decimal(95)), ("B", Decimal(3)), ("C", Decimal(2))]
    assert group_small_into_other(items) == [("A", Decimal(95)), ("Outros", Decimal(5))]


def test_group_small_unchanged_when_nothing_below_threshold() -> None:
    items = [("A", Decimal(60)), ("B", Decimal(40))]
    assert group_small_into_other(items) == items


def test_group_small_empty_and_zero_total() -> None:
    assert group_small_into_other([]) == []
    zero = [("A", Decimal(0))]
    assert group_small_into_other(zero) == zero


def test_top_n_by_magnitude() -> None:
    assert [t.amount for t in top_n(BASIC, n=1)] == [Decimal(-300)]
    assert [t.amount for t in top_n(BASIC, kind="income")] == [Decimal(1000)]
    assert len(top_n(BASIC, n=10)) == 2


JAN_MAR = [
    _tx("100", month=3),
    _tx("1000", month=1),
    _tx("-200", month=1),
    _tx("-100", month=3),
]


def test_monthly_trend_ascending() -> None:
    pts = monthly_trend(JAN_MAR)
    assert [p.month for p in pts] == ["2024-01", "2024-03"]
    assert pts[0].income == 1000 and pts[0].expenses == 200 and pts[0].balance == 800
    assert monthly_trend([]) == []


def test_month_over_month_uses_latest_earlier_month() -> None:
    d = month_over_month(JAN_MAR, "2024-03")
    assert d.previous_month == "2024-01"
    assert d.income_pct == -90.0
    assert d.expenses_pct == -50.0
    assert d.balance_diff == Decimal(-800)


def test_month_over_month_first_month_has_no_previous() -> None:
    d = month_over_month(JAN_MAR, "2024-01")
    assert d.previous_month is None
    assert d.income_pct is None and d.expenses_pct is None and d.balance_diff is None


def test_month_over_month_zero_previous_gives_none_pct() -> None:
    txs = [_tx("-100", month=1), _tx("50", month=2)]
    d = month_over_month(txs, "2024-02")
    assert d.income_pct is None  # previous income is 0
    assert d.expenses_pct == -100.0


def test_month_over_month_absent_month_uses_zero_values() -> None:
    d = month_over_month(JAN_MAR, "2024-05")
    assert d.previous_month == "2024-03"
    assert d.income_pct == -100.0
    assert d.expenses_pct == -100.0
    assert d.balance_diff == Decimal(0)


def test_top_n_negative_raises() -> None:
    with pytest.raises(ValueError, match="n must be"):
        top_n(BASIC, n=-1)


def test_group_small_keeps_a_single_small_slice_named() -> None:
    items = [("A", Decimal(97)), ("B", Decimal(3))]
    assert group_small_into_other(items) == items
