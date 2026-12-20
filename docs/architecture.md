# svengali-remote — architecture (design history)

> **Read this first.** Sections 2-6 are the early draft and are **superseded** for the chat app by
> `docs/superpowers/specs/2026-12-14-app-core-design.md` (as built: a Unix-socket Python bridge with typed actions,
> the `app` container on host network, no SDK, no request spool). The dated decision sections below are the owner's
> record; where an older one disagrees with a newer one, the newer one wins.

Draft 2026-12-13. Moves to `~/Work/svengali-remote/docs/architecture.md` once the
spec is approved. Plain-text Mermaid so Claude Code can read it; GitHub renders it.

## 1. Network: who can reach what

```mermaid
flowchart LR
  subgraph Phone["iPhone"]
    Safari["Safari: web app"]
    Swiftfin["Swiftfin / Jellyfin app"]
    ClaudeApp["Claude iOS app"]
    TSapp["Tailscale app"]
  end

  subgraph Internet
    DERP["Tailscale DERP relay<br/>(nearest region, HTTPS 443) — fallback"]
    Anthropic["Anthropic API<br/>(Remote Control relay)"]
  end

  subgraph PC["Omarchy PC (home Wi-Fi, LUKS, screen may be locked)"]
    UFW["ufw: default deny incoming<br/>(unchanged)"]
    TSD["tailscaled<br/>tailscale serve"]
    APP["web app container<br/>127.0.0.1:8787"]
    JF["Jellyfin<br/>0.0.0.0:8096 (LAN-only in ufw)"]
    RC["claude-rc.service<br/>claude remote-control"]
  end

  TSapp -- "WireGuard (direct or via DERP)" --> TSD
  DERP -.-> TSD
  Safari -- "https://pc.tailnet.ts.net:443" --> TSD
  Swiftfin -- "https://pc.tailnet.ts.net:8443" --> TSD
  TSD -- "proxy to localhost" --> APP
  TSD -- "proxy to localhost" --> JF
  RC -- "outbound HTTPS only" --> Anthropic
  ClaudeApp -- "HTTPS" --> Anthropic
```

Rule: nothing listens beyond the tailnet. No ufw change, no port forward, no Funnel.

## 2. Components and trust boundaries on the PC

```mermaid
flowchart TB
  subgraph Tailnet["Trust: tailnet identity (Tailscale-User-Login must be the owner)"]
    Serve["tailscale serve :443 / :8443"]
  end

  subgraph Container["Rootless Podman container (uid = user via keep-id)"]
    Web["node:http server<br/>static page + SSE"]
    SDK["Claude Agent SDK<br/>fixed tool allow-list"]
    Req["writes request file"]
  end

  subgraph Mounts["Mounted into the container"]
    Remote["~/Remote (rw) — CLAUDE.md: home controller"]
    Home["~ (ro) — file access"]
    Sock["/run/lights-sentinel/sentinel.sock"]
    Tok["lights client 'remote' token<br/>(scopes read, control)"]
    Spool["~/.local/state/svengali-remote/requests (rw)"]
    Secret["podman secret: CLAUDE_CODE_OAUTH_TOKEN"]
  end

  subgraph Host["Host user systemd (outside the container)"]
    Path["remote-bridge.path<br/>watches requests/"]
    Bridge["remote-bridge (bash)<br/>allow-list: rc-on | rc-off | jf-up | jf-down | status"]
    RCsvc["claude-rc.service<br/>Restart=always"]
    JFcli["jf up --no-browser / jf down"]
    Status["status.json"]
  end

  Sentinel["lights-sentinel (system, root-owned key)<br/>SO_PEERCRED + HMAC + scopes + rate limits"]

  Serve --> Web
  Web --> SDK
  SDK --> Remote
  SDK --> Home
  SDK -- "lights --json" --> Sock --> Sentinel
  Web --> Req --> Spool --> Path --> Bridge
  Bridge --> RCsvc
  Bridge --> JFcli
  Bridge --> Status --> Web
```

Layers that each refuse on their own: tailnet ACL → identity header check in the
app → tool allow-list in the SDK → container mounts (ro home) → bridge allow-list →
sentinel scopes and rate limits.

## 3. Sequence: turn Remote Control on from the phone

```mermaid
sequenceDiagram
  participant P as iPhone Safari
  participant T as tailscale serve
  participant W as Web app (container)
  participant B as remote-bridge (host)
  participant S as claude-rc.service
  participant A as Claude iOS app
  P->>T: POST /api/rc {on}
  T->>W: + Tailscale-User-Login
  W->>W: login == owner? else 403
  W->>B: write requests/<id>.req = "rc-on"
  B->>B: allow-listed? else reject + log
  B->>S: systemctl --user start claude-rc
  S-->>A: session "home" appears (via Anthropic)
  B->>W: status.json {rc: running}
  W-->>P: RC on
```

## 4. Sequence: "dim the living room" from the chat page

