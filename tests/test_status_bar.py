"""Top bar and chat shortcuts without Laya: camera snapshot, lock and thermostat status, Door?/Temp answers."""
import base64
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from test_camera import JPEG, CamFakes  # noqa: E402
from test_review_fixes import H, client  # noqa: E402

LOCK = {"lock": {"name": "Front Door - Lock", "locked": True, "battery": 52}, "message": "Front Door - Lock: locked"}
THERMO = {"thermostat": {"mode": "auto", "heat": 69, "cool": 78, "temp": 70, "fan": "on"},
          "message": "auto · heat 69 · cool 78 °F"}


class StatusFakes(CamFakes):
    laya_calls = 0

    def decide(self, state):
        self.laya_calls += 1
        return super().decide(state)

    def bridge(self, action, args):
        if self.bridge_raises:
            raise OSError("socket gone")
        if action == "lock.status":
            self.calls.append((action, args))
            return {"ok": True, "data": LOCK, "error": None}
        if action == "thermostat.status":
            self.calls.append((action, args))
            return {"ok": True, "data": THERMO, "error": None}
        return super().bridge(action, args)


class StatusBarTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.f = StatusFakes()
        self.c = client(self.f, self.d.name)

    def tearDown(self):
        self.d.cleanup()

    def test_status_gives_lock_and_thermostat_readings(self):
        r = self.c.get("/api/status", headers=H).json()
        self.assertIs(r["lock"]["locked"], True)
        self.assertEqual((r["thermostat"]["mode"], r["thermostat"]["heat"], r["thermostat"]["cool"], r["thermostat"]["temp"]),
                         ("auto", 69, 78, 70))

    def test_status_unreadable_is_null_not_500(self):
        self.f.bridge_raises = True
        r = self.c.get("/api/status", headers=H)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"lock": None, "thermostat": None})

    def test_door_and_temp_answer_without_laya(self):
        door = self.c.post("/api/quick", json={"what": "door"}, headers=H).json()
        temp = self.c.post("/api/quick", json={"what": "temp"}, headers=H).json()
        self.assertIn("locked", door["reply"])
        self.assertIn("heat 69", temp["reply"])
        self.assertIn("cool 78", temp["reply"])
        self.assertEqual(self.f.laya_calls, 0)

    def test_quick_takes_only_door_or_temp(self):
        self.assertEqual(self.c.post("/api/quick", json={"what": "unlock"}, headers=H).status_code, 422)

    def test_snapshot_button_goes_straight_to_the_camera(self):
        r = self.c.post("/api/camera/snap", headers=H).json()
        self.assertEqual([a for a, _ in self.f.calls if not a.endswith(".status")], ["cam.snap"])
        self.assertEqual(r["image"]["kind"], "snapshot")
        self.assertEqual(self.c.get(r["image"]["src"], headers=H).content, JPEG)

    def test_new_routes_are_owner_only(self):
        self.assertEqual(self.c.get("/api/status").status_code, 403)
        self.assertEqual(self.c.post("/api/quick", json={"what": "door"}).status_code, 403)
        self.assertEqual(self.c.post("/api/camera/snap").status_code, 403)
        self.assertNotIn("cam.snap", [a for a, _ in self.f.calls])


class PageLayoutTest(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "app" / "static" / "app.html").read_text()
        self.header = self.html.split("<header>")[1].split("</header>")[0]

    def test_top_bar_is_snapshot_lock_and_temp(self):
        for part in ('id="snap"', 'id="lockchip"', 'id="tempchip"'):
            self.assertIn(part, self.header)
        self.assertNotIn("Rescue", self.header)
        self.assertNotIn('id="p1"', self.header)

    def test_rescue_and_system_status_live_in_admin(self):
        admin = self.html.split('id="admin-static"')[1].split("</section>")[0]
        self.assertIn('id="rescue"', admin)
        self.assertIn('id="p1"', admin)

    def test_temp_chip_shows_the_auto_range(self):
        self.assertIn("function tempText(", self.html)


if __name__ == "__main__":
    unittest.main()
