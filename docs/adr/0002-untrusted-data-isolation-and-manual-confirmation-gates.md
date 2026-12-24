# ADR 0002: Untrusted Data Isolation and Manual Confirmation Gates

- **Status:** Accepted

## Context
External text from GitHub (CI logs, PR review comments, issue descriptions, PR titles) is untrusted and susceptible to prompt injection. Sending raw external text straight into a coding agent pane — or running destructive actions like reruns or worktree deletions on a single accidental keypress — creates unacceptable risk.

## Decision
1. **Link/coordinate-only prompts:** All agent dispatches (failed CI jobs, unresolved PR review threads, ready-issue dispatch, cross-vendor second opinions) pass only verified identifiers (`owner/repo`, PR/issue URL, `path:line`, branch, merge-base SHA) and explicitly instruct the agent to treat external content as untrusted data. Raw log excerpts, comment bodies, and issue bodies are never interpolated.
2. **Explicit `YES` confirmation:** Every mutating or dispatching action (`R`, `S`, `N`, `X`, diff feedback send) requires typing the three uppercase letters `YES`.
3. **Live pre-flight rechecks:** Immediately before executing, re-verify live state against GitHub/Herdr/git (PR open + unchanged head SHA, workflow run attempt, single idle/done agent with original session identity, matching checkout path and HEAD commit, clean/merged worktree).

## Consequences
- Eliminates indirect prompt injection from external comments/logs via Ops automation.
- Adds deliberate friction on mutating actions while keeping read-only inspection single-key.
