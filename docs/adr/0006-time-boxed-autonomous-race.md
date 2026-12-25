# ADR 0006: Time-Boxed Autonomous Race

- **Status:** Accepted

## Context
ADR 0002 requires a typed `YES` for every dispatch. That cannot keep agents working across
usage-limit windows for weeks while nobody is present.

## Decision
1. **One confirmation arms a run.** A typed `YES` (or the app mod's two-step confirm) starts a run with an
   end date. Until then the supervisor claims issues and starts agents without further prompts.
2. **Trusted issues only.** An issue must carry `ready` and be written by a trusted author association or a
   login listed in `trusted_logins`.
3. **Link-only prompts** stay as in ADR 0002. Issue bodies are read only for `Depends on: #N`.
4. **Workers never merge.** Merging belongs to a configured job that follows the repository's own merge policy.
5. **Each subscription runs in a client its vendor supports**, with metered API keys removed from the environment.
6. **Bounded:** end date, worker and open-PR limits, attempt timeout, two attempts per issue, stop controls.
7. **Fork pull requests are never the race's own.** Branch names are predictable, so only branches of the
   repository itself count, and merge jobs are given pull request numbers.
8. **Every retry loop ends.** An issue is given up after two failed attempts or ten launches, a provider rests
   after three runs without a pull request, and a red default branch gets three fix attempts.

## Merge before new work
A `merge_first` job is offered each pull request once per head commit and CI result, before any new claim. It is
never offered a fork's pull request. If its provider is unavailable, work continues rather than stopping.

## Other sessions
Claim labels only coordinate sessions that honor them. Before claiming, the race also skips an issue that has an
open pull request or is checked out in another local worktree. A session that starts later, or runs on another
host, can still collide, so make the race the only claimer for long runs.

## Vendor terms (read 2026-12-24; recheck before a long run)
- **Antigravity** terms expressly permit its CLI in headless mode and forbid its login in third-party tools.
- **Anthropic** permits signing in to the unmodified binary with your own subscription and forbids third-party
  routing. Its consumer terms also restrict access "through automated or non-human means" unless an API key is
  used or Anthropic explicitly permits it; no page read says whether a scripted `claude -p` loop is permitted.
- **OpenCode Go** is sold for use by coding agents, with abuse monitoring.
- **OpenAI** consumer terms say nothing specific about Codex automation; its Codex docs were not read.

## Consequences
- Unattended agents act with the host user's credentials. Run long races on a host without production
  credentials and with a repository-scoped GitHub token.
- A running race cannot tell a bad change from a good one; repository CI and review gates are the check.
