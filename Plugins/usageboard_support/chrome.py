"""Read official quota pages in a private, offscreen Chrome process."""

from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit
import json
import os
import re
import select
import subprocess

from . import SourceUnavailable, timestamp
from .google_plan import account_key, antigravity_ide_plan, default_chrome_account, google_plan_name, recent_plan, remember_plan
from .profile import chrome_args, locked_profile, login_needed


SITES = {
    "gemini": ("https://gemini.google.com", r"/(?:u/\d+/)?usage/?"),
    "kimi": ("https://www.kimi.com", r"/membership/subscription/?"),
    "legacy": ("https://cursor.com", r"/api/usage-summary/?"),
    "weekly": ("https://grok.com", r"/dashboard(?:/usage)?/?"),
    "grok-bot": ("https://cursor.com", r"/api/auth/me/?"),
}


GOOGLE_PLAN_PROBE = r"""
  function visible(element) {
    return element && !element.closest('script, style, template, noscript, svg, [hidden], [aria-hidden="true"]')
      && element.getClientRects().length > 0 && getComputedStyle(element).visibility !== 'hidden';
  }
  function googleAccount() {
    const accounts = new Set();
    const selectors = 'a[href^="https://accounts.google.com/SignOutOptions"],'
      + '[aria-label^="Google Account"], [aria-label^="Google 帐号"], [aria-label^="Google 账号"],'
      + '[aria-label^="Google 帳戶"], [aria-label^="Google 帳號"], [aria-label^="Google アカウント"]';
    for (const element of document.querySelectorAll(selectors)) {
      if (!visible(element) || element.closest('[role="menu"]')) continue;
      const label = element.getAttribute('aria-label') || element.title || '';
      const email = label.match(/[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}/gi);
      if (email?.length === 1) accounts.add(email[0].toLowerCase());
    }
    return accounts.size === 1 ? [...accounts][0] : '';
  }
  function googlePlan() {
    const clean = text => text.trim().replace(/\s+/g, ' ');
    const declared = /^(?:your (?:current )?(?:plan|subscription|membership(?: plan)?)|current (?:plan|subscription|membership(?: plan)?)|membership plan|(?:(?:您|你)(?:的)?\s*(?:当前|目前|現有)?|当前|目前|現有)\s*(?:的)?(?:会员方案|會員方案|会员资格|會員資格|会籍|套餐|订阅方案|訂閱方案|方案|计划|計劃|订阅|訂閱))\s*(?:是|is)?\s*[:：]?\s*(.*)$/i;
    const name = /^(Google AI (?:Lite|Plus|Pro|Ultra)|Free)(?:\s*(?:\([^)]+\)|（[^）]+）))?$/i;
    const matches = new Set();
    const add = label => {
      const tier = name.exec(label)?.[1];
      if (tier) matches.add(tier.toLowerCase());
    };
    for (const element of document.querySelectorAll('[aria-label], [title]')) {
      if (!visible(element)) continue;
      for (const attribute of ['aria-label', 'title']) {
        const label = declared.exec(clean(element.getAttribute(attribute) || ''))?.[1];
        if (label) add(label);
      }
    }
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let section = null;
    for (let node = walk.nextNode(); node; node = walk.nextNode()) {
      const element = node.parentElement;
      if (node.nodeValue.length > 200 || !visible(element)) continue;
      const text = clean(node.nodeValue);
      if (!text) continue;
      if (element.closest('a, button, [role="button"]')) { section = null; continue; }
      const heading = declared.exec(text);
      if (heading) {
        add(heading[1]);
        section = heading[1] ? null : element.parentElement;
        if (section) {
          const nearby = section.parentElement?.innerText || '';
          if (nearby.length <= 220 && !/upgrade to|get google ai|try google ai|升级至|升級至/i.test(nearby)) {
            const names = new Set(nearby.split('\n').map(clean).map(label => name.exec(label)?.[1]?.toLowerCase())
                                  .filter(Boolean));
            if (names.size === 1) add([...names][0]);
          }
        }
      } else {
        if (section?.contains(node)) add(text);
        section = null;
      }
    }
    return matches.size === 1 ? [...matches][0] : '';
  }
"""


def allowed_url(site, url):
    parts = urlsplit(url)
    origin, path = SITES[site]
    return parts.scheme + "://" + parts.netloc.lower() == origin and bool(re.fullmatch(path, parts.path))


