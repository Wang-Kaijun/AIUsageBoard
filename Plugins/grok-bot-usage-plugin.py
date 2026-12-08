#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "schemaVersion": 1,
#   "name": "Grok Bot",
#   "icon": "icons/light/grok-bot-mark.png",
#   "description": "读取 Grok Bot 的周用量和重置时间，专用网页登录后也可查询可用重置卡。",
#   "description@en": "Read Grok Bot weekly usage and reset time, plus available reset cards after dedicated web sign-in.",
#   "parameters": [
#     {"name":"WEEKLY_CACHE_FILE","type":"file","label":"周用量缓存（仅多个 Grok Bot 账号时选择）","label@en":"Weekly cache (select only for multiple Grok Bot accounts)","required":false}
#   ]
# }
# /UsageBoardPlugin

from datetime import datetime, timezone
from pathlib import Path
import base64
import json
import re

from usageboard_support import QuotaError, SourceUnavailable, finite_number, quota_item, reset_time, run_plugin, timestamp
from usageboard_support.chrome import dashboard


BOT_SESSION_PAGE = "https://cursor.com/api/auth/me"
CACHE_KEY = re.compile(r"sand\.client\.slice\.account\..+\.weekly-usage\.cache")
MAX_CACHE_BYTES = 16 * 1024


def from_millis(value):
    if finite_number(value) and 0 < value < 4_000_000_000_000:
        return datetime.fromtimestamp(value / 1000, timezone.utc)
    return None


def weekly_item(used, reset_at, zh):
    return quota_item("grok-bot-weekly", "每周用量" if zh else "Weekly usage", used, reset=reset_at)


def weekly_cache_file(path):
    if path.suffix != ".blob" or not re.fullmatch(r"[a-z2-7]{1,1024}", path.stem):
        return False
    key = path.stem.upper()
    try:
        decoded = base64.b32decode(key + "=" * (-len(key) % 8)).decode()
    except (ValueError, UnicodeError):
        return False
    return bool(CACHE_KEY.fullmatch(decoded))


def read_local_cache(path, now, zh):
    try:
        with path.open("rb") as stream:
            payload = json.loads(stream.read(MAX_CACHE_BYTES + 1))
        value = payload["value"]
        if payload["schemaVersion"] != 3 or value["kind"] != "present":
            return None
        reading = value["reading"]
        usage = reading["usage"]
        observed = from_millis(reading["readAtMs"])
        valid_until = from_millis(value["expiresAtMs"])
        reset = from_millis(usage["nextResetMs"])
        used = usage["percentUsed"]
        if (observed is None or not observed <= now or valid_until is None or valid_until <= now
                or (reset is not None and reset <= now)
                or usage.get("hasNonZeroIncludedLimit") is not True
                or ("readForTeamId" in usage and usage["readForTeamId"] != value.get("selectedTeamId"))
                or not finite_number(used) or used < 0):
            return None
        result = {"updatedAt": timestamp(observed), "items": [weekly_item(used, timestamp(reset) if reset else None, zh)]}
        plan = usage.get("unifiedPlanName") or usage.get("grokPlanLabel")
        if isinstance(plan, str) and plan.isprintable() and 0 < len(plan.strip()) <= 64:
            result["badge"] = plan.strip()
        return result
    except (OSError, ValueError, TypeError, KeyError):
        return None


def read_local_usage(params, zh):
    directory = Path.home() / "Library/Application Support/Grok Bot"
    try:
        if json.loads((directory / "desktop-status.json").read_bytes()).get("signedIn") is False:
            raise SourceUnavailable("请先在 Grok Bot 中登录。", "Sign in to Grok Bot first.")
    except (OSError, ValueError, AttributeError):
        pass
    chosen = params.get("WEEKLY_CACHE_FILE", "").strip()
    paths = ([Path(chosen).expanduser()] if chosen else
             (directory / "sand-client-persistence").glob("*.blob"))
    now = datetime.now(timezone.utc)
    snapshot = None
    for path in paths:
        if not weekly_cache_file(path):
            continue
        candidate = read_local_cache(path, now, zh)
        if candidate:
            if snapshot:
                raise QuotaError("找到多个 Grok Bot 账号的周用量。请在插件设置选择对应的缓存文件，或设置专用网页登录。",
                                 "Multiple Grok Bot accounts have weekly usage. Select the intended cache file or use dedicated web sign-in.")
            snapshot = candidate
    if snapshot:
        return snapshot
    raise SourceUnavailable("请在 Grok Bot 打开账号菜单，等周用量显示后刷新。",
                            "Open the Grok Bot account menu and refresh after it shows weekly usage.")


def web_snapshot(nodes, zh):
    usage = json.loads(nodes[0])
    used = usage.get("usagePercent")
    zero_limit = usage.get("includedLimitZero")
    has_limit = not zero_limit if type(zero_limit) is bool else usage.get("hasNonZeroIncludedLimit") is True
    if usage.get("usesPooledEnterpriseAllowance") is True or not has_limit or not finite_number(used) or used < 0:
        return None
    reset = reset_time(usage.get("nextResetTimestampUtc"))
    observed = datetime.now(timezone.utc)
    result = {"updatedAt": timestamp(observed), "items": [weekly_item(used, reset, zh)]}
    plan = usage.get("grokPlanLabel")
    if isinstance(plan, str) and plan.isprintable() and 0 < len(plan.strip()) <= 64:
        result["badge"] = plan.strip()
    count = usage.get("availableBankedResetCount")
    if isinstance(count, str) and re.fullmatch(r"[0-9]{1,3}", count):
        count = int(count)
    if usage.get("isUnified") is True and type(count) is int and 0 < count <= 100:
        values = usage.get("bankedResetExpiriesMs")
        expiries = [date for value in (values if isinstance(values, list) else [])
                    if (date := from_millis(value)) is not None]
        credits = []
        for index in range(count):
            credit = {"id": f"grok-bot-reset-{index + 1}", "title": "周用量重置卡" if zh else "Weekly usage reset",
                      "observedAt": result["updatedAt"]}
            if len(expiries) == count:
                if expiries[index] <= observed:
                    continue
                credit["expiresAt"] = timestamp(expiries[index])
            credits.append(credit)
        result["credits"] = credits
    return result


def read_usage(params, zh):
    if params.get("REQUIRE_WEB") != "1" and params.get("WEEKLY_CACHE_FILE", "").strip():
        return read_local_usage(params, zh)
    try:
        return dashboard("grok-bot", BOT_SESSION_PAGE, lambda nodes: web_snapshot(nodes, zh))
    except SourceUnavailable:
        if params.get("REQUIRE_WEB") == "1":
            raise
        return read_local_usage(params, zh)


if __name__ == "__main__":
    run_plugin(read_usage)
