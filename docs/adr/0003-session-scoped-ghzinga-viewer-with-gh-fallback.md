# ADR 0003: Session-Scoped `ghzinga` Viewer with `gh` Fallback

- **Status:** Accepted

## Context
Opening GitHub issues and PRs in a browser breaks terminal flow, while spawning a fresh split pane on every click clutters the workspace. Not every environment has `ghzinga` (`gzg`) installed.

## Decision
Register a single generic link handler in `plugins/herdr-ops/herdr-plugin.toml` matching standard GitHub issue/PR URLs, filter at runtime against `ops-config.json` (`match_github_url`), and route via `plugins/herdr-ops/action-preview-link.sh`:
- Derive `HERDR_SOCKET_PATH` from `HERDR_SESSION` when unset so viewer reuse stays strictly scoped to the active Herdr session.
- If `gzg` is available and `HERDR_PANE_ID` is set, open/reuse the right split via `gzg herdr-plugin open`.
- Otherwise, fall back seamlessly to the `link-preview` popup running `gh issue view` / `gh pr view`.

## Consequences
- One clean viewer split per session/source pane with zero external browser jumps.
- Degrades gracefully when `ghzinga` is not installed.
