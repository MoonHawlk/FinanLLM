from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import finanllm
from finanllm.api import create_api
from finanllm.api.schemas import money
from finanllm.bootstrap import build_context, load_initial_data
from finanllm.config import Settings
from finanllm.domain import metrics

CSV = Path(__file__).resolve().parents[1] / "fixtures" / "api_small.csv"
# TestClient sends `Host: testserver`; the production default allows loopback names only.
TEST_HOSTS = ["127.0.0.1", "localhost", "testserver"]


@pytest.fixture
def ctx(tmp_path):
    context = build_context(
        Settings(
            csv_path=CSV,
            csv_sep=";",
            csv_decimal=",",
            llm_provider="fake",
            cache_path=tmp_path / "cache.json",
            allowed_hosts=TEST_HOSTS,
        )
    )
    load_initial_data(context)
    return context


@pytest.fixture
def client(ctx) -> TestClient:
    return TestClient(create_api(ctx))


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "transactions": 4}


def test_summary_matches_domain_metrics(client: TestClient, ctx) -> None:
    expected = metrics.summary(ctx.repository.all())
    body = client.get("/summary").json()
    assert body["income"] == float(expected.income) == 4500.0
    assert body["expenses"] == float(expected.expenses) == 1434.56
    assert body["balance"] == float(expected.balance)
    assert body["count"] == 4


def test_summary_for_empty_range_is_zeros(client: TestClient) -> None:
    response = client.get("/summary", params={"start_month": "2099-01"})
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 0
    assert body["income"] == body["expenses"] == body["balance"] == 0
    assert body["savings_rate"] is None


@pytest.mark.parametrize("value", ["2024-13", "2024-00", "202-01", "2024-1", "abc"])
def test_invalid_month_is_422(client: TestClient, value: str) -> None:
    assert client.get("/summary", params={"start_month": value}).status_code == 422
    assert client.get("/transactions", params={"end_month": value}).status_code == 422


def test_unknown_category_in_query_is_422(client: TestClient) -> None:
    assert client.get("/transactions", params={"category": "Bogus"}).status_code == 422


def test_repeatable_category_filter(client: TestClient) -> None:
    response = client.get(
        "/transactions", params=[("category", "Moradia"), ("category", "mercado")]
    )
    assert {t["category"] for t in response.json()} == {"Moradia", "Mercado"}


def test_transactions_newest_first_with_paging(client: TestClient) -> None:
    dates = [t["date"] for t in client.get("/transactions").json()]
    assert dates == sorted(dates, reverse=True)
    page = client.get("/transactions", params={"limit": 1, "offset": 1}).json()
    assert [t["date"] for t in page] == [dates[1]]
    assert client.get("/transactions", params={"limit": 0}).status_code == 422
    assert client.get("/transactions", params={"limit": 1001}).status_code == 422
    assert client.get("/transactions", params={"offset": -1}).status_code == 422


def test_text_and_month_filters(client: TestClient) -> None:
    rows = client.get("/transactions", params={"q": "pix", "start_month": "2024-04"}).json()
    assert [r["description"] for r in rows] == ["Pix - Recebido João"]


def test_by_category_and_monthly_trend(client: TestClient) -> None:
    by_cat = client.get("/insights/by-category").json()
    assert by_cat[0] == {"category": "Moradia", "amount": 1234.56}
    trend = client.get("/insights/monthly-trend").json()
    assert [p["month"] for p in trend] == ["2024-03", "2024-04"]
    assert trend[0]["balance"] == 2265.44


def test_push_is_idempotent_and_classifies(client: TestClient) -> None:
    batch = [
        {"date": "2024-05-01", "amount": "-45.90", "description": "Supermercado Dia"},
        {"date": "2024-05-02", "amount": 300, "description": "Freela", "category": "receitas"},
    ]
    first = client.post("/transactions", json=batch)
    assert first.status_code == 201
    assert first.json() == {"read": 2, "added": 2, "classified": 1, "skipped": 0}
    assert client.post("/transactions", json=batch).json()["added"] == 0
    pushed = client.get("/transactions", params={"source": "api"}).json()
    by_desc = {t["description"]: t for t in pushed}
    assert by_desc["Supermercado Dia"]["category"] == "Mercado"
    assert by_desc["Freela"]["category"] == "Receitas"
    assert client.get("/health").json()["transactions"] == 6


