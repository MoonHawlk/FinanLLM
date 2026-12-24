import datetime
import re
from decimal import Decimal

import plotly.graph_objects as go
import pytest
from dash.development.base_component import Component

from finanllm.domain import Category, Transaction, TransactionFilter
from finanllm.presentation import copy
from finanllm.presentation.copy import TITLES
from finanllm.presentation.policies import amount_role
from finanllm.presentation.tokens import COLOR_ROLES, Theme, load_theme
from finanllm.services import InsightsService
from finanllm.ui.widgets import available_widgets, get_widgets
from finanllm.ui.widgets.base import Widget

LIGHT = load_theme("light")
DARK = load_theme("dark")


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
    _tx(9, "-80.00", "Cinema", Category.TRANSPORTE),
]


@pytest.fixture
def populated():
    return InsightsService(_Repo(TXS)).view()  # type: ignore[arg-type]


@pytest.fixture
def empty():
    return InsightsService(_Repo(TXS)).view(TransactionFilter(text="zzz-nothing"))  # type: ignore[arg-type]


def _text(node: object) -> str:
    """Flatten all string children of a Dash component tree."""
    if isinstance(node, str):
        return node
    if isinstance(node, list | tuple):
        return " ".join(_text(n) for n in node)
    if isinstance(node, Component):
        return _text(getattr(node, "children", None))
    return ""


@pytest.mark.parametrize("widget_id", available_widgets())
def test_every_widget_renders_populated_and_empty(widget_id, populated, empty) -> None:
    (widget,) = get_widgets([widget_id])
    assert isinstance(widget, Widget)
    assert isinstance(widget.render(populated, LIGHT), Component)
    assert isinstance(widget.render(empty, LIGHT), Component)


# live_feed's copy depends on the source and classifier_demo's on the input (covered apart).
DATA_WIDGETS = [w for w in available_widgets() if w not in {"live_feed", "classifier_demo"}]


@pytest.mark.parametrize("widget_id", DATA_WIDGETS)
def test_empty_view_shows_empty_state(widget_id, empty) -> None:
    (widget,) = get_widgets([widget_id])
    assert "Sem dados" in _text(widget.render(empty, LIGHT))


def test_widget_sizes_are_valid() -> None:
    for w in get_widgets(available_widgets()):
        assert w.size in {"sm", "md", "lg", "full"}
        assert w.title


def test_kpis_show_formatted_income(populated) -> None:
    (w,) = get_widgets(["kpis"])
    text = _text(w.render(populated, LIGHT))
    assert "R$ 7.500,00" in text  # 3500 + 4000
    assert "R$ 5.985,44" in text  # balance 7500 - 1514.56


def test_kpis_delta_has_arrow_glyph(populated) -> None:
    (w,) = get_widgets(["kpis"])
    text = _text(w.render(populated, LIGHT))
    assert "▲" in text or "▼" in text


def test_live_feed_states(populated, empty) -> None:
    (w,) = get_widgets(["live_feed"])
    assert "fluxo" in _text(w.render(populated, LIGHT))
    w.bind(streaming=True)
    text = _text(w.render(populated, LIGHT))
    assert "Supermercado" in text and "Salário" in text
    assert "Sem dados" in _text(w.render(empty, LIGHT))


def _find(node: object, pred) -> list[Component]:  # type: ignore[no-untyped-def]
    out: list[Component] = []
    if isinstance(node, list | tuple):
        for n in node:
            out += _find(n, pred)
    elif isinstance(node, Component):
        if pred(node):
            out.append(node)
        out += _find(getattr(node, "children", None), pred)
    return out


def _view(txs: list[Transaction], f: TransactionFilter | None = None):  # type: ignore[no-untyped-def]
    return InsightsService(_Repo(txs)).view(f)  # type: ignore[arg-type]


