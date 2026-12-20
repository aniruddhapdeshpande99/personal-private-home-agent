# Repo rules

## Privacy (applies to every file, commit message, plan, spec and log)

Never commit credentials or personal or identifying details. This repo may be shared or made public.

- **Never:** API keys, tokens, passwords, login codes, private keys; hostnames or tailnet names; IP or MAC
  addresses; device serials, device IDs or `/dev/*/by-id/` paths; emails or logins; names of people;
  locations, addresses, timezones; travel plans or when the home or PC is unattended; `/home/<user>/` paths.
- **Use placeholders:** `pc`, `pc.tailnet.ts.net`, `100.64.0.1`, `owner@example.com`, `~/...`, `%h/...`,
  `<your-camera>`, `sr-0000000`. Write "the owner", not a name.
- **Real values live outside git:** in `~/.config/svengali-remote/` (for example `bridge.env`), in
  environment variables, or filled in at install time (see `install-rc.sh`). Never in tracked files.
- Plans, specs and notes are written as if strangers will read them. Keep working notes with real values in
  `~/Misc/Agent_Notes/`, not in the repo.

## Pre-commit check

`tools/privacy_check.py` blocks commits with the patterns above (`tests/test_privacy_check.py` also checks
every tracked file). Turn the hook on once per clone:

    git config core.hooksPath .githooks

Real values to block (hostname, names, places) go one per line in `.git/info/private-words`. That file is
never tracked and is shared by all worktrees. Never bypass the hook with `--no-verify`; replace the value instead.
