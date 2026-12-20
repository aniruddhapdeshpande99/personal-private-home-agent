"""Host bridge: the app container's only way to act on this PC.

A fixed table of typed actions on a Unix socket (one JSON request per connection). Every action is built as argv
lists from validated values and run with a timeout; never a shell, never free text as a command. The one free-text
value is a Claude hand-off message, passed as a single argument after "--".
"""
import base64
import json
import os
import pathlib
import re
import socketserver
import subprocess
import threading

HOME = pathlib.Path.home()
ROOMS = {"hall": ["hall"], "bedroom": ["bedroom-spare"], "all": ["hall", "bedroom-spare"]}
HEX = {"blue": "0000ff", "red": "ff0000", "green": "00ff00", "purple": "8000ff", "yellow": "ffd000",
       "orange": "ff8000", "pink": "ff40a0"}
WHITES = {"white": "6500", "warm white": "2700"}  # the lights CLI takes hex or kelvin, never names
BULBS = ("Hall Smartbulb #1", "Hall Smartbulb #2", "Hall Smartbulb #3", "Hall Smartbulb #4", "Dining Light",
         "Entry - Light", "Bedroom Smartbulb #1", "Bedroom Smartbulb #2", "Bedroom Smartbulb #3")
SESSIONS = {"assist", "agent-dev", "custom"}  # never "home": it is always running and the owner's own
MODELS = {"haiku", "sonnet"}
STATE = HOME / ".local/state/svengali-remote/sessions.json"
RC_SETTINGS = HOME / ".config/svengali-remote/rc-settings.json"
TIMEOUT = 60


class Invalid(Exception):
    pass


def _int(args, key, lo, hi):
    v = args.get(key)
    if type(v) is not int or not lo <= v <= hi:
        raise Invalid(f"{key} must be {lo}-{hi}")
    return v


def _lights(*words):
    return ["lights", "--json", *words]


def _sysd(*words):
    return ["systemctl", "--user", *words]


def _preset(args):
    name = args.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}", name):
        raise Invalid("unknown preset name")
    return [_lights("preset", "apply", name)]


def _color_words(color):
    """A colour name or six hex digits -> the CLI's words."""
    if color in WHITES:
        return ["white", WHITES[color]]
    if color in HEX:
        return ["color", HEX[color]]
    if isinstance(color, str) and re.fullmatch(r"[0-9a-fA-F]{6}", color):
        return ["color", color.lower()]
    raise Invalid("unknown colour")


def _set(args):
    """One bulb, a room or all: power first, then brightness, colour, white."""
    target = args.get("target")
    if target in BULBS:
        heads = [["set", target]]
    elif target in ROOMS:
        heads = [["room", r] for r in ROOMS[target]]
    else:
        raise Invalid("unknown light")
    words = []
    if "power" in args:
        if type(args["power"]) is not bool:
            raise Invalid("power must be true or false")
        words.append(["power", "on" if args["power"] else "off"])
    if "brightness" in args:
        words.append(["brightness", str(_int(args, "brightness", 1, 100))])
    if "color" in args:
        words.append(_color_words(args["color"]))
    if "white" in args:
        words.append(["white", str(_int(args, "white", 2000, 9000))])
    if not words:
        raise Invalid("nothing to change")
    if args.get("recent", True) is not True:
        if args["recent"] is not False:
            raise Invalid("recent must be true or false")
        words = [w + ["--no-recent"] if w[0] in ("color", "white") else w for w in words]  # picker drags
    if target == "all" and words[0][0] == "power":
        return [_lights("all", words[0][1])] + [_lights(*h, *w) for w in words[1:] for h in heads]
    return [_lights(*h, *w) for w in words for h in heads]


