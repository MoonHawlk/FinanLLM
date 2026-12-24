import json
from types import SimpleNamespace
from typing import Any

import pytest

from finanllm.adapters.llm.anthropic import AnthropicLLM
from finanllm.domain import Category, classifiable_categories
from finanllm.errors import LLMError

ITEMS = [
    {"index": 1, "category": "Mercado", "confidence": 0.8, "rationale": "grocery"},
    {"index": 0, "category": "Telefone", "confidence": 0.9, "rationale": "carrier"},
]


def _response(
    text: str | None = None, stop_reason: str = "end_turn", stop_details: Any = None
) -> SimpleNamespace:
    body = json.dumps({"items": ITEMS}) if text is None else text
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=body)],
        stop_reason=stop_reason,
        stop_details=stop_details,
        usage=SimpleNamespace(input_tokens=11, output_tokens=7),
    )


class FakeClient:
    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._response = response if response is not None else _response()
        self._error = error
        self.messages = SimpleNamespace(create=lambda **kw: self._create("plain", kw))
        self.beta = SimpleNamespace(
            messages=SimpleNamespace(create=lambda **kw: self._create("beta", kw))
        )

    def _create(self, kind: str, kwargs: dict[str, Any]) -> Any:
        self.calls.append((kind, kwargs))
        if self._error:
            raise self._error
        return self._response


def test_classifies_and_records_usage() -> None:
    client = FakeClient()
    llm = AnthropicLLM(client=client)
    result = llm.classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    assert [p.category for p in result] == [Category.TELEFONE, Category.MERCADO]
    assert llm.last_usage == {"input_tokens": 11, "output_tokens": 7}
    assert llm.name == "anthropic"


def test_fallbacks_use_beta_endpoint() -> None:
    client = FakeClient()
    AnthropicLLM(client=client).classify(["a", "b"], classifiable_categories())
    kind, kwargs = client.calls[0]
    assert kind == "beta"
    assert kwargs["betas"] == ["server-side-fallback-2026-07-01"]
    assert kwargs["fallbacks"] == "default"
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["output_config"]["format"]["type"] == "json_schema"
    assert kwargs["output_config"]["effort"] == "low"
    for forbidden in ("temperature", "top_p", "top_k", "thinking", "tool_choice", "tools"):
        assert forbidden not in kwargs


def test_fallbacks_disabled_uses_plain_endpoint() -> None:
    client = FakeClient()
    AnthropicLLM(client=client, fallbacks=False, effort="medium", max_tokens=100).classify(
        ["a", "b"], classifiable_categories()
    )
    kind, kwargs = client.calls[0]
    assert kind == "plain"
    assert "betas" not in kwargs and "fallbacks" not in kwargs
    assert kwargs["max_tokens"] == 100
    assert kwargs["output_config"]["effort"] == "medium"


def test_client_exception_becomes_llm_error() -> None:
    llm = AnthropicLLM(client=FakeClient(error=RuntimeError("boom")))
    with pytest.raises(LLMError):
        llm.classify(["a", "b"], classifiable_categories())


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_bad_stop_reason_raises(stop_reason: str) -> None:
    details = SimpleNamespace(category="cyber")
    llm = AnthropicLLM(client=FakeClient(_response(stop_reason=stop_reason, stop_details=details)))
    with pytest.raises(LLMError):
        llm.classify(["a", "b"], classifiable_categories())


def test_invalid_json_raises() -> None:
    llm = AnthropicLLM(client=FakeClient(_response(text="nope")))
    with pytest.raises(LLMError):
        llm.classify(["a", "b"], classifiable_categories())


def test_missing_text_block_raises() -> None:
    resp = _response()
    resp.content = [SimpleNamespace(type="thinking")]
    with pytest.raises(LLMError):
        AnthropicLLM(client=FakeClient(resp)).classify(["a", "b"], classifiable_categories())


def test_wrong_item_count_raises() -> None:
    with pytest.raises(LLMError):
        AnthropicLLM(client=FakeClient()).classify(["only one"], classifiable_categories())


def test_missing_sdk_raises_missing_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    from finanllm.errors import MissingExtraError

    monkeypatch.setitem(sys.modules, "anthropic", None)
    with pytest.raises(MissingExtraError, match=r"finanllm\[anthropic\]"):
        AnthropicLLM()


def test_total_usage_accumulates_and_last_usage_resets() -> None:
    client = FakeClient()
    llm = AnthropicLLM(client=client)
    assert llm.total_usage == {"input_tokens": 0, "output_tokens": 0}
    llm.classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    llm.classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    assert llm.total_usage == {"input_tokens": 22, "output_tokens": 14}
    assert llm.last_usage == {"input_tokens": 11, "output_tokens": 7}


def test_failed_call_resets_last_usage_and_keeps_total() -> None:
    llm = AnthropicLLM(client=FakeClient())
    llm.classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    llm._client = FakeClient(error=RuntimeError("boom"))
    with pytest.raises(LLMError):
        llm.classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    assert llm.last_usage is None
    assert llm.total_usage == {"input_tokens": 11, "output_tokens": 7}


@pytest.mark.parametrize(
    "response",
    [
        _response(stop_reason="refusal"),
        _response(stop_reason="max_tokens"),
        _response(text="not json"),
    ],
)
def test_usage_is_counted_for_billed_calls_that_fail_to_parse(response: Any) -> None:
    llm = AnthropicLLM(client=FakeClient(response))
    with pytest.raises(LLMError):
        llm.classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    assert llm.total_usage == {"input_tokens": 11, "output_tokens": 7}


def test_default_max_tokens_leaves_room_for_adaptive_thinking() -> None:
    client = FakeClient()
    AnthropicLLM(client=client).classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    assert client.calls[0][1]["max_tokens"] == 16000
