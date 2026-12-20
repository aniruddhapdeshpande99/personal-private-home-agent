# Chat tools: Laya decides every home control (design)

Owner-approved 2026-12-14 (conversation; diagram at `app/static/docs/chat-tools-flow.html`, served at
`http://pc/docs/chat-tools-flow.html`). Supersedes the intent list of the app-core design for chat.

## Why

Chat could only switch whole rooms and set one thermostat number. "Turn on vice city lights" lit every bulb,
"what's the ac status" went to Claude, and "set thermostat to auto 70 - 80" set only heat 70. The owner wants
chat to control the home at the same grain as the svengali.lights bar plugin: every bulb, every room, the whole
home, presets and the full thermostat, in English, Hindi and Hinglish, with Laya as the decision model.

## Goals

- Every home control the bar plugin has (except the ones listed under Non-goals) is reachable from chat.
- **Laya decides everything that is a choice**: the tool, which bulb or room, power, colour, white, thermostat
  mode and fan, and relative changes ("a bit dimmer", "warmer"). Exact numbers the person typed are read by code.
- **Qwen only talks back**, on demand (default off), from the decision already made and its result.
  Templates (three wordings, random) whenever Qwen is off, slow or unfaithful.
- Follow-ups work with Qwen off: "dim the hall to 30%" then "bedroom too".
- Orchestration on a maintained framework (LangGraph) instead of growing hand-written plumbing.
- Laya home-v5 trained on every question with more examples in all three languages; swapped in only after it
  passes its exam. At most two Laya models on disk.

## Non-goals (owner decisions)

- No Admin controls from chat (Qwen, Superwhisper, Retry GPU, Jellyfin stay Admin buttons; the existing
  Jellyfin chat card stays as it is).
- No `lights pause/resume` from chat (emergency switch; would cut Personal Private Home Agent off from the home).
- No setup or layout actions: add/rename/move/remove bulbs, rooms or presets; furniture and map editing.
- No unlocking; the lock stays read-only.
- No multi-step jobs ("movie night: dim, preset, Jellyfin"); LangGraph leaves room for them later.
- Qwen never chooses or changes an action.

## Anti-goals

- A model output that runs something outside the tool registry, or with arguments the schema does not allow.
- Card wording that comes from Qwen (cards are always templates).
- A shipped app that needs home-v5 while Laya still serves home-v4.

## Approaches considered

1. **Own orchestration, hand-written questions** (today's code, extended). Small, but memory, tool registry and
   flow control keep growing by hand.
2. **LangGraph + Laya's own LangGraph nodes** (chosen). LangGraph keeps the conversation state per user and
   runs the flow as a graph; the app posts the registry's questions to laya-serve (`/v1/systemone`) over plain
   httpx and reads the choices. Cost: langgraph and langchain-core in the app image (no laya package, no numpy).
3. **An LLM (Qwen) writes tool calls.** Rejected: 1–2.5 s per message, needs the GPU always, and the owner wants
   Laya as the chooser.

(Superseded, see As built.) Verified before writing: `laya==0.6.0` installed with `--no-deps` plus numpy imports without torch;
`LayaDecision(schema, base_url="http://127.0.0.1:8790", model="home")` against the live home-v4 answered
"Set thermostat to auto 70 - 80" → set_thermostat/auto, "dining wali light band karo" → set_light/Dining Light
(power wrong: untrained question), "turn on the entry light" → set_light/Entry - Light/on.

## The tools (one registry: `app/core/tools.py`)

| Tool | Laya decides | Code reads | Runs |
|---|---|---|---|
| `set_light` | target (9 bulbs by exact name, `hall`, `bedroom`, `all`), power (on/off/none), color (7 + none), white (warm/neutral/cool/none), change (more/less/none) | brightness % | now |
| `apply_preset` | (name found by the existing whole-word preset match before Laya) | preset name | now |
| `save_preset` | — | the new name (text after "as"/"called"/"naam", quoted or trailing words) | Yes card |
| `set_thermostat` | mode (heat/cool/auto/off/none), fan (auto/on/none), change (warmer/cooler/none) | heat, cool (single number or a range "70 - 80", "70 to 80", "heat 70 cool 80") | Yes card |
| `get_lights`, `get_lock`, `get_thermostat` | — | — | now (read only) |
| `jellyfin` | power | — | Yes card (unchanged) |
| `claude.handoff` | effort (simple/hard) | — | Send card (unchanged) |
| `other` | — | — | handoff card (unchanged) |

- Bulb names, colours and the room list come from the registry; the bulb list is the live `lights status`
  device names (9 today). A Laya enum must not change between requests within a model version, so the registry
  holds the names; a test pins them to the live list's shape.
- **Colours are hex for the lights CLI** (`color RRGGBB`; it rejects names). The bridge maps each colour name to
  a hex value (blue 0000ff, red ff0000, green 00ff00, purple 8000ff, yellow ffd000, orange ff8000,
  pink ff40a0, white → white 6500 K, warm white → white 2700 K). Found while writing this design: today's
  `lights.set_color` passes names, so chat colour changes have failed since part 2; this fixes it.
- White words map to kelvin: warm 2700, neutral 4000, cool 6500 (`lights set <bulb> white <K>`; rooms go to the
  nearest temperature each bulb can reach, per the plugin).
- Relative changes: brighter/dimmer = ±20 points of the target's current brightness (clamped 1–100);
  warmer/cooler = ±2 °F on the setpoint the mode uses (auto: both).
- A `set_light` with nothing to change (no power, level, colour, white or change) → ask.
- Thermostat: a single number in auto mode keeps today's rule (≤ 70 heat, > 70 cool); "off" is mode off.
  heat and cool 50–90; in auto cool must be ≥ heat + 2 (else ask).
- Save preset: entries built from the current live state of every bulb (power, brightness, colour or white).

## The flow (LangGraph `StateGraph`, `app/core/graph.py`)

```
prefilter ─▶ decide ─▶ shape ─▶ check ─▶ remember ─▶ run | card | ask | refuse | failed | handoff ─▶ reply
```

1. **prefilter** (unchanged behaviour): preset name in the text → `apply_preset`; AC words → "thermostat".
2. **decide**: one laya-serve call with every registry question (tool + every choice field + camera + effort).
   State text = condensed context (below). A tool below confidence 0.6 → today's unsure path (ask / handoff
   card); a choice field below 0.5 counts as `none`.
