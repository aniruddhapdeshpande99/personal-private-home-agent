"""App core: value parsing, reply templates, chat memory, learning log."""
import pathlib
import random
import sqlite3
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core import learnlog, memory, templates, values  # noqa: E402

from app.core import tools  # noqa: E402

INTENTS = list(tools.TOOLS)
OUTCOMES = ["ok", "failed", "refused", "confirm", "ask", "handoff"]


class ValuesTest(unittest.TestCase):
    def test_percent(self):
        self.assertEqual(values.parse("dim the hall to 30%")["level"], 30)
        self.assertEqual(values.parse("set the bedroom lights to 45 percent")["level"], 45)

    def test_devanagari_digits(self):
        self.assertEqual(values.parse("हॉल की लाइट ३० प्रतिशत पर करो")["level"], 30)

    def test_out_of_range_level_dropped(self):
        self.assertNotIn("level", values.parse("set to 150%"))
        self.assertNotIn("level", values.parse("set to 0%"))

    def test_colours_in_three_languages(self):
        self.assertEqual(values.parse("make the hall blue")["color"], "blue")
        self.assertEqual(values.parse("hall ki light neela kar do")["color"], "blue")
        self.assertEqual(values.parse("बेडरूम की लाइट लाल करो")["color"], "red")
        self.assertEqual(values.parse("warm white please")["color"], "warm white")

    def test_temperature(self):
        self.assertEqual(values.parse("set the heat to 72")["temp"], 72)
        self.assertNotIn("temp", values.parse("set the heat to 120"))

    def test_power_words(self):
        self.assertEqual(values.parse("start jellyfin")["power"], "on")
        self.assertEqual(values.parse("jellyfin band karo")["power"], "off")

    def test_nothing_found(self):
        self.assertEqual(values.parse("hello"), {})


class TemplatesTest(unittest.TestCase):
    def test_every_group_has_three_wordings(self):
        for key, words in templates.TEMPLATES.items():
            self.assertGreaterEqual(len(words), 3, key)

    def test_every_intent_and_outcome_renders_filled(self):
        v = {"room": "hall", "level": 30, "color": "blue", "temp": 72, "power": "on", "detail": "x", "session": "assist"}
        for i in INTENTS:
            for o in OUTCOMES:
                for seed in range(5):
                    text = templates.render(i, o, v, rng=random.Random(seed))
                    self.assertTrue(text and "{" not in text and "}" not in text, (i, o, text))

    def test_missing_value_does_not_crash(self):
        self.assertNotIn("{", templates.render("set_brightness", "ok", {}))

    def test_values_appear(self):
        for _ in range(20):  # every wording, including those that start with {what} and get capitalised
            self.assertIn("hall at 30%", templates.render("set_light", "ok", {"what": "hall at 30%"}).lower())


class MemoryTest(unittest.TestCase):
    def test_add_get_and_reset_after_idle(self):
        now = [0.0]
        c = memory.Chats(ttl=7200, clock=lambda: now[0])
        c.add("me", "user", "hi")
        self.assertEqual(len(c.get("me")), 1)
        now[0] = 7199
        self.assertEqual(len(c.get("me")), 1)
        now[0] = 7199 + 7201
        self.assertEqual(c.get("me"), [])

    def test_new_chat(self):
        c = memory.Chats()
        c.add("me", "user", "hi")
        c.new("me")
        self.assertEqual(c.get("me"), [])

    def test_users_are_separate(self):
        c = memory.Chats()
        c.add("a", "user", "hi")
        self.assertEqual(c.get("b"), [])


class LearnLogTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.d.name) / "learn.db"

    def tearDown(self):
        self.d.cleanup()

    def test_only_learning_kinds_kept(self):
        log = learnlog.Log(self.path)
        for kind in ("unsure", "handoff", "corrected", "ok", "chat"):
            log.record("text", "other", 0.4, kind)
        self.assertEqual(sorted(r["kind"] for r in log.export()), ["corrected", "handoff", "unsure"])

    def test_prunes_old_rows(self):
        now = [1_000_000.0]
        log = learnlog.Log(self.path, clock=lambda: now[0])
        log.record("old", "other", 0.1, "unsure")
        now[0] += 31 * 86400
        log.record("new", "other", 0.1, "unsure")
        log.prune()
        self.assertEqual([r["text"] for r in log.export()], ["new"])

    def test_prunes_oldest_past_size_cap(self):
        log = learnlog.Log(self.path, max_bytes=60_000)
        for n in range(400):
            log.record(f"row {n} " + "x" * 400, "other", 0.1, "unsure")
        log.prune()
        rows = log.export()
        self.assertLess(len(rows), 400)
        self.assertEqual(rows[-1]["text"].split()[1], "399")
        self.assertLessEqual(self.path.stat().st_size, 60_000)


if __name__ == "__main__":
    unittest.main()


class LayaClientTest(unittest.TestCase):
    def test_decide_asks_every_tool_question(self):
        from app.core import laya, tools
        class R:
            def json(self):
                return {"answers": {"tool": {"choice": "set_light", "confidence": 0.93},
                                    "target": {"choice": "hall", "confidence": 0.8}}}
            def raise_for_status(self):
                pass
        seen = {}
        def post(url, json=None, timeout=None):
            seen.update(json)
            return R()
        d = laya.decide("dim the hall", post=post)
        self.assertEqual(d.values, {"tool": "set_light", "target": "hall"})
        self.assertAlmostEqual(d.conf["tool"], 0.93)
        self.assertEqual(seen["model"], "home")
        self.assertEqual(seen["questions"], tools.questions())

    def test_laya_down_is_other_at_zero(self):
        from app.core import laya
        def post(*a, **k):
            raise OSError("connection refused")
        self.assertEqual(laya.decide("hi", post=post), laya.Decided({"tool": "other"}, {"tool": 0.0}))


