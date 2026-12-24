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

import re
import tomllib
from importlib.resources import files
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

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
# Opaque hex (#rrggbb) or rgb()/rgba() with 0-255 channels and a 0-1 alpha; nothing else can
# reach generated CSS, figures or the PDF. Checked with `fullmatch` (no trailing newline).
_CHANNEL = r"\s*(?:25[0-5]|2[0-4]\d|1?\d?\d)\s*"
_COLOR_VALUE = re.compile(
    rf"#[0-9a-fA-F]{{6}}|rgb\({_CHANNEL},{_CHANNEL},{_CHANNEL}\)"
    rf"|rgba\({_CHANNEL},{_CHANNEL},{_CHANNEL},\s*(?:0|1|0?\.\d+|1\.0+)\s*\)"
)


def _check_color(field: str, value: str) -> str:
    if not _COLOR_VALUE.fullmatch(value):
        raise ValueError(f"{field}: {value!r} is not #rrggbb, rgb(...) or rgba(...)")
    return value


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

    @field_validator(*COLOR_ROLES)
    @classmethod
    def _color_value(cls, value: str, info: ValidationInfo) -> str:
        return _check_color(str(info.field_name), value)

    @field_validator("series")
    @classmethod
    def _series_values(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for i, color in enumerate(value, start=1):
            _check_color(f"series.{i}", color)
        return value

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
    """Validate raw token data; a missing role raises `ValueError` naming it.

    The theme name comes from the file name, so a `name` key in the data is rejected.
    """
    if "name" in data:
        raise ValueError(f"Theme {name!r}: 'name' is taken from the file name, remove the key")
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
