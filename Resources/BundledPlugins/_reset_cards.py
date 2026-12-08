"""Read MiniMax Code’s locally saved inventory of unused reset cards."""

import ctypes
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import json
import os
from pathlib import Path
import re
import struct
from urllib.parse import parse_qs, urlsplit
import zlib


MAX_BODY = 1024 * 1024
HEADER_MAGIC = 0xFCFB6D1BA7725C30
FOOTER_MAGIC = 0xF4FA6F45970D41D8
FOOTER = struct.Struct("<QIIII")
MINIMAX_ROUTE = "/backend/account/reset_card/list"
MINIMAX_HOSTS = {"www.minimaxi.com", "www.minimax.io"}


def timestamp(value):
    if isinstance(value, bool):
        raise ValueError("invalid timestamp")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value >= 1e11 else value, timezone.utc)
    value = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    return value.astimezone(timezone.utc)


def iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def decode_body(data):
    if data.startswith(b"\x28\xb5\x2f\xfd"):
        for path in ("/opt/homebrew/lib/libzstd.1.dylib", "/usr/local/lib/libzstd.1.dylib"):
            if Path(path).is_file():
                lib = ctypes.CDLL(path)
                unpack = lib.ZSTD_decompress
                unpack.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
                unpack.restype = ctypes.c_size_t
                out = ctypes.create_string_buffer(MAX_BODY)
                length = unpack(out, len(out), data, len(data))
                if length > len(out):
                    raise ValueError("invalid or oversized zstd inventory")
                return out.raw[:length]
        raise ValueError("zstd unavailable")
    if data.startswith(b"\x1f\x8b"):
        unpack = zlib.decompressobj(31)
        plain = unpack.decompress(data, MAX_BODY + 1)
        if len(plain) > MAX_BODY or not unpack.eof:
            raise ValueError("invalid or oversized gzip inventory")
        return plain
    return data


def cached_entry(path):
    # Check the request key before reading a body. Ignore all other URLs, requests and headers.
    with path.open("rb") as f:
        header = f.read(24)
        if len(header) != 24:
            return None
        magic, version, key_size = struct.unpack_from("<QII", header)
        if magic != HEADER_MAGIC or version != 5 or not 1 <= key_size <= 8192:
            return None
        key = f.read(key_size)
        if MINIMAX_ROUTE.encode() not in key:
            return None
        start = key.rfind(b"https://", 0, key.find(MINIMAX_ROUTE.encode()))
        if start < 0:
            return None
        url = urlsplit(key[start:].decode())
        if url.hostname not in MINIMAX_HOSTS or url.path != MINIMAX_ROUTE:
            return None
        query = parse_qs(url.query)
        if query.get("page", ["1"]) != ["1"]:
            return None
        chunk = f.read(MAX_BODY + 1)
    if len(chunk) > MAX_BODY or len(chunk) < 2 * FOOTER.size:
        return None
    magic, flags, _, meta_size, _ = FOOTER.unpack_from(chunk, len(chunk) - FOOTER.size)
    if magic != FOOTER_MAGIC:
        return None
    meta_end = len(chunk) - FOOTER.size - (32 if flags & 2 else 0)
    meta_start = meta_end - meta_size
    body_end = meta_start - FOOTER.size
    if body_end < 0 or meta_end < meta_start:
        return None
    magic, flags, crc, _, _ = FOOTER.unpack_from(chunk, body_end)
    body = chunk[:body_end]
    if magic != FOOTER_MAGIC or not flags & 1 or zlib.crc32(body) != crc:
        return None
    date = re.search(rb"(?:^|\x00)date:\s*([^\x00\r\n]{8,80})", chunk[meta_start:meta_end], re.I)
    if not date:
        return None
    observed = parsedate_to_datetime(date[1].decode("ascii")).astimezone(timezone.utc)
    return observed, json.loads(decode_body(body))


def parse_inventory(payload, observed, now):
    cards = payload.get("cards")
    if (payload.get("base_resp", {}).get("status_code") != 0 or not isinstance(cards, list)
            or payload.get("total", len(cards)) != len(cards)):
        raise ValueError("incomplete MiniMax inventory")
    result = {}
    for card in cards:
        if not isinstance(card, dict):
            raise ValueError("invalid card")
        if card.get("is_used") is True or card.get("used") is True:
            continue
        expires = timestamp(card["expire_time"])
        if expires <= now:
            continue
        key = card.get("card_id") or card.get("out_biz_no")
        if not key:
            raise ValueError("missing card ID")
        identifier = hashlib.sha256(("minimax|" + str(key)).encode()).hexdigest()[:24]
        extra = card.get("extra")
        title = extra.strip() if isinstance(extra, str) and extra.isprintable() and 0 < len(extra) <= 64 else ""
        result[identifier] = {"id": identifier, "title": title or "MiniMax Code",
                              "expiresAt": iso(expires), "observedAt": iso(observed)}
    return sorted(result.values(), key=lambda card: card["expiresAt"])


READ_ERRORS = (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, struct.error, zlib.error, AttributeError)


def read_reset_cards(params):
    home = Path.home()
    now = datetime.now(timezone.utc)
    try:
        chosen = params.get("RESET_CARDS_FILE", "").strip()
        path = (Path(chosen).expanduser() if chosen else
                home/"Library/Application Support/UsageBoard/plugin-caches/reset-cards/minimax.json")
        if chosen or path.is_file():
            if not path.is_file() or path.stat().st_size > MAX_BODY:
                return []
            with path.open("rb") as f:
                raw = f.read(MAX_BODY + 1)
            if len(raw) > MAX_BODY:
                return []
            payload = json.loads(raw)
            observed = timestamp(payload.get("observedAt", path.stat().st_mtime))
            if observed > now:
                return []
            return parse_inventory(payload, observed, now)
        # A desktop cache belongs to the signed-in desktop account. Multiple plugin accounts
        # can opt in separately by selecting the corresponding inventory file.
        config = home/"Library/Application Support/UsageBoard/config.json"
        if config.exists():
            entries = json.loads(config.read_bytes()).get("plugins", [])
            if sum(bool(p.get("enabled")) and Path(p.get("executablePath","")).name == "minimax-usage-plugin.py"
                   for p in entries) > 1:
                return []
        directory = home/"Library/Application Support/MiniMax/Cache/Cache_Data"
        latest = None
        with os.scandir(directory) as files:
            for entry in files:
                if not re.fullmatch(r"[0-9a-f]{16}_0", entry.name) or not entry.is_file(follow_symlinks=False):
                    continue
                try:
                    record = cached_entry(Path(entry.path))
                    if record and record[0] <= now and (latest is None or record[0] > latest[0]):
                        latest = record
                except READ_ERRORS:
                    continue
        if latest:
            return parse_inventory(latest[1], latest[0], now)
    except READ_ERRORS:
        pass
    return []
