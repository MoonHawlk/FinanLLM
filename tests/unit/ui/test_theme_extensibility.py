"""A new visual style is one TOML file: dropping it in makes it load, inject and switchable."""

import shutil
from pathlib import Path

import pytest
from dash.development.base_component import Component

from finanllm.bootstrap import build_context
from finanllm.config import Settings
from finanllm.presentation import tokens
from finanllm.presentation.tokens import available_themes, load_theme
from finanllm.ui.app import create_dash_app, index_string
from finanllm.ui.config import DashboardConfig

BUNDLED = Path(tokens.__file__).parent / "themes"


@pytest.fixture
def themes_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "themes"
    folder.mkdir()
    for name in ("light", "dark", "print"):
        shutil.copy(BUNDLED / f"{name}.toml", folder / f"{name}.toml")
    # A contributor's new style: a copy of light under a new name (no `name` key).
    shutil.copy(BUNDLED / "light.toml", folder / "contrast.toml")
    monkeypatch.setattr(tokens, "_themes_dir", lambda: folder)
    return folder


def _walk(component: object):  # type: ignore[no-untyped-def]
    yield component
    children = getattr(component, "children", None)
    for child in children if isinstance(children, list | tuple) else [children]:
        if isinstance(child, Component):
            yield from _walk(child)


def _switch_values(tmp_path: Path) -> list[str]:
    ctx = build_context(Settings(llm_provider="fake", cache_path=tmp_path / "c.json"))
    app = create_dash_app(ctx, DashboardConfig())
    switch = next(c for c in _walk(app.layout()) if getattr(c, "id", None) == "theme-switch")
    return [o["value"] for o in switch.options]


def test_dropped_in_theme_loads_and_is_injected(themes_dir: Path) -> None:
    assert "contrast" in available_themes()
    assert load_theme("contrast").name == "contrast"
    assert ':root[data-theme="contrast"]' in index_string(load_theme("light"))


def test_dropped_in_theme_is_offered_in_the_switch(themes_dir: Path, tmp_path: Path) -> None:
    values = _switch_values(tmp_path)
    assert values[:2] == ["light", "dark"]  # labelled themes first
    assert "contrast" in values
    assert "print" not in values  # hidden: the PDF theme


def test_unlabelled_theme_gets_a_capitalised_label(themes_dir: Path, tmp_path: Path) -> None:
    ctx = build_context(Settings(llm_provider="fake", cache_path=tmp_path / "c.json"))
    app = create_dash_app(ctx, DashboardConfig())
    switch = next(c for c in _walk(app.layout()) if getattr(c, "id", None) == "theme-switch")
    labels = {o["value"]: o["label"] for o in switch.options}
    assert labels["contrast"] == "Contrast"
