"""Read the signed-in Cursor Agent's built-in monthly usage panel."""

from datetime import date
from pathlib import Path
import errno
import fcntl
import os
import pty
import re
import select
import shutil
import struct
import subprocess
import termios
import time

from . import LoginRequired, SourceUnavailable, quota_item, timestamp


ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[()][A-Za-z]|\x1b[78=>]")
READY = re.compile(r"shift\+tab to cycle", re.I)
USAGE_CHOICE = re.compile(r"^[ \t│]*[→›❯▶>][ \t]+/usage[ \t]+Show plan and on-demand usage\b", re.I | re.M)
PANEL_END = re.compile(r"View in dashboard:\s*(?:https?://)?cursor\.com/dashboard\b", re.I)
PERCENT_ROW = re.compile(r"^[ \t│]*(Included|Auto|API):?[ \t]+(\d+(?:\.\d+)?)%[ \t]+used\b", re.I | re.M)
AMOUNT = r"(\d[\d,]*(?:\.\d+)?)"
SPEND_ROW = re.compile(r"^[ \t│]*On-Demand:?[ \t]+\$" + AMOUNT + r"[ \t]*/[ \t]*\$" + AMOUNT + r"(?=[ \t│\n]|$)", re.I | re.M)
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
TERMINAL_QUERIES = (
    (b"\x1b]11;?\x07", b"\x1b]11;rgb:0000/0000/0000\x07"),
    (b"\x1b]11;?\x1b\\", b"\x1b]11;rgb:0000/0000/0000\x1b\\"),
    (b"\x1b[6n", b"\x1b[1;1R"),
    (b"\x1b[c", b"\x1b[?1;2c"),
)


def unavailable():
    return SourceUnavailable("Cursor CLI 未返回月度额度。可在 cursor-agent 中用 /usage 检查，或选择月度网页来源。",
                             "No monthly report from Cursor CLI. Check /usage in cursor-agent or select the monthly web source.")


def snapshot(panel, zh):
    if "Monthly plan and on-demand usage" not in panel:
        raise unavailable()
    rates = {label.lower(): float(value) for label, value in PERCENT_ROW.findall(panel)}
    items = []
    for row, key, label in [("auto", "grok-models", "Grok Build 模型" if zh else "Grok Build models"),
                            ("api", "grok-other", "其他模型" if zh else "Other models")]:
        if row in rates:
            items.append(quota_item(key, label, rates[row]))
    if not items and "included" in rates:
        items.append(quota_item("grok-plan", "套餐用量" if zh else "Plan usage", rates["included"]))
    spend = SPEND_ROW.search(panel)
    if spend:
        used, limit = (float(value.replace(",", "")) for value in spend.groups())
        if limit > 0:
            items.append(quota_item("grok-ondemand", "按量支出（美元）" if zh else "On-demand spend (USD)",
                                    used, limit, style="ratio"))
    if not items:
        raise unavailable()
    # The CLI gives a local calendar day with no hour or timezone.
    badge = "Cursor CLI"
    reset = re.search(r"\bResets[ \t]+([A-Z][a-z]{2})[ \t]+(\d{1,2})\b", panel)
    if reset and reset[1] in MONTHS:
        month, day = MONTHS.index(reset[1]) + 1, int(reset[2])
        try:
            date(2000, month, day)  # Validate the day, including February 29.
        except ValueError:
            pass
        else:
            badge = f"{month}月{day}日重置" if zh else f"Resets {reset[1]} {day}"
    header = re.search(r"\bUsage[ \t]*[•·|][ \t]*([A-Za-z][A-Za-z0-9 +\-]{0,45}?)(?=[ \t]{2,}|[│┃\r\n]|[ \t]+Resets\b|$)", panel, re.I)
    if header:
        plan = header[1].strip()
        badge = plan if badge == "Cursor CLI" else f"{plan} · {badge}"
    return {"updatedAt": timestamp(), "items": items, "badge": badge, "badgeColor": "yellow"}


