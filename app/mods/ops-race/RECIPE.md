# ops-race

The race button in `Herdr.app`: status, start and stop for the autonomous race (ADR 0006).

## What you see
- Current status: days left, running workers, providers in cooldown.
- `Start race` then `Confirm: run unattended` (two-step confirmation), `Stop` (drain), `Stop now`, `Refresh`.

## How it behaves
- Status reads local race state only; no network calls.
- Controls call `ops_race_cli.py`; the supervisor does the work outside the app.

## Built from
- `herdr` APIs: `exec`, `theme`, `home`, `props`, `closeOverlay`, `checking`.
- Programs run: `python3 -B <home>/.config/herdr/scripts/ops_race_cli.py`.

## Done when
- `herdr-app check ~/.config/herdr-app/mods/ops-race` exits cleanly.
