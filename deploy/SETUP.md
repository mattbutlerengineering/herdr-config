# Race host setup (Windows desktop with WSL2)

## On the desktop
1. Admin PowerShell: `wsl --install -d Ubuntu`, then reboot.
2. Windows Settings: never sleep on AC power; set Windows Update active hours so it does not restart overnight.
3. In Ubuntu, add `[boot]` then `systemd=true` to `/etc/wsl.conf`, then run `wsl --shutdown` in PowerShell.
4. Tailscale: `curl -fsSL https://tailscale.com/install.sh | sh`, then `sudo tailscale up --ssh`.
5. Install `git`, Node (the version in the target repo's `.nvmrc`), `pnpm`, and `gh` from
   https://github.com/cli/cli/blob/trunk/docs/install_linux.md (Ubuntu's own package is too old).
6. Install the agent CLIs you want, then sign in to each: `claude auth login`, `agy login`, `opencode auth login`.
7. `gh auth login` with a token limited to the repos being raced.
8. Clone `herdr-config` and the target repo into `~/github/`, then in `herdr-config` run `./install.sh`.

## On the Mac
9. Copy your race profile over (paths using `~` work on both):
   `scp ~/.config/herdr/ops-config.desktop.json <user>@<desktop>:.config/herdr/ops-config.json`

## Back on the desktop
10. `python3 -B ~/.config/herdr/scripts/ops_race_cli.py doctor` until every line says `ok`.
11. `bash ~/github/herdr-config/deploy/install-service.sh`
12. Start: `python3 -B ~/.config/herdr/scripts/ops_race_cli.py start`
13. On the Mac, to watch it: `herdr machine add <user>@<desktop> --label desktop`

WSL stops when its last session closes. Add a Windows scheduled task at logon that runs
`wsl -d Ubuntu --exec sleep infinity`.

Stop the race on the Mac before starting it on the desktop, so only one host claims issues.
