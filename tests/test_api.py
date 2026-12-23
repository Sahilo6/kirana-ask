import pytest
from fastapi.testclient import TestClient

from app import data
from app.main import app, llm
from app.provider import Reply

client = TestClient(app)


def is_one_error_shape(body: dict) -> bool:
    return set(body) == {"error"} and set(body["error"]) == {"code", "message"}


def test_health(monkeypatch):
    monkeypatch.setenv("ENV_NAME", "dev")
    monkeypatch.delenv("PROVIDER", raising=False)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "env": "dev", "rows": 216, "provider": "fake", "version": "1.1"}


def test_health_env_defaults_to_local(monkeypatch):
    monkeypatch.delenv("ENV_NAME", raising=False)
    assert client.get("/api/health").json()["env"] == "local"


def test_one_sales_total():
    r = client.get("/api/sales", params={"item": "rice", "month": "2026-03"})
    assert r.status_code == 200
    want = data.total_sales(item="rice", month="2026-03")
    assert r.json() == {"item": "rice", "store": None, "month": "2026-03", **want}


def test_unknown_item_is_400_in_one_shape():
    r = client.get("/api/sales", params={"item": "chocolate"})
    assert r.status_code == 400
    assert is_one_error_shape(r.json())
    assert r.json()["error"]["code"] == "unknown_item"


def test_bad_month_format_is_400_not_422():
    r = client.get("/api/sales", params={"month": "March"})
    assert r.status_code == 400
    assert is_one_error_shape(r.json())


def test_unknown_month_is_400():
    r = client.get("/api/sales", params={"month": "2025-03"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "unknown_month"


def test_unknown_route_is_404_in_the_same_shape():
    r = client.get("/api/nope")
    assert r.status_code == 404
    assert is_one_error_shape(r.json())
    assert r.json()["error"]["code"] == "not_found"


# ---------- P2: ask in words ----------


class FabricatingProvider:
    """A model that makes up a number."""

    model = "liar"

    def write(self, prompt: str) -> Reply:
        return Reply(text="Rice made Rs 99,999 in March 2026.")


def test_health_names_the_provider(monkeypatch):
    monkeypatch.delenv("PROVIDER", raising=False)
    assert client.get("/api/health").json()["provider"] == "fake"


def test_ask_with_the_fake_is_checked():
    r = client.post("/api/ask", json={"question": "How much rice did we sell in March?"})
    assert r.status_code == 200
    body = r.json()
    want = data.total_sales(item="rice", month="2026-03")
    assert body["facts"] == {
        "item": "rice",
        "period": "March 2026",
        "units": want["units"],
        "amount_inr": want["amount_inr"],
    }
    assert body["checked"] is True and body["model"] == "fake"


def test_ask_short_month_and_no_item():
    body = client.post("/api/ask", json={"question": "sales in nov"}).json()
    assert body["facts"]["item"] == "all items" and body["facts"]["period"] == "November 2026"
    assert body["facts"]["amount_inr"] == data.total_sales(month="2026-11")["amount_inr"]


def test_a_made_up_number_is_caught():
    app.dependency_overrides[llm] = FabricatingProvider
    try:
        body = client.post("/api/ask", json={"question": "rice in march"}).json()
    finally:
        app.dependency_overrides.clear()
    assert body["checked"] is False
    assert "99,999" not in body["answer"] and str(body["facts"]["amount_inr"]) in body["answer"]


@pytest.mark.parametrize(
    "payload", [{"question": "hi"}, {"question": "x" * 301}, {"question": "rice", "x": 1}, {}]
)
def test_bad_ask_bodies_are_400_in_one_shape(payload):
    r = client.post("/api/ask", json=payload)
    assert r.status_code == 400 and is_one_error_shape(r.json())
