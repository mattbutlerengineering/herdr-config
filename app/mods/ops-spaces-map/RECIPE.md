# ops-spaces-map

Full-page visualization of all repo spaces, Git worktrees, live agent work lanes, context/cache meters, PR/CI status, and cross-worktree collisions in `Herdr.app`.

## What you see
- **Header & Fleet Pulse Bar:** Live repo/space counts, blocked/working/done/idle/collision/CI/ready pills, proportional status bar, view-mode switcher (`By Repo`, `By Status` 4-column Kanban, `PRs & Radar`), and filter chips (`All`, `Needs You`, `Working`, `Dirty / PRs`, `Collisions`).
- **By Repo:** Grouped repo cards containing clickable space cards (colored left accent bar by status), linked `#issue -> #PR` badges, live agent work lanes with status dots, elapsed time, context % bars, and prompt-cache TTL pills, plus unattached worktrees on disk.
- **By Status:** 4-column Kanban (`Needs You`, `Working`, `Done / Ready`, `Idle`).
- **PRs & Radar:** Active Collision Radar cards and priority-sorted open PR matrix.

## How it behaves
- Fuses live `Herdr.app` APIs (`spaces()`, `agents()`, `panes()`, `terminals()`) with local atomic Ops cache (`python3 -B ~/.config/herdr/scripts/ops_briefing.py --spaces-json`) every 5s while visible.
- **Zero network calls on render** (ADR 0001).
- Clicking any space card, agent lane, tab pill, or unattached worktree jumps straight to it (`space.select`, `pane.focus`, `tab.select`, or `space.new`).

## Built from
- `herdr` APIs: `spaces`, `agents`, `panes`, `terminals`, `exec`, `run`, `theme`, `home`, `props`, `openOverlay`, `closeOverlay`, `checking`, `window`, `shared`, `setShared`, `layouts`.
- Programs run: `python3 -B <home>/.config/herdr/scripts/ops_briefing.py --spaces-json`, and on click `action-preview-link.sh` for PR previews.

## Watch out
- Works live even when the Ops cache is absent (all `Herdr.app` spaces and agents still display).
- Add a global keybinding such as `"cmd-shift-s": "mod.open:ops-spaces-map"` in `keys.json`, or switch to the `ops-board` layout.

## Done when
- `herdr-app check ~/.config/herdr-app/mods/ops-spaces-map` exits cleanly.
