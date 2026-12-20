"""Part 3 web app: Home and Admin routes, Open in Home, the one-page app."""
import json
import re
import pathlib
import sqlite3
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import main  # noqa: E402
from app.core import graph, laya  # noqa: E402
from test_app_http import SAFE, Decision  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_app_http import OWNER  # noqa: E402
from test_review_fixes import H, Fakes, client  # noqa: E402

STATUS = {
    "ok": True,
    "rooms": [{"id": "hall", "name": "Hall"}, {"id": "bedroom-spare", "name": "Bedroom"}],
    "devices": [
        {"name": "Hall Smartbulb #1", "room": "hall", "observed": {"powerSwitch": 1, "brightness": 60, "colorRgb": 16744192}},
        {"name": "Dining Light", "room": "hall", "observed": {"powerSwitch": 0}},
        {"name": "Bedroom Smartbulb #1", "room": "bedroom-spare", "observed": {"powerSwitch": 0, "brightness": 100}},
    ],
    "presets": [{"id": "default", "name": "Default", "entries": []}, {"id": "t-time", "name": "T time", "entries": []}],
    "lock": {"name": "Front Door - Lock", "locked": True, "battery": 48},
    "thermostat": {"mode": "heat", "temp": 72, "heat": 72, "cool": 74},
}


class HomeFakes(Fakes):
    def bridge(self, action, args):
        if action == "lights.status":
            self.calls.append((action, args))
            return {"ok": True, "data": STATUS, "error": None}
        return super().bridge(action, args)


class HomeTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.f = HomeFakes(decision=SAFE)  # Laya down: Home must still work
        self.c = client(self.f, self.d.name)

    def tearDown(self):
        self.d.cleanup()

    def acting(self):
        return [c for c in self.f.calls if not c[0].endswith(".status")]

    def test_home_passes_plugin_status(self):
        r = self.c.get("/api/home", headers=H).json()
        self.assertEqual(r["devices"], STATUS["devices"])
        self.assertEqual(r["presets"], STATUS["presets"])
        self.assertEqual(r["lock"], STATUS["lock"])
        self.assertEqual(r["thermostat"]["temp"], 72)
        self.assertNotIn("smartrent", r)

    def test_direct_actions_skip_laya(self):
        snap = {"AA": {"powerSwitch": 0}}
        for body, want in (({"target": "hall", "power": False}, ("lights.set", {"target": "hall", "power": False})),
                           ({"target": "Dining Light", "brightness": 40},
                            ("lights.set", {"target": "Dining Light", "brightness": 40})),
                           ({"target": "hall", "color": "ff8000", "recent": False},
                            ("lights.set", {"target": "hall", "color": "ff8000", "recent": False})),
                           ({"target": "bedroom", "white": 2700}, ("lights.set", {"target": "bedroom", "white": 2700})),
                           ({"preset": "t-time"}, ("lights.preset", {"name": "t-time"})),
                           ({"save_preset": "Movie night"}, ("lights.preset_save", {"name": "Movie night"})),
                           ({"restore": snap}, ("lights.restore", {"snapshot": snap})),
                           ({"thermostat": {"mode": "auto", "heat": 70, "cool": 80}},
                            ("thermostat.apply", {"mode": "auto", "heat": 70, "cool": 80})),
                           ({"thermostat": {"fan": "on"}}, ("thermostat.apply", {"fan": "on"}))):
            self.f.calls.clear()
            r = self.c.post("/api/home", json=body, headers=H)
            self.assertEqual(r.status_code, 200, body)
            self.assertTrue(r.json()["ok"], body)
            self.assertEqual(self.acting(), [want], body)

    def test_bad_home_requests_rejected_without_bridge(self):
        for body in ({}, {"target": "hall"}, {"target": "hall", "power": "yes"}, {"target": "hall", "brightness": 500},
                     {"target": "hall", "color": "teal; rm"}, {"target": "x" * 65, "power": True},
                     {"thermostat": {"mode": "dry"}}, {"thermostat": {"heat": 95}}, {"thermostat": {}},
                     {"thermostat": {"fan": "on", "lock": "open"}}, {"room": "all", "on": False}):
            self.f.calls.clear()
            r = self.c.post("/api/home", json=body, headers=H)
            self.assertEqual(r.status_code, 422, body)
            self.assertEqual(self.acting(), [], body)

    def test_home_needs_owner(self):
        self.assertEqual(self.c.get("/api/home").status_code, 403)
        self.assertEqual(self.c.post("/api/home", json={"target": "all", "power": False}).status_code, 403)


class AdminTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.f = Fakes()
        self.c = client(self.f, self.d.name)

    def tearDown(self):
        self.d.cleanup()

    def test_admin_view_reads_only(self):
        r = self.c.get("/api/admin", headers=H)
        self.assertEqual(r.status_code, 200)
        for key in ("laya", "qwen_on", "whisper", "jellyfin", "pc", "log"):
            self.assertIn(key, r.json())
        self.assertEqual([c for c in self.f.calls if not (c[0].endswith(".status") or c[0] == "snapshot")], [])

    def test_admin_actions_are_cards(self):
        for name in ("laya.retry_gpu", "jf.up", "jf.down"):
            self.f.calls.clear()
            card = self.c.post("/api/admin", json={"action": name}, headers=H).json()["card"]
            self.assertEqual([c for c in self.f.calls if not c[0].endswith(".status")], [], name)
            self.c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H)
            self.assertEqual([c[0] for c in self.f.calls if not c[0].endswith(".status")], [name], name)

    def test_other_admin_actions_refused(self):
        for name in ("claude.handoff", "qwen.start", "lights.room", "rm"):
            self.assertEqual(self.c.post("/api/admin", json={"action": name}, headers=H).status_code, 422, name)

    def test_export_downloads_log(self):
        db = sqlite3.connect(pathlib.Path(self.d.name) / "learn.db")
        db.execute("INSERT INTO log (at, text, intent, confidence, kind, note) VALUES (9e12, 'x', 'other', 0.3, 'handoff', '')")
        db.commit()
        db.close()
        r = self.c.get("/api/admin/export", headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers["content-disposition"])
        self.assertEqual(json.loads(r.text)[0]["text"], "x")
        self.assertEqual(self.c.get("/api/admin/export").status_code, 403)


class ChatOpenInHomeTest(unittest.TestCase):
    def test_lights_reply_names_room(self):
        with tempfile.TemporaryDirectory() as d:
            r = client(Fakes(), d).post("/api/chat", json={"text": "dim the hall to 30%"}, headers=H).json()
            self.assertEqual(r["room"], "hall")
            r = client(Fakes(decision=Decision("lock_query", "none", "simple", 0.9)), d).post(
                "/api/chat", json={"text": "is the door locked"}, headers=H).json()
            self.assertIsNone(r.get("room"))


class PageTest(unittest.TestCase):
    def test_one_page_three_tabs(self):
        with tempfile.TemporaryDirectory() as d:
            html = client(Fakes(), d).get("/", headers=H).text
        for word in ('data-tab="chat"', 'data-tab="home"', 'data-tab="admin"', "/api/home", "/api/admin",
                     "Open in Home", ":8444", "viewport"):
            self.assertIn(word, html)
        self.assertFalse((ROOT / "app" / "static" / "test.html").exists())




class IconTest(unittest.TestCase):
    def test_icons_served_and_linked(self):
        with tempfile.TemporaryDirectory() as d:
            c = client(Fakes(), d)
            svg = c.get("/icon.svg", headers=H)
            png = c.get("/apple-touch-icon.png", headers=H)
            html = c.get("/", headers=H).text
            stranger = c.get("/icon.svg")
        self.assertEqual(svg.status_code, 200)
        self.assertIn("image/svg+xml", svg.headers["content-type"])
        self.assertEqual(png.status_code, 200)
        self.assertTrue(png.content.startswith(b"\x89PNG"))
        self.assertIn('rel="apple-touch-icon" href="/apple-touch-icon.png"', html)
        self.assertIn('rel="icon" href="/icon.svg"', html)
        self.assertEqual(stranger.status_code, 403)



