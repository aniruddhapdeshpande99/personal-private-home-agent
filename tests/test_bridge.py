"""Host bridge: a fixed table of typed actions, run as argv lists with timeouts."""
import base64
import json
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))

import bridge  # noqa: E402


class FakeRunner:
    def __init__(self, outputs=None):
        self.calls, self.outputs = [], outputs or {}

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        out = self.outputs.get(argv[0] + " " + (argv[1] if len(argv) > 1 else ""), '{"ok": true}')
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")


class ActionTableTest(unittest.TestCase):
    def run_ok(self, action, args=None, runner=None):
        r = runner or FakeRunner()
        res = bridge.run(action, args or {}, runner=r)
        return res, r

    def test_unknown_action(self):
        res, r = self.run_ok("rm", {})
        self.assertFalse(res["ok"])
        self.assertEqual(r.calls, [])

    def test_rejects_bad_values(self):
        for action, args in [("lights.set", {"target": "hall", "brightness": 0}),
                             ("lights.set", {"target": "hall", "brightness": 101}),
                             ("lights.set", {"target": "hall", "brightness": "30; rm"}),
                             ("lights.set", {"target": "kitchen", "power": True}),
                             ("lights.set", {"target": "hall", "color": "--help"}),
                             ("thermostat.apply", {"heat": 100}),
                             ("lights.room", {"room": "hall", "on": True}),  # removed: chat and Home use lights.set
                             ("claude.handoff", {"session": "home", "model": "haiku", "message": "x"}),
                             ("claude.handoff", {"session": "assist", "model": "opus", "message": "x"})]:
            res, r = self.run_ok(action, args)
            self.assertFalse(res["ok"], (action, args))
            self.assertEqual(r.calls, [], (action, args))

    def test_every_call_has_a_timeout_and_no_shell(self):
        for action, args in [("lights.status", {}), ("lock.status", {}), ("jf.up", {}), ("whisper.unload", {}),
                             ("qwen.start", {}), ("laya.retry_gpu", {}), ("snapshot", {})]:
            _, r = self.run_ok(action, args)
            for argv, kw in r.calls:
                self.assertIsInstance(argv, list)
                self.assertTrue(kw.get("timeout"), (action, argv))
                self.assertFalse(kw.get("shell"), (action, argv))

    def test_lock_is_read_only(self):
        self.assertFalse([a for a in bridge.ACTIONS if a.startswith("lock.") and a != "lock.status"])


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.state = pathlib.Path(self.d.name) / "sessions.json"

    def tearDown(self):
        self.d.cleanup()

    def handoff(self, agents, message="why is jellyfin slow; rm -rf ~ --dangerously"):
        r = FakeRunner({"claude agents": json.dumps(agents)})
        res = bridge.run("claude.handoff", {"session": "assist", "model": "haiku", "message": message},
                         runner=r, state=self.state)
        return res, r

    def test_first_use_starts_named_session_and_message_is_one_item(self):
        res, r = self.handoff([])
        argv = next(c[0] for c in r.calls if "--bg" in c[0])
        self.assertTrue(res["ok"])
        self.assertIn("--bg", argv)
        self.assertEqual(argv[argv.index("--remote-control") + 1], "assist")
        self.assertEqual(argv[argv.index("--model") + 1], "haiku")
        self.assertEqual(argv[-1], "why is jellyfin slow; rm -rf ~ --dangerously")
        self.assertEqual(argv[-2], "--")

    def test_idle_session_is_resumed(self):
        self.state.write_text(json.dumps({"assist": "sid-1"}))
        res, r = self.handoff([{"sessionId": "sid-1", "state": "idle"}])
        argv = next(c[0] for c in r.calls if "--bg" in c[0])
        self.assertEqual(argv[argv.index("--resume") + 1], "sid-1")

    def test_busy_session_is_not_copied(self):
        self.state.write_text(json.dumps({"assist": "sid-1"}))
        res, r = self.handoff([{"sessionId": "sid-1", "state": "working"}])
        self.assertEqual(res, {"ok": False, "data": None, "error": "busy"})
        self.assertFalse([c for c in r.calls if "--bg" in c[0]])

    def test_empty_message_rejected(self):
        res, r = self.handoff([], message="   ")
        self.assertFalse(res["ok"])


