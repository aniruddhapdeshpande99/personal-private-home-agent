"""The pre-commit privacy check: personal or identifying details never reach a commit."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import privacy_check  # noqa: E402

# Bad samples are built from pieces so this file never trips the check itself.
J = "".join


def rules(text, words=()):
    return [rule for _, rule in privacy_check.find(text, words)]


class FindsPersonalDetails(unittest.TestCase):
    def test_real_tailnet_name(self):
        self.assertEqual(rules(J(["https://pc.tail", "8a3f21", ".ts.net"])), ["tailnet name"])

    def test_tailscale_address(self):
        self.assertEqual(rules(J(["100.", "101.7.9"])), ["tailscale ip"])

    def test_lan_address(self):
        self.assertEqual(rules(J(["192.", "168.1.20"])), ["lan ip"])

    def test_mac_address(self):
        self.assertEqual(rules(J(["a4:83:", "e7:12:", "9b:0c"])), ["mac address"])

    def test_personal_email(self):
        self.assertEqual(rules(J(["someone", "@", "gmail.com"])), ["email"])

    def test_home_path(self):
        self.assertEqual(rules(J(["/home/", "alice/Work/x"])), ["home path"])

    def test_device_serial_path(self):
        self.assertEqual(rules(J(["/dev/v4l/by-id/", "usb-Cam_X1_ABC123-video-index0"])), ["device id path"])

    def test_keys(self):
        for key in (J(["sk-", "ant-", "api03-abcdefghijklmnop"]), J(["tsk", "ey-auth-abcdef123456"]),
                    J(["gh", "p_abcdefghijklmnopqrstuvwxyz0123456789"]), J(["-----BEGIN ", "OPENSSH PRIVATE KEY-----"])):
            self.assertEqual(rules(key), ["secret key"], key)

    def test_private_word_list(self):
        self.assertEqual(rules("dinner at the Lighthouse Cafe", words=["lighthouse cafe"]), ["private word"])

    def test_line_numbers(self):
        self.assertEqual(privacy_check.find(J(["ok\nmail ", "x@", "gmail.com"]), ()), [(2, "email")])


class AllowsPlaceholders(unittest.TestCase):
    def test_placeholders_pass(self):
        for text in ("http://pc:8444", "https://pc.tailnet.ts.net", "100.64.0.0/10", "100.64.0.1:8080",
                     "127.0.0.1:8800", "owner@example.com", "noreply@anthropic.com", "backup@svengali.invalid",
                     "/dev/v4l/by-id/usb-<your-camera>-video-index0", "~/Work", "%h/.config/app.json",
                     "Python 3.12.7", "sha256:0123456789abcdef"):
            self.assertEqual(rules(text), [], text)


class RepoIsClean(unittest.TestCase):
    def test_every_tracked_file_passes(self):
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        found = privacy_check.scan(ROOT, files, words=privacy_check.private_words(ROOT))
        self.assertEqual(found, [], found[:5])


if __name__ == "__main__":
    unittest.main()
