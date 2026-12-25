#!/usr/bin/env bash
# Lab P4, part 1: smoke test, deploy.yml, promote.yml, GitHub settings. No AWS calls.
set -euo pipefail
unset GITHUB_TOKEN
K=/workspaces/sahil-ai-study/concept_study/labs/platform
cd /workspaces/sahil-ai-study/work/kirana-ask
git switch main && git pull --ff-only
git switch -c p4-deploy
gh issue create --title "Deploy from GitHub: dev on merge, prod on approval" \
  --body "Lab P4: OIDC deploys (no stored keys), dev on every merge, prod only after approval with the same image digest."

cp $K/infra/smoke.py infra/smoke.py
mkdir -p .github/workflows
cp $K/.github/workflows/{deploy,promote}.yml .github/workflows/
python3 - <<'PY'
import re
for f in ("deploy", "promote"):
    p = f".github/workflows/{f}.yml"
    d = open(p).read()
    d = d.replace("#   4. upload site/ to dev's bucket, clear CloudFront's cache\n#   5. smoke test through CloudFront; if it passes, tag the image release-<sha>: prod may run it",
                  "#   4. smoke test dev's API; if it passes, tag the image release-<sha>: prod may run it\n#      (the page and CloudFront come in Lab P5)")
    d = d.replace("the Terraform and page\n# files of that same commit.", "the Terraform files of that\n# same commit.").replace("(its Terraform and its page)", "(its Terraform)")
    d = re.sub(r'          echo "SITE_URL=\$\(terraform -chdir=infra/app output -raw site_url\)" >> "\$GITHUB_ENV"\n          echo "BUCKET=.*\n          echo "DIST=.*\n',
               '          echo "API_URL=$(terraform -chdir=infra/app output -raw api_url)" >> "$GITHUB_ENV"\n', d)
    d = re.sub(r'      - name: Upload (the|the same) page.*\n(.*\n)*?\n(?=      - name: Smoke)', '', d)
    d = re.sub(r'Smoke test (dev|prod) through CloudFront', r'Smoke test \1', d)
    d = d.replace('"$SITE_URL" --page', '"$API_URL"').replace("$SITE_URL", "$API_URL")
    open(p, "w").write(d)
PY
grep -q "SITE_URL\|cloudfront\|--page" .github/workflows/*.yml && { echo "P5 leftovers in the workflows, tell Claude"; exit 1; }

cat > tests/test_smoke.py <<'PY'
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
PY

ruff check . && python -m pytest -q | tail -2

echo "== GitHub: the deploy role (a variable, not a secret: an ARN is not a key)"
gh variable set AWS_DEPLOY_ROLE_ARN --body "$(terraform -chdir=infra/bootstrap output -raw deploy_role_arn)"
gh variable list
echo "== GitHub: environment prod, you as required reviewer, main only"
ME=$(gh api user --jq .login); MYID=$(gh api user --jq .id)
gh api -X PUT repos/$ME/kirana-ask/environments/prod --input - >/dev/null <<JSON
{"reviewers":[{"type":"User","id":$MYID}],"prevent_self_review":false,
 "deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}
JSON
gh api -X POST repos/$ME/kirana-ask/environments/prod/deployment-branch-policies -f name=main -f type=branch >/dev/null 2>&1 || true
gh api repos/$ME/kirana-ask/environments/prod --jq '"prod: reviewers=\([.protection_rules[]|select(.type=="required_reviewers")|.reviewers[].reviewer.login]) branches=custom"'
gh api repos/$ME/kirana-ask/environments/prod/deployment-branch-policies --jq '[.branch_policies[].name]'

git add infra/smoke.py tests/test_smoke.py .github/workflows && git status --short
echo; echo "P4 part 1 done. Next: bash p4_envs.sh (creates dev and prod once, by hand)."