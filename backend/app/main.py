"""HTTP boundary. Local sessions are separate from API Gateway Cognito identities."""

import asyncio
import hashlib
import logging
import os
import re
import secrets
import uuid
from contextlib import asynccontextmanager

from cachetools import TTLCache
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from mangum import Mangum
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import accounts, budget, guest
from .contracts import AI, CLOUD, MODEL, SCENARIOS, Plan, now
from .contracts import secrets as keys
from .engine import FRESH, analyse
from .monitor import schedule_open
from .providers import Demo, Live
from .repository import connect
from .workflows import register

db = connect()
log = logging.getLogger("fogguardian")
limits = TTLCache(2048, 60)


@asynccontextmanager
async def lifespan(app):
    async def worker():
        from .monitor import tick

        while True:
            await asyncio.sleep(5)
            try:
                await asyncio.to_thread(tick, db)
            except Exception:
                log.warning("Monitoring cycle failed")

    job = asyncio.create_task(worker()) if not CLOUD else None
    yield
    if job:
        job.cancel()


app = FastAPI(
    title="FogGuardian",
    version="1.0",
    lifespan=lifespan,
    docs_url=None if CLOUD else "/docs",
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
FRONTEND = os.getenv("FG_FRONTEND_ORIGIN", "http://127.0.0.1:5500")
ORIGINS = [FRONTEND, FRONTEND.replace("127.0.0.1", "localhost")]
if not CLOUD:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Mode"],
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )


@app.options("/api/v1/{path:path}", include_in_schema=False)
def preflight(request: Request):
    # Gateway's explicit OPTIONS route invokes Lambda without a bearer token.
    # Only return transport metadata. A separate guest POST is the only public business method.
    origin = os.getenv("ORIGIN") if CLOUD else None
    method = request.headers.get("access-control-request-method", "")
    allowed = {"GET", "POST", "PATCH", "DELETE"}
    fields = {
        s.strip().lower()
        for s in request.headers.get("access-control-request-headers", "").split(",")
        if s.strip()
    }
    if (
        not origin
        or request.headers.get("origin") != origin
        or method not in allowed
        or not fields.issubset({"authorization", "content-type", "x-mode"})
    ):
        return Response(status_code=403)
    return Response(
        status_code=204,
        headers={
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Headers": "authorization,content-type,x-mode",
            "Access-Control-Allow-Methods": "GET,POST,PATCH,DELETE,OPTIONS",
            "Vary": "Origin",
        },
    )


def error(status, message):
    return JSONResponse({"detail": message}, status_code=status)


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    err = exc.errors()[0]
    return error(422, str(err["loc"][-1]) + ": " + err["msg"][:120])


@app.middleware("http")
async def protect(request: Request, call_next):
    budget.store.set(db if CLOUD else None)
    cid = uuid.uuid4().hex
    h = request.headers
    cookie = request.cookies.get("fg", "")
    fresh = not re.fullmatch("[a-f0-9]{64}", cookie)
    if fresh:
        cookie = secrets.token_hex(32)
    request.state.identity = hashlib.sha256(cookie.encode()).hexdigest()
    try:
        if request.url.path.startswith("/api/") and (
            not h.get("content-length", "0").isdigit()
            or int(h.get("content-length", 0)) > 8192
            or h.get("transfer-encoding")
            or len(await request.body()) > 8192
        ):
            res = error(413, "Request too large.")
        elif (
            not CLOUD
            and h.get("origin")
            and h["origin"] not in (*ORIGINS, str(request.base_url).rstrip("/"))
        ):
            res = error(403, "Invalid origin.")
        else:
            res = await call_next(request)
    except Exception as exc:
        log.error("Request failed %s %s", cid, type(exc).__name__)
        res = error(503, "Service unavailable. Please retry later.")
    if fresh and not CLOUD and request.method != "OPTIONS":
        res.set_cookie("fg", cookie, httponly=True, samesite="strict", max_age=2592000)
    res.headers.update(
        {
            "X-Request-ID": cid,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Cache-Control": "no-store"
            if request.url.path.startswith("/api/")
            else "no-cache",
        }
    )
    if request.url.path != "/docs":
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
    return res


def session(req: Request):
    mode = req.headers.get("X-Mode", "live")
    if mode not in ("live", "demo"):
        raise HTTPException(400, "Unknown mode.")
    if CLOUD:
        claims = (
            req.scope.get("aws.event", {})
            .get("requestContext", {})
            .get("authorizer", {})
            .get("jwt", {})
            .get("claims", {})
        )
        if (
            not claims.get("sub")
            or claims.get("token_use") != "access"
            or claims.get("client_id") != os.environ["CLIENT_ID"]
            or int(claims.get("exp", 0)) <= now()
        ):
            raise HTTPException(401, "Sign in again.")
        uid = claims["sub"]
        budget.member(db, uid, req.url.path, req.method, mode)
    else:
        if (
            mode == "live"
            and os.getenv("DEMO_ONLY")
            and (req.url.path.endswith("/analyse") or req.url.path.endswith("/search"))
        ):
            raise HTTPException(
                503,
                "Live services are unavailable on this server. You can explore the simulated demo.",
            )
        uid = req.state.identity
        if req.method != "GET" and "x-mode" not in req.headers:
            raise HTTPException(403, "Missing mode header.")
    group = "chat" if req.url.path.endswith("/chat") else "api"
    key = (uid, group)
    limits[key] = limits.get(key, 0) + 1
    if limits[key] > (6 if group == "chat" else 120):
        raise HTTPException(429, "Please wait a minute.")
    return mode + "#" + uid


