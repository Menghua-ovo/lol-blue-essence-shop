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


def _registry_browsers() -> list[str]:
    """从注册表 App Paths 读浏览器真实路径（最可靠）。"""
    out: list[str] = []
    try:
        import winreg
    except ImportError:
        return out
    names = ("msedge.exe", "chrome.exe", "brave.exe", "360chrome.exe",
             "360se.exe", "QQBrowser.exe", "SogouExplorer.exe", "opera.exe")
    roots = (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER)
    sub = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{}"
    sub_wow = r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\{}"
    for nm in names:
        for root in roots:
            for pat in (sub, sub_wow):
                try:
                    with winreg.OpenKey(root, pat.format(nm)) as k:
                        v, _ = winreg.QueryValueEx(k, "")
                        if v and os.path.isfile(v):
                            out.append(v)
                except Exception:
                    continue
    return out


def _glob_browsers() -> list[str]:
    """扫目录找所有 msedge.exe / chrome.exe（含版本目录、EdgeCore）。

    重点：Edge 浏览器被卸载后，**WebView2 Runtime 的 EdgeCore 目录里
    仍留有完整的 msedge.exe**（很多系统组件依赖 WebView2，删不掉），
    所以用它兜底，覆盖率接近 100%%。
    """
    import glob as _glob
    out: list[str] = []
    roots: list[str] = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        v = os.environ.get(env)
        if v:
            roots.append(os.path.join(v, "Microsoft"))
    pats = [
        "Edge/Application*/**/msedge.exe",
        "EdgeCore/**/msedge.exe",
        "EdgeWebView/**/msedge.exe",
    ]
    for root in roots:
        if not os.path.isdir(root):
            continue
        for pat in pats:
            try:
                out += _glob.glob(os.path.join(root, pat), recursive=True)
            except Exception:
                continue
    # 只保留真的存在且是文件的
    return [p for p in out if os.path.isfile(p)]


def _registry_webview() -> list[str]:
    """从 EdgeUpdate Clients 注册表读 WebView2 / Edge 的安装位置。"""
    out: list[str] = []
    try:
        import winreg
    except ImportError:
        return out
    # WebView2 Runtime 与 Edge 的 product GUID
    guids = ("{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",   # WebView2 Runtime
             "{56EB18F8-B008-4CBD-B6D2-8C97FE7E9062}")   # Edge Stable
    keys = (
        r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{}",
        r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{}",
    )
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for g in guids:
            for kt in keys:
                try:
                    with winreg.OpenKey(root, kt.format(g)) as k:
                        loc, _ = winreg.QueryValueEx(k, "location")
                        if not loc:
                            continue
                        for tail in ("msedge.exe",
                                     os.path.join("Application", "msedge.exe")):
                            p = os.path.join(loc, tail)
                            if os.path.isfile(p):
                                out.append(p)
                except Exception:
                    continue
    return out


