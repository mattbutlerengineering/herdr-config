# Herdr Configuration (MBE)

Local Herdr 0.8.2 configuration aligned with `mattbutlerengineering`, `skills`, and `status`, styled with the Rialto Dark palette (`packages/rialto/src/tokens/colors.dark.json`).

## What's Tracked

- `config.toml` — Rialto Dark theme, tab-bar telemetry, sidebar Space/Agent layouts, notifications, and keybindings
- `scripts/` — Tab-bar widgets, sidebar metadata sync, interactive popups, and GitHub link previewer
- `plugins/mbe-ops/` — Local Herdr plugin (`mbe.ops`) with startup/worktree hooks, workspace actions, popup panes, and issue/PR link handler

Runtime state (`cache/`, `*.log`, `*.sock`, `session.json`, `release-notes.json`, `.plugins.lock`, `plugins.json`, `plugins/config/`, `config.toml.bak`) is gitignored.

## Keybindings (`prefix` = `ctrl+b`)

| Binding | Action |
| --- | --- |
| `prefix+alt+s` | Live status popup (`mattbutlerengineering/status`) |
| `prefix+alt+p` | Skills pipeline popup (`idea-to-prod`) |
| `prefix+alt+q` | MBE Ops dashboard |
| `prefix+alt+c` | Repo-aware CI precheck popup |
| `prefix+alt+t` | Scratch terminal popup |
| `prefix+alt+m` | Refresh GitHub, worktrees and sidebar metadata (`mbe.ops.sync-metadata`) |
| `prefix+shift+1..9` | Switch workspace |
| `prefix+alt+1..9` | Focus agent |
| `prefix+a` / `prefix+shift+a` | Next / previous agent |
| `prefix+shift+o` / `prefix+shift+k` | Open / remove worktree |
| `prefix+backtick` | Last pane |

## Using Ops

The overview puts blocked agents, failed checks and conflicts first, followed by
review decisions, approved passing PRs, ongoing work, ready issues and recent
completions. The CI view reports the GitHub rollup for each open PR. Use
ghzinga to inspect individual checks, files and comments.

| Key | Action |
| --- | --- |
| 1–7 or Tab | Overview, agents, issues, PRs, CI, active worktrees, inactive inventory |
| / | Filter by title, number, agent, branch, repository or path. Enter accepts and Esc clears while editing |
| ↑ ↓ PgUp PgDn | Move through results |
| Enter | Jump to the associated agent or open the GitHub item |
| j / g / i | Focus agent, inspect GitHub item, inspect linked issue |
| [ or ] | Cycle through multiple associated PRs or issues before opening |
| d | Check the selected checkout's current branch and dirty count |
| r / m | Refresh all sources and sidebar |
| a | Run ACMM trend |
| q / Esc | Close |

### Associations and freshness

The collector matches the closest registered worktree containing a pane's
working directory. It compares branch names exactly, including dated lanes,
uses full commit IDs for detached trees and follows same-repository closing
issue references. A numbered branch such as `fix/13120-scroll` suggests issue
13120. Multiple matching PRs appear on the checkout. The sidebar highlights
the highest priority match. A checkout with a Herdr pane, detected external
development process or current PR is active.

For ambiguous matches, create an untracked `~/.config/herdr/ops-links.json`.
Use a canonical absolute path or a repository name plus branch. Path entries
take precedence. Supplied lists replace inferred numbers and an empty list
suppresses the association. Use `active` to include work outside Herdr.

```json
{
  "/private/tmp/mbe-loop-control": {"active": true, "issues": [13120], "prs": [13362]},
  "skills:feat/example": {"issues": [123], "prs": []}
}
```

One collector per Herdr socket writes atomic snapshots under
`~/.config/herdr/cache/ops-*/`. It polls Herdr about every five seconds,
checks active trees every 20 seconds and batches GitHub reads every 90
seconds per repository with pagination. Workspace events, manual refresh
and inventory views refresh the Git registry. Inactive trees get a status
check only on request. External process detection uses `lsof` when available.

The dashboard retains the last successful batch per repository on errors.
GitHub indicators expire after 270 seconds. Sidebar tokens have a 90-second
lease if the collector stops. The tab bar and dashboard restart a missing
collector. See `collector.log` beside the cached snapshot for failures.

## GitHub viewer

Ctrl-click a monitored issue or PR link to open a right split. ghzinga
reuses the viewer per session and source pane. If the adapter is unavailable,
the existing `gh` preview opens instead. Only `mbe.ops` should register this
handler. Actions inside ghzinga remain under user control.

## Restore on a New Machine

This checkout uses absolute paths for the local mbutler account. On other
accounts adjust the script paths in config.toml and the plugin manifest.
Use Python 3.9+ with curses, Git, authenticated `gh`, and the existing
pipeline, status and ACMM prerequisites. Local worktrees are discovered under
`~/github/{mattbutlerengineering,skills,status}` through Git. Missing local
clones still have GitHub coverage.

Clone to `~/.config/herdr`, install the tested viewer version with Cargo,
then link the plugin and reload. No separate ghzinga plugin is needed.

```bash
cargo install ghzinga --locked --version 0.5.1
herdr config check
herdr plugin link ~/.config/herdr/plugins/mbe-ops --enabled && herdr server reload-config
```

Run the offline tests from this checkout with `python3 -B -m unittest discover -s tests`.
