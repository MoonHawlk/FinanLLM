"""CLI tests: Typer CliRunner against the fake provider; no network, no real servers."""

import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from finanllm.cli import app
from finanllm.reports import pdf_available

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CSV = ROOT / "data" / "sample" / "transactions_sample.csv"
GOLDEN = ROOT / "data" / "sample" / "golden_labels.csv"

runner = CliRunner()


def test_classify_prints_category_confidence_and_rationale() -> None:
    result = runner.invoke(app, ["classify", "Pix - Recebido - x"])
    assert result.exit_code == 0, result.output
    assert "Receitas" in result.output
    assert "confidence" in result.output


def test_eval_writes_one_report_per_run(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["eval", "--provider", "fake", "--golden", str(GOLDEN), "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    files = list(tmp_path.glob("eval-*.md"))
    assert len(files) == 1
    assert "fake" in files[0].read_text(encoding="utf-8")
    assert "accuracy" in result.output


def test_eval_lists_open_source_provider_first() -> None:
    result = runner.invoke(app, ["eval", "--help"], terminal_width=200)
    assert result.exit_code == 0
    assert result.output.index("ollama") < result.output.index("anthropic")


def test_eval_anthropic_requires_remote_opt_in(tmp_path: Path) -> None:
    result = runner.invoke(
        app, ["eval", "--provider", "anthropic", "--golden", str(GOLDEN), "--out", str(tmp_path)]
    )
    assert result.exit_code == 1
    assert "FINANLLM_ALLOW_REMOTE_LLM" in result.output
    assert "Traceback" not in result.output
    assert not list(tmp_path.glob("*.md"))


FIXTURE_CSV = (
    "index,ID,Data,Valor,Descrição,Categoria\n"
    "0,1,2024-04-12,-10.00,Compra com Cartão - PADARIA,Alimentação\n"
    "1,2,2024-04-13,-20.00,Compra com Cartão - MERCADO,Mercado\n"
    "2,3,2024-04-14,100.00,Pix - Recebido - SALARIO,Receitas\n"
)


def test_ingest_reports_real_counts_for_a_fixture(tmp_path: Path) -> None:
    csv_file = tmp_path / "tx.csv"
    csv_file.write_text(FIXTURE_CSV, encoding="utf-8")
    result = runner.invoke(app, ["ingest", "--source", "csv", "--path", str(csv_file)])
    assert result.exit_code == 0, result.output
    assert "read=3 added=3 classified=0" in result.output


def test_ingest_twice_in_one_context_adds_nothing_new(tmp_path: Path) -> None:
    from finanllm.bootstrap import build_context
    from finanllm.config import Settings

    csv_file = tmp_path / "tx.csv"
    csv_file.write_text(FIXTURE_CSV, encoding="utf-8")
    ctx = build_context(Settings(csv_path=csv_file))
    from finanllm.bootstrap import build_csv_source

    source = build_csv_source(ctx.settings, csv_file)
    assert ctx.ingestion.ingest(source).added == 3
    assert ctx.ingestion.ingest(source).added == 0


def test_ingest_empty_source_prints_notice(tmp_path: Path) -> None:
    csv_file = tmp_path / "empty.csv"
    csv_file.write_text("index,ID,Data,Valor,Descrição,Categoria\n", encoding="utf-8")
    result = runner.invoke(app, ["ingest", "--path", str(csv_file)])
    assert result.exit_code == 0, result.output
    assert "Nothing loaded" in result.output


def test_ingest_path_with_non_file_source_exits_2(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ingest", "--source", "mcp", "--path", str(tmp_path)])
    assert result.exit_code == 2
    assert "--path" in result.output


def test_ingest_rejects_stream_source() -> None:
    result = runner.invoke(app, ["ingest", "--source", "simulated"])
    assert result.exit_code == 1
    assert "stream-demo" in result.output


def test_stream_demo_prints_one_line_per_transaction() -> None:
    result = runner.invoke(app, ["stream-demo", "--count", "3", "--interval", "0"])
    assert result.exit_code == 0, result.output
    lines = [line for line in result.output.splitlines() if line.strip()]
    assert len(lines) == 3


@pytest.mark.skipif(not pdf_available(), reason="pdf extra not installed")
def test_report_writes_pdf_and_prints_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    out = tmp_path / "r.pdf"
    result = runner.invoke(app, ["report", "--out", str(out), "--month-from", "2024-01"])
    assert result.exit_code == 0, result.output
    assert out.read_bytes().startswith(b"%PDF")
    assert str(out) in result.output.replace("\n", "")


@pytest.mark.skipif(not pdf_available(), reason="pdf extra not installed")
def test_report_default_name_in_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import datetime

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    result = runner.invoke(app, ["report"])
    assert result.exit_code == 0, result.output
    expected = f"finanllm-relatorio-{datetime.date.today().isoformat()}.pdf"
    assert [p.name for p in tmp_path.iterdir()] == [expected]


def test_report_month_range_reversed_exits_2() -> None:
    result = runner.invoke(app, ["report", "--month-from", "2024-05", "--month-to", "2024-01"])
    assert result.exit_code == 2


@pytest.mark.skipif(not pdf_available(), reason="pdf extra not installed")
def test_report_creates_missing_parent_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    out = tmp_path / "a" / "b" / "r.pdf"
    assert runner.invoke(app, ["report", "--out", str(out)]).exit_code == 0
    assert out.is_file()


@pytest.mark.skipif(not pdf_available(), reason="pdf extra not installed")
def test_report_unwritable_target_is_one_line_exit_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    blocker = tmp_path / "file"
    blocker.write_text("x")
    result = runner.invoke(app, ["report", "--out", str(blocker / "r.pdf")])
    assert result.exit_code == 1
    assert "cannot write" in result.output
    assert "Traceback" not in result.output


def test_eval_golden_default_comes_from_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FINANLLM_GOLDEN_PATH", str(GOLDEN))
    result = runner.invoke(app, ["eval", "--out", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert len(list(tmp_path.glob("eval-*.md"))) == 1


def test_eval_missing_golden_is_a_clear_usage_error(tmp_path: Path) -> None:
    result = runner.invoke(app, ["eval", "--golden", str(tmp_path / "nope.csv")])
    assert result.exit_code == 2
    assert "golden file not found" in result.output


@pytest.mark.parametrize("flag", ["--month-from", "--month-to"])
def test_report_invalid_month_exits_2(flag: str) -> None:
    result = runner.invoke(app, ["report", flag, "2024-13"])
    assert result.exit_code == 2
    assert "YYYY-MM" in result.output


def test_report_unknown_category_exits_2() -> None:
    result = runner.invoke(app, ["report", "--category", "Nope"])
    assert result.exit_code == 2


def test_missing_extra_is_reported_without_traceback(monkeypatch: pytest.MonkeyPatch) -> None:
    from finanllm import reports
    from finanllm.errors import MissingExtraError

    def boom(*_a: object, **_k: object) -> bytes:
        raise MissingExtraError("pdf", "PDF reports")

    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    monkeypatch.setattr(reports, "build_report_pdf", boom)
    result = runner.invoke(app, ["report"])
    assert result.exit_code == 1
    assert 'Missing extra: pip install "finanllm[pdf]"' in result.output
    assert "Traceback" not in result.output


def test_importing_cli_does_not_load_delivery_layers() -> None:
    code = (
        "import sys, finanllm.cli;"
        "bad=[m for m in ('fastapi','uvicorn','dash','mcp','fpdf') if m in sys.modules];"
        "print(bad); sys.exit(1 if bad else 0)"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_wildcard_host_warns_and_api_logs_key_state(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append(k))
    monkeypatch.setenv("FINANLLM_API_KEY", "super-secret")
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    result = runner.invoke(app, ["api", "--host", "0.0.0.0", "--port", "8123"])
    assert result.exit_code == 0, result.output
    assert "WARNING" in result.output
    assert "API key: set" in result.output
    assert "super-secret" not in result.output
    assert calls[0]["host"] == "0.0.0.0"
    assert calls[0]["port"] == 8123


def test_api_default_host_is_loopback_without_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append(k))
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    result = runner.invoke(app, ["api"])
    assert result.exit_code == 0, result.output
    assert "WARNING" not in result.output
    assert "API key: not set" in result.output
    assert calls[0]["host"] == "127.0.0.1"


def test_api_warning_names_post_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    result = runner.invoke(app, ["api", "--host", "0.0.0.0"])
    assert "set FINANLLM_API_KEY to protect POST routes" in result.output


def _patch_dash_run(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Record both servers: the Dash dev server (--debug) and waitress (production)."""
    import waitress
    from dash import Dash

    calls: list[dict[str, object]] = []
    monkeypatch.setattr(Dash, "run", lambda self, **k: calls.append({"server": "dash", **k}))
    monkeypatch.setattr(
        waitress, "serve", lambda wsgi, **k: calls.append({"server": "waitress", "app": wsgi, **k})
    )
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    return calls


def test_dashboard_serves_with_waitress_and_defaults_to_loopback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from flask import Flask

    calls = _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard"])
    assert result.exit_code == 0, result.output
    assert len(calls) == 1
    call = calls[0]
    assert call["server"] == "waitress"
    assert isinstance(call["app"], Flask)
    assert (call["host"], call["port"]) == ("127.0.0.1", 8050)
    assert "Dash running on http://127.0.0.1:8050/" in result.output


def test_dashboard_debug_uses_the_dash_dev_server(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--port", "8123", "--debug"])
    assert result.exit_code == 0, result.output
    assert calls == [{"server": "dash", "host": "127.0.0.1", "port": 8123, "debug": True}]


def test_dashboard_without_waitress_prints_ui_install_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sys

    calls = _patch_dash_run(monkeypatch)
    monkeypatch.setitem(sys.modules, "waitress", None)
    result = runner.invoke(app, ["dashboard"])
    assert result.exit_code == 1, result.output
    assert 'pip install "finanllm[ui]"' in result.output
    assert calls == []


def test_ui_extra_ships_waitress_and_anthropic_floor() -> None:
    import tomllib

    extras = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "optional-dependencies"
    ]
    assert any(req.startswith("waitress") for req in extras["ui"])
    assert extras["anthropic"] == ["anthropic>=2.25"]


def test_dashboard_wildcard_host_warns_about_missing_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", "0.0.0.0"])
    assert result.exit_code == 0, result.output
    assert "the dashboard has no authentication; put it behind a reverse proxy with auth" in (
        result.output
    )
    assert calls[0]["host"] == "0.0.0.0"


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.5", "example.com", "127.0.0.1.evil"])
def test_dashboard_debug_on_non_loopback_host_is_refused(
    host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", host, "--debug"])
    assert result.exit_code == 2
    assert "use --host 127.0.0.1" in result.output
    assert calls == []


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "localhost"])
def test_dashboard_debug_on_loopback_host_is_allowed(
    host: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", host, "--debug"])
    assert result.exit_code == 0, result.output
    assert calls[0]["server"] == "dash"
    assert calls[0]["debug"] is True


def test_ingest_distinguishes_empty_source_from_nothing_to_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from finanllm import bootstrap

    monkeypatch.setattr(bootstrap, "load_initial_data", lambda ctx: None)
    result = runner.invoke(app, ["ingest"])
    assert result.exit_code == 0, result.output
    assert "Nothing to load for this source" in result.output
    assert "returned no transactions" not in result.output


def test_mcp_runs_stdio_with_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from finanllm.config import Settings
    from finanllm.mcp import server

    seen: list[Settings] = []
    monkeypatch.setattr(server, "run_stdio", seen.append)
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    assert runner.invoke(app, ["mcp"]).exit_code == 0
    assert len(seen) == 1
    assert seen[0].csv_path == SAMPLE_CSV


def test_report_checks_pdf_extra_before_loading_data(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from finanllm import bootstrap

    loaded: list[object] = []
    monkeypatch.setattr(bootstrap, "build_context", lambda *a, **k: loaded.append(a))
    monkeypatch.setitem(sys.modules, "fpdf", None)
    result = runner.invoke(app, ["report"])
    assert result.exit_code == 1, result.output
    assert 'pip install "finanllm[pdf]"' in result.output
    assert loaded == []


def test_ingest_prints_skipped_rows_when_the_report_has_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from finanllm import bootstrap
    from finanllm.services import IngestReport

    report = IngestReport(read=4, added=3, classified=0, skipped=1)
    monkeypatch.setattr(bootstrap, "load_initial_data", lambda ctx: report)
    result = runner.invoke(app, ["ingest"])
    assert result.exit_code == 0, result.output
    assert "read=4 added=3 classified=0 skipped=1" in result.output


def test_ingest_omits_skipped_when_zero(tmp_path: Path) -> None:
    csv_file = tmp_path / "tx.csv"
    csv_file.write_text(FIXTURE_CSV, encoding="utf-8")
    result = runner.invoke(app, ["ingest", "--source", "csv", "--path", str(csv_file)])
    assert result.exit_code == 0, result.output
    assert "skipped" not in result.output


def test_dashboard_ipv6_bind_is_shown_as_a_valid_url(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", "::"])
    assert result.exit_code == 0, result.output
    assert "http://[::]:8050/" in result.output
    assert calls[0]["host"] == "::"


@pytest.mark.parametrize("host", ["192.168.1.10", "example.com"])
def test_any_non_loopback_bind_warns(host: str, monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    result = runner.invoke(app, ["api", "--host", host])
    assert result.exit_code == 0, result.output
    assert f"WARNING: binding to {host} exposes this server on the network" in result.output


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost"])
def test_loopback_bind_does_not_warn(host: str, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", host])
    assert result.exit_code == 0, result.output
    assert "WARNING" not in result.output
    assert calls[0]["host"] == host


_HOSTS_HINT = "clients must use a host name listed in FINANLLM_ALLOWED_HOSTS"


@pytest.mark.parametrize("command", ["api", "dashboard"])
def test_non_loopback_bind_explains_the_host_allow_list(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    _patch_dash_run(monkeypatch)
    result = runner.invoke(app, [command, "--host", "192.168.1.10"])
    assert result.exit_code == 0, result.output
    assert f"NOTE: {_HOSTS_HINT}" in result.output
    assert '(now ["127.0.0.1", "localhost"])' in result.output
    assert (
        """FINANLLM_ALLOWED_HOSTS='["127.0.0.1", "localhost", "192.168.1.10"]'""" in result.output
    )
    assert 'other hosts get 400 "Invalid host header"' in result.output


def test_wildcard_bind_hint_uses_a_placeholder_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", "0.0.0.0"])
    assert result.exit_code == 0, result.output
    assert """'["127.0.0.1", "localhost", "<lan-name-or-ip>"]'""" in result.output


def test_host_hint_is_skipped_when_the_bind_name_is_already_allowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import uvicorn

    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    monkeypatch.setenv("FINANLLM_ALLOWED_HOSTS", '["*"]')
    result = runner.invoke(app, ["api", "--host", "0.0.0.0"])
    assert result.exit_code == 0, result.output
    assert "WARNING" in result.output
    assert _HOSTS_HINT not in result.output


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_loopback_bind_has_no_host_hint(host: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", host])
    assert _HOSTS_HINT not in result.output


def test_ipv6_bind_hint_brackets_the_literal(monkeypatch: pytest.MonkeyPatch) -> None:
    # The Host header (and so the allow-list) carries IPv6 literals in brackets.
    _patch_dash_run(monkeypatch)
    result = runner.invoke(app, ["dashboard", "--host", "fe80::1"])
    assert result.exit_code == 0, result.output
    assert """'["127.0.0.1", "localhost", "[fe80::1]"]'""" in result.output


def test_ingest_prints_rows_a_csv_source_skipped(tmp_path: Path) -> None:
    csv_file = tmp_path / "tx.csv"
    csv_file.write_text(FIXTURE_CSV + "not-a-date,abc,Broken row\n", encoding="utf-8")
    result = runner.invoke(app, ["ingest", "--source", "csv", "--path", str(csv_file)])
    assert result.exit_code == 0, result.output
    assert "skipped=1" in result.output
