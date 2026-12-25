# Kirana Ask

## Evidence

One real call to Gemma 3 12B on Amazon Bedrock (ap-south-1), 2026-12-17:

```json
{
    "answer": "In March 2026, Kesar Kirana Stores sold 1280 units of rice for 79360 Indian Rupees.",
    "facts": {
        "item": "rice",
        "period": "March 2026",
        "units": 1280,
        "amount_inr": 79360
    },
    "model": "google.gemma-3-12b-it",
    "checked": true
}
```

### Lab P3: dev on Lambda, built with Terraform (2026-12-23)
- Image: `kirana-app@sha256:59489a3d90de13f2a07b65bb06f8f23d6e3250eab81307159b35daf8684a7e6d`
- Scan on push: `{"HIGH":5,"MEDIUM":6,"CRITICAL":2}`
- `GET /api/health`: `{"status":"ok","env":"dev","rows":216,"provider":"bedrock"}`
- `POST /api/ask`: `{"answer":"In March 2026, Kesar Kirana Stores sold 1280 units of rice for 79360 Indian Rupees.","facts":{"item":"rice","period":"March 2026","units":1280,"amount_inr":79360},"model":"google.gemma-3-12b-it","checked":true}`
- `GET /hello`: 404 from API Gateway (no route)
- 30 calls, 10 at a time: 11 x 200, 19 x 429
- Cold start: Init Duration: 2844.59 ms
- State in S3 (`kirana/dev/terraform.tfstate`, 9 resources). Memory 512 -> 1024 planned as 1 to change; retention changed by hand to 7 days was caught as drift and put back to 14.
- Dev destroyed the same day: `get-function` returns ResourceNotFoundException.

### Lab P4: deploys from GitHub (2026-12-23)
- No AWS key in GitHub: one variable, `AWS_DEPLOY_ROLE_ARN`. Login is OIDC, trusted only for `main` and the `prod` environment.
- Merge of #10 and #11 deployed dev by itself; smoke test passed; image tagged `release-<sha>` on the same digest.
- Prod changed only after my approval, with the same digest as dev (`get-function` ImageUri equal).
- A run from branch `p4-fence` was refused at login: `Not authorized to perform sts:AssumeRoleWithWebIdentity`.
- Rollback drill, no rebuild: promote 05fe560 (`"version":"1.1"`), promote 781aac2 (no version), promote 05fe560 again (`"version":"1.1"`). Runs 51372272211, 51372621030, 51372975058.

### Lab P5: the page on CloudFront (2026-12-25)
- Dev: https://d20hzbie7ab1zl.cloudfront.net
- `POST /api/ask` through CloudFront: `{"answer":"In November 2026, tea sales were 553 units for 66360 Indian Rupees.","facts":{"item":"tea","period":"November 2026","units":553,"amount_inr":66360},"model":"google.gemma-3-12b-it","checked":true}`
- Headers on the page:
```
HTTP/2 200 
x-frame-options: DENY
content-security-policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'
x-content-type-options: nosniff
strict-transport-security: max-age=31536000
```
- Direct S3 read: 403. Through CloudFront: 200
- Cache: `x-cache: Miss from cloudfront` on the first run, `x-cache: Hit from cloudfront` on the second
- Uploaded a new heading without an invalidation: `<h1>Kirana Ask</h1>` (the old edge copy). After invalidating / and /index.html: `<h1>Kirana Ask (test)</h1>`
- CSP: an injected `<img onerror>` in the console was refused ("Refused to execute inline event handler"); `textContent` showed `<b>hi</b>` as plain text.
- Prod: https://d1mrr1ftnv7hi7.cloudfront.net, promoted by run 51824748660 (approved, same digest, page uploaded, smoke `--page` green). `POST /api/ask` "How much rice did we sell in March?": 1280 units, Rs 79360, `checked: true`.
- Merge e091eb1 deployed dev by itself: upload, invalidation and `smoke.py --page` green in run 51824430538. No file uploaded by hand after the first sync.

### Lab P6: the monthly note as a background job (2026-12-25)
- First POST: `{"job_id":"note-2026-11","month":"2026-11","state":"queued","created":true,"source":"api","created_at":"2026-12-25T18:10:03+00:00","updated_at":"2026-12-25T18:10:03+00:00","note":null,"written_by":null,"check":null,"error":null}`
- Second POST, same month: `{"job_id":"note-2026-11","month":"2026-11","state":"queued","created":false,"source":"api","created_at":"2026-12-25T18:10:03+00:00","updated_at":"2026-12-25T18:10:03+00:00","note":null,"written_by":null,"check":null,"error":null}`
- States seen while polling: queued, then done (the run took 5 s, between polls; Step Functions shows Compute, Write, Check, Save all green)
- Final row: `{"job_id":"note-2026-11","month":"2026-11","state":"done","created":false,"source":"api","created_at":"2026-12-25T18:10:03+00:00","updated_at":"2026-12-25T18:10:08+00:00","note":"In November 2026, all items totaled 6211 units for 508008 Indian Rupees. In November 2026, Kesar Kirana Stores sold 701 units of oil for 115665 Indian rupees. In November 2026, Kesar Kirana Stores sold 758 units of dal for 106120 Indian rupees.","written_by":"model","check":"pass","error":null}`
- Step Functions runs: `note-2026-11 SUCCEEDED`
- Catch path, a month with no sales: `{"job_id":"note-2025-01","month":"2025-01","state":"failed","created":false,"source":"api","created_at":"2026-12-25T18:10:11+00:00","updated_at":"2026-12-25T18:10:11+00:00","note":null,"written_by":null,"check":null,"error":"NoSales: {\"errorMessage\":\"no sales rows for 2025-01\",\"errorType\":\"NoSales\",\"requestId\":\"8b7972a7-970d-4bc4-984f-1948eee0bfa4\",\"stackTrace\":[\"  File \\\"/var/task/worker/handler.py\\\", line 166, in main\\n    return STEPS[event[\\\"step\\\"]](event[\\\"job\\\"])\\n\",\"  File \\\"/var/task/worker/handler.py\\\", line 1"}`
- Broken message: KeyError in the worker log 3 times (one per receive), then DLQ messages: 1, alarm `kirana-dev-jobs-dlq-not-empty`: ALARM
