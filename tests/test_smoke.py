import finanllm
from finanllm.errors import FinanLLMError, MissingExtraError


def test_version() -> None:
    assert finanllm.__version__ == "0.2.0"


def test_missing_extra_message_has_install_hint() -> None:
    err = MissingExtraError("databricks", "Databricks source")
    assert isinstance(err, FinanLLMError)
    assert 'pip install "finanllm[databricks]"' in str(err)
    assert "Databricks source" in str(err)
