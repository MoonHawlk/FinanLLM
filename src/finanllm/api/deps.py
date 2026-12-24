"""Shared dependencies: the app context and the query-string -> TransactionFilter mapping."""

import hmac
from typing import Annotated

from fastapi import Header, HTTPException, Query, Request

from finanllm.bootstrap import AppContext
from finanllm.domain import Category, TransactionFilter, parse_category

MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
_MONTH_DOC = "Month as YYYY-MM."


def get_ctx(request: Request) -> AppContext:
    ctx: AppContext = request.app.state.ctx
    return ctx


def require_api_key(request: Request, x_api_key: Annotated[str | None, Header()] = None) -> None:
    """Guard for mutating routes: enforced only when `FINANLLM_API_KEY` is set (spec S4)."""
    expected = get_ctx(request).settings.api_key
    if expected is None:
        return
    given = (x_api_key or "").encode()
    if not hmac.compare_digest(given, expected.get_secret_value().encode()):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid X-API-Key",
            headers={"WWW-Authenticate": "ApiKey"},
        )


def _parse_categories(values: list[str] | None) -> frozenset[Category] | None:
    if not values:
        return None
    parsed: set[Category] = set()
    for value in values:
        category = parse_category(value)
        # parse_category maps unknown text to UNCATEGORIZED; in a query that is an error.
        if category is None or (
            category is Category.UNCATEGORIZED
            and value.strip().casefold() != Category.UNCATEGORIZED.value.casefold()
        ):
            raise HTTPException(status_code=422, detail=f"Unknown category: {value!r}")
        parsed.add(category)
    return frozenset(parsed)


def filter_from_query(
    start_month: Annotated[
        str | None, Query(pattern=MONTH_PATTERN, description=f"First month. {_MONTH_DOC}")
    ] = None,
    end_month: Annotated[
        str | None, Query(pattern=MONTH_PATTERN, description=f"Last month. {_MONTH_DOC}")
    ] = None,
    category: Annotated[list[str] | None, Query(description="Repeatable category filter.")] = None,
    source: Annotated[list[str] | None, Query(description="Repeatable source filter.")] = None,
    q: Annotated[str | None, Query(description="Case-insensitive description search.")] = None,
) -> TransactionFilter:
    if start_month and end_month and start_month > end_month:
        raise HTTPException(status_code=422, detail="start_month must not be after end_month")
    return TransactionFilter(
        start_month=start_month,
        end_month=end_month,
        categories=_parse_categories(category),
        sources=frozenset(source) if source else None,
        text=q or None,
    )
