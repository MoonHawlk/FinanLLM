import datetime
import io
import sys
from decimal import Decimal

import pytest
from pypdf import PdfReader

from finanllm.domain import Category, Transaction, TransactionFilter
from finanllm.errors import MissingExtraError
from finanllm.presentation import presenters
from finanllm.presentation.copy import REPORT_EMPTY
from finanllm.presentation.policies import MISSING
from finanllm.presentation.tokens import load_theme
from finanllm.presentation.viewmodels import ReportModel
from finanllm.reports import render_pdf
from finanllm.reports.pdf import sanitize
from finanllm.services import InsightsService

THEME = load_theme("print")


def _tx(month: int, day: int, amount: str, desc: str, cat: Category) -> Transaction:
    d = datetime.date(2024, month, day)
    return Transaction(
        id=f"{d}-{desc}",
        date=d,
        amount=Decimal(amount),
        description=desc,
        category=cat,
        source="csv",
    )


class _Repo:
    def __init__(self, txs: list[Transaction]) -> None:
        self._txs = txs

    def all(self) -> list[Transaction]:
        return list(self._txs)

    def query(self, f: TransactionFilter) -> list[Transaction]:
        return [t for t in self._txs if f.matches(t)]


TXS = [
    _tx(2, 1, "3500.00", "Salário", Category.RECEITAS),
    _tx(2, 2, "-1234.56", "Aluguel", Category.MORADIA),
    _tx(3, 1, "4000.00", "Salário", Category.RECEITAS),
    _tx(3, 5, "-200.00", "Supermercado " + "muito longo " * 12, Category.MERCADO),
    _tx(3, 9, "-80.00", "Cinema ★", Category.EDUCACAO),
]


def _model(txs: list[Transaction] = TXS, f: TransactionFilter | None = None) -> ReportModel:
    flt = f or TransactionFilter()
    return presenters.report_model(InsightsService(_Repo(txs)).view(flt), flt)


def _text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def test_output_is_a_pdf_within_two_pages() -> None:
    pdf = render_pdf(_model(), THEME)
    assert pdf.startswith(b"%PDF-")
    assert 1 <= len(PdfReader(io.BytesIO(pdf)).pages) <= 2


def test_text_carries_period_labels_values_and_top_category() -> None:
    model = _model()
    text = _text(render_pdf(model, THEME))
    assert model.period in text
    assert "Receitas" in text
    assert "Despesas" in text
    income = next(k.display for k in model.kpis if k.id == "income")
    assert income in text
    assert model.top_categories.bars[0].label in text
    assert model.top_categories.bars[0].display in text
    assert "Relatório executivo" in text


def test_text_has_month_labels_and_page_numbers() -> None:
    text = _text(render_pdf(_model(), THEME))
    assert "fev" in text.lower() or "02" in text
    assert "1/" in text


def test_top_expense_rows_are_listed_and_long_descriptions_truncated() -> None:
    text = _text(render_pdf(_model(), THEME))
    assert "Aluguel" in text
    assert "muito longo " * 12 not in text


def test_active_filters_are_printed() -> None:
    text = _text(render_pdf(_model(f=TransactionFilter(text="Aluguel")), THEME))
    assert "Aluguel" in text
    assert "Busca" in text


def test_empty_view_is_one_valid_page_with_empty_copy() -> None:
    model = _model([])
    pdf = render_pdf(model, THEME)
    reader = PdfReader(io.BytesIO(pdf))
    assert pdf.startswith(b"%PDF-")
    assert len(reader.pages) == 1
    assert REPORT_EMPTY in _text(pdf)


def test_non_latin1_text_never_breaks_rendering() -> None:
    assert sanitize("a—b") == "a-b"
    assert sanitize(f"x{MISSING}") == "x-"
    assert sanitize("Cinema ★ 日本") == "Cinema ? ??"
    assert sanitize("Salário ção") == "Salário ção"
    render_pdf(_model(), THEME)  # includes "Cinema ★"


def test_missing_savings_rate_renders() -> None:
    text = _text(render_pdf(_model([_tx(3, 9, "-80.00", "Cinema", Category.EDUCACAO)]), THEME))
    assert "Taxa de poupança" in text


def test_missing_extra_raises_with_install_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "fpdf", None)
    with pytest.raises(MissingExtraError) as info:
        render_pdf(_model(), THEME)
    assert info.value.extra == "pdf"
    assert 'pip install "finanllm[pdf]"' in str(info.value)


def test_rgb_theme_colors_are_accepted() -> None:
    theme = THEME.model_copy(update={"surface": "rgb(250, 250, 250)", "good": "rgba(0,108,16,1)"})
    assert render_pdf(_model(), theme).startswith(b"%PDF-")