def test_push_respects_explicit_id_and_rejects_bad_input(client: TestClient) -> None:
    item = {"id": "abc", "date": "2024-05-01", "amount": 1, "description": "X", "category": "Zzz"}
    assert client.post("/transactions", json=[item]).json()["added"] == 1
    row = next(t for t in client.get("/transactions").json() if t["id"] == "abc")
    assert row["category"] == "Não categorizado"
    for bad in (
        {"date": "nope", "amount": 1, "description": "X"},
        {"date": "2024-05-01", "amount": "abc", "description": "X"},
        {"date": "2024-05-01", "amount": 1, "description": "   "},
        {"date": "2024-05-01", "amount": 1, "description": ""},
    ):
        assert client.post("/transactions", json=[bad]).status_code == 422


def test_classify(client: TestClient) -> None:
    response = client.post("/classify", json={"descriptions": ["Pix - Recebido de Ana"]})
    assert response.status_code == 200
    assert response.json()[0]["category"] == "Receitas"
    assert set(response.json()[0]) == {"category", "confidence", "rationale"}


def test_classify_bounds(client: TestClient) -> None:
    assert client.post("/classify", json={"descriptions": []}).status_code == 422
    assert client.post("/classify", json={"descriptions": ["a"] * 101}).status_code == 422
    assert client.post("/classify", json={"descriptions": ["a" * 501]}).status_code == 422
    assert client.post("/classify", json={"descriptions": [""]}).status_code == 422
    assert client.post("/classify", json={"descriptions": ["ok", "   "]}).status_code == 422
    assert client.post("/classify", json={"descriptions": ["a" * 500]}).status_code == 200


def test_classify_strips_whitespace(client: TestClient) -> None:
    padded = client.post("/classify", json={"descriptions": ["  Pix - Recebido de Ana  "]})
    assert padded.status_code == 200
    assert padded.json()[0]["category"] == "Receitas"


def test_openapi_lists_all_paths(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    assert spec["info"]["title"] == "FinanLLM API"
    assert spec["info"]["version"] == finanllm.__version__
    assert set(spec["paths"]) == {
        "/health",
        "/summary",
        "/transactions",
        "/insights/by-category",
        "/insights/monthly-trend",
        "/classify",
        "/redact",
        "/report.pdf",
    }
    assert set(spec["paths"]["/transactions"]) == {"get", "post"}


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-Infinity"])
def test_push_rejects_non_finite_amounts(client: TestClient, amount: str) -> None:
    item = {"date": "2024-05-01", "amount": amount, "description": "X"}
    assert client.post("/transactions", json=[item]).status_code == 422


def test_push_input_limits(client: TestClient) -> None:
    ok = {"date": "2024-05-01", "amount": 1, "description": "X"}
    assert client.post("/transactions", json=[ok] * 1001).status_code == 422
    assert client.post("/transactions", json=[{**ok, "description": "x" * 501}]).status_code == 422
    assert client.post("/transactions", json=[{**ok, "id": "i" * 101}]).status_code == 422
    assert client.post("/transactions", json=[{**ok, "source": "s" * 101}]).status_code == 422


@pytest.fixture
def secured(tmp_path) -> TestClient:
    from pydantic import SecretStr

    context = build_context(
        Settings(
            csv_path=CSV,
            csv_sep=";",
            csv_decimal=",",
            llm_provider="fake",
            cache_path=tmp_path / "cache.json",
            api_key=SecretStr("s3cret"),
            allowed_hosts=TEST_HOSTS,
        )
    )
    load_initial_data(context)
    return TestClient(create_api(context))


ITEM = {"date": "2024-05-01", "amount": "-9.90", "description": "Padaria", "source": "t"}


def test_post_requires_api_key_when_configured(secured: TestClient) -> None:
    for call in (
        lambda h: secured.post("/transactions", json=[ITEM], headers=h),
        lambda h: secured.post("/classify", json={"descriptions": ["a"]}, headers=h),
    ):
        missing = call({})
        assert missing.status_code == 401
        assert missing.headers["www-authenticate"] == "ApiKey"
        assert call({"X-API-Key": "wrong"}).status_code == 401
    assert (
        secured.post("/transactions", json=[ITEM], headers={"X-API-Key": "s3cret"}).status_code
        == 201
    )
    assert (
        secured.post(
            "/classify", json={"descriptions": ["a"]}, headers={"X-API-Key": "s3cret"}
        ).status_code
        == 200
    )


def test_get_routes_stay_open_with_api_key(secured: TestClient) -> None:
    assert secured.get("/health").status_code == 200
    assert secured.get("/summary").status_code == 200


def test_post_is_open_without_api_key(client: TestClient) -> None:
    assert client.post("/classify", json={"descriptions": ["a"]}).status_code == 200


def test_report_pdf_is_an_attachment(client: TestClient) -> None:
    response = client.get("/report.pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert (
        response.headers["content-disposition"] == 'attachment; filename="finanllm-relatorio.pdf"'
    )
    assert response.content.startswith(b"%PDF-")


def test_report_pdf_honours_filters(client: TestClient) -> None:
    from io import BytesIO

    from pypdf import PdfReader

    response = client.get("/report.pdf", params={"q": "zzz-no-match"})
    assert response.status_code == 200
    text = PdfReader(BytesIO(response.content)).pages[0].extract_text()
    assert "Sem dados para os filtros selecionados" in text


def test_report_pdf_rejects_bad_filter(client: TestClient) -> None:
    assert client.get("/report.pdf", params={"start_month": "nope"}).status_code == 422


def test_report_pdf_without_extra_is_501(client: TestClient, monkeypatch) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "fpdf", None)
    response = client.get("/report.pdf")
    assert response.status_code == 501
    assert 'pip install "finanllm[pdf]"' in response.json()["detail"]


