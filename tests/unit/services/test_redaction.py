import time

import pytest

from finanllm.services.redaction import redact


def test_redacts_all_pii_kinds() -> None:
    text = "Pix - Enviado - 123.456.789-09 joao@x.com (11) 91234-5678 conta 12345678"
    out = redact(text)
    for marker in ("[CPF]", "[EMAIL]", "[TELEFONE]", "[NUM]"):
        assert marker in out
    for original in ("123.456.789-09", "joao@x.com", "91234-5678", "12345678"):
        assert original not in out
    assert out.startswith("Pix - Enviado -")


def test_cnpj_wins_over_cpf_and_numbers() -> None:
    assert redact("Boleto 12.345.678/0001-95") == "Boleto [CNPJ]"


def test_phone_with_country_code() -> None:
    assert redact("Recarga +55 11 91234-5678") == "Recarga [TELEFONE]"


def test_unformatted_cpf() -> None:
    assert redact("Pix 12345678909") == "Pix [CPF]"


@pytest.mark.parametrize(
    "text",
    [
        "Compra com Cartão - 02/08 23:06 PADARIA",
        "Pagamento 5 parcelas 12345 ok",
        "Supermercado Extra",
    ],
)
def test_dates_times_and_short_numbers_are_kept(text: str) -> None:
    assert redact(text) == text


def test_long_digit_run_becomes_num() -> None:
    assert redact("Cartão 1234567890123456") == "Cartão [NUM]"


def test_person_names_are_not_redacted() -> None:
    assert redact("Pix - Recebido - Maria Silva") == "Pix - Recebido - Maria Silva"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("+55 11 98765 4321", "[TELEFONE]"),
        ("11 98765 4321", "[TELEFONE]"),
        ("98765-4321", "[TELEFONE]"),
        ("Pix 55 11 98765-4321", "Pix [TELEFONE]"),
        ("1234 5678 9012 3456", "[CARTAO]"),
        ("1234-5678-9012-3456", "[CARTAO]"),
        ("CPF 123 456 789 09", "CPF [CPF]"),
    ],
)
def test_extra_pii_vectors(text: str, expected: str) -> None:
    assert redact(text) == expected


@pytest.mark.parametrize("text", ["02/08/2024 23:06 R$ 1.234,56", "Mercado R$ 1.234,56"])
def test_dates_and_amounts_are_not_changed(text: str) -> None:
    assert redact(text) == text


@pytest.mark.parametrize(
    "text",
    ["x" * 200_000, "a@" + "b" * 200_000, "a@" * 100_000, "a@b." * 50_000, "1." * 100_000],
)
def test_redaction_is_linear_on_hostile_input(text: str) -> None:
    started = time.perf_counter()
    redact(text)
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("x" * 70 + "@gmail.com", "[EMAIL]"),
        ("joao.silva+x@gmail.com.br", "[EMAIL]"),
        ("a@b.co", "[EMAIL]"),
        ("a@b.co+joao@x.com", "[EMAIL]"),
        ("a@b.co.joao@x.com", "[EMAIL]"),
        ("de x@y.com, z@w.com", "de [EMAIL], [EMAIL]"),
    ],
)
def test_email_variants_are_masked(text: str, expected: str) -> None:
    assert redact(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Cartao 1234.5678.9012.3456", "Cartao [CARTAO]"),
        ("Amex 3782 822463 10005", "Amex [CARTAO]"),
        ("Amex 3782-822463-10005", "Amex [CARTAO]"),
        ("Amex 3782.822463.10005", "Amex [CARTAO]"),
    ],
)
def test_dotted_and_amex_cards_are_masked(text: str, expected: str) -> None:
    assert redact(text) == expected


@pytest.mark.parametrize("text", ["Mensalidade 2023-2024", "IPTU 2024/2025"])
def test_year_ranges_are_kept(text: str) -> None:
    assert redact(text) == text
