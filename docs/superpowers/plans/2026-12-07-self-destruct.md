# Self-Destruct After Failed Attempts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Owner can set a secret to delete itself after 3/5/10 wrong codes (TOTP, backup, recipient email code) over its lifetime.

**Architecture:** Each wrong code writes a distinct marker `fails/{token}/{random}.json` (race-safe count = list length). One helper replaces the three `record_totp_failure` call sites; on reaching `maxFailedAttempts` it deletes the secret, emails the owner and returns 410. Markers are removed on every delete path.

**Tech Stack:** Python Lambda (pytest+moto), React 18 + TS PWA.

**Spec:** `docs/superpowers/specs/2026-12-07-self-destruct-design.md`

## Global Constraints

- Branch `feat/self-destruct` (stacked on `feat/recipient-verification`); never push to `main`.
- Allowed values: `3`, `5`, `10`; `0`/`null` = off; anything else (incl. booleans) → 400 `{'error': 'Self-destruct must be 3, 5 or 10 attempts'}`.
- Wrong recipient address and approval denials never count.
- Destruct response: `410 {'error': 'This secret no longer exists'}`. Owner email subject `Trufo: "{name}" was deleted`, text `Your secret "{name}" was deleted after {N} failed attempts.`, `email_type='self_destruct'`.
- Existing 15-min per-token lockout unchanged.

## Review Focus

- Parallel wrong guesses at N-1 must not leave the secret alive → covered by counting via list after each distinct write (Task 1 `test_self_destruct_counts_distinct_markers`).
- Secret with self-destruct but TOTP/recipient later turned off → setting cleared (Task 1 `test_self_destruct_cleared_without_code_checks`).
- Deleting a secret any other way leaves no `fails/` markers → Task 1 `test_delete_paths_remove_fail_markers`.
- Correct code after some failures still works below N → Task 1 `test_self_destruct_below_limit_still_opens`.
- Lowering N below current count destroys on the next wrong code, not on save → Task 1 `test_self_destruct_lowered_limit_applies_on_next_failure`.

---

### Task 1: Backend

**Files:** Modify `src/lambda_function.py`, `src/reports.py`; Test `tests/test_lambda.py`, `tests/test_reports.py`

**Interfaces — Produces:**
- `set_max_failed_attempts(obj: dict, body: dict) -> Optional[dict]` — validates/applies `body['maxFailedAttempts']` if present; then pops `maxFailedAttempts` when neither `security_flags(obj)['totp']` nor `['recipient']`. Called in create/update after `set_recipient`.
- `fail_count(token: str) -> int` — `len(list_all(f'fails/{token}/')['Contents'])`.
- `delete_fail_markers(token: str) -> None` — deletes every key under `fails/{token}/`.
- `record_failed_attempt(token: str, object_data: dict) -> Optional[dict]` — calls `record_totp_failure(token)`; if `object_data.get('maxFailedAttempts')`: writes a marker, and when `fail_count >= N` deletes the object (s3 key from `tokens/{token}.json`), the token index and markers, emails the owner (skip for `anonymous@trufo.local`, swallow send errors), returns the 410. Replaces `record_totp_failure` in `check_totp_gate`, `verify_recipient`, and `get_object`'s TOTP branch; each site returns the helper's response when not None.
- list-secrets items gain `max_failed_attempts: Optional[int]` and `failed_attempts: int` (0 without listing when unset).
- `delete_fail_markers` is called in: `load_shared_object` expiry, one-time delete in `get_object`, `cleanup_expired_objects`, `delete_object` handler.
- `reports.EMAIL_TYPES` gains `'self_destruct'` (and its pinned test).

- [ ] **Step 1: Failing tests**

