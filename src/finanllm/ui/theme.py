"""Visual tokens for the dashboard (light mode only).

Plotly bakes colors into each figure's JSON, so a dark theme would need every figure
rebuilt per theme; it is a roadmap item, not part of Phase 1. The same tokens are mirrored
as CSS custom properties in `assets/style.css`.

Color follows the entity, never its rank: `CATEGORY_COLORS` is a fixed mapping, so a filter
never repaints a surviving category. The 7 most frequent expense categories of the sample
data take slots 1-7; everything else folds into a neutral "Outros" gray (not a slot).
"""

from typing import Any

from finanllm.domain import Category

SURFACE = "#ffffff"
PAGE = "#f9f9f9"
INK = "#191919"
INK_SECONDARY = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
GOOD = "#006c10"
CRITICAL = "#dc3c3d"
OTHER_GRAY = "#9c9c9c"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'

# Validated categorical palette, fixed order; never cycled, never extended.
SLOT_BLUE = "#257de0"
SLOT_ORANGE = "#f47230"
SLOTS = (
    SLOT_BLUE,
    SLOT_ORANGE,
    "#00b894",
    "#f2a600",
    "#ee7fac",
    "#008a17",
    "#6a4ce2",
    "#ec4647",
)

INCOME_COLOR = SLOT_BLUE
EXPENSE_COLOR = SLOT_ORANGE

CATEGORY_COLORS: dict[Category, str] = {
    Category.ALIMENTACAO: SLOTS[0],
    Category.COMPRAS: SLOTS[1],
    Category.TRANSFERENCIAS: SLOTS[2],
    Category.MERCADO: SLOTS[3],
    Category.SAUDE: SLOTS[4],
    Category.TELEFONE: SLOTS[5],
    Category.MORADIA: SLOTS[6],
}
OTHER_LABEL = "Outros"

TABLE_HEADER: dict[str, str] = {
    "fontWeight": "600",
    "backgroundColor": SURFACE,
    "color": INK_SECONDARY,
}

GRAPH_CONFIG: Any = {"displayModeBar": False}


def month_axis(months: list[str]) -> dict[str, Any]:
    """Category x-axis labelled `MM/AA` so twelve months fit without rotation."""
    return {
        "type": "category",
        "linecolor": AXIS,
        "showgrid": False,
        "tickfont": {"color": INK_SECONDARY, "size": 12},
        "tickvals": months,
        "ticktext": [f"{m[5:7]}/{m[2:4]}" for m in months],
        "tickangle": 0,
    }


def base_layout(**overrides: Any) -> dict[str, Any]:
    """Shared Plotly layout: hairline y grid, tight margins, legend top-left, pt-BR separators."""
    layout: dict[str, Any] = {
        "font": {"family": FONT, "color": INK_SECONDARY, "size": 12},
        "paper_bgcolor": SURFACE,
        "plot_bgcolor": SURFACE,
        "margin": {"l": 48, "r": 16, "t": 32, "b": 40},
        "separators": ",.",
        "legend": {
            "orientation": "h",
            "x": 0,
            "y": 1.12,
            "xanchor": "left",
            "font": {"color": INK_SECONDARY, "size": 12},
            "traceorder": "normal",
        },
        "xaxis": {
            "showgrid": False,
            "linecolor": AXIS,
            "tickfont": {"color": INK_SECONDARY, "size": 12},
        },
        "yaxis": {
            "gridcolor": GRID,
            "gridwidth": 1,
            "zeroline": False,
            "showline": False,
            "tickfont": {"color": INK_SECONDARY, "size": 12},
        },
        "bargap": 0.35,
        "bargroupgap": 0.1,
        "barcornerradius": 4,
        "hoverlabel": {"font": {"family": FONT}},
    }
    layout.update(overrides)
    return layout
