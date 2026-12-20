#!/usr/bin/env bash
# Serve another Laya model: point laya/current at it and restart Laya. Usage: swap-model.sh home-v5
# On success only the new model and the one it replaced stay on disk.
# If Laya doesn't answer within 2 minutes, the link goes back and Laya restarts on the old model.
set -euo pipefail
models="$HOME/.local/share/svengali-remote/laya"; new=${1:?model folder, e.g. home-v5}; new=${new%/}
case "$new" in */*|.*|"") echo "give a model folder name, e.g. home-v5 (not a path)" >&2; exit 1;; esac
test -f "$models/$new/model.safetensors" || { echo "no model at $models/$new" >&2; exit 1; }
old=$(basename "$(readlink "$models/current")")  # a name, even if the link is absolute
body=$(python3 -c 'import json,sys; sys.path.insert(0, sys.argv[1]); from app.core import tools
print(json.dumps({"state": "is the front door locked", "model": "home", "questions": {"tool": tools.questions()["tool"]}}))' \
  "$(dirname "$0")/..")

restart() {  # a plain restart counts as a failure and wakes the processor backup
  systemctl --user stop laya laya-cpu || true  # stopping laya can wake, then cancel, the backup: "Job canceled"
  systemctl --user stop laya-cpu || true
  systemctl --user reset-failed laya laya-cpu 2>/dev/null || true
  systemctl --user start laya
}
answers() {
  for _ in $(seq 24); do
    curl -sf -m 5 http://127.0.0.1:8790/v1/systemone -H 'Content-Type: application/json' \
      -d "$body" | grep -q '"answers"' && return 0  # any model answers; its exam is try-model.sh
    sleep 5
  done
  return 1
}

ln -sfn "$new" "$models/current"; restart
if answers; then
  echo "Laya now serves $new (was $old)"
  for d in "$models"/*/; do  # keep only the new model and the one it replaced (1.3 GB each)
    v=$(basename "$d")
    [ "$v" = "$new" ] || [ "$v" = "$old" ] || [ -L "${d%/}" ] || { chmod -R u+w "${models:?}/${v:?}"; rm -rf -- "${models:?}/${v:?}"; echo "removed $v"; }
  done
  exit 0
fi
echo "Laya did not answer on $new: going back to $old" >&2
ln -sfn "$old" "$models/current"; restart; answers && echo "back on $old" >&2; exit 1
