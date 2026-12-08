from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import base64
import json
import sys


PLUGINS = Path(__file__).resolve().parents[2] / "Plugins"
sys.path.insert(0, str(PLUGINS))
spec = spec_from_file_location("grok_bot_plugin", PLUGINS / "grok-bot-usage-plugin.py")
bot = module_from_spec(spec)
spec.loader.exec_module(bot)


class GrokBotUsageTests(TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.reset = self.now + timedelta(days=3)
        self.observed = self.now - timedelta(minutes=7)
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.cache = self.home / "Library/Application Support/Grok Bot/sand-client-persistence"
        self.cache.mkdir(parents=True)

    def millis(self, value):
        return int(value.timestamp() * 1000)

    def write_cache(self, scope):
        key = f"sand.client.slice.account.{scope}.weekly-usage.cache"
        file = self.cache / (base64.b32encode(key.encode()).decode().rstrip("=").lower() + ".blob")
        file.write_text(json.dumps({"schemaVersion": 3, "value": {
            "kind": "present",
            "selectedTeamId": None,
            "reading": {
                "readAtMs": self.millis(self.observed),
                "usage": {"hasNonZeroIncludedLimit": True, "percentUsed": 6.401933,
                          "nextResetMs": self.millis(self.reset), "grokPlanLabel": "Grok Bot Plan",
                          "readForTeamId": None},
            },
            "expiresAtMs": self.millis(self.now + timedelta(hours=3)),
        }}))
        return file

    def test_local_usage_preserves_the_desktop_sampling_time(self):
        self.write_cache("first")
        with patch.object(bot.Path, "home", return_value=self.home), \
             patch.object(bot, "dashboard", side_effect=bot.SourceUnavailable("offline", "offline")):
            report = bot.read_usage({}, True)
        self.assertEqual(report["updatedAt"], bot.timestamp(self.observed))
        self.assertEqual(report["items"][0]["used"], 6.40193)
        self.assertEqual(report["items"][0]["resetAt"], bot.timestamp(self.reset))
        self.assertEqual(report["badge"], "Grok Bot Plan")
        self.assertNotIn("credits", report)

    def test_multiple_desktop_accounts_require_a_selection(self):
        chosen = self.write_cache("first")
        self.write_cache("second")
        with patch.object(bot.Path, "home", return_value=self.home):
            with self.assertRaises(bot.QuotaError):
                bot.read_local_usage({}, True)
            self.assertEqual(bot.read_local_usage({"WEEKLY_CACHE_FILE": str(chosen)}, True)["badge"], "Grok Bot Plan")

    def test_web_usage_and_reported_reset_cards_share_a_response(self):
        dated = [self.millis(self.now + timedelta(days=days)) for days in (-1, 2, 4)]
        status = {"usagePercent": 32, "includedLimitZero": False, "isUnified": True,
                  "nextResetTimestampUtc": bot.timestamp(self.reset),
                  "availableBankedResetCount": "3", "bankedResetExpiriesMs": dated}
        report = bot.web_snapshot([json.dumps(status)], True)
        self.assertEqual(report["items"][0]["used"], 32)
        self.assertEqual(report["items"][0]["resetAt"], bot.timestamp(self.reset))
        self.assertEqual(len(report["credits"]), 2)
        self.assertEqual(report["credits"][0]["expiresAt"], bot.timestamp(self.now + timedelta(days=2)))
        del status["bankedResetExpiriesMs"]
        report = bot.web_snapshot([json.dumps(status)], True)
        self.assertEqual(len(report["credits"]), 3)
        self.assertNotIn("expiresAt", report["credits"][0])
        del status["availableBankedResetCount"]
        self.assertNotIn("credits", bot.web_snapshot([json.dumps(status)], True))

    def test_explicit_web_login_verification_does_not_fall_back_to_cache(self):
        self.write_cache("first")
        with patch.object(bot.Path, "home", return_value=self.home), \
             patch.object(bot, "dashboard", side_effect=bot.SourceUnavailable("offline", "offline")):
            with self.assertRaises(bot.SourceUnavailable):
                bot.read_usage({"REQUIRE_WEB": "1"}, True)
