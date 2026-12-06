# Recipient Email Verification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Owner can name a recipient email on a secret; every view requires the viewer to prove control of that inbox via an emailed 6-digit code or link.

**Architecture:** New `recipientEmail` field on the object (app-encrypted), surfaced as a `recipient` flag by `security_flags()`. A new `POST /api/recipient-verifications` creates a 15-min one-use request under `auth/recipient/` and emails code + signed link only when the typed address matches. `get_object` (and `create_access_request`, when approval is also on) accept the request id plus code or signature, claim it with `claim_once`, and release one view.

**Tech Stack:** Python 3 Lambda (boto3, moto+pytest), React 18 + TS + Vite PWA.

**Spec:** `docs/superpowers/specs/2026-12-06-recipient-email-verification-design.md`

## Global Constraints

- Work on branch `feat/recipient-verification`; never push to `main` (push to main deploys prod).
- Every response through `cors_response`; never return `str(e)`; never log emails, codes or request bodies.
- `normalize_email()` before compare/store; `hmac.compare_digest` for code, address and signature comparisons.
- Mask format: first char of local part + `***@` + first char of domain + `***.` + last label of domain, e.g. `john.doe@example.com` → `j***@e***.com`.
- Send response copy, identical for match and mismatch: `If that address is correct, we've sent it an email to open the secret.`
- Request lifetime `APPROVAL_WINDOW_SECONDS` (900); send throttle `is_resend_throttled('recipient', token)` (60s, per token); wrong codes share the per-token `record_totp_failure` / `totp_locked_out` lockout (`MAX_TOTP_ATTEMPTS` per `TOTP_LOCKOUT_SECONDS`, 429).
- Email never contains the secret value.
- Objects without `recipientEmail` behave exactly as today.

## Review Focus

- Mixed-case / whitespace typed address (`  John.Doe@Example.com `) must match a stored `john.doe@example.com` → Task 2 test `test_recipient_address_match_is_normalized`.
- Wrong address must leave no observable difference (status, body, timing of email) and no email → Task 2 `test_recipient_wrong_address_sends_nothing_same_response`.
- Code and link for one request: whichever is used first wins, the other fails → Task 2 `test_recipient_code_and_link_share_one_claim`.
- A request id minted for token A must not unlock token B → Task 2 `test_recipient_request_bound_to_token`.
- Owner turning recipient off on edit must make the link open without verification; changing it must stop old address → Task 1 `test_update_sets_changes_and_clears_recipient`.

---

### Task 1: Store, edit and list the recipient email

**Files:**
- Modify: `src/lambda_function.py` (`security_flags` ~L560, `create_object` ~L1140–1200, `update_object` ~L1774, list-secrets item ~L1030)
- Test: `tests/test_lambda.py`

**Interfaces:**
- Produces:
  - `mask_email(email: str) -> str`
  - `set_recipient(obj: dict, body: dict) -> Optional[dict]` — no-op if `'recipientEmail'` not in body; falsy value removes the field; invalid address returns `cors_response(400, {'error': 'Invalid recipient email'})`; else stores `encrypt_content(normalize_email(v))` in `obj['recipientEmail']`.
  - `recipient_email(obj: dict) -> Optional[str]` — decrypted, or None.
  - `security_flags(obj)` result gains key `'recipient': bool(obj.get('recipientEmail'))` in both the flags and legacy branches.
  - Create response `object.recipientHint: Optional[str]` (masked); list-secrets item `recipient_email: Optional[str]` (plain, owner only).

- [ ] **Step 1: Create branch** — `git checkout -b feat/recipient-verification`

- [ ] **Step 2: Write failing tests**

