"""Transaction filtering."""

from dataclasses import dataclass

from finanllm.domain.categories import Category
from finanllm.domain.transaction import Transaction


@dataclass(frozen=True)
class TransactionFilter:
    start_month: str | None = None
    end_month: str | None = None
    categories: frozenset[Category] | None = None
    sources: frozenset[str] | None = None
    text: str | None = None

    def matches(self, tx: Transaction) -> bool:
        if self.start_month is not None and tx.month < self.start_month:
            return False
        if self.end_month is not None and tx.month > self.end_month:
            return False
        if self.categories is not None and (tx.category or Category.UNCATEGORIZED) not in (
            self.categories
        ):
            return False
        if self.sources is not None and tx.source not in self.sources:
            return False
        return not (self.text and self.text.casefold() not in tx.description.casefold())
