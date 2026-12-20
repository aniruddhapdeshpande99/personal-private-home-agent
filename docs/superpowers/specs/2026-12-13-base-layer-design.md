# Base layer design (approved 2026-12-13)

## Why
The owner must reach this PC remotely
(Omarchy, LUKS, Wi-Fi, screen often locked) privately from an iPhone. The base
layer must work first; everything else
(Laya app with local model, buttons, camera, profiles) is built remotely later.

## Goals
- Tailnet access PC ↔ iPhone (Tailscale, personal tailnet `tailnet.ts.net`,
  PC = `pc`).
- Always-on Claude Code Remote Control in `~/Work`, self-restarting.
- A Claude-independent **Rescue page** (tailnet-only, owner-only): status, restart
  Remote Control, Claude re-login — the way back in if the Claude login lapses.
- Jellyfin reachable at `https://pc.tailnet.ts.net:8443`.
- Sentinel client `remote` (read, control, smartrent-read, smartrent-control).

## Non-goals (later chunks)
Laya chat app + local model, Claude tier-2 backup, buttons, camera, family profiles,
battery charge cap.

## Anti-goals
- Anything listening beyond the tailnet (no ufw change, no Funnel, no port forward).
- Anything that can lock the owner out for a month (reboot, Tailscale/Wi-Fi/RC stop,
  updates) being doable from the phone.
- Two processes refreshing the same Claude login (rotation revokes all tokens).
- Personal documents uploaded anywhere; the repo holds code and docs only.

## Constraints
No sudo once remote; RC needs a claude.ai subscription login (not API keys);
LUKS: a reboot = offline until return; Remote Control server mode exits after ~10 min
offline; Claude refresh token marked to expire 2026-12-24.

## Approaches
- **RC as a systemd user service (chosen):** restarts after the 10-minute exit and crashes.
- tmux session at login: nothing restarts it. Rejected.
- Interactive terminal: dies with the window. Rejected.
- Recovery: **fixed-action Rescue page (chosen)** vs web terminal (can do anything,
  including reboot — rejected) vs Termius/SSH (owner rejected).

## Design
1. `claude-rc.service` (user): `claude remote-control --name home` in `~/Work`,
   `--permission-mode default`, `--settings` pointing to a read-only file with
   allow-list (Read/Glob/Grep, `lights`, `jf`, `git status|diff|log`) and deny-list
   (reboot/shutdown/poweroff/suspend, `tailscale down|logout`, stopping/disabling
   tailscaled/NetworkManager/claude-rc, nmcli changes, omarchy update/pacman/yay, ufw,
   lights-sentinel revoke, git push --force, download-and-run, editing the settings).
   `Restart=always`. git push asks every time.
2. `~/Work/CLAUDE.md`: one readable command per step with a plain description;
   lights/jf usage; remote-use rules.
3. Rescue page: Python stdlib HTTP server on 127.0.0.1, `tailscale serve --https=8444`;
   refuses any `Tailscale-User-Login` but the owner; actions: status (RC unit state,
   `claude auth status`), restart RC, Claude login (pty `claude auth login`, shows link,
   pasted code goes straight to the prompt, never stored/logged). Own user service.
4. Login durability: try `claude setup-token` long-lived token for RC; else normal login
   + Rescue re-login.
5. Smoke tests: tailnet reach from iPhone; :8443 and :8444 answer on the tailnet; kill RC
   → back; Wi-Fi off 20 s → RC + Tailscale recover; deny-list refuses `reboot`; owner's
   phone test on mobile data.

## Left to the builder
Unit file details, Rescue page layout (mobile-first, plain), test structure.
