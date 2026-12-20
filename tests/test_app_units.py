"""App container and units: loopback only, owner config read-only, bridge socket, pinned and locked image; UAT copy."""
import configparser
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def unit(name):
    c = configparser.ConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    c.read(ROOT / "app" / "quadlet" / name)
    return c


class AppUnitsTest(unittest.TestCase):
    def test_live_and_test_copies(self):
        for name, port, tag, data in (("app.container", "8800", "live", "app"), ("app-test.container", "8801", "test", "app-test")):
            c = unit(name)["Container"]
            self.assertEqual(c["Image"], f"localhost/app:{tag}", name)
            self.assertIn(f"APP_PORT={port}", c["Environment"].split(), name)
            self.assertEqual(c["Network"], "host", name)
            vols = [l.split("=", 1)[1] for l in (ROOT / "app" / "quadlet" / name).read_text().splitlines()
                    if l.startswith("Volume=")]
            self.assertIn("%t/svengali-bridge:/run/bridge", vols, name)
            self.assertIn("%h/.config/svengali-remote/app.json:/config/app.json:ro", vols, name)
            self.assertIn(f"%h/.local/share/svengali-remote/{data}:/data", vols, name)
            self.assertEqual(c["UserNS"], "keep-id:uid=10001,gid=10001", name)
            self.assertEqual(c["NoNewPrivileges"], "true", name)
            self.assertEqual(c["DropCapability"], "all", name)

    def test_server_binds_loopback_only(self):
        text = (ROOT / "app" / "Containerfile").read_text()
        self.assertIn("--host 127.0.0.1", text)
        self.assertIn("uv sync --locked", text)
        self.assertTrue(all("@sha256:" in l for l in text.splitlines() if l.startswith(("FROM ", "COPY --from="))))
        self.assertIn("USER", text)

    def test_serve_maps_live_and_test(self):
        serve = (ROOT / "serve.sh").read_text()
        self.assertIn("tailscale serve --bg --http=80 http://127.0.0.1:8800", serve)
        self.assertIn("tailscale serve --bg --http=8080 http://127.0.0.1:8801", serve)

    def test_smoke_checks_app(self):
        smoke = (ROOT / "smoke.sh").read_text()
        for name in ("app-owner", "app-stranger", "app-loopback-only", "bridge"):
            self.assertIn(f"check {name} ", smoke)
        self.assertIn('[\\"80\\",\\"8080\\",\\"8096\\",\\"8444\\"]', smoke)

    def test_deploy_script(self):
        text = (ROOT / "deploy.sh").read_text()
        self.assertIn("git archive", text)
        self.assertIn("localhost/app:test", text)
        self.assertIn("podman tag localhost/app:test localhost/app:live", text)
        self.assertIn("systemctl --user restart app-test", text)
        self.assertIn("systemctl --user restart app", text)
