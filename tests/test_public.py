import os

os.environ["DEMO_ONLY"] = "1"
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_engine import plan

from backend.app import budget, guest, main
from backend.app.repository import SQLite


@pytest.fixture
def db(tmp_path, monkeypatch):
    repo = SQLite(tmp_path / "isolation.db")
    monkeypatch.setattr(main, "db", repo)
    return repo


def client():
    return TestClient(
        main.app, base_url="http://testserver/api/v1/", headers={"x-mode": "demo"}
    )


def test_public_allowlist(db):
    c = client()
    payload = {"session": "a" * 64, "visitor": "b" * 64}
    for action in (
        "history",
        "monitor",
        "profile",
        "favourites",
        "notifications",
        "chat",
    ):
        assert c.post("guest", json=dict(payload, action=action)).status_code == 422
    req = dict(payload, action="analyse", plan=plan().model_dump(mode="json"))
    assert c.post("guest", json=dict(req, owner="other")).status_code == 422
    assert (
        c.post(
            "guest", json=req, headers={"authorization": "Bearer invalid"}
        ).status_code
        == 403
    )
    j = c.post("guest", json=req).json()
    assert j["demo"] and not c.get("journeys").json()
    assert c.get("journeys/" + j["id"]).status_code == 404


def test_distributed_limits_and_guest_snapshot(db, monkeypatch):
    monkeypatch.setattr(guest, "analyse", lambda p, d: main.analyse(p, True))
    req = guest.PublicRequest(
        session="a" * 64, visitor="b" * 64, action="analyse", plan=plan(), consent=True
    )
    for _ in range(5):
        j = guest.run(req, db, "live", "nat")
    with pytest.raises(HTTPException) as error:
        guest.run(req, SQLite(db.path), "live", "nat")
    assert error.value.status_code == 429
    explain = req.model_copy(
        update={"action": "explain", "journey": j["id"], "plan": None}
    )
    with pytest.raises(HTTPException) as error:
        guest.run(explain.model_copy(update={"session": "c" * 64}), db, "live", "nat")
    assert error.value.status_code == 404
    snapshot = db.get("temporary#" + budget.digest(req.session), j["id"])
    assert "source" not in snapshot["plan"] and "geometry" not in snapshot["routes"][0]
    assert guest.run(explain, db, "live", "nat")["answer"]
    for i in range(15):
        guest.run(
            req.model_copy(update={"visitor": f"{i:064x}", "consent": False}),
            db,
            "live",
            "nat",
        )
    with pytest.raises(HTTPException) as error:
        guest.run(req.model_copy(update={"visitor": "d" * 64}), db, "live", "nat")
    assert error.value.status_code == 429


def test_no_forwarded_address_or_unmetered_retry(db, monkeypatch):
    with pytest.raises(HTTPException):
        budget.network(db, {"headers": {"X-Forwarded-For": "192.0.2.1"}})

    def group(ip):
        return budget.network(db, {"requestContext": {"http": {"sourceIp": ip}}})

    assert group("2001:db8::1") == group("2001:db8::3") != group("192.0.2.1")
    token = budget.store.set(db)
    try:
        monkeypatch.setenv("DAILY_DIRECTIONS", "1")
        budget.external("directions")
        with pytest.raises(HTTPException):
            budget.external("directions")
    finally:
        budget.store.reset(token)


def test_account_owner_and_favourite_isolation(db):
    a, b = client(), client()
    payload = {"name": "Test", "language": "te"}
    assert a.patch("profile", json=payload).is_success
    assert a.patch("profile", json=dict(payload, owner="other")).status_code == 422
    assert b.get("profile").json() == {}
    assert a.get("profile").json()["language"] == "te"
    first = main.hashlib.sha256(a.cookies["fg"].encode()).hexdigest()
    key = "j123-" + "c" * 32
    db.save(
        "live#" + first,
        {"id": key, "plan": plan().model_dump(mode="json"), "expires": main.now() + 60},
    )
    headers = {"x-mode": "live"}
    assert (
        b.post("favourites", json={"journey": key}, headers=headers).status_code == 404
    )
    row = a.post("favourites", json={"journey": key}, headers=headers).json()
    assert b.get("favourites").json() == []
    assert b.delete("favourites/" + row["id"]).status_code == 404
    assert a.delete("favourites/" + row["id"]).is_success
