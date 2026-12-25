#!/usr/bin/env bash
# Lab P3, part 1: branch, README fix, the Terraform files, offline checks. No AWS needed.
set -euo pipefail
unset GITHUB_TOKEN
K=/workspaces/sahil-ai-study/concept_study/labs/platform/infra
git -C /workspaces/sahil-ai-study pull --ff-only
cd /workspaces/sahil-ai-study/work/kirana-ask
git switch main && git pull --ff-only
git switch -c p3-terraform
sed -i '1s/.*/# Kirana Ask/' README.md          # removes the stray terminal characters on line 1

mkdir -p infra/bootstrap infra/app
cp $K/bootstrap/{versions,variables,state,ecr,oidc,outputs}.tf infra/bootstrap/
cp $K/app/{versions,variables,lambda,api}.tf infra/app/  # site.tf and cdn.tf wait for Lab P5
python3 - <<'PY'
p = "infra/app/versions.tf"
s = open(p).read().split("\n")
s[2:6] = ["#   curl --> API Gateway kirana-<env>-http (api.tf)",
          "#              --> Lambda kirana-<env>-api (lambda.tf, image from ECR)",
          "#                    --> Bedrock (one model) and its own log group"]
open(p, "w").write("\n".join(s))
PY
cat > infra/app/outputs.tf <<'TF'
output "api_url" {
  description = "The HTTP API's own address. Try: curl <this>/api/health"
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "function_name" {
  value = aws_lambda_function.api.function_name
}

output "log_group" {
  description = "Read it with: aws logs tail <this> --since 15m"
  value       = aws_cloudwatch_log_group.api.name
}
TF

terraform fmt -recursive infra >/dev/null
for d in bootstrap app; do
  terraform -chdir=infra/$d init -backend=false -input=false >/dev/null
  echo "== $d: $(terraform -chdir=infra/$d validate)"
done
gh issue create --title "Kirana Ask on Lambda with Terraform" \
  --body "Lab P3: bootstrap (state bucket, ECR, OIDC, deploy role) and the app stack (Lambda + HTTP API), applied by hand, then destroyed."
git add README.md infra && git status --short
echo; echo "P3 part 1 done. Next: build rights on the lab login, then bash p3_deploy.sh"