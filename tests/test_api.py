import os

os.environ["DEMO_ONLY"] = "1"
import pytest
from fastapi.testclient import TestClient
from test_engine import plan

from backend.app import main
from backend.app.repository import SQLite


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "db", SQLite(tmp_path / "demo.db"))
    return TestClient(
        main.app, headers={"X-Mode": "demo"}, base_url="http://testserver/api/v1/"
    )


def create(client):
    r = client.post("journeys/analyse", json=plan().model_dump(mode="json"))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_private(client):
    id = create(client)
    assert client.get("journeys").json()[0]["id"] == id
    assert (
        TestClient(main.app, headers={"X-Mode": "demo"})
        .get("/api/v1/journeys/" + id)
        .status_code
        == 404
    )
    assert client.delete("journeys/" + id).is_success
    assert not client.get("journeys").json()


def test_monitor_cycle(client):
    id = create(client)
    endpoint = f"journeys/{id}/monitor"
    assert client.post(endpoint, json={"action": "start"}).status_code == 422
    assert (
        client.post(
            endpoint, json={"action": "start", "consent": True, "email": True}
        ).status_code
        == 403
    )
    for action in ["start", "start", "pause", "resume"]:
        assert client.post(endpoint, json=dict(action=action, consent=True)).is_success
    for change in ["improve", "improve", "check", "worsen", "improve"]:
        assert client.post(
            "demo/simulate-weather-change", json=dict(id=id, change=change)
        ).is_success
    events = client.get("notifications").json()
    assert sum(e["type"] == "Improvement" for e in events) == 1
    assert sum(e["type"] == "Monitoring enabled" for e in events) == 1
    assert any(e["type"] == "Deterioration" for e in events)
    assert client.patch("notifications/" + events[0]["id"]).json()["read"]
    assert client.delete(endpoint).json()["monitor"]["state"] == "Off"


def test_checkin(client):
    id = create(client)
    path = f"journeys/{id}/check-in"
    assert (
        client.post("contacts", json={"name": "Parent", "consent": False}).status_code
        == 422
    )
    c = client.post("contacts", json={"name": "Parent", "consent": True}).json()
    data = dict(action="enable", contact=c["id"])
    assert client.post(path, json=data).status_code == 422
    assert client.post(path, json={**data, "consent": True}).is_success
    assert client.delete("contacts/" + c["id"]).status_code == 409
    assert client.post(path, json=dict(action="depart")).is_success
    for _ in range(2):
        client.post("demo/simulate-weather-change", json=dict(id=id, change="missed"))
    assert len(client.get("notifications").json()) == 1
    assert client.post(path, json=dict(action="arrive")).json()["status"] == "Arrived"
    assert client.delete("contacts/" + c["id"]).is_success


def test_safety(client):
    assert client.get("demo/scenarios", headers={"X-Mode": "live"}).status_code == 404
    assert client.post("journeys/analyse", content="x" * 8193).status_code == 413
    assert (
        client.get(
            "journeys", headers={"origin": "https://example.invalid"}
        ).status_code
        == 403
    )
    assert client.get("health").headers["x-request-id"]
    assert (
        TestClient(main.app)
        .get("/openapi.json")
        .json()["paths"]["/api/v1/assistant/chat"]
    )
    assert client.post("journeys/analyse", json={"bad": "data"}).status_code == 422


def test_fallback(client):
    id = create(client)
    for lang in ("hi", "te", "en"):
        response = client.post(
            "assistant/chat", json=dict(id=id, language=lang, question="Please monitor")
        )
        assert response.json()["proposal"] == "request_monitoring"
        assert "80 m" in response.json()["answer"]
        assert client.get(f"journeys/{id}/monitor").json()["state"] == "Off"


def test_default_live_and_explicit_demo(client):
    key = create(client)
    client.headers.pop("x-mode")
    assert client.get("journeys").json() == []
    assert client.get("journeys/" + key).status_code == 404
    assert client.get("notifications").json() == []
    assert client.get("demo/scenarios").status_code == 404
    assert (
        client.post(
            "demo/simulate-weather-change",
            json=dict(id=key, change="improve"),
            headers={"X-Mode": "live"},
        ).status_code
        == 404
    )
    assert client.get("journeys/" + key, headers={"X-Mode": "demo"}).is_success


def test_local_service_failure_and_consent(client):
    response = client.post(
        "journeys/analyse",
        json=plan().model_dump(mode="json"),
        headers={"X-Mode": "live"},
    )
    assert response.status_code == 503 and "unavailable" in response.json()["detail"]
    assert client.get("journeys").json() == []


def test_arrival_update_and_cancel(client):
    from datetime import UTC, datetime, timedelta

    id = create(client)
    contact = client.post("contacts", json={"name": "Sample", "consent": True}).json()
    path = f"journeys/{id}/check-in"
    settings = {"contact": contact["id"], "consent": True}
    assert client.post(path, json=dict(action="enable", **settings)).is_success
    stamp = datetime.now(UTC) + timedelta(hours=36)
    result = client.post(
        path, json=dict(action="update", eta=stamp.isoformat(), **settings)
    ).json()
    assert result["family"]["eta"] == int(stamp.timestamp())
    assert (
        client.post(path, json={"action": "depart"}).json()["due"]
        == int(stamp.timestamp()) + 900
    )
    assert client.post(path, json={"action": "cancel"}).json()["status"] == "Cancelled"
    assert client.get("journeys/" + id).json()["due"] is None


def test_gateway_options_strict(monkeypatch):
    from starlette.requests import Request

    from backend.app import main

    origin = "https://main.example.amplifyapp.com"
    monkeypatch.setattr(main, "CLOUD", True)
    monkeypatch.setenv("ORIGIN", origin)

    def preflight(
        host=origin, method="POST", fields="authorization,content-type,x-mode"
    ):
        headers = {
            "origin": host,
            "access-control-request-method": method,
            "access-control-request-headers": fields,
        }
        return main.preflight(
            Request(
                {
                    "type": "http",
                    "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
                }
            )
        )

    result = preflight()
    assert result.status_code == 204 and result.body == b""
    assert result.headers["access-control-allow-origin"] == origin
    assert preflight(host="https://other.invalid").status_code == 403
    assert preflight(method="PUT").status_code == 403
    assert preflight(fields="x-unknown").status_code == 403
