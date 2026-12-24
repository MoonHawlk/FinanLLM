"""Theme TOMLs are the only home for hex colors; renderers resolve roles through a Theme."""

import re
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[3] / "src" / "finanllm"
RENDERERS = [PACKAGE / "ui", PACKAGE / "reports"]  # reports joins in Task 14c
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


def _renderer_files() -> list[Path]:
    return sorted(
        path
        for root in RENDERERS
        if root.is_dir()
        for path in root.rglob("*")
        if path.suffix in {".py", ".css"}
    )


def test_scan_covers_the_ui() -> None:
    files = _renderer_files()
    assert any(f.suffix == ".css" for f in files)
    assert any(f.name == "app.py" for f in files)


def test_no_hex_color_literals_in_renderers() -> None:
    offenders = [
        f"{path.relative_to(PACKAGE)}:{n}: {line.strip()}"
        for path in _renderer_files()
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if HEX.search(line)
    ]
    assert offenders == []
