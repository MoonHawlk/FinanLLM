"""Dashboard configuration from `dashboard.toml`."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_WIDGETS = [
    "kpis",
    "monthly_trend",
    "expenses_by_category",
    "category_mix",
    "top_income",
    "top_expenses",
    "transactions_table",
    "live_feed",
]


@dataclass(frozen=True)
class DashboardConfig:
    title: str = "FinanLLM"
    widgets: list[str] = field(default_factory=lambda: list(DEFAULT_WIDGETS))
    refresh_ms: int = 5000
    theme: str = "light"


def load_dashboard_config(path: Path) -> DashboardConfig:
    """Load the config; a missing file yields the default widgets in their canonical order."""
    if not path.is_file():
        return DashboardConfig()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    defaults = DashboardConfig()
    return DashboardConfig(
        title=str(data.get("title", defaults.title)),
        widgets=[str(w) for w in data.get("widgets", defaults.widgets)],
        refresh_ms=int(data.get("refresh_ms", defaults.refresh_ms)),
        theme=str(data.get("theme", defaults.theme)),
    )
