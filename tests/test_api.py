from fastapi.testclient import TestClient

from app import data
from app.main import app

client = TestClient(app)


def is_one_error_shape(body: dict) -> bool:
    return set(body) == {"error"} and set(body["error"]) == {"code", "message"}


def test_health(monkeypatch):
    monkeypatch.setenv("ENV_NAME", "dev")
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "env": "dev", "rows": 999}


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
