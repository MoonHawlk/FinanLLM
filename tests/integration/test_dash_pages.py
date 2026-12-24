import json
from pathlib import Path

import pytest
from dash import no_update
from dash.development.base_component import Component
from plotly.utils import PlotlyJSONEncoder

from finanllm.bootstrap import build_context, load_initial_data
from finanllm.config import Settings
from finanllm.presentation.tokens import load_theme
from finanllm.ui.app import (
    create_dash_app,
    make_classify_callback,
    make_nav_callback,
    make_result_callback,
    make_update_callback,
    resolve_theme,
)
from finanllm.ui.config import DashboardConfig, PageConfig, load_dashboard_config
from finanllm.ui.pages import build_pages, find_page
from finanllm.ui.widgets.classifier_demo import render_result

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
    return build_pages(DashboardConfig().pages, streaming=False, redact_pii=True)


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
    cards, _key = update(path, None, None, None, None, "", theme)
    return cards


def _central_entry(app):
    """The central callback's entry; it has two outputs (cards and the rendered key)."""
    return next(v for k, v in app.callback_map.items() if "page-content.children" in k)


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
    pages = build_pages(
        [PageConfig("c", "C", "/c", ["category_mix"])], streaming=False, redact_pii=True
    )
    light = _render(ctx, pages, "/c", "light")[0]
    dark = _render(ctx, pages, "/c", "dark")[0]
    fig = lambda card: next(c for c in _walk(card) if hasattr(c, "figure")).figure  # noqa: E731
    assert fig(light).layout.paper_bgcolor == LIGHT.surface
    assert fig(dark).layout.paper_bgcolor == DARK.surface


def test_unknown_theme_value_falls_back_to_config_theme() -> None:
    assert resolve_theme("neon", DARK) is DARK
    assert resolve_theme(None, DARK) is DARK
    assert resolve_theme("light", DARK).name == "light"


def test_classifier_demo_stores_redacted_text_and_category(ctx) -> None:
    data = make_classify_callback(ctx)(1, "Pix - Enviado - CPF 123.456.789-09")
    assert "[CPF]" in data["sent"]
    assert "123.456.789-09" not in json.dumps(data)
    assert data["category"] and 0 <= data["confidence"] <= 1
    assert data["cached"] is False
    panel = _dump(render_result(data))
    assert "Texto enviado ao modelo" in panel
    assert "Categoria prevista" in panel


def test_classifier_demo_second_run_reports_cache_hit(ctx) -> None:
    classify = make_classify_callback(ctx)
    classify(1, "Pix - Enviado - CPF 123.456.789-09")
    again = classify(2, "Pix - Enviado - CPF 123.456.789-09")
    assert again["cached"] is True
    panel = _dump(render_result(again))
    assert "nada foi enviado ao modelo" in panel
    assert "[CPF]" not in panel


def test_classifier_demo_shows_raw_text_when_redaction_is_off(tmp_path) -> None:
    context = build_context(
        Settings(
            csv_path=CSV,
            csv_sep=";",
            csv_decimal=",",
            llm_provider="fake",
            redact_pii=False,
            cache_path=tmp_path / "c.json",
        )
    )
    data = make_classify_callback(context)(1, "Pix CPF 123.456.789-09")
    assert data["sent"] == "Pix CPF 123.456.789-09"


def test_classifier_demo_empty_input_stores_nothing_and_shows_hint(ctx) -> None:
    assert make_classify_callback(ctx)(1, "   ") is None
    assert "Digite a descrição" in _dump(render_result(None))


def test_classifier_demo_truncates_to_500_chars(ctx) -> None:
    data = make_classify_callback(ctx)(1, "x" * 900)
    assert len(data["sent"]) == 500


def test_result_callback_restores_the_panel_from_the_store(ctx) -> None:
    data = make_classify_callback(ctx)(1, "Pix CPF 123.456.789-09")
    panel = make_result_callback()(data)
    assert _dump(panel) == _dump(render_result(data))
    # a theme change re-renders the page; the stored result is unaffected
    _render(
        ctx,
        build_pages(DashboardConfig().pages, streaming=False, redact_pii=True),
        "/classificador",
        "dark",
    )
    assert _dump(make_result_callback()(data)) == _dump(panel)


def _key_for(ctx, pages, path, theme="light"):
    """The rendered key a normal (non-tick) render of `path` stores."""
    update = make_update_callback(ctx, pages, LIGHT, triggered=lambda: "url")
    _cards, key = update(path, None, None, None, None, "", theme, None)
    return key


def _tick(ctx, pages, path, rendered, theme="light"):
    update = make_update_callback(ctx, pages, LIGHT, triggered=lambda: "refresh")
    return update(path, None, None, None, None, "", theme, 1, rendered)


