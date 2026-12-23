"""Deterministic keyword classifier used by tests and the offline demo."""

import re
import unicodedata
from collections.abc import Mapping, Sequence

from finanllm.domain import Category
from finanllm.ports.llm import Prediction
from finanllm.services.classification import normalize_description

DEFAULT_RULES: dict[str, Category] = {
    r"recebid|salario|pix - recebido": Category.RECEITAS,
    r"supermerc|mercado|atacad": Category.MERCADO,
    r"telefone|celular|\bvivo\b|\bclaro\b|\btim\b": Category.TELEFONE,
    r"posto|combust|gasolina": Category.COMBUSTIVEL,
    r"uber|\b99 ?pop\b|metro|onibus": Category.TRANSPORTE,
    r"farmac|drogaria|hospital|clinica|mensalidade clube": Category.SAUDE,
    r"aluguel|condominio|energia|\bagua\b": Category.MORADIA,
    r"escola|curso|faculdade": Category.EDUCACAO,
    r"restaurante|ifood|lanchonete|padaria": Category.ALIMENTACAO,
    r"invest|cdb|tesouro|aplicac": Category.INVESTIMENTO,
    r"\bted\b|transf|\bpix\b": Category.TRANSFERENCIAS,
    r"compra|cartao|boleto": Category.COMPRAS,
}


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


class FakeLLM:
    name = "fake"

    def __init__(self, rules: Mapping[str, Category] | None = None) -> None:
        source = DEFAULT_RULES if rules is None else rules
        self._rules = [(re.compile(pattern), category) for pattern, category in source.items()]

    def classify(
        self, descriptions: Sequence[str], categories: Sequence[Category]
    ) -> list[Prediction]:
        allowed = set(categories)
        return [self._classify_one(text, allowed) for text in descriptions]

    def _classify_one(self, text: str, allowed: set[Category]) -> Prediction:
        haystack = _strip_accents(normalize_description(text))
        for pattern, category in self._rules:
            if pattern.search(haystack):
                if category in allowed:
                    return Prediction(category=category, confidence=0.9, rationale="keyword rule")
                break
        return Prediction(category=Category.UNCATEGORIZED, confidence=0.0, rationale="no rule")
