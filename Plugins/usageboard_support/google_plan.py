"""Share a recently observed Google plan only with the same signed-in account."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time
import base64
import json
import os
import re
import sqlite3


CACHE = Path.home() / "Library/Application Support/UsageBoard/plugin-caches/google-plans"
FRESH_FOR = 20 * 60
IDE_FRESH_FOR = 24 * 60 * 60
ACCOUNT = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PLAN = re.compile(r"(Google AI (?:Lite|Plus|Pro|Ultra)|Free)(?: \([^)]+\))?", re.I)


def google_plan_name(value):
    if not isinstance(value, str):
        return None
    match = PLAN.fullmatch(value.strip())
    if match:
        name = match[1]
        return "Free" if name.lower() == "free" else "Google AI " + name.split()[-1].capitalize()
    return None


def account_key(value):
    if isinstance(value, str) and len(value) <= 254 and ACCOUNT.fullmatch(value):
        return sha256(value.lower().encode()).hexdigest()
    return None


def protobuf_fields(data):
    offset = 0

    def varint():
        nonlocal offset
        number = 0
        for shift in range(0, 64, 7):
            byte = data[offset]
            offset += 1
            number |= (byte & 127) << shift
            if byte < 128:
                return number
        raise ValueError("invalid protobuf integer")

    while offset < len(data):
        field, wire = divmod(varint(), 8)
        if wire == 0:
            yield field, varint()
        elif wire in (1, 2, 5):
            size = varint() if wire == 2 else 8 if wire == 1 else 4
            end = offset + size
            if end > len(data):
                raise ValueError("incomplete protobuf field")
            yield field, data[offset:end]
            offset = end
        else:
            raise ValueError("unsupported ListAccounts field")


def default_chrome_account(profile, index):
    """Use Chrome's own signed-in account list for a single-account profile."""
    if index != 0:
        return None
    try:
        prefs = json.loads((profile / "Default/Preferences").read_bytes())
        binary = prefs["gaia_cookie"]["last_list_accounts_binary_data"]
        if len(binary) > 32 * 1024:
            return None
        # Chromium google_apis/gaia/list_accounts_response.proto. This is saved
        # account metadata, separate from Chrome's session-cookie database.
        accounts = [dict(protobuf_fields(raw)) for field, raw in
                    protobuf_fields(base64.b64decode(binary, validate=True)) if field == 1]
        if len(accounts) == 1:
            active = accounts[0]
            email = active[3].decode()
            if active.get(9, 1) == 1 and not active.get(14) and active.get(10) and account_key(email):
                return email
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
        pass
    return None


def antigravity_ide_plan(account, database=None):
    """Read the IDE's cached UserStatus for the same Google account."""
    expected = account_key(account)
    if not expected:
        return None
    database = database or (Path.home() / "Library/Application Support/Antigravity IDE/User/globalStorage/state.vscdb")
    wal = database.with_name(database.name + "-wal")
    try:
        modified = database.stat().st_mtime
        journal = wal.is_file() and wal.stat().st_size > 0
        if journal:
            modified = max(modified, wal.stat().st_mtime)
        if not 0 <= time() - modified <= IDE_FRESH_FOR:
            return None
        uri = database.as_uri() + ("?mode=ro" if journal else "?mode=ro&immutable=1")
        with closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as connection:
            row = connection.execute("SELECT value FROM ItemTable WHERE key=? AND length(value)<=65536",
                                     ("antigravityUnifiedStateSync.userStatus",)).fetchone()
        if not row:
            return None
        # The IDE stores a sync entry, containing a base64 UserStatus. Field 7
        # identifies the Google account; field 36 is UserTier. Upgrades listed
        # elsewhere in UserStatus are offers, independent of the current tier.
        entry = dict(protobuf_fields(base64.b64decode(row[0], validate=True)))[1]
        wrapped_status = dict(protobuf_fields(dict(protobuf_fields(entry))[2]))[1]
        status = dict(protobuf_fields(base64.b64decode(wrapped_status, validate=True)))
        if account_key(status[7].decode()) != expected:
            return None
        tier = dict(protobuf_fields(status[36]))
        name = google_plan_name(tier[2].decode())
        if name and name != "Free" and tier[1] == f"g1-{name.split()[-1].lower()}-tier".encode():
            return name
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, sqlite3.Error):
        pass
    return None


def remember_plan(account, plan):
    key = account_key(account)
    plan = google_plan_name(plan)
    if not key or not plan:
        return
    temporary = None
    try:
        CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=CACHE, delete=False) as record:
            temporary = Path(record.name)
            json.dump({"plan": plan, "observedAt": time()}, record)
        os.replace(temporary, CACHE / (key + ".json"))
    except OSError:
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def recent_plan(account):
    key = account_key(account)
    if key:
        try:
            record = json.loads((CACHE / (key + ".json")).read_text(encoding="utf-8"))
            if 0 <= time() - record["observedAt"] <= FRESH_FOR:
                return google_plan_name(record["plan"])
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return None
