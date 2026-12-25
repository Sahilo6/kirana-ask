"""Lab P6: the job store and the jobs routes. DynamoDB and SQS are faked by moto: no AWS at all."""

import json

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from app import jobs


@pytest.fixture
def memory():
    """Local mode: the in-memory store."""
    store = jobs.MemoryStore()
    jobs.set_store(store)
    yield store
    jobs.set_store(None)


@pytest.fixture
def aws(monkeypatch):
    """dev mode against moto's fake DynamoDB table and SQS queue, made the way Terraform makes them."""
    monkeypatch.setenv("ENV_NAME", "dev")
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name="ap-south-1")
        ddb.create_table(TableName="kirana-dev-jobs", BillingMode="PAY_PER_REQUEST",
                         KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                         AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}])
        sqs = boto3.client("sqs", region_name="ap-south-1")
        url = sqs.create_queue(QueueName="kirana-dev-jobs")["QueueUrl"]
        jobs.set_store(jobs.AwsStore(dynamodb=ddb, sqs=sqs))
        yield sqs, url
        jobs.set_store(None)


def messages(sqs, url):
    got = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10).get("Messages", [])
    return [json.loads(m["Body"]) for m in got]


# --- the same rules in both stores --------------------------------------------------------------


@pytest.mark.parametrize("mode", ["memory", "aws"])
def test_create_writes_a_queued_job(mode, request):
    request.getfixturevalue(mode)
    job, created = jobs.create_job("2026-11")
    assert created and job["job_id"] == "note-2026-11" and job["state"] == "queued"
    assert jobs.get_job("note-2026-11")["state"] == "queued"


@pytest.mark.parametrize("mode", ["memory", "aws"])
def test_the_same_month_twice_returns_the_same_job(mode, request):
    request.getfixturevalue(mode)
    first, created1 = jobs.create_job("2026-11")
    jobs.advance("note-2026-11", "queued", "running")
    second, created2 = jobs.create_job("2026-11")
    assert created1 and not created2
    assert second["job_id"] == first["job_id"] and second["state"] == "running"   # not reset to queued


@pytest.mark.parametrize("mode", ["memory", "aws"])
def test_states_only_move_forward(mode, request):
    request.getfixturevalue(mode)
    jobs.create_job("2026-11")
    jobs.advance("note-2026-11", "queued", "running")
    jobs.advance("note-2026-11", "running", "done", note="Rice sold well.")
    with pytest.raises(ValueError):
        jobs.advance("note-2026-11", "done", "running")        # backwards: a bug, refused in code
    assert jobs.get_job("note-2026-11")["note"] == "Rice sold well."


@pytest.mark.parametrize("mode", ["memory", "aws"])
def test_a_lost_race_is_refused(mode, request):
    """Two workers both read "queued". The first moves it; the second's write must be refused."""
    request.getfixturevalue(mode)
    jobs.create_job("2026-11")
    jobs.advance("note-2026-11", "queued", "running")           # worker A wins
    with pytest.raises(jobs.StateConflict):
        jobs.advance("note-2026-11", "queued", "running")       # worker B still expects queued
    with pytest.raises(jobs.StateConflict):
        jobs.advance("note-2026-12", "queued", "running")       # no such job: refused too


@pytest.mark.parametrize("mode", ["memory", "aws"])
def test_mark_failed_never_undoes_done(mode, request):
    request.getfixturevalue(mode)
    jobs.create_job("2026-11")
    assert jobs.mark_failed("note-2026-11", "Boom: no model") is True
    assert jobs.get_job("note-2026-11")["state"] == "failed"
    jobs.create_job("2026-10")
    jobs.advance("note-2026-10", "queued", "running")
    jobs.advance("note-2026-10", "running", "done", note="ok")
    assert jobs.mark_failed("note-2026-10", "late error") is False
    assert jobs.get_job("note-2026-10")["state"] == "done"


def test_a_new_job_sends_one_message(aws):
    sqs, url = aws
    jobs.create_job("2026-11")
    assert messages(sqs, url) == [{"job_id": "note-2026-11", "month": "2026-11"}]


def test_a_finished_job_sends_nothing_again(aws):
    sqs, url = aws
    jobs.create_job("2026-11")
    messages(sqs, url)                                          # the worker took the first one
    jobs.advance("note-2026-11", "queued", "running")
    jobs.create_job("2026-11")
    assert sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages"])[
        "Attributes"]["ApproximateNumberOfMessages"] == "0"


def test_the_worker_can_create_without_sending(memory):
    jobs.create_job("2026-11", source="schedule", send=False)
    assert memory.sent == []


def test_a_bad_month_is_refused(memory):
    with pytest.raises(ValueError):
        jobs.create_job("2026-13")


def test_names_follow_the_convention(monkeypatch):
    monkeypatch.setenv("ENV_NAME", "prod")
    assert jobs.resource_name() == "kirana-prod-jobs"


# --- the routes, in local mode --------------------------------------------------------------------


@pytest.fixture
def client(memory):
    from app.main import app

    return TestClient(app)


def test_post_returns_202_queued_at_once(client, memory):
    r = client.post("/api/jobs", json={"month": "2026-11"})
    assert r.status_code == 202
    body = r.json()
    assert body["job_id"] == "note-2026-11" and body["state"] == "queued" and body["created"] is True
    assert memory.sent == [{"job_id": "note-2026-11", "month": "2026-11"}]


def test_post_twice_is_the_same_job(client):
    one = client.post("/api/jobs", json={"month": "2026-11"}).json()
    two = client.post("/api/jobs", json={"month": "2026-11"}).json()
    assert one["job_id"] == two["job_id"] and two["created"] is False


def test_get_shows_the_state_move(client):
    client.post("/api/jobs", json={"month": "2026-11"})
    assert client.get("/api/jobs/note-2026-11").json()["state"] == "queued"
    jobs.advance("note-2026-11", "queued", "running")
    jobs.advance("note-2026-11", "running", "done", note="A note.", written_by="model", check="pass")
    body = client.get("/api/jobs/note-2026-11").json()
    assert body["state"] == "done" and body["note"] == "A note." and body["written_by"] == "model"


def test_errors_use_the_one_shape(client):
    r = client.post("/api/jobs", json={"month": "November"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request"
    r = client.post("/api/jobs", json={"month": "2026-11", "extra": 1})
    assert r.status_code == 400
    r = client.get("/api/jobs/note-2030-01")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
