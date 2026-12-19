from datetime import datetime, timedelta

import pytest

from backend.app.contracts import IST, Plan, now
from backend.app.engine import analyse, classify, evaluate, match, rank, sample


def plan(**kw):
    args = dict(
        source="Hyderabad",
        destination="Vijayawada",
        departure=datetime.now(IST).replace(hour=5, minute=0, second=0)
        + timedelta(days=1),
    )
    return Plan(**(args | kw))


@pytest.mark.parametrize(
    "v,r",
    [
        (None, "Unknown"),
        (-1, "Unknown"),
        ("0", "Unknown"),
        (float("nan"), "Unknown"),
        (False, "Unknown"),
        (0, "Critical"),
        (49, "Critical"),
        (50, "High"),
        (199, "High"),
        (200, "Elevated"),
        (499, "Elevated"),
        (500, "Moderate"),
        (999, "Moderate"),
        (1000, "Lower fog-related risk"),
    ],
)
def test_limits(v, r):
    assert classify(v) == r


def test_demo():
    main, other = analyse(plan(), True)
    w = main["windows"]
    assert [a["minimum"] for a in w[::2]] == [80, 150, 350, 800, 1500]
    assert main["best"] == 8 and w[0]["risk"] == "High" and w[0]["exposure"] > 0
    assert other["km"] > main["km"] and other["windows"][0]["exposure"] == 0
    assert main["points"][w[0]["worst"]]["label"] == "Narketpally"
    assert w[0]["arrival"] - w[0]["departure"] == 16200


def test_clock():
    p = plan()
    assert p.departure.hour == 23
    overnight = analyse(plan(departure=p.departure + timedelta(hours=18)), True)[0][
        "windows"
    ][0]
    assert datetime.fromtimestamp(overnight["arrival"], IST).hour == 3
    assert match({0: {"visibility": 100}}, 1801)["forecast"] is None
    assert match({0: {}, 3600: {}}, 2400)["forecast"] == 3600


def test_steps():
    r = dict(
        geometry=[[0, 0], [1, 0], [2, 0]],
        seconds=400,
        km=40,
        steps=[[1, 100], [2, 300]],
    )
    assert [p["elapsed"] for p in sample(r)] == [0, 100, 400]


def test_quality():
    w = analyse(plan(scenario=4), True)[0]["windows"]
    assert w[0]["unknown"] > 0 and rank(w) is None
    assert (
        analyse(plan(deadline=plan().departure + timedelta(hours=2)), True)[0]["best"]
        is None
    )
    for age, coverage, exposure in [(0, 100, 50), (9000, 0, 0)]:
        result = evaluate(
            [dict(elapsed=0, km=i) for i in range(3)],
            [{1: {"visibility": v}} for v in (10, 1500, 1000)],
            1,
            now() - age,
        )
        assert result["coverage"] == coverage and result["exposure"] == exposure


def test_cache_isolation():
    from backend.app.providers import Demo

    provider = Demo()
    shared = provider.routes("Hyderabad", "Vijayawada")
    provider.routes = lambda *_: shared
    first = analyse(plan(), True, provider=provider)
    analyse(plan(delay=1), True, provider=provider)
    assert "windows" not in shared[0]
    assert len(first[0]["windows"]) == 9


@pytest.mark.parametrize("scenario", range(7))
def test_scenarios(scenario):
    a, b = analyse(plan(scenario=scenario), True)
    first = a["windows"][0]
    if scenario == 1:
        assert first["minimum"] == 850
    if scenario == 2:
        assert b["windows"][0]["minimum"] >= 1800
    if scenario == 3:
        assert first["risk"] == "Critical"
    if scenario == 4:
        assert first["missing"] > 0
    assert a["points"][0]["label"] == "Hyderabad"
