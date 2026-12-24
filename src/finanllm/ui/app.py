"""Dash app factory: shell (header, nav, filters), routed pages, one central callback.

Every bundled theme is injected as CSS custom properties (`theme_css`), scoped by
`<html data-theme="...">`; `assets/style.css` uses only `var(--role)`, and widgets receive
the theme chosen in the browser (a `dcc.Store`) for Plotly/DataTable colors.
"""

import csv
import datetime
import io
import ipaddress
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from dash import Dash, Input, Output, State, dcc, html, no_update
from dash import ctx as dash_ctx
from dash.dcc import send_bytes, send_string  # type: ignore[attr-defined]
from dash.development.base_component import Component
from dash.exceptions import MissingCallbackContextException
from flask import Response, request

from finanllm.bootstrap import AppContext
from finanllm.config import STREAM_SOURCES
from finanllm.errors import MissingExtraError
from finanllm.presentation import copy
from finanllm.presentation.tokens import Theme, available_themes, load_theme, theme_css
from finanllm.reports import build_report_pdf
from finanllm.ui import filters as f
from finanllm.ui.config import DashboardConfig, normalize_path, validate_pages
from finanllm.ui.pages import (
    Page,
    build_pages,
    card,
    find_page,
    has_live_widget,
    nav_links,
    not_found,
)
from finanllm.ui.widgets.classifier_demo import (
    BUTTON_ID,
    INPUT_ID,
    RESULT_ID,
    STORE_ID,
    render_result,
)
from finanllm.ui.widgets.report_preview import DOWNLOAD_BUTTON_ID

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
# RFC 3986 host (reg-name, IPv4 or bracketed IP literal) and an optional numeric port; the same
# grammar Starlette's TrustedHostMiddleware parses for the API.
_HOST_RE = re.compile(
    r"^(?P<host>[a-z0-9._~%!$&'()*+,;=-]+|\[(?:(?P<ipv6>[a-f0-9]*:[a-f0-9.:]+)|"
    r"(?-i:v)[a-f0-9]+\.[a-z0-9._~!$&'()*+,;=:-]+)\])(?::(?P<port>[0-9]+))?$",
    re.IGNORECASE,
)


def host_allowed(header: str | None, allowed_hosts: Sequence[str]) -> bool:
    """Whether a Host header names an allowed host (DNS-rebinding guard for the dashboard).

    Same rules as Starlette's TrustedHostMiddleware on the API: the port is ignored, the match
    is case-insensitive, `*` allows any host, `*.example.com` allows its subdomains (any
    other wildcard matches nothing; Starlette refuses it at startup), and IPv6
    literals keep their brackets (`[::1]`). A missing or malformed header is refused.
    """
    patterns = [p.lower() for p in allowed_hosts]
    if "*" in patterns:
        return True
    match = _HOST_RE.fullmatch(header or "")
    if match is None:
        return False
    if match["ipv6"] is not None:
        try:
            ipaddress.IPv6Address(match["ipv6"])
        except ValueError:
            return False
    host = match["host"].lower()
    return any(host == p or (p.startswith("*.") and host.endswith(p[1:])) for p in patterns)


def resolve_theme(value: object, fallback: Theme) -> Theme:
    """The theme named by the browser's store; anything unknown falls back to the config theme."""
    if isinstance(value, str) and value in available_themes():
        return load_theme(value)
    return fallback


def switchable_themes() -> list[str]:
    """Themes offered in the switch: the labelled ones first, then any other TOML (not hidden)."""
    names = available_themes()
    return [t for t in copy.THEME_LABELS if t in names] + [
        t for t in names if t not in copy.THEME_LABELS and t not in copy.HIDDEN_THEMES
    ]


def theme_label(name: str) -> str:
    return copy.THEME_LABELS.get(name, name.capitalize())


def _triggered_id() -> str | None:
    """The id of the component that fired the running callback (None outside a callback)."""
    try:
        return str(dash_ctx.triggered_id) if dash_ctx.triggered_id is not None else None
    except MissingCallbackContextException:  # no request context (direct calls, e.g. tests)
        return None


