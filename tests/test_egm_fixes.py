"""Part 2 lite egm review fixes: each test failed before its fix."""
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bridge"))

import bridge  # noqa: E402
from test_app_units import unit  # noqa: E402
from test_bridge import FakeRunner  # noqa: E402
from test_review_fixes import H, Fakes, client  # noqa: E402


class QwenToggleCardTest(unittest.TestCase):
    """Spec: the Qwen/Superwhisper toggle is confirm-first; nothing changes until Yes."""

    def test_toggle_asks_then_runs_on_yes(self):
        f = Fakes()
        with tempfile.TemporaryDirectory() as d:
            c = client(f, d)
            r = c.post("/api/qwen", json={"on": True}, headers=H).json()
            self.assertEqual([x for x in f.calls if not x[0].endswith(".status")], [])
            card = r["card"]
            self.assertTrue(card and card["id"])
            c.post("/api/confirm", json={"id": card["id"], "yes": True}, headers=H)
        self.assertEqual([x[0] for x in f.calls if not x[0].endswith(".status")], ["whisper.unload", "qwen.start"])


class PresetActionTest(unittest.TestCase):
    """Spec: the bridge can apply a lights preset by name (apply only)."""

    def test_apply_preset_argv(self):
        r = FakeRunner()
        res = bridge.run("lights.preset", {"name": "T time"}, runner=r)
        self.assertTrue(res["ok"], res)
        self.assertEqual(r.calls[0][0], ["lights", "--json", "preset", "apply", "T time"])

    def test_bad_names_rejected(self):
        for name in ("", "-rf", "a" * 41, "x;y", None, 5):
            r = FakeRunner()
            self.assertFalse(bridge.run("lights.preset", {"name": name}, runner=r)["ok"], name)
            self.assertEqual(r.calls, [], name)


class HandoffTimeoutTest(unittest.TestCase):
    """A hand-off can take up to 4 x 60 s in the bridge; the app must not give up first."""

    def test_app_waits_longer_than_bridge(self):
        from app import main
        self.assertGreaterEqual(main.timeout_for("claude.handoff"), 4 * bridge.TIMEOUT)


class HealthzTest(unittest.TestCase):
    """The health check must not wait behind busy request threads."""

    def test_healthz_is_open_and_async(self):
        with tempfile.TemporaryDirectory() as d:
            r = client(Fakes(), d).get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertIn("async def healthz", (ROOT / "app" / "main.py").read_text())
        for name in ("app.container", "app-test.container"):
            self.assertIn("/healthz", unit(name)["Container"]["HealthCmd"], name)


class DeployRollbackTest(unittest.TestCase):
    """A bad promote rolls back to the previous live image."""

    def test_live_keeps_prev_and_rolls_back(self):
        text = (ROOT / "deploy.sh").read_text()
        self.assertIn("podman tag localhost/app:live localhost/app:prev", text)
        self.assertIn("podman tag localhost/app:prev localhost/app:live", text)
        self.assertIn("/healthz", text)

    def test_rollback_runs(self):
        """Run deploy.sh live with fake podman/systemctl/curl where the new image never answers."""
        with tempfile.TemporaryDirectory() as d:
            b = pathlib.Path(d)
            log = b / "log"
            for tool, body in (("podman", 'echo "podman $*" >> "$LOG"'), ("systemctl", 'echo "systemctl $*" >> "$LOG"'),
                               ("curl", 'exit 7'), ("sleep", 'exit 0')):
                (b / tool).write_text(f"#!/bin/sh\n{body}\n")
                (b / tool).chmod(0o755)
            p = subprocess.run([str(ROOT / "deploy.sh"), "live"], capture_output=True, text=True,
                               env={"PATH": f"{d}:/usr/bin:/bin", "LOG": str(log)})
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("podman tag localhost/app:prev localhost/app:live", log.read_text())


class BridgeRuntimeDirTest(unittest.TestCase):
    """The socket directory exists before the app container mounts it, even at boot."""

    def test_unit_creates_and_keeps_directory(self):
        s = unit_text = (ROOT / "bridge" / "bridge.service").read_text()
        self.assertIn("RuntimeDirectory=svengali-bridge\n", s)
        self.assertIn("RuntimeDirectoryMode=0700\n", unit_text)
        self.assertIn("RuntimeDirectoryPreserve=yes\n", s)


class SmokeTestCopyTest(unittest.TestCase):
    def test_smoke_checks_test_copy(self):
        smoke = (ROOT / "smoke.sh").read_text()
        self.assertIn("check app-test-owner ", smoke)
        self.assertIn("check app-test-stranger ", smoke)


if __name__ == "__main__":
    unittest.main()
