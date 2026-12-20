"""Home tab: the lights plugin's own logic files, served namespaced, and the page that uses them."""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from test_review_fixes import H, Fakes, client  # noqa: E402

PLUGIN = pathlib.Path.home() / ".config/omarchy/plugins/svengali.lights/lib"
LIBS = {"view": "View", "thermostat": "Thermo", "presets": "Presets", "throttle": "Throttle", "revert": "Revert"}
COPIES = ROOT / "app/static/lights"


class PluginCopiesTest(unittest.TestCase):
    @unittest.skipUnless(PLUGIN.is_dir(), "lights plugin not installed here")
    def test_plugin_js_copies_identical(self):
        for name in LIBS:
            self.assertEqual((COPIES / f"{name}.js").read_text(), (PLUGIN / f"{name}.js").read_text(),
                             f"{name}.js differs from the plugin: copy it again")


class ServedLibsTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.c = client(Fakes(), self.d.name)

    def tearDown(self):
        self.d.cleanup()

    def test_libs_need_owner(self):
        self.assertEqual(self.c.get("/lights/view.js").status_code, 403)
        self.assertEqual(self.c.get("/lights/nope.js", headers=H).status_code, 404)
        self.assertEqual(self.c.get("/lights/..%2Fmain.py", headers=H).status_code, 404)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_libs_load_in_their_own_namespace(self):
        src = "var window = {};\n"
        for name in LIBS:
            r = self.c.get(f"/lights/{name}.js", headers=H)
            self.assertEqual(r.status_code, 200, name)
            self.assertIn("javascript", r.headers["content-type"])
            src += r.text + "\n"
        src += """
const W = window;
console.log(JSON.stringify({
  look: W.View.bulbLook({lastSeen: "x", reachable: true, observed: {powerSwitch: 1, colorRgb: 255}}).color,
  label: W.View.powerLabel("home", true),
  auto: W.Thermo.setPoint({mode: "auto", heat: 70, cool: 72}, "heat", 75),
  order: W.Presets.byUse([{id: "a", usedAt: "1"}, {id: "b", usedAt: "2"}]).map(p => p.id),
  revert: W.Revert.applyDocument({AA: {powerSwitch: 0}}),
  presetsApply: typeof W.Presets.applyDocument, sendNow: W.Throttle.offer(W.Throttle.newThrottle(500), 1, 0).send,
  leaked: typeof applyDocument}));
"""
        out = subprocess.run(["node", "-e", src], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout)
        self.assertEqual(got["look"], "#0000ff")
        self.assertEqual(got["label"], "All off")
        self.assertEqual(got["auto"], {"heat": 70, "cool": 72})
        self.assertEqual(got["order"], ["b", "a"])
        self.assertEqual(got["revert"], {"settings": [{"device": "AA", "setting": {"powerSwitch": 0}}]})
        self.assertEqual(got["presetsApply"], "function")
        self.assertTrue(got["sendNow"])
        self.assertEqual(got["leaked"], "undefined")

    def test_page_loads_plugin_logic(self):
        page = self.c.get("/", headers=H).text
        for name in LIBS:
            self.assertIn(f'<script src="/lights/{name}.js"></script>', page)
        self.assertIn('<script src="/home.js"></script>', page)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_home_js_parses(self):
        out = subprocess.run(["node", "--check", str(ROOT / "app/static/home.js")], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)


