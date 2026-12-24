"""Presenters: pure functions from an `InsightsView` to renderer-neutral view models."""

from collections import defaultdict
from decimal import Decimal
from typing import Literal

from finanllm.domain import Category, Transaction, TransactionFilter
from finanllm.presentation.policies import (
    CATEGORY_SLOTS,
    EXPENSE_ROLE,
    INCOME_ROLE,
    MISSING,
    OTHER_LABEL,
    SINGLE_SERIES_ROLE,
    amount_role,
    brl,
    fmt_count,
    fmt_date,
    fmt_month,
    fmt_month_long,
    pct,
    pct_plain,
    series_role_for,
)
from finanllm.presentation.viewmodels import (
    Bar,
    BarList,
    Cell,
    Column,
    Delta,
    KpiTile,
    ReportModel,
    Series,
    SeriesChart,
    TableModel,
)
from finanllm.services import InsightsView

_ZERO = Decimal(0)
_CENT = Decimal("0.01")
# The report (preview and PDF alike) lists at most this many expense categories.
REPORT_TOP_CATEGORIES = 8
REPORT_TITLE = "Relatório financeiro"
REPORT_NOTE = (
    "Valores em reais (R$). As variações comparam o último mês do período com o mês anterior. "
    "Categorias atribuídas pelo classificador; itens sem categoria aparecem como "
    "'Não categorizado'."
)


def _delta(text: str, up: bool, good_when_up: bool) -> Delta:
    role = "good" if up == good_when_up else "critical"
    return Delta(f"{text} vs. mês anterior", up, role)


def _series(name: str, role: str, values: tuple[Decimal, ...]) -> Series:
    return Series(name, role, values, tuple(brl(v) for v in values))


def _money_cell(amount: Decimal) -> Cell:
    return Cell(amount, brl(amount), amount_role(amount))


def kpi_tiles(view: InsightsView) -> list[KpiTile]:
    """Balance (hero), income, expenses, savings rate, count; empty view -> no tiles."""
    s = view.summary
    if s.count == 0:
        return []
    d = view.month_delta
    balance_delta = income_delta = expenses_delta = None
    # A delta is shown only when its displayed value is non-zero (no "+R$ 0,00", no "-0,0%").
    if d and d.balance_diff is not None and d.balance_diff.quantize(_CENT) != 0:
        sign = "+" if d.balance_diff > 0 else ""
        balance_delta = _delta(f"{sign}{brl(d.balance_diff)}", d.balance_diff > 0, True)
    if d and d.income_pct and round(d.income_pct, 1) != 0:
        income_delta = _delta(pct(d.income_pct), d.income_pct > 0, True)
    if d and d.expenses_pct and round(d.expenses_pct, 1) != 0:
        expenses_delta = _delta(pct(d.expenses_pct), d.expenses_pct > 0, False)
    rate = s.savings_rate
    return [
        KpiTile("balance", "Saldo", s.balance, brl(s.balance), balance_delta, hero=True),
        KpiTile("income", "Receitas", s.income, brl(s.income), income_delta),
        KpiTile("expenses", "Despesas", s.expenses, brl(s.expenses), expenses_delta),
        KpiTile(
            "savings_rate",
            "Taxa de poupança",
            rate,
            pct_plain(rate * 100) if rate is not None else MISSING,
        ),
        KpiTile("count", "Transações", s.count, fmt_count(s.count)),
    ]


def monthly_chart(view: InsightsView) -> SeriesChart:
    """Income vs expenses per month (grouped)."""
    trend = view.monthly_trend
    months = tuple(p.month for p in trend)
    if not months:
        return SeriesChart((), (), ())
    return SeriesChart(
        x=months,
        x_labels=tuple(fmt_month(m) for m in months),
        series=(
            _series("Receitas", INCOME_ROLE, tuple(p.income for p in trend)),
            _series("Despesas", EXPENSE_ROLE, tuple(p.expenses for p in trend)),
        ),
    )


def category_bars(view: InsightsView) -> BarList:
    """Expenses per category, largest first, one color role."""
    return BarList(
        bars=tuple(Bar(str(c), v, brl(v)) for c, v in view.expenses_by_category),
        role=SINGLE_SERIES_ROLE,
    )