@pytest.mark.parametrize("amount", ["1e30", "12345678901234567890", "10.005", "1E+14"])
def test_push_rejects_unbounded_amounts(client: TestClient, amount: str) -> None:
    item = {"date": "2024-05-01", "amount": amount, "description": "big"}
    assert client.post("/transactions", json=[item]).status_code == 422
    assert client.get("/summary").status_code == 200
    assert client.get("/insights/monthly-trend").status_code == 200


def test_push_accepts_the_largest_bounded_amount(client: TestClient) -> None:
    item = {"date": "2024-05-01", "amount": "-9999999999999.99", "description": "big"}
    assert client.post("/transactions", json=[item]).status_code == 201
    assert client.get("/summary").status_code == 200


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Decimal("1E+30"), 1e30), (Decimal("1E+400"), float("inf")), (Decimal("-12.34"), -12.34)],
)
def test_money_is_total(value: Decimal, expected: float) -> None:
    assert money(value) == pytest.approx(expected)


def test_reversed_month_range_is_422(client: TestClient) -> None:
    params = {"start_month": "2024-06", "end_month": "2024-05"}
    for path in ("/summary", "/transactions", "/insights/by-category", "/report.pdf"):
        response = client.get(path, params=params)
        assert response.status_code == 422, path
        assert "start_month" in response.text


def test_openapi_documents_auth_and_pdf_errors(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "401" in paths["/transactions"]["post"]["responses"]
    assert "401" in paths["/classify"]["post"]["responses"]
    pdf = paths["/report.pdf"]["get"]["responses"]
    assert "501" in pdf
    assert "application/pdf" in pdf["200"]["content"]


@pytest.fixture
def default_hosts_client(tmp_path) -> TestClient:
    """The production default allow-list: loopback names only."""
    settings = Settings(llm_provider="fake", cache_path=tmp_path / "c.json", csv_path=CSV)
    assert settings.allowed_hosts == ["127.0.0.1", "localhost"]
    return TestClient(create_api(build_context(settings)))


@pytest.mark.parametrize("host", ["attacker.example:8000", "attacker.example", "testserver"])
def test_foreign_host_header_is_rejected(default_hosts_client: TestClient, host: str) -> None:
    for path in ("/health", "/transactions"):
        assert default_hosts_client.get(path, headers={"Host": host}).status_code == 400
    response = default_hosts_client.post(
        "/classify", json={"descriptions": ["a"]}, headers={"Host": host}
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "host", ["localhost:8000", "127.0.0.1:8000", "localhost", "LOCALHOST:8000"]
)
def test_loopback_host_header_is_accepted(default_hosts_client: TestClient, host: str) -> None:
    assert default_hosts_client.get("/health", headers={"Host": host}).status_code == 200
