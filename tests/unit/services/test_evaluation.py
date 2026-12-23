from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace

import pytest

from finanllm.domain import Category, classifiable_categories
from finanllm.ports.llm import Prediction
from finanllm.services.classification import ClassificationService
from finanllm.services.evaluation import EvalResult, evaluate, load_golden, render_report

GOLDEN_PATH = Path(__file__).parents[3] / "data" / "sample" / "golden_labels.csv"


class MapLLM:
    """Stub: answers from a description -> category map (default MERCADO)."""

    name = "map"

    def __init__(
        self, answers: dict[str, Category] | None = None, default: Category = Category.MERCADO
    ):
        self._answers = answers or {}
        self._default = default
        self.total_usage = {"input_tokens": 0, "output_tokens": 0}

    def classify(
        self, descriptions: Sequence[str], categories: Sequence[Category]
    ) -> list[Prediction]:
        self.total_usage["input_tokens"] += 10
        self.total_usage["output_tokens"] += 3
        return [
            Prediction(category=self._answers.get(d, self._default), confidence=0.9)
            for d in descriptions
        ]


GOLD = [("loja a", Category.MERCADO), ("posto b", Category.COMBUSTIVEL)]


def test_perfect_predictions_score_one() -> None:
    llm = MapLLM({"loja a": Category.MERCADO, "posto b": Category.COMBUSTIVEL})
    result = evaluate(ClassificationService(llm), GOLD, provider="map", model="m1")
    assert result.accuracy == 1.0
    assert result.macro_f1 == 1.0
    assert result.n == 2
    assert result.model == "m1"
    assert result.confusion["Mercado"] == {"Mercado": 1}
    assert result.latency_s >= 0


def test_constant_prediction_gives_half_accuracy() -> None:
    result = evaluate(ClassificationService(MapLLM()), GOLD, provider="map")
    assert result.accuracy == 0.5
    # MERCADO: p=0.5 r=1 f1=2/3; COMBUSTIVEL: f1=0 -> macro = 1/3
    assert result.macro_f1 == pytest.approx(1 / 3)
    assert result.confusion["Combustível"] == {"Mercado": 1}


def test_uncategorized_prediction_counts_as_a_class() -> None:
    llm = MapLLM(default=Category.UNCATEGORIZED)
    result = evaluate(ClassificationService(llm), GOLD, provider="map")
    assert result.accuracy == 0.0
    assert result.macro_f1 == 0.0
    assert result.confusion["Mercado"] == {"Não categorizado": 1}


def test_token_delta_is_recorded_only_when_provider_reports_usage() -> None:
    llm = MapLLM()
    llm.total_usage = {"input_tokens": 100, "output_tokens": 50}
    result = evaluate(ClassificationService(llm), GOLD, provider="map")
    assert (result.input_tokens, result.output_tokens) == (10, 3)
    bare = SimpleNamespace(
        name="bare",
        classify=lambda d, c: [Prediction(category=Category.MERCADO, confidence=1)] * len(d),
    )
    result = evaluate(ClassificationService(bare), GOLD, provider="bare")  # type: ignore[arg-type]
    assert result.input_tokens is None and result.output_tokens is None


def test_empty_golden_does_not_divide_by_zero() -> None:
    result = evaluate(ClassificationService(MapLLM()), [], provider="map")
    assert (result.n, result.accuracy, result.macro_f1) == (0, 0.0, 0.0)


def test_render_report_has_table_and_sections() -> None:
    a = evaluate(ClassificationService(MapLLM()), GOLD, provider="alpha", model="m1")
    b = EvalResult("beta", None, 2, 1.0, 1.0, {"Mercado": {"Mercado": 2}}, 1.5, None, None)
    report = render_report([a, b])
    assert "| provider | model | n | accuracy | macro-F1 | latency (s) |" in report
    assert "alpha" in report and "beta" in report
    assert "| beta | — | 2 | 1.000 | 1.000 | 1.50 | — | — |" in report
    assert "Confusion matrix" in report
    assert "| precision | recall | F1 |" in report.replace("category | ", "")


def test_golden_file_is_complete() -> None:
    golden = load_golden(GOLDEN_PATH)
    assert len(golden) >= 80
    counts = {c: 0 for c in classifiable_categories()}
    for _, category in golden:
        counts[category] += 1
    assert all(n >= 4 for n in counts.values()), counts
    assert Category.UNCATEGORIZED not in {c for _, c in golden}
