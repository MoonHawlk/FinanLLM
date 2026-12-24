import base64
import datetime
import sys
from pathlib import Path

import pytest
from dash import no_update

from finanllm.bootstrap import build_context, load_initial_data
from finanllm.config import Settings
from finanllm.domain import Category
from finanllm.presentation.tokens import load_theme
from finanllm.ui.app import (
    create_dash_app,
    host_allowed,
    make_export_callback,
    make_report_callback,
    make_update_callback,
)
from finanllm.ui.config import DashboardConfig, PageConfig
from finanllm.ui.pages import build_pages
from finanllm.ui.widgets import available_widgets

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


def _config(widgets: list[str], **kwargs) -> DashboardConfig:
    return DashboardConfig(pages=[PageConfig("home", "Início", "/", widgets)], **kwargs)


def _pages(widgets: list[str]):
    return build_pages(
        [PageConfig("home", "Início", "/", widgets)], streaming=False, redact_pii=True
    )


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


def test_layout_contains_shell(ctx) -> None:
    app = create_dash_app(ctx, _config(available_widgets()))
    ids = _ids(app.layout())
    assert {"url", "theme", "theme-switch", "nav", "page-content", "export-button"} <= ids
    assert {"filter-start", "filter-end", "filter-categories", "filter-sources"} <= ids


def test_interval_only_for_streams(ctx) -> None:
    app = create_dash_app(ctx, _config(["kpis"]))
    assert "refresh" not in _ids(app.layout())


def test_central_callback_returns_one_card_per_widget(ctx) -> None:
    pages = _pages(available_widgets())
    update = make_update_callback(ctx, pages, load_theme("light"))
    children, _key = update("/", None, None, [Category.MORADIA.value], None, "", "light", 0)
    assert len(children) == len(pages[0].widgets)


def test_callback_with_no_matches_still_returns_children(ctx) -> None:
    pages = _pages(available_widgets())
    update = make_update_callback(ctx, pages, load_theme("light"))
    children, _key = update("/", "2099-01", None, None, None, "", "light", 0)
    assert len(children) == len(pages[0].widgets)


def test_export_callback_returns_filtered_csv(ctx) -> None:
    export = make_export_callback(ctx)
    result = export(1, None, None, [Category.MORADIA.value], None, "")
    assert result["filename"].endswith(".csv")
    assert "Aluguel" in result["content"]
    assert "Salário" not in result["content"]


def test_export_callback_has_one_input_and_five_states(ctx) -> None:
    app = create_dash_app(ctx, _config(["kpis"]))
    entry = app.callback_map["export-download.data"]
    assert [i["id"] for i in entry["inputs"]] == ["export-button"]
    assert [s["id"] for s in entry["state"]] == [
        "filter-start",
        "filter-end",
        "filter-categories",
        "filter-sources",
        "filter-text",
    ]


def test_report_callback_sends_dated_pdf(ctx) -> None:
    report = make_report_callback(ctx, today=lambda: datetime.date(2024, 5, 17))
    result = report(1, None, None, None, None, "")
    assert result["filename"] == "finanllm-relatorio-2024-05-17.pdf"
    assert result["base64"] is True
    assert base64.b64decode(result["content"]).startswith(b"%PDF-")


def test_report_callback_without_extra_is_a_no_op(ctx, monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "fpdf", None)
    assert make_report_callback(ctx)(1, None, None, None, None, "") is no_update


def test_report_callback_has_one_input_and_five_states(ctx) -> None:
    app = create_dash_app(ctx, _config(["report_preview"]))
    entry = app.callback_map["report-download.data"]
    assert [i["id"] for i in entry["inputs"]] == ["report-download-button"]
    assert [s["id"] for s in entry["state"]] == [
        "filter-start",
        "filter-end",
        "filter-categories",
        "filter-sources",
        "filter-text",
    ]


def test_stream_mode_adds_interval_to_central_callback(tmp_path) -> None:
    stream_ctx = build_context(Settings(source="simulated", cache_path=tmp_path / "c.json"))
    app = create_dash_app(stream_ctx, _config(["kpis"]))
    entry = next(v for k, v in app.callback_map.items() if "page-content.children" in k)
    assert ("refresh", "n_intervals") in [(i["id"], i["property"]) for i in entry["inputs"]]
    assert "refresh" in _ids(app.layout())


