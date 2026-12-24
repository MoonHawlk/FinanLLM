"""Stacked bars: expense mix per month, using the fixed category color roles."""

from dash import dcc
from dash.development.base_component import Component

from finanllm.presentation.copy import TITLES
from finanllm.presentation.presenters import category_mix
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.ui.figures import GRAPH_CONFIG, series_figure
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


@register
class CategoryMix(Widget):
    id = "category_mix"
    title = TITLES["category_mix"]
    size = "full"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        chart = category_mix(view)
        if chart.is_empty:
            return empty_state()
        return dcc.Graph(figure=series_figure(chart, theme, height=360), config=GRAPH_CONFIG)
