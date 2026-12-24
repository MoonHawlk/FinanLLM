"""On-screen preview of the executive report, with the PDF download button."""

from dash import html
from dash.development.base_component import Component

from finanllm.presentation import copy
from finanllm.presentation.presenters import report_model
from finanllm.presentation.tokens import Theme
from finanllm.presentation.viewmodels import BarList, TableModel
from finanllm.reports import pdf_available
from finanllm.services import InsightsView
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.kpis import kpi_tile
from finanllm.ui.widgets.registry import register

DOWNLOAD_BUTTON_ID = "report-download-button"


def _categories(bars: BarList) -> Component:
    return html.Ol(
        [
            html.Li([html.Span(b.label), html.Span(b.display, className="report-amount")])
            for b in bars.bars
        ],
        className="report-list",
    )


def _expenses(table: TableModel, theme: Theme) -> Component:
    keys = [c.id for c in table.columns]
    rows = [dict(zip(keys, row, strict=True)) for row in table.rows]
    return html.Ul(
        [
            html.Li(
                [
                    html.Span(r["date"].display, className="feed-date"),
                    html.Span(r["description"].display),
                    html.Span(
                        r["amount"].display,
                        className="report-amount",
                        style={"color": theme.color(r["amount"].role)},
                    ),
                ],
                className="report-row",
            )
            for r in rows
        ],
        className="report-list",
    )


def _download() -> list[Component]:
    """The download button; without the `pdf` extra it is disabled and the hint says why."""
    if pdf_available():
        return [html.Button(copy.REPORT_DOWNLOAD_LABEL, id=DOWNLOAD_BUTTON_ID, className="button")]
    return [
        html.Button(
            copy.REPORT_DOWNLOAD_LABEL,
            id=DOWNLOAD_BUTTON_ID,
            className="button",
            disabled=True,
            title=copy.REPORT_PDF_MISSING,
        ),
        html.P(copy.REPORT_PDF_MISSING, className="note", id="report-pdf-hint"),
    ]


@register
class ReportPreview(Widget):
    id = "report_preview"
    title = copy.TITLES["report_preview"]
    size = "full"

    def render(self, view: InsightsView, theme: Theme) -> Component:
        model = report_model(view, view.filters)
        if not model.kpis:
            return empty_state()
        meta = [f"{copy.REPORT_PERIOD_LABEL}: {model.period}", *model.filters]
        return html.Div(
            [
                html.H2(model.title, className="report-title"),
                html.Ul([html.Li(line) for line in meta], className="report-meta"),
                html.Div([kpi_tile(t, theme) for t in model.kpis], className="tiles"),
                html.Div(
                    [
                        html.Div(
                            [
                                html.H4(copy.REPORT_CATEGORIES_LABEL),
                                _categories(model.top_categories),
                            ]
                        ),
                        html.Div(
                            [
                                html.H4(copy.REPORT_EXPENSES_LABEL),
                                _expenses(model.top_expenses, theme),
                            ]
                        ),
                    ],
                    className="report-columns",
                ),
                html.P(model.note, className="note"),
                # The download callback lives in `ui.app` (documented exception 4).
                *_download(),
            ],
            className="report-preview",
        )
