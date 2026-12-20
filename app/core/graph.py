"""The chat flow as a LangGraph: prefilter -> decide (Laya) -> shape (numbers, follow-ups) -> check -> remember.

Laya decides every choice; code reads only typed numbers and the preset name, and checks ranges. The last turn of
each thread (the owner's login) is kept by LangGraph's checkpointer, so "bedroom too" can reuse it for 10 minutes.
"""
import re
from typing import NamedTuple, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph

from app.core import tools, values

FRESH = 600            # seconds a previous turn stays usable
TOOL_MIN, CHOICE_MIN = 0.6, 0.5
STEP_LIGHT, STEP_TEMP, GAP = 20, 2, 2
CHOICES = ("power", "color", "white", "change", "mode", "fan", "camera")
NUMBERS = ("level", "heat", "cool", "temp")
ROOM_IDS = {"hall": ["hall"], "bedroom": ["bedroom-spare"], "all": ["hall", "bedroom-spare"]}

COMMON_PRESETS = {"bright", "default"}  # everyday words: only a preset when the message says "preset"
AC_WORDS = re.compile(r"\b(air[ -]?conditioning|air[ -]?con|aircon|a/c|ac|hvac|heater)\b", re.I)
LIGHT_WORD = re.compile(r"\b(lights?|bulbs?|lamps?|batti)\b|लाइट|बल्ब|बत्ती", re.I)  # names a light Laya did not know
SAVING = re.compile(r"\b(save|saving|store)\b|naam se", re.I)


def alias(text):
    """Words Laya never learned for the thermostat, swapped before it reads the message."""
    return AC_WORDS.sub("thermostat", text)


def _words(text):
    return " " + " ".join(re.findall(r"[a-z0-9]+", text.lower())) + " "


def match_preset(text, names):
    """The preset named in the message (whole words, longest name first), or None."""
    said = _words(text)
    for name in sorted(names, key=len, reverse=True):
        w = _words(name)
        if w.strip() and w in said and (w.strip() not in COMMON_PRESETS or " preset " in said):
            return name
    return None


class Step(NamedTuple):
    kind: str            # run | card | ask | handoff | refuse | failed (missing says why)
    tool: str
    args: dict
    missing: str | None  # what to ask for
    confidence: float


def context(text, last, now):
    """What Laya reads: the message, with the previous turn in front while it is fresh."""
    if not last or now - last["at"] > FRESH:
        return text
    args = ", ".join(f"{k}={v}" for k, v in last["args"].items())
    return f"previous: {last['request']} -> {last['tool']}({args}) | now: {text}"


class State(TypedDict, total=False):
    text: str
    now: float
    step: Step | None
    choices: dict
    nums: dict
    conf: float
    last: dict | None    # kept across turns by the checkpointer


def _lit_levels(status, target):
    """Brightness of each lit bulb the target covers."""
    rows = [d for d in status.get("devices") or []
            if d.get("name") == target or d.get("room") in ROOM_IDS.get(target, [])]
    return [(d.get("observed") or {}).get("brightness") or 0 for d in rows
            if (d.get("observed") or {}).get("powerSwitch") == 1 and d.get("source") != "smartrent"]  # switches: no level


