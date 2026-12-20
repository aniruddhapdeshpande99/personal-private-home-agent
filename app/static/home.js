// Home tab: the svengali.lights popup without edit mode. Every decision comes from the plugin's own
// logic (window.View, Thermo, Presets, Throttle, Revert, served from /lights/*.js); this file only draws.
"use strict";

const HOME = {st: null, view: "", sel: "", white: {}, picker: null, order: null, applied: "", thr: {},
              drag: false, lastMode: "auto", hsel: "", refresh: 0, err: "", hold: []};
const HOLD_MS = 8000;  // a tap shows at once and holds while the cloud catches up (the plugin's overlay)
const ROOM_TARGET = {"hall": "hall", "bedroom-spare": "bedroom"};  // lights room id -> bridge target
const SVGNS = "http://www.w3.org/2000/svg";

function svg(tag, attrs, text) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  return e;
}
const hbtn = (label, cls, onclick) => { const b = el("button", cls, label); b.onclick = onclick; return b; };
const hex = rgb => View.rgbHex(rgb).slice(1);

/* ---------- showing a tap at once ---------- */
// What a light command looks like once it lands (the plugin's _setting); null for presets etc.
function settingFor(body) {
  if (!body || !body.target) return null;
  if ("color" in body) return {powerSwitch: 1, colorRgb: parseInt(body.color, 16), colorTemperatureK: null};
  if ("white" in body) return {powerSwitch: 1, colorTemperatureK: body.white, colorRgb: null};
  if ("brightness" in body) return {powerSwitch: 1, brightness: body.brightness};
  if ("power" in body) return {powerSwitch: body.power ? 1 : 0};
  return null;
}
// The status with every unexpired tap laid over it; wall switches only ever take power. Never edits st.
function withHolds(st, holds, now) {
  const live = (holds || []).filter(h => h.until > now);
  if (!st || !live.length) return st;
  const covers = (t, d) => t === "all" || t === d.name || ROOM_TARGET[d.room] === t;
  return {...st, devices: (st.devices || []).map(d => {
    let o = d.observed;
    for (const h of live) {
      if (!covers(h.target, d) || (d.source === "smartrent" && Object.keys(h.set).some(k => k !== "powerSwitch"))) continue;
      o = {...(o || {}), ...h.set};
    }
    return o === d.observed ? d : {...d, observed: o};
  })};
}
// The swatch matching what the light shows now (lit only).
function isCurrent(s, sample) {
  const o = sample && sample.observed;
  if (!o || o.powerSwitch !== 1) return false;
  return s.kind === "white" ? o.colorTemperatureK === s.value : !o.colorTemperatureK && o.colorRgb === s.value;
}

/* ---------- talking to the PC ---------- */
async function send(body) {
  const set = settingFor(body);
  if (set && HOME.st) {
    HOME.hold.push({target: body.target, set, until: Date.now() + HOLD_MS});
    HOME.st = withHolds(HOME.st, HOME.hold, Date.now());
    if (!HOME.drag) render();
  }
  const r = await call("POST", "/api/home", body);
  if (!r.ok) { HOME.err = `That didn't work. ${r.error || r.reply || ""}`; render(); }
  soon();
  return r;
}
// Sliders and the picker: the plugin's per-target throttle (newest value wins, the last always goes out).
function push(key, ms, body) {
  const st = HOME.thr[key] || (HOME.thr[key] = Throttle.newThrottle(ms));
  step(st, Throttle.offer(st, body, Date.now()));
}
function step(st, r) {
  if (r.send) send(r.value).then(() => step(st, Throttle.finished(st, Date.now())));
  else if (r.waitMs > 0) setTimeout(() => step(st, Throttle.due(st, Date.now())), r.waitMs);
}
function soon() {  // read the lights again once things settle
  clearTimeout(HOME.refresh);
  HOME.refresh = setTimeout(() => { if (tab === "home") loadHome(); }, 1800);
}

