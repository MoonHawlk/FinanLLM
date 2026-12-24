"""Command-line entry point: one Typer app for every delivery layer.

Delivery-layer modules (FastAPI, Dash, MCP, PDF) are imported lazily inside each command so
`import finanllm.cli` stays cheap and a missing optional extra only fails the command that
needs it. Errors that are the user's to fix (`MissingExtraError`, `ConfigError`, ...) are
printed as one line with exit code 1, never as a traceback.
"""

import datetime
import functools
import importlib
import ipaddress
import json
import re
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, cast

import typer

from finanllm.config import STREAM_SOURCES, Settings
from finanllm.domain import Category, TransactionFilter, parse_category
from finanllm.errors import FinanLLMError, MissingExtraError
from finanllm.ports import TransactionStream
from finanllm.services import IngestReport

if TYPE_CHECKING:  # bootstrap pulls in every adapter; import it only when a command runs
    from finanllm.bootstrap import AppContext

app = typer.Typer(
    name="finanllm",
    help="LLM-assisted personal finance analytics (dashboard, API, MCP, PDF report, eval).",
    no_args_is_help=True,
    add_completion=False,
)

_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


class Provider(StrEnum):
    """Open-source (local) provider first; remote providers are opt-in."""

    OLLAMA = "ollama"
    ANTHROPIC = "anthropic"
    FAKE = "fake"


class IngestSource(StrEnum):
    CSV = "csv"
    OFX = "ofx"
    DATABRICKS = "databricks"
    MCP = "mcp"
    SIMULATED = "simulated"
    KAFKA = "kafka"


def _guarded[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Turn expected domain errors into a one-line message and exit code 1."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return func(*args, **kwargs)
        except MissingExtraError as exc:
            typer.echo(f'Missing extra: pip install "finanllm[{exc.extra}]"', err=True)
        except FinanLLMError as exc:
            typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1)

    return wrapper


def _settings(**overrides: Any) -> Settings:
    """Environment settings, with the options the user actually passed taking precedence."""
    return Settings(**{k: v for k, v in overrides.items() if v is not None})


def _require(extra: str, feature: str, *modules: str) -> None:
    """Fail with the install hint before any heavy work when an extra's libraries are absent."""
    for module in modules:
        try:
            importlib.import_module(module)
        except ImportError as exc:
            raise MissingExtraError(extra, feature) from exc


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:  # any other hostname may resolve to a routable address
        return False


_WILDCARD_BINDS = frozenset({"0.0.0.0", "::"})


def _warn_if_exposed(host: str, advice: str, allowed_hosts: list[str]) -> None:
    # Any non-loopback bind (wildcard, LAN IP or hostname) may be reachable from the network.
    if _is_loopback(host):
        return
    typer.echo(
        f"WARNING: binding to {host} exposes this server on the network; {advice}.", err=True
    )
    # The servers check the Host header (DNS-rebinding guard): remote clients need their name
    # in the allow-list. No hint when it already allows any host or the bind name itself.
    name = f"[{host}]" if ":" in host else host  # IPv6 literals are bracketed in Host
    listed = {h.lower() for h in allowed_hosts}
    if "*" in listed or name.lower() in listed:
        return
    if host in _WILDCARD_BINDS:
        name = "<lan-name-or-ip>"
    typer.echo(
        f"NOTE: clients must use a host name listed in FINANLLM_ALLOWED_HOSTS "
        f"(now {json.dumps(allowed_hosts)}); add yours as a JSON list, e.g. "
        f"FINANLLM_ALLOWED_HOSTS='{json.dumps([*allowed_hosts, name])}'; "
        f'other hosts get 400 "Invalid host header".',
        err=True,
    )


def _loaded_context(settings: Settings) -> "AppContext":
    from finanllm.bootstrap import build_context, load_initial_data

    ctx = build_context(settings)
    load_initial_data(ctx)
    return ctx


def _month_option(value: str | None) -> str | None:
    if value is not None and not _MONTH.match(value):
        raise typer.BadParameter(f"{value!r} is not a valid month; expected YYYY-MM")
    return value


def _category_option(values: list[str] | None) -> frozenset[Category] | None:
    if not values:
        return None
    parsed: set[Category] = set()
    for value in values:
        category = parse_category(value)
        if category is None or (
            category is Category.UNCATEGORIZED
            and value.strip().casefold() != Category.UNCATEGORIZED.value.casefold()
        ):
            known = ", ".join(c.value for c in Category)
            raise typer.BadParameter(f"unknown category {value!r}; expected one of: {known}")
        parsed.add(category)
    return frozenset(parsed)


def _fail(message: str, code: int = 1) -> typer.Exit:
    typer.echo(f"Error: {message}", err=True)
    return typer.Exit(code)


