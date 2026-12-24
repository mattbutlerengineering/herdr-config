# ops-issue-create

Native GPUI dialog in `Herdr.app` to create GitHub issues in any repository configured in `~/.config/herdr/ops-config.json` without leaving Herdr.

## What you see
- Repository selector pills (defaults to the active space/worktree's repo, or `props().repo`).
- Single-line Title `Input`, multi-line Body `Textarea`, and toggleable Label pills (with lazy on-demand `Load Repo Labels`).
- Two-step explicit confirmation banner (`Review & Create` -> `Confirm Create`) per ADR 0002.
- Post-creation summary displaying `#<number>` and URL with `Open Issue`, `New Issue`, and `Done`.

## How it behaves
- Reads configured repos via local zero-network `ops_issue_create.py --repos-json` (ADR 0001).
- Fetches GitHub labels only when the user clicks `Load Repo Labels`.
- Submits via `ops_issue_create.py --create-json-arg <json>` (no shell interpolation, strict validation against `ops-config.json`).

## Built from
- `herdr` APIs: `spaces`, `panes`, `exec`, `theme`, `home`, `props`, `closeOverlay`, `checking`.
- Programs run: `python3 -B <home>/.config/herdr/scripts/ops_issue_create.py`, and on `Open Issue`: `action-preview-link.sh`.

## Done when
- `herdr-app check ~/.config/herdr-app/mods/ops-issue-create` exits cleanly.
