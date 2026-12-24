"""Composition root: the only module (besides tests) that imports adapters.

Consumers (API, UI, MCP server, CLI) receive an `AppContext` and never build adapters.
"""

import importlib.util
import ipaddress
import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from finanllm.adapters.llm.anthropic import AnthropicLLM
from finanllm.adapters.llm.fake import FakeLLM
from finanllm.adapters.llm.ollama import OllamaLLM
from finanllm.adapters.repository.memory import InMemoryRepository
from finanllm.adapters.sources.csv_source import CsvSource
from finanllm.adapters.sources.databricks_source import DatabricksSource
from finanllm.adapters.sources.kafka_stream import KafkaStream
from finanllm.adapters.sources.mcp_source import McpSource
from finanllm.adapters.sources.ofx_source import OfxSource
from finanllm.adapters.sources.simulated_stream import SimulatedStream
from finanllm.config import STREAM_SOURCES, Settings
from finanllm.errors import ConfigError, MissingExtraError, SourceError
from finanllm.ports import LLMClient, TransactionRepository, TransactionSource, TransactionStream
from finanllm.services import IngestionService, IngestReport, InsightsService
from finanllm.services.classification import ClassificationService, PredictionCache

logger = logging.getLogger(__name__)

# Hosts an Ollama server may run on without sending data off the machine: loopback, or the
# docker-compose `ollama` service on the private compose network.
_LOCAL_LLM_HOSTS = frozenset({"localhost", "ollama"})


@dataclass
class AppContext:
    settings: Settings
    repository: TransactionRepository
    ingestion: IngestionService
    insights: InsightsService
    classification: ClassificationService
    stop_event: threading.Event


def _is_local_host(url: str) -> bool:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError as exc:
        raise ConfigError(f"FINANLLM_OLLAMA_HOST is not a valid URL: {exc}") from exc
    if host in _LOCAL_LLM_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _sends_off_machine(settings: Settings) -> bool:
    """True when the configured provider transmits descriptions to another machine (spec S2)."""
    if settings.llm_provider == "anthropic":
        return True
    return settings.llm_provider == "ollama" and not _is_local_host(settings.ollama_host)


def build_llm(settings: Settings) -> LLMClient:
    if _sends_off_machine(settings):
        if not settings.allow_remote_llm:
            if settings.llm_provider == "anthropic":
                raise ConfigError(
                    "The anthropic provider sends transaction descriptions to a third party; "
                    "set FINANLLM_ALLOW_REMOTE_LLM=true to opt in, or use the local ollama provider"
                )
            raise ConfigError(
                "FINANLLM_OLLAMA_HOST points to a non-local host, which sends transaction "
                "descriptions off this machine; set FINANLLM_ALLOW_REMOTE_LLM=true to opt in, "
                "or use a loopback host"
            )
        if not settings.redact_pii:
            logger.warning(
                "FINANLLM_REDACT_PII=false with a remote LLM provider (%s): unredacted "
                "transaction descriptions leave this machine",
                settings.llm_provider,
            )
    # Only forward `model` when set, so each adapter keeps its own default.
    model: dict[str, Any] = {} if settings.llm_model is None else {"model": settings.llm_model}
    if settings.llm_provider == "ollama":
        return OllamaLLM(host=settings.ollama_host, timeout_s=settings.ollama_timeout_s, **model)
    if settings.llm_provider == "anthropic":
        key = settings.anthropic_api_key
        return AnthropicLLM(api_key=key.get_secret_value() if key else None, **model)
    return FakeLLM()


def build_eval_service(settings: Settings, provider: str) -> ClassificationService:
    """Classifier for evaluation: the given provider, memory-only cache (no cache hits).

    Cached hits would distort the latency and token counts that `evaluate` reports.
    """
    effective = settings.model_copy(update={"llm_provider": provider})
    return ClassificationService(
        build_llm(effective), PredictionCache(None), redact_pii=effective.redact_pii
    )


