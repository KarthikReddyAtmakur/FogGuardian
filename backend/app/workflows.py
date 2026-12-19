"""Workflow routes use the same request-scoped owner as journey analysis."""

import uuid

from fastapi import HTTPException

from . import monitor as m
from .agent import Chat, chat
from .contracts import now


def register(api, User, journey, demo_only, repo):
    @api.post("/assistant/chat")
    def ask(body: Chat, owner=User) -> dict:
        j = journey(owner, body.id)
        if not j["demo"] and not body.fallback and not body.consent:
            raise HTTPException(422, "Confirm sharing first.")
        if sum(map(len, body.history)) > 1800:
            raise HTTPException(422, "Reset the conversation.")
        return chat(j, body)

    @api.get("/journeys/{id}/monitor")
    def monitor(id: str, owner=User) -> dict:
        return journey(owner, id)["monitor"]

    @api.post("/journeys/{id}/monitor")
    def change(id: str, body: m.Command, owner=User) -> dict:
        j = journey(owner, id)
        m.command(j, body, owner)
        m.save(repo(), owner, j)
        return j

    @api.delete("/journeys/{id}/monitor")
    def stop(id: str, owner=User) -> dict:
        return change(id, m.Command(action="cancel"), owner)

    @api.post("/demo/simulate-weather-change")
    def simulate(body: m.Simulation, owner=User) -> dict:
        demo_only(owner)
        j = journey(owner, body.id)
        if body.change == "missed":
            m.reminder(j, True)
        else:
            m.refresh(j, body.change)
        m.save(repo(), owner, j)
        return j

    @api.post("/journeys/{id}/check-in")
    def check(id: str, body: m.Check, owner=User) -> dict:
        j = journey(owner, id)
        m.checkin(repo(), owner, j, body)
        m.save(repo(), owner, j)
        return j

    @api.get("/contacts")
    def contacts(owner=User) -> list:
        demo_only(owner)
        return [a for a in repo().items(owner) if a["id"].startswith("c")]

    @api.post("/contacts")
    def add(body: m.Contact, owner=User) -> dict:
        demo_only(owner)
        if not body.consent or len(contacts(owner)) >= 10:
            raise HTTPException(422, "Check consent and the ten-contact limit.")
        c = dict(
            id="c" + uuid.uuid4().hex, expires=now() + 2592000, **body.model_dump()
        )
        repo().save(owner, c)
        return c

    @api.delete("/contacts/{id}")
    def remove(id: str, owner=User) -> dict:
        demo_only(owner)
        if not id.startswith("c"):
            raise HTTPException(404, "Contact not found.")
        if any(
            (j.get("family") or {}).get("contact") == id for j in repo().items(owner)
        ):
            raise HTTPException(409, "Disable linked check-ins first.")
        repo().delete(owner, id)
        return {"deleted": True}

    @api.get("/notifications")
    def notifications(owner=User) -> list:
        return sorted(
            [e for j in repo().items(owner) for e in j.get("events", [])],
            key=lambda e: -e["time"],
        )

    @api.patch("/notifications/{id}")
    def read(id: str, owner=User) -> dict:
        for j in repo().items(owner):
            for event in j.get("events", []):
                if event["id"] == id:
                    event["read"] = now()
                    repo().save(owner, j)
                    return event
        raise HTTPException(404, "No matching alert.")
