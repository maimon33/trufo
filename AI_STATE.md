# AI_STATE

## Purpose & stack
- Serverless secret-sharing: owners create time-limited secrets (string/boolean/toggle) and share a link; viewers need no account.
- Python 3.13 Lambda behind API Gateway (SAM), S3 + KMS storage, SES email, React/Vite PWA served by the same Lambda at `/app/`.
- Companion Chrome extension lives in a separate repo: `maimon33/chrome-extensions` (`trufo/`).

## Key files
- `src/lambda_function.py` — every HTTP route, auth, storage, PWA static serving, scheduled cleanup entry point
- `src/reports.py` — daily admin report Lambda (only deployed when `AdminEmail` is set)
- `sam/template.yaml` — all infra; secrets come from Secrets Manager dynamic references
- `pwa/src/lib/api.ts` — client contract for every API route
- `tests/` — pytest + moto; CI `test` job gates `deploy`
- `docs/` — human docs: deployment, API, operations, SES, `security/` (one file per topic); README is a short index
- `.github/workflows/deploy.yml` — push to `main` touching src/sam/pwa deploys to production
- `iam/github-deploy-policy.json` — source of truth for the hand-managed deploy role's inline policy (apply with `aws iam put-role-policy`)

## Conventions / decisions
- Owner auth = 24h HMAC-signed `session` (no server state); endpoints take `{email, session}`.
- Share-link secret = HMAC(`ENCRYPTION_KEY`, token:email:createdAt). Rotating `ENCRYPTION_KEY` invalidates every existing share link.
- OTP / magic-link challenges are S3 objects under `auth/` (1-day lifecycle); OTP allows 5 wrong attempts.
- Magic-link `returnUrl` must be same-origin (`get_base_url()`) or a relative path.
- Server-rendered pages were removed; `/`, `/create`, `/manage`, `/access/*` redirect into `/app/`.
- Cleanup is invoked by EventBridge with `{"trufoTask": "cleanup"}`; there is no HTTP cleanup route.
- Content is base64 at app level, not encrypted; at-rest protection is SSE-KMS.
- No debug logging of bodies/sessions/content; 500s never include `str(e)`.
- Lambdas log to `/trufo/<stack>/api` and `/trufo/<stack>/daily-report` (30-day retention).
- SAM is the only deployment path (Terraform/archive/local-dev removed).

## Known issues
- `sam validate --lint` flags pre-existing SES resources (`AWS::SES::Identity` type, ConfigurationSet properties); deploy would fail if `SES_EMAIL_DOMAIN` is set.
- OTP attempt counter is read-modify-write on S3 (not atomic). Resend is limited to one email per minute per address (OTP and magic link separately).
- `get_base_url()` is hard-coded to `https://trufo.maimons.dev`.
- API CORS allows only `get_base_url()`; the Chrome extension relies on its `host_permissions` instead. PWA static files still send `*`.
- Old auto-created `/aws/lambda/...` log groups (no retention) are not managed by the stack.

## Open items
- Planned features (each needs its own short design): status endpoint + adaptive polling so revoked/expired secrets vanish from open pages ("secret is no longer visible"), passphrase flag.
- Recipient verification minors (deferred from review):
  - Throttled send with TOTP on still spends a backup code.
  - Approval + recipient: a pending-request 429 consumes the recipient proof.
  - Approval expiry gives the viewer no notice.
  - Edit screen: "Verify their email" ticked with an empty field saves nothing, silently.
  - Wrong recipient codes feed the per-token lockout, so anyone with the link can lock out the real recipient for 15 min.
  - A matching address can be sent one email per minute for the whole TTL.
- Self-destruct minors (deferred from review):
  - Turning self-destruct off and on keeps the old count.
  - A correct read racing the self-destruct can write the deleted payload back (owner list shows it; the link stays dead).
  - A wrong guess racing the deletion can leave orphan `fails/` markers (no lifecycle rule on `fails/`).
  - `maxFailedAttempts` sent for a secret with no code check is accepted and silently dropped.
  - Simultaneous final guesses can each email the owner "deleted".
