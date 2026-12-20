#!/usr/bin/env bash
# Install the Rescue page as a user service (no sudo needed).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
share="$HOME/.local/share/svengali-remote"
conf="$HOME/.config/svengali-remote"
unit_dir="$HOME/.config/systemd/user"
owner="${RESCUE_OWNER:-$(tailscale status --json | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['User'][str(d['Self']['UserID'])]['LoginName'])")}"

python3 -m unittest "$here/tests/test_rescue.py" "$here/tests/test_install.py"

install -d -m 700 "$share" "$conf"
# Read-only copy: changes to the repo never alter the running Rescue until reinstalled.
install -m 555 "$here/rescue/rescue.py" "$share/rescue.py"
if [[ ! -e "$conf/rescue.json" ]]; then
  (umask 077 && printf '{"owner": "%s", "port": 8781}\n' "$owner" > "$conf/rescue.json")
fi
install -d "$unit_dir"
install -m 644 "$here/rescue/rescue.service" "$unit_dir/svengali-rescue.service"
systemctl --user daemon-reload
systemctl --user enable svengali-rescue.service
systemctl --user restart svengali-rescue.service
systemctl --user --no-pager status svengali-rescue.service | head -4
