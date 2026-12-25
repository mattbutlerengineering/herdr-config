#!/usr/bin/env bash
# Install the race supervisor as a systemd user service, keeping this shell's PATH
# so the service finds the same node and agent CLIs that `doctor` checked.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
unit_dir="$HOME/.config/systemd/user"
mkdir -p "$unit_dir"

while IFS= read -r line; do
  case "$line" in
    Environment=PATH=*) printf 'Environment="PATH=%s"\n' "$PATH" ;;
    *) printf '%s\n' "$line" ;;
  esac
done < "$here/herdr-race.service" > "$unit_dir/herdr-race.service"

systemctl --user daemon-reload
systemctl --user enable --now herdr-race
loginctl enable-linger
echo "Installed. Logs: journalctl --user -u herdr-race -f"
