"""Claude provider: structured output via ``output_config.format`` (JSON schema)."""

import json
from collections.abc import Sequence
from typing import Any

from finanllm.adapters.llm._prompt import (
    SYSTEM_PROMPT,
    build_response_schema,
    build_user_prompt,
    parse_items,
)
from finanllm.domain import Category
from finanllm.errors import LLMError, MissingExtraError
from finanllm.ports.llm import Prediction

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLLM:
    name = "anthropic"

    def __init__(
        self,
        model: str = "claude-opus-5-5",
        api_key: str | None = None,
        client: Any | None = None,
        max_tokens: int = 16000,  # covers adaptive thinking plus text; < SDK non-stream cap
        effort: str = "low",
        fallbacks: bool = True,
    ) -> None:
        self._model = model
        self._max_tokens = max_tokens
        self._effort = effort
        self._fallbacks = fallbacks
        self.last_usage: dict[str, int] | None = None
        self.total_usage: dict[str, int] = {"input_tokens": 0, "output_tokens": 0}
        if client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise MissingExtraError("anthropic", "Claude provider") from exc
            # The SDK resolves credentials from the environment when api_key is None.
            client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self._client = client

    def classify(
        self, descriptions: Sequence[str], categories: Sequence[Category]
    ) -> list[Prediction]:
        self.last_usage = None
        kwargs: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "system": SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": build_user_prompt(descriptions, categories)}],
            "output_config": {
                "format": {"type": "json_schema", "schema": build_response_schema(categories)},
                "effort": self._effort,
            },
        }
        try:
            if self._fallbacks:
                response = self._client.beta.messages.create(
                    **kwargs, betas=[FALLBACK_BETA], fallbacks="default"
                )
            else:
                response = self._client.messages.create(**kwargs)
        except Exception as exc:  # SDK APIError, or anything a client raises
            raise LLMError(f"Claude request failed: {exc}") from exc
        return parse_items(self._extract(response), len(descriptions), categories)

    def _extract(self, response: Any) -> dict[str, Any]:
        usage = getattr(response, "usage", None)
        if usage is not None:
            self.last_usage = {
                "input_tokens": int(usage.input_tokens),
                "output_tokens": int(usage.output_tokens),
            }
            # Count before any check below: refused or unparseable responses are billed too.
            for key, value in self.last_usage.items():
                self.total_usage[key] += value
        stop_reason = getattr(response, "stop_reason", None)
        if stop_reason in ("refusal", "max_tokens"):
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None)
            suffix = f" ({category})" if category else ""
            raise LLMError(f"Claude stopped with {stop_reason}{suffix}")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise LLMError("Claude response has no text block")
        try:
            payload = json.loads(text)
        except ValueError as exc:
            raise LLMError(f"Claude returned invalid JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise LLMError("Claude response is not a JSON object")
        return payload
