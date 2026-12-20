#!/usr/bin/env bash
# Install the Qwen reply writer: verify the model file, install the Quadlet unit. Does not start it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
dir="$HOME/.local/share/svengali-remote/qwen"
file="$dir/Qwen3-1.7B-Q8_0.gguf"
sum=061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a  # Qwen/Qwen3-1.7B-GGUF on Hugging Face

python3 -m unittest "$here/tests/test_qwen_units.py"
[ -f "$file" ] || hf download Qwen/Qwen3-1.7B-GGUF Qwen3-1.7B-Q8_0.gguf --local-dir "$dir"
echo "$sum  $file" | sha256sum -c --quiet
chmod a+r,a-w "$file"
install -m 644 "$here/qwen/qwen.container" "$HOME/.config/containers/systemd/qwen.container"
systemctl --user daemon-reload
echo "qwen installed (not started): systemctl --user start qwen"
