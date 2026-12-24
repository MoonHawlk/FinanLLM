"""PDF executive report: a second renderer over `ReportModel`, drawn with theme roles only.

A4 portrait (fixed-size content: one page, never more than two), core font Helvetica
(Latin-1). Every string passes through `sanitize`, so a glyph outside Latin-1 can never
break the document. Charts are vector rectangles; deltas carry a sign in text plus a small
triangle, so color is never the only signal. `fpdf2` is the optional `pdf` extra and is
imported lazily.
"""

import datetime
import re
from typing import Any

from finanllm.errors import MissingExtraError
from finanllm.presentation import copy
from finanllm.presentation.policies import MISSING, fmt_date
from finanllm.presentation.tokens import Theme
from finanllm.presentation.viewmodels import BarList, KpiTile, ReportModel, SeriesChart, TableModel

PAGE_W = 210.0
MARGIN = 15.0
CONTENT_W = PAGE_W - 2 * MARGIN
FONT = "Helvetica"
MAX_CATEGORIES = 8
_ELLIPSIS = "..."
_DIGITS = re.compile(r"\d+")


def sanitize(text: str) -> str:
    """Latin-1 safe text: the missing-value dash becomes '-', any other stray glyph '?'."""
    return text.replace(MISSING, "-").encode("latin-1", errors="replace").decode("latin-1")


def _rgb(theme: Theme, role: str) -> tuple[int, int, int]:
    value = theme.color(role)
    if value.startswith("#"):
        return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16)
    r, g, b = (int(n) for n in _DIGITS.findall(value)[:3])
    return r, g, b


def _load_fpdf() -> Any:
    try:
        import fpdf
    except ImportError as exc:
        raise MissingExtraError("pdf", "PDF reports") from exc
    return fpdf


class _Canvas:
    """Thin drawing helper: role-colored primitives with sanitized text, in millimetres."""

    def __init__(self, pdf: Any, theme: Theme) -> None:
        self.pdf = pdf
        self.theme = theme

    def text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        size: float = 9,
        bold: bool = False,
        role: str = "ink_primary",
        align: str = "left",
        max_w: float | None = None,
        min_size: float = 6,
    ) -> None:
        """Draw text with its baseline at `y`; shrink to `max_w`, or truncate at 6 pt."""
        pdf = self.pdf
        text = sanitize(text)
        pdf.set_font(FONT, "B" if bold else "", size)
        if max_w is not None:
            while pdf.get_string_width(text) > max_w and size > min_size:
                size -= 0.5
                pdf.set_font(FONT, "B" if bold else "", size)
            while pdf.get_string_width(text) > max_w and len(text) > len(_ELLIPSIS):
                text = text[: -len(_ELLIPSIS) - 1].rstrip() + _ELLIPSIS
        width = pdf.get_string_width(text)
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
        pdf.set_text_color(*_rgb(self.theme, role))
        pdf.text(x, y, text)

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str | None = None,
        line: str | None = None,
    ) -> None:
        pdf = self.pdf
        if fill:
            pdf.set_fill_color(*_rgb(self.theme, fill))
        if line:
            pdf.set_draw_color(*_rgb(self.theme, line))
        style = ("D" if line else "") + ("F" if fill else "")
        pdf.rect(x, y, w, h, style=style)

    def hline(self, x1: float, x2: float, y: float, role: str, width: float = 0.2) -> None:
        self.pdf.set_draw_color(*_rgb(self.theme, role))
        self.pdf.set_line_width(width)
        self.pdf.line(x1, y, x2, y)

    def triangle(self, x: float, y: float, size: float, up: bool, role: str) -> None:
        """Small direction marker with its top-left at (x, y)."""
        tip, base = (y, y + size) if up else (y + size, y)
        self.pdf.set_fill_color(*_rgb(self.theme, role))
        self.pdf.polygon([(x, base), (x + size, base), (x + size / 2, tip)], style="F")


def _header(c: _Canvas, model: ReportModel, generated: datetime.date) -> float:
    c.rect(0, 0, PAGE_W, 34, fill="ink_primary")
    x = MARGIN
    c.text(x, 14, copy.REPORT_PDF_TITLE, size=17, bold=True, role="surface")
    c.text(x, 21, f"{copy.REPORT_PERIOD_LABEL}: {model.period}", size=10, role="surface")
    filters = "; ".join(model.filters) or "sem filtros"
    c.text(
        x, 27, f"{copy.REPORT_FILTERS_LABEL}: {filters}", size=8, role="surface", max_w=CONTENT_W
    )
    c.text(
        PAGE_W - MARGIN,
        14,
        f"{copy.REPORT_GENERATED_LABEL} {fmt_date(generated)}",
        size=8,
        role="surface",
        align="right",
    )
    return 42.0


def _section(c: _Canvas, y: float, title: str) -> float:
    c.text(MARGIN, y, title, size=11, bold=True)
    c.hline(MARGIN, MARGIN + CONTENT_W, y + 1.8, "border")
    return y + 6


def _kpi_row(c: _Canvas, tiles: tuple[KpiTile, ...], y: float) -> float:
    hero_w = 44.0
    gap = 3.0
    others = [t for t in tiles if not t.hero]
    small_w = (CONTENT_W - hero_w - gap * len(others)) / max(len(others), 1)
    height = 24.0
    x = MARGIN
    for tile in tiles:
        w = hero_w if tile.hero else small_w
        c.rect(x, y, w, height, fill="surface", line="border")
        pad = 2.5
        c.text(x + pad, y + 6, tile.label, size=7.5, role="ink_secondary", max_w=w - 2 * pad)
        c.text(
            x + pad,
            y + 14.5,
            tile.display,
            size=16 if tile.hero else 11,
            bold=True,
            max_w=w - 2 * pad,
        )
        if tile.delta:
            c.triangle(x + pad, y + 18.3, 2.2, tile.delta.up, tile.delta.role)
            c.text(
                x + pad + 3.4,
                y + 20.5,
                tile.delta.text,
                size=6.5,
                role=tile.delta.role,
                max_w=w - 2 * pad - 3.4,
                min_size=5,
            )
        x += w + gap
    return y + height + 8


