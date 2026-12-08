"""Read the authenticated Antigravity CLI's documented status-line payload."""

from pathlib import Path
from time import monotonic
import fcntl
import json
import os
import pty
import select
import shlex
import struct
import subprocess
import sys
import termios

from .cursor_cli import TERMINAL_QUERIES
from .google_plan import account_key, google_plan_name, remember_plan


def plan_name(value):
    if isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= 64:
        return google_plan_name(value) or value.strip()
    return None


def write_status(path):
    try:
        status = json.load(sys.stdin)
        key = account_key(status.get("email"))
        plan = plan_name(status.get("plan_tier"))
        if key and plan:
            temporary = path.with_suffix(".new")
            temporary.write_text(json.dumps({"account": key, "plan": plan}), encoding="utf-8")
            os.replace(temporary, path)
    except (OSError, ValueError, AttributeError):
        pass


def status_plan(cli, cwd, env, account, timeout):
    expected = account_key(account)
    if not expected:
        return None
    marker = Path(cwd) / "membership.json"
    settings = json.dumps({"statusLine": {"type": "command", "enabled": True, "command": shlex.join([
        "/usr/bin/env", "PYTHONPATH=" + str(Path(__file__).resolve().parents[1]),
        sys.executable, "-B", "-m", "usageboard_support.agy_plan", str(marker),
    ])}})
    deadline = monotonic() + timeout
    process = None
    try:
        master, slave = pty.openpty()
    except OSError:
        return None
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 28, 110, 0, 0))

        def own_terminal():
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

        process = subprocess.Popen([cli, "--settings", settings, "--log-file", str(Path(cwd) / "membership.log")],
                                   cwd=cwd, env=dict(env, TERM="xterm-256color"), stdin=slave,
                                   stdout=slave, stderr=slave, preexec_fn=own_terminal)
        os.close(slave)
        slave = -1
        tail = b""
        while monotonic() < deadline:
            if marker.is_file():
                status = json.loads(marker.read_text(encoding="utf-8"))
                if status.get("account") == expected:
                    plan = plan_name(status.get("plan"))
                    if plan:
                        remember_plan(account, plan)
                        return plan
            if process.poll() is not None:
                break
            if select.select([master], [], [], max(0, min(deadline - monotonic(), 0.15)))[0]:
                chunk = os.read(master, 32768)
                if not chunk:
                    break
                frame = tail + chunk
                for query, reply in TERMINAL_QUERIES:
                    if frame.find(query, max(0, len(tail) - len(query) + 1)) >= 0:
                        os.write(master, reply)
                tail = frame[-32:]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    finally:
        os.close(master)
        if slave != -1:
            os.close(slave)
        if process is not None:
            try:
                process.wait(timeout=0.4)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=0.4)
                except subprocess.TimeoutExpired:
                    pass
    return None


if __name__ == "__main__":
    write_status(Path(sys.argv[1]))
