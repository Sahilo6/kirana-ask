"""Offline checks of the page and its security headers (Lab P5). No AWS, no network."""

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_csp_is_strict():
    tf = text(ROOT / "infra" / "app" / "cdn.tf")
    csp = tf.split('csp = join("; ", [', 1)[1].split("])", 1)[0]
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    assert "\"script-src 'self'\"" in csp and "\"default-src 'self'\"" in csp
    assert "strict_transport_security" in tf and "content_type_options" in tf


def test_api_behaviour_never_caches_and_drops_host():
    tf = text(ROOT / "infra" / "app" / "cdn.tf")
    api = tf.split('path_pattern               = "/api/*"', 1)[1].split("}", 1)[0]
    assert "cache_policy.disabled" in api and "all_but_host" in api and '"POST"' in api


def test_bucket_is_private_and_read_by_this_distribution_only():
    tf = text(ROOT / "infra" / "app" / "site.tf")
    assert tf.count("= true") >= 4, "all four public-access blocks must be on"
    assert "aws_cloudfront_distribution.site.arn" in tf and "AWS:SourceArn" in tf


def test_page_has_no_inline_code_and_no_inner_html():
    html = text(ROOT / "site" / "index.html")
    assert re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html) is None, "inline <script> breaks the CSP"
    assert " style=" not in html and re.search(r"\son[a-z]+=", html) is None
    js = text(ROOT / "site" / "app.js")
    code = "\n".join(line for line in js.splitlines() if not line.lstrip().startswith("//"))
    assert "innerHTML" not in code and "outerHTML" not in code and "insertAdjacentHTML" not in code
    assert "textContent" in js and '"/api/ask"' in js


def test_smoke_page_check_wants_a_strict_csp():
    spec = importlib.util.spec_from_file_location("smoke", ROOT / "infra" / "smoke.py")
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
    page = b"<title>Kirana Ask</title>"
    strict = {"content-security-policy": "default-src 'self'; script-src 'self'"}
    assert smoke.page_problems(200, strict, page) == []
    assert smoke.page_problems(200, {}, page)
    assert smoke.page_problems(200, {"content-security-policy": "script-src 'self' 'unsafe-inline'"}, page)
