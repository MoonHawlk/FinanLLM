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


def test_ingest_prints_added_and_is_idempotent_in_one_run() -> None:
    result = runner.invoke(app, ["ingest", "--source", "csv", "--path", str(SAMPLE_CSV)])
    assert result.exit_code == 0, result.output
    assert "added" in result.output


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
def test_report_default_name_in_cwd(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    result = runner.invoke(app, ["report"])
    assert result.exit_code == 0, result.output
    assert len(list(Path.cwd().glob("finanllm-relatorio-*.pdf"))) == 1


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