def _write(target: Path, write: Callable[[Path], object]) -> None:
    """Create the parent directory and write; an OS failure is one line, exit 1."""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        write(target)
    except OSError as exc:
        raise _fail(f"cannot write {target}: {exc.strerror or exc}") from exc


def _echo_ingest(report: IngestReport) -> None:
    line = f"read={report.read} added={report.added} classified={report.classified}"
    # `skipped` (rows a source had to drop, e.g. an OFX entry with no description) is read
    # defensively: older IngestReport versions do not carry it. Shown only when non-zero.
    skipped = getattr(report, "skipped", 0)
    if skipped:
        line += f" skipped={skipped}"
    typer.echo(line)


@app.command()
@_guarded
def ingest(
    source: Annotated[
        IngestSource | None, typer.Option(help="Source kind (default: settings).")
    ] = None,
    path: Annotated[
        Path | None, typer.Option(help="CSV file or OFX file/directory to read.")
    ] = None,
) -> None:
    """Read a batch source, classify what is missing and report what was added."""
    chosen = source.value if source else None
    effective = _settings(source=chosen)
    path_overrides: dict[str, Any] = {}
    if path is not None:
        if effective.source == "ofx":
            path_overrides["ofx_path"] = path
        elif effective.source == "csv":
            path_overrides["csv_path"] = path
        else:
            raise _fail(
                f"--path only applies to the csv and ofx sources, not {effective.source}", 2
            )
    effective = _settings(source=chosen, **path_overrides)
    if effective.source in STREAM_SOURCES:
        raise _fail("stream sources are not batch-ingestible; use `stream-demo`.")
    from finanllm.bootstrap import build_context, load_initial_data

    ctx = build_context(effective)
    report = load_initial_data(ctx)
    if report is None:
        typer.echo("Nothing to load for this source: it is not a batch source.")
        return
    if report.read == 0:
        typer.echo("Nothing loaded: the source returned no transactions.")
        return
    _echo_ingest(report)


@app.command()
@_guarded
def classify(
    text: Annotated[list[str], typer.Argument(help="One or more transaction descriptions.")],
) -> None:
    """Classify descriptions with the configured provider (default: the offline fake)."""
    from finanllm.bootstrap import build_context

    ctx = build_context(_settings())
    for description, prediction in zip(
        text, ctx.classification.classify_descriptions(text), strict=True
    ):
        typer.echo(f"{description}")
        typer.echo(
            f"  {prediction.category.value}  confidence={prediction.confidence:.2f}"
            f"  rationale={prediction.rationale or '-'}"
        )


@app.command("eval")
@_guarded
def eval_(
    provider: Annotated[
        list[Provider],
        typer.Option(
            "--provider",
            help="Provider(s) to compare; repeatable. Local ollama is open source; anthropic "
            "sends descriptions to a third party and needs FINANLLM_ALLOW_REMOTE_LLM=true.",
        ),
    ] = [Provider.FAKE],  # noqa: B006 - typer copies defaults; never mutated
    golden: Annotated[
        Path | None,
        typer.Option(help="Golden CSV (default: FINANLLM_GOLDEN_PATH)."),
    ] = None,
    out: Annotated[Path, typer.Option(help="Directory for eval-<date>.md.")] = Path("reports"),
) -> None:
    """Score providers against the golden set and write a Markdown report."""
    from finanllm.bootstrap import build_eval_service
    from finanllm.services.evaluation import evaluate, load_golden, render_report

    settings = _settings()
    golden_path = golden or settings.golden_path
    if not golden_path.is_file():
        raise typer.BadParameter(f"golden file not found: {golden_path}", param_hint="--golden")
    rows = load_golden(golden_path)
    results = [
        evaluate(build_eval_service(settings, name.value), rows, name.value, settings.llm_model)
        for name in dict.fromkeys(provider)  # de-duplicate, keep order
    ]
    report = render_report(results)
    target = out / f"eval-{datetime.date.today().isoformat()}.md"
    _write(target, lambda t: t.write_text(report, encoding="utf-8"))
    typer.echo(report)
    typer.echo(f"Report written to {target}")


