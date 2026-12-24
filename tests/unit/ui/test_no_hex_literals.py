"""Theme TOMLs are the only home for colors; renderers resolve roles through a Theme.

Scans renderer sources for color literals: hex, `rgb(`/`rgba(` and common CSS named colors.
Python files are checked in string literals only (so prose in comments can say "green");
CSS files are checked with comments stripped.
"""

import io
import re
import tokenize
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[3] / "src" / "finanllm"
RENDERERS = [PACKAGE / "ui", PACKAGE / "reports"]  # reports joins in Task 14c
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
COLOR_LITERALS = [
    HEX,
    re.compile(r"\brgba?\(", re.IGNORECASE),
    re.compile(r"\b(white|black|red|green|blue|gr[ae]y|orange|yellow)\b", re.IGNORECASE),
]
_STRING_TOKENS = {tokenize.STRING, tokenize.FSTRING_MIDDLE}


def _renderer_files() -> list[Path]:
    return sorted(
        path
        for root in RENDERERS
        if root.is_dir()
        for path in root.rglob("*")
        if path.suffix in {".py", ".css"}
    )


def _checked_text(path: Path) -> list[tuple[int, str]]:
    """(line, text) fragments that may carry a color: string literals or uncommented CSS."""
    source = path.read_text(encoding="utf-8")
    if path.suffix == ".css":
        stripped = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), source, flags=re.S)
        return list(enumerate(stripped.splitlines(), start=1))
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return [(t.start[0], t.string) for t in tokens if t.type in _STRING_TOKENS]


def _offenders(path: Path) -> list[str]:
    return [
        f"{path.relative_to(PACKAGE)}:{line}: {text.strip()}"
        for line, text in _checked_text(path)
        if any(p.search(text) for p in COLOR_LITERALS)
    ]


def test_scan_covers_the_ui() -> None:
    files = _renderer_files()
    assert any(f.suffix == ".css" for f in files)
    assert any(f.name == "app.py" for f in files)


def test_no_color_literals_in_renderers() -> None:
    assert [o for path in _renderer_files() for o in _offenders(path)] == []


@pytest.mark.parametrize(
    ("suffix", "source"),
    [
        (".py", 'COLOR = "#257de0"\n'),
        (".py", 'STYLE = {"color": "rgba(0, 0, 0, 0.1)"}\n'),
        (".py", 'STYLE = {"color": "white"}\n'),
        (".py", "BORDER = f\"1px solid {'grey'}\"\n"),
        (".css", ".x { color: Red; }\n"),
        (".css", ".x { border: 1px solid #ccc; }\n"),
    ],
)
def test_scanner_catches_literals(tmp_path: Path, suffix: str, source: str) -> None:
    probe = tmp_path / f"probe{suffix}"
    probe.write_text(source, encoding="utf-8")
    assert _checked_text(probe)
    assert any(any(p.search(t) for p in COLOR_LITERALS) for _, t in _checked_text(probe))


def test_scanner_ignores_prose_in_comments(tmp_path: Path) -> None:
    py = tmp_path / "ok.py"
    py.write_text("# positive amounts are green, negatives red\nX = 1\n", encoding="utf-8")
    css = tmp_path / "ok.css"
    css.write_text("/* white plane */\n.x { color: var(--ink-primary); }\n", encoding="utf-8")
    assert not [t for _, t in _checked_text(py) if any(p.search(t) for p in COLOR_LITERALS)]
    assert not [t for _, t in _checked_text(css) if any(p.search(t) for p in COLOR_LITERALS)]
