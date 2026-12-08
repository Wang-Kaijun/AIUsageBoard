"""Read labeled meters and dates as displayed on the official usage dashboards."""

from datetime import datetime, timedelta
import re

from . import quota_item, timestamp


PERCENT = r"(\d{1,3}(?:[.,]\d+)?)\s*[%％]"
USED = r"(?:已使用(?:了)?|已用|已消耗|used|consumed)"
LEFT = r"(?:剩[余餘]|可用|remaining|left)"
QUALIFIER = r"(?:\s+of\s+(?:(?:your|the|this|weekly|shared|included|plan|subscription)\s+)*(?:limit|quota|allowance|pool))?\s*(?:is\s+)?"
END_OF_METER = re.compile(r"^(?:breakdown(?: by product)?|usage by product|by product|api|build|chat|imagine|voice|按产品|按產品|使用明细|使用明細)$", re.I)


def used_percent(lines, allow_bare=False):
    # Examine each value with its adjacent unit. Never treat a product's share
    # of the breakdown as the overall weekly usage.
    for i, line in enumerate(lines):
        if END_OF_METER.fullmatch(line):
            break
        if not re.search(PERCENT, line):
            continue
        for marker, remaining in [(LEFT, True), (USED, False)]:
            labelled = (re.search(marker + r"\s*[:：]?\s*" + PERCENT, line, re.I)
                        or re.search(PERCENT + QUALIFIER + marker, line, re.I))
            if labelled:
                value = float(labelled.group(1).replace(",", "."))
                if 0 <= value <= 100:
                    return 100 - value if remaining else value
        bare = re.fullmatch(PERCENT, line)
        if bare:
            # A web component can put a numeric value and its unit in different nodes.
            neighbours = lines[max(0, i - 1):i] + lines[i + 1:i + 2]
            value = float(bare.group(1).replace(",", "."))
            if not 0 <= value <= 100:
                continue
            if any(re.fullmatch(LEFT, s, re.I) for s in neighbours):
                return 100 - value
            if allow_bare or any(re.fullmatch(USED, s, re.I) for s in neighbours):
                return value
    return None


def reset_from_label(lines, hours, now=None):
    # The browser shows local wall time. Use the machine's local calendar when
    # interpreting a date so DST is resolved for that date.
    now = now or datetime.now()
    for i, line in enumerate(lines):
        if not re.search(r"reset|refresh|重置|重設|刷新", line, re.I):
            continue
        value = " ".join([line] + lines[i + 1:i + 2])
        clock = re.search(r"(?:(上午|下午|晚上|凌晨|中午)\s*)?(\d{1,2})[:：](\d{2})\s*(am|pm)?", value, re.I)
        if not clock:
            continue
        period, hour, minute, suffix = clock.groups()
        hour, minute = int(hour), int(minute)
        if period or suffix:
            if not 1 <= hour <= 12:
                continue
            hour = hour % 12 + (12 if period in ("下午", "晚上", "中午") or (suffix or "").lower() == "pm" else 0)
        if hour > 23 or minute > 59:
            continue
        day = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号號]", value)
        english = re.search(r"\b(Jan\w*|Feb\w*|Mar\w*|Apr\w*|May|Jun\w*|Jul\w*|Aug\w*|Sep\w*|Oct\w*|Nov\w*|Dec\w*)\s+(\d{1,2})\b", value, re.I)
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        try:
            if day or english:
                if day:
                    month, date = map(int, day.groups())
                else:
                    month = ("jan feb mar apr may jun jul aug sep oct nov dec".split()
                             .index(english.group(1)[:3].lower()) + 1)
                    date = int(english.group(2))
                candidate = candidate.replace(month=month, day=date)
                if candidate < now and month == 1 and now.month == 12:
                    candidate = candidate.replace(year=now.year + 1)
            elif re.search(r"tomorrow|明天", value, re.I):
                candidate += timedelta(days=1)
            elif hours == 5:
                if candidate < now:
                    candidate += timedelta(days=1)
            else:
                # A clock alone cannot identify the weekly reset date.
                continue
        except ValueError:
            continue
        if now < candidate <= now + timedelta(hours=hours, minutes=2):
            return timestamp(candidate.astimezone())
    return None


def dashboard_meters(nodes, definitions, zh):
    positions = [(i, spec) for i, line in enumerate(nodes) for spec in definitions
                 if spec[1].fullmatch(line)]
    items = {}
    for index, (start, spec) in enumerate(positions):
        key, _, name_zh, name_en, hours, bare = spec
        stop = positions[index + 1][0] if index + 1 < len(positions) else len(nodes)
        lines = nodes[start + 1:min(stop, start + 9)]
        used = used_percent(lines, allow_bare=bare)
        if used is not None:
            items[key] = quota_item(key, name_zh if zh else name_en, used, reset=reset_from_label(lines, hours))
    return list(items.values())