def read_until(master, pattern, deadline, require_raw=False):
    frame = bytearray()
    matched = False
    text = ""
    while len(frame) < 256 * 1024:
        remaining = deadline - time.monotonic()
        if matched and not (termios.tcgetattr(master)[3] & (termios.ICANON | termios.ECHO)):
            return text
        if remaining <= 0:
            break
        if not select.select([master], [], [], min(0.05, remaining) if matched else remaining)[0]:
            continue
        try:
            data = os.read(master, 65536)
        except OSError as error:
            if error.errno == errno.EIO:
                break
            raise
        if not data:
            break
        offset = len(frame)
        frame.extend(data)
        # Terminal queries can straddle two reads. Reply once to each newly
        # completed query, including the background-color probe at startup.
        for query, reply in TERMINAL_QUERIES:
            if frame.find(query, max(0, offset - len(query) + 1)) != -1:
                os.write(master, reply)
        text = ANSI.sub("", frame.decode("utf-8", "replace")).replace("\r", "\n")
        matched = bool(pattern.search(text))
        if matched and not require_raw:
            return text
        if re.search(r"(?:not (?:signed|logged) in|(?:sign|log) in to (?:Cursor|Grok Build)|run [`']?cursor-agent login)", text, re.I):
            raise LoginRequired("请先在终端运行 cursor-agent login 登录 Grok Build，再刷新。",
                                "Sign in with cursor-agent login and refresh.")
        if any(message in text for message in ("Failed to load usage data", "Usage details are not available",
                                               "Workspace Trust Required")):
            break
    raise unavailable()


def monthly_usage(zh):
    home = Path.home()
    candidates = [home / ".local/bin/cursor-agent", shutil.which("cursor-agent"),
                  "/opt/homebrew/bin/cursor-agent", "/usr/local/bin/cursor-agent"]
    cli = next((str(p) for p in candidates if p and Path(p).is_file() and os.access(p, os.X_OK)), None)
    if not cli:
        raise SourceUnavailable("未找到 cursor-agent。安装 Cursor CLI，或选择月度网页来源。",
                                "Cursor CLI is unavailable. Install cursor-agent or select the monthly web source.")
    # Keep the caller's API keys and endpoint overrides out of the owner CLI.
    env = {k: os.environ[k] for k in ("HOME", "TMPDIR", "PATH", "USER", "LOGNAME") if k in os.environ}
    env.update(NO_OPEN_BROWSER="1", NODE_DISABLE_COMPILE_CACHE="1", TERM="xterm-256color",
               LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", COLUMNS="110", LINES="34")
    cwd = home / "Library/Caches/UsageBoard/grok-usage-workspace"
    deadline = time.monotonic() + 12.5
    try:
        cwd.mkdir(mode=0o700, parents=True, exist_ok=True)
        if cwd.is_symlink() or cwd.stat().st_uid != os.getuid() or cwd.stat().st_mode & 0o077 or any(cwd.iterdir()):
            raise SourceUnavailable("用量查询需要专用的空目录。请检查 AIUsageBoard 的 grok-usage-workspace 缓存。",
                                    "The quota workspace must be private and empty. Check AIUsageBoard's grok-usage-workspace cache.")
        return snapshot(usage_panel(cli, cwd, env, deadline), zh)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise unavailable() from exc


def usage_panel(cli, cwd, env, deadline):
    master, slave = pty.openpty()
    process = None
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 34, 110, 0, 0))
        def own_terminal():
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)

        # Cursor reads its controlling terminal. Closing the only master on
        # cancellation hangs up this terminal and its foreground process group.
        process = subprocess.Popen([cli, "--mode", "ask", "--skip-worktree-setup", "--trust"],
                                   cwd=cwd, env=env, stdin=slave, stdout=slave, stderr=slave, preexec_fn=own_terminal)
        os.close(slave)
        slave = -1
        # The first frame can precede raw input. Keep answering terminal
        # queries until the CLI is accepting input as individual keystrokes.
        read_until(master, READY, deadline, require_raw=True)
        os.write(master, b"/usage")
        # An unknown slash command can become a model prompt. Only select the
        # built-in command when the CLI explicitly highlights its quota action.
        read_until(master, USAGE_CHOICE, deadline)
        os.write(master, b"\r")
        return read_until(master, PANEL_END, deadline)
    finally:
        if slave != -1:
            os.close(slave)
        os.close(master)
        if process is not None:
            try:
                process.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=0.4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=0.4)
