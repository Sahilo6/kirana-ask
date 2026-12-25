"""Lab P6: the worker. ONE Lambda function (a ZIP on python3.12) with two jobs.

1. SQS hands it messages: handle_sqs() starts one Step Functions execution per job.
2. Step Functions calls it for each step of the workflow (report.asl.json): the event's
   "step" field picks compute, write, check, save or fail.

main() is the Lambda handler and routes between the two. Only the standard library, boto3 and
the app's stdlib-only modules are used here. No FastAPI: the worker has no web server.
"""

from __future__ import annotations

import calendar
import json
import os
from datetime import date

from app import check, data, jobs, provider

# --- 1. the queue side ---------------------------------------------------------------------------


def previous_month(today: date | None = None) -> str:
    """The schedule runs on the 1st and asks for "previous": on 1 Dec 2026 that is 2026-11.

    The sample data ends in December 2026. A real feed gets new rows each month; here, once the
    calendar has passed the data, the note is for the last month the data has. The job for that
    month already exists by then, so the run changes nothing: idempotency at work.
    """
    today = today or date.today()
    year, month = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    wanted = f"{year}-{month:02d}"
    known = sorted(data.months())
    return wanted if wanted in known or not known else known[-1]


def start_for(message: dict, sfn=None) -> str:
    """Make sure a job exists for the message's month and its execution has started.

    Safe to run twice for the same message (SQS delivers AT LEAST once):
    * the job row: create_job is one conditional write, so a second call finds the same job;
    * the execution: its NAME is the job id. Step Functions refuses a second execution with the
      same name, so a duplicate message cannot start the work twice.
    """
    month = message["month"]
    if month == "previous":                      # the monthly schedule's message
        month = previous_month()
    job, _ = jobs.create_job(month, source=message.get("source", "schedule"), send=False)
    if job["state"] != "queued":
        return "already started"                 # a late duplicate: the work is under way or over
    if sfn is None:
        import boto3

        sfn = boto3.client("stepfunctions")
    try:
        sfn.start_execution(
            stateMachineArn=os.environ["STATE_MACHINE_ARN"],
            name=job["job_id"],
            input=json.dumps({"job_id": job["job_id"], "month": job["month"]}),
        )
    except sfn.exceptions.ExecutionAlreadyExists:
        return "already started"
    return "started"


def handle_sqs(event: dict, context=None, sfn=None) -> dict:
    """Read each SQS record. Report only the failed ones back, so SQS retries just those.

    The event source mapping is set to ReportBatchItemFailures. A record we list here goes back
    on the queue; after 3 failed receives SQS moves it to the dead-letter queue.
    """
    failures = []
    for record in event.get("Records", []):
        try:
            result = start_for(json.loads(record["body"]), sfn=sfn)
            print(json.dumps({"message_id": record["messageId"], "result": result}))
        except Exception as exc:  # noqa: BLE001 - one bad message must not sink the others
            print(json.dumps({"message_id": record["messageId"], "error": type(exc).__name__}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


# --- 2. the workflow's steps. Each takes the job dict and returns it with more filled in. -------


class NoSales(Exception):
    """The month has no sales rows. The workflow's Catch turns this into a failed job."""


def _start(job_id: str) -> None:
    """queued -> running. A retry of this step finds the job already running: that is fine."""
    try:
        jobs.advance(job_id, "queued", "running")
    except jobs.StateConflict:
        if (jobs.get_job(job_id) or {}).get("state") != "running":
            raise


def compute(job: dict) -> dict:
    """Code computes every number: the month's total and its two best-selling items."""
    _start(job["job_id"])
    month = job["month"]
    year, mm = month.split("-")
    period = f"{calendar.month_name[int(mm)]} {year}"            # "November 2026"
    total = data.total_sales(month=month)
    if total["rows"] == 0:
        raise NoSales(f"no sales rows for {month}")
    by_item = [{"item": item, "period": period, **data.total_sales(item=item, month=month)}
               for item in data.items()]
    top_two = sorted(by_item, key=lambda f: f["amount_inr"], reverse=True)[:2]
    facts = [{"item": "all items", "period": period, **total}] + top_two
    for f in facts:
        f.pop("rows", None)                       # the row count is not part of the note
    return {**job, "facts": facts}


def write(job: dict) -> dict:
    """The model writes one sentence per fact: three sentences. It never computes a number."""
    model = provider.get_provider()
    sentences, tokens_in, tokens_out = [], 0, 0
    for facts in job["facts"]:
        reply = model.write(provider.build_prompt(facts))
        sentences.append(reply.text)
        tokens_in += reply.input_tokens
        tokens_out += reply.output_tokens
    return {**job, "sentences": sentences, "model": model.model,
            "tokens": {"input": tokens_in, "output": tokens_out}}


def check_note(job: dict) -> dict:
    """Code checks every number in every sentence. One unsupported number fails the whole note."""
    problems = []
    for sentence, facts in zip(job["sentences"], job["facts"], strict=True):
        _, ok, unsupported = check.check(sentence, facts)
        if not ok:
            problems.append({"sentence": sentence, "unsupported": unsupported})
    return {**job, "check": "pass" if not problems else "fail", "problems": problems}


def save(job: dict) -> dict:
    """Store the note and move the job to done. A failed check stores code's own lines instead."""
    if job["check"] == "pass":
        note, written_by = " ".join(job["sentences"]), "model"
    else:
        note, written_by = " ".join(check.code_sentence(f) for f in job["facts"]), "code"
    jobs.advance(job["job_id"], "running", "done", note=note, written_by=written_by,
                 check=job["check"])
    return {**job, "note": note, "written_by": written_by}


def fail(job: dict) -> dict:
    """Called by the workflow's Catch. Records a short reason, never a stack trace."""
    error = job.get("error") or {}
    reason = f"{error.get('Error', 'Error')}: {error.get('Cause', '')}"[:300]
    jobs.mark_failed(job["job_id"], reason)
    return {**job, "state": "failed"}


STEPS = {"compute": compute, "write": write, "check": check_note, "save": save, "fail": fail}


def main(event: dict, context=None) -> dict:
    """The Lambda handler: SQS batches go to handle_sqs, workflow steps go to their function."""
    if "Records" in event:
        return handle_sqs(event, context)
    return STEPS[event["step"]](event["job"])
