"""Grouped bars: income vs expenses per month."""

import plotly.graph_objects as go
from dash import dcc
from dash.development.base_component import Component

from finanllm.services import InsightsView
from finanllm.ui.theme import EXPENSE_COLOR, GRAPH_CONFIG, INCOME_COLOR, base_layout, month_axis
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register

_HOVER = "%{x}<br>R$ %{y:,.2f}<extra>%{fullData.name}</extra>"


@register
class MonthlyTrend(Widget):
    id = "monthly_trend"
    title = "Receitas e despesas por mês"
    size = "md"

    def render(self, view: InsightsView) -> Component:
        if not view.monthly_trend:
            return empty_state()
        months = [p.month for p in view.monthly_trend]
        fig = go.Figure(
            [
                go.Bar(
                    x=months,
                    y=[float(p.income) for p in view.monthly_trend],
                    name="Receitas",
                    marker={"color": INCOME_COLOR},
                    hovertemplate=_HOVER,
                ),
                go.Bar(
                    x=months,
                    y=[float(p.expenses) for p in view.monthly_trend],
                    name="Despesas",
                    marker={"color": EXPENSE_COLOR},
                    hovertemplate=_HOVER,
                ),
            ]
        )
        fig.update_layout(
            **base_layout(barmode="group", xaxis=month_axis(months)),
            height=320,
        )
        return dcc.Graph(figure=fig, config=GRAPH_CONFIG)