def build_csv_source(settings: Settings, path: Path) -> TransactionSource:
    """CSV source for an arbitrary file, using the configured separator and decimal mark."""
    return CsvSource(
        path, sep=settings.csv_sep, decimal=settings.csv_decimal, encoding=settings.csv_encoding
    )


def build_source(settings: Settings) -> TransactionSource | TransactionStream:
    match settings.source:
        case "csv":
            return build_csv_source(settings, settings.csv_path)
        case "ofx":
            return OfxSource(settings.ofx_path)
        case "databricks":
            if not settings.databricks_query:
                raise SourceError("Databricks source requires FINANLLM_DATABRICKS_QUERY")
            token = settings.databricks_token
            return DatabricksSource(
                settings.databricks_query,
                host=settings.databricks_host,
                http_path=settings.databricks_http_path,
                token=token.get_secret_value() if token else None,
            )
        case "mcp":
            return McpSource(
                settings.mcp_tool,
                command=settings.mcp_command,
                args=settings.mcp_args or None,
                url=settings.mcp_url,
            )
        case "simulated":
            return SimulatedStream(interval_s=settings.stream_interval_s)
        case "kafka":
            return KafkaStream(settings.kafka_topic, settings.kafka_bootstrap_servers)


def _is_stream(settings: Settings) -> bool:
    return settings.source in STREAM_SOURCES


def cache_path_for(settings: Settings) -> Path:
    """One prediction cache per provider and model, so switching never replays old labels.

    `.cache/predictions.json` becomes `.cache/predictions-<provider>-<model>.json`; the model
    is `default` when FINANLLM_LLM_MODEL is unset (the adapter's own default).
    """
    tag = re.sub(
        r"[^A-Za-z0-9._-]", "_", f"{settings.llm_provider}-{settings.llm_model or 'default'}"
    )
    path = settings.cache_path
    return path.with_name(f"{path.stem}-{tag}{path.suffix}")


def build_context(settings: Settings | None = None) -> AppContext:
    settings = settings or Settings()
    repository = InMemoryRepository()
    classification = ClassificationService(
        build_llm(settings),
        PredictionCache(cache_path_for(settings)),
        redact_pii=settings.redact_pii,
    )
    ingestion = IngestionService(
        repository, classification if settings.classify_on_ingest else None
    )
    return AppContext(
        settings=settings,
        repository=repository,
        ingestion=ingestion,
        insights=InsightsService(repository),
        classification=classification,
        stop_event=threading.Event(),
    )


def load_initial_data(ctx: AppContext) -> IngestReport | None:
    """Ingest a batch source; streams are left to `start_stream` (returns None)."""
    if _is_stream(ctx.settings):
        return None
    return ctx.ingestion.ingest(cast(TransactionSource, build_source(ctx.settings)))


def _run_stream(ctx: AppContext, source: TransactionStream) -> None:
    # A daemon thread's exception would otherwise only reach the default excepthook, leaving
    # a silently frozen live feed.
    try:
        # batch_size=1: each transaction is stored on arrival; a quiet topic must not hold back
        # a partial batch indefinitely.
        ctx.ingestion.consume_stream(source, ctx.stop_event, batch_size=1)
    except Exception:
        logger.exception("stream %s stopped", source.name)


def start_stream(ctx: AppContext) -> threading.Thread | None:
    """Run the configured stream on a daemon thread; None for batch sources."""
    if not _is_stream(ctx.settings):
        return None
    # Fail in the caller (with the install hint) rather than later inside the thread.
    if ctx.settings.source == "kafka" and importlib.util.find_spec("confluent_kafka") is None:
        raise MissingExtraError("kafka", "Kafka stream")
    source = cast(TransactionStream, build_source(ctx.settings))
    thread = threading.Thread(
        target=_run_stream,
        args=(ctx, source),
        name="finanllm-stream",
        daemon=True,
    )
    thread.start()
    return thread