PRESET_STATUS = {**STATUS, "presets": [{"id": "vice", "name": "Vice City"}, {"id": "bright", "name": "Bright"},
                                       {"id": "candle", "name": "Candlelight"}, {"id": "wd", "name": "Wind down"}]}


class PresetFakes(Fakes):
    status_ok = True

    def bridge(self, action, args):
        self.calls.append((action, args))
        if action == "lights.status":
            return {"ok": self.status_ok, "data": PRESET_STATUS if self.status_ok else None, "error": None}
        return {"ok": True, "data": None, "error": None}


class ChatPresetTest(unittest.TestCase):
    def run_chat(self, text, decision=Decision("lights_on", "all", "simple", 0.92), status_ok=True):
        f = PresetFakes(decision=decision)
        f.status_ok = status_ok
        with tempfile.TemporaryDirectory() as d:
            r = client(f, d).post("/api/chat", json={"text": text}, headers=H).json()
        return r, [c for c in f.calls if not c[0].endswith(".status")]

    def test_preset_name_applies_preset(self):
        r, acts = self.run_chat("Turn on vice city lights")
        self.assertEqual(acts, [("lights.preset", {"name": "Vice City"})])
        self.assertIn("Vice City", r["reply"])

    def test_one_word_preset(self):
        _, acts = self.run_chat("put on candlelight")
        self.assertEqual(acts, [("lights.preset", {"name": "Candlelight"})])

    def test_common_word_needs_preset(self):
        _, acts = self.run_chat("make the hall bright")
        self.assertNotIn("lights.preset", [a for a, _ in acts])
        _, acts = self.run_chat("bright preset please", decision=SAFE)
        self.assertEqual(acts, [("lights.preset", {"name": "Bright"})])

    def test_no_preset_goes_to_laya(self):
        _, acts = self.run_chat("turn on the hall", decision=Decision("lights_on", "hall", "simple", 0.95))
        self.assertEqual(acts, [("lights.set", {"target": "hall", "power": True})])

    def test_status_down_goes_to_laya(self):
        _, acts = self.run_chat("Turn on vice city lights", status_ok=False)
        self.assertEqual(acts, [("lights.set", {"target": "all", "power": True})])



class AcAliasTest(unittest.TestCase):
    def test_laya_hears_thermostat(self):
        for said, heard in [("What’s the current ac status", "What’s the current thermostat status"),
                            ("is the A/C on", "is the thermostat on"),
                            ("turn the aircon to 74", "turn the thermostat to 74"),
                            ("is the air conditioning on", "is the thermostat on"),
                            ("heater on hai kya", "thermostat on hai kya"),
                            ("hvac status", "thermostat status")]:
            self.assertEqual(graph.alias(said), heard)

    def test_other_words_untouched(self):
        for text in ["turn on the hall", "pack my bag", "acme", "heating up", "accent lights"]:
            self.assertEqual(graph.alias(text), text)

    def test_chat_classifies_aliased_text(self):
        seen = []
        f = PresetFakes(decision=Decision("thermostat_query", "none", "simple", 0.93))
        real = f.decide
        f.decide = lambda text: seen.append(text) or real(text)
        with tempfile.TemporaryDirectory() as d:
            client(f, d).post("/api/chat", json={"text": "is the AC on"}, headers=H)
        self.assertEqual(seen, ["is the thermostat on"])



class QwenOnFakes(Fakes):
    def bridge(self, action, args):
        if action == "qwen.status":
            self.calls.append((action, args))
            return {"ok": True, "data": "active", "error": None}
        return super().bridge(action, args)