def test_stream_tick_on_rendered_static_page_is_no_update(ctx, pages) -> None:
    for path in ("/classificador", "/categorias"):
        assert _tick(ctx, pages, path, _key_for(ctx, pages, path)) == (no_update, no_update)


def test_stream_tick_on_live_page_always_renders(ctx, pages) -> None:
    for path in ("/ao-vivo", "/"):  # live_feed; kpis is live
        cards, key = _tick(ctx, pages, path, _key_for(ctx, pages, path))
        assert isinstance(cards, list)
        assert key == _key_for(ctx, pages, path)


def test_tick_after_dropped_navigation_renders(ctx, pages) -> None:
    # The navigation response was discarded, so the page still shows "/": the tick must render.
    cards, key = _tick(ctx, pages, "/categorias", _key_for(ctx, pages, "/"))
    assert _section_ids(cards) == ["widget-expenses_by_category", "widget-category_mix"]
    assert key == _key_for(ctx, pages, "/categorias")


def test_tick_after_dropped_filter_or_theme_change_renders(ctx, pages) -> None:
    stale = _key_for(ctx, pages, "/categorias", theme="light")
    cards, _key = _tick(ctx, pages, "/categorias", stale, theme="dark")
    assert isinstance(cards, list)
    update = make_update_callback(ctx, pages, LIGHT, triggered=lambda: "refresh")
    cards, _key = update("/categorias", "2024-02", None, None, None, "", "light", 1, stale)
    assert isinstance(cards, list)


def test_stream_tick_on_rendered_404_is_no_update(ctx, pages) -> None:
    rendered = _key_for(ctx, pages, "/nao-existe")
    assert _tick(ctx, pages, "/nao-existe", rendered) == (no_update, no_update)
    cards, _key = _tick(ctx, pages, "/nao-existe", _key_for(ctx, pages, "/"))
    assert _section_ids(cards) == ["page-not-found"]


def test_rendered_key_ignores_trailing_slash_and_filter_order(ctx, pages) -> None:
    update = make_update_callback(ctx, pages, LIGHT, triggered=lambda: "url")
    _c, a = update("/categorias/", None, None, ["b", "a"], None, " x ", "light")
    _c, b = update("/categorias", None, None, ["a", "b"], None, "x", "light")
    assert a == b


def test_non_tick_triggers_always_render(ctx, pages) -> None:
    rendered = _key_for(ctx, pages, "/classificador", theme="dark")
    update = make_update_callback(ctx, pages, LIGHT, triggered=lambda: "theme")
    cards, _key = update("/classificador", None, None, None, None, "", "dark", 1, rendered)
    assert isinstance(cards, list)


def test_rendered_key_store_is_wired_as_state(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig())
    entry = _central_entry(app)
    assert [(s["id"], s["property"]) for s in entry["state"]] == [("rendered-key", "data")]
    store = next(c for c in _walk(app.layout()) if getattr(c, "id", None) == "rendered-key")
    assert store.storage_type == "memory"


def test_classifier_page_has_the_controls(ctx, pages) -> None:
    cards = _render(ctx, pages, "/classificador")
    controls = {getattr(c, "id", None): c for c in _walk(cards[0])}
    assert controls["classifier-input"].maxLength == 500
    assert "classifier-button" in controls
    assert "classifier-result" in controls


def test_wiring_of_classifier_theme_and_nav_callbacks(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig())
    classify = app.callback_map["classifier-store.data"]
    assert [(i["id"], i["property"]) for i in classify["inputs"]] == [
        ("classifier-button", "n_clicks")
    ]
    assert [s["id"] for s in classify["state"]] == ["classifier-input"]
    show = app.callback_map["classifier-result.children"]
    assert [(i["id"], i["property"]) for i in show["inputs"]] == [("classifier-store", "data")]
    nav = app.callback_map["nav.children"]
    assert [(i["id"], i["property"]) for i in nav["inputs"]] == [("url", "pathname")]
    theme = app.callback_map["theme.data"]
    assert [(i["id"], i["property"]) for i in theme["inputs"]] == [("theme-switch", "value")]
    assert "callback" not in theme  # clientside: no Python function behind it


def test_shell_renders_nav_links_and_classifier_store(ctx) -> None:
    layout = create_dash_app(ctx, DashboardConfig()).layout()
    nodes = list(_walk(layout))
    nav = next(c for c in nodes if getattr(c, "id", None) == "nav")
    assert len(nav.children) == len(DashboardConfig().pages)
    store = next(c for c in nodes if getattr(c, "id", None) == "classifier-store")
    assert store.storage_type == "session"


