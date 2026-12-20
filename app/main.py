"""Private chat app (tailnet only, owner only).

text -> graph (preset names, Laya's tool and choices, typed numbers, checks) -> run / Yes card / ask / refuse /
Claude hand-off -> host bridge -> reply (template, or Qwen's rewording when it is on).
Confirm cards are single-use and die with New chat. Nothing a helper does wrong turns into a 500.
"""
import asyncio
import base64
import collections
import concurrent.futures
import ipaddress
import json
import os
import pathlib
import socket
import re
from typing import Literal
import time
import uuid

import anyio

from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, StrictBool

from app.core import graph, tools
from app.core import laya, learnlog, memory, reply

CARD_TTL = 600
HERE = pathlib.Path(__file__).parent
TAILNET = ipaddress.ip_network("100.64.0.0/10")


def _our_host(host):
    """Loopback, a MagicDNS name or a tailnet IP. A DNS-rebinding page arrives with its own domain and is refused."""
    name = (urlsplit("//" + (host or "")).hostname or "").rstrip(".")
    if name in ("localhost", "127.0.0.1") or name.endswith(".ts.net") or (name and "." not in name):
        return True
    try:
        return ipaddress.ip_address(name) in TAILNET
    except ValueError:
        return False


SLOW = {"jf.up", "jf.down", "whisper.load", "whisper.unload", "qwen.start", "qwen.stop", "laya.retry_gpu"}


def timeout_for(action):
    """Status reads fail fast so a stuck bridge can't tie up the app; a hand-off may run 4 steps of 60 s."""
    return 300 if action == "claude.handoff" else 120 if action in SLOW else 20


def bridge_call(tool, args):
    """The one bridge action a tool's checked arguments become."""
    if tool == "jellyfin":
        return ("jf.up" if args.get("power") == "on" else "jf.down"), {}
    if tool == "apply_preset":
        return "lights.preset", {"name": args["name"]}
    return tools.TOOLS[tool].bridge, dict(args)


def room_of(target):
    """The Home tab room a light target is in (for Open in Home)."""
    if target in ("hall", "bedroom"):
        return target
    name = next((k for k, v in tools.BULBS.items() if v == target), "")
    return "bedroom" if name.startswith("bedroom") else "hall" if name else None


def describe(tool, args):
    """Plain words for what a call does, for replies and cards: "Dining Light off", "Auto, heat 70, cool 80"."""
    if tool == "set_light":
        parts = [args.get("target", "the lights")]
        if "power" in args and not ("brightness" in args and args["power"]):
            parts.append("on" if args["power"] else "off")
        if "brightness" in args:
            parts.append(f"at {args['brightness']}%")
        if "color" in args:
            parts.append(args["color"])
        if "white" in args:
            parts.append(f"white {args['white']} K")
        return " ".join(parts)
    if tool == "set_thermostat":
        parts = [args["mode"].capitalize()] if "mode" in args else []
        parts += [f"{k} {args[k]}°" for k in ("heat", "cool") if k in args]
        parts += [f"fan {args['fan']}"] if "fan" in args else []
        return ", ".join(parts)
    return ""


def socket_bridge(path):
    def call(action, args):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout_for(action))
            s.connect(str(path))
            s.sendall(json.dumps({"action": action, "args": args}).encode() + b"\n")
            return json.loads(s.makefile().readline())
    return call


class Quick(BaseModel):
    what: Literal["door", "temp"]


class Chat(BaseModel):
    text: str


class Confirm(BaseModel):
    id: str
    yes: bool


class Toggle(BaseModel):
    on: bool


class Thermo(BaseModel):
    model_config = {"extra": "forbid"}
    mode: Literal["heat", "cool", "auto", "off"] | None = None
    heat: int | None = Field(None, ge=50, le=90)
    cool: int | None = Field(None, ge=50, le=90)
    fan: Literal["auto", "on"] | None = None


class HomeAct(BaseModel):
    """One Home-tab change; exactly one kind per request. The bridge checks names and ranges again."""
    model_config = {"extra": "forbid"}
    target: str | None = Field(None, max_length=64)
    power: StrictBool | None = None
    brightness: int | None = Field(None, ge=1, le=100)
    color: str | None = Field(None, pattern=r"^[0-9a-fA-F]{6}$")
    white: int | None = Field(None, ge=2000, le=9000)
    recent: StrictBool = True
    preset: str | None = Field(None, max_length=40)
    save_preset: str | None = Field(None, max_length=40)
    restore: dict[str, dict[str, int]] | None = None
    thermostat: Thermo | None = None


