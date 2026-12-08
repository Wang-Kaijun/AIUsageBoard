"""Coordinate Claude subscription polls across AIUsageBoard refresh processes."""

import fcntl
import hashlib
import json
import math
import os
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path


MIN_BACKOFF = 15 * 60
MAX_BACKOFF = 60 * 60
WINDOWS = ("five_hour", "seven_day")
MAX_RESET_CREDITS = 50


@dataclass
class RateLimited:
    retry_after: str


@dataclass
class Reading:
    sample: dict = None
    retry_at: float = 0
    error: object = None
    busy: bool = False
    plan: str = None
    reset_credits: list = None


def read_dict(path):
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def number(value):
    if isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value):
        return value
    return None


def iso_time(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value):
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo:
                return dt.timestamp()
        except (OSError, ValueError, OverflowError):
            pass
    return None


def snapshot(data, at):
    """Keep only actual quota percentages, reset times and the plan label."""
    if not isinstance(data, dict) or not number(at) or at <= 0:
        return None
    windows = {}
    for name in WINDOWS:
        window = data.get(name)
        if not isinstance(window, dict):
            continue
        value = window.get("utilization")
        if isinstance(value, str):
            try:
                value = float(value)
            except ValueError:
                continue
        used = number(value)
        if used is None or used < 0:
            continue
        reset = parse_time(window.get("resets_at"))
        windows[name] = {"utilization": min(used, 100), "resets_at": iso_time(reset) if reset else None}
    if not windows and "plan_type" not in data:
        return None
    plan = data.get("plan_type")
    if isinstance(plan, str) and 0 < len(plan.strip()) <= 40:
        windows["plan_type"] = plan.strip()
    elif not windows:
        windows["plan_type"] = None
    return {"at": at, "data": windows}


def reset_credits(data, observed_at):
    inventory = data.get("cedar_ember")
    if not isinstance(inventory, dict) or inventory.get("eligible") is not True:
        return []
    grants = inventory.get("grants")
    if not isinstance(grants, list) or len(grants) > 200:
        return []

    credits = []
    for index, grant in enumerate(grants):
        if not isinstance(grant, dict) or grant.get("paused") is not False:
            continue
        remaining, total = grant.get("resets_left"), grant.get("resets_total")
        if type(remaining) is not int or type(total) is not int or not 0 < remaining <= total:
            continue
        start = parse_time(grant.get("starts_at"))
        end_value = grant.get("ends_at")
        expiry = parse_time(end_value)
        if start is None or start > observed_at or (end_value is not None and (expiry is None or expiry <= observed_at)):
            continue
        if len(credits) + remaining > MAX_RESET_CREDITS:
            return []

        title = grant.get("label")
        title = title.strip() if isinstance(title, str) and title.isprintable() else ""
        try:
            expires_at = iso_time(expiry) if expiry is not None else None
        except (OSError, ValueError, OverflowError):
            continue
        for number in range(remaining):
            credits.append({
                "id": f"claude-reset-{index}-{number}",
                "title": title[:120] or "Claude",
                "expiresAt": expires_at,
                "observedAt": iso_time(observed_at),
            })
    return credits


def available_cached_credits(cards, now):
    if not isinstance(cards, list):
        return []
    available = []
    for card in cards[:MAX_RESET_CREDITS]:
        if not isinstance(card, dict) or not isinstance(card.get("id"), str) or not isinstance(card.get("title"), str):
            continue
        observed = parse_time(card.get("observedAt"))
        end_value = card.get("expiresAt")
        expiry = parse_time(end_value)
        if observed is None or observed > now or (end_value is not None and (expiry is None or expiry <= now)):
            continue
        available.append({"id": card["id"], "title": card["title"],
                          "expiresAt": end_value, "observedAt": card["observedAt"]})
    return available


def account_context(path):
    config = read_dict(path)
    account = config.get("oauthAccount")
    if not isinstance(account, dict):
        return None, None, None, None
    user, org = account.get("accountUuid"), account.get("organizationUuid")
    if not isinstance(user, str) or not user or not isinstance(org, str) or not org:
        return None, None, None, None
    key = hashlib.sha256((user + "\0" + org).encode()).hexdigest()
    tiers = {"claude_pro": "Pro", "claude_max": "Max", "claude_team": "Team",
             "claude_enterprise": "Enterprise", "claude_free": "Free"}
    plan = tiers.get(str(account.get("organizationType", "")).lower())
    record = config.get("cachedUsageUtilization")
    if not isinstance(record, dict) or record.get("accountUuid") != user:
        return key, org, None, plan
    if record.get("organizationUuid", org) != org:
        return key, org, None, plan
    fetched_ms = number(record.get("fetchedAtMs"))
    return key, org, snapshot(record.get("utilization"), fetched_ms / 1000) if fetched_ms else None, plan


