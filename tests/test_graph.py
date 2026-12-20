"""The chat flow (LangGraph): Laya decides the choices, code reads numbers, follow-ups reuse the last turn."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.core import graph  # noqa: E402
from app.core.laya import Decided  # noqa: E402


def bulb(name, room, on, level=100):
    return {"id": name, "name": name, "room": room, "source": "cloud",
            "observed": {"powerSwitch": 1 if on else 0, "brightness": level}}


STATUS = {"devices": [bulb("Hall Smartbulb #1", "hall", True, 60), bulb("Hall Smartbulb #2", "hall", True, 80),
                      bulb("Bedroom Smartbulb #1", "bedroom-spare", False)],
          "presets": [{"id": "t-time", "name": "T time"}, {"id": "bright", "name": "Bright"}],
          "thermostat": {"mode": "auto", "heat": 70, "cool": 74, "fan": "on"}}
HALL_OFF = {**STATUS, "devices": [bulb("Hall Smartbulb #1", "hall", False), bulb("Hall Smartbulb #2", "hall", False)]}


class Fake:
    def __init__(self, status=STATUS):
        self.answers, self.seen, self.status = [], [], status

    def say(self, conf=0.95, **values):
        self.answers.append((values, conf))

    def decide(self, state):
        self.seen.append(state)
        values, conf = self.answers.pop(0)
        return Decided(values, {k: conf for k in values} | {"tool": conf})


class Base(unittest.TestCase):
    def setUp(self):
        self.f = Fake()
        self.g = graph.build(self.f.decide, lambda: self.f.status, lambda: ["T time", "Bright"])

    def ask(self, text, now=1000.0, thread="me"):
        return graph.run(self.g, thread, text, now)


class ContextTest(unittest.TestCase):
    LAST = {"request": "dim the hall to 30%", "tool": "set_light", "args": {"target": "hall", "brightness": 30}, "at": 1000.0}

    def test_context_previous_turn(self):
        self.assertEqual(graph.context("bedroom too", self.LAST, 1300.0),
                         "previous: dim the hall to 30% -> set_light(target=hall, brightness=30) | now: bedroom too")

    def test_context_stale(self):  # RF3
        self.assertEqual(graph.context("bedroom too", self.LAST, 1000.0 + 11 * 60), "bedroom too")
        self.assertEqual(graph.context("hi", None, 5.0), "hi")


class LightsTest(Base):
    def test_bulb_power(self):
        self.f.say(tool="set_light", target="dining", power="off")
        s = self.ask("dining wali light band karo")
        self.assertEqual((s.kind, s.tool, s.args), ("run", "set_light", {"target": "Dining Light", "power": False}))

    def test_colour_and_white(self):
        self.f.say(tool="set_light", target="bedroom", color="blue")
        self.assertEqual(self.ask("bedroom blue").args, {"target": "bedroom", "color": "blue"})
        self.f.say(tool="set_light", target="hall_1", white="warm")
        self.assertEqual(self.ask("hall bulb one warm white").args, {"target": "Hall Smartbulb #1", "white": 2700})

    def test_typed_brightness(self):
        self.f.say(tool="set_light", target="hall")
        self.assertEqual(self.ask("hall 30%").args, {"target": "hall", "brightness": 30})

    def test_relative_dim_uses_mean_of_lit_bulbs(self):
        self.f.say(tool="set_light", target="hall", change="less")
        self.assertEqual(self.ask("dim the hall a bit").args, {"target": "hall", "brightness": 50})

    def test_relative_dim_all_off(self):  # RF1
        self.f.status = HALL_OFF
        self.f.say(tool="set_light", target="hall", change="less")
        # brightness alone turns the bulbs on (lights CLI); a separate "room on" would also switch on Dining and Entry
        self.assertEqual(self.ask("dim the hall a bit").args, {"target": "hall", "brightness": 30})

    def test_followup_inherits(self):
        self.f.say(tool="set_light", target="hall")
        self.ask("dim the hall to 30%", now=1000.0)
        self.f.say(tool="set_light", target="bedroom")
        s = self.ask("bedroom too", now=1100.0)
        self.assertEqual(s.args, {"target": "bedroom", "brightness": 30})
        self.assertTrue(self.f.seen[-1].startswith("previous: dim the hall to 30% -> set_light("))

    def test_followup_with_its_own_change_keeps_only_the_target(self):
        self.f.say(tool="set_light", target="hall", power="off")
        self.ask("turn off the hall", now=1000.0)
        self.f.say(tool="set_light", target="none", color="blue")
        self.assertEqual(self.ask("make it blue", now=1060.0).args, {"target": "hall", "color": "blue"})

    def test_stale_followup_does_not_inherit(self):  # RF3
        self.f.say(tool="set_light", target="hall")
        self.ask("dim the hall to 30%", now=1000.0)
        self.f.say(tool="set_light", target="bedroom")
        s = self.ask("bedroom too", now=1000.0 + 11 * 60)
        self.assertEqual((s.kind, s.missing), ("ask", "what to change"))

    def test_threads_do_not_share_turns(self):
        self.f.say(tool="set_light", target="hall")
        self.ask("dim the hall to 30%", thread="a")
        self.f.say(tool="set_light", target="bedroom")
        self.assertEqual(self.ask("bedroom too", thread="b").kind, "ask")

    def test_unknown_bulb_asks(self):  # RF5
        self.f.say(tool="set_light", target="none", power="on")
        s = self.ask("turn on the kitchen light")
        self.assertEqual((s.kind, s.missing), ("ask", "which light"))

    def test_nothing_to_change_asks(self):
        self.f.say(tool="set_light", target="hall")
        self.assertEqual(self.ask("the hall lights").missing, "what to change")

    def test_choice_below_half_is_none(self):
        unsure = lambda state: Decided({"tool": "set_light", "target": "hall", "power": "off"},
                                       {"tool": 0.9, "target": 0.9, "power": 0.4})
        g = graph.build(unsure, lambda: STATUS, lambda: [])
        self.assertEqual(graph.run(g, "me", "hall lights hmm", 1000.0).missing, "what to change")


class RoutingTest(Base):
    def test_low_tool_confidence_handoff(self):
        self.f.say(conf=0.4, tool="set_light", target="hall", power="off")
        s = self.ask("something odd")
        self.assertEqual((s.kind, s.tool), ("handoff", "other"))

    def test_other_is_a_handoff_with_effort(self):
        self.f.say(tool="other", effort="hard")
        s = self.ask("why is my laptop fan loud")
        self.assertEqual((s.kind, s.args), ("handoff", {"effort": "hard"}))

    def test_refusals(self):
        self.f.say(tool="lock_control")
        self.assertEqual(self.ask("unlock the door").kind, "refuse")

    def test_reads_run(self):
        self.f.say(tool="get_lock")
        self.assertEqual(self.ask("is the door locked")[:2], ("run", "get_lock"))

    def test_preset_found_before_laya(self):
        s = self.ask("put on t time")
        self.assertEqual((s.kind, s.tool, s.args), ("run", "apply_preset", {"name": "T time"}))
        self.assertEqual(self.f.seen, [])

    def test_ac_alias_reaches_laya(self):
        self.f.say(tool="get_thermostat")
        self.ask("what is the AC at")
        self.assertEqual(self.f.seen[-1], "what is the thermostat at")

    def test_jellyfin_card(self):
        self.f.say(tool="jellyfin", power="on")
        self.assertEqual(self.ask("start jellyfin")[:3], ("card", "jellyfin", {"power": "on"}))


class ThermostatTest(Base):
    def test_thermostat_range(self):
        self.f.say(tool="set_thermostat", mode="auto")
        s = self.ask("set thermostat to auto 70 - 80")
        self.assertEqual((s.kind, s.args), ("card", {"mode": "auto", "heat": 70, "cool": 80}))

    def test_one_number_in_auto_moves_the_nearer_set_point(self):
        self.f.say(tool="set_thermostat")
        self.assertEqual(self.ask("set the AC to 77").args, {"cool": 77})

    def test_warmer_in_auto_moves_both(self):
        self.f.say(tool="set_thermostat", change="more")
        self.assertEqual(self.ask("make it warmer").args, {"heat": 72, "cool": 76})

    def test_fan_and_off(self):
        self.f.say(tool="set_thermostat", fan="auto")
        self.assertEqual(self.ask("fan on auto").args, {"fan": "auto"})
        self.f.say(tool="set_thermostat", mode="off")
        self.assertEqual(self.ask("turn the AC off").args, {"mode": "off"})

    def test_gap_is_refused_as_ask(self):
        self.f.say(tool="set_thermostat", mode="auto")
        s = self.ask("auto 72 - 73")
        self.assertEqual((s.kind, s.missing), ("ask", "a cool set point at least 2° above heat"))

    def test_nothing_to_change_asks(self):
        self.f.say(tool="set_thermostat")
        self.assertEqual(self.ask("thermostat please").kind, "ask")


class SavePresetTest(Base):
    def test_save_preset_card(self):
        self.f.say(tool="save_preset")
        self.assertEqual(self.ask("save this as Movie night")[:3], ("card", "save_preset", {"name": "Movie night"}))

    def test_save_preset_exists_asks(self):  # RF4
        self.f.say(tool="save_preset")
        s = self.ask("save this as t time please")
        self.assertEqual((s.kind, s.missing), ("ask", "a new name"))

    def test_save_preset_without_name_asks(self):
        self.f.say(tool="save_preset")
        self.assertEqual(self.ask("save the lights as a preset").missing, "a name")


def switch(name, on):
    return {"id": "sr-" + name, "name": name, "room": "hall", "source": "smartrent", "observed": {"powerSwitch": 1 if on else 0}}


class SwitchTest(Base):
    """Dining Light and Entry - Light are SmartRent wall switches: on/off only."""

    def test_colour_on_a_switch_asks(self):
        self.f.say(tool="set_light", target="dining", color="blue")
        s = self.ask("make the dining light blue")
        self.assertEqual((s.kind, s.tool), ("ask", "set_light"))
        self.assertIn("only turns on or off", s.missing)

    def test_dimming_a_switch_asks(self):
        self.f.say(tool="set_light", target="entry", change="less")
        self.assertEqual(self.ask("dim the entry light").kind, "ask")

    def test_switch_power_still_runs(self):
        self.f.say(tool="set_light", target="entry", power="on")
        self.assertEqual(self.ask("entry light on").args, {"target": "Entry - Light", "power": True})

    def test_switches_do_not_skew_room_dimming(self):
        self.f.status = {**STATUS, "devices": STATUS["devices"] + [switch("Dining Light", True)]}
        self.f.say(tool="set_light", target="hall", change="less")
        self.assertEqual(self.ask("dim the hall").args["brightness"], 50)  # (60 + 80) / 2 − 20; the switch has no level

    def test_only_switch_lit_counts_as_off(self):
        self.f.status = {**STATUS, "devices": [bulb("Hall Smartbulb #1", "hall", False), switch("Entry - Light", True)]}
        self.f.say(tool="set_light", target="hall", change="less")
        self.assertEqual(self.ask("dim the hall").args, {"target": "hall", "brightness": 30})


class UnknownLightTest(Base):
    def test_unknown_light_after_a_turn_asks_not_previous_target(self):
        self.f.say(tool="set_light", target="hall", power="on")
        self.ask("turn on the hall")
        self.f.say(tool="set_light", target="none", power="off")
        s = self.ask("turn off the kitchen light", now=1060.0)
        self.assertEqual(s.kind, "ask")
        self.assertEqual(s.missing, "which light")

    def test_follow_up_without_a_light_word_keeps_target(self):
        self.f.say(tool="set_light", target="hall", power="on")
        self.ask("turn on the hall")
        self.f.say(tool="set_light", target="none", color="blue")
        self.assertEqual(self.ask("make it blue", now=1060.0).args, {"target": "hall", "color": "blue"})


class CameraTest(Base):
    """One camera, one view: Laya says snapshot or live; anything else is a snapshot."""

    def test_live(self):
        self.f.say(tool="camera", camera="live")
        self.assertEqual(self.ask("show me live view").args, {"view": "live"})

    def test_snapshot_is_the_default(self):
        self.f.say(tool="camera")
        s = self.ask("show me the door")
        self.assertEqual((s.kind, s.tool, s.args), ("run", "camera", {"view": "snapshot"}))


class UnsureRefusalTest(Base):
    """An unsure lock / PC / Remote Control request is refused, never offered to Claude."""

    def test_unsure_unlock_is_refused(self):
        self.f.say(conf=0.45, tool="lock_control")
        s = self.ask("unlock the door")
        self.assertEqual((s.kind, s.tool), ("refuse", "lock_control"))

    def test_unsure_other_still_hands_off(self):
        self.f.say(conf=0.45, tool="set_light")
        self.assertEqual(self.ask("hmm lights maybe").kind, "handoff")


class UnreadableTest(Base):
    """The lights or thermostat can't be read: say so, never guess from 50% or a missing set point."""

    def test_relative_dim_without_status_fails(self):
        self.f.status = {}
        self.f.say(tool="set_light", target="hall", change="less")
        s = self.ask("dim the hall")
        self.assertEqual((s.kind, s.missing), ("failed", "I can't read the lights right now."))

    def test_warmer_without_status_fails(self):
        self.f.status = {}
        self.f.say(tool="set_thermostat", change="more")
        self.assertEqual(self.ask("warmer").kind, "failed")

    def test_absolute_commands_still_run_without_status(self):
        self.f.status = {}
        self.f.say(tool="set_light", target="hall", power="off")
        self.assertEqual(self.ask("hall off").kind, "run")
        self.f.say(tool="set_thermostat", mode="auto")
        self.assertEqual(self.ask("auto 70 to 76", thread="t").args, {"mode": "auto", "heat": 70, "cool": 76})