```python
def test_mask_email(lf):
    assert lf.mask_email('john.doe@example.com') == 'j***@e***.com'
    assert lf.mask_email('a@b.co.uk') == 'a***@b***.uk'

def test_create_with_recipient_stores_encrypted_and_lists_it(lf):
    _, created = create(lf, 'o@example.com', recipientEmail=' Bob@Example.com ')
    assert created['object']['recipientHint'] == 'b***@e***.com'
    raw = lf.s3_client.get_object(Bucket='trufo-test', Key=owned_key(lf, 'o@example.com', created['object']['token']))['Body'].read().decode()
    assert 'bob@example.com' not in raw
    _, listed = call(lf, 'POST', '/api/list-secrets', {'email': 'o@example.com', 'session': lf.generate_owner_session('o@example.com')})
    assert listed['secrets'][0]['recipient_email'] == 'bob@example.com'

@pytest.mark.parametrize('bad', ['nope', 'a@b', 123])
def test_invalid_recipient_rejected(lf, bad):
    assert create(lf, 'o@example.com', recipientEmail=bad)[0]['statusCode'] == 400

def test_update_sets_changes_and_clears_recipient(lf):
    _, created = create(lf, 'o@example.com')
    key = owned_key(lf, 'o@example.com', created['object']['token'])
    update(lf, 'o@example.com', key, recipientEmail='r@example.com')
    assert access(lf, created['object'])[1]['requiresRecipient']
    update(lf, 'o@example.com', key, recipientEmail='')
    assert access(lf, created['object'])[0]['statusCode'] == 200
```
(The `requiresRecipient` assertion passes only after Task 2; mark that test `xfail(strict=True)` here and remove the marker in Task 2.)

- [ ] **Step 3: Run** `pytest -q tests -k "mask_email or recipient"` — expect FAIL (`mask_email` undefined).

- [ ] **Step 4: Implement** the Produces items. Address validation: `re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', v)` on the stripped string; non-str → 400. Call `set_recipient` in `create_object` and `update_object` before the `put_object`, returning its error if any. Add `'recipientHint'` to the create response and `'recipient_email'` to list-secrets items.

- [ ] **Step 5: Run** `pytest -q tests` — all pass (one xfail).

- [ ] **Step 6: Commit** `feat: store recipient email on secrets`

---

### Task 2: Verification endpoint and access gate

**Files:**
- Modify: `src/lambda_function.py` (route in `lambda_handler` ~L400; new functions after `create_access_request`; `get_object` gate ~L1375; `approval_signature` neighbour)
- Test: `tests/test_lambda.py`

**Interfaces:**
- Consumes: `recipient_email`, `mask_email`, `security_flags()['recipient']` from Task 1.
- Produces:
  - Route `POST /api/recipient-verifications` body `{token, secret, email, totpCode?}` → `202 {requestId, expires, message}`; `400` if the secret has no recipient; `429` when throttled or TOTP-locked.
  - `recipient_signature(request_id: str) -> str` — `HMAC(SESSION_SIGNING_KEY, f'recipient:{request_id}')` hex.
  - `check_totp_gate(token: str, token_data: dict, object_data: dict, code: Optional[str]) -> Optional[dict]` — the lockout + `check_totp` + `record_totp_failure` + persist-object block now inline in `create_access_request`, extracted unchanged and reused there.
  - `verify_recipient(token: str, object_data: dict, params: dict) -> Optional[dict]` — reads `recipientRequestId`, `recipientCode`, `recipientSig`; None on success (request claimed and deleted), else error response.
  - Challenge body (403): `{'error': 'Email verification required', 'requiresRecipient': True, 'recipientHint': mask, 'requiresTOTP': flags['totp']}`.
  - Email link: `{get_base_url()}/app/access/{token}#secret={access_secret}&rv={request_id}&rsig={sig}`; email text contains `Your code: {code}`.

Record `auth/recipient/{request_id}`: `{token, code, expires, real}` where `code = f'{secrets.randbelow(10**6):06d}'` and `real` is whether the address matched. A record is written on mismatch too (never emailed), so the response is identical.

`verify_recipient` order: locked out → 429; missing params / record missing, expired or `record['token'] != token` → challenge; `recipientCode` given and not `compare_digest(code, record['code'])` → `record_totp_failure(token)`, 403 `{'error': 'Invalid code', 'requiresRecipient': True}`; `recipientSig` given and (not `record['real']` or sig mismatch) → 403 challenge; `not claim_once(f'recipient-{request_id}')` → challenge; else delete record, return None.

`get_object` gate becomes: `if approval: …existing…` / `elif recipient: verify_recipient(...)` / `elif totp: …existing…`. TOTP is checked at send time, so a verified view skips it.

- [ ] **Step 1: Write failing tests** (helper + cases)

