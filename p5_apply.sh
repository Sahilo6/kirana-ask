#!/usr/bin/env bash
# Lab P5, part 2: add the page parts to prod and dev by hand, once, then prove each claim.
# Each env keeps the image it runs now. Each apply shows its plan and asks: type yes.
set -uo pipefail
unset GITHUB_TOKEN
cd /workspaces/sahil-ai-study/work/kirana-ask
export AWS_PROFILE=lab AWS_REGION=ap-south-1
aws sts get-caller-identity >/dev/null || { echo "Not logged in: aws sso login --profile lab --use-device-code"; exit 1; }
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

for ENV in prod dev; do                 # dev last, so the outputs below are dev's
  echo "== $ENV (a new distribution takes 5 to 10 minutes; the plan should be 7 to add, 0 to change)"
  IMG=$(aws lambda get-function --function-name kirana-$ENV-api --query Code.ResolvedImageUri --output text)
  echo "Keeps image: $IMG"
  printf 'env = "%s"\nimage_uri = "%s"\n' $ENV "$IMG" > infra/app/$ENV.tfvars
  terraform -chdir=infra/app init -input=false -reconfigure -backend-config="bucket=kirana-tfstate-$ACCOUNT" \
    -backend-config="key=kirana/$ENV/terraform.tfstate" >/dev/null
  terraform -chdir=infra/app apply -var-file=$ENV.tfvars || { echo "Apply failed for $ENV: paste the error to Claude"; exit 1; }
done

OUT() { terraform -chdir=infra/app output -raw $1; }
SITE=$(OUT site_url); BUCKET=$(OUT site_bucket); DIST=$(OUT distribution_id)
inval() {
  ID=$(aws cloudfront create-invalidation --distribution-id $DIST --paths "$@" --query Invalidation.Id --output text)
  aws cloudfront wait invalidation-completed --distribution-id $DIST --id $ID
}
echo "== Upload the page to dev, this once by hand"
aws s3 sync site/ s3://$BUCKET/ --delete

echo "== Dev through CloudFront: $SITE"
sleep 5
python3 infra/smoke.py "$SITE" --page || { sleep 20; python3 infra/smoke.py "$SITE" --page; }
HEADERS=$(curl -sI $SITE/index.html | grep -iE '^(HTTP|content-security-policy|strict-transport|x-content-type|x-frame)' | tr -d '\r')
echo "$HEADERS"
ASK=$(curl -s -X POST $SITE/api/ask -H 'content-type: application/json' -d '{"question": "How much tea did we sell in November?"}')
echo "$ASK"

echo "== The bucket refuses a direct read"
DIRECT=$(curl -s -o /dev/null -w '%{http_code}' https://$BUCKET.s3.ap-south-1.amazonaws.com/index.html)
VIA_CF=$(curl -s -o /dev/null -w '%{http_code}' $SITE/index.html)
echo "direct S3: $DIRECT, through CloudFront: $VIA_CF"

echo "== The cache: Miss or Hit, then Hit"
C1=$(curl -sI $SITE/style.css | grep -i '^x-cache' | tr -d '\r'); sleep 2
C2=$(curl -sI $SITE/style.css | grep -i '^x-cache' | tr -d '\r'); echo "$C1 / $C2"
curl -s $SITE/index.html >/dev/null                                # make sure index.html is at the edge
sed -i 's#<h1>Kirana Ask</h1>#<h1>Kirana Ask (test)</h1>#' site/index.html
aws s3 cp site/index.html s3://$BUCKET/index.html >/dev/null
STALE=$(curl -s $SITE/index.html | grep '<h1>' | xargs); echo "after upload, no invalidation: $STALE"
echo "invalidating / and /index.html (a minute or two)..."
inval '/' '/index.html'
FRESH=$(curl -s $SITE/index.html | grep '<h1>' | xargs); echo "after invalidation: $FRESH"
git checkout site/index.html                                       # undo the test, in git and in the bucket
aws s3 cp site/index.html s3://$BUCKET/index.html >/dev/null && inval '/' '/index.html'
echo "test undone: $(curl -s $SITE/index.html | grep '<h1>' | xargs)"

{
echo; echo "### Lab P5: the page on CloudFront ($(date +%F))"
echo "- Dev: $SITE"
echo "- \`POST /api/ask\` through CloudFront: \`$ASK\`"
echo "- Headers on the page:"; echo '```'; echo "$HEADERS"; echo '```'
echo "- Direct S3 read: $DIRECT. Through CloudFront: $VIA_CF"
echo "- Cache: \`$C1\` then \`$C2\`"
echo "- Uploaded a new heading without an invalidation: \`$STALE\` (the old edge copy). After invalidating / and /index.html: \`$FRESH\`"
} >> README.md

echo
echo "Evidence added to README.md. Now in your browser, open: $SITE"
echo "  1. Ask: How much tea did we sell in November?"
echo "  2. DevTools > Console, paste:  document.body.insertAdjacentHTML('beforeend', '<img src=x onerror=\"document.title=1\">')"
echo "     You should see 'Refused to execute inline event handler'. Screenshot that line."
echo "  3. Then paste:  document.getElementById('answer').textContent = '<b>hi</b>'   (shows the tags as plain text)"
echo "Then: git add -A && git commit, push, open the PR (Claude gives you the commands)."