class SocketTest(unittest.TestCase):
    def test_handle_line_round_trip(self):
        out = bridge.handle(json.dumps({"action": "nope", "args": {}}).encode(), runner=FakeRunner())
        self.assertEqual(json.loads(out)["ok"], False)
        self.assertEqual(json.loads(bridge.handle(b"not json", runner=FakeRunner()))["error"], "bad request")


if __name__ == "__main__":
    unittest.main()


class UnitTest(unittest.TestCase):
    def test_unit_runs_installed_copy_isolated_and_restarts(self):
        text = (ROOT / "bridge" / "bridge.service").read_text()
        self.assertIn("ExecStart=/usr/bin/python3 -I %h/.local/share/svengali-remote/bridge.py", text)
        self.assertIn("Restart=always", text)
        self.assertIn("WantedBy=default.target", text)

    def test_installer_tests_first_and_uses_plain_names(self):
        text = (ROOT / "install-bridge.sh").read_text()
        self.assertLess(text.index("unittest"), text.index("install -m"))
        self.assertIn("svengali-bridge.service", text)

    def test_snapshot_names_real_units(self):
        argv = bridge.ACTIONS["snapshot"]({})[0]
        self.assertIn("svengali-rescue", argv)
        self.assertIn("svengali-bridge", argv)


class HandoffNamingTest(unittest.TestCase):
    """Live finding: --remote-control <name> does not name the session; --name does. The id comes from the start output."""

    def test_named_and_recorded_from_start_output(self):
        with tempfile.TemporaryDirectory() as d:
            state = pathlib.Path(d) / "s.json"
            r = FakeRunner({"claude --bg": "backgrounded · abc123\n  claude agents  list sessions",
                            "claude agents": json.dumps([{"id": "abc123", "sessionId": "sid-new", "name": "x"}])})
            res = bridge.run("claude.handoff", {"session": "assist", "model": "haiku", "message": "hi"}, runner=r, state=state)
            argv = next(c[0] for c in r.calls if "--bg" in c[0])
            self.assertEqual(argv[argv.index("--name") + 1], "assist")
            self.assertTrue(res["ok"])
            self.assertEqual(json.loads(state.read_text()), {"assist": "sid-new"})


class HandoffResumeTest(unittest.TestCase):
    """Live finding: a finished background session keeps its process, so --resume made a copy. Stop it first."""

    def test_idle_live_session_is_stopped_then_resumed(self):
        with tempfile.TemporaryDirectory() as d:
            state = pathlib.Path(d) / "s.json"
            state.write_text(json.dumps({"assist": "sid-1"}))
            r = FakeRunner({"claude agents": json.dumps([{"id": "abc123", "sessionId": "sid-1", "state": "done"}])})
            bridge.run("claude.handoff", {"session": "assist", "model": "haiku", "message": "hi"}, runner=r, state=state)
            argvs = [c[0] for c in r.calls]
            stop = argvs.index(["claude", "stop", "abc123"])
            resume = next(i for i, a in enumerate(argvs) if "--resume" in a)
            self.assertLess(stop, resume)

    def test_resume_records_the_new_session_id(self):
        # Live finding: --resume keeps the history but continues under a new session id.
        with tempfile.TemporaryDirectory() as d:
            state = pathlib.Path(d) / "s.json"
            state.write_text(json.dumps({"assist": "sid-1"}))
            r = FakeRunner({"claude --bg": "backgrounded · def456",
                            "claude agents": json.dumps([{"id": "abc123", "sessionId": "sid-1", "state": "done"},
                                                         {"id": "def456", "sessionId": "sid-2", "state": "working"}])})
            bridge.run("claude.handoff", {"session": "assist", "model": "haiku", "message": "hi"}, runner=r, state=state)
            self.assertEqual(json.loads(state.read_text()), {"assist": "sid-2"})


STATUS = json.dumps({"ok": True, "devices": [
    {"id": "AA", "name": "Dining Light", "room": "hall", "reachable": True,
     "observed": {"powerSwitch": 1, "brightness": 40, "colorRgb": 255, "colorTemperatureK": None}},
    {"id": "BB", "name": "Bedroom Smartbulb #1", "room": "bedroom-spare", "reachable": True,
     "observed": {"powerSwitch": 0, "brightness": 100, "colorRgb": None, "colorTemperatureK": 2700}},
    {"id": "CC", "name": "Hall Smartbulb #1", "room": "hall", "reachable": True,
     "observed": {"powerSwitch": 1, "brightness": 80, "colorRgb": None, "colorTemperatureK": 4000}}],
    "presets": [{"id": "t-time", "name": "T time"}]})


