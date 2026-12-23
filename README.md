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
| `prefix+alt+q` | MBE Ops popup (live lanes, open PRs, ready queue) |
| `prefix+alt+c` | Repo-aware CI precheck popup |
| `prefix+alt+t` | Scratch terminal popup |
| `prefix+alt+m` | Sync sidebar `$stage` / `$meta` metadata (`mbe.ops.sync-metadata`) |
| `prefix+shift+1..9` | Switch workspace |
| `prefix+alt+1..9` | Focus agent |
| `prefix+a` / `prefix+shift+a` | Next / previous agent |
| `prefix+shift+o` / `prefix+shift+k` | Open / remove worktree |
| `prefix+backtick` | Last pane |

## Restore on a New Machine

Clone to `~/.config/herdr`, then link the plugin and reload:

```bash
herdr plugin link ~/.config/herdr/plugins/mbe-ops --enabled && herdr server reload-config
```
