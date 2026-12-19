"""Account metadata lives in a separate namespace keyed by the verified subject."""

import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from .budget import read
from .contracts import Input, now


class Preferences(Input):
    name: str = Field(min_length=1, max_length=70)
    language: Literal["en", "hi", "te"]


class Favourite(Input):
    journey: str = Field(pattern=r"^j[0-9]+-[0-9a-f]{32}$")


def register(api, user, repo, journey):
    def partition(owner):
        return "account#" + owner.split("#", 1)[1]

    @api.get("/profile")
    def profile(owner=user):
        return read(repo(), partition(owner), "profile") or {}

    @api.patch("/profile")
    def update(prefs: Preferences, owner=user):
        doc = profile(owner) or {"id": "profile", "created": now()}
        doc.update(**prefs.model_dump(), expires=now() + 365 * 86400)
        repo().save(partition(owner), doc)
        return doc

    @api.get("/favourites")
    def favourites(owner=user):
        return [j for j in repo().items(partition(owner)) if j["id"].startswith("f-")]

    @api.post("/favourites", status_code=201)
    def add(body: Favourite, owner=user):
        if not owner.startswith("live#"):
            raise HTTPException(422, "Save a live route in your favourites.")
        j = journey(owner, body.journey)
        plan = {k: j["plan"][k] for k in ("source", "destination", "delay", "vehicle")}
        rows = favourites(owner)
        for row in rows:
            if row["plan"] == plan:
                return row
        if len(rows) >= 30:
            raise HTTPException(409, "Remove a favourite before saving another.")
        doc = dict(id="f-" + uuid.uuid4().hex, plan=plan, expires=now() + 365 * 86400)
        repo().save(partition(owner), doc)
        return doc

    @api.delete("/favourites/{key}")
    def remove(key: str, owner=user):
        if not key.startswith("f-"):
            raise HTTPException(404, "Unknown favourite.")
        repo().delete(partition(owner), key)
        return {"deleted": True}