async function loadHome() {
  if (HOME.drag || HOME.picker) return soon();  // never redraw under a finger or an open picker
  let st = await call("GET", "/api/home");
  HOME.hold = HOME.hold.filter(h => h.until > Date.now());
  if (!st.error && !st.reply) st = withHolds(st, HOME.hold, Date.now());
  HOME.st = st;
  if (!st.error && !st.reply) {
    HOME.order = Presets.nextOrder(HOME.order, st);
    HOME.applied = "";
    if (st.thermostat && st.thermostat.mode && st.thermostat.mode !== "off") HOME.lastMode = st.thermostat.mode;
    if (!HOME.view || (HOME.view !== "thermo" && !(st.rooms || []).some(r => r.id === HOME.view)))
      HOME.view = ((st.rooms || [])[0] || {}).id || "thermo";
  }
  if (focusRoom) { HOME.view = focusRoom === "bedroom" ? "bedroom-spare" : focusRoom; HOME.sel = ""; focusRoom = null; }
  pillsFor(st);
  render();
}
function pillsFor(st) {
  if (tab !== "home") return;
  const lock = st.lock, t = st.thermostat;
  $("#p1").textContent = lock ? (lock.locked === true ? "🔒 Locked" : lock.locked === false ? "🔓 Unlocked" : "🔒 ?") : "";
  $("#p1").className = "pill" + (lock && lock.locked === false ? " warn" : "");
  $("#p2").textContent = t && t.temp != null ? `🌡 ${t.temp}°` : ""; $("#p2").className = "pill";
}

/* ---------- the page ---------- */
function render() {
  const box = $("#home"), st = HOME.st;
  if (!box || !st || tab !== "home") return;
  box.replaceChildren();
  if (HOME.err) { box.append(el("div", "card msg", HOME.err)); HOME.err = ""; }
  if (st.error || st.reply) { box.append(el("div", "card msg", st.reply || st.error)); return; }
  if (st.paused) box.append(el("div", "card msg", "Home control is paused on the PC (lights resume)."));
  const devs = st.devices || [], lit = View.onCount(devs);
  const top = el("div", "hbar");
  top.append(el("span", "msg", `${lit} of ${devs.length} on`),
             hbtn(View.powerLabel("home", lit > 0), "p", () => send({target: "all", power: lit === 0})));
  box.append(top);
  presetRow(box, Presets.rowPresets(st));
  const tabs = el("div", "seg tabs");
  for (const r of st.rooms || []) tabs.append(hbtn(r.name || r.id, HOME.view === r.id ? "on" : "", () => go(r.id)));
  if (st.thermostat) tabs.append(hbtn("Thermostat", HOME.view === "thermo" ? "on" : "", () => go("thermo")));
  box.append(tabs);
  if (HOME.view === "thermo") thermoPanel(box, st.thermostat);
  else { const room = (st.rooms || []).find(r => r.id === HOME.view); if (room) roomPanel(box, room); }
}
function go(view) { if (HOME.picker) closePicker(true); HOME.view = view; HOME.sel = ""; render(); }

function presetRow(box, presets, roomId) {
  const st = HOME.st, ids = HOME.order ? HOME.order.order : presets.map(p => p.id);
  const byId = Object.fromEntries(presets.map(p => [p.id, p]));
  const row = el("div", "chips presets");
  for (const id of ids) {
    const p = byId[id];
    if (!p) continue;
    const on = HOME.applied ? HOME.applied === p.id : p.active;
    row.append(hbtn(p.name, on ? "on" : "", () => { if (on) return; HOME.applied = p.id; render(); send({preset: p.id}); }));
  }
  if (roomId === undefined && Presets.isCustom(st, HOME.view, HOME.applied)) {
    row.append(hbtn("Custom", "on", () => {}), hbtn("Save as preset", "", savePreset));
  }
  if (row.children.length) box.append(row);
}
async function savePreset() {
  const name = (prompt("Name for this preset (letters, numbers, spaces):") || "").trim();
  if (!name) return;
  if (!/^[A-Za-z0-9][A-Za-z0-9 _-]{0,39}$/.test(name)) { HOME.err = "Use 1–40 letters, numbers, spaces, _ or -."; return render(); }
  const r = await send({save_preset: name});
  if (r.ok) { HOME.err = `Saved “${name}”.`; render(); }
  else if (r.error === "exists") { HOME.err = `There is already a preset called “${name}”.`; render(); }
}

