"""Request and response models. Money is float rounded to 2 decimals at this edge."""

import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator

from finanllm.domain import Category, Transaction, make_transaction_id, parse_category
from finanllm.domain.metrics import MonthPoint, Summary
from finanllm.ports.llm import Prediction
from finanllm.services import IngestReport


def money(value: Decimal) -> float:
    """Round to cents for JSON; total, so a huge stored amount can never fail a response."""
    try:
        return float(round(value, 2))
    except (InvalidOperation, OverflowError):
        return round(float(value), 2)


class HealthOut(BaseModel):
    status: str
    transactions: int


class SummaryOut(BaseModel):
    income: float
    expenses: float
    balance: float
    savings_rate: float | None
    count: int

    @classmethod
    def from_domain(cls, s: Summary) -> Self:
        return cls(
            income=money(s.income),
            expenses=money(s.expenses),
            balance=money(s.balance),
            savings_rate=s.savings_rate,
            count=s.count,
        )


class TransactionOut(BaseModel):
    id: str
    date: datetime.date
    amount: float
    description: str
    category: Category | None
    source: str
    confidence: float | None

    @classmethod
    def from_domain(cls, tx: Transaction) -> Self:
        return cls(
            id=tx.id,
            date=tx.date,
            amount=money(tx.amount),
            description=tx.description,
            category=tx.category,
            source=tx.source,
            confidence=tx.confidence,
        )


class CategoryAmountOut(BaseModel):
    category: Category
    amount: float


class MonthPointOut(BaseModel):
    month: str
    income: float
    expenses: float
    balance: float

    @classmethod
    def from_domain(cls, p: MonthPoint) -> Self:
        return cls(
            month=p.month,
            income=money(p.income),
            expenses=money(p.expenses),
            balance=money(p.balance),
        )


class TransactionIn(BaseModel):
    date: datetime.date
    # At most 13 integer digits and cents: keeps every aggregate quantizable (no 500s later).
    amount: Decimal = Field(allow_inf_nan=False, max_digits=15, decimal_places=2)
    description: str = Field(min_length=1, max_length=500)
    category: str | None = Field(default=None, description="Unknown values map to uncategorized.")
    id: str | None = Field(
        default=None, max_length=100, description="Generated from the content when absent."
    )
    source: str = Field(default="api", max_length=100)

    @field_validator("description")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("description must not be blank")
        return value

    def to_domain(self) -> Transaction:
        return Transaction(
            id=self.id or make_transaction_id(self.date, self.amount, self.description),
            date=self.date,
            amount=self.amount,
            description=self.description,
            category=parse_category(self.category),
            source=self.source,
        )


class IngestReportOut(BaseModel):
    read: int
    added: int
    classified: int
    skipped: int = 0  # rows the source had to drop (always 0 for validated pushes)

    @classmethod
    def from_domain(cls, r: IngestReport) -> Self:
        return cls(read=r.read, added=r.added, classified=r.classified, skipped=r.skipped)


# Same bounds as every other description input (TransactionIn, RedactIn, MCP, dashboard).
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ClassifyIn(BaseModel):
    descriptions: list[Description] = Field(min_length=1, max_length=100)


class PredictionOut(BaseModel):
    category: Category
    confidence: float
    rationale: str

    @classmethod
    def from_domain(cls, p: Prediction) -> Self:
        return cls(category=p.category, confidence=p.confidence, rationale=p.rationale)


class RedactIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class RedactOut(BaseModel):
    redacted: str
