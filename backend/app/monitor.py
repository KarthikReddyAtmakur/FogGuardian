"""One due-time queue for both scheduler events and the local background worker."""

import logging
import os
import uuid
from datetime import UTC, datetime
from typing import Literal

from aws_lambda_powertools import Metrics
from aws_lambda_powertools.metrics import MetricUnit
from fastapi import HTTPException
from pydantic import AwareDatetime, Field

from .contracts import CLOUD, Input, Plan, now
from .engine import analyse
from .repository import connect

metrics = Metrics(namespace="FogGuardian", service="monitor")


class Command(Input):
    action: Literal["start", "pause", "resume", "cancel", "refresh"]
    consent: bool = False
    email: bool = False


class Simulation(Input):
    id: str
    change: Literal["improve", "worsen", "check", "missed"]


class Contact(Input):
    name: str = Field(min_length=1, max_length=50)
    consent: bool


class Check(Input):
    action: Literal["enable", "depart", "arrive", "update", "cancel", "disable"]
    contact: str | None = None
    eta: AwareDatetime | None = None
    consent: bool = False


def current(j):
    r = j["routes"][j["route"]]
    w = r["windows"][0]
    return dict(
        risk=w["risk"],
        minimum=w["minimum"],
        best=r["best"],
        arrival=w["arrival"],
        missing=w["missing"],
    )


class SNS:
    def publish(self, event):
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "sns", config=Config(retries={"max_attempts": 0}, read_timeout=4)
        )
        result = client.publish(
            TopicArn=os.environ["TOPIC"],
            Subject="FogGuardian journey update",
            Message=f"{event['type']} · {event['journey'][-6:]}\n{event['message']}\n{datetime.fromtimestamp(event['time'], UTC)}\n"
            + os.getenv("ORIGIN", "")
            + "/#notifications",
        )
        return "Published" if result.get("MessageId") else "Failed"


def notify(j, kind, message):
    stamp = now()
    cooldown = 30 if j["demo"] else 1800
    if any(e["type"] == kind and stamp - e["time"] < cooldown for e in j["events"]):
        return
    publish = (
        "Simulated"
        if j["demo"]
        else "Requested"
        if j["monitor"].get("email")
        else "Inbox"
    )
    j["events"].insert(
        0,
        dict(
            id=uuid.uuid4().hex,
            journey=j["id"],
            time=stamp,
            type=kind,
            message=message,
            publish=publish,
            read=None,
        ),
    )
    j["events"] = j["events"][:40]


def save(db, owner, j):
    m = j["monitor"]
    due = []
    if m["state"] in ["Active", "Paused"]:
        due.append(current(j)["arrival"])
        if m["state"] == "Active":
            due.append(m["next"])
    f = j["family"]
    if f and f["stage"] < 3 and f["departed"]:
        due.append(
            f["eta"] + (f["stage"] + 1) * int(os.getenv("REMINDER_SECONDS", "900"))
        )
    j["due"] = min(due, default=None)
    pending = [e for e in j["events"] if e["publish"] == "Requested"]
    # Conditional write wins before any external side effect. Never retry an ambiguous publish.
    for e in pending:
        e["publish"] = "Pending confirmation"
    db.save(owner, j)
    for e in pending:
        try:
            e["publish"] = (
                SNS().publish(e)
                if CLOUD and owner == "live#" + os.getenv("EMAIL_OWNER", "")
                else "Failed"
            )
        except Exception:
            e["publish"] = "Failed"
    if pending:
        db.save(owner, j)


def interval(j):
    return 60 if j["demo"] else 60 * int(os.getenv("INTERVAL", "15"))


def refresh(j, change=None):
    m = j["monitor"]
    old = current(j)
    if change in ("worsen", "improve"):
        j["change"] = change
    plan = Plan.model_construct(
        **{
            **j["plan"],
            "departure": datetime.fromisoformat(j["plan"]["departure"]),
            "deadline": datetime.fromisoformat(j["plan"]["deadline"])
            if j["plan"]["deadline"]
            else None,
        }
    )
    j["routes"] = analyse(plan, j["demo"], j.get("change", "baseline"), j["routes"])
    new = current(j)
    m.update(previous=old, last=now(), failures=0, error=None)
    m["history"] = ([dict(time=now(), **new)] + m["history"])[:20]
    if m["state"] != "Active":
        return
    m["next"] = now() + interval(j)
    if new["missing"] or old["missing"]:
        if new["missing"] != old["missing"]:
            notify(j, "Coverage change", "Review missing forecast sections.")
    elif new["risk"] != old["risk"] or abs(new["minimum"] - old["minimum"]) >= 250:
        kind = "Improvement" if new["minimum"] > old["minimum"] else "Deterioration"
        notify(
            j,
            kind,
            f"Visibility {old['minimum']} → {new['minimum']} m. Review the updated forecast.",
        )
    if old["best"] != new["best"]:
        notify(
            j, "Departure change", "Compare the updated time windows before leaving."
        )


