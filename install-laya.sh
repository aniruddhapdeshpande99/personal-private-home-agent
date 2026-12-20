#!/usr/bin/env bash
# Install the Laya decision service: tests, image, Quadlet units, start. Serves the model that
# ~/.local/share/svengali-remote/laya/current points at (laya/training/build.sh makes models;
# laya/swap-model.sh changes the link).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest tests.test_laya_image tests.test_laya_units
models="$HOME/.local/share/svengali-remote/laya"
[ -L "$models/current" ] || ln -sfn home-v3 "$models/current"
test -f "$models/current/model.safetensors" || { echo "model missing: run laya/training/build.sh" >&2; exit 1; }
if [ -n "$(find -L "$models/current" ! -perm -o=r -print -quit)" ]; then echo "model files not readable by the container user: chmod -R a+rX that folder" >&2; exit 1; fi
podman build -t localhost/laya:home-v1 laya/
dest="$HOME/.config/containers/systemd"; mkdir -p "$dest"
install -m 644 laya/quadlet/laya.container laya/quadlet/laya-cpu.container "$dest/"
systemctl --user daemon-reload
# A plain restart counts as a failure and wakes the backup, which then cancels the GPU start.
systemctl --user stop laya laya-cpu || true  # stopping laya can wake, then cancel, the backup: "Job canceled"
systemctl --user stop laya-cpu || true
systemctl --user reset-failed laya laya-cpu 2>/dev/null || true
systemctl --user start laya
systemctl --user --no-pager --lines=0 status laya.service
