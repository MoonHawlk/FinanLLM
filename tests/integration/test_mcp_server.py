"""MCP server tests: in-process via `mcp.Client(MCPServer)` (SDK 2.x), no subprocess."""

import asyncio
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult

from finanllm.bootstrap import AppContext, build_context, load_initial_data
from finanllm.config import Settings
from finanllm.domain import metrics
from finanllm.mcp import build_mcp_server

CSV = Path(__file__).resolve().parents[1] / "fixtures" / "api_small.csv"
TOOLS = {
    "get_summary",
    "list_transactions",
    "spending_by_category",
    "monthly_trend",
    "classify_transaction",
}


@pytest.fixture
def ctx(tmp_path: Path) -> AppContext:
    context = build_context(
        Settings(
            csv_path=CSV,
            csv_sep=";",
            csv_decimal=",",
            llm_provider="fake",
            cache_path=tmp_path / "cache.json",
        )
    )
    load_initial_data(context)
    return context


def call(ctx: AppContext, tool: str, args: dict[str, Any] | None = None) -> CallToolResult:
    async def run() -> CallToolResult:
        async with Client(build_mcp_server(ctx)) as client:
            return await client.call_tool(tool, args or {})

    return asyncio.run(run())


def structured(ctx: AppContext, tool: str, args: dict[str, Any] | None = None) -> Any:
    result = call(ctx, tool, args)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    content = result.structured_content
    return content.get("result", content)


def error_text(result: CallToolResult) -> str:
    assert result.is_error
    return " ".join(getattr(block, "text", "") for block in result.content)


def tool_names(ctx: AppContext) -> set[str]:
    async def run() -> set[str]:
        async with Client(build_mcp_server(ctx)) as client:
            return {tool.name for tool in (await client.list_tools()).tools}

    return asyncio.run(run())


def test_lists_five_read_tools_by_default(ctx: AppContext) -> None:
    assert tool_names(ctx) == TOOLS


def test_ingest_csv_is_listed_only_when_enabled(tmp_path: Path) -> None:
    assert tool_names(_ingest_ctx(tmp_path)) == TOOLS | {"ingest_csv"}


def test_get_summary_matches_domain_metrics(ctx: AppContext) -> None:
    expected = metrics.summary(ctx.repository.all())
    body = structured(ctx, "get_summary")
    assert body["income"] == float(expected.income) == 4500.0
    assert body["expenses"] == float(expected.expenses) == 1434.56
    assert body["balance"] == float(expected.balance)
    assert body["count"] == 4


def test_get_summary_for_empty_range_is_zeros(ctx: AppContext) -> None:
    body = structured(ctx, "get_summary", {"start_month": "2099-01"})
    assert body["count"] == 0
    assert body["savings_rate"] is None


def test_classify_transaction(ctx: AppContext) -> None:
    body = structured(ctx, "classify_transaction", {"description": "Pix - Recebido"})
    assert body["category"] == "Receitas"


def test_list_transactions_shape_and_limit(ctx: AppContext) -> None:
    rows = structured(ctx, "list_transactions", {"limit": 2})
    assert len(rows) == 2
    for row in rows:
        assert {"id", "date", "amount", "description", "category"} <= row.keys()
    assert rows[0]["date"] == "2024-04-15"  # newest first, ISO string
    assert rows[0]["amount"] == 1000.0


def test_list_transactions_filter_matching_nothing_is_empty(ctx: AppContext) -> None:
    assert structured(ctx, "list_transactions", {"start_month": "2099-01"}) == []


def test_list_transactions_filters_by_category(ctx: AppContext) -> None:
    rows = structured(ctx, "list_transactions", {"category": "receitas"})
    assert {row["category"] for row in rows} == {"Receitas"}
    assert len(rows) == 2


