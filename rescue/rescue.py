#!/usr/bin/env python3
"""Rescue page: the way back in when Claude can't help.

Tailnet-only (behind `tailscale serve`), owner-only, three fixed actions:
status, restart Remote Control, and log Claude in again. Standard library only.
"""
import datetime
import html
import json
import os
import pathlib
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RC_UNIT = "claude-rc.service"
LINK_RE = re.compile(r"https://claude\.ai/oauth/authorize[^\s\x07\x1b]*")
CODE_RE = re.compile(r"^[A-Za-z0-9#_.~\-]{1,512}$")
LOGIN_TIMEOUT = 600  # a login left waiting for a code is killed after 10 minutes


def extract_link(text):
    m = LINK_RE.search(text)
    return m.group(0) if m else None


def run_systemctl(*args):
    try:
        p = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown", 127
    return p.stdout.strip(), p.returncode


def login_warning(days_left):
    if days_left is None:
        return '<p class="m">Login end date unknown. If Remote Control is down, Log Claude in (button below).</p>'
    if days_left <= 0:
        return '<p class="m">Login has ended. Log Claude in (button below).</p>'
    if days_left < 7:
        return '<p class="m">Login ends within 7 days. Log Claude in again soon (button below).</p>'
    return ""


class Login:
    """One `claude auth login` on a pty; the pasted code goes straight to it."""

    def __init__(self, cmd):
        self.out = ""
        self.rc = None
        self.started = time.time()
        master, slave = os.openpty()
        env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
        env["BROWSER"] = "/bin/false"  # no browser on this side; we show the link instead
        self.proc = subprocess.Popen(cmd + ["auth", "login"], stdin=slave, stdout=slave,
                                     stderr=slave, start_new_session=True, close_fds=True, env=env)
        os.close(slave)
        self.master = master
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                data = os.read(self.master, 4096)
            except OSError:
                break
            if not data:
                break
            self.out = (self.out + data.decode("utf-8", "replace"))[-20000:]
        self.rc = self.proc.wait()

    @property
    def link(self):
        return extract_link(self.out)

    def send_code(self, code):
        try:
            os.write(self.master, code.encode() + b"\r")
            return True
        except OSError:
            return False

    def wait(self, seconds):
        try:
            self.rc = self.proc.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            pass
        return self.rc

    def kill(self):
        if self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)  # session leader: take helpers with it
            except OSError:
                self.proc.kill()
            self.proc.wait()
        try:
            os.close(self.master)
        except OSError:
            pass


class App:
    def __init__(self, owner, claude_cmd, credentials, systemctl=run_systemctl):
        self.owner = owner
        self.claude_cmd = list(claude_cmd)
        self.credentials = pathlib.Path(credentials)
        self.systemctl = systemctl
        self.token = secrets.token_urlsafe(24)
        self.login = None
        self.message = ""
        self.lock = threading.Lock()

    # --- state -----------------------------------------------------------
    def expiry(self):
        try:
            o = json.loads(self.credentials.read_text()).get("claudeAiOauth", {})
            if not isinstance(o, dict):
                return {}
        except (OSError, ValueError, AttributeError):
            return {}
        fmt = lambda ms: datetime.datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M")
        out = {k: fmt(o[k]) for k in ("expiresAt", "refreshTokenExpiresAt")
               if isinstance(o.get(k), (int, float))}
        if "refreshTokenExpiresAt" in out:
            out["daysLeft"] = (o["refreshTokenExpiresAt"] / 1000 - time.time()) / 86400
        return out

    def auth_status(self):
        try:
            p = subprocess.run(self.claude_cmd + ["auth", "status", "--json"],
                               capture_output=True, text=True, timeout=30)
            d = json.loads(p.stdout)
            return "logged in" if d.get("loggedIn") else "NOT logged in"
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            return "unknown"

    def login_state(self):
        lg = self.login
        if lg is None:
            return None
        if lg.rc is None and time.time() - lg.started > LOGIN_TIMEOUT:
            lg.kill()
            self.message = "Login timed out. Start again."
            self.login = None
            return None
        return lg

    def login_count(self):
        lg = self.login
        return int(lg is not None and lg.proc.poll() is None)

    # --- actions ---------------------------------------------------------
    def restart_rc(self):
        try:
            _, rc = self.systemctl("restart", RC_UNIT)
        except Exception:
            rc = 127
        self.message = "Remote Control restarted." if rc == 0 else f"Restart failed (exit {rc})."

    def start_login(self):
        with self.lock:
            self.cancel_login()
            self.login = Login(self.claude_cmd)
            self.message = "Login started: open the link below."

    def submit_code(self, code):
        lg = self.login_state()
        if lg is None:
            self.message = "No login in progress."
            return
        if not CODE_RE.match(code):
            self.message = "That doesn't look like a login code."
            return
        if lg.proc.poll() is not None or not lg.send_code(code):
            lg.kill()
            self.login = None
            self.message = "That login had already ended. Start again."
            return
        rc = lg.wait(60)
        lg.out = lg.out.replace(code, "•••")  # the pty echoes input; never keep the code
        if rc == 0:
            self.message = "Login successful. Remote Control restarted."
            self.systemctl("restart", RC_UNIT)
            self.login = None
        elif rc is None:
            self.message = "Code sent; still waiting for Claude. Refresh in a moment."
        else:
            self.message = f"Login failed (exit {rc}). Start again."
            self.login = None

    def cancel_login(self):
        if self.login is not None:
            self.login.kill()
            self.login = None

    # --- page ------------------------------------------------------------
    def page(self):
        e = html.escape
        try:
            state, _ = self.systemctl("is-active", RC_UNIT)
        except Exception:
            state = "unknown"
        exp = self.expiry()
        t = e(self.token)
        form = lambda action, label, extra="": (
            f'<form method="post" action="{action}"><input type="hidden" name="t" value="{t}">'
            f'{extra}<button>{e(label)}</button></form>')
        lg = self.login_state()
        login_html = form("/login/start", "Log Claude in")
        if lg is not None:
            link = lg.link
            login_html = (
                (f'<p>1. Open: <a href="{e(link)}" target="_blank" rel="noopener">{e(link)}</a></p>'
                 if link else "<p>Waiting for Claude's sign-in link… refresh.</p>")
                + "<p>2. Approve, copy the code, paste it here:</p>"
                + form("/login/code", "Send code",
                       '<input name="code" autocomplete="off" autocapitalize="off" spellcheck="false" required>')
                + form("/login/cancel", "Cancel"))
        return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Rescue</title>
