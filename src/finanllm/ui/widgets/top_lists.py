"""Compact top-5 tables for income and expenses."""

from typing import Literal

from dash.dash_table.DataTable import DataTable
from dash.development.base_component import Component

from finanllm.presentation.presenters import top_table
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.ui.figures import table_cell, table_header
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
        style_cell_conditional=[
            {
                "if": {"column_id": c.id},
                "textAlign": c.align,
                **({"fontVariantNumeric": "tabular-nums"} if c.kind == "money" else {}),
                **(
                    {"width": _WIDTHS[c.id], "minWidth": _WIDTHS[c.id], "maxWidth": _WIDTHS[c.id]}
                    if c.id in _WIDTHS
                    else {}
                ),
            }
            for c in model.columns
        ],
        tooltip_data=[{"description": row[1].display} for row in model.rows],
    )


@register
class TopIncome(Widget):
    id = "top_income"
    title = "Maiores receitas"
    size = "md"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        return _table(view, "income", theme)


@register
class TopExpenses(Widget):
    id = "top_expenses"
    title = "Maiores despesas"
    size = "md"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        return _table(view, "expense", theme)
