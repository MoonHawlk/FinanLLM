"""Thread-safe in-memory repository."""

import threading
from collections.abc import Iterable

from finanllm.domain import Transaction, TransactionFilter


class InMemoryRepository:
    def __init__(self) -> None:
        self._items: dict[str, Transaction] = {}
        self._lock = threading.Lock()

    def add_many(self, txs: Iterable[Transaction]) -> int:
        items = list(txs)
        added = 0
        with self._lock:
            for tx in items:
                if tx.id not in self._items:
                    self._items[tx.id] = tx
                    added += 1
        return added

    def contains(self, tx_id: str) -> bool:
        with self._lock:
            return tx_id in self._items

    def all(self) -> list[Transaction]:
        with self._lock:
            return list(self._items.values())

    def query(self, f: TransactionFilter) -> list[Transaction]:
        matched = [tx for tx in self.all() if f.matches(tx)]
        return sorted(matched, key=lambda tx: tx.date, reverse=True)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
