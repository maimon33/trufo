# Authentication

Owners sign in with their email; there are no passwords. Viewers never sign in.

## Sign-in

- **Email code**: 6 digits, valid 5 minutes, 5 wrong attempts allowed.
- **Magic link**: valid 10 minutes, single use. Its `returnUrl` must be same-origin or a relative path, so it can't redirect elsewhere.
- One email per address per minute for each method.
- Pending challenges are stored in S3 under `auth/` and expire after a day.

## Sessions

- A successful sign-in returns a session signed with HMAC-SHA256 (`SESSION_SIGNING_KEY`), valid 24 hours. The server keeps no session state.
- Every owner route checks the session, and the object's owner must equal the session's email.
- Secrets are compared in constant time (`hmac.compare_digest`).
