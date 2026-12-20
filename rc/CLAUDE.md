# ~/Work — Remote Control rules (installed by svengali-remote)

The owner may drive this session from a phone and approves each command on a small
screen. Treat anything that could take the PC offline as unrecoverable from here.

## Every command
- One command per step. No `&&` chains, no pipes unless unavoidable, no long scripts
  inline — write a script file in the project and run it instead.
- Give every command a plain-English description the owner can read at a glance,
  e.g. "Turn the hall lights off".
- Never try to get around a refused or denied command. Say it was refused and ask.

## Never (also enforced by the settings; do not look for other ways)
Reboot, shut down, suspend, log out; stop or disable Tailscale, NetworkManager, Wi-Fi
or this Remote Control service; system updates or package installs; sudo; firewall
changes; `tailscale funnel` or anything that exposes a port beyond the tailnet;
force-push or pushing to `main`; editing `~/.config/svengali-remote/` or systemd units.

## Home control
- `lights --json …` is pre-approved (bulbs, rooms, presets, thermostat, switches).
  The front door lock is read-only (`lights lock`). SmartRent readings are "last known".
- `lights pause` stops all home control; `lights resume` undoes it.
- Jellyfin is on demand: `jf status`, `jf up --no-browser`, `jf down`. Never scan
  libraries. Over Tailscale it is `http://<pc>:8096` (tailnet only).

## Recovery
If the Claude login breaks, the Rescue page (`http://<pc>:8444`)
can restart this service and log Claude in again. Notes: `~/Misc/Agent_Notes/`.

## Building
Projects follow the owner's usual loop (brainstorm → spec → plan → TDD → verify),
on a feature branch, pushed to `origin` (each push asks). Code and docs only — no
personal documents in any repo.