def _find_browsers() -> list[str]:
    """返回**所有**候选浏览器路径（按优先级，去重）。

    覆盖顺序：
        1. 注册表 App Paths（最准）
        2. EdgeUpdate 注册表（WebView2 / Edge 安装位置）
        3. 常见固定路径
        4. **目录扫描**（版本目录、EdgeCore —— Edge 卸载后的兜底）
        5. PATH

    支持 Edge / Chrome / Brave / 360极速 / 360安全 / QQ浏览器 / 搜狗 / Opera。
    全都找不到时返回空列表，调用方会明确提示用户，**不会静默跳系统默认浏览器**。
    """
    cands: list[str] = []

    # 1) 注册表 App Paths
    cands += _registry_browsers()

    # 2) EdgeUpdate 注册表（WebView2 / Edge）
    cands += _registry_webview()

    # 3) 固定路径
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    rel = [
        (pf86, r"Microsoft\Edge\Application\msedge.exe"),
        (pf, r"Microsoft\Edge\Application\msedge.exe"),
        (local, r"Microsoft\Edge\Application\msedge.exe"),
        (pf, r"Google\Chrome\Application\chrome.exe"),
        (pf86, r"Google\Chrome\Application\chrome.exe"),
        (local, r"Google\Chrome\Application\chrome.exe"),
        (pf, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        (pf86, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        (local, r"360Chrome\Chrome\Application\360chrome.exe"),
        (pf86, r"360Chrome\Chrome\Application\360chrome.exe"),
        (pf, r"360Chrome\Chrome\Application\360chrome.exe"),
        (pf86, r"360\360Chrome\Chrome\Application\360chrome.exe"),
        (local, r"360Chrome\Chrome\Application\360se.exe"),
        (pf86, r"360\360se6\Application\360se.exe"),
        (pf, r"Tencent\QQBrowser\QQBrowser.exe"),
        (pf86, r"Tencent\QQBrowser\QQBrowser.exe"),
        (pf, r"SogouExplorer\SogouExplorer.exe"),
        (pf86, r"SogouExplorer\SogouExplorer.exe"),
    ]
    for base, tail in rel:
        if base:
            cands.append(os.path.join(base, tail))

    # 4) 目录扫描兜底（EdgeCore / 版本目录）
    cands += _glob_browsers()

    # 5) PATH
    for exe in ("msedge.exe", "chrome.exe", "brave.exe", "360chrome.exe",
                "QQBrowser.exe", "SogouExplorer.exe"):
        w = shutil.which(exe)
        if w:
            cands.append(w)

    # 去重 + 只留存在的
    seen = set()
    out: list[str] = []
    for c in cands:
        if not c:
            continue
        try:
            k = os.path.normcase(os.path.abspath(c))
        except Exception:
            continue
        if k in seen:
            continue
        seen.add(k)
        if os.path.isfile(c):
            out.append(c)

    # 排序：正常 Edge > EdgeCore 的 msedge > Chrome > 其他
    def rank(p: str) -> int:
        low = p.lower().replace(chr(47), chr(92))
        n = os.path.basename(low)
        if n == "msedge.exe" and "edgecore" in low:
            return 2          # WebView2 Runtime 的，放后面（怕它有特殊限制）
        if n == "msedge.exe":
            return 0
        if n == "chrome.exe":
            return 1
        return 3
    out.sort(key=rank)
    return out


def _find_browser() -> Optional[str]:
    """兼容旧接口：返回第一个候选。"""
    lst = _find_browsers()
    return lst[0] if lst else None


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
        self.last_error = ""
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

    def _connect(self, attempts: int = 12, gap: float = 0.6) -> bool:
        """连接调试端口。

        浏览器刚启动时 /json 可能还是空的，或者页面还没建好，
        所以这里重试若干次，并优先连 page、其次其它带 ws 的 target。
        """
        for i in range(max(1, attempts)):
            targets = self._targets()
            pages = [t for t in targets if t.get("type") == "page"]
            others = [t for t in targets if t.get("type") != "page"]
            for t in pages + others:
                url = t.get("webSocketDebuggerUrl")
                if not url:
                    continue
                # suppress_origin=True：避免 Chrome 111+ 的 403 Forbidden
                for kw in ({"suppress_origin": True}, {}):
                    try:
                        self.ws = self._websocket.create_connection(
                            url, timeout=15, **kw)
                        self.last_error = ""
                        return True
                    except TypeError:
                        continue          # 旧版 websocket-client 不认这个参数
                    except Exception as e:
                        self.last_error = f"{type(e).__name__}: {e}"
                        break
            if not targets:
                self.last_error = f"端口 {self.port} 没有可用目标"
            time.sleep(gap)
        return False

    def info(self) -> str:
        """诊断信息（给界面显示用）。"""
        ts = self._targets()
        return (f"端口={self.port} 目标数={len(ts)} "
                f"错误={getattr(self, 'last_error', '') or '无'}")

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


# 在页面里调 role.bind_list（借浏览器绕过风控）
# 注意：cookie 值由 Python 侧注入（HttpOnly 的在页面 JS 里读不到）
_JS_ROLE_FROM_PAGE = r"""
(() => {
  const out = {source: '', roleName: '', areaName: '', areaID: '', roleCode: ''};
  const txt = (id) => {
    const e = document.getElementById(id);
    return e ? (e.innerText || '').trim() : '';
  };
  const isNum = (v) => /^\d+$/.test(String(v || '').trim());

  // 1) 页面全局对象（最准，含 roleCode）
  const pick = (b) => {
    if (!b || typeof b !== 'object') return false;
    const rc = b.roleCode || b.rolecode || '';
    const rn = b.roleName || b.rolename || '';
    if (!rc && !rn) return false;
    out.source = 'global';
    out.roleCode = String(rc || '');
    out.roleName = String(rn || '');
    out.areaName = String(b.areaName || b.areaname || b.serverName || '');
    const aid = b.areaID || b.areaid || '';
    out.areaID = isNum(aid) ? String(aid) : '';
    if (!out.areaName && !isNum(aid) && aid) out.areaName = String(aid);
    return true;
  };
  try { if (pick(window.bindRoleInfo)) return JSON.stringify(out); } catch (e) {}
  try {
    for (const k of Object.keys(window)) {
      let v;
      try { v = window[k]; } catch (e) { continue; }
      if (v && typeof v === 'object' && !Array.isArray(v) && pick(v)) {
        return JSON.stringify(out);
      }
    }
  } catch (e) {}

  // 2) DOM 兜底（真实页面结构）
  out.source = 'dom';
  out.roleName = txt('role-binded-rolename');
  const a = txt('role-binded-area');
  const sv = txt('role-binded-server');
  out.areaName = sv || a;
  out.areaID = isNum(a) ? a : (isNum(sv) ? sv : '');
  return JSON.stringify(out);
})()
"""


_JS_ROLE_TMPL = r"""
(() => {
  return new Promise((resolve) => {
    function hash33(s){
      let h = 5381;
      for (let i = 0; i < s.length; i++) h += (h << 5) + s.charCodeAt(i);
      return h & 0x7fffffff;
    }
    function ck(n){
      const m = document.cookie.match(new RegExp('(?:^|; )'+n+'=([^;]*)'));
      return m ? decodeURIComponent(m[1]) : '';
    }
    // 优先用注入值（HttpOnly 的拿不到时靠这个）
    const INJ = __INJECT__;
    const at   = INJ.access_token || ck('access_token');
    const op   = INJ.openid       || ck('openid');
    const ap   = INJ.appid        || ck('appid');
    const acc  = INJ.acctype      || ck('acctype') || 'wx';
    if (!at || !op) { resolve('{"error":"no_token"}'); return; }

    const q = new URLSearchParams();
    q.set('_service','app.role.bind_list');
    q.set('type','1'); q.set('biz','lol'); q.set('_biz_code','lol');
    q.set('_output_fmt','2'); q.set('_jsvar','GetRoleList');
    q.set('acctype', acc);
    q.set('openid', op);
    q.set('appid', ap);
    q.set('access_token', at);
    q.set('p_tk', String(hash33(at.substr(22,10))));
    q.set('_need_trans_gopenid','1');
    q.set('_target_appid','wxb406849bf1dd5');
    const s = document.createElement('script');
    s.src = 'https://apps.game.qq.com/daoju/igw/main/?' + q.toString();
    const timer = setTimeout(() => resolve('{"error":"timeout"}'), 12000);
    s.onload = () => {
      clearTimeout(timer);
      try { resolve(JSON.stringify(window.GetRoleList || {"error":"empty"})); }
      catch(e) { resolve('{"error":"exc"}'); }
    };
    s.onerror = () => { clearTimeout(timer); resolve('{"error":"onerror"}'); };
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


def _try_one_browser(exe: str, *, timeout: float, on_status) -> Optional[Session]:
    """用一个候选浏览器尝试登录。失败返回 None。"""
    port = _free_port()
    if not port:
        on_status("找不到可用调试端口")
        return None

    prof = _profile_dir()
    name = os.path.basename(exe).lower()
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
    on_status(f"正在用 {os.path.basename(exe)} 打开登录窗口…")
    proc = None
    cdp = None
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except Exception as e:
        on_status(f"启动 {os.path.basename(exe)} 失败：{e}")
        return None

    sess: Optional[Session] = None
    try:
        # 等 CDP 端口起来（最多 15 秒）；连不上说明这个浏览器不支持调试端口
        ready_deadline = time.time() + 15
        while time.time() < ready_deadline:
            time.sleep(1.0)
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json",
                                       timeout=2)
                break
            except Exception:
                continue
        else:
            on_status(f"{os.path.basename(exe)} 启动后无调试端口，换下一个")
            return None

        cdp = _CDP(port)
        if cdp.ws is None:
            on_status(f"{os.path.basename(exe)} 无法连接调试端口")
            return None

        deadline = time.time() + timeout
        last = ""
        while time.time() < deadline:
            time.sleep(1.5)
            # 重连（页面跳转后 ws 会断）
            if cdp.ws is None:
                cdp = _CDP(port)

            js = cdp.eval_js(_JS_LOGGED, timeout=8)
            logged = False
            try:
                st = json.loads(js or "{}")
                logged = bool(st.get("cookie") or st.get("text"))
            except Exception:
                pass

            cur = "已登录，正在读取账号信息…" if logged else "等待登录…"
            if cur != last:
                on_status(cur)
                last = cur
            if not logged:
                continue

            cookies = cdp.all_cookies()
            if not cookies.get("openid") and not cookies.get("uin"):
                continue
            cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
            try:
                sess = session_from_cookie(cookie_str)
            except Exception:
                continue

            on_status("正在获取角色信息…")
            import json as _j
            inj = _j.dumps({
                "access_token": cookies.get("access_token", ""),
                "openid": cookies.get("openid", ""),
                "appid": cookies.get("appid", ""),
                "acctype": cookies.get("acctype", ""),
            }, ensure_ascii=False)
            roles_js = cdp.eval_js(
                _JS_ROLE_TMPL.replace("__INJECT__", inj), timeout=25)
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
                on_status("登录成功")
                return sess
        on_status("登录超时")
        return None
    finally:
        try:
            if cdp:
                cdp.close()
        except Exception:
            pass
        try:
            if proc:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    proc.kill()
        except Exception:
            pass


def login_with_builtin_browser(*, timeout: float = 300.0,
                               on_status=None) -> Optional[Session]:
    """用内置浏览器（应用模式 + CDP）登录，全程自动抓 Cookie。

    会依次尝试 Edge / Chrome / Brave / 360极速 / 360安全 / QQ浏览器 / 搜狗，
    哪个能起来且支持调试端口就用哪个。
    """
    def status(m):
        if on_status:
            try:
                on_status(m)
            except Exception:
                pass

    cands = _find_browsers()
    if not cands:
        status("⚠ 没找到 Edge/Chrome/360 等浏览器，无法打开内置登录窗口")
        return None

    status(f"找到 {len(cands)} 个浏览器可选")
    for exe in cands:
        try:
            s = _try_one_browser(exe, timeout=timeout, on_status=status)
            if s:
                return s
        except Exception as e:
            status(f"{os.path.basename(exe)} 出错：{type(e).__name__}")
            continue
    status("所有浏览器都未能完成登录")
    return None


# ---------------------------------------------------------------- 兼容旧接口
def login_via_browser(*, timeout: float = 300.0,
                      open_browser: bool = True,
                      on_status=None,
                      allow_fallback: bool = True) -> Optional[Session]:
    """统一入口：优先内置浏览器（应用模式 + 自动抓 Cookie）。

    只有在所有候选浏览器都失败时，才回退到「手动粘贴 Cookie」，
    并且**明确告知用户**——不会静默跳到系统默认浏览器（那样会莫名其妙弹 360）。
    """
    def status(m):
        if on_status:
            try:
                on_status(m)
            except Exception:
                pass

    try:
        s = login_with_builtin_browser(timeout=timeout, on_status=on_status)
        if s:
            return s
    except Exception as e:
        status(f"内置登录异常：{type(e).__name__}")

    if not allow_fallback:
        return None

    status("内置登录未成功，改为手动方式（需要复制一次 Cookie）")
    try:
        return _fallback_loopback(timeout=timeout, open_browser=open_browser)
    except Exception:
        return None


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
            # 绝不用 webbrowser.open（会拉起系统默认浏览器 = 360/IE 等）
            # 改用我们找到的 Chromium 以 --app 模式打开本地引导页
            try:
                exes = _find_browsers()
                if exes:
                    subprocess.Popen(
                        [exes[0], f"--app=http://127.0.0.1:{port}/",
                         f"--user-data-dir={_profile_dir()}",
                         "--no-first-run", "--window-size=720,760"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
