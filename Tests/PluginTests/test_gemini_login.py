from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from unittest import TestCase, main
import base64
import contextlib
import io
import json
import os
import sqlite3
import subprocess
import sys

PLUGINS = Path(__file__).resolve().parents[2] / 'Plugins'
sys.path.insert(0, str(PLUGINS))
from usageboard_support import chrome, google_plan, login, profile, LoginRequired, SourceUnavailable

class GeminiSessionTests(TestCase):
    def setUp(self):
        base = TemporaryDirectory()
        self.addCleanup(base.cleanup)
        root = Path(base.name)
        self.root = root/'profiles'
        browser = root/'Chrome'
        browser.touch()
        for attr, val in [('PROFILE_ROOT',self.root), ('CHROME',browser)]:
            patcher = patch.object(profile, attr, val); patcher.start(); self.addCleanup(patcher.stop)
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        self.data = self.root/'gemini/chrome-data'
        self.ready = self.data.parent/'initialized'

    def partial(self):
        (self.data/'Default').mkdir(parents=True)
        (self.data/'Default/Preferences').write_text('{}')

    def test_cold_profile_never_opens_browser_and_grok_keeps_its_gate(self):
        with patch.object(chrome, 'offscreen', side_effect=AssertionError):
            with self.assertRaises(LoginRequired), profile.locked_profile('gemini'): pass
            other = self.root/'grok-build/chrome-data/Default'; other.mkdir(parents=True); (other/'Preferences').touch()
            with self.assertRaises(LoginRequired), profile.locked_profile('legacy'): pass

    def test_only_real_quota_marks_existing_profile_ready(self):
        self.partial()
        def read(value):
            pipe = Mock()
            def call(method, *args):
                return {'Target.createTarget':{'targetId':'1'},'Target.attachToTarget':{'sessionId':'2'},
                        'Page.navigate':{},'Runtime.evaluate':{'result':{'value':value}}}[method]
            pipe.call.side_effect = call
            with patch.object(chrome,'offscreen',return_value=contextlib.nullcontext(pipe)):
                return chrome.dashboard('gemini','https://gemini.google.com/usage', lambda nodes:[{'id':'q'}] if nodes else [])
        with self.assertRaises(LoginRequired): read({'state':'login'})
        self.assertFalse(self.ready.exists())
        record = read({'state':'ready','nodes':['usage'],'plan':'Google AI Pro'})
        self.assertEqual(record['badge'],'Google AI Pro')
        self.assertTrue(self.ready.is_file())

    def test_background_reader_declines_busy_profile(self):
        self.partial()
        with profile.locked_profile('gemini',setup=True):
            with self.assertRaises(SourceUnavailable), profile.locked_profile('gemini'): pass
        with patch.object(profile,'chrome_owns_profile',return_value=True):
            with self.assertRaises(SourceUnavailable), profile.locked_profile('gemini'): pass

    def test_missing_gemini_badge_uses_google_one_for_the_selected_account(self):
        self.partial()
        account = "same@example.com"
        for observed in (account, "other@example.com", None):
            with self.subTest(account=observed):
                def response(method, params, session=None):
                    if method == "Target.createTarget":
                        return {"targetId": "1"}
                    if method == "Target.attachToTarget":
                        return {"sessionId": "2"}
                    if method == "Page.navigate":
                        return {"errorText": "not available"} if observed is None and "one.google.com" in params["url"] else {}
                    if "location.origin !== 'https://one.google.com'" in params["expression"]:
                        value = {"plan": "Google AI Pro (5 TB)", "account": observed}
                    else:
                        value = {"state": "ready", "nodes": ["usage"], "index": 2, "account": account}
                    return {"result": {"value": value}}

                pipe = Mock(call=Mock(side_effect=response))
                with patch.object(chrome, "offscreen", return_value=contextlib.nullcontext(pipe)), \
                     patch.object(chrome, "remember_plan") as remember:
                    result = chrome.dashboard("gemini", "https://gemini.google.com/u/2/usage",
                                              lambda nodes: [{"id": "q"}])
                pipe.call.assert_any_call("Page.navigate", {"url": "https://one.google.com/settings?authuser=2&hl=en"}, "2")
                if observed == account:
                    self.assertEqual(result["badge"], "Google AI Pro")
                    remember.assert_called_once_with(account, "Google AI Pro")
                else:
                    self.assertEqual(result, [{"id": "q"}])
                    remember.assert_not_called()

    def test_gemini_without_account_header_uses_matched_local_membership(self):
        self.partial()
        email = b"same@example.com"
        account = bytes((26, len(email))) + email + b"\x48\x01\x52\x02id"
        saved = base64.b64encode(bytes((10, len(account))) + account).decode()
        (self.data / "Default/Preferences").write_text(
            json.dumps({"gaia_cookie": {"last_list_accounts_binary_data": saved}})
        )
        pipe = Mock()
        pipe.call.side_effect = [
            {"targetId": "1"}, {"sessionId": "2"}, {},
            {"result": {"value": {"state": "ready", "nodes": ["usage"], "index": 0}}},
        ]
        with patch.object(chrome, "offscreen", return_value=contextlib.nullcontext(pipe)), \
             patch.object(chrome, "recent_plan", return_value=None), \
             patch.object(chrome, "antigravity_ide_plan", return_value="Google AI Pro") as local_plan:
            result = chrome.dashboard("gemini", "https://gemini.google.com/usage", lambda _: [{"id": "q"}])
        local_plan.assert_called_once_with("same@example.com")
        self.assertEqual(result["badge"], "Google AI Pro")

    def test_ide_status_reads_current_tier_for_the_same_account(self):
        def field(index, value):
            tag = index * 8 + 2
            def varint(number):
                return bytes([number]) if number < 128 else bytes([number % 128 + 128]) + varint(number // 128)
            return varint(tag) + varint(len(value)) + value

        current = field(1, b"g1-pro-tier") + field(2, b"Google AI Pro")
        status = field(7, b"same@example.com") + field(36, current) + field(38, b"Google AI Ultra")
        entry = field(1, field(2, field(1, base64.b64encode(status))))
        database = self.root / "status.db"
        database.parent.mkdir()
        with closing(sqlite3.connect(database)) as db:
            db.execute("CREATE TABLE ItemTable (key TEXT, value TEXT)")
            db.execute("INSERT INTO ItemTable VALUES (?, ?)",
                       ("antigravityUnifiedStateSync.userStatus", base64.b64encode(entry).decode()))
            db.commit()
        self.assertEqual(google_plan.antigravity_ide_plan("same@example.com", database), "Google AI Pro")
        self.assertIsNone(google_plan.antigravity_ide_plan("elsewhere@example.com", database))
        old = google_plan.time() - google_plan.IDE_FRESH_FOR - 1
        os.utime(database, (old, old))
        self.assertIsNone(google_plan.antigravity_ide_plan("same@example.com", database))

    def test_cached_google_plan_is_account_specific_and_expires(self):
        with patch.object(google_plan, "CACHE", self.root / "plan"), \
             patch.object(google_plan, "time", return_value=10) as clock:
            google_plan.remember_plan("Email@example.com", "Google AI Ultra")
            self.assertEqual(google_plan.recent_plan("email@example.com"), "Google AI Ultra")
            self.assertIsNone(google_plan.recent_plan("other@example.com"))
            self.assertNotIn("example.com", next(google_plan.CACHE.iterdir()).read_text())
            clock.return_value += google_plan.FRESH_FOR + 1
            self.assertIsNone(google_plan.recent_plan("email@example.com"))

    def test_resume_uses_saved_session_without_reopening(self):
        self.partial()
        with patch.object(login, 'gemini_gui_owner',return_value='host-245'), patch.object(login,'finish_gemini_window') as finish, patch.object(login,'verify_usage',return_value=True) as verify, patch.object(login,'settings',return_value={'ACCOUNT_INDEX':'02'}), patch.object(subprocess,'Popen',side_effect=AssertionError('should not open a new window')):
            self.assertTrue(login.sign_in('gemini','Gemini'))
        finish.assert_called_once_with(self.data,'host-245','resume')
        verify.assert_called_once_with('gemini','Gemini','ACCOUNT_INDEX=02')

    def test_expired_session_reopens_once_and_verifies_on_close(self):
        self.partial()
        with patch.object(login,'gemini_gui_owner',return_value=None), patch.object(login,'open_gemini_window') as open_window, patch.object(login,'verify_usage',side_effect=[False,True]) as verify, patch.object(login,'settings',return_value={'ACCOUNT_INDEX':'2'}):
            self.assertTrue(login.sign_in('gemini','Gemini'))
        open_window.assert_called_once_with(self.data,'https://gemini.google.com/u/2/usage')
        self.assertEqual(verify.call_count, 2)
        self.assertFalse(self.ready.exists())  # only the real quota reader marks success

    def test_new_window_is_watched_for_close(self):
        self.partial(); proc=Mock(pid=245);proc.poll.return_value=None;proc.wait.return_value=0
        with patch.object(subprocess,'Popen',return_value=proc) as popen, patch.object(login,'gemini_gui_owner',return_value='host-245'), patch.object(login,'finish_gemini_window') as finish:
            login.open_gemini_window(self.data,'https://gemini.google.com/usage')
        self.assertIn('--user-data-dir='+str(self.data),popen.call_args.args[0])
        self.assertIn('--disable-features=MacAppCodeSignClone',popen.call_args.args[0])
        self.assertNotIn('--test-type=browser',popen.call_args.args[0])
        finish.assert_called_once_with(self.data,'host-245','new')
        proc.wait.assert_called_once_with(timeout=12)

    def test_background_chrome_suppresses_app_copy_and_shortcut_creation(self):
        process = Mock()
        process.poll.return_value = 0
        with patch.object(chrome.subprocess, "Popen", return_value=process) as popen:
            with chrome.offscreen(self.data, 10):
                pass
        command = popen.call_args.args[0]
        self.assertIn("--user-data-dir=" + str(self.data), command)
        self.assertIn("--disable-features=MacAppCodeSignClone", command)
        self.assertIn("--test-type=browser", command)
        self.assertIn("--remote-debugging-pipe", command)

    def test_only_the_exact_gui_process_can_be_closed(self):
        self.partial(); (self.data/'SingletonLock').symlink_to('ourmac-245')
        target=str(profile.CHROME)+' --user-data-dir='+str(self.data)
        for command, expected in [(target+' --new-window','ourmac-245'), (target+' --headless',None),(target+'-other --new-window',None),(str(profile.CHROME)+' --new-window',None),(target+' --type=renderer',None)]:
            with self.subTest(command=command), patch.object(login.socket,'gethostname',return_value='ourmac'), patch.object(subprocess,'run',return_value=Mock(stdout=command)):
                self.assertEqual(login.gemini_gui_owner(self.data),expected)

    def test_busy_verify_retries_without_asking_for_credentials(self):
        with patch.object(subprocess,'run',side_effect=[Mock(stdout='{"error":"此账户正在登录或查询。"}'),Mock(stdout='{"items":[{},{}]}')]), patch.object(login,'sleep'):
            self.assertTrue(login.verify_usage('gemini','Gemini','ACCOUNT_INDEX='))

    def test_launcher_still_dedicated_and_grok_cli_separate(self):
        cmd=PLUGINS / '登录 Gemini 账户.command'
        self.assertTrue(os.access(cmd,os.X_OK))
        self.assertIn('usageboard_support.login gemini',cmd.read_text())
        with patch.object(login,'settings',return_value={}),patch.object(login,'verify_usage',return_value=True),patch.object(login,'resume_gemini',side_effect=AssertionError):
            self.assertTrue(login.sign_in('grok-build','Grok Build'))

if __name__=='__main__': main()
