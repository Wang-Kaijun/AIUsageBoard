"""Tests for kimi-usage-plugin.py — run with: python3 -m unittest discover -s Tests/PluginTests"""

import importlib.util
import json
import sys
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

PLUGIN_PATH = Path(__file__).parent.parent.parent / "Resources" / "BundledPlugins" / "kimi-usage-plugin.py"


def load_plugin():
    plugin_dir = str(PLUGIN_PATH.parent)
    if plugin_dir not in sys.path:
        sys.path.insert(0, plugin_dir)
    spec = importlib.util.spec_from_file_location("kimi_plugin", PLUGIN_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


plugin = load_plugin()

# Legacy usage response including membership; current responses can omit user.
FAKE_USAGE = {
    "user": {
        "userId": "test-user",
        "membership": {"level": "LEVEL_INTERMEDIATE"},
    },
    "usage": {
        "limit": "100",
        "remaining": "40",
        "resetTime": "2026-07-24T14:16:52Z",
    },
    "limits": [
        {
            "window": {"duration": 300, "timeUnit": "TIME_UNIT_MINUTE"},
            "detail": {"limit": "100", "used": "1", "remaining": "99", "resetTime": "2026-07-17T19:16:52Z"},
        }
    ],
    "totalQuota": {"limit": "100", "remaining": "99"},
}


def run_main(argv_extra=None, fake_response=None, profile=None):
    """Run plugin main() with given argv, optionally patching fetch_usage, return parsed stdout JSON."""
    argv = ["kimi-usage-plugin.py"] + (argv_extra or [])
    with patch("sys.argv", argv):
        with patch("sys.stdout", new_callable=StringIO) as mock_out:
            if fake_response is not None:
                with patch.object(plugin, "fetch_usage", return_value=fake_response), \
                     patch.object(plugin, "fetch_json", return_value=profile):
                    try:
                        plugin.main()
                    except SystemExit:
                        pass
            else:
                try:
                    plugin.main()
                except SystemExit:
                    pass
            return json.loads(mock_out.getvalue())


def translate():
    return plugin.make_translator(plugin.TRANSLATIONS)


class TestParseResetTime(unittest.TestCase):
    def test_z_suffix_kept(self):
        self.assertEqual(plugin.parse_reset_time("2026-07-24T14:16:52Z"), "2026-07-24T14:16:52Z")

    def test_explicit_offset_kept(self):
        self.assertEqual(
            plugin.parse_reset_time("2026-07-24T22:16:52+08:00"),
            "2026-07-24T22:16:52+08:00",
        )

    def test_naive_timestamp_omitted(self):
        # Naive timestamps have no verified timezone; they must be omitted
        # rather than passed through (Core would reject the whole output).
        self.assertIsNone(plugin.parse_reset_time("2026-07-24T14:16:52"))

    def test_invalid_and_empty_values_omitted(self):
        for value in ("not-a-time", "", None, 123, {}):
            self.assertIsNone(plugin.parse_reset_time(value), repr(value))

    def test_bad_reset_time_does_not_break_other_items(self):
        payload = {
            "limits": [
                {"window": {"duration": 300, "timeUnit": "min"},
                 "detail": {"limit": "100", "used": "1", "resetTime": "2026-07-17T19:16:52"}}
            ],
            "usage": {"limit": "100", "remaining": "40", "resetTime": "2026-07-24T14:16:52Z"},
        }
        items = plugin.build_items(payload, "zh-Hans", translate())
        window = next(item for item in items if item["id"] == "kimi-window-300")
        weekly = next(item for item in items if item["id"] == "kimi-weekly")
        self.assertIsNone(window["resetAt"])
        self.assertEqual(window["used"], 1)
        self.assertEqual(weekly["resetAt"], "2026-07-24T14:16:52Z")


class TestErrorFormat(unittest.TestCase):
    """Error output must use {"error": "message"} format with no items."""

    def test_missing_api_key_outputs_error_field_not_items(self):
        output = run_main([])
        self.assertIn("error", output)
        self.assertNotIn("items", output)

    def test_missing_api_key_exits_zero(self):
        with patch("sys.argv", ["kimi-usage-plugin.py"]):
            with patch("sys.stdout", new_callable=StringIO):
                try:
                    plugin.main()
                    exit_code = 0
                except SystemExit as e:
                    exit_code = e.code or 0
        self.assertEqual(exit_code, 0)

    def test_empty_payload_outputs_no_quota_error(self):
        output = run_main(["--usageboard-param", "API_KEY=fake"], fake_response={})
        self.assertIn("error", output)
        self.assertNotIn("items", output)


class TestBuildItems(unittest.TestCase):
    """build_items parses the 5-hour window, weekly quota, and total quota."""

    def test_parses_window_and_weekly(self):
        items = plugin.build_items(FAKE_USAGE, "zh-Hans", translate())
        self.assertEqual(len(items), 2)

        window = next(item for item in items if item["id"] == "kimi-window-300")
        # detail.used="1" (explicit) → 1/100 = 1%: normal, blue
        self.assertEqual(window["used"], 1)
        self.assertEqual(window["limit"], 100)
        self.assertEqual(window["status"], "normal")
        self.assertEqual(window["color"], "blue")
        self.assertIn("5 小时", window["name"])
        self.assertEqual(window["resetAt"], "2026-07-17T19:16:52Z")

        weekly = next(item for item in items if item["id"] == "kimi-weekly")
        # limit 100 - remaining 40 = 60 → 60%: normal, yellow
        self.assertEqual(weekly["used"], 60)
        self.assertEqual(weekly["limit"], 100)
        self.assertEqual(weekly["status"], "normal")
        self.assertEqual(weekly["color"], "yellow")
        self.assertEqual(weekly["resetAt"], "2026-07-24T14:16:52Z")

    def test_prefers_detail_used_over_limit_minus_remaining(self):
        payload = {
            "limits": [
                {"window": {"duration": 300}, "detail": {"limit": "100", "used": "5", "remaining": "90"}}
            ]
        }
        items = plugin.build_items(payload, "zh-Hans", translate())
        window = items[0]
        # explicit used=5 wins over 100-90=10
        self.assertEqual(window["used"], 5)

    def test_falls_back_to_limit_minus_remaining_without_used(self):
        payload = {
            "limits": [
                {"window": {"duration": 300}, "detail": {"limit": "100", "remaining": "30"}}
            ]
        }
        items = plugin.build_items(payload, "zh-Hans", translate())
        self.assertEqual(items[0]["used"], 70)

    def test_null_used_does_not_mask_remaining_fallback(self):
        # 服务端显式 "used": null 不得按 0 处理，需继续走 limit - remaining 回退。
        payload = {
            "limits": [
                {"window": {"duration": 300}, "detail": {"limit": "100", "used": None, "remaining": "40"}}
            ]
        }
        items = plugin.build_items(payload, "zh-Hans", translate())
        self.assertEqual(items[0]["used"], 60)

    def test_normalizes_window_timeunit_hour(self):
        payload = {
            "limits": [
                {"window": {"duration": 5, "timeUnit": "TIME_UNIT_HOUR"},
                 "detail": {"limit": "100", "used": "1", "remaining": "99"}}
            ]
        }
        items = plugin.build_items(payload, "zh-Hans", translate())
        # 5 hours normalized to 300 minutes → same id/label as the 300-minute window
        self.assertEqual(items[0]["id"], "kimi-window-300")
        self.assertIn("5 小时", items[0]["name"])

    def test_english_window_label(self):
        items = plugin.build_items(FAKE_USAGE, "en", translate())
        window = next(item for item in items if item["id"] == "kimi-window-300")
        self.assertIn("5 hours", window["name"])

    def test_skips_zero_limit_window(self):
        payload = {"limits": [{"window": {"duration": 300}, "detail": {"limit": 0, "remaining": 0}}]}
        items = plugin.build_items(payload, "zh-Hans", translate())
        self.assertEqual(items, [])


class TestMainFlow(unittest.TestCase):
    """main() with patched fetch_usage produces success payload and resolves badge."""

    def test_active_plan_comes_from_profile_for_the_configured_key(self):
        for name in ("Moderato", "Plus", "Vivace"):
            with self.subTest(name=name):
                result = run_main(["--usageboard-param", "API_KEY=fake", "--usageboard-param", "PLAN=Max"],
                                  FAKE_USAGE, {"user_level_name": name})
                self.assertEqual(result["badge"], name)
                self.assertEqual(result["schemaVersion"], 1)
                self.assertEqual(len(result["items"]), 2)

    def test_missing_profile_keeps_quota_and_ignores_legacy_plan_setting(self):
        for profile in (None, [], {"nickname": "Pro"}, {"user_level_name": "  "}):
            result = run_main(["--usageboard-param", "API_KEY=fake", "--usageboard-param", "PLAN=Plus"],
                              FAKE_USAGE, profile)
            self.assertNotIn("badge", result)
            self.assertNotIn("badgeColor", result)
            self.assertEqual(len(result["items"]), 2)

    def test_profile_uses_same_key_and_tolerates_transport_failure(self):
        with patch.object(plugin, "fetch_json", side_effect=TimeoutError) as fetch:
            self.assertIsNone(plugin.membership_name("example"))
        self.assertEqual(fetch.call_args.args[0], "https://api.kimi.com/coding/v1/me")
        self.assertEqual(fetch.call_args.kwargs["headers"]["Authorization"], "Bearer example")

    def test_metadata_offers_no_default_tier(self):
        lines = PLUGIN_PATH.read_text().splitlines()[:65]
        start = lines.index("# UsageBoardPlugin:")
        end = lines.index("# /UsageBoardPlugin")
        metadata = json.loads("\n".join(line[2:] for line in lines[start + 1:end]))
        self.assertEqual([p["name"] for p in metadata["parameters"]], ["API_KEY"])


if __name__ == "__main__":
    unittest.main()
