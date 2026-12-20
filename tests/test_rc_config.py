"""Checks on the Remote Control settings and unit: the lockout guards must be there."""
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "rc" / "rc-settings.json"
UNIT = ROOT / "rc" / "claude-rc.service"

# Anything that could leave the owner locked out, or open the PC publicly.
MUST_DENY = [
    "Bash(reboot:*)", "Bash(shutdown:*)", "Bash(poweroff:*)",
    "Bash(systemctl reboot:*)", "Bash(systemctl poweroff:*)", "Bash(systemctl suspend:*)",
    "Bash(tailscale down:*)", "Bash(tailscale logout:*)", "Bash(tailscale funnel:*)",
    "Bash(systemctl --user stop:*)", "Bash(systemctl stop:*)",
    "Bash(nmcli:*)", "Bash(pacman:*)", "Bash(yay:*)", "Bash(omarchy update:*)",
    "Bash(sudo:*)", "Bash(ufw:*)", "Bash(lights-sentinel:*)",
    "Bash(git push --force:*)", "Bash(git push -f:*)",
    "Bash(sh)", "Bash(bash)",
    "Edit(~/.config/svengali-remote/**)", "Write(~/.config/svengali-remote/**)",
    "Edit(~/.local/share/svengali-remote/**)", "Write(~/.local/share/svengali-remote/**)",
    "Bash(echo SVENGALI-DENY-CANARY:*)",
]
MUST_ALLOW = ["Bash(lights:*)", "Bash(jf status:*)", "Bash(git status:*)"]
NEVER_ALLOW_PREFIXES = ("Bash(git push", "Bash(sudo", "Bash(rm", "Bash(tailscale up", "Bash(curl")


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.perms = json.loads(SETTINGS.read_text())["permissions"]

    def test_lockout_guards_denied(self):
        missing = [r for r in MUST_DENY if r not in self.perms["deny"]]
        self.assertEqual(missing, [])

    def test_routine_commands_preapproved(self):
        self.assertEqual([r for r in MUST_ALLOW if r not in self.perms["allow"]], [])

    def test_nothing_risky_preapproved(self):
        risky = [r for r in self.perms["allow"] if r.startswith(NEVER_ALLOW_PREFIXES)]
        self.assertEqual(risky, [])

    def test_mode_asks(self):
        self.assertEqual(self.perms["defaultMode"], "default")


class UnitTest(unittest.TestCase):
    def setUp(self):
        self.text = UNIT.read_text()

    def test_restarts_forever(self):
        self.assertIn("Restart=always", self.text)

    def test_runs_in_work_with_readonly_settings(self):
        self.assertIn("WorkingDirectory=%h/Work", self.text)
        self.assertIn("--settings %h/.config/svengali-remote/rc-settings.json", self.text)
        self.assertIn("--permission-mode default", self.text)


if __name__ == "__main__":
    unittest.main()


class RcInstructionsUrlTest(unittest.TestCase):
    """rc/CLAUDE.md must point at the tailnet-HTTP addresses serve.sh publishes."""

    def test_urls_match_serve(self):
        text = (ROOT / "rc" / "CLAUDE.md").read_text()
        self.assertNotIn("https://", text)
        self.assertIn("http://<pc>:8444", text)
        self.assertIn("http://<pc>:8096", text)

    def test_installer_fills_in_the_hostname(self):
        script = (ROOT / "install-rc.sh").read_text()
        self.assertIn('sed "s/<pc>/$host/g"', script)  # the real name is never in the repo