3. **shape**: code reads brightness %, temperatures and ranges, and the preset name for save; a fresh follow-up
   inherits the previous turn's choices (see As built).
4. **check**: arguments validated against the tool's schema and ranges; anything off → ask with what is missing.
5. **run / card**: risk comes from the registry. Cards use templates that spell out every change
   ("Set the thermostat to Auto, heat 70, cool 80?"). Confirm runs exactly the stored call.
6. **reply**: templates; when Qwen is on, Qwen rewrites the draft from
   `{"request", "did", "args", "result", "draft"}` and the existing faithfulness check decides.

**Conversation state** (LangGraph in-memory checkpointer, thread = owner login; "New chat" starts a new
thread): the last turn's request, tool, args and outcome. Lost on app restart — acceptable.

**Condensed context for Laya** (the only context it sees):
`previous: <last request> -> <tool>(<args>) | now: <message>` when the last turn was within 10 minutes and
ran or asked something; otherwise just the message. Never chat history beyond one turn, never identity.

## Bridge changes (`bridge/bridge.py`; argv only, no shell)

- `lights.set` {target, power?, brightness?, color?, white?}: bulb → `lights set <name> <field> <value>` per
  field; room/all → `lights room <id> <field> <value>` / `lights all on|off`. Target must be a known bulb name
  or room; colour from the existing list; white 2000–9000 K (the bulbs' range; chat's warm/neutral/cool are 2700/4000/6500); brightness 1–100.
- `thermostat.apply` {mode?, heat?, cool?, fan?}: one `lights thermostat <field> <value>` per field given,
  mode first. Replaces `thermostat.set` (kept until the new app is live, then removed).
- `lights.preset_save` {name}: reads `lights --json status`, builds entries, pipes JSON to `lights preset save`
  (needs stdin support in `_exec`). Name: 1–40 of `[A-Za-z0-9 _-]`, must not be an existing preset (no
  overwrite from chat).

## Laya home-v5

- Training data (`laya/training/gen.py`) moves to the schema's questions: tool, target, power, color, white,
  change, mode, fan, effort. Phrases for every tool and bulb in English, Hindi and Hinglish, more examples per
  label than home-v4, plus follow-up states in the `previous: … | now: …` form (both "use the previous turn"
  and "new subject, ignore it").
- Exam (`laya/training/cases.jsonl`) grows to cover every question: per-bulb, thermostat ranges, modes, fan,
  white, relative changes, follow-ups, all three languages; still never overlapping training text.
