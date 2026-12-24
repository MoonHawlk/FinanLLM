"""Design-token protocol: a `Theme` names semantic roles, never components.

A visual style is one TOML file in `themes/`; renderers ask a `Theme` for a role and never
hard-code a color. Roles:

- planes and ink: `surface`, `page`, `ink_primary`, `ink_secondary`, `grid`, `axis`, `border`;
- status: `good`, `critical`, `warning`;
- data: `series.1` .. `series.8` (fixed categorical slots) and `other` (folded categories);
- type and rhythm: `font_family`, `radius_px`, `space_px`.

CSS naming rule (`theme_css`): `_` and `.` become `-`, so `ink_primary` -> `--ink-primary` and
`series.1` -> `--series-1`; `font_family` -> `--font-family`, `radius_px` -> `--radius`,
`space_px` -> `--space` (with a `px` unit). Stylesheets use only these `var(--role)` names.
"""

import tomllib
from importlib.resources import files
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

SERIES_SLOTS = 8
COLOR_ROLES: tuple[str, ...] = (
    "surface",
    "page",
    "ink_primary",
    "ink_secondary",
    "grid",
    "axis",
    "border",
    "good",
    "critical",
    "warning",
    "other",
)
_REQUIRED: tuple[str, ...] = (*COLOR_ROLES, "series", "font_family", "radius_px", "space_px")


class Theme(BaseModel):
    """A validated, immutable set of design tokens."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    surface: str
    page: str
    ink_primary: str
    ink_secondary: str
    grid: str
    axis: str
    border: str
    good: str
    critical: str
    warning: str
    other: str
    series: Annotated[tuple[str, ...], Field(min_length=SERIES_SLOTS, max_length=SERIES_SLOTS)]
    font_family: str
    radius_px: int
    space_px: int

    def color(self, role: str) -> str:
        """Resolve a color role (`"surface"`, `"good"`, `"series.3"`); unknown -> ValueError."""
        if role in COLOR_ROLES:
            return str(getattr(self, role))
        prefix, _, slot = role.partition(".")
        if prefix == "series" and slot.isdigit() and 1 <= int(slot) <= SERIES_SLOTS:
            return self.series[int(slot) - 1]
        raise ValueError(
            f"Unknown color role {role!r}; use one of {', '.join(COLOR_ROLES)} "
            f"or series.1..series.{SERIES_SLOTS}"
        )


def _themes_dir() -> Any:
    return files("finanllm.presentation") / "themes"


def available_themes() -> list[str]:
    """Names of the bundled themes, sorted."""
    return sorted(
        entry.name.removesuffix(".toml")
        for entry in _themes_dir().iterdir()
        if entry.name.endswith(".toml")
    )


def parse_theme(name: str, data: dict[str, Any]) -> Theme:
    """Validate raw token data; a missing role raises `ValueError` naming it."""
    missing = [role for role in _REQUIRED if role not in data]
    if missing:
        raise ValueError(f"Theme {name!r} is missing role(s): {', '.join(missing)}")
    return Theme(name=name, **data)


def load_theme(name: str) -> Theme:
    """Load a bundled theme by name; an unknown name raises `ValueError` listing the themes."""
    names = available_themes()
    if name not in names:
        raise ValueError(f"Unknown theme {name!r}; available: {', '.join(names)}")
    text = (_themes_dir() / f"{name}.toml").read_text(encoding="utf-8")
    return parse_theme(name, tomllib.loads(text))


def theme_css(theme: Theme) -> str:
    """CSS custom properties for the theme, scoped to `:root[data-theme="<name>"]`."""
    props = {role.replace("_", "-"): theme.color(role) for role in COLOR_ROLES}
    props |= {f"series-{i}": color for i, color in enumerate(theme.series, start=1)}
    props |= {
        "font-family": theme.font_family,
        "radius": f"{theme.radius_px}px",
        "space": f"{theme.space_px}px",
    }
    body = "\n".join(f"  --{key}: {value};" for key, value in props.items())
    return f':root[data-theme="{theme.name}"] {{\n{body}\n}}\n'
