"""One public operation surface, independent of member records and endpoints."""

import os
import uuid
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import Field

from . import budget
from .agent import Chat, chat
from .contracts import CLOUD, SCENARIOS, Input, Plan, now
from .engine import analyse
from .providers import Live


class PublicRequest(Input):
    action: Literal["search", "analyse", "explain", "discard", "scenarios"]
    visitor: str = Field(pattern="^[0-9a-f]{64}$")
    session: str = Field(pattern="^[0-9a-f]{64}$")
    q: str | None = Field(default=None, min_length=3, max_length=160)
    plan: Plan | None = None
    journey: str | None = Field(default=None, pattern="^j[0-9a-f]{32}$")
    consent: bool = False


def run(body, db, mode, address):
    device = budget.digest("guest#" + body.visitor)
    namespace = "temporary#" + budget.digest(body.session)
    action = body.action
    if action == "scenarios":
        return SCENARIOS
    if action in ("explain", "discard"):
        if not body.journey or mode != "live":
            raise HTTPException(400, "Missing live journey.")
        j = db.get(namespace, body.journey)
        if action == "discard":
            db.delete(namespace, body.journey)
            return {"deleted": True}
        if not body.consent:
            raise HTTPException(403, "Confirm sharing forecast values first.")
        budget.take(db, device, "summary", 2)
        budget.take(db, address, "summary", 8)
        return chat(
            j,
            Chat(
                id=j["id"],
                question="Compare departures",
                language=j["plan"]["language"],
                summary=True,
                consent=True,
            ),
        )
    if action == "search":
        if not body.q or mode != "live":
            raise HTTPException(422, "Enter three characters in Live Mode.")
        budget.take(db, address, "lookup", 160)
        budget.take(db, device, "lookup", 45)
        return list(Live.search(body.q))
    plan = body.plan
    demo = mode == "demo"
    if not plan or (not demo and plan.scenario):
        raise HTTPException(422, "Check your journey details.")
    if not demo:
        budget.take(db, device, "analysis", int(os.getenv("GUEST_ANALYSES", "5")))
        budget.take(db, address, "analysis", 20)
        budget.take(db, "shared", "guest-analysis", 60)
    j = dict(
        id="j" + uuid.uuid4().hex,
        demo=demo,
        plan=plan.model_dump(mode="json"),
        routes=analyse(plan, demo),
        route=0,
        status="Planned",
        monitor={"state": "Off", "history": []},
        family=None,
        events=[],
        expires=now() + 1800,
    )
    # Guests keep the full trip in page memory only. Cache a short-lived, redacted
    # snapshot for an optional second tool call without accepting forged forecasts.
    if body.consent and not demo:
        from copy import deepcopy

        snapshot = deepcopy(j)
        snapshot["plan"] = {"language": plan.language, "scenario": 0}
        for r in snapshot["routes"]:
            r.pop("geometry", None)
            for p in r["points"]:
                p.pop("xy", None)
                p["label"] = f"km {p['km']:.1f}"
        db.save(namespace, snapshot)
    return j


def register(api, repo):
    @api.post("/guest")
    def public(body: PublicRequest, request: Request):
        mode = request.headers.get("x-mode")
        if mode not in ("live", "demo") or request.headers.get("authorization"):
            raise HTTPException(403, "Choose a guest session.")
        if CLOUD:
            if request.headers.get("origin") != os.environ["ORIGIN"]:
                raise HTTPException(403, "Invalid origin.")
            address = budget.network(repo(), request.scope.get("aws.event", {}))
        else:
            address = "loopback"
            if (
                os.getenv("DEMO_ONLY")
                and mode == "live"
                and body.action in ("analyse", "search")
            ):
                raise HTTPException(
                    503, "Live providers unavailable. Explore the demo."
                )
        budget.take(repo(), address, "minute", 60, 60)
        return run(body, repo(), mode, address)
