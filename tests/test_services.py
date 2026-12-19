from types import SimpleNamespace
from unittest.mock import MagicMock

import boto3
import httpx
import pytest
from fastapi import HTTPException
from moto import mock_aws
from test_engine import plan

from backend.app import agent, main, monitor, providers
from backend.app.contracts import now
from backend.app.repository import Dynamo, SQLite


def demo(db):
    p = plan()
    j = dict(
        id="j1",
        plan=p.model_dump(mode="json"),
        routes=main.analyse(p, True),
        route=0,
        demo=True,
        status="Planned",
        monitor={"state": "Off", "history": []},
        events=[],
        family=None,
        expires=now() + 86400,
    )
    monitor.command(j, monitor.Command(action="start", consent=True), "test")
    j["monitor"]["next"] = now() - 1
    monitor.save(db, "test", j)
    return j


def test_schedule(tmp_path, monkeypatch):
    db = SQLite(tmp_path / "a.db")
    j = demo(db)
    assert monitor.tick(db) == 1
    assert monitor.tick(db) == 0
    with pytest.raises(HTTPException):
        db.save("test", j)
    j = db.get("test", "j1")
    j["routes"][0]["windows"][0]["arrival"] = now() - 1
    monitor.save(db, "test", j)
    assert monitor.tick(db) == 1
    assert db.get("test", "j1")["monitor"]["state"] == "Expired"


def test_backoff(tmp_path, monkeypatch):
    db = SQLite(tmp_path / "a.db")
    j = demo(db)
    monkeypatch.setattr(monitor, "refresh", MagicMock(side_effect=TimeoutError))
    for _ in range(3):
        j["monitor"]["next"] = now() - 1
        monitor.save(db, "test", j)
        monitor.tick(db)
        j = db.get("test", "j1")
    assert j["monitor"]["state"] == "Paused"


@mock_aws
def test_dynamo_scheduler_sns(monkeypatch):
    table = boto3.resource("dynamodb", region_name="us-east-1").create_table(
        TableName="FogTest",
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[
            dict(AttributeName="owner", KeyType="HASH"),
            dict(AttributeName="id", KeyType="RANGE"),
        ],
        AttributeDefinitions=[
            dict(AttributeName=n, AttributeType="N" if n == "due" else "S")
            for n in ["owner", "id", "queue", "due"]
        ],
        GlobalSecondaryIndexes=[
            dict(
                IndexName="Schedule",
                KeySchema=[
                    dict(AttributeName="queue", KeyType="HASH"),
                    dict(AttributeName="due", KeyType="RANGE"),
                ],
                Projection=dict(ProjectionType="KEYS_ONLY"),
            )
        ],
    )
    db = Dynamo(table)
    original = demo(db)
    assert len(db.items("test")) == 1 and db.items("other") == []
    monkeypatch.setattr(monitor, "connect", lambda: db)
    assert monitor.scheduled({}, None) == {"processed": 1}
    assert monitor.tick(db) == 0
    with pytest.raises(HTTPException):
        db.save("test", original)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv(
        "TOPIC", boto3.client("sns").create_topic(Name="Mock")["TopicArn"]
    )
    assert monitor.SNS().publish(original["events"][0]) == "Published"
    db.delete("test", "j1")
    assert db.items("test") == []


def test_lambda_authorization(monkeypatch):
    monkeypatch.setattr(main, "CLOUD", True)
    monkeypatch.setenv("CLIENT_ID", "example")
    claims = {
        "client_id": "example",
        "token_use": "access",
        "exp": now() + 60,
        "sub": "mock",
    }
    req = SimpleNamespace(
        method="GET",
        headers={},
        scope={
            "aws.event": {"requestContext": {"authorizer": {"jwt": {"claims": claims}}}}
        },
        url=SimpleNamespace(path="/"),
    )
    assert main.session(req) == "live#mock"
    for k, v in [("exp", 0), ("client_id", "wrong"), ("token_use", "id")]:
        copy = claims[k]
        claims[k] = v
        with pytest.raises(HTTPException):
            main.session(req)
        claims[k] = copy


