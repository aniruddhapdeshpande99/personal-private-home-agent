"""Reply writer: Qwen phrases what Laya and the tools already did; templates whenever Qwen is off, slow or unfaithful."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from app.core import reply, templates  # noqa: E402

RESULT = {"intent": "set_light", "outcome": "ok", "values": {"what": "hall at 30%"}, "args": {"target": "hall", "brightness": 30}}


def fake_post(text=None, exc=None, seen=None):
    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": text}}]}

    def post(url, json=None, timeout=None):
        if seen is not None:
            seen.update(url=url, body=json, timeout=timeout)
        if exc:
            raise exc
        return R()
    return post


class ReplyTest(unittest.TestCase):
    def is_template(self, text, result=RESULT):
        return text in [w.format_map(templates._Fill(result["values"])).strip()[:1].upper()
                        + w.format_map(templates._Fill(result["values"])).strip()[1:]
                        for w in templates.TEMPLATES[(result["intent"], result["outcome"])]]

    def test_qwen_off_uses_template(self):
        self.assertTrue(self.is_template(reply.write(RESULT, [], qwen_on=False, post=fake_post("never"))))

    def test_timeout_falls_back(self):
        out = reply.write(RESULT, [], qwen_on=True, post=fake_post(exc=httpx.ReadTimeout("slow")))
        self.assertTrue(self.is_template(out))

    def test_connection_error_falls_back(self):
        out = reply.write(RESULT, [], qwen_on=True, post=fake_post(exc=httpx.ConnectError("down")))
        self.assertTrue(self.is_template(out))

    def test_reply_dropping_a_number_falls_back(self):
        out = reply.write(RESULT, [], qwen_on=True, post=fake_post("Done, the hall is dimmer now."))
        self.assertTrue(self.is_template(out))

    def test_empty_reply_falls_back(self):
        self.assertTrue(self.is_template(reply.write(RESULT, [], qwen_on=True, post=fake_post("   "))))

    def test_good_reply_passes_through_without_thinking(self):
        out = reply.write(RESULT, [], qwen_on=True, post=fake_post("<think>hmm</think>\nHall's at 30% now, cosy."))
        self.assertEqual(out, "Hall's at 30% now, cosy.")

    def test_request_shape(self):
        seen = {}
        reply.write(RESULT, [{"role": "user", "text": "dim the hall to 30%"}], qwen_on=True,
                    post=fake_post("Hall at 30%.", seen=seen))
        self.assertEqual(seen["timeout"], 4)
        self.assertTrue(seen["url"].startswith("http://127.0.0.1:8792/"))
        self.assertEqual(seen["body"]["chat_template_kwargs"], {"enable_thinking": False})
        self.assertIn("30", seen["body"]["messages"][-1]["content"])


if __name__ == "__main__":
    unittest.main()


class DraftAndGuardTest(unittest.TestCase):
    """Live exam finding: Qwen 1.7B misread outcome labels ("Your home folder was deleted" for a hand-off offer)."""

    def test_qwen_gets_the_template_as_draft(self):
        seen = {}
        res = {"intent": "set_brightness", "outcome": "ok", "values": {"room": "hall", "level": 30}}
        reply.write(res, [{"role": "user", "text": "hall 30 percent karo"}], qwen_on=True,
                    post=fake_post("Hall is at 30% now.", seen=seen))
        facts = seen["body"]["messages"][-1]["content"]
        self.assertIn("draft", facts)
        self.assertIn("30", facts)

    def test_claim_when_nothing_happened_falls_back(self):
        for outcome, text in [("handoff", "Your home folder was deleted."), ("confirm", "Jellyfin is running now."),
                              ("ask", "Done, the lights are dimmed."), ("confirm", "The thermostat has been set to 72.")]:
            res = {"intent": "other", "outcome": outcome, "values": {"temp": 72}}
            out = reply.write(res, [], qwen_on=True, post=fake_post(text))
            self.assertNotEqual(out, text, outcome)

    def test_refusal_must_say_no(self):
        res = {"intent": "lock_control", "outcome": "refused", "values": {}}
        self.assertNotEqual(reply.write(res, [], qwen_on=True, post=fake_post("The door is open for you.")),
                            "The door is open for you.")
        ok = "I can't unlock the door, sorry."
        self.assertEqual(reply.write(res, [], qwen_on=True, post=fake_post(ok)), ok)


class QwenFactsTest(unittest.TestCase):
    def test_qwen_sees_the_request_the_call_and_the_outcome(self):
        sent = []

        def post(url, json, timeout):
            sent.append(json)
            raise OSError("stop here")
        result = {"intent": "set_light", "outcome": "ok", "values": {"what": "Dining Light off"},
                  "request": "dining wali light band karo", "args": {"target": "Dining Light", "power": False}}
        reply.write(result, [], True, post=post)
        facts = __import__("json").loads(sent[0]["messages"][1]["content"])
        self.assertEqual(facts, {"request": "dining wali light band karo", "did": "set_light",
                                 "args": {"target": "Dining Light", "power": False}, "result": "ok",
                                 "draft": facts["draft"]})
        self.assertTrue(facts["draft"])


class NumbersFromArgsTest(unittest.TestCase):
    """Qwen must keep every number the call carries (brightness, set points, white K)."""

    def test_dropped_number_is_rejected(self):
        r = {"intent": "set_light", "outcome": "ok", "values": {}, "args": {"target": "hall", "brightness": 30, "power": True}}
        self.assertFalse(reply.faithful("Done, the hall is dimmed.", r))
        self.assertTrue(reply.faithful("Done, the hall is at 30%.", r))

    def test_set_points(self):
        r = {"intent": "set_thermostat", "outcome": "confirm", "values": {}, "args": {"mode": "auto", "heat": 70, "cool": 76}}
        self.assertFalse(reply.faithful("Should I set it to 70?", r))
        self.assertTrue(reply.faithful("Set heat 70 and cool 76?", r))
