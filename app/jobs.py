"""Lab P6: the job store. One row per job, and one message per new job.

A job is "write the monthly sales note for one month". Its row moves through four states:

    queued -> running -> done
         \\         \\-> failed
          \\-> failed

Three rules, the same in the cloud and in local mode:

1. ONE job per month. The job id is made from the month ("note-2026-11"). Creating a job is one
   conditional write: "put this row only if no row has this id". Ask twice, get the same job.
   That is idempotency: doing the same thing twice has the same effect as doing it once.
2. States only move forward. Every update says which state it expects to find. If another
   worker moved the row first, the write is refused (StateConflict). Nobody overwrites anybody.
3. After a NEW job is written, one message goes to the queue. A worker picks it up later.

Where it lives:
* ENV_NAME = dev or prod: DynamoDB table and SQS queue, both named kirana-<env>-jobs.
* ENV_NAME = local (or unset): a dict and a list in memory, with the same three rules.

This file uses only the standard library and boto3, so the worker Lambda can use it too.
"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from typing import Any

# The only moves a job may make. Anything else is a bug, so it raises at once.
NEXT_STATES = {
    "queued": {"running", "failed"},
    "running": {"done", "failed"},
    "done": set(),
    "failed": set(),
}
MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")      # "2026-11"


class StateConflict(Exception):
    """The row was not in the state we expected: someone else moved it first, or it is gone."""


def env_name() -> str:
    return os.environ.get("ENV_NAME", "local").strip() or "local"


def resource_name() -> str:
    """The table and the queue share one name: kirana-dev-jobs, kirana-prod-jobs."""
    return f"kirana-{env_name()}-jobs"


def job_id_for(month: str) -> str:
    return f"note-{month}"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --- two stores with the same four methods ------------------------------------------------------


class MemoryStore:
    """Local mode and tests: a dict for rows, a list for sent messages."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.sent: list[dict] = []

    def put_new(self, item: dict) -> bool:
        if item["job_id"] in self.rows:          # the same rule as attribute_not_exists(job_id)
            return False
        self.rows[item["job_id"]] = dict(item)
        return True

    def get(self, job_id: str) -> dict | None:
        row = self.rows.get(job_id)
        return dict(row) if row else None

    def move(self, job_id: str, expected: str, new: str, extra: dict) -> None:
        row = self.rows.get(job_id)
        if row is None or row["state"] != expected:   # the same rule as "#s = :expected"
            raise StateConflict(f"{job_id} is not {expected}")
        row.update(extra, state=new, updated_at=now())

    def send(self, message: dict) -> None:
        self.sent.append(dict(message))


class AwsStore:
    """dev and prod: the DynamoDB table and the SQS queue, found by name."""

    def __init__(self, dynamodb: Any = None, sqs: Any = None) -> None:
        import boto3

        self.table = (dynamodb or boto3.resource("dynamodb")).Table(resource_name())
        self.sqs = sqs or boto3.client("sqs")
        self._queue_url = ""

    def put_new(self, item: dict) -> bool:
        try:
            self.table.put_item(Item=item, ConditionExpression="attribute_not_exists(job_id)")
            return True
        except self.table.meta.client.exceptions.ConditionalCheckFailedException:
            return False                         # a row with this id is already there

    def get(self, job_id: str) -> dict | None:
        return self.table.get_item(Key={"job_id": job_id}, ConsistentRead=True).get("Item")

    def move(self, job_id: str, expected: str, new: str, extra: dict) -> None:
        names = {"#s": "state"}                  # "state" is a reserved word in DynamoDB
        values = {":expected": expected, ":new": new, ":t": now()}
        sets = ["#s = :new", "updated_at = :t"]
        for i, (key, value) in enumerate(sorted(extra.items())):
            names[f"#k{i}"] = key
            values[f":v{i}"] = value
            sets.append(f"#k{i} = :v{i}")
        try:
            self.table.update_item(
                Key={"job_id": job_id},
                UpdateExpression="SET " + ", ".join(sets),
                ConditionExpression="#s = :expected",
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
            )
        except self.table.meta.client.exceptions.ConditionalCheckFailedException as exc:
            raise StateConflict(f"{job_id} is not {expected}") from exc

    def send(self, message: dict) -> None:
        import json

        if not self._queue_url:
            self._queue_url = self.sqs.get_queue_url(QueueName=resource_name())["QueueUrl"]
        self.sqs.send_message(QueueUrl=self._queue_url, MessageBody=json.dumps(message))


_store: MemoryStore | AwsStore | None = None


def get_store() -> MemoryStore | AwsStore:
    """One store per process, picked by ENV_NAME."""
    global _store
    if _store is None:
        _store = MemoryStore() if env_name() == "local" else AwsStore()
    return _store


def set_store(store: MemoryStore | AwsStore | None) -> None:
    """Tests swap the store here. None means "pick again from ENV_NAME next time"."""
    global _store
    _store = store


# --- what the API and the worker call -----------------------------------------------------------


def create_job(month: str, source: str = "api", send: bool = True) -> tuple[dict, bool]:
    """Return (job, created). created=False means the month already had a job: we return that one.

    send=False is for the worker: it already holds a message, so it must not queue another.
    """
    if not MONTH.match(month):
        raise ValueError("month must look like 2026-11")
    store = get_store()
    item = {"job_id": job_id_for(month), "month": month, "state": "queued",
            "source": source, "created_at": now(), "updated_at": now()}
    created = store.put_new(item)
    job = item if created else store.get(item["job_id"])
    # A job still "queued" gets its message again. If the first send was lost, this repairs it;
    # if it was not lost, the worker sees a duplicate, and duplicates are harmless (see handler.py).
    if send and job and job["state"] == "queued":
        store.send({"job_id": job["job_id"], "month": month})
    return job, created


def get_job(job_id: str) -> dict | None:
    return get_store().get(job_id)


def advance(job_id: str, expected: str, new: str, **extra: str) -> None:
    """Move a job one step forward, only if it is still in `expected`. Raises StateConflict if not."""
    if new not in NEXT_STATES[expected]:
        raise ValueError(f"a job never moves from {expected} to {new}")
    get_store().move(job_id, expected, new, extra)


def mark_failed(job_id: str, reason: str) -> bool:
    """Move a running or queued job to failed. False if it had already finished."""
    for expected in ("running", "queued"):
        try:
            advance(job_id, expected, "failed", error=reason[:300])
            return True
        except StateConflict:
            continue
    return False