- `eval.py` scores every question; `try-model.sh` runs it for live and candidate.
- **Swap rule**: candidate tool ≥ 0.90 and target ≥ 0.90 and no other question below 0.85 on the new exam;
  CPU-only training (`systemd-run`, Nice 19, 6 threads, no GPU), as for home-v4.
- **Release order**: train → exam → swap Laya to home-v5 → deploy the new app. If home-v5 fails its exam, the
  new app is not deployed (the current app keeps working with home-v4).
- **Two models on disk**: `swap-model.sh` deletes any model folder other than the new `current` and the one it
  replaced, after a successful swap.

## App image

`app/pyproject.toml` gains pinned `langgraph` and `langchain-core`. The laya package is not used in the app
(ruling: the HTTP call was already there and is smaller); a test proves the graph imports without torch.

## Testing

Test-first throughout. Graph tests use fake Laya answers and a fake bridge (no network). Bridge tests pin each
argv. Registry tests pin bulb names, enums and that every tool has templates (3 wordings per outcome),
a risk rule and a bridge action. End-to-end on the test copy (:8080) before live, with read-only messages; the
owner tries light and thermostat changes from the phone.

## Home tab: the plugin's UI without edit mode (owner, 2026-12-14)

Owner decisions: order (a) bridge → Home tab → chat tools; no mocks; the Home tab copies the svengali.lights
popup's UI/UX for lights and thermostat, minus edit mode, and reuses its logic.

- **Reused as-is:** the plugin's pure JS (`lib/view.js`, `lib/thermostat.js`, `lib/presets.js`,
  `lib/throttle.js`, `lib/revert.js`) copied to `app/static/lights/`; a test fails if a copy differs from
  `~/.config/omarchy/plugins/svengali.lights/lib/` (skipped when the plugin is absent). The QML layouts are
  rebuilt in HTML following `ControlStrip.qml`, `Picker.qml`, `ThermostatPanel.qml`, `MapView.qml`.
- **Top bar:** "x of y on" and the home switch labelled with what it does (All off / All on).
- **Room tabs + map:** each bulb drawn at its saved position with its mount icon in its live colour (grey off,
  dashed offline, `?` before first reading). Tap a bulb → the strip controls that bulb (`‹ Room` goes back).
- **Control strip:** power, Colour | White, the last three colours (or whites), `⋯` picker (hue/saturation
  and white range) with Keep / Revert, brightness slider. Sliders send at most twice a second per bulb, once a
  second per room, ending on release (the plugin's throttle).
- **Presets row:** last used first, active chip lit, tap to apply; Save as preset when nothing matches (name
  prompt). No edit/rename/delete (setup actions stay in the plugin).
- **Thermostat panel:** Heat | Cool | Auto | Off, the 50–90 °F dial with − / + on the chosen handle (Auto keeps
  heat ≥ 2° below cool), fan Auto/On, on/off, "heating/cooling", "reported N min ago". Changes apply directly
  as in the plugin (no Yes card on the Home tab; chat keeps its Yes card).
- **Lock:** read-only pill, as today.
- **API:** `GET /api/home` returns the status shape the plugin's `view.js` reads (devices with id, name, room,
  pos, mount, observed, reachable, recentColors, ranges; rooms with grid; presets; thermostat; lock).
  `POST /api/home` takes `{target, power?, brightness?, color?, white?}`, `{preset}`, `{save_preset}`,
  `{thermostat: {mode?, heat?, cool?, fan?}}` and calls the Task 1 bridge actions; Laya is never involved.
- **Release:** test copy (:8080) for the owner first; live only after the owner says so.

## Builder check: calls made (by Claude, not the owner)

1. **One flat schema.** Every training row labels every question; questions that don't apply to the row's tool
   are labelled `none` (trained, not masked). `change` is one question with `more`/`less`/`none`: for
   `set_light` it is brightness (±20), for `set_thermostat` it is temperature (±2 °F). "Make the light
   warmer" is `white: warm`, not `change`.
2. **Follow-ups inherit.** When the state carried a previous turn and Laya picks the same tool as that turn,
   any argument the new message doesn't give (choice or number) is copied from the previous call, and the
   target is the new one. "dim the hall to 30%" → "bedroom too" = set_light(bedroom, brightness 30).
   No separate "same as before" question.