<style>body{{font:16px system-ui;margin:1rem;max-width:40rem}}button{{font-size:1rem;padding:.6rem 1rem;margin:.3rem 0}}
input{{font-size:1rem;width:100%;padding:.5rem}}a{{word-break:break-all}}.m{{background:#ffe9c7;padding:.5rem}}</style>
</head><body><h1>Rescue</h1>
{f'<p class="m">{e(self.message)}</p>' if self.message else ''}
<p>Remote Control: <b>{e(state)}</b></p>
<p>Claude: <b>{e(self.auth_status())}</b></p>
<p>Access token until {e(exp.get('expiresAt', '?'))} (renews itself)<br>
Login valid until <b>{e(exp.get('refreshTokenExpiresAt', '?'))}</b></p>
{login_warning(exp.get('daysLeft'))}
{form('/restart', 'Restart Remote Control')}
<h2>Claude login</h2>{login_html}
<p><a href="/">Refresh</a></p></body></html>"""


def make_server(app, host, port):
    class Handler(BaseHTTPRequestHandler):
        server_version = "rescue"
        sys_version = ""

        def log_message(self, fmt, *args):  # method, path and who; never bodies
            sys.stderr.write(f"{self.command} {self.path} by {self.headers.get('Tailscale-User-Login')}\n")

        def _send(self, status, body="", location=None):
            data = body.encode()
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _owner(self):
            if self.headers.get("Tailscale-User-Login") != app.owner:
                self._send(403, "Forbidden")
                return False
            return True

        def do_GET(self):
            if not self._owner():
                return
            if self.path != "/":
                return self._send(404, "Not found")
            self._send(200, app.page())

        def do_POST(self):
            if not self._owner():
                return
            n = min(int(self.headers.get("Content-Length") or 0), 4096)
            form = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", "replace"))
            if not secrets.compare_digest(form.get("t", [""])[0], app.token):
                return self._send(403, "Forbidden")
            actions = {
                "/restart": app.restart_rc,
                "/login/start": app.start_login,
                "/login/code": lambda: app.submit_code(form.get("code", [""])[0].strip()),
                "/login/cancel": app.cancel_login,
            }
            if self.path not in actions:
                return self._send(404, "Not found")
            actions[self.path]()
            self._send(303, "", location="/")

    return ThreadingHTTPServer((host, port), Handler)


def main():
    cfg_path = pathlib.Path("~/.config/svengali-remote/rescue.json").expanduser()
    cfg = json.loads(cfg_path.read_text())
    home = pathlib.Path.home()
    app = App(
        owner=cfg["owner"],
        claude_cmd=[cfg.get("claude", str(home / ".local/state/omarchy/agent-accounts/bin/claude"))],
        credentials=home / ".claude/.credentials.json",
    )
    make_server(app, "127.0.0.1", int(cfg.get("port", 8781))).serve_forever()


if __name__ == "__main__":
    main()
