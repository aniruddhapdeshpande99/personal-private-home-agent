"""serve.sh publishes on the tailnet only: plain HTTP (no public certificate logs), never funnel."""
import pathlib
import unittest

SERVE = (pathlib.Path(__file__).resolve().parent.parent / "serve.sh").read_text()


class ServeScriptTest(unittest.TestCase):
    def test_no_public_certificates(self):
        self.assertNotIn("--https", SERVE)

    def test_rescue_and_jellyfin_on_tailnet_http(self):
        self.assertIn("tailscale serve --bg --http=8444 http://127.0.0.1:8781", SERVE)
        self.assertIn("tailscale serve --bg --http=8096 http://127.0.0.1:8096", SERVE)

    def test_never_funnel(self):
        self.assertNotIn("tailscale funnel --", SERVE)
        self.assertNotIn("funnel on", SERVE.replace("grep -qi 'funnel on'", ""))


if __name__ == "__main__":
    unittest.main()