3. **Room/all relative brightness** = the mean brightness of the target's bulbs that are on (or 50 when all are
   off), ±20, sent as one `lights room <id> brightness N` (or per room for `all`).
4. **Release order:** bridge (new actions are additive; old ones stay) → Laya home-v5 → app. The bridge restart is
   `systemctl --user restart svengali-bridge` (not a Remote Control unit). `thermostat.set`, `lights.room`,
   `lights.set_level`, `lights.set_color` are removed in a follow-up once the new app is live.
5. **Cards** stay on the existing `/api/confirm` and `cards` store (10-minute expiry). The graph returns a card
   holding the validated tool call; Yes runs it through the same run step. No LangGraph interrupt. "New chat"
   also drops that user's pending cards.
6. **End-to-end before the swap:** the app's Laya address becomes configurable (`LAYA_URL`); the test copy
   (:8080) is pointed at the candidate container from `try-model.sh` (127.0.0.1:8791) for read-only checks.
   Then Laya swaps to home-v5 and the live app deploys straight after (about a minute where the old app's
   questions meet the new model; accepted because the owner is not chatting during the swap, and the deploy
   script runs both steps back to back).
7. **Preset save format:** `{"name": N, "entries": [{"device": <id>, "set": {"powerSwitch": 0|1,
   "brightness": B, "colorRgb": RGB | "colorTemperatureK": K}}]}` from each bulb's `observed` state in
   `lights --json status`; an off bulb saves `powerSwitch: 0` only.

## Left to the builder

File layout inside `app/core`, the exact schema descriptions (they are Laya's question text), template
wordings, and how many phrases per label (more than home-v4; keep training under ~2× home-v4's time).

## As built (2026-12-14, after the whole-branch review)

What the code does where it differs from, or adds to, the sections above.

- **Wall switches.** Dining Light and Entry - Light are SmartRent switches: on/off only. Chat asks when one is
  given a colour, white or brightness; room dimming averages bulbs only and never sends a separate "room on"
  (brightness alone turns bulbs on; the lights CLI leaves switches out). Laya's target question says so, and no
  training or exam row pairs a switch with a setting.
- **Unknown lights.** A message naming a light that isn't one of the nine ("kitchen light") gets target `none` and
  asks "which light"; it never reuses the previous turn's target. The hall criterion no longer mentions a kitchen.
- **Refusals.** Lock control, PC power and Remote Control are refused whenever Laya picks them, even below the 0.6
  confidence floor; they are never offered to Claude. Laya down (confidence 0) still offers the hand-off card.
- **Unreadable status.** A relative change (dimmer, warmer, a bare temperature in Auto) whose reading fails replies
  "I can't read the lights/thermostat right now" (step kind `failed`); absolute commands still run. One lights
  status read (cached 3 s) serves a whole message.
- **Follow-ups.** The `remember` node keeps the last run, card or ask (cards still need Yes, so a follow-up to an
  unconfirmed card is just another card).
- **Saving.** A message about saving ("save", "store", "naam se") skips the preset-name prefilter.
- **Home tab.** `POST /api/home` also takes `restore` (the picker's Revert) and `recent` (false while dragging in
  the picker), as the plugin does. Taps show at once and hold 8 s; the current colour's swatch is ringed.
- **Camera question.** Laya also answers `camera`: snapshot / live / none. One camera, one view: any "show me …"
  is a snapshot; live only when asked. The camera step carries `view`; the camera itself is a later part.
- **Old path removed.** The bridge no longer has `lights.room`, `lights.set_level`, `lights.set_color` or
  `thermostat.set`; the old intent wordings are gone.
- **Qwen guard.** A Qwen reply must keep every number in the call's arguments, or the template is used.

- **Camera (built 2026-12-14, owner request that evening).** One camera (USB webcam), one view. The bridge copies
  the camera's own JPEG frames with ffmpeg (no decode, no encode, no GPU): `cam.snap` one 1280×720 frame;
  `cam.live_on` a transient user unit `svengali-cam-live` (RuntimeMaxSec=300) writing 640×360 frames to tmpfs;
  `cam.frame`; `cam.live_off`. The app keeps pictures in memory (newest 20, owner only). Snapshot: a thumbnail that
  opens full size. Live: the snapshot is the poster; a tap streams MJPEG over the same tailnet-only app; it stops
  at 5 minutes, on Stop, or when the last viewer leaves (camera off at once). Nothing touches lights, thermostat
  or door.