def rendered_key(
    pathname: str | None,
    start: str | None,
    end: str | None,
    categories: Sequence[str] | None,
    sources: Sequence[str] | None,
    text: str | None,
    theme_name: str | None,
) -> str:
    """What a render shows: (path, filters, theme), normalised so equal views compare equal."""
    return json.dumps(
        [
            normalize_path(pathname),
            start,
            end,
            sorted(categories or []),
            sorted(sources or []),
            (text or "").strip(),
            theme_name,
        ]
    )


def make_update_callback(
    ctx: AppContext,
    pages: Sequence[Page],
    fallback: Theme,
    triggered: Callable[[], str | None] = _triggered_id,
) -> Callable[..., tuple[Any, Any]]:
    """The central callback: (pathname, filters, theme[, tick], rendered) -> (cards, key).

    `rendered` is the `rendered-key` store: the key of what `page-content` currently shows.
    A stream tick skips (`no_update`) only when the page has no live widget AND the rendered
    key matches the request, so static pages (and the classifier's textarea focus) are left
    alone. The skip never depends on the trigger alone: a tick may replace an in-flight
    navigation or filter request (Dash drops the older response), and that tick must render.
    """

    def update(
        pathname: str | None,
        start: str | None,
        end: str | None,
        categories: Sequence[str] | None,
        sources: Sequence[str] | None,
        text: str | None,
        theme_name: str | None = None,
        *extra: Any,
    ) -> tuple[Any, Any]:
        rendered = extra[-1] if extra else None  # the State comes last, after the tick
        key = rendered_key(pathname, start, end, categories, sources, text, theme_name)
        page = find_page(pages, pathname)
        static = page is None or not has_live_widget(page)
        if triggered() == "refresh" and static and rendered == key:
            return no_update, no_update
        if page is None:
            return not_found(pages), key
        theme = resolve_theme(theme_name, fallback)
        view = ctx.insights.view(f.build_filter(start, end, categories, sources, text))
        cards = [card(w, w.render(view, theme), page.sizes.get(w.id)) for w in page.widgets]
        return cards, key

    return update


def make_nav_callback(pages: Sequence[Page]) -> Callable[[str | None], list[Component]]:
    """Marks the active page link (kept separate so the central callback stays about data)."""

    def nav(pathname: str | None) -> list[Component]:
        return nav_links(pages, pathname)

    return nav


def make_classify_callback(
    ctx: AppContext,
) -> Callable[[int | None, str | None], dict[str, Any] | Any]:
    """Classifier demo: button -> stored result (documented exception to the central callback).

    Demo inputs go through the same service as real transactions, so they share (and warm)
    the prediction cache.
    """

    def classify(clicks: int | None, text: str | None) -> dict[str, Any] | Any:
        if not clicks:  # only an explicit click may send text to the model
            return no_update
        text = (text or "").strip()[: copy.CLASSIFIER_MAX_CHARS]
        if not text:
            return None
        service = ctx.classification
        cached = service.is_cached(text)
        (prediction,) = service.classify_descriptions([text])
        return {
            "sent": service.prepare_for_llm(text),
            "cached": cached,
            "category": prediction.category.value,
            "confidence": prediction.confidence,
        }

    return classify


def make_result_callback() -> Callable[[dict[str, Any] | None], Component]:
    """Paints the stored classification into the panel (also after a page re-render)."""

    def show(data: dict[str, Any] | None) -> Component:
        return render_result(data)

    return show


def _safe_cell(value: str) -> str:
    """Neutralise spreadsheet formula injection in exported text."""
    return f"'{value}" if value.startswith(_FORMULA_CHARS) else value


def make_export_callback(ctx: AppContext) -> Callable[..., dict[str, Any] | Any]:
    """CSV export of the filtered transactions (button -> download; no click, no download)."""

    def export(
        clicks: int | None,
        start: str | None,
        end: str | None,
        categories: Sequence[str] | None,
        sources: Sequence[str] | None,
        text: str | None,
    ) -> dict[str, Any] | Any:
        if not clicks:
            return no_update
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


