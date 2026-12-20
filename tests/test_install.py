"""The Rescue service restarts forever and its server only listens locally."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class RescueInstallTest(unittest.TestCase):
    def test_unit_binds_local_and_restarts(self):
        unit = (ROOT / "rescue" / "rescue.service").read_text()
        self.assertIn("Restart=always", unit)
        self.assertIn("%h/.local/share/svengali-remote/rescue.py", unit)
        main = (ROOT / "rescue" / "rescue.py").read_text().split("def main")[1]
        self.assertRegex(main, re.compile(r'make_server\(app, "127\.0\.0\.1"'))


if __name__ == "__main__":
    unittest.main()


class NoPersonalDetailsTest(unittest.TestCase):
    def test_installer_has_no_hard_coded_login(self):
        self.assertNotIn("@", (ROOT / "install-rescue.sh").read_text().split("tailscale status")[0])
