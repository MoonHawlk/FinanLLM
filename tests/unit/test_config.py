import pytest
from pydantic import SecretStr

from finanllm.bootstrap import build_llm, build_source
from finanllm.config import Settings
from finanllm.errors import SourceError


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
