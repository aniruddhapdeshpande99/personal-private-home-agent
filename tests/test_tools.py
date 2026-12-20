"""Chat tools: one registry; Laya's questions, risk and bridge actions all come from it."""
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bridge"))

import bridge  # noqa: E402
from app.core import templates, tools  # noqa: E402


class RegistryTest(unittest.TestCase):
    def test_bulbs_match_the_bridge(self):
        self.assertEqual(sorted(tools.BULBS.values()), sorted(bridge.BULBS))
        self.assertEqual(len(tools.BULBS), 9)

    def test_targets(self):
        self.assertEqual(tools.TARGETS, tuple(tools.BULBS) + ("hall", "bedroom", "all", "none"))
        self.assertEqual(tools.target_name("dining"), "Dining Light")
        self.assertEqual(tools.target_name("bedroom"), "bedroom")

    def test_every_tool_has_risk_and_a_real_bridge_action(self):
        for name, t in tools.TOOLS.items():
            self.assertIn(t.risk, ("run", "confirm", "send", "refuse"), name)
            if t.bridge:
                self.assertIn(t.bridge, bridge.ACTIONS, name)

    def test_every_tool_has_three_wordings(self):
        for name, t in tools.TOOLS.items():
            outcomes = {"run": ["ok"], "confirm": ["confirm", "ok"], "refuse": ["refused"], "send": []}[t.risk]
            for outcome in outcomes:
                self.assertEqual(len(templates.TEMPLATES.get((name, outcome), [])), 3, (name, outcome))

    def test_refuse_and_confirm_lists_are_exact(self):
        by = lambda risk: {k for k, t in tools.TOOLS.items() if t.risk == risk}
        self.assertEqual(by("refuse"), {"lock_control", "pc_power", "remote_control"})
        self.assertEqual(by("confirm"), {"save_preset", "set_thermostat", "jellyfin"})

    def test_presets_are_not_a_laya_choice(self):
        self.assertNotIn("apply_preset", tools.questions()["tool"]["criteria"])
        self.assertIn("apply_preset", tools.TOOLS)


class QuestionsTest(unittest.TestCase):
    def test_questions_cover_every_choice(self):
        q = tools.questions()
        self.assertEqual(set(q), {"tool", "target", "power", "color", "white", "change", "mode", "fan", "camera", "effort"})
        for name, spec in q.items():
            self.assertEqual(spec["type"], "choice", name)
            self.assertTrue(spec["instructions"], name)
            self.assertLessEqual(len(spec["criteria"]), 32, name)
            if name not in ("tool", "effort"):
                self.assertIn("none", spec["criteria"], name)
        self.assertEqual(tuple(q["target"]["criteria"]), tools.TARGETS)
        self.assertEqual(set(q["tool"]["criteria"]), set(tools.TOOLS) - {"apply_preset"})

    def test_colours_and_whites_are_bridge_values(self):
        q = tools.questions()
        self.assertEqual(set(q["color"]["criteria"]) - {"none"}, set(bridge.HEX))
        self.assertEqual(tools.WHITE_K, {"warm": 2700, "neutral": 4000, "cool": 6500})


class DepsTest(unittest.TestCase):
    def test_langgraph_imports(self):
        out = subprocess.run([sys.executable, "-c", "import langgraph.graph, sys; print('torch' in sys.modules)"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-400:])
        self.assertEqual(out.stdout.strip(), "False")


class CameraQuestionTest(unittest.TestCase):
    def test_camera_question(self):
        self.assertEqual(list(tools.questions()["camera"]["criteria"]), ["snapshot", "live", "none"])

