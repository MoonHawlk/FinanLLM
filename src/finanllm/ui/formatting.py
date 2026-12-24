"""pt-BR number formatting."""

from decimal import ROUND_HALF_EVEN, Decimal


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