def test_tools(tmp_path):
    j = demo(SQLite(tmp_path / "a.db"))
    for name in agent.TOOLS:
        assert agent.execute(j, name, {})["minimum"] == 80
    with pytest.raises(ValueError):
        agent.execute(j, "exec", {})
    with pytest.raises(ValueError):
        agent.execute(j, "get_route", {"owner": "other"})
    provider = MagicMock()
    provider.turn.side_effect = [
        ([("abc", "get_route", {})], ""),
        ([], "Check local conditions."),
    ]
    assert agent.run(j, provider)["tools"] == ["get_route"]
    assert provider.turn.call_args.args[0][0][2]["km"] == 275
    provider.turn.side_effect = None
    provider.turn.return_value = ([("abc", "get_route", {})], "")
    with pytest.raises(ValueError):
        agent.run(j, provider)
    j["demo"] = False
    j["routes"][0]["retrieved"] = now() - 7201
    assert main.expire_snapshot(j)["routes"][0]["windows"][0]["risk"] == "Unknown"


def test_gemini_steps(monkeypatch, tmp_path):
    from google import genai

    client = MagicMock()
    monkeypatch.setattr(genai, "Client", lambda **kwargs: client)
    monkeypatch.setattr(agent, "secrets", lambda: {"GEMINI_API_KEY": "mock"})
    call = SimpleNamespace(
        type="function_call",
        id="id",
        name="request_monitoring",
        arguments={},
        model_dump=lambda: {"signature": "kept"},
    )
    client.interactions.create.side_effect = [
        SimpleNamespace(steps=[call], output_text=""),
        SimpleNamespace(steps=[], output_text="Review your choice."),
    ]
    j = demo(SQLite(tmp_path / "test.db"))
    result = agent.run(j, agent.Gemini("Question"))
    assert result["proposal"] == "request_monitoring"
    history = client.interactions.create.call_args.kwargs["input"]
    assert history[1]["signature"] == "kept" and history[2]["call_id"] == "id"


def test_bedrock_off_then_mock(monkeypatch, tmp_path):
    monkeypatch.delenv("ENABLE_BEDROCK", raising=False)
    with pytest.raises(ValueError):
        agent.Bedrock("example")
    monkeypatch.setenv("ENABLE_BEDROCK", "true")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "mock")
    client = MagicMock()
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: client)
    client.converse.side_effect = [
        {"output": {"message": {"content": [block]}}}
        for block in [
            {"toolUse": {"toolUseId": "1", "input": {}, "name": "explain_risk"}},
            {"text": "Review advisories."},
        ]
    ]
    assert agent.run(demo(SQLite(tmp_path / "a.db")), agent.Bedrock("question"))[
        "tools"
    ] == ["explain_risk"]


def test_block_unknown_hosts_and_quotas(monkeypatch):
    with pytest.raises(ValueError):
        providers.request("https://example.invalid")
    monkeypatch.setattr(
        httpx, "request", lambda *a, **k: SimpleNamespace(status_code=429)
    )
    with pytest.raises(HTTPException) as e:
        providers.request(providers.WEATHER)
    assert e.value.status_code == 429


def test_live_pipeline_with_fakes(monkeypatch):
    p = plan()

    def fake(url, **kwargs):
        if url == providers.GEO:
            text = kwargs["params"]["text"]
            return {
                "features": [
                    {
                        "properties": {"label": text},
                        "geometry": {
                            "coordinates": [78 if text == "Hyderabad" else 80, 17]
                        },
                    }
                ]
            }
        if url == providers.WEATHER:
            return [
                {
                    "hourly": {
                        "time": [
                            int(p.departure.timestamp()) + 3600 * i for i in range(9)
                        ],
                        "visibility": [1000] * 9,
                    }
                }
                for _ in kwargs["params"]["latitude"].split(",")
            ]
        return {
            "features": [
                dict(
                    properties={
                        "summary": {"duration": 14400, "distance": 260000},
                        "segments": [{}],
                    },
                    geometry={"coordinates": [[78, 17], [80, 17]]},
                )
            ]
        }

    monkeypatch.setattr(providers, "request", fake)
    r = main.analyse(p, False)[0]
    assert len(r["points"]) == 14 and r["windows"][0]["coverage"] == 100


