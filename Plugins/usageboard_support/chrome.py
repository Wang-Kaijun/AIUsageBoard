"""Read official quota pages in a private, offscreen Chrome process."""

from contextlib import contextmanager
from time import monotonic, sleep
from urllib.parse import urlsplit
import json
import os
import re
import select
import subprocess

from . import SourceUnavailable, timestamp
from .profile import chrome_args, locked_profile, login_needed


SITES = {
    "gemini": ("https://gemini.google.com", r"/(?:u/\d+/)?usage/?"),
    "legacy": ("https://cursor.com", r"/api/usage-summary/?"),
    "weekly": ("https://grok.com", r"/dashboard(?:/usage)?/?"),
}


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
    args = chrome_args(data) + ["--headless", "--remote-debugging-pipe", "--disable-extensions"]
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
        const planLabel = s.gemini ? /^(?:Google AI (?:Plus|Pro|Ultra)(?: \\([^)]+\\))?|Free)$/i
                                   : /^(?:SuperGrok(?: Heavy)?|Grok (?:Business|Enterprise)|Free)$/i;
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
        if (nodes.length) return {state:'ready', nodes, plan};
      }
      const b = document.body.innerText.slice(0, 1800);
      if (/performing security verification|verify you are human|sign in to continue|please sign in|unauthori[sz]ed|请先登录|请登录以继续|正在进行安全验证/i.test(b)) {
        return {state:'login'};
      }
      return {state:'loading'};
    })()"""


def dashboard(site, url, parse, headings=()):
    if not allowed_url(site, url):
        raise ValueError("Unexpected quota URL")
    deadline = monotonic() + 10.7
    expression = probe_expression(site, url, headings)
    try:
        with locked_profile(site) as (data, ready), offscreen(data, deadline) as pipe:
            target = pipe.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session = pipe.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            nav = pipe.call("Page.navigate", {"url": url}, session)
            if nav.get("errorText"):
                raise OSError("Quota page did not load")
            while monotonic() < deadline:
                result = pipe.call("Runtime.evaluate", {"expression": expression, "returnByValue": True}, session)
                value = result.get("result", {}).get("value") or {}
                if value.get("state") == "login":
                    raise login_needed(site)
                if value.get("state") == "ready":
                    items = parse(value["nodes"])
                    if items:
                        if site == "gemini" and not ready.exists():
                            ready.touch(mode=0o600)
                        plan = value.get("plan")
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
