import re
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from finanllm.adapters.sources.ofx_source import OfxSource
from finanllm.errors import SourceError

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "sample.ofx"


def test_reads_two_transactions() -> None:
    txs = list(OfxSource(FIXTURE).read())
    assert all(re.fullmatch(r"[0-9a-f]{16}", tx.id) for tx in txs)
    assert len({tx.id for tx in txs}) == 2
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


HEADER = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX>
<SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS>
<DTSERVER>20240601120000<LANGUAGE>POR</SONRS></SIGNONMSGSRSV1>
<BANKMSGSRSV1>
"""


def _stmttrn(fitid: str, posted: str, amount: str, memo: str, kind: str = "DEBIT") -> str:
    memo_tag = f"<MEMO>{memo}\n" if memo else ""
    return (
        f"<STMTTRN>\n<TRNTYPE>{kind}\n<DTPOSTED>{posted}\n<TRNAMT>{amount}\n"
        f"<FITID>{fitid}\n{memo_tag}</STMTTRN>\n"
    )


def _account(acct: str, *transactions: str) -> str:
    return (
        "<STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS><CURDEF>BRL\n"
        f"<BANKACCTFROM><BANKID>0001<ACCTID>{acct}<ACCTTYPE>CHECKING</BANKACCTFROM>\n"
        "<BANKTRANLIST><DTSTART>20240501<DTEND>20240531\n"
        + "".join(transactions)
        + "</BANKTRANLIST><LEDGERBAL><BALAMT>0<DTASOF>20240531</LEDGERBAL>"
        "</STMTRS></STMTTRNRS>\n"
    )


def _write(tmp_path: Path, *accounts: str, name: str = "s.ofx") -> Path:
    path = tmp_path / name
    path.write_bytes((HEADER + "".join(accounts) + "</BANKMSGSRSV1>\n</OFX>\n").encode("cp1252"))
    return path


def test_late_evening_local_date_is_kept(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _account(
            "1",
            _stmttrn("A1", "20240531223000[-3:BRT]", "-10.00", "Jantar"),
            _stmttrn("A2", "20241231233000.000[-03:BRT]", "-20.00", "Reveillon"),
        ),
    )
    dates = [tx.date.isoformat() for tx in OfxSource(path).read()]
    assert dates == ["2024-05-31", "2024-12-31"]


def test_same_fitid_in_two_accounts_gives_distinct_ids(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _account("111", _stmttrn("OFX0001", "20240510", "-45.90", "Padaria")),
        _account("222", _stmttrn("OFX0001", "20240510", "-45.90", "Padaria")),
    )
    txs = list(OfxSource(path).read())
    assert len(txs) == 2
    assert txs[0].id != txs[1].id


def test_same_fitid_with_different_content_gives_distinct_ids(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _account(
            "1",
            _stmttrn("OFX0001", "20240510", "-45.90", "Padaria"),
            _stmttrn("OFX0001", "20240515", "2500.00", "Salario", kind="CREDIT"),
        ),
    )
    txs = list(OfxSource(path).read())
    assert len({tx.id for tx in txs}) == 2


def test_reimporting_the_same_statement_keeps_the_same_ids() -> None:
    first = [tx.id for tx in OfxSource(FIXTURE).read()]
    assert [tx.id for tx in OfxSource(FIXTURE).read()] == first


def test_blank_description_falls_back_to_the_transaction_type(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _account(
            "1",
            _stmttrn("B1", "20240510", "-5.00", ""),
            _stmttrn("B2", "20240511", "-6.00", "Ok"),
        ),
    )
    source = OfxSource(path)
    txs = list(source.read())
    assert [tx.description for tx in txs] == ["OFX debit", "Ok"]
    assert txs[0].amount == Decimal("-5.00")
    assert source.skipped == 0


def test_invalid_transaction_is_skipped_and_counted_not_fatal(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        _account(
            "1",
            _stmttrn("C1", "20240510", "-1e20", "Too big"),
            _stmttrn("C2", "20240511", "-6.00", "Ok"),
        ),
    )
    source = OfxSource(path)
    assert [tx.description for tx in source.read()] == ["Ok"]
    assert source.skipped == 1
    list(source.read())
    assert source.skipped == 1  # reset on each read


def test_accented_text_decodes_from_the_header_charset(tmp_path: Path) -> None:
    path = _write(tmp_path, _account("1", _stmttrn("D1", "20240510", "-5.00", "Farmácia São João")))
    assert [tx.description for tx in OfxSource(path).read()] == ["Farmácia São João"]


def test_tz_suffix_strip_is_linear_on_unclosed_brackets() -> None:
    import time

    from finanllm.adapters.sources.ofx_source import _TZ_SUFFIX

    chunk = b"<DTPOSTED>20240531223000 [-3:BRT\n"
    hostile = chunk * (500_000 // len(chunk))
    start = time.perf_counter()
    _TZ_SUFFIX.sub(rb"\1", hostile)
    assert time.perf_counter() - start < 0.5


def test_tz_suffix_strip_is_linear_on_one_unclosed_bracket() -> None:
    import time

    from finanllm.adapters.sources.ofx_source import _TZ_SUFFIX

    chunk = b"<DTPOSTED>20240531223000["
    hostile = chunk * (500_000 // len(chunk))
    start = time.perf_counter()
    _TZ_SUFFIX.sub(rb"\1", hostile)
    assert time.perf_counter() - start < 0.5
