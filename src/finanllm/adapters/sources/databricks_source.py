"""Databricks SQL source (requires the ``databricks`` extra unless a connection is injected)."""

from collections.abc import Callable, Iterator
from typing import Any

from finanllm.adapters.sources._mapping import CsvColumns, IdDisambiguator, row_to_transaction
from finanllm.domain import Transaction
from finanllm.errors import MissingExtraError, SourceError

_FETCH_SIZE = 1000


class DatabricksSource:
    def __init__(
        self,
        query: str,
        *,
        host: str | None = None,
        http_path: str | None = None,
        token: str | None = None,
        columns: CsvColumns = CsvColumns(  # noqa: B008 - frozen dataclass default
            date="date", amount="amount", description="description", category="category", id="id"
        ),
        connection_factory: Callable[[], Any] | None = None,
        name: str = "databricks",
    ) -> None:
        self.query = query
        self.host = host
        self.http_path = http_path
        self.token = token
        self.columns = columns
        self.connection_factory = connection_factory
        self.name = name
        self.skipped = 0

    def _connect(self) -> Any:
        if self.connection_factory is not None:
            return self.connection_factory()
        if not (self.host and self.http_path and self.token):
            raise SourceError("Databricks source needs host, http_path and token")
        try:
            from databricks import sql
        except ImportError as exc:
            raise MissingExtraError("databricks", "Databricks source") from exc
        return sql.connect(
            server_hostname=self.host, http_path=self.http_path, access_token=self.token
        )

    def read(self) -> Iterator[Transaction]:
        self.skipped = 0
        try:
            connection = self._connect()
        except (SourceError, MissingExtraError):
            raise
        except Exception as exc:
            raise SourceError(f"cannot connect to Databricks: {exc}") from exc
        cursor = None
        ids = IdDisambiguator()
        try:
            cursor = connection.cursor()
            cursor.execute(self.query)
            if cursor.description is None:
                raise SourceError("Databricks query returned no result set")
            names = [col[0] for col in cursor.description]
            for required in (self.columns.date, self.columns.amount, self.columns.description):
                if required not in names:
                    raise SourceError(f"query result is missing required column {required!r}")
            while batch := cursor.fetchmany(_FETCH_SIZE):
                for values in batch:
                    try:
                        yield row_to_transaction(
                            dict(zip(names, values, strict=False)),
                            self.columns,
                            self.name,
                            ids=ids,
                        )
                    except ValueError:
                        self.skipped += 1
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError(f"Databricks query failed: {exc}") from exc
        finally:
            if cursor is not None:
                cursor.close()
            connection.close()
