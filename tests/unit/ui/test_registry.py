from pathlib import Path

import pytest

from finanllm.ui.config import DashboardConfig, PageConfig, load_dashboard_config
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


def test_get_widgets_unknown_id_lists_available() -> None:
    with pytest.raises(ValueError, match="kpis"):
        get_widgets(["kpis", "nope"])


def test_get_widgets_preserves_order() -> None:
    assert [w.id for w in get_widgets(["live_feed", "kpis"])] == ["live_feed", "kpis"]


def test_all_default_widgets_registered() -> None:
    assert set(DEFAULT_ORDER) <= set(available_widgets())


def test_missing_config_file_gives_defaults(tmp_path: Path) -> None:
    cfg = load_dashboard_config(tmp_path / "absent.toml")
    assert cfg == DashboardConfig()
    assert cfg.title == "FinanLLM"
    assert cfg.refresh_ms == 5000
    assert cfg.theme == "light"


def test_repo_dashboard_toml_matches_default_pages() -> None:
    path = Path(__file__).resolve().parents[3] / "dashboard.toml"
    assert load_dashboard_config(path).pages == DashboardConfig().pages


def test_config_file_overrides(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text('title = "X"\nrefresh_ms = 1000\nwidgets = ["kpis"]\n', encoding="utf-8")
    page = PageConfig("overview", "Visão geral", "/", ["kpis"])
    assert load_dashboard_config(path) == DashboardConfig("X", [page], 1000)


def test_legacy_top_level_widgets_become_the_single_page(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text('widgets = ["kpis", "top_income"]\n', encoding="utf-8")
    (page,) = load_dashboard_config(path).pages
    assert (page.path, page.widgets) == ("/", ["kpis", "top_income"])


def test_config_file_selects_theme(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text('theme = "dark"\n', encoding="utf-8")
    assert load_dashboard_config(path).theme == "dark"


def test_repo_dashboard_toml_uses_light_theme() -> None:
    path = Path(__file__).resolve().parents[3] / "dashboard.toml"
    assert load_dashboard_config(path).theme == "light"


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


def test_default_pages_are_the_six_routes() -> None:
    pages = DashboardConfig().pages
    assert [p.path for p in pages] == [
        "/",
        "/categorias",
        "/transacoes",
        "/ao-vivo",
        "/classificador",
        "/relatorio",
    ]
    assert [p.title for p in pages] == [
        "Visão geral",
        "Categorias",
        "Transações",
        "Ao vivo",
        "Classificador",
        "Relatório",
    ]
    assert set(DashboardConfig().pages[-1].widgets) == {"report_preview"}


def test_pages_table_in_toml(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text(
        '[[pages]]\nid = "a"\ntitle = "A"\npath = "/a"\nwidgets = ["kpis"]\n'
        '[[pages]]\nid = "b"\ntitle = "B"\npath = "/b"\nwidgets = ["top_income"]\n',
        encoding="utf-8",
    )
    cfg = load_dashboard_config(path)
    assert [(p.id, p.path, p.widgets) for p in cfg.pages] == [
        ("a", "/a", ["kpis"]),
        ("b", "/b", ["top_income"]),
    ]


def test_unknown_widget_in_a_page_lists_available(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text(
        '[[pages]]\nid = "a"\ntitle = "A"\npath = "/"\nwidgets = ["nope"]\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match=r"nope.*available: .*kpis"):
        load_dashboard_config(path)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            '[[pages]]\nid="a"\ntitle="A"\npath="/"\nwidgets=[]\n'
            '[[pages]]\nid="a"\ntitle="B"\npath="/b"\nwidgets=[]\n',
            "Duplicate page id",
        ),
        ('[[pages]]\nid="a"\ntitle="A"\npath="x"\nwidgets=[]\n', "must start with"),
        ('[[pages]]\nid="a"\ntitle="A"\npath="/a/"\nwidgets=[]\n', "trailing slash"),
        ('[[pages]]\nid="a"\ntitle="A"\npath="/"\nwidgets=["kpis", "kpis"]\n', "twice"),
        ('refresh_ms = 0\n[[pages]]\nid="a"\ntitle="A"\npath="/"\nwidgets=[]\n', "500"),
        ('refresh_ms = 499\n[[pages]]\nid="a"\ntitle="A"\npath="/"\nwidgets=[]\n', "500"),
    ],
)
def test_invalid_pages_fail_fast(tmp_path: Path, body: str, message: str) -> None:
    path = tmp_path / "d.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_dashboard_config(path)


def test_toml_page_title_defaults_to_copy_and_sizes_load(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text(
        '[[pages]]\nid = "overview"\npath = "/"\nwidgets = ["kpis"]\nsizes = { kpis = "md" }\n',
        encoding="utf-8",
    )
    (page,) = load_dashboard_config(path).pages
    assert (page.title, page.sizes) == ("Visão geral", {"kpis": "md"})


def test_bad_size_override_fails_fast(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text(
        '[[pages]]\nid = "overview"\npath = "/"\nwidgets = ["kpis"]\nsizes = { kpis = "huge" }\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="size override"):
        load_dashboard_config(path)


def test_refresh_ms_at_the_minimum_loads(tmp_path: Path) -> None:
    path = tmp_path / "d.toml"
    path.write_text(
        'refresh_ms = 500\n[[pages]]\nid="a"\ntitle="A"\npath="/"\nwidgets=[]\n',
        encoding="utf-8",
    )
    assert load_dashboard_config(path).refresh_ms == 500


def test_root_path_is_valid_and_normalized_paths_round_trip() -> None:
    from finanllm.ui.config import normalize_path

    assert normalize_path("/") == "/"
    assert normalize_path("/a/") == "/a"
    assert normalize_path(None) == "/"
    assert normalize_path("") == "/"