```mermaid
sequenceDiagram
  participant P as iPhone Safari
  participant W as Web app
  participant C as Claude (Agent SDK, in container)
  participant L as lights CLI
  participant Z as lights-sentinel
  P->>W: POST /api/chat (SSE)
  W->>C: query(prompt, allowedTools)
  C->>L: lights room living brightness 30 --json
  L->>Z: signed request (client 'remote')
  Z->>Z: peercred uid, HMAC, scope control, rate limit
  Z-->>L: {"ok": true}
  L-->>C: ok
  C-->>W: streamed reply
  W-->>P: SSE tokens
```

## Open (to settle in the spec)
- Spike results: serve vs ufw, peercred through keep-id, long-lived token beside host login.
- Which tools the chat Claude gets (proposed: Read, Glob, Grep, Write/Edit in ~/Remote, Bash(lights:*)).

## 5. Chat agent tool design (DRAFT)

Engine: **Claude Agent SDK** (TypeScript, `@anthropic-ai/claude-agent-sdk`) inside the
container. Host settings are not loaded (`settingSources: []`); every call passes
`allowedTools` + `disallowedTools`, a `canUseTool` gate that denies anything not on
the list, and `maxTurns` (≈20). Custom tools are an in-process MCP server
(`createSdkMcpServer` + `tool()` with zod schemas). They call `lights` / the bridge
with `execFile` (argument array, never a shell).

| Tool | Kind | Input (validated) | Limit / why |
|---|---|---|---|
| Read, Glob, Grep | built-in | paths | home mounted **ro**; secrets dirs not mounted |
| Write, Edit | built-in | paths | only `~/Remote` is writable (mount) |
| `lights_status` | custom | `cached?: bool` | sentinel scope `read` |
| `lights_set` | custom | `target` (name), `attr` ∈ power/brightness/color/white, `value` checked per attr | scope `control`; sentinel rate limits |
| `lights_preset` | custom | `name` | apply only (no save/rename/remove) |
| `lights_all` | custom | `on`/`off` | |
| `lights_pause` | custom | `pause`/`resume` | the "stop everything" switch |
| `remote_control` | custom | `on`/`off`/`status` | same bridge allow-list as the buttons |
| `jellyfin` | custom | `up`/`down`/`status` | same bridge allow-list; never scans |

Denied outright: **Bash**, WebFetch, WebSearch, Task/subagents, NotebookEdit, any MCP
server not listed. Reason: a file it reads could carry injected instructions; with no
shell and no network tool, the worst it can do is the typed actions above, which the
bridge and sentinel limit again. Thermostat/switches (SmartRent) left out of v1 (ask).
Every tool call is logged (one journal line: tool, args, result code).

Why not LangChain / Deep Agents (LangGraph): they would mean rebuilding file tools,
permissions and the agent loop that the SDK already has (it is Claude Code's own loop),
more dependencies, and per-token API billing. Trade-off: tied to Claude models —
fine here. (A local-model voice coordinator later may want a different harness.)

Auth caveat (spike): the SDK with a subscription token (`claude setup-token`) is for
the owner's own use; if that is not allowed or fails, the chat page runs the Claude
Code CLI itself (`claude -p --output-format stream-json`) with the same tool lists —
same design, different launcher.

## 6. Home cam, on demand (DRAFT)

One USB webcam on the host, read with ffmpeg.

- The container never gets the camera. The **host bridge** owns it, with three more
  allow-listed actions: `cam-snap` (one JPEG), `cam-live-on`, `cam-live-off`.
- Live = ffmpeg writing `latest.jpg` about 2 times a second (`-update 1`) into
  `$XDG_RUNTIME_DIR/svengali-remote/cam/` (tmpfs: nothing saved to disk, gone on reboot);
  the page polls it through the app, so the same identity check covers it. No video
  server, no new port.
- Off by default. `cam-live` is a transient user unit with `RuntimeMaxSec=300`, so it
  stops on its own after 5 minutes; switching it on again restarts the timer.
- Every on/off/snap logged (journal).
- Spike: device access from the user service while the screen is locked.
- Chat tool `camera` (snap only) optional — Claude could describe a snapshot. Default: off.

## 5b. Full home control (user, 2026-12-13): reuse svengali-lights' backend

The chat agent gets the whole home, through the existing `lights` CLI + sentinel
(no new backend). New sentinel client `remote` with scopes
`read,control,smartrent-read,smartrent-control` — NOT `smartrent-login`
(no passwords/2FA through the chat). Added tools (all `execFile lights … --json`):

| Tool | Input (validated) | Backed by |
|---|---|---|
| `home_status` | — | `lights status`, `lights thermostat`, `lights lock` |
| `thermostat` | `mode` ∈ heat/cool/auto/off · `fan` ∈ auto/on · `heat`/`cool` integer °F in CLI range · `on`/`off` | `lights thermostat …` (2°F Auto gap + allowed values enforced by CLI and sentinel) |
| `switch_set` | `name`, `power` ∈ on/off/toggle | `lights set <switch> power …` |
| `lock_status` | — | `lights lock` — read-only; the sentinel can never send a lock command |

Readings from SmartRent are "last known";
the tool says so. Not exposed: scan, config, home/room edit, preset save/rename/remove,
smartrent login/logout.


_The dated decision log is kept in the private repository._
