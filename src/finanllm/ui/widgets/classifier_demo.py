"""Classifier demo: type a description, see the redacted text and the predicted category.

The widget only lays out the controls; the button -> result callback lives in `app.py`
(a documented exception to the single central callback) and builds its output with
`render_result`.
"""

from dash import dcc, html
from dash.development.base_component import Component

from finanllm.ports import Prediction
from finanllm.presentation import copy
from finanllm.presentation.policies import pct
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.services.redaction import redact
from finanllm.ui.widgets.base import Widget
from finanllm.ui.widgets.registry import register

INPUT_ID = "classifier-input"
BUTTON_ID = "classifier-button"
RESULT_ID = "classifier-result"


def render_result(text: str | None, prediction: Prediction | None) -> Component:
    """Result panel: redacted text sent to the model plus category and confidence."""
    if not (text or "").strip() or prediction is None:
        return html.Div(copy.CLASSIFIER_HINT, className="empty-state")
    return html.Dl(
        [
            html.Dt(copy.CLASSIFIER_SENT_LABEL),
            html.Dd(redact(text or ""), className="classifier-sent"),
            html.Dt(copy.CLASSIFIER_CATEGORY_LABEL),
            html.Dd(prediction.category.value, className="classifier-category"),
            html.Dt(copy.CLASSIFIER_CONFIDENCE_LABEL),
            html.Dd(pct(prediction.confidence * 100).lstrip("+")),
        ],
        className="classifier-result-list",
    )


@register
class ClassifierDemo(Widget):
    id = "classifier_demo"
    title = copy.TITLES["classifier_demo"]
    size = "full"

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
                        html.Span(copy.CLASSIFIER_PRIVACY_NOTE, className="note"),
                    ],
                    className="classifier-actions",
                ),
                html.Div(render_result(None, None), id=RESULT_ID, className="classifier-result"),
            ],
            className="classifier",
        )
