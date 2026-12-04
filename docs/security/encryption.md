# Encryption

## Secret content

- Content is encrypted in the Lambda with AES-256-GCM before it's written to S3. The key is derived from `ENCRYPTION_KEY`; each object gets a random nonce.
- The S3 bucket also encrypts everything with a stack-owned KMS key (SSE-KMS, yearly key rotation) and blocks public access.
- TOTP keys and backup codes are protected by SSE-KMS only.

## Keys

- `ENCRYPTION_KEY` (share links and content) and `SESSION_SIGNING_KEY` (sessions, approval links) are generated in Secrets Manager by the stack.
- The Lambda reads them at cold start; its environment holds only the secret ARNs, so the values don't appear in the function configuration.

## In transit

HTTPS only, through API Gateway (and Cloudflare for the custom domain).
