# herdr-config

Portable, repo-agnostic [Herdr](https://herdr.dev) configuration, socket-scoped Ops collector, curses dashboard, local plugin (`herdr.ops`), and mobile approval companion.

## Documentation
- [AGENTS.md](AGENTS.md) / [CLAUDE.md](CLAUDE.md) — repo layout, data flow, safety invariants, validation commands
- [docs/requirements.md](docs/requirements.md) — functional, safety, freshness, and portability requirements
- [docs/adr/](docs/adr/) — architecture decision records (`0001`–`0005`)

## Quickstart
```bash
cp ops-config.example.json ~/.config/herdr/ops-config.json
# Edit ~/.config/herdr/ops-config.json with your repositories and optional feeds
./install.sh
```

`install.sh` renders `$HOME` paths, symlinks `scripts/`, `sounds/`, and `plugins/` into `~/.config/herdr`, merges `config.v0.9.toml` automatically when Herdr `>= 0.9.0` (staggered agent restore, `clear_pane`, conditional sidebar rules), validates with `herdr config check`, and links `plugins/herdr-ops`.

Run `./install.sh --app` to also wire `sounds/done.mp3` and `sounds/request.mp3` into `~/.config/herdr-app/settings.json` for `Herdr.app`. Desktop App mods can reuse `scripts/ops_briefing.py --summary-json` / `--ack` and `scripts/ops_second_opinion.py --plan-json`.

### Upgrading to Herdr `>= 0.9.5` & Agent Integrations
```bash
herdr update --handoff
herdr integration install claude
herdr integration install antigravity-cli
# Note: On Herdr >= 0.9.5, Codex intentionally uses screen detection instead of turn hooks.
./install.sh
herdr server reload-config
```

### Optional Companion Tools & Community Plugins
- **`abtop` (live context %, token burn, rate limits, open ports):** Install the prebuilt arm64 binary from `https://github.com/graykode/abtop/releases` (`cargo install abtop` does not resolve on crates.io).
- **`lazygit`:** `brew install lazygit`
- **`ghzinga` (in-split GitHub issue/PR viewer):** `cargo install ghzinga --locked --version 0.5.1`
- **Vetted community plugins** (keep updated with `herdr plugin update`):
  - `persiyanov/herdr-reviewr` (requires Herdr `>= 0.9.3`; bind `persiyanov.reviewr.toggle`)
  - `smarzban/herdr-file-viewer` (git-aware read-only file/markdown/diff viewer)
  - `cloudmanic/herdr-plus` (declarative TOML projects + quick actions; auto-delegated by `ops_layouts.py` / `ops_quick_actions.py` when installed)
  - `nicosuave/memex` (full transcript search desk; `popup-memex.sh` falls back to `ops_memex.py` when absent)

## Keybindings (`prefix` = `ctrl+b`)
| Binding | Action |
| --- | --- |
| `prefix+alt+q` | Herdr Ops dashboard |
| `prefix+alt+r` | Return-to-Desk Catch-Up Briefing (`events.jsonl`) |
| `prefix+alt+d` | Local hunk diff review with guarded agent feedback |
| `prefix+alt+v` | Cross-vendor read-only Second Opinion split |
| `prefix+alt+e` | Open worktree in editor (`HERDR_EDITOR` / `$VISUAL` / `$EDITOR`) |
| `prefix+alt+b` | `abtop` live agent telemetry popup |
| `prefix+alt+g` | `lazygit` popup (guarded if missing) |
| `prefix+alt+h` | Cross-agent transcript search (`memex` or built-in fallback) |
| `prefix+alt+k` | Fuzzy quick-action palette |
| `prefix+alt+l` | Declarative project/worktree layouts |
| `prefix+alt+s` | Live status popup (configured `status_feed`) |
| `prefix+alt+p` | Pipeline board popup (configured `pipeline`) |
| `prefix+alt+c` | Repo CI precheck popup |
| `prefix+alt+t` | Scratch terminal popup |
| `prefix+alt+m` | Sync sidebar metadata (`herdr.ops.sync-metadata`) |
| `prefix+shift+1..9` / `prefix+ctrl+p` / `prefix+ctrl+n` | Switch / cycle workspaces |
| `prefix+alt+1..9` / `prefix+a` / `prefix+shift+a` | Focus / cycle agents |
| `alt+shift+left` / `alt+shift+right` | Move tab left / right |
| `prefix+ctrl+k` | Clear pane (`v0.9+` via `config.v0.9.toml`) |
| `prefix+shift+o` / `prefix+shift+k` | Open / remove worktree |
| `prefix+backtick` | Last pane |

## Ops Dashboard Hotkeys (`prefix+alt+q`)
| Key | Action |
| --- | --- |
| `1–8` / `Tab` | Overview, Agents, Issues, PRs, CI, Worktrees, Inactive, Inbox |
| `B` | Return-to-Desk Catch-Up Briefing overlay (auto-banner after 15m away) |
| `c` | PR checks & unresolved review threads (`R` rerun job, `S` link-only prompt for failed job OR review thread) |
| `d` / `D` | Quick branch/dirty check (`d`) / full local hunk diff review (`D`) |
| `v` | Cross-vendor read-only Second Opinion split |
| `e` | Open selected worktree in editor |
| `x` | Live Cross-Worktree Collision Radar detail (`j` to jump to colliding agents) |
| `N` | Guarded ready-issue dispatch (`YES` confirm -> worktree + workspace + link-only prompt) |
| `X` | Guarded inactive worktree cleanup on view `6` (refuses dirty/unmerged/main, `YES` confirm) |
| `/` | Filter rows (`Enter` accept, `Esc` clear) |
| `j` / `g` / `i` / `Enter` | Focus agent / open PR / open issue / jump |
| `[` `]` | Cycle linked issues/PRs |
| `r` / `m` | Refresh all sources |
| `a` | Run configured `trend_cmd` |
| `q` / `Esc` | Close |

## Notifications & Sounds
- `[ui.toast] delivery = "system"` delivers OS notifications when Herdr is unfocused.
- Distinct chimes: `sounds/done.mp3` (finished) and `sounds/request.mp3` (needs attention).
- Alert settings live in untracked `~/.config/herdr/ops-settings.json` (`stall_minutes`, `abandoned_minutes`, `cooldown_minutes`, `quiet_start`, `quiet_end`, `notifications`, `context_warn_pct`, `exclusive_zones`, `reviewer_map`).

## Verification
```bash
python3 -B -m unittest discover -s tests -v
bash -n scripts/*.sh plugins/herdr-ops/*.sh install.sh
HERDR_CONFIG_PATH="$PWD/config.toml" herdr config check
```
