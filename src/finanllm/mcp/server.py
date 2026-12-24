"""MCP server (stdio): a consumer of the services through `AppContext` only."""

import logging
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path, PureWindowsPath
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

import finanllm
from finanllm.bootstrap import AppContext, build_context, build_csv_source, load_initial_data
from finanllm.config import Settings
from finanllm.domain import Category, TransactionFilter, parse_category
from finanllm.errors import SourceError
from finanllm.services.redaction import redact

__all__ = ["build_mcp_server", "run_stdio"]

logger = logging.getLogger(__name__)
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_MAX_DESCRIPTION = 500
# Ids the package derives itself (a 16-hex hash, optionally with a short numeric suffix) carry
# no free text; any other id came from a caller and may hold PII. At least one hex letter is
# required, so an all-digit id (a card or account number) is always masked.
_DERIVED_ID = re.compile(r"(?=[0-9]*[a-f])[0-9a-f]{16}(?:[^0-9A-Za-z]?\d{1,6})?")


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
    start, end = _month(start_month, "start_month"), _month(end_month, "end_month")
    if start and end and start > end:
        raise ToolError(f"start_month must not be after end_month, got {start!r} > {end!r}")
    return TransactionFilter(
        start_month=start,
        end_month=end,
        categories=None if parsed is None else frozenset({parsed}),
    )


def _ingest_parts(path: str) -> tuple[str, ...]:
    """Validate an ingest path lexically, before any filesystem access; return its parts.

    Absolute paths of either flavor (POSIX root, Windows drive, UNC) are refused on every OS,
    and both separators count, so a path is judged the same on POSIX and on Windows.
    """
    windows = PureWindowsPath(path)
    if (
        Path(path).is_absolute()
        or windows.is_absolute()
        or windows.drive
        or path.startswith(("/", "\\"))
    ):
        raise ToolError("path must be relative to FINANLLM_INGEST_DIR")
    parts = tuple(p for p in path.replace("\\", "/").split("/") if p not in ("", "."))
    depth = 0
    for part in parts:
        depth += -1 if part == ".." else 1
        if depth < 0:
            raise ToolError(f"path {path!r} is outside the allowed ingest directory")
    return parts


def _money(value: Decimal) -> float:
    """Round to cents; total, so a huge stored amount can never fail a tool call."""
    try:
        return float(round(value, 2))
    except (InvalidOperation, OverflowError):
        return round(float(value), 2)


def build_mcp_server(ctx: AppContext) -> MCPServer:
    """Build the MCP server; tools reach services only through the given context."""
    server = MCPServer("finanllm", version=finanllm.__version__)
    mask = redact if ctx.settings.mcp_redact_output else (lambda text: text)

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
        if limit < 1:
            raise ToolError(f"limit must be at least 1, got {limit}")
        # `limit` is silently capped at FINANLLM_MCP_MAX_ROWS (spec S3).
        capped = min(limit, ctx.settings.mcp_max_rows)
        txs = ctx.insights.view(_filter(start_month, end_month, category)).transactions[:capped]
        return [
            {
                "id": tx.id if _DERIVED_ID.fullmatch(tx.id) else mask(tx.id),
                "date": tx.date.isoformat(),
                "amount": _money(tx.amount),
                "description": mask(tx.description),
                "category": tx.category.value if tx.category else None,
                # Free text via POST /transactions (up to 100 chars), so it may carry PII.
                "source": mask(tx.source),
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
        if not description.strip():
            raise ToolError("description must not be empty")
        if len(description) > _MAX_DESCRIPTION:
            raise ToolError(f"description must be at most {_MAX_DESCRIPTION} characters")
        prediction = ctx.classification.classify_descriptions([description])[0]
        return {
            "category": prediction.category.value,
            "confidence": prediction.confidence,
            "rationale": prediction.rationale,
        }

    if ctx.settings.mcp_allow_ingest:
        # Least privilege (S3): agents only see the tool when the operator enabled it.
        _register_ingest_csv(server, ctx)

    return server


def _register_ingest_csv(server: MCPServer, ctx: AppContext) -> None:
    @server.tool()
    def ingest_csv(path: str) -> dict[str, Any]:
        """Load a CSV from the server's ingest directory; idempotent."""
        settings = ctx.settings
        parts = _ingest_parts(path)
        root = settings.ingest_dir.resolve()
        # resolve() still guards against symlinks that point outside the root.
        target = root.joinpath(*parts).resolve()
        if not target.is_relative_to(root):
            raise ToolError(f"path {path!r} is outside the allowed ingest directory")
        # Windows device names (CON, NUL, COM1.csv) resolve inside the root; directories and
        # other files are refused too. Only an existing regular .csv file is read.
        if target.suffix.lower() != ".csv" or not target.is_file():
            raise ToolError(f"path {path!r} is not an existing .csv file in the ingest directory")
        try:
            report = ctx.ingestion.ingest(build_csv_source(settings, target))
        except SourceError as exc:
            logger.warning("ingest_csv failed for %r: %s", path, exc)
            raise ToolError(
                f"could not ingest {path!r}: file missing, unreadable or malformed"
            ) from exc
        return {
            "read": report.read,
            "added": report.added,
            "classified": report.classified,
            "skipped": report.skipped,
        }


def run_stdio(settings: Settings | None = None) -> None:
    """Build the context, load initial data and serve MCP over stdio."""
    ctx = build_context(settings)
    load_initial_data(ctx)
    build_mcp_server(ctx).run("stdio")


def main() -> None:
    """Console entry point (also used by the CLI): serve with settings from the environment."""
    run_stdio()