class WhisperSwitchTest(unittest.TestCase):
    def flip(self, on, f):
        with tempfile.TemporaryDirectory() as d:
            c = client(f, d)
            card = c.post("/api/whisper", json={"on": on}, headers=H).json()["card"]
            before = [x[0] for x in f.calls if not x[0].endswith(".status")]
            r = c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H).json()
        return before, [x[0] for x in f.calls if not x[0].endswith(".status")], r["reply"]

    def test_off_unloads_after_yes(self):
        before, after, reply = self.flip(False, Fakes())
        self.assertEqual((before, after), ([], ["whisper.unload"]))
        self.assertIn("Superwhisper", reply)

    def test_on_loads(self):
        self.assertEqual(self.flip(True, Fakes())[1], ["whisper.load"])

    def test_on_stops_qwen_first(self):
        self.assertEqual(self.flip(True, QwenOnFakes())[1], ["qwen.stop", "whisper.load"])

    def test_page_has_switch_and_jellyfin_open(self):
        with tempfile.TemporaryDirectory() as d:
            html = client(Fakes(), d).get("/", headers=H).text
        self.assertIn("/api/whisper", html)
        self.assertIn(":8096", html)


class ErrorsTest(unittest.TestCase):
    def test_info_lines_are_not_errors(self):
        snap = [{"data": "active"}, {"data": ""}, {"data": ""}, {"data": ""},
                {"data": "Dec 14 14:26:24 omarchy app[552701]: INFO:     Started server process [1]\n"
                         "Dec 14 14:30:00 omarchy laya[1]: RuntimeError: CUDA error"}]
        errs = main._pc(snap)["errors"]
        self.assertEqual(len(errs), 1)
        self.assertIn("CUDA error", errs[0])



class DesignPagesTest(unittest.TestCase):
    def test_owner_reads_design_pages(self):
        with tempfile.TemporaryDirectory() as d:
            c = client(Fakes(), d)
            page = c.get("/docs/chat-tools-flow.html", headers=H)
            index = c.get("/docs/", headers=H)
            stranger = c.get("/docs/chat-tools-flow.html")
            sneaky = [c.get(u, headers=H).status_code for u in
                      ("/docs/..%2Fapp.html", "/docs/../main.py", "/docs/missing.html", "/docs/x.py")]
        self.assertEqual(page.status_code, 200)
        self.assertIn("how one message flows", page.text)
        self.assertIn('href="chat-tools-flow.html"', index.text)
        self.assertEqual(stranger.status_code, 403)
        self.assertTrue(all(code == 404 for code in sneaky), sneaky)


class PcSummaryTest(unittest.TestCase):
    def test_snapshot_parsed(self):
        snap = [{"data": "active\nactive\nactive\nactive\ninactive\ninactive\nactive"},
                {"data": "memory.used [MiB], memory.total [MiB], utilization.gpu [%]\n5573 MiB, 8192 MiB, 0 %"},
                {"data": "total used free\nMem:  31000  9000  2000  100  20000  22000\nSwap: 1 0 1"},
                {"data": "Filesystem Size Used Avail Use% Mounted\n/dev/x 900G 370G 530G 41% /home"},
                {"data": "-- No entries --"}]
        pc = main._pc(snap)
        self.assertEqual(pc["services"]["claude-rc"], "active")
        self.assertEqual(pc["services"]["laya-cpu"], "inactive")
        self.assertEqual(pc["gpu"], "5573 / 8192 MiB")
        self.assertEqual(pc["memory"], "9000 / 31000 MB")
        self.assertEqual(pc["disk"], "41%")
        self.assertEqual(pc["errors"], [])
        self.assertEqual(main._pc(None), {"services": {}, "gpu": None, "memory": None, "disk": None, "errors": []})


