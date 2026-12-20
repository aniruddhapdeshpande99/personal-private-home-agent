#!/usr/bin/env bash
# Install the always-on Remote Control service (no sudo needed).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
conf="$HOME/.config/svengali-remote"
unit_dir="$HOME/.config/systemd/user"

python3 -m unittest "$here/tests/test_rc_config.py"

install -d -m 700 "$conf"
# Read-only: Remote Control reads it once at start; sessions are also denied edits.
install -m 444 "$here/rc/rc-settings.json" "$conf/rc-settings.json"
install -d "$unit_dir"
install -m 644 "$here/rc/claude-rc.service" "$unit_dir/claude-rc.service"

if [[ -e "$HOME/Work/CLAUDE.md" ]] && ! cmp -s "$here/rc/CLAUDE.md" "$HOME/Work/CLAUDE.md"; then
  cp "$HOME/Work/CLAUDE.md" "$HOME/Work/CLAUDE.md.bak.$(date +%s)"
fi
install -m 644 "$here/rc/CLAUDE.md" "$HOME/Work/CLAUDE.md"

systemctl --user daemon-reload
systemctl --user enable claude-rc.service
systemctl --user restart claude-rc.service
systemctl --user --no-pager status claude-rc.service | head -5
