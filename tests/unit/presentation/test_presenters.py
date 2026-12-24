import datetime
from dataclasses import fields, is_dataclass
from decimal import Decimal

import pytest

from finanllm.domain import Category, Transaction, TransactionFilter
from finanllm.presentation import presenters as p
from finanllm.presentation.copy import TITLES
from finanllm.presentation.policies import (
    EXPENSE_ROLE,
    INCOME_ROLE,
    MISSING,
    OTHER_LABEL,
    OTHER_ROLE,
    amount_role,
)
from finanllm.presentation.viewmodels import (
    BarList,
    KpiTile,
    ReportModel,
    SeriesChart,
    TableModel,
)
from finanllm.services import InsightsService, InsightsView


def _tx(day: int, amount: str, desc: str, cat: Category, month: int = 3) -> Transaction:
    d = datetime.date(2024, month, day)
    return Transaction(
        id=f"{d}-{desc}",
        date=d,
        amount=Decimal(amount),
        description=desc,
        category=cat,
        source="csv",
    )


class _Repo:
    def __init__(self, txs: list[Transaction]) -> None:
        self._txs = txs

    def all(self) -> list[Transaction]:
        return list(self._txs)

    def query(self, f: TransactionFilter) -> list[Transaction]:
        return [t for t in self._txs if f.matches(t)]


TXS = [
    _tx(1, "3500.00", "Salário", Category.RECEITAS, 2),
    _tx(2, "-1234.56", "Aluguel", Category.MORADIA, 2),
    _tx(1, "4000.00", "Salário", Category.RECEITAS),
    _tx(5, "-200.00", "Supermercado", Category.MERCADO),
    _tx(9, "-80.00", "Cinema", Category.EDUCACAO),
]


def _view(txs: list[Transaction] = TXS, f: TransactionFilter | None = None) -> InsightsView:
    return InsightsService(_Repo(txs)).view(f)  # type: ignore[arg-type]


@pytest.fixture
def populated() -> InsightsView:
    return _view()


@pytest.fixture
def empty() -> InsightsView:
    return _view(f=TransactionFilter(text="zzz-nothing"))


def _walk(obj: object) -> list[object]:
    """Every leaf value inside a (nested) view model."""
    if is_dataclass(obj) and not isinstance(obj, type):
        return [leaf for f in fields(obj) for leaf in _walk(getattr(obj, f.name))]
    if isinstance(obj, list | tuple):
        return [leaf for item in obj for leaf in _walk(item)]
    return [obj]


# --- KPI tiles -------------------------------------------------------------------------


def test_kpi_tiles_values_and_hero(populated: InsightsView) -> None:
    tiles = p.kpi_tiles(populated)
    assert [t.id for t in tiles] == ["balance", "income", "expenses", "savings_rate", "count"]
    by_id = {t.id: t for t in tiles}
    assert by_id["income"].display == "R$ 7.500,00"
    assert by_id["income"].value == Decimal("7500.00")
    assert by_id["balance"].display == "R$ 5.985,44"
    assert by_id["balance"].hero and not by_id["income"].hero
    assert by_id["count"].display == "5"
    assert isinstance(by_id["balance"].value, Decimal)


def test_kpi_deltas_follow_direction_and_polarity() -> None:
    txs = [
        _tx(1, "1000", "a", Category.RECEITAS, 2),
        _tx(2, "-100", "b", Category.MORADIA, 2),
        _tx(1, "2000", "c", Category.RECEITAS),
        _tx(2, "-300", "d", Category.MORADIA),
    ]
    by_id = {t.id: t for t in p.kpi_tiles(_view(txs))}
    income, expenses, balance = (
        by_id["income"].delta,
        by_id["expenses"].delta,
        by_id["balance"].delta,
    )
    assert income and income.up and income.role == "good" and income.text.startswith("+")
    assert expenses and expenses.up and expenses.role == "critical"
    assert balance and balance.role == "good" and balance.text.startswith("+R$")
    # Glyphs are a renderer concern: view-model text stays Latin-1 friendly.
    for delta in (income, expenses, balance):
        assert "▲" not in delta.text and "▼" not in delta.text
    assert income.text.endswith("vs. mês anterior")


def test_kpi_expense_drop_is_good() -> None:
    txs = [
        _tx(1, "-300", "a", Category.MORADIA, 2),
        _tx(1, "-100", "b", Category.MORADIA),
        _tx(2, "10", "c", Category.RECEITAS),
    ]
    expenses = {t.id: t for t in p.kpi_tiles(_view(txs))}["expenses"].delta
    assert expenses and not expenses.up and expenses.role == "good"
    assert expenses.text.startswith("-")


