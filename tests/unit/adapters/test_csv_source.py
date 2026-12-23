from decimal import Decimal
from pathlib import Path

import pytest

from finanllm.adapters.sources.csv_source import CsvColumns, CsvSource
from finanllm.domain import Category
from finanllm.errors import SourceError

ROOT = Path(__file__).resolve().parents[3]
SAMPLE = ROOT / "data" / "sample" / "transactions_sample.csv"
FIXTURES = ROOT / "tests" / "fixtures"


def test_reads_sample_dataset() -> None:
    source = CsvSource(SAMPLE)
    txs = list(source.read())
    assert len(txs) == 5000
    assert txs[0].id == "20240412146752"
    assert txs[0].category is Category.TRANSFERENCIAS
    assert all(tx.source == "csv" for tx in txs)
    assert source.skipped == 0


def test_brazilian_export_with_bom() -> None:
    source = CsvSource(FIXTURES / "br_export.csv", sep=";", decimal=",")
    txs = list(source.read())
    assert [tx.amount for tx in txs] == [Decimal("-1234.56"), Decimal("3500.00")]
    assert txs[0].date.isoformat() == "2024-03-05"
    assert txs[0].description == "Aluguel março"
    assert txs[0].category is Category.MORADIA
    assert len(txs[0].id) == 16  # no ID column -> generated


def test_missing_required_column_raises() -> None:
    with pytest.raises(SourceError, match="Valor"):
        list(CsvSource(FIXTURES / "missing_valor.csv").read())


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(SourceError):
        list(CsvSource(tmp_path / "nope.csv").read())


def test_invalid_rows_are_skipped_and_counted(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    path.write_text(
        "Data,Valor,Descrição\n2024-01-01,-10.5,Ok\nnot-a-date,-1,Bad date\n"
        "2024-01-02,abc,Bad amount\n2024-01-03,-2,\n",
        encoding="utf-8",
    )
    source = CsvSource(path, columns=CsvColumns(category=None, id=None))
    assert len(list(source.read())) == 1
    assert source.skipped == 3
    list(source.read())
    assert source.skipped == 3  # reset on each read, not accumulated
