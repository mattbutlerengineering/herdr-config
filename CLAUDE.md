# CLAUDE.md

See [AGENTS.md](AGENTS.md) for full repository layout, architecture invariants, safety rules, and validation commands.

Quick checks before committing:
```bash
python3 -B -m unittest discover -s tests -v
bash -n scripts/*.sh plugins/herdr-ops/*.sh install.sh
HERDR_CONFIG_PATH="$PWD/config.toml" herdr config check
```
