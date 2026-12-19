"""Optimistic updates prevent concurrent workers from issuing the same alert."""

import json
import os
import sqlite3
import zlib
from contextlib import contextmanager

from fastapi import HTTPException

from .contracts import CLOUD, ROOT, now


def pack(doc):
    payload = zlib.compress(
        json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    )
    if len(payload) > 365000:
        raise HTTPException(413, "Route is too detailed. Try a shorter journey.")
    return payload


def unpack(data):
    return json.loads(zlib.decompress(bytes(data)))


def missing():
    raise HTTPException(404, "Record not found in this session.")


def conflict():
    raise HTTPException(409, "Journey changed. Reload before trying again.")


class SQLite:
    def __init__(self, path=None):
        self.path = path or os.getenv("FG_DB", ROOT / "journeys.db")
        with self.conn() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS records(owner TEXT,id TEXT,rev INTEGER,data BLOB,due INTEGER,expires INTEGER, PRIMARY KEY(owner,id))"
            )
            c.execute("CREATE INDEX IF NOT EXISTS schedule ON records(due)")

    @contextmanager
    def conn(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def items(self, owner):
        with self.conn() as c:
            return [
                unpack(row[0])
                for row in c.execute(
                    "SELECT data FROM records WHERE owner=? AND expires>? ORDER BY id DESC LIMIT 100",
                    (owner, now()),
                )
            ]

    def get(self, owner, key):
        with self.conn() as c:
            row = c.execute(
                "SELECT data FROM records WHERE owner=? AND id=? AND expires>?",
                (owner, key, now()),
            ).fetchone()
            return unpack(row[0]) if row else missing()

    def save(self, owner, item):
        old = item.get("rev", 0)
        item["rev"] = old + 1
        with self.conn() as c:
            result = (
                c.execute(
                    """INSERT INTO records VALUES(?,?,?,?,?,?)
   ON CONFLICT(owner,id) DO UPDATE SET rev=excluded.rev,data=excluded.data,due=excluded.due,expires=excluded.expires WHERE records.rev=?""",
                    (
                        owner,
                        item["id"],
                        old + 1,
                        pack(item),
                        item.get("due"),
                        item["expires"],
                        old,
                    ),
                )
                if not old
                else c.execute(
                    "UPDATE records SET rev=?,data=?,due=?,expires=? WHERE owner=? AND id=? AND rev=?",
                    (
                        old + 1,
                        pack(item),
                        item.get("due"),
                        item["expires"],
                        owner,
                        item["id"],
                        old,
                    ),
                )
            )
            if not result.rowcount:
                conflict()

    def due(self, stamp):
        with self.conn() as c:
            c.execute("DELETE FROM records WHERE expires<=?", (stamp,))
            return [
                (o, unpack(d))
                for o, d in c.execute(
                    "SELECT owner,data FROM records WHERE due<=? ORDER BY due LIMIT 10",
                    (stamp,),
                )
            ]

    def delete(self, owner, key):
        with self.conn() as c:
            if not c.execute(
                "DELETE FROM records WHERE owner=? AND id=?", (owner, key)
            ).rowcount:
                missing()


class Dynamo:
    def __init__(self, table):
        self.table = table

    def get(self, owner, key):
        row = self.table.get_item(
            Key=dict(owner=owner, id=key), ConsistentRead=True
        ).get("Item")
        return unpack(row["data"]) if row and row["expires"] > now() else missing()

    def items(self, owner):
        from boto3.dynamodb.conditions import Key

        args = dict(
            KeyConditionExpression=Key("owner").eq(owner),
            ConsistentRead=True,
            ScanIndexForward=False,
        )
        docs = []
        while len(docs) < 100:
            page = self.table.query(**args)
            docs.extend(
                unpack(r["data"]) for r in page["Items"] if r["expires"] > now()
            )
            if not page.get("LastEvaluatedKey"):
                break
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        return docs[:100]

    def save(self, owner, item):
        rev = item.get("rev", 0)
        item["rev"] = rev + 1
        row = dict(
            owner=owner,
            id=item["id"],
            rev=rev + 1,
            data=pack(item),
            expires=item["expires"],
        )
        if item.get("due"):
            row.update(queue="active", due=item["due"])
        condition = (
            dict(ConditionExpression="attribute_not_exists(id)")
            if not rev
            else dict(
                ConditionExpression="rev = :old",
                ExpressionAttributeValues={":old": rev},
            )
        )
        try:
            self.table.put_item(Item=row, **condition)
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            conflict()

    def delete(self, owner, key):
        self.get(owner, key)
        self.table.delete_item(Key=dict(owner=owner, id=key))

    def due(self, stamp):
        from boto3.dynamodb.conditions import Key

        rows = self.table.query(
            IndexName="Schedule",
            KeyConditionExpression=Key("queue").eq("active") & Key("due").lte(stamp),
            Limit=10,
        )["Items"]
        result = []
        for row in rows:
            try:
                doc = self.get(row["owner"], row["id"])
            except HTTPException:
                continue
            if doc.get("due") and doc["due"] <= stamp:
                result.append((row["owner"], doc))
        return result


def connect():
    if CLOUD:
        import boto3

        return Dynamo(boto3.resource("dynamodb").Table(os.environ["TABLE"]))
    return SQLite()
