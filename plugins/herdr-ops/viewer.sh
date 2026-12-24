#!/usr/bin/env bash
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
gzg herdr-plugin viewer || exec bash "$HOME/.config/herdr/scripts/link-github-preview.sh" "$GHZINGA_TARGET"
