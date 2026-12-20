// Per-target send throttle: one command in flight, the newest value wins,
// at least `interval` ms between sends, and the final value always goes out.

function newThrottle(intervalMs) {
  return { interval: intervalMs, inFlight: false, hasPending: false, pending: undefined, lastSent: -Infinity };
}

function _try(st, now) {
  if (st.inFlight || !st.hasPending) return { send: false, value: undefined, waitMs: 0 };
  var wait = st.lastSent + st.interval - now;
  if (wait > 0) return { send: false, value: undefined, waitMs: wait };
  var value = st.pending;
  st.pending = undefined; st.hasPending = false; st.inFlight = true; st.lastSent = now;
  return { send: true, value: value, waitMs: 0 };
}

// A new value for this target.
function offer(st, value, now) { st.pending = value; st.hasPending = true; return _try(st, now); }
// The in-flight command ended.
function finished(st, now) { st.inFlight = false; return _try(st, now); }
// A wait timer fired.
function due(st, now) { return _try(st, now); }

// Drop a pending value (a broader command or a revert made it stale).
function cancel(st) { st.pending = undefined; st.hasPending = false; }
// Nothing in flight and nothing waiting.
function idle(st) { return !st.inFlight && !st.hasPending; }