- View window / hold-to-view minors (deferred from review):
  - `holdToView` uses `bool()`, so `"false"` from an API caller turns it on (same as `oneTimeAccess`).
  - Hold-to-view needs a pointer; keyboard and screen-reader users can't see the value.
  - Manage page keeps a stale "Hide after" value in the form after one-time is turned off (server drops it).
  - Needs a real-device check of press-and-hold on iOS/Android.
  - Viewers on a cached old PWA build don't peek, so one-time secrets open without Reveal until the app updates.

## Session Log

### 2026-12-07 — View window and hold-to-view (branch `feat/view-window`)
- One-time secrets: owner "Hide after" 10s/30s/1m/5m; Access page Reveal step (via non-consuming `peek=true`), countdown, then the value is wiped. Any secret: "Hold to view" in Advanced security (masked until held, no copy/share, raw link refused). See CLAUDE.md auth model.
- New PWA components `HideAfter.tsx`, `SecretValue.tsx`.

### 2026-12-07 — Self-destruct after failed attempts (branch `feat/self-destruct`, stacked on `feat/recipient-verification` / PR #20)
- Per-secret `maxFailedAttempts` (see CLAUDE.md auth model); lifetime count via `fails/{token}/` markers; list-secrets returns `max_failed_attempts` / `failed_attempts`; report knows `self_destruct` emails.
- PWA: TOTP, approval, recipient email and self-destruct moved into a collapsed "Advanced security" section (`SecurityOptions`); manage page shows "k of N failed attempts".

### 2026-12-07 — Recipient email verification (branch `feat/recipient-verification`)
- New optional per-secret `recipientEmail` (see CLAUDE.md auth model); spec/plan in `docs/superpowers/specs|plans/`. Every view needs a code or link emailed to that address; the viewer must type the full address first and the reply never reveals a mismatch.
- `check_totp_gate()` extracted from `create_access_request` and reused by the new endpoint. `reports.py` knows the `recipient` label and `recipient_verification` email type.
- PWA: "Verify their email" in `SecurityOptions`; `components/RecipientVerify.tsx` on the Access page; email link proof (`rv`/`rsig`) is stripped from the URL after load.
- Agreed next (separate small designs): one-time view window (seconds/minutes, browser wipes value), status endpoint + adaptive polling so revoked/expired secrets vanish from open pages, passphrase flag.

### 2026-12-04 — Docs split; MED/LOW pentest fixes live; CSP nonce
- README cut to an index; deployment, API, operations, SES and `docs/security/` (one file per topic) under `docs/`. Security docs list controls only, never open findings (repo is public).
- Merged #12–#15 (security headers, `/api/info` removed, share secret in URL fragment, stage throttle 50 rps + 50 reserved concurrency, deploy `concurrency` guard). The guard works: superseded runs are cancelled, the latest deploys all of `main`.
- #17: PWA static files lacked the security headers. HTML responses now get a per-response `script-src` nonce; Cloudflare (Free plan, Bot Fight Mode, JS detections can't be disabled) copies it onto its injected inline scripts, including the ones it creates in its hidden iframe. Verified live: no CSP violations. Never add `'unsafe-inline'`.

