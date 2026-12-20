"""Natural, varied replies used when Qwen is off or fails. Real values are filled in; one wording is picked at random."""
import random

DEFAULTS = {"room": "the lights", "level": "that level", "color": "that colour", "temp": "that temperature",
            "power": "on", "detail": "", "missing": "a bit more", "what": "that", "session": "assist"}

TEMPLATES = {
    ("jellyfin", "ok"): ["Jellyfin is {power} now.", "Done, Jellyfin turned {power}.", "Jellyfin: {power}."],
    ("whisper_on", "confirm"): ["Load Superwhisper? If Qwen is on, it turns off first.",
                                "Turn dictation back on? Qwen stops first if it's running.",
                                "Load Superwhisper (Qwen goes off if it's on)?"],
    ("whisper_off", "confirm"): ["Unload Superwhisper? Dictation stops until it's loaded again.",
                                 "Turn Superwhisper off and free its GPU memory?",
                                 "Switch dictation off?"],
    ("jellyfin", "confirm"): ["Turn Jellyfin {power}?", "Want me to switch Jellyfin {power}?", "Jellyfin {power}, OK?"],
    ("lock_control", "refused"): ["I can only check the door lock, not change it.", "The lock is read-only for me.",
                                  "I can't lock or unlock the door; I can tell you its state."],
    ("pc_power", "refused"): ["I won't restart or shut down the PC from here; it might not come back.",
                              "PC power is off-limits for me; the Admin page has the safe tools.",
                              "Not from chat: a shutdown could leave the PC unreachable."],
    ("remote_control", "refused"): ["Remote Control is managed from the Admin page, not chat.",
                                    "I can't switch Remote Control from here; use the Admin page.",
                                    "That's an Admin page job, not a chat one."],
    ("qwen_on", "confirm"): ["Turn on natural replies? Superwhisper dictation is off while they're on.",
                             "Switch to natural replies? That unloads Superwhisper until you switch back.",
                             "Natural replies on? Dictation (Superwhisper) pauses while they're on."],
    ("qwen_off", "confirm"): ["Turn off natural replies and load Superwhisper again (about 20 s)?",
                              "Back to template replies? Superwhisper takes about 20 s to be ready.",
                              "Switch natural replies off and bring dictation back (about 20 s)?"],
    ("laya_retry", "confirm"): ["Restart Laya on the GPU? It answers from the processor for a few seconds meanwhile.",
                                "Try moving Laya back to the GPU?", "Retry the GPU for Laya now?"],
    ("laya_retry", "ok"): ["Laya is restarting on the GPU.", "Done; Laya is moving back to the GPU.",
                           "Laya restarted; check the Admin tab in a few seconds."],
    ("camera", "ok"): ["Here's the camera.", "Here's the view from the camera.", "From the camera, just now."],
    ("set_light", "ok"): ["Done, {what}.", "{what}, done.", "OK: {what}."],
    ("apply_preset", "ok"): ["Done, {preset} is on.", "{preset} preset applied.", "Switched to {preset}."],
    ("save_preset", "confirm"): ["Save the lights as they are now as “{preset}”?", "Make a preset called “{preset}” from the lights right now?",
                                 "Save this look as “{preset}”?"],
    ("save_preset", "ok"): ["Saved “{preset}”.", "“{preset}” is saved.", "New preset “{preset}” saved."],
    ("set_thermostat", "confirm"): ["Set the thermostat: {what}?", "Change the thermostat to {what}?", "OK to set {what}?"],
    ("set_thermostat", "ok"): ["Thermostat set: {what}.", "Done, {what}.", "The thermostat is on {what} now."],
    ("get_lights", "ok"): ["Here's what's on: {detail}", "Lights right now: {detail}", "Current lights: {detail}"],
    ("get_lock", "ok"): ["Front door: {detail}", "The lock says {detail}", "Last known lock state: {detail}"],
    ("get_thermostat", "ok"): ["Thermostat: {detail}", "It's {detail}", "Right now: {detail}"],
    ("*", "ok"): ["Done.", "All set.", "Done, that's taken care of."],
    ("*", "failed"): ["That didn't work this time. {detail}", "Something went wrong. {detail}",
                      "I couldn't do that just now. {detail}"],
    ("*", "refused"): ["I can't do that one from chat.", "That's not something I'm allowed to do.",
                       "Sorry, that's off-limits for me."],
    ("*", "confirm"): ["Should I go ahead?", "Want me to do that?", "OK to go ahead?"],
    ("*", "ask"): ["Tell me {missing}, please.", "I need {missing} for that.", "Can you say {missing}?"],
    ("*", "handoff"): ["This needs Claude. Send it to the {session} session?", "I'm not sure about this one. Hand it to Claude ({session})?",
                       "Claude can look into this. Send it to {session}?"],
}


class _Fill(dict):
    def __missing__(self, key):
        return DEFAULTS.get(key, "")


def render(intent: str, outcome: str, values: dict, rng=random) -> str:
    words = TEMPLATES.get((intent, outcome)) or TEMPLATES[("*", outcome)]
    filled = _Fill({k: v for k, v in values.items() if v not in (None, "")})
    text = rng.choice(words).format_map(filled).strip()
    return text[0].upper() + text[1:]
