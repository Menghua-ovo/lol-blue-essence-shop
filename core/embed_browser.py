"""
内嵌浏览器控件（把 Edge 窗口嵌进软件内部）

原理：
    Edge / Chrome 都是 Chromium 内核，用 --app 模式启动后是一个**无地址栏的
    独立窗口**。再用 Win32 的 SetParent 把这个窗口的父级改成 Qt 控件的 HWND，
    它就变成了软件内部的一块区域 —— 观感上和 WebView2 控件几乎一样。

为什么不用真 WebView2 COM：
    ICoreWebView2 那套 COM 接口有几十个方法 + 多重回调，纯 Python(comtypes)
    手写极其容易崩；而 SetParent 方案稳定、零依赖、零体积。

关键坑：
    1. 必须给独立的 --user-data-dir，否则 Edge 会复用已有实例，
       新窗口属于旧进程 PID，找不到窗口。
    2. Qt 控件的 winId() 必须在 show() 之后才有效。
    3. 要逐帧同步子窗口尺寸，否则嵌入的页面不会跟随伸缩。
"""
from __future__ import annotations

import ctypes
import os
import time
import subprocess
import sys
from ctypes import wintypes
from typing import Optional

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

user32 = ctypes.windll.user32
user32.SetParent.restype = wintypes.HWND
user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.restype = ctypes.c_long

GWL_STYLE = -16
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_POPUP = 0x80000000
SWP_FRAMECHANGED = 0x0020
SWP_NOZORDER = 0x0004
SWP_SHOWWINDOW = 0x0040


def find_windows_by_pid(pid: int, require_title: bool = True) -> list[int]:
    """找某进程的可见顶层窗口句柄。"""
    out: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lp):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value != pid:
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        if require_title and user32.GetWindowTextLengthW(hwnd) <= 0:
            return True
        # 必须有尺寸（排除 0x0 的隐藏窗口）
        rc = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rc))
        if (rc.right - rc.left) < 100 or (rc.bottom - rc.top) < 100:
            return True
        out.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def find_browser_exe() -> list[str]:
    """复用 login.py 的浏览器查找（避免重复逻辑）。"""
    try:
        from .login import _find_browsers
        return _find_browsers()
    except Exception:
        # 兜底
        cands = [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        ]
        return [c for c in cands if os.path.isfile(c)]


