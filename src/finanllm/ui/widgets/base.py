"""Widget contract: a pure function from an `InsightsView` and a `Theme` to a Dash component.

Widgets call a presenter (`finanllm.presentation.presenters`) and render its view model;
every color comes from the `Theme`, so widgets hold no styling decisions of their own.
"""

from abc import ABC, abstractmethod
from typing import ClassVar, Literal

from dash import html
from dash.development.base_component import Component

from finanllm.presentation.tokens import Theme
from finanllm.services import InsightsView

Size = Literal["sm", "md", "lg", "full"]
SPANS: dict[str, int] = {"sm": 3, "md": 6, "lg": 8, "full": 12}
EMPTY_TEXT = "Sem dados para os filtros selecionados"


def empty_state(text: str = EMPTY_TEXT) -> Component:
    return html.Div(text, className="empty-state")


class Widget(ABC):
    """A dashboard card. `render` is pure: no callbacks, no I/O.

    `bind` is an optional setup hook, called once by `create_dash_app` with deployment facts
    (whether the source streams, whether PII redaction is on) before the first render.
    """

    id: ClassVar[str]
    title: ClassVar[str]
    size: ClassVar[Size]
    # True when the widget must follow each stream tick; other pages refresh on navigation,
    # filter or theme change.
    live: ClassVar[bool] = False

    def bind(self, *, streaming: bool, redact_pii: bool = True) -> None:  # noqa: B027 - optional hook
        """Receive deployment facts: whether the source streams and whether PII is redacted."""

    @abstractmethod
    def render(self, view: InsightsView, theme: Theme) -> Component:
        """Return the card body; an empty-state component when the view has no data.

        The theme is passed per call (not stored) because widget instances are shared by
        every session.
        """