def test_kpi_delta_colors_follow_direction_and_polarity() -> None:
    txs = [
        _tx(1, "1000", "a", Category.RECEITAS, 2),
        _tx(2, "-100", "b", Category.MORADIA, 2),
        _tx(1, "2000", "c", Category.RECEITAS),
        _tx(2, "-300", "d", Category.MORADIA),
    ]
    (w,) = get_widgets(["kpis"])
    tiles = _find(
        w.render(_view(txs), LIGHT),
        lambda c: getattr(c, "className", "") in ("tile", "tile tile-hero"),
    )
    colors = {}
    for tile in tiles:
        label = tile.children[0].children
        delta = tile.children[2]
        colors[label] = (delta.children, (getattr(delta, "style", None) or {}).get("color"))
    assert colors["Receitas"][1] == LIGHT.good and "▲" in colors["Receitas"][0]  # income up = good
    assert (
        colors["Despesas"][1] == LIGHT.critical and "▲" in colors["Despesas"][0]
    )  # expenses up = bad
    assert colors["Saldo"][1] == LIGHT.good and "+R$" in colors["Saldo"][0]  # explicit sign


def test_kpi_expense_drop_is_good() -> None:
    txs = [
        _tx(1, "-300", "a", Category.MORADIA, 2),
        _tx(1, "-100", "b", Category.MORADIA),
        _tx(2, "10", "c", Category.RECEITAS),
    ]
    (w,) = get_widgets(["kpis"])
    deltas = _find(
        w.render(_view(txs), LIGHT), lambda c: getattr(c, "className", "") == "tile-delta"
    )
    expense = [
        d for d in deltas if getattr(d, "style", None) and "▼" in d.children and "%" in d.children
    ]
    assert expense and all(d.style["color"] == LIGHT.good for d in expense)


def _mix_colors(view, theme: Theme = LIGHT) -> dict[str, str]:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["category_mix"])
    return {t.name: t.marker.color for t in w.render(view, theme).figure.data}


def test_category_mix_color_follows_entity_across_filters() -> None:
    txs = [
        _tx(1, "-10", "a", Category.ALIMENTACAO),
        _tx(2, "-20", "b", Category.COMPRAS),
        _tx(3, "-30", "c", Category.MORADIA),
        _tx(4, "-40", "d", Category.EDUCACAO),
    ]
    full = _mix_colors(_view(txs))
    only = _mix_colors(_view(txs, TransactionFilter(categories=frozenset({Category.MORADIA}))))
    assert only["Moradia"] == full["Moradia"] == LIGHT.color("series.7")
    assert full["Outros"] == only.get("Outros", full["Outros"]) == LIGHT.other
    assert _mix_colors(_view(txs), DARK)["Moradia"] == DARK.color("series.7")


def test_expenses_by_category_sorted_desc_single_slot(populated) -> None:
    (w,) = get_widgets(["expenses_by_category"])
    bar = w.render(populated, LIGHT).figure.data[0]
    assert list(bar.x) == sorted(bar.x, reverse=True)
    assert bar.marker.color == LIGHT.color("series.1")


def test_monthly_trend_series_colors(populated) -> None:
    (w,) = get_widgets(["monthly_trend"])
    by_name = {t.name: t.marker.color for t in w.render(populated, LIGHT).figure.data}
    assert by_name == {"Receitas": LIGHT.color("series.1"), "Despesas": LIGHT.color("series.2")}


# --- every color a widget emits comes from the chosen theme ----------------------------

_COLOR = re.compile(r"^(#[0-9a-fA-F]{3,8}|rgba?\(.*\))$")


def _colors(node: object) -> set[str]:
    """Every color-looking string in a rendered component tree, figures included."""
    if isinstance(node, Component):
        return _colors(node.to_plotly_json())
    if isinstance(node, go.Figure):
        return _colors(node.to_dict())
    if isinstance(node, dict):
        return {c for v in node.values() for c in _colors(v)}
    if isinstance(node, list | tuple):
        return {c for v in node for c in _colors(v)}
    if isinstance(node, str) and _COLOR.match(node.strip()):
        return {node.strip()}
    if isinstance(node, str) and node.startswith("1px solid "):
        return _colors(node.removeprefix("1px solid "))
    return set()


