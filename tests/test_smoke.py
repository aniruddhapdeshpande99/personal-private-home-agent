"""smoke.sh covers every base-layer check and reports one PASS/FAIL line each."""
import pathlib
import unittest

SMOKE = (pathlib.Path(__file__).resolve().parent.parent / "smoke.sh").read_text()


class SmokeScriptTest(unittest.TestCase):
    def test_covers_every_check(self):
        for check in ("remote-control", "rescue-service", "tailscale-online", "serve-ports",
                      "no-funnel", "rescue-owner", "rescue-stranger", "login-days", "lights"):
            self.assertIn(f'check {check} ', SMOKE)

    def test_exits_nonzero_on_failure(self):
        self.assertIn('exit "$fail"', SMOKE)


if __name__ == "__main__":
    unittest.main()


class SmokeLayaTest(unittest.TestCase):
    def test_laya_checks(self):
        for check in ("laya", "laya-loopback-only"):
            self.assertIn(f"check {check} ", SMOKE)
