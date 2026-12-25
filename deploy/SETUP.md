# Race host setup (Windows desktop with WSL2)

1. In an admin PowerShell: `wsl --install -d Ubuntu`, then reboot.
2. Windows Settings: never sleep on AC power; set Windows Update active hours so it does not restart overnight.
3. In Ubuntu, enable systemd: add `[boot]` then `systemd=true` to `/etc/wsl.conf`, and run `wsl --shutdown`.
4. Install Tailscale and `openssh-server` inside Ubuntu, then `sudo tailscale up --ssh`.
5. Install `git`, `gh`, Node (the repo's `.nvmrc` version), `pnpm`, and the agent CLIs you want to run.
6. Sign in to each: `gh auth login` (use a token limited to the repos being raced), `claude`, `agy login`,
   `opencode auth login`, `omp`.
7. Clone this repo and the target repo, run `./install.sh`, and write `~/.config/herdr/ops-config.json`.
Set `"max_workers": 4` and `"scale_to": 8` in the race section; the increase waits for 24 hours without a memory or
disk shortage.

8. `python3 -B ~/.config/herdr/scripts/ops_race_cli.py doctor` until every line says `ok`.
9. Install `deploy/herdr-race.service` (instructions at the top of the file).
10. On the Mac: `herdr machine add <user>@<desktop> --label desktop`.

WSL stops when its last session closes. Keep one open, or add a Windows scheduled task that runs
`wsl -d Ubuntu --exec sleep infinity` at logon.

The supervisor's `PATH` is set in the service unit. Add the Node install directory to it if workers cannot find `node`.
