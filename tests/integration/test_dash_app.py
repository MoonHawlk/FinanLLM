from pathlib import Path

import pytest

from finanllm.bootstrap import build_context, load_initial_data
from finanllm.config import Settings
from finanllm.domain import Category
from finanllm.presentation.tokens import load_theme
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
    update = make_update_callback(ctx, widgets, load_theme("light"))
    children = update(None, None, [Category.MORADIA.value], None, "", 0)
    assert len(children) == len(widgets)


def test_callback_with_no_matches_still_returns_children(ctx) -> None:
    widgets = get_widgets(available_widgets())
    update = make_update_callback(ctx, widgets, load_theme("light"))
    assert len(update("2099-01", None, None, None, "", 0)) == len(widgets)


def test_export_callback_returns_filtered_csv(ctx) -> None:
    export = make_export_callback(ctx)
    result = export(1, None, None, [Category.MORADIA.value], None, "")
    assert result["filename"].endswith(".csv")
    assert "Aluguel" in result["content"]
    assert "Salário" not in result["content"]


def test_export_callback_has_one_input_and_five_states(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig(widgets=["kpis"]))
    entry = app.callback_map["export-download.data"]
    assert [i["id"] for i in entry["inputs"]] == ["export-button"]
    assert [s["id"] for s in entry["state"]] == [
        "filter-start",
        "filter-end",
        "filter-categories",
        "filter-sources",
        "filter-text",
    ]


def test_stream_mode_adds_interval_to_central_callback(tmp_path) -> None:
    stream_ctx = build_context(Settings(source="simulated", cache_path=tmp_path / "c.json"))
    app = create_dash_app(stream_ctx, DashboardConfig(widgets=["kpis"]))
    entry = app.callback_map["..widget-kpis.children.."]
    assert ("refresh", "n_intervals") in [(i["id"], i["property"]) for i in entry["inputs"]]
    assert "refresh" in _ids(app.layout())


def test_unknown_category_values_are_ignored(ctx) -> None:
    update = make_update_callback(ctx, get_widgets(["kpis"]), load_theme("light"))
    assert len(update(None, None, ["not-a-category"], None, "", 0)) == 1


def test_index_injects_theme_custom_properties(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig(widgets=["kpis"]))
    assert '<html data-theme="light">' in app.index_string
    assert ':root[data-theme="light"]' in app.index_string
    assert "--surface: #ffffff;" in app.index_string
    for placeholder in ("{%app_entry%}", "{%config%}", "{%scripts%}", "{%renderer%}", "{%css%}"):
        assert placeholder in app.index_string


def test_configured_theme_drives_index_and_widgets(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig(widgets=["kpis"], theme="dark"))
    assert '<html data-theme="dark">' in app.index_string
    assert "--surface: #191919;" in app.index_string


def test_unknown_theme_fails_fast(ctx) -> None:
    with pytest.raises(ValueError, match="light"):
        create_dash_app(ctx, DashboardConfig(widgets=["kpis"], theme="neon"))
