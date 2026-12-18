#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "schemaVersion": 1,
#   "name": "Antigravity",
#   "icon": "/Applications/Antigravity.app/Contents/Resources/icon.icns",
#   "executionTimeoutSeconds": 45,
#   "description": "通过 agy 官方用量命令显示各模型组的配额及重置时间。",
#   "description@en": "Show model-group quotas and reset times from the official agy usage report.",
#   "parameters": [
#     {"name":"AGY_PATH","type":"file","label":"agy 可执行文件（可选）","label@en":"agy executable (optional)","required":false}
#   ]
# }
# /UsageBoardPlugin
"""Read Antigravity's non-interactive /usage report. No model turn is needed."""

from pathlib import Path
from time import monotonic, time
import json
import os
import re
import shutil
import subprocess
import tempfile

from usageboard_support import LoginRequired, QuotaError, SourceUnavailable, finite_number, quota_item, reset_time, run_plugin, timestamp
from usageboard_support.agy_plan import plan_name, status_plan
from usageboard_support.google_plan import antigravity_ide_plan, recent_plan


WINDOW_ORDER = {"5h": 0, "weekly": 1}
VERSION_TIMEOUT = 3
QUERY_TIMEOUT = 18
NETWORK_FAILURE = re.compile(
    rb"\b(?:eof|eai_again|econnreset|connection (?:reset|refused)|deadline exceeded|"
    rb"timed out|timeout|temporarily unavailable|temporary failure|no such host|network is unreachable)\b",
    re.I,
)


def executable(override):
    if override:
        paths = [Path(override).expanduser()]
    else:
        home = Path.home()
        paths = [Path(p) for p in [shutil.which("agy"), home / ".local/bin/agy",
                 home / ".antigravity/antigravity-cli/bin/agy", "/opt/homebrew/bin/agy",
                 "/usr/local/bin/agy", "/Applications/Gemini.app/Contents/Helpers/agy",
                 home / "Applications/Gemini.app/Contents/Helpers/agy"] if p]
    for path in paths:
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise QuotaError("找不到 agy。请安装 Antigravity CLI，或在插件设置里选择 agy。",
                     "Install Antigravity CLI or select the agy executable in plugin settings.")


def read_groups(report, zh):
    command = report.get("command") or {}
    if report.get("status") != "SUCCESS" or command.get("name") != "usage":
        raise QuotaError("agy 未返回用量。请在终端运行 agy，确认登录后重试。",
                         "agy returned no usage report. Open agy in Terminal and check sign-in.")
    items = []
    seen = set()
    for group in command["data"]["groups"]:
        if group.get("enabled") is False:
            continue
        group_name = group.get("name", "")
        if zh:
            group_name = {"Gemini Models": "Gemini", "Claude and GPT models": "Claude / GPT"}.get(group_name, group_name)
        buckets = (b for b in group.get("buckets", []) if isinstance(b, dict))
        for b in sorted(buckets, key=lambda bucket: WINDOW_ORDER.get(bucket.get("window"), 2)):
            key, left = b.get("id"), b.get("remaining_fraction")
            if (not isinstance(key, str) or not key or key in seen or b.get("enabled") is False
                    or not finite_number(left) or not 0 <= left <= 1):
                continue
            period = {"5h": "5 小时已用" if zh else "Used (5h)",
                      "weekly": "每周已用" if zh else "Used (weekly)"}.get(b.get("window"))
            label = " · ".join(v for v in [group_name, period or b.get("name") or key] if v)
            items.append(quota_item(key, label, (1 - left) * 100, reset=reset_time(b.get("reset_time"))))
            seen.add(key)
    return items


AUTH_FAILURE = re.compile(
    rb"not (?:logged|signed) in|unauthenticated|(?:auth(?:entication)?|login|sign.in) (?:required|failed)|"
    rb"please (?:run .?agy login|log in|sign in)|invalid_grant|triggering interactive oauth|accounts\.google\.com/",
    re.I,
)


def background_environment(cwd):
    # Scope both controls to this invocation. Older agy versions may still try
    # the macOS URL launcher after a failed silent credential refresh.
    tools = Path(cwd) / "no-browser"
    tools.mkdir(mode=0o700)
    guard = tools / "open"
    guard.write_text('#!/bin/sh\n: > "$0.blocked"\nexit 1\n', encoding="utf-8")
    guard.chmod(0o700)
    env = dict(os.environ, AGY_CLI_DISABLE_AUTO_UPDATE="true", AGY_CLI_NONINTERACTIVE_HEADLESS="true",
               BROWSER=str(guard), PATH=str(tools) + os.pathsep + os.environ.get("PATH", os.defpath))
    env.pop("AGY_CLI_INTERACTIVE_HEADLESS", None)
    return env


