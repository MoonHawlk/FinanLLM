import json
from pathlib import Path

import pytest
from dash.development.base_component import Component
from plotly.utils import PlotlyJSONEncoder

from finanllm.bootstrap import build_context, load_initial_data
from finanllm.config import Settings
from finanllm.presentation.tokens import load_theme
from finanllm.ui.app import (
    create_dash_app,
    make_classify_callback,
    make_nav_callback,
    make_update_callback,
    resolve_theme,
)
from finanllm.ui.config import DashboardConfig, PageConfig, load_dashboard_config
from finanllm.ui.pages import build_pages, find_page

CSV = Path(__file__).resolve().parents[1] / "fixtures" / "api_small.csv"
LIGHT = load_theme("light")
DARK = load_theme("dark")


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


@pytest.fixture
def pages():
    return build_pages(DashboardConfig().pages, streaming=False)


def _walk(component):
    yield component
    children = getattr(component, "children", None)
    for child in children if isinstance(children, list | tuple) else [children]:
        if isinstance(child, Component):
            yield from _walk(child)


def _dump(component) -> str:
    return json.dumps(component, cls=PlotlyJSONEncoder, ensure_ascii=False)


def _section_ids(cards) -> list[str]:
    return [c.id for c in cards]


def _render(ctx, pages, path, theme="light"):
    update = make_update_callback(ctx, pages, LIGHT)
    return update(path, None, None, None, None, "", theme)


def test_each_default_path_renders_its_widgets(ctx, pages) -> None:
    for page in pages:
        cards = _render(ctx, pages, page.path)
        assert _section_ids(cards) == [f"widget-{w.id}" for w in page.widgets]


def test_trailing_slash_and_none_resolve(pages) -> None:
    assert find_page(pages, "/categorias/").id == "categories"
    assert find_page(pages, None).path == "/"


def test_unknown_path_renders_404_with_links_to_every_page(ctx, pages) -> None:
    cards = _render(ctx, pages, "/nao-existe")
    assert _section_ids(cards) == ["page-not-found"]
    hrefs = {getattr(c, "href", None) for c in _walk(cards[0])}
    assert {p.path for p in pages} <= hrefs


def test_theme_switch_changes_figure_colors(ctx) -> None:
    pages = build_pages([PageConfig("c", "C", "/c", ["category_mix"])], streaming=False)
    light = _render(ctx, pages, "/c", "light")[0]
    dark = _render(ctx, pages, "/c", "dark")[0]
    fig = lambda card: next(c for c in _walk(card) if hasattr(c, "figure")).figure  # noqa: E731
    assert fig(light).layout.paper_bgcolor == LIGHT.surface
    assert fig(dark).layout.paper_bgcolor == DARK.surface


def test_unknown_theme_value_falls_back_to_config_theme() -> None:
    assert resolve_theme("neon", DARK) is DARK
    assert resolve_theme(None, DARK) is DARK
    assert resolve_theme("light", DARK).name == "light"


def test_classifier_demo_returns_redacted_text_and_category(ctx) -> None:
    classify = make_classify_callback(ctx)
    result = classify(1, "Pix - Enviado - CPF 123.456.789-09")
    text = _dump(result)
    assert "[CPF]" in text
    assert "123.456.789-09" not in text
    assert "Texto enviado ao modelo" in text
    assert "Categoria prevista" in text


def test_classifier_demo_empty_input_shows_hint(ctx) -> None:
    result = make_classify_callback(ctx)(1, "   ")
    assert "Digite a descrição" in _dump(result)


def test_classifier_demo_truncates_to_500_chars(ctx) -> None:
    result = make_classify_callback(ctx)(1, "x" * 900)
    assert "x" * 501 not in _dump(result)


def test_nav_marks_only_the_active_page(pages) -> None:
    nav = make_nav_callback(pages)
    items = nav("/categorias")
    active = [i for i in items if getattr(i, "aria-current", None) == "page"]
    assert [i.children.href for i in active] == ["/categorias"]
    assert all("nav-active" in i.className for i in active)
    assert len(items) == len(pages)
    assert not [i for i in nav("/zzz") if getattr(i, "aria-current", None)]


def test_report_preview_has_disabled_download_button(ctx, pages) -> None:
    cards = _render(ctx, pages, "/relatorio")
    button = next(c for c in _walk(cards[0]) if getattr(c, "id", None) == "report-download-button")
    assert button.disabled is True


def test_filters_are_in_the_shell_and_persist(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig())
    layout = app.layout()
    main = next(c for c in _walk(layout) if getattr(c, "id", None) == "page-content")
    filter_ids = {
        "filter-start",
        "filter-end",
        "filter-categories",
        "filter-sources",
        "filter-text",
    }
    assert not filter_ids & {getattr(c, "id", None) for c in _walk(main)}
    controls = {c.id: c for c in _walk(layout) if getattr(c, "id", None) in filter_ids}
    assert set(controls) == filter_ids
    for control in controls.values():
        assert control.persistence is True
        assert control.persistence_type == "session"


def test_central_callback_inputs_and_theme_store(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig(theme="dark"))
    entry = app.callback_map["page-content.children"]
    assert [(i["id"], i["property"]) for i in entry["inputs"]] == [
        ("url", "pathname"),
        ("filter-start", "value"),
        ("filter-end", "value"),
        ("filter-categories", "value"),
        ("filter-sources", "value"),
        ("filter-text", "value"),
        ("theme", "data"),
    ]
    store = next(c for c in _walk(app.layout()) if getattr(c, "id", None) == "theme")
    assert store.storage_type == "local"
    assert store.data == "dark"


def test_theme_switch_offers_light_and_dark(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig())
    switch = next(c for c in _walk(app.layout()) if getattr(c, "id", None) == "theme-switch")
    assert {o["label"] for o in switch.options} == {"Claro", "Escuro"}


def test_unknown_widget_in_page_fails_fast(ctx) -> None:
    cfg = DashboardConfig(pages=[PageConfig("a", "A", "/", ["nope"])])
    with pytest.raises(ValueError, match="nope"):
        create_dash_app(ctx, cfg)


def test_repo_toml_loads_and_builds(ctx) -> None:
    cfg = load_dashboard_config(Path(__file__).resolve().parents[2] / "dashboard.toml")
    assert create_dash_app(ctx, cfg) is not None