def make_report_callback(
    ctx: AppContext, today: Callable[[], datetime.date] = datetime.date.today
) -> Callable[..., dict[str, Any] | Any]:
    """PDF executive report of the filtered view, rendered with the print theme.

    The button is inserted by the page render, so Dash fires this callback on every render of
    the Relatório page (`prevent_initial_call` does not cover it): only a real click downloads.
    """

    def report(
        clicks: int | None,
        start: str | None,
        end: str | None,
        categories: Sequence[str] | None,
        sources: Sequence[str] | None,
        text: str | None,
    ) -> dict[str, Any] | Any:
        if not clicks:
            return no_update
        flt = f.build_filter(start, end, categories, sources, text)
        try:
            content = build_report_pdf(ctx.insights.view(flt), flt)
        except MissingExtraError:
            return no_update  # the `pdf` extra is missing; the API route reports it as 501
        return send_bytes(content, f"finanllm-relatorio-{today().isoformat()}.pdf")

    return report


def _early_theme_script(names: Sequence[str]) -> str:
    """Applies the stored theme before first paint (no flash). `theme` is the Store's key."""
    return (
        "<script>(function(){try{var t=JSON.parse(localStorage.getItem('theme'));"
        "if(" + json.dumps(list(names)) + ".indexOf(t)>-1)"
        "document.documentElement.dataset.theme=t;}catch(e){}})();</script>\n"
    )


def index_string(default: Theme) -> str:
    """Dash's default page with every theme's custom properties and `data-theme` on `<html>`.

    All themes are injected, each scoped by `:root[data-theme="<name>"]`, so the theme switch
    only changes the attribute (no reload, no new CSS).
    """
    names = available_themes()
    css = "".join(theme_css(load_theme(name)) for name in names)
    # Concatenation, not str.format: CSS braces would collide with format fields.
    return (
        '<!DOCTYPE html>\n<html data-theme="' + default.name + '">\n<head>\n'
        "{%metas%}\n<title>{%title%}</title>\n{%favicon%}\n"
        "<style>\n" + css + "</style>\n" + _early_theme_script(names) + "{%css%}\n</head>\n<body>\n"
        "{%app_entry%}\n<footer>\n{%config%}\n{%scripts%}\n{%renderer%}\n</footer>\n"
        "</body>\n</html>\n"
    )


_THEME_JS = """
function(value) {
    if (!value) { return window.dash_clientside.no_update; }
    document.documentElement.dataset.theme = value;
    return value;
}
"""