def _thermostat_apply(args, runner):
    """Mode first, then set points, then fan; auto keeps cool at least 2 above heat."""
    cmds, mode = [], args.get("mode")
    if mode is not None:
        if mode not in ("heat", "cool", "auto", "off"):
            raise Invalid("unknown mode")
        cmds.append(_lights("thermostat", "off") if mode == "off" else _lights("thermostat", "mode", mode))
    order = ["heat", "cool"]
    if "heat" in args and "cool" in args:
        _int(args, "heat", 50, 90), _int(args, "cool", 50, 90)
        if mode == "auto" and args["cool"] < args["heat"] + 2:
            raise Invalid("in auto, cool must be at least 2 above heat")
        cur = _exec([_lights("thermostat")], runner)["data"]  # the CLI checks the gap on each change: widen first
        heat_now = (cur.get("thermostat") or {}).get("heat") if isinstance(cur, dict) else None
        if isinstance(heat_now, int) and args["cool"] >= heat_now + 2:
            order = ["cool", "heat"]
    for key in order:
        if key in args:
            cmds.append(_lights("thermostat", key, str(_int(args, key, 50, 90))))
    if "fan" in args:
        if args["fan"] not in ("auto", "on"):
            raise Invalid("fan must be auto or on")
        cmds.append(_lights("thermostat", "fan", args["fan"]))
    if not cmds:
        raise Invalid("nothing to change")
    return cmds


SETTING = {"powerSwitch": (0, 1), "brightness": (1, 100), "colorRgb": (0, 0xFFFFFF), "colorTemperatureK": (2000, 9000)}


def _restore(args):
    """Revert for the picker: put each bulb back as it was (the plugin's snapshot shape)."""
    snap = args.get("snapshot")
    if not isinstance(snap, dict) or not 0 < len(snap) <= 40:
        raise Invalid("snapshot must name 1-40 bulbs")
    settings = []
    for dev, s in snap.items():
        if not re.fullmatch(r"[0-9A-Za-z:_-]{1,64}", dev) or not isinstance(s, dict) or not s or not set(s) <= set(SETTING):
            raise Invalid("bad snapshot")
        for k, (lo, hi) in SETTING.items():
            if k in s:
                _int(s, k, lo, hi)
        settings.append({"device": dev, "setting": s})
    return settings


def _preset_save(args, runner):
    """Save every bulb's live state as a new preset; never overwrites."""
    name = args.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}", name):
        raise Invalid("preset name must be 1-40 letters, digits, spaces, _ or -")
    status = _exec([_lights("status")], runner)["data"]
    if not isinstance(status, dict):
        raise Invalid("could not read the lights")
    if name.casefold() in {p.get("name", "").casefold() for p in status.get("presets", [])}:
        raise Invalid("exists")
    entries = []
    for d in status.get("devices", []):
        o = d.get("observed") or {}
        if o.get("powerSwitch") is None:
            continue
        s = {"powerSwitch": o["powerSwitch"]}
        if o["powerSwitch"] and d.get("source") != "smartrent":  # wall switches: on/off only
            s["brightness"] = o.get("brightness")
            s.update({"colorRgb": o["colorRgb"]} if o.get("colorRgb") is not None
                     else {"colorTemperatureK": o.get("colorTemperatureK")})
        entries.append({"device": d["id"], "set": s})
    return _exec([_lights("preset", "save")], runner, stdin=json.dumps({"name": name, "entries": entries}))


ACTIONS = {
    "lights.status": lambda a: [_lights("status")],
    "lights.set": _set,
    "lights.preset": _preset,  # apply; save is lights.preset_save; rename/remove are not exposed
    "lights.restore": None,  # special: JSON on stdin
    "lights.preset_save": None,  # special: reads live state first, JSON on stdin
    "lock.status": lambda a: [_lights("lock")],
    "thermostat.status": lambda a: [_lights("thermostat")],
    "thermostat.apply": None,  # special: may read the set points first
    "jf.status": lambda a: [["jf", "status", "--json"]],
    "jf.up": lambda a: [["jf", "up", "--no-browser"]],
    "jf.down": lambda a: [["jf", "down"]],
    "whisper.status": lambda a: [["superwhisper", "status"]],
    "whisper.load": lambda a: [["superwhisper", "models", "load"]],
    "whisper.unload": lambda a: [["superwhisper", "models", "unload"]],
    "qwen.status": lambda a: [_sysd("is-active", "qwen")],
    "qwen.start": lambda a: [_sysd("start", "qwen")],
    "qwen.stop": lambda a: [_sysd("stop", "qwen")],
    "laya.status": lambda a: [_sysd("is-active", "laya", "laya-cpu")],
    "laya.retry_gpu": lambda a: [_sysd("stop", "laya", "laya-cpu"), _sysd("reset-failed", "laya", "laya-cpu"),
                                 _sysd("start", "laya")],
    "snapshot": lambda a: [_sysd("is-active", "claude-rc", "svengali-rescue", "svengali-bridge", "laya", "laya-cpu", "qwen", "app"),
                           ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv"],
                           ["free", "-m"], ["df", "-h", str(HOME)],
                           ["journalctl", "--user", "-p", "err", "--since", "-1h", "-n", "20", "--no-pager"]],
    "claude.handoff": None,  # special: session bookkeeping
    "cam.snap": None,  # special: camera, see _camera
    "cam.live_on": None,
    "cam.frame": None,
    "cam.live_off": None,
}

