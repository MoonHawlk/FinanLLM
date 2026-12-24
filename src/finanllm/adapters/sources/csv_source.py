"""CSV file source."""

import csv
from collections.abc import Iterator
from pathlib import Path

from finanllm.adapters.sources._mapping import CsvColumns, IdDisambiguator, row_to_transaction
from finanllm.domain import Transaction
from finanllm.errors import SourceError

__all__ = ["CsvColumns", "CsvSource"]


class CsvSource:
    def __init__(
        self,
        path: Path,
        columns: CsvColumns = CsvColumns(),  # noqa: B008 - frozen dataclass default
        sep: str = ",",
        decimal: str = ".",
        encoding: str = "utf-8-sig",
        name: str = "csv",
    ) -> None:
        self.path = path
        self.columns = columns
        self.sep = sep
        self.decimal = decimal
        self.encoding = encoding
        self.name = name
        self.skipped = 0

    def read(self) -> Iterator[Transaction]:
        self.skipped = 0
        ids = IdDisambiguator()
        try:
            with self.path.open(encoding=self.encoding, newline="") as handle:
                reader = csv.DictReader(handle, delimiter=self.sep)
                header = reader.fieldnames or []
                for required in (self.columns.date, self.columns.amount, self.columns.description):
                    if required not in header:
                        raise SourceError(f"{self.path}: missing required column {required!r}")
                for row in reader:
                    try:
                        yield row_to_transaction(
                            row, self.columns, self.name, self.decimal, ids=ids
                        )
                    except ValueError:
                        self.skipped += 1
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            raise SourceError(f"cannot read {self.path}: {exc}") from exc