class BrowserPipe:
    """Request/reply transport over the child process's private file descriptors."""

    def __init__(self, proc, deadline):
        self.proc = proc
        self.deadline = deadline
        self.sequence = 0
        self.buffer = bytearray()

    def send(self, method, params=None, session=None):
        self.sequence += 1
        message = {"id": self.sequence, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.proc.stdin.write(json.dumps(message).encode() + b"\0")
        self.proc.stdin.flush()
        return self.sequence

    def call(self, method, params=None, session=None):
        request_id = self.send(method, params, session)
        while monotonic() < self.deadline:
            boundary = self.buffer.find(b"\0")
            if boundary >= 0:
                packet = json.loads(bytes(self.buffer[:boundary]))
                del self.buffer[:boundary + 1]
                if packet.get("id") == request_id:
                    if "error" in packet:
                        message = str(packet["error"].get("message", "")).lower()
                        if method == "Runtime.evaluate" and "context" in message and (
                                "destroyed" in message or "cannot find" in message):
                            return {}
                        raise OSError("Browser command failed")
                    return packet["result"]
                continue
            if not select.select([self.proc.stdout], [], [], max(0, self.deadline - monotonic()))[0]:
                break
            chunk = os.read(self.proc.stdout.fileno(), 65536)
            if not chunk or len(self.buffer) + len(chunk) > 1024 * 1024:
                raise OSError("Browser pipe closed or response exceeded limit")
            self.buffer.extend(chunk)
        raise TimeoutError("Browser deadline reached")


@contextmanager
def offscreen(data, deadline):
    # Chrome's DevTools pipe expects FD 3 for requests and FD 4 for replies.
    # The shell only maps descriptors. All executable paths and flags are argv.
    fd_map = 'exec 3<&0 4>&1 </dev/null >/dev/null; exec "$@"'
    # On macOS Chrome's test-type switch also prevents the creation and
    # update of web app shortcuts in Applications during background reads.
    args = chrome_args(data) + ["--headless", "--remote-debugging-pipe", "--disable-extensions", "--test-type=browser"]
    proc = subprocess.Popen(["/bin/sh", "-c", fd_map, "usageboard-chrome", "/usr/bin/nice", "-n", "10", *args],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    pipe = BrowserPipe(proc, deadline)
    try:
        yield pipe
    finally:
        try:
            if proc.poll() is None:
                pipe.send("Browser.close")
        except (BrokenPipeError, OSError):
            pass
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=1.2)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1)
        finally:
            proc.stdout.close()


