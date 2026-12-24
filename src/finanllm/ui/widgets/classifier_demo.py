"""Classifier demo: type a description, see the redacted text and the predicted category.

The widget only lays out the controls; the button -> result callback lives in `app.py`
(a documented exception to the single central callback) and stores the result in the
shell's `dcc.Store`; a second callback paints `render_result` into the panel, so a re-render
of the page restores the last result.
"""

from typing import Any

from dash import dcc, html
from dash.development.base_component import Component

from finanllm.presentation import copy
from finanllm.presentation.policies import pct_plain
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.ui.widgets.base import Widget
from finanllm.ui.widgets.registry import register

INPUT_ID = "classifier-input"
BUTTON_ID = "classifier-button"
RESULT_ID = "classifier-result"
STORE_ID = "classifier-store"  # in the shell: the result survives page re-renders


def render_result(data: dict[str, Any] | None) -> Component:
    """Result panel from the stored classification (`None`/empty -> the hint).

    `data` is what the classify callback stored: the text sent to the model (`sent`), the
    category, the confidence (0..1) and whether the answer came from the cache.
    """
    if not data:
        return html.Div(copy.CLASSIFIER_HINT, className="empty-state")
    sent = (
        html.Dd(copy.CLASSIFIER_CACHED_NOTE, className="classifier-sent")
        if data["cached"]
        else html.Dd(data["sent"], className="classifier-sent")
    )
    return html.Dl(
        [
            html.Dt(copy.CLASSIFIER_SENT_LABEL),
            sent,
            html.Dt(copy.CLASSIFIER_CATEGORY_LABEL),
            html.Dd(data["category"], className="classifier-category"),
            html.Dt(copy.CLASSIFIER_CONFIDENCE_LABEL),
            html.Dd(pct_plain(data["confidence"] * 100)),
        ],
        className="classifier-result-list",
    )


@register
class ClassifierDemo(Widget):
    id = "classifier_demo"
    title = copy.TITLES["classifier_demo"]
    size = "full"

    def __init__(self) -> None:
        self._redact_pii = True

    def bind(self, *, streaming: bool, redact_pii: bool = True) -> None:
        self._redact_pii = redact_pii

    def render(self, view: InsightsView, theme: Theme) -> Component:
        return html.Div(
            [
                dcc.Textarea(
                    id=INPUT_ID,
                    maxLength=copy.CLASSIFIER_MAX_CHARS,
                    placeholder=copy.CLASSIFIER_PLACEHOLDER,
                    className="text-area",
                    persistence=True,
                    persistence_type="session",
                ),
                html.Div(
                    [
                        html.Button(copy.CLASSIFIER_BUTTON, id=BUTTON_ID, className="button"),
                        # Promise masking only when it happens (FINANLLM_REDACT_PII).
                        html.Span(
                            copy.CLASSIFIER_PRIVACY_NOTE
                            if self._redact_pii
                            else copy.CLASSIFIER_NO_REDACTION_NOTE,
                            className="note",
                        ),
                    ],
                    className="classifier-actions",
                ),
                html.Div(id=RESULT_ID, className="classifier-result"),
            ],
            className="classifier",
        )
