# Trufo — Agent Guide

Serverless secret-sharing service: owners create time-limited secrets and share links; viewers need no account.
Live at `https://trufo.maimons.dev` (PWA at `/app/`), stack `trufo-api` in us-east-1. See also `AI_STATE.md`.

## Layout
- `src/lambda_function.py` — single Lambda handler: all API routes, auth, S3 storage, PWA static serving
- `src/reports.py` — daily admin report Lambda
- `pwa/` — React 18 + TS + Vite PWA (`base: '/app/'`); built by CI into `src/pwa_static/` (not committed)
- `sam/template.yaml` — all infrastructure (API Gateway, 2 Lambdas, S3+KMS, Secrets Manager, SES, alarms, WAF)
- `tests/` — pytest suite (boto3 mocked); run in CI before deploy
- `.github/workflows/deploy.yml` — push to `main` (src/sam/pwa) runs tests then deploys. Pushing to main deploys to prod.

## Auth model
- Owner sign-in: 6-digit OTP (5 min, max 5 attempts) or magic link (10 min). Challenges are stored in S3 under `auth/` (1-day lifecycle).
- On success the server returns a 24h HMAC-signed `session` (key: `SESSION_SIGNING_KEY`). Owner endpoints take `{email, session}` and call `verify_user_auth`.
- Share links: `/access/{token}#secret=…` (fragment, never sent to the server; the PWA passes it to the API as `?secret=`; old `?secret=` links still work) where secret = `HMAC-SHA256(ENCRYPTION_KEY, "{token}:{email}:{createdAt}")`. `/access/*` redirects to `/app/access/*`.
- Per-object security flags `notifyOnView`, `requireTotp`, `requireApproval` (any combination; none = anyone with the link). Objects from before 2026-12-03 store a single `securityType` (`none|basic|totp|approval`, basic = notify); always read through `security_flags()`, write through `apply_security()`.
- TOTP: key + 8 one-time recovery codes; `check_totp()` accepts either. Wrong guesses on a share link are rate-limited per token (`MAX_TOTP_ATTEMPTS` per `TOTP_LOCKOUT_SECONDS` window) via distinct `auth/totp-fail/` markers; over the limit returns 429.
- Approval: viewer POSTs `/api/access-requests`, owner gets an email link `/app/approve/{id}?sig=HMAC(SESSION_SIGNING_KEY, approval:{id})` and decides with a POST (never a GET, so mail scanners can't approve); viewer polls `/api/objects?…&requestId=` (202 while pending). One approval = one view; requests live 15 min under `auth/`. With TOTP too, the code is checked when the request is made (no email without it), and the approved view skips TOTP.
- Recipient email: optional `recipientEmail` on the object (app-encrypted; read via `recipient_email()`, written via `set_recipient()`, exposed as `security_flags()['recipient']`). Viewer types the full address (shown masked, `mask_email()`) at `POST /api/recipient-verifications`; a 15-min one-use request is stored under `auth/recipient/` either way, but the code + link (`/app/access/{token}#secret=…&rv={id}&rsig=HMAC(SESSION_SIGNING_KEY, recipient:{id})`) is emailed only on a match, and the response is identical. The view passes `recipientRequestId` + `recipientCode`|`recipientSig`; one request = one view (`claim_once`), max `RECIPIENT_CODE_ATTEMPTS` code tries per request, only requests that actually emailed (`real`) and whose stored address fingerprint still matches the current recipient are accepted. Wrong codes also feed the TOTP per-token lockout; sends are throttled per token, never error on SES failure, and are padded to `RECIPIENT_SEND_MIN_SECONDS` so a match can't be told apart by timing. Recipients use `normalize_recipient` (strip+lower), not `normalize_email`. With TOTP too, the code is checked at send time; with approval, the recipient proof goes on `/api/access-requests` before the owner email.
- Self-destruct: optional `maxFailedAttempts` (3/5/10, set via `set_max_failed_attempts`, dropped when neither TOTP nor recipient email is on). Every wrong TOTP/backup/recipient code goes through `record_failed_attempt`, which writes a distinct marker under `fails/{token}/` (outside `auth/` so it never expires) and at N deletes the secret. TOTP attempts are reserved before the code is checked (`reserve_attempt`, released on success), so a parallel burst gets at most N checks; recipient codes are already capped per request. At N it deletes the secret, emails the owner and returns 410. Every delete path calls `delete_fail_markers`. Wrong typed addresses and approval denials don't count.
- View window and hold-to-view: `viewSeconds` (10/30/60/300, one-time only) and `holdToView` set via `set_view_options`. `GET /api/objects?…&peek=true` returns `{oneTime, viewSeconds, holdToView, requiresCheck}` after the link check and before any gate, without consuming; the Access page peeks first and shows a Reveal step for unchecked one-time secrets, so link previews can't burn them. Countdown and hold-to-view are client-side deterrents only (screenshots can't be blocked); `?raw=true` is refused for hold-to-view secrets before any gate.
- One-time reads and approved views are made atomic with `claim_once` (S3 `IfNoneMatch='*'` marker under `auth/claim/`).
- Magic-link `returnUrl` must be same-origin or a relative path.
- `SESSION_SIGNING_KEY` / `ENCRYPTION_KEY` are fetched from Secrets Manager at cold start via `_load_key` (env holds only the secret ARNs: `SESSION_SECRET_ARN`, `ENCRYPTION_SECRET_ARN`), so the values aren't exposed by `GetFunctionConfiguration`. A direct env var of the same name still wins (tests/local).

## Storage
- `users/{md5(email)}/{type}/{objectId}.json` — object payload; `tokens/{token}.json` — `{s3_key}` index
- Content is AES-256-GCM encrypted at the app layer via `encrypt_content`/`decrypt_content` (key = SHA-256 of `ENCRYPTION_KEY`, format `g1:` + base64(nonce‖ciphertext)); objects written before the AES rollout are `base64(json)` and still decrypt. `totpSecret`/`recoveryCodes` are SSE-KMS-only (not yet app-encrypted). Confidentiality at rest also relies on S3 SSE-KMS.

## Conventions
- Every response goes through `cors_response` (or `redirect_response`).
- Ownership: S3 key must start with `users/{md5(normalized_email)}/` and `ownerEmail` must equal the session email.
- Always `normalize_email()` before comparing/storing; `hmac.compare_digest` for secret comparisons.
- Never log request bodies, sessions or secret content; never return `str(e)` to clients.
- Cleanup runs hourly via EventBridge invoking the Lambda with `{"trufoTask": "cleanup"}` (no HTTP route).
- New API route: add to `lambda_handler`, add a typed wrapper in `pwa/src/lib/api.ts`; `/{proxy+}` needs no template change.

## CI secrets
`AWS_ROLE_ARN`, `FROM_EMAIL`, `ADMIN_EMAIL`, optional `SES_EMAIL_DOMAIN`, `DOMAIN_NAME` + `CERTIFICATE_ARN`.
