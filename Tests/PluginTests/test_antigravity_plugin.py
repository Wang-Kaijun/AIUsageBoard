from contextlib import redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
import os
import sys


PLUGINS = Path(__file__).resolve().parents[2] / "Plugins"
sys.path.insert(0, str(PLUGINS))
import usageboard_support
from usageboard_support import agy_plan, google_plan

spec = spec_from_file_location("antigravity_plugin", PLUGINS / "antigravity-usage-plugin.py")
agy = module_from_spec(spec)
spec.loader.exec_module(agy)

VERSION = CompletedProcess(["agy", "--version"], 0, stdout=b"1.5.5\n")
USAGE_COMMAND = ["/fake/agy", "-p", "/usage", "--output-format", "json"]


class AntigravityTimeoutTests(TestCase):
    def test_retries_transient_failures_with_longer_host_timeout(self):
        usage = {
            "status": "SUCCESS",
            "command": {"name": "usage", "data": {"groups": [{
                "name": "Gemini Models",
                "buckets": [{"id": "gemini-5h", "window": "5h", "remaining_fraction": 0.75}],
            }]}},
        }
        fresh = CompletedProcess(USAGE_COMMAND, 0, stdout=json.dumps(usage).encode(), stderr=b"")
        failures = [
            TimeoutExpired(USAGE_COMMAND, 18),
            CompletedProcess(USAGE_COMMAND, 1, stdout=b"", stderr=b"Post to service failed: EOF"),
        ]
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                with patch.dict(os.environ, {"USAGEBOARD_EXECUTION_TIMEOUT_SECONDS": "45.0"}), \
                     patch.object(agy, "executable", return_value="/fake/agy"), \
                     patch.object(agy.subprocess, "run", side_effect=[VERSION, failure, fresh]) as run:
                    self.assertEqual(agy.read_usage({}, True)[0]["used"], 25)
                self.assertEqual([call.kwargs["timeout"] for call in run.call_args_list], [3, 18, 18])
                self.assertEqual([call.args[0] for call in run.call_args_list[1:]], [USAGE_COMMAND, USAGE_COMMAND])
                self.assertEqual(run.call_args.kwargs["env"]["AGY_CLI_DISABLE_AUTO_UPDATE"], "true")

    def test_timeout_preserves_cached_timestamp_and_badge(self):
        saved = {"updatedAt": "2026-12-08T12:57:55Z", "items": [{"id": "gemini-5h"}]}
        output = StringIO()
        timeouts = [TimeoutExpired(USAGE_COMMAND, 18), TimeoutExpired(USAGE_COMMAND, 18)]
        with patch.dict(os.environ, {"USAGEBOARD_EXECUTION_TIMEOUT_SECONDS": "45.0"}), \
             patch.object(agy, "executable", return_value="/fake/agy"), \
             patch.object(agy.subprocess, "run", side_effect=[VERSION, *timeouts]), \
             patch.object(usageboard_support, "cached_snapshot", return_value=saved), \
             patch.object(usageboard_support.signal, "signal"), \
             patch.object(sys, "argv", ["antigravity-usage-plugin.py"]), redirect_stdout(output):
            usageboard_support.run_plugin(agy.read_usage)
        self.assertEqual(json.loads(output.getvalue()), dict(saved, badge="上次记录", badgeColor="gray"))

    def test_older_host_keeps_the_shorter_query_budget(self):
        with patch.dict(os.environ, {"USAGEBOARD_EXECUTION_TIMEOUT_SECONDS": "15.0"}), \
             patch.object(agy, "executable", return_value="/fake/agy"), \
             patch.object(agy.subprocess, "run", side_effect=[VERSION, TimeoutExpired(USAGE_COMMAND, 10.5)]) as run:
            with self.assertRaises(usageboard_support.SourceUnavailable):
                agy.read_usage({}, True)
        self.assertEqual([call.kwargs["timeout"] for call in run.call_args_list], [1.5, 10.5])

    def test_plan_lookup_uses_the_account_from_this_usage_run(self):
        with TemporaryDirectory() as home, patch.object(agy.Path, "home", return_value=Path(home)), \
             patch.object(google_plan, "CACHE", Path(home) / "plans"):
            directory = Path(home) / ".gemini/antigravity-cli/log"
            directory.mkdir(parents=True)
            google_plan.remember_plan("same@example.com", "Google AI Pro")
            (directory / "cli-20261208_230000.log").write_text(
                "workspaceDirs=[/unrelated]\nOAuth: authenticated successfully as other@example.com\n"
            )
            data = {"groups": [{"buckets": [{"id": "group", "remaining_fraction": 0.5}]}]}

            def query(path, timeout, cwd, env):
                (directory / "cli-20261208_220000.log").write_text(
                    f"workspaceDirs=[{Path(cwd).resolve()}]\nOAuth: authenticated successfully as same@example.com\n"
                )
                return {"status": "SUCCESS", "command": {"name": "usage", "data": data}}

            with patch.object(agy, "query_agy", side_effect=query), \
                 patch.object(agy, "executable", return_value="/fake/agy"), \
                 patch.object(agy.subprocess, "run", return_value=VERSION):
                self.assertEqual(agy.read_usage({}, True)["badge"], "Google AI Pro")
                data["plan_tier"] = "Google AI Ultra"
                self.assertEqual(agy.read_usage({}, True)["badge"], "Google AI Ultra")

    def test_statusline_command_reads_tier_without_a_prompt(self):
        with TemporaryDirectory() as directory, patch.object(google_plan, "CACHE", Path(directory) / "cache"):
            program = Path(directory) / "agy"
            program.write_text(
                f"#!{sys.executable}\n"
                "import json, subprocess, sys, time\n"
                "settings = json.loads(sys.argv[sys.argv.index('--settings') + 1])\n"
                "assert '-p' not in sys.argv and '--prompt-interactive' not in sys.argv\n"
                "payload = json.dumps({'email': 'same@example.com', 'plan_tier': 'Google AI Pro'})\n"
                "subprocess.run(settings['statusLine']['command'], input=payload, text=True, shell=True, check=True)\n"
                "time.sleep(10)\n",
                encoding="utf-8",
            )
            program.chmod(0o700)
            self.assertEqual(agy_plan.status_plan(str(program), directory, {}, "same@example.com", 3), "Google AI Pro")
            self.assertEqual(google_plan.recent_plan("same@example.com"), "Google AI Pro")
            self.assertIsNone(agy_plan.status_plan(str(program), directory, {}, "other@example.com", 0.4))
            self.assertIsNone(google_plan.recent_plan("other@example.com"))