CAMERA = os.environ.get("BRIDGE_CAMERA", "/dev/video0")  # real by-id path: ~/.config/svengali-remote/bridge.env
LIVE_UNIT = "svengali-cam-live"
CAMERA_LOCK = threading.Lock()  # one camera call at a time: the bridge serves each request on its own thread


def _grab(size):
    """The camera's own JPEG frames, copied: no decode, no encode, no GPU."""
    return ["ffmpeg", "-loglevel", "error", "-f", "v4l2", "-input_format", "mjpeg", "-video_size", size, "-i", CAMERA]


def _jpeg(path):
    return {"ok": True, "data": {"jpeg": base64.b64encode(path.read_bytes()).decode()}, "error": None}


def _camera(action, args, runner, cam_dir):
    if args:
        raise Invalid("camera actions take no arguments")
    with CAMERA_LOCK:
        return _camera_locked(action, runner, cam_dir)


def _camera_locked(action, runner, cam_dir):
    live = cam_dir / "live.jpg"
    is_live = runner(_sysd("is-active", LIVE_UNIT), capture_output=True, text=True, timeout=TIMEOUT).returncode == 0
    if action == "cam.live_off":
        runner(_sysd("stop", LIVE_UNIT), capture_output=True, text=True, timeout=TIMEOUT)
        live.unlink(missing_ok=True)
        return {"ok": True, "data": None, "error": None}
    if action == "cam.frame":
        return _jpeg(live) if is_live and live.exists() else {"ok": False, "data": None, "error": "not live"}
    if action == "cam.snap" and is_live and live.exists():  # the camera is busy: its newest live frame is the snapshot
        return _jpeg(live)
    cam_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if action == "cam.live_on":
        if is_live:
            return {"ok": True, "data": None, "error": None}
        live.unlink(missing_ok=True)  # never serve a frame left by an earlier run
        # 5 minutes at most, whatever happens to the app; the frame lives in tmpfs only
        argv = ["systemd-run", "--user", f"--unit={LIVE_UNIT}", "--collect", "-p", "RuntimeMaxSec=300",
                *_grab("640x360"), "-c:v", "copy", "-f", "image2", "-update", "1", "-atomic_writing", "1", "-y", str(live)]
        return _exec([argv], runner)
    snap = cam_dir / "snap.jpg"
    try:  # skip half a second while the exposure settles
        res = _exec([[*_grab("1280x720"), "-ss", "0.5", "-frames:v", "1", "-c:v", "copy", "-f", "image2", "-y", str(snap)]], runner)
        return _jpeg(snap) if res["ok"] and snap.exists() else {**res, "ok": False, "error": res["error"] or "no frame"}
    finally:
        snap.unlink(missing_ok=True)


def _exec(cmds, runner, stdin=None):
    out = []
    for argv in cmds:
        p = runner(argv, capture_output=True, text=True, timeout=TIMEOUT, shell=False, input=stdin)
        text = (p.stdout or "").strip()
        try:
            data = json.loads(text)
        except ValueError:
            data = text
        out.append({"argv": argv[:3], "code": p.returncode, "data": data, "stderr": (p.stderr or "")[-400:]})
    ok = all(o["code"] == 0 for o in out)
    data = out[0]["data"] if len(out) == 1 else out
    bad = next((o for o in out if o["code"] != 0), None)
    why = bad and isinstance(bad["data"], dict) and isinstance(bad["data"].get("error"), dict) and bad["data"]["error"].get("message")
    return {"ok": ok, "data": data, "error": None if ok else (why or bad["stderr"] or "command failed")}


