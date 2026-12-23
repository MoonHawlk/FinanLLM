"""Ports for transaction origins: bounded sources and unbounded streams."""

import threading
from collections.abc import Iterator
from typing import Protocol

from finanllm.domain import Transaction


class TransactionSource(Protocol):
    name: str

    def read(self) -> Iterator[Transaction]: ...


class TransactionStream(Protocol):
    name: str

    def subscribe(self, stop: threading.Event) -> Iterator[Transaction]: ...
