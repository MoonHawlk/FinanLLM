"""Horizontal bars: expenses per category, largest first."""

import plotly.graph_objects as go
from dash import dcc
from dash.development.base_component import Component

from finanllm.services import InsightsView
from finanllm.ui.formatting import brl
from finanllm.ui.theme import AXIS, GRAPH_CONFIG, GRID, INK_SECONDARY, SLOTS, base_layout
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


@register
class ExpensesByCategory(Widget):
    id = "expenses_by_category"
    title = "Despesas por categoria"
    size = "md"

    def render(self, view: InsightsView) -> Component:
        items = view.expenses_by_category
        if not items:
            return empty_state()
        fig = go.Figure(
            go.Bar(
                y=[str(c) for c, _ in items],
                x=[float(v) for _, v in items],
                orientation="h",
                marker={"color": SLOTS[0]},
                text=[brl(v) for _, v in items],
                textposition="outside",
                cliponaxis=False,
                hovertemplate="%{y}<br>R$ %{x:,.2f}<extra></extra>",
            )
        )
        fig.update_layout(
            **base_layout(
                margin={"l": 8, "r": 90, "t": 16, "b": 32},
                showlegend=False,
                xaxis={
                    "gridcolor": GRID,
                    "zeroline": False,
                    "showline": False,
                    "tickfont": {"color": INK_SECONDARY, "size": 12},
                },
                yaxis={
                    "autorange": "reversed",
                    "automargin": True,
                    "showgrid": False,
                    "linecolor": AXIS,
                    "tickfont": {"color": INK_SECONDARY, "size": 12},
                },
            ),
            height=320,
        )
        return dcc.Graph(figure=fig, config=GRAPH_CONFIG)
