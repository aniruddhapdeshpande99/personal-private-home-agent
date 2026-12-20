// Pure view logic for the Lights popup: turns `lights --json status` output
// into what the bar and popup draw. No QML imports; tested with node.

function rgbHex(n) {
  var s = ((Number(n) >>> 0) & 0xffffff).toString(16);
  return "#" + "000000".slice(s.length) + s;
}

// Tanner Helland's approximation of a black-body colour, 1000-40000 K.
function kelvinToRgb(k) {
  var t = Math.max(1000, Math.min(40000, Number(k) || 6500)) / 100;
  var r, g, b;
  if (t <= 66) {
    r = 255;
    g = 99.4708025861 * Math.log(t) - 161.1195681661;
    b = t <= 19 ? 0 : 138.5177312231 * Math.log(t - 10) - 305.0447927307;
  } else {
    r = 329.698727446 * Math.pow(t - 60, -0.1332047592);
    g = 288.1221695283 * Math.pow(t - 60, -0.0755148492);
    b = 255;
  }
  function c(x) { return Math.max(0, Math.min(255, Math.round(x))); }
  return rgbHex((c(r) << 16) | (c(g) << 8) | c(b));
}

// state: on | off | offline (seen before, now unreachable) | unknown (never read)
function bulbLook(row) {
  var grey = { color: "#808080", glow: false };
  if (!row || !row.lastSeen) return { state: "unknown", color: grey.color, glow: false };
  if (!row.reachable) return { state: "offline", color: grey.color, glow: false };
  var o = row.observed;
  if (!o) return { state: "unknown", color: grey.color, glow: false };
  if (o.powerSwitch !== 1) return { state: "off", color: grey.color, glow: false };
  var color = o.colorTemperatureK ? kelvinToRgb(o.colorTemperatureK)
            : (o.colorRgb !== null && o.colorRgb !== undefined ? rgbHex(o.colorRgb) : "#ffffff");
  return { state: "on", color: color, glow: true };
}

function onCount(rows) {
  var n = 0;
  for (var i = 0; i < (rows || []).length; i++) if (bulbLook(rows[i]).state === "on") n++;
  return n;
}

// Nerd Font (Material Design) glyphs for the thermostat's modes, as in the popup.
var MODE_GLYPHS = { heat: 0xF0238, cool: 0xF0717, auto: 0xF1A79, off: 0xF1531 };

function barState(status) {
  var count = status && status.devices ? onCount(status.devices) : 0;
  var t = status && status.thermostat ? status.thermostat : null;
  var thermo = !t ? null : {
    glyph: String.fromCodePoint(MODE_GLYPHS[t.mode] || 0xF0393),
    text: t.mode === "off" ? "Off" : (t.temp === null || t.temp === undefined ? "—" : t.temp + "°")
  };
  return { lit: count > 0, count: count, thermo: thermo, lock: lockLook(status ? status.lock : null) };
}

// The label says what clicking the switch will do.
function powerLabel(level, anyOn) {
  var word = level === "home" ? "All" : level === "room" ? "Room" : level === "thermostat" ? "Turn" : "Bulb";
  return word + (anyOn ? " off" : " on");
}

function roomRows(status, roomId) {
  return ((status && status.devices) || []).filter(function (d) { return d.room === roomId; });
}

function homeOptions(status) {
  return ((status && status.homes) || []).map(function (h) { return { value: h.id, label: h.name }; });
}

function gridGeometry(grid, width, maxCell) {
  var w = Math.max(1, grid.w), h = Math.max(1, grid.h);
  var cell = Math.max(4, Math.min(maxCell, Math.floor(width / w)));
  return { cell: cell, w: w, h: h, width: cell * w, height: cell * h };
}

function cellKind(room, x, y) {
  var fs = room.furniture || [];
  for (var i = 0; i < fs.length; i++)
    for (var j = 0; j < fs[i].cells.length; j++)
      if (fs[i].cells[j][0] === x && fs[i].cells[j][1] === y) return "furniture";
  var line = (room.grid.floor || [])[y];
  return line && line.charAt(x) === "1" ? "floor" : "none";
}

// Where each furniture name goes, from the block's shape alone (never stored): the largest
// rectangle of its squares that no bulb covers (all covered: of all its squares). Ties: the longer
// longest side, then wider, then higher, then further left. bulbs: that room's [{pos: [x, y]}].
function furnitureLabels(room, bulbs) {
  var lit = {};
  (bulbs || []).forEach(function (b) { lit[b.pos[0] + "," + b.pos[1]] = true; });
  return (room.furniture || []).filter(function (f) { return f.cells.length > 0; }).map(function (f) {
    var free = f.cells.filter(function (c) { return !lit[c[0] + "," + c[1]]; });
    return { area: _biggestRect(free.length ? free : f.cells), label: f.label };
  });
}

