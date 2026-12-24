"""Stat tiles: balance (hero), income, expenses, savings rate, count."""

from dash import html
from dash.development.base_component import Component

from finanllm.presentation.copy import TITLES
from finanllm.presentation.policies import DOWN_GLYPH, UP_GLYPH
from finanllm.presentation.presenters import kpi_tiles
from finanllm.presentation.tokens import Theme
from finanllm.presentation.viewmodels import KpiTile
from finanllm.services import InsightsView
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


def kpi_tile(tile: KpiTile, theme: Theme) -> Component:
    # The renderer adds the direction glyph, so color is never the only signal.
    delta = (
        html.Div(
            f"{UP_GLYPH if tile.delta.up else DOWN_GLYPH} {tile.delta.text}",
            className="tile-delta",
            style={"color": theme.color(tile.delta.role)},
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
    title = TITLES["kpis"]
    size = "full"
    live = True

    def render(self, view: InsightsView, theme: Theme) -> Component:
        tiles = kpi_tiles(view)
        if not tiles:
            return empty_state()
        return html.Div([kpi_tile(t, theme) for t in tiles], className="tiles")