def test_spending_by_category_and_monthly_trend(ctx: AppContext) -> None:
    spending = structured(ctx, "spending_by_category")
    assert spending[0] == {"category": "Moradia", "amount": 1234.56}
    trend = structured(ctx, "monthly_trend")
    assert [p["month"] for p in trend] == ["2024-03", "2024-04"]


def test_invalid_month_is_a_tool_error(ctx: AppContext) -> None:
    result = call(ctx, "get_summary", {"start_month": "2024-13"})
    assert "YYYY-MM" in error_text(result)


def test_unknown_category_is_a_tool_error(ctx: AppContext) -> None:
    result = call(ctx, "list_transactions", {"category": "Nope"})
    assert "Unknown category" in error_text(result)


def test_limit_out_of_range_is_a_tool_error(ctx: AppContext) -> None:
    assert "limit" in error_text(call(ctx, "list_transactions", {"limit": 0}))


def _ingest_ctx(tmp_path: Path, **overrides: Any) -> AppContext:
    params: dict[str, Any] = {
        "csv_sep": ";",
        "csv_decimal": ",",
        "llm_provider": "fake",
        "cache_path": tmp_path / "cache.json",
        "mcp_allow_ingest": True,
        "ingest_dir": CSV.parent,
        **overrides,
    }
    return build_context(Settings(**params))


def test_ingest_csv_is_idempotent(tmp_path: Path) -> None:
    ctx = _ingest_ctx(tmp_path, csv_path=CSV)
    load_initial_data(ctx)
    first = structured(ctx, "ingest_csv", {"path": CSV.name})
    assert first["read"] == 4
    assert first["added"] == 0  # already loaded
    assert len(ctx.repository.all()) == 4


def test_ingest_csv_into_empty_context(tmp_path: Path) -> None:
    empty = _ingest_ctx(tmp_path)
    report = structured(empty, "ingest_csv", {"path": CSV.name})
    assert report["read"] == 4
    assert report["added"] == 4
    assert report["skipped"] == 0
    assert structured(empty, "get_summary")["count"] == 4


def test_ingest_csv_reports_skipped_rows(tmp_path: Path) -> None:
    broken = tmp_path / "broken.csv"
    broken.write_text(
        CSV.read_text(encoding="utf-8") + "not-a-date;abc;Broken row\n", encoding="utf-8"
    )
    ctx = _ingest_ctx(tmp_path, ingest_dir=tmp_path)
    report = structured(ctx, "ingest_csv", {"path": broken.name})
    assert (report["read"], report["skipped"]) == (4, 1)


def test_ingest_csv_missing_file_does_not_leak_server_paths(tmp_path: Path) -> None:
    ctx = _ingest_ctx(tmp_path, ingest_dir=tmp_path)
    text = error_text(call(ctx, "ingest_csv", {"path": "missing.csv"}))
    assert "missing.csv" in text
    assert str(tmp_path) not in text


def test_ingest_csv_disabled_by_default(ctx: AppContext) -> None:
    result = call(ctx, "ingest_csv", {"path": CSV.name})
    assert "ingest_csv" in error_text(result)
    assert len(ctx.repository.all()) == 4


def test_ingest_csv_rejects_traversal(tmp_path: Path) -> None:
    ctx = _ingest_ctx(tmp_path)
    text = error_text(call(ctx, "ingest_csv", {"path": "../outside.csv"}))
    assert "outside" in text and str(tmp_path) not in text
    assert ctx.repository.all() == []


@pytest.mark.parametrize(
    "path", ["C:\\Windows\\x.csv", "\\\\server\\share\\x.csv", "/etc/passwd", str(CSV)]
)
def test_ingest_csv_rejects_absolute_and_unc_paths(tmp_path: Path, path: str) -> None:
    ctx = _ingest_ctx(tmp_path)
    text = error_text(call(ctx, "ingest_csv", {"path": path}))
    assert "relative to FINANLLM_INGEST_DIR" in text
    assert ctx.repository.all() == []


