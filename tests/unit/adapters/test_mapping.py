import datetime
from decimal import Decimal

import pytest

from finanllm.adapters.sources._mapping import (
    MAX_DESCRIPTION_LENGTH,
    CsvColumns,
    IdDisambiguator,
    clip_description,
    parse_amount,
    row_to_transaction,
)


def test_accepts_native_types() -> None:
    row = {"Data": datetime.datetime(2024, 5, 1, 10, 0), "Valor": 12.5, "Descrição": "Café"}
    tx = row_to_transaction(row, CsvColumns(), "databricks")
    assert tx.date == datetime.date(2024, 5, 1)
    assert tx.amount == Decimal("12.5")
    assert tx.source == "databricks"


def test_accepts_decimal_and_date() -> None:
    row = {"Data": datetime.date(2024, 5, 1), "Valor": Decimal("-3.10"), "Descrição": "X"}
    assert row_to_transaction(row, CsvColumns(), "s").amount == Decimal("-3.10")


@pytest.mark.parametrize("bad", [Decimal("NaN"), Decimal("Infinity"), float("nan"), float("inf")])
def test_native_non_finite_amount_rejected(bad: object) -> None:
    row = {"Data": datetime.date(2024, 5, 1), "Valor": bad, "Descrição": "X"}
    with pytest.raises(ValueError, match="invalid amount"):
        row_to_transaction(row, CsvColumns(), "s")


def test_missing_required_key_raises_value_error_naming_column() -> None:
    row = {"Data": datetime.date(2024, 5, 1), "Descrição": "X"}
    with pytest.raises(ValueError, match="Valor"):
        row_to_transaction(row, CsvColumns(), "s")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.234,56", Decimal("1234.56")),
        ("-1.234,56", Decimal("-1234.56")),
        ("1.234.567,8", Decimal("1234567.8")),
        ("1234,56", Decimal("1234.56")),
        ("-45,90", Decimal("-45.90")),
        ("1.234", Decimal("1234")),
        ("12", Decimal("12")),
        (" +3,5 ", Decimal("3.5")),
    ],
)
def test_comma_decimal_accepts_brazilian_formats(text: str, expected: Decimal) -> None:
    assert parse_amount(text, ",") == expected


@pytest.mark.parametrize(
    "text", ["-1467.52", "45.9", "1,234.56", "1.23,45", "12.34.56", "1,2,3", "1.2345,00", ""]
)
def test_comma_decimal_rejects_dot_decimal_or_inconsistent_text(text: str) -> None:
    with pytest.raises(ValueError, match="invalid amount"):
        parse_amount(text, ",")


@pytest.mark.parametrize("value", ["1e13", "-1e30", "1e999999999999", Decimal("1e20"), 10**14])
def test_amount_bound_is_enforced_while_parsing(value: object) -> None:
    with pytest.raises(ValueError, match="invalid amount"):
        parse_amount(value)


def test_huge_amount_row_raises_value_error_not_overflow() -> None:
    row = {"Data": "2024-05-01", "Valor": "1e999999999999", "Descrição": "X"}
    with pytest.raises(ValueError):
        row_to_transaction(row, CsvColumns(id=None), "s")


def test_identical_rows_get_distinct_stable_ids_with_a_disambiguator() -> None:
    row = {"Data": "2024-05-01", "Valor": "-15.90", "Descrição": "UBER *TRIP"}
    first = IdDisambiguator()
    ids = [row_to_transaction(row, CsvColumns(id=None), "s", ids=first).id for _ in range(3)]
    assert len(set(ids)) == 3
    second = IdDisambiguator()
    again = [row_to_transaction(row, CsvColumns(id=None), "s", ids=second).id for _ in range(3)]
    assert again == ids  # a re-read yields the same ids: ingestion stays idempotent


def test_without_disambiguator_identical_rows_share_the_derived_id() -> None:
    row = {"Data": "2024-05-01", "Valor": "-15.90", "Descrição": "UBER *TRIP"}
    a = row_to_transaction(row, CsvColumns(id=None), "s")
    b = row_to_transaction(row, CsvColumns(id=None), "s")
    assert a.id == b.id


def test_explicit_id_is_kept_even_with_a_disambiguator() -> None:
    row = {"ID": "abc", "Data": "2024-05-01", "Valor": "1", "Descrição": "X"}
    ids = IdDisambiguator()
    assert [row_to_transaction(row, CsvColumns(), "s", ids=ids).id for _ in range(2)] == [
        "abc",
        "abc",
    ]


def test_long_description_is_clipped_on_a_word_boundary_without_partial_numbers() -> None:
    words = "Pix enviado para fulano " * 30  # > 500 chars
    text = words + "cartao 1234 5678 9012 3456"
    row = {"Data": "2024-05-01", "Valor": "-1", "Descrição": text}
    tx = row_to_transaction(row, CsvColumns(id=None), "s")
    assert len(tx.description) <= MAX_DESCRIPTION_LENGTH
    assert text.startswith(tx.description)
    assert not tx.description[-1].isdigit()


def test_clip_description_drops_a_cut_token_and_trailing_digit_groups() -> None:
    text = "a" * 490 + " 1234 5678 9012 3456"
    assert clip_description(text) == "a" * 490
    assert clip_description("short 123") == "short 123"
    assert clip_description("x" * 600) == ""


def test_id_is_derived_from_the_full_description_before_clipping() -> None:
    base = "Pix enviado para fulano " * 30
    rows = [
        {"Data": "2024-05-01", "Valor": "-1", "Descrição": base + suffix}
        for suffix in ("loja A", "loja B")
    ]
    a, b = (row_to_transaction(r, CsvColumns(id=None), "s") for r in rows)
    assert a.description == b.description
    assert a.id != b.id


def test_literal_hash_n_description_does_not_collide_with_a_duplicate() -> None:
    rows = [
        {"Data": "2024-05-01", "Valor": "-15.90", "Descrição": "UBER *TRIP"},
        {"Data": "2024-05-01", "Valor": "-15.90", "Descrição": "UBER *TRIP"},
        {"Data": "2024-05-01", "Valor": "-15.90", "Descrição": "UBER *TRIP#2"},
    ]
    ids = IdDisambiguator()
    got = [row_to_transaction(r, CsvColumns(id=None), "s", ids=ids).id for r in rows]
    assert len(set(got)) == 3  # all three rows are kept


def test_first_occurrence_keeps_the_plain_derived_id_and_all_ids_are_16_hex() -> None:
    import re

    row = {"Data": "2024-05-01", "Valor": "-15.90", "Descrição": "UBER *TRIP"}
    ids = IdDisambiguator()
    got = [row_to_transaction(row, CsvColumns(id=None), "s", ids=ids).id for _ in range(3)]
    assert got[0] == row_to_transaction(row, CsvColumns(id=None), "s").id
    assert all(re.fullmatch(r"[0-9a-f]{16}", i) for i in got)


def test_duplicate_id_cannot_be_forged_by_any_description() -> None:
    from finanllm.domain import make_transaction_id

    date, amount = datetime.date(2024, 5, 1), Decimal("-15.90")
    ids = IdDisambiguator()
    base = make_transaction_id(date, amount, "X")
    ids(base, date, amount, "X")
    second = ids(base, date, amount, "X")
    forged = {"X#2", "X\x002", "X\x00dup\x002", "dup|2|X", "X|2"}
    assert second not in {make_transaction_id(date, amount, d) for d in forged}
