"""Shared exception hierarchy."""


class FinanLLMError(Exception):
    """Base class for all FinanLLM errors."""


class MissingExtraError(FinanLLMError):
    """An optional dependency group is required for the requested feature."""

    def __init__(self, extra: str, feature: str) -> None:
        self.extra = extra
        self.feature = feature
        super().__init__(f'{feature} requires the "{extra}" extra: pip install "finanllm[{extra}]"')


class SourceError(FinanLLMError):
    """A transaction source could not be read or parsed."""


class LLMError(FinanLLMError):
    """An LLM provider call failed."""


class ConfigError(FinanLLMError):
    """Settings are valid individually but forbidden or incomplete together."""