def test_local_cors_and_fallback():
    from fastapi.testclient import TestClient

    from scripts.local import reserve

    with reserve(5500) as first, reserve(first.getsockname()[1]) as second:
        assert first.getsockname() != second.getsockname()
    c = TestClient(main.app)
    for origin, status in [(main.FRONTEND, 200), ("http://127.0.0.1:1234", 403)]:
        response = c.options(
            "/api/v1/journeys/analyse",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-Mode,Content-Type",
            },
        )
        assert response.status_code == status
        if status == 200:
            assert response.headers["access-control-allow-origin"] == origin
            assert response.headers["access-control-allow-credentials"] == "true"


def test_indian_localities_only(monkeypatch):
    def entry(name, region, xy, country="IND"):
        return dict(
            properties=dict(
                name=name, region=region, country_a=country, county="Central"
            ),
            geometry=dict(coordinates=xy),
        )

    def fake(url, params):
        assert url == providers.GEO and params["boundary.country"] == "IN"
        return {
            "features": [
                entry("Market", "Goa", [74, 15]),
                entry("Market", "Punjab", [75, 31]),
                entry("Market", "Foreign", [74, 31], "PAK"),
                entry("Market", "Invalid", [900, 50]),
            ]
        }

    monkeypatch.setattr(providers, "request", fake)
    assert list(providers.Live.search("Market")) == [
        "Market, Central, Goa",
        "Market, Central, Punjab",
    ]
    with pytest.raises(HTTPException):
        providers.Live.resolve("Market")
    assert providers.Live.resolve("Market, Central, Punjab") == [75, 31]


@pytest.mark.parametrize(
    "failure,expected", [(401, 503), (403, 503), (429, 429), (500, 502)]
)
def test_external_errors(monkeypatch, failure, expected):
    fake = MagicMock(
        return_value=httpx.Response(
            failure, request=httpx.Request("GET", providers.WEATHER)
        )
    )
    monkeypatch.setattr(httpx, "request", fake)
    with pytest.raises(HTTPException) as err:
        providers.request(providers.WEATHER)
    assert err.value.status_code == expected
    assert fake.call_count == (2 if failure == 500 else 1)


def test_timeout_bounded(monkeypatch):
    fake = MagicMock(side_effect=httpx.ReadTimeout("example"))
    monkeypatch.setattr(httpx, "request", fake)
    with pytest.raises(HTTPException) as err:
        providers.request(providers.WEATHER)
    assert fake.call_count == 2 and err.value.status_code == 504


def test_agent_fallback_redaction(monkeypatch, tmp_path):
    j = demo(SQLite(tmp_path / "x.db"))
    j["demo"] = False

    def downstream(j, provider):
        assert all(
            p["label"].startswith("km ") for r in j["routes"] for p in r["points"]
        )
        raise TimeoutError

    monkeypatch.setattr(agent, "run", downstream)
    monkeypatch.setattr(
        agent.Gemini,
        "__init__",
        lambda self, prompt: setattr(self, "client", MagicMock()),
    )
    answer = agent.chat(
        j, agent.Chat(id="a", question="test", summary=True, consent=True)
    )
    assert "Rule-based" in answer["provider"] and "Hyderabad" not in answer["answer"]


def test_horizon_and_missing_fields(monkeypatch):
    monkeypatch.setattr(
        providers,
        "request",
        lambda *a, **k: {"hourly": {"time": [1, 2], "temperature_2m": [26, None]}},
    )
    _, data = providers.hourly(((80.1, 14.1),), 11)
    assert data[0][1]["visibility"] is None and data[0][2]["temperature_2m"] is None
