# ADR 0001: Socket-Scoped Collector and Atomic Snapshots

- **Status:** Accepted

## Context
Multiple readers (tab-bar status widget, Ops dashboard, briefing popup, sidebar metadata sync) need live agent, worktree, and GitHub state simultaneously. Having each reader poll GitHub or git directly would hammer API rate limits, block terminal UI rendering, and mix state across separate Herdr sessions.

## Decision
Run **one locked background collector daemon per Herdr socket** (`scripts/ops_collect.py`), keyed by SHA-256 of the socket path under `~/.config/herdr/cache/ops-<hash>/` using `flock(LOCK_EX | LOCK_NB)`.

- Poll Herdr snapshot (~5s), active worktrees (~20s), and paginated GitHub GraphQL batches (~90s/repo) asynchronously in worker pools.
- Never publish a partial GitHub pagination batch; preserve the last successful batch per repo on transient errors and mark it stale after 270s (`TTL`).
- Write snapshots atomically via temp file + `Path.replace` (`snapshot.json.tmp` → `snapshot.json`).
- All UI readers consume only local snapshots with zero network calls on the render path.

## Consequences
- Fast, jank-free curses rendering and isolated state across named Herdr sessions.
- Slight staleness (seconds for agents, up to ~90s for GitHub) balanced by explicit age/staleness indicators and manual `r` refresh.
