"""Shared output and error handling for the AIUsageBoard quota plugins."""

from argparse import ArgumentParser
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID
import json
import math
import signal
import sys


class QuotaError(Exception):
    def __init__(self, zh, en):
        super().__init__(en)
        self.zh = zh
        self.en = en


class SourceUnavailable(QuotaError):
    """A valid configuration has no fresh measurement available."""


class LoginRequired(SourceUnavailable):
    """The dedicated browser profile needs a user-initiated sign-in."""


def timestamp(value=None):
    value = value or datetime.now(timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def reset_time(text):
    if not isinstance(text, str):
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is not None and value > datetime.now(timezone.utc):
        return timestamp(value)
    return None


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def quota_item(key, name, used, limit=100, reset=None, style="percent"):
    if not finite_number(limit) or limit <= 0 or not finite_number(used) or used < 0:
        raise ValueError("invalid quota")
    fraction = used / limit
    status = "critical" if fraction >= 0.9 else "warning" if fraction >= 0.8 else "normal"
    item = {"id": key, "name": name, "used": round(used, 5), "limit": limit,
            "displayStyle": style, "status": status}
    if reset:
        item["resetAt"] = reset
    return item


def cached_snapshot(script, params=None):
    base = Path.home() / "Library/Application Support/UsageBoard"
    no_snapshot = QuotaError("还没有此插件的成功快照。请在 AIUsageBoard 中刷新一次。",
                             "No successful snapshot for this plugin yet. Refresh it once in AIUsageBoard.")
    try:
        entries = json.loads((base / "config.json").read_bytes())["plugins"]
        paths = {script.resolve(), (base / "plugins" / script.name).resolve()}
        matches = [row for row in entries if Path(row["executablePath"]).resolve() in paths]
        # Only reuse a snapshot from the same selected account and plan.
        selectors = {k: v for k, v in (params or {}).items()
                     if k in ("ACCOUNT_INDEX", "PLAN_VIEW", "AGY_PATH", "WEEKLY_CACHE_FILE", "API_KEY")}
        if selectors:
            matches = [row for row in matches if all(row.get("parameterValues", {}).get(k, "") == v
                                                     for k, v in selectors.items())]
        if not matches:
            raise no_snapshot
        if len(matches) > 1:
            raise QuotaError("此脚本登记了多个实例。请在 AIUsageBoard 中查看相应账号的卡片。",
                             "This script has multiple registered instances. Check the intended account in AIUsageBoard.")
        state_id = str(UUID(matches[0]["stateID"])).upper()
        snapshot = json.loads((base / "states" / (state_id + ".json")).read_bytes())
    except FileNotFoundError:
        raise no_snapshot
    if not isinstance(snapshot.get("items"), list) or not snapshot.get("updatedAt"):
        raise no_snapshot
    return snapshot


def run_plugin(reader, defaults=None):
    # Let a host cancellation unwind any temporary resources used by the reader.
    signal.signal(signal.SIGTERM, lambda _signum, _frame: sys.exit(1))
    parser = ArgumentParser(add_help=False)
    parser.add_argument("--usageboard-param", action="append", default=[])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cached", action="store_true")
    mode.add_argument("--live", action="store_true")
    args = parser.parse_args()
    params = dict(v.split("=", 1) for v in args.usageboard_param if "=" in v)
    zh = params.get("USAGEBOARD_LANGUAGE", "zh-Hans") != "en"
    try:
        if args.cached:
            result = cached_snapshot(Path(sys.argv[0]), params)
        else:
            params = dict(defaults or {}, **params)
            try:
                reading = reader(params, zh)
            except SourceUnavailable as exc:
                if args.live:
                    raise
                try:
                    saved = cached_snapshot(Path(sys.argv[0]), params)
                except QuotaError:
                    raise exc
                if isinstance(exc, LoginRequired):
                    badge = "待登录" if zh else "Sign in"
                else:
                    badge = "上次记录" if zh else "Cached"
                reading = dict(saved, badge=badge, badgeColor="gray")
            result = reading if isinstance(reading, dict) else {"updatedAt": timestamp(), "items": reading}
            if not result.get("items") or not result.get("updatedAt"):
                raise QuotaError("数据源未返回可识别的额度。", "The source returned no recognized quota.")
    except QuotaError as exc:
        result = {"error": exc.zh if zh else exc.en}
    except (ValueError, OSError, TypeError, KeyError, AttributeError, OverflowError):
        result = {"error": "无法读取用量，请检查数据源后重试。" if zh else
                  "Could not read usage. Check the source and retry."}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
