"""HTTP app: owner-only, Laya decides, tool risks from the registry, confirm cards are single-use, nothing breaks into a 500."""
import pathlib
import sys
import tempfile
import unittest
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.core import laya, values  # noqa: E402
from app.core.laya import Decided  # noqa: E402


class Decision(NamedTuple):
    """What a fake Laya 'means', in the old intent words the older tests were written in."""
    intent: str
    room: str
    effort: str
    confidence: float


SAFE = Decision("other", "none", "simple", 0.0)  # Laya down

OWNER = "owner@example.com"
H = {"Tailscale-User-Login": OWNER}


class Fakes:
    def __init__(self, decision=Decision("set_brightness", "hall", "simple", 0.95), bridge_raises=False):
        self.decision, self.calls, self.bridge_raises = decision, [], bridge_raises

    def bridge(self, action, args):
        if self.bridge_raises:
            raise OSError("socket gone")
        self.calls.append((action, args))
        if action == "lock.status":
            return {"ok": True, "data": {"message": "Front Door - Lock: locked"}, "error": None}
        if action == "qwen.status":
            return {"ok": False, "data": "inactive", "error": None}
        return {"ok": True, "data": {}, "error": None}

    OLD = {"lights_on": "set_light", "lights_off": "set_light", "set_brightness": "set_light", "set_color": "set_light",
           "lights_query": "get_lights", "lock_query": "get_lock", "thermostat_query": "get_thermostat",
           "thermostat_set": "set_thermostat"}

    def decide(self, state):
        """The old intent fakes, said as the new Laya choices (the words in the message fill the rest)."""
        d = self.decision
        if d == SAFE:
            return Decided({"tool": "other"}, {"tool": 0.0})
        said = values.parse(state.split("| now: ")[-1])
        v = {"tool": self.OLD.get(d.intent, d.intent), "effort": d.effort}
        if d.room in ("hall", "bedroom", "all"):
            v["target"] = d.room
        if d.intent in ("lights_on", "lights_off"):
            v["power"] = "on" if d.intent == "lights_on" else "off"
        if d.intent == "set_color" and "color" in said:
            c = said["color"]
            v.update({"white": "warm"} if c == "warm white" else {"white": "cool"} if c == "white" else {"color": c})
        if d.intent == "jellyfin" and "power" in said:
            v["power"] = said["power"]
        return Decided(v, {k: d.confidence for k in v})


