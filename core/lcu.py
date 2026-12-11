"""
LCU 连接层：自动发现客户端、鉴权、HTTP 会话、库存与商店接口。

作者：Github@menghua-ovo
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import threading
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any, Optional

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UA = "LeagueOfLegendsClient/13.1.487.9641 (CEF 91)"


class LCUError(RuntimeError):
    """LCU 相关错误基类"""


class ClientNotFound(LCUError):
    """找不到客户端进程 / 读不到参数"""


@dataclass
class Connection:
    port: str
    token: str
    ip: str = "127.0.0.1"

    @property
    def base(self) -> str:
        return f"https://{self.ip}:{self.port}"


# ---------------------------------------------------------------- 手动 / 环境变量
MANUAL: dict[str, Optional[str]] = {"port": None, "token": None}


def set_manual(port: str, token: str) -> None:
    MANUAL["port"] = (port or "").strip() or None
    MANUAL["token"] = (token or "").strip() or None


def clear_manual() -> None:
    MANUAL["port"] = None
    MANUAL["token"] = None


# ---------------------------------------------------------------- 权限
def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """以管理员身份重启自身（弹 UAC）。成功返回 True，调用方应退出。"""
    try:
        import ctypes
        exe = sys.executable
        args = "" if getattr(sys, "frozen", False) else " ".join(
            f'"{a}"' for a in sys.argv)
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", exe, args or None, os.getcwd(), 1)
        return rc > 32
    except Exception:
        return False


# ---------------------------------------------------------------- 发现
def _parse_creds(cmdline: list[str]) -> tuple[Optional[str], Optional[str]]:
    port = token = None
    for arg in cmdline:
        if arg.startswith("--app-port="):
            port = arg.split("=", 1)[1]
        elif arg.startswith("--remoting-auth-token="):
            token = arg.split("=", 1)[1]
    return port, token


def _from_lockfile() -> Optional[Connection]:
    """从 League 安装目录的 lockfile 读取（内容形如 name:pid:port:token:https）。"""
    roots = [f"{d}:\\" for d in "CDEFGH"]
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        v = os.environ.get(env)
        if v:
            roots.append(v + "\\")

    rels = [
        r"Riot Games\League of Legends\lockfile",
        r"LeagueClient\lockfile",
        r"英雄联盟\LeagueClient\lockfile",
        r"WeGameApps\英雄联盟\LeagueClient\lockfile",
        r"WeGameApps\rail_apps\英雄联盟(2000014)\LeagueClient\lockfile",
        r"Program Files\Tencent\LeagueofLegends\LeagueClient\lockfile",
        r"Program Files (x86)\Tencent\LeagueofLegends\LeagueClient\lockfile",
    ]
    cands = [os.path.join(r, rel) for r in roots for rel in rels]
    # 再扫一层：盘符:\某目录\LeagueClient\lockfile
    for d in "CDEFGH":
        base = f"{d}:\\"
        try:
            for name in os.listdir(base):
                cands.append(os.path.join(base, name, "LeagueClient", "lockfile"))
        except Exception:
            pass

    for p in cands:
        try:
            if not os.path.isfile(p):
                continue
            txt = open(p, "r", encoding="utf-8", errors="ignore").read().strip()
            parts = txt.split(":")
            if len(parts) >= 5 and parts[2].isdigit() and parts[3]:
                return Connection(port=parts[2], token=parts[3], ip="127.0.0.1")
        except Exception:
            continue
    return None


def _probe_port(port: str, timeout: float = 0.45) -> bool:
    """TCP 探测 127.0.0.1:port 是否在监听（判断这组参数是否仍然有效）。"""
    import socket as _socket
    try:
        with _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex(("127.0.0.1", int(port))) == 0
    except Exception:
        return False


def _league_client_dirs() -> list[str]:
    """找出所有 LeagueClient 安装目录。"""
    dirs: list[str] = []
    seen: set[str] = set()

    def add(p: str):
        if p and os.path.isdir(p):
            key = os.path.normcase(os.path.abspath(p))
            if key not in seen:
                seen.add(key)
                dirs.append(p)

    # 盘符下一层
    for d in "CDEFGH":
        base = f"{d}:\\"
        try:
            for name in os.listdir(base):
                add(os.path.join(base, name, "LeagueClient"))
        except Exception:
            pass
    # 常见固定路径
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        v = os.environ.get(env)
        if not v:
            continue
        add(os.path.join(v, "Tencent", "LeagueofLegends", "LeagueClient"))
        add(os.path.join(v, "Riot Games", "League of Legends"))
    for d in "CDEFGH":
        add(os.path.join(f"{d}:\\", "WeGameApps", "英雄联盟", "LeagueClient"))
        add(os.path.join(f"{d}:\\", "英雄联盟", "LeagueClient"))
    return dirs


_LOG_CACHE: dict[str, object] = {"ts": 0.0, "conn": None}
_APP_PORT_RE = re.compile(r"--app-port=(\d+)")
_TOKEN_RE = re.compile(r"--remoting-auth-token=([\w\-]+)")


def _from_client_log() -> Optional[Connection]:
    """从 LeagueClientUx.log 里读启动命令行，取出端口与令牌。

    这是最可靠的方式：不需要进程权限，管理员/普通权限都能读，
    客户端以管理员身份运行时也不会失败。日志开头几行就有完整命令行。
    """
    import glob
    now = time.time()
    if now - float(_LOG_CACHE["ts"] or 0) < 3.0:
        return _LOG_CACHE["conn"]  # type: ignore[return-value]

    logs: list[str] = []
    for d in _league_client_dirs():
        try:
            logs.extend(glob.glob(os.path.join(d, "*LeagueClientUx.log")))
        except Exception:
            continue
    try:
        logs.sort(key=os.path.getmtime, reverse=True)
    except Exception:
        pass

    found: Optional[Connection] = None
    for path in logs[:6]:                       # 最近 6 份日志
        try:
            with open(path, "rb") as f:
                head = f.read(256 * 1024).decode("utf-8", "ignore")
        except Exception:
            continue
        m_port = _APP_PORT_RE.search(head)
        m_tok = _TOKEN_RE.search(head)
        if not (m_port and m_tok):
            continue
        port, token = m_port.group(1), m_tok.group(1)
        if _probe_port(port):                   # 端口还在监听 = 这组参数有效
            found = Connection(port=port, token=token, ip="127.0.0.1")
            break

    _LOG_CACHE["ts"] = now
    _LOG_CACHE["conn"] = found
    return found


def discover(*, randomize_ip: bool = False) -> Connection:
    """多级兜底找出客户端端口与令牌。"""
    if MANUAL.get("port") and MANUAL.get("token"):
        return Connection(port=MANUAL["port"], token=MANUAL["token"], ip="127.0.0.1")

    ep, et = os.environ.get("CHROMASHOP_PORT"), os.environ.get("CHROMASHOP_TOKEN")
    if ep and et:
        return Connection(port=ep.strip(), token=et.strip(), ip="127.0.0.1")

    # ① 进程命令行（需要权限；打包后可能看不到进程，所以不是唯一手段）
    try:
        import psutil
        last_err = None
        seen_ux = False
        for proc in psutil.process_iter(["name"]):
            try:
                name = proc.info.get("name") or ""
                if name.lower() != "leagueclientux.exe":
                    continue
                seen_ux = True
                cmdline = proc.cmdline()
            except Exception as e:
                last_err = e
                continue
            port, token = _parse_creds(cmdline)
            if port and token:
                ip = "127.0.0.1"
                if randomize_ip:
                    ip = (f"127.{random.randint(1, 254)}.{random.randint(1, 254)}"
                          f".{random.randint(1, 254)}")
                return Connection(port=port, token=token, ip=ip)
    except ImportError:
        seen_ux = False
        last_err = None

    # ② 客户端日志（无需权限，最稳）
    lf = _from_client_log()
    if lf:
        return lf

    # ③ lockfile
    lf2 = _from_lockfile()
    if lf2:
        return lf2

    raise ClientNotFound(
        "没有找到正在运行的英雄联盟客户端\n"
        "→ 请先启动客户端并登录，然后点「重试」\n"
        "→ 或用「以管理员身份重启」/「手动连接」")


def discover_wait(timeout: float = 20.0) -> Connection:
    """轮询等待客户端就绪（客户端刚启动时命令行还没写好）。"""
    deadline = time.time() + timeout
    err: Optional[Exception] = None
    while True:
        try:
            return discover()
        except ClientNotFound as e:
            err = e
        if time.time() >= deadline:
            break
        time.sleep(1.2)
    raise err if err else ClientNotFound("未找到客户端")


MIN_UX_AGE = 90.0          # Ux 运行不足这么多秒 → 一律不动


def restart_ux(force: bool = False) -> bool:
    """软重启 LeagueClientUx.exe（谨慎模式）。

    安全规则（缺一不可）：
        1. force=False 时，先探测 LCU 能否应答 —— 能应答就返回 False（不杀）
        2. 只处理运行超过 MIN_UX_AGE 秒的 Ux —— 刚登录/刚重启的不碰
        3. 只在「确实探测不到应答」时才杀

    返回 True 表示真的执行了重启。
    """
    try:
        import psutil
    except ImportError:
        return False

    # ---- 保护 1：客户端能正常应答，就绝不动它 ----
    if not force:
        try:
            c = discover()
            probe = LCU(c)
            if probe.ping(timeout=5):
                return False          # 健康，不需要重启
        except Exception:
            pass                      # 探测不到，继续往下判断

    # ---- 收集 Ux 进程 + 年龄 ----
    now = time.time()
    ux_pids = []
    for p in psutil.process_iter(["pid", "name", "create_time"]):
        try:
            nm = (p.info.get("name") or "").lower()
            if nm != "leagueclientux.exe":
                continue
            p.create_time()
            age = now - float(p.info.get("create_time") or now)
            # ---- 保护 2：刚启动的不动 ----
            if age < MIN_UX_AGE:
                continue
            ux_pids.append((p.info["pid"], age))
        except Exception:
            continue

    if not ux_pids:
        return False                  # 只有新进程 → 不杀，交还上层等待

    killed = []
    for pid, age in ux_pids:
        try:
            psutil.Process(pid).kill()
            killed.append(pid)
        except Exception:
            try:
                os.system(f"taskkill /F /PID {pid} >nul 2>&1")
                killed.append(pid)
            except Exception:
                continue

    return bool(killed)


def wait_ux_back(timeout: float = 90.0) -> bool:
    """等待 Ux 重新起来并且 LCU 可应答。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            c = discover()
            if c and _probe_port(c.port, 0.6):
                probe = LCU(c)
                if probe.ping(timeout=5):
                    return True
        except Exception:
            pass
        time.sleep(2.0)
    return False


