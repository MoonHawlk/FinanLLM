"""Rules every renderer obeys, independent of any UI or PDF library.

Color policy — color follows the entity, never its rank:
  - the 7 most frequent expense categories of the sample take fixed slots `series.1`..`series.7`;
    every other category folds into `other` (a neutral, not a slot). Filters never repaint.
  - income is `series.1`, expenses `series.2`; single-series charts use `series.1`.
  - money sign (`SIGN_ROLES`, data shared by every renderer): positive -> `good`,
    negative -> `critical`, zero -> `ink_primary`.

Format policy — pt-BR: `R$ 1.234,56`, `+12,3%`, `05/03/2024`, month ticks `03/24`; a missing
value is `MISSING` (an em dash), a constant so print renderers can substitute it. A value that
rounds to zero shows as zero (never `-0,0%`), and a delta that rounds to zero is not shown.
Exception: sortable DataTables show ISO `YYYY-MM-DD` dates so native sort is chronological.

Accessibility policy — identity is never carried by color alone: deltas carry a sign and the
renderer adds a direction glyph (`UP_GLYPH`/`DOWN_GLYPH`, kept out of view-model text);
charts carry legends or labels, money carries its sign, and every chart has a table view
(the transactions table).
"""

import datetime
import math
from decimal import ROUND_HALF_EVEN, Decimal

from finanllm.domain import Category

INCOME_ROLE = "series.1"
EXPENSE_ROLE = "series.2"
SINGLE_SERIES_ROLE = "series.1"
OTHER_ROLE = "other"
OTHER_LABEL = "Outros"
UP_GLYPH = "▲"
DOWN_GLYPH = "▼"
MISSING = "—"
SIGN_ROLES: dict[int, str] = {1: "good", -1: "critical", 0: "ink_primary"}

CATEGORY_SLOTS: dict[Category, int] = {
    Category.ALIMENTACAO: 1,
    Category.COMPRAS: 2,
    Category.TRANSFERENCIAS: 3,
    Category.MERCADO: 4,
    Category.SAUDE: 5,
    Category.TELEFONE: 6,
    Category.MORADIA: 7,
}
_BY_VALUE = {c.value: slot for c, slot in CATEGORY_SLOTS.items()}


def series_role_for(category: Category | str) -> str:
    """Fixed color role for a category (or its value); unmapped categories -> `other`."""
    slot = _BY_VALUE.get(str(category))
    return f"series.{slot}" if slot is not None else OTHER_ROLE


def amount_role(amount: Decimal) -> str:
    """Ink role for a signed amount, from `SIGN_ROLES`."""
    return SIGN_ROLES[(amount > 0) - (amount < 0)]


def brl(value: Decimal | float) -> str:
    """Format as Brazilian currency: `R$ 1.234,56`; negatives as `-R$ 1.234,56`."""
    amount = Decimal(str(value)) if isinstance(value, float) else value
    cents = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    text = f"{abs(cents):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"-R$ {text}" if cents < 0 else f"R$ {text}"


def _round_pct(value: float) -> float:
    """One decimal, and a value that rounds to zero is plain zero (never `-0,0%`)."""
    rounded = round(value, 1)
    return 0.0 if rounded == 0 else rounded


def pct(value: float | None) -> str:
    """Signed percentage with one decimal and a comma; `None` or non-finite -> an em dash."""
    if value is None or not math.isfinite(value):
        return MISSING
    return f"{_round_pct(value):+.1f}%".replace(".", ",")


def pct_plain(value: float | None) -> str:
    """Unsigned-by-default percentage (`-` only when negative), one decimal and a comma."""
    if value is None or not math.isfinite(value):
        return MISSING
    return f"{_round_pct(value):.1f}%".replace(".", ",")


def fmt_date(value: datetime.date) -> str:
    """`dd/mm/YYYY`."""
    return value.strftime("%d/%m/%Y")


def fmt_month(month: str) -> str:
    """Compact month tick: `2024-03` -> `03/24`."""
    return f"{month[5:7]}/{month[2:4]}"


def fmt_month_long(month: str) -> str:
    """`2024-03` -> `03/2024`."""
    return f"{month[5:7]}/{month[:4]}"


def fmt_count(value: int) -> str:
    """Integer with `.` as the thousands separator."""
    return f"{value:,}".replace(",", ".")