def probe_expression(site, url, headings):
    origin, path = SITES[site]
    if site == "kimi":
        return Path(__file__).with_name("kimi_membership.js").read_text(encoding="utf-8")
    if site == "grok-bot":
        return r"""(async () => {
          if (location.href === 'about:blank') return {state:'loading'};
          if (location.origin !== 'https://cursor.com'
              || !/^\/api\/auth\/me\/?$/.test(location.pathname)) {
            return {state:'login'};
          }
          try {
            const response = await fetch('/api/dashboard/get-sand-usage-status', {
              method:'POST', credentials:'same-origin', redirect:'error', cache:'no-store',
              headers:{Accept:'application/json'}
            });
            if ([401, 403].includes(response.status)) return {state:'login'};
            if (!response.ok) return {state:'unavailable'};
            const usage = await response.json();
            const fields = ['usagePercent', 'nextResetTimestampUtc', 'grokPlanLabel',
              'isUnified', 'includedLimitZero', 'hasNonZeroIncludedLimit',
              'usesPooledEnterpriseAllowance', 'availableBankedResetCount', 'bankedResetExpiriesMs'];
            const snapshot = Object.fromEntries(fields.map(field => [field, usage[field]]));
            return {state:'ready', nodes:[JSON.stringify(snapshot)]};
          } catch (_) { return {state:'unavailable'}; }
        })()"""
    account = re.fullmatch(r"/u/(\d+)/usage/?", urlsplit(url).path) if site == "gemini" else None
    if account:
        path = r"/u/" + account.group(1) + r"/usage/?"
        if account.group(1) == "0":
            path = r"/(?:u/0/)?usage/?"
    header = "|".join(f"(?:{pattern})" for pattern in headings)
    config = json.dumps({"origin": origin, "path": f"^(?:{path})$", "header": f"^(?:{header})$",
                         "monthly": site == "legacy", "gemini": site == "gemini"})
    # Only the first-party page's quota fields or the few text nodes next to its
    # quota headings cross the pipe. The browser handles sign-in itself.
    return """(() => {
      const s = """ + config + """;
      if (location.href === 'about:blank') return {state:'loading'};
      if (location.origin !== s.origin || !new RegExp(s.path).test(location.pathname)) {
        return {state:location.protocol === 'https:' ? 'login' : 'loading'};
      }
      if (!document.body) return {state:'loading'};
      if (s.monthly) {
        const pre = document.querySelector('pre');
        if (pre) {
          let j;
          try { j = JSON.parse(pre.textContent); } catch (_) {}
          if (j && (j.individualUsage || j.isUnified)) {
            const p = j.individualUsage?.plan || {}, o = j.individualUsage?.onDemand || {};
            const safe = {isUnified:j.isUnified, isUnlimited:j.isUnlimited, billingCycleEnd:j.billingCycleEnd,
              individualUsage:{plan:{enabled:p.enabled, autoPercentUsed:p.autoPercentUsed,
                apiPercentUsed:p.apiPercentUsed, totalPercentUsed:p.totalPercentUsed},
                onDemand:{enabled:o.enabled, used:o.used, limit:o.limit}}};
            const plan = typeof j.membershipType === 'string' ? j.membershipType : '';
            return {state:'ready', nodes:[JSON.stringify(safe)], plan};
          }
          if (j && ([401,403].includes(j.statusCode) ||
              /unauthori[sz]ed|unauthenticated|not signed in/i.test(String(j.error || j.message || '')))) {
            return {state:'login'};
          }
        }
      } else {
        const root = document.querySelector('main, [role="main"]') || document.body;
        const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nodes = [];
        const heading = new RegExp(s.header, 'i');
        const planLabel = /^(?:SuperGrok(?: Heavy)?|Grok (?:Business|Enterprise)|Free)$/i;
        let take = 0, plan = '', planSection = null;
        for (let n = walk.nextNode(); n; n = walk.nextNode()) {
          if (!n.parentElement || n.parentElement.closest('script, style, template, noscript, svg, [hidden]')) continue;
          const t = n.nodeValue.trim().replace(/\\s+/g, ' ');
          if (!t || t.length > 160) continue;
          const declared = /^(?:your (?:current )?plan|current (?:plan|subscription)|当前(?:套餐|方案|订阅)|目前(?:方案|訂閱))\\s*[:：]?\\s*(.*)$/i.exec(t);
          if (!n.parentElement.closest('a,button,[role="button"]')) {
            const label = declared ? declared[1] : planSection?.contains(n) ? t : '';
            if (planLabel.test(label)) plan = label;
            planSection = declared && !declared[1] ? n.parentElement.parentElement : null;
          } else {
            planSection = null;
          }
          if (heading.test(t)) take = 9;
          if (take > 0 && nodes.length < 64) { nodes.push(t); take--; }
        }
        if (nodes.length) {
          if (s.gemini) {
            """ + GOOGLE_PLAN_PROBE + """
            const slot = /^\\/u\\/(\\d+)\\//.exec(location.pathname)?.[1]
              || new URLSearchParams(location.search).get('authuser') || '0';
            return {state:'ready', nodes, plan:googlePlan(), account:googleAccount(), index:Number(slot)};
          }
          return {state:'ready', nodes, plan};
        }
      }
      const b = document.body.innerText.slice(0, 1800);
      if (/performing security verification|verify you are human|sign in to continue|please sign in|unauthori[sz]ed|请先登录|请登录以继续|正在进行安全验证/i.test(b)) {
        return {state:'login'};
      }
      return {state:'loading'};
    })()"""


