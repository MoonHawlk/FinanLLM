import datetime
from decimal import Decimal

import pytest
from dash.development.base_component import Component

from finanllm.domain import Category, Transaction, TransactionFilter
from finanllm.services import InsightsService
from finanllm.ui.theme import CATEGORY_COLORS
from finanllm.ui.widgets import available_widgets, get_widgets
from finanllm.ui.widgets.base import Widget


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
    assert isinstance(widget.render(populated), Component)
    assert isinstance(widget.render(empty), Component)


@pytest.mark.parametrize("widget_id", available_widgets())
def test_empty_view_shows_empty_state(widget_id, empty) -> None:
    (widget,) = get_widgets([widget_id])
    if widget_id == "live_feed":
        return  # empty copy depends on the source; covered separately
    assert "Sem dados" in _text(widget.render(empty))


def test_widget_sizes_are_valid() -> None:
    for w in get_widgets(available_widgets()):
        assert w.size in {"sm", "md", "lg", "full"}
        assert w.title


def test_kpis_show_formatted_income(populated) -> None:
    (w,) = get_widgets(["kpis"])
    text = _text(w.render(populated))
    assert "R$ 7.500,00" in text  # 3500 + 4000
    assert "R$ 5.985,44" in text  # balance 7500 - 1514.56


def test_kpis_delta_has_arrow_glyph(populated) -> None:
    (w,) = get_widgets(["kpis"])
    text = _text(w.render(populated))
    assert "▲" in text or "▼" in text


def test_category_colors_are_fixed_and_unique() -> None:
    assert len(CATEGORY_COLORS) == 7
    assert len(set(CATEGORY_COLORS.values())) == 7
    assert CATEGORY_COLORS[Category.ALIMENTACAO] == "#257de0"


def test_live_feed_states(populated, empty) -> None:
    (w,) = get_widgets(["live_feed"])
    assert "fluxo" in _text(w.render(populated))
    w.bind(streaming=True)
    text = _text(w.render(populated))
    assert "Supermercado" in text and "Salário" in text
    assert "Sem dados" in _text(w.render(empty))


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
    from finanllm.ui.theme import CRITICAL, GOOD

    txs = [
        _tx(1, "1000", "a", Category.RECEITAS, 2),
        _tx(2, "-100", "b", Category.MORADIA, 2),
        _tx(1, "2000", "c", Category.RECEITAS),
        _tx(2, "-300", "d", Category.MORADIA),
    ]
    (w,) = get_widgets(["kpis"])
    tiles = _find(
        w.render(_view(txs)), lambda c: getattr(c, "className", "") in ("tile", "tile tile-hero")
    )
    colors = {}
    for tile in tiles:
        label = tile.children[0].children
        delta = tile.children[2]
        colors[label] = (delta.children, (getattr(delta, "style", None) or {}).get("color"))
    assert colors["Receitas"][1] == GOOD and "▲" in colors["Receitas"][0]  # income up = good
    assert colors["Despesas"][1] == CRITICAL and "▲" in colors["Despesas"][0]  # expenses up = bad
    assert colors["Saldo"][1] == GOOD and "+R$" in colors["Saldo"][0]  # explicit sign


def test_kpi_expense_drop_is_good() -> None:
    from finanllm.ui.theme import GOOD

    txs = [
        _tx(1, "-300", "a", Category.MORADIA, 2),
        _tx(1, "-100", "b", Category.MORADIA),
        _tx(2, "10", "c", Category.RECEITAS),
    ]
    (w,) = get_widgets(["kpis"])
    deltas = _find(w.render(_view(txs)), lambda c: getattr(c, "className", "") == "tile-delta")
    expense = [
        d for d in deltas if getattr(d, "style", None) and "▼" in d.children and "%" in d.children
    ]
    assert expense and all(d.style["color"] == GOOD for d in expense)


def test_category_colors_map_exactly_the_spec_slots() -> None:
    from finanllm.ui.theme import SLOTS

    expected = [
        Category.ALIMENTACAO,
        Category.COMPRAS,
        Category.TRANSFERENCIAS,
        Category.MERCADO,
        Category.SAUDE,
        Category.TELEFONE,
        Category.MORADIA,
    ]
    assert {c: SLOTS[i] for i, c in enumerate(expected)} == CATEGORY_COLORS


def _mix_colors(view) -> dict[str, str]:  # type: ignore[no-untyped-def]
    (w,) = get_widgets(["category_mix"])
    return {t.name: t.marker.color for t in w.render(view).figure.data}


def test_category_mix_color_follows_entity_across_filters() -> None:
    txs = [
        _tx(1, "-10", "a", Category.ALIMENTACAO),
        _tx(2, "-20", "b", Category.COMPRAS),
        _tx(3, "-30", "c", Category.MORADIA),
        _tx(4, "-40", "d", Category.EDUCACAO),
    ]
    full = _mix_colors(_view(txs))
    only = _mix_colors(_view(txs, TransactionFilter(categories=frozenset({Category.MORADIA}))))
    assert only["Moradia"] == full["Moradia"] == CATEGORY_COLORS[Category.MORADIA]
    assert full["Outros"] == only.get("Outros", full["Outros"]) == "#9c9c9c"


def test_expenses_by_category_sorted_desc_single_slot(populated) -> None:
    from finanllm.ui.theme import SLOTS

    (w,) = get_widgets(["expenses_by_category"])
    bar = w.render(populated).figure.data[0]
    assert list(bar.x) == sorted(bar.x, reverse=True)
    assert bar.marker.color == SLOTS[0]


def test_monthly_trend_series_colors(populated) -> None:
    from finanllm.ui.theme import SLOTS

    (w,) = get_widgets(["monthly_trend"])
    by_name = {t.name: t.marker.color for t in w.render(populated).figure.data}
    assert by_name == {"Receitas": SLOTS[0], "Despesas": SLOTS[1]}
