#!/usr/bin/env bash
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

if command -v abtop >/dev/null 2>&1; then
  exec abtop
fi

clear
cat <<'EOF'

  abtop is not installed in PATH.

  Install the prebuilt arm64 release binary from https://github.com/graykode/abtop/releases
  (Note: `cargo install abtop` does not resolve on crates.io.)

  Example (macOS arm64):
    curl -fsSL https://github.com/graykode/abtop/releases/latest/download/abtop-aarch64-apple-darwin.tar.gz | tar -xz -C ~/.local/bin
    chmod +x ~/.local/bin/abtop

EOF
printf "  Press any key to close..."
IFS= read -rsn1 _ || true
exit 0
