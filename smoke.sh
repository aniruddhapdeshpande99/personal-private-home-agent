#!/usr/bin/env bash
# One-shot health check of the base layer. Read-only. Prints PASS/FAIL per check.
set -uo pipefail
fail=0
check() { local name=$1; shift; if "$@" >/dev/null 2>&1; then echo "PASS $name"; else echo "FAIL $name"; fail=1; fi; }
host=$(tailscale status --json 2>/dev/null | python3 -c "import json,sys;print(json.load(sys.stdin)['Self']['DNSName'].rstrip('.'))")
code() { curl -s -m 10 -o /dev/null -w '%{http_code}' "$@"; }

check remote-control systemctl --user is-active claude-rc
check rescue-service systemctl --user is-active svengali-rescue
check tailscale-online test -n "$host"
check serve-ports bash -c 'tailscale serve status --json | python3 -c "import json,sys;d=json.load(sys.stdin);assert sorted(d.get(\"TCP\",{}))==[\"80\",\"8080\",\"8096\",\"8444\"],d"'
check no-funnel bash -c '! tailscale funnel status 2>/dev/null | grep -qi "funnel on"'
check rescue-owner test "$(code "http://$host:8444/")" = 200
check rescue-stranger test "$(code http://127.0.0.1:8781/)" = 403
check login-days python3 -c "
import json,time,pathlib
o=json.loads((pathlib.Path.home()/'.claude/.credentials.json').read_text())['claudeAiOauth']
d=(o['refreshTokenExpiresAt']/1000-time.time())/86400
print(f'{d:.1f} days'); assert d>2"
check lights bash -c 'lights --client remote --json status --cached | python3 -c "import json,sys;assert json.load(sys.stdin)[\"ok\"]"'
check laya bash -c 'curl -s -m 10 -H "Content-Type: application/json" -d "{\"state\":\"dim the hall to 30%\",\"model\":\"home\",\"questions\":{\"tool\":{\"type\":\"choice\",\"instructions\":\"Which home action does the person want?\",\"criteria\":{\"set_light\":\"turn a light, a room or all lights on or off, dim, brighten, or change colour or white\",\"get_lights\":\"ask which lights are on\",\"other\":\"anything else: a question or task for Claude\"}}}}" http://127.0.0.1:8790/v1/systemone | python3 -c "import json,sys;assert json.load(sys.stdin)[\"answers\"][\"tool\"][\"choice\"]==\"set_light\""'
check bridge systemctl --user is-active svengali-bridge
check app-owner test "$(code "http://$host/")" = 200
check app-stranger test "$(code http://127.0.0.1:8800/)" = 403
check app-test-owner test "$(code "http://$host:8080/")" = 200
check app-test-stranger test "$(code http://127.0.0.1:8801/)" = 403
check app-loopback-only bash -c '! ss -ltnH "( sport = :8800 or sport = :8801 or sport = :8792 )" | grep -v -q "127.0.0.1:"'
check laya-loopback-only bash -c '! ss -ltnH "sport = :8790" | grep -v -q "127.0.0.1:8790"'
python3 -c "
import json,time,pathlib
o=json.loads((pathlib.Path.home()/'.claude/.credentials.json').read_text())['claudeAiOauth']
print(f'Claude login ends in {(o[\"refreshTokenExpiresAt\"]/1000-time.time())/86400:.1f} days')" 2>/dev/null
exit "$fail"
