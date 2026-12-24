"""Dash delivery layer: a modular dashboard driven by a widget registry.

Never imports `finanllm.adapters`; it receives an `AppContext` from `bootstrap`.
"""

from finanllm.ui.app import create_dash_app
from finanllm.ui.config import DashboardConfig, load_dashboard_config

__all__ = ["DashboardConfig", "create_dash_app", "load_dashboard_config"]
