from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from finanllm.domain import Category, Transaction, make_transaction_id


def _tx(amount: str = "-10.00", description: str = "Mercado X") -> Transaction:
    return Transaction(
        id="a", date=date(2024, 4, 12), amount=Decimal(amount), description=description
    )


def test_blank_description_is_rejected() -> None:
    with pytest.raises(ValidationError):
        _tx(description="  ")


def test_description_is_stripped() -> None:
    assert _tx(description="  Pix  ").description == "Pix"


def test_month_and_direction_properties() -> None:
    tx = _tx("-10.00")
    assert tx.month == "2024-04"
    assert tx.is_expense and not tx.is_income
    assert _tx("5").is_income


def test_amount_is_coerced_to_decimal_without_quantizing() -> None:
    tx = Transaction(id="a", date=date(2024, 1, 1), amount=-3, description="x")  # type: ignore[arg-type]
    assert tx.amount == Decimal(-3)
    assert isinstance(tx.amount, Decimal)


def test_confidence_must_be_between_zero_and_one() -> None:
    with pytest.raises(ValidationError):
        Transaction(
            id="a", date=date(2024, 1, 1), amount=Decimal(1), description="x", confidence=1.5
        )


def test_with_category_returns_new_instance() -> None:
    tx = _tx()
    out = tx.with_category(Category.MERCADO, 0.9)
    assert out.category is Category.MERCADO and out.confidence == 0.9
    assert tx.category is None


def test_transaction_is_frozen() -> None:
    with pytest.raises(ValidationError):
        _tx().description = "other"  # type: ignore[misc]


def test_make_transaction_id_is_stable_and_16_chars() -> None:
    a = make_transaction_id(date(2024, 4, 12), Decimal("-1467.52"), "IOF")
    b = make_transaction_id(date(2024, 4, 12), Decimal("-1467.52"), " IOF ")
    assert a == b
    assert len(a) == 16
    assert a != make_transaction_id(date(2024, 4, 13), Decimal("-1467.52"), "IOF")


def test_with_category_validates_confidence() -> None:
    with pytest.raises(ValidationError):
        _tx().with_category(Category.MERCADO, 1.5)


def test_with_category_rejects_unknown_category() -> None:
    with pytest.raises(ValidationError):
        _tx().with_category("Lazer", 0.5)  # type: ignore[arg-type]


@pytest.mark.parametrize("amount", ["1e13", "-1e13", "1e30", "10000000000000.00", "1e999999999"])
def test_amount_at_or_above_bound_is_rejected(amount: str) -> None:
    with pytest.raises(ValidationError, match="amount"):
        _tx(amount)


@pytest.mark.parametrize("amount", ["9999999999999.99", "-9999999999999.99", "0"])
def test_amount_below_bound_is_accepted(amount: str) -> None:
    assert _tx(amount).amount == Decimal(amount)


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-Infinity", "sNaN"])
def test_non_finite_amount_is_rejected(amount: str) -> None:
    with pytest.raises(ValidationError):
        _tx(amount)