class FixPassTest(unittest.TestCase):
    """Part 3 review fixes (whole-branch + lite egm)."""

    def test_reads_get_short_timeouts(self):
        self.assertEqual(main.timeout_for("lights.status"), 20)
        self.assertEqual(main.timeout_for("snapshot"), 20)
        self.assertEqual(main.timeout_for("jf.up"), 120)
        self.assertEqual(main.timeout_for("claude.handoff"), 300)

    def test_admin_says_when_bridge_is_unreachable(self):
        with tempfile.TemporaryDirectory() as d:
            r = client(Fakes(bridge_raises=True), d).get("/api/admin", headers=H).json()
        self.assertFalse(r["bridge_ok"])
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(client(Fakes(), d).get("/api/admin", headers=H).json()["bridge_ok"])

    def test_home_survives_null_lists(self):
        self.assertEqual(main._home_status({"rooms": None, "devices": None})["devices"], None)

    def test_home_failure_shape(self):
        f = Fakes()
        real = f.bridge
        f.bridge = lambda a, args: {"ok": False, "data": None, "error": "cloud timeout"} if a.startswith("lights.") else real(a, args)
        with tempfile.TemporaryDirectory() as d:
            c = client(f, d)
            self.assertEqual(c.post("/api/home", json={"target": "hall", "power": True}, headers=H).json(),
                             {"ok": False, "error": "cloud timeout"})
            self.assertIn("error", c.get("/api/home", headers=H).json())

    def test_log_count_without_export(self):
        from app.core import learnlog
        with tempfile.TemporaryDirectory() as d:
            log = learnlog.Log(pathlib.Path(d) / "l.db")
            log.record("a", "other", 0.1, "handoff")
            log.record("b", "other", 0.1, "unsure")
            self.assertEqual(log.count(), 2)

    def test_pc_parts_parse_independently(self):
        snap = [{"data": "active"}, {"data": "NVIDIA-SMI has failed"},
                {"data": "x\nMem: 31000 9000 1 1 1 1"}, {"data": "h\n/dev/x 9G 3G 6G 41% /home"}, {"data": ""}]
        pc = main._pc(snap)
        self.assertIsNone(pc["gpu"])
        self.assertEqual(pc["memory"], "9000 / 31000 MB")
        self.assertEqual(pc["disk"], "41%")

    def test_snapshot_units_match_bridge(self):
        src = (ROOT / "bridge" / "bridge.py").read_text()
        line = next(l for l in src.splitlines() if '"snapshot": lambda' in l)
        self.assertEqual(tuple(re.findall(r'"([a-z-]+)"', line.split("is-active", 1)[1])), main.SNAPSHOT_UNITS)

    def test_page_safety_and_recovery(self):
        html = (ROOT / "app" / "static" / "app.html").read_text()
        self.assertNotIn("innerHTML", html)
        self.assertNotIn("alert(", html)
        self.assertIn("AbortController", html)
        self.assertIn('id="rescue"', html)  # static: works with no API call
        self.assertNotIn("location.href =", html)  # standalone app: open Rescue/Export in a new window
        self.assertNotIn('data-q="which lights are on"', html)


if __name__ == "__main__":
    unittest.main()


