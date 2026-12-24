"""Plotly and DataTable styling derived from a `Theme` (the Dash renderer's token mapping).

Every color here is resolved from a role, so switching the theme restyles every figure and
table without touching widgets, presenters or the back end.
"""

from typing import Any

import plotly.graph_objects as go

from finanllm.presentation.tokens import Theme
from finanllm.presentation.viewmodels import SeriesChart

GRAPH_CONFIG: Any = {"displayModeBar": False}
HOVER = "%{x}<br>R$ %{y:,.2f}<extra>%{fullData.name}</extra>"


def _ticks(theme: Theme) -> dict[str, Any]:
    return {"color": theme.ink_secondary, "size": 12}


def month_axis(theme: Theme, chart: SeriesChart) -> dict[str, Any]:
    """Category x-axis labelled `MM/AA` so twelve months fit without rotation."""
    return {
        "type": "category",
        "linecolor": theme.axis,
        "showgrid": False,
        "tickfont": _ticks(theme),
        "tickvals": list(chart.x),
        "ticktext": list(chart.x_labels),
        "tickangle": 0,
    }


def value_axis(theme: Theme) -> dict[str, Any]:
    """Numeric axis with a hairline grid and no zero line or axis line."""
    return {
        "gridcolor": theme.grid,
        "zeroline": False,
        "showline": False,
        "tickfont": _ticks(theme),
    }


def base_layout(theme: Theme, **overrides: Any) -> dict[str, Any]:
    """Shared Plotly layout: hairline y grid, tight margins, legend top-left, pt-BR separators."""
    layout: dict[str, Any] = {
        "font": {"family": theme.font_family, "color": theme.ink_secondary, "size": 12},
        "paper_bgcolor": theme.surface,
        "plot_bgcolor": theme.surface,
        "margin": {"l": 48, "r": 16, "t": 32, "b": 40},
        "separators": ",.",
        "legend": {
            "orientation": "h",
            "x": 0,
            "y": 1.12,
            "xanchor": "left",
            "font": _ticks(theme),
            "traceorder": "normal",
        },
        "xaxis": {"showgrid": False, "linecolor": theme.axis, "tickfont": _ticks(theme)},
        "yaxis": {**value_axis(theme), "gridwidth": 1},
        "bargap": 0.35,
        "bargroupgap": 0.1,
        "barcornerradius": 4,
        "hoverlabel": {"font": {"family": theme.font_family}},
    }
    layout.update(overrides)
    return layout


def table_header(theme: Theme) -> dict[str, str]:
    return {"fontWeight": "600", "backgroundColor": theme.surface, "color": theme.ink_secondary}


def table_cell(theme: Theme, **extra: Any) -> dict[str, Any]:
    """Base DataTable cell: theme font, primary ink on the surface plane."""
    return {
        "fontFamily": theme.font_family,
        "color": theme.ink_primary,
        "backgroundColor": theme.surface,
        "textAlign": "left",
        "padding": "8px 6px",
        **extra,
    }


def series_figure(chart: SeriesChart, theme: Theme, height: int) -> go.Figure:
    """Grouped (or stacked) monthly bars; each series colored by its role."""
    # Stacked segments get a 2px surface-colored gap so adjacent fills stay distinguishable.
    line = {"width": 2, "color": theme.surface} if chart.stacked else None
    fig = go.Figure(
        [
            go.Bar(
                x=list(chart.x),
                y=[float(v) for v in s.values],  # float only at the Plotly boundary
                name=s.name,
                marker={"color": theme.color(s.role), **({"line": line} if line else {})},
                hovertemplate=HOVER,
            )
            for s in chart.series
        ]
    )
    fig.update_layout(
        **base_layout(
            theme,
            barmode="stack" if chart.stacked else "group",
            xaxis=month_axis(theme, chart),
        ),
        height=height,
    )
    return fig
