# Recipient email verification — design

Date: 2026-12-06 · Size: small-to-medium change (one new security flag, reusing the approval flow)

## Intent
General capability expansion. Let the owner name the recipient's email when creating a secret; every view
requires the viewer to prove control of that inbox (6-digit code or emailed link).

## Goals
- New per-object security flag, combinable with `notifyOnView`, `requireTotp`, `requireApproval`.
- Verification on **every view** (one verification = one view).
- Single share link, unchanged format. The existing Access page is the gateway; no second "value" link.
- Viewer must type the recipient address (shown fully masked) before any email is sent.
- No oracle: the response to "send" never reveals whether the typed address matched.

## Non-goals
- Verified sessions spanning multiple views.
- Multiple recipients per secret.
- Working with `raw=true` / curl (needs a human; returns the same 403 challenge as today's flags).

## Anti-goals
- Viewer can cause mail to any address other than the one the owner set.
- Secret value appears in the email.
- Endpoint usable to confirm/enumerate the recipient address.

## Approaches considered
1. **Request flow modeled on approval (chosen).** Viewer requests verification → recipient gets code + link → either unlocks one view. Reuses approval request records, 15-min expiry, `claim_once`, polling.
2. Link-only email. Rejected: if mail is read on another device, the original tab can't complete.
3. Separate gateway and value links. Rejected: no security gain, two links to leak.

## Flow
```
Viewer opens /app/access/{token}#secret=…
  → API 403 {requiresRecipient: true, recipientHint: "j***@e***.com"}
  → Page: "This secret is for j***@e***.com. Enter the full address to receive a verification email."
          [email field] [Send]
  → API always answers the same: "If that address is correct, we've sent it an email to open the secret."
     (email sent only when it matches the stored address, after normalize_email + compare_digest)
  → Page shows code input regardless of match
     a) code typed here       → value shown in this tab
     b) "Open secret" in mail → /app/access/{token}#secret=…&rv={requestId}&sig=… → value shown in that browser
```
- Email contains a 6-digit code and the button link; never the value.
- Request: stored under `auth/` (lifecycle cleanup), expires in 15 min, one use. Code and link share one request; whichever is used first claims it via `claim_once`, the other then fails.
- `sig = HMAC(SESSION_SIGNING_KEY, "recipient:{requestId}")`, checked with `compare_digest`.
- Wrong codes: per-token lockout, same mechanism and limits as TOTP (429 over limit).
- Sends: rate-limited per token (matching or not, so the limit leaks nothing).

## Combinations
- + TOTP: TOTP code checked before any email is sent (as approval does today); verified view skips TOTP.
- + approval: recipient verifies first, then the owner gets the approve/deny email.
- + notify: owner alert notes the view was by the verified recipient.

## Owner side
- Create screen: optional "Recipient email" in security options. Success screen shows the same single link plus "Opens only after j***@e***.com verifies by email."
- Edit screen: change or remove the recipient email.
- Stored as `recipientEmail` (normalized) via `apply_security()`; `security_flags()` exposes it. Old objects unaffected (flag absent = off).

## Calls made by Claude (check these)
- Mask format: first letter of local part + `***` + `@` + first letter of domain + `***` + TLD (fixed star count, so length isn't leaked).
- Page wording says "an email to open the secret" rather than "email with the secret", since the value is never mailed.
- Send rate limit and code lockout reuse existing constants (`MAX_TOTP_ATTEMPTS`, `TOTP_LOCKOUT_SECONDS`); resend throttle reuses `is_resend_throttled`.
- `recipientEmail` stored app-encrypted (`encrypt_content`) since it's PII in the object.

## Left to the builder
- Exact endpoint names (likely extend `/api/access-requests` with a `kind`, or add `/api/recipient-verifications`).
- PWA component structure; tests mirroring the approval tests.

## Later (separate small designs, agreed order after this)
- One-time view window (seconds/minutes, browser wipes the value).
- Status endpoint + adaptive polling so revoked/expired secrets disappear from open pages.
- Passphrase flag.