def diag() -> dict:
    """诊断信息。"""
    info: dict = {
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "admin": is_admin(),
        "user": os.environ.get("USERNAME"),
        "temp": os.environ.get("TEMP"),
    }
    try:
        import psutil
        info["psutil"] = getattr(psutil, "__version__", "?")
        found, leagues, total = [], [], 0
        for p in psutil.process_iter(["pid", "name"]):
            total += 1
            try:
                nm = p.info.get("name") or ""
                if "league" in nm.lower():
                    leagues.append(nm)
                if nm.lower() == "leagueclientux.exe":
                    try:
                        cl = p.cmdline()
                    except Exception as e:
                        cl = [f"<cmdline error: {e}>"]
                    found.append({
                        "pid": p.info.get("pid"),
                        "has_port": any(a.startswith("--app-port=") for a in cl),
                        "has_token": any(a.startswith("--remoting-auth-token=") for a in cl),
                    })
            except Exception:
                continue
        info["proc_total"] = total
        info["league_procs"] = leagues
        info["ux_processes"] = found
    except Exception as e:
        info["psutil_error"] = f"{type(e).__name__}: {e}"
    lf = _from_lockfile()
    info["lockfile"] = ({"port": lf.port, "token_len": len(lf.token)} if lf else None)
    try:
        info["client_dirs"] = _league_client_dirs()
    except Exception as e:
        info["client_dirs_error"] = str(e)
    _LOG_CACHE["ts"] = 0.0
    lg = _from_client_log()
    info["log_based"] = ({"port": lg.port, "token_len": len(lg.token)} if lg else None)
    return info


