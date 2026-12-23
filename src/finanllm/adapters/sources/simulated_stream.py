"""Deterministic simulated transaction stream for demos (no infrastructure needed)."""

import datetime
import random
import threading
from collections.abc import Iterator
from decimal import Decimal

from finanllm.domain import Category, Transaction, make_transaction_id

# (description prefix, merchant, category, min amount, max amount); negative = expense.
_TEMPLATES: tuple[tuple[str, str, Category, int, int], ...] = (
    ("Pix - Recebido", "EMPRESA", Category.RECEITAS, 200, 9000),
    ("Transferência recebida", "EMPRESA", Category.RECEITAS, 500, 12000),
    ("Compra com Cartão", "SUPERMERCADO ABC", Category.MERCADO, -600, -30),
    ("Compra com Cartão", "RESTAURANTE SABOR", Category.ALIMENTACAO, -180, -20),
    ("Compra com Cartão", "POSTO SHELL", Category.COMBUSTIVEL, -350, -60),
    ("Pagamento de Boleto", "ALUGUEL IMOBILIARIA", Category.MORADIA, -2800, -900),
    ("Pagamento de Telefone", "OPERADORA TEL", Category.TELEFONE, -180, -50),
    ("Pagto Mensalidade Clube", "CLUBE ATLETICO", Category.SAUDE, -400, -80),
    ("Pagamento de Impostos", "RECEITA FEDERAL", Category.COMPRAS, -1500, -100),
    ("Pix - Enviado", "EMPRESA XYZ", Category.TRANSFERENCIAS, -1200, -30),
    ("TEDinternet", "EMPRESA XYZ", Category.TRANSPORTE, -900, -40),
    ("Pagto cartão crédito", "FATURA CARTAO", Category.EDUCACAO, -1600, -200),
)
_UNCATEGORIZED_ONE_IN = 5


class SimulatedStream:
    """Emits random but seed-deterministic transactions, roughly 1 in 5 left uncategorized."""

    def __init__(
        self,
        interval_s: float = 1.0,
        seed: int = 42,
        limit: int | None = None,
        name: str = "simulated",
    ) -> None:
        self.interval_s = interval_s
        self.seed = seed
        self.limit = limit
        self.name = name

    def _generate(self) -> Iterator[Transaction]:
        rng = random.Random(self.seed)
        today = datetime.date.today()
        seq = 0
        while self.limit is None or seq < self.limit:
            prefix, merchant, category, low, high = rng.choice(_TEMPLATES)
            cents = rng.randint(low * 100, high * 100)
            amount = Decimal(cents) / 100
            stamp = f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}"
            description = f"{prefix} - {today:%d/%m} {stamp} {merchant}"
            labeled = rng.randrange(_UNCATEGORIZED_ONE_IN) != 0
            seq += 1
            yield Transaction(
                id=make_transaction_id(today, amount, f"{description}#{seq}"),
                date=today,
                amount=amount,
                description=description,
                category=category if labeled else None,
                source=self.name,
            )

    def read(self) -> Iterator[Transaction]:
        """Yield ``limit`` transactions immediately (used by the source contract suite)."""
        if self.limit is None:
            raise ValueError("read() needs a finite limit; use subscribe() for unbounded streams")
        yield from self._generate()

    def subscribe(self, stop: threading.Event) -> Iterator[Transaction]:
        for tx in self._generate():
            if stop.is_set():
                return
            yield tx
            if stop.wait(self.interval_s):
                return