class AdminAct(BaseModel):
    action: str


ADMIN_CARDS = {"laya.retry_gpu": ("laya_retry", {}), "jf.up": ("jellyfin", {"power": "on"}),
               "jf.down": ("jellyfin", {"power": "off"})}


SNAPSHOT_UNITS = ("claude-rc", "svengali-rescue", "svengali-bridge", "laya", "laya-cpu", "qwen", "app")  # bridge order


def _pc(snap):
    """The bridge's snapshot (raw command output) as a few readable lines for the Admin tab."""
    out = {"services": {}, "gpu": None, "memory": None, "disk": None, "errors": []}
    if not isinstance(snap, list) or len(snap) < 5:
        return out
    text = [str((x or {}).get("data") or "") for x in snap]
    out["services"] = dict(zip(SNAPSHOT_UNITS, text[0].split()))
    def part(fn):  # each part on its own: a failing nvidia-smi must not hide memory and disk
        try:
            return fn()
        except (IndexError, ValueError, StopIteration):
            return None
    gpu = part(lambda: [p.split()[0] for p in text[1].splitlines()[-1].split(",")[:2]])
    out["gpu"] = f"{gpu[0]} / {gpu[1]} MiB" if gpu and len(gpu) == 2 and gpu[0].isdigit() else None
    mem = part(lambda: next(line.split() for line in text[2].splitlines() if line.startswith("Mem:")))
    out["memory"] = f"{mem[2]} / {mem[1]} MB" if mem else None
    out["disk"] = part(lambda: text[3].splitlines()[-1].split()[4])
    # Podman files a container's whole stderr as priority err; Uvicorn writes its INFO lines there.
    out["errors"] = [line for line in text[4].splitlines()
                     if line.strip() and not line.startswith("--") and " INFO: " not in line][-5:]
    return out


LIGHTS_LIBS = {"view": "View", "thermostat": "Thermo", "presets": "Presets", "throttle": "Throttle", "revert": "Revert"}
HOME_KEYS = ("home", "paused", "rooms", "devices", "presets", "thermostat", "lock")  # never the SmartRent account


def _home_status(data):
    """What the lights plugin's own view logic reads, as `lights status` gives it."""
    data = data if isinstance(data, dict) else {}
    return {k: data.get(k) for k in HOME_KEYS}


def _lights_detail(data):
    if not isinstance(data, dict):
        return "unknown"
    names = {r.get("id"): r.get("name") or r.get("id") for r in data.get("rooms", [])}
    rooms = {}
    for d in data.get("devices", []):
        on = (d.get("observed") or {}).get("powerSwitch") == 1
        r = rooms.setdefault(names.get(d.get("room"), d.get("room") or "other"), [0, 0])
        r[0] += on
        r[1] += 1
    return "; ".join(f"{room}: {n} of {t} on" if n else f"{room}: off" for room, (n, t) in rooms.items()) or "unknown"


