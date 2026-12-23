import datetime
from decimal import Decimal

from finanllm.adapters.sources._mapping import CsvColumns, row_to_transaction


def test_accepts_native_types() -> None:
    row = {"Data": datetime.datetime(2024, 5, 1, 10, 0), "Valor": 12.5, "Descrição": "Café"}
    tx = row_to_transaction(row, CsvColumns(), "databricks")
    assert tx.date == datetime.date(2024, 5, 1)
    assert tx.amount == Decimal("12.5")
    assert tx.source == "databricks"


def test_accepts_decimal_and_date() -> None:
    row = {"Data": datetime.date(2024, 5, 1), "Valor": Decimal("-3.10"), "Descrição": "X"}
    assert row_to_transaction(row, CsvColumns(), "s").amount == Decimal("-3.10")
