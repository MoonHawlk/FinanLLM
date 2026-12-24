"""Pure aggregate metrics over transactions. Empty inputs never divide by zero."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from finanllm.domain.categories import Category
from finanllm.domain.transaction import Transaction

Kind = Literal["expense", "income"]
_ZERO = Decimal(0)


@dataclass(frozen=True)
class Summary:
    income: Decimal
    expenses: Decimal
    balance: Decimal
    savings_rate: float | None
    count: int


@dataclass(frozen=True)
class MonthPoint:
    month: str
    income: Decimal
    expenses: Decimal
    balance: Decimal


@dataclass(frozen=True)
class MonthDelta:
    month: str
    previous_month: str | None
    income_pct: float | None
    expenses_pct: float | None
    balance_diff: Decimal | None


def _of_kind(txs: Sequence[Transaction], kind: Kind) -> list[Transaction]:
    return [t for t in txs if (t.is_expense if kind == "expense" else t.is_income)]


def summary(txs: Sequence[Transaction]) -> Summary:
    income = sum((t.amount for t in txs if t.is_income), _ZERO)
    expenses = -sum((t.amount for t in txs if t.is_expense), _ZERO)
    balance = income - expenses
    rate = float(balance / income) if income else None
    return Summary(income, expenses, balance, rate, len(txs))


def by_category(
    txs: Sequence[Transaction], kind: Kind = "expense"
) -> list[tuple[Category, Decimal]]:
    totals: dict[Category, Decimal] = defaultdict(lambda: _ZERO)
    for t in _of_kind(txs, kind):
        totals[t.category or Category.UNCATEGORIZED] += abs(t.amount)
    return sorted(totals.items(), key=lambda item: item[1], reverse=True)


def group_small_into_other(
    items: Sequence[tuple[str, Decimal]],
    threshold: float = 0.05,
    other_label: str = "Outros",
) -> list[tuple[str, Decimal]]:
    total = sum((v for _, v in items), _ZERO)
    if not total:
        return list(items)
    cutoff = total * Decimal(str(threshold))
    kept = [(k, v) for k, v in items if v >= cutoff]
    small = [v for _, v in items if v < cutoff]
    if len(small) < 2:  # renaming one small slice "Outros" would only hide its name
        return list(items)
    return [*kept, (other_label, sum(small, _ZERO))]


def top_n(txs: Sequence[Transaction], n: int = 5, kind: Kind = "expense") -> list[Transaction]:
    if n < 0:
        raise ValueError("n must be >= 0")
    return sorted(_of_kind(txs, kind), key=lambda t: abs(t.amount), reverse=True)[:n]


def _month_totals(txs: Sequence[Transaction]) -> dict[str, tuple[Decimal, Decimal]]:
    totals: dict[str, tuple[Decimal, Decimal]] = {}
    for month in {t.month for t in txs}:
        s = summary([t for t in txs if t.month == month])
        totals[month] = (s.income, s.expenses)
    return totals


def monthly_trend(txs: Sequence[Transaction]) -> list[MonthPoint]:
    return [
        MonthPoint(month, inc, exp, inc - exp)
        for month, (inc, exp) in sorted(_month_totals(txs).items())
    ]


def _pct(current: Decimal, previous: Decimal) -> float | None:
    if not previous:
        return None
    return float((current - previous) / previous * 100)


def month_over_month(txs: Sequence[Transaction], month: str) -> MonthDelta:
    totals = _month_totals(txs)
    earlier = [m for m in totals if m < month]
    if not earlier:
        return MonthDelta(month, None, None, None, None)
    previous = max(earlier)
    cur_inc, cur_exp = totals.get(month, (_ZERO, _ZERO))
    prev_inc, prev_exp = totals[previous]
    return MonthDelta(
        month=month,
        previous_month=previous,
        income_pct=_pct(cur_inc, prev_inc),
        expenses_pct=_pct(cur_exp, prev_exp),
        balance_diff=(cur_inc - cur_exp) - (prev_inc - prev_exp),
    )
