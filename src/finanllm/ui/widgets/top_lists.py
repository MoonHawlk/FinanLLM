"""Compact top-5 tables for income and expenses."""

from dash.dash_table.DataTable import DataTable
from dash.development.base_component import Component

from finanllm.domain import Transaction
from finanllm.services import InsightsView
from finanllm.ui.formatting import brl
from finanllm.ui.theme import FONT, INK
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register


def _table(txs: list[Transaction]) -> Component:
    return DataTable(
        columns=[
            {"name": "Data", "id": "date"},
            {"name": "Descrição", "id": "description"},
            {"name": "Valor", "id": "amount"},
        ],
        data=[
            {
                "date": tx.date.strftime("%d/%m/%Y"),
                "description": tx.description,
                "amount": brl(tx.amount),
            }
            for tx in txs
        ],
        style_header={"fontWeight": "600", "backgroundColor": "#ffffff", "color": "#666666"},
        style_cell={
            "fontFamily": FONT,
            "color": INK,
            "textAlign": "left",
            "overflow": "hidden",
            "textOverflow": "ellipsis",
            "maxWidth": 0,
            "fontSize": "14px",
            "padding": "8px 6px",
        },
        style_cell_conditional=[
            {
                "if": {"column_id": "date"},
                "width": "100px",
                "minWidth": "100px",
                "maxWidth": "100px",
            },
            {
                "if": {"column_id": "amount"},
                "textAlign": "right",
                "fontVariantNumeric": "tabular-nums",
                "width": "130px",
                "minWidth": "130px",
                "maxWidth": "130px",
            },
        ],
        tooltip_data=[{"description": tx.description} for tx in txs],
    )


@register
class TopIncome(Widget):
    id = "top_income"
    title = "Maiores receitas"
    size = "md"

    def render(self, view: InsightsView) -> Component:
        return _table(view.top_income) if view.top_income else empty_state()


@register
class TopExpenses(Widget):
    id = "top_expenses"
    title = "Maiores despesas"
    size = "md"

    def render(self, view: InsightsView) -> Component:
        return _table(view.top_expenses) if view.top_expenses else empty_state()