def google_one_plan(pipe, session, deadline, value):
    index = value.get("index")
    if type(index) is not int or not 0 <= index <= 999 or deadline - monotonic() < 0.5:
        return None, None
    expression = "(() => { const index = " + str(index) + ";" + GOOGLE_PLAN_PROBE + r"""
      if (location.origin !== 'https://one.google.com' || !document.body) return {};
      const path = /^\/(?:u\/(\d+)\/)?(?:settings|plans)\/?$/.exec(location.pathname);
      const slot = new URLSearchParams(location.search).get('authuser');
      if (!path || (slot !== null && slot !== String(index))
          || (path[1] || slot || '0') !== String(index)) return {wrongAccount:true};
      return {plan:googlePlan(), account:googleAccount()};
    })()"""
    expected = account_key(value.get("account"))
    for page in ("settings", "plans"):
        pipe.deadline = min(deadline, monotonic() + 3.5)
        if pipe.deadline - monotonic() < 0.5:
            break
        try:
            url = f"https://one.google.com/{page}?authuser={index}&hl=en"
            if pipe.call("Page.navigate", {"url": url}, session).get("errorText"):
                continue
            while monotonic() < pipe.deadline:
                result = pipe.call("Runtime.evaluate", {"expression": expression, "returnByValue": True}, session)
                membership = result.get("result", {}).get("value") or {}
                account = membership.get("account")
                actual = account_key(account)
                if membership.get("wrongAccount") or (expected and actual and expected != actual):
                    return None, None
                plan = google_plan_name(membership.get("plan"))
                if plan:
                    return plan, account or value.get("account")
                sleep(0.24)
        except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
            continue
    return None, None


def dashboard(site, url, parse, headings=(), *, setup=False):
    if not allowed_url(site, url):
        raise ValueError("Unexpected quota URL")
    start = monotonic()
    deadline = start + 10.7
    try:
        host_timeout = float(os.environ.get("USAGEBOARD_EXECUTION_TIMEOUT_SECONDS", "15"))
    except ValueError:
        host_timeout = 15
    plan_deadline = max(deadline, min(start + host_timeout - 3, start + 18.0))
    expression = probe_expression(site, url, headings)
    try:
        with locked_profile(site, setup=setup) as (data, ready), offscreen(data, deadline) as pipe:
            target = pipe.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session = pipe.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            nav = pipe.call("Page.navigate", {"url": url}, session)
            if nav.get("errorText"):
                raise OSError("Quota page did not load")
            revisited = False
            login_since = None
            while monotonic() < deadline:
                result = pipe.call("Runtime.evaluate", {"expression": expression, "returnByValue": True,
                                                        "awaitPromise": site in ("grok-bot", "kimi")}, session)
                value = result.get("result", {}).get("value") or {}
                state = value.get("state")
                if site == "kimi" and state == "revisit" and not revisited:
                    # The site finished renewing on another route. Return only
                    # to the validated subscription URL, at most once.
                    revisited = True
                    if pipe.call("Page.navigate", {"url": url}, session).get("errorText"):
                        break
                if state == "login":
                    # A sign-in button can briefly appear before Kimi restores
                    # the session. Require a continuous signed-out screen.
                    now = monotonic()
                    if login_since is None:
                        login_since = now
                    if site != "kimi" or now - login_since >= 3:
                        raise login_needed(site)
                else:
                    login_since = None
                if state == "unavailable":
                    break
                if state == "ready":
                    items = parse(value["nodes"])
                    if site == "kimi" and items is None:
                        # A rejected account must not fall back to cached usage.
                        return None
                    if site in ("grok-bot", "kimi"):
                        if items:
                            if setup:
                                ready.touch(mode=0o600)
                            return items
                        break
                    if items:
                        if site == "gemini" and not ready.exists():
                            ready.touch(mode=0o600)
                        plan = value.get("plan")
                        if site == "gemini":
                            account = value.get("account") or default_chrome_account(data, value.get("index"))
                            plan = google_plan_name(plan)
                            if plan:
                                remember_plan(account, plan)
                            else:
                                plan = recent_plan(account) or antigravity_ide_plan(account)
                                if not plan:
                                    plan, owner = google_one_plan(pipe, session, plan_deadline, dict(value, account=account))
                                    if plan:
                                        remember_plan(owner, plan)
                                    plan = plan or recent_plan(account)
                        if isinstance(plan, str) and plan.isprintable() and 0 < len(plan.strip()) <= 64:
                            plan = plan.strip()
                            if site == "legacy":
                                plan = {"pro": "Pro", "pro_plus": "Pro+", "ultra": "Ultra",
                                        "business": "Business", "free": "Free"}.get(plan.lower(), plan)
                            return {"updatedAt": timestamp(), "items": items, "badge": plan}
                        return items
                sleep(0.24)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass
    raise SourceUnavailable("本次后台查询未取得额度，请检查网络后再刷新。",
                            "The background query returned no quota. Check your connection and refresh again.")
