"""Rules every renderer obeys, independent of any UI or PDF library.

Color policy — color follows the entity, never its rank:
  - the 7 most frequent expense categories of the sample take fixed slots `series.1`..`series.7`;
    every other category folds into `other` (a neutral, not a slot). Filters never repaint.
  - income is `series.1`, expenses `series.2`; single-series charts use `series.1`.
  - money sign: positive -> `good`, negative -> `critical`, zero -> `ink_primary`.

Format policy — pt-BR: `R$ 1.234,56`, `+12,3%`, `05/03/2024`, month ticks `03/24`.

Accessibility policy — identity is never carried by color alone: deltas carry an arrow glyph
(`UP_GLYPH`/`DOWN_GLYPH`) and a sign, charts carry legends or labels, money carries its sign,
and every chart has a table view (the transactions table).
"""

import datetime
from decimal import ROUND_HALF_EVEN, Decimal

from finanllm.domain import Category

INCOME_ROLE = "series.1"
EXPENSE_ROLE = "series.2"
SINGLE_SERIES_ROLE = "series.1"
OTHER_ROLE = "other"
OTHER_LABEL = "Outros"
UP_GLYPH = "▲"
DOWN_GLYPH = "▼"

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
    """Ink role for a signed amount."""
    if amount > 0:
        return "good"
    if amount < 0:
        return "critical"
    return "ink_primary"


def brl(value: Decimal | float) -> str:
    """Format as Brazilian currency: `R$ 1.234,56`; negatives as `-R$ 1.234,56`."""
    amount = Decimal(str(value)) if isinstance(value, float) else value
    cents = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    text = f"{abs(cents):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"-R$ {text}" if cents < 0 else f"R$ {text}"


def pct(value: float | None) -> str:
    """Signed percentage with one decimal and a comma; `None` -> an em dash."""
    if value is None:
        return "—"
    return f"{value:+.1f}%".replace(".", ",")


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
