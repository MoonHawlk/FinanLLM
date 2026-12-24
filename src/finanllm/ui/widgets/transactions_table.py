"""Sortable, paged table of the filtered transactions."""

from typing import Any

from dash.dash_table.DataTable import DataTable
from dash.development.base_component import Component

from finanllm.presentation.copy import TITLES
from finanllm.presentation.presenters import transactions_table
from finanllm.presentation.tokens import Theme
from finanllm.presentation.viewmodels import Cell, Column
from finanllm.services import InsightsView
from finanllm.ui.figures import column_styles, sign_styles, table_cell, table_header
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register

# Sortable tables show ISO dates (see the format policy); the header says so.
_DATE_HEADER = "Data (AAAA-MM-DD)"
# Numeric money column keeps native sort; this d3 locale mirrors `policies.brl` (R$ 1.234,56).
_MONEY: Any = {
    "locale": {"minus": "-", "symbol": ["R$ ", ""], "decimal": ",", "group": ".", "grouping": [3]},
    "specifier": "$,.2f",
}


def _raw(column: Column, cell: Cell) -> Any:
    """Sortable raw values: ISO dates and float amounts (float only at the DataTable boundary)."""
    if column.kind == "money":
        return float(cell.value)  # type: ignore[arg-type]
    if column.kind == "date":
        return cell.value.isoformat()  # type: ignore[union-attr]
    return cell.display


@register
class TransactionsTable(Widget):
    id = "transactions_table"
    title = TITLES["transactions_table"]
    size = "full"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        model = transactions_table(view)
        if model.is_empty:
            return empty_state()
        columns: Any = [
            {"name": c.name, "id": c.id, "type": "numeric", "format": _MONEY}
            if c.kind == "money"
            else {"name": _DATE_HEADER if c.kind == "date" else c.name, "id": c.id}
            for c in model.columns
        ]
        rows: Any = [
            {c.id: _raw(c, cell) for c, cell in zip(model.columns, row, strict=True)}
            for row in model.rows
        ]
        return DataTable(
            columns=columns,
            data=rows,
            page_size=15,
            sort_action="native",
            id="transactions-datatable",
            # Keep the user's sort/page across re-renders (navigation, filter or theme change).
            persistence=True,
            persistence_type="session",
            persisted_props=["sort_by", "page_current"],
            style_header=table_header(theme),
            style_cell=table_cell(theme),
            style_cell_conditional=column_styles(model.columns),
            # Native sort reorders rows client-side, so the per-cell roles are expressed as
            # sign queries built from the same `SIGN_ROLES` policy (the amount also shows a sign).
            style_data_conditional=sign_styles(model.columns, theme),
        )
