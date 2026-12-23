"""Transaction categories. Values stay in Portuguese, matching the sample data."""

from enum import StrEnum


class Category(StrEnum):
    RECEITAS = "Receitas"
    ALIMENTACAO = "Alimentação"
    COMPRAS = "Compras"
    TRANSFERENCIAS = "Transferências para terceiros"
    MERCADO = "Mercado"
    SAUDE = "Saúde"
    TELEFONE = "Telefone"
    MORADIA = "Moradia"
    EDUCACAO = "Educação"
    COMBUSTIVEL = "Combustível"
    INVESTIMENTO = "Investimento"
    TRANSPORTE = "Transporte"
    UNCATEGORIZED = "Não categorizado"


def classifiable_categories() -> list[Category]:
    """Categories a classifier may assign (everything but UNCATEGORIZED)."""
    return [c for c in Category if c is not Category.UNCATEGORIZED]


def parse_category(value: str | None) -> Category | None:
    """Map free text to a Category. Blank -> None; unknown -> UNCATEGORIZED."""
    if value is None or not value.strip():
        return None
    needle = value.strip().casefold()
    for category in Category:
        if category.value.casefold() == needle:
            return category
    return Category.UNCATEGORIZED