```python
def send_verification(lf, obj, email, **extra):
    lf.ses_client.send_email.reset_mock()
    response, data = call(lf, 'POST', '/api/recipient-verifications',
                          {'token': obj['token'], 'secret': obj['accessSecret'], 'email': email, **extra})
    sent = lf.ses_client.send_email.call_args
    text = sent.kwargs['Message']['Body']['Text']['Data'] if sent else ''
    code = text.split('Your code: ')[1][:6] if text else None
    rsig = text.split('rsig=')[1].split()[0] if text else None
    return response, data, code, rsig

def recipient_secret(lf, **extra):
    _, created = create(lf, 'o@example.com', recipientEmail='r@example.com', notifyOnView=False, content='s3cret', **extra)
    return created

def test_recipient_access_requires_verification(lf):
    response, data = access(lf, recipient_secret(lf)['object'])
    assert response['statusCode'] == 403 and data['requiresRecipient'] and data['recipientHint'] == 'r***@e***.com'

def test_recipient_code_unlocks_one_view(lf):
    obj = recipient_secret(lf)['object']
    response, data, code, _ = send_verification(lf, obj, 'r@example.com')
    assert response['statusCode'] == 202
    assert lf.ses_client.send_email.call_args.kwargs['Destination']['ToAddresses'] == ['r@example.com']
    assert 's3cret' not in str(lf.ses_client.send_email.call_args)
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode='000000' if code != '000000' else '111111')[0]['statusCode'] == 403
    response, result = access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)
    assert response['statusCode'] == 200 and result['content'] == 's3cret'
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403

def test_recipient_wrong_address_sends_nothing_same_response(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    obj = recipient_secret(lf)['object']
    wrong, wrong_data, code, _ = send_verification(lf, obj, 'x@example.com')
    lf.ses_client.send_email.assert_not_called()
    right, right_data, _, _ = send_verification(lf, obj, 'r@example.com')
    assert wrong['statusCode'] == right['statusCode'] == 202
    assert wrong_data.keys() == right_data.keys() and wrong_data['message'] == right_data['message']

def test_recipient_address_match_is_normalized(lf):
    obj = recipient_secret(lf)['object']
    send_verification(lf, obj, '  R@Example.COM ')
    lf.ses_client.send_email.assert_called_once()

def test_recipient_link_sig_unlocks(lf):
    obj = recipient_secret(lf)['object']
    _, data, _, rsig = send_verification(lf, obj, 'r@example.com')
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientSig='forged')[0]['statusCode'] == 403
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientSig=rsig)[1]['content'] == 's3cret'

def test_recipient_code_and_link_share_one_claim(lf):
    obj = recipient_secret(lf)['object']
    _, data, code, rsig = send_verification(lf, obj, 'r@example.com')
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientSig=rsig)[0]['statusCode'] == 200
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403

def test_recipient_request_bound_to_token(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    a, b = recipient_secret(lf)['object'], recipient_secret(lf)['object']
    _, data, code, _ = send_verification(lf, a, 'r@example.com')
    assert access(lf, b, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 403

def test_recipient_send_is_throttled_even_for_wrong_address(lf):
    obj = recipient_secret(lf)['object']
    send_verification(lf, obj, 'x@example.com')
    assert send_verification(lf, obj, 'r@example.com')[0]['statusCode'] == 429

def test_recipient_wrong_codes_lock_out(lf):
    obj = recipient_secret(lf)['object']
    _, data, code, _ = send_verification(lf, obj, 'r@example.com')
    wrong = '000000' if code != '000000' else '111111'
    for _ in range(lf.MAX_TOTP_ATTEMPTS):
        access(lf, obj, recipientRequestId=data['requestId'], recipientCode=wrong)
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[0]['statusCode'] == 429

def test_recipient_with_totp_needs_code_before_email(lf):
    created = recipient_secret(lf, requireTotp=True)
    obj = created['object']
    assert send_verification(lf, obj, 'r@example.com')[0]['statusCode'] == 403
    lf.ses_client.send_email.assert_not_called()
    _, data, code, _ = send_verification(lf, obj, 'r@example.com', totpCode=created['security']['recoveryCodes'][0])
    assert access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)[1]['content'] == 's3cret'

def test_recipient_raw_access_is_refused(lf):
    assert access(lf, recipient_secret(lf)['object'], raw='true')[0]['statusCode'] == 403
```

