"""Dashboard configuration from `dashboard.toml`."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from finanllm.ui.widgets import available_widgets


@dataclass(frozen=True)
class DashboardConfig:
    title: str = "FinanLLM"
    widgets: list[str] = field(default_factory=available_widgets)
    refresh_ms: int = 5000


def load_dashboard_config(path: Path) -> DashboardConfig:
    """Load the config; a missing file yields defaults with every registered widget."""
    if not path.is_file():
        return DashboardConfig()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    defaults = DashboardConfig()
    return DashboardConfig(
        title=str(data.get("title", defaults.title)),
        widgets=[str(w) for w in data.get("widgets", defaults.widgets)],
        refresh_ms=int(data.get("refresh_ms", defaults.refresh_ms)),
    )
