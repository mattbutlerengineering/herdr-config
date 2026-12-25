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

Run `./install.sh --app` to link `app/mods/` (`ops-spaces-map`, `ops-issue-create`, `ops-inbox`, `ops-briefing`, `ops-github-link`), `app/layouts/ops-board.json` ("Spaces Board" full-window visualization), `app/AGENTS.local.md`, `app/templates/` into `~/.config/herdr-core/templates/`, and configure `sounds` + `worktrees.directory` in `~/.config/herdr-app/settings.json` for `Herdr.app` (validating mods with `herdr-app check` when installed). Run `./install.sh --core` to link only the `herdr-core` role templates. Desktop App mods reuse `scripts/ops_briefing.py --spaces-json` / `--summary-json` / `--ack`, `scripts/ops_issue_create.py --repos-json` / `--labels-json` / `--create-json-arg`, `scripts/ops_second_opinion.py --plan-json`, and `scripts/ops_config.py match-url`.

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
`./install.sh` prints a non-blocking status check for optional binaries (`terminal-notifier`, `abtop`, `lazygit`, `ghzinga`, `revdiff`, `hc`, `herdr-app`).

#### Core & Herdr v1 (TUI)
- **`terminal-notifier` (macOS):** `brew install terminal-notifier` — avoids `osascript` / "Script Editor" fallback for `ui.toast.delivery = "system"`.
- **`umputun/revdiff` (`both`):** Word-diff, blame gutter, and inline diff/plan annotation. `popup-diff-review.sh` auto-delegates when installed (override via `HERDR_DIFF_TOOL=ops_diff|revdiff|auto`).
- **`abtop`:** Prebuilt arm64 binary from `https://github.com/graykode/abtop/releases` (`cargo install abtop` does not resolve on crates.io).
- **`lazygit`:** `brew install lazygit`
- **`ghzinga`:** `cargo install ghzinga --locked --version 0.5.1`
- **Vetted v1 plugins** (`herdr plugin update`): `persiyanov/herdr-reviewr` (`>= 0.9.3`), `smarzban/herdr-file-viewer`, `cloudmanic/herdr-plus`, `nicosuave/memex`, `plannotator/herdr-annotate`, `rmarganti/herdr-pluck`, `kryptamine/herdr-auto-title`, `hmu332233/herdr-agent-restart`.

#### Herdr v2 (`Herdr.app` + `herdr-core` / `hc`)
- **Discovery skill:** `yigitkonur/awesome-herdr` (`skills/awesome-herdr/SKILL.md` querying `catalog.json`).
- **Official `Ctrl+B` prefix mod:** `herdrdev/herdr-layout-examples` (`tmux-prefix`).
- **Prompt cache & quota tracking (`agy`/`claude`/`codex`/`grok`):** `e-kotov/herdr-cache-hit`, `senna-lang/herdr-agent-usage`, `nozikov/herdr-usage-limits`.
- **macOS ambient & mobile (`agy`-aware):** `JinJieBeWater/herdling` (menu bar for TUI + `hc`), `kosumic/whip`, `nwverse/persona`.
- **Workbenches, HITL handoff & skill governance:** `aryrabelo/gar`, `JinJieBeWater/herdr-t3`, `stefanoginella/herdr-powertools`, `iampedii/herdr-redline`, `rabeeh-ta/herdr-git-graph`, `runkids/skillshare`.

> **Security:** Community `Herdr.app` mods are unsandboxed JS with full `exec`/`fetch` access — audit `RECIPE.md` and `main.js` before installing. Skip auto-approvers and unredacted chat/web terminal relays (violates ADR 0002 / ADR 0004).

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
| `prefix+alt+n` | Create GitHub issue popup (explicit `YES` confirm) |
| `prefix+alt+s` | Live status popup (configured `status_feed`) |
| `prefix+alt+p` | Pipeline board popup (configured `pipeline`) |
| `prefix+alt+c` | Repo CI precheck popup |
| `prefix+alt+t` | Scratch terminal popup |
| `prefix+alt+x` | Autonomous race: status, start, stop |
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
| `I` | Create GitHub issue (`YES` confirm, defaults to selected repo) |
| `X` | Guarded inactive worktree cleanup on view `6` (refuses dirty/unmerged/main, `YES` confirm) |
| `/` | Filter rows (`Enter` accept, `Esc` clear) |
| `j` / `g` / `i` / `Enter` | Focus agent / open PR / open issue / jump |
| `[` `]` | Cycle linked issues/PRs |
| `r` / `m` | Refresh all sources |
| `a` | Run configured `trend_cmd` |
| `q` / `Esc` | Close |

## Notifications, Sounds, Keep-Awake & Cache TTL
- `[ui.toast] delivery = "system"` delivers OS notifications when Herdr is unfocused. Install `terminal-notifier` on macOS to avoid `osascript` fallback banners.
- Distinct chimes: `sounds/done.mp3` (finished) and `sounds/request.mp3` (needs attention).
- Alert and runtime settings live in untracked `~/.config/herdr/ops-settings.json`:
  - Attention: `stall_minutes`, `abandoned_minutes`, `cooldown_minutes`, `quiet_start`, `quiet_end`, `notifications`, `context_warn_pct`, `exclusive_zones`, `reviewer_map`.
  - Keep-awake: `keep_awake` (`"agent"` | `"always"` | `"off"`, default `"agent"`), `keep_awake_linger_seconds` (default `30`).
  - Prompt-cache TTL: `cache_ttl_seconds` (default `300`, `0` disables), `cache_warn_seconds` (default `60`).
  - Opt-in metadata-only remote push (`ntfy`/webhook): `push_url` (disabled when `""`), `push_headers`, `push_events` (e.g., `["Needs input", "CI failed"]`). Sends only the same metadata-only transition strings as local toasts.
- Fresh worktrees automatically copy declared gitignored files from `.worktreeinclude` (and optional `worktree_copy` / `worktree_cow_seed` in `ops-config.json`) before running `bootstrap_cmd`. Existing destination files are never overwritten, and path traversal / escaping symlinks are rejected.

## Autonomous race

A supervisor keeps agents working through a repository's `ready` issues until an end date, waiting out usage
limits (ADR 0006). Add a `race` section (see `ops-config.example.json`) to `~/.config/herdr/ops-config.json`, or
to `~/.config/herdr/ops-config.race.json` as a full separate profile.

```bash
python3 -B scripts/ops_race_cli.py doctor   # check this host
python3 -B scripts/ops_race_cli.py start    # type YES
python3 -B scripts/ops_race_cli.py status
python3 -B scripts/ops_race_cli.py stop     # drain; add --now to kill workers
```

Set `gb_per_worker` to size the worker count from free memory on every step: `max_workers` becomes the ceiling and
`min_free_gb` is kept spare. Running workers are never stopped to free memory.

A job with `"when": "merge_first"` runs whenever a pull request is ready to try, and new issues wait until it
finishes. Forks, drafts, held labels, unfinished CI and branches another worktree is busy with are left alone.

Alerts also go to `push_url` from `~/.config/herdr/ops-settings.json` when set, for phone notifications.

Logs and state are in `~/.config/herdr/cache/race/`. A worker that hits a limit keeps its branch, and any
available provider continues it. On a dedicated Linux host, install `deploy/herdr-race.service`.

## Verification
```bash
python3 -B -m unittest discover -s tests -v
bash -n scripts/*.sh plugins/herdr-ops/*.sh install.sh
HERDR_CONFIG_PATH="$PWD/config.toml" herdr config check
```
