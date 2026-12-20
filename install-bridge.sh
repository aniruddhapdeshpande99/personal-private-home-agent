#!/usr/bin/env bash
# Install the host bridge as a user service (no sudo needed).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
share="$HOME/.local/share/svengali-remote"
unit_dir="$HOME/.config/systemd/user"

python3 -m unittest "$here/tests/test_bridge.py"

install -d -m 700 "$share"
# Read-only copy: repo changes never alter the running bridge until reinstalled.
install -m 555 "$here/bridge/bridge.py" "$share/bridge.py"
install -d "$unit_dir"
install -m 644 "$here/bridge/bridge.service" "$unit_dir/svengali-bridge.service"
systemctl --user daemon-reload
systemctl --user enable svengali-bridge.service
systemctl --user restart svengali-bridge.service
systemctl --user --no-pager --lines=0 status svengali-bridge.service
