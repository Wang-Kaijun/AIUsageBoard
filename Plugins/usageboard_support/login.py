"""Set up one explicitly selected AIUsageBoard account."""

from pathlib import Path
import argparse
import json
import os
import re
import socket
import subprocess
import sys
from time import monotonic, sleep

from . import QuotaError
from . import profile
from .profile import chrome_args, locked_profile


PLUGINS = Path(__file__).resolve().parent.parent


def settings(script):
    config = Path.home() / "Library/Application Support/UsageBoard/config.json"
    try:
        rows = json.loads(config.read_bytes())["plugins"]
        row = next((r for r in rows if r.get("enabled", True) and
                    Path(r.get("executablePath", "")).name == script), {})
        return row.get("parameterValues", {})
    except (OSError, KeyError, ValueError):
        return {}


def destination(name):
    if name == "grok-bot":
        return "grok-bot", "https://cursor.com/dashboard/spending", "REQUIRE_WEB=1"
    params = settings(name + "-usage-plugin.py")
    if name == "gemini":
        account = str(params.get("ACCOUNT_INDEX", "")).strip()
        if account and not re.fullmatch(r"[0-9]{1,3}", account):
            raise ValueError("请先在 AIUsageBoard 中检查 Google 账号序号。")
        url = "https://gemini.google.com/" + (f"u/{int(account)}/" if account else "") + "usage"
        return "gemini", url, f"ACCOUNT_INDEX={account}"
    view = params.get("PLAN_VIEW", "legacy")
    if view == "weekly":
        return "weekly", "https://grok.com/dashboard/usage", "PLAN_VIEW=weekly"
    if view == "legacy":
        return "editor", None, "PLAN_VIEW=legacy"
    if view == "legacy-web":
        return "legacy", "https://cursor.com/dashboard/spending", "PLAN_VIEW=legacy-web"
    raise ValueError("请先在 AIUsageBoard 中选择 Grok Build 套餐。")


def gemini_gui_owner(data):
    """Identify a foreground-capable Chrome launched with this exact private profile."""
    try:
        owner = os.readlink(data / "SingletonLock")
        host, pid = owner.rsplit("-", 1)
        local = socket.gethostname().lower()
        if host.lower() not in {local, local.split(".")[0]} or not re.fullmatch(r"[1-9][0-9]*", pid):
            return None
        command = subprocess.run(["/bin/ps", "-ww", "-p", pid, "-o", "command="],
                                 capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    executable = str(profile.CHROME) + " "
    flag = " --user-data-dir=" + str(data) + " "
    if not command.startswith(executable) or flag not in command + " " or " --headless" in command or " --type=" in command:
        return None
    return owner


def finish_gemini_window(data, owner, mode):
    script = Path(__file__).with_name("gemini_windows.js")
    result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", str(script), str(data), owner, mode],
                            stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError("无法确认专用窗口已关闭。请在 Gemini 专用窗口按 ⌘Q，再双击登录工具。")
    deadline = monotonic() + 12
    while gemini_gui_owner(data) == owner:
        if monotonic() >= deadline:
            raise RuntimeError("专用 Chrome 仍在退出，请稍后再双击登录工具。")
        sleep(0.2)


def open_gemini_window(data, url):
    process = subprocess.Popen([*chrome_args(data), "--new-window", url], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = monotonic() + 10
    while process.poll() is None:
        owner = gemini_gui_owner(data)
        if owner and owner.rsplit("-", 1)[1] == str(process.pid):
            finish_gemini_window(data, owner, "new")
            break
        if monotonic() >= deadline:
            raise RuntimeError("未能识别专用 Chrome。请在它的窗口按 ⌘Q 后重试。")
        sleep(0.2)
    if process.wait(timeout=12) != 0:
        raise RuntimeError("专用 Chrome 未能正常退出。请重新运行登录工具。")


def resume_gemini(title, param):
    root = profile.PROFILE_ROOT
    slot = root / "gemini"
    data = slot / "chrome-data"
    if any(path.is_symlink() for path in (root, slot, data, slot / "initialized", slot / "in-use.lock")):
        raise RuntimeError("专用资料目录异常，请检查其位置。")
    owner = gemini_gui_owner(data)
    if owner:
        print("正在接续上次登录。如果专用窗口仍开着，看到 Gemini 用量后关掉窗口即可。", flush=True)
        finish_gemini_window(data, owner, "resume")
    if profile.saved_gemini_profile(data):
        print("正在用已保存的 Gemini 会话验证额度。", flush=True)
        return verify_usage("gemini", title, param)
    return False


def sign_in(name, title):
    site, url, param = destination(name)
    if site == "editor":
        print(f"{title} 使用本机 Cursor CLI，正在验证当前登录账号的月度额度。", flush=True)
        return verify_usage(name, title, param)
    if site == "gemini" and resume_gemini(title, param):
        return True
    with locked_profile(site, setup=True) as (data, ready):
        if site == "gemini":
            print("即将打开 Gemini 专用窗口。看到官网用量后直接关掉这个窗口，工具会自动验证。", flush=True)
            open_gemini_window(data, url)
        else:
            print(f"即将打开 {title} 的专用登录窗口。看到官网用量数字后，在这个窗口按 ⌘Q 正常退出。"
                  "工具会自动验证后台读取。", flush=True)
            proc = subprocess.Popen([*chrome_args(data), "--new-window", url], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            if proc.wait() != 0:
                raise RuntimeError("专用窗口未正常退出，请重新运行登录工具。")
            ready.touch(mode=0o600)
    return verify_usage(name, title, param)


def verify_usage(name, title, param):
    script = PLUGINS / (name + "-usage-plugin.py")
    deadline = monotonic() + 18
    while True:
        result = subprocess.run([sys.executable, "-B", str(script), "--live", "--usageboard-param", param],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=16)
        payload = json.loads(result.stdout)
        if payload.get("items"):
            print(f"{title} 后台读取成功，共 {len(payload['items'])} 项用量。", flush=True)
            if name == "gemini":
                print("点 Gemini 卡片的刷新按钮即可立即显示，自动刷新也会更新。", flush=True)
            return True
        error = payload.get("error", "")
        if name != "gemini" or error != "此账户正在登录或查询。" or monotonic() >= deadline:
            print(f"{title} 本次用量验证未成功。{error}", flush=True)
            return False
        sleep(0.4)


def main(argv=None):
    titles = {"gemini": "Gemini", "grok-build": "Grok Build", "grok-bot": "Grok Bot"}
    parser = argparse.ArgumentParser(description="设置指定服务的用量账户")
    parser.add_argument("provider", nargs="?", default="gemini", choices=titles)
    name = parser.parse_args(argv).provider
    title = titles[name]
    if not sys.stdin.isatty():
        if name == "gemini":
            print("请在 Finder 中双击「登录 Gemini 账户.command」，或从终端运行它。")
        else:
            print(f"请在终端从 AIUsageBoard 插件目录运行 {title} 登录命令。")
        return 2
    try:
        return 0 if sign_in(name, title) else 1
    except QuotaError as exc:
        print(exc.zh)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"{title} 未完成登录。{exc}")
    except (KeyboardInterrupt, EOFError):
        print("\n已结束登录工具。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
