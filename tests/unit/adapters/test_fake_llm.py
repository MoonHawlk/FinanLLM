from finanllm.adapters.llm.fake import FakeLLM
from finanllm.domain import Category, classifiable_categories


def _cat(text: str, categories=None) -> Category:
    return FakeLLM().classify([text], categories or classifiable_categories())[0].category


def test_pix_recebido_is_income():
    p = FakeLLM().classify(["Pix - Recebido - x"], classifiable_categories())[0]
    assert p.category is Category.RECEITAS
    assert p.confidence == 0.9


def test_accent_insensitive_and_ordered():
    assert _cat("Salário Empresa") is Category.RECEITAS
    assert _cat("Água e esgoto") is Category.MORADIA
    assert _cat("Cartão de crédito") is Category.COMPRAS


def test_word_boundaries_for_short_tokens():
    assert _cat("Estimativa qualquer") is Category.UNCATEGORIZED
    assert _cat("Recarga TIM") is Category.TELEFONE
    assert _cat("Uber 99 pop") is Category.TRANSPORTE


def test_no_match_is_uncategorized_with_zero_confidence():
    p = FakeLLM().classify(["zzz"], classifiable_categories())[0]
    assert (p.category, p.confidence) == (Category.UNCATEGORIZED, 0.0)


def test_never_returns_disallowed_category():
    p = FakeLLM().classify(["Supermercado X"], [Category.COMPRAS])[0]
    assert (p.category, p.confidence) == (Category.UNCATEGORIZED, 0.0)


def test_custom_rules():
    llm = FakeLLM({"foo": Category.SAUDE})
    assert llm.classify(["Foo"], classifiable_categories())[0].category is Category.SAUDE
