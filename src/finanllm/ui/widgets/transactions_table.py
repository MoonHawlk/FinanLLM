"""Sortable, paged table of the filtered transactions."""

from typing import Any

from dash.dash_table.DataTable import DataTable
from dash.development.base_component import Component

from finanllm.domain import Category
from finanllm.services import InsightsView
from finanllm.ui.theme import CRITICAL, FONT, GOOD, GRID, INK, TABLE_HEADER
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register

_MONEY: Any = {
    "locale": {"minus": "-", "symbol": ["R$ ", ""], "decimal": ",", "group": ".", "grouping": [3]},
    "specifier": "$,.2f",
}


@register
class TransactionsTable(Widget):
    id = "transactions_table"
    title = "Transações"
    size = "full"

    def render(self, view: InsightsView) -> Component:
        if not view.transactions:
            return empty_state()
        rows: Any = [
            {
                "date": tx.date.isoformat(),
                "description": tx.description,
                "category": (tx.category or Category.UNCATEGORIZED).value,
                "source": tx.source,
                "amount": float(tx.amount),  # float only at the DataTable boundary
            }
            for tx in sorted(view.transactions, key=lambda t: t.date, reverse=True)
        ]
        return DataTable(
            columns=[
                {"name": "Data", "id": "date"},
                {"name": "Descrição", "id": "description"},
                {"name": "Categoria", "id": "category"},
                {"name": "Fonte", "id": "source"},
                {"name": "Valor", "id": "amount", "type": "numeric", "format": _MONEY},
            ],
            data=rows,
            page_size=15,
            sort_action="native",
            id="transactions-datatable",
            # Keep the user's sort/page across stream ticks (the table is re-rendered each tick).
            persistence=True,
            persistence_type="session",
            persisted_props=["sort_by", "page_current"],
            style_header=TABLE_HEADER,
            style_cell={
                "fontFamily": FONT,
                "color": INK,
                "textAlign": "left",
                "padding": "8px 6px",
                "borderBottom": f"1px solid {GRID}",
            },
            style_cell_conditional=[
                {
                    "if": {"column_id": "amount"},
                    "textAlign": "right",
                    "fontVariantNumeric": "tabular-nums",
                }
            ],
            style_data_conditional=[
                {"if": {"column_id": "amount", "filter_query": "{amount} < 0"}, "color": CRITICAL},
                {"if": {"column_id": "amount", "filter_query": "{amount} > 0"}, "color": GOOD},
            ],
        )
