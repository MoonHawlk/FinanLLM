"""Evaluation harness: accuracy, macro-F1, latency and token usage against a golden set."""

import csv
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from finanllm.domain import Category, parse_category
from finanllm.services.classification import ClassificationService

Confusion = dict[str, dict[str, int]]


@dataclass(frozen=True)
class EvalResult:
    provider: str
    model: str | None
    n: int
    accuracy: float
    macro_f1: float
    confusion: Confusion  # confusion[gold][pred] = count (category string values)
    latency_s: float
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class ClassScore:
    precision: float
    recall: float
    f1: float
    support: int


def load_golden(path: Path) -> list[tuple[str, Category]]:
    """Read ``description,category`` rows; unknown labels are rejected, not guessed."""
    rows: list[tuple[str, Category]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for line, row in enumerate(csv.DictReader(handle), start=2):
            category = parse_category(row["category"])
            if category is None or category is Category.UNCATEGORIZED:
                raise ValueError(f"{path}:{line}: invalid golden category {row['category']!r}")
            rows.append((row["description"], category))
    return rows


def build_confusion(gold: Sequence[Category], predicted: Sequence[Category]) -> Confusion:
    confusion: Confusion = {}
    for g, p in zip(gold, predicted, strict=True):
        row = confusion.setdefault(g.value, {})
        row[p.value] = row.get(p.value, 0) + 1
    return confusion


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def class_scores(confusion: Confusion) -> dict[str, ClassScore]:
    """Per-class scores over classes present in gold or predictions."""
    classes = set(confusion) | {p for row in confusion.values() for p in row}
    scores: dict[str, ClassScore] = {}
    for cls in sorted(classes):
        true_pos = confusion.get(cls, {}).get(cls, 0)
        support = sum(confusion.get(cls, {}).values())
        predicted = sum(row.get(cls, 0) for row in confusion.values())
        precision = _ratio(true_pos, predicted)
        recall = _ratio(true_pos, support)
        f1 = _ratio(2 * true_pos, predicted + support)
        scores[cls] = ClassScore(precision, recall, f1, support)
    return scores


def macro_f1(confusion: Confusion) -> float:
    scores = class_scores(confusion)
    return sum(s.f1 for s in scores.values()) / len(scores) if scores else 0.0


def accuracy(confusion: Confusion) -> float:
    total = sum(sum(row.values()) for row in confusion.values())
    correct = sum(row.get(cls, 0) for cls, row in confusion.items())
    return _ratio(correct, total)


def _usage_snapshot(service: ClassificationService) -> dict[str, int] | None:
    usage = getattr(service.llm, "total_usage", None)
    return dict(usage) if usage is not None else None


def evaluate(
    service: ClassificationService,
    golden: Sequence[tuple[str, Category]],
    provider: str,
    model: str | None = None,
) -> EvalResult:
    """Classify the golden descriptions and score them.

    Latency is the wall-clock time of the whole ``classify_descriptions`` run. Build the
    service with a memory-only cache (``PredictionCache(None)``), otherwise cache hits
    would distort latency and token counts. Token usage is the delta of the provider's
    cumulative ``total_usage`` (``None`` for providers that do not report it).
    """
    before = _usage_snapshot(service)
    start = time.perf_counter()
    predictions = service.classify_descriptions([text for text, _ in golden])
    latency = time.perf_counter() - start
    after = _usage_snapshot(service)

    confusion = build_confusion([c for _, c in golden], [p.category for p in predictions])
    tokens = (
        (
            after["input_tokens"] - before["input_tokens"],
            after["output_tokens"] - before["output_tokens"],
        )
        if before is not None and after is not None
        else (None, None)
    )
    return EvalResult(
        provider=provider,
        model=model,
        n=len(golden),
        accuracy=accuracy(confusion),
        macro_f1=macro_f1(confusion),
        confusion=confusion,
        latency_s=latency,
        input_tokens=tokens[0],
        output_tokens=tokens[1],
    )


def _cell(value: object) -> str:
    return "—" if value is None else str(value)


def _comparison_table(results: Sequence[EvalResult]) -> list[str]:
    lines = [
        "| provider | model | n | accuracy | macro-F1 | latency (s) "
        "| input tokens | output tokens |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        lines.append(
            f"| {r.provider} | {_cell(r.model)} | {r.n} | {r.accuracy:.3f} | {r.macro_f1:.3f} "
            f"| {r.latency_s:.2f} | {_cell(r.input_tokens)} | {_cell(r.output_tokens)} |"
        )
    return lines


def _score_table(confusion: Confusion) -> list[str]:
    lines = ["| category | precision | recall | F1 | support |", "|---|---:|---:|---:|---:|"]
    for cls, s in class_scores(confusion).items():
        lines.append(f"| {cls} | {s.precision:.3f} | {s.recall:.3f} | {s.f1:.3f} | {s.support} |")
    return lines


def _confusion_table(confusion: Confusion) -> list[str]:
    classes = sorted(set(confusion) | {p for row in confusion.values() for p in row})
    lines = [
        "| gold \\ predicted | " + " | ".join(classes) + " |",
        "|---|" + "---:|" * len(classes),
    ]
    for gold in classes:
        counts = [str(confusion.get(gold, {}).get(pred, 0)) for pred in classes]
        lines.append(f"| {gold} | " + " | ".join(counts) + " |")
    return lines


def render_report(results: Sequence[EvalResult]) -> str:
    lines = [
        "# FinanLLM classifier evaluation",
        "",
        f"Generated: {date.today().isoformat()}",
        "",
        *_comparison_table(results),
    ]
    for r in results:
        title = f"{r.provider} ({r.model})" if r.model else r.provider
        lines += ["", f"## {title}", "", "### Per-category scores", ""]
        lines += _score_table(r.confusion)
        lines += ["", "### Confusion matrix", ""]
        lines += _confusion_table(r.confusion)
    return "\n".join(lines) + "\n"
