"""Compact top-5 tables for income and expenses."""

from typing import Literal

from dash.dash_table.DataTable import DataTable
from dash.development.base_component import Component

from finanllm.presentation.copy import TITLES
from finanllm.presentation.presenters import top_table
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.ui.figures import column_styles, table_cell, table_header
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register

_WIDTHS = {"date": "100px", "amount": "130px"}


def _table(view: InsightsView, kind: Literal["income", "expense"], theme: Theme) -> Component:
    model = top_table(view, kind)
    if model.is_empty:
        return empty_state()
    return DataTable(
        columns=[{"name": c.name, "id": c.id} for c in model.columns],
        data=[
            {c.id: cell.display for c, cell in zip(model.columns, row, strict=True)}
            for row in model.rows
        ],
        style_header=table_header(theme),
        style_cell=table_cell(
            theme, overflow="hidden", textOverflow="ellipsis", maxWidth=0, fontSize="14px"
        ),
        # Monochrome by design (dataviz spec): each list is already one sign, so the money
        # cells' sign role would add no information here.
        style_cell_conditional=column_styles(model.columns, _WIDTHS),
        tooltip_data=[{"description": row[1].display} for row in model.rows],
    )


@register
class TopIncome(Widget):
    id = "top_income"
    title = TITLES["top_income"]
    size = "md"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        return _table(view, "income", theme)


@register
class TopExpenses(Widget):
    id = "top_expenses"
    title = TITLES["top_expenses"]
    size = "md"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        return _table(view, "expense", theme)
