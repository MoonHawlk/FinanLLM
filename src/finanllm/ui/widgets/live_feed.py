"""Most recent transactions, newest first; only meaningful for stream sources."""

from dash import html
from dash.development.base_component import Component

from finanllm.presentation.copy import TITLES
from finanllm.presentation.presenters import recent_transactions
from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register

_LIMIT = 10


@register
class LiveFeed(Widget):
    id = "live_feed"
    title = TITLES["live_feed"]
    size = "full"
    live = True

    def __init__(self) -> None:
        self._streaming = False

    def bind(self, *, streaming: bool, redact_pii: bool = True) -> None:
        self._streaming = streaming

    def render(self, view: InsightsView, theme: Theme) -> Component:
        if not self._streaming:
            return empty_state("O feed em tempo real aparece quando a fonte é um fluxo (stream).")
        table = recent_transactions(view, _LIMIT)
        if table.is_empty:
            return empty_state()
        return html.Ul(
            [
                html.Li(
                    [
                        html.Span(date.display, className="feed-date"),
                        html.Span(description.display, className="feed-desc"),
                        html.Span(
                            amount.display,
                            className="feed-amount",
                            style={"color": theme.color(amount.role)},
                        ),
                    ]
                )
                for date, description, amount in table.rows
            ],
            className="feed",
        )
