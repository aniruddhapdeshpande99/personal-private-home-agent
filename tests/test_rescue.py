"""Rescue page: owner-only, token-guarded actions, Claude re-login through a pty."""
import http.client
import json
import os
import pathlib
import re
import sys
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "rescue"))
import rescue  # noqa: E402

OWNER = "owner@example.com"
FAKE = str(ROOT / "tests" / "fake_claude.py")


class RescueTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.calls = []
        creds = pathlib.Path(self.tmp.name) / "credentials.json"
        creds.write_text(json.dumps({"claudeAiOauth": {
            "accessToken": "SECRET-ACCESS", "refreshToken": "SECRET-REFRESH",
            "expiresAt": 1797206731620, "refreshTokenExpiresAt": 1798159902379}}))
        self.app = rescue.App(
            owner=OWNER,
            claude_cmd=[sys.executable, FAKE],
            credentials=creds,
            systemctl=lambda *a: self.calls.append(a) or ("active", 0),
        )
        self.server = rescue.make_server(self.app, "127.0.0.1", 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        os.environ["FAKE_CLAUDE_LOG"] = str(pathlib.Path(self.tmp.name) / "fake.log")

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.app.cancel_login()
        self.tmp.cleanup()

    def req(self, method, path, login=OWNER, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if login:
            h["Tailscale-User-Login"] = login
        if body is not None:
            h["Content-Type"] = "application/x-www-form-urlencoded"
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        return r.status, r.read().decode()

    def token(self):
        _, page = self.req("GET", "/")
        return re.search(r'name="t" value="([^"]+)"', page).group(1)

    def test_refuses_anyone_but_owner(self):
        self.assertEqual(self.req("GET", "/", login=None)[0], 403)
        self.assertEqual(self.req("GET", "/", login="family@example.com")[0], 403)

    def test_status_page_shows_state_without_secrets(self):
        status, page = self.req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("active", page)
        self.assertIn("2026-12-24", page)  # refresh-token expiry date shown
        self.assertNotIn("SECRET", page)

    def test_post_needs_page_token(self):
        self.assertEqual(self.req("POST", "/restart", body="t=wrong")[0], 403)
        self.assertEqual(self.calls, [])

    def test_restart_runs_only_the_rc_unit(self):
        status, _ = self.req("POST", "/restart", body="t=" + self.token())
        self.assertIn(status, (200, 303))
        actions = [c for c in self.calls if c[0] != "is-active"]
        self.assertEqual(actions, [("restart", "claude-rc.service")])

    def test_unknown_path_is_404(self):
        self.assertEqual(self.req("POST", "/reboot", body="t=" + self.token())[0], 404)

    def test_login_shows_link_then_accepts_code_and_restarts_rc(self):
        t = self.token()
        self.req("POST", "/login/start", body="t=" + t)
        deadline = time.time() + 5
        page = ""
        while time.time() < deadline and "oauth/authorize" not in page:
            page = self.req("GET", "/")[1]
            time.sleep(0.1)
        self.assertIn("https://claude.ai/oauth/authorize?code=true&amp;state=abc", page)
        self.req("POST", "/login/code", body="t=" + t + "&code=GOOD-CODE")
        deadline = time.time() + 5
        while time.time() < deadline and "Login successful" not in page:
            page = self.req("GET", "/")[1]
            time.sleep(0.1)
        self.assertIn("Login successful", page)
        self.assertNotIn("GOOD-CODE", page)  # the code is never echoed back
        self.assertIn(("restart", "claude-rc.service"), self.calls)

    def wait_for(self, text, seconds=5):
        deadline, page = time.time() + seconds, ""
        while time.time() < deadline and text not in page:
            page = self.req("GET", "/")[1]
            time.sleep(0.1)
        return page

    def test_code_whitespace_stripped(self):
        t = self.token()
        self.req("POST", "/login/start", body="t=" + t)
        self.wait_for("oauth/authorize")
        self.req("POST", "/login/code", body="t=" + t + "&code=%20GOOD-CODE%0A")
        self.assertIn("Login successful", self.wait_for("Login successful"))

    def test_double_start_keeps_one_login(self):
        t = self.token()
        self.req("POST", "/login/start", body="t=" + t)
        self.req("POST", "/login/start", body="t=" + t)
        self.assertEqual(self.app.login_count(), 1)

    def test_extract_link_strips_terminal_escapes(self):
        raw = "visit:\n\x1b]8;;https://claude.ai/oauth/authorize?x=1&y=2\x07https://claude.ai/oauth/authorize?x=1&y=2\x1b]8;;\x07\n"
        self.assertEqual(rescue.extract_link(raw), "https://claude.ai/oauth/authorize?x=1&y=2")



class RescueDegradedTest(unittest.TestCase):
    """The page must still render when Claude or its credentials misbehave."""

    def page_with(self, **kw):
        args = dict(owner=OWNER, claude_cmd=[sys.executable, FAKE],
                    credentials="/nonexistent/creds.json", systemctl=lambda *a: ("active", 0))
        args.update(kw)
        app = rescue.App(**args)
        server = rescue.make_server(app, "127.0.0.1", 0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
            c.request("GET", "/", headers={"Tailscale-User-Login": OWNER})
            r = c.getresponse()
            return r.status, r.read().decode()
        finally:
            server.shutdown()
            server.server_close()

    def test_missing_credentials_still_renders(self):
        status, page = self.page_with()
        self.assertEqual(status, 200)
        self.assertIn("until ?", page)

    def test_auth_status_junk_is_unknown(self):
        status, page = self.page_with(claude_cmd=["/bin/echo"])
        self.assertEqual(status, 200)
        self.assertIn("unknown", page)


if __name__ == "__main__":
    unittest.main()


class RescueExpiryWarningTest(unittest.TestCase):
    """Within 7 days of the login's end date the page tells the owner to log in again."""

    def page_for(self, days_left):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        creds = pathlib.Path(tmp.name) / "credentials.json"
        end = (time.time() + days_left * 86400) * 1000
        creds.write_text(json.dumps({"claudeAiOauth": {"expiresAt": end, "refreshTokenExpiresAt": end}}))
        app = rescue.App(owner=OWNER, claude_cmd=[sys.executable, FAKE], credentials=creds,
                         systemctl=lambda *a: ("active", 0))
        return app.page()

    def test_warns_when_login_ends_soon(self):
        self.assertIn("Log Claude in again soon", self.page_for(3))

    def test_no_warning_when_far_off(self):
        self.assertNotIn("Log Claude in again soon", self.page_for(20))