def test_kpi_savings_rate_and_missing_previous_month() -> None:
    by_id = {t.id: t for t in p.kpi_tiles(_view([_tx(1, "100", "a", Category.RECEITAS)]))}
    assert by_id["savings_rate"].display == "100,0%"
    assert by_id["income"].delta is None
    only_expense = {t.id: t for t in p.kpi_tiles(_view([_tx(1, "-5", "a", Category.MORADIA)]))}
    assert only_expense["savings_rate"].display == MISSING


def test_kpi_tiles_empty_view_is_empty(empty: InsightsView) -> None:
    assert p.kpi_tiles(empty) == []


# --- charts ----------------------------------------------------------------------------


def test_monthly_chart_series_roles_and_values(populated: InsightsView) -> None:
    chart = p.monthly_chart(populated)
    assert isinstance(chart, SeriesChart)
    assert chart.x == ("2024-02", "2024-03")
    assert chart.x_labels == ("02/24", "03/24")
    assert [(s.name, s.role) for s in chart.series] == [
        ("Receitas", INCOME_ROLE),
        ("Despesas", EXPENSE_ROLE),
    ]
    assert chart.series[0].values == (Decimal("3500.00"), Decimal("4000.00"))
    assert chart.series[1].values == (Decimal("1234.56"), Decimal("280.00"))
    assert chart.series[1].displays == ("R$ 1.234,56", "R$ 280,00")
    assert not chart.stacked and not chart.is_empty


def test_category_bars_sorted_desc_single_role(populated: InsightsView) -> None:
    bars = p.category_bars(populated)
    assert isinstance(bars, BarList)
    values = [b.value for b in bars.bars]
    assert values == sorted(values, reverse=True)
    assert bars.bars[0].label == "Moradia" and bars.bars[0].display == "R$ 1.234,56"
    assert bars.role == "series.1"


def test_category_mix_folds_unmapped_categories_into_other(populated: InsightsView) -> None:
    chart = p.category_mix(populated)
    assert chart.stacked
    roles = {s.name: s.role for s in chart.series}
    assert roles == {"Mercado": "series.4", "Moradia": "series.7", OTHER_LABEL: OTHER_ROLE}
    assert [s.name for s in chart.series] == ["Mercado", "Moradia", OTHER_LABEL]
    moradia = next(s for s in chart.series if s.name == "Moradia")
    assert moradia.values == (Decimal("1234.56"), Decimal(0))


def test_category_mix_role_is_stable_across_filters() -> None:
    txs = [
        _tx(1, "-10", "a", Category.ALIMENTACAO),
        _tx(2, "-30", "c", Category.MORADIA),
        _tx(4, "-40", "d", Category.EDUCACAO),
    ]
    full = {s.name: s.role for s in p.category_mix(_view(txs)).series}
    only = {
        s.name: s.role
        for s in p.category_mix(
            _view(txs, TransactionFilter(categories=frozenset({Category.MORADIA})))
        ).series
    }
    assert only == {"Moradia": full["Moradia"]} == {"Moradia": "series.7"}


# --- tables ----------------------------------------------------------------------------


def test_top_table_income_and_expense(populated: InsightsView) -> None:
    income = p.top_table(populated, "income")
    assert isinstance(income, TableModel)
    assert [c.id for c in income.columns] == ["date", "description", "amount"]
    assert [c.align for c in income.columns] == ["left", "left", "right"]
    first = income.rows[0]
    assert first[0].display == "01/03/2024" and first[2].display == "R$ 4.000,00"
    expense = p.top_table(populated, "expense")
    assert expense.rows[0][1].display == "Aluguel"
    assert expense.rows[0][2].value == Decimal("-1234.56")


def test_transactions_table_newest_first_with_sign_roles(populated: InsightsView) -> None:
    table = p.transactions_table(populated)
    assert [c.id for c in table.columns] == ["date", "description", "category", "source", "amount"]
    dates = [row[0].value for row in table.rows]
    assert dates == sorted(dates, reverse=True)
    roles = {row[1].display: row[4].role for row in table.rows}
    assert roles["Cinema"] == "critical" and roles["Salário"] == "good"


def test_recent_transactions_limit_and_order() -> None:
    txs = [_tx(d, "-1", f"t{d}", Category.MORADIA) for d in range(1, 15)]
    table = p.recent_transactions(_view(txs), limit=10)
    assert len(table.rows) == 10
    assert table.rows[0][1].display == "t14"