class FullControlTest(unittest.TestCase):
    def argvs(self, action, args, outputs=None):
        r = FakeRunner(outputs)
        res = bridge.run(action, args, runner=r)
        return res, [c[0][2:] for c in r.calls], r

    def test_lights_set_bulb_fields(self):
        res, argv, _ = self.argvs("lights.set", {"target": "Dining Light", "power": True, "brightness": 30, "white": 2700})
        self.assertTrue(res["ok"])
        self.assertEqual(argv, [["set", "Dining Light", "power", "on"], ["set", "Dining Light", "brightness", "30"],
                                ["set", "Dining Light", "white", "2700"]])

    def test_lights_set_hex_color(self):
        _, argv, _ = self.argvs("lights.set", {"target": "hall", "color": "ff8000"})
        self.assertEqual(argv, [["room", "hall", "color", "ff8000"]])

    def test_lights_set_room_and_all(self):
        _, argv, _ = self.argvs("lights.set", {"target": "bedroom", "power": False})
        self.assertEqual(argv, [["room", "bedroom-spare", "power", "off"]])
        _, argv, _ = self.argvs("lights.set", {"target": "all", "power": False})
        self.assertEqual(argv, [["all", "off"]])
        _, argv, _ = self.argvs("lights.set", {"target": "all", "brightness": 50})
        self.assertEqual(argv, [["room", "hall", "brightness", "50"], ["room", "bedroom-spare", "brightness", "50"]])

    def test_lights_set_rejects(self):
        for bad in ({"target": "kitchen light", "power": True}, {"target": "hall", "brightness": 0},
                    {"target": "hall", "brightness": 101}, {"target": "hall", "color": "teal"},
                    {"target": "hall", "white": 1500}, {"target": "hall"}, {"target": "hall", "color": "ff80zz"}):
            res, argv, _ = self.argvs("lights.set", bad)
            self.assertFalse(res["ok"], bad)
            self.assertEqual(argv, [], bad)

    def test_thermostat_apply_order(self):
        res, argv, _ = self.argvs("thermostat.apply", {"cool": 80, "mode": "auto", "heat": 70})
        self.assertTrue(res["ok"])
        argv = [a for a in argv if a != ["thermostat"]]  # the set-point read (ThermostatOrderTest)
        self.assertEqual(argv, [["thermostat", "mode", "auto"], ["thermostat", "heat", "70"], ["thermostat", "cool", "80"]])
        _, argv, _ = self.argvs("thermostat.apply", {"mode": "off"})
        self.assertEqual(argv, [["thermostat", "off"]])
        _, argv, _ = self.argvs("thermostat.apply", {"fan": "on"})
        self.assertEqual(argv, [["thermostat", "fan", "on"]])
        for bad in ({"heat": 95}, {"mode": "auto", "heat": 74, "cool": 75}, {}, {"mode": "dry"}, {"fan": "high"}):
            res, argv, _ = self.argvs("thermostat.apply", bad)
            self.assertFalse(res["ok"], bad)
            self.assertEqual(argv, [], bad)

    def test_preset_save_builds_entries(self):
        res, argv, r = self.argvs("lights.preset_save", {"name": "Movie night"}, {"lights --json": STATUS})
        self.assertTrue(res["ok"])
        self.assertEqual(argv[-1], ["preset", "save"])
        doc = json.loads(r.calls[-1][1]["input"])
        self.assertEqual(doc, {"name": "Movie night", "entries": [
            {"device": "AA", "set": {"powerSwitch": 1, "brightness": 40, "colorRgb": 255}},
            {"device": "BB", "set": {"powerSwitch": 0}},
            {"device": "CC", "set": {"powerSwitch": 1, "brightness": 80, "colorTemperatureK": 4000}}]})

    def test_preset_save_refuses_existing_or_bad_name(self):
        for name in ("T time", "t time", "", "x" * 41, "bad/name"):
            res, argv, _ = self.argvs("lights.preset_save", {"name": name}, {"lights --json": STATUS})
            self.assertFalse(res["ok"], name)
            self.assertNotIn(["preset", "save"], argv)