def test_default_pages_fill_their_rows(ctx, pages) -> None:
    for path in ("/", "/categorias"):
        classes = [c.className for c in _render(ctx, pages, path)]
        assert all("span-12" in cls for cls in classes), (path, classes)


def test_index_applies_the_stored_theme_before_first_paint(ctx) -> None:
    index = create_dash_app(ctx, DashboardConfig()).index_string
    assert "localStorage.getItem('theme')" in index
    assert index.index("localStorage") < index.index("{%css%}")


def test_nav_marks_only_the_active_page(pages) -> None:
    nav = make_nav_callback(pages)
    items = nav("/categorias")
    active = [i for i in items if getattr(i, "aria-current", None) == "page"]
    assert [i.children.href for i in active] == ["/categorias"]
    assert all("nav-active" in i.className for i in active)
    assert len(items) == len(pages)
    assert not [i for i in nav("/zzz") if getattr(i, "aria-current", None)]


def test_report_preview_has_enabled_download_button(ctx, pages) -> None:
    cards = _render(ctx, pages, "/relatorio")
    button = next(c for c in _walk(cards[0]) if getattr(c, "id", None) == "report-download-button")
    assert getattr(button, "disabled", None) in (None, False)


def test_report_preview_without_pdf_extra_disables_button_and_shows_hint(
    ctx, pages, monkeypatch
) -> None:
    import sys

    from finanllm.presentation import copy

    monkeypatch.setitem(sys.modules, "fpdf", None)
    cards = _render(ctx, pages, "/relatorio")
    nodes = list(_walk(cards[0]))
    button = next(c for c in nodes if getattr(c, "id", None) == "report-download-button")
    hint = next(c for c in nodes if getattr(c, "id", None) == "report-pdf-hint")
    assert button.disabled is True
    assert hint.children == copy.REPORT_PDF_MISSING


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
    entry = _central_entry(app)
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


def test_theme_switch_offers_light_and_dark_first(ctx) -> None:
    app = create_dash_app(ctx, DashboardConfig())
    switch = next(c for c in _walk(app.layout()) if getattr(c, "id", None) == "theme-switch")
    assert [o["label"] for o in switch.options][:2] == ["Claro", "Escuro"]
    assert "print" not in {o["value"] for o in switch.options}


def test_unknown_widget_in_page_fails_fast(ctx) -> None:
    cfg = DashboardConfig(pages=[PageConfig("a", "A", "/", ["nope"])])
    with pytest.raises(ValueError, match="nope"):
        create_dash_app(ctx, cfg)


def test_repo_toml_loads_and_builds(ctx) -> None:
    cfg = load_dashboard_config(Path(__file__).resolve().parents[2] / "dashboard.toml")
    assert create_dash_app(ctx, cfg) is not None


@pytest.mark.parametrize("clicks", [None, 0])
def test_classifier_without_a_click_sends_nothing(ctx, monkeypatch, clicks) -> None:
    calls: list[object] = []
    service = ctx.classification
    monkeypatch.setattr(service, "classify_descriptions", lambda texts: calls.append(texts) or [])
    monkeypatch.setattr(service, "is_cached", lambda text: calls.append(text) or False)
    result = make_classify_callback(ctx)(clicks, "Pix CPF 123.456.789-09")
    assert result is no_update
    assert calls == []


def test_triggered_id_outside_a_callback_is_none() -> None:
    from finanllm.ui.app import _triggered_id

    assert _triggered_id() is None


def _no_redaction_ctx(tmp_path):
    return build_context(
        Settings(
            csv_path=CSV,
            csv_sep=";",
            csv_decimal=",",
            llm_provider="fake",
            redact_pii=False,
            cache_path=tmp_path / "c.json",
        )
    )


def test_classifier_page_warns_when_redaction_is_off(tmp_path, monkeypatch) -> None:
    from finanllm.presentation import copy
    from finanllm.ui import app as app_module

    context = _no_redaction_ctx(tmp_path)
    built: list = []

    def spy(configs, **kwargs):
        built.extend(build_pages(configs, **kwargs))
        return built

    monkeypatch.setattr(app_module, "build_pages", spy)
    create_dash_app(context, DashboardConfig())
    cards, _key = make_update_callback(context, built, LIGHT)(
        "/classificador", None, None, None, None, "", "light"
    )
    panel = _dump(cards)
    assert copy.CLASSIFIER_NO_REDACTION_NOTE in panel
    assert copy.CLASSIFIER_PRIVACY_NOTE not in panel


def test_classifier_page_promises_masking_when_redaction_is_on(ctx, pages) -> None:
    from finanllm.presentation import copy

    panel = _dump(_render(ctx, pages, "/classificador"))
    assert copy.CLASSIFIER_PRIVACY_NOTE in panel
    assert copy.CLASSIFIER_NO_REDACTION_NOTE not in panel
