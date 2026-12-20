# Base layer (remaining) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (owner's choice: native, inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the base layer: Rescue page live on the tailnet, Jellyfin on the tailnet, Claude login that survives long remote use, and smoke tests.

**Architecture:** Rescue = `rescue/rescue.py` (stdlib HTTP, 127.0.0.1:8781) as a user service, published by `tailscale serve` on :8444; Jellyfin published on :8443. Remote Control (`claude-rc.service`) is already installed and smoke-tested.

**Tech Stack:** Python 3 stdlib, systemd user units, Tailscale 1.104.7 (`tailscale serve`), bash.

**Spec:** `docs/superpowers/specs/2026-12-13-base-layer-design.md`

## Global Constraints
- Nothing listens beyond the tailnet: services bind 127.0.0.1; no ufw change; never `tailscale funnel`.
- Rescue owner login: `the Tailscale login of this PC's owner`.
- PC tailnet name: `pc.tailnet.ts.net`. Ports: 8443 Jellyfin, 8444 Rescue; 443 reserved for the Laya app.
- Never print, log or commit Claude tokens or login codes.
- No sudo needed for anything below; passwordless sudo is turned OFF for remote use.
- Commits use the repo identity (svengali / backup@svengali.invalid); no personal details in the repo.

## Review Focus
1. A pasted code with spaces/newline around it → accepted (stripped). Test in Task 1.
2. Tapping "Log Claude in" twice → only one login process alive. Test in Task 1.
3. Credentials file missing or unreadable → page still renders, expiry shows "?". Test in Task 1.
4. `claude auth status` fails or prints junk → "unknown", page still renders. Test in Task 1.
5. Rescue reachable other than through serve → it binds 127.0.0.1 only. Test in Task 2.

---

### Task 1: Rescue robustness

**Files:** Modify `rescue/rescue.py`; Test `tests/test_rescue.py`

**Interfaces:** Produces `App.login_count()` → number of live `Login` processes (0/1), for the test.

- [ ] **Step 1: Write failing tests**
  - `test_code_whitespace_stripped`: start login, POST `code=%20GOOD-CODE%0A` → page has "Login successful".
  - `test_double_start_keeps_one_login`: POST `/login/start` twice → `app.login_count() == 1`.
  - `test_missing_credentials_still_renders`: App with a nonexistent credentials path → 200, page contains "until ?".
  - `test_auth_status_junk_is_unknown`: App with `claude_cmd=["/bin/echo"]` → page contains "unknown".
- [ ] **Step 2:** `python3 -m unittest tests/test_rescue.py` → the new tests FAIL (login_count missing).
- [ ] **Step 3:** Add `login_count()`; fix whatever else the tests expose.
- [ ] **Step 4:** Tests PASS.
- [ ] **Step 5:** Commit `fix: rescue robustness (review focus)`.

### Task 2: Install Rescue as a service

**Files:** Create `rescue/rescue.service`, `install-rescue.sh`; Modify `rc/rc-settings.json`, `tests/test_rc_config.py`; Test `tests/test_install.py`

**Interfaces:** Consumes `rescue.main()` reading `~/.config/svengali-remote/rescue.json` `{"owner": "...", "port": 8781}`.

- [ ] **Step 1: Failing tests**
  - `test_rc_config`: MUST_DENY gains `Edit(~/.local/share/svengali-remote/**)` and `Write(~/.local/share/svengali-remote/**)`.
  - `test_install.test_unit_binds_local_and_restarts`: `rescue/rescue.service` has `Restart=always` and runs `%h/.local/share/svengali-remote/rescue.py`; `rescue.py` `main()` passes host `"127.0.0.1"` (grep).
- [ ] **Step 2:** Tests FAIL.
- [ ] **Step 3:** Write unit (`python3 -I`, PATH like claude-rc), settings entries, `install-rescue.sh` (runs tests; copies `rescue.py` to `~/.local/share/svengali-remote/` mode 555; writes `rescue.json` mode 600 if absent; enables + restarts unit).
- [ ] **Step 4:** Tests PASS; run `./install-rescue.sh`; `curl -s -H 'Tailscale-User-Login: the Tailscale login of this PC's owner' http://127.0.0.1:8781/ | grep -c Rescue` → 1; without header → 403. Reinstall RC settings (`./install-rc.sh`).
- [ ] **Step 5:** Commit `feat: install Rescue as a user service`.

### Task 3: Publish on the tailnet

**Files:** Create `serve.sh`

- [ ] **Step 1:** Owner enables HTTPS certificates (admin console → DNS). Check: `tailscale status --json` `CertDomains` contains `pc.tailnet.ts.net`.
- [ ] **Step 2:** `serve.sh`: `tailscale serve --bg --https=8444 http://127.0.0.1:8781` and `tailscale serve --bg --https=8443 http://127.0.0.1:8096`; then `tailscale serve status`. Never funnel.
- [ ] **Step 3:** Verify from the PC over the tailnet: `curl -s https://pc.tailnet.ts.net:8444/` → Rescue page (serve adds the owner's login); `jf status`, and if up, `curl -sI …:8443/` → 302/200. `tailscale funnel status` shows nothing public.
- [ ] **Step 4:** Commit `feat: tailnet-only serve for Rescue and Jellyfin`.

### Task 4: Login that survives long remote use

- [ ] **Step 1:** Owner runs `claude setup-token` in their terminal; saves the token with `install -m 600 /dev/stdin ~/.config/svengali-remote/rc-token` (paste). Never shown to Claude.
- [ ] **Step 2:** Test: `CLAUDE_CODE_OAUTH_TOKEN=$(cat …) claude remote-control --name rc-token-test` in a throwaway dir for 20 s; journal shows "Connected" → adopt: unit gets `EnvironmentFile=` with the token (test in `test_rc_config` that the unit references the file only if Step 2 passed). Fail → keep the normal login; record in docs.
- [ ] **Step 3:** End-to-end Rescue login on the phone: run a second Rescue on :8782 with `CLAUDE_CONFIG_DIR=<throwaway>`, serve it on :8445, owner signs in from the iPhone; page says "Login successful"; then `claude auth logout` in the throwaway dir, stop it, `tailscale serve --https=8445 off`, delete the dir.
- [ ] **Step 4:** Commit docs of the outcome.

### Task 5: Smoke tests and remote checklist

**Files:** Create `smoke.sh`

- [ ] **Step 1:** `smoke.sh` checks: claude-rc active; Rescue 200 for owner / 403 otherwise; serve config has 8443/8444 only; no funnel; deny canary refused.
- [ ] **Step 2:** Wi-Fi drop (owner at home): `nmcli radio wifi off; sleep 20; nmcli radio wifi on` run by the owner; within 2 min `smoke.sh` passes and RC journal shows "Connected".
- [ ] **Step 3:** Owner phone test on mobile data: Claude app → home → `lights status`; Safari → :8444 Rescue shows "logged in"; tap Restart → RC back.
- [ ] **Step 4:** Checklist: passwordless sudo off (`omarchy sudo passwordless --disable`), laptop on AC, lid open or closed on AC, no `omarchy update`.
- [ ] **Step 5:** Commit.

### Task 6: Verify, review, merge
- [ ] superpowers:verification-before-completion (all tests, smoke.sh), egm review of the branch, fix findings, merge `base-layer` → `main` after green.
