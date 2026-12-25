# Requirements — `herdr-config`

## 1. Goals
- Provide a portable, repo-agnostic [Herdr](https://herdr.dev) configuration and `herdr.ops` plugin for supervising parallel AI coding agents across multiple repositories and Git worktrees.
- Surface actionable state (blocked/stalled agents, cross-worktree edit collisions, CI failures, unresolved review threads, ready-to-ship PRs, high context saturation) in real time with minimal cognitive load.
- Keep human-in-the-loop (HITL) control strict: no automatic merges, reruns, destructive cleanups, or unconfirmed prompts to agents.

## 2. Non-Goals
- Replacing Herdr's native core runtime or multiplexing engine.
- Running unattended auto-merge or auto-fix loops.
- Storing raw terminal transcripts, PR comment bodies, or CI logs in shared caches.
- Coupling tracked source files to any single user account, GitHub organization, or monorepo.

## 3. Functional Requirements
- **FR-1 Local profile (`ops-config.json`):** All repositories, aliases, local paths, bootstrap/precheck commands, status feeds, pipeline tools, custom URLs, layouts, and quick actions are read from untracked `~/.config/herdr/ops-config.json` (template: `ops-config.example.json`). Optional integrations degrade gracefully when omitted.
- **FR-2 Ops Dashboard (`prefix+alt+q`):** Curses UI with views for Overview, Agents, Issues, PRs, CI, Active Worktrees, Inactive Worktrees, Inbox, plus Return-to-Desk Catch-Up Briefing (`B`) and Collision Radar detail (`x`).
- **FR-3 Sidebar Metadata:** Socket-scoped collector reports `$stage`, `$meta`, `$task`, and `$activity` workspace metadata with bounded TTL lease (90s).
- **FR-4 CI & Review Inspector (`c`):** Paginates PR checks and unresolved review threads on demand; supports guarded Actions rerun (`R`) and safe link-only agent prompt dispatch (`S`) for both failed jobs and unresolved review threads.
- **FR-5 GitHub Viewer:** Ctrl-click on monitored GitHub issue/PR URLs opens a session-scoped `ghzinga` right split, falling back cleanly to `gh` preview.
- **FR-6 Phone Approvals:** Foreground-only Core terminal listing blocked agents and supporting single-Enter one-time approval only after live recheck and within a 60s preview window.
- **FR-7 Worktree Lifecycle:** Auto-bootstrap configured repositories on `worktree.created` without stealing focus; guarded inactive worktree cleanup (`X`) refusing dirty, unmerged, or main checkouts.
- **FR-8 Local Review & Cross-Vendor Critique:** Hunk-by-hunk local diff review (`prefix+alt+d` / `D`) with guarded inline feedback, and one-key read-only cross-vendor second opinion split (`prefix+alt+v` / `v`).
- **FR-9 Ready-Issue Dispatch:** Guarded dispatch (`N`) creating a numbered worktree, Herdr workspace, and link-only agent prompt after `YES` confirmation.
- **FR-10 Catch-Up Briefing:** Bounded metadata-only `events.jsonl` transition log powering a Return-to-Desk summary (`prefix+alt+r` / `B`), including transitions recorded during quiet hours.
- **FR-11 Telemetry & Ecosystem:** Optional `abtop --json` polling (`prefix+alt+b`), `lazygit` popup (`prefix+alt+g`), declarative layouts (`prefix+alt+l`), fuzzy quick actions (`prefix+alt+k`), transcript search (`prefix+alt+h`), and open-in-editor (`prefix+alt+e`).
- **FR-12 Hardening & Herdr v2 Bridge:** PID-bound keep-awake while agents work, metadata-only prompt-cache TTL countdown badge, opt-in metadata-only `ntfy`/webhook push respecting quiet hours/cooldowns, safe `.worktreeinclude`/CoW seeding on `worktree.created`, optional `herdr-core` (`hc`) dual-backend polling, reusable read-only `hc` role templates, and zero-network-on-render `Herdr.app` GPUI mods (`app/mods/`, `app/AGENTS.local.md`).

## 4. Safety & Security Requirements
- **SR-1:** No raw CI logs, PR review comment bodies, or issue body text may be interpolated into prompts sent to agents.
- **SR-2:** Every mutating/external action (`R`, `S`, `N`, `X`, diff feedback) requires explicit `YES` confirmation and live target re-verification immediately before execution.
- **SR-3:** No terminal transcripts are written to disk by the collector or phone approval companion.
- **SR-4:** Invalid `ops-config.json`, `ops-settings.json`, or `ops-links.json` fail closed (disable notifications / surface error banner) without crashing the collector.

## 5. Freshness & Latency Budgets
- UI render path: **0 network calls**; reads local atomic snapshot only.
- Herdr snapshot poll: ~5s; active worktree inspection & optional `abtop --json`: ~20s; GitHub GraphQL batch: ~90s/repo.
- GitHub badge expiry: 270s (`TTL`); sidebar metadata lease: 90s; notification cooldown: 30m default; `events.jsonl` ring buffer: max 500 events.

## 6. Portability Requirements
- **PR-1:** Tracked files must contain zero hardcoded usernames, home directory paths (`/Users/...`), private org names, or repo-specific paths.
- **PR-2:** Python 3.9+ standard library only (no third-party pip dependencies required for core scripts or offline tests).
- **PR-3:** Works on macOS and Linux; `config.toml` passes `herdr config check` on Herdr `0.8.x`, and `install.sh` automatically merges `config.v0.9.toml` on Herdr `>= 0.9.0`.

## Autonomous race (ADR 0006)
- One typed confirmation arms a run with an end date; `stop` drains and `stop --now` kills workers.
- Claims only trusted `ready` issues, respecting dependencies and numbered chains.
- Survives supervisor restarts without claiming an issue twice.
- Pauses on usage limits, low memory or disk, the open-PR cap, and a red default branch.