def check_sign_in(cwd, output):
    if (Path(cwd) / "no-browser/open.blocked").exists() or AUTH_FAILURE.search(output):
        raise LoginRequired("请检查网络，必要时在终端运行 agy 登录后刷新。",
                            "Check your connection. If needed, sign in with agy in Terminal and refresh.")


def query_agy(agy, timeout, cwd, env):
    try:
        report = subprocess.run([agy, "-p", "/usage", "--output-format", "json"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout, cwd=cwd, env=env)
    except subprocess.TimeoutExpired as error:
        check_sign_in(cwd, (error.stderr or b"") + (error.stdout or b""))
        raise SourceUnavailable("agy 查询超时，请检查网络后刷新。",
                                "agy timed out. Check the connection and refresh.") from error
    if report.returncode == 0:
        try:
            payload = json.loads(report.stdout)
        except ValueError:
            check_sign_in(cwd, report.stderr + report.stdout)
            raise
        if payload.get("status") == "SUCCESS":
            return payload
    check_sign_in(cwd, report.stderr + report.stdout)
    if NETWORK_FAILURE.search(report.stderr) or NETWORK_FAILURE.search(report.stdout):
        raise SourceUnavailable("agy 查询时连接中断，请检查网络后刷新。",
                                "agy lost its connection. Check the connection and refresh.")
    raise SourceUnavailable("agy 查询失败，请检查网络和登录状态。",
                            "Could not query agy. Check your connection and sign-in status.")


def signed_in_account(cwd, started_at):
    logs = Path.home() / ".gemini/antigravity-cli/log"
    workspace = f"workspaceDirs=[{Path(cwd).resolve()}]".encode()
    try:
        paths = sorted(logs.glob("cli-*.log"), reverse=True)[:6]
    except OSError:
        return None
    for path in paths:
        try:
            if path.stat().st_mtime < started_at:
                continue
            with path.open("rb") as stream:
                content = stream.read(96 * 1024)
        except OSError:
            continue
        if workspace not in content:
            continue
        accounts = set(re.findall(rb"OAuth: authenticated successfully as ([!-~]+)", content))
        if len(accounts) == 1:
            return accounts.pop().decode("ascii")
    return None


def read_usage(params, zh):
    agy = executable(params.get("AGY_PATH"))
    started = monotonic()
    try:
        host_timeout = float(os.environ.get("USAGEBOARD_EXECUTION_TIMEOUT_SECONDS", "15"))
    except ValueError:
        host_timeout = 15
    # Leave time to return JSON before the host stops the plugin. Older hosts allow 15 seconds.
    can_retry = host_timeout >= VERSION_TIMEOUT + 2 * QUERY_TIMEOUT + 3
    version_timeout = VERSION_TIMEOUT if can_retry else 1.5
    query_timeout = QUERY_TIMEOUT if can_retry else 10.5
    with tempfile.TemporaryDirectory(prefix="usageboard-agy-") as cwd:
        env = background_environment(cwd)
        try:
            version = subprocess.run([agy, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, timeout=version_timeout, cwd=cwd, env=env)
        except subprocess.TimeoutExpired as error:
            raise SourceUnavailable("agy 启动超时，请稍后重试。",
                                    "agy timed out while starting. Try again shortly.") from error
        match = re.search(rb"\b(\d+)\.(\d+)\.(\d+)\b", version.stdout)
        if version.returncode or not match or tuple(map(int, match.groups())) < (1, 1, 11):
            raise QuotaError("请更新到 agy 1.1.11 或以上版本，以使用只读用量命令。",
                             "Use agy 1.1.11 or later for read-only usage reports.")
        started_at = time()
        try:
            payload = query_agy(agy, query_timeout, cwd, env)
        except LoginRequired:
            raise
        except SourceUnavailable:
            if not can_retry:
                raise
            started_at = time()
            payload = query_agy(agy, query_timeout, cwd, env)

        items = read_groups(payload, zh)
        tier = plan_name(payload["command"]["data"].get("plan_tier"))
        if not tier:
            account = signed_in_account(cwd, started_at)
            tier = recent_plan(account) or antigravity_ide_plan(account)
            remaining = min(14, host_timeout - (monotonic() - started) - 2)
            if account and not tier and can_retry and remaining >= 5:
                tier = status_plan(agy, cwd, env, account, remaining)
    if tier:
        return {"updatedAt": timestamp(), "items": items, "badge": tier}
    return items


if __name__ == "__main__":
    run_plugin(read_usage)
