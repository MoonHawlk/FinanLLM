"""Shared row -> Transaction mapping, reused by every tabular source."""

import datetime
import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from finanllm.domain import Transaction, check_amount, make_transaction_id, parse_category

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y")
# decimal=",": optional sign, digits with optional "." thousands groups of 3, optional ",fraction".
_COMMA_DECIMAL = re.compile(r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?")
MAX_DESCRIPTION_LENGTH = 500
_TRAILING_NUMBER_PARTS = "0123456789 .,-/()+*#:\t"


@dataclass(frozen=True)
class CsvColumns:
    date: str = "Data"
    amount: str = "Valor"
    description: str = "Descrição"
    category: str | None = "Categoria"
    id: str | None = "ID"


def _bounded(result: Decimal, value: Any) -> Decimal:
    try:
        return check_amount(result)
    except ValueError:
        raise ValueError(f"invalid amount: {value!r}") from None


def parse_amount(value: Any, decimal: str = ".") -> Decimal:
    """Accept Decimal/int/float natively, or text in the configured decimal format.

    With ``decimal=","`` the text must look Brazilian (``1.234,56``, ``-45,90``, ``1234``):
    a dot-decimal value such as ``-1467.52`` raises instead of silently becoming ``-146752``.
    Non-finite values and magnitudes at or above the domain bound raise ``ValueError``.
    """
    if isinstance(value, bool):
        raise ValueError(f"invalid amount: {value!r}")
    if isinstance(value, Decimal | int | float):
        try:
            result = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, ValueError, OverflowError) as exc:
            raise ValueError(f"invalid amount: {value!r}") from exc
        return _bounded(result, value)
    text = str(value).strip()
    if decimal == ",":
        if not _COMMA_DECIMAL.fullmatch(text):
            raise ValueError(f"invalid amount for decimal ',': {value!r}")
        text = text.replace(".", "").replace(",", ".")
    try:
        result = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid amount: {value!r}") from exc
    return _bounded(result, value)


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


def clip_description(text: str, limit: int = MAX_DESCRIPTION_LENGTH) -> str:
    """Bound a description to ``limit`` chars without leaving a fragment of an identifier.

    A plain slice could cut a CPF, card or e-mail in half, and the fragment would then
    escape redaction. So a cut drops the partial last token and any trailing digit groups.
    """
    text = text.strip()
    if len(text) <= limit:
        return text
    head = text[:limit]
    if not text[limit].isspace():
        head = head.rsplit(None, 1)[0] if any(c.isspace() for c in head) else ""
    return head.rstrip(_TRAILING_NUMBER_PARTS)


def duplicate_transaction_id(
    date: datetime.date, amount: Decimal, description: str, occurrence: int
) -> str:
    """16-hex id of the ``occurrence``-th (>= 2) identical row; no description can forge it.

    ``make_transaction_id`` hashes ``<iso date>|...``, which always starts with a digit.
    This hash input starts with ``dup|<n>|``, and ``<n>`` holds no ``|``, so it never
    equals any ``make_transaction_id`` input nor another occurrence's input.
    """
    raw = f"dup|{occurrence}|{date.isoformat()}|{amount:.2f}|{description.strip()}"
    return hashlib.sha1(raw.encode("utf-8"), usedforsecurity=False).hexdigest()[:16]


class IdDisambiguator:
    """Gives the n-th identical (date, amount, description) row of one read a distinct id.

    Create one per ``read()``: the first occurrence keeps its plain derived id, and the
    n-th duplicate gets the same id on every re-read, so re-ingesting stays idempotent.
    """

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def __call__(self, base_id: str, date: datetime.date, amount: Decimal, description: str) -> str:
        n = self._seen.get(base_id, 0) + 1
        self._seen[base_id] = n
        return base_id if n == 1 else duplicate_transaction_id(date, amount, description, n)


def row_to_transaction(
    row: Mapping[str, Any],
    columns: CsvColumns,
    source: str,
    decimal: str = ".",
    *,
    ids: IdDisambiguator | None = None,
) -> Transaction:
    """Build a Transaction from a row; raises ValueError (incl. pydantic) if invalid.

    Without an id column the id is derived from date, amount and the full description;
    pass ``ids`` to keep identical rows of one read apart.
    """
    date = parse_date(_required(row, columns.date))
    amount = parse_amount(_required(row, columns.amount), decimal)
    description = str(_required(row, columns.description) or "").strip()
    raw_id = row.get(columns.id) if columns.id else None
    tx_id = str(raw_id).strip() if raw_id is not None and str(raw_id).strip() else None
    if tx_id is None:
        base = make_transaction_id(date, amount, description)
        tx_id = ids(base, date, amount, description) if ids is not None else base
    raw_category = row.get(columns.category) if columns.category else None
    return Transaction(
        id=tx_id,
        date=date,
        amount=amount,
        description=clip_description(description),
        category=parse_category(None if raw_category is None else str(raw_category)),
        source=source,
    )