def test_unknown_category_values_are_ignored(ctx) -> None:
    update = make_update_callback(ctx, _pages(["kpis"]), load_theme("light"))
    children, _key = update("/", None, None, ["not-a-category"], None, "", "light", 0)
    assert len(children) == 1


def test_index_injects_theme_custom_properties(ctx) -> None:
    app = create_dash_app(ctx, _config(["kpis"]))
    assert '<html data-theme="light">' in app.index_string
    assert ':root[data-theme="light"]' in app.index_string
    assert "--surface: #ffffff;" in app.index_string
    assert ':root[data-theme="dark"]' in app.index_string  # every theme is injected
    for placeholder in ("{%app_entry%}", "{%config%}", "{%scripts%}", "{%renderer%}", "{%css%}"):
        assert placeholder in app.index_string


def test_configured_theme_drives_index_and_widgets(ctx) -> None:
    app = create_dash_app(ctx, _config(["kpis"], theme="dark"))
    assert '<html data-theme="dark">' in app.index_string
    assert "--surface: #191919;" in app.index_string


def test_unknown_theme_fails_fast(ctx) -> None:
    with pytest.raises(ValueError, match="light"):
        create_dash_app(ctx, _config(["kpis"], theme="neon"))


@pytest.mark.parametrize("clicks", [None, 0])
def test_report_callback_without_a_click_is_a_no_op(ctx, clicks) -> None:
    # prevent_initial_call does not cover a button inserted by the page render: guard n_clicks.
    assert make_report_callback(ctx)(clicks, None, None, None, None, "") is no_update


@pytest.mark.parametrize("clicks", [None, 0])
def test_export_callback_without_a_click_is_a_no_op(ctx, clicks) -> None:
    assert make_export_callback(ctx)(clicks, None, None, None, None, "") is no_update


# ---------------------------------------------------------------- Host allow-list (DNS rebinding)


def _host_client(tmp_path, allowed_hosts: list[str]):
    context = build_context(
        Settings(
            csv_path=CSV,
            csv_sep=";",
            csv_decimal=",",
            llm_provider="fake",
            cache_path=tmp_path / "cache.json",
            allowed_hosts=allowed_hosts,
        )
    )
    return create_dash_app(context, _config(["kpis"])).server.test_client()


def test_dash_allows_a_listed_host(tmp_path) -> None:
    client = _host_client(tmp_path, ["dash.test"])
    assert client.get("/", headers={"Host": "dash.test:8050"}).status_code == 200


def test_dash_rejects_an_unlisted_host(tmp_path) -> None:
    client = _host_client(tmp_path, ["dash.test"])
    response = client.get("/", headers={"Host": "evil.example"})
    assert response.status_code == 400
    assert response.get_data(as_text=True) == "Invalid host header"


def test_dash_host_check_covers_every_route(tmp_path) -> None:
    client = _host_client(tmp_path, ["dash.test"])
    assert client.get("/_dash-layout", headers={"Host": "evil.example"}).status_code == 400


def test_dash_default_allows_localhost_for_the_docker_healthcheck(tmp_path) -> None:
    client = _host_client(tmp_path, Settings().allowed_hosts)
    assert client.get("/", headers={"Host": "localhost:8050"}).status_code == 200
    assert client.get("/", headers={"Host": "127.0.0.1:8050"}).status_code == 200
    assert client.get("/", headers={"Host": "evil.example:8050"}).status_code == 400


@pytest.mark.parametrize(
    ("header", "allowed", "expected"),
    [
        ("localhost", ["localhost"], True),
        ("LocalHost:8050", ["localhost"], True),
        ("localhost", ["LOCALHOST"], True),
        ("127.0.0.1:8050", ["127.0.0.1"], True),
        ("[::1]:8050", ["[::1]"], True),
        ("[::1]", ["::1"], False),  # like Starlette: IPv6 literals keep their brackets
        ("anything.example", ["*"], True),
        ("api.example.com", ["*.example.com"], True),
        ("example.com", ["*.example.com"], False),
        ("evilexample.com", ["*.example.com"], False),
        ("evilexample.com", ["*example.com"], False),  # malformed wildcard fails closed
        ("evil.example", ["localhost"], False),
        ("", ["localhost"], False),
        (None, ["localhost"], False),
        ("localhost:abc", ["localhost"], False),
        ("local host", ["local host"], False),
        ("[zz::1]", ["[zz::1]"], False),
    ],
)
def test_host_allowed_matches_starlette_semantics(header, allowed, expected) -> None:
    assert host_allowed(header, allowed) is expected
