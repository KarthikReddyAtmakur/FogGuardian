"""Fail-closed counters using conditional PutItem, including across cold starts."""

import hashlib
import ipaddress
import os
import secrets
from contextvars import ContextVar

from fastapi import HTTPException

from .contracts import now

# The signed Gateway event supplies the address. No raw addresses go into records.
store = ContextVar("budget_store", default=None)
PROVIDERS = {"search": 320, "directions": 100, "weather": 120, "gemini": 36}


def read(db, owner, key):
    try:
        return db.get(owner, key)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        return None


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def network(db, event):
    try:
        ip = ipaddress.ip_address(event["requestContext"]["http"]["sourceIp"])
    except (KeyError, ValueError):
        raise HTTPException(403, "Unable to verify the request network.") from None
    group = str(
        ip if ip.version == 4 else ipaddress.ip_network(f"{ip}/64", strict=False)
    )
    day = now() // 86400
    key = str(day)
    salt = read(db, "quota#salt", key)
    if not salt:
        salt = dict(id=key, value=secrets.token_hex(32), expires=(day + 2) * 86400)
        try:
            db.save("quota#salt", salt)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            salt = db.get("quota#salt", key)
    return digest(salt["value"] + group)


def take(db, actor, category, maximum, seconds=86400):
    bucket = now() // seconds
    owner = "quota#" + actor
    key = f"{category}-{bucket}"
    for _ in range(4):
        row = read(db, owner, key) or dict(
            id=key, count=0, expires=(bucket + 1) * seconds + 3600
        )
        if row["count"] >= maximum:
            when = "in a minute" if seconds == 60 else "after midnight UTC"
            raise HTTPException(
                429,
                f"Usage limit reached. Try again {when} or explore the simulated demo.",
            )
        row["count"] += 1
        try:
            db.save(owner, row)
            return
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
    raise HTTPException(429, "Service busy. Please try again in a minute.")


def external(service):
    db = store.get()
    if db is not None:
        cap = int(os.getenv("DAILY_" + service.upper(), PROVIDERS[service]))
        take(db, "shared", service, cap)


def member(db, uid, path, method, mode):
    # Keep caps independent of the number of new logins and Lambda processes.
    if mode != "live":
        return
    actor = digest("member#" + uid)
    if path.endswith("/analyse"):
        take(db, actor, "analysis", int(os.getenv("MEMBER_ANALYSES", "15")))
    elif path.endswith("/chat"):
        take(db, actor, "chat", int(os.getenv("MEMBER_CHAT", "8")))
    elif path.endswith("/search"):
        take(db, actor, "search", 100)
    elif path.endswith("/monitor") and method == "POST":
        take(db, actor, "monitor", 60)
