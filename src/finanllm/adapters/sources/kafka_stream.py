"""Kafka stream (requires the ``kafka`` extra unless a consumer factory is injected)."""

import json
import logging
import threading
from collections.abc import Callable, Iterator
from typing import Any

from finanllm.adapters.sources._mapping import CsvColumns, row_to_transaction
from finanllm.domain import Transaction
from finanllm.errors import MissingExtraError, SourceError

logger = logging.getLogger(__name__)

_COLUMNS = CsvColumns(
    date="date", amount="amount", description="description", category="category", id="id"
)


class KafkaStream:
    """Consumes JSON messages ``{date, amount, description, category?, id?}`` from a topic."""

    def __init__(
        self,
        topic: str,
        bootstrap_servers: str,
        group_id: str = "finanllm",
        consumer_factory: Callable[[dict[str, str]], Any] | None = None,
        poll_timeout_s: float = 0.5,
        name: str = "kafka",
    ) -> None:
        self.topic = topic
        self.bootstrap_servers = bootstrap_servers
        self.group_id = group_id
        self.consumer_factory = consumer_factory
        self.poll_timeout_s = poll_timeout_s
        self.name = name
        self.skipped = 0
        self._consumer_cls: Any = None
        if consumer_factory is None:
            # Check the extra eagerly, on the caller's thread: inside the stream's daemon
            # thread the install hint would never reach the CLI.
            try:
                from confluent_kafka import Consumer
            except ImportError as exc:
                raise MissingExtraError("kafka", "Kafka stream") from exc
            self._consumer_cls = Consumer

    def _create_consumer(self) -> Any:
        config = {
            "bootstrap.servers": self.bootstrap_servers,
            "group.id": self.group_id,
            "auto.offset.reset": "latest",
        }
        if self.consumer_factory is not None:
            return self.consumer_factory(config)
        return self._consumer_cls(config)

    def subscribe(self, stop: threading.Event) -> Iterator[Transaction]:
        self.skipped = 0
        try:
            consumer = self._create_consumer()
        except MissingExtraError:
            raise
        except Exception as exc:
            raise SourceError(f"cannot create Kafka consumer: {exc}") from exc
        try:
            consumer.subscribe([self.topic])
            while not stop.is_set():
                message = consumer.poll(self.poll_timeout_s)
                if message is None:
                    continue
                if message.error():
                    logger.warning("kafka error on %s: %s", self.topic, message.error())
                    self.skipped += 1
                    continue
                try:
                    payload = json.loads(message.value())
                    if not isinstance(payload, dict):
                        raise ValueError("message is not a JSON object")
                    tx = row_to_transaction(payload, _COLUMNS, self.name)
                except (ValueError, TypeError):
                    self.skipped += 1
                    continue
                yield tx
        finally:
            consumer.close()
