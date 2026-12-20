# Chat Tools Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chat controls every bulb, room, preset and the full thermostat, with Laya deciding every choice through one tool registry, LangGraph running the flow, and Laya home-v5 trained for it.

**Architecture:** `app/core/tools.py` is the single source: tool list, bulb names, enums, risk, and the JSON schema that `laya.structured` turns into Laya questions (used by both the app and training). `app/core/graph.py` is a LangGraph `StateGraph` (prefilter → decide → numbers → check → act) whose result `main.py` turns into a run, card, ask or handoff. The bridge gains argv-only `lights.set`, `thermostat.apply`, `lights.preset_save`.

**Tech Stack:** FastAPI, LangGraph 1.3 + langchain-core 1.9 (pinned), `laya==0.6.0` installed `--no-deps` (+ numpy), stdlib bridge, laya-train on CPU.

**Spec:** `docs/superpowers/specs/2026-12-14-chat-tools-design.md`

## Global Constraints

- Laya decides every choice; code reads only typed numbers and the save-preset name. Qwen only rewrites replies, only when on.
- Cards are worded by templates; every template outcome has 3 wordings.
- Bridge: argv only, `shell=False`, allow-list; colours go to the CLI as 6 hex digits.
- Colour hex: blue 0000ff, red ff0000, green 00ff00, purple 8000ff, yellow ffd000, orange ff8000, pink ff40a0; white → white 6500, warm white → white 2700. White words: warm 2700, neutral 4000, cool 6500.
- Brightness 1–100; relative ±20 (room/all: mean of lit bulbs, wall switches excluded, 50 if none on). Brightness alone turns bulbs on; Dining Light and Entry - Light (SmartRent switches) are on/off only and never dimmed or coloured. Thermostat 50–90, relative ±2; auto needs cool ≥ heat + 2.
- Confidence: tool < 0.6 → unsure path; choice field < 0.5 → `none`.
- Laya context: `previous: <req> -> <tool>(<args>) | now: <msg>` only if the last turn ran/asked within 10 min.
- No Admin, pause, setup/layout or unlock actions in chat.
- CPU-only training; at most two Laya models on disk; release order bridge → home-v5 → app.
- `import laya` must not import torch in the app image.

## Review Focus

1. "dim the hall a bit" when all hall bulbs are off → brightness 30 (50 − 20) and bulbs turn on, not an error.
2. "set thermostat to auto 80 - 70" (reversed range) → heat 70, cool 80, not an ask or a swap error.
3. A follow-up more than 10 minutes later ("bedroom too") → treated as a fresh message (ask), never copies stale args.
4. Save preset with a name that already exists, or no name → ask, never overwrite.
5. A bulb name the person says that isn't one of the 9 ("kitchen light") → Laya target `none` → ask, never a room-wide change.

Each line's test is in the owning task (marked RF1–RF5).

---

### Task 1: Bridge: colour fix and the three new actions

**Files:** Modify `bridge/bridge.py`; Test `tests/test_bridge.py`

**Interfaces:**
- Produces bridge actions:
  - `lights.set` {target: bulb name | "hall" | "bedroom" | "all", power?: bool, brightness?: 1–100, color?: name or 6 hex digits, white?: 2000–6500}
  - `thermostat.apply` {mode?: heat|cool|auto|off, heat?: 50–90, cool?: 50–90, fan?: auto|on}
  - `lights.preset_save` {name}
