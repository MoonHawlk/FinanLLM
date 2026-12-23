import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from finanllm.adapters.sources.ofx_source import OfxSource
from finanllm.errors import SourceError

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "sample.ofx"


def test_reads_two_transactions() -> None:
    txs = list(OfxSource(FIXTURE).read())
    assert [tx.id for tx in txs] == ["OFX0001", "OFX0002"]
    assert [tx.description for tx in txs] == ["Padaria Central", "Salario Maio"]
    assert txs[0].amount == Decimal("-45.90")
    assert txs[0].date.isoformat() == "2024-05-10"
    assert all(tx.source == "ofx" for tx in txs)


def test_directory_reads_all_ofx_files(tmp_path: Path) -> None:
    shutil.copy(FIXTURE, tmp_path / "b.ofx")
    shutil.copy(FIXTURE, tmp_path / "a.ofx")
    (tmp_path / "ignore.txt").write_text("x")
    assert len(list(OfxSource(tmp_path).read())) == 4


def test_missing_path_raises(tmp_path: Path) -> None:
    with pytest.raises(SourceError):
        list(OfxSource(tmp_path / "nope.ofx").read())


def test_unparseable_file_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.ofx"
    bad.write_text("garbage", encoding="utf-8")
    with pytest.raises(SourceError):
        list(OfxSource(bad).read())
