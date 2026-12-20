"""Camera in chat: a snapshot thumbnail that opens full size; a live view that plays on tap and stops itself."""
import base64
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core import laya  # noqa: E402
from test_review_fixes import H, Fakes, client  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0fake"


class CamFakes(Fakes):
    snap_ok = True
    answer = laya.Decided({"tool": "other"}, {"tool": 0.0})

    def decide(self, state):
        return self.answer

    def bridge(self, action, args):
        if action == "cam.snap":
            self.calls.append((action, args))
            return {"ok": True, "data": {"jpeg": base64.b64encode(JPEG).decode()}, "error": None} if self.snap_ok \
                else {"ok": False, "data": None, "error": "camera busy"}
        if action == "cam.frame":
            self.calls.append((action, args))
            return {"ok": True, "data": {"jpeg": base64.b64encode(JPEG).decode()}, "error": None}
        return super().bridge(action, args)


class DeadCamFakes(CamFakes):
    def bridge(self, action, args):
        if action == "cam.frame":
            self.calls.append((action, args))
            return {"ok": False, "data": None, "error": "not live"}
        return super().bridge(action, args)


class CameraChatTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.f = CamFakes()
        self.c = client(self.f, self.d.name, live_seconds=0.3, frame_every=0.05)

    def tearDown(self):
        self.d.cleanup()

    def chat(self, text, **v):
        self.f.answer = laya.Decided(v, {k: 0.95 for k in v})
        self.f.calls.clear()
        return self.c.post("/api/chat", json={"text": text}, headers=H).json()

    def acting(self):
        return [c for c in self.f.calls if not c[0].endswith(".status")]

    def test_snapshot_reply_has_a_picture_only_the_owner_can_open(self):
        r = self.chat("show me the hall", tool="camera", camera="snapshot")
        self.assertEqual(self.acting(), [("cam.snap", {})])
        self.assertEqual(r["image"]["kind"], "snapshot")
        got = self.c.get(r["image"]["src"], headers=H)
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.headers["content-type"], "image/jpeg")
        self.assertEqual(got.content, JPEG)
        self.assertEqual(self.c.get(r["image"]["src"]).status_code, 403)

    def test_live_reply_is_a_poster_with_the_stream_behind_it(self):
        r = self.chat("show me live view", tool="camera", camera="live")
        self.assertEqual(self.acting(), [("cam.snap", {})])  # nothing streams until it is tapped
        self.assertEqual(r["image"]["kind"], "live")
        self.assertEqual(r["image"]["live"], "/api/camera/live")
        self.assertEqual(self.c.get(r["image"]["src"], headers=H).content, JPEG)

    def test_failed_snapshot_says_so_without_a_picture(self):
        self.f.snap_ok = False
        r = self.chat("show me the hall", tool="camera", camera="snapshot")
        self.assertNotIn("image", r)
        self.assertIn("camera busy", r["reply"])

    def test_unknown_picture_is_404(self):
        self.assertEqual(self.c.get("/api/camera/shot/" + "0" * 32, headers=H).status_code, 404)

    def test_camera_never_touches_lights_thermostat_or_door(self):
        self.chat("show me the hall", tool="camera", camera="snapshot")
        self.chat("live view", tool="camera", camera="live")
        self.c.get("/api/camera/live", headers=H)
        self.assertTrue(all(a.startswith("cam.") for a, _ in self.acting()), self.acting())


class LiveStreamTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.f = CamFakes()
        self.c = client(self.f, self.d.name, live_seconds=0.3, frame_every=0.05)

    def tearDown(self):
        self.d.cleanup()

    def test_stream_plays_frames_then_stops_itself_and_the_camera(self):
        r = self.c.get("/api/camera/live", headers=H)
        self.assertTrue(r.headers["content-type"].startswith("multipart/x-mixed-replace"))
        self.assertGreaterEqual(r.content.count(JPEG), 2)
        actions = [a for a, _ in self.f.calls]
        self.assertEqual(actions[0], "cam.live_on")
        self.assertEqual(actions[-1], "cam.live_off")

    def test_viewer_leaving_turns_the_camera_off_at_once(self):
        """A real server: a viewer who drops the connection cancels the stream; the camera must still go off."""
        import socket
        import threading
        import time as t
        import httpx
        import uvicorn
        from app import main
        f = CamFakes()
        app = main.create_app(owner=H["Tailscale-User-Login"], bridge=f.bridge, decide=f.decide,
                              log_path=pathlib.Path(self.d.name) / "l.db", live_seconds=20, frame_every=0.05)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            t.sleep(0.05)
        try:
            with httpx.stream("GET", f"http://127.0.0.1:{port}/api/camera/live", headers=H, timeout=5) as r:
                next(r.iter_bytes())  # one frame, then leave
            end = t.monotonic() + 2
            while "cam.live_off" not in [a for a, _ in f.calls] and t.monotonic() < end:
                t.sleep(0.05)
            self.assertIn("cam.live_off", [a for a, _ in f.calls])
        finally:
            server.should_exit = True

    def test_a_stream_that_gets_no_frames_restarts_the_camera_then_ends(self):
        f = DeadCamFakes()
        c = client(f, self.d.name, live_seconds=30, frame_every=0.01)
        r = c.get("/api/camera/live", headers=H)
        actions = [a for a, _ in f.calls]
        self.assertGreaterEqual(actions.count("cam.live_on"), 2)  # tried to bring it back
        self.assertEqual(actions[-1], "cam.live_off")
        self.assertNotIn(b"--frame", r.content)

    def test_old_picture_is_not_kept_by_the_phone(self):
        f = CamFakes()
        f.answer = laya.Decided({"tool": "camera", "camera": "snapshot"}, {"tool": 0.95, "camera": 0.95})
        c = client(f, self.d.name)
        src = c.post("/api/chat", json={"text": "show me the hall"}, headers=H).json()["image"]["src"]
        self.assertEqual(c.get(src, headers=H).headers["cache-control"], "no-store")

    def test_stream_is_owner_only(self):
        self.assertEqual(self.c.get("/api/camera/live").status_code, 403)
        self.assertNotIn("cam.live_on", [a for a, _ in self.f.calls])


if __name__ == "__main__":
    unittest.main()
