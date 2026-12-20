"""Qwen reply server: GPU container, loopback only, never started at boot, pinned image, read-only model."""
import configparser
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def unit():
    c = configparser.ConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    c.read(ROOT / "qwen" / "qwen.container")
    return c


class QwenUnitTest(unittest.TestCase):
    def test_container(self):
        c = unit()["Container"]
        self.assertEqual(c["PublishPort"], "127.0.0.1:8792:8080")
        self.assertIn("@sha256:", c["Image"])
        self.assertEqual(c["AddDevice"], "nvidia.com/gpu=all")
        self.assertTrue(c["Volume"].endswith(":/models:ro"))
        self.assertEqual(c["NoNewPrivileges"], "true")
        self.assertEqual(c["DropCapability"], "all")
        self.assertIn("--jinja", c["Exec"])
        self.assertIn("Qwen3-1.7B-Q8_0.gguf", c["Exec"])

    def test_not_started_at_boot(self):
        self.assertFalse(unit().has_section("Install"))

    def test_installer_checks_model_checksum(self):
        text = (ROOT / "install-qwen.sh").read_text()
        self.assertIn("061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a", text)
        self.assertIn("sha256sum", text)