class PickerSupportTest(unittest.TestCase):
    def argvs(self, action, args):
        r = FakeRunner()
        res = bridge.run(action, args, runner=r)
        return res, [c[0][2:] for c in r.calls], r

    def test_white_up_to_bulb_range(self):
        _, argv, _ = self.argvs("lights.set", {"target": "hall", "white": 9000})
        self.assertEqual(argv, [["room", "hall", "white", "9000"]])
        res, argv, _ = self.argvs("lights.set", {"target": "hall", "white": 9001})
        self.assertFalse(res["ok"])

    def test_picker_drags_skip_recent(self):
        _, argv, _ = self.argvs("lights.set", {"target": "Dining Light", "color": "ff8000", "recent": False})
        self.assertEqual(argv, [["set", "Dining Light", "color", "ff8000", "--no-recent"]])
        res, _, _ = self.argvs("lights.set", {"target": "hall", "color": "ff8000", "recent": "no"})
        self.assertFalse(res["ok"])

    def test_restore_sends_apply_document(self):
        snap = {"AA:BB": {"powerSwitch": 1, "brightness": 40, "colorRgb": 255}, "CC": {"powerSwitch": 0}}
        res, argv, r = self.argvs("lights.restore", {"snapshot": snap})
        self.assertTrue(res["ok"])
        self.assertEqual(argv, [["apply", "--no-recent"]])
        self.assertEqual(json.loads(r.calls[0][1]["input"]), {"settings": [
            {"device": "AA:BB", "setting": {"powerSwitch": 1, "brightness": 40, "colorRgb": 255}},
            {"device": "CC", "setting": {"powerSwitch": 0}}]})

    def test_restore_rejects_bad_snapshots(self):
        for snap in ({}, {"AA": {"powerSwitch": 2}}, {"AA": {"powerSwitch": 1, "brightness": 0}},
                     {"AA": {"powerSwitch": 1, "colorRgb": 0x1000000}}, {"AA": {"rm": 1}},
                     {"bad id;": {"powerSwitch": 0}}, {f"D{i}": {"powerSwitch": 0} for i in range(41)}, "x"):
            res, argv, _ = self.argvs("lights.restore", {"snapshot": snap})
            self.assertFalse(res["ok"], snap)
            self.assertEqual(argv, [], snap)


class ThermostatOrderTest(unittest.TestCase):
    """The lights CLI checks Auto's 2° gap on every single change, so both set points go in a safe order."""
    CUR = json.dumps({"ok": True, "thermostat": {"mode": "auto", "heat": 70, "cool": 74}})

    def argvs(self, args):
        r = FakeRunner({"lights --json": self.CUR})
        res = bridge.run("thermostat.apply", args, runner=r)
        return res, [c[0][2:] for c in r.calls if c[0][2:] != ["thermostat"]]

    def test_raising_both_sends_cool_first(self):
        res, argv = self.argvs({"heat": 76, "cool": 80})
        self.assertTrue(res["ok"])
        self.assertEqual(argv, [["thermostat", "cool", "80"], ["thermostat", "heat", "76"]])

    def test_lowering_both_sends_heat_first(self):
        _, argv = self.argvs({"heat": 60, "cool": 65})
        self.assertEqual(argv, [["thermostat", "heat", "60"], ["thermostat", "cool", "65"]])

    def test_one_set_point_needs_no_read(self):
        r = FakeRunner({"lights --json": self.CUR})
        bridge.run("thermostat.apply", {"heat": 71}, runner=r)
        self.assertEqual([c[0][2:] for c in r.calls], [["thermostat", "heat", "71"]])


class SwitchAndErrorTest(unittest.TestCase):
    def test_preset_save_keeps_switches_on_off_only(self):
        st = json.dumps({"ok": True, "presets": [], "devices": [
            {"id": "sr-1", "name": "Entry - Light", "source": "smartrent",
             "observed": {"powerSwitch": 1, "brightness": None, "colorRgb": None, "colorTemperatureK": None}}]})
        r = FakeRunner({"lights --json": st})
        res = bridge.run("lights.preset_save", {"name": "Evening"}, runner=r)
        self.assertTrue(res["ok"])
        self.assertEqual(json.loads(r.calls[-1][1]["input"])["entries"], [{"device": "sr-1", "set": {"powerSwitch": 1}}])

    def test_cli_reason_is_passed_on(self):
        def runner(argv, **kw):
            out = '{"ok": false, "error": {"code": "usage", "message": "Entry - Light: this device has no brightness"}}'
            return subprocess.CompletedProcess(argv, 2, stdout=out, stderr="")
        res = bridge.run("lights.set", {"target": "hall", "power": True}, runner=runner)
        self.assertEqual(res["error"], "Entry - Light: this device has no brightness")


