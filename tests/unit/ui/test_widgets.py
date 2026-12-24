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