class GraphChatTest(unittest.TestCase):
    """Chat on the graph: Laya's choices -> one bridge call, or a Yes card holding exactly that call."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.f = HomeFakes()
        self.said = []
        self.f.decide = lambda state: (self.said.append(state), self.answer)[1]
        self.c = client(self.f, self.d.name)

    def tearDown(self):
        self.d.cleanup()

    def chat(self, text, **v):
        self.answer = laya.Decided(v, {k: 0.95 for k in v})
        self.f.calls.clear()
        return self.c.post("/api/chat", json={"text": text}, headers=H).json()

    def acting(self):
        return [c for c in self.f.calls if not c[0].endswith(".status")]

    def test_bulb_runs_now(self):
        r = self.chat("dining wali light band karo", tool="set_light", target="dining", power="off")
        self.assertEqual(self.acting(), [("lights.set", {"target": "Dining Light", "power": False})])
        self.assertIn("Dining Light", r["reply"])
        self.assertEqual(r["room"], "hall")  # Open in Home

    def test_thermostat_range_card_then_yes(self):
        r = self.chat("set thermostat to auto 70 - 80", tool="set_thermostat", mode="auto")
        self.assertEqual(self.acting(), [])
        self.assertIn("heat 70", r["reply"])
        self.assertIn("cool 80", r["reply"])
        self.f.calls.clear()
        self.c.post("/api/confirm", json={"id": r["card"]["id"], "yes": True}, headers=H)
        self.assertEqual(self.acting(), [("thermostat.apply", {"mode": "auto", "heat": 70, "cool": 80})])

    def test_save_preset_card_then_yes(self):
        r = self.chat("save this as Movie night", tool="save_preset")
        self.assertIn("Movie night", r["reply"])
        self.f.calls.clear()
        self.c.post("/api/confirm", json={"id": r["card"]["id"], "yes": True}, headers=H)
        self.assertEqual(self.acting(), [("lights.preset_save", {"name": "Movie night"})])

    def test_ask_says_what_is_missing(self):
        r = self.chat("turn on the kitchen light", tool="set_light", target="none", power="on")
        self.assertEqual(self.acting(), [])
        self.assertIn("which light", r["reply"])

    def test_followup_uses_the_last_turn(self):
        self.chat("dim the hall to 30%", tool="set_light", target="hall")
        self.chat("bedroom too", tool="set_light", target="bedroom")
        self.assertTrue(self.said[-1].startswith("previous: dim the hall to 30% -> set_light("))
        self.assertEqual(self.acting(), [("lights.set", {"target": "bedroom", "brightness": 30})])

    def test_new_chat_drops_cards_and_the_last_turn(self):
        r = self.chat("auto 70 - 80", tool="set_thermostat", mode="auto")
        self.chat("dim the hall to 30%", tool="set_light", target="hall")
        self.c.post("/api/new", headers=H)
        self.assertEqual(self.c.post("/api/confirm", json={"id": r["card"]["id"], "yes": True}, headers=H).status_code, 410)
        self.chat("bedroom too", tool="set_light", target="bedroom")
        self.assertEqual(self.said[-1], "bedroom too")

    def test_refusal(self):
        r = self.chat("unlock the door", tool="lock_control")
        self.assertEqual(self.acting(), [])
        self.assertIn("lock", r["reply"].lower())

    def test_reply_facts_carry_the_request_and_call(self):
        seen = []
        c = TestClient(main.create_app(owner=OWNER, bridge=self.f.bridge, decide=self.f.decide,
                                       writer=lambda result, history, q: (seen.append(result), "ok")[1],
                                       log_path=pathlib.Path(self.d.name) / "w.db"))
        self.answer = laya.Decided({"tool": "set_light", "target": "hall", "power": "on"}, {"tool": .9, "target": .9, "power": .9})
        c.post("/api/chat", json={"text": "hall on"}, headers=H)
        self.assertEqual(seen[-1]["request"], "hall on")
        self.assertEqual(seen[-1]["args"], {"target": "hall", "power": True})


class UnreadableChatTest(unittest.TestCase):
    def test_failed_step_replies_and_runs_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            f = Fakes(decision=Decision("set_brightness", "hall", "simple", 0.95))
            f.decide = lambda s: laya.Decided({"tool": "set_light", "target": "hall", "change": "less"},
                                              {"tool": .9, "target": .9, "change": .9})
            real = f.bridge
            f.bridge = lambda a, b: {"ok": False, "data": None, "error": "socket"} if a == "lights.status" else real(a, b)
            r = client(f, d).post("/api/chat", json={"text": "dim the hall"}, headers=H).json()
        self.assertIn("can't read the lights", r["reply"])
        self.assertIsNone(r["card"])
        self.assertEqual([c for c in f.calls if not c[0].endswith(".status")], [])


class OneStatusReadTest(unittest.TestCase):
    def test_a_message_reads_the_lights_once(self):
        with tempfile.TemporaryDirectory() as d:
            f = HomeFakes()
            f.decide = lambda s: laya.Decided({"tool": "set_light", "target": "hall", "change": "less"},
                                              {"tool": .9, "target": .9, "change": .9})
            c = client(f, d)
            f.calls.clear()
            c.post("/api/chat", json={"text": "dim the hall"}, headers=H)
        self.assertEqual(sum(1 for a, _ in f.calls if a == "lights.status"), 1)
