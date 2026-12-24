"""Widget registry: ids map to widget classes."""

from collections.abc import Sequence

from finanllm.ui.widgets.base import Widget

_REGISTRY: dict[str, type[Widget]] = {}


def register(cls: type[Widget]) -> type[Widget]:
    """Class decorator registering a widget under its `id`."""
    if cls.id in _REGISTRY:
        raise ValueError(f"Widget id {cls.id!r} is already registered")
    _REGISTRY[cls.id] = cls
    return cls


def available_widgets() -> list[str]:
    return list(_REGISTRY)


def get_widgets(ids: Sequence[str]) -> list[Widget]:
    unknown = [i for i in ids if i not in _REGISTRY]
    if unknown:
        raise ValueError(
            f"Unknown widget id(s) {unknown}; available: {', '.join(available_widgets())}"
        )
    return [_REGISTRY[i]() for i in ids]