def test_list_transactions_limit_is_capped_by_mcp_max_rows(tmp_path: Path) -> None:
    ctx = _ingest_ctx(tmp_path, csv_path=CSV, mcp_max_rows=2)
    load_initial_data(ctx)
    assert len(ctx.repository.all()) > 2
    assert len(structured(ctx, "list_transactions", {"limit": 10_000})) == 2


def test_mcp_max_rows_must_be_positive() -> None:
    with pytest.raises(ValueError):
        Settings(mcp_max_rows=0)


def _ctx_with_pii(tmp_path: Path, **overrides: Any) -> AppContext:
    ctx = _ingest_ctx(tmp_path, **overrides)
    ctx.ingestion.ingest_items([_pii_tx()])
    return ctx


def _pii_tx() -> Any:
    import datetime
    from decimal import Decimal

    from finanllm.domain import Transaction, make_transaction_id

    d, amt, desc = datetime.date(2024, 5, 1), Decimal("-10"), "Pix 123.456.789-09 joao@x.com"
    return Transaction(id=make_transaction_id(d, amt, desc), date=d, amount=amt, description=desc)


def test_mcp_output_is_redacted_by_default(tmp_path: Path) -> None:
    rows = structured(_ctx_with_pii(tmp_path), "list_transactions")
    assert rows[0]["description"] == "Pix [CPF] [EMAIL]"


def test_mcp_output_redaction_can_be_disabled(tmp_path: Path) -> None:
    rows = structured(_ctx_with_pii(tmp_path, mcp_redact_output=False), "list_transactions")
    assert rows[0]["description"] == "Pix 123.456.789-09 joao@x.com"


@pytest.mark.parametrize("description", ["", "   ", "x" * 501])
def test_classify_transaction_rejects_bad_descriptions(ctx: AppContext, description: str) -> None:
    assert "description" in error_text(
        call(ctx, "classify_transaction", {"description": description})
    )


def test_server_name_and_version(ctx: AppContext) -> None:
    import finanllm

    async def run() -> tuple[str, str]:
        async with Client(build_mcp_server(ctx)) as client:
            info = client.server_info
            return info.name, info.version

    assert asyncio.run(run()) == ("finanllm", finanllm.__version__)
    assert finanllm.__version__


def test_reversed_month_range_is_a_tool_error(ctx: AppContext) -> None:
    for tool in ("get_summary", "list_transactions", "spending_by_category"):
        result = call(ctx, tool, {"start_month": "2024-06", "end_month": "2024-05"})
        assert "start_month must not be after end_month" in error_text(result)


def test_money_is_total() -> None:
    from decimal import Decimal

    from finanllm.mcp.server import _money

    assert _money(Decimal("1E+30")) == 1e30
    assert _money(Decimal("-12.34")) == -12.34


def test_mcp_output_redacts_free_text_source_and_id(tmp_path: Path) -> None:
    import datetime
    from decimal import Decimal

    from finanllm.domain import Transaction

    ctx = _ingest_ctx(tmp_path)
    ctx.ingestion.ingest_items(
        [
            Transaction(
                id="cpf 123.456.789-09",
                date=datetime.date(2024, 5, 1),
                amount=Decimal("-1"),
                description="x",
                source="joao@x.com",
            )
        ]
    )
    row = structured(ctx, "list_transactions")[0]
    assert row["source"] == "[EMAIL]"
    assert row["id"] == "cpf [CPF]"


@pytest.mark.parametrize(
    "tx_id", ["1234567890123456", "12345678901234567890", "1234567890123456-1"]
)
def test_mcp_output_masks_all_digit_ids(tmp_path: Path, tx_id: str) -> None:
    import datetime
    from decimal import Decimal

    from finanllm.domain import Transaction

    ctx = _ingest_ctx(tmp_path)
    tx = Transaction(
        id=tx_id, date=datetime.date(2024, 5, 1), amount=Decimal("-1"), description="x"
    )
    ctx.ingestion.ingest_items([tx])
    assert structured(ctx, "list_transactions")[0]["id"] != tx_id