/* ---------- a room: map + control strip ---------- */
function roomPanel(box, room) {
  const rows = View.roomRows(HOME.st, room.id), bulb = rows.find(d => d.id === HOME.sel) || null;
  box.append(mapView(room, rows));
  const strip = el("div", "card strip");
  const head = el("div", "row");
  if (bulb) head.append(hbtn("‹ Room", "", () => { if (HOME.picker) closePicker(true); HOME.sel = ""; render(); }));
  head.append(el("b", "grow", bulb ? bulb.name : room.name || room.id));
  const anyOn = bulb ? View.bulbLook(bulb).state === "on" : View.onCount(rows) > 0;
  const target = bulb ? bulb.name : ROOM_TARGET[room.id] || room.id;
  head.append(hbtn(View.powerLabel(bulb ? "bulb" : "room", anyOn), "", () => send({target, power: !anyOn})));
  strip.append(head);
  presetRow(strip, Presets.roomPresets(HOME.st, room.id), room.id);
  if (bulb && bulb.source === "smartrent") { box.append(strip); return; }  // a wall switch: on/off only, as in the plugin
  // Colour / White, the last three, and ⋯ for the picker
  const key = bulb ? bulb.id : room.id, sample = bulb || rows.find(r => View.bulbLook(r).state === "on") || null;
  const white = View.whiteMode(sample, HOME.white[key]);
  const line = el("div", "row");
  const seg = el("div", "seg");
  seg.append(hbtn("Colour", white ? "" : "on", () => { HOME.white[key] = false; if (HOME.picker) closePicker(true); render(); }),
             hbtn("White", white ? "on" : "", () => { HOME.white[key] = true; if (HOME.picker) closePicker(true); render(); }));
  line.append(seg);
  for (const s of View.swatchesFor(bulb ? bulb.recentColors : room.recentColors, white).slice(0, 3)) {
    const b = hbtn("", "swatch" + (isCurrent(s, sample) ? " sel" : ""), () => send(s.kind === "white" ? {target, white: s.value} : {target, color: hex(s.value)}));
    b.style.background = s.color; b.setAttribute("aria-label", s.kind === "white" ? `${s.value} K` : s.color);
    line.append(b);
  }
  line.append(hbtn("⋯", HOME.picker ? "on" : "", () => HOME.picker ? closePicker(true) : openPicker(target, bulb ? [bulb] : rows, white, sample)));
  strip.append(line);
  // brightness
  const level = bulb ? (bulb.observed || {}).brightness
                     : Math.max(0, ...rows.filter(r => View.bulbLook(r).state === "on").map(r => (r.observed || {}).brightness || 0));
  const bl = el("div", "row");
  const s = el("input"); s.type = "range"; s.min = 1; s.max = 100; s.value = level || 50;
  s.setAttribute("aria-label", "Brightness");
  const shown = el("span", "msg num", `${level || 0}%`);
  const ms = bulb ? 500 : 1000;  // the plugin: twice a second per bulb, once a second per room
  s.onpointerdown = () => { HOME.drag = true; };
  s.oninput = () => { shown.textContent = `${s.value}%`; push("b:" + target, ms, {target, brightness: +s.value}); };
  s.onchange = () => { HOME.drag = false; push("b:" + target, ms, {target, brightness: +s.value}); };
  bl.append(el("span", "msg", "Brightness"), s, shown);
  strip.append(bl);
  if (HOME.picker) strip.append(pickerView());
  box.append(strip);
}

