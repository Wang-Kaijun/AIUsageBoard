import gzip
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Resources/BundledPlugins"))
import _reset_cards as cards


class InventoryTests(unittest.TestCase):
    now = datetime(2030, 1, 1, tzinfo=timezone.utc)

    def test_expired_and_consumed_minimax_cards_are_excluded(self):
        payload = {"base_resp": {"status_code": 0}, "cards": [
            {"card_id": "a", "expire_time": "2029-12-31T00:00:00Z"},
            {"card_id": "b", "used": True, "expire_time": "2030-02-01T00:00:00Z"},
            {"card_id": "c", "expire_time": "2030-02-01T00:00:00Z"}
        ]}
        result = cards.parse_inventory(payload, self.now, self.now)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["title"], "MiniMax Code")

    def test_minimax_reads_only_complete_inventory_and_its_server_timestamp(self):
        payload = {"base_resp": {"status_code": 0}, "total": 1, "cards": [
            {"card_id": "test", "expire_time": "2030-02-01T00:00:00Z", "extra": "Release"}
        ]}
        key = b"1/0/https://www.minimaxi.com/backend/account/reset_card/list?page=1"
        header = struct.pack("<QIIII", cards.HEADER_MAGIC, 5, len(key), 0, 0)
        body = gzip.compress(json.dumps(payload).encode())
        meta = b"\x00date:Tue, 01 Jan 2030 00:00:00 GMT\x00"
        foot = lambda data, size: cards.FOOTER.pack(cards.FOOTER_MAGIC, 1, zlib.crc32(data), size, 0)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cache-entry"
            path.write_bytes(header + key + body + foot(body, 0) + meta + foot(meta, len(meta)))
            observed, raw = cards.cached_entry(path)
            self.assertEqual(observed, self.now)
            record, = cards.parse_inventory(raw, observed, self.now)
            self.assertEqual(record["title"], "Release")
            self.assertEqual(record["observedAt"], "2030-01-01T00:00:00Z")
            with self.assertRaises(ValueError):
                cards.parse_inventory(dict(raw, total=2), observed, self.now)
