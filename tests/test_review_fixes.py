"""Part 2 whole-branch review fixes: each test failed before its fix."""
import os
import pathlib
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bridge"))

from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402
from app.core import laya, reply  # noqa: E402
from test_app_http import SAFE, Decision  # noqa: E402
from test_app_http import H, OWNER, Fakes  # noqa: E402
from test_app_units import unit  # noqa: E402


def client(f, d, **kw):
    return TestClient(main.create_app(owner=OWNER, bridge=f.bridge, decide=f.decide,
                                      log_path=pathlib.Path(d) / "learn.db", **kw))


class BridgeSocketDirTest(unittest.TestCase):
    """#1: the app mounts the socket's directory, so a restarted bridge's new socket is visible."""

    def test_units_mount_directory_and_follow_bridge(self):
        for name in ("app.container", "app-test.container"):
            text = (ROOT / "app" / "quadlet" / name).read_text()
            self.assertIn("Volume=%t/svengali-bridge:/run/bridge\n", text, name)
            self.assertNotIn("svengali-bridge.sock:", text, name)
            self.assertEqual(unit(name)["Unit"]["PartOf"], "svengali-bridge.service", name)

    def test_bridge_listens_inside_its_directory(self):
        import bridge
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": d}):
            p = bridge.socket_path()
            self.assertEqual(p, pathlib.Path(d) / "svengali-bridge" / "bridge.sock")
            self.assertEqual(p.parent.stat().st_mode & 0o777, 0o700)

    def test_app_default_socket(self):
        self.assertIn('"/run/bridge/bridge.sock"', (ROOT / "app" / "main.py").read_text())


class CardWordingTest(unittest.TestCase):
    """#2: what a Yes/Send card does is never worded by Qwen."""

    def test_confirm_and_handoff_skip_qwen(self):
        post = mock.Mock(side_effect=AssertionError("Qwen must not be asked"))
        for outcome in ("confirm", "handoff"):
            r = {"intent": "jellyfin", "outcome": outcome, "values": {"power": "off", "session": "assist"}}
            self.assertTrue(reply.write(r, [], True, post=post))
        post.assert_not_called()

    def test_numbers_match_whole(self):
        self.assertFalse(reply.faithful("Hall is at 50% now.", {"outcome": "ok", "values": {"level": 5}}))
        self.assertTrue(reply.faithful("Hall is at 5% now.", {"outcome": "ok", "values": {"level": 5}}))


class LearnLogPruneTest(unittest.TestCase):
    """#3: the size and age limits run in production; a Laya outage is not logged."""

    def test_startup_prunes_old_rows(self):
        with tempfile.TemporaryDirectory() as d:
            db = sqlite3.connect(pathlib.Path(d) / "learn.db")
            db.execute("CREATE TABLE log (id INTEGER PRIMARY KEY, at REAL, text TEXT, intent TEXT,"
                       " confidence REAL, kind TEXT, note TEXT)")
            db.execute("INSERT INTO log (at, text, intent, confidence, kind) VALUES (0, 'old', 'other', 0.1, 'handoff')")
            db.commit()
            db.close()
            client(Fakes(), d)
            n = sqlite3.connect(pathlib.Path(d) / "learn.db").execute("SELECT COUNT(*) FROM log").fetchone()[0]
            self.assertEqual(n, 0)

    def test_laya_down_is_not_logged(self):
        with tempfile.TemporaryDirectory() as d:
            r = client(Fakes(decision=SAFE), d).post("/api/chat", json={"text": "hello there"}, headers=H)
            self.assertEqual(r.status_code, 200)
            self.assertIsNotNone(r.json()["card"])  # still offered to Claude
            n = sqlite3.connect(pathlib.Path(d) / "learn.db").execute("SELECT COUNT(*) FROM log").fetchone()[0]
            self.assertEqual(n, 0)


class HostOriginTest(unittest.TestCase):
    """#4: a DNS-rebinding page (foreign Host) or a cross-site POST (foreign Origin) is refused."""

    def test_foreign_host_refused(self):
        with tempfile.TemporaryDirectory() as d:
            c = client(Fakes(), d)
            self.assertEqual(c.get("/", headers={**H, "Host": "evil.example.com"}).status_code, 403)
            for ok in ("pc", "pc:8080", "pc.tailnet.ts.net",
                       "100.64.0.1:8080", "127.0.0.1:8800", "localhost"):
                self.assertEqual(c.get("/api/state", headers={**H, "Host": ok}).status_code, 200, ok)

    def test_foreign_origin_post_refused(self):
        with tempfile.TemporaryDirectory() as d:
            c = client(Fakes(), d)
            h = {**H, "Host": "pc", "Origin": "http://evil.example.com"}
            self.assertEqual(c.post("/api/new", headers=h).status_code, 403)
            h["Origin"] = "http://pc"
            self.assertEqual(c.post("/api/new", headers=h).status_code, 200)


class UnitHardeningTest(unittest.TestCase):
    """#5: read-only root, limits and a health check that restarts a hung app."""

    def test_app_units_hardened(self):
        for name in ("app.container", "app-test.container"):
            c = unit(name)["Container"]
            self.assertEqual(c["ReadOnly"], "true", name)
            self.assertEqual(c["Tmpfs"], "/tmp", name)
            self.assertIn("PidsLimit", c, name)
            self.assertIn("Memory", c, name)
            self.assertIn("HealthCmd", c, name)
            self.assertEqual(c["HealthOnFailure"], "kill", name)


class QwenToggleRollbackTest(unittest.TestCase):
    """#6: if Qwen fails to start, Superwhisper is loaded again so dictation keeps working."""

    def test_failed_start_reloads_whisper(self):
        f = Fakes()
        real = f.bridge
        f.bridge = lambda a, args: {"ok": False, "data": None, "error": "timeout"} if a == "qwen.start" else real(a, args)
        with tempfile.TemporaryDirectory() as d:
            c = client(f, d)
            card = c.post("/api/qwen", json={"on": True}, headers=H).json()["card"]
            r = c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H).json()
        self.assertIn("didn't work", r["reply"])
        self.assertEqual([c[0] for c in f.calls if c[0] != "qwen.status"][-1], "whisper.load")


class CameraNotReadyTest(unittest.TestCase):
    """Raised from minor: a camera request must not answer 'Done.' when nothing happened."""

    def test_camera_without_a_picture_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            r = client(Fakes(decision=Decision("camera", "none", "simple", 0.9)), d).post(
                "/api/chat", json={"text": "show me the living room"}, headers=H).json()
        self.assertNotIn("Done", r["reply"])
        self.assertIn("camera", r["reply"].lower())


if __name__ == "__main__":
    unittest.main()
