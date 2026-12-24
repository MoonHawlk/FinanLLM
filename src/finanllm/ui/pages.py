"""Routing: pages with their widget instances, path lookup, navigation and the 404 page."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from dash import dcc, html
from dash.development.base_component import Component

from finanllm.presentation import copy
from finanllm.ui.config import PageConfig
from finanllm.ui.widgets import Widget, get_widgets
from finanllm.ui.widgets.base import SPANS


@dataclass(frozen=True)
class Page:
    """A configured page with its own widget instances."""

    id: str
    title: str
    path: str
    widgets: list[Widget]
    sizes: dict[str, str]


def build_pages(configs: Sequence[PageConfig], *, streaming: bool, redact_pii: bool) -> list[Page]:
    """Resolve widget ids (unknown -> ValueError) and bind deployment facts to each widget."""
    pages = []
    for cfg in configs:
        widgets = get_widgets(cfg.widgets)
        for w in widgets:
            w.bind(streaming=streaming, redact_pii=redact_pii)
        pages.append(Page(cfg.id, cfg.title, cfg.path, widgets, cfg.sizes))
    return pages


def normalize_path(pathname: str | None) -> str:
    """`None`/empty -> `/`; a trailing slash is ignored."""
    if not pathname:
        return "/"
    return pathname.rstrip("/") or "/"


def find_page(pages: Sequence[Page], pathname: str | None) -> Page | None:
    path = normalize_path(pathname)
    return next((p for p in pages if p.path == path), None)


def nav_links(pages: Sequence[Page], pathname: str | None) -> list[Component]:
    """One list item per page; the current one carries `aria-current="page"` and `nav-active`.

    `dcc.Link` (client-side navigation, no reload) accepts no `aria-*` props, so the marker
    sits on its `<li>` wrapper.
    """
    current = find_page(pages, pathname)
    active: dict[str, Any] = {"aria-current": "page"}
    return [
        html.Li(
            dcc.Link(p.title, href=p.path, className="nav-link"),
            className="nav-item nav-active" if p is current else "nav-item",
            **(active if p is current else {}),
        )
        for p in pages
    ]


def card(widget: Widget, body: Component, size: str | None = None) -> Component:
    span = SPANS[size or widget.size]
    return html.Section(
        [html.H3(widget.title, className="card-title"), html.Div(body, className="card-body")],
        id=f"widget-{widget.id}",
        className=f"card span-{span}",
    )


def has_live_widget(page: Page) -> bool:
    return any(w.live for w in page.widgets)


def not_found(pages: Sequence[Page]) -> list[Component]:
    """The 404 content: a message and a link to every page."""
    return [
        html.Section(
            [
                html.H3(copy.NOT_FOUND_TITLE, className="card-title"),
                html.P(copy.NOT_FOUND_HINT),
                html.Ul(
                    [html.Li(dcc.Link(p.title, href=p.path)) for p in pages],
                    className="not-found-links",
                ),
            ],
            id="page-not-found",
            className="card span-12",
        )
    ]
