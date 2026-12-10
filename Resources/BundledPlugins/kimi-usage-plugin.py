#!/usr/bin/env python3
# UsageBoardPlugin:
# {
#   "schemaVersion": 1,
#   "name": "Kimi",
#   "name@zh-Hans": "Kimi",
#   "name@en": "Kimi",
#   "icon": "icons/light/kimi.png",
#   "executionTimeoutSeconds": 28,
#   "description": "查询 Kimi Code 用量和会员共享月额度",
#   "description@zh-Hans": "查询 Kimi Code 用量和会员共享月额度",
#   "description@en": "Check Kimi Code usage and shared monthly membership usage",
#   "parameters": [
#     {
#       "name": "API_KEY",
#       "label": "Api Key",
#       "label@zh-Hans": "Api Key",
#       "label@en": "API Key",
#       "type": "secret",
#       "required": true,
#       "placeholder": "Kimi Code API Key"
#     }
#   ]
# }
# /UsageBoardPlugin
"""Kimi Code rate limits and shared monthly membership usage."""

from __future__ import annotations

import math
import re
import subprocess
import sys
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from typing import Any

PLUGIN_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PLUGIN_DIR))
if PLUGIN_DIR.name == "BundledPlugins":
    # In a source checkout the browser helpers live under Plugins/.
    sys.path.insert(1, str(PLUGIN_DIR.parents[1] / "Plugins"))
from _common import (  # noqa: E402
    app_language,
    color_for,
    failure,
    fetch_json,
    make_translator,
    numeric,
    parse_usageboard_params,
    require_api_key,
    run_query,
    status_for,
    success,
)


ENDPOINT = "https://api.kimi.com/coding/v1/usages"
MEMBERSHIP_URL = "https://www.kimi.com/membership/subscription?tab=quota"
# Kimi Code 用量端点面向其 CLI 客户端，保留与 @moonshot-ai/kimi-code 一致的 UA 以兼容服务端校验。
USER_AGENT = "kimi-code/0.27.0"

# Use the membership name returned for this key, including legacy subscriptions.
PLAN_BADGE_COLOR = {
    "Go": "gray",
    "Plus": "indigo",
    "Pro": "blue",
    "Max": "orange",
    "Moderato": "indigo",
    "Allegretto": "blue",
    "Vivace": "orange",
}

TRANSLATIONS = {
    "window_quota":  {"zh-Hans": "{period}用量", "en": "{period} usage"},
    "weekly_quota":  {"zh-Hans": "周用量",       "en": "Weekly usage"},
    "monthly_quota": {"zh-Hans": "共享月用量",   "en": "Shared monthly usage"},
    "cached_month":  {"zh-Hans": "共享月用量（缓存）", "en": "Monthly (cached)"},
    "sign_in":       {"zh-Hans": "月额度需登录", "en": "Sign in for monthly usage"},
    "no_quota_items": {"zh-Hans": "未获取到配额数据", "en": "No quota data found."},
}


def window_minutes(duration: float, time_unit: Any) -> float:
    """Normalize a window duration to minutes based on its timeUnit."""
    if time_unit == "TIME_UNIT_HOUR":
        return duration * 60
    if time_unit == "TIME_UNIT_SECOND":
        return duration / 60
    return duration  # TIME_UNIT_MINUTE or unspecified


def window_period(minutes: float, language: str) -> str:
    """Human-readable window length, e.g. "5 小时" / "5 hours"."""
    if minutes >= 60:
        value = max(int(round(minutes / 60)), 1)
        unit = "小时" if language != "en" else "hours"
    else:
        value = max(int(minutes), 1)
        unit = "分钟" if language != "en" else "min"
    return f"{value} {unit}"


