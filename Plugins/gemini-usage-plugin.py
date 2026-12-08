#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "schemaVersion": 1,
#   "name": "Gemini",
#   "icon": "/Applications/Gemini.app/Contents/Resources/AppIcon.icns",
#   "executionTimeoutSeconds": 22,
#   "description": "独立登录一次，在后台读取 Gemini App 的 5 小时和每周限额。",
#   "description@en": "Read Gemini app quotas in the background after a one-time dedicated sign-in.",
#   "parameters": [
#     {"name":"ACCOUNT_INDEX","type":"integer","label":"Google 账号序号（可选，从 0 开始）","label@en":"Google account index (optional, starts at 0)","required":false}
#   ]
# }
# /UsageBoardPlugin

import re

from usageboard_support import QuotaError, run_plugin
from usageboard_support.chrome import dashboard
from usageboard_support.meters import dashboard_meters


WINDOWS = [
    ("gemini-5h", re.compile(r"当前用量|目前用量|目前使用量|当前使用量|當前用量|(?:current|5[- ]hour|five[- ]hour) (?:usage|limit|session)", re.I),
     "5 小时用量", "5-hour usage", 5, False),
    ("gemini-weekly", re.compile(r"每[周週](?:限[额額]|用量|使用量|上限)|(?:本[周週])用量|weekly (?:usage|limit|allowance|usage limit)", re.I),
     "每周用量", "Weekly usage", 168, False),
]


def read_usage(params, zh):
    account = params.get("ACCOUNT_INDEX", "").strip()
    if account and not re.fullmatch(r"[0-9]{1,3}", account):
        raise QuotaError("Google 账号序号应为从 0 开始的整数。", "Use a Google account index starting at 0.")
    url = "https://gemini.google.com/" + (f"u/{int(account)}/" if account else "") + "usage"
    return dashboard("gemini", url, lambda nodes: dashboard_meters(nodes, WINDOWS, zh),
                     [spec[1].pattern for spec in WINDOWS])


if __name__ == "__main__":
    run_plugin(read_usage, defaults={"ACCOUNT_INDEX": ""})
