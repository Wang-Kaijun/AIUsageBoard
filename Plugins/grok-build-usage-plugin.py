#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "schemaVersion": 1,
#   "name": "Grok Build",
#   "icon": "/Applications/Grok Build.app/Contents/Resources/Cursor.icns",
#   "description": "月度套餐复用本机 Cursor CLI 登录查询。统一订阅使用专用网页查询共享周额度。",
#   "description@en": "Read monthly pools with the signed-in Cursor CLI, or shared weekly usage with a dedicated web sign-in.",
#   "parameters": [
#     {"name":"PLAN_VIEW","type":"choice","label":"额度来源","label@en":"Quota source","required":true,"defaultValue":"legacy",
#      "options":[
#        {"label":"原 Cursor 月度（本机 CLI）","label@en":"Legacy monthly (CLI)","value":"legacy"},
#        {"label":"原 Cursor 月度（专用网页）","label@en":"Legacy monthly (web)","value":"legacy-web"},
#        {"label":"统一订阅（共享周额度）","label@en":"Unified subscription (weekly)","value":"weekly"}
#      ]}
#   ]
# }
# /UsageBoardPlugin

import json
import re

from usageboard_support import QuotaError, finite_number, quota_item, reset_time, run_plugin
from usageboard_support.chrome import dashboard
from usageboard_support.cursor_cli import monthly_usage
from usageboard_support.meters import dashboard_meters


WEEK = [
    ("grok-shared-week", re.compile(r"(?:your )?weekly (?:(?:supergrok|grok(?: build)?|shared|included) )?(?:usage limit|limit|usage|allowance|pool)|(?:共享)?(?:每[周週]|本[周週])(?:共享)?(?:用量|限[额額]|上限|额度|額度)", re.I),
     "订阅共享周用量", "Shared weekly usage", 168, True),
    ("grok-shared-week", re.compile(r"current plan|included usage|当前套餐|目前方案|套餐内用量", re.I),
     "订阅共享周用量", "Shared weekly usage", 168, False),
]


def monthly_items(nodes, zh):
    # Chrome's JSON viewer renders the individual dashboard response in a <pre>.
    # Some builds put a formatting control before the JSON.
    raw = next((node for node in nodes if node.lstrip().startswith("{")), None)
    if not raw:
        return []
    data = json.loads(raw)
    if not isinstance(data, dict):
        return []
    if data.get("isUnified") is True:
        raise QuotaError("此账户使用共享周额度。请将插件的套餐切换为「统一订阅」。",
                         "This account has a shared weekly allowance. Select the unified subscription in plugin settings.")
    usage = data.get("individualUsage")
    if not isinstance(usage, dict):
        return []
    plan = usage.get("plan") or {}
    end = reset_time(data.get("billingCycleEnd"))
    items = []
    if plan.get("enabled") is not False and data.get("isUnlimited") is not True:
        for key, field, label in [("grok-models", "autoPercentUsed", "Grok Build 模型" if zh else "Grok Build models"),
                                  ("grok-other", "apiPercentUsed", "其他模型" if zh else "Other models")]:
            used = plan.get(field)
            if finite_number(used) and used >= 0:
                items.append(quota_item(key, label, used, reset=end))
        total = plan.get("totalPercentUsed")
        if not items and finite_number(total) and total >= 0:
            items.append(quota_item("grok-plan", "套餐用量" if zh else "Plan usage", total, reset=end))
    extra = usage.get("onDemand") or {}
    used, limit = extra.get("used"), extra.get("limit")
    if (extra.get("enabled") is True and finite_number(used) and used >= 0
            and finite_number(limit) and limit > 0):
        items.append(quota_item("grok-ondemand", "按量支出（美元）" if zh else "On-demand spend (USD)",
                                used / 100, limit / 100, reset=end, style="ratio"))
    return items


def read_usage(params, zh):
    plan = params.get("PLAN_VIEW", "legacy")
    if plan == "legacy":
        return monthly_usage(zh)
    if plan == "legacy-web":
        return dashboard("legacy", "https://cursor.com/api/usage-summary", lambda nodes: monthly_items(nodes, zh))
    if plan == "weekly":
        return dashboard("weekly", "https://grok.com/dashboard/usage", lambda nodes: dashboard_meters(nodes, WEEK, zh),
                         [spec[1].pattern for spec in WEEK])
    raise QuotaError("请选择原 Cursor 月度套餐或统一订阅。", "Select a legacy or unified subscription.")


if __name__ == "__main__":
    run_plugin(read_usage, defaults={"PLAN_VIEW": "legacy"})