function _better(r, best) {
  if (!best) return true;
  var a = r.w * r.h, b = best.w * best.h;
  if (a !== b) return a > b;
  var la = Math.max(r.w, r.h), lb = Math.max(best.w, best.h);
  if (la !== lb) return la > lb;
  if ((r.w >= r.h) !== (best.w >= best.h)) return r.w >= r.h;
  return r.y !== best.y ? r.y < best.y : r.x < best.x;
}

function _biggestRect(cells) {
  var has = {}, best = null;
  cells.forEach(function (c) { has[c[0] + "," + c[1]] = true; });
  function row(x, y, w) { for (var i = 0; i < w; i++) if (!has[(x + i) + "," + y]) return false; return true; }
  cells.forEach(function (c) {                    // every square as a top-left corner
    for (var w = 1; has[(c[0] + w - 1) + "," + c[1]]; w++) {
      var h = 1;
      while (row(c[0], c[1] + h, w)) h++;
      for (var hh = 1; hh <= h; hh++) {           // every height, so a long thin one can win a tie
        var r = { x: c[0], y: c[1], w: w, h: hh };
        if (_better(r, best)) best = r;
      }
    }
  });
  return best;
}

function swatches(recent) {
  return (recent || []).map(function (c) {
    return c.colorTemperatureK !== undefined
      ? { kind: "white", value: c.colorTemperatureK, color: kelvinToRgb(c.colorTemperatureK) }
      : { kind: "rgb", value: c.colorRgb, color: rgbHex(c.colorRgb) };
  });
}

// Colour / White for the strip: the user's explicit choice for this target if
// any, else what the target shows now (white when it reports a temperature).
function whiteMode(row, choice) {
  if (choice === true || choice === false) return choice;
  return !!(row && row.observed && row.observed.colorTemperatureK);
}

// The strip's swatches: recent whites in White mode, recent colours otherwise.
function swatchesFor(recent, white) {
  return swatches(recent).filter(function (s) { return (s.kind === "white") === !!white; });
}

// Normal mode: clicking the selected bulb again goes back to the room (an
// open, un-kept picker reverts); clicking another bulb keeps and selects it.
function bulbClick(selectedId, clickedId, pickerOpen) {
  if (selectedId && selectedId === clickedId) return { select: "", picker: pickerOpen ? "revert" : "none" };
  return { select: clickedId, picker: pickerOpen ? "keep" : "none" };
}

// The square under a point of the map, or null outside the grid.
function cellAt(geo, px, py) {
  if (px < 0 || py < 0 || px >= geo.width || py >= geo.height) return null;
  return [Math.floor(px / geo.cell), Math.floor(py / geo.cell)];
}

// The number in a bulb's name ("Hall Smartbulb #4" → "4"), shown small on its icon; "" when none.
function bulbNumber(name) {
  var m = /#(\d+)/.exec(name || "");
  return m ? m[1] : "";
}

// "1 new bulb, 2 new switches · Place" (SmartRent switches are counted apart), or "".
function newLine(devices) {
  var sw = (devices || []).filter(function (d) { return d.source === "smartrent"; }).length;
  var bulbs = (devices || []).length - sw, parts = [];
  if (bulbs) parts.push(bulbs + (bulbs === 1 ? " new bulb" : " new bulbs"));
  if (sw) parts.push(sw + (sw === 1 ? " new switch" : " new switches"));
  return parts.length ? parts.join(", ") + " · Place" : "";
}

// The front-door lock (read-only): lock, open lock (accent), lock-alert (warn: jammed or low battery),
// lock-question (warn) when its state is unknown or it is offline — never a confident "locked" then.
function lockLook(lock) {
  if (!lock) return null;
  if (lock.alert) return { glyph: String.fromCodePoint(0xF08EE), tone: "warn" };
  if (lock.locked === null || lock.online === false) return { glyph: String.fromCodePoint(0xF08EF), tone: "warn" };
  if (lock.locked === false) return { glyph: String.fromCodePoint(0xF0FC6), tone: "accent" };
  return { glyph: String.fromCodePoint(0xF033E), tone: "" };
}

// SmartRent readings older than this get a "last known" note on hover (user, 2026-12-01).
var STALE_MS = 12 * 3600 * 1000;
function isStale(at, now) {
  var t = at ? Date.parse(at) : NaN;
  return isNaN(t) || now - t > STALE_MS;
}
