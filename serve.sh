#!/usr/bin/env bash
# Publish the app (live :80, test :8080), Rescue and Jellyfin on the tailnet only. Plain HTTP inside the tailnet:
# WireGuard already encrypts it, and no certificate means the PC's name is never
# written to public certificate logs. Never funnel.
set -euo pipefail
host=$(tailscale status --json | python3 -c "import json,sys;print(json.load(sys.stdin)['Self']['DNSName'].split('.')[0])")
tailscale serve --bg --http=80 http://127.0.0.1:8800
tailscale serve --bg --http=8080 http://127.0.0.1:8801
tailscale serve --bg --http=8444 http://127.0.0.1:8781
tailscale serve --bg --http=8096 http://127.0.0.1:8096
tailscale serve status
echo "App:      http://$host"
echo "App test: http://$host:8080"
echo "Rescue:   http://$host:8444"
echo "Jellyfin: http://$host:8096"
if tailscale funnel status 2>/dev/null | grep -qi 'funnel on'; then
  echo "ERROR: something is published publicly with funnel" >&2; exit 1
fi
