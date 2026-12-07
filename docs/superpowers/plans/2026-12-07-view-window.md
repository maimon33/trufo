# View Window and Hold-to-View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One-time secrets can hide from the viewer's screen N seconds after a Reveal click; any secret can require hold-to-view (blurred, no copy, no raw link).

**Architecture:** Two object fields (`viewSeconds`, `holdToView`) validated in one helper; a non-consuming `peek=true` branch in `get_object`; the PWA Access page peeks, shows a Reveal screen for unchecked one-time secrets, and renders the value through a new `SecretValue` component handling countdown and hold.

**Tech Stack:** Python Lambda (pytest+moto), React 18 + TS PWA.

**Spec:** `docs/superpowers/specs/2026-12-07-view-window-design.md`

## Global Constraints

- Branch `feat/view-window`; never push to `main`.
- `viewSeconds` ∈ {10, 30, 60, 300}; `0`/`null` = off; anything else (incl. booleans) → 400 `{'error': 'Hide after must be 10, 30, 60 or 300 seconds'}`; dropped when `oneTimeAccess` is false.
- Raw with hold-to-view → 403 `{'error': 'This secret can only be viewed in the browser'}`, before any gate.
- Expired message: `Time's up. This secret is gone.`
- Hold-to-view option sub-text: `Value stays blurred until the viewer holds it. Disables copy and makes viewing harder for them.`

## Review Focus

- Peek must not consume: one-time secret still readable after peek → `test_peek_does_not_consume`.
- Peek on a wrong secret/expired link must still 404/410 → `test_peek_requires_valid_link`.
- Raw on hold-to-view TOTP secret must not spend a code or count a failure → `test_raw_refused_for_hold_to_view` (asserts `fail_count == 0` with `maxFailedAttempts`).
- Turning one-time off on edit clears `viewSeconds` → `test_view_seconds_dropped_without_one_time`.
- Countdown reaching zero clears the value from React state, not just CSS (Task 2, manual check).

---

### Task 1: Backend

**Files:** Modify `src/lambda_function.py`, Test `tests/test_lambda.py`

**Produces:**
- `VIEW_SECONDS_CHOICES = (10, 30, 60, 300)`
- `set_view_options(obj: dict, body: dict) -> Optional[dict]` — applies `viewSeconds` (validated) and `holdToView` (`bool`) if present; pops `viewSeconds` when not `oneTimeAccess`. Chained after `set_max_failed_attempts` in create and update (update sets `oneTimeAccess` first, as today).
- `get_object`: after `load_shared_object` and the name check: if `peek == 'true'` → 200 `{'oneTime', 'viewSeconds', 'holdToView', 'requiresCheck'}` (`requiresCheck` = any of totp/approval/recipient); if `raw == 'true'` and `holdToView` → 403. View response adds `viewSeconds`, `holdToView`.
- Create response object adds `viewSeconds`, `holdToView`; list-secrets adds `view_seconds`, `hold_to_view`.

- [ ] **Step 1: Failing tests**

```python
def test_peek_does_not_consume(lf):
    _, created = create(lf, 'o@example.com', content='s3cret', oneTimeAccess=True, viewSeconds=10)
    obj = created['object']
    resp, data = access(lf, obj, peek='true')
    assert resp['statusCode'] == 200 and data == {'oneTime': True, 'viewSeconds': 10, 'holdToView': False, 'requiresCheck': False}
    resp, data = access(lf, obj)
    assert data['content'] == 's3cret' and data['viewSeconds'] == 10

def test_peek_reports_checks(lf):
    obj = totp_secret(lf, 3)['object']
    assert access(lf, obj, peek='true')[1]['requiresCheck'] is True

def test_peek_requires_valid_link(lf):
    _, created = create(lf, 'o@example.com', content='s3cret')
    obj = dict(created['object'], accessSecret='0' * 64)
    assert access(lf, obj, peek='true')[0]['statusCode'] == 404

@pytest.mark.parametrize('bad', [5, True, 'x', -10])
def test_view_seconds_rejects_invalid(lf, bad):
    assert create(lf, 'o@example.com', oneTimeAccess=True, viewSeconds=bad)[0]['statusCode'] == 400

def test_view_seconds_dropped_without_one_time(lf):
    _, created = create(lf, 'o@example.com', oneTimeAccess=True, viewSeconds=30)
    listed = owned_key(lf, 'o@example.com', created['object']['token'])
    assert listed['view_seconds'] == 30
    update(lf, 'o@example.com', listed['s3_key'], oneTimeAccess=False)
    assert owned_key(lf, 'o@example.com', created['object']['token'])['view_seconds'] is None

def test_raw_refused_for_hold_to_view(lf):
    created = totp_secret(lf, 3, holdToView=True)
    obj = created['object']
    resp, _ = access(lf, obj, raw='true', totpCode=created['security']['recoveryCodes'][0])
    assert resp['statusCode'] == 403 and lf.fail_count(obj['token']) == 0
    assert access(lf, obj, totpCode=created['security']['recoveryCodes'][0])[1]['holdToView'] is True
```

