"""Widgets register themselves on import; importing this package loads the built-in set."""

from finanllm.ui.widgets import (  # noqa: F401  (imported for registration)
    category_mix,
    classifier_demo,
    expenses_by_category,
    kpis,
    live_feed,
    monthly_trend,
    report_preview,
    top_lists,
    transactions_table,
)
from finanllm.ui.widgets.base import Widget
from finanllm.ui.widgets.registry import available_widgets, get_widgets, register

__all__ = ["Widget", "available_widgets", "get_widgets", "register"]
