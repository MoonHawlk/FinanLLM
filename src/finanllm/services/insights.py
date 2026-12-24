"""Insights: one call returns everything a dashboard needs."""

from dataclasses import dataclass
from decimal import Decimal

from finanllm.domain import (
    Category,
    MonthDelta,
    MonthPoint,
    Summary,
    Transaction,
    TransactionFilter,
    by_category,
    month_over_month,
    monthly_trend,
    summary,
    top_n,
)
from finanllm.ports import TransactionRepository

_TOP = 5


@dataclass(frozen=True)
class InsightsView:
    filters: TransactionFilter
    transactions: list[Transaction]
    summary: Summary
    expenses_by_category: list[tuple[Category, Decimal]]
    monthly_trend: list[MonthPoint]
    top_income: list[Transaction]
    top_expenses: list[Transaction]
    month_delta: MonthDelta | None
    available_months: list[str]
    available_categories: list[Category]
    available_sources: list[str]


class InsightsService:
    def __init__(self, repo: TransactionRepository) -> None:
        self._repo = repo

    def view(self, f: TransactionFilter | None = None) -> InsightsView:
        filters = f or TransactionFilter()
        everything = self._repo.all()
        txs = self._repo.query(filters)
        trend = monthly_trend(txs)
        delta: MonthDelta | None = None
        if txs:
            # Clamp to the latest month of the whole dataset: an end_month past all data
            # would compare two empty months. A filtered view may still compare a month in
            # which the filtered rows are zero.
            latest = max(tx.month for tx in everything)
            month = min(filters.end_month, latest) if filters.end_month else trend[-1].month
            delta = month_over_month(txs, month)
        return InsightsView(
            filters=filters,
            transactions=txs,
            summary=summary(txs),
            expenses_by_category=by_category(txs, "expense"),
            monthly_trend=trend,
            top_income=top_n(txs, _TOP, "income"),
            top_expenses=top_n(txs, _TOP, "expense"),
            month_delta=delta,
            available_months=sorted({tx.month for tx in everything}),
            available_categories=sorted(
                {tx.category or Category.UNCATEGORIZED for tx in everything},
                key=list(Category).index,
            ),
            available_sources=sorted({tx.source for tx in everything}),
        )