function mapView(room, rows) {
  const wrap = el("div", "card map");
  const width = Math.min(($("#home").clientWidth || 360) - 26, 460);
  const geo = View.gridGeometry(room.grid, width, 44), c = geo.cell;
  const m = svg("svg", {viewBox: `0 0 ${geo.width} ${geo.height}`, width: geo.width, height: geo.height, role: "img",
                        "aria-label": `${room.name || room.id} map`});
  for (let y = 0; y < geo.h; y++) for (let x = 0; x < geo.w; x++) {
    const kind = View.cellKind(room, x, y);
    if (kind === "none") continue;
    m.append(svg("rect", {x: x * c + .5, y: y * c + .5, width: c - 1, height: c - 1, rx: 2,
                          class: kind === "furniture" ? "furn" : "floor"}));
  }
  const font = Math.max(8, Math.round(c * 0.28));
  for (const f of View.furnitureLabels(room, rows)) {  // the plugin's rule: its own block only, never past it
    const a = f.area;
    if (!a) continue;
    const w = a.w * c - 6, h = a.h * c - 4, tall = a.h > a.w;  // a tall spot reads upwards, turned
    const fo = svg("foreignObject", {x: a.x * c + 3, y: a.y * c + 2, width: w, height: h});
    const t = el("div", "flabel"), inner = el("span", "", f.label);  // wraps, then ends in … like the plugin's elide
    Object.assign(t.style, {width: (tall ? h : w) + "px", height: (tall ? w : h) + "px", fontSize: font + "px",
                            transform: tall ? `translateY(${h}px) rotate(-90deg)` : "none"});
    inner.style.WebkitLineClamp = String(Math.max(1, Math.floor((tall ? w : h) / (font * 1.15))));
    t.append(inner); fo.append(t); m.append(fo);
  }
  const size = c * 0.72;  // the plugin: icon and glow stay inside one square
  for (const d of rows) {
    if (!d.pos) continue;
    const look = View.bulbLook(d), cx = (d.pos[0] + .5) * c, cy = (d.pos[1] + .5) * c, r = size / 2;
    const g = svg("g", {class: "bulb", role: "button", "aria-label": `${d.name}: ${look.state}`, tabindex: 0});
    g.append(svg("circle", {cx, cy, r: c * .48, fill: look.glow ? look.color : "transparent", "fill-opacity": .28}));  // glow; also the tap area
    if (d.id === HOME.sel || look.state === "offline")
      g.append(svg("circle", {cx, cy, r: r - 1, fill: "none", class: d.id === HOME.sel ? "ring sel" : "ring"}));
    const k = size * .35;  // icon ~ size * 0.7, as the plugin's glyph
    if (d.mount === "floor") g.append(svg("path", {d: `M${cx - k * .55} ${cy - k * .1}h${k * 1.1}l-${k * .3} -${k * .7}h-${k * .5}z M${cx} ${cy - k * .1}v${k}`,
                                                   stroke: look.color, fill: look.color, "stroke-width": Math.max(1.5, k * .15)}));
    else g.append(svg("path", {d: `M${cx - k} ${cy + k * .3}a${k} ${k} 0 0 1 ${2 * k} 0z`, fill: look.color}));
    const n = View.bulbNumber(d.name), nf = Math.max(7, Math.round(size * .26));
    if (n) g.append(svg("text", {x: cx - r, y: cy - r + nf, class: "num", "font-size": nf}, n));
    if (look.state === "unknown") g.append(svg("text", {x: cx + r, y: cy - r + 11, class: "q", "text-anchor": "end"}, "?"));
    g.onclick = e => { e.stopPropagation(); tapBulb(d.id); };
    m.append(g);
  }
  m.onclick = () => { if (HOME.sel) { if (HOME.picker) closePicker(true); HOME.sel = ""; render(); } };  // empty floor: back to the room
  wrap.append(m);
  return wrap;
}
function tapBulb(id) {
  const r = View.bulbClick(HOME.sel, id, !!HOME.picker);
  if (r.picker === "keep") closePicker(true);
  if (r.picker === "revert") closePicker(false);
  HOME.sel = r.select;
  render();
}