def schedule_open():
    """Ignore delayed scheduler deliveries after the authorised trial window."""
    if not CLOUD:
        return True
    if os.getenv("SCHEDULE_STATE") != "ENABLED":
        return False
    try:
        end = datetime.strptime(os.environ["SCHEDULE_END"], "%Y-%m-%dT%H:%M:%SZ")
    except (KeyError, ValueError):
        return False
    return 0 < end.replace(tzinfo=UTC).timestamp() - now() <= 86400


def command(j, c, owner):
    m = j["monitor"]
    if c.action == "cancel":
        m.update(state="Off", email=False, next=None)
        return
    if j["status"] in ("Arrived", "Cancelled") or current(j)["arrival"] <= now():
        raise HTTPException(409, "Journey ended.")
    if c.action == "refresh":
        if m.get("last", 0) > now() - 30 and not j["demo"]:
            raise HTTPException(429, "Wait before refreshing again.")
        return refresh(j)
    if c.action in ("start", "resume") and not schedule_open():
        raise HTTPException(503, "The cloud schedule is disabled.")
    if c.action == "pause" and m["state"] == "Active":
        m.update(state="Paused", next=None)
        return
    if c.action == "resume" and m["state"] == "Paused":
        m.update(state="Active", next=now() + interval(j), failures=0)
        return
    if c.action != "start" or not c.consent:
        raise HTTPException(422, "Confirm monitoring and notifications.")
    if c.email and (
        not CLOUD
        or not os.getenv("TOPIC")
        or owner != "live#" + os.getenv("EMAIL_OWNER", "")
    ):
        raise HTTPException(403, "No approved email subscription.")
    if m["state"] == "Active":
        return
    m.update(state="Active", next=now() + interval(j), email=c.email, failures=0)
    notify(
        j,
        "Monitoring enabled",
        "Review updates in your inbox. Stop monitoring at any time.",
    )


def checkin(db, owner, j, c):
    if not j["demo"]:
        raise HTTPException(403, "Family contacts are simulated only.")
    if j["status"] in ("Arrived", "Cancelled"):
        raise HTTPException(409, "Journey ended.")
    f = j["family"]
    if c.action in ("enable", "update"):
        if (
            not c.consent
            or not c.contact
            or not c.contact.startswith("c")
            or not db.get(owner, c.contact)["consent"]
        ):
            raise HTTPException(422, "Contact permission required.")
        eta = int(c.eta.timestamp()) if c.eta else current(j)["arrival"]
        if not now() < eta < now() + 8 * 86400:
            raise HTTPException(422, "Choose a future arrival within eight days.")
        j["family"] = dict(
            contact=c.contact, eta=eta, stage=0, departed=bool(f and f["departed"])
        )
    elif not f:
        raise HTTPException(409, "Enable check-ins first.")
    elif c.action == "depart":
        f["departed"] = True
        j["status"] = "In transit"
    elif c.action == "disable":
        j["family"] = None
    else:
        j.update(status="Arrived" if c.action == "arrive" else "Cancelled", family=None)
        command(j, Command(action="cancel"), owner)


def reminder(j, simulate=False):
    f = j["family"]
    if not f or not f["departed"]:
        if simulate:
            raise HTTPException(422, "Enable check-ins and confirm departure first.")
        return
    step = int(os.getenv("REMINDER_SECONDS", "900"))
    stage = 3 if simulate else min(3, (now() - f["eta"]) // step)
    if stage <= f["stage"]:
        return
    f["stage"] = stage
    if stage == 3:
        notify(
            j,
            "Missed check-in",
            "Simulated contact alert. Arrival unconfirmed. This does not establish an accident.",
        )
    else:
        notify(
            j, "Arrival reminder " + str(stage), "Confirm arrival when safely stopped."
        )


def tick(db):
    checked = 0
    for owner, j in db.due(now()):
        m = j["monitor"]
        if m["state"] in ("Active", "Paused") and current(j)["arrival"] <= now():
            m.update(state="Expired", next=None)
            notify(
                j, "Monitoring expired", "Scheduled arrival passed. Replan if needed."
            )
        elif m["state"] == "Active" and m["next"] <= now():
            try:
                refresh(j)
            except Exception:
                count = m.get("failures", 0) + 1
                m.update(
                    failures=count,
                    error="Refresh failed. Previous readings retained.",
                    next=now() + interval(j) * 2 ** min(count, 3),
                )
                if count >= 3:
                    m.update(state="Paused", next=None)
                    notify(
                        j,
                        "Monitoring paused",
                        "Three refresh failures. Check provider status and resume.",
                    )
        reminder(j)
        try:
            save(db, owner, j)
            checked += 1
        except HTTPException:
            logging.info("Concurrent update skipped")
    return checked


@metrics.log_metrics
def scheduled(event, context):
    count = tick(connect()) if schedule_open() else 0
    metrics.add_metric(name="QueueProcessed", unit=MetricUnit.Count, value=count)
    return {"processed": count}
