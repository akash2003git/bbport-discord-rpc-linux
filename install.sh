#!/usr/bin/env bash
set -euo pipefail

REPO_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$HOME/.local/bin"

ln -sf "$REPO_DIR/bbport_discord_rpc.py" "$HOME/.local/bin/bbport-discord-rpc"
chmod +x "$REPO_DIR/bbport_discord_rpc.py"

python3 "$REPO_DIR/bbport_discord_rpc.py" --install-desktop "$@"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${XDG_DATA_HOME:-$HOME/.local/share}/applications" >/dev/null 2>&1 || true
fi

echo "Done! Launch 'Bloodborne' or 'Bloodborne (bbport)' from your app launcher (wofi/rofi/menu)."
