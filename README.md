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

## Phone approvals

In the Herdr phone app, find **MBE Approvals** on this Mac and swipe right
to pin it. This is a named Core terminal, `mbe-approvals`. It reports blocked
status while a local Core agent or a default-session Herdr lane needs input.
It checks the lists every four seconds and reads a screen only when you
open a request. No transcript is written to the Ops cache.

1. Use the phone key bar’s ↑ and ↓ to choose an agent. Press Enter to review.
2. Inspect the visible prompt. Use ↑ and ↓ to scroll and return to the bottom.
3. Press → only when **Accept once** appears and you agree with the displayed
   selection. Press ← to leave without replying. Enter reloads the preview.

The shortcut sends a single Enter to the already selected one-time choice.
The preview expires after 60 seconds. It checks the agent, blocked state and
screen again immediately before sending. Checking and sending are separate
terminal operations, so avoid answering simultaneously from another device.
For questions, sign-in, persistent permissions or unsupported menu layouts,
reply in the original terminal. No GitHub approval or merge occurs.

Press `q` on the list to close the terminal. To start it again after closing
it or restarting Core, run `~/.config/herdr/scripts/phone-approvals.sh --start`
on the Mac. Requires `hc`, `jq`, and the phone app connected to the same Core.
The launcher reuses the existing live terminal.

## Using Ops

The overview puts blocked agents, failed checks and conflicts first, followed by
review decisions, approved passing PRs, ongoing work, ready issues and recent
completions. The CI view reports the GitHub rollup for each open PR. Press `c` on an open PR for checks and unresolved review threads. Use
ghzinga to inspect files and the full discussion.

| Key | Action |
| --- | --- |
| 1–8 or Tab | Overview, agents, issues, PRs, CI, active worktrees, inactive inventory, inbox |
| c | Inspect the selected PR’s checks and unresolved review threads |
| / | Filter by title, number, agent, branch, repository or path. Enter accepts and Esc clears while editing |
| ↑ ↓ PgUp PgDn | Move through results |
| Enter | Jump to the associated agent or open the GitHub item |
| j / g / i | Focus agent, inspect GitHub item, inspect linked issue |
| [ or ] | Cycle through multiple associated PRs or issues before opening |
| d | Check the selected checkout's current branch and dirty count |
| r / m | Refresh all sources and sidebar |
| a | Run ACMM trend |
| q / Esc | Close |

### Lane activity and inbox

Open Ops with `Ctrl+B`, then `Alt+Q`. Press `8` for the searchable inbox. It
groups blocked or possibly stalled agents, idle edits, failures, conflicts,
review decisions, ready-to-ship PRs and available agents. Readiness requires
approval, successful checks, clean merge state, mergeability and no pending
thread review. Merge decisions remain manual.

The sidebar shows an associated issue or PR title when available. Set
`"task": "Your short title"` on a local association for work without a GitHub
title. The timer measures observed time in the current Herdr state. The
agent view also reports time since a change in state, pane revision,
scrollback size, checkout, branch, commit, dirty count or latest edit among
the first 100 dirty entries. Gaps of a minute reset observation. Long-running
silent commands can look stalled. Idle edits are a reminder to inspect
possibly abandoned work. Neither signal stops agents or cleans up files.

The collector sends silent Herdr notifications when an item changes category.
Initial load is silent. Repeated alerts for the same item and category have a
cooldown. Quiet hours use local time and suppress alerts without replaying
them later. Equal start and end hours disable quiet hours. Override any
defaults in untracked `~/.config/herdr/ops-settings.json`. Invalid settings
disable notifications and show a dashboard error.

```json
{
  "stall_minutes": 20,
  "abandoned_minutes": 120,
  "cooldown_minutes": 30,
  "quiet_start": 22,
  "quiet_end": 8,
  "notifications": true
}
```

### Checks, review threads and manual actions

Press `c`, move with the arrows, then press Enter on an Actions job for failed
steps, up to 20 matching error lines, and links to the first 100 run artifacts
that have not expired. Press `o` on a GitHub link to open the job, review
discussion or artifact. Press `q` to go back. Logs load on demand and are
never included in the shared snapshot. The infrastructure versus code/test
hint is a heuristic. Recurrence matches failed check names across open PRs
in the same repository using the first 50 check contexts per PR. The board
also samples 50 review threads per PR and flags overflow. The inspector
paginates all checks and threads.

On a failed job, uppercase `R` requests a rerun of failed jobs and dependencies
in that workflow run. Uppercase `S` previews a diagnostic prompt with the job
link and classification. Both require typing `YES`. The workflow attempt
and open PR head are rechecked before either action. Sending also requires
one associated idle or done agent with the original identity and a matching
checkout at the PR head. Raw logs and comments stay out of the prompt.
No merge, rerun or prompt happens automatically.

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