def desktop_sample(path, org, now):
    if not org:
        return None
    history = read_dict(path)
    samples = history.get("samples")
    if history.get("version") != 2 or not isinstance(samples, list):
        return None
    latest = None
    for record in samples:
        if not isinstance(record, dict) or record.get("org") != org:
            continue
        ms = number(record.get("t"))
        usage = record.get("u")
        if not ms or ms / 1000 > now or not isinstance(usage, dict):
            continue
        data = {name: {"utilization": usage.get(key)} for name, key in zip(WINDOWS, ("fh", "sd"))}
        sample = snapshot(data, ms / 1000)
        if sample and (latest is None or latest["at"] < sample["at"]):
            latest = sample
    return latest


def retry_deadline(header, now, failures):
    fallback = now + min(MIN_BACKOFF * 2 ** min(failures - 1, 2), MAX_BACKOFF)
    value = str(header or "").strip()
    if value.isascii() and value.isdecimal():
        # Values through year 9999 can be formatted by datetime.
        seconds = int(value) if len(value) <= 12 else 253402214400
        return max(fallback, min(now + seconds, 253402214400))
    elif value:
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo:
                return max(fallback, when.timestamp())
        except (OverflowError, TypeError, ValueError):
            pass
    return fallback


def save_state(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".claude-", delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f, allow_nan=False)
            f.flush()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def cached_reading(state, owner, local_samples, now, plan):
    records = list(local_samples)
    credits = []
    if owner and state.get("owner") == owner:
        record = state.get("sample")
        if isinstance(record, dict):
            records.append(snapshot(record.get("data"), record.get("at")))
        credits = available_cached_credits(state.get("reset_credits"), now)
    candidates = [r for r in records if r and 0 < r["at"] <= now]
    latest = max(candidates, key=lambda s: s["at"], default=None)
    deadline = number(state.get("retry_at")) or 0
    return Reading(latest, retry_at=deadline if deadline > now else 0, plan=plan, reset_credits=credits)


def poll(online=False, fetch=None, path=None, profile=None, desktop=None, clock=time.time):
    if path is None:
        path = Path.home() / "Library/Application Support/UsageBoard/plugin-caches/claude-quota-v1.json"
    if profile is None:
        profile = Path.home() / ".claude.json"
    if desktop is None:
        desktop = Path.home() / "Library/Application Support/Claude/plan-usage-history.json"
    owner, org, cli_sample, plan = account_context(profile)
    local_samples = [cli_sample, desktop_sample(desktop, org, clock())]
    # Only a one-shot action from the dedicated button may reach the network.
    if not online:
        return cached_reading(read_dict(path), owner, local_samples, clock(), plan)
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR, 0o600)
        with os.fdopen(fd, "r+") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                cached = cached_reading(read_dict(path), owner, local_samples, clock(), plan)
                cached.busy = True
                return cached
            state = read_dict(path)
            now = clock()
            cached = cached_reading(state, owner, local_samples, now, plan)
            if cached.retry_at:
                return cached

            data, error = fetch()
            now = clock()
            if isinstance(error, RateLimited):
                # Preserve the last good sample when recording the cooldown.
                failures = state.get("failures", 0)
                failures = min(3, max(0, failures) + 1) if type(failures) is int else 1
                state.update(failures=failures, retry_at=retry_deadline(error.retry_after, now, failures))
                save_state(path, state)
                return cached_reading(state, owner, local_samples, now, plan)
            sample = snapshot(data, now)
            if not sample:
                return Reading(error=error if data is None and error is not None else "parse_error")
            credits = reset_credits(data, now)
            state = {"owner": owner, "sample": sample, "reset_credits": credits} if owner else {}
            save_state(path, state)
            return Reading(sample, plan=plan, reset_credits=credits)
    except OSError:
        return Reading(error="quota_cache_error")
