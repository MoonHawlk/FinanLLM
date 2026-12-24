from pathlib import Path

import pytest

from finanllm.bootstrap import build_context, load_initial_data
from finanllm.config import Settings
from finanllm.domain import Category
from finanllm.ui.app import create_dash_app, make_export_callback, make_update_callback
from finanllm.ui.config import DashboardConfig
from finanllm.ui.widgets import available_widgets, get_widgets

CSV = Path(__file__).resolve().parents[1] / "fixtures" / "api_small.csv"


@pytest.fixture
def ctx(tmp_path):
    context = build_context(
        Settings(
            csv_path=CSV,
            csv_sep=";",
            csv_decimal=",",
            llm_provider="fake",
            cache_path=tmp_path / "cache.json",
        )
    )
    load_initial_data(context)
    return context


def _ids(component, found=None):
    found = found if found is not None else set()
    cid = getattr(component, "id", None)
    if isinstance(cid, str):
        found.add(cid)
    children = getattr(component, "children", None)
    for child in children if isinstance(children, list | tuple) else [children]:
        if hasattr(child, "id") or hasattr(child, "children"):
            _ids(child, found)
    return found


def test_layout_contains_widget_containers(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig(widgets=available_widgets()))
    ids = _ids(app.layout())
    assert "widget-kpis" in ids
    assert {f"widget-{w}" for w in available_widgets()} <= ids


def test_interval_only_for_streams(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig(widgets=["kpis"]))
    assert "refresh" not in _ids(app.layout())


def test_central_callback_returns_one_child_per_widget(ctx) -> None:
    widgets = get_widgets(available_widgets())
    update = make_update_callback(ctx, widgets)
    children = update(None, None, [Category.MORADIA.value], None, "", 0)
    assert len(children) == len(widgets)


def test_callback_with_no_matches_still_returns_children(ctx) -> None:
    widgets = get_widgets(available_widgets())
    update = make_update_callback(ctx, widgets)
    assert len(update("2099-01", None, None, None, "", 0)) == len(widgets)


def test_export_callback_returns_filtered_csv(ctx) -> None:
    export = make_export_callback(ctx)
    result = export(1, None, None, [Category.MORADIA.value], None, "")
    assert result["filename"].endswith(".csv")
    assert "Aluguel" in result["content"]
    assert "Salário" not in result["content"]
