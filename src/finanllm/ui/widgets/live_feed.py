"""Most recent transactions, newest first; only meaningful for stream sources."""

from dash import html
from dash.development.base_component import Component

from finanllm.services import InsightsView
from finanllm.ui.formatting import brl
from finanllm.ui.theme import CRITICAL, GOOD
from finanllm.ui.widgets.base import Widget, empty_state
from finanllm.ui.widgets.registry import register

_LIMIT = 10


@register
class LiveFeed(Widget):
    id = "live_feed"
    title = "Últimas transações"
    size = "full"

    def __init__(self) -> None:
        self._streaming = False

    def bind(self, *, streaming: bool) -> None:
        self._streaming = streaming

    def render(self, view: InsightsView) -> Component:
        if not self._streaming:
            return empty_state("O feed em tempo real aparece quando a fonte é um fluxo (stream).")
        if not view.transactions:
            return empty_state()
        # Stable sort over the reversed list: ties keep the most recently ingested first.
        recent = sorted(reversed(view.transactions), key=lambda t: t.date, reverse=True)[:_LIMIT]
        return html.Ul(
            [
                html.Li(
                    [
                        html.Span(tx.date.strftime("%d/%m/%Y"), className="feed-date"),
                        html.Span(tx.description, className="feed-desc"),
                        html.Span(
                            brl(tx.amount),
                            className="feed-amount",
                            style={"color": GOOD if tx.is_income else CRITICAL},
                        ),
                    ]
                )
                for tx in recent
            ],
            className="feed",
        )