def create_dash_app(ctx: AppContext, config: DashboardConfig) -> Dash:
    """Build the app. Unknown widget id or theme name -> ValueError.

    Callbacks (the architecture rule is one central callback; the rest are documented
    exceptions):

    - central: `update` renders the cards of the current page from (pathname, filters, theme
      [, interval]); every widget is a pure function of the view and the theme;
    - exception 1: CSV export (button -> download of the filtered rows);
    - exception 2: classifier demo (button -> `classifier-store`, then store -> result panel);
    - exception 3: clientside theme switch (radio -> `theme` store + `<html data-theme>`),
      presentation-only, no server round trip;
    - exception 4: PDF report (button -> download of the filtered executive report);
    - navigation: a tiny callback marks the active nav link from the pathname.
    """
    fallback = load_theme(config.theme)
    validate_pages(config.pages)
    streaming = ctx.settings.source in STREAM_SOURCES
    pages = build_pages(config.pages, streaming=streaming, redact_pii=ctx.settings.redact_pii)
    switchable = switchable_themes()

    app = Dash(
        __name__,
        assets_folder=str(_ASSETS),
        title=config.title,
        update_title=None,
        # Widgets (and the classifier/report controls inside them) are rendered per page.
        suppress_callback_exceptions=True,
    )
    app.index_string = index_string(fallback)

    allowed_hosts = list(ctx.settings.allowed_hosts)

    def check_host() -> Response | None:
        # Every route (pages, callbacks, assets) is guarded, like TrustedHostMiddleware on the API.
        if host_allowed(request.headers.get("Host"), allowed_hosts):
            return None
        return Response("Invalid host header", status=400, mimetype="text/plain")

    app.server.before_request(check_host)

    # In stream mode only pages with a live widget (kpis, live_feed) re-render on ticks; the
    # other pages refresh on navigation, filter or theme change.
    def layout() -> Component:
        # Evaluated per page load, so filter options include data ingested since startup.
        # Limitation: options do not refresh on interval ticks, only on reload.
        options = ctx.insights.view()
        nav_attrs: dict[str, Any] = {"aria-label": copy.NAV_LABEL}
        return html.Div(
            [
                dcc.Location(id="url", refresh=False),
                dcc.Store(id="theme", storage_type="local", data=config.theme),
                dcc.Store(id=STORE_ID, storage_type="session"),
                # Key of what `page-content` shows (memory: empty again after a reload).
                dcc.Store(id="rendered-key", storage_type="memory"),
                html.Header(
                    [
                        html.H1(config.title, className="app-title"),
                        html.Div(
                            [
                                html.Div(
                                    [
                                        html.Span(
                                            copy.THEME_SWITCH_LABEL, className="filter-label"
                                        ),
                                        dcc.RadioItems(
                                            id="theme-switch",
                                            options=[
                                                {"label": theme_label(t), "value": t}
                                                for t in switchable
                                            ],
                                            value=config.theme,
                                            inline=True,
                                            className="theme-switch",
                                            persistence=True,
                                            persistence_type="local",
                                        ),
                                    ],
                                    className="theme-switch-group",
                                ),
                                html.Button(
                                    copy.EXPORT_CSV_LABEL, id="export-button", className="button"
                                ),
                            ],
                            className="header-actions",
                        ),
                    ],
                    className="app-header",
                ),
                html.Nav(html.Ul(nav_links(pages, None), id="nav", className="nav"), **nav_attrs),
                f.filter_bar(options),
                html.Main(id="page-content", className="grid"),
                dcc.Download(id="export-download"),
                dcc.Download(id="report-download"),
                *([dcc.Interval(id="refresh", interval=config.refresh_ms)] if streaming else []),
            ],
            className="page",
        )

    app.layout = layout

    inputs = [Input("url", "pathname"), *_FILTER_INPUTS, Input("theme", "data")]
    if streaming:
        inputs.append(Input("refresh", "n_intervals"))
    app.callback(
        [Output("page-content", "children"), Output("rendered-key", "data")],
        inputs,
        State("rendered-key", "data"),
    )(make_update_callback(ctx, pages, fallback))
    app.callback(Output("nav", "children"), Input("url", "pathname"))(make_nav_callback(pages))
    app.clientside_callback(_THEME_JS, Output("theme", "data"), Input("theme-switch", "value"))
    app.callback(
        Output("export-download", "data"),
        Input("export-button", "n_clicks"),
        *_FILTER_STATES,
        prevent_initial_call=True,
    )(make_export_callback(ctx))
    # prevent_initial_call does not cover inputs inserted by the page render (the report and
    # classifier buttons); those callbacks guard on n_clicks themselves.
    app.callback(
        Output("report-download", "data"),
        Input(DOWNLOAD_BUTTON_ID, "n_clicks"),
        *_FILTER_STATES,
        prevent_initial_call=True,
    )(make_report_callback(ctx))
    app.callback(
        Output(STORE_ID, "data"),
        Input(BUTTON_ID, "n_clicks"),
        State(INPUT_ID, "value"),
        prevent_initial_call=True,
    )(make_classify_callback(ctx))
    app.callback(Output(RESULT_ID, "children"), Input(STORE_ID, "data"))(make_result_callback())
    return app
