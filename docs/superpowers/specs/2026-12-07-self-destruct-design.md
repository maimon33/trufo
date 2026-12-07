# Self-destruct after failed attempts — design

Date: 2026-12-07 · Size: small change

## Intent
Owner can make a secret delete itself after N wrong codes, so a leaked link can't be ground down by guessing.

## Goals
- Per-secret `maxFailedAttempts` (owner picks 3, 5 or 10; off by default).
- Counts, over the secret's whole life: wrong TOTP code, wrong backup code, wrong recipient email code.
- At N: secret + token index deleted; owner emailed "deleted after N failed attempts"; viewer gets 410 "This secret no longer exists."
- Owner sees the current failed-attempt count on the manage page.
- Owner UI: TOTP, approval, recipient email and self-destruct move into a collapsed **"Advanced security"** section on Create and edit; "Notify me when viewed" stays visible. Self-destruct shows only when TOTP or recipient email is ticked.

## Non-goals / decided
- Typing a wrong recipient address does **not** count (keeps the send endpoint oracle-free).
- An owner denying an approval request does **not** count.
- Today's 15-minute per-token lockout stays as is, alongside the lifetime count.

## Anti-goals
- Parallel guesses slipping past N.
- Count resetting by itself (e.g. via `auth/` 1-day lifecycle).

## Approaches considered
1. **Distinct marker per failure under `fails/{token}/` (chosen).** Same pattern as `auth/totp-fail/`, race-safe (each failure is its own write; count = list). Not under `auth/` so it never expires on its own.
2. Counter field on the object JSON. Rejected: read-modify-write, parallel guesses lose increments.
3. Markers under `users/{hash}/…`. Rejected: list-secrets would read them as objects.

## Design
- Stored as `maxFailedAttempts: int | None`, accepted on create/update as `3|5|10|0/null` (0/null = off); anything else 400. Cleared server-side when neither TOTP nor recipient email is on.
- One helper `record_failed_attempt(token, token_data, object_data) -> Optional[response]`, called at every point that today calls `record_totp_failure` for a wrong code. It writes `fails/{token}/{random}.json`, and if `maxFailedAttempts` is set and count ≥ N: deletes object + token index + `fails/{token}/`, emails the owner (metered as `email_type='self_destruct'`), returns 410.
- Markers are also deleted whenever the secret is deleted (owner delete, one-time read, expiry, hourly cleanup).
- list-secrets returns `failed_attempts` (count) and `max_failed_attempts`.
- Reports: add `self_destruct` to `EMAIL_TYPES`.

## Calls made by Claude (check these)
- N choices 3 / 5 / 10.
- Count is kept when the owner edits the setting; lowering N below the current count deletes on the next wrong code, not immediately.
- No S3 lifecycle rule on `fails/`; orphans only if a delete path is missed, so every delete path cleans it.
- Branch `feat/self-destruct` stacked on `feat/recipient-verification` (it counts recipient codes, so it needs that code).
