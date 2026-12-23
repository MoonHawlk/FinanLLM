"""Port for LLM-backed classification."""

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, Field

from finanllm.domain import Category


class Prediction(BaseModel):
    category: Category
    confidence: float = Field(ge=0, le=1)
    rationale: str = ""


class LLMClient(Protocol):
    name: str

    def classify(
        self, descriptions: Sequence[str], categories: Sequence[Category]
    ) -> list[Prediction]: ...
