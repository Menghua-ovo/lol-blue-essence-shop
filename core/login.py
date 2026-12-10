"""
内置浏览器登录（Edge WebView2 内核 / Chrome 亦支持）

思路：
    1. 用系统 Edge 以「--app」模式打开道聚城登录页
       —— 独立窗口、无地址栏无标签，看起来就是软件自己的登录窗口
       —— 体积零增加（利用系统自带 Edge / WebView2 内核）
    2. 同时开 CDP 远程调试端口
    3. 轮询检测登录成功，成功后用 CDP 直接抓全部 Cookie
       —— 连 HttpOnly 的也能拿到，不用用户手动复制
    4. 再借浏览器上下文调 role.bind_list 拿 roleid（绕过该接口的风控）
    5. 完成后自动关掉浏览器窗口

这样全程零手动操作，比原来「打开浏览器 → F12 → 复制 → 粘贴」好得多。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from typing import Optional

from .daoju import (Session, calc_p_tk, parse_cookies,
                    session_from_cookie)

PROFILE_DIR_NAME = "ChromaShopBrowser"

# 道聚城 LOL 商城
DAOJU_URL = "https://daoju.qq.com/lol/"


def _find_browser() -> Optional[str]:
    """找 Edge 或 Chrome。优先 Edge（Win10/11 都有 WebView2 内核）。"""
    cands = [
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     r"Microsoft\Edge\Application\msedge.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     r"Google\Chrome\Application\chrome.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     r"Google\Chrome\Application\chrome.exe"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""),
                     r"Google\Chrome\Application\chrome.exe"),
    ]
    for p in cands:
        if p and os.path.isfile(p):
            return p
    # PATH 里找
    for exe in ("msedge.exe", "chrome.exe"):
        w = shutil.which(exe)
        if w:
            return w
    return None


def _profile_dir() -> str:
    root = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    d = os.path.join(root, "ChromaShopHelper", PROFILE_DIR_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def _free_port(start: int = 9222, end: int = 9300) -> int:
    import socket
    for p in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return 0


class _CDP:
    """极简 CDP 客户端（只用得到 getAllCookies / evaluate）。"""

    def __init__(self, port: int):
        import websocket
        self.port = port
        self.ws = None
        self._mid = 0
        self._websocket = websocket
        self._connect()

    def _targets(self):
        try:
            r = urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}/json", timeout=3)
            return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception:
            return []

    def _connect(self) -> bool:
        for t in self._targets():
            if t.get("type") != "page":
                continue
            try:
                self.ws = self._websocket.create_connection(
                    t["webSocketDebuggerUrl"], timeout=30)
                return True
            except Exception:
                continue
        return False

    def call(self, method: str, params: dict | None = None,
             timeout: float = 20.0) -> dict | None:
        if self.ws is None and not self._connect():
            return None
        self._mid += 1
        my = self._mid
        try:
            self.ws.send(json.dumps({"id": my, "method": method,
                                     "params": params or {}}))
        except Exception:
            self.ws = None
            return None
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                self.ws.settimeout(2)
                msg = json.loads(self.ws.recv())
            except Exception:
                continue
            if msg.get("id") == my:
                return msg.get("result")
        return None

    def eval_js(self, expr: str, timeout: float = 20.0):
        r = self.call("Runtime.evaluate",
                      {"expression": expr, "returnByValue": True,
                       "awaitPromise": True}, timeout)
        if not r:
            return None
        if "exceptionDetails" in r:
            return None
        return r.get("result", {}).get("value")

    def all_cookies(self) -> dict[str, str]:
        r = self.call("Network.getAllCookies", timeout=10)
        out: dict[str, str] = {}
        if not r:
            return out
        for c in r.get("cookies") or []:
            dom = c.get("domain") or ""
            if "qq.com" not in dom and "tencent" not in dom:
                continue
            name = c.get("name")
            val = c.get("value")
            if name and val is not None:
                out[name] = val
        return out

    def close(self):
        try:
            if self.ws:
                self.ws.close()
        except Exception:
            pass


# 在页面里调 role.bind_list（借浏览器绕过风控），返回 roleid/areaid
_JS_ROLE = r"""
(() => {
  return new Promise((resolve) => {
    function ck(n){
      const m = document.cookie.match(new RegExp('(?:^|; )'+n+'=([^;]*)'));
      return m ? decodeURIComponent(m[1]) : '';
    }
    function hash33(s){
      let h = 5381;
      for (let i = 0; i < s.length; i++) h += (h << 5) + s.charCodeAt(i);
      return h & 0x7fffffff;
    }
    const at = ck('access_token');
    const q = new URLSearchParams();
    q.set('_service','app.role.bind_list');
    q.set('type','1'); q.set('biz','lol'); q.set('_biz_code','lol');
    q.set('_output_fmt','2'); q.set('_jsvar','GetRoleList');
    q.set('acctype', ck('acctype') || 'wx');
    q.set('openid', ck('openid') || '');
    q.set('appid', ck('appid') || '');
    q.set('access_token', at);
    q.set('p_tk', String(hash33(at.substr(22,10))));
    q.set('_need_trans_gopenid','1');
    q.set('_target_appid','wxb406849bf1dd5');
    const s = document.createElement('script');
    s.src = 'https://apps.game.qq.com/daoju/igw/main/?' + q.toString();
    const timer = setTimeout(() => resolve('{}'), 10000);
    s.onload = () => {
      clearTimeout(timer);
      try { resolve(JSON.stringify(window.GetRoleList || {})); }
      catch(e) { resolve('{}'); }
    };
    s.onerror = () => { clearTimeout(timer); resolve('{}'); };
    document.head.appendChild(s);
  });
})()
"""

_JS_LOGGED = r"""
(() => {
  const t = document.body ? document.body.innerText : '';
  const hasCk = /(?:^|;\s*)(openid|skey)=/.test(document.cookie || '');
  const textOk = /召唤师信息|欢迎你|退出|我的订单/.test(t);
  return JSON.stringify({cookie: hasCk, text: textOk});
})()
"""


def login_with_builtin_browser(*, timeout: float = 300.0,
                               on_status=None) -> Optional[Session]:
    """用内置浏览器（Edge --app 模式）登录，全程自动抓 Cookie。

    on_status(str) 用于向 UI 报告进度。
    """
    def status(m):
        if on_status:
            try:
                on_status(m)
            except Exception:
                pass

    exe = _find_browser()
    if not exe:
        status("没找到 Edge/Chrome，请先安装 Microsoft Edge")
        return None

    port = _free_port()
    if not port:
        status("找不到可用调试端口")
        return None

    prof = _profile_dir()
    args = [
        exe,
        f"--app={DAOJU_URL}",
        f"--remote-debugging-port={port}",
        f"--user-data-dir={prof}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=msEdgeSidebarV2",
        "--window-size=1280,860",
    ]
    status("正在打开登录窗口…")
    try:
        proc = subprocess.Popen(args)
    except Exception as e:
        status(f"启动浏览器失败：{e}")
        return None

    cdp = None
    sess: Optional[Session] = None
    try:
        # 等 CDP 起来
        deadline = time.time() + timeout
        last_status = ""
        while time.time() < deadline:
            time.sleep(1.5)
            if cdp is None:
                cdp = _CDP(port)
                if cdp.ws is None:
                    cdp = None
                    continue

            # 检查是否已登录
            js = cdp.eval_js(_JS_LOGGED, timeout=8)
            logged = False
            try:
                st = json.loads(js or "{}")
                logged = bool(st.get("cookie") or st.get("text"))
            except Exception:
                pass

            cur = "已登录，正在读取账号信息…" if logged else "等待登录…"
            if cur != last_status:
                status(cur)
                last_status = cur

            if not logged:
                continue

            # 拿 cookie
            cookies = cdp.all_cookies()
            if not cookies.get("openid") and not cookies.get("uin"):
                continue

            cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
            try:
                sess = session_from_cookie(cookie_str)
            except Exception:
                continue

            # 拿 roleid（借浏览器环境）
            status("正在获取角色信息…")
            roles_js = cdp.eval_js(_JS_ROLE, timeout=20)
            try:
                rj = json.loads(roles_js or "{}")
                data = rj.get("data") or []
                if data:
                    ri = (data[0] or {}).get("sRoleInfo") or {}
                    sess.role_id = str(ri.get("roleCode") or "")
                    sess.area = str(ri.get("areaID") or "")
                    sess.role_name = ri.get("roleName") or ""
                    sess.server_name = ri.get("areaName") or ""
            except Exception:
                pass

            if sess.ok:
                status("登录成功")
                break

        if not sess or not sess.ok:
            status("登录超时")
            return None
        return sess
    finally:
        try:
            if cdp:
                cdp.close()
        except Exception:
            pass
        try:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------- 兼容旧接口
def login_via_browser(*, timeout: float = 300.0,
                      open_browser: bool = True,
                      on_status=None) -> Optional[Session]:
    """统一入口：优先内置浏览器，失败回退到「本地回环 + 手动粘贴」。"""
    try:
        s = login_with_builtin_browser(timeout=timeout, on_status=on_status)
        if s:
            return s
    except Exception:
        pass
    # 回退：老办法
    return _fallback_loopback(timeout=timeout, open_browser=open_browser)


def save_session(sess: Session, path: str) -> None:
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(sess.to_dict(), f, ensure_ascii=False, indent=1)
        try:
            os.chmod(path, 0o600)
        except Exception:
            pass
    except Exception:
        pass


def load_session(path: str) -> Optional[Session]:
    try:
        if not os.path.isfile(path):
            return None
        with open(path, encoding="utf-8") as f:
            return Session.from_dict(json.load(f))
    except Exception:
        return None


def default_session_path() -> str:
    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(root, "ChromaShopHelper", "session.json")


# ---------------------------------------------------------------- 回退方案
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402
import webbrowser  # noqa: E402
from .daoju import NotLoggedIn  # noqa: E402


class _Handler(BaseHTTPRequestHandler):
    server_version = "ChromaShopLogin/3.0"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        try:
            self.wfile.write(b)
        except Exception:
            pass

    def do_GET(self):
        import urllib.parse as _up
        if _up.urlparse(self.path).path in ("/", "/index.html"):
            return self._send(200, _FALLBACK_PAGE)
        self._send(404, "not found")

    def do_POST(self):
        import urllib.parse as _up
        if _up.urlparse(self.path).path != "/cookie":
            return self._send(404, "not found")
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode("utf-8", "ignore") if n else "{}"
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"cookie": raw}
        try:
            sess = session_from_cookie(payload.get("cookie") or "")
        except Exception as e:
            return self._send(400, json.dumps({"ok": False, "error": str(e)},
                                              ensure_ascii=False),
                              "application/json; charset=utf-8")
        sess.role_id = str(payload.get("roleid") or "")
        sess.area = str(payload.get("areaid") or "")
        sess.role_name = payload.get("rolename") or ""
        sess.server_name = payload.get("servername") or ""
        srv = self.server
        srv.result = sess
        srv.event.set()
        self._send(200, json.dumps({"ok": True}), "application/json")


def _fallback_loopback(*, timeout: float = 300.0,
                       open_browser: bool = True) -> Optional[Session]:
    import socket
    port = 0
    for p in range(17930, 18010):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                port = p
                break
            except OSError:
                continue
    if not port:
        return None

    httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    httpd.daemon_threads = True
    ev = threading.Event()
    httpd.event = ev
    httpd.result = None
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        if open_browser:
            try:
                webbrowser.open(f"http://127.0.0.1:{port}/", new=2)
            except Exception:
                pass
        if not ev.wait(timeout):
            return None
        return httpd.result
    finally:
        try:
            httpd.shutdown()
        except Exception:
            pass


_FALLBACK_PAGE = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>登录道聚城</title><style>
body{margin:0;font-family:Microsoft YaHei;background:#f5f6f8;display:flex;
align-items:center;justify-content:center;min-height:100vh}
.card{background:#fff;border-radius:16px;padding:30px;max-width:640px;
box-shadow:0 8px 32px rgba(16,24,40,.1)}
textarea{width:100%;height:100px;border:1px solid #e3e6eb;border-radius:10px;padding:10px;
font-family:Consolas;font-size:12px;box-sizing:border-box}
button{margin-top:12px;padding:10px 28px;border:none;border-radius:999px;
background:#3482ff;color:#fff;font-size:14px;cursor:pointer}
code{background:#eef1f6;padding:2px 6px;border-radius:4px}
</style></head><body><div class="card">
<h2>登录道聚城</h2>
<p><a href="https://daoju.qq.com/lol/" target="_blank">👉 打开道聚城商城登录</a></p>
<p>登录后按 F12 → Console → 输入 <code>copy(document.cookie)</code>，
回到本页 Ctrl+V 粘贴：</p>
<textarea id="ck"></textarea>
<button onclick="go()">提交</button>
<div id="msg" style="margin-top:10px"></div>
</div><script>
async function go(){
 const c=document.getElementById('ck').value.trim();
 if(!c){document.getElementById('msg').textContent='请先粘贴 Cookie';return;}
 const r=await fetch('/cookie',{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({cookie:c})});
 const j=await r.json();
 document.getElementById('msg').textContent=j.ok?'登录成功，可关闭本页':'失败：'+(j.error||'');
}
</script></body></html>"""
