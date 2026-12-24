"""FastAPI application factory. Routes call services through AppContext only."""

from importlib.resources import files
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Query, Response
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

import finanllm
from finanllm.api.deps import filter_from_query, get_ctx, require_api_key
from finanllm.api.schemas import (
    CategoryAmountOut,
    ClassifyIn,
    HealthOut,
    IngestReportOut,
    MonthPointOut,
    PredictionOut,
    RedactIn,
    RedactOut,
    SummaryOut,
    TransactionIn,
    TransactionOut,
    money,
)
from finanllm.bootstrap import AppContext
from finanllm.domain import TransactionFilter
from finanllm.errors import MissingExtraError
from finanllm.reports import build_report_pdf

Ctx = Annotated[AppContext, Depends(get_ctx)]
Filter = Annotated[TransactionFilter, Depends(filter_from_query)]

PDF_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/pdf": {}}},
    501: {"description": "The pdf extra is not installed"},
}
AUTH_RESPONSE: dict[int | str, dict[str, Any]] = {
    401: {"description": "Missing or invalid X-API-Key (only when FINANLLM_API_KEY is set)"}
}

system = APIRouter(tags=["system"])
transactions = APIRouter(tags=["transactions"])
insights = APIRouter(tags=["insights"])
classification = APIRouter(tags=["classification"])

# Installed wheels carry the manual as package data (hatch force-include); a source checkout
# (editable install, tests) serves it from the repository's docs/ folder.
_PACKAGED_MANUAL = ("_manual", "index.html")
_REPO_MANUAL = Path(__file__).resolve().parents[3] / "docs" / "manual" / "index.html"


def manual_file() -> Path | None:
    """The interactive manual's HTML file, or None when neither location has it."""
    packaged = Path(str(files("finanllm").joinpath(*_PACKAGED_MANUAL)))
    for candidate in (packaged, _REPO_MANUAL):
        if candidate.is_file():
            return candidate
    return None


@system.get("/health")
def health(ctx: Ctx) -> HealthOut:
    """Liveness check with the number of loaded transactions."""
    return HealthOut(status="ok", transactions=len(ctx.repository.all()))


@system.get("/manual", response_class=HTMLResponse, include_in_schema=False)
def manual() -> HTMLResponse:
    """The interactive operations manual (single HTML page; its demos call this API)."""
    path = manual_file()
    if path is None:
        raise HTTPException(
            status_code=404,
            detail="Manual not found: docs/manual/index.html is missing from this installation",
        )
    return HTMLResponse(path.read_text(encoding="utf-8"))


@insights.get("/summary")
def summary(ctx: Ctx, f: Filter) -> SummaryOut:
    """Income, expenses, balance and savings rate for the filtered transactions."""
    return SummaryOut.from_domain(ctx.insights.view(f).summary)


@insights.get("/report.pdf", response_class=Response, responses=PDF_RESPONSE)
def report_pdf(ctx: Ctx, f: Filter) -> Response:
    """Executive report as a PDF attachment (needs the `pdf` extra; 501 without it)."""
    try:
        content = build_report_pdf(ctx.insights.view(f), f)
    except MissingExtraError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="finanllm-relatorio.pdf"'},
    )


@transactions.get("/transactions")
def list_transactions(
    ctx: Ctx,
    f: Filter,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[TransactionOut]:
    """Filtered transactions, newest first."""
    txs = ctx.insights.view(f).transactions[offset : offset + limit]
    return [TransactionOut.from_domain(tx) for tx in txs]


@transactions.post(
    "/transactions",
    status_code=201,
    dependencies=[Depends(require_api_key)],
    responses=AUTH_RESPONSE,
)
def push_transactions(
    ctx: Ctx, body: Annotated[list[TransactionIn], Body(max_length=1000)]
) -> IngestReportOut:
    """Ingest pushed transactions (idempotent); uncategorized ones are classified."""
    report = ctx.ingestion.ingest_items([item.to_domain() for item in body])
    return IngestReportOut.from_domain(report)


@insights.get("/insights/by-category")
def expenses_by_category(ctx: Ctx, f: Filter) -> list[CategoryAmountOut]:
    """Expense totals per category, largest first."""
    view = ctx.insights.view(f)
    return [CategoryAmountOut(category=c, amount=money(a)) for c, a in view.expenses_by_category]


@insights.get("/insights/monthly-trend")
def monthly_trend(ctx: Ctx, f: Filter) -> list[MonthPointOut]:
    """Income, expenses and balance per month."""
    return [MonthPointOut.from_domain(p) for p in ctx.insights.view(f).monthly_trend]


@classification.post("/classify", dependencies=[Depends(require_api_key)], responses=AUTH_RESPONSE)
def classify(ctx: Ctx, body: ClassifyIn) -> list[PredictionOut]:
    """Classify free-text descriptions with the configured LLM provider."""
    predictions = ctx.classification.classify_descriptions(body.descriptions)
    return [PredictionOut.from_domain(p) for p in predictions]


@classification.post("/redact")
def redact(ctx: Ctx, body: RedactIn) -> RedactOut:
    """The exact text the classifier would send to a model (PII redacted unless disabled).

    Open on purpose: it reads and stores no data, so it needs no API key.
    """
    return RedactOut(redacted=ctx.classification.prepare_for_llm(body.text))


def create_api(ctx: AppContext) -> FastAPI:
    """Build the API app; routes reach services only through the given context."""
    app = FastAPI(
        title="FinanLLM API",
        version=finanllm.__version__,
        description="Personal finance analytics: insights, push ingestion and classification.",
    )
    app.state.ctx = ctx
    # DNS-rebinding guard: a hostile page that rebinds its name to 127.0.0.1 still sends its
    # own Host header, so only the configured names reach the routes (spec S4).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ctx.settings.allowed_hosts)
    for router in (system, transactions, insights, classification):
        app.include_router(router)
    return app