def create_app(owner, bridge, decide=laya.decide, writer=reply.write, log_path=pathlib.Path("/data/learn.db"),
               live_seconds=300, frame_every=0.2):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    chats, log, cards = memory.Chats(), learnlog.Log(log_path), {}
    shots = collections.OrderedDict()  # picture id -> JPEG bytes, in memory only; the newest 20
    viewers, cam_lock = {"n": 0}, asyncio.Lock()
    log.prune()

    def safe_bridge(action, args):
        try:
            return bridge(action, args)
        except (OSError, ValueError) as e:
            return {"ok": False, "data": None, "error": f"home bridge unavailable ({type(e).__name__})"}

    def user_of(request: Request):
        if request.headers.get("Tailscale-User-Login") != owner or not _our_host(request.headers.get("host")):
            raise HTTPException(403, "forbidden")
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and urlsplit(origin).netloc != request.headers.get("host"):
            raise HTTPException(403, "forbidden")
        return owner

    def qwen_on():
        r = safe_bridge("qwen.status", {})
        return r.get("ok") is True and str(r.get("data")).strip() == "active"

    def say(user, intent, outcome, vals, card=None, request="", args=None):
        result = {"intent": intent, "outcome": outcome, "values": vals, "request": request, "args": args or {}}
        text = writer(result, chats.get(user), qwen_on())
        chats.add(user, "assistant", text)
        return {"reply": text, "card": card}

    def card_for(user, intent, action, args, vals, outcome="confirm"):
        cid = uuid.uuid4().hex
        cards[cid] = {"user": user, "intent": intent, "action": action, "args": args, "values": vals,
                      "until": time.monotonic() + CARD_TTL}
        return say(user, intent, outcome, vals, card={"id": cid, "label": "Yes" if outcome == "confirm" else "Send"})

    def handoff_card(user, text, step, vals):
        effort = step.args.get("effort", "simple")
        model = "sonnet" if effort == "hard" else "haiku"
        msg = (f"Request from the home app: {text}\n\nLaya's guess: tool={step.tool}, effort={effort}, "
               f"confidence={step.confidence:.2f}. Help the owner with it; ask before changing anything.")
        return card_for(user, "other", "claude.handoff", {"session": "assist", "model": model, "message": msg},
                        {**vals, "session": "assist"}, outcome="handoff")

    def act(user, intent, action, args, vals):
        res = safe_bridge(action, args)
        if not res.get("ok"):
            return say(user, intent, "failed", {**vals, "detail": res.get("error") or ""})
        return say(user, intent, "ok", vals)

    @app.get("/healthz")
    async def healthz():  # async: answers even when every worker thread is busy
        return {"ok": True}

    @app.get("/", response_class=HTMLResponse)
    def page(request: Request):
        user_of(request)
        return (HERE / "static" / "app.html").read_text()

    docs = HERE / "static" / "docs"

    @app.get("/docs/", response_class=HTMLResponse)
    def docs_index(request: Request):
        user_of(request)
        links = "".join(f'<li><a href="{f.name}">{f.stem}</a></li>' for f in sorted(docs.glob("*.html")))
        return f"<!DOCTYPE html><meta name=viewport content='width=device-width'><title>Designs</title><ul>{links}</ul>"

    @app.get("/docs/{name}", response_class=HTMLResponse)
    def doc_page(name: str, request: Request):
        user_of(request)
        if not re.fullmatch(r"[a-z0-9-]+\.html", name) or not (docs / name).is_file():
            raise HTTPException(404, "not found")
        return (docs / name).read_text()

    @app.get("/icon.svg")
    def icon(request: Request):
        user_of(request)
        return FileResponse(HERE / "static" / "icon.svg", media_type="image/svg+xml")

    @app.get("/apple-touch-icon.png")
    def touch_icon(request: Request):
        user_of(request)
        return FileResponse(HERE / "static" / "apple-touch-icon.png", media_type="image/png")

    def camera_reply(kind, reply):
        """A picture for the chat. Live: the snapshot is the poster; nothing streams until it is tapped."""
        res = safe_bridge("cam.snap", {})
        jpeg = res.get("ok") and isinstance(res.get("data"), dict) and res["data"].get("jpeg")
        if not jpeg:
            return reply("failed", {"detail": res.get("error") or "The camera sent no picture."})
        sid = uuid.uuid4().hex
        shots[sid] = base64.b64decode(jpeg)
        while len(shots) > 20:
            shots.popitem(last=False)
        out = reply("ok")
        out["image"] = {"kind": kind, "src": f"/api/camera/shot/{sid}"}
        if kind == "live":
            out["image"]["live"] = "/api/camera/live"
        return out

    def reading(action, key):
        res = safe_bridge(action, {})
        data = res.get("data") if res.get("ok") and isinstance(res.get("data"), dict) else {}
        return data.get(key) if isinstance(data.get(key), dict) else None, data.get("message") or ""

    @app.get("/api/status")
    def status(request: Request):
        """The top bar: lock and thermostat as read now; null when unreadable."""
        user_of(request)
        return {"lock": reading("lock.status", "lock")[0], "thermostat": reading("thermostat.status", "thermostat")[0]}

    @app.post("/api/quick")
    def quick(body: Quick, request: Request):
        """Door? and Temp: a straight read, no Laya."""
        user = user_of(request)
        tool, action, key = {"door": ("get_lock", "lock.status", "lock"),
                             "temp": ("get_thermostat", "thermostat.status", "thermostat")}[body.what]
        found, message = reading(action, key)
        if found is None:
            return say(user, tool, "failed", {"detail": "I can't read it right now."})
        return say(user, tool, "ok", {"detail": message})

    @app.post("/api/camera/snap")
    def camera_snap(request: Request):
        """The top bar's camera button: straight to the camera, no Laya."""
        user = user_of(request)
        return camera_reply("snapshot", lambda outcome, v=None: say(user, "camera", outcome, v or {}))

    @app.post("/api/chat")
    def chat(body: Chat, request: Request):
        seen = {}
        out = answer(user_of(request), body, seen)
        if seen.get("intent") == "set_light" and seen.get("room"):
            out["room"] = seen["room"]  # the page shows "Open in Home"
        return out

    status_cache = {"until": 0.0, "data": {}}

    def lights_status():
        # shortcut: one read serves a whole message (prefilter + checks) for 3 s; failures are never cached
        if time.monotonic() >= status_cache["until"]:
            res = safe_bridge("lights.status", {})
            if not (res.get("ok") and isinstance(res.get("data"), dict)):
                return {}
            status_cache.update(until=time.monotonic() + 3, data=res["data"])
        return status_cache["data"]

    def preset_names():
        return [x.get("name") for x in lights_status().get("presets") or [] if x.get("name")]

    flow = graph.build(decide, lights_status, preset_names)

    def answer(user, body, seen):
        text = body.text.strip()[:2000]
        if not text:
            raise HTTPException(422, "empty")
        chats.add(user, "user", text)
        step = graph.run(flow, user, text, time.time())
        tool, args = step.tool, step.args
        vals = {"what": describe(tool, args), "preset": args.get("name", ""), "power": args.get("power", ""),
                "missing": step.missing or ""}
        seen.update(intent=tool, room=room_of(args.get("target")))
        reply = lambda outcome, v=vals, card=None: say(user, tool, outcome, v, card, text, args)
        if step.kind == "handoff":
            if step.confidence > 0.0:  # 0.0: Laya down, nothing worth learning
                log.record(text, tool, step.confidence, "handoff" if tool == "other" else "unsure")
                log.prune()
            return handoff_card(user, text, step, vals)
        if step.kind == "refuse":
            return reply("refused")
        if step.kind == "ask":
            return reply("ask")
        if step.kind == "failed":
            return reply("failed", {**vals, "detail": step.missing})
        if step.kind == "card":
            action, call = bridge_call(tool, args)
            return card_for(user, tool, action, call, vals)
        if tool == "camera":
            return camera_reply(args.get("view", "snapshot"), reply)
        action, call = bridge_call(tool, args)
        res = safe_bridge(action, call)
        if not res.get("ok"):
            return reply("failed", {**vals, "detail": res.get("error") or ""})
        if tool.startswith("get_"):
            data = res.get("data")
            vals["detail"] = _lights_detail(data) if tool == "get_lights" else \
                (data or {}).get("message", "") if isinstance(data, dict) else str(data)
        return reply("ok")

    @app.get("/api/camera/shot/{sid}")
    def camera_shot(sid: str, request: Request):
        user_of(request)
        jpeg = shots.get(sid)
        if jpeg is None:
            raise HTTPException(404, "gone")
        return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/camera/live")
    async def camera_live(request: Request):
        user_of(request)

        async def frames():
            async with cam_lock:
                viewers["n"] += 1
            try:
                on = await asyncio.to_thread(safe_bridge, "cam.live_on", {})
                if not on.get("ok"):
                    return
                end, misses = time.monotonic() + live_seconds, 0  # 5 minutes, then it stops by itself
                while time.monotonic() < end and not await request.is_disconnected():
                    res = await asyncio.to_thread(safe_bridge, "cam.frame", {})
                    jpeg = res.get("ok") and isinstance(res.get("data"), dict) and res["data"].get("jpeg")
                    if jpeg:
                        misses, body = 0, base64.b64decode(jpeg)
                        yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(body)).encode()
                               + b"\r\n\r\n" + body + b"\r\n")
                    else:  # stopped under us (another viewer left) or not up yet: bring it back, then give up
                        misses += 1
                        if misses >= 50:
                            return
                        if misses % 10 == 0:
                            async with cam_lock:
                                await asyncio.to_thread(safe_bridge, "cam.live_on", {})
                    await asyncio.sleep(frame_every)
            finally:
                with anyio.CancelScope(shield=True):  # a dropped viewer cancels this stream; still turn it off
                    async with cam_lock:
                        viewers["n"] -= 1
                        if viewers["n"] <= 0:  # the last viewer left: the camera goes off at once
                            await anyio.to_thread.run_sync(safe_bridge, "cam.live_off", {})

        return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame",
                                 headers={"Cache-Control": "no-store"})

    @app.post("/api/confirm")
    def confirm(body: Confirm, request: Request):
        user = user_of(request)
        card = cards.pop(body.id, None)
        if not card or card["user"] != user or card["until"] < time.monotonic():
            raise HTTPException(410, "this card has expired")
        if not body.yes:
            text = "OK, I won't."
            chats.add(user, "assistant", text)
            return {"reply": text, "card": None}
        if card["action"] == "app.qwen":
            res = switch_qwen(card["args"]["on"])
            text = ("Done. " + ("Natural replies are on; Superwhisper is off." if card["args"]["on"]
                               else "Natural replies are off; Superwhisper is loading (about 20 s).")) if res["ok"] \
                else f"That didn't work ({res['step']}: {res.get('error') or 'unknown'})."
            chats.add(user, "assistant", text)
            return {"reply": text, "card": None}
        if card["action"] == "app.whisper":
            res = switch_whisper(card["args"]["on"])
            text = ("Done. " + ("Superwhisper is loading (about 20 s)." if card["args"]["on"]
                               else "Superwhisper is off.")) if res["ok"] \
                else f"That didn't work ({res['step']}: {res.get('error') or 'unknown'})."
            chats.add(user, "assistant", text)
            return {"reply": text, "card": None}
        if card["action"] == "claude.handoff":
            res = safe_bridge("claude.handoff", card["args"])
            if res.get("ok"):
                text = f"Sent to Claude ({card['args']['session']}). Open it in the Claude app to continue."
            elif res.get("error") == "busy":
                text = "The assist session is still busy with the last request. Try again in a moment."
            else:
                text = f"Couldn't reach Claude: {res.get('error') or 'unknown error'}"
            chats.add(user, "assistant", text)
            return {"reply": text, "card": None}
        return act(user, card["intent"], card["action"], card["args"], card["values"])

    @app.post("/api/new")
    def new(request: Request):
        user = user_of(request)
        chats.new(user)
        graph.forget(flow, user)
        for cid in [c for c, v in cards.items() if v["user"] == user]:
            cards.pop(cid)
        return {"ok": True}

    def switch_qwen(on):
        for step in (["whisper.unload", "qwen.start"] if on else ["qwen.stop", "whisper.load"]):
            res = safe_bridge(step, {})
            if not res.get("ok"):
                if on:  # Qwen didn't start: bring dictation back
                    safe_bridge("whisper.load", {})
                return {"ok": False, "step": step, "error": res.get("error")}
        return {"ok": True}

    def switch_whisper(on):
        steps = ((["qwen.stop"] if qwen_on() else []) + ["whisper.load"]) if on else ["whisper.unload"]
        for step in steps:  # Qwen and Superwhisper never share the GPU
            res = safe_bridge(step, {})
            if not res.get("ok"):
                return {"ok": False, "step": step, "error": res.get("error")}
        return {"ok": True}

    @app.post("/api/whisper")
    def toggle_whisper(body: Toggle, request: Request):
        user = user_of(request)
        return card_for(user, "whisper_on" if body.on else "whisper_off", "app.whisper", {"on": body.on}, {})

    @app.post("/api/qwen")
    def toggle_qwen(body: Toggle, request: Request):
        user = user_of(request)  # confirm-first (spec): it turns dictation off
        return card_for(user, "qwen_on" if body.on else "qwen_off", "app.qwen", {"on": body.on}, {})

    @app.get("/api/home")
    def home(request: Request):
        user_of(request)
        res = safe_bridge("lights.status", {})
        if not res.get("ok"):
            return {"error": res.get("error") or "couldn't read the lights", "rooms": [], "devices": [], "presets": []}
        return _home_status(res.get("data"))

    @app.post("/api/home")
    def home_act(body: HomeAct, request: Request):
        user_of(request)  # direct controls: never through Laya, so they work when Laya is down
        light = {k: v for k, v in body.model_dump(include={"power", "brightness", "color", "white"}).items() if v is not None}
        kinds = [k for k in ("preset", "save_preset", "restore", "thermostat") if getattr(body, k) is not None]
        if body.target is not None and light and not kinds:
            action, args = "lights.set", {"target": body.target, **light, **({} if body.recent else {"recent": False})}
        elif kinds == ["preset"] and body.target is None and not light:
            action, args = "lights.preset", {"name": body.preset}
        elif kinds == ["save_preset"] and body.target is None and not light:
            action, args = "lights.preset_save", {"name": body.save_preset}
        elif kinds == ["restore"] and body.target is None and not light and body.restore:
            action, args = "lights.restore", {"snapshot": body.restore}
        elif kinds == ["thermostat"] and body.target is None and not light:
            args = body.thermostat.model_dump(exclude_none=True)
            if not args:
                raise HTTPException(422, "nothing to change")
            action = "thermostat.apply"
        else:
            raise HTTPException(422, "nothing to do")
        res = safe_bridge(action, args)
        return {"ok": bool(res.get("ok")), "error": res.get("error")}

    @app.get("/lights/{name}.js")
    def lights_lib(name: str, request: Request):
        """The lights plugin's own logic, each file in its own namespace (two define applyDocument)."""
        user_of(request)
        if name not in LIGHTS_LIBS:
            raise HTTPException(404)
        src = (HERE / "static" / "lights" / f"{name}.js").read_text()
        names = sorted(set(re.findall(r"^(?:function|var) (\w+)", src, re.M)))
        body = f"window.{LIGHTS_LIBS[name]} = (function () {{\n{src}\nreturn {{{', '.join(names)}}};\n}})();\n"
        return Response(body, media_type="text/javascript")

    @app.get("/home.js")
    def home_js(request: Request):
        user_of(request)
        return FileResponse(HERE / "static" / "home.js", media_type="text/javascript")

    @app.get("/api/admin")
    def admin(request: Request):
        user_of(request)
        names = ("whisper.status", "jf.status", "snapshot", "laya.status", "qwen.status")
        with concurrent.futures.ThreadPoolExecutor(len(names)) as pool:  # in parallel: one slow read can't add up
            w, jf, snap, ly, qw = pool.map(lambda a: safe_bridge(a, {}), names)
        reached = not any(str(r.get("error") or "").startswith("home bridge unavailable") for r in (w, jf, snap, ly, qw))
        size = log.path.stat().st_size if log.path.exists() else 0
        return {"bridge_ok": reached, "laya": ly.get("data"),
                "qwen_on": qw.get("ok") is True and str(qw.get("data")).strip() == "active",
                "whisper": w.get("data") if isinstance(w.get("data"), dict) else None,
                "jellyfin": jf.get("data") if isinstance(jf.get("data"), dict) else None,
                "pc": _pc(snap.get("data")), "log": {"count": log.count(), "bytes": size}}

    @app.post("/api/admin")
    def admin_act(body: AdminAct, request: Request):
        user = user_of(request)
        if body.action not in ADMIN_CARDS:
            raise HTTPException(422, "not an admin action")
        intent, vals = ADMIN_CARDS[body.action]
        return card_for(user, intent, body.action, {}, vals)

    @app.get("/api/admin/export")
    def export(request: Request):
        user_of(request)
        return Response(json.dumps(log.export(), ensure_ascii=False, indent=1), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="laya-learning-log.json"'})

    @app.get("/api/state")
    def state(request: Request):
        user_of(request)
        w = safe_bridge("whisper.status", {})
        wd = w.get("data") if isinstance(w.get("data"), dict) else {}
        return {"qwen_on": qwen_on(), "whisper_ready": wd.get("ready"), "whisper_phase": wd.get("phase"),
                "laya": safe_bridge("laya.status", {}).get("data")}

    return app


def from_env():
    conf = json.loads(pathlib.Path(os.environ.get("APP_CONFIG", "/config/app.json")).read_text())
    return create_app(conf["owner"], socket_bridge(os.environ.get("BRIDGE_SOCK", "/run/bridge/bridge.sock")),
                      log_path=pathlib.Path(os.environ.get("APP_DATA", "/data")) / "learn.db")
