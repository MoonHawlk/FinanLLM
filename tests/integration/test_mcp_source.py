import sys
from pathlib import Path

import pytest

from finanllm.adapters.sources.mcp_source import McpSource
from finanllm.errors import SourceError

FIXTURE = str(Path(__file__).resolve().parents[1] / "fixtures" / "mcp_fixture_server.py")


def _source(**kwargs: object) -> McpSource:
    return McpSource(command=sys.executable, args=[FIXTURE], **kwargs)  # type: ignore[arg-type]


def test_reads_transactions_over_stdio() -> None:
    source = _source(tool_args={"limit": 2})
    txs = list(source.read())
    assert [tx.id for tx in txs] == ["fx-1", "fx-2"]
    assert all(tx.source == "mcp" for tx in txs)
    assert str(txs[0].amount) == "-12.5"
    assert txs[0].description == "Café"
    assert source.skipped == 0


def test_unknown_tool_raises_source_error() -> None:
    with pytest.raises(SourceError):
        list(_source(tool="nope").read())


def test_failing_command_raises_source_error() -> None:
    source = McpSource(command=sys.executable, args=["-c", "raise SystemExit(1)"])
    with pytest.raises(SourceError) as info:
        list(source.read())
    assert info.value.__cause__ is not None


@pytest.mark.parametrize(
    "kwargs",
    [{}, {"command": "x", "url": "http://localhost/mcp"}],
    ids=["neither", "both"],
)
def test_requires_exactly_one_of_command_or_url(kwargs: dict[str, str]) -> None:
    with pytest.raises(SourceError):
        McpSource(**kwargs)  # type: ignore[arg-type]


def test_url_only_is_accepted() -> None:
    source = McpSource(url="http://localhost:9/mcp")
    assert source.url and source.command is None
