import os

import pytest


@pytest.fixture(autouse=True)
def _clean_finanllm_env(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory):
    """Isolate every test from FINANLLM_* variables and any local .env file."""
    for key in [k for k in os.environ if k.startswith("FINANLLM_")]:
        monkeypatch.delenv(key)
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
