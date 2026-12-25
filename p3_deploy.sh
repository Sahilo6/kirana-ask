#!/usr/bin/env bash
# Lab P3, part 2: bootstrap, push the image, apply dev, call it. Safe to rerun.
set -euo pipefail
unset GITHUB_TOKEN
cd /workspaces/sahil-ai-study/work/kirana-ask
export AWS_PROFILE=lab AWS_REGION=ap-south-1
aws sts get-caller-identity >/dev/null || { echo "Not logged in: aws sso login --profile lab --use-device-code"; exit 1; }
ask() { read -r -p "$1 Type yes to apply: " a; [ "$a" = "yes" ] || { echo "Stopped. Nothing applied."; exit 1; }; }

echo "== 1. Bootstrap (state bucket, ECR, OIDC provider, kirana-deploy)"
ME=$(gh api user --jq .login)
read -r OID RID < <(gh api repos/$ME/kirana-ask --jq '"\(.owner.id) \(.id)"')
if [ ! -f infra/bootstrap/terraform.tfvars ]; then
  HAS_OIDC=$(aws iam list-open-id-connect-providers --query "length(OpenIDConnectProviderList[?contains(Arn,'token.actions.githubusercontent.com')])" --output text)
  CREATE=true; [ "$HAS_OIDC" != "0" ] && CREATE=false
  printf 'github_repo = "%s/kirana-ask"\ngithub_owner_id = "%s"\ngithub_repo_id = "%s"\ncreate_oidc_provider = %s\n' \
    "$ME" "$OID" "$RID" "$CREATE" > infra/bootstrap/terraform.tfvars
fi
terraform -chdir=infra/bootstrap init -input=false >/dev/null
terraform -chdir=infra/bootstrap plan -input=false -out=boot.tfplan
ask "Read the plan above (on a rerun it should say No changes)."
terraform -chdir=infra/bootstrap apply boot.tfplan
terraform -chdir=infra/bootstrap output

echo "== 2. Push the image by hand, once"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REG=$ACCOUNT.dkr.ecr.ap-south-1.amazonaws.com
TAG=manual-$(git rev-parse --short HEAD)
if aws ecr describe-images --repository-name kirana-app --image-ids imageTag=$TAG >/dev/null 2>&1; then
  echo "Image $TAG is already in ECR: skipping build and push"
else
  aws ecr get-login-password | docker login --username AWS --password-stdin $REG
  docker build --provenance=false -t $REG/kirana-app:$TAG . && docker push $REG/kirana-app:$TAG
fi
DIGEST=$(aws ecr describe-images --repository-name kirana-app --image-ids imageTag=$TAG \
  --query 'imageDetails[0].imageDigest' --output text)
IMAGE_URI=$REG/kirana-app@$DIGEST; echo "$IMAGE_URI"
echo "Waiting for the scan..."; aws ecr wait image-scan-complete --repository-name kirana-app --image-id imageTag=$TAG || true
SCAN=$(aws ecr describe-image-scan-findings --repository-name kirana-app --image-id imageTag=$TAG \
  --query 'imageScanFindings.findingSeverityCounts' --output json 2>/dev/null || echo '"scan not ready"')
echo "Scan: $SCAN"

echo "== 3. Apply dev"
printf 'env = "dev"\nimage_uri = "%s"\n' "$IMAGE_URI" > infra/app/dev.tfvars
terraform -chdir=infra/app init -input=false -reconfigure -backend-config="bucket=kirana-tfstate-$ACCOUNT" \
  -backend-config="key=kirana/dev/terraform.tfstate" >/dev/null
terraform -chdir=infra/app plan -input=false -var-file=dev.tfvars -out=dev.tfplan
ask "The plan should end with: Plan: 9 to add, 0 to change, 0 to destroy."
terraform -chdir=infra/app apply dev.tfplan
API=$(terraform -chdir=infra/app output -raw api_url)

echo "== 4. Call it"
HEALTH=$(curl -s $API/api/health); echo "$HEALTH"
ASK=$(curl -s -X POST $API/api/ask -H 'content-type: application/json' -d '{"question": "How much rice did we sell in March?"}'); echo "$ASK"
NOROUTE=$(curl -s -o /dev/null -w '%{http_code}' $API/hello); echo "/hello -> $NOROUTE"
BURST=$(seq 30 | xargs -P 10 -I{} curl -s -o /dev/null -w '%{http_code} ' $API/api/health); echo "$BURST"
sleep 10
COLD=$(aws logs filter-log-events --log-group-name /aws/lambda/kirana-dev-api --filter-pattern '"Init Duration"' \
  --query 'events[0].message' --output text | grep -o 'Init Duration: [0-9.]* ms' || echo "not found yet")
echo "Cold start: $COLD"

{
echo; echo "### Lab P3: dev on Lambda, built with Terraform ($(date +%F))"
echo "- Image: \`kirana-app@$DIGEST\`"
echo "- Scan on push: \`$(echo $SCAN | tr -d '\n ')\`"
echo "- \`GET /api/health\`: \`$HEALTH\`"
echo "- \`POST /api/ask\`: \`$ASK\`"
echo "- \`GET /hello\`: $NOROUTE from API Gateway (no route)"
echo "- 30 calls, 10 at a time: $(echo $BURST | tr ' ' '\n' | sort | uniq -c | awk '{printf "%s x %s, ", $1, $2}' | sed 's/, $//')"
echo "- Cold start: $COLD"
} >> README.md
echo; echo "Evidence added to README.md. Dev is LIVE at $API. Next: the state and drift steps, then destroy."