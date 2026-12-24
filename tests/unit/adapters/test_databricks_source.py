import datetime
import sys
from typing import Any

import pytest

from finanllm.adapters.sources.databricks_source import DatabricksSource
from finanllm.errors import MissingExtraError, SourceError

DESCRIPTION = [("date",), ("amount",), ("description",), ("category",), ("id",)]


class FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]], fail: bool = False) -> None:
        self.rows = rows
        self.description = DESCRIPTION
        self.fail = fail
        self.closed = False
        self.executed: str | None = None

    def execute(self, query: str) -> None:
        if self.fail:
            raise RuntimeError("boom")
        self.executed = query

    def fetchmany(self, size: int) -> list[tuple[Any, ...]]:
        batch, self.rows = self.rows[:size], self.rows[size:]
        return batch

    def close(self) -> None:
        self.closed = True


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        self._cursor = cursor
        self.closed = False

    def cursor(self) -> FakeCursor:
        return self._cursor

    def close(self) -> None:
        self.closed = True


ROWS: list[tuple[Any, ...]] = [
    (datetime.date(2024, 5, 1), 12.5, "Café", "Alimentação", "a"),
    (datetime.datetime(2024, 5, 2, 9, 0), "-40.00", "Uber", None, "b"),
]


def test_reads_rows_and_closes_connection() -> None:
    cursor = FakeCursor(list(ROWS))
    conn = FakeConnection(cursor)
    source = DatabricksSource("select 1", connection_factory=lambda: conn)
    txs = list(source.read())
    assert len(txs) == 2
    assert {tx.source for tx in txs} == {"databricks"}
    assert cursor.executed == "select 1"
    assert cursor.closed
    assert conn.closed


def test_bad_rows_are_skipped_and_counted_per_read() -> None:
    bad: tuple[Any, ...] = ("not-a-date", 1, "X", None, "c")
    source = DatabricksSource(
        "q", connection_factory=lambda: FakeConnection(FakeCursor([*ROWS, bad]))
    )
    assert len(list(source.read())) == 2
    assert source.skipped == 1
    list(source.read())
    assert source.skipped == 1


def test_missing_column_in_result_is_source_error() -> None:
    cursor = FakeCursor(list(ROWS))
    cursor.description = [("date",), ("amount",)]
    conn = FakeConnection(cursor)
    source = DatabricksSource("q", connection_factory=lambda: conn)
    with pytest.raises(SourceError, match="description"):
        list(source.read())
    assert conn.closed


def test_execute_failure_wrapped_and_closed() -> None:
    cursor = FakeCursor([], fail=True)
    conn = FakeConnection(cursor)
    source = DatabricksSource("q", connection_factory=lambda: conn)
    with pytest.raises(SourceError) as info:
        list(source.read())
    assert isinstance(info.value.__cause__, RuntimeError)
    assert cursor.closed
    assert conn.closed


def test_connect_failure_wrapped() -> None:
    def boom() -> Any:
        raise OSError("down")

    with pytest.raises(SourceError) as info:
        list(DatabricksSource("q", connection_factory=boom).read())
    assert isinstance(info.value.__cause__, OSError)


def test_missing_extra_names_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "databricks", None)
    monkeypatch.setitem(sys.modules, "databricks.sql", None)
    source = DatabricksSource("q", host="h", http_path="/p", token="t")
    with pytest.raises(MissingExtraError) as info:
        list(source.read())
    assert "finanllm[databricks]" in str(info.value)


def test_missing_host_without_factory_is_source_error() -> None:
    with pytest.raises(SourceError, match="host"):
        list(DatabricksSource("q").read())


def test_identical_rows_without_id_keep_distinct_stable_ids() -> None:
    row: tuple[Any, ...] = (datetime.date(2024, 5, 1), "-15.90", "UBER *TRIP", None, None)

    def factory() -> FakeConnection:
        return FakeConnection(FakeCursor([row, row]))

    source = DatabricksSource("q", connection_factory=factory)
    first = [tx.id for tx in source.read()]
    assert len(set(first)) == 2
    assert [tx.id for tx in source.read()] == first
