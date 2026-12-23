"""Port for transaction storage."""

from collections.abc import Iterable
from typing import Protocol

from finanllm.domain import Transaction, TransactionFilter


class TransactionRepository(Protocol):
    def add_many(self, txs: Iterable[Transaction]) -> int:
        """Store transactions, skipping known ids. Returns the count of new ones."""
        ...

    def contains(self, tx_id: str) -> bool: ...

    def all(self) -> list[Transaction]: ...

    def query(self, f: TransactionFilter) -> list[Transaction]:
        """Matching transactions, sorted by date descending."""
        ...

    def clear(self) -> None: ...
