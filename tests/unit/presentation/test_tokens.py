import ast
from pathlib import Path

import pytest

from finanllm.presentation.tokens import (
    COLOR_ROLES,
    Theme,
    available_themes,
    load_theme,
    parse_theme,
    theme_css,
)

PRESENTATION = Path(__file__).resolve().parents[3] / "src" / "finanllm" / "presentation"

DARK_SERIES = (
    "#338ced",
    "#e76624",
    "#00a888",
    "#d28e05",
    "#e24d8b",
    "#0aac23",
    "#9887ef",
    "#eb6263",
)
LIGHT_SERIES = (
    "#257de0",
    "#f47230",
    "#00b894",
    "#f2a600",
    "#ee7fac",
    "#008a17",
    "#6a4ce2",
    "#ec4647",
)


def _light_data() -> dict[str, object]:
    theme = load_theme("light")
    return theme.model_dump(exclude={"name"})


def test_available_themes_include_the_three_builtins() -> None:
    names = available_themes()
    assert {"dark", "light", "print"} <= set(names)
    assert names == sorted(names)


@pytest.mark.parametrize("name", ["light", "dark", "print"])
def test_every_theme_loads_and_defines_every_role(name: str) -> None:
    theme = load_theme(name)
    assert isinstance(theme, Theme)
    assert theme.name == name
    for role in COLOR_ROLES:
        assert theme.color(role)
    for slot in range(1, 9):
        assert theme.color(f"series.{slot}").startswith("#")
    assert theme.font_family
    assert theme.radius_px == 12
    assert theme.space_px == 16


def test_light_theme_matches_validated_palette() -> None:
    t = load_theme("light")
    assert t.series == LIGHT_SERIES
    assert (t.surface, t.page, t.ink_primary, t.ink_secondary) == (
        "#ffffff",
        "#f9f9f9",
        "#191919",
        "#666666",
    )
    assert (t.grid, t.axis, t.border) == ("#e7e7e7", "#c2c2c2", "rgba(11,11,11,0.10)")
    assert (t.good, t.critical, t.warning, t.other) == ("#006c10", "#dc3c3d", "#fbb315", "#9c9c9c")
    assert t.font_family == 'system-ui, -apple-system, "Segoe UI", sans-serif'


def test_dark_theme_series_equal_the_dataviz_dark_column() -> None:
    t = load_theme("dark")
    assert t.series == DARK_SERIES
    assert (t.surface, t.page, t.ink_primary, t.ink_secondary) == (
        "#191919",
        "#0b0b0b",
        "#efefef",
        "#9c9c9c",
    )
    assert (t.grid, t.axis, t.border, t.good, t.other) == (
        "#303030",
        "#474747",
        "rgba(255,255,255,0.10)",
        "#53c556",
        "#6b6b6b",
    )


def test_print_theme_is_light_with_opaque_white_planes() -> None:
    light, printed = load_theme("light"), load_theme("print")
    assert printed.surface == printed.page == "#ffffff"
    assert printed.border == "#c2c2c2"
    assert printed.series == light.series
    assert printed.good == light.good and printed.critical == light.critical


def test_unknown_theme_lists_available_themes() -> None:
    with pytest.raises(ValueError, match=r"neon.*dark, light, print"):
        load_theme("neon")


def test_missing_role_is_named() -> None:
    data = _light_data()
    del data["warning"]
    with pytest.raises(ValueError, match="warning"):
        parse_theme("broken", data)


def test_series_must_have_exactly_eight_slots() -> None:
    data = _light_data()
    data["series"] = list(LIGHT_SERIES[:7])
    with pytest.raises(ValueError, match="series"):
        parse_theme("short", data)


def test_unknown_key_is_rejected() -> None:
    data = _light_data()
    data["neon"] = "#00ff00"
    with pytest.raises(ValueError, match="neon"):
        parse_theme("extra", data)


def test_theme_is_frozen() -> None:
    theme = load_theme("light")
    with pytest.raises(ValueError):
        theme.surface = "red"  # type: ignore[misc]


def test_color_resolves_roles_and_series_slots() -> None:
    t = load_theme("light")
    assert t.color("surface") == "#ffffff"
    assert t.color("good") == "#006c10"
    assert t.color("other") == "#9c9c9c"
    assert t.color("series.1") == "#257de0"
    assert t.color("series.8") == "#ec4647"


@pytest.mark.parametrize(
    "role", ["series", "series.0", "series.9", "series.x", "font_family", "radius_px", "name", ""]
)
def test_color_rejects_unknown_roles(role: str) -> None:
    with pytest.raises(ValueError, match="role"):
        load_theme("light").color(role)


def test_theme_css_emits_custom_properties_scoped_to_the_theme() -> None:
    css = theme_css(load_theme("dark"))
    assert css.startswith(':root[data-theme="dark"] {')
    assert "--surface: #191919;" in css
    assert "--ink-primary: #efefef;" in css
    assert "--border: rgba(255,255,255,0.10);" in css
    assert "--series-1: #338ced;" in css
    assert "--series-8: #eb6263;" in css
    assert '--font-family: system-ui, -apple-system, "Segoe UI", sans-serif;' in css
    assert "--radius: 12px;" in css
    assert "--space: 16px;" in css
    assert css.rstrip().endswith("}")


def test_presentation_imports_no_renderer_library() -> None:
    forbidden = {"dash", "plotly", "fpdf", "finanllm.ui", "finanllm.adapters", "finanllm.bootstrap"}
    sources = sorted(PRESENTATION.rglob("*.py"))
    assert sources
    for path in sources:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert not any(name == f or name.startswith(f + ".") for f in forbidden), (
                    f"{path.name} imports {name}"
                )


def test_name_key_in_theme_data_is_rejected() -> None:
    data = _light_data()
    data["name"] = "other"
    with pytest.raises(ValueError, match="name"):
        parse_theme("light", data)


@pytest.mark.parametrize(
    "value",
    [
        "red",
        "#fff",
        "#12345g",
        "#ffffff;} body {x",
        "rgb(1,2)",
        "url(x)",
        "",
        "#ffffff\n",
        "rgb(256,0,0)",
        "rgb(999,0,0)",
        "rgba(0,0,300,0.5)",
        "rgba(0,0,0,1.5)",
    ],
)
def test_color_values_must_be_hex6_or_rgb(value: str) -> None:
    data = _light_data()
    data["surface"] = value
    with pytest.raises(ValueError, match="surface"):
        parse_theme("bad", data)


@pytest.mark.parametrize(
    "value", ["#A1b2C3", "rgb(0,0,0)", "rgb( 255 , 249 , 100 )", "rgba(0,0,0,0.1)", "rgba(1,2,3,1)"]
)
def test_bounded_color_values_are_accepted(value: str) -> None:
    data = _light_data()
    data["surface"] = value
    assert parse_theme("ok", data).surface == value


def test_series_values_are_validated_too() -> None:
    data = _light_data()
    data["series"] = ["red", *LIGHT_SERIES[1:]]
    with pytest.raises(ValueError, match="series"):
        parse_theme("bad", data)


@pytest.mark.parametrize(
    "value", ["#A1b2C3", "rgb(1, 2, 3)", "rgba(11,11,11,0.10)", "rgba(0,0,0,1)"]
)
def test_valid_color_values_are_accepted(value: str) -> None:
    data = _light_data()
    data["border"] = value
    assert parse_theme("ok", data).border == value
