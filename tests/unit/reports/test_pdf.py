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
from finanllm.reports import build_report_pdf, pdf_available, render_pdf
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
    assert "02/24" in text  # chart-only token: table dates are dd/mm/yyyy
    assert "03/24" in text
    assert "Página 1/1" in text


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


def test_income_only_data_renders_with_zero_expense_bars() -> None:
    text = _text(render_pdf(_model([_tx(3, 1, "100.00", "Salário", Category.RECEITAS)]), THEME))
    assert "R$ 100,00" in text
    assert "R$ 0,00" in text  # axis baseline label
    assert "R$ 50,00" in text  # mid gridline label


def test_long_text_is_ellipsized_but_numbers_never_are() -> None:
    text = _text(render_pdf(_model(), THEME))
    assert "..." in text  # the 12x "muito longo" description
    for amount in ("R$ 4.000,00", "R$ 7.500,00", "-R$ 1.234,56"):
        assert amount in text


def test_all_twelve_month_labels_fit() -> None:
    txs = [_tx(m, 1, "100.00", "Salário", Category.RECEITAS) for m in range(1, 13)]
    text = _text(render_pdf(_model(txs), THEME))
    for m in range(1, 13):
        assert f"{m:02d}/24" in text


def test_long_filter_line_wraps_instead_of_truncating() -> None:
    needle = "zzqx" * 3
    flt = TransactionFilter(text=" ".join(f"{needle}{i}" for i in range(6)))
    text = _text(render_pdf(_model(f=flt), THEME))
    assert f"{needle}0" in text
    assert f"{needle}5" in text


def test_filter_token_absent_from_data_is_printed() -> None:
    text = _text(render_pdf(_model(f=TransactionFilter(text="qwxz")), THEME))
    assert "qwxz" in text


def test_no_filters_copy_and_table_rows_capped_at_five() -> None:
    txs = [_tx(3, d, f"-{d}0.00", f"Gasto{d}", Category.MERCADO) for d in range(1, 9)]
    model = _model(txs)
    text = _text(render_pdf(model, THEME))
    assert "sem filtros" in text
    assert sum(f"Gasto{d}" in text for d in range(1, 9)) == 5


def test_legend_lists_every_series() -> None:
    text = _text(render_pdf(_model(), THEME))
    assert text.count("Receitas") >= 2 and "Despesas" in text


def test_build_report_pdf_matches_render_pdf() -> None:
    flt = TransactionFilter()
    view = InsightsService(_Repo(TXS)).view(flt)
    pdf = build_report_pdf(view, flt)
    assert pdf.startswith(b"%PDF-")
    assert "Relatório executivo" in _text(pdf)


def test_pdf_available_follows_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    assert pdf_available() is True
    monkeypatch.setitem(sys.modules, "fpdf", None)
    assert pdf_available() is False


def test_filter_line_overflow_ends_with_ellipsis() -> None:
    flt = TransactionFilter(text=" ".join(f"palavra{i:02d}" for i in range(60)))
    text = _text(render_pdf(_model(f=flt), THEME))
    assert "palavra00" in text
    assert "palavra59" not in text
    assert "..." in text


def test_cp1252_punctuation_is_transliterated_not_replaced() -> None:
    assert sanitize("\u201ca\u201d \u2013 b\u2019s \u2026") == '"a" - b\'s ...'
    assert sanitize("\u2018x\u2019 \u2014 10\u20ac \u2022 y\u00a0z") == "'x' - 10EUR - y z"


def test_long_unbroken_token_is_split_to_the_content_width() -> None:
    import fpdf

    from finanllm.reports.pdf import CONTENT_W, FONT, _wrap

    pdf = fpdf.FPDF(unit="mm", format="A4")
    pdf.add_page()
    pdf.set_font(FONT, "", 8)
    lines = _wrap(pdf, "Filtros: " + "x" * 400, CONTENT_W, max_lines=2)
    assert len(lines) == 2
    assert all(pdf.get_string_width(line) <= CONTENT_W for line in lines)
    assert lines[-1].endswith("...")
    short = _wrap(pdf, "a" * 120, CONTENT_W, max_lines=5)
    assert "".join(short) == "a" * 120
    assert all(pdf.get_string_width(line) <= CONTENT_W for line in short)
