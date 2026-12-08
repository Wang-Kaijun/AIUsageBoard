#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "schemaVersion": 1,
#   "name": "Antigravity",
#   "icon": "/Applications/Antigravity.app/Contents/Resources/icon.icns",
#   "description": "通过 agy 官方用量命令显示各模型组的配额及重置时间。",
#   "description@en": "Show model-group quotas and reset times from the official agy usage report.",
#   "parameters": [
#     {"name":"AGY_PATH","type":"file","label":"agy 可执行文件（可选）","label@en":"agy executable (optional)","required":false}
#   ]
# }
# /UsageBoardPlugin
"""Read Antigravity's non-interactive /usage report. No model turn is needed."""

from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import tempfile

from usageboard_support import QuotaError, finite_number, quota_item, reset_time, run_plugin, timestamp


WINDOW_ORDER = {"5h": 0, "weekly": 1}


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


def read_usage(params, zh):
    agy = executable(params.get("AGY_PATH"))
    with tempfile.TemporaryDirectory(prefix="usageboard-agy-") as cwd:
        try:
            env = dict(os.environ, AGY_CLI_DISABLE_AUTO_UPDATE="true")
            version = subprocess.run([agy, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, timeout=1.5, cwd=cwd, env=env)
            match = re.search(rb"\b(\d+)\.(\d+)\.(\d+)\b", version.stdout)
            if version.returncode or not match or tuple(map(int, match.groups())) < (1, 1, 11):
                raise QuotaError("请更新到 agy 1.1.11 或以上版本，以使用只读用量命令。",
                                 "Use agy 1.1.11 or later for read-only usage reports.")
            report = subprocess.run([agy, "-p", "/usage", "--output-format", "json"],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=10.5, cwd=cwd, env=env)
        except subprocess.TimeoutExpired:
            raise QuotaError("agy 查询超时，请检查网络后刷新。", "agy timed out. Check the connection and refresh.")
    if report.returncode:
        raise QuotaError("agy 查询失败。请在终端运行 agy -p /usage --output-format json，检查登录和版本。",
                         "agy failed. Run agy -p /usage --output-format json in Terminal to check sign-in and version.")
    payload = json.loads(report.stdout)
    items = read_groups(payload, zh)
    tier = payload["command"]["data"].get("plan_tier")
    if isinstance(tier, str) and tier.isprintable() and 0 < len(tier.strip()) <= 48:
        return {"updatedAt": timestamp(), "items": items, "badge": tier.strip()}
    return items


if __name__ == "__main__":
    run_plugin(read_usage)
