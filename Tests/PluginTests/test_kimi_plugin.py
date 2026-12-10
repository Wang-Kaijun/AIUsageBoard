"""Tests for kimi-usage-plugin.py — run with: python3 -m unittest discover -s Tests/PluginTests"""

import contextlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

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
from usageboard_support import chrome, login, profile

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

    def test_rpc_nanoseconds_on_system_python(self):
        self.assertEqual(plugin.parse_reset_time("2026-07-24T14:16:52.123456789Z"), "2026-07-24T14:16:52.123456Z")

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
    """Kimi Code windows and the shared membership pool have independent resets."""

    def test_shared_monthly_is_not_added_to_the_code_share(self):
        payload = {**FAKE_USAGE, "usages": {
            "limit_5h": {"used_ratio": 0.125},
            "limit_7d": {"used_ratio": 0.45},
            "limit_month_total": {"used_ratio": "0.875", "reset_time": "2026-08-09T12:15:00Z"},
            "limit_month_code": {"used_ratio": 0.2},
        }}
        output = run_main(["--usageboard-param", "API_KEY=fake"], payload, {"user_level_name": "Plus"})
        items = output["items"]
        self.assertEqual([item["id"] for item in items], ["kimi-window-300", "kimi-weekly", "kimi-monthly"])
        self.assertEqual([item["used"] for item in items], [12.5, 45, 87.5])
        self.assertEqual(items[0]["resetAt"], FAKE_USAGE["limits"][0]["detail"]["resetTime"])
        self.assertEqual(items[1]["resetAt"], FAKE_USAGE["usage"]["resetTime"])
        monthly = items[-1]
        self.assertEqual(monthly["name"], "共享月用量")
        self.assertEqual(monthly["limit"], 100)
        self.assertEqual(monthly["displayStyle"], "percent")
        self.assertEqual(monthly["resetAt"], "2026-08-09T12:15:00Z")
        self.assertEqual(monthly["status"], "warning")
        self.assertEqual(output["badge"], "Plus")

    def test_ratio_only_plan_without_weekly_limit(self):
        payload = {"usages": {
            "limit_5h": {"used_ratio": 0, "reset_time": "2026-07-18T12:00:00Z"},
            "limit_month_total": {"used_ratio": 0, "reset_time": "bad-date"},
        }}
        items = plugin.build_items(payload, "en", translate())
        self.assertEqual([i["id"] for i in items], ["kimi-window-300", "kimi-monthly"])
        self.assertEqual(items[0]["resetAt"], "2026-07-18T12:00:00Z")
        self.assertEqual(items[1]["name"], "Shared monthly usage")
        self.assertEqual(items[1]["used"], 0)
        self.assertIsNone(items[1]["resetAt"])

    def test_incomplete_monthly_data_never_implies_unused_quota(self):
        for value in (None, True, "", "bad", -0.1, "NaN", "inf", {}, []):
            with self.subTest(value=value):
                payload = {**FAKE_USAGE, "usages": {
                    "limit_month_total": {"used_ratio": value},
                    "limit_month_code": {"used_ratio": 0.7},
                }}
                items = plugin.build_items(payload, "zh-Hans", translate())
                self.assertEqual([i["id"] for i in items], ["kimi-window-300", "kimi-weekly"])

    def test_monthly_exhaustion_is_independent_of_code_limits(self):
        items = plugin.build_items({"usages": {
            "limit_month_total": {"used_ratio": 1.02},
            "limit_7d": {"used_ratio": 0},
        }}, "en", translate())
        self.assertEqual([i["used"] for i in items], [0, 100])
        self.assertEqual(items[1]["status"], "critical")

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
            self.assertIsNone(plugin.membership_name(plugin.fetch_profile("example")))
        self.assertEqual(fetch.call_args.args[0], "https://api.kimi.com/coding/v1/me")
        self.assertEqual(fetch.call_args.kwargs["headers"]["Authorization"], "Bearer example")

    def test_metadata_offers_no_default_tier(self):
        lines = PLUGIN_PATH.read_text().splitlines()[:65]
        start = lines.index("# UsageBoardPlugin:")
        end = lines.index("# /UsageBoardPlugin")
        metadata = json.loads("\n".join(line[2:] for line in lines[start + 1:end]))
        self.assertEqual([p["name"] for p in metadata["parameters"]], ["API_KEY"])


