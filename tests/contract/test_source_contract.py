"""Behaviour every TransactionSource must honour. Later tasks append their factories."""

import datetime
import sys
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from finanllm.adapters.sources.csv_source import CsvSource
from finanllm.adapters.sources.databricks_source import DatabricksSource
from finanllm.adapters.sources.mcp_source import McpSource
from finanllm.adapters.sources.ofx_source import OfxSource
from finanllm.adapters.sources.simulated_stream import SimulatedStream
from finanllm.domain import Transaction
from finanllm.ports.sources import TransactionSource


class _FakeCursor:
    description = (("date",), ("amount",), ("description",), ("category",), ("id",))

    def __init__(self) -> None:
        self._rows: list[tuple[object, ...]] = [
            (datetime.date(2024, 5, 1), Decimal("12.50"), "Café", "Alimentação", "a"),
            (datetime.date(2024, 5, 2), Decimal("-40.00"), "Uber", None, "b"),
        ]

    def execute(self, query: str) -> None:
        pass

    def fetchmany(self, size: int) -> list[tuple[object, ...]]:
        batch, self._rows = self._rows[:size], self._rows[size:]
        return batch

    def close(self) -> None:
        pass


class _FakeConnection:
    def cursor(self) -> _FakeCursor:
        return _FakeCursor()

    def close(self) -> None:
        pass


ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"

SOURCE_FACTORIES: list[tuple[str, Callable[[], TransactionSource]]] = [
    ("csv-sample", lambda: CsvSource(ROOT / "data" / "sample" / "transactions_sample.csv")),
    ("csv-br", lambda: CsvSource(FIXTURES / "br_export.csv", sep=";", decimal=",")),
    ("ofx", lambda: OfxSource(FIXTURES / "sample.ofx")),
    ("databricks", lambda: DatabricksSource("select 1", connection_factory=_FakeConnection)),
    ("simulated", lambda: SimulatedStream(limit=3)),
    (
        "mcp",
        lambda: McpSource(command=sys.executable, args=[str(FIXTURES / "mcp_fixture_server.py")]),
    ),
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