def test_empty_view_yields_empty_models(empty: InsightsView) -> None:
    assert p.monthly_chart(empty).is_empty
    assert p.category_mix(empty).is_empty
    assert p.category_bars(empty).is_empty
    assert p.top_table(empty, "income").is_empty
    assert p.transactions_table(empty).is_empty
    assert p.recent_transactions(empty).is_empty


# --- report ----------------------------------------------------------------------------


def test_report_model_composes_the_other_models(populated: InsightsView) -> None:
    f = TransactionFilter(categories=frozenset({Category.MORADIA}), text="alu")
    report = p.report_model(populated, f)
    assert isinstance(report, ReportModel)
    assert report.period == "02/2024 a 03/2024"
    assert any("Moradia" in line for line in report.filters)
    assert any("alu" in line for line in report.filters)
    assert all(isinstance(t, KpiTile) for t in report.kpis)
    assert report.monthly == p.monthly_chart(populated)
    assert report.top_expenses == p.top_table(populated, "expense")
    assert report.note


def test_report_model_on_empty_view(empty: InsightsView) -> None:
    report = p.report_model(empty, TransactionFilter())
    assert report.kpis == ()
    assert report.period == "Sem dados"
    assert report.filters == ()


def test_view_models_hold_role_names_never_hex(populated: InsightsView) -> None:
    models = [
        p.kpi_tiles(populated),
        p.monthly_chart(populated),
        p.category_bars(populated),
        p.category_mix(populated),
        p.transactions_table(populated),
        p.report_model(populated, TransactionFilter()),
    ]
    leaves = [leaf for m in models for leaf in _walk(m)]
    assert not [x for x in leaves if isinstance(x, str) and x.startswith("#")]
    money = [leaf for leaf in leaves if isinstance(leaf, Decimal)]
    assert money  # money stays Decimal inside view models


def test_every_money_cell_carries_its_sign_role(populated: InsightsView) -> None:
    tables = [
        p.top_table(populated, "income"),
        p.top_table(populated, "expense"),
        p.transactions_table(populated),
        p.recent_transactions(populated),
    ]
    for table in tables:
        money = [i for i, c in enumerate(table.columns) if c.kind == "money"]
        assert money
        for row in table.rows:
            for i in money:
                assert row[i].role == amount_role(row[i].value)  # type: ignore[arg-type]


def test_titles_cover_every_dashboard_section() -> None:
    assert TITLES["kpis"] == "Indicadores"
    assert TITLES["monthly_trend"] == "Receitas e despesas por mês"
    assert set(TITLES) >= {
        "kpis",
        "monthly_trend",
        "expenses_by_category",
        "category_mix",
        "top_income",
        "top_expenses",
        "transactions_table",
        "live_feed",
    }


def test_kpi_delta_that_rounds_to_zero_is_omitted() -> None:
    txs = [
        _tx(1, "10000.00", "a", Category.RECEITAS, 2),
        _tx(2, "-10000.00", "b", Category.MORADIA, 2),
        _tx(1, "10004.00", "c", Category.RECEITAS),  # +0.04 %
        _tx(2, "-9996.00", "d", Category.MORADIA),  # -0.04 %
    ]
    by_id = {t.id: t for t in p.kpi_tiles(_view(txs))}
    assert by_id["income"].delta is None
    assert by_id["expenses"].delta is None
    assert by_id["balance"].delta is not None  # +R$ 8,00 is a real change


def test_kpi_balance_delta_below_one_cent_is_omitted() -> None:
    txs = [
        _tx(1, "100.000", "a", Category.RECEITAS, 2),
        _tx(1, "100.004", "c", Category.RECEITAS),
    ]
    by_id = {t.id: t for t in p.kpi_tiles(_view(txs))}
    assert by_id["balance"].delta is None


def test_report_caps_top_categories_for_every_renderer() -> None:
    expense_cats = [c for c in Category if c is not Category.RECEITAS]
    assert len(expense_cats) > p.REPORT_TOP_CATEGORIES
    txs = [_tx(1, f"-{10 + i}", f"x{i}", c) for i, c in enumerate(expense_cats)]
    report = p.report_model(_view(txs), TransactionFilter())
    assert len(report.top_categories.bars) == p.REPORT_TOP_CATEGORIES == 8
    assert report.top_categories.bars[0].value == max(
        b.value for b in p.category_bars(_view(txs)).bars
    )