- `HEX = {...}` per Global Constraints; `BULBS` = the 9 names (pinned in Task 2's registry; the bridge keeps its own copy, a test pins them equal).

- [ ] Step 1: tests (fake runner records argv and stdin):
  - `test_set_color_sends_hex`: `lights.set_color {room: hall, color: blue}` → `[..., "room", "hall", "color", "0000ff"]`; `warm white` → `["room","hall","white","2700"]`.
  - `test_lights_set_bulb_fields`: {target: "Dining Light", power: True, brightness: 30, white: 2700} → three argv `set "Dining Light" power on`, `set ... brightness 30`, `set ... white 2700` (power first).
  - `test_lights_set_room_and_all`: bedroom → `room bedroom-spare …`; all + power False → `all off`; all + brightness → one `room` call per room.
  - `test_lights_set_rejects`: unknown target, brightness 0/101, unknown colour, white 1500 → `ok False`.
  - `test_thermostat_apply_order`: {cool: 80, mode: auto, heat: 70} → mode, heat, cool argv in that order; {mode: "off"} → `thermostat off`; fan "on" → `thermostat fan on`; heat 95 rejected; auto with cool < heat + 2 rejected.
  - `test_preset_save_builds_entries` (RF4 part): fake status with an on bulb (colorRgb) and an off bulb → stdin JSON equals the spec shape; name "T time" (existing) → `ok False, error "exists"`; name "" → rejected.
- [ ] Step 2: run `uv run --project app python -m unittest discover -s tests -p test_bridge.py` → new tests FAIL.
- [ ] Step 3: implement. `_exec(cmds, runner, stdin=None)` passes `input=stdin`. `_color` maps through `HEX`. New `_set`, `_thermostat_apply`, `_preset_save` (reads `lights --json status` via runner first).
- [ ] Step 4: whole suite passes.
- [ ] Step 5: commit `feat(bridge): per-bulb set, full thermostat, preset save; colours as hex`.

### Task 1b: Home tab copies the plugin (no edit mode)

**Files:** Create `app/static/lights/{view,thermostat,presets,throttle,revert}.js` (copies), `app/static/home.js`;
Modify `app/static/app.html`, `app/main.py` (`/api/home` GET/POST); Test `tests/test_home_ui.py`.

**Interfaces:** Consumes Task 1 bridge actions. `GET /api/home` → raw `lights --json status` data (+ lock,
thermostat). `POST /api/home` bodies per spec "Home tab" section; 422 on anything else.

- [ ] Step 1: tests: `test_plugin_js_copies_identical` (skip if plugin dir missing); `test_home_get_passes_status`;
  `test_home_post_bulb` ({target: "Dining Light", brightness: 40} → `lights.set`); `test_home_post_color_hex`
  ({target: hall, color: "ff8000"} → bridge color hex accepted); `test_home_post_thermostat` → `thermostat.apply`;
  `test_home_post_save_preset` → `lights.preset_save`; `test_home_post_rejects` (unknown target, 101, bad hex → 422);
  `test_page_loads_plugin_logic` (app.html includes `/lights/view.js` and `/lights/thermostat.js`); node checks:
  `node --check` on home.js and a node test that `home.js`'s pure helpers (map cells, strip state) work on a
  fixture status.
- [ ] Steps 2–5: FAIL → implement (static route `/lights/{name}.js` owner-only) → suite + node → commit
  `feat(app): Home tab with the lights plugin's controls and thermostat`.
- [ ] Step 6: deploy to the test copy (:8080) and screenshot each view at 390 px; live waits for the owner.

### Task 2: Tool registry and Laya questions

**Files:** Create `app/core/tools.py`; Modify `app/pyproject.toml`, `app/uv.lock`, `app/Containerfile`; Test `tests/test_tools.py`

**Interfaces:**
- `BULBS: tuple[str, ...]` (9 live names), `ROOMS = ("hall", "bedroom")`, `TARGETS = BULBS + ROOMS + ("all", "none")`
- `TOOLS: dict[str, Tool]`; `Tool(name, risk: "run"|"confirm"|"send", bridge: str | None)`; tools: set_light, apply_preset, save_preset, set_thermostat, get_lights, get_lock, get_thermostat, jellyfin, handoff, other.
- `SCHEMA: dict` (JSON schema; properties tool, target, power [on, off, none], color [9 + none], white [warm, neutral, cool, none], change [more, less, none], mode [heat, cool, auto, off, none], fan [auto, on, none], effort [simple, hard]; each with a `description` = Laya's question text).
- `questions() -> dict` = `laya.structured.questions_from_json_schema(SCHEMA)` (training and app share it).

- [ ] Step 1: tests: `test_bulbs_match_live_shape` (9 names, each in bridge `BULBS`); `test_every_tool_has_templates_and_risk` (each tool with risk run/confirm has ok, failed and (confirm) confirm templates with 3 wordings); `test_questions_cover_schema` (keys == schema properties, enum sizes ≤ 32); `test_laya_import_has_no_torch` (subprocess `python -c "import laya, sys; assert 'torch' not in sys.modules"`).
- [ ] Step 2: run → FAIL (no module).
- [ ] Step 3: `uv add --project app langgraph==1.3.3 langchain-core==1.9.5 numpy`; Containerfile after `uv sync`: `RUN uv pip install --no-deps laya==0.6.0`; dev: same into the app venv. Write `tools.py`.
- [ ] Step 4: suite passes.
- [ ] Step 5: commit `feat(app): tool registry and shared Laya questions`.

### Task 3: Numbers and names from text

**Files:** Modify `app/core/values.py`; Test `tests/test_values.py` (create)

**Interfaces:** `parse(text) -> dict` gains `heat`, `cool` (from "a - b", "a to b", "heat a cool b"; reversed range sorted, RF2), keeps `level`, `temp`; new `preset_name(text) -> str | None` (after "as"/"called"/"naam", or quoted).

- [ ] Step 1: tests: "auto 70 - 80" → heat 70 cool 80; "auto 80 - 70" → same (RF2); "heat 70 cool 80"; "70 to 80"; single "74" → temp 74 only; "save this as Movie night" → "Movie night"; `"ise 'Chill' naam se save karo"` → "Chill"; no name → None.
- [ ] Steps 2–5: FAIL → implement → suite → commit `feat(app): ranges and preset names`.

### Task 4: The graph

**Files:** Create `app/core/graph.py`; Modify `app/core/laya.py` (`decide(state) -> Decided(values: dict, conf: dict)` via `LayaDecision(SCHEMA, base_url=os.environ.get("LAYA_URL", "http://127.0.0.1:8790"), model="home", return_details=True)`; exceptions → `Decided({"tool": "other"}, {"tool": 0.0})`); Test `tests/test_graph.py`

**Interfaces:**
- `context(text, last: dict | None, now: float) -> str`
- `build(decide, status) -> CompiledGraph`; `run(graph, thread: str, text: str, now: float) -> Step`
- `Step(kind: "run"|"card"|"ask"|"handoff", tool: str, args: dict, missing: str | None, confidence: float)`
- Graph state per thread (MemorySaver): `last = {"request", "tool", "args", "kind", "at"}`.

- [ ] Step 1: tests with a fake `decide` (returns given values/conf) and fake `status` (lights status dict):
  - `test_context_previous_turn` / `test_context_stale` (RF3: 11 min → just the message).
  - `test_bulb_power`: values {tool set_light, target Dining Light, power off} → Step run set_light {target, power False}.
  - `test_thermostat_range`: "auto 70 - 80" + {set_thermostat, mode auto} → card {mode auto, heat 70, cool 80}.
  - `test_relative_dim_all_off` (RF1): hall all off + {change less} → run {target hall, brightness 30, power True}.
  - `test_followup_inherits`: "dim the hall to 30%" then "bedroom too" ({set_light, target bedroom}) → {target bedroom, brightness 30}.
  - `test_unknown_bulb_asks` (RF5): target none + no room → ask, missing "which light".
  - `test_nothing_to_change_asks`; `test_low_tool_confidence_handoff` (0.4 → handoff); `test_choice_below_half_is_none`.
  - `test_save_preset_card` / `test_save_preset_exists_asks` (RF4).
- [ ] Steps 2–5: FAIL → implement (prefilter: preset match + `alias`, moved from main.py) → suite → commit `feat(app): LangGraph chat flow on the tool registry`.

### Task 5: Wire the app

**Files:** Modify `app/main.py`, `app/core/templates.py`, `app/core/reply.py`, `app/core/risk.py` (risk from registry), `app/static/app.html` (Open in Home for bulb targets → their room); Tests `tests/test_web_app.py`, update older tests that pin the old intents.

**Interfaces:** `answer()` calls `graph.run(...)`; `execute(tool, args) -> bridge result` maps tool → bridge action (set_light → lights.set with white words → K; set_thermostat → thermostat.apply; save_preset → lights.preset_save); cards store `{"tool", "args"}`; confirm calls `execute`; `/api/new` drops the thread and the user's cards. Reply facts for Qwen: `{"request", "did", "args", "result", "draft"}`.

- [ ] Step 1: tests: chat "dining wali light band karo" (fake decide) → bridge `lights.set {target: Dining Light, power: False}`; thermostat range → card text "Set the thermostat to Auto, heat 70, cool 80?" then Yes → `thermostat.apply`; `/api/new` → old card id 410; Qwen facts shape (fake post captures body).
- [ ] Steps 2–5: FAIL → implement → suite (fix older tests to the new flow, each change named in the commit) → commit `feat(app): chat runs on the graph and tool registry`.

### Task 6: Laya home-v5 data, exam and model retention

**Files:** Modify `laya/training/gen.py`, `laya/training/cases.jsonl`, `laya/training/eval.py`, `laya/training/baseline.py` (questions from `app.core.tools.questions()`), `laya/swap-model.sh`; Test `tests/test_laya_training.py`

**Interfaces:** `gen.build_rows()` rows carry `expected` for every schema question; `eval.py` prints per-question scores and exits 0 only on the spec's swap rule (tool ≥ 0.90, target ≥ 0.90, others ≥ 0.85).

- [ ] Step 1: tests: every row's expected keys == schema keys; every tool and every bulb appears in all three languages; ≥ 10% rows are `previous: … | now: …` states, both inherit and fresh-subject kinds; exam covers every tool, ≥ 6 bulbs, ranges, mode, fan, white, change, follow-ups, 3 languages, no overlap with training; rows ≤ 2× home-v4 (1,008); swap script keeps only `current` and the previous (test with temp dir and a fake systemctl via PATH).
- [ ] Steps 2–5: FAIL → implement → suite → commit `feat(laya): home-v5 data for every tool, follow-ups, retention`.

### Task 7: Release

- [ ] Step 1: branch review (Sonnet whole-branch) and lite egm (Sonnet ×3); fix Critical/Important test-first.
- [ ] Step 2: merge PR; `systemctl --user restart svengali-bridge`; `./smoke.sh` 17/17.
- [ ] Step 3: train home-v5 (`systemd-run --user --unit=laya-train-home-v5 … build.sh cpu home-v5`, same flags as home-v4); wait.
- [ ] Step 4: `laya/try-model.sh home-v5` → swap rule passes (else stop: keep home-v4 and the current app; report).
- [ ] Step 5: while `try-model.sh` holds the candidate on :8791, run `LAYA_URL=http://127.0.0.1:8791 uv run --project app python laya/training/flow-check.py` (new, read-only: runs the graph with a bridge that only reads status and records would-be actions) on 15 phrases (bulbs, range, follow-up, Hindi, Hinglish); every would-be action matches. No unit files are edited.
- [ ] Step 6: `laya/swap-model.sh home-v5` then `./deploy.sh live`; `./smoke.sh` 17/17; live read-only checks; report to the owner what to try (bulb, range, follow-up, save preset).