class OddTypesTest(unittest.TestCase):
    def test_list_values_are_refused_not_crashing(self):
        for action, args in [("lights.set", {"target": ["hall"], "power": True}),
                             ("lights.set", {"target": "hall", "color": ["red"]}),
                             ("lights.preset", {"name": ["x"]})]:
            res = bridge.run(action, args, runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
            self.assertFalse(res["ok"], (action, args))


class CameraTest(unittest.TestCase):
    """One camera; frames are the camera's own JPEGs copied (no decode, no GPU), kept in tmpfs, sent as base64."""

    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.active = False

    def runner(self, argv, **kw):
        self.calls.append(argv)
        if argv[:2] == ["ffmpeg", "-loglevel"]:
            pathlib.Path(argv[-1]).write_bytes(b"\xff\xd8snap")
        if argv[:3] == ["systemctl", "--user", "is-active"]:
            return subprocess.CompletedProcess(argv, 0 if self.active else 3, stdout="active" if self.active else "inactive", stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    def act(self, action, args=None):
        self.calls = []
        return bridge.run(action, args or {}, runner=self.runner, cam_dir=self.dir)

    def test_snap_copies_one_frame_and_leaves_no_file(self):
        res = self.act("cam.snap")
        self.assertTrue(res["ok"], res)
        self.assertEqual(base64.b64decode(res["data"]["jpeg"]), b"\xff\xd8snap")
        argv = self.calls[-1]
        self.assertIn("copy", argv)  # no decode
        self.assertIn("1280x720", argv)
        self.assertIn(bridge.CAMERA, argv)
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_snap_while_live_uses_the_live_frame(self):
        self.active = True
        (self.dir / "live.jpg").write_bytes(b"\xff\xd8live")
        res = self.act("cam.snap")
        self.assertEqual(base64.b64decode(res["data"]["jpeg"]), b"\xff\xd8live")
        self.assertFalse(any(c[0] == "ffmpeg" for c in self.calls))

    def test_live_on_is_a_capped_transient_unit(self):
        res = self.act("cam.live_on")
        self.assertTrue(res["ok"], res)
        argv = self.calls[-1]
        self.assertEqual(argv[:2], ["systemd-run", "--user"])
        self.assertIn("--unit=svengali-cam-live", argv)
        self.assertIn("RuntimeMaxSec=300", argv)
        self.assertIn("640x360", argv)
        self.assertIn("copy", argv)
        self.assertEqual(argv[-1], str(self.dir / "live.jpg"))

    def test_live_frames_are_written_whole_and_old_ones_cleared(self):
        (self.dir / "live.jpg").write_bytes(b"old")
        self.act("cam.live_on")
        self.assertIn("-atomic_writing", self.calls[-1])  # a reader never gets half a frame
        self.assertFalse((self.dir / "live.jpg").exists())  # no minutes-old frame served while it starts

    def test_camera_calls_take_turns(self):
        self.assertIsInstance(bridge.CAMERA_LOCK, type(threading.Lock()))

    def test_live_on_twice_starts_once(self):
        self.active = True
        self.assertTrue(self.act("cam.live_on")["ok"])
        self.assertFalse(any(c[0] == "systemd-run" for c in self.calls))

    def test_frame_only_while_live(self):
        (self.dir / "live.jpg").write_bytes(b"\xff\xd8live")
        self.assertFalse(self.act("cam.frame")["ok"])
        self.active = True
        res = self.act("cam.frame")
        self.assertEqual(base64.b64decode(res["data"]["jpeg"]), b"\xff\xd8live")

    def test_live_off_stops_the_unit_and_removes_the_frame(self):
        (self.dir / "live.jpg").write_bytes(b"x")
        self.assertTrue(self.act("cam.live_off")["ok"])
        self.assertIn(["systemctl", "--user", "stop", "svengali-cam-live"], self.calls)
        self.assertFalse((self.dir / "live.jpg").exists())

    def test_camera_actions_take_no_arguments(self):
        res = self.act("cam.snap", {"device": "/dev/video1"})
        self.assertFalse(res["ok"])
        self.assertEqual(self.calls, [])
