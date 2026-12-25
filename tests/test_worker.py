"""Lab P6: the worker. Each step with the fake model; the queue side against moto's Step Functions."""

import json
from datetime import date

import boto3
import pytest
from moto import mock_aws

from app import data, jobs
from worker import handler


@pytest.fixture
def memory():
    store = jobs.MemoryStore()
    jobs.set_store(store)
    yield store
    jobs.set_store(None)


def run_steps(month="2026-11", tamper=None):
    """Run the workflow's happy path by hand, the way Step Functions would: each output feeds the next."""
    job, _ = jobs.create_job(month, send=False)
    state = {"job_id": job["job_id"], "month": month}
    state = handler.main({"step": "compute", "job": state})
    state = handler.main({"step": "write", "job": state})
    if tamper:
        state = tamper(state)
    state = handler.main({"step": "check", "job": state})
    return handler.main({"step": "save", "job": state})


def test_compute_uses_code_for_every_number(memory):
    jobs.create_job("2026-11", send=False)
    out = handler.compute({"job_id": "note-2026-11", "month": "2026-11"})
    total, first, second = out["facts"]
    assert total["item"] == "all items" and total["period"] == "November 2026"
    assert total["amount_inr"] == data.total_sales(month="2026-11")["amount_inr"]
    assert first["amount_inr"] >= second["amount_inr"]
    assert jobs.get_job("note-2026-11")["state"] == "running"


def test_compute_twice_is_fine(memory):
    """Step Functions may run a step again. The second compute finds the job running and carries on."""
    jobs.create_job("2026-11", send=False)
    handler.compute({"job_id": "note-2026-11", "month": "2026-11"})
    handler.compute({"job_id": "note-2026-11", "month": "2026-11"})
    assert jobs.get_job("note-2026-11")["state"] == "running"


def test_a_month_with_no_sales_raises(memory):
    jobs.create_job("2025-01", send=False)
    with pytest.raises(handler.NoSales):
        handler.compute({"job_id": "note-2025-01", "month": "2025-01"})


def test_the_happy_path_saves_the_models_note(memory):
    out = run_steps()
    row = jobs.get_job("note-2026-11")
    assert out["check"] == "pass" and row["state"] == "done" and row["written_by"] == "model"
    assert len(out["sentences"]) == 3 and row["note"] == " ".join(out["sentences"])
    assert out["tokens"]["output"] >= 0  # my FakeProvider counts no tokens; Bedrock does


def test_a_wrong_number_fails_the_check_and_code_writes_the_note(memory):
    def tamper(state):
        state["sentences"][1] = state["sentences"][1].replace("units", "units (up 12%)")
        return state

    out = run_steps(tamper=tamper)
    row = jobs.get_job("note-2026-11")
    assert out["check"] == "fail" and out["problems"][0]["unsupported"] == [12.0]
    assert row["state"] == "done" and row["written_by"] == "code" and "12%" not in row["note"]
    assert row["note"].startswith("All items, November 2026:")  # my code_sentence wording


def test_fail_marks_the_job_failed_with_a_short_reason(memory):
    jobs.create_job("2025-01", send=False)
    handler.fail({"job_id": "note-2025-01", "error": {"Error": "NoSales", "Cause": "no sales rows"}})
    row = jobs.get_job("note-2025-01")
    assert row["state"] == "failed" and row["error"].startswith("NoSales")


def test_previous_month():
    assert handler.previous_month(date(2026, 12, 1)) == "2026-11"
    assert handler.previous_month(date(2027, 1, 1)) == "2026-12"
    # Past the end of the sample data: the last month the data has, never a month with no rows.
    assert handler.previous_month(date(2027, 6, 1)) == "2026-12"


# --- the queue side: one execution per job, named after the job ---------------------------------


@pytest.fixture
def sfn(memory, monkeypatch):
    with mock_aws():
        client = boto3.client("stepfunctions", region_name="ap-south-1")
        iam = boto3.client("iam", region_name="ap-south-1")
        role = iam.create_role(RoleName="wf", AssumeRolePolicyDocument="{}")["Role"]["Arn"]
        with open("infra/jobs/report.asl.json", encoding="utf-8") as f:
            asl = f.read().replace("${worker_arn}", "arn:aws:lambda:ap-south-1:123456789012:function:w")
        arn = client.create_state_machine(name="kirana-dev-report", definition=asl,
                                          roleArn=role)["stateMachineArn"]
        monkeypatch.setenv("STATE_MACHINE_ARN", arn)
        yield client, arn


def sqs_event(*bodies):
    return {"Records": [{"messageId": f"m{i}", "body": json.dumps(b)} for i, b in enumerate(bodies)]}


def test_a_message_starts_one_execution_named_after_the_job(sfn):
    client, arn = sfn
    jobs.create_job("2026-11", send=False)
    out = handler.handle_sqs(sqs_event({"job_id": "note-2026-11", "month": "2026-11"}), sfn=client)
    assert out == {"batchItemFailures": []}
    names = [e["name"] for e in client.list_executions(stateMachineArn=arn)["executions"]]
    assert names == ["note-2026-11"]


def test_a_duplicate_message_is_harmless(sfn):
    client, arn = sfn
    jobs.create_job("2026-11", send=False)
    msg = {"job_id": "note-2026-11", "month": "2026-11"}
    handler.handle_sqs(sqs_event(msg), sfn=client)
    out = handler.handle_sqs(sqs_event(msg), sfn=client)      # SQS delivered it twice
    assert out == {"batchItemFailures": []}
    assert len(client.list_executions(stateMachineArn=arn)["executions"]) == 1


def test_the_schedule_message_creates_last_months_job(sfn, monkeypatch):
    client, arn = sfn
    monkeypatch.setattr(handler, "previous_month", lambda: "2026-11")
    handler.handle_sqs(sqs_event({"month": "previous", "source": "schedule"}), sfn=client)
    assert jobs.get_job("note-2026-11")["source"] == "schedule"
    assert len(client.list_executions(stateMachineArn=arn)["executions"]) == 1


def test_only_the_bad_record_goes_back_to_the_queue(sfn):
    client, _ = sfn
    out = handler.handle_sqs(sqs_event({"month": "2026-11"}, {"no_month": True}), sfn=client)
    assert out == {"batchItemFailures": [{"itemIdentifier": "m1"}]}
