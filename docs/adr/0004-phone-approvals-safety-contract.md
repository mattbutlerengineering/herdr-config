# ADR 0004: Phone Approvals Safety Contract

- **Status:** Accepted

## Context
Approving blocked coding agents from a phone screen is high-leverage when away from the desk, but narrow screens and stale previews make accidental persistent approvals ("Always allow") or answering the wrong prompt dangerous.

## Decision
`scripts/ops_phone.py` enforces strict invariants:
- **Foreground-only inspection:** Lists poll status every 4s; visible screen text is read only when explicitly opening a request, and zero transcripts are ever written to cache.
- **One-time positive choices only:** Enables the `→ Accept once` shortcut strictly when a single cursor marks an explicit one-time allow/accept choice above a negative option (reject/deny/cancel) and no persistent qualifier ("always", "for this session"). Auth prompts, free-form questions, and unsupported layouts must be answered in the original terminal.
- **60-second expiry + atomic recheck:** Immediately before sending a single `enter`, re-read target metadata and screen contents and verify identical `stamp`, `text`, and `choice` within 60s.

## Consequences
- Safe one-handed mobile unblocking for routine permission prompts without risking blanket permissions or stale double-sends.
- Ambiguous menus intentionally fail closed to the original terminal.
