"""Ollama provider: local models via the /api/chat endpoint with structured output."""

import json
from collections.abc import Sequence

import httpx

from finanllm.adapters.llm._prompt import (
    SYSTEM_PROMPT,
    build_response_schema,
    build_user_prompt,
    parse_items,
)
from finanllm.domain import Category
from finanllm.errors import LLMError
from finanllm.ports.llm import Prediction

_MAX_OUTPUT_TOKENS = 4096  # bounds model output; a 20-item batch needs about 1.5k tokens


class OllamaLLM:
    name = "ollama"

    def __init__(
        self,
        model: str = "llama3.1",
        host: str = "http://localhost:11434",
        timeout_s: float = 120.0,  # a 20-item batch on a CPU-only machine can exceed 60 s
        client: httpx.Client | None = None,
    ) -> None:
        self._model = model
        self._url = f"{host.rstrip('/')}/api/chat"
        self._client = client or httpx.Client(timeout=timeout_s)

    def classify(
        self, descriptions: Sequence[str], categories: Sequence[Category]
    ) -> list[Prediction]:
        body = {
            "model": self._model,
            "stream": False,
            "format": build_response_schema(categories),
            "options": {"temperature": 0, "num_predict": _MAX_OUTPUT_TOKENS},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(descriptions, categories)},
            ],
        }
        try:
            response = self._client.post(self._url, json=body)
            response.raise_for_status()
            content = response.json()["message"]["content"]
            payload = json.loads(content)
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError(f"Ollama returned an unusable response: {exc}") from exc
        if not isinstance(payload, dict):
            raise LLMError("Ollama response is not a JSON object")
        return parse_items(payload, len(descriptions), categories)