def _handoff(args, runner, state):
    session, model, msg = args.get("session"), args.get("model"), args.get("message")
    if session not in SESSIONS:
        raise Invalid("unknown session")
    if model not in MODELS:
        raise Invalid("unknown model")
    if not isinstance(msg, str) or not msg.strip() or len(msg) > 8000:
        raise Invalid("message must be 1-8000 characters")
    known = json.loads(state.read_text()) if state.exists() else {}
    agents = _exec([["claude", "agents", "--json"]], runner)["data"]
    agents = agents if isinstance(agents, list) else []
    sid = known.get(session)
    live = next((a for a in agents if a.get("sessionId") == sid), None) if sid else None
    if live and live.get("state") == "working":
        return {"ok": False, "data": None, "error": "busy"}
    if live and live.get("id"):  # finished but its process lives on; --resume would start a copy (found live)
        _exec([["claude", "stop", live["id"]]], runner)
    common = ["--model", model, "--settings", str(RC_SETTINGS), "--permission-mode", "default", "--", msg.strip()]
    # --name sets the display name; --remote-control alone does not (found live).
    resume = ["--resume", sid] if sid else []
    argv = ["claude", "--bg", *resume, "--name", session, "--remote-control", session, *common]
    res = _exec([argv], runner)
    if res["ok"]:  # remember the newest session (resume continues under a new id): "backgrounded · <short id>"
        m = re.search(r"backgrounded\W+([0-9a-f]{6,})", str(res["data"]))
        after = _exec([["claude", "agents", "--json"]], runner)["data"] if m else []
        match = [a for a in (after if isinstance(after, list) else []) if a.get("id") == m.group(1)] if m else []
        if match:
            known[session] = match[0]["sessionId"]
            state.parent.mkdir(parents=True, exist_ok=True)
            state.write_text(json.dumps(known))
    return res


def run(action, args, runner=subprocess.run, state=STATE, cam_dir=None):
    if action not in ACTIONS or not isinstance(args, dict):
        return {"ok": False, "data": None, "error": "unknown action"}
    try:
        if action.startswith("cam."):
            return _camera(action, args, runner, cam_dir or socket_path().parent / "cam")
        if action == "thermostat.apply":
            return _exec(_thermostat_apply(args, runner), runner)
        if action == "lights.restore":
            return _exec([_lights("apply", "--no-recent")], runner, stdin=json.dumps({"settings": _restore(args)}))
        if action == "lights.preset_save":
            return _preset_save(args, runner)
        if action == "claude.handoff":
            return _handoff(args, runner, state)
        return _exec(ACTIONS[action](args), runner)
    except Invalid as e:
        return {"ok": False, "data": None, "error": str(e)}
    except TypeError:  # an unhashable value (a JSON list) where a name belongs
        return {"ok": False, "data": None, "error": "bad arguments"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "data": None, "error": "timed out"}
    except OSError as e:
        return {"ok": False, "data": None, "error": f"could not run: {e.strerror}"}


def handle(raw: bytes, runner=subprocess.run) -> bytes:
    try:
        req = json.loads(raw)
        res = run(req.get("action"), req.get("args", {}), runner=runner)
    except (ValueError, AttributeError):
        res = {"ok": False, "data": None, "error": "bad request"}
    return json.dumps(res).encode() + b"\n"


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(handle(self.rfile.readline(65536)))


def socket_path():
    """The app mounts this directory, not the socket file, so it sees the new socket after a bridge restart."""
    d = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "svengali-bridge"
    d.mkdir(mode=0o700, exist_ok=True)
    d.chmod(0o700)
    return d / "bridge.sock"


def main():
    path = socket_path()
    path.unlink(missing_ok=True)
    old = os.umask(0o177)  # socket mode 600: only this user (and the app container mapped to it)
    server = socketserver.ThreadingUnixStreamServer(str(path), _Handler)
    os.umask(old)
    print(f"bridge: listening on {path}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
