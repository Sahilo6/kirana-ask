#!/usr/bin/env bash
# Lab P4, part 2: make dev and prod ONCE, by hand, with P3's image. After this, GitHub may only change them.
set -euo pipefail
cd /workspaces/sahil-ai-study/work/kirana-ask
export AWS_PROFILE=lab AWS_REGION=ap-south-1
aws sts get-caller-identity >/dev/null || { echo "Not logged in: aws sso login --profile lab --use-device-code"; exit 1; }
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
DIGEST=$(aws ecr describe-images --repository-name kirana-app \
  --query 'sort_by(imageDetails,&imagePushedAt)[-1].imageDigest' --output text)
IMAGE_URI=$ACCOUNT.dkr.ecr.ap-south-1.amazonaws.com/kirana-app@$DIGEST
echo "Image for both: $IMAGE_URI"
for ENV in dev prod; do
  echo "== $ENV"
  printf 'env = "%s"\nimage_uri = "%s"\n' $ENV "$IMAGE_URI" > infra/app/$ENV.tfvars
  terraform -chdir=infra/app init -input=false -reconfigure -backend-config="bucket=kirana-tfstate-$ACCOUNT" \
    -backend-config="key=kirana/$ENV/terraform.tfstate" >/dev/null
  terraform -chdir=infra/app apply -var-file=$ENV.tfvars    # shows the plan, then asks: type yes
  API=$(terraform -chdir=infra/app output -raw api_url)
  sleep 5; python3 infra/smoke.py "$API" || { sleep 20; python3 infra/smoke.py "$API"; }
done
echo; echo "Dev and prod exist and pass the smoke test. Next: commit, PR, merge."
