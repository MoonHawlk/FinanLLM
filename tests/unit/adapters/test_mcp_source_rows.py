"""Unit tests for McpSource row handling (the transport is stubbed)."""

from types import SimpleNamespace
from typing import Any

import pytest

from finanllm.adapters.sources import mcp_source
from finanllm.adapters.sources.mcp_source import McpSource
from finanllm.errors import SourceError


def _stub_rows(monkeypatch: pytest.MonkeyPatch, rows: list[Any]) -> McpSource:
    source = McpSource(command="unused")

    async def fetch() -> list[Any]:
        return rows

    monkeypatch.setattr(source, "_fetch", fetch)
    return source


def test_identical_rows_without_id_keep_distinct_stable_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = {"date": "2024-05-01", "amount": "-15.90", "description": "UBER *TRIP"}
    source = _stub_rows(monkeypatch, [row, dict(row)])
    first = [tx.id for tx in source.read()]
    assert len(set(first)) == 2
    assert [tx.id for tx in source.read()] == first


def _result(text: str, is_error: bool = False) -> SimpleNamespace:
    block = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(content=[block], is_error=is_error, structured_content=None)


def test_non_json_text_error_does_not_echo_the_payload() -> None:
    with pytest.raises(SourceError) as info:
        mcp_source._extract_rows(_result("Pix CPF 123.456.789-09 joao@x.com"))
    assert "123.456" not in str(info.value)
    assert "joao" not in str(info.value)


def test_tool_error_does_not_echo_the_remote_text() -> None:
    with pytest.raises(SourceError) as info:
        mcp_source._extract_rows(_result("secret row data 987.654.321-00", is_error=True))
    assert "987.654" not in str(info.value)
