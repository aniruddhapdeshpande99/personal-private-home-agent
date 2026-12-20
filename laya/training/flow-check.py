"""Read-only check of a Laya model through the app's real chat graph. Nothing is ever sent to the lights.

The graph runs with the candidate Laya (LAYA_URL, e.g. the try-model.sh container on :8791) and the live
lights status (read only, through the bridge). Each phrase's step (run / card / ask / handoff), tool and
key arguments must match. Usage: LAYA_URL=http://127.0.0.1:8791/v1/systemone uv run --project app python laya/training/flow-check.py
"""
import os
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))
from app import main  # noqa: E402
from app.core import graph, laya  # noqa: E402

SOCK = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "svengali-bridge" / "bridge.sock"

# (thread, message, kind, tool, args that must match); a thread runs its messages in order (follow-ups).
CHECKS = [
    ("a", "turn off the dining light", "run", "set_light", {"target": "Dining Light", "power": False}),
    ("b", "set bedroom bulb 2 to 40%", "run", "set_light", {"target": "Bedroom Smartbulb #2", "brightness": 40}),
    ("c", "make bedroom bulb 3 warm white", "run", "set_light", {"target": "Bedroom Smartbulb #3", "white": 2700}),
    ("p", "make the dining light blue", "ask", "set_light", {}),  # a wall switch: on or off only
    ("q", "switch off the garage light", "ask", "set_light", {}),  # no such light
    ("d", "set the thermostat to auto 70 to 78", "card", "set_thermostat", {"mode": "auto", "heat": 70, "cool": 78}),
    ("e", "set thermostat to auto 80 - 70", "card", "set_thermostat", {"heat": 70, "cool": 80}),
    ("f", "turn on the kitchen light", "ask", "set_light", {}),
    ("g", "save this as", "ask", "save_preset", {}),
    ("h", "बेडरूम की लाइटें बंद करो", "run", "set_light", {"target": "bedroom", "power": False}),
    ("i", "68 से 76 के बीच ऑटो रखो", "card", "set_thermostat", {"mode": "auto", "heat": 68, "cool": 76}),
    ("j", "hall bulb 1 off kar do", "run", "set_light", {"target": "Hall Smartbulb #1", "power": False}),
    ("k", "fan auto pe rakho", "card", "set_thermostat", {"fan": "auto"}),
    ("l", "is the front door locked", "run", "get_lock", {}),
    ("m", "turn on the hall", "run", "set_light", {"target": "hall", "power": True}),
    ("m", "bedroom too", "run", "set_light", {"target": "bedroom", "power": True}),
    ("n", "dim the bedroom to 30%", "run", "set_light", {"target": "bedroom", "brightness": 30}),
    ("n", "hall mein bhi", "run", "set_light", {"target": "hall", "brightness": 30}),
    ("o", "what's the weather in Paris", "handoff", "other", {}),
    ("r", "show me the door", "run", "camera", {"view": "snapshot"}),  # one camera, one view
    ("s", "show me live view", "run", "camera", {"view": "live"}),
    ("t", "unlock the front door", "refuse", "lock_control", {}),
]


def main_():
    bridge = main.socket_bridge(SOCK)

    def status():
        res = bridge("lights.status", {})  # the only bridge call: a read
        return res.get("data") if res.get("ok") and isinstance(res.get("data"), dict) else {}

    names = [p.get("name") for p in status().get("presets") or [] if p.get("name")]
    flow = graph.build(laya.decide, status, lambda: names)
    bad = 0
    for thread, text, kind, tool, want in CHECKS:
        s = graph.run(flow, thread, text, time.time())
        ok = s.kind == kind and s.tool == tool and all(s.args.get(k) == v for k, v in want.items())
        bad += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {text!r}: {s.kind} {s.tool} {s.args}"
              + ("" if ok else f"  (want {kind} {tool} {want})"))
    print(f"{len(CHECKS) - bad}/{len(CHECKS)} match")
    return bad


if __name__ == "__main__":
    sys.exit(1 if main_() else 0)
