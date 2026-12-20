"""Laya home-v5 data: every row answers every question, every tool and bulb in three languages, follow-ups,
an exam that never leaks into training, the swap rule, and only two models kept on disk."""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "laya" / "training"))
sys.path.insert(0, str(ROOT))

from app.core import tools  # noqa: E402

SCHEMA = tools.questions()
LANGS = {"en", "hi", "hinglish"}
RANGE = re.compile(r"\d{2}\s*(?:-|–|to|se|से|and)\s*\d{2}")


def exam():
    return [json.loads(l) for l in (ROOT / "laya" / "training" / "cases.jsonl").read_text().splitlines() if l.strip()]


def now(text):
    return text.split("| now: ")[-1]


class RowsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import gen
        cls.gen, cls.rows = gen, gen.build_rows()

    def test_every_row_answers_every_question(self):
        for r in self.rows:
            self.assertEqual(set(r["expected"]), set(SCHEMA), r)
            for q, a in r["expected"].items():
                self.assertIn(a, SCHEMA[q]["criteria"], r)

    def test_deterministic(self):
        self.assertEqual(self.gen.build_rows(), self.rows)

    def test_size(self):
        self.assertLessEqual(len(self.rows), 1008)
        self.assertGreaterEqual(len(self.rows), 600)

    def test_every_tool_in_every_language(self):
        for tool in SCHEMA["tool"]["criteria"]:
            langs = {r["lang"] for r in self.rows if r["expected"]["tool"] == tool}
            self.assertEqual(langs, LANGS, tool)

    def test_every_bulb_in_every_language(self):
        for bulb in tools.BULBS:
            langs = {r["lang"] for r in self.rows if r["expected"]["target"] == bulb}
            self.assertEqual(langs, LANGS, bulb)

    def test_every_answer_is_taught(self):
        for q, spec in SCHEMA.items():
            seen = {r["expected"][q] for r in self.rows}
            self.assertEqual(seen, set(spec["criteria"]), q)

    def test_follow_ups_both_kinds(self):
        fu = [r for r in self.rows if r["text"].startswith("previous: ")]
        self.assertGreaterEqual(len(fu), len(self.rows) // 10)
        prev_tool = lambda r: re.match(r"previous: .* -> (\w+)\(", r["text"]).group(1)
        same = [r for r in fu if prev_tool(r) == r["expected"]["tool"]]
        self.assertGreater(len(same), 20, "follow-ups that carry on")
        self.assertGreater(len(fu) - len(same), 20, "a new subject after a previous turn")

    def test_ac_is_the_thermostat(self):
        ac = re.compile(r"\b(ac|a/c|aircon|air conditioning|एसी)\b", re.I)
        tools_ = {r["expected"]["tool"] for r in self.rows if ac.search(now(r["text"]))}
        self.assertEqual(tools_, {"set_thermostat", "get_thermostat"})

    def test_room_words_label_the_room(self):
        bed = [r for r in self.rows if r["expected"]["tool"] == "set_light" and re.fullmatch(
            r"(?:please |can you )?turn (?:on|off) the bedroom", now(r["text"]))]
        self.assertTrue(all(r["expected"]["target"] == "bedroom" for r in bed))

    def test_home_requests_are_simple_and_both_efforts_exist(self):
        self.assertTrue(all(r["expected"]["effort"] == "simple" for r in self.rows if r["expected"]["tool"] != "other"))
        other = [r["expected"]["effort"] for r in self.rows if r["expected"]["tool"] == "other"]
        self.assertGreater(other.count("hard"), 20)
        self.assertGreater(other.count("simple"), 20)

    def test_no_exam_text_inside_training(self):
        ex = [now(c["text"]).lower().rstrip("?") for c in exam()]
        hits = [(r["text"], e) for r in self.rows for e in ex if e in now(r["text"]).lower()]
        self.assertEqual(hits, [])

    def test_training_files_ask_every_question(self):
        with tempfile.TemporaryDirectory() as d:
            self.gen.main(d)
            for name in ("train.jsonl", "exam.jsonl"):
                first = json.loads(pathlib.Path(d, name).read_text().splitlines()[0])
                self.assertEqual(first["questions"], SCHEMA)
                self.assertEqual(set(first["expected"]), set(SCHEMA))


class ExamTest(unittest.TestCase):
    def setUp(self):
        self.cases = exam()

    def test_answers_are_valid(self):
        for c in self.cases:
            self.assertIn(c["lang"], LANGS, c)
            self.assertEqual(set(c["expected"]), set(SCHEMA), c)
            for q, a in c["expected"].items():
                self.assertIn(a, SCHEMA[q]["criteria"], c)

    def test_covers_what_v5_learns(self):
        e = [c["expected"] for c in self.cases]
        self.assertEqual({x["tool"] for x in e}, set(SCHEMA["tool"]["criteria"]))
        self.assertGreaterEqual(len({x["target"] for x in e} & set(tools.BULBS)), 6)
        self.assertEqual({c["lang"] for c in self.cases}, LANGS)
        for q in ("mode", "fan", "white", "change", "color", "power"):
            self.assertTrue(any(x[q] != "none" for x in e), q)
        self.assertTrue(any(RANGE.search(c["text"]) for c in self.cases), "a set-point range")
        self.assertGreaterEqual(sum(c["text"].startswith("previous: ") for c in self.cases), 4)


class EvalRuleTest(unittest.TestCase):
    def test_swap_rule(self):
        import eval as ev
        good = {q: 0.86 for q in SCHEMA} | {"tool": 0.9, "target": 0.9}
        self.assertTrue(ev.passes(good))
        self.assertFalse(ev.passes(good | {"tool": 0.89}))
        self.assertFalse(ev.passes(good | {"target": 0.89}))
        self.assertFalse(ev.passes(good | {"fan": 0.84}))


class BuildScriptTest(unittest.TestCase):
    def test_uses_repo_project_and_training_group(self):
        text = (ROOT / "laya" / "training" / "build.sh").read_text()
        self.assertIn('uv run --project "$root" --group training', text)

    def test_rebuild_same_version_can_replace_read_only_dir(self):
        text = (ROOT / "laya" / "training" / "build.sh").read_text()
        self.assertLess(text.index('chmod -R u+w "$dest"'), text.index('rm -rf "$dest"'))


class SwapRetentionTest(unittest.TestCase):
    """swap-model.sh keeps the new model and the one it replaced; older ones go (1.3 GB each)."""

    def run_swap(self, answers, name="home-v5", absolute_link=False):
        d = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        models = d / ".local/share/svengali-remote/laya"
        for v in ("home-v3", "home-v4", "home-v5"):
            (models / v).mkdir(parents=True)
            (models / v / "model.safetensors").write_text("x")
            (models / v).chmod(0o555)  # build.sh installs them read-only
        (models / "current").symlink_to(models / "home-v4" if absolute_link else "home-v4")
        bin_ = d / "bin"
        bin_.mkdir()
        for tool, body in (("systemctl", "exit 0"), ("sleep", "exit 0"),
                           ("curl", "echo '{\"answers\": {}}'" if answers else "exit 7")):
            (bin_ / tool).write_text(f"#!/bin/sh\n{body}\n")
            (bin_ / tool).chmod(0o755)
        env = {**os.environ, "HOME": str(d), "PATH": f"{bin_}:{os.environ['PATH']}"}
        r = subprocess.run(["bash", str(ROOT / "laya" / "swap-model.sh"), name], env=env,
                           capture_output=True, text=True)
        left = sorted(p.name for p in models.iterdir())
        for p in models.iterdir():
            if p.is_dir() and not p.is_symlink():
                p.chmod(0o755)  # let the temp dir clean up
        return r, left, os.path.basename(os.readlink(models / "current"))

    def test_keeps_new_and_previous_only(self):
        r, left, cur = self.run_swap(answers=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(cur, "home-v5")
        self.assertEqual(left, ["current", "home-v4", "home-v5"])

    def test_trailing_slash_and_absolute_link_keep_both(self):
        r, left, cur = self.run_swap(answers=True, name="home-v5/", absolute_link=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(cur, "home-v5")
        self.assertEqual(left, ["current", "home-v4", "home-v5"])

    def test_a_path_is_refused(self):
        r, left, cur = self.run_swap(answers=True, name="../laya/home-v5")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(cur, "home-v4")
        self.assertEqual(left, ["current", "home-v3", "home-v4", "home-v5"])

    def test_failed_swap_goes_back_and_deletes_nothing(self):
        r, left, cur = self.run_swap(answers=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(cur, "home-v4")
        self.assertEqual(left, ["current", "home-v3", "home-v4", "home-v5"])


if __name__ == "__main__":
    unittest.main()


class SwitchAndUnknownDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import gen
        cls.gen, cls.rows = gen, gen.build_rows()

    def test_switches_only_turn_on_or_off(self):
        bad = [r["text"] for r in self.rows + exam() if r["expected"]["target"] in tools.SWITCHES
               and r["expected"]["tool"] == "set_light"
               and any(r["expected"][q] != "none" for q in ("color", "white", "change"))]
        self.assertEqual(bad, [])

    def test_switch_questions_say_so(self):
        for k in tools.SWITCHES:
            self.assertIn("switch", SCHEMA["target"]["criteria"][k])
        self.assertNotIn("kitchen", SCHEMA["target"]["criteria"]["hall"])

    def test_unknown_lights_and_bare_pronouns_are_none(self):
        alone = [r for r in self.rows if not r["text"].startswith("previous: ")]
        unknown = [r for r in alone if re.search(r"kitchen|garage|porch|balcony|bathroom|रसोई|kitchen ki", r["text"])]
        self.assertGreaterEqual(len(unknown), 15)
        self.assertTrue(all(r["expected"]["target"] == "none" and r["expected"]["tool"] == "set_light" for r in unknown))
        bare = [r for r in alone if r["expected"]["tool"] == "set_light" and re.search(r"\b(it|ise|isko|इसे)\b", r["text"])]
        self.assertGreaterEqual(len(bare), 10)
        self.assertTrue(all(r["expected"]["target"] == "none" for r in bare))

    def test_previous_turns_look_like_the_app(self):
        from app.core import graph
        for req, tool, args in self.gen.PREVIOUS:
            want = graph.context("x", {"request": req, "tool": tool, "args": args, "at": 0.0}, 0.0)
            self.assertEqual(self.gen.previous(req, tool, args) + "x", want)
            self.assertNotRegex(str(args), r"[0-9a-f]{6}", "colours are names in the app")


class CameraDataTest(unittest.TestCase):
    def test_camera_rows_teach_snapshot_and_live_in_every_language(self):
        import gen
        rows = [r for r in gen.build_rows() if r["expected"]["tool"] == "camera" and not r["text"].startswith("previous")]
        for lang in LANGS:
            kinds = {r["expected"]["camera"] for r in rows if r["lang"] == lang}
            self.assertEqual(kinds, {"snapshot", "live"}, lang)
        self.assertTrue(all(r["expected"]["camera"] == "none" for r in gen.build_rows() if r["expected"]["tool"] != "camera"))

    def test_exam_has_both_camera_views(self):
        views = {c["expected"]["camera"] for c in exam() if c["expected"]["tool"] == "camera"}
        self.assertEqual(views, {"snapshot", "live"})
