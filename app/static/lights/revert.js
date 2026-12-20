// Keep/Revert for the picker: remember each bulb's setting when the picker opens.

function snapshot(rows) {
  var snap = {};
  (rows || []).forEach(function (r) {
    var o = r.observed;
    if (!o) return;                                   // never read: nothing to restore
    if (r.source === "smartrent") { snap[r.id] = { powerSwitch: o.powerSwitch === 1 ? 1 : 0 }; return; }   // on/off only
    if (o.powerSwitch !== 1) { snap[r.id] = { powerSwitch: 0 }; return; }
    var s = { powerSwitch: 1, brightness: o.brightness };
    if (o.colorTemperatureK) s.colorTemperatureK = o.colorTemperatureK;
    else if (o.colorRgb !== null && o.colorRgb !== undefined) s.colorRgb = o.colorRgb;
    snap[r.id] = s;
  });
  return snap;
}

// The `lights apply` document that restores a snapshot, or null when empty.
function applyDocument(snap) {
  var ids = Object.keys(snap || {});
  if (!ids.length) return null;
  return { settings: ids.map(function (id) { return { device: id, setting: snap[id] }; }) };
}

// The revert command, sent on the picker's own throttle key so it replaces any
// pick still waiting and goes out after the one in flight. Null when empty.
function revertSend(key, snap, lights) {
  var doc = applyDocument(snap);
  if (!doc) return null;
  return { key: key, value: { argv: [lights, "--json", "--client", "ui", "apply", "--no-recent"], input: JSON.stringify(doc) } };
}
