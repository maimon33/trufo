# Infrastructure

## Abuse limits

- **WAF**: blocks an IP above 1,000 requests per 5 minutes.
- **API Gateway stage**: 50 requests/second, burst 100.
- **Lambda**: at most 50 concurrent executions.
- **API Gateway usage plan**: request rate and quota limits; the kill switch sets them to zero (see [operations](../operations.md)).
- Email sends are throttled per address (see [authentication](authentication.md)).

## Web

- CORS allows only the app's own origin.
- Every response carries HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` and a Content Security Policy limited to the app's own origin (plus Cloudflare analytics). HTML pages get a fresh `script-src` nonce on every response, which Cloudflare copies onto its injected bot-detection script; no other inline script can run.

## IAM

- The API Lambda's S3, KMS and Secrets Manager access is limited to its own bucket, key and the two secrets; it can also send SES email and publish CloudWatch metrics.
- The report Lambda reads the bucket and CloudWatch metrics and sends the report email; it can't write.

## Logging

- Logs go to `/trufo/<stack>/api` and `/trufo/<stack>/daily-report`, kept 30 days.
- Request bodies, sessions and secret content are never logged; error responses never include internal details.

## CI deploy role

- GitHub Actions deploys through OIDC; no long-lived AWS keys.
- The role can be assumed only from the `main` branch of this repository.
- Its permissions are limited to the `trufo-api` stack's resources. The policy is `iam/github-deploy-policy.json`; the role itself is managed by hand, so apply changes with `aws iam put-role-policy`.
