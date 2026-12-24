from pathlib import Path

import pytest
from pydantic import SecretStr

from finanllm.bootstrap import build_llm, build_source
from finanllm.config import Settings
from finanllm.errors import ConfigError, SourceError


def test_defaults() -> None:
    s = Settings()
    assert s.source == "csv"
    assert s.llm_provider == "fake"
    assert s.llm_model is None
    assert s.classify_on_ingest is True
    assert s.mcp_args == []


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_SOURCE", "simulated")
    monkeypatch.setenv("FINANLLM_STREAM_INTERVAL_S", "0.25")
    monkeypatch.setenv("FINANLLM_ANTHROPIC_API_KEY", "sk-secret")
    s = Settings()
    assert s.source == "simulated"
    assert s.stream_interval_s == 0.25
    assert s.anthropic_api_key == SecretStr("sk-secret")
    assert "sk-secret" not in repr(s)


def test_mcp_args_accepts_json_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_MCP_ARGS", '["server.py", "--flag"]')
    assert Settings().mcp_args == ["server.py", "--flag"]


def test_invalid_provider_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_LLM_PROVIDER", "gpt")
    with pytest.raises(ValueError):
        Settings()


def test_databricks_without_query_names_the_variable() -> None:
    with pytest.raises(SourceError, match="FINANLLM_DATABRICKS_QUERY"):
        build_source(Settings(source="databricks"))


def test_llm_model_none_uses_adapter_default_and_override_is_forwarded() -> None:
    default = build_llm(Settings(llm_provider="ollama"))
    custom = build_llm(Settings(llm_provider="ollama", llm_model="qwen3"))
    assert default._model == "llama3.1"  # type: ignore[attr-defined]
    assert custom._model == "qwen3"  # type: ignore[attr-defined]


def test_empty_env_values_are_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_LLM_MODEL", "")
    monkeypatch.setenv("FINANLLM_DATABRICKS_HOST", "")
    settings = Settings(llm_provider="ollama")
    assert settings.llm_model is None
    assert settings.databricks_host is None
    assert build_llm(settings)._model == "llama3.1"  # type: ignore[attr-defined]


def test_security_defaults_are_restrictive() -> None:
    s = Settings()
    assert s.redact_pii is True
    assert s.allow_remote_llm is False
    assert s.mcp_allow_ingest is False
    assert s.ingest_dir == Path("data")
    assert s.api_key is None
    assert s.api_host == "127.0.0.1"
    assert s.mcp_max_rows == 500


def test_api_key_is_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINANLLM_API_KEY", "topsecret")
    s = Settings()
    assert s.api_key is not None and s.api_key.get_secret_value() == "topsecret"
    assert "topsecret" not in repr(s)


def test_anthropic_requires_remote_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ConfigError, match="FINANLLM_ALLOW_REMOTE_LLM"):
        build_llm(Settings(llm_provider="anthropic"))


def test_allowed_hosts_default_is_loopback_only(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().allowed_hosts == ["127.0.0.1", "localhost"]
    monkeypatch.setenv("FINANLLM_ALLOWED_HOSTS", '["finanllm.lan"]')
    assert Settings().allowed_hosts == ["finanllm.lan"]


def test_csv_encoding_and_ollama_timeout_are_configurable(tmp_path: Path) -> None:
    assert Settings().csv_encoding == "utf-8-sig"
    assert Settings().ollama_timeout_s == 120.0
    source = build_source(Settings(csv_path=tmp_path / "x.csv", csv_encoding="cp1252"))
    assert source.encoding == "cp1252"  # type: ignore[union-attr]
    with pytest.raises(ValueError):
        Settings(ollama_timeout_s=0)


@pytest.mark.parametrize(
    "host",
    [
        "http://localhost:11434",
        "http://LOCALHOST:11434",
        "http://127.0.0.1:11434",
        "http://127.8.9.10:11434",
        "http://[::1]:11434",
        "http://ollama:11434",
    ],
)
def test_ollama_on_a_local_host_needs_no_opt_in(host: str) -> None:
    assert build_llm(Settings(llm_provider="ollama", ollama_host=host)).name == "ollama"


@pytest.mark.parametrize(
    "host",
    ["https://remote.example.com", "http://192.168.1.20:11434", "http://localhost.evil.com", "x"],
)
def test_ollama_on_a_remote_host_requires_opt_in(host: str) -> None:
    with pytest.raises(ConfigError, match="FINANLLM_ALLOW_REMOTE_LLM"):
        build_llm(Settings(llm_provider="ollama", ollama_host=host))


def test_ollama_remote_host_with_opt_in_is_allowed() -> None:
    settings = Settings(
        llm_provider="ollama", ollama_host="https://remote.example.com", allow_remote_llm=True
    )
    assert build_llm(settings).name == "ollama"


def test_malformed_ollama_host_is_a_config_error() -> None:
    with pytest.raises(ConfigError, match="FINANLLM_OLLAMA_HOST"):
        build_llm(Settings(llm_provider="ollama", ollama_host="http://[::1:11434"))


def test_ollama_timeout_is_forwarded() -> None:
    llm = build_llm(Settings(llm_provider="ollama", ollama_timeout_s=7.5))
    assert llm._client.timeout.read == 7.5  # type: ignore[attr-defined]


def test_remote_llm_without_redaction_logs_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    settings = Settings(
        llm_provider="ollama",
        ollama_host="https://remote.example.com",
        allow_remote_llm=True,
        redact_pii=False,
    )
    with caplog.at_level("WARNING", logger="finanllm.bootstrap"):
        build_llm(settings)
    assert "FINANLLM_REDACT_PII" in caplog.text


@pytest.mark.parametrize(
    "overrides",
    [
        {"llm_provider": "ollama", "redact_pii": False},
        {
            "llm_provider": "ollama",
            "ollama_host": "https://remote.example.com",
            "allow_remote_llm": True,
        },
    ],
)
def test_no_redaction_warning_for_local_or_redacted(
    overrides: dict[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level("WARNING", logger="finanllm.bootstrap"):
        build_llm(Settings(**overrides))  # type: ignore[arg-type]
    assert caplog.text == ""
