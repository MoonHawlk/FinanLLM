import pytest

from finanllm.adapters.llm._prompt import build_response_schema, build_user_prompt, parse_items
from finanllm.domain import Category, classifiable_categories
from finanllm.errors import LLMError

CATS = classifiable_categories()


def _item(index: int, category: str = "Mercado", confidence: float = 0.5) -> dict[str, object]:
    return {"index": index, "category": category, "confidence": confidence, "rationale": "r"}


def test_schema_is_strict_without_numeric_bounds() -> None:
    schema = build_response_schema(CATS)
    item = schema["properties"]["items"]["items"]
    assert schema["additionalProperties"] is False
    assert item["additionalProperties"] is False
    assert set(item["required"]) == {"index", "category", "confidence", "rationale"}
    assert "Não categorizado" in item["properties"]["category"]["enum"]
    text = str(schema)
    assert "minimum" not in text and "maximum" not in text


def test_user_prompt_numbers_items() -> None:
    prompt = build_user_prompt(["A", "B"], CATS)
    assert "0: A" in prompt and "1: B" in prompt and "Mercado" in prompt


def test_parse_sorts_by_index() -> None:
    result = parse_items({"items": [_item(1, "Telefone"), _item(0)]}, 2, CATS)
    assert [p.category for p in result] == [Category.MERCADO, Category.TELEFONE]


def test_uncategorized_is_accepted() -> None:
    result = parse_items({"items": [_item(0, "Não categorizado")]}, 1, CATS)
    assert result[0].category is Category.UNCATEGORIZED


@pytest.mark.parametrize(
    "payload",
    [
        {"items": [_item(0)]},  # wrong count
        {"items": [_item(0), _item(0)]},  # duplicate index
        {"items": [_item(0), _item(5)]},  # index out of range
        {"items": [_item(0), _item(1, "Viagens")]},  # unknown category
        {"items": [_item(0), _item(1, confidence=1.5)]},  # out-of-range confidence
        {"items": [_item(0), _item(1, confidence=-0.1)]},
        {"items": [_item(0), {"index": 1}]},  # missing keys
        {"items": "nope"},
        {},
    ],
)
def test_parse_rejects_bad_payloads(payload: dict[str, object]) -> None:
    with pytest.raises(LLMError):
        parse_items(payload, 2, CATS)


def test_category_must_be_in_allowed_set() -> None:
    with pytest.raises(LLMError):
        parse_items({"items": [_item(0, "Mercado")]}, 1, [Category.TELEFONE])
