"""MCP server (stdio): a consumer of the services through `AppContext` only."""

import re
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from finanllm.bootstrap import AppContext, build_context, build_csv_source, load_initial_data
from finanllm.config import Settings
from finanllm.domain import Category, TransactionFilter, parse_category
from finanllm.errors import SourceError

__all__ = ["build_mcp_server", "run_stdio"]

_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_MAX_LIMIT = 1000


def _month(value: str | None, name: str) -> str | None:
    if value is not None and not _MONTH.match(value):
        raise ToolError(f"{name} must be a month formatted as YYYY-MM, got {value!r}")
    return value


def _category(value: str | None) -> Category | None:
    if value is None:
        return None
    parsed = parse_category(value)
    # parse_category maps unknown text to UNCATEGORIZED; as a filter that is an error.
    if parsed is None or (
        parsed is Category.UNCATEGORIZED
        and value.strip().casefold() != Category.UNCATEGORIZED.value.casefold()
    ):
        valid = ", ".join(c.value for c in Category)
        raise ToolError(f"Unknown category {value!r}. Valid categories: {valid}")
    return parsed


def _filter(
    start_month: str | None, end_month: str | None, category: str | None = None
) -> TransactionFilter:
    parsed = _category(category)
    return TransactionFilter(
        start_month=_month(start_month, "start_month"),
        end_month=_month(end_month, "end_month"),
        categories=None if parsed is None else frozenset({parsed}),
    )


def _money(value: Any) -> float:
    return float(round(value, 2))


def build_mcp_server(ctx: AppContext) -> MCPServer:
    """Build the MCP server; tools reach services only through the given context."""
    server = MCPServer("finanllm")

    @server.tool()
    def get_summary(start_month: str | None = None, end_month: str | None = None) -> dict[str, Any]:
        """Get income, expenses, balance and savings rate, optionally between YYYY-MM months."""
        s = ctx.insights.view(_filter(start_month, end_month)).summary
        return {
            "income": _money(s.income),
            "expenses": _money(s.expenses),
            "balance": _money(s.balance),
            "savings_rate": s.savings_rate,
            "count": s.count,
        }

    @server.tool()
    def list_transactions(
        start_month: str | None = None,
        end_month: str | None = None,
        category: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List transactions newest first, optionally filtered by YYYY-MM range and category."""
        if not 1 <= limit <= _MAX_LIMIT:
            raise ToolError(f"limit must be between 1 and {_MAX_LIMIT}, got {limit}")
        txs = ctx.insights.view(_filter(start_month, end_month, category)).transactions[:limit]
        return [
            {
                "id": tx.id,
                "date": tx.date.isoformat(),
                "amount": _money(tx.amount),
                "description": tx.description,
                "category": tx.category.value if tx.category else None,
                "source": tx.source,
            }
            for tx in txs
        ]

    @server.tool()
    def spending_by_category(
        start_month: str | None = None, end_month: str | None = None
    ) -> list[dict[str, Any]]:
        """Get expense totals per category, largest first, optionally between YYYY-MM months."""
        view = ctx.insights.view(_filter(start_month, end_month))
        return [{"category": c.value, "amount": _money(a)} for c, a in view.expenses_by_category]

    @server.tool()
    def monthly_trend() -> list[dict[str, Any]]:
        """Get income, expenses and balance for every month, oldest first."""
        return [
            {
                "month": p.month,
                "income": _money(p.income),
                "expenses": _money(p.expenses),
                "balance": _money(p.balance),
            }
            for p in ctx.insights.view().monthly_trend
        ]

    @server.tool()
    def classify_transaction(description: str) -> dict[str, Any]:
        """Classify one transaction description into a spending category."""
        prediction = ctx.classification.classify_descriptions([description])[0]
        return {
            "category": prediction.category.value,
            "confidence": prediction.confidence,
            "rationale": prediction.rationale,
        }

    @server.tool()
    def ingest_csv(path: str) -> dict[str, Any]:
        """Load transactions from a CSV file on the server's disk; re-loading is idempotent."""
        try:
            report = ctx.ingestion.ingest(build_csv_source(ctx.settings, Path(path)))
        except SourceError as exc:
            raise ToolError(str(exc)) from exc
        return {"read": report.read, "added": report.added, "classified": report.classified}

    return server


def run_stdio(settings: Settings | None = None) -> None:
    """Build the context, load initial data and serve MCP over stdio."""
    ctx = build_context(settings)
    load_initial_data(ctx)
    build_mcp_server(ctx).run("stdio")


def main() -> None:
    """Console entry point (also used by the CLI): serve with settings from the environment."""
    run_stdio()
