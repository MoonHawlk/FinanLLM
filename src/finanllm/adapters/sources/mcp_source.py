"""MCP client source: read transactions from an external MCP server's tool."""

import asyncio
import json
from collections.abc import Iterator, Mapping
from typing import Any

from finanllm.adapters.sources._mapping import CsvColumns, row_to_transaction
from finanllm.domain import Transaction
from finanllm.errors import MissingExtraError, SourceError

__all__ = ["McpSource"]

_TIMEOUT_SECONDS = 30.0
_LIST_KEYS = ("transactions", "result")


def _load_mcp() -> Any:
    try:
        import mcp
    except ImportError as exc:
        raise MissingExtraError("mcp", "MCP source") from exc
    return mcp


def _rows_from_value(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, Mapping):
        for key in _LIST_KEYS:
            if isinstance(value.get(key), list):
                return list(value[key])
        return [value]
    raise SourceError(f"unexpected MCP tool payload of type {type(value).__name__}")


def _extract_rows(result: Any) -> list[Any]:
    texts = [block.text for block in result.content if getattr(block, "type", None) == "text"]
    if result.is_error:
        raise SourceError(f"MCP tool failed: {' '.join(texts) or 'unknown error'}")
    if result.structured_content is not None:
        return _rows_from_value(result.structured_content)
    rows: list[Any] = []
    for text in texts:
        try:
            rows.extend(_rows_from_value(json.loads(text)))
        except json.JSONDecodeError as exc:
            raise SourceError(f"MCP tool returned non-JSON text: {text[:80]!r}") from exc
    return rows


class McpSource:
    def __init__(
        self,
        tool: str = "list_transactions",
        tool_args: dict[str, Any] | None = None,
        *,
        command: str | None = None,
        args: list[str] | None = None,
        url: str | None = None,
        columns: CsvColumns = CsvColumns(  # noqa: B008 - frozen dataclass default
            date="date", amount="amount", description="description", category="category", id="id"
        ),
        name: str = "mcp",
    ) -> None:
        if (command is None) == (url is None):
            raise SourceError("McpSource needs exactly one of `command` (stdio) or `url` (HTTP)")
        self._mcp = _load_mcp()
        self.tool = tool
        self.tool_args = tool_args or {}
        self.command = command
        self.args = args or []
        self.url = url
        self.columns = columns
        self.name = name
        self.skipped = 0

    async def _fetch(self) -> list[Any]:
        target: Any
        if self.command is not None:
            target = self._mcp.StdioServerParameters(command=self.command, args=self.args)
        else:
            assert self.url is not None
            target = self.url
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            async with self._mcp.Client(target) as client:
                result = await client.call_tool(self.tool, self.tool_args)
        return _extract_rows(result)

    def read(self) -> Iterator[Transaction]:
        self.skipped = 0
        try:
            rows = asyncio.run(self._fetch())
        except SourceError:
            raise
        except Exception as exc:  # transport, protocol, timeout, tool-not-found
            raise SourceError(f"MCP call to {self.tool!r} failed: {exc}") from exc
        for row in rows:
            try:
                if not isinstance(row, Mapping):
                    raise ValueError("row is not an object")
                yield row_to_transaction(row, self.columns, self.name)
            except ValueError:
                self.skipped += 1
