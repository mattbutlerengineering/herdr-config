# AGENTS.local.md — herdr-config Safety & CLI Guide

Persistent local rules for `Herdr.app` (never overwritten by app updates).

## Non-Negotiable Safety Invariants
1. **Zero network calls on UI render path (ADR 0001):** Mods read local snapshots or CLI JSON helpers backed by `~/.config/herdr/cache/`.
2. **Untrusted data isolation (ADR 0002):** Never interpolate raw GitHub PR comments, issue bodies, or CI logs into prompts. Pass link/coordinate-only references.
3. **Explicit manual confirmation:** Mutating/dispatching actions (reruns, prompts, issue dispatch, worktree cleanup) require explicit confirmation and live pre-flight rechecks.
4. **Zero transcript persistence (ADR 0004):** Do not write terminal transcripts to caches or push payloads.
5. **Repo-agnostic portability (ADR 0005):** All repo names, paths, commands, and URLs come from `~/.config/herdr/ops-config.json`.

## Reusable `herdr-config` CLI Entrypoints
- `python3 -B ~/.config/herdr/scripts/ops_briefing.py --summary-json` — local briefing + collision summary JSON.
- `python3 -B ~/.config/herdr/scripts/ops_briefing.py --ack` — advance catch-up watermark.
- `python3 -B ~/.config/herdr/scripts/ops_second_opinion.py --plan-json [cwd] [author_kind] [item_url]` — read-only cross-vendor review plan.
- `python3 -B ~/.config/herdr/scripts/ops_config.py match-url <url>` — exit `0` iff URL is configured for the GitHub viewer.

## Third-Party Mod Audit Checklist
Community `Herdr.app` mods are unsandboxed JavaScript with full `exec` / `fetch` access. Before copying any mod into `~/.config/herdr-app/mods/`:
1. Read `RECIPE.md`, `mod.json`, `main.js`, and `link.js` in full.
2. Inspect every `exec()`, `hc()`, `fetch()`, and file write.
3. Run `herdr-app check ~/.config/herdr-app/mods/<name>`.