class NoNameClashTest(unittest.TestCase):
    def test_home_js_and_page_script_share_no_names(self):
        """Both are classic scripts in one page: a shared top-level name stops the page's own script."""
        import re
        decl = r"^(?:async )?(?:function|const|let|var|class) (\w+)"
        page = (ROOT / "app/static/app.html").read_text()
        inline = page[page.rindex("<script>"):]
        home = (ROOT / "app/static/home.js").read_text()
        self.assertEqual(set(re.findall(decl, inline, re.M)) & set(re.findall(decl, home, re.M)), set())


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TapFeedbackTest(unittest.TestCase):
    """A tap shows at once (bulb on, new colour) and the matching swatch is marked, as the plugin's overlay does."""

    def run_js(self, body):
        src = "var window = {}; globalThis.setInterval = () => 0;\n"
        with tempfile.TemporaryDirectory() as d:
            c = client(Fakes(), d)
            for name in LIBS:
                src += c.get(f"/lights/{name}.js", headers=H).text + "\n"
        src += "var View = window.View, Thermo = window.Thermo, Presets = window.Presets, " \
               "Throttle = window.Throttle, Revert = window.Revert;\n"
        src += (ROOT / "app/static/home.js").read_text() + "\n" + body
        out = subprocess.run(["node", "-e", src], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    ST = """
const st = {devices: [
  {id: "A", name: "Hall Smartbulb #1", room: "hall", observed: {powerSwitch: 0, brightness: 40, colorRgb: 255}},
  {id: "B", name: "Hall Smartbulb #2", room: "hall", observed: {powerSwitch: 1, brightness: 90, colorTemperatureK: 2700}},
  {id: "C", name: "Bedroom Smartbulb #1", room: "bedroom-spare", observed: {powerSwitch: 0}},
  {id: "D", name: "Dining Light", room: "hall", source: "smartrent", observed: {powerSwitch: 0}}]};
const o = s => Object.fromEntries(s.devices.map(d => [d.id, d.observed]));
"""

    def test_colour_tap_shows_at_once_and_holds(self):
        got = self.run_js(self.ST + """
const holds = [{target: "hall", set: settingFor({target: "hall", color: "ff0000"}), until: 8000}];
console.log(JSON.stringify({now: o(withHolds(st, holds, 1000)), later: o(withHolds(st, holds, 9000)), same: o(st)}));
""")
        self.assertEqual(got["now"]["A"], {"powerSwitch": 1, "brightness": 40, "colorRgb": 0xff0000, "colorTemperatureK": None})
        self.assertEqual(got["now"]["B"]["colorRgb"], 0xff0000)
        self.assertEqual(got["now"]["C"], {"powerSwitch": 0}, "other room untouched")
        self.assertEqual(got["now"]["D"], {"powerSwitch": 0}, "a wall switch takes no colour")
        self.assertEqual(got["later"]["A"]["powerSwitch"], 0, "the hold ends; the cloud's answer shows again")
        self.assertEqual(got["same"]["A"]["powerSwitch"], 0, "the status read is not changed in place")

    def test_power_and_white_taps(self):
        got = self.run_js(self.ST + """
const h = (target, body) => [{target, set: settingFor({target, ...body}), until: 5}];
console.log(JSON.stringify({off: o(withHolds(st, h("Hall Smartbulb #2", {power: false}), 0)),
  sw: o(withHolds(st, h("all", {power: true}), 0)), white: o(withHolds(st, h("bedroom", {white: 4000}), 0))}));
""")
        self.assertEqual(got["off"]["B"]["powerSwitch"], 0)
        self.assertEqual(got["off"]["A"]["powerSwitch"], 0)
        self.assertEqual(got["sw"]["D"]["powerSwitch"], 1, "power reaches wall switches")
        self.assertEqual(got["white"]["C"], {"powerSwitch": 1, "colorTemperatureK": 4000, "colorRgb": None})

    def test_current_swatch_is_marked(self):
        got = self.run_js("""
const on = {observed: {powerSwitch: 1, colorRgb: 0xff8000}}, w = {observed: {powerSwitch: 1, colorTemperatureK: 2700}};
console.log(JSON.stringify([isCurrent({kind: "color", value: 0xff8000}, on), isCurrent({kind: "color", value: 255}, on),
  isCurrent({kind: "white", value: 2700}, w), isCurrent({kind: "color", value: 0xff8000}, {observed: {powerSwitch: 0, colorRgb: 0xff8000}}),
  isCurrent({kind: "white", value: 2700}, null)]));
""")
        self.assertEqual(got, [True, False, True, False, False])