/* ---------- the picker: Keep leaves it, Revert puts every bulb back ---------- */
function openPicker(target, rows, white, sample) {
  const range = (sample && sample.ranges && sample.ranges.colorTemperatureK) || [2000, 9000];
  const o = (sample && sample.observed) || {};
  HOME.picker = {target, white, snap: Revert.snapshot(rows), last: null, min: range[0], max: range[1],
                 kelvin: o.colorTemperatureK || 4000, rgb: o.colorRgb != null ? o.colorRgb : 0xff9a55};
  render();
}
function pick(body) {
  const p = HOME.picker;
  p.last = body;
  push("pick:" + p.target, 500, {target: p.target, ...body, recent: false});  // drags never touch recent colours
}
function closePicker(keep) {
  const p = HOME.picker;
  HOME.picker = null;
  if (!p) return;
  const st = HOME.thr["pick:" + p.target];
  if (st) Throttle.cancel(st);
  if (keep && p.last) send({target: p.target, ...p.last});  // once more without --no-recent: it joins the recent colours
  if (!keep && p.last && Object.keys(p.snap).length) send({restore: p.snap});  // nothing picked: nothing to undo
  soon();
}
function pickerView() {
  const p = HOME.picker, box = el("div", "picker");
  if (p.white) {
    const s = el("input"); s.type = "range"; s.min = p.min; s.max = p.max; s.step = 50; s.value = p.kelvin;
    s.setAttribute("aria-label", "White temperature");
    const label = el("div", "msg", `${p.kelvin} K · ${p.min}–${p.max} K`);
    s.oninput = () => { p.kelvin = +s.value; label.textContent = `${p.kelvin} K · ${p.min}–${p.max} K`; pick({white: p.kelvin}); };
    box.append(s, label);
  } else {
    const size = 200, cv = el("canvas", "wheel"); cv.width = cv.height = size;
    const ctx = cv.getContext("2d"), r = size / 2;
    for (let a = 0; a < 360; a++) {  // hue round, saturation out from the centre (the plugin's wheel)
      const g = ctx.createRadialGradient(r, r, 0, r, r, r);
      g.addColorStop(0, "#fff"); g.addColorStop(1, `hsl(${a},100%,50%)`);
      ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(r, r);
      ctx.arc(r, r, r, (a - 1) * Math.PI / 180, (a + 1) * Math.PI / 180); ctx.fill();
    }
    const label = el("div", "msg", View.rgbHex(p.rgb));
    const at = e => {
      const b = cv.getBoundingClientRect(), dx = (e.clientX - b.left) / b.width * size - r, dy = (e.clientY - b.top) / b.height * size - r;
      const sat = Math.min(1, Math.hypot(dx, dy) / r), hue = (Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360;
      p.rgb = hsvToRgb(hue, sat); label.textContent = View.rgbHex(p.rgb); label.style.color = View.rgbHex(p.rgb);
      pick({color: hex(p.rgb)});
    };
    cv.onpointerdown = e => { cv.setPointerCapture(e.pointerId); at(e); };
    cv.onpointermove = e => { if (e.buttons || e.pointerType === "touch") at(e); };
    box.append(cv, label);
  }
  const b = el("div", "btns");
  b.append(hbtn("↺ Revert", "", () => { closePicker(false); render(); }), hbtn("✓ Keep", "p", () => { closePicker(true); render(); }));
  box.append(b);
  return box;
}
function hsvToRgb(h, s) {
  const f = n => { const k = (n + h / 60) % 6; return Math.round(255 * (1 - s * Math.max(0, Math.min(k, 4 - k, 1)))); };
  return (f(5) << 16) | (f(3) << 8) | f(1);
}

/* ---------- the thermostat ---------- */
function thermoPanel(box, t) {
  const card = el("div", "card thermo");
  if (!t) { card.append(el("div", "msg", "No thermostat reading.")); box.append(card); return; }
  const off = t.mode === "off", shown = Thermo.handles(t.mode);
  if (!shown.includes(HOME.hsel)) HOME.hsel = shown[0] || "";
  const modes = el("div", "seg");
  for (const id of ["heat", "cool", "auto"]) {
    modes.append(hbtn(id[0].toUpperCase() + id.slice(1), !off && t.mode === id ? "on" : "", () => {
      if (off || id === t.mode) return;
      const next = id === "auto" ? Thermo.toAuto(t) : null, body = {mode: id};  // read before the mode changes
      if (next && next.cool !== t.cool) body.cool = next.cool;
      if (next && next.heat !== t.heat) body.heat = next.heat;
      Object.assign(t, body); render(); send({thermostat: body});
    }));
  }
  if (off) modes.classList.add("dim");
  card.append(modes, dial(t, shown, off));
  const pm = el("div", "row center");
  const step = d => { if (HOME.hsel) move(t, HOME.hsel, t[HOME.hsel] + d); };
  pm.append(hbtn("−", "big", () => step(-1)),
            el("span", "msg", HOME.hsel ? `${HOME.hsel === "heat" ? "Heat" : "Cool"} ${t[HOME.hsel]}°` : ""),
            hbtn("+", "big", () => step(1)));
  if (!off) card.append(pm);
  const fan = el("div", "row center");
  const fseg = el("div", "seg");
  for (const id of ["auto", "on"]) fseg.append(hbtn(id === "auto" ? "Auto" : "On", t.fan === id ? "on" : "", () => {
    if (id === t.fan) return; t.fan = id; render(); send({thermostat: {fan: id}});
  }));
  fan.append(el("span", "msg", "Fan"), fseg,
             hbtn(View.powerLabel("thermostat", !off), "", () => send({thermostat: {mode: off ? HOME.lastMode : "off"}})));
  card.append(fan);
  box.append(card);
}
function move(t, which, value) {  // the plugin's rule: whole degrees, 50–90, Auto keeps heat 2° under cool
  const next = Thermo.setPoint(t, which, value), body = {};
  if (next.heat !== t.heat) body.heat = next.heat;
  if (next.cool !== t.cool) body.cool = next.cool;
  if (!Object.keys(body).length) return;
  Object.assign(t, body); render();
  for (const [k, v] of Object.entries(body)) push("thermo:" + k, 1000, {thermostat: {[k]: v}});  // one set point each
}
function dial(t, shown, off) {
  const W = 240, H = 214, cx = W / 2, cy = 118, R = 92;
  const pt = (temp, rr) => { const a = Thermo.angleFor(temp) * Math.PI / 180; return [cx + rr * Math.cos(a), cy + rr * Math.sin(a)]; };
  const d = svg("svg", {viewBox: `0 0 ${W} ${H}`, class: "dial" + (off ? " dim" : ""), role: "img", "aria-label": "Thermostat dial"});
  const [x0, y0] = pt(50, R), [x1, y1] = pt(90, R);
  d.append(svg("path", {d: `M${x0} ${y0}A${R} ${R} 0 1 1 ${x1} ${y1}`, class: "track"}));
  for (let k = 50; k <= 90; k += 5) {
    const [a, b] = pt(k, R - 10), [c2, d2] = pt(k, R - 4);
    d.append(svg("line", {x1: a, y1: b, x2: c2, y2: d2, class: "tick"}));
  }
  d.append(svg("text", {x: cx, y: cy - 6, class: "now", "text-anchor": "middle"}, t.temp != null ? `${t.temp}°` : "—"),
           svg("text", {x: cx, y: cy + 18, class: "doing", "text-anchor": "middle"}, Thermo.doing(t)),
           svg("text", {x: cx, y: cy + 36, class: "rep", "text-anchor": "middle"},
               [t.humidity != null ? `${t.humidity}% humidity` : "", Thermo.reported(t.reportedAt, Date.now())].filter(Boolean).join(" · ")));
  for (const which of shown) {
    const [hx, hy] = pt(t[which], R);
    const h = svg("g", {class: "handle " + which + (HOME.hsel === which ? " sel" : ""), role: "button",
                        "aria-label": `${which} ${t[which]}`});
    h.append(svg("circle", {cx: hx, cy: hy, r: 15}), svg("text", {x: hx, y: hy + 4, "text-anchor": "middle"}, t[which]));
    h.onpointerdown = e => {
      e.preventDefault(); HOME.hsel = which; HOME.drag = true; d.setPointerCapture(e.pointerId);
      const at = ev => {
        const b = d.getBoundingClientRect(), x = (ev.clientX - b.left) / b.width * W - cx, y = (ev.clientY - b.top) / b.height * H - cy;
        return Thermo.tempAt(Math.atan2(y, x) * 180 / Math.PI);
      };
      let v = t[which];
      d.onpointermove = ev => { v = at(ev); h.lastChild.textContent = v; const [nx, ny] = pt(v, R);
                                h.firstChild.setAttribute("cx", nx); h.firstChild.setAttribute("cy", ny);
                                h.lastChild.setAttribute("x", nx); h.lastChild.setAttribute("y", ny + 4); };
      d.onpointerup = d.onpointercancel = () => { d.onpointermove = d.onpointerup = d.onpointercancel = null; HOME.drag = false; move(t, which, v); render(); };
    };
    d.append(h);
  }
  return d;
}

setInterval(() => { if (tab === "home" && !HOME.drag && !HOME.picker) loadHome(); }, 60000);  // as the popup: once a minute
