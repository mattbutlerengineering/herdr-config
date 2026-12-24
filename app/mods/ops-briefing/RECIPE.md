# ops-briefing

Displays the Return-to-Desk Catch-Up Briefing overlay backed by the bounded metadata-only `events.jsonl` ring buffer.

## What you see
- Summary header with finished, blocked, ready-to-ship, and CI-regressed counts.
- Ranked top actions and up to 20 collapsed state-transition timeline rows.
- `Mark caught up` and `Close` buttons.

## How it behaves
- Loads data on open via `python3 -B ~/.config/herdr/scripts/ops_briefing.py --summary-json`.
- Zero network calls; metadata-only transition log (ADR 0001, ADR 0004).
- `Mark caught up` calls `ops_briefing.py --ack` to advance the watermark.

## Built from
- `herdr` APIs: `exec`, `theme`, `home`, `closeOverlay`, `checking`.
- Programs run: `python3 -B <home>/.config/herdr/scripts/ops_briefing.py`.

## Watch out
- Does not store or display raw terminal transcripts or GitHub comment bodies.

## Done when
- `herdr-app check ~/.config/herdr-app/mods/ops-briefing` exits cleanly.