### 2026-12-03 — Pentest remediation batch 2 (MED/LOW, PRs #12–#15)
- **M5 (#12)** — security headers on every response (`cors_response` + redirects): HSTS (host-only), `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and a CSP scoped to real usage (script-src self + Cloudflare beacon, img-src self+data: for QR, connect-src self+cloudflareinsights). CSP to be confirmed in Chrome post-deploy.
- **L1 (#13)** — removed the unauthenticated `/api/info/{token}` metadata endpoint (unused by the PWA; it leaked type/securityType/oneTimeAccess with no secret).
- **M1 (#14)** — share secret moved to the URL fragment (`#secret=`): backend `access_url` + `Create.tsx` emit it; `Access.tsx` reads the hash, falling back to `?secret=` for old links.
- **M3/M4 + deploy guard (#15)** — API stage throttle (`MethodSettings` 50 rps / 100 burst — the real rate limit; the usage-plan "kill switch" never applied to the public API); `ReservedConcurrentExecutions: 50` on the main Lambda (account limit 1000); `concurrency` group in `deploy.yml` so concurrent merges can't collide on the stack (as happened merging #7–#10).

### 2026-12-03 — Pentest remediation batch (PRs #7–#10 + live C1)

**C1 (CRITICAL) — applied to LIVE IAM, not a PR.** The deploy role `trufo-github-actions-role-prod` had an inline policy of `iam:*` (+14 other `service:*`) on `Resource:"*"`, assumable from any ref (`sub: repo:maimon33/trufo:*`); not in IaC. Applied the repo's `iam/github-deploy-policy.json` (scoped to `trufo-api-*`) as inline policy `trufo-github-actions-policy`, and tightened trust `sub` to exactly `repo:maimon33/trufo:ref:refs/heads/main`. CI only assumes it in the deploy job on push to main. Original admin policy backed up outside the repo.

**H1 (PR #9) — auth keys out of the Lambda env.** `SESSION_SIGNING_KEY`/`ENCRYPTION_KEY` were plaintext env vars (readable via `lambda:GetFunctionConfiguration`). `_load_key` now fetches them from Secrets Manager at cold start by ARN; env holds only `SESSION_SECRET_ARN`/`ENCRYPTION_SECRET_ARN`. A direct env var of the same name still wins (tests/local). Lambda role gains `secretsmanager:GetSecretValue` on the two ARNs. No rotation — existing sessions/links keep working.

**H2 (PR #10) — real content encryption.** `encrypt_content`/`decrypt_content` were base64 (not encryption). Now AES-256-GCM (key = SHA-256 of `ENCRYPTION_KEY`), format `g1:` + base64(nonce‖ciphertext); `decrypt_content` still reads legacy base64 objects, which migrate on next write. Added `cryptography` to `src/requirements.txt` + `tests/requirements.txt`. `totpSecret`/`recoveryCodes` remain SSE-KMS-only (follow-up).

**H3 (PR #7) — rate-limit the second factor.** No lockout on TOTP at `/api/objects` or `/api/access-requests` let a share-link holder brute-force the 6-digit code. Added per-token wrong-guess limit via distinct `auth/totp-fail/{token}/{window}/` markers (race-free, like `claim_once`); over `MAX_TOTP_ATTEMPTS` (10) per `TOTP_LOCKOUT_SECONDS` (900s) → 429.

**Metering (PR #8) — count every outbound action.** Magic-link emails bypassed the metered helper → now emit `EmailSent/magic_link`; `send_email` takes an explicit `email_type`. `reports.py` email breakdown adds `approval_request`; `get_metrics_by_dimension` uses real emitted values (`OBJECT_TYPES`, generated `SECURITY_LABELS`) instead of stale `['string','file']`/`['none','notice','totp']`, dropping zero rows. `ObjectToggled` now emitted on toggle-access.

### 2026-12-03 — Security fixes and cleanup (branch `security-fixes`)
- Removed unauthenticated routes (`/api/user-objects`, `DELETE /api/objects`, `/api/toggle`, `/api/check-auth`, `/api/cleanup`) and dead helpers.
- `ENCRYPTION_KEY` moved to a generated Secrets Manager secret; cert ARN and admin email no longer hard-coded (new CI secret `CERTIFICATE_ARN`).
- Retired `templates.py` (XSS, broken auth) in favour of PWA redirects.
- returnUrl allow-list, OTP attempt limit + constant-time compare, no body/secret logging, no error details to clients, log retention.
- S3 lifecycle (noncurrent versions, `auth/`), Bucket Key, python3.13, scoped report-Lambda IAM.
- Object limit/metrics use the session email; PWA create now sends `email` (was returning 401).
- Added pytest suite and CI test gate.
- Follow-up: deploying rotates `ENCRYPTION_KEY`, so all existing share links stop working; set `CERTIFICATE_ARN` secret before merging.
### 2026-12-03 — First successful deploy since May; deploy role fixed
- Every deploy from June to 2026-12-03 rolled back (generated secrets missing `SecretStringTemplate`; deploy role lacked KMS/Secrets Manager/WAF), while CI showed success because `sam deploy | grep` ran without `pipefail`. Both fixed; prod now runs this repo's code on python3.13 (stack `UPDATE_COMPLETE` 09:41 UTC).
- GitHub deploy role `trufo-github-actions-role-prod` (inline policy `trufo-github-actions-policy`) is no longer managed by any IaC (it came from the removed `terraform/`). Added `secretsmanager:*`, `kms:*`, `wafv2:*` by hand.
- Share links created before this deploy no longer work (ENCRYPTION_KEY rotated). Extension released as v1.0.3 with session auth.
### 2026-12-03 — Viewer fixes, owner approval, hardening, scoped deploy role (branch `fix-access-type`)
- Access API now returns `name`/`type` (string secrets were shown as TRUE). PWA shows the one-time warning; access-alert email says when a one-time secret was deleted.
- PWA `request()` throws `ApiError` with the response body; the TOTP prompt never appeared before because the 403 was thrown away.
- New `approval` security type (see CLAUDE.md auth model). PWA: Access page waiting state, `/approve/:requestId` page, Create option.
- One-time race closed with `claim_once`; resend throttle; constant-time TOTP/recovery checks; paginated listing (`list_all`); CORS limited to the app origin; Copy works for FALSE.
- Deploy role policy replaced with `iam/github-deploy-policy.json`: resources limited to the `trufo-api` stack (no route53, IAM only on `role/trufo-api-*`, S3 bucket-config only on the storage bucket). Derived from CloudTrail of the 2026-12-03 deploy and checked with `simulate-custom-policy`. It pins the API id `lcohyrzdy0`, usage plan `06ka9c` and KMS key `bbef4fb4…`: if those are replaced, update the policy.
- Blank page after deploys: `sw.js` was cache-first for `index.html` and never changed (Vite `define` doesn't touch `public/`), so browsers kept an `index.html` pointing at deleted assets, and the server answered those with HTML. Now navigations are network-first and missing `/app/assets/*` returns 404.
### 2026-12-03 — TOTP QR codes and full secret editing (branch `totp-qr-edit`)
- `update-object` takes any of `name`, `content`, `ttlHours` (new expiry counted from now), `oneTimeAccess`, `securityType` (type is fixed). Switching to `totp` creates a new key + backup codes and returns them as `security` (same shape as create); switching away clears them. Token, S3 key and share link never change.
- `totp_uri()` builds the `otpauth://` link (name URL-encoded); list-secrets returns it as `totp_qr`. PWA renders it with `components/TotpSetup.tsx` (`qrcode` package) on the create result, the manage page (`/secret/:token`, now the full edit form) and the My Secrets TOTP reveal.
- `Home.tsx` still holds an unused inline edit form (`editing` is never set true); left as is.
### 2026-12-03 — Security as combinable flags; backup codes usable by viewers (branch `security-options`)
- Single `securityType` replaced by `notifyOnView` / `requireTotp` / `requireApproval` on new and edited objects; legacy objects are mapped on read (`security_flags`), not migrated. API create/update accept the flags (create still accepts `securityType`; with neither, default is notify only, which the Chrome extension relies on). list-secrets returns `notify_on_view`, `require_totp`, `require_approval`; info/list-objects/metrics keep a `securityType` label like `totp+approval`.
- PWA: `components/SecurityOptions.tsx` ("Notify me when viewed" + "Viewer must" checkboxes) on Create and the manage page. Expiry button "Keep" renamed "No change". Manage page no longer repeats the name.
- Viewer code field accepts backup codes (`XXXX-XXXX`); before, it only took 6 digits, so backup codes were unusable.
