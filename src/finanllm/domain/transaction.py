"""The Transaction entity."""

import datetime
import hashlib
from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator

from finanllm.domain.categories import Category

MAX_ABS_AMOUNT = Decimal(10**13)
"""Exclusive bound on ``abs(amount)``: keeps 2-place quantizing and float edges total."""


def check_amount(value: Decimal) -> Decimal:
    """Reject non-finite amounts and amounts whose magnitude reaches ``MAX_ABS_AMOUNT``."""
    # Compare instead of abs(): abs() on a huge exponent can raise decimal.Overflow.
    if not value.is_finite() or not -MAX_ABS_AMOUNT < value < MAX_ABS_AMOUNT:
        raise ValueError(f"amount must be finite and below {MAX_ABS_AMOUNT:,} in magnitude")
    return value


def make_transaction_id(date: datetime.date, amount: Decimal, description: str) -> str:
    """Deterministic 16-hex-char id so re-ingesting the same record is idempotent."""
    raw = f"{date.isoformat()}|{amount:.2f}|{description.strip()}"
    return hashlib.sha1(raw.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


class Transaction(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    date: datetime.date
    amount: Decimal
    description: str
    category: Category | None = None
    source: str = "unknown"
    confidence: float | None = Field(default=None, ge=0, le=1)

    @field_validator("amount")
    @classmethod
    def _amount_in_range(cls, value: Decimal) -> Decimal:
        return check_amount(value)

    @field_validator("description")
    @classmethod
    def _description_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("description must not be blank")
        return value

    @property
    def is_income(self) -> bool:
        return self.amount > 0

    @property
    def is_expense(self) -> bool:
        return self.amount < 0

    @property
    def month(self) -> str:
        return self.date.strftime("%Y-%m")

    def with_category(self, category: Category, confidence: float | None) -> Self:
        data = {**self.model_dump(), "category": category, "confidence": confidence}
        return type(self).model_validate(data)
