# View window and hold-to-view — design

Date: 2026-12-07 · Size: small change

## Intent
Shrink how long a secret sits readable on the viewer's screen, and make casual copying/capture awkward. Screenshots cannot be blocked by a web page; these are deterrents.

## Goals
- **Hide after** (one-time secrets only): owner picks Off / 10s / 30s / 1m / 5m next to "One-time access". After the viewer reveals, a countdown runs; at zero the value is wiped from the page: "Time's up. This secret is gone."
- **Reveal step:** every one-time secret without a code/approval check opens to a Reveal screen ("This secret can be viewed once[ and will show for N seconds]"). Nothing is fetched or deleted until the click, so link previews can't burn it. With a check (TOTP/approval/recipient), that step is the reveal; the countdown starts when the value arrives.
- **Hold to view** (any secret, inside "Advanced security"): value blurred until the viewer holds mouse/finger on it; re-blurs on release and when the page loses focus/visibility. No Copy/Share buttons, text not selectable, right-click/copy and the touch long-press menu blocked. Option text warns: disables copy and makes viewing harder for the viewer.
- Plain-text link (`?raw=true`) refused for hold-to-view secrets (403), checked before any gate so nothing is consumed.

## Non-goals
- Blocking screenshots, screen recording or devtools.
- Timer for non-one-time secrets. Raw links of one-time secrets keep working as today (still delete on read).

## Approaches
- Countdown from page load — rejected: an inattentive viewer loses a short-window secret that the server already deleted.
- **Countdown from a Reveal click (chosen)**, needs a non-consuming check so the page knows to wait.
- Hover-to-view — rejected: a resting mouse keeps it visible; no hover on phones.

## Design
- Object fields: `viewSeconds: 10|30|60|300|None` (dropped when not one-time; other values 400 `Hide after must be 10, 30, 60 or 300 seconds`), `holdToView: bool`. Set on create/update; list-secrets returns `view_seconds`, `hold_to_view`; the view response returns `viewSeconds`, `holdToView`.
- `GET /api/objects?…&peek=true`: after the link/secret/expiry check and before any gate, returns `{oneTime, viewSeconds, holdToView, requiresCheck}` without counting, notifying or deleting.
- PWA Access page: peek first; if one-time and no check → Reveal screen; else load as today.

## Calls made by Claude (check these)
- Durations 10s / 30s / 1m / 5m.
- Countdown keeps running regardless of holding.
- Peek for every view (one extra request), so hold-to-view and timers also apply on reload of non-one-time secrets.