- [ ] **Step 2: Run** `pytest -q tests -k recipient` — expect FAIL (404 route / no gate).

- [ ] **Step 3: Implement** the Produces items above; register the route in `lambda_handler` next to `/api/access-requests`. Email subject `Trufo: verify to open "{name}"`; text and HTML give the code, the button link, and "expires in 15 minutes"; `email_type='recipient_verification'`; `html.escape` the name and link. Remove the Task 1 `xfail` marker.

- [ ] **Step 4: Run** `pytest -q tests` — all pass.

- [ ] **Step 5: Commit** `feat: recipient email verification gate`

---

### Task 3: Recipient combined with approval and notify

**Files:**
- Modify: `src/lambda_function.py` (`create_access_request`, approval 403 in `get_object`, notify email in `get_object`)
- Test: `tests/test_lambda.py`

**Interfaces:**
- Consumes: `verify_recipient`, `check_totp_gate` from Task 2.
- Produces: `POST /api/access-requests` accepts `recipientRequestId` + `recipientCode|recipientSig`; approval 403 body adds `requiresRecipient` and (when true) `recipientHint`.

`create_access_request`: `if flags['recipient']: err = verify_recipient(token, object_data, body)` replaces the TOTP gate (TOTP was checked at send); `elif flags['totp']: err = check_totp_gate(...)`. Notify text appends ` by the verified recipient` before the period when `flags['recipient']`.

- [ ] **Step 1: Write failing tests**

```python
def test_recipient_and_approval_together(lf):
    obj = recipient_secret(lf, requireApproval=True)['object']
    response, data = access(lf, obj)
    assert data['requiresApproval'] and data['requiresRecipient']
    base = {'token': obj['token'], 'secret': obj['accessSecret']}
    assert call(lf, 'POST', '/api/access-requests', base)[0]['statusCode'] == 403
    _, ver, code, _ = send_verification(lf, obj, 'r@example.com')
    lf.ses_client.send_email.reset_mock()
    response, req = call(lf, 'POST', '/api/access-requests', {**base, 'recipientRequestId': ver['requestId'], 'recipientCode': code})
    assert response['statusCode'] == 201
    assert lf.ses_client.send_email.call_args.kwargs['Destination']['ToAddresses'] == ['o@example.com']
    sig = lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data'].split('?sig=')[1].split()[0]
    call(lf, 'POST', f"/api/access-requests/{req['requestId']}/decision", {'sig': sig, 'decision': 'approve'})
    assert access(lf, obj, requestId=req['requestId'])[1]['content'] == 's3cret'

def test_notify_mentions_verified_recipient(lf):
    _, created = create(lf, 'o@example.com', recipientEmail='r@example.com', notifyOnView=True)
    obj = created['object']
    _, data, code, _ = send_verification(lf, obj, 'r@example.com')
    access(lf, obj, recipientRequestId=data['requestId'], recipientCode=code)
    assert 'verified recipient' in lf.ses_client.send_email.call_args.kwargs['Message']['Body']['Text']['Data']
```

- [ ] **Step 2: Run** `pytest -q tests -k "approval_together or verified_recipient"` — expect FAIL.
- [ ] **Step 3: Implement** as above.
- [ ] **Step 4: Run** `pytest -q tests` — all pass.
- [ ] **Step 5: Commit** `feat: recipient verification with approval and notify`

---

### Task 4: PWA — owner side (create, edit)

**Files:**
- Modify: `pwa/src/types/index.ts`, `pwa/src/lib/api.ts`, `pwa/src/components/SecurityOptions.tsx`, `pwa/src/pages/Create.tsx`, `pwa/src/pages/SecretDetail.tsx`

**Interfaces:**
- Consumes: create body `recipientEmail`, response `object.recipientHint`; list item `recipient_email`; update body `recipientEmail` (`''` clears).
- Produces:
  - Types: `CreateResult.recipientHint?: string | null`; `Secret.recipient_email?: string | null`; `SecretUpdate.recipientEmail?: string`; `createObject` data gains `recipientEmail?: string`.
  - `SecurityOptions` new optional props `recipient?: string`, `onRecipientChange?: (v: string) => void`. When provided, a third "Viewer must" checkbox **"Verify their email"** appears; ticked shows an email input (`type="email"`, placeholder `recipient@example.com`); unticked sets `''`. The "Nothing ticked" hint accounts for it.