```python
def totp_secret(lf, n, **extra):
    _, created = create(lf, 'o@example.com', requireTotp=True, notifyOnView=False, content='s3cret', maxFailedAttempts=n, **extra)
    return created

def test_self_destruct_after_n_wrong_totp_codes(lf):
    obj = totp_secret(lf, 3)['object']
    assert [access(lf, obj, totpCode='000000')[0]['statusCode'] for _ in range(3)] == [403, 403, 410]
    assert access(lf, obj)[0]['statusCode'] == 404
    email = lf.ses_client.send_email.call_args.kwargs
    assert email['Destination']['ToAddresses'] == ['o@example.com'] and 'deleted after 3 failed attempts' in email['Message']['Body']['Text']['Data']
    assert lf.fail_count(obj['token']) == 0

def test_self_destruct_counts_recipient_codes(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    obj = recipient_secret(lf, maxFailedAttempts=3)['object']
    statuses = []
    for _ in range(3):
        _, data, code, _ = send_verification(lf, obj, 'r@example.com')
        statuses.append(access(lf, obj, recipientRequestId=data['requestId'], recipientCode=other_code(code))[0]['statusCode'])
    assert statuses == [403, 403, 410]

def test_self_destruct_ignores_wrong_address(lf, monkeypatch):
    monkeypatch.setattr(lf, 'RESEND_INTERVAL_SECONDS', 0)
    obj = recipient_secret(lf, maxFailedAttempts=3)['object']
    for _ in range(4):
        send_verification(lf, obj, 'x@example.com')
    assert lf.fail_count(obj['token']) == 0

def test_self_destruct_below_limit_still_opens(lf):
    created = totp_secret(lf, 3)
    access(lf, created['object'], totpCode='000000')
    assert access(lf, created['object'], totpCode=created['security']['recoveryCodes'][0])[1]['content'] == 's3cret'

def test_self_destruct_counts_distinct_markers(lf):
    obj = totp_secret(lf, 5)['object']
    for _ in range(2):
        access(lf, obj, totpCode='000000')
    assert lf.fail_count(obj['token']) == 2

@pytest.mark.parametrize('bad', [4, True, 'x', -1])
def test_self_destruct_rejects_invalid_values(lf, bad):
    assert create(lf, 'o@example.com', requireTotp=True, maxFailedAttempts=bad)[0]['statusCode'] == 400

def test_self_destruct_cleared_without_code_checks(lf):
    _, created = create(lf, 'o@example.com', maxFailedAttempts=3)
    assert owned_key(lf, 'o@example.com', created['object']['token'])['max_failed_attempts'] is None

def test_self_destruct_lowered_limit_applies_on_next_failure(lf):
    obj = totp_secret(lf, 10)['object']
    for _ in range(4):
        access(lf, obj, totpCode='000000')
    listed = owned_key(lf, 'o@example.com', obj['token'])
    assert listed['failed_attempts'] == 4 and listed['max_failed_attempts'] == 10
    update(lf, 'o@example.com', listed['s3_key'], maxFailedAttempts=3)
    assert access(lf, obj)[0]['statusCode'] == 403
    assert access(lf, obj, totpCode='000000')[0]['statusCode'] == 410

def test_delete_paths_remove_fail_markers(lf):
    obj = totp_secret(lf, 5)['object']
    access(lf, obj, totpCode='000000')
    key = owned_key(lf, 'o@example.com', obj['token'])['s3_key']
    call(lf, 'POST', '/api/delete-object', {'email': 'o@example.com', 'session': lf.generate_owner_session('o@example.com'), 's3Key': key})
    assert lf.fail_count(obj['token']) == 0
```

- [ ] **Step 2: Run** `pytest -q tests -k self_destruct` (and `delete_paths`) → FAIL.
- [ ] **Step 3: Implement** the Produces items; update `test_reports.py` email set.
- [ ] **Step 4: Run** `pytest -q tests` → all pass.
- [ ] **Step 5: Commit** `feat: self-destruct after N failed attempts`

---

### Task 2: PWA — "Advanced security" section

**Files:** Modify `pwa/src/components/SecurityOptions.tsx`, `pwa/src/pages/Create.tsx`, `pwa/src/pages/SecretDetail.tsx`, `pwa/src/types/index.ts`, `pwa/src/lib/api.ts`

**Interfaces:** Consumes create/update `maxFailedAttempts`, list `max_failed_attempts` / `failed_attempts`. Produces `SecurityOptions` props `maxFailed?: number`, `onMaxFailedChange?: (n: number) => void`; types `Secret.max_failed_attempts?: number | null`, `Secret.failed_attempts?: number`, `SecretUpdate.maxFailedAttempts?: number`, createObject `maxFailedAttempts?: number`.

- "Notify me when viewed" stays as is. Everything under "Viewer must" goes inside `<details>` with `<summary>Advanced security</summary>`, `open` initially when any of TOTP/approval/recipient/self-destruct is active.
- Inside, when `requireTotp || verifyEmail`: row "Delete after wrong attempts" with buttons `Off | 3 | 5 | 10` (`ttl-btn` style, 0 = Off) and sub-text `Wrong authenticator or email codes, counted over the secret's life`.
- Create: state `maxFailed` (0), sent as `maxFailedAttempts` when > 0.
- SecretDetail: init from `found.max_failed_attempts ?? 0`; send when changed; Access card shows ` · {failed_attempts} failed attempt(s)` when `max_failed_attempts` is set.

- [ ] **Step 1:** Implement.
- [ ] **Step 2: Verify** `npm --prefix pwa run build` → `✓ built`.
- [ ] **Step 3: Commit** `feat(pwa): advanced security section with self-destruct`

---

### Task 3: Docs

- [ ] CLAUDE.md Auth model bullet: self-destruct (`maxFailedAttempts` 3/5/10, `record_failed_attempt` at every wrong-code site, `fails/{token}/` markers outside `auth/`, removed on every delete path, wrong address and denials don't count). AI_STATE.md session log entry. Run tests + build. Commit `docs: self-destruct`.
