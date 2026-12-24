"""Stacked bars: expense mix per month, using the fixed category colors."""

from collections import defaultdict
from decimal import Decimal

import plotly.graph_objects as go
from dash import dcc
from dash.development.base_component import Component

from finanllm.domain import Category
from finanllm.services import InsightsView
from finanllm.ui.theme import (
    CATEGORY_COLORS,
    GRAPH_CONFIG,
    OTHER_GRAY,
    OTHER_LABEL,
    SURFACE,
    base_layout,
    month_axis,
)
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


@register
class CategoryMix(Widget):
    id = "category_mix"
    title = "Composição das despesas por mês"
    size = "full"

    def render(self, view: InsightsView) -> Component:
        totals: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
        for tx in view.transactions:
            if not tx.is_expense:
                continue
            cat = tx.category or Category.UNCATEGORIZED
            label = cat.value if cat in CATEGORY_COLORS else OTHER_LABEL
            totals[label][tx.month] += -tx.amount
        if not totals:
            return empty_state()
        months = sorted({m for per in totals.values() for m in per})
        order: list[str] = [c.value for c in CATEGORY_COLORS if c.value in totals]
        if OTHER_LABEL in totals:
            order.append(OTHER_LABEL)
        colors = {c.value: color for c, color in CATEGORY_COLORS.items()}
        colors[OTHER_LABEL] = OTHER_GRAY
        fig = go.Figure(
            [
                go.Bar(
                    x=months,
                    y=[float(totals[label].get(m, Decimal(0))) for m in months],
                    name=label,
                    marker={"color": colors[label], "line": {"width": 2, "color": SURFACE}},
                    hovertemplate="%{x}<br>R$ %{y:,.2f}<extra>%{fullData.name}</extra>",
                )
                for label in order
            ]
        )
        fig.update_layout(
            **base_layout(barmode="stack", xaxis=month_axis(months)),
            height=360,
        )
        return dcc.Graph(figure=fig, config=GRAPH_CONFIG)
