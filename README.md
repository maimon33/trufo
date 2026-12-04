# Trufo

Share secrets through time-limited links. Owners sign in by email; viewers need no account.

Live at [trufo.maimons.dev](https://trufo.maimons.dev) · installable PWA at `/app/` · [Chrome extension](https://github.com/maimon33/chrome-extensions)

## Features

- **Secret types**: text, boolean, or toggle (flips on every read)
- **Expiry**: 1 hour to 1 year, plus optional one-time read
- **Viewer checks**: notify the owner on view, require a TOTP code, require owner approval (any combination)
- **Passwordless sign-in**: email OTP or magic link
- **Serverless**: one Python Lambda behind API Gateway, S3 + KMS storage, SES email; no database

## Quick start

```bash
cd sam
sam build
sam deploy --guided   # stack name: trufo-api
```

Verify the sender address in SES, then open the `WebsiteURL` stack output. Pushes to `main` deploy automatically through GitHub Actions.

## Development

```bash
pip install -r tests/requirements.txt && pytest -q tests   # backend
npm --prefix pwa ci && npm --prefix pwa run dev            # PWA
```

## Docs

| | |
|---|---|
| [Deployment](docs/deployment.md) | Parameters, custom domain, CI |
| [API](docs/api.md) | HTTP routes |
| [Security](docs/security/README.md) | Auth, share links, encryption, infrastructure |
| [Operations](docs/operations.md) | Reports, alerts, kill switch |
| [SES setup](docs/ses-setup.md) | Email deliverability (SPF, DKIM, DMARC) |
| [CLAUDE.md](CLAUDE.md) / [AI_STATE.md](AI_STATE.md) | Notes for AI coding agents |
