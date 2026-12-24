"""Horizontal bars: expenses per category, largest first."""

import plotly.graph_objects as go
from dash import dcc
from dash.development.base_component import Component

from finanllm.presentation.copy import TITLES
from finanllm.presentation.presenters import category_bars
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.ui.figures import (
    GRAPH_CONFIG,
    HOVER_SINGLE,
    bar_customdata,
    base_layout,
    value_axis,
)
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


@register
class ExpensesByCategory(Widget):
    id = "expenses_by_category"
    title = TITLES["expenses_by_category"]
    size = "md"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        bars = category_bars(view)
        if bars.is_empty:
            return empty_state()
        fig = go.Figure(
            go.Bar(
                y=[b.label for b in bars.bars],
                x=[float(b.value) for b in bars.bars],  # float only at the Plotly boundary
                orientation="h",
                marker={"color": theme.color(bars.role)},
                text=[b.display for b in bars.bars],
                textposition="outside",
                cliponaxis=False,
                customdata=bar_customdata(bars),
                hovertemplate=HOVER_SINGLE,
            )
        )
        fig.update_layout(
            **base_layout(
                theme,
                margin={"l": 8, "r": 90, "t": 16, "b": 32},
                showlegend=False,
                xaxis=value_axis(theme),
                yaxis={
                    "autorange": "reversed",
                    "automargin": True,
                    "showgrid": False,
                    "linecolor": theme.axis,
                    "tickfont": {"color": theme.ink_secondary, "size": 12},
                },
            ),
            height=320,
        )
        return dcc.Graph(figure=fig, config=GRAPH_CONFIG)
