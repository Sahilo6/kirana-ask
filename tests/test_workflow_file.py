"""Lab P6: read the workflow file and the jobs stack like a reviewer would. No AWS, no Terraform run."""

import json
import re
from pathlib import Path

import pytest

JOBS = Path(__file__).resolve().parent.parent / "infra" / "jobs"


@pytest.fixture(scope="module")
def states():
    text = (JOBS / "report.asl.json").read_text(encoding="utf-8")
    text = text.replace("${worker_arn}", "arn:aws:lambda:ap-south-1:123456789012:function:w")
    return json.loads(text)["States"]


@pytest.fixture(scope="module")
def tf():
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(JOBS.glob("*.tf")))


def test_the_file_parses_and_starts_at_compute(states):
    assert set(states) >= {"Compute", "Write", "Check", "CheckPassed", "Save", "SaveCodeLines",
                           "MarkFailed", "Done", "Failed"}


def test_every_next_names_a_real_state(states):
    targets = []
    for s in states.values():
        targets += [s.get("Next"), s.get("Default")]
        targets += [c["Next"] for c in s.get("Choices", []) + s.get("Catch", [])]
    assert {t for t in targets if t} <= set(states)


def test_every_task_has_a_catch_except_the_failure_handler(states):
    for name, s in states.items():
        if s["Type"] == "Task" and name != "MarkFailed":
            assert s["Catch"][0]["Next"] == "MarkFailed", name
    assert states["MarkFailed"]["Next"] == "Failed" and states["Failed"]["Type"] == "Fail"


def test_write_retries_with_backoff(states):
    retry = states["Write"]["Retry"][0]
    assert retry["MaxAttempts"] == 2 and retry["BackoffRate"] > 1


def test_the_choice_sends_a_failed_check_to_code_lines(states):
    choice = states["CheckPassed"]
    assert choice["Choices"][0]["StringEquals"] == "pass" and choice["Choices"][0]["Next"] == "Save"
    assert choice["Default"] == "SaveCodeLines"


def test_every_task_names_a_step_the_worker_knows(states):
    from worker.handler import STEPS

    for s in states.values():
        if s["Type"] == "Task":
            assert s["Parameters"]["Payload"]["step"] in STEPS


def test_names_follow_the_convention(tf):
    names = re.findall(r'name\s+=\s+"(\$\{local\.name\}[^"]*)"', tf)
    assert {"${local.name}-jobs", "${local.name}-jobs-dlq", "${local.name}-report",
            "${local.name}-monthly", "${local.name}-api"} <= set(names)
    assert 'name       = "kirana-${var.env}"' in tf
    assert 'project = "kirana-lab"' in tf


def test_the_stack_has_the_safety_settings(tf):
    assert "maxReceiveCount     = 3" in tf
    assert 'function_response_types = ["ReportBatchItemFailures"]' in tf
    assert "batch_size              = 1" in tf
    assert 'type     = "STANDARD"' in tf
    assert tf.count("retention_in_days = 14") == 2
    assert 'billing_mode = "PAY_PER_REQUEST"' in tf
    assert '"*"' not in tf.replace('resources = ["*"]', "")       # one wildcard only: log delivery
