"""Presentation policies: design tokens, display rules and renderer-neutral view models.

The zone between the back end (which produces `InsightsView`) and the renderers
(`finanllm.ui`, `finanllm.reports`). Pure Python: no Dash, Plotly or PDF library.
A new visual style is a new theme TOML; a new front end is a new renderer over the view models.
"""

from finanllm.presentation.tokens import Theme, available_themes, load_theme, theme_css

__all__ = ["Theme", "available_themes", "load_theme", "theme_css"]
