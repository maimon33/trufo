# Share links

A share link is `/access/{token}#secret=…`. The secret sits in the URL fragment, which browsers never send to the server, so it stays out of access logs, proxies and `Referer` headers; the app sends it to the API itself. Older `?secret=` links still work.

 The secret is `HMAC-SHA256(ENCRYPTION_KEY, "{token}:{email}:{createdAt}")`, so it can't be guessed from the token and isn't stored anywhere. Rotating `ENCRYPTION_KEY` invalidates every link.

## Viewer checks

Each secret can combine any of these; with none, anyone holding the link can read it.

| Check | Effect |
|---|---|
| Notify on view | The owner is emailed on every read |
| TOTP | The viewer must enter the owner's authenticator code or a one-time backup code |
| Approval | The owner receives an email and approves each view |

- **TOTP**: wrong codes are limited per link (10 per 15 minutes); beyond that the link answers 429. Each of the 8 backup codes works once.
- **Approval**: the owner decides with a POST from the approval page, never a GET, so mail scanners can't approve. One approval allows one view; requests expire after 15 minutes. With TOTP as well, the code is checked before the owner is emailed.

## One-time reads and expiry

- A one-time secret is deleted after its first read. Reads are claimed atomically (S3 conditional write), so two simultaneous requests can't both succeed.
- Every secret has an expiry (1 hour to 1 year). Expired objects are refused on read and removed by an hourly cleanup.
