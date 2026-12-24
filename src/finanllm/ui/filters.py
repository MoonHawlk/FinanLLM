"""Filter bar and the mapping from its raw values to a `TransactionFilter`."""

from collections.abc import Sequence
from typing import Any

from dash import dcc, html
from dash.development.base_component import Component

from finanllm.domain import Category, TransactionFilter
from finanllm.services import InsightsView

# Filters live in the shared shell and persist for the browser session, so they survive
# navigation between pages and reloads.
_PERSIST: dict[str, Any] = {"persistence": True, "persistence_type": "session"}

START = "filter-start"
END = "filter-end"
CATEGORIES = "filter-categories"
SOURCES = "filter-sources"
TEXT = "filter-text"


def build_filter(
    start: str | None,
    end: str | None,
    categories: Sequence[str] | None,
    sources: Sequence[str] | None,
    text: str | None,
) -> TransactionFilter:
    """Turn raw component values into a filter; empty selections mean 'no restriction'."""
    known = {c.value: c for c in Category}
    chosen = frozenset(known[c] for c in categories or () if c in known)
    return TransactionFilter(
        start_month=start or None,
        end_month=end or None,
        categories=chosen or None,
        sources=frozenset(sources) if sources else None,
        text=(text or "").strip() or None,
    )


def _field(label: str, control: Component) -> Component:
    return html.Div([html.Label(label, className="filter-label"), control], className="filter")


def filter_bar(options: InsightsView) -> Component:
    """One row: month range, categories, sources, free text."""
    months = [{"label": m, "value": m} for m in options.available_months]
    return html.Div(
        [
            _field("Mês inicial", dcc.Dropdown(months, id=START, placeholder="Todos", **_PERSIST)),
            _field("Mês final", dcc.Dropdown(months, id=END, placeholder="Todos", **_PERSIST)),
            _field(
                "Categorias",
                dcc.Dropdown(
                    [c.value for c in options.available_categories],
                    id=CATEGORIES,
                    multi=True,
                    placeholder="Todas",
                    **_PERSIST,
                ),
            ),
            _field(
                "Fontes",
                dcc.Dropdown(
                    options.available_sources,
                    id=SOURCES,
                    multi=True,
                    placeholder="Todas",
                    **_PERSIST,
                ),
            ),
            _field(
                "Buscar descrição",
                dcc.Input(
                    id=TEXT,
                    type="text",
                    debounce=True,
                    placeholder="Ex.: mercado",
                    className="text-input",
                    **_PERSIST,
                ),
            ),
        ],
        className="filter-bar",
    )