User = Depends(session)
api = APIRouter(prefix="/api/v1")


@api.get("/health")
def health() -> dict:
    return {"status": "ok"}


@api.get("/config")
def config() -> dict:
    return dict(
        cloud=CLOUD,
        scheduler=schedule_open(),
        interval=int(os.getenv("INTERVAL", "15")),
        live=CLOUD or bool(keys().get("ORS_API_KEY")),
        ai=AI,
        model=MODEL if AI == "gemini" else None,
        configured=CLOUD or bool(keys().get("GEMINI_API_KEY")),
        email=bool(os.getenv("TOPIC") and os.getenv("EMAIL_OWNER")),
    )


def demo_only(owner):
    if not owner.startswith("demo#"):
        raise HTTPException(404, "Simulation unavailable in Live Mode.")


@api.get("/demo/scenarios")
def scenarios(owner=User) -> list:
    demo_only(owner)
    return SCENARIOS


@api.get("/locations/search")
def search(q: str = Query(min_length=2, max_length=160), owner=User) -> list:
    return list((Demo() if owner.startswith("demo#") else Live()).search(q))


def expire_snapshot(j):
    # Mask historical readings before presenting a saved Live analysis as current.
    if j["demo"]:
        return j
    for route in j["routes"]:
        if now() - route["retrieved"] <= FRESH:
            continue
        route["best"] = None
        for w in route["windows"]:
            w.update(
                risk="Unknown",
                minimum=None,
                worst=None,
                coverage=0,
                unknown=route["km"],
                affected=0,
                exposure=0,
                sections=0,
                missing=len(w["readings"]),
            )
            for a in w["readings"]:
                a.update(visibility=None, risk="Unknown", segment="Unknown")
    return j


def summary(j):
    expire_snapshot(j)
    r = j["routes"][j["route"]]
    w = r["windows"][0]
    return {
        **{
            k: j[k]
            for k in ("id", "plan", "status", "monitor", "family", "route", "demo")
        },
        "risk": w["risk"],
        "minimum": w["minimum"],
        "arrival": w["arrival"],
        "recommended": r["windows"][r["best"]]["departure"]
        if r["best"] is not None
        else None,
    }


@api.post("/journeys/analyse", status_code=201)
def create(plan: Plan, owner=User) -> dict:
    demo = owner.startswith("demo#")
    if not demo and plan.scenario:
        raise HTTPException(422, "Scenario unavailable in Live Mode.")
    if len(db.items(owner)) >= 50:
        raise HTTPException(409, "History full. Delete a previous journey.")
    j = dict(
        id=f"j{now()}-{uuid.uuid4().hex}",
        demo=demo,
        plan=plan.model_dump(mode="json"),
        routes=analyse(plan, demo),
        route=0,
        status="Planned",
        monitor={"state": "Off", "history": []},
        family=None,
        events=[],
        expires=now() + 2592000,
    )
    db.save(owner, j)
    return j


@api.get("/journeys")
def history(owner=User) -> list:
    return [summary(j) for j in db.items(owner) if j["id"].startswith("j")]


def journey(owner, id):
    if not id.startswith("j"):
        raise HTTPException(404, "Unknown journey.")
    return db.get(owner, id)


@api.get("/journeys/{id}")
def detail(id: str, owner=User) -> dict:
    return expire_snapshot(journey(owner, id))


@api.delete("/journeys/{id}")
def delete(id: str, owner=User) -> dict:
    journey(owner, id)
    db.delete(owner, id)
    return {"deleted": True}


@api.post("/journeys/{id}/compare-routes")
def routes(id: str, owner=User) -> list:
    return expire_snapshot(journey(owner, id))["routes"]


@api.post("/journeys/{id}/compare-departures")
def windows(id: str, owner=User) -> list:
    j = journey(owner, id)
    return expire_snapshot(j)["routes"][j["route"]]["windows"]


@api.post("/journeys/{id}/select")
def select(id: str, route: int, owner=User) -> dict:
    j = journey(owner, id)
    if (
        j["monitor"]["state"] != "Off"
        or j["family"]
        or route not in range(len(j["routes"]))
    ):
        raise HTTPException(409, "Stop monitoring and check-ins to change routes.")
    j["route"] = route
    db.save(owner, j)
    return expire_snapshot(j)


register(api, User, journey, demo_only, lambda: db)
accounts.register(api, User, lambda: db, journey)
guest.register(api, lambda: db)
app.include_router(api)

handler = Mangum(app, lifespan="off")
