# ops-inbox

Shows a compact Herdr Ops attention strip with blocked/CI/ready/done counts, active cross-worktree collisions, and top unblocking actions inside the Herdr desktop app.

## What you see
- Header with title and `Briefing` button (marked `Briefing *` when away >= 15m).
- Counts row (`blocked`, `CI`, `ready`, `done`).
- Collision banner when `collisions` is non-empty.
- Up to 5 ranked action items from `ops_briefing.py --summary-json`.

## How it behaves
- Polls `python3 -B ~/.config/herdr/scripts/ops_briefing.py --summary-json` every 5 seconds.
- Reads local atomic cache files only — **zero network calls** (ADR 0001).
- Clicking `Briefing` opens the `ops-briefing` overlay dialog.

## Built from
- `herdr` APIs: `exec`, `theme`, `home`, `openOverlay`, `checking`.
- Programs run: `python3 -B <home>/.config/herdr/scripts/ops_briefing.py --summary-json`.

## Watch out
- Requires `ops_collect.py` snapshot under `~/.config/herdr/cache/ops-*/snapshot.json`.

## Done when
- `herdr-app check ~/.config/herdr-app/mods/ops-inbox` exits cleanly.
