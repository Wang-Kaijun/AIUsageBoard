"""Manage dedicated Chrome profiles for the usage readers."""

from contextlib import contextmanager
from pathlib import Path
import fcntl
import os
import re
import socket

from . import LoginRequired, SourceUnavailable


PROFILE_ROOT = Path.home() / "Library/Application Support/UsageBoard/quota-profiles"
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
NAMES = {"gemini": "gemini", "kimi": "kimi", "legacy": "grok-build", "weekly": "grok-build", "grok-bot": "grok-bot"}


def saved_gemini_profile(data):
    return (data / "Default" / "Preferences").is_file()


def login_needed(site="gemini"):
    if site == "kimi":
        return LoginRequired("请在 Kimi 插件设置中登录会员账号。", "Sign in from the Kimi plugin settings.")
    if site == "gemini":
        return LoginRequired("请双击「登录 Gemini 账户.command」，登录 Gemini 后再刷新。",
                             "Run 登录 Gemini 账户.command to sign in to Gemini, then refresh.")
    if site == "grok-bot":
        return LoginRequired("在插件目录运行 python3 -B -m usageboard_support.login grok-bot，登录 Grok Bot 使用的账号。",
                             "Run python3 -B -m usageboard_support.login grok-bot from the plugins folder.")
    return LoginRequired("请在 AIUsageBoard 插件目录运行 python3 -B -m usageboard_support.login grok-build，登录后再刷新。",
                         "From the AIUsageBoard plugins folder, run python3 -B -m usageboard_support.login grok-build to sign in.")


def chrome_owns_profile(data):
    # Chrome may still be shutting down, or a previous setup may have been
    # interrupted. Avoid forwarding command-line arguments to a live instance.
    lock = data / "SingletonLock"
    if not os.path.lexists(lock):
        return False
    try:
        host, pid = os.readlink(lock).rsplit("-", 1)
        names = {socket.gethostname().lower(), socket.gethostname().lower().split(".")[0]}
        if host.lower() not in names or not re.fullmatch(r"[1-9][0-9]*", pid):
            return True
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (OSError, ValueError):
        return True
    return True


@contextmanager
def locked_profile(site, setup=False):
    root = PROFILE_ROOT
    slot = root / NAMES[site]
    data = slot / "chrome-data"
    ready = slot / "initialized"
    lock = slot / "in-use.lock"
    if any(p.is_symlink() for p in (root, slot, data, lock, ready)):
        raise SourceUnavailable("用量专用资料目录异常。请检查其位置。", "Check the dedicated quota profile directory.")
    if setup:
        for folder in (root, slot, data):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    elif not data.is_dir() or not (ready.is_file() or (site == "gemini" and saved_gemini_profile(data))):
        raise login_needed(site)
    if not CHROME.is_file():
        raise SourceUnavailable("未找到 Google Chrome。", "Google Chrome is unavailable.")
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "rb") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SourceUnavailable("此账户正在登录或查询。", "The quota profile is signing in or refreshing.")
        if chrome_owns_profile(data):
            raise SourceUnavailable("专用登录窗口正在使用此资料。", "The quota sign-in window is still using this profile.")
        yield data, ready


def chrome_args(data):
    # Chrome normally clones and hard-links its own app on macOS to survive
    # updates. A short-lived quota browser does not need an app bundle clone.
    return [str(CHROME), "--user-data-dir=" + str(data), "--no-first-run", "--no-default-browser-check",
            "--disable-background-mode", "--disable-sync", "--disable-features=MacAppCodeSignClone"]
