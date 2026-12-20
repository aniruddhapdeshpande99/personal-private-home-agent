"""Numbers code reads from the text: set-point ranges and the save-preset name."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.core import values  # noqa: E402


class RangeTest(unittest.TestCase):
    def test_ranges_give_heat_and_cool(self):
        for text in ("set thermostat to auto 70 - 80", "auto 80 - 70", "keep it 70 to 80", "AC 70 se 80 rakho",
                     "between 70 and 80 degrees", "heat 70 cool 80", "cool 80 heat 70", "70–80"):
            got = values.parse(text)
            self.assertEqual((got.get("heat"), got.get("cool")), (70, 80), text)
            self.assertNotIn("temp", got, text)

    def test_one_number_is_temp_only(self):
        got = values.parse("set the AC to 74")
        self.assertEqual(got.get("temp"), 74)
        self.assertNotIn("heat", got)

    def test_named_set_points(self):
        self.assertEqual(values.parse("set heat to 68").get("heat"), 68)
        self.assertEqual(values.parse("cooling 76 please").get("cool"), 76)

    def test_out_of_range_is_ignored(self):
        got = values.parse("auto 40 - 95")
        self.assertNotIn("heat", got)
        self.assertNotIn("cool", got)

    def test_brightness_range_is_not_a_set_point(self):
        self.assertNotIn("heat", values.parse("hall 30 to 40%"))


class PresetNameTest(unittest.TestCase):
    def test_names(self):
        for text, want in (("save this as Movie night", "Movie night"),
                           ("save the lights as a preset called Date Night please", "Date Night"),
                           ("ise 'Chill' naam se save karo", "Chill"),
                           ("save it as “Late show”", "Late show"),
                           ("Reading naam se preset save karo", "Reading")):
            self.assertEqual(values.preset_name(text), want, text)

    def test_no_or_bad_name(self):
        for text in ("save this preset", "save as", "save the lights as a preset", "save it as this", "save it as a/b/c", "save as " + "x" * 41):
            self.assertIsNone(values.preset_name(text), text)


class HindiRangeTest(unittest.TestCase):
    def test_se_in_devanagari_is_a_range(self):
        self.assertEqual({k: v for k, v in values.parse("68 से 76 के बीच रखो").items() if k in ("heat", "cool")},
                         {"heat": 68, "cool": 76})
