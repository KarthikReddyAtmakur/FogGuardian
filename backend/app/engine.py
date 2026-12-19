"""Pure route sampling, forecast matching and deterministic decisions."""

import itertools
import math
import os
from bisect import bisect_left
from copy import deepcopy

from .contracts import Plan, now
from .providers import FIELDS, PLACES, Demo, Live

LEVELS = ["Critical", "High", "Elevated", "Moderate", "Lower fog-related risk"]
LIMITS = (50, 200, 500, 1000)
FRESH = 7200


def classify(value, stale=False):
    if (
        stale
        or type(value) not in (int, float)
        or not math.isfinite(value)
        or value < 0
    ):
        return "Unknown"
    return LEVELS[sum(value >= limit for limit in LIMITS)]


def distance(a, b):
    x, y = map(math.radians, a)
    u, v = map(math.radians, b)
    return 12742 * math.asin(
        math.sqrt(
            math.sin((y - v) / 2) ** 2
            + math.cos(y) * math.cos(v) * math.sin((x - u) / 2) ** 2
        )
    )


def interpolate(axis, values, x):
    i = min(len(axis) - 1, max(1, bisect_left(axis, x)))
    frac = (x - axis[i - 1]) / (axis[i] - axis[i - 1] or 1)
    return values[i - 1] + (values[i] - values[i - 1]) * frac


def sample(route, demo=False, interval=20):
    g = route["geometry"]
    lengths = [0]
    for a, b in itertools.pairwise(g):
        lengths.append(lengths[-1] + distance(a, b))
    if not lengths[-1]:
        raise ValueError("Empty route")
    km = route["km"]
    # Geometry locates samples. The road provider sets total distance and duration.
    durations = [0]
    axis = [0]
    for idx, seconds in route["steps"]:
        if lengths[idx] > axis[-1]:
            axis.append(lengths[idx])
            durations.append(durations[-1] + seconds)
    if axis[-1] != lengths[-1]:
        axis, durations = [0, lengths[-1]], [0, 1]
    count = max(1, min(31, math.ceil(km / max(interval, 10))))
    stops = {i * lengths[-1] / count for i in range(count + 1)}
    if demo:
        stops.update(lengths[i] for i, c in enumerate(g) if c in PLACES.values())
    points = []
    for at in sorted(stops):
        i = max(1, min(len(g) - 1, bisect_left(lengths, at)))
        xy = [
            round(interpolate(lengths[i - 1 : i + 1], pair, at), 6)
            for pair in zip(g[i - 1], g[i])
        ]
        label = next(
            (n for n, c in PLACES.items() if demo and c == xy),
            f"{xy[1]:.3f}°, {xy[0]:.3f}°",
        )
        points.append(
            dict(
                label=label,
                xy=xy,
                index=i,
                km=round(km * at / lengths[-1], 4),
                elapsed=round(
                    route["seconds"] * interpolate(axis, durations, at) / durations[-1]
                ),
            )
        )
    return points


def match(rows, eta):
    # Never fill an absent hour with a favourable value from a distant forecast.
    stamp = min(rows, key=lambda t: abs(t - eta), default=None)
    if stamp is None or abs(stamp - eta) > 1800:
        return {"forecast": None, **dict.fromkeys(FIELDS)}
    return {"forecast": stamp, **rows[stamp]}


def evaluate(points, tables, depart, retrieved, deadline=None):
    readings = []
    affected = unknown = sections = 0
    stale = now() - retrieved > FRESH
    for point, rows in zip(points, tables, strict=True):
        eta = depart + point["elapsed"]
        r = match(rows, eta)
        risk = classify(r.get("visibility"), stale)
        if risk == "Unknown":
            r["visibility"] = None
        readings.append(dict(**r, eta=eta, risk=risk, segment=risk))
    for i, (a, b) in enumerate(itertools.pairwise(readings)):
        length = points[i + 1]["km"] - points[i]["km"]
        pair = [a["risk"], b["risk"]]
        if "Unknown" in pair:
            unknown += length
            a["segment"] = "Unknown"
        else:
            a["segment"] = min(pair, key=LEVELS.index)
            if a["segment"] in LEVELS[:2]:
                affected += length
                sections += 1
    km = points[-1]["km"]
    known = [
        (r["visibility"], i)
        for i, r in enumerate(readings)
        if r["visibility"] is not None
    ]
    minimum, worst = min(known, default=(None, None))
    arrival = readings[-1]["eta"]
    return dict(
        departure=depart,
        arrival=arrival,
        allowed=not deadline or arrival <= deadline,
        minimum=minimum,
        worst=worst,
        risk=classify(minimum),
        exposure=round(100 * affected / km, 2),
        affected=round(affected, 2),
        sections=sections,
        unknown=round(unknown, 2),
        coverage=round(100 * (1 - unknown / km), 2),
        missing=len(points) - len(known),
        readings=readings,
    )


def rank(windows):
    # Only fully covered windows that meet the deadline qualify.
    eligible = [i for i, w in enumerate(windows) if w["allowed"] and not w["missing"]]
    return min(
        eligible,
        key=lambda i: (
            -LEVELS.index(windows[i]["risk"]),
            windows[i]["exposure"],
            windows[i]["departure"],
        ),
        default=None,
    )


def analyse(plan: Plan, demo: bool, change="baseline", existing=None, provider=None):
    service = provider or (Demo(plan.scenario, change) if demo else Live())
    departure = int(plan.departure.timestamp())
    deadline = int(plan.deadline.timestamp()) if plan.deadline else None
    # Never attach times or forecasts to cached geometry shared across sessions.
    routes = deepcopy(existing or service.routes(plan.source, plan.destination))
    for i, r in enumerate(routes):
        points = r.get("points") or sample(r, demo, int(os.getenv("SAMPLE_KM", "20")))
        points[0]["label"] = plan.source
        points[-1]["label"] = plan.destination
        # Sample the full road first. Bound the display-only path stored alongside forecasts.
        if not demo and not existing:
            r["steps"] = []
            g = r["geometry"]
            if len(g) > 9000:
                stride = math.ceil(len(g) / 9000)
                indexes = sorted(
                    set(range(0, len(g), stride))
                    | {len(g) - 1}
                    | {p["index"] for p in points}
                )
                r["geometry"] = [g[k] for k in indexes]
                for p in points:
                    p["index"] = bisect_left(indexes, p["index"])
                r["simplified"] = True
        retrieved, tables = service.forecast(points, departure, i)
        windows = [
            evaluate(points, tables, departure + delay * 60, retrieved, deadline)
            for delay in range(0, plan.delay * 60 + 1, 30)
        ]
        r.update(
            current=match(tables[0], retrieved) if not demo else None,
            points=points,
            retrieved=retrieved,
            windows=windows,
            best=rank(windows),
            horizon=max((max(t, default=0) for t in tables), default=0),
        )
    return routes
