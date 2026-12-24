"""Composition root: the only module (besides tests) that imports adapters.

Consumers (API, UI, MCP server, CLI) receive an `AppContext` and never build adapters.
"""

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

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
from finanllm.errors import ConfigError, SourceError
from finanllm.ports import LLMClient, TransactionRepository, TransactionSource, TransactionStream
from finanllm.services import IngestionService, IngestReport, InsightsService
from finanllm.services.classification import ClassificationService, PredictionCache


@dataclass
class AppContext:
    settings: Settings
    repository: TransactionRepository
    ingestion: IngestionService
    insights: InsightsService
    classification: ClassificationService
    stop_event: threading.Event


def build_llm(settings: Settings) -> LLMClient:
    # Only forward `model` when set, so each adapter keeps its own default.
    model: dict[str, Any] = {} if settings.llm_model is None else {"model": settings.llm_model}
    if settings.llm_provider == "ollama":
        return OllamaLLM(host=settings.ollama_host, **model)
    if settings.llm_provider == "anthropic":
        if not settings.allow_remote_llm:
            raise ConfigError(
                "The anthropic provider sends transaction descriptions to a third party; "
                "set FINANLLM_ALLOW_REMOTE_LLM=true to opt in, or use the local ollama provider"
            )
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
    return CsvSource(path, sep=settings.csv_sep, decimal=settings.csv_decimal)


def build_source(settings: Settings) -> TransactionSource | TransactionStream:
    match settings.source:
        case "csv":
            return CsvSource(settings.csv_path, sep=settings.csv_sep, decimal=settings.csv_decimal)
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


def build_context(settings: Settings | None = None) -> AppContext:
    settings = settings or Settings()
    repository = InMemoryRepository()
    classification = ClassificationService(
        build_llm(settings),
        PredictionCache(settings.cache_path),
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


def start_stream(ctx: AppContext) -> threading.Thread | None:
    """Run the configured stream on a daemon thread; None for batch sources."""
    if not _is_stream(ctx.settings):
        return None
    source = cast(TransactionStream, build_source(ctx.settings))
    thread = threading.Thread(
        target=ctx.ingestion.consume_stream,
        args=(source, ctx.stop_event),
        name="finanllm-stream",
        daemon=True,
    )
    thread.start()
    return thread
