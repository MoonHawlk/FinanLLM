from decimal import Decimal
from pathlib import Path

import pytest

from finanllm.ui.config import DashboardConfig, load_dashboard_config
from finanllm.ui.formatting import brl, pct
from finanllm.ui.widgets import available_widgets, get_widgets

DEFAULT_ORDER = [
    "kpis",
    "monthly_trend",
    "expenses_by_category",
    "category_mix",
    "top_income",
    "top_expenses",
    "transactions_table",
    "live_feed",
]


def test_brl_formats_brazilian_currency() -> None:
    assert brl(Decimal("1234.56")) == "R$ 1.234,56"
    assert brl(Decimal("-1234.56")) == "-R$ 1.234,56"
    assert brl(0.5) == "R$ 0,50"
    assert brl(Decimal("1234567.891")) == "R$ 1.234.567,89"


def test_pct_handles_none() -> None:
    assert pct(None) == "—"
    assert pct(12.34) == "+12,3%"
    assert pct(-5.0) == "-5,0%"


def test_get_widgets_unknown_id_lists_available() -> None:
    with pytest.raises(ValueError, match="kpis"):
        get_widgets(["kpis", "nope"])


def test_get_widgets_preserves_order() -> None:
    assert [w.id for w in get_widgets(["live_feed", "kpis"])] == ["live_feed", "kpis"]


def test_all_default_widgets_registered() -> None:
    assert set(DEFAULT_ORDER) <= set(available_widgets())


def test_missing_config_file_gives_defaults(tmp_path: Path) -> None:
    cfg = load_dashboard_config(tmp_path / "absent.toml")
    assert cfg.widgets == DEFAULT_ORDER
    assert cfg == DashboardConfig(widgets=DEFAULT_ORDER)
    assert cfg.title == "FinanLLM"
    assert cfg.refresh_ms == 5000


def test_repo_dashboard_toml_lists_default_order() -> None:
    path = Path(__file__).resolve().parents[3] / "dashboard.toml"
    cfg = load_dashboard_config(path)
    assert cfg.widgets == DEFAULT_ORDER


def test_config_file_overrides(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text('title = "X"\nrefresh_ms = 1000\nwidgets = ["kpis"]\n', encoding="utf-8")
    assert load_dashboard_config(path) == DashboardConfig("X", ["kpis"], 1000)


def test_register_rejects_duplicate_ids() -> None:
    from finanllm.ui.widgets import register
    from finanllm.ui.widgets.base import Widget

    class Dup(Widget):
        id = "kpis"
        title = "x"
        size = "sm"

        def render(self, view):  # type: ignore[no-untyped-def]
            raise NotImplementedError

    with pytest.raises(ValueError, match="already registered"):
        register(Dup)
    assert available_widgets().count("kpis") == 1