@app.command()
@_guarded
def dashboard(
    host: Annotated[
        str | None, typer.Option(help="Bind address (default: FINANLLM_API_HOST).")
    ] = None,
    port: Annotated[int, typer.Option(help="Port.")] = 8050,
    debug: Annotated[
        bool, typer.Option("--debug", help="Dash dev server in debug mode (dev only).")
    ] = False,
) -> None:
    """Serve the multi-page Dash dashboard (waitress; the Dash dev server with --debug)."""
    _require("ui", "Dashboard", "dash", "plotly")
    if not debug:
        _require("ui", "Dashboard", "waitress")
    from finanllm.bootstrap import start_stream
    from finanllm.ui.app import create_dash_app
    from finanllm.ui.config import load_dashboard_config

    settings = _settings()
    bind = host or settings.api_host
    if debug and not _is_loopback(bind):
        typer.echo(
            "Error: debug mode exposes the Werkzeug debugger; use --host 127.0.0.1", err=True
        )
        raise typer.Exit(2)
    _warn_if_exposed(
        bind,
        "the dashboard has no authentication; put it behind a reverse proxy with auth",
        settings.allowed_hosts,
    )
    ctx = _loaded_context(settings)
    start_stream(ctx)
    dash_app = create_dash_app(ctx, load_dashboard_config(settings.dashboard_config))
    try:
        if debug:
            dash_app.run(host=bind, port=port, debug=True)
        else:
            import waitress  # production WSGI server; the Dash dev server is for --debug only

            shown = f"[{bind}]" if ":" in bind else bind  # IPv6 literal in a URL
            typer.echo(f"Dash running on http://{shown}:{port}/ (waitress)")
            waitress.serve(dash_app.server, host=bind, port=port)
    finally:
        ctx.stop_event.set()


@app.command()
@_guarded
def api(
    host: Annotated[
        str | None, typer.Option(help="Bind address (default: FINANLLM_API_HOST).")
    ] = None,
    port: Annotated[int, typer.Option(help="Port.")] = 8000,
) -> None:
    """Serve the REST API (uvicorn)."""
    _require("api", "REST API", "fastapi", "uvicorn")
    import uvicorn

    from finanllm.api.app import create_api
    from finanllm.bootstrap import start_stream

    settings = _settings()
    bind = host or settings.api_host
    _warn_if_exposed(bind, "set FINANLLM_API_KEY to protect POST routes", settings.allowed_hosts)
    typer.echo(f"API key: {'set' if settings.api_key else 'not set (endpoints are open)'}")
    ctx = _loaded_context(settings)
    start_stream(ctx)
    try:
        uvicorn.run(create_api(ctx), host=bind, port=port)
    finally:
        ctx.stop_event.set()


@app.command()
@_guarded
def mcp() -> None:
    """Serve the MCP tools over stdio (for local agent clients)."""
    _require("mcp", "MCP server", "mcp")
    from finanllm.mcp.server import run_stdio

    run_stdio(_settings())


@app.command("stream-demo")
@_guarded
def stream_demo(
    count: Annotated[int, typer.Option(min=1, help="Transactions to show.")] = 20,
    interval: Annotated[float, typer.Option(min=0.0, help="Seconds between transactions.")] = 0.2,
) -> None:
    """Print simulated transactions as they arrive and are classified."""
    from finanllm.bootstrap import build_context, build_source

    ctx = build_context(_settings(source="simulated", stream_interval_s=interval))
    stream = cast(TransactionStream, build_source(ctx.settings))  # source is "simulated"
    shown = 0
    try:
        for tx in stream.subscribe(ctx.stop_event):
            (done,) = ctx.classification.classify_transactions([tx])
            category = (done.category or Category.UNCATEGORIZED).value
            typer.echo(f"{done.date}  {done.amount:>10}  {category:<30}  {done.description}")
            shown += 1
            if shown >= count:
                break
    finally:
        ctx.stop_event.set()


@app.command()
@_guarded
def report(
    out: Annotated[
        Path | None, typer.Option(help="PDF path (default: finanllm-relatorio-<date>.pdf).")
    ] = None,
    month_from: Annotated[
        str | None,
        typer.Option("--month-from", callback=_month_option, help="First month, YYYY-MM."),
    ] = None,
    month_to: Annotated[
        str | None,
        typer.Option("--month-to", callback=_month_option, help="Last month, YYYY-MM."),
    ] = None,
    category: Annotated[
        list[str] | None, typer.Option("--category", help="Only this category; repeatable.")
    ] = None,
) -> None:
    """Write the executive PDF report (requires the `pdf` extra)."""
    # Fail fast: without fpdf2, do not ingest (or classify through an LLM) only to fail later.
    _require("pdf", "PDF reports", "fpdf")
    from finanllm.reports import build_report_pdf

    if month_from and month_to and month_from > month_to:
        raise typer.BadParameter("--month-from must not be after --month-to")
    categories = _category_option(category)
    ctx = _loaded_context(_settings())
    flt = TransactionFilter(start_month=month_from, end_month=month_to, categories=categories)
    content = build_report_pdf(ctx.insights.view(flt), flt)
    target = out or Path(f"finanllm-relatorio-{datetime.date.today().isoformat()}.pdf")
    _write(target, lambda t: t.write_bytes(content))
    typer.echo(str(target))


if __name__ == "__main__":
    app()
