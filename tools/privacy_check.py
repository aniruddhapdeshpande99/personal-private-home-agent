#!/usr/bin/env python3
"""Block commits that carry secrets or personal details. Standard library only.

  privacy_check.py --staged   check the staged version of staged files (the pre-commit hook)
  privacy_check.py --all      check every tracked file

Real values (hostname, names, places) go one per line in .git/info/private-words:
never tracked, shared by all worktrees, and matched case-insensitively.
"""
import ipaddress
import re
import subprocess
import sys
from pathlib import Path

RULES = [
    ("secret key", re.compile(r"sk-ant-[\w-]{8,}|tskey-[\w-]{8,}|\bgh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{20,}"
                              r"|\bAKIA[0-9A-Z]{16}\b|\bhf_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("tailnet name", re.compile(r"\.tail[0-9a-f]{4,}\.ts\.net", re.I)),
    ("tailscale ip", re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b(?!/)")),
    ("lan ip", re.compile(r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")),
    ("mac address", re.compile(r"\b[0-9a-f]{2}(?::[0-9a-f]{2}){5}\b", re.I)),
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}\b", re.I)),
    ("home path", re.compile(r"/(?:home|Users)/(?!<)[a-z_][\w.-]*/", re.I)),
    ("device id path", re.compile(r"/dev/(?:v4l|disk|serial)/by-id/(?!usb-<)[^\s\"'`]+")),
]
PLACEHOLDER_IPS = {"100.64.0.0", "100.64.0.1"}
OK_EMAIL = re.compile(r"@(?:example\.(?:com|org|net)|[\w.-]+\.invalid|users\.noreply\.github\.com|anthropic\.com)$", re.I)
SKIP = re.compile(r"(?:^|/)(?:uv\.lock|[^/]+\.(?:png|jpe?g|gif|ico|webp|gguf|safetensors))$")


def find(text, words):
    """[(line number, rule name)] for every problem in text."""
    out = []
    lowered = [w.lower() for w in words if w.strip()]
    for n, line in enumerate(text.splitlines(), 1):
        for name, rx in RULES:
            for m in rx.finditer(line):
                hit = m.group(0)
                if name == "tailscale ip" and hit in PLACEHOLDER_IPS:
                    continue
                if name == "email" and OK_EMAIL.search(hit):
                    continue
                if name == "lan ip":
                    try:
                        ipaddress.ip_address(hit)
                    except ValueError:
                        continue
                out.append((n, name))
                break
        if any(w in line.lower() for w in lowered):
            out.append((n, "private word"))
    return out


def private_words(root):
    common = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=root, capture_output=True, text=True).stdout.strip()
    f = (Path(root) / common / "info" / "private-words") if common else None
    return f.read_text().splitlines() if f and f.is_file() else []


def scan(root, files, words, read=None):
    """[(path, line, rule)] across files; read(path) -> text (default: the working copy)."""
    read = read or (lambda p: (Path(root) / p).read_text(encoding="utf-8"))
    found = []
    for p in files:
        if SKIP.search(p):
            continue
        try:
            text = read(p)
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        found += [(p, n, rule) for n, rule in find(text, words)]
    return found


def main(argv):
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
    git = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True, check=True).stdout
    if "--all" in argv:
        files, read = git("ls-files").decode().split("\n"), None
    else:
        files = git("diff", "--cached", "--name-only", "--diff-filter=ACMR").decode().split("\n")
        read = lambda p: git("show", f":{p}").decode("utf-8")
    found = scan(root, [f for f in files if f], private_words(root), read)
    for p, n, rule in found:
        print(f"{p}:{n}: {rule}", file=sys.stderr)  # never print the matched text
    if found:
        print("Blocked: replace these with placeholders (see CLAUDE.md, 'Privacy').", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
