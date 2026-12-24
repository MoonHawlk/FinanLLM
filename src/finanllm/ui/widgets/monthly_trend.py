"""Grouped bars: income vs expenses per month."""

from dash import dcc
from dash.development.base_component import Component

from finanllm.presentation.copy import TITLES
from finanllm.presentation.presenters import monthly_chart
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.ui.figures import GRAPH_CONFIG, series_figure
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


@register
class MonthlyTrend(Widget):
    id = "monthly_trend"
    title = TITLES["monthly_trend"]
    size = "md"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        chart = monthly_chart(view)
        if chart.is_empty:
            return empty_state()
        return dcc.Graph(figure=series_figure(chart, theme, height=320), config=GRAPH_CONFIG)
