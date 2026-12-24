"""Runtime settings, loaded from `FINANLLM_*` environment variables and `.env`."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Sources that deliver an unbounded stream instead of a bounded batch.
STREAM_SOURCES = frozenset({"simulated", "kafka"})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FINANLLM_", env_file=".env", env_ignore_empty=True, extra="ignore"
    )

    source: Literal["csv", "ofx", "databricks", "mcp", "simulated", "kafka"] = "csv"
    csv_path: Path = Path("data/sample/transactions_sample.csv")
    csv_sep: str = ","
    csv_decimal: str = "."
    csv_encoding: str = "utf-8-sig"
    ofx_path: Path = Path("extratos")

    databricks_host: str | None = None
    databricks_http_path: str | None = None
    databricks_query: str | None = None
    databricks_token: SecretStr | None = None

    mcp_command: str | None = None
    mcp_args: list[str] = []
    mcp_url: str | None = None
    mcp_tool: str = "list_transactions"

    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_topic: str = "transactions"
    stream_interval_s: float = 1.0

    llm_provider: Literal["fake", "ollama", "anthropic"] = "fake"
    llm_model: str | None = None
    ollama_host: str = "http://localhost:11434"
    ollama_timeout_s: float = Field(default=120.0, gt=0)
    anthropic_api_key: SecretStr | None = None

    redact_pii: bool = True
    allow_remote_llm: bool = False

    mcp_allow_ingest: bool = False
    ingest_dir: Path = Path("data")
    mcp_max_rows: int = Field(default=500, ge=1)
    mcp_redact_output: bool = True

    api_key: SecretStr | None = None
    api_host: str = "127.0.0.1"
    # Host-header allow-list for the HTTP servers (DNS-rebinding guard). Add the LAN name or IP
    # when binding beyond loopback or serving behind a reverse proxy.
    allowed_hosts: list[str] = ["127.0.0.1", "localhost"]

    cache_path: Path = Path(".cache/predictions.json")
    classify_on_ingest: bool = True
    dashboard_config: Path = Path("dashboard.toml")
    golden_path: Path = Path("data/sample/golden_labels.csv")