class EmbeddedBrowser(QWidget):
    """一个内嵌 Edge 浏览器的容器控件。

    用法：
        w = EmbeddedBrowser()
        layout.addWidget(w)
        w.start("https://daoju.qq.com/lol/")
        ...
        w.stop()
    """

    ready = Signal(bool)      # 嵌入成功/失败
    status = Signal(str)      # 进度文字

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background:#0d1117;")
        self.proc: Optional[subprocess.Popen] = None
        self.hwnd: Optional[int] = None
        self.port: int = 0
        self._tries = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._url = ""
        self._profile = ""
        self._candidates: list[str] = []
        self._cand_idx = 0

    @staticmethod
    def _kill_profile_procs(profile_dir: str) -> int:
        """杀掉占用同一 profile 的旧浏览器进程。

        为什么必须：Chromium 系列发现同一 user-data-dir 已有实例时，
        会把新窗口"转交"给旧进程，导致新进程立刻退出、PID 对不上，
        于是 find_windows_by_pid 永远找不到窗口 → 嵌入失败（白屏）。
        """
        killed = 0
        try:
            import psutil
        except Exception:
            return 0
        key = os.path.normcase(os.path.abspath(profile_dir))
        names = ("msedge.exe", "chrome.exe", "brave.exe", "360chrome.exe",
                 "360se.exe", "qqbrowser.exe", "sogouexplorer.exe")
        for p in psutil.process_iter(["name", "cmdline"]):
            try:
                nm = (p.info.get("name") or "").lower()
                if nm not in names:
                    continue
                cmd = " ".join(p.info.get("cmdline") or [])
                if key in os.path.normcase(cmd):
                    p.kill()
                    killed += 1
            except Exception:
                continue
        if killed:
            import time as _t
            _t.sleep(1.2)
        return killed

    # ------------------------------------------------ 生命周期
    def start(self, url: str, *, port: int = 0,
              profile_name: str = "ChromaShopBrowser",
              window_size: tuple[int, int] = (1100, 720)) -> bool:
        """启动浏览器并尝试嵌入。"""
        if self.proc is not None:
            return True

        exes = find_browser_exe()
        if not exes:
            self.status.emit("没找到任何 Chromium 浏览器")
            self.ready.emit(False)
            return False

        # 记下所有候选，第一个失败时自动换下一个
        self._candidates = list(exes)
        self._cand_idx = 0
        exe = exes[0]
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        prof = os.path.join(root, "ChromaShopHelper", profile_name)
        os.makedirs(prof, exist_ok=True)
        self._profile = prof
        self._url = url
        self._win_size = window_size

        # 先清掉占用同一 profile 的旧进程，否则新进程会立即退出
        n = self._kill_profile_procs(prof)
        if n:
            self.status.emit(f"已清理 {n} 个旧浏览器进程")

        if not port:
            port = self._free_port()
        self.port = port

        args = [
            exe,
            f"--app={url}",
            f"--remote-debugging-port={port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={prof}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=msEdgeSidebarV2",
            f"--window-size={window_size[0]},{window_size[1]}",
        ]
        self.status.emit(f"正在启动 {os.path.basename(exe)}…")
        try:
            self.proc = subprocess.Popen(
                args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self.status.emit(f"启动失败：{e}")
            # 自动换下一个候选浏览器
            if self._try_next_candidate("启动失败"):
                self._tries = 0
                self._timer.start(350)
                return True
            self.ready.emit(False)
            return False

        self._tries = 0
        self._timer.start(350)
        return True

    def _try_next_candidate(self, why: str) -> bool:
        """换下一个候选浏览器重启。True 表示已切换可继续等待。"""
        cur = ""
        if self._cand_idx < len(self._candidates):
            cur = os.path.basename(self._candidates[self._cand_idx])
        self._cand_idx += 1
        if self._cand_idx >= len(self._candidates):
            self.status.emit(f"{cur} {why}，没有其他浏览器可试了")
            return False
        try:
            if self.proc is not None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=3)
                except Exception:
                    self.proc.kill()
        except Exception:
            pass
        self.proc = None
        self.hwnd = None
        import time as _t
        _t.sleep(0.8)
        nxt = self._candidates[self._cand_idx]
        self.status.emit(f"{cur} {why}，改用 {os.path.basename(nxt)}")
        self._kill_profile_procs(self._profile)
        try:
            self.proc = subprocess.Popen(
                self._build_args(nxt),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self.status.emit(f"启动 {os.path.basename(nxt)} 失败：{e}")
            return self._try_next_candidate("启动异常")
        self._tries = 0
        return True

    def _build_args(self, exe: str) -> list:
        return [
            exe,
            f"--app={self._url}",
            f"--remote-debugging-port={self.port}",
            "--remote-allow-origins=*",
            f"--user-data-dir={self._profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-features=msEdgeSidebarV2",
            f"--window-size={self._win_size[0]},{self._win_size[1]}",
        ]

    def _free_port(self, start: int = 9222, end: int = 9420) -> int:
        import socket
        for p in range(start, end):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                try:
                    s.bind(("127.0.0.1", p))
                    return p
                except OSError:
                    continue
        return 9222

    def _tick(self):
        """轮询：找窗口 → SetParent → 同步尺寸。"""
        if self.hwnd is not None:
            self._sync_size()
            return
        if self.proc is None:
            self._timer.stop()
            return

        self._tries += 1
        if self._tries > 40:      # 约 14 秒没结果 → 换下一个候选
            if self._try_next_candidate("启动超时"):
                return
            self._timer.stop()
            self.status.emit("所有浏览器都未能嵌入")
            self.ready.emit(False)
            return

        # 先按 PID 找（要求有标题），找不到再放宽到无标题
        hwnds = find_windows_by_pid(self.proc.pid, require_title=True)
        if not hwnds and self._tries > 8:
            hwnds = find_windows_by_pid(self.proc.pid, require_title=False)
        if not hwnds:
            # 进程退出（被已有实例接管 / 启动失败）→ 换下一个候选
            if self.proc.poll() is not None:
                if self._try_next_candidate("进程退出"):
                    return
                self._timer.stop()
                self.status.emit("浏览器启动失败")
                self.ready.emit(False)
            return
        h = hwnds[0]
        parent = int(self.winId())
        if not user32.SetParent(h, parent):
            self.status.emit("嵌入失败（SetParent 被拒绝）")
            self.ready.emit(False)
            self._timer.stop()
            return

        # 去掉标题栏和可调整边框
        style = user32.GetWindowLongW(h, GWL_STYLE)
        style &= ~WS_CAPTION
        style &= ~WS_THICKFRAME
        user32.SetWindowLongW(h, GWL_STYLE, style)

        self.hwnd = h
        self._sync_size(force=True)
        self._timer.stop()

        # 确认调试端口可用（决定后面能否抓 Cookie）
        self.status.emit("正在连接浏览器…")
        QApplication.processEvents()
        if self._wait_debug_port(12.0):
            self.status.emit("浏览器已就绪")
            self.ready.emit(True)
        else:
            self.status.emit(
                f"页面已打开，但调试端口 {self.port} 未就绪"
                "（可能被杀毒软件拦截），请点「检测绑定」重试")
            self.ready.emit(True)

    def _wait_debug_port(self, timeout: float = 12.0) -> bool:
        """确认 --remote-debugging-port 真的在监听。

        为什么需要：
            窗口嵌入成功不代表调试端口可用。端口没起来时，
            后面抓 Cookie / 读角色都会报「无法连接浏览器」。
        """
        import urllib.request
        deadline = time.time() + timeout
        url = f"http://127.0.0.1:{self.port}/json/version"
        while time.time() < deadline:
            try:
                r = urllib.request.urlopen(url, timeout=1.5)
                if r.status == 200:
                    self.debug_ok = True
                    return True
            except Exception:
                pass
            time.sleep(0.4)
        self.debug_ok = False
        return False

    def _sync_size(self, force: bool = False):
        if self.hwnd is None:
            return
        w = max(1, self.width())
        h = max(1, self.height())
        user32.SetWindowPos(
            self.hwnd, 0, 0, 0, w, h,
            SWP_NOZORDER | SWP_SHOWWINDOW | (SWP_FRAMECHANGED if force else 0))

    # ------------------------------------------------ Qt 事件
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._sync_size()

    def showEvent(self, e):
        super().showEvent(e)
        self._sync_size()

    def stop(self):
        """关闭浏览器进程。"""
        self._timer.stop()
        # 先把子窗口解绑，避免它跟着父窗口一起被销毁时出问题
        if self.hwnd is not None:
            try:
                user32.SetParent(self.hwnd, 0)
            except Exception:
                pass
            self.hwnd = None
        if self.proc is not None:
            try:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=4)
                except Exception:
                    self.proc.kill()
            except Exception:
                pass
            self.proc = None

    def closeEvent(self, e):
        self.stop()
        super().closeEvent(e)

    # ------------------------------------------------ 附加
    @property
    def alive(self) -> bool:
        return self.proc is not None and self.hwnd is not None
