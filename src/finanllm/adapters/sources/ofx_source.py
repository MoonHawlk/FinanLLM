"""OFX statement source (a file, or a directory of *.ofx files)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from finanllm.domain import Transaction
from finanllm.errors import MissingExtraError, SourceError


def _load_ofxparse() -> Any:
    try:
        import ofxparse
    except ImportError as exc:
        raise MissingExtraError("ofx", "OFX source") from exc
    return ofxparse


class OfxSource:
    def __init__(self, path: Path, encoding: str = "ISO-8859-1", name: str = "ofx") -> None:
        self.path = path
        self.encoding = encoding
        self.name = name
        self._ofxparse = _load_ofxparse()

    def _files(self) -> list[Path]:
        if self.path.is_dir():
            return sorted(self.path.glob("*.ofx"))
        if self.path.is_file():
            return [self.path]
        raise SourceError(f"OFX path not found: {self.path}")

    def read(self) -> Iterator[Transaction]:
        for file in self._files():
            try:
                with file.open(encoding=self.encoding) as handle:
                    ofx = self._ofxparse.OfxParser.parse(handle)
                for account in ofx.accounts:
                    for item in account.statement.transactions:
                        yield Transaction(
                            id=str(item.id),
                            date=item.date.date(),
                            amount=item.amount,
                            description=(item.memo or item.payee or ""),
                            source=self.name,
                        )
            except SourceError:
                raise
            except Exception as exc:  # ofxparse raises assorted types on malformed input
                raise SourceError(f"cannot parse {file}: {exc}") from exc
