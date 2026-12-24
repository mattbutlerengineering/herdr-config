# ADR 0005: Tracked Generic Config vs. Local Profile

- **Status:** Accepted

## Context
Hardcoding usernames, home directories, private GitHub organizations, and repo-specific workflows inside tracked config and plugin scripts prevents sharing, reusing on fresh machines, or open-sourcing `herdr-config`.

## Decision
Separate tracked generic code from untracked local profiles:
- **Tracked:** `config.toml`, `config.v0.9.toml`, `ops-config.example.json`, `install.sh`, `plugins/herdr-ops/`, `scripts/`, `sounds/`, `tests/`, and `docs/`.
- **Untracked (gitignored):**
  - `~/.config/herdr/ops-config.json` — repositories, aliases, local paths, bootstrap/precheck commands, status feed, pipeline tools, custom URLs, layouts, and quick actions.
  - `~/.config/herdr/ops-settings.json` — alert thresholds, quiet hours, cooldowns, exclusive collision zones, reviewer vendor map.
  - `~/.config/herdr/ops-links.json` — manual checkout-to-issue/PR associations.
- Validate all local profile JSON strictly via `scripts/ops_config.py`; degrade cleanly when optional integrations are unconfigured.
- Enforce zero personal/org references in tracked files via `tests/test_portability.py`.

## Consequences
- Fully portable across accounts, organizations, and machines with a single `cp ops-config.example.json ops-config.json && ./install.sh`.
- Optional repo-specific features remain cleanly opt-in.
