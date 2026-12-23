"""Offline tests of infra/smoke.py's shape checks: no network, no AWS."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_smoke():
    spec = importlib.util.spec_from_file_location("smoke", ROOT / "infra" / "smoke.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


smoke = load_smoke()
GOOD = {"answer": "1280 units of rice.", "checked": True, "facts": {"amount_inr": 79360}}


def test_health_ok_and_not_ok():
    assert smoke.health_problems(200, {"status": "ok"}) == []
    assert smoke.health_problems(503, {"status": "ok"})
    assert smoke.health_problems(200, {"status": "starting"})


def test_a_good_answer_passes():
    assert smoke.answer_problems(200, GOOD) == []


def test_wrong_answers_are_caught():
    assert smoke.answer_problems(500, GOOD)
    assert smoke.answer_problems(200, {**GOOD, "answer": "  "})
    assert smoke.answer_problems(200, {**GOOD, "checked": "yes"})
    assert smoke.answer_problems(200, {**GOOD, "facts": {"amount_inr": "79,360"}})
    assert smoke.answer_problems(200, {"answer": "hi", "checked": True})


def test_non_json_reply_does_not_crash():
    assert smoke.as_json(b"<html>502 Bad Gateway</html>") == {"not_json": "<html>502 Bad Gateway</html>"}