def _monthly_chart(c: _Canvas, chart: SeriesChart, y: float) -> float:
    y = _section(c, y, copy.TITLES["monthly_trend"])
    # Legend: one swatch per series, name beside it.
    lx = MARGIN
    for s in chart.series:
        c.rect(lx, y - 0.5, 3, 3, fill=s.role)
        c.text(lx + 4.5, y + 2, s.name, size=8)
        lx += 28
    area_top, area_h = y + 8, 42.0
    base = area_top + area_h
    all_values = [v for s in chart.series for v in s.values]
    top = max(all_values, default=0)
    peak = next(
        (s.displays[i] for s in chart.series for i, v in enumerate(s.values) if v == top), ""
    )
    left = MARGIN + 22  # room for the axis label
    c.hline(left, MARGIN + CONTENT_W, area_top, "grid")
    c.text(left - 2, area_top + 1, peak, size=7, role="ink_secondary", align="right")
    count = len(chart.x)
    slot = (MARGIN + CONTENT_W - left) / max(count, 1)
    bar_w = min(slot * 0.38, 9.0)
    for i, label in enumerate(chart.x_labels):
        cx = left + slot * (i + 0.5)
        for j, s in enumerate(chart.series):
            h = float(s.values[i] / top) * area_h if top else 0.0
            x = cx - bar_w + j * bar_w
            if h > 0:
                c.rect(x, base - h, bar_w, h, fill=s.role)
        step = max(1, round(26 / slot)) if slot < 26 else 1
        if i % step == 0:
            c.text(cx, base + 5, label, size=7.5, role="ink_secondary", align="center")
    c.hline(left, MARGIN + CONTENT_W, base, "axis", 0.4)
    return base + 12


def _category_bars(c: _Canvas, bars: BarList, y: float) -> float:
    y = _section(c, y, copy.REPORT_CATEGORIES_LABEL)
    shown = bars.bars[:MAX_CATEGORIES]
    label_w, value_w = 52.0, 30.0
    track = CONTENT_W - label_w - value_w
    top = max((b.value for b in shown), default=0)
    for b in shown:
        c.text(MARGIN, y + 3, b.label, size=8.5, max_w=label_w - 2)
        w = float(b.value / top) * track if top else 0.0
        c.rect(MARGIN + label_w, y, max(w, 0.4), 4, fill=bars.role)
        c.text(MARGIN + label_w + w + 2, y + 3, b.display, size=8.5)
        y += 6.2
    return y + 6


def _expenses_table(c: _Canvas, table: TableModel, y: float) -> float:
    y = _section(c, y, copy.REPORT_EXPENSES_LABEL)
    right = MARGIN + CONTENT_W
    for col, x, align in (
        (table.columns[0], MARGIN, "left"),
        (table.columns[1], MARGIN + 26, "left"),
        (table.columns[2], right, "right"),
    ):
        c.text(x, y + 2, col.name, size=8, bold=True, role="ink_secondary", align=align)
    y += 5
    for date, description, amount in table.rows:
        c.text(MARGIN, y + 3, date.display, size=8.5)
        c.text(MARGIN + 26, y + 3, description.display, size=8.5, max_w=CONTENT_W - 26 - 40)
        c.text(right, y + 3, amount.display, size=8.5, role=amount.role, align="right")
        y += 6
        c.hline(MARGIN, right, y, "grid")
    return y + 6


def render_pdf(
    model: ReportModel, theme: Theme, *, generated: datetime.date | None = None
) -> bytes:
    """Render the executive report to PDF bytes (A4, at most two pages)."""
    base: Any = _load_fpdf().FPDF
    when = generated or datetime.date.today()
    note = sanitize(model.note)

    class _Document(base):  # type: ignore[misc]
        def footer(self) -> None:
            canvas = _Canvas(self, theme)
            canvas.hline(MARGIN, MARGIN + CONTENT_W, 276, "border")
            self.set_xy(MARGIN, 278)
            self.set_font(FONT, "", 7)
            self.set_text_color(*_rgb(theme, "ink_secondary"))
            self.multi_cell(CONTENT_W - 25, 3.2, note)
            # `cell` (not `text`) so fpdf2 substitutes the {nb} total-pages alias.
            self.set_xy(MARGIN + CONTENT_W - 25, 278)
            self.set_font(FONT, "", 8)
            self.cell(25, 3.2, f"Página {self.page_no()}/{{nb}}", align="R")

    pdf = _Document(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=24)
    pdf.set_title(sanitize(copy.REPORT_PDF_TITLE))
    pdf.set_creator("FinanLLM")
    pdf.alias_nb_pages()
    pdf.add_page()
    canvas = _Canvas(pdf, theme)
    y = _header(canvas, model, when)
    if not model.kpis:
        canvas.text(
            PAGE_W / 2, 110, copy.REPORT_EMPTY, size=13, role="ink_secondary", align="center"
        )
        return bytes(pdf.output())
    y = _kpi_row(canvas, model.kpis, y)
    y = _monthly_chart(canvas, model.monthly, y)
    y = _category_bars(canvas, model.top_categories, y)
    _expenses_table(canvas, model.top_expenses, y)
    return bytes(pdf.output())
