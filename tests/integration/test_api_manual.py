"""`GET /manual` serves the interactive manual; `POST /redact` shows what a model would receive."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from finanllm.api import app as api_app
from finanllm.api import create_api
from finanllm.bootstrap import build_context
from finanllm.config import Settings

REPO_MANUAL = Path(__file__).resolve().parents[2] / "docs" / "manual" / "index.html"


def _client(tmp_path: Path, **overrides: object) -> TestClient:
    settings = Settings(
        llm_provider="fake",
        cache_path=tmp_path / "cache.json",
        allowed_hosts=["testserver"],  # TestClient's Host header
        **overrides,
    )
    return TestClient(create_api(build_context(settings)))


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return _client(tmp_path)


def test_manual_is_served_as_utf8_html(client: TestClient) -> None:
    response = client.get("/manual")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert 'id="architecture"' in response.text
    assert "Não categorizado" in response.text  # accents survive the round trip


def test_manual_file_resolves_in_the_repository_layout() -> None:
    found = api_app.manual_file()
    assert found is not None
    assert found.read_text(encoding="utf-8") == REPO_MANUAL.read_text(encoding="utf-8")


def test_manual_missing_is_a_clear_404(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(api_app, "manual_file", lambda: None)
    response = client.get("/manual")
    assert response.status_code == 404
    assert "docs/manual/index.html" in response.json()["detail"]


def test_manual_is_not_part_of_the_openapi_schema(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/manual" not in paths
    assert "/redact" in paths


def test_redact_masks_a_cpf(client: TestClient) -> None:
    response = client.post("/redact", json={"text": "Pix enviado CPF 123.456.789-09"})
    assert response.status_code == 200
    assert response.json() == {"redacted": "Pix enviado CPF [CPF]"}


def test_redact_keeps_dates_and_times(client: TestClient) -> None:
    body = client.post("/redact", json={"text": "Compra - 12/04 03:01 Padaria"}).json()
    assert body == {"redacted": "Compra - 12/04 03:01 Padaria"}


@pytest.mark.parametrize("text", ["", "x" * 501])
def test_redact_validates_length(client: TestClient, text: str) -> None:
    assert client.post("/redact", json={"text": text}).status_code == 422


def test_redact_stays_open_when_an_api_key_is_set(tmp_path: Path) -> None:
    secured = _client(tmp_path, api_key=SecretStr("s3cret"))
    assert secured.post("/redact", json={"text": "a@b.com"}).json() == {"redacted": "[EMAIL]"}


def test_redact_follows_the_redaction_setting(tmp_path: Path) -> None:
    raw = _client(tmp_path, redact_pii=False)
    text = "CPF 123.456.789-09"
    assert raw.post("/redact", json={"text": text}).json() == {"redacted": text}