def used_total(detail: dict[str, Any]) -> tuple[float, float]:
    """Prefer an explicit `used` field; fall back to limit - remaining."""
    total = numeric(detail.get("limit"))
    # 服务端显式 "used": null 时不遮蔽回退计算（numeric(None) 会得 0）。
    if detail.get("used") is not None:
        return numeric(detail.get("used")), total
    return max(total - numeric(detail.get("remaining")), 0), total


def ratio_detail(entry: Any, fallback: Any = None) -> dict[str, Any] | None:
    """Convert a Kimi usage ratio to the same scale as the counted windows."""
    if not isinstance(entry, dict):
        return None
    value = entry.get("used_ratio", entry.get("usedRatio"))
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        ratio = float(value)
    except (ValueError, OverflowError):
        return None
    if not math.isfinite(ratio) or ratio < 0:
        return None
    reset = entry.get("reset_time", entry.get("resetTime"))
    if not reset and isinstance(fallback, dict):
        reset = fallback.get("resetTime")
    return {
        "used": round(min(ratio, 1) * 100, 10),
        "limit": 100,
        "resetTime": reset,
    }


def parse_reset_time(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    # Python 3.9 does not accept the nanosecond precision of some RPC timestamps.
    value = re.sub(r"(\.\d{6})\d{1,3}(?=Z|[+-])", r"\1", value)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        # The timezone of naive API timestamps is unverified, and Core rejects
        # offset-less timestamps outright; omit rather than guess a timezone.
        return None
    return dt.isoformat().replace("+00:00", "Z")


def fetch_usage(api_key: str) -> dict[str, Any]:
    return fetch_json(ENDPOINT, headers={
        "Accept": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": USER_AGENT,
    }, timeout=10)


def fetch_profile(api_key: str) -> dict[str, Any]:
    try:
        profile = fetch_json("https://api.kimi.com/coding/v1/me", headers={
            "Accept": "application/json", "Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT,
        }, timeout=2)
    except (OSError, ValueError, HTTPException):
        return {}
    return profile if isinstance(profile, dict) else {}


def membership_name(profile: dict[str, Any]) -> str | None:
    value = profile.get("user_level_name")
    return value.strip() if isinstance(value, str) and value.isprintable() and 0 < len(value.strip()) <= 48 else None


def cached_month(api_key: str) -> dict[str, Any] | None:
    """Reuse only this key's last verified percentage, within its billing cycle."""
    if not api_key:
        return None
    try:
        from usageboard_support import QuotaError, cached_snapshot
    except ImportError:
        return None
    try:
        snapshot = cached_snapshot(Path(__file__), {"API_KEY": api_key})
        for item in snapshot["items"]:
            if not isinstance(item, dict) or item.get("id") != "kimi-monthly" or item.get("limit") != 100:
                continue
            used = item.get("used")
            reset = parse_reset_time(item.get("resetAt"))
            if type(used) not in (int, float) or not 0 <= used <= 100 or not reset:
                continue
            if datetime.fromisoformat(reset.replace("Z", "+00:00")) > datetime.now(timezone.utc):
                return {"used": used, "limit": 100, "resetTime": reset, "cached": True}
    except (QuotaError, OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


class MembershipSignInRequired(Exception):
    """A previously verified session is now on the sign-in screen."""


def membership_month(profile: dict[str, Any], *, sign_in: bool = False, api_key: str = "") -> dict[str, Any] | None:
    """Use only the dedicated profile created by an explicit sign-in in Settings."""
    accounts = {v for v in (profile.get("user_id"), profile.get("global_id")) if isinstance(v, str) and v}
    if not accounts:
        return None if sign_in else cached_month(api_key)

    try:
        from usageboard_support import LoginRequired, QuotaError
        from usageboard_support.chrome import dashboard
        from usageboard_support.login import open_login_window
        from usageboard_support.profile import PROFILE_ROOT, locked_profile
    except ImportError:
        return None

    def matching_month(data: Any) -> dict[str, Any] | None:
        if not isinstance(data, dict) or not isinstance(data.get("account"), str) or data["account"] not in accounts:
            return None
        return ratio_detail(data)

    try:
        if sign_in:
            with locked_profile("kimi", setup=True) as (data, _):
                open_login_window(data, MEMBERSHIP_URL)
        return dashboard("kimi", MEMBERSHIP_URL, matching_month, setup=sign_in)
    except LoginRequired:
        if not sign_in and (PROFILE_ROOT / "kimi" / "initialized").is_file():
            raise MembershipSignInRequired from None
        return None
    except (QuotaError, OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return None if sign_in else cached_month(api_key)


def add_item(items: list[dict[str, Any]], identifier: str, name: str, detail: Any) -> None:
    if not isinstance(detail, dict):
        return
    used, total = used_total(detail)
    if total <= 0:
        return
    items.append({
        "id": identifier,
        "name": name,
        "used": used,
        "limit": total,
        "displayStyle": "percent",
        "resetAt": parse_reset_time(detail.get("resetTime")),
        "status": status_for(used, total),
        "color": color_for(used, total),
    })


def build_items(payload: dict[str, Any], language: str, translate: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    # Some plans send only ratios, others include counted windows as well.
    usages = payload.get("usages")
    if not isinstance(usages, dict):
        usages = {}
    windows: dict[int, dict[str, Any]] = {}
    limits = payload.get("limits")
    if isinstance(limits, list):
        for entry in limits:
            if not isinstance(entry, dict):
                continue
            window = entry.get("window")
            detail = entry.get("detail")
            if not isinstance(window, dict) or not isinstance(detail, dict):
                continue
            minutes = window_minutes(numeric(window.get("duration")), window.get("timeUnit"))
            if minutes > 0:
                windows[int(minutes)] = detail

    five_hour = ratio_detail(usages.get("limit_5h"), windows.get(300))
    if five_hour is not None:
        windows[300] = five_hour
    weekly_window = windows.pop(10080, None)
    for minutes, detail in windows.items():
        name = translate(language, "window_quota", period=window_period(minutes, language))
        add_item(items, f"kimi-window-{minutes}", name, detail)

    weekly = payload.get("usage") or weekly_window
    weekly = ratio_detail(usages.get("limit_7d"), weekly) or weekly
    add_item(items, "kimi-weekly", translate(language, "weekly_quota"), weekly)

    # limit_month_code is already included in the shared pool.
    add_item(items, "kimi-monthly", translate(language, "monthly_quota"), ratio_detail(usages.get("limit_month_total")))

    return items


def main() -> int:
    if sys.argv[1:] == ["--sign-in"]:
        api_key = sys.stdin.readline().strip()
        if not api_key or not membership_month(fetch_profile(api_key), sign_in=True):
            return 1
        return 0

    params = parse_usageboard_params(sys.argv[1:])
    language = app_language(params)
    translate = make_translator(TRANSLATIONS)

    api_key = require_api_key(params)
    if not api_key:
        return failure(translate(language, "missing_api_key"))

    payload = run_query(lambda: fetch_usage(api_key), translate, language)
    if payload is None:
        return 0

    profile = fetch_profile(api_key)
    badge = membership_name(profile)
    badge_color = PLAN_BADGE_COLOR.get(badge)
    try:
        items = build_items(payload, language, translate)
        if not any(item["id"] == "kimi-monthly" for item in items):
            try:
                monthly = membership_month(profile, api_key=api_key)
            except MembershipSignInRequired:
                badge, badge_color = translate(language, "sign_in"), "orange"
            else:
                if monthly:
                    label = "cached_month" if monthly.get("cached") else "monthly_quota"
                    add_item(items, "kimi-monthly", translate(language, label), monthly)
    except Exception:
        return failure(translate(language, "usage_parse_failed"))

    if not items:
        return failure(translate(language, "no_quota_items"))

    return success(items, badge=badge, badgeColor=badge_color)


if __name__ == "__main__":
    sys.exit(main())