class AppTest(unittest.TestCase):
    def client(self, fakes):
        self.d = tempfile.TemporaryDirectory()
        app = main.create_app(owner=OWNER, bridge=fakes.bridge, decide=fakes.decide,
                              log_path=pathlib.Path(self.d.name) / "learn.db")
        return TestClient(app)

    def tearDown(self):
        if hasattr(self, "d"):
            self.d.cleanup()

    def acting(self, f):
        return [c for c in f.calls if not c[0].endswith(".status") and c[0] != "snapshot"]

    def test_stranger_and_missing_header_get_403(self):
        c = self.client(Fakes())
        self.assertEqual(c.post("/api/chat", json={"text": "hi"}).status_code, 403)
        self.assertEqual(c.post("/api/chat", json={"text": "hi"},
                                headers={"Tailscale-User-Login": "x@y.z"}).status_code, 403)
        self.assertEqual(c.get("/", headers={"Tailscale-User-Login": "x@y.z"}).status_code, 403)

    def test_dim_runs_now(self):
        f = Fakes()
        r = self.client(f).post("/api/chat", json={"text": "dim the hall to 30%"}, headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertIn(("lights.set", {"target": "hall", "brightness": 30}), f.calls)
        self.assertIn("30", r.json()["reply"])
        self.assertIsNone(r.json().get("card"))

    def test_missing_value_asks_and_runs_nothing(self):
        f = Fakes()
        r = self.client(f).post("/api/chat", json={"text": "dim the hall"}, headers=H)
        self.assertEqual(self.acting(f), [])
        self.assertTrue(r.json()["reply"])

    def test_refused_never_reaches_the_bridge(self):
        f = Fakes(Decision("lock_control", "none", "simple", 0.97))
        r = self.client(f).post("/api/chat", json={"text": "unlock the door"}, headers=H)
        self.assertEqual(self.acting(f), [])
        self.assertIsNone(r.json().get("card"))

    def test_lock_query_reads_only(self):
        f = Fakes(Decision("lock_query", "none", "simple", 0.97))
        r = self.client(f).post("/api/chat", json={"text": "is the door locked"}, headers=H)
        self.assertEqual([c[0] for c in f.calls if c[0] not in ("qwen.status", "lights.status")],  # lights.status: preset lookup
                         ["lock.status"])
        self.assertIn("locked", r.json()["reply"])

    def test_confirm_card_runs_once_on_yes(self):
        f = Fakes(Decision("jellyfin", "none", "simple", 0.95))
        c = self.client(f)
        card = c.post("/api/chat", json={"text": "start jellyfin"}, headers=H).json()["card"]
        self.assertEqual(self.acting(f), [])
        self.assertEqual(c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H).status_code, 200)
        self.assertEqual(self.acting(f), [("jf.up", {})])
        self.assertEqual(c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H).status_code, 410)
        self.assertEqual(self.acting(f), [("jf.up", {})])

    def test_card_dies_with_new_chat(self):
        f = Fakes(Decision("jellyfin", "none", "simple", 0.95))
        c = self.client(f)
        card = c.post("/api/chat", json={"text": "stop jellyfin"}, headers=H).json()["card"]
        c.post("/api/new", headers=H)
        self.assertEqual(c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H).status_code, 410)
        self.assertEqual(self.acting(f), [])

    def test_no_runs_nothing(self):
        f = Fakes(Decision("jellyfin", "none", "simple", 0.95))
        c = self.client(f)
        card = c.post("/api/chat", json={"text": "start jellyfin"}, headers=H).json()["card"]
        c.post("/api/confirm", json={"id": card["id"], "yes": False}, headers=H)
        self.assertEqual(self.acting(f), [])

    def test_other_offers_handoff_with_model_from_effort(self):
        f = Fakes(Decision("other", "none", "hard", 0.9))
        c = self.client(f)
        card = c.post("/api/chat", json={"text": "why is jellyfin buffering"}, headers=H).json()["card"]
        c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H)
        action, args = self.acting(f)[0]
        self.assertEqual(action, "claude.handoff")
        self.assertEqual((args["session"], args["model"]), ("assist", "sonnet"))
        self.assertIn("why is jellyfin buffering", args["message"])

    def test_unsure_laya_offers_handoff(self):
        f = Fakes(Decision("lights_on", "hall", "simple", 0.3))
        r = self.client(f).post("/api/chat", json={"text": "hmm lights maybe"}, headers=H)
        self.assertEqual(self.acting(f), [])
        self.assertIsNotNone(r.json()["card"])

    def test_bridge_down_still_answers(self):
        r = self.client(Fakes(bridge_raises=True)).post("/api/chat", json={"text": "dim the hall to 30%"}, headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["reply"])

    def test_test_page_for_owner(self):
        r = self.client(Fakes()).get("/", headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertIn("<form", r.text)

    def test_qwen_toggle_order(self):
        f = Fakes()
        c = self.client(f)
        for on in (True, False):
            card = c.post("/api/qwen", json={"on": on}, headers=H).json()["card"]
            c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H)
        self.assertEqual([a for a, _ in self.acting(f)], ["whisper.unload", "qwen.start", "qwen.stop", "whisper.load"])


if __name__ == "__main__":
    unittest.main()


class LightsDetailTest(unittest.TestCase):
    def test_uses_room_names_not_ids(self):
        data = {"rooms": [{"id": "bedroom-spare", "name": "Bedroom"}, {"id": "hall", "name": "Hall"}],
                "devices": [{"room": "bedroom-spare", "observed": {"powerSwitch": 1}},
                            {"room": "hall", "observed": {"powerSwitch": 0}}]}
        self.assertEqual(main._lights_detail(data), "Bedroom: 1 of 1 on; Hall: off")
