// The thermostat dial and its words: pure, tested with node.
// The dial runs 50–90 °F clockwise over 270°, from 135° (bottom-left) to 405° (bottom-right),
// in screen angles (0° = right, clockwise). In Auto the two set points keep a gap.

var MIN = 50, MAX = 90, START = 135, SWEEP = 270, GAP = 2;   // the user chose 2°F (2026-11-26): no overlap, near what wall units enforce
var GLYPHS = { heat: 0xF0238, cool: 0xF0717, auto: 0xF1A79, off: 0xF1531 };

function angleFor(t) { return START + (t - MIN) / (MAX - MIN) * SWEEP; }

// The whole degree at a screen angle; the gap at the bottom snaps to the nearer end.
function tempAt(angle) {
  var a = ((angle % 360) + 360) % 360;
  if (a < START) a = a <= (START + SWEEP - 360 + (360 - SWEEP) / 2) ? a + 360 : START;
  a = Math.min(Math.max(a, START), START + SWEEP);
  return Math.round(MIN + (a - START) / SWEEP * (MAX - MIN));
}

function _clamp(t) { return Math.min(MAX, Math.max(MIN, Math.round(t))); }

// New set points after moving one: whole degrees in range; in Auto, heat stays GAP below cool.
function setPoint(t, which, value) {
  var heat = t.heat, cool = t.cool, v = _clamp(value);
  if (which === "heat") heat = t.mode === "auto" ? Math.min(v, cool - GAP) : v;
  else cool = t.mode === "auto" ? Math.max(v, heat + GAP) : v;
  return { heat: heat, cool: cool };
}

// Set points for switching to Auto: the one in use (heat from Heat, cool from Cool or Off) stays,
// and the other moves GAP away if they are closer; at the range's end the one in use gives way.
function toAuto(t) {
  var heat = t.heat, cool = t.cool;
  if (cool - heat >= GAP) return { heat: heat, cool: cool };
  if (t.mode === "heat") {
    cool = Math.min(heat + GAP, MAX);
    heat = Math.min(heat, cool - GAP);
  } else {
    heat = Math.max(cool - GAP, MIN);
    cool = Math.max(cool, heat + GAP);
  }
  return { heat: heat, cool: cool };
}

function handles(mode) {
  return mode === "heat" ? ["heat"] : mode === "cool" ? ["cool"] : mode === "auto" ? ["heat", "cool"] : [];
}

function modeGlyph(mode) { return String.fromCodePoint(GLYPHS[mode] || 0xF0393); }

// What it is doing, as the centre of the dial says it.
function doing(t) {
  if (t.mode === "off") return "Off";
  var now = t.state ? t.state.charAt(0).toUpperCase() + t.state.slice(1) : "";
  var mode = t.mode ? t.mode.charAt(0).toUpperCase() + t.mode.slice(1) : "";
  if (t.mode === "auto") return now ? "Auto · " + now : "Auto";
  return now || mode;
}

// How old a reading is, said only once it is older than 15 minutes.
var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function reported(at, now) {
  if (!at) return "never reported";
  var t = Date.parse(at), mins = Math.floor((now - t) / 60000);
  if (!(mins >= 15)) return "";
  if (mins < 60) return "reported " + mins + " min ago";
  if (mins < 24 * 60) return "reported " + Math.floor(mins / 60) + " h ago";
  var d = new Date(t);
  return "reported " + d.getUTCDate() + " " + MONTHS[d.getUTCMonth()];
}
