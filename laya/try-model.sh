#!/usr/bin/env bash
# Exam a trained model before serving it, next to the live one. Usage: try-model.sh home-v4
# Runs it in a throwaway processor-only container on 127.0.0.1:8791; the live Laya is not touched.
# Passes only if the exam meets the swap rule and every flow-check phrase matches.
set -euo pipefail
cd "$(dirname "$0")"
new=${1:?model folder, e.g. home-v4}; dir="$HOME/.local/share/svengali-remote/laya/$new"
test -f "$dir/model.safetensors" || { echo "no model at $dir" >&2; exit 1; }
podman rm -f laya-try >/dev/null 2>&1 || true
podman run -d --rm --name laya-try -p 127.0.0.1:8791:8000 -v "$dir:/models/home:ro" -e LAYA_THREADS=4 \
  --security-opt no-new-privileges --cap-drop all localhost/laya:home-v1 >/dev/null
trap 'podman rm -f laya-try >/dev/null 2>&1 || true' EXIT
ready() { python3 -c 'import sys; sys.path.insert(0, "training"); import eval; eval.ask(sys.argv[1], "hi")' \
  http://127.0.0.1:8791/v1/systemone >/dev/null 2>&1; }
for _ in $(seq 60); do ready && break; sleep 5; done
echo "== live ($(readlink "$HOME/.local/share/svengali-remote/laya/current"))"; python3 training/eval.py http://127.0.0.1:8790/v1/systemone || true
echo "== $new"; exam=0; python3 training/eval.py http://127.0.0.1:8791/v1/systemone || exam=$?
echo "== $new through the chat graph (read only)"; flow=0
LAYA_URL=http://127.0.0.1:8791/v1/systemone uv run --project ../app python training/flow-check.py || flow=$?
exit $(( exam || flow ))
