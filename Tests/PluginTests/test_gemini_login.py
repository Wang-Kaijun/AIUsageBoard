from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from unittest import TestCase, main
import contextlib
import io
import os
import subprocess
import sys

PLUGINS = Path(__file__).resolve().parents[2] / 'Plugins'
sys.path.insert(0, str(PLUGINS))
from usageboard_support import chrome, login, profile, LoginRequired, SourceUnavailable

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
        finish.assert_called_once_with(self.data,'host-245','new')
        proc.wait.assert_called_once_with(timeout=12)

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
