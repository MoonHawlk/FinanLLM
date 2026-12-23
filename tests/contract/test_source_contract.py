"""Behaviour every TransactionSource must honour. Later tasks append their factories."""

from collections.abc import Callable
from pathlib import Path

import pytest

from finanllm.adapters.sources.csv_source import CsvSource
from finanllm.adapters.sources.ofx_source import OfxSource
from finanllm.domain import Transaction
from finanllm.ports.sources import TransactionSource

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"

SOURCE_FACTORIES: list[tuple[str, Callable[[], TransactionSource]]] = [
    ("csv-sample", lambda: CsvSource(ROOT / "data" / "sample" / "transactions_sample.csv")),
    ("csv-br", lambda: CsvSource(FIXTURES / "br_export.csv", sep=";", decimal=",")),
    ("ofx", lambda: OfxSource(FIXTURES / "sample.ofx")),
]


@pytest.mark.parametrize(
    ("case", "factory"), SOURCE_FACTORIES, ids=[c for c, _ in SOURCE_FACTORIES]
)
def test_source_contract(case: str, factory: Callable[[], TransactionSource]) -> None:
    source = factory()
    txs = list(source.read())
    assert txs, f"{case} yielded nothing"
    assert all(isinstance(tx, Transaction) for tx in txs)
    ids = [tx.id for tx in txs]
    assert len(ids) == len(set(ids)), "ids must be unique"
    assert all(tx.description.strip() for tx in txs)
    assert all(tx.source == source.name for tx in txs)