def category_mix(view: InsightsView) -> SeriesChart:
    """Expense mix per month, stacked; fixed category roles, unmapped ones folded into Outros."""
    totals: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: _ZERO))
    for tx in view.transactions:
        if not tx.is_expense:
            continue
        cat = tx.category or Category.UNCATEGORIZED
        label = cat.value if cat in CATEGORY_SLOTS else OTHER_LABEL
        totals[label][tx.month] += -tx.amount
    if not totals:
        return SeriesChart((), (), (), stacked=True)
    months = tuple(sorted({m for per in totals.values() for m in per}))
    order: list[str] = [c.value for c in CATEGORY_SLOTS if c.value in totals]
    if OTHER_LABEL in totals:
        order.append(OTHER_LABEL)
    return SeriesChart(
        x=months,
        x_labels=tuple(fmt_month(m) for m in months),
        series=tuple(
            _series(
                label, series_role_for(label), tuple(totals[label].get(m, _ZERO) for m in months)
            )
            for label in order
        ),
        stacked=True,
    )


_DATE = Column("date", "Data", "date")
_DESCRIPTION = Column("description", "Descrição")
_AMOUNT = Column("amount", "Valor", "money")


def _date_cell(tx: Transaction) -> Cell:
    return Cell(tx.date, fmt_date(tx.date))


def _text_cell(text: str) -> Cell:
    return Cell(text, text)


def top_table(view: InsightsView, kind: Literal["income", "expense"]) -> TableModel:
    """Top five income or expense transactions: date, description, amount."""
    txs = view.top_income if kind == "income" else view.top_expenses
    return TableModel(
        columns=(_DATE, _DESCRIPTION, _AMOUNT),
        rows=tuple(
            (_date_cell(tx), _text_cell(tx.description), _money_cell(tx.amount)) for tx in txs
        ),
    )


def transactions_table(view: InsightsView) -> TableModel:
    """Every filtered transaction, newest first; amounts carry their sign role."""
    txs = sorted(view.transactions, key=lambda t: t.date, reverse=True)
    return TableModel(
        columns=(
            _DATE,
            _DESCRIPTION,
            Column("category", "Categoria"),
            Column("source", "Fonte"),
            _AMOUNT,
        ),
        rows=tuple(
            (
                _date_cell(tx),
                _text_cell(tx.description),
                _text_cell((tx.category or Category.UNCATEGORIZED).value),
                _text_cell(tx.source),
                _money_cell(tx.amount),
            )
            for tx in txs
        ),
    )


def recent_transactions(view: InsightsView, limit: int = 10) -> TableModel:
    """The most recent transactions, newest first (ties: most recently ingested first)."""
    recent = sorted(reversed(view.transactions), key=lambda t: t.date, reverse=True)[:limit]
    return TableModel(
        columns=(_DATE, _DESCRIPTION, _AMOUNT),
        rows=tuple(
            (
                _date_cell(tx),
                _text_cell(tx.description),
                _money_cell(tx.amount),
            )
            for tx in recent
        ),
    )


def _period(view: InsightsView, filters: TransactionFilter) -> str:
    months = [p.month for p in view.monthly_trend]
    if not months:
        return "Sem dados"
    start = filters.start_month or months[0]
    end = filters.end_month or months[-1]
    return f"{fmt_month_long(start)} a {fmt_month_long(end)}"


def _filter_lines(filters: TransactionFilter) -> tuple[str, ...]:
    lines: list[str] = []
    if filters.categories:
        names = sorted(c.value for c in filters.categories)
        lines.append(f"Categorias: {', '.join(names)}")
    if filters.sources:
        lines.append(f"Fontes: {', '.join(sorted(filters.sources))}")
    if filters.text:
        lines.append(f'Busca: "{filters.text}"')
    return tuple(lines)


def report_model(view: InsightsView, filters: TransactionFilter | None = None) -> ReportModel:
    """The executive report: a composition of the other view models plus period and filters."""
    active = filters if filters is not None else view.filters
    return ReportModel(
        title=REPORT_TITLE,
        period=_period(view, active),
        filters=_filter_lines(active),
        kpis=tuple(kpi_tiles(view)),
        monthly=monthly_chart(view),
        top_categories=BarList(
            category_bars(view).bars[:REPORT_TOP_CATEGORIES], SINGLE_SERIES_ROLE
        ),
        top_expenses=top_table(view, "expense"),
        note=REPORT_NOTE,
    )
