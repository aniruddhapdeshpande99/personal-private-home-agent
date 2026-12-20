#!/usr/bin/env bash
# Rebuild the Laya home checkpoint from scratch: data -> fine-tune -> install. Usage: build.sh [cpu|cuda] [version]
set -euo pipefail
cd "$(dirname "$0")"
root=$(cd ../.. && pwd)  # repo uv project (the image has its own under laya/)
device=${1:-cpu}; version=${2:-home-v5}
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
uv run --project "$root" --group training python gen.py "$work"
USE_TF=0 HF_HUB_OFFLINE=1 uv run --project "$root" --group training laya-train --data "$work/train.jsonl" --eval "$work/exam.jsonl" \
  --base convaiinnovations/laya-multilingual --out "$work/ckpt" --shuffle-options \
  --micro-batch 4 --grad-accum 16 --device "$device" --seed 13
dest="$HOME/.local/share/svengali-remote/laya/$version"
mkdir -p "$(dirname "$dest")"; { [ -e "$dest" ] && chmod -R u+w "$dest"; } || true; rm -rf "$dest"; cp -r "$work/ckpt" "$dest"; chmod -R a+rX,a-w "$dest"
echo "installed $dest"
