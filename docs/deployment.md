# Deployment

Everything is in `sam/template.yaml`. Production is stack `trufo-api` in us-east-1.

## First deploy

```bash
cd sam
sam build
sam deploy --guided
aws ses verify-email-identity --email-address noreply@yourdomain.com
```

## Parameters

| Parameter | Default | Purpose |
|---|---|---|
| `FromEmail` | `noreply@trufo.com` | SES sender (must be verified) |
| `AdminEmail` | – | Daily report and alerts; the report Lambda is created only when set |
| `SESEmailDomain` | – | Domain to verify in SES for DKIM |
| `DomainName` | – | Custom domain, e.g. `trufo.example.com` |
| `CertificateArn` | – | ACM certificate; required with `DomainName` |
| `HostedZoneId` | – | Route53 zone, if Route53 hosts the domain |
| `UseExternalDNS` | `false` | `true` when DNS is elsewhere (e.g. Cloudflare) |
| `DailyUsageThreshold` / `MonthlyUsageThreshold` | `1000` / `10000` | Usage alert thresholds |
| `EnableKillSwitch` | `false` | Throttle the API to zero |
| `BucketName` | `trufo-storage-bucket` | Storage bucket name |

Encryption and session keys are generated in Secrets Manager by the stack; nothing to supply.

## Custom domain

With external DNS, point a CNAME at the `DNSTarget` stack output. With Route53, pass `HostedZoneId` and the record is created for you.

## CI (GitHub Actions)

`.github/workflows/deploy.yml` runs the tests, builds the PWA into `src/pwa_static/`, and runs `sam deploy` on every push to `main` touching `src/`, `sam/` or `pwa/` (or on manual dispatch).

Repository secrets:

| Secret | |
|---|---|
| `AWS_ROLE_ARN` | Deploy role assumed through GitHub OIDC |
| `FROM_EMAIL` | SES sender |
| `ADMIN_EMAIL` | Report and alert recipient |
| `SES_EMAIL_DOMAIN` | Optional |
| `DOMAIN_NAME` + `CERTIFICATE_ARN` | Optional custom domain |

The deploy role is not created by the stack; its policy lives in `iam/github-deploy-policy.json`. See [security/infrastructure.md](security/infrastructure.md).

## Useful outputs

```bash
aws cloudformation describe-stacks --stack-name trufo-api \
  --query 'Stacks[0].Outputs[].[OutputKey,OutputValue]' --output table
```

`WebsiteURL`, `ApiGatewayUrl`, `DNSTarget`, `SESDKIMRecords`, `MonitoringDashboard`, `UsagePlanId`.
