"""Dash app factory: header, filter bar, widget grid, one central callback.

The configured theme is injected as CSS custom properties (`theme_css`) on
`<html data-theme="...">`; `assets/style.css` uses only `var(--role)`, and widgets receive
the same `Theme` for Plotly/DataTable colors.
"""

import csv
import io
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from dash import Dash, Input, Output, State, dcc, html
from dash.dcc import send_string  # type: ignore[attr-defined]
from dash.development.base_component import Component

from finanllm.bootstrap import AppContext
from finanllm.config import STREAM_SOURCES
from finanllm.presentation.tokens import Theme, load_theme, theme_css
from finanllm.ui import filters as f
from finanllm.ui.config import DashboardConfig
from finanllm.ui.widgets import Widget, get_widgets
from finanllm.ui.widgets.base import SPANS

_ASSETS = Path(__file__).parent / "assets"
_FILTER_INPUTS = [
    Input(f.START, "value"),
    Input(f.END, "value"),
    Input(f.CATEGORIES, "value"),
    Input(f.SOURCES, "value"),
    Input(f.TEXT, "value"),
]
_FILTER_STATES = [State(i.component_id, i.component_property) for i in _FILTER_INPUTS]
_FORMULA_CHARS = ("=", "+", "-", "@", "\t", "\r")


def make_update_callback(
    ctx: AppContext, widgets: Sequence[Widget], theme: Theme
) -> Callable[..., list[Component]]:
    """The central callback: filters (+ interval tick) -> one rendered child per widget."""

    def update(
        start: str | None,
        end: str | None,
        categories: Sequence[str] | None,
        sources: Sequence[str] | None,
        text: str | None,
        _tick: int | None = None,
    ) -> list[Component]:
        view = ctx.insights.view(f.build_filter(start, end, categories, sources, text))
        return [w.render(view, theme) for w in widgets]

    return update


def _safe_cell(value: str) -> str:
    """Neutralise spreadsheet formula injection in exported text."""
    return f"'{value}" if value.startswith(_FORMULA_CHARS) else value


def make_export_callback(ctx: AppContext) -> Callable[..., dict[str, Any]]:
    """CSV export of the filtered transactions (the single non-central callback)."""

    def export(
        _clicks: int | None,
        start: str | None,
        end: str | None,
        categories: Sequence[str] | None,
        sources: Sequence[str] | None,
        text: str | None,
    ) -> dict[str, Any]:
        view = ctx.insights.view(f.build_filter(start, end, categories, sources, text))
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(["date", "amount", "description", "category", "source"])
        for tx in view.transactions:
            writer.writerow(
                [
                    tx.date.isoformat(),
                    str(tx.amount),
                    _safe_cell(tx.description),
                    tx.category.value if tx.category else "",
                    _safe_cell(tx.source),
                ]
            )
        return send_string(buffer.getvalue(), "transacoes_filtradas.csv")

    return export


def index_string(theme: Theme) -> str:
    """Dash's default page with the theme's custom properties and `data-theme` on `<html>`."""
    # Concatenation, not str.format: CSS braces would collide with format fields.
    return (
        '<!DOCTYPE html>\n<html data-theme="' + theme.name + '">\n<head>\n'
        "{%metas%}\n<title>{%title%}</title>\n{%favicon%}\n"
        "<style>\n" + theme_css(theme) + "</style>\n{%css%}\n</head>\n<body>\n"
        "{%app_entry%}\n<footer>\n{%config%}\n{%scripts%}\n{%renderer%}\n</footer>\n"
        "</body>\n</html>\n"
    )


def _card(widget: Widget) -> Component:
    return html.Section(
        [
            html.H3(widget.title, className="card-title"),
            html.Div(id=f"widget-{widget.id}", className="card-body"),
        ],
        className=f"card span-{SPANS[widget.size]}",
    )


def create_dash_app(ctx: AppContext, config: DashboardConfig) -> Dash:
    """Build the app. Unknown widget id or theme name -> ValueError."""
    theme = load_theme(config.theme)
    widgets = get_widgets(config.widgets)
    streaming = ctx.settings.source in STREAM_SOURCES
    for w in widgets:
        w.bind(streaming=streaming)

    app = Dash(
        __name__,
        assets_folder=str(_ASSETS),
        title=config.title,
        update_title=None,
    )
    app.index_string = index_string(theme)

    # Stream mode re-renders every widget on each tick; the transactions table keeps the
    # user's sort/page via persistence, but the full payload is still resent (known cost).
    def layout() -> Component:
        # Evaluated per page load, so filter options include data ingested since startup.
        # Limitation: options do not refresh on interval ticks, only on reload.
        options = ctx.insights.view()
        return html.Div(
            [
                html.Header(
                    [
                        html.H1(config.title, className="app-title"),
                        html.Button("Exportar CSV", id="export-button", className="button"),
                    ],
                    className="app-header",
                ),
                f.filter_bar(options),
                html.Main([_card(w) for w in widgets], className="grid"),
                dcc.Download(id="export-download"),
                *([dcc.Interval(id="refresh", interval=config.refresh_ms)] if streaming else []),
            ],
            className="page",
        )

    app.layout = layout

    inputs = list(_FILTER_INPUTS)
    if streaming:
        inputs.append(Input("refresh", "n_intervals"))
    app.callback([Output(f"widget-{w.id}", "children") for w in widgets], inputs)(
        make_update_callback(ctx, widgets, theme)
    )
    app.callback(
        Output("export-download", "data"),
        Input("export-button", "n_clicks"),
        *_FILTER_STATES,
        prevent_initial_call=True,
    )(make_export_callback(ctx))
    return app
