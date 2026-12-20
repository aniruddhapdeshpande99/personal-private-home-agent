#!/usr/bin/env python3
"""Stand-in for `claude` in tests: `auth status` and an interactive `auth login`."""
import json
import os
import sys

args = sys.argv[1:]
log = os.environ.get("FAKE_CLAUDE_LOG")
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "email": "owner@example.com"}))
elif args[:2] == ["auth", "login"]:
    print("Opening browser to sign in…")
    print("If the browser didn't open, visit:")
    print("\x1b]8;;https://claude.ai/oauth/authorize?code=true&state=abc\x07https://claude.ai/oauth/authorize?code=true&state=abc\x1b]8;;\x07")
    sys.stdout.write("Paste code here if prompted > ")
    sys.stdout.flush()
    code = sys.stdin.readline().strip()
    if log:
        with open(log, "a") as f:
            f.write("code-received:" + ("yes" if code else "no") + "\n")
    if code == "GOOD-CODE":
        print("Login successful.")
        sys.exit(0)
    print("Invalid code")
    sys.exit(1)
else:
    sys.exit(2)
