# AGENTS.md — Repository Context & Engineering Guardrails

Portable, repo-agnostic [Herdr](https://herdr.dev) configuration, socket-scoped Ops collector, curses dashboard, local plugin (`herdr.ops`), and mobile approval companion.

## Repository Layout
- `config.toml` — Base Herdr configuration (compatible with Herdr `>= 0.8.0`).
- `config.v0.9.toml` — Additive TOML overlay merged automatically by `install.sh` when Herdr `>= 0.9.0`.
- `ops-config.example.json` — Tracked template for untracked local profile `~/.config/herdr/ops-config.json`.
- `install.sh` — Idempotent installer/renderer that symlinks scripts/plugins/sounds, renders `$HOME`, merges `v0.9` config when applicable, and validates with `herdr config check`.
- `plugins/herdr-ops/` — Local Herdr plugin (`herdr.ops`) providing lifecycle hooks, workspace/pane actions, popup entrypoints, and GitHub link routing.
- `scripts/` — Tab-bar widgets, socket-scoped collector (`ops_collect.py`), GitHub/worktree correlator (`ops_data.py`), attention/collision engine (`ops_attention.py`), CI/review inspector (`ops_inspector.py`), Ops dashboard (`ops_dashboard.py`), phone approvals (`ops_phone.py`), and workflow helpers.
- `sounds/` — Notification chimes (`done.mp3`, `request.mp3`).
- `tests/` — Offline `unittest` suite including `test_portability.py`.
- `docs/requirements.md` and `docs/adr/` — Requirements and architecture decision records.

- `scripts/ops_race*.py` — Autonomous race: loop (`ops_race.py`), selection (`_queue`), provider clients (`_providers`),
  side effects (`_world`), config (`_config`) and CLI (`_cli`). See ADR 0006.
- `deploy/` — systemd unit for a dedicated race host.

## Architecture Data Flow
1. `scripts/ops_collect.py` runs one locked daemon per Herdr socket (`~/.config/herdr/cache/ops-<sha256>/`).
2. It polls `herdr api snapshot` (~5s), active git worktrees (~20s), optional `abtop --json` (~20s), and batched paginated GitHub GraphQL (~90s/repo).
3. It writes atomic snapshots (`snapshot.json.tmp` → `replace`) and bounded metadata-only transition logs (`events.jsonl`).
4. All UI readers (`ops_dashboard.py`, `ops_briefing.py`, tab-bar `bar`) read local snapshots only — **zero network calls on the render path**.

## Tracked vs. Untracked Boundary
Never commit:
- `ops-config.json`, `ops-links.json`, `ops-settings.json`
- `cache/`, `*.log`, `*.sock`, `session.json`, `plugins.json`, `.plugins.lock`, `config.toml.bak`
- Any personal usernames, home directory paths, org names, or private repo names (enforced by `tests/test_portability.py`).

## Non-Negotiable Safety Invariants
1. **Zero network calls on UI render path.**
2. **Untrusted data isolation (ADR 0002):** Never interpolate raw GitHub PR comments, CI logs, or issue bodies into `herdr agent prompt` or reviewer prompts. Use link/coordinate-only prompts.
3. **Explicit manual confirmation gates:** Reruns (`R`), agent prompts (`S`), ready-issue dispatch (`N`), and worktree cleanup (`X`) require typing `YES` (the race takes one per run, ADR 0006) plus live pre-flight rechecks (PR open/head SHA, single idle/done agent identity, checkout HEAD, clean/merged worktree).
4. **Zero transcript persistence (ADR 0004):** Phone approvals read visible screens only in foreground and never write terminal transcripts to cache.
5. **Repo-agnostic portability (ADR 0005):** All repo names, orgs, URLs, bootstrap commands, precheck commands, and layout presets come from `ops-config.json` via `scripts/ops_config.py`.

## Validation Commands
```bash
python3 -B -m unittest discover -s tests -v
bash -n scripts/*.sh plugins/herdr-ops/*.sh install.sh
HERDR_CONFIG_PATH="$PWD/config.toml" herdr config check
```
