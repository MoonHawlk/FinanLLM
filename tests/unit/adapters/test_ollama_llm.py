import json

import httpx
import pytest

from finanllm.adapters.llm.ollama import OllamaLLM
from finanllm.domain import Category, classifiable_categories
from finanllm.errors import LLMError


def _payload(items: object) -> dict[str, object]:
    return {"message": {"role": "assistant", "content": json.dumps({"items": items})}}


def _client(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


def test_returns_predictions_in_index_order() -> None:
    items = [
        {"index": 1, "category": "Mercado", "confidence": 0.8, "rationale": "grocery"},
        {"index": 0, "category": "Telefone", "confidence": 0.9, "rationale": "carrier"},
    ]
    llm = OllamaLLM(
        client=_client(httpx.MockTransport(lambda r: httpx.Response(200, json=_payload(items))))
    )
    result = llm.classify(["VIVO", "SUPERMERCADO"], classifiable_categories())
    assert [p.category for p in result] == [Category.TELEFONE, Category.MERCADO]
    assert llm.name == "ollama"


def test_request_body_has_schema_and_zero_temperature() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json=_payload([{"index": 0, "category": "Mercado", "confidence": 1, "rationale": ""}]),
        )

    OllamaLLM(host="http://h:1", client=_client(httpx.MockTransport(handler))).classify(
        ["x"], classifiable_categories()
    )
    body = seen["body"]
    assert isinstance(body, dict)
    assert seen["url"] == "http://h:1/api/chat"
    assert body["stream"] is False
    assert body["options"]["temperature"] == 0
    assert body["format"]["type"] == "object"
    assert (
        "Mercado"
        in body["format"]["properties"]["items"]["items"]["properties"]["category"]["enum"]
    )


def test_http_500_raises_llm_error() -> None:
    llm = OllamaLLM(client=_client(httpx.MockTransport(lambda r: httpx.Response(500, text="boom"))))
    with pytest.raises(LLMError):
        llm.classify(["x"], classifiable_categories())


def test_transport_error_raises_llm_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    llm = OllamaLLM(client=_client(httpx.MockTransport(handler)))
    with pytest.raises(LLMError):
        llm.classify(["x"], classifiable_categories())


def test_invalid_json_content_raises_llm_error() -> None:
    body = {"message": {"content": "not json"}}
    llm = OllamaLLM(client=_client(httpx.MockTransport(lambda r: httpx.Response(200, json=body))))
    with pytest.raises(LLMError):
        llm.classify(["x"], classifiable_categories())


def test_non_json_response_body_raises_llm_error() -> None:
    llm = OllamaLLM(
        client=_client(httpx.MockTransport(lambda r: httpx.Response(200, text="<html>")))
    )
    with pytest.raises(LLMError):
        llm.classify(["x"], classifiable_categories())


def test_output_length_is_capped_and_default_timeout_suits_cpu_machines() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json=_payload([{"index": 0, "category": "Mercado", "confidence": 1, "rationale": ""}]),
        )

    OllamaLLM(client=_client(httpx.MockTransport(handler))).classify(
        ["x"], classifiable_categories()
    )
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["options"]["num_predict"] == 4096
    assert OllamaLLM()._client.timeout.read == 120.0
