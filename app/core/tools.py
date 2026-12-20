"""The chat's tools: one registry. Laya's questions, the risk rule and the bridge actions all come from here.

Laya picks every choice (tool, target, power, colour, white, change, mode, fan, effort); code reads only typed
numbers and the preset name. Training (laya/training) asks Laya the same questions.
"""
from typing import NamedTuple


class Tool(NamedTuple):
    risk: str            # run now, confirm with a Yes card, send to Claude, or refuse
    bridge: str | None   # the bridge action it runs (None: decided per call or nothing to run)
    means: str           # what Laya reads for this choice


TOOLS = {
    "set_light": Tool("run", "lights.set", "turn a light, a room or all lights on or off, dim, brighten, or change colour or white"),
    "apply_preset": Tool("run", "lights.preset", "apply a saved lights preset"),  # found by name before Laya
    "save_preset": Tool("confirm", "lights.preset_save", "save the lights as they are now as a new preset"),
    "set_thermostat": Tool("confirm", "thermostat.apply", "change the thermostat or AC: mode, fan, heat or cool temperature, warmer or cooler"),
    "get_lights": Tool("run", "lights.status", "ask which lights are on"),
    "get_lock": Tool("run", "lock.status", "ask whether the front door is locked"),
    "get_thermostat": Tool("run", "thermostat.status", "ask the temperature or what the thermostat is set to"),
    "jellyfin": Tool("confirm", None, "start or stop the Jellyfin media server"),
    "camera": Tool("run", None, "take a photo or view the camera"),
    "lock_control": Tool("refuse", None, "lock or unlock the front door"),
    "pc_power": Tool("refuse", None, "restart, shut down or sleep the PC"),
    "remote_control": Tool("refuse", None, "stop or change Remote Control or Tailscale"),
    "other": Tool("send", "claude.handoff", "anything else: a question or task for Claude"),
}

BULBS = {  # Laya's id -> the bulb's name in the lights app
    "hall_1": "Hall Smartbulb #1", "hall_2": "Hall Smartbulb #2", "hall_3": "Hall Smartbulb #3",
    "hall_4": "Hall Smartbulb #4", "dining": "Dining Light", "entry": "Entry - Light",
    "bedroom_1": "Bedroom Smartbulb #1", "bedroom_2": "Bedroom Smartbulb #2", "bedroom_3": "Bedroom Smartbulb #3",
}
SWITCHES = ("dining", "entry")  # SmartRent wall switches: on/off only, no colour, white or brightness
TARGETS = tuple(BULBS) + ("hall", "bedroom", "all", "none")
COLORS = ("red", "orange", "yellow", "green", "blue", "purple", "pink")
WHITE_K = {"warm": 2700, "neutral": 4000, "cool": 6500}


def target_name(target: str) -> str:
    """What the bridge's lights.set takes: a bulb's name, or hall / bedroom / all."""
    return BULBS.get(target, target)


def _choice(instructions, criteria):
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


def questions() -> dict:
    """Laya's questions, in its native format; the app and training share them."""
    bulb_words = {k: f"the {v} only" + (" (a wall switch: on or off only)" if k in SWITCHES else "")
                  for k, v in BULBS.items()}
    return {
        "tool": _choice("Which home action does the person want?",
                        {k: t.means for k, t in TOOLS.items() if k != "apply_preset"}),
        "target": _choice("Which lights does it apply to?", {
            **bulb_words, "hall": "all hall lights (the living room, dining and entry)",
            "bedroom": "all bedroom lights", "all": "every light in the home", "none": "no lights, or not said"}),
        "power": _choice("Should the lights be turned on or off?",
                         {"on": "turn on", "off": "turn off", "none": "neither, or not said"}),
        "color": _choice("Which colour should the lights become?",
                         {**{c: c for c in COLORS}, "none": "no colour change"}),
        "white": _choice("Which white should the lights become?", {
            "warm": "warm or soft white", "neutral": "neutral or plain white", "cool": "cool or daylight white",
            "none": "no white change"}),
        "change": _choice("Should it go up or down without a number?", {
            "more": "brighter, or warmer temperature", "less": "dimmer, or cooler temperature",
            "none": "no relative change, or a number was given"}),
        "mode": _choice("Which thermostat mode?", {
            "heat": "heating", "cool": "cooling or AC", "auto": "auto, heat and cool", "off": "thermostat or AC off",
            "none": "no mode change"}),
        "fan": _choice("What should the thermostat fan do?",
                       {"auto": "fan on auto", "on": "fan always on", "none": "no fan change"}),
        "camera": _choice("Does the person want a still picture or live video from the home camera?", {
            "snapshot": "a photo, picture or snapshot, or 'show me' a place in the home",
            "live": "live view, live video or a stream", "none": "not about the camera"}),
        "effort": _choice("For Claude: is this a simple request or hard work?",
                          {"simple": "quick and simple", "hard": "needs real thinking, coding or many steps"}),
    }
