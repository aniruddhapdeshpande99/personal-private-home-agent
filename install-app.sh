#!/usr/bin/env bash
# Install the chat app: owner config, image from this checkout (as both test and live), Quadlet units. No sudo.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
conf="$HOME/.config/svengali-remote"
share="$HOME/.local/share/svengali-remote"
owner="${APP_OWNER:-$(tailscale status --json | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['User'][str(d['Self']['UserID'])]['LoginName'])")}"

uv run --project "$here/app" python -m unittest discover -s "$here/tests"

install -d -m 700 "$conf" "$share/app" "$share/app-test"
if [[ ! -e "$conf/app.json" ]]; then
  (umask 077 && printf '{"owner": "%s"}\n' "$owner" > "$conf/app.json")
fi
podman build -q -t localhost/app:test "$here/app"
podman tag localhost/app:test localhost/app:live
install -m 644 "$here/app/quadlet/app.container" "$here/app/quadlet/app-test.container" "$HOME/.config/containers/systemd/"
systemctl --user daemon-reload
systemctl --user restart app app-test
systemctl --user --no-pager --lines=0 status app app-test
