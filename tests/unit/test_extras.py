"""Optional extras: a missing library is a one-line install hint, never a traceback.

`monkeypatch.setitem(sys.modules, name, None)` makes `import name` raise ImportError even
when the library is installed, so these tests also pass in the all-extras environment.
"""

import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from finanllm.cli import app

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_CSV = ROOT / "data" / "sample" / "transactions_sample.csv"
GOLDEN = ROOT / "data" / "sample" / "golden_labels.csv"
EXTRA_LIBS = ("fastapi", "uvicorn", "dash", "plotly", "mcp", "ofxparse", "fpdf")

runner = CliRunner()


def _block(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    for name in names:
        monkeypatch.setitem(sys.modules, name, None)


def test_help_works_without_any_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    _block(monkeypatch, *EXTRA_LIBS)
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0, result.output


def test_core_commands_work_without_any_extra(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _block(monkeypatch, *EXTRA_LIBS)
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    monkeypatch.setenv("FINANLLM_GOLDEN_PATH", str(GOLDEN))
    assert runner.invoke(app, ["classify", "Pix - Recebido"]).exit_code == 0
    ingest = runner.invoke(app, ["ingest"])
    assert ingest.exit_code == 0, ingest.output
    assert "read=" in ingest.output
    evaluated = runner.invoke(app, ["eval", "--provider", "fake", "--out", str(tmp_path)])
    assert evaluated.exit_code == 0, evaluated.output


@pytest.mark.parametrize(
    ("blocked", "argv", "extra"),
    [
        ("fastapi", ["api"], "api"),
        ("uvicorn", ["api"], "api"),
        ("dash", ["dashboard"], "ui"),
        ("plotly", ["dashboard"], "ui"),
        ("mcp", ["mcp"], "mcp"),
        ("mcp", ["ingest", "--source", "mcp"], "mcp"),
        ("ofxparse", ["ingest", "--source", "ofx"], "ofx"),
        ("fpdf", ["report"], "pdf"),
    ],
)
def test_missing_extra_prints_install_hint_and_exits_1(
    blocked: str,
    argv: list[str],
    extra: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _block(monkeypatch, blocked)
    monkeypatch.setenv("FINANLLM_CSV_PATH", str(SAMPLE_CSV))
    monkeypatch.setenv("FINANLLM_MCP_COMMAND", sys.executable)
    result = runner.invoke(app, argv)
    assert result.exit_code == 1, result.output
    assert f'pip install "finanllm[{extra}]"' in result.output
    assert "Traceback" not in result.output


def test_importing_bootstrap_loads_no_extra_library() -> None:
    code = (
        "import sys, finanllm.bootstrap;"
        "bad=[m for m in ('fastapi','uvicorn','dash','plotly','mcp','ofxparse','fpdf')"
        " if m in sys.modules];"
        "print(bad); sys.exit(1 if bad else 0)"
    )
    proc = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