def _palette(theme: Theme) -> set[str]:
    roles = [*COLOR_ROLES, *(f"series.{i}" for i in range(1, 9))]
    return {theme.color(r) for r in roles}


@pytest.mark.parametrize("theme", [LIGHT, DARK], ids=["light", "dark"])
@pytest.mark.parametrize("widget_id", [*DATA_WIDGETS, "live_feed"])
def test_widget_colors_come_from_the_theme(widget_id, theme, populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets([widget_id])
    w.bind(streaming=True)
    used = _colors(w.render(populated, theme))
    assert used, f"{widget_id} emitted no colors"
    assert used <= _palette(theme), used - _palette(theme)


def test_classifier_demo_emits_no_inline_colors(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["classifier_demo"])
    assert _colors(w.render(populated, LIGHT)) == set()


def test_dark_and_light_renders_differ(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["monthly_trend"])
    light = w.render(populated, LIGHT).figure
    dark = w.render(populated, DARK).figure
    assert light.layout.paper_bgcolor == LIGHT.surface
    assert dark.layout.paper_bgcolor == DARK.surface
    assert dark.data[0].marker.color == DARK.color("series.1")


def test_transactions_table_sign_colors_follow_the_policy(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["transactions_table"])
    styles = w.render(populated, DARK).style_data_conditional
    by_query = {s["if"]["filter_query"]: s["color"] for s in styles}
    assert by_query["{amount} < 0"] == DARK.color(amount_role(Decimal(-1)))
    assert by_query["{amount} > 0"] == DARK.color(amount_role(Decimal(1)))


def test_table_alignment_comes_from_columns(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["transactions_table"])
    cond = w.render(populated, LIGHT).style_cell_conditional
    align = {c["if"]["column_id"]: c["textAlign"] for c in cond}
    assert align["amount"] == "right" and align["date"] == "left"


def test_hover_text_uses_the_format_policy(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["monthly_trend"])
    trace = w.render(populated, LIGHT).figure.data[0]
    assert [list(c) for c in trace.customdata] == [
        ["02/24", "R$ 3.500,00"],
        ["03/24", "R$ 4.000,00"],
    ]
    assert "R$ %{" not in trace.hovertemplate
    (bars,) = get_widgets(["expenses_by_category"])
    bar = bars.render(populated, LIGHT).figure.data[0]
    assert list(bar.customdata[0]) == ["Moradia", "R$ 1.234,56"]


def test_figures_use_no_plotly_template(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["monthly_trend"])
    template = w.render(populated, LIGHT).figure.to_dict()["layout"]["template"]
    assert "layout" not in template  # "none": no template layout defaults (colors, fonts)


def test_widget_titles_come_from_presentation_copy() -> None:
    for w in get_widgets(available_widgets()):
        assert w.title == TITLES[w.id]


def test_classifier_demo_promises_masking_by_default(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["classifier_demo"])
    text = _text(w.render(populated, LIGHT))
    assert copy.CLASSIFIER_PRIVACY_NOTE in text
    assert copy.CLASSIFIER_NO_REDACTION_NOTE not in text


def test_classifier_demo_warns_when_redaction_is_off(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["classifier_demo"])
    w.bind(streaming=False, redact_pii=False)
    text = _text(w.render(populated, LIGHT))
    assert copy.CLASSIFIER_NO_REDACTION_NOTE in text
    assert copy.CLASSIFIER_PRIVACY_NOTE not in text
    w.bind(streaming=False, redact_pii=True)
    assert copy.CLASSIFIER_PRIVACY_NOTE in _text(w.render(populated, LIGHT))


def test_transactions_table_date_column_names_its_iso_format(populated) -> None:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["transactions_table"])
    table = w.render(populated, LIGHT)
    names = {c["id"]: c["name"] for c in table.columns}
    assert names["date"] == "Data (AAAA-MM-DD)"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", table.data[0]["date"])