- [ ] **Step 1:** Implement types, `api.createObject` field, `SecurityOptions` props.
- [ ] **Step 2:** `Create.tsx`: hold `recipient` state, pass to `SecurityOptions`, send `recipientEmail` only when non-empty; on success under the link show `Opens only after {recipientHint} verifies by email.` when present.
- [ ] **Step 3:** `SecretDetail.tsx`: init from `found.recipient_email ?? ''`; on save include `recipientEmail` only if it differs from the loaded value.
- [ ] **Step 4: Verify** `npm --prefix pwa run build` — succeeds with no TS errors.
- [ ] **Step 5: Commit** `feat(pwa): recipient email option on create and edit`

---

### Task 5: PWA — viewer side (access page)

**Files:**
- Create: `pwa/src/components/RecipientVerify.tsx`
- Modify: `pwa/src/lib/api.ts`, `pwa/src/pages/Access.tsx`

**Interfaces:**
- Consumes: Task 2/3 endpoints and 403 bodies.
- Produces:
  - `type RecipientProof = { requestId: string; code?: string; sig?: string }` (in `types/index.ts`).
  - `api.sendRecipientVerification(token, secret, email, totpCode?) => {requestId, expires, message}`.
  - `api.accessObject(token, secret?, totpCode?, requestId?, recipient?: RecipientProof)` and `api.requestAccess(token, secret, totpCode?, recipient?: RecipientProof)` map proof to `recipientRequestId` / `recipientCode` / `recipientSig`.
  - `RecipientVerify` props `{ hint: string; needsTotp: boolean; onSend: (email: string, totp?: string) => Promise<string /*requestId*/>; onCode: (requestId: string, code: string) => void; error: string }`. Two states:
    - ask: text `This secret is for {hint}. Enter the full address to receive a verification email.`, email input, TOTP `CodeInput` when `needsTotp`, **Send** button.
    - sent: the server's `message`, a 6-digit input (`/^\d{6}$/`), **Open secret** button, and a "Send again" link back to ask.

`Access.tsx`: on a 403 with `requiresRecipient`, render `RecipientVerify`. On code submit: if the secret also requires approval, call `requestAccess` with the proof and enter the existing pending state; else call `load` with the proof. On mount, if the fragment has `rv` and `rsig`, use them as the proof for the first `load` (or `requestAccess` when the challenge says approval), then strip `rv`/`rsig` from the hash with `history.replaceState`, keeping `secret`.

- [ ] **Step 1:** Implement api changes and `RecipientVerify`.
- [ ] **Step 2:** Wire into `Access.tsx` as above.
- [ ] **Step 3: Verify** `npm --prefix pwa run build` passes; then `npm --prefix pwa run dev` against the deployed API is not possible from a branch, so check behavior by reading the final component once more against the Task 2 contract (field names, status codes).
- [ ] **Step 4: Commit** `feat(pwa): recipient verification on access page`

---

### Task 6: Docs

**Files:**
- Modify: `CLAUDE.md` (Auth model), `AI_STATE.md` (conventions + Session Log)

- [ ] **Step 1:** CLAUDE.md Auth model: add a bullet — recipient email (`recipientEmail`, app-encrypted, exposed as `security_flags()['recipient']`): viewer types the full address at `POST /api/recipient-verifications`; email (code + `#…&rv=&rsig=` link, `rsig = HMAC(SESSION_SIGNING_KEY, recipient:{id})`) sent only on match, identical response either way; one request = one view via `claim_once`; TOTP checked at send; with approval the recipient verifies before the owner email.
- [ ] **Step 2:** AI_STATE.md: same convention line; Session Log entry `### 2026-12-07 — recipient email verification`.
- [ ] **Step 3: Run** `pytest -q tests` and `npm --prefix pwa run build` — both pass.
- [ ] **Step 4: Commit** `docs: recipient email verification`
