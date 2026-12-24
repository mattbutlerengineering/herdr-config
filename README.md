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

`install.sh` renders `$HOME` paths, symlinks `scripts/`, `sounds/`, and `plugins/` into `~/.config/herdr`, merges `config.v0.9.toml` automatically when Herdr `>= 0.9.0`, runs `herdr config check`, and links `plugins/herdr-ops`.

## Tracked vs. Untracked
- **Tracked:** `config.toml`, `config.v0.9.toml`, `ops-config.example.json`, `install.sh`, `plugins/herdr-ops/`, `scripts/`, `sounds/`, `tests/`, `docs/`
- **Untracked (gitignored):** `~/.config/herdr/ops-config.json`, `ops-settings.json`, `ops-links.json`, `cache/`, logs, sockets, session state

## Keybindings (`prefix` = `ctrl+b`)
| Binding | Action |
| --- | --- |
| `prefix+alt+s` | Live status popup (configured `status_feed`) |
| `prefix+alt+p` | Pipeline board popup (configured `pipeline`) |
| `prefix+alt+q` | Herdr Ops dashboard |
| `prefix+alt+c` | Repo CI precheck popup |
| `prefix+alt+t` | Scratch terminal popup |
| `prefix+alt+m` | Refresh GitHub, worktrees, and sidebar metadata (`herdr.ops.sync-metadata`) |
| `prefix+shift+1..9` | Switch workspace |
| `prefix+alt+1..9` | Focus agent |
| `prefix+a` / `prefix+shift+a` | Next / previous agent |
| `prefix+shift+o` / `prefix+shift+k` | Open / remove worktree |
| `prefix+backtick` | Last pane |

## Verification
```bash
python3 -B -m unittest discover -s tests -v
bash -n scripts/*.sh plugins/herdr-ops/*.sh install.sh
HERDR_CONFIG_PATH="$PWD/config.toml" herdr config check
```
