# Part 2 — App core (design, approved 2026-12-14)

## Intent
The private chat app the owner uses from the iPhone (Safari, tailnet only): type a request, Laya decides what it is,
the app runs the matching home tool or hands it to Claude, and a reply comes back in natural words. Part 3 builds the
real web app and Admin dashboard on top of this core; part 2 ships the core plus a plain test chat page for UAT.

## Decided (owner, 2026-12-14 — see docs/architecture.md)
- Laya decides; nothing else picks the action. Risk is a **fixed rule per intent**, never a model's judgement.
- Replies: **templates** (3-5 natural wordings per intent and outcome, real values filled in, picked at random) when
  Qwen is off or fails; **Qwen3-1.7B Q8** (local GGUF, no network, no tools) phrases the reply when switched on.
- **Two-step toggle:** Qwen on = unload Superwhisper's models, then start Qwen; off = stop Qwen, then load Superwhisper.
  The app always shows which one is live.
- **Tier 2 = Claude Code Remote Control sessions** on the owner's plan; no API key. The app **asks** before any
  hand-off; a "Hand to Claude" button is always there. Laya picks **Haiku (simple) or Sonnet (hard)**.
  Fixed known sessions: `home` (already running; owner only, never written to by the app), `assist` (the app's
  hand-offs), `agent-dev` (developing this system), `custom` (only after the
  owner says yes in the chat). No session limit (the set is fixed). No "Laya" prefix on names.
- **Learning log:** only unsure / handed-off / corrected requests; SQLite; 30 days or 5 MB, oldest deleted first;
  real phrases stay on the PC, never in git.
- Chat memory: in memory only; fresh after **2 h idle** or "New chat".
- uv for Python deps; Podman containers; FastAPI. Tailnet only, plain http, no certificates, no Funnel.
- **UAT:** live app on the tailnet default port (80); test copy on **:8080** from any branch (`./deploy.sh test <branch>`,
  `./deploy.sh live` promotes). Owner-only until part 4 (profiles).

## Claude sessions (owner, 2026-12-14)
`claude --bg --resume <id> "<msg>"` on a running session starts a copy, so hand-offs cannot go into `home`.
| Session | Who starts or continues it |
|---|---|
| `home` | owner only, from the Claude app; always running; the chat app never writes to it |
| `assist` | the chat app, for requests Laya can't decide, only after the owner taps Yes; continued with `--bg --resume` when idle; if busy, the app says so and offers `custom` |
| `agent-dev` | owner from the Claude app, or the chat app after the owner confirms |
| `custom` | owner only: the chat app asks in the conversation and starts it on a yes |
Family (part 4) never reaches any Claude session; their profiles get home tools only.

## Design
**Shape:** two processes, one door between them.
- **App** (container `app`): FastAPI + uvicorn, Python 3.12, uv lock, non-root, rootless
  Podman. Publishes `127.0.0.1:8800` (live) / `127.0.0.1:8801` (test). Holds chat memory, templates, risk rules, the
  value parser, the learning log (SQLite on a volume), and the test chat page. Reads the owner from the
  `Tailscale-User-Login` header that `tailscale serve` adds; anyone else gets 403.
- **Host bridge** (`bridge`, user systemd service, stdlib Python, on the host because the tools are host programs):
  a Unix socket mounted into the app container. A **fixed list of typed actions**, each run as an argv list with a
  timeout — never a shell string, never free text as a command:
  lights status/set/room/all/preset/lock (read-only), thermostat status/set, Jellyfin status/up/down,
  Superwhisper models load/unload/status, Qwen start/stop/status, Laya status/retry-GPU, status snapshot (read-only:
  services, recent errors, GPU/RAM), Claude hand-off (start or continue a fixed session with a message and a model).
- **Laya** (part 1) at `127.0.0.1:8790`, `"model": "home"`. New question `effort: simple|hard` (Haiku/Sonnet),
  trained into `home-v3`; exam must stay ≥ 0.85 on intent.
- **Qwen** (`qwen.container`, Quadlet, GPU via CDI, llama.cpp server image pinned by digest, `127.0.0.1:8792`,
  not started at boot). Model file `~/.local/share/svengali-remote/qwen/Qwen3-1.7B-Q8_0.gguf`, read-only mount.
  Reply timeout 4 s → template.

**Request flow:** text → Laya (intent, room, effort; confidence) → value parser (percent, colour, temperature;
English, Hindi, Hinglish; Devanagari digits) → risk rule → act through the bridge → reply (Qwen or template).
- **Run now:** lights on/off/brightness/colour, lights/lock/thermostat queries, Jellyfin status.
- **Confirm first** (a Yes/No card): Jellyfin up/down, thermostat set, Qwen/Superwhisper toggle, any Claude hand-off.
- **Refuse, with where to go instead:** lock control (the lock is read-only), PC power, Remote Control on/off.
- **other**, low confidence (< 0.6), or a missing value → ask one short follow-up or offer the hand-off.
- Camera intent → "coming in part 5".

**UAT:** `tailscale serve --bg --http=80 http://127.0.0.1:8800` and `--http=8080 http://127.0.0.1:8801` (tailnet
only; created now, by this session, because Remote Control may not run `tailscale serve`). `deploy.sh test <branch>`
builds that branch into `localhost/app:test` and restarts `app-test`; `deploy.sh live` retags test → live.

## Tests (written first)
- Risk table: every intent maps to exactly one of run / confirm / refuse; refuse list is exact.
- Value parser: table of en/hi/hinglish phrases → values; out-of-range and missing values.
- Bridge: only listed actions; argv never contains unvalidated text except the hand-off message (passed as one argv
  item); unknown action → error; each action has a timeout.
- Templates: each intent × outcome has ≥ 3 wordings; every placeholder filled.
- Qwen fallback: slow or failing Qwen → template reply within 5 s.
- Chat memory: 2 h idle reset; "New chat".
- Auth: missing or other `Tailscale-User-Login` → 403.
- Learning log: rows kept only for unsure / handed-off / corrected; 30-day and 5 MB pruning.
- Live: phone UAT on :8080; "dim the hall to 30%" changes the bulbs; tailnet :8800/:8801/:8792 refused.
- Qwen exam: 30 structured results → replies checked for facts kept (values, room, outcome) and no invented actions.

## Out of scope
Real web app and Admin dashboard (part 3), profiles (4), camera (5), home panel (7), Marathi (8), voice, rename.