# ---------------------------------------------------------------- 客户端
class LCU:
    """轻量 LCU 客户端（同步）。每个线程各自持有 Session。"""

    def __init__(self, conn: Optional[Connection] = None, *, wait: float = 0.0):
        self.conn = conn or (discover_wait(wait) if wait > 0 else discover())
        self._local = threading.local()

    @property
    def session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.verify = False
            s.auth = ("riot", self.conn.token)
            s.headers.update({"user-agent": UA, "content-type": "application/json"})
            adapter = requests.adapters.HTTPAdapter(
                max_retries=urllib3.util.Retry(
                    total=2, backoff_factor=0.4,
                    status_forcelist=[429, 500, 502, 503, 504],
                    allowed_methods=["GET"],
                ))
            s.mount("https://", adapter)
            s.mount("http://", adapter)
            self._local.session = s
        return s

    # ---- 请求 ----
    def get(self, path: str, *, timeout: float = 30.0) -> Any:
        r = self.session.get(self.conn.base + path, timeout=timeout)
        r.raise_for_status()
        return r.json() if r.content else None

    def post(self, path: str, body: Any = None, *, timeout: float = 30.0) -> Any:
        r = self.session.post(self.conn.base + path, json=body, timeout=timeout)
        if r.status_code >= 400:
            raise LCUError(f"HTTP {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None

    def raw(self, path: str, *, timeout: float = 45.0) -> bytes:
        r = self.session.get(self.conn.base + path, timeout=timeout)
        r.raise_for_status()
        return r.content

    # ---- 常用接口 ----
    def summoner(self) -> dict:
        return self.get("/lol-summoner/v1/current-summoner") or {}

    def wallet(self, timeout: float = 30.0) -> dict:
        return self.get('/lol-inventory/v1/wallet?currencyTypes=["IP"]',
                        timeout=timeout) or {}

    def catalog(self) -> list:
        return self.get("/lol-store/v1/catalog", timeout=90) or []

    def champions(self, summoner_id: int) -> list:
        return self.get(f"/lol-champions/v1/inventories/{summoner_id}/champions",
                        timeout=90) or []

    def inventory_ids(self, inv_type: str) -> set[int]:
        """某类库存里「已拥有」的 itemId 集合。

        LCU 的向量参数必须传 JSON 数组字符串，例如
        /lol-inventory/v1/inventory?inventoryTypes=["STATSTONE"]
        """
        q = urllib.parse.quote(json.dumps([inv_type], separators=(",", ":")), safe="")
        data = self.get(f"/lol-inventory/v1/inventory?inventoryTypes={q}",
                        timeout=60) or []
        out: set[int] = set()
        for x in data:
            if isinstance(x, dict) and x.get("owned"):
                try:
                    out.add(int(x.get("itemId")))
                except (TypeError, ValueError):
                    pass
        return out

    def purchase(self, items: list[dict], *, timeout: float = 20.0) -> Any:
        return self.post("/lol-purchase-widget/v2/purchaseItems",
                         {"items": items}, timeout=timeout)

    def ping(self, timeout: float = 4.0) -> bool:
        """轻量探活：确认 LCU 还能正常应答（用于购买前/断连后判断）。"""
        try:
            self.get("/lol-purchase-widget/v1/configuration", timeout=timeout)
            return True
        except Exception:
            return False

    def reset_session(self) -> None:
        """丢掉当前线程的 Session，强制下次重建连接池。"""
        s = getattr(self._local, "session", None)
        if s is not None:
            try:
                s.close()
            except Exception:
                pass
        self._local.session = None

    def asset(self, lcu_path: str) -> bytes:
        return self.raw(lcu_path, timeout=45)


def blue_essence(wallet: dict) -> int:
    for k in ("lol_blue_essence", "IP", "ip"):
        if k in wallet:
            return int(wallet[k] or 0)
    return 0
