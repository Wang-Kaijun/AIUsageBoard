import contextlib
import copy
import fcntl
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "Resources/BundledPlugins/claude-usage-plugin.py"
spec = importlib.util.spec_from_file_location("claude_card", PLUGIN)
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
quota = plugin.quota


class CardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.profile = self.home / ".claude.json"
        self.cache = self.home / "quota.json"
        self.desktop = self.home / "desktop.json"
        self.now = 1796700000
        self.config = {"oauthAccount": {"accountUuid": "a", "organizationUuid": "o"}}
        self.profile.write_text(json.dumps(self.config))
        self.usage = {"five_hour": {"utilization": 6, "resets_at": quota.iso_time(self.now + 1800)},
                      "seven_day": {"utilization": 3}, "unused": "never-save-me"}

    def poll(self, fetch=None, online=False):
        return quota.poll(online=online, fetch=fetch, path=self.cache, desktop=self.desktop,
                          profile=self.profile, clock=lambda: self.now)

    def test_every_ordinary_refresh_stays_local(self):
        fail = Mock(side_effect=AssertionError("unexpected network"))
        self.assertIsNone(self.poll(fail).sample)
        self.assertFalse(self.cache.exists())
        self.config["cachedUsageUtilization"] = {
            "accountUuid": "a", "fetchedAtMs": (self.now - 90000) * 1000, "utilization": self.usage}
        self.profile.write_text(json.dumps(self.config))
        self.assertEqual(self.poll(fail).sample["at"], self.now - 90000)
        fail.assert_not_called()

    def test_latest_desktop_sample_matches_organization_and_uses_real_zero(self):
        self.desktop.write_text(json.dumps({"version": 2, "samples": [
            {"t": self.now * 1000, "org":"other", "u":{"fh":90}},
            {"t": (self.now - 9) * 1000, "org":"o", "u":{"fh":0}},
            {"t": (self.now + 9) * 1000, "org":"o", "u":{"fh":75}},
            {"t": (self.now - 20) * 1000, "org":"o", "u":{"fh":80}}
        ]}))
        s = self.poll().sample
        self.assertEqual(s["at"], self.now - 9)
        self.assertEqual(s["data"], {"five_hour":{"utilization":0,"resets_at":None}})

    def test_manual_fetch_once_persists_then_local_does_not_fetch(self):
        fetch = Mock(return_value=(self.usage,None))
        sample = self.poll(fetch,True).sample
        self.now += 10000
        self.assertEqual(self.poll(fetch).sample, sample)
        fetch.assert_called_once_with()
        self.assertNotIn("never-save-me", self.cache.read_text())
        self.assertEqual(self.cache.stat().st_mode & 0o777, 0o600)
        self.config["oauthAccount"]["accountUuid"] = "b"
        self.profile.write_text(json.dumps(self.config))
        self.assertIsNone(self.poll(fetch).sample)

    def test_manual_429_keeps_sample_cooldown_does_not_schedule_retry(self):
        self.poll(lambda: (self.usage,None),True)
        later = self.now + 7200
        limited = Mock(return_value=(None,quota.RateLimited("7200")))
        limited_reading = self.poll(limited, True)
        self.assertEqual(limited_reading.retry_at,later)
        self.assertEqual(limited_reading.sample["at"], self.now)
        self.now += 1000
        self.assertEqual(self.poll(limited,True).retry_at,later)
        limited.assert_called_once()
        self.now = later + 1
        self.assertFalse(self.poll(limited).retry_at)
        limited.assert_called_once()
        self.assertEqual(self.poll(lambda: (self.usage,None),True).sample["at"], self.now)

    def test_retry_dates_zero_missing_and_duplicate_clicks(self):
        later = self.now + 4000
        date = format_datetime(datetime.fromtimestamp(later,timezone.utc), usegmt=True)
        self.assertEqual(quota.retry_deadline(date,self.now,1),later)
        for header in [None,"","bad","0"]:
            self.assertEqual(quota.retry_deadline(header,self.now,1),self.now+900)
            self.assertEqual(quota.retry_deadline(header,self.now,3),self.now+3600)
        with self.cache.with_suffix(".lock").open("a+") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            fetch = Mock(side_effect=AssertionError("duplicate fetch"))
            self.assertTrue(self.poll(fetch, True).busy)
            fetch.assert_not_called()

    def test_actual_http_429_headers_retained(self):
        e = HTTPError("https://example.invalid",429,"test",{"Retry-After":"1820"},io.BytesIO())
        with patch.object(plugin.urllib_request, "urlopen", side_effect=e):
            data, outcome = plugin.fetch_oauth_usage("fixture")
        self.assertIsNone(data)
        self.assertEqual(outcome.retry_after,"1820")

    def test_oauth_requests_limit_resets_and_falls_back_when_rejected(self):
        rejected = HTTPError("https://example.invalid", 403, "unsupported", {}, io.BytesIO())
        response = contextlib.nullcontext(io.BytesIO(json.dumps(self.usage).encode()))
        with patch.object(plugin, "claude_cli_version", return_value="2.1.309"), \
             patch.object(plugin.urllib_request, "urlopen", side_effect=[rejected, response]) as urlopen:
            data, error = plugin.fetch_oauth_usage("fixture")
        self.assertIsNone(error)
        self.assertEqual(data, self.usage)
        first, fallback = [call.args[0] for call in urlopen.call_args_list]
        self.assertEqual(first.full_url, "https://api.anthropic.com/api/oauth/usage?cedar_ember=1")
        self.assertEqual(first.get_header("User-agent"), "claude-cli/2.1.309 (external, cli)")
        self.assertEqual(fallback.full_url, "https://api.anthropic.com/api/oauth/usage")
        self.assertIsNone(fallback.get_header("User-agent"))

    def test_reset_cards_are_read_only_cached_and_expired_locally(self):
        grant = {
            "id": "upstream-grant-id", "label": "Free limit reset",
            "resets_total": 3, "resets_left": 2, "paused": False,
            "starts_at": quota.iso_time(self.now - 60), "ends_at": quota.iso_time(self.now + 120),
        }
        self.usage["cedar_ember"] = {"eligible": True, "grants": [
            grant,
            dict(grant, paused=True),
            dict(grant, resets_left=0),
            dict(grant, starts_at=quota.iso_time(self.now + 30)),
            dict(grant, ends_at=quota.iso_time(self.now - 1)),
        ]}
        fetch = Mock(return_value=(self.usage, None))
        reading = self.poll(fetch, True)
        self.assertEqual(len(reading.reset_credits), 2)
        self.assertEqual({card["expiresAt"] for card in reading.reset_credits}, {grant["ends_at"]})
        self.assertNotIn(grant["id"], self.cache.read_text())
        self.assertEqual(self.poll(fetch).reset_credits, reading.reset_credits)
        self.now += 120
        self.assertEqual(self.poll(fetch).reset_credits, [])
        self.now -= 120
        self.config["oauthAccount"]["accountUuid"] = "b"
        self.profile.write_text(json.dumps(self.config))
        self.assertEqual(self.poll(fetch).reset_credits, [])
        fetch.assert_called_once_with()

    def test_main_returns_claude_reset_cards_to_the_host(self):
        card = {"id": "claude-reset-0-0", "title": "Free limit reset",
                "expiresAt": quota.iso_time(self.now + 1800), "observedAt": quota.iso_time(self.now)}
        reading = quota.Reading(sample=quota.snapshot(self.usage, self.now), reset_credits=[card])
        with patch.object(quota, "poll", return_value=reading), \
             patch.object(sys, "argv", [str(PLUGIN), "--usageboard-refresh-online"]), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            plugin.main()
        self.assertEqual(json.loads(out.getvalue())["credits"], [card])

    def test_main_routes_only_explicit_flag_to_mock_network(self):
        argv = [str(PLUGIN),"--usageboard-param","STAT_PERIOD=none"]
        online = Mock(return_value=(self.usage,None))
        with patch("pathlib.Path.home",return_value=self.home), patch.object(plugin,"fetch_signed_in_usage",online):
            actions = [([],0),(["--usageboard-param","USAGEBOARD_ACTION=online"],0),
                       (["--usageboard-refresh-online"],1),([],1)]
            for args, expected in actions:
                with patch.object(sys,"argv",argv+args), contextlib.redirect_stdout(io.StringIO()) as out:
                    plugin.main()
                result = json.loads(out.getvalue())
                self.assertEqual(online.call_count,expected)
                self.assertEqual(len(result["items"]),2 if expected else 0)
                self.assertIn("updatedAt",result)

    def test_malformed_cache_never_triggers_automatic_remote_repair(self):
        self.cache.write_text("{bad")
        self.profile.write_text("[]")
        fetch = Mock(side_effect=AssertionError())
        self.assertIsNone(self.poll(fetch).sample)
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
