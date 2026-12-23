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
