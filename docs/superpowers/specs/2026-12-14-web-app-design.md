# Part 3: Safari web app (Chat · Home · Admin) — design

**Status:** approved by the owner on 2026-12-14 through the mocks (`docs/mocks/part3-web-app.html`,
`docs/mocks/part7-home-camera.html`) and "build and merge overnight after the lite egm review".

## Why
Part 2 gave a test chat page. Part 3 makes it the real phone app: one page
from a home-screen shortcut, with chat, direct home buttons (which keep working when Laya is down), and an Admin tab
that shows the system's health and has the safe fixes, so day-to-day problems don't need a Claude session.

## Goals
- One page at `http://pc` (test copy on `:8080`), three bottom tabs: **Chat · Home · Admin**. Each tab keeps
  its place; switching is one tap. Dark warm-orange look from the mocks, big tap targets, works one-handed in Safari.
- **Chat:** the part 2 chat, with Yes/No cards, quick buttons (All off, Door?, Temp, New chat) and an
  **"Open in Home"** link under lights replies that opens that room on the Home tab.
- **Home (basic):** per room (Hall, Bedroom): how many lights are on, On/Off, a brightness slider and the colour dots;
  All on / All off; the saved presets as chips (apply only). The door lock (read-only) and thermostat in the header.
  These buttons call the bridge directly: **they never go through Laya**, so they work when Laya is down.
- **Admin:** status cards for Remote Control, Laya (GPU/processor, Retry GPU), natural replies (Qwen toggle),
  Superwhisper, Jellyfin (Start/Stop), the PC (GPU memory, disk, memory, recent errors) and the learning log
  (count, size, Export). Restart and "Log in" for Claude open the Rescue page (`:8444`), which already does them safely.

## Non-goals (later parts)
- Room map with furniture and single lights (part 7). Camera snapshot and live view (part 5). Family profiles (part 4).
- Picking sessions other than `assist` from the app. Editing presets. Any new bridge power.

## Rules carried from part 2
- Owner header + Host/Origin checks on every route. No new bridge actions except reading what already exists.
- **Confirm first** (a Yes/No card): Jellyfin start/stop, Retry GPU, the Qwen toggle, any Claude hand-off.
- **Run now:** lights on/off/brightness/colour/presets/all (as in part 2's risk table).
- No personal data in the repo; the learning-log export downloads to the phone, it is never stored elsewhere.

## Decided details (builder's calls, recorded)
- One static `app/static/app.html` (HTML + CSS + plain JS, no build step, no framework). `test.html` is removed.
- New routes: `GET /api/home` (one `lights.status` read, shaped for the page), `POST /api/home` (room power,
  level, colour; all on/off; preset id), `GET /api/admin` (several status reads), `POST /api/admin` (returns a card
  for `laya.retry_gpu`, `jf.up`, `jf.down`), `GET /api/admin/export` (log rows as a JSON file).
- Chat replies for lights intents carry `"room"` so the page can show "Open in Home".
- The Rescue link is built from the page's own host name with port 8444.

## As built (review fixes)
- Quick buttons: All off, Door?, Temp, New chat. A tab can be opened from the link (`/#admin`) for shortcuts.
- Always-visible **Rescue** link in the header (no API call), opened in a new window like Export, so the
  home-screen app can't get stuck on another page.
- Status reads time out after 20 s (slow actions 120 s, hand-offs 300 s); Admin reads run in parallel; the page
  gives up after 10 s with "Can't reach the PC". If the bridge doesn't answer, Admin says states are unknown.
- Home locks its controls while a command is sent and re-reads after 2 s (cloud status lags). `/api/home` also
  returns each room's lights, ready for the part 7 map.
- Deferred: the mock's Sessions card (Claude app shows them) and the chat Snapshot button (part 5, camera).

## Done when
- Tests cover every new route (auth, direct actions, cards, Laya-down Home still works, export).
- Deployed to `:8080`, checked from the tailnet; a headless screenshot of each tab looks like the mocks.
- Sonnet whole-branch review, lite egm (Sonnet ×3), fixes test-first, then merge and `deploy.sh live`.
