# API

All routes are served by the one Lambda in `src/lambda_function.py`. The typed client contract, with request and response shapes, is `pwa/src/lib/api.ts`.

Owner routes take `{email, session}` in the JSON body; `session` comes from sign-in.

## Sign-in

| Route | |
|---|---|
| `POST /api/validate-email` | Email a 6-digit code |
| `POST /api/verify-code` | Exchange the code for a session |
| `POST /api/send-magic-link` | Email a sign-in link |
| `POST /api/verify-magic-link` | Exchange the link token for a session |

## Owner

| Route | |
|---|---|
| `POST /api/objects` | Create a secret (`name`, `type`, `content`, `ttlHours`, security flags) |
| `POST /api/list-secrets` | List your secrets |
| `POST /api/list-objects` | List your objects (summary) |
| `POST /api/get-object-content` | Read one of your secrets |
| `POST /api/update-object` | Edit name, content, expiry, one-time or security |
| `POST /api/delete-object` | Delete a secret |
| `POST /api/regenerate-recovery-codes` | New TOTP backup codes |
| `POST /api/access-requests/{id}/decision` | Approve or deny a viewer |

## Viewer

| Route | |
|---|---|
| `GET /api/objects?token=…&secret=…` | Read a shared secret (add `totp` or `requestId` when required) |
| `GET /api/access/{token}?secret=…` | Same, token in the path |
| `POST /api/access-requests` | Ask the owner for approval |
| `GET /api/access-requests/{id}` | Poll an approval request |

## Pages

`/app/` serves the PWA. `/`, `/create`, `/manage` and `/access/{token}` redirect into it.
