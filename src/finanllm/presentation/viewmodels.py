"""Renderer-neutral view models.

Built by `presenters` from an `InsightsView`; rendered by `finanllm.ui` (Dash) and, later,
`finanllm.reports` (PDF). Money stays `Decimal`; colors are role names resolved by a `Theme`
at render time, never hex. Each model also carries the pt-BR display text, so every renderer
shows the same words and numbers.

Text rule: view-model text carries no decorative glyphs (direction arrows are added by the
renderer from `Delta.up`). The only non-Latin-1 character a renderer may meet is
`policies.MISSING` (an em dash), which print renderers may substitute; they must not assume
any other non-Latin-1 glyph.
"""

import datetime
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

ColumnKind = Literal["text", "date", "money"]


@dataclass(frozen=True)
class Delta:
    """Month-over-month change: signed, glyph-free text colored by `role` (`good`/`critical`).

    Renderers add the direction glyph from `up` so color is never the only signal.
    """

    text: str
    up: bool
    role: str


@dataclass(frozen=True)
class KpiTile:
    id: str
    label: str
    value: Decimal | float | int | None
    display: str
    delta: Delta | None = None
    hero: bool = False


@dataclass(frozen=True)
class Series:
    """One series; `displays` are the pt-BR formatted `values` (for hover text and labels)."""

    name: str
    role: str
    values: tuple[Decimal, ...]
    displays: tuple[str, ...]


@dataclass(frozen=True)
class SeriesChart:
    """Bars over months. `x` holds `YYYY-MM` keys, `x_labels` their display ticks."""

    x: tuple[str, ...]
    x_labels: tuple[str, ...]
    series: tuple[Series, ...]
    stacked: bool = False

    @property
    def is_empty(self) -> bool:
        return not self.x or not self.series


@dataclass(frozen=True)
class Bar:
    label: str
    value: Decimal
    display: str


@dataclass(frozen=True)
class BarList:
    """Ranked horizontal bars, largest first, all in one color role."""

    bars: tuple[Bar, ...]
    role: str

    @property
    def is_empty(self) -> bool:
        return not self.bars


@dataclass(frozen=True)
class Column:
    id: str
    name: str
    kind: ColumnKind = "text"

    @property
    def align(self) -> Literal["left", "right"]:
        return "right" if self.kind == "money" else "left"


@dataclass(frozen=True)
class Cell:
    """`value` is the raw datum (for sorting), `display` its formatted text, `role` its ink.

    Money cells always carry their sign role (`policies.amount_role`).
    """

    value: str | Decimal | datetime.date
    display: str
    role: str = "ink_primary"


@dataclass(frozen=True)
class TableModel:
    columns: tuple[Column, ...]
    rows: tuple[tuple[Cell, ...], ...]

    @property
    def is_empty(self) -> bool:
        return not self.rows


@dataclass(frozen=True)
class ReportModel:
    """Executive report: period, active filters, KPIs, monthly chart, top categories/expenses."""

    title: str
    period: str
    filters: tuple[str, ...]
    kpis: tuple[KpiTile, ...]
    monthly: SeriesChart
    top_categories: BarList
    top_expenses: TableModel
    note: str
