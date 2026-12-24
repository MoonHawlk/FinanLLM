"""Stat tiles: balance (hero), income, expenses, savings rate, count."""

from dash import html
from dash.development.base_component import Component

from finanllm.presentation.presenters import kpi_tiles
from finanllm.presentation.tokens import Theme
from finanllm.presentation.viewmodels import KpiTile
from finanllm.services import InsightsView
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


def _tile(tile: KpiTile, theme: Theme) -> Component:
    # The delta text carries an arrow glyph, so color is never the only signal.
    delta = (
        html.Div(
            tile.delta.text, className="tile-delta", style={"color": theme.color(tile.delta.role)}
        )
        if tile.delta is not None
        else html.Div("\u00a0", className="tile-delta")
    )
    return html.Div(
        [
            html.Div(tile.label, className="tile-label"),
            html.Div(tile.display, className="tile-value"),
            delta,
        ],
        className="tile tile-hero" if tile.hero else "tile",
    )


@register
class Kpis(Widget):
    id = "kpis"
    title = "Indicadores"
    size = "full"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        tiles = kpi_tiles(view)
        if not tiles:
            return empty_state()
        return html.Div([_tile(t, theme) for t in tiles], className="tiles")
