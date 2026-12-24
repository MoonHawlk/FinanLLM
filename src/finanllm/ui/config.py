"""Dashboard configuration from `dashboard.toml`: title, theme, refresh and pages."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from finanllm.presentation.copy import PAGE_TITLES
from finanllm.ui.widgets import available_widgets
from finanllm.ui.widgets.base import SPANS

# Shortest stream refresh interval: anything faster only hammers the server.
MIN_REFRESH_MS = 500


def normalize_path(pathname: str | None) -> str:
    """`None`/empty -> `/`; a trailing slash is ignored."""
    if not pathname:
        return "/"
    return pathname.rstrip("/") or "/"


@dataclass(frozen=True)
class PageConfig:
    """One dashboard page: a route and the ordered widget ids it shows."""

    id: str
    title: str
    path: str
    widgets: list[str]
    # Optional per-widget size overrides (`sm`/`md`/`lg`/`full`) so a page fills its rows.
    sizes: dict[str, str] = field(default_factory=dict)


def _page(
    page_id: str, path: str, widgets: list[str], sizes: dict[str, str] | None = None
) -> PageConfig:
    return PageConfig(page_id, PAGE_TITLES[page_id], path, widgets, sizes or {})


def default_pages() -> list[PageConfig]:
    return [
        _page("overview", "/", ["kpis", "monthly_trend"], {"monthly_trend": "full"}),
        _page(
            "categories",
            "/categorias",
            ["expenses_by_category", "category_mix"],
            {"expenses_by_category": "full"},
        ),
        _page(
            "transactions",
            "/transacoes",
            ["top_income", "top_expenses", "transactions_table"],
        ),
        _page("live", "/ao-vivo", ["live_feed", "kpis"]),
        _page("classifier", "/classificador", ["classifier_demo"]),
        _page("report", "/relatorio", ["report_preview"]),
    ]


@dataclass(frozen=True)
class DashboardConfig:
    title: str = "FinanLLM"
    pages: list[PageConfig] = field(default_factory=default_pages)
    refresh_ms: int = 5000
    theme: str = "light"


def validate_pages(pages: list[PageConfig]) -> None:
    """Fail fast: at least one page, unique ids and paths, normalised paths (no trailing
    slash), known widget ids, each at most once per page."""
    if not pages:
        raise ValueError("The dashboard needs at least one page")
    known = set(available_widgets())
    for key in ("id", "path"):
        values = [getattr(p, key) for p in pages]
        dupes = sorted({v for v in values if values.count(v) > 1})
        if dupes:
            raise ValueError(f"Duplicate page {key}(s): {', '.join(dupes)}")
    for page in pages:
        if not page.path.startswith("/"):
            raise ValueError(f"Page {page.id!r}: path {page.path!r} must start with '/'")
        if normalize_path(page.path) != page.path:
            raise ValueError(
                f"Page {page.id!r}: path {page.path!r} must not end with a trailing slash; "
                f"use {normalize_path(page.path)!r}"
            )
        twice = sorted({w for w in page.widgets if page.widgets.count(w) > 1})
        if twice:
            raise ValueError(f"Page {page.id!r}: widget id(s) {twice} listed twice")
        for widget_id, size in page.sizes.items():
            if widget_id not in page.widgets or size not in SPANS:
                raise ValueError(
                    f"Page {page.id!r}: bad size override {widget_id!r}={size!r}; "
                    f"sizes: {', '.join(SPANS)}"
                )
        unknown = [w for w in page.widgets if w not in known]
        if unknown:
            raise ValueError(
                f"Page {page.id!r}: unknown widget id(s) {unknown}; "
                f"available: {', '.join(available_widgets())}"
            )


def _default_title(page_id: str) -> str:
    if page_id not in PAGE_TITLES:
        raise ValueError(
            f"Page {page_id!r} has no title and no default (known: {list(PAGE_TITLES)})"
        )
    return PAGE_TITLES[page_id]


def _pages_from(data: dict[str, Any]) -> list[PageConfig]:
    if "pages" in data:
        return [
            PageConfig(
                id=str(p["id"]),
                title=str(p["title"]) if "title" in p else _default_title(str(p["id"])),
                path=str(p["path"]),
                widgets=[str(w) for w in p["widgets"]],
                sizes={str(k): str(v) for k, v in p.get("sizes", {}).items()},
            )
            for p in data["pages"]
        ]
    if "widgets" in data:  # legacy: one flat widget list becomes the single page "/"
        return [
            PageConfig("overview", PAGE_TITLES["overview"], "/", [str(w) for w in data["widgets"]])
        ]
    return default_pages()


def load_dashboard_config(path: Path) -> DashboardConfig:
    """Load the config; a missing file yields the default pages."""
    if not path.is_file():
        return DashboardConfig()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    defaults = DashboardConfig()
    pages = _pages_from(data)
    validate_pages(pages)
    refresh_ms = int(data.get("refresh_ms", defaults.refresh_ms))
    if refresh_ms < MIN_REFRESH_MS:
        raise ValueError(f"refresh_ms must be at least {MIN_REFRESH_MS} (got {refresh_ms})")
    return DashboardConfig(
        title=str(data.get("title", defaults.title)),
        pages=pages,
        refresh_ms=refresh_ms,
        theme=str(data.get("theme", defaults.theme)),
    )
