"""Stat tiles: balance (hero), income, expenses, savings rate, count."""

from dash import html
from dash.development.base_component import Component

from finanllm.services import InsightsView
from finanllm.ui.formatting import brl, pct
from finanllm.ui.theme import CRITICAL, GOOD
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


def _delta(text: str | None, up: bool | None, good_when_up: bool) -> Component | None:
    """Delta line: arrow glyph plus color, so color is never the only signal."""
    if text is None or up is None:
        return None
    good = up == good_when_up
    return html.Div(
        f"{'▲' if up else '▼'} {text} vs. mês anterior",
        className="tile-delta",
        style={"color": GOOD if good else CRITICAL},
    )


def _tile(label: str, value: str, delta: Component | None = None, hero: bool = False) -> Component:
    return html.Div(
        [
            html.Div(label, className="tile-label"),
            html.Div(value, className="tile-value"),
            delta if delta is not None else html.Div("\u00a0", className="tile-delta"),
        ],
        className="tile tile-hero" if hero else "tile",
    )


@register
class Kpis(Widget):
    id = "kpis"
    title = "Indicadores"
    size = "full"

    def render(self, view: InsightsView) -> Component:
        s = view.summary
        if s.count == 0:
            return empty_state()
        d = view.month_delta
        balance_delta = None
        if d and d.balance_diff is not None and d.balance_diff != 0:
            balance_delta = _delta(
                f"{'+' if d.balance_diff > 0 else ''}{brl(d.balance_diff)}",
                d.balance_diff > 0,
                True,
            )
        income_delta = None
        if d and d.income_pct:
            income_delta = _delta(pct(d.income_pct), d.income_pct > 0, True)
        expenses_delta = None
        if d and d.expenses_pct:
            expenses_delta = _delta(pct(d.expenses_pct), d.expenses_pct > 0, False)
        return html.Div(
            [
                _tile("Saldo", brl(s.balance), balance_delta, hero=True),
                _tile("Receitas", brl(s.income), income_delta),
                _tile("Despesas", brl(s.expenses), expenses_delta),
                _tile(
                    "Taxa de poupança",
                    pct(s.savings_rate * 100).lstrip("+") if s.savings_rate is not None else "—",
                ),
                _tile("Transações", f"{s.count:,}".replace(",", ".")),
            ],
            className="tiles",
        )
