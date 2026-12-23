"""Smoke test: is the deployed Kirana Ask alive, and does it answer in the right shape?

    python infra/smoke.py https://d123.cloudfront.net --page    # through CloudFront (Labs P4, P5)
    python infra/smoke.py https://abc.execute-api.ap-south-1.amazonaws.com   # the API alone (Lab P3)

Checks: GET /api/health says "ok"; POST /api/ask returns an answer, facts and a checked flag.
With --page: GET / returns the page with a strict Content-Security-Policy header.
Exit code 0 = all good, 1 = something is wrong (the deploy job then fails). Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request

QUESTION = "How much rice did we sell in March?"


def call(url: str, body: dict | None = None) -> tuple[int, dict[str, str], bytes]:
    """One HTTP call. Returns (status, headers, body); an HTTP error status is returned, not raised."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                                 headers={"content-type": "application/json", "user-agent": "kirana-smoke"})
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read()


def health_problems(status: int, body: dict) -> list[str]:
    if status != 200:
        return [f"/api/health answered HTTP {status}"]
    return [] if body.get("status") == "ok" else [f"/api/health status is {body.get('status')!r}, not 'ok'"]


def answer_problems(status: int, body: dict) -> list[str]:
    """Everything wrong with an /api/ask reply. An empty list means the shape is right."""
    if status != 200:
        return [f"/api/ask answered HTTP {status}: {body}"]
    problems = []
    if not isinstance(body.get("answer"), str) or not body["answer"].strip():
        problems.append("no answer text")
    if not isinstance(body.get("checked"), bool):
        problems.append("'checked' is missing or not true/false")
    facts = body.get("facts")
    if not isinstance(facts, dict) or not isinstance(facts.get("amount_inr"), int):
        problems.append("'facts' is missing or has no amount_inr number")
    return problems


def page_problems(status: int, headers: dict[str, str], body: bytes) -> list[str]:
    if status != 200 or b"Kirana Ask" not in body:
        return [f"the page answered HTTP {status} without 'Kirana Ask' in it"]
    csp = headers.get("content-security-policy", "")
    if "script-src 'self'" not in csp:
        return [f"no strict Content-Security-Policy header (got {csp!r})"]
    if "unsafe-inline" in csp:
        return ["the Content-Security-Policy allows 'unsafe-inline'"]
    return []


def as_json(raw: bytes) -> dict:
    try:
        value = json.loads(raw)
    except ValueError:
        return {"not_json": raw[:200].decode("utf-8", "replace")}
    return value if isinstance(value, dict) else {"not_an_object": value}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke test a deployed Kirana Ask.")
    parser.add_argument("base_url", help="https://... with no trailing path")
    parser.add_argument("--page", action="store_true", help="also check the page and its CSP header")
    args = parser.parse_args(argv)
    base = args.base_url.rstrip("/")

    status, _, raw = call(f"{base}/api/health")
    problems = health_problems(status, as_json(raw))
    status, _, raw = call(f"{base}/api/ask", {"question": QUESTION})
    reply = as_json(raw)
    problems += answer_problems(status, reply)
    if args.page:
        problems += page_problems(*call(f"{base}/"))

    if problems:
        for p in problems:
            print(f"FAIL: {p}")
        return 1
    print(f"OK: {QUESTION!r} -> {reply['answer']!r} (checked={reply['checked']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
