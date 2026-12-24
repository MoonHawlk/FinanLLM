"""OFX statement source (a file, or a directory of *.ofx files)."""

import io
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from finanllm.adapters.sources._mapping import clip_description
from finanllm.domain import Transaction, check_amount, make_transaction_id
from finanllm.errors import MissingExtraError, SourceError

# ofxparse converts "[-3:BRT]" offsets to naive UTC, which moves a 22:30 purchase in
# Brasília to the next day. Dropping the suffix keeps the bank's local calendar date.
# The bracket body is bounded and stops at a line break or tag, so an unclosed "[" in a
# malformed file cannot make every DT tag rescan to the end of the file.
_TZ_SUFFIX = re.compile(rb"(<DT[A-Z]+>\s*\d{8,14}(?:\.\d+)?)\s*\[[^\]\r\n<]{0,32}\]")


def _load_ofxparse() -> Any:
    try:
        import ofxparse
    except ImportError as exc:
        raise MissingExtraError("ofx", "OFX source") from exc
    return ofxparse


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


class OfxSource:
    """Reads OFX statements; ofxparse decodes the text using the header ``CHARSET``."""

    def __init__(self, path: Path, name: str = "ofx") -> None:
        self.path = path
        self.name = name
        self.skipped = 0
        self._ofxparse = _load_ofxparse()

    def _files(self) -> list[Path]:
        if self.path.is_dir():
            return sorted(self.path.glob("*.ofx"))
        if self.path.is_file():
            return [self.path]
        raise SourceError(f"OFX path not found: {self.path}")

    def _to_transaction(self, account_id: str, item: Any) -> Transaction:
        """Map one OFX item; raises ValueError (incl. pydantic) when it is unusable."""
        if item.date is None or item.amount is None:
            raise ValueError("OFX transaction without date or amount")
        date = item.date.date()
        amount = check_amount(item.amount)
        kind = _text(getattr(item, "type", None))
        description = _text(item.memo) or _text(item.payee) or (f"OFX {kind}" if kind else "")
        # FITID is unique only within one account: namespace it by account and content,
        # which stays idempotent when the same statement is imported again.
        tx_id = make_transaction_id(
            date, amount, f"ofx|{account_id}|{_text(item.id)}|{description}"
        )
        return Transaction(
            id=tx_id,
            date=date,
            amount=amount,
            description=clip_description(description),
            source=self.name,
        )

    def read(self) -> Iterator[Transaction]:
        self.skipped = 0
        for file in self._files():
            try:
                data = _TZ_SUFFIX.sub(rb"\1", file.read_bytes())
                ofx = self._ofxparse.OfxParser.parse(io.BytesIO(data))
                for account in ofx.accounts:
                    account_id = _text(getattr(account, "account_id", None))
                    for item in account.statement.transactions:
                        try:
                            tx = self._to_transaction(account_id, item)
                        except (ValueError, TypeError, AttributeError):
                            self.skipped += 1
                            continue
                        yield tx
            except SourceError:
                raise
            except Exception as exc:  # ofxparse raises assorted types on malformed input
                raise SourceError(f"cannot parse {file}: {exc}") from exc
