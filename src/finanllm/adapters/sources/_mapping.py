"""Shared row -> Transaction mapping, reused by every tabular source."""

import datetime
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from finanllm.domain import Transaction, make_transaction_id, parse_category

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y")


@dataclass(frozen=True)
class CsvColumns:
    date: str = "Data"
    amount: str = "Valor"
    description: str = "Descrição"
    category: str | None = "Categoria"
    id: str | None = "ID"


def parse_amount(value: Any, decimal: str = ".") -> Decimal:
    """Accept Decimal/int/float natively or text; with decimal="," strip '.' thousands."""
    if isinstance(value, bool):
        raise ValueError(f"invalid amount: {value!r}")
    if isinstance(value, Decimal | int | float):
        result = value if isinstance(value, Decimal) else Decimal(str(value))
        if not result.is_finite():
            raise ValueError(f"invalid amount: {value!r}")
        return result
    text = str(value).strip()
    if decimal == ",":
        text = text.replace(".", "").replace(",", ".")
    try:
        result = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid amount: {value!r}") from exc
    if not result.is_finite():
        raise ValueError(f"invalid amount: {value!r}")
    return result


def parse_date(value: Any) -> datetime.date:
    """Accept date/datetime natively or text as YYYY-MM-DD or DD/MM/YYYY."""
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"invalid date: {value!r}")


def _required(row: Mapping[str, Any], key: str) -> Any:
    try:
        return row[key]
    except KeyError:
        raise ValueError(f"missing column {key!r}") from None


def row_to_transaction(
    row: Mapping[str, Any], columns: CsvColumns, source: str, decimal: str = "."
) -> Transaction:
    """Build a Transaction from a row; raises ValueError (incl. pydantic) if invalid."""
    date = parse_date(_required(row, columns.date))
    amount = parse_amount(_required(row, columns.amount), decimal)
    description = str(_required(row, columns.description) or "").strip()
    raw_id = row.get(columns.id) if columns.id else None
    tx_id = str(raw_id).strip() if raw_id is not None and str(raw_id).strip() else None
    raw_category = row.get(columns.category) if columns.category else None
    return Transaction(
        id=tx_id or make_transaction_id(date, amount, description),
        date=date,
        amount=amount,
        description=description,
        category=parse_category(None if raw_category is None else str(raw_category)),
        source=source,
    )
