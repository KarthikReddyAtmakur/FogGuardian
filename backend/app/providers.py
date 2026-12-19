"""External requests stay on fixed HTTPS origins. Coordinates here use [longitude, latitude]."""

import math
import os
import threading
import time
from datetime import datetime

import httpx
from cachetools import TTLCache, cached
from fastapi import HTTPException

from .budget import external
from .contracts import IST, now, secrets

BASE = "https://api.heigit.org/openrouteservice/v2"
GEO = "https://api.heigit.org/pelias/v1/search"
WEATHER = "https://api.open-meteo.com/v1/forecast"
FIELDS = [
    "visibility",
    "temperature_2m",
    "relative_humidity_2m",
    "dew_point_2m",
    "precipitation",
    "weather_code",
    "wind_speed_10m",
    "wind_gusts_10m",
]
LOCK = threading.RLock()
LABELS = TTLCache(512, 1800)


def request(url, **kwargs):
    headers = {}
    if url not in (BASE + "/directions/driving-car/geojson", GEO, WEATHER):
        raise ValueError("Unsupported provider")
    if url != WEATHER:
        if os.getenv("ORS_BASE_URL", BASE) != BASE or not secrets().get("ORS_API_KEY"):
            raise HTTPException(503, "Routing is not configured. Try Demo Mode.")
        headers["Authorization"] = secrets()["ORS_API_KEY"]
    provider = (
        "Weather"
        if url == WEATHER
        else "Location search"
        if url == GEO
        else "Road routing"
    )
    for attempt in range(2):
        external(
            "weather" if url == WEATHER else "search" if url == GEO else "directions"
        )
        try:
            res = httpx.request(
                "POST" if "json" in kwargs else "GET",
                url,
                headers=headers,
                timeout=httpx.Timeout(6, connect=3),
                follow_redirects=False,
                **kwargs,
            )
            if res.status_code == 429:
                raise HTTPException(
                    429,
                    provider
                    + " has reached its request limit. Wait a minute before retrying.",
                )
            if res.status_code in (401, 403):
                raise HTTPException(
                    503,
                    provider
                    + " access is unavailable. The service operator should check credentials and plan eligibility.",
                )
            if res.status_code in (400, 404, 413, 422):
                raise HTTPException(
                    422,
                    provider
                    + " could not serve this request. Check your locations, trip length and dates.",
                )
            if res.status_code >= 500 and not attempt:
                time.sleep(0.35)
                continue
            res.raise_for_status()
            return res.json()
        except (httpx.ConnectError, httpx.TimeoutException):
            if attempt:
                raise HTTPException(
                    504, provider + " did not respond. Please try again."
                ) from None
            time.sleep(0.35)
        except (httpx.HTTPError, ValueError):
            raise HTTPException(
                502, provider + " returned an unreadable response. Please retry."
            ) from None


def coord(pair):
    x, y = map(float, pair[:2])
    if not (-180 <= x <= 180 and -90 <= y <= 90):
        raise ValueError
    return [round(x, 6), round(y, 6)]