class TestMembershipLogin(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(Path, "home", return_value=root))
        self.base = root / "Library/Application Support/UsageBoard"
        self.ready = root / "kimi" / "initialized"
        browser = root / "Chrome"
        browser.touch()
        stack.enter_context(patch.object(profile, "PROFILE_ROOT", root))
        stack.enter_context(patch.object(profile, "CHROME", browser))
        self.pipe = Mock()
        self.offscreen = stack.enter_context(patch.object(chrome, "offscreen",
                                                         return_value=contextlib.nullcontext(self.pipe)))
        self.open_window = stack.enter_context(patch.object(login, "open_login_window"))
        self.account = {"user_id": "same", "user_level_name": "Moderato"}
        self.web = {"account": "same", "used_ratio": 0.615, "reset_time": "2027-01-02T00:15:00Z"}
        self.probes = []

        def respond(method, params, session=None):
            if method == "Target.createTarget":
                return {"targetId": "tab"}
            if method == "Target.attachToTarget":
                return {"sessionId": "session"}
            if method == "Page.navigate":
                self.assertEqual(params["url"], plugin.MEMBERSHIP_URL)
                return {}
            self.assertEqual(method, "Runtime.evaluate")
            self.assertTrue(params["awaitPromise"])
            if self.probes:
                return {"result": {"value": {"state": self.probes.pop(0)}}}
            return {"result": {"value": {"state": "ready", "nodes": self.web}}}

        self.pipe.call.side_effect = respond

    def prepare_profile(self):
        (self.ready.parent / "chrome-data").mkdir(parents=True)
        self.ready.touch()

    def save_snapshot(self, *, key="fake", reset="2099-06-01T00:00:00Z", used=43.5):
        state_id = "FB9A89F1-C2C4-4215-A378-AD53727D614B"
        (self.base / "states").mkdir(parents=True, exist_ok=True)
        (self.base / "config.json").write_text(json.dumps({"plugins": [{
            "executablePath": str(PLUGIN_PATH), "stateID": state_id, "parameterValues": {"API_KEY": key}
        }]}))
        (self.base / "states" / (state_id + ".json")).write_text(json.dumps({
            "updatedAt": "2026-09-01T00:00:00Z",
            "items": [{"id": "kimi-monthly", "limit": 100, "used": used, "resetAt": reset}],
        }))

    def test_automatic_renewal_returns_to_subscription_page_once(self):
        self.prepare_profile()
        self.probes = ["loading", "login", "loading", "revisit", "revisit"]
        with patch.object(chrome, "sleep"):
            result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
        navigations = [c for c in self.pipe.call.call_args_list if c.args[0] == "Page.navigate"]
        self.assertEqual(len(navigations), 2)
        self.assertEqual(result["items"][-1]["used"], 61.5)
        self.assertEqual(result["badge"], "Moderato")
        self.open_window.assert_not_called()
        self.offscreen.assert_called_once()

    def test_confirmed_sign_out_prompts_only_after_grace_period(self):
        self.prepare_profile()
        self.save_snapshot()
        self.probes = ["login"] * 10
        clock = [0.0]
        with patch.object(chrome, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(chrome, "sleep", side_effect=lambda _: clock.__setitem__(0, clock[0]+1)):
            result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
        self.assertEqual(clock[0], 3)
        self.assertEqual(result["badge"], "月额度需登录")
        self.assertEqual([i["id"] for i in result["items"]], ["kimi-window-300", "kimi-weekly"])
        self.open_window.assert_not_called()

    def test_transient_failure_uses_same_key_month_until_reset_only(self):
        self.prepare_profile()
        self.save_snapshot()
        self.probes = ["unavailable"]
        result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
        self.assertEqual([i["used"] for i in result["items"]], [1, 60, 43.5])
        self.assertEqual(result["items"][-1]["name"], "共享月用量（缓存）")
        self.assertEqual(result["badge"], "Moderato")
        self.assertNotIn("fake", json.dumps(result))
        # A successful refresh immediately replaces the cached value and label.
        result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
        self.assertEqual(result["items"][-1]["used"], 61.5)
        self.assertEqual(result["items"][-1]["name"], "共享月用量")

    def test_profile_timeout_can_reuse_a_verified_month_for_this_key(self):
        self.save_snapshot(used=0)
        result = run_main(["--usageboard-param", "API_KEY=fake", "--usageboard-param", "USAGEBOARD_LANGUAGE=en"],
                          FAKE_USAGE, None)
        self.assertEqual(result["items"][-1]["name"], "Monthly (cached)")
        self.assertEqual(result["items"][-1]["used"], 0)
        self.offscreen.assert_not_called()

    def test_rejects_wrong_key_expired_or_damaged_cache_and_mismatched_browser(self):
        self.prepare_profile()
        self.offscreen.side_effect = TimeoutError()
        for case in ({"key": "other"}, {"reset": "2000-01-01T00:00:00Z"}, {"reset": None},
                     {"reset": "invalid"}, {"used": -1}, {"used": True}, {"used": "abc"}, {"used": 101}):
            with self.subTest(case=case):
                self.save_snapshot(**case)
                result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
                self.assertEqual(len(result["items"]), 2)
        self.offscreen.side_effect = None
        self.save_snapshot()
        self.web["account"] = "other"
        result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
        self.assertEqual(len(result["items"]), 2)

    def test_cached_data_cannot_verify_interactive_sign_in(self):
        self.save_snapshot()
        self.probes = ["unavailable"]
        self.assertIsNone(plugin.membership_month(self.account, sign_in=True, api_key="fake"))
        self.assertFalse(self.ready.exists())

    @unittest.skipUnless(shutil.which("node"), "Node is needed to exercise the browser probe")
    def test_browser_probe(self):
        subprocess.run(["node", str(Path(__file__).with_name("kimi_membership_test.js"))],
                       check=True, timeout=10)

    def test_without_sign_in_only_the_code_api_is_used(self):
        result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
        self.assertEqual(len(result["items"]), 2)
        self.offscreen.assert_not_called()
        self.open_window.assert_not_called()
        self.assertFalse(self.ready.parent.exists())

    def test_sign_in_verifies_account_and_refreshes_without_a_visible_window(self):
        with patch.object(sys, "argv", ["kimi-usage-plugin.py", "--sign-in"]), \
             patch.object(sys, "stdin", StringIO("fake")), \
             patch.object(plugin, "fetch_profile", return_value=self.account):
            self.assertEqual(plugin.main(), 0)
        self.assertTrue(self.ready.is_file())
        result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
        self.open_window.assert_called_once_with(self.ready.parent / "chrome-data", plugin.MEMBERSHIP_URL)
        self.assertEqual(len(result["items"]), 3)
        monthly = result["items"][-1]
        self.assertEqual(monthly["id"], "kimi-monthly")
        self.assertEqual(monthly["used"], 61.5)
        self.assertEqual(monthly["resetAt"], self.web["reset_time"])
        self.assertNotIn("same", json.dumps(result))

    def test_rejects_another_account_and_preserves_code_windows_on_failure(self):
        self.web["account"] = "other"
        self.assertIsNone(plugin.membership_month(self.account, sign_in=True))
        self.assertFalse(self.ready.exists())
        self.ready.touch()
        for failure in (None, TimeoutError(), ValueError()):
            with self.subTest(failure=failure):
                self.offscreen.side_effect = failure
                result = run_main(["--usageboard-param", "API_KEY=fake"], FAKE_USAGE, self.account)
                self.assertEqual([i["id"] for i in result["items"]], ["kimi-window-300", "kimi-weekly"])

    def test_code_monthly_quota_skips_membership_request(self):
        data = {**FAKE_USAGE, "usages": {"limit_month_total": {"used_ratio": 0.33}}}
        with patch.object(plugin, "membership_month", side_effect=AssertionError("unnecessary query")):
            result = run_main(["--usageboard-param", "API_KEY=fake"], data, self.account)
        self.assertEqual(result["items"][-1]["used"], 33)


if __name__ == "__main__":
    unittest.main()
