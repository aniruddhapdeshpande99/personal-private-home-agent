"""Laya image: device choice, server environment, refuses to start without the model, non-root uv-locked image."""
import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "laya"))
import entrypoint  # noqa: E402


class EntrypointTest(unittest.TestCase):
    def test_pick_device(self):
        self.assertEqual(entrypoint.pick_device(True), "cuda")
        self.assertEqual(entrypoint.pick_device(False), "cpu")

    def test_entrypoint_serves_the_mounted_link(self):
        """A model swap is: point laya/current at the new folder, restart. No image rebuild."""
        self.assertEqual(entrypoint.MODEL_DIR, "/models/home")

    def test_env(self):
        e = entrypoint.env("/models/home-v3", "cuda")
        self.assertEqual(e["LAYA_DEVICE"], "cuda")
        self.assertEqual(json.loads(e["LAYA_EXTRA_MODELS"]), {"home": "/models/home-v3"})
        self.assertEqual(e["LAYA_DEFAULT_MODEL"], "home")
        self.assertEqual(e["LAYA_MODELS"], "home")
        self.assertEqual((e["LAYA_PRELOAD"], e["LAYA_HOST"], e["LAYA_PORT"], e["HF_HUB_OFFLINE"]),
                         ("1", "0.0.0.0", "8000", "1"))

    def test_refuses_without_model(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertNotEqual(entrypoint.main(d, cuda_ok=lambda: False, run=lambda *a: 0), 0)


class ContainerfileTest(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "laya" / "Containerfile").read_text()

    def test_base_and_lock(self):
        self.assertIn("FROM docker.io/library/python:3.12-slim@sha256:", self.text)
        self.assertIn("uv sync --locked", self.text)

    def test_non_root(self):
        users = [l.split()[1] for l in self.text.splitlines() if l.startswith("USER ")]
        self.assertTrue(users and users[-1] not in ("root", "0"), users)


if __name__ == "__main__":
    unittest.main()


class ReviewFixesImageTest(unittest.TestCase):
    def test_unreadable_model_refused(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            m = pathlib.Path(d) / "model.safetensors"
            m.write_bytes(b"x")
            os.chmod(m, 0)
            if os.access(m, os.R_OK):
                self.skipTest("running as root")
            self.assertNotEqual(entrypoint.main(d, cuda_ok=lambda: True, run=lambda *a: 0), 0)

    def test_require_cuda_fails_without_gpu(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "model.safetensors").write_bytes(b"x")
            os.environ["LAYA_REQUIRE_CUDA"] = "1"
            try:
                self.assertEqual(entrypoint.main(d, cuda_ok=lambda: False, run=lambda *a: 0), 3)
            finally:
                del os.environ["LAYA_REQUIRE_CUDA"]

    def test_pinned_and_locked(self):
        text = (ROOT / "laya" / "Containerfile").read_text()
        self.assertIn("uv sync --locked", text)
        froms = [l for l in text.splitlines() if l.startswith(("FROM ", "COPY --from="))]
        self.assertTrue(froms and all("@sha256:" in l for l in froms), froms)
