"""Laya Quadlet units: loopback only, read-only model, GPU on the main unit, processor backup takes over."""
import configparser
import pathlib
import unittest

Q = pathlib.Path(__file__).resolve().parent.parent / "laya" / "quadlet"


def unit(name):
    c = configparser.ConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    c.read(Q / name)
    return c


class LayaUnitsTest(unittest.TestCase):
    def setUp(self):
        self.main, self.cpu = unit("laya.container"), unit("laya-cpu.container")

    def test_loopback_port_both(self):
        for u in (self.main, self.cpu):
            self.assertEqual(u["Container"]["PublishPort"], "127.0.0.1:8790:8000")

    def test_model_read_only(self):
        for u in (self.main, self.cpu):
            self.assertEqual(u["Container"]["Volume"], "%h/.local/share/svengali-remote/laya/current:/models/home:ro")

    def test_gpu_only_on_main(self):
        self.assertEqual(self.main["Container"].get("AddDevice"), "nvidia.com/gpu=all")
        self.assertIsNone(self.cpu["Container"].get("AddDevice"))

    def test_backup_takes_over(self):
        self.assertEqual(self.main["Unit"]["OnFailure"], "laya-cpu.service")
        self.assertEqual(self.cpu["Unit"]["Conflicts"], "laya.service")

    def test_restart_and_install(self):
        for u in (self.main, self.cpu):
            self.assertEqual(u["Service"]["Restart"], "always")
        self.assertEqual(self.main["Install"]["WantedBy"], "default.target")
        self.assertFalse(self.cpu.has_section("Install"))


if __name__ == "__main__":
    unittest.main()


class ModelPermissionsTest(unittest.TestCase):
    """The container's non-root user must be able to read the model (it is not a secret)."""

    def test_build_makes_model_world_readable(self):
        text = (Q.parent / "training" / "build.sh").read_text()
        self.assertIn("chmod -R a+rX,a-w", text)

    def test_installer_refuses_unreadable_model(self):
        self.assertIn("! -perm -o=r", (Q.parent.parent / "install-laya.sh").read_text())


class GpuMissingTest(unittest.TestCase):
    """A missing GPU device (podman exit 126) must not be retried, or each retry stops the backup (Conflicts)."""

    def test_no_restart_on_missing_device(self):
        self.assertIn("126", unit("laya.container")["Service"]["RestartPreventExitStatus"].split())


class NoNetworkWaitTest(unittest.TestCase):
    """Laya is loopback-only; Podman's wait-for-network-online times out (90 s) on this PC and delays the backup."""

    def test_no_network_online_wait(self):
        for name in ("laya.container", "laya-cpu.container"):
            self.assertEqual(unit(name)["Quadlet"]["DefaultDependencies"], "false", name)


class HandBackTest(unittest.TestCase):
    """Starting the GPU unit must stop the backup and wait for it, or both race for port 8790."""

    def test_gpu_unit_waits_for_backup_to_stop(self):
        u = unit("laya.container")["Unit"]
        self.assertEqual(u["Conflicts"], "laya-cpu.service")
        self.assertEqual(u["After"], "laya-cpu.service")


class ReviewFixesUnitsTest(unittest.TestCase):
    def test_no_restart_loop_on_missing_model(self):
        self.assertEqual(unit("laya.container")["Service"]["RestartPreventExitStatus"], "2 126")
        self.assertEqual(unit("laya-cpu.container")["Service"]["RestartPreventExitStatus"], "2")

    def test_gpu_unit_requires_cuda(self):
        self.assertEqual(unit("laya.container")["Container"]["Environment"], "LAYA_REQUIRE_CUDA=1")


class InstallOrderTest(unittest.TestCase):
    """A plain restart counts as a failure, starts the backup, and the backup cancels the GPU start."""

    def test_installer_stops_both_then_starts_gpu(self):
        text = (pathlib.Path(__file__).resolve().parent.parent / "install-laya.sh").read_text()
        self.assertNotIn("restart laya", text)
        stop, reset, start = (text.index(s) for s in (
            "systemctl --user stop laya laya-cpu", "systemctl --user reset-failed laya laya-cpu", "systemctl --user start laya"))
        self.assertLess(stop, reset); self.assertLess(reset, start)

    def test_installer_exit_code_clean(self):
        # `status | head` under pipefail exits 141 (SIGPIPE) even on success.
        text = (pathlib.Path(__file__).resolve().parent.parent / "install-laya.sh").read_text()
        self.assertNotIn("| head", text)