(Adapt helper names/signatures to `tests/test_lambda.py` as they exist; `access(lf, obj, **params)` passes extra query params.)

- [ ] **Step 2: Run** `pytest -q tests -k "peek or view_seconds or hold_to_view"` → FAIL.
- [ ] **Step 3: Implement** the Produces items.
- [ ] **Step 4: Run** `pytest -q tests` → all pass.
- [ ] **Step 5: Commit** `feat: view window and hold-to-view options`

---

### Task 2: PWA

**Files:** Create `pwa/src/components/SecretValue.tsx`; Modify `pwa/src/pages/Access.tsx`, `Create.tsx`, `SecretDetail.tsx`, `components/SecurityOptions.tsx`, `lib/api.ts`, `types/index.ts`, `index.css` (if needed)

**Interfaces:**
- `api.peekObject(token, secret) -> Promise<{oneTime: boolean; viewSeconds: number | null; holdToView: boolean; requiresCheck: boolean}>`
- `AccessResult.viewSeconds?: number | null`, `AccessResult.holdToView?: boolean`; `Secret.view_seconds?`, `Secret.hold_to_view?`; `SecretUpdate.viewSeconds?`, `holdToView?`; createObject accepts both.
- `SecurityOptions` props `holdToView?: boolean`, `onHoldToViewChange?: (on: boolean) => void` — checkbox "Hold to view" inside Advanced security with the Global Constraints sub-text; counts toward opening the section.
- `SecretValue({ result, onExpired })` renders the value: countdown when `viewSeconds` (starts on mount; at 0 calls `onExpired`); hold mode when `holdToView` (blurred via CSS filter, shown on pointerdown/touchstart, hidden on pointerup/pointerleave/touchend/blur/visibilitychange; `user-select: none`, `onCopy`/`onContextMenu` preventDefault, `-webkit-touch-callout: none`); Copy/Share buttons only when not hold mode.

Steps:
- [ ] **Step 1:** Create/SecretDetail: "Hide after" row (Off/10s/30s/1m/5m, `ttl-btn`) shown under One-time access when it is on; hold-to-view wired through `SecurityOptions`; send `viewSeconds`/`holdToView` (create when set; detail when changed).
- [ ] **Step 2:** Access: on mount, `peekObject` first; if `oneTime && !requiresCheck` → Reveal screen (button "Reveal"; text per spec), click runs today's `load`; otherwise run `load` as today (peek errors fall through to `load`). On expiry: `setResult(null)` and show `Time's up. This secret is gone.`; the "Copy it now" warning hidden in hold mode.
- [ ] **Step 3: Verify** `npm --prefix pwa run build` → `✓ built`.
- [ ] **Step 4: Commit** `feat(pwa): reveal step, hide-after countdown, hold to view`

---

### Task 3: Docs

- [ ] CLAUDE.md auth model bullet (view window, peek, hold-to-view, raw refused); AI_STATE.md session log + remove the one-time view window from Open items. Run tests + build. Commit `docs: view window and hold-to-view`.
