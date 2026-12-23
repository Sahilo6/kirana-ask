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
