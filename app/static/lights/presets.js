// Presets in the popup: which chips show where, Custom, and the editor's draft.
// Pure functions: every change returns a new draft and never mutates its input. Tested with node.
// A draft is {id ("" = new), name, isDefault, entries: {deviceId: setting}}.

function _copy(v) { return JSON.parse(JSON.stringify(v)); }
function _presets(status) { return status && status.presets ? status.presets : []; }

// Presets covering several rooms (or none yet) sit in the row under the top bar…
function rowPresets(status) { return _presets(status).filter(function (p) { return p.rooms.length !== 1; }); }
// …a one-room preset only on that room's strip.
function roomPresets(status, roomId) {
  return _presets(status).filter(function (p) { return p.rooms.length === 1 && p.rooms[0] === roomId; });
}

// No chip in view is active, and none was just tapped (its status is on the way).
// Custom: something is on, and no preset in view matches it. Everything off is just off.
function isCustom(status, roomId, appliedId) {
  if (!status || appliedId) return false;
  if (status.devices && !status.devices.some(function (d) { return d.observed && d.observed.powerSwitch === 1; }))
    return false;
  return !rowPresets(status).concat(roomPresets(status, roomId)).some(function (p) { return p.active; });
}

function draftNew() { return { id: "", name: "", isDefault: false, entries: {} }; }
function draftFrom(preset) {
  var entries = {};
  preset.entries.forEach(function (e) { if (!e.pending) entries[e.device] = _copy(e.set); });
  return { id: preset.id, name: preset.name, isDefault: preset.isDefault, entries: entries };
}
// snap: Revert.snapshot(rows) — every bulb whose state is known, at its current setting.
function draftFromCurrent(snap) { return Object.assign(draftNew(), { entries: _copy(snap || {}) }); }

function setEntry(draft, id, setting) {
  var d = _copy(draft);
  d.entries[id] = _copy(setting);
  return d;
}
function include(draft, id, setting) { return setEntry(draft, id, setting); }
// optional: a device the Default need not cover (a SmartRent switch).
function exclude(draft, id, optional) {
  if (draft.isDefault && !optional) return draft;    // the Default covers every bulb
  var d = _copy(draft);
  delete d.entries[id];
  return d;
}

function counts(draft, devices, roomId) {
  var inRoom = (devices || []).filter(function (d) { return d.room === roomId; });
  return [inRoom.filter(function (d) { return draft.entries[d.id] !== undefined; }).length, inRoom.length];
}

function saveError(draft, nameError) {
  var name = (draft.name || "").trim();
  if (!name) return "Name it first";
  return nameError(name) || (Object.keys(draft.entries).length ? "" : "Pick at least one bulb");
}

// The `lights preset save` input.
function toDocument(draft) {
  var doc = { name: draft.name.trim(), entries: Object.keys(draft.entries).map(function (id) {
    return { device: id, set: _copy(draft.entries[id]) };
  }) };
  if (draft.id) doc.id = draft.id;
  return doc;
}
// The `lights apply` input that shows the draft on the bulbs, or null when it has none.
function applyDocument(draft) {
  var ids = Object.keys(draft.entries);
  if (!ids.length) return null;
  return { settings: ids.map(function (id) { return { device: id, setting: _copy(draft.entries[id]) }; }) };
}

// Most recently used first; never-used presets after, in their given (config) order.
function byUse(presets) {
  return (presets || []).map(function (p, i) { return { p: p, i: i }; }).sort(function (a, b) {
    var x = a.p.usedAt || "", y = b.p.usedAt || "";
    return x !== y ? (x < y ? 1 : -1) : a.i - b.i;
  }).map(function (e) { return e.p; });
}

// The strip's order while the popup is open: chips keep their places (a tap never moves one);
// presets that appear join at the end, ones that went leave. An empty order starts from byUse.
function frozenOrder(order, presets) {
  var ids = (presets || []).map(function (p) { return p.id; });
  var kept = (order || []).filter(function (id) { return ids.indexOf(id) >= 0; });
  return kept.concat(byUse(presets).map(function (p) { return p.id; })
    .filter(function (id) { return kept.indexOf(id) < 0; }));
}

// The strip's order after a status: re-sorted from scratch when the home changed, else kept frozen.
function nextOrder(prev, status) {
  if (!status) return { home: "", order: [] };
  var same = prev && prev.home === status.home;
  return { home: status.home, order: frozenOrder(same ? prev.order : [], status.presets) };
}