def test_mcp_output_keeps_hash_ids(tmp_path: Path) -> None:
    ctx = _ctx_with_pii(tmp_path)
    tx = ctx.repository.all()[0]
    row = structured(ctx, "list_transactions")[0]
    assert row["id"] == tx.id
    assert row["source"] == tx.source


@pytest.mark.parametrize("path", ["CON", "NUL", "nul.csv", "COM1.csv", "sub", "notes.txt"])
def test_ingest_csv_rejects_devices_directories_and_non_csv(tmp_path: Path, path: str) -> None:
    root = tmp_path / "ingest"
    (root / "sub").mkdir(parents=True)
    (root / "notes.txt").write_text("date,amount,description\n", encoding="utf-8")
    ctx = _ingest_ctx(tmp_path, ingest_dir=root)
    text = error_text(call(ctx, "ingest_csv", {"path": path}))
    assert "existing .csv file" in text and str(tmp_path) not in text
    assert ctx.repository.all() == []


def test_ingest_csv_rejects_symlink_escape(tmp_path: Path) -> None:
    import os

    root = tmp_path / "ingest"
    root.mkdir()
    outside = tmp_path / "outside.csv"
    outside.write_text(CSV.read_text(encoding="utf-8"), encoding="utf-8")
    try:
        os.symlink(outside, root / "link.csv")
    except OSError:
        pytest.skip("creating symlinks needs privileges on this platform")
    ctx = _ingest_ctx(tmp_path, ingest_dir=root)
    text = error_text(call(ctx, "ingest_csv", {"path": "link.csv"}))
    assert "outside" in text and str(tmp_path) not in text
    assert ctx.repository.all() == []


@pytest.mark.parametrize(
    "path",
    [
        "C:\\Windows\\x.csv",
        "C:x.csv",
        "c:/Windows/x.csv",
        "\\\\server\\share\\x.csv",
        "//server/share/x.csv",
        "/etc/passwd",
        "\\etc\\x.csv",
    ],
)
def test_ingest_path_refuses_absolute_paths_of_either_flavor(path: str) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    from finanllm.mcp.server import _ingest_parts

    with pytest.raises(ToolError, match="relative to FINANLLM_INGEST_DIR"):
        _ingest_parts(path)


@pytest.mark.parametrize("path", ["..\\..\\x.csv", "../x.csv", "a\\..\\..\\x.csv", "a/../../x.csv"])
def test_ingest_path_refuses_traversal_with_either_separator(path: str) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    from finanllm.mcp.server import _ingest_parts

    with pytest.raises(ToolError, match="outside the allowed ingest directory"):
        _ingest_parts(path)


@pytest.mark.parametrize(
    ("path", "parts"),
    [
        ("x.csv", ("x.csv",)),
        ("sub\\x.csv", ("sub", "x.csv")),
        ("./sub/../x.csv", ("sub", "..", "x.csv")),
    ],
)
def test_ingest_path_splits_relative_paths_on_both_separators(
    path: str, parts: tuple[str, ...]
) -> None:
    from finanllm.mcp.server import _ingest_parts

    assert _ingest_parts(path) == parts


def test_ingest_path_validation_does_not_depend_on_the_host_os(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simulate POSIX path semantics on Windows (and the reverse) for the host check."""
    from pathlib import PurePosixPath, PureWindowsPath

    from mcp.server.mcpserver.exceptions import ToolError

    from finanllm.mcp import server

    for flavor in (PurePosixPath, PureWindowsPath):
        monkeypatch.setattr(server, "Path", flavor)
        for path in ("C:\\Windows\\x.csv", "\\\\server\\share\\x.csv", "/etc/passwd"):
            with pytest.raises(ToolError, match="relative to FINANLLM_INGEST_DIR"):
                server._ingest_parts(path)
        with pytest.raises(ToolError, match="outside"):
            server._ingest_parts("..\\..\\x.csv")