def build(decide, status, preset_names):
    """The compiled graph. decide(state) -> Decided; status() -> lights status; preset_names() -> [names]."""

    def prefilter(s):
        if SAVING.search(s["text"]):
            return {"step": None}
        name = match_preset(s["text"], preset_names())
        return {"step": Step("run", "apply_preset", {"name": name}, None, 1.0) if name else None}

    def decide_node(s):
        last = s.get("last")
        d = decide(context(alias(s["text"]), last, s["now"]))
        tool, conf = d.values.get("tool", "other"), d.conf.get("tool", 0.0)
        if tool in tools.TOOLS and tools.TOOLS[tool].risk == "refuse" and conf > 0.0:
            return {"step": Step("refuse", tool, {}, None, conf)}  # even unsure: never offered to Claude
        if tool not in tools.TOOLS or conf < TOOL_MIN:
            return {"step": Step("handoff", "other", {"effort": d.values.get("effort", "simple")}, None, conf)}
        picked = {k: v for k, v in d.values.items() if v != "none" and d.conf.get(k, 0.0) >= CHOICE_MIN}
        return {"choices": picked, "conf": conf}

    def shape(s):
        """Typed numbers, then the previous turn's settings when this message names nothing to change."""
        c, nums = dict(s["choices"]), {k: v for k, v in values.parse(alias(s["text"])).items() if k in NUMBERS}
        last = s.get("last")
        if last and s["now"] - last["at"] <= FRESH and last["tool"] == c["tool"]:
            if not any(k in c for k in CHOICES) and not nums:
                c = {**last["choices"], **c}
                nums = dict(last["nums"])
            if not LIGHT_WORD.search(s["text"]):  # "turn off the kitchen light" names a light: never the previous one
                c.setdefault("target", last["choices"].get("target"))
            if c.get("target", 0) is None:
                del c["target"]
        return {"choices": c, "nums": nums}

    def check(s):
        c, n, conf = s["choices"], s["nums"], s["conf"]
        tool = c["tool"]
        risk = tools.TOOLS[tool].risk
        step = lambda kind, args=None, missing=None: Step(kind, tool, args or {}, missing, conf)
        if risk == "refuse":
            return {"step": step("refuse")}
        if tool == "other":
            return {"step": Step("handoff", "other", {"effort": c.get("effort", "simple")}, None, conf)}
        if tool == "set_light":
            if c.get("target") in (None, "none"):
                return {"step": step("ask", missing="which light")}
            target = tools.target_name(c["target"])
            if c["target"] in tools.SWITCHES and ("level" in n or any(k in c for k in ("color", "white", "change"))):
                return {"step": step("ask", {"target": target}, f"on or off (the {target} only turns on or off)")}
            args = {"target": target}
            if "power" in c:
                args["power"] = c["power"] == "on"
            if "level" in n:
                args["brightness"] = n["level"]
            elif "change" in c:  # from the mean of the lit bulbs, or 50 when none is on
                st = status()
                if not st.get("devices"):
                    return {"step": step("failed", missing="I can't read the lights right now.")}
                lit = _lit_levels(st, target)
                base = round(sum(lit) / len(lit)) if lit else 50
                # brightness alone turns the bulbs on and leaves the wall switches alone (lights CLI)
                args["brightness"] = max(1, min(100, base + (STEP_LIGHT if c["change"] == "more" else -STEP_LIGHT)))
            if "color" in c:
                args["color"] = c["color"]
            if "white" in c:
                args["white"] = tools.WHITE_K[c["white"]]
            if len(args) == 1:
                return {"step": step("ask", {"target": target}, "what to change")}
            return {"step": step("run", args)}
        if tool == "set_thermostat":
            t = (status().get("thermostat") or {})
            mode = c.get("mode") or t.get("mode")
            args = {k: c[k] for k in ("mode", "fan") if k in c}
            heat, cool = n.get("heat"), n.get("cool")
            relative = heat is None and cool is None and ("change" in c or ("temp" in n and mode not in ("heat", "cool")))
            if relative and not t:  # which set point, and from what, needs a reading
                return {"step": step("failed", missing="I can't read the thermostat right now.")}
            if "temp" in n and heat is None and cool is None:
                v = n["temp"]
                if mode == "heat" or (mode == "auto" and abs(v - (t.get("heat") or v)) < abs(v - (t.get("cool") or v))):
                    heat = v
                else:
                    cool = v
            elif "change" in c and heat is None and cool is None:
                d = STEP_TEMP if c["change"] == "more" else -STEP_TEMP
                if mode in ("heat", "auto") and t.get("heat") is not None:
                    heat = t["heat"] + d
                if mode in ("cool", "auto") and t.get("cool") is not None:
                    cool = t["cool"] + d
            for k, v in (("heat", heat), ("cool", cool)):
                if v is not None:
                    if not 50 <= v <= 90:
                        return {"step": step("ask", missing="a temperature from 50 to 90°")}
                    args[k] = v
            h, cl = args.get("heat", t.get("heat")), args.get("cool", t.get("cool"))
            if mode == "auto" and h is not None and cl is not None and cl < h + GAP:
                return {"step": step("ask", args, "a cool set point at least 2° above heat")}
            if not args:
                return {"step": step("ask", missing="what to change")}
            return {"step": step("card", args)}
        if tool == "save_preset":
            name = values.preset_name(s["text"])
            if not name:
                return {"step": step("ask", missing="a name")}
            taken = {(p.get("name") or "").casefold() for p in status().get("presets") or []}
            if name.casefold() in taken:
                return {"step": step("ask", {"name": name}, "a new name")}
            return {"step": step("card", {"name": name})}
        if tool == "jellyfin":
            if "power" not in c:
                return {"step": step("ask", missing="on or off")}
            return {"step": step("card", {"power": c["power"]})}
        if tool == "camera":  # one camera, one view: live only when asked for
            return {"step": step("run", {"view": "live" if c.get("camera") == "live" else "snapshot"})}
        return {"step": step("run")}  # reads

    def remember(s):
        st = s["step"]
        if st.kind in ("run", "card", "ask") and st.tool != "apply_preset":
            return {"last": {"request": s["text"], "tool": st.tool, "args": st.args, "at": s["now"],
                             "choices": s["choices"], "nums": s["nums"]}}
        return {}

    g = StateGraph(State)
    for name, fn in (("prefilter", prefilter), ("decide", decide_node), ("shape", shape), ("check", check),
                     ("remember", remember)):
        g.add_node(name, fn)
    g.set_entry_point("prefilter")
    g.add_conditional_edges("prefilter", lambda s: END if s.get("step") else "decide")
    g.add_conditional_edges("decide", lambda s: END if s.get("step") else "shape")
    g.add_edge("shape", "check")
    g.add_edge("check", "remember")
    g.add_edge("remember", END)
    return g.compile(checkpointer=MemorySaver())


def run(graph, thread: str, text: str, now: float) -> Step:
    out = graph.invoke({"text": text, "now": now, "step": None}, {"configurable": {"thread_id": thread}})
    return out["step"]


def forget(graph, thread: str):
    """New chat: the next message starts fresh."""
    graph.update_state({"configurable": {"thread_id": thread}}, {"last": None})