class Live:
    @staticmethod
    @cached(TTLCache(128, 1800), lock=LOCK)
    def search(text):
        data = request(GEO, params={"text": text, "size": 5, "boundary.country": "IN"})
        choices = {}
        for feature in data.get("features", []):
            props = feature.get("properties", {})
            if (
                props.get("country_a") not in (None, "IND", "IN")
                or props.get("country", "India").casefold() != "india"
            ):
                continue
            try:
                xy = coord(feature["geometry"]["coordinates"])
            except (KeyError, ValueError, TypeError):
                continue
            if not (67.9 <= xy[0] <= 97.5 and 6.5 <= xy[1] <= 37.2):
                continue
            parts = [
                props.get("name") or props.get("label"),
                props.get("locality"),
                props.get("county"),
                props.get("region"),
            ]
            if not parts[0]:
                continue
            label = ", ".join(
                dict.fromkeys(
                    v.strip() for v in parts if isinstance(v, str) and v.strip()
                )
            )
            if len(label) > 160:
                label = props.get("label", label)[:160]
            if label in choices and choices[label] != xy:
                label = f"{label[:130]} ({xy[1]:.4f}, {xy[0]:.4f})"
            choices[label] = xy

        with LOCK:
            LABELS.update(choices)
        return choices

    @classmethod
    def resolve(cls, text):
        with LOCK:
            if text in LABELS:
                return LABELS[text]
        results = cls.search(text)
        for label, location in results.items():
            if label.casefold() == text.casefold():
                return location
        if not results:
            raise HTTPException(
                422,
                "No Indian location matched. Add a district, state or postcode and try again.",
            )
        if len(results) != 1:
            raise HTTPException(
                422, "Select a matching location suggestion for each city in India."
            )
        label = next(iter(results))
        if text.casefold() not in label.casefold():
            raise HTTPException(
                422, "Choose a location from the suggestions to confirm the match."
            )
        return results[label]

    @staticmethod
    @cached(TTLCache(32, 1800), lock=LOCK)
    def routes(source, destination):
        a, b = Live.resolve(source), Live.resolve(destination)
        if a == b:
            raise HTTPException(422, "These locations resolve to the same point.")
        payload = {"coordinates": [a, b], "instructions": True}
        if math.dist(a, b) < 0.55:
            payload["alternative_routes"] = {"target_count": 2}
        try:
            data = request(BASE + "/directions/driving-car/geojson", json=payload)
        except HTTPException as exc:
            if exc.status_code != 422 or "alternative_routes" not in payload:
                raise
            del payload["alternative_routes"]
            data = request(BASE + "/directions/driving-car/geojson", json=payload)
        routes = []
        for i, f in enumerate(data["features"][:2]):
            props = f["properties"]
            geometry = [coord(p) for p in f["geometry"]["coordinates"]]
            summary = props["summary"]
            km = summary["distance"] / 1000
            if (
                not 0 < km <= 5000
                or not 0 < summary["duration"] <= 345600
                or not 2 <= len(geometry) <= 150000
            ):
                raise HTTPException(
                    422, "Choose a shorter road route, up to 5,000 km and four days."
                )
            steps = [
                [s["way_points"][1], s["duration"]]
                for s in props["segments"][0].get("steps", [])
                if s["duration"] > 0
            ]
            routes.append(
                dict(
                    name=f"Route {i + 1}",
                    geometry=geometry,
                    km=km,
                    seconds=round(summary["duration"]),
                    steps=steps,
                )
            )
        if not routes:
            raise HTTPException(422, "No driving route found.")
        return routes

    @staticmethod
    def forecast(points, departure, route):
        return hourly(tuple(tuple(p["xy"]) for p in points), departure // 86400)


@cached(TTLCache(24, 600), lock=LOCK)
def hourly(coords, day):
    data = request(
        WEATHER,
        params={
            "latitude": ",".join(str(y) for x, y in coords),
            "longitude": ",".join(str(x) for x, y in coords),
            "hourly": ",".join(FIELDS),
            "timezone": "GMT",
            "timeformat": "unixtime",
            "forecast_days": 8,
            "past_days": 1,
        },
    )
    if isinstance(data, dict):
        data = [data]
    if len(data) != len(coords):
        raise HTTPException(502, "Incomplete weather batch.")
    tables = []
    for d in data:
        h = d.get("hourly", {})
        times = h.get("time", [])
        rows = {}
        for i, t in enumerate(times):
            row = {}
            for k in FIELDS:
                values = h.get(k) or []
                v = values[i] if i < len(values) else None
                row[k] = v if type(v) in (float, int) and math.isfinite(v) else None
            rows[t] = row
        tables.append(rows)
    return now(), tables


# Schematic control points and nominal road distances for a repeatable teaching example.
PLACES = {
    "Hyderabad": [78.487, 17.385],
    "Choutuppal": [78.898, 17.252],
    "Narketpally": [79.197, 17.208],
    "Suryapet": [79.62, 17.14],
    "Kodad": [79.967, 16.998],
    "Vijayawada": [80.648, 16.506],
}
PATH = [
    [78.487, 17.385],
    [78.55, 17.342],
    [78.639, 17.32],
    [78.75, 17.329],
    [78.898, 17.252],
    [79.01, 17.28],
    [79.197, 17.208],
    [79.31, 17.201],
    [79.45, 17.154],
    [79.62, 17.14],
    [79.73, 17.074],
    [79.86, 17.063],
    [79.967, 16.998],
    [80.08, 16.876],
    [80.27, 16.771],
    [80.369, 16.659],
    [80.54, 16.588],
    [80.648, 16.506],
]


class Demo:
    def __init__(self, scenario=0, change="baseline"):
        self.scenario = scenario
        self.change = change

    def search(self, text):
        return {k: v for k, v in PLACES.items() if text.casefold() in k.casefold()}

    def routes(self, source, destination):
        if {source, destination} != {"Hyderabad", "Vijayawada"}:
            raise HTTPException(
                422,
                "Demo covers Hyderabad and Vijayawada in either direction. Switch to Live for other cities.",
            )
        alt = (
            PATH[:4]
            + [
                [78.97, 17.39],
                [79.13, 17.446],
                [79.34, 17.37],
                [79.51, 17.31],
                [79.73, 17.25],
                [79.90, 17.095],
            ]
            + PATH[12:]
        )
        return [
            dict(
                name=n,
                geometry=g if source == "Hyderabad" else g[::-1],
                km=k,
                seconds=t,
                steps=[],
            )
            for n, g, k, t in [
                ("Main road", PATH, 275, 16200),
                ("Northern detour", alt, 308, 18720),
            ]
        ]

    def forecast(self, points, departure, route):
        tables = []
        for p in points:
            rows = {}
            x = p["km"] / points[-1]["km"]
            base = (
                [1200, 600, 80, 150, 450, 1500]
                if not route
                else [1200, 720, 320, 530, 600, 1500]
            )[round(x * 5)]
            if not route and p["label"] in PLACES:
                base = [1200, 600, 80, 150, 450, 1500][list(PLACES).index(p["label"])]
            for delay in range(0, 361, 30):
                t = departure + p["elapsed"] + delay * 60
                # Evaluate the local clock relative to the typical passage time through this section.
                dt = datetime.fromtimestamp(t, IST)
                hour = (
                    dt.hour
                    + dt.minute / 60
                    + dt.second / 3600
                    - round(x * (5.2 if route else 4.5), 2)
                    + 0.01
                ) % 24
                floor = (
                    [80, 110, 150, 240, 350, 520, 800, 960, 1500][
                        min(8, max(0, int((hour - 5) * 2)))
                    ]
                    if hour < 19
                    else 300
                )
                v = max(floor, base)
                if self.scenario == 1:
                    v = max(850, v)
                if self.scenario == 2 and route:
                    v = max(v, 1800)
                if self.scenario == 3 and 0.3 < x < 0.7:
                    v = 35
                if self.change == "improve":
                    v = max(2100, v)
                if self.change == "worsen" and 0.25 < x < 0.7:
                    v = 25
                if self.scenario == 4 and 0.3 < x < 0.6:
                    v = None
                rows[t] = dict(
                    zip(
                        FIELDS,
                        [
                            v,
                            round(12 + x * 6, 1),
                            round(98 - x * 12),
                            11,
                            0,
                            45 if v and v < 1000 else 2,
                            8,
                            16,
                        ],
                    )
                )
            tables.append(rows)
        return now(), tables
