"""
登录对话框：内嵌浏览器 + 自动检测登录

流程：
    打开对话框 → 内部嵌入道聚城页面 → 用户扫码登录
    → 后台 CDP 轮询检测到已登录 → 自动抓 Cookie + roleid
    → 自动关闭并把 Session 带回去

用户全程只需要「扫码」，其他都不用管。
"""
from __future__ import annotations

import json
import time
from typing import Optional

from PySide6.QtCore import QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)

from core import login as login_mod
from core.daoju import Session
from core.embed_browser import EmbeddedBrowser

C_BG = "#f2f3f5"
C_BLUE = "#3482ff"
C_GREEN = "#12b76a"
C_TEXT2 = "#8a919f"


class LoginPoller(QThread):
    """后台用 CDP 轮询登录状态，成功后抓 Cookie + roleid。"""

    finished_session = Signal(object)
    notice = Signal(str)

    def __init__(self, port: int, timeout: float = 300.0, parent=None):
        super().__init__(parent)
        self.port = port
        self.timeout = timeout
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        cdp = None
        sess: Optional[Session] = None
        try:
            # 等 CDP 端口起来
            deadline = time.time() + 35
            while time.time() < deadline and not self._stop:
                try:
                    cdp = login_mod._CDP(self.port)
                    if cdp.ws is not None:
                        break
                    cdp = None
                except Exception:
                    cdp = None
                time.sleep(1.0)

            if cdp is None:
                self.notice.emit("无法连接浏览器调试端口")
                self.finished_session.emit(None)
                return

            self.notice.emit("请在弹出的页面里扫码登录道聚城…")
            last = ""
            deadline = time.time() + self.timeout
            while time.time() < deadline and not self._stop:
                time.sleep(1.5)
                if cdp.ws is None:
                    cdp = login_mod._CDP(self.port)
                    if cdp.ws is None:
                        continue

                js = cdp.eval_js(login_mod._JS_LOGGED, timeout=8)
                logged = False
                try:
                    st = json.loads(js or "{}")
                    logged = bool(st.get("cookie") or st.get("text"))
                except Exception:
                    pass

                cur = "已检测到登录，正在读取账号…" if logged else "等待扫码登录…"
                if cur != last:
                    self.notice.emit(cur)
                    last = cur
                if not logged:
                    continue

                cookies = cdp.all_cookies()
                if not cookies.get("openid") and not cookies.get("uin"):
                    continue
                cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
                try:
                    sess = login_mod.session_from_cookie(cookie_str)
                except Exception:
                    continue

                # roleid 用注入 cookie 的方式（HttpOnly 页面读不到）
                self.notice.emit("正在获取角色信息…")
                inj = json.dumps({
                    "access_token": cookies.get("access_token", ""),
                    "openid": cookies.get("openid", ""),
                    "appid": cookies.get("appid", ""),
                    "acctype": cookies.get("acctype", ""),
                }, ensure_ascii=False)

                # 多试几轮：刚登录时票据可能还没完全生效
                got_role = False
                last_raw = ""
                for attempt in range(3):
                    if self._stop:
                        break
                    roles_js = cdp.eval_js(
                        login_mod._JS_ROLE_TMPL.replace("__INJECT__", inj),
                        timeout=25)
                    last_raw = str(roles_js or "")
                    try:
                        rj = json.loads(last_raw or "{}")
                        data = rj.get("data") or []
                        if data:
                            ri = (data[0] or {}).get("sRoleInfo") or {}
                            sess.role_id = str(ri.get("roleCode") or "")
                            sess.area = str(ri.get("areaID") or "") or sess.area
                            sess.role_name = ri.get("roleName") or ""
                            sess.server_name = ri.get("areaName") or ""
                            if sess.role_id:
                                got_role = True
                                break
                    except Exception:
                        pass
                    # 没拿到就等一会再试
                    time.sleep(2.0 + attempt)

                # 记录诊断信息（帮助排查为什么没拿到角色）
                try:
                    import os as _os
                    _d = _os.path.join(
                        _os.environ.get("LOCALAPPDATA") or _os.path.expanduser("~"),
                        "ChromaShopHelper")
                    _os.makedirs(_d, exist_ok=True)
                    with open(_os.path.join(_d, "role_debug.log"), "a",
                              encoding="utf-8") as _f:
                        _f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
                        _f.write(f"got_role={got_role}\n")
                        _f.write(f"cookies keys={sorted(cookies.keys())}\n")
                        _f.write(f"acctype={cookies.get('acctype')!r} "
                                 f"openid={'Y' if cookies.get('openid') else 'N'} "
                                 f"access_token={'Y' if cookies.get('access_token') else 'N'}\n")
                        _f.write(f"raw={last_raw[:800]}\n")
                except Exception:
                    pass

                if not got_role:
                    self.notice.emit(
                        "⚠ 没取到角色信息，购买炫彩/英雄可能失败"
                        "（软件会尝试用客户端保底）")

                if sess.ok:
                    self.notice.emit("登录成功")
                    self.finished_session.emit(sess)
                    return

            self.notice.emit("登录超时")
            self.finished_session.emit(None)
        except Exception as e:
            self.notice.emit(f"登录异常：{type(e).__name__}")
            self.finished_session.emit(None)
        finally:
            try:
                if cdp:
                    cdp.close()
            except Exception:
                pass


class BindCheckWorker(QThread):
    """从浏览器实时读 Cookie → 查道聚城绑定的角色。"""

    done = Signal(bool, str, str)     # ok, 状态文字, 详情

    def __init__(self, port: int, parent=None):
        super().__init__(parent)
        self.port = port

    def run(self):
        try:
            cdp = login_mod._CDP(self.port)
            if cdp.ws is None:
                try:
                    diag = cdp.info()
                except Exception:
                    diag = f"端口={self.port}"
                self.done.emit(False, "读取失败", diag)
                return
            cookies = cdp.all_cookies()
            cdp2 = cdp          # 保留连接，后面读页面用

            if not cookies.get("openid") and not cookies.get("uin"):
                self.done.emit(False, "未登录", "页面还没登录")
                return

            from core import daoju as _dj
            sess = login_mod.session_from_cookie(
                "; ".join(f"{k}={v}" for k, v in cookies.items()))
            roles = _dj.DaoJu(sess).list_roles()
            if not roles:
                # 微信账号接口常返回空 → 从页面读
                try:
                    pj = json.loads(
                        cdp2.eval_js(login_mod._JS_ROLE_FROM_PAGE,
                                     timeout=15) or "{}")
                except Exception:
                    pj = {}
                nm = (pj.get("roleName") or "").strip()
                sv = (pj.get("areaName") or "").strip()
                if nm or sv:
                    self.done.emit(
                        True,
                        f"已绑定 1 个角色（{sv}·{nm}）",
                        "来自页面读取（微信账号接口不返回角色，属正常）")
                    return
                self.done.emit(
                    True, "★ 未绑定角色",
                    "点页面左侧「切换」绑定大区和角色")
                return
            def _g(r, *keys):
                for k in keys:
                    v = r.get(k) if isinstance(r, dict) else getattr(r, k, None)
                    if v:
                        return str(v)
                return ""
            parts = []
            for r in roles[:3]:
                nm = _g(r, "name", "role_name", "roleName")
                sv = _g(r, "server", "server_name", "areaName")
                ar = _g(r, "area", "area_id", "areaID")
                if not sv and ar:
                    from core.market import area_name
                    sv = area_name(ar)
                parts.append(f"{sv}·{nm}" if sv or nm else "?")
            try:
                cdp2.close()
            except Exception:
                pass
            self.done.emit(
                True, f"已绑定 {len(roles)} 个角色（" + "、".join(parts) + "）",
                "")
        except Exception as e:
            self.done.emit(False, "检测失败", f"{type(e).__name__}")


class CaptureWorker(QThread):
    """手动触发：抓 Cookie + 角色（在后台跑，不卡界面）。"""

    finished_session = Signal(object)
    notice = Signal(str)

    def __init__(self, port: int, parent=None, area: str = ""):
        super().__init__(parent)
        self.port = port
        self.area = area

    def run(self):
        cdp = None
        try:
            self.notice.emit("正在读取登录信息…")
            cdp = login_mod._CDP(self.port)
            if cdp.ws is None:
                try:
                    diag = cdp.info()
                except Exception:
                    diag = f"端口={self.port}"
                self.notice.emit(f"无法连接浏览器（{diag}）")
                self.finished_session.emit(None)
                return

            cookies = cdp.all_cookies()
            if not cookies.get("openid") and not cookies.get("uin"):
                self.notice.emit("还没检测到登录，请先在页面里扫码登录")
                self.finished_session.emit(None)
                return

            cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
            try:
                sess = login_mod.session_from_cookie(cookie_str)
            except Exception as e:
                self.notice.emit(f"Cookie 解析失败：{type(e).__name__}")
                self.finished_session.emit(None)
                return

            self.notice.emit("正在读取角色信息…")
            inj = json.dumps({
                "access_token": cookies.get("access_token", ""),
                "openid": cookies.get("openid", ""),
                "appid": cookies.get("appid", ""),
                "acctype": cookies.get("acctype", ""),
            }, ensure_ascii=False)

            got = False
            for attempt in range(3):
                roles_js = cdp.eval_js(
                    login_mod._JS_ROLE_TMPL.replace("__INJECT__", inj),
                    timeout=25)
                try:
                    rj = json.loads(str(roles_js or "{}"))
                    data = rj.get("data") or []
                    if data:
                        ri = (data[0] or {}).get("sRoleInfo") or {}
                        sess.role_id = str(ri.get("roleCode") or "")
                        sess.area = str(ri.get("areaID") or "") or sess.area
                        sess.role_name = ri.get("roleName") or ""
                        sess.server_name = ri.get("areaName") or ""
                        if sess.role_id:
                            got = True
                            break
                except Exception:
                    pass
                time.sleep(1.5)


            # 微信账号：接口常返回空，改从页面读
            if not got:
                try:
                    pj = json.loads(
                        cdp.eval_js(login_mod._JS_ROLE_FROM_PAGE,
                                    timeout=15) or "{}")
                    nm = (pj.get("roleName") or "").strip()
                    sv = (pj.get("areaName") or "").strip()
                    aid = (pj.get("areaID") or "").strip()
                    rc = (pj.get("roleCode") or "").strip()
                    if nm or sv:
                        if nm:
                            sess.role_name = nm
                        if sv:
                            sess.server_name = sv
                        if rc:
                            sess.role_id = rc
                        if aid:
                            sess.area = aid
                        elif not sess.area and sv:
                            from core.market import area_id_from_name
                            sess.area = area_id_from_name(sv) or sess.area
                        got = True
                        self.notice.emit(
                            f"已从页面读取角色：{sv} · {nm}"
                            if sv or nm else "已从页面读取角色信息")
                except Exception:
                    pass
            if not sess.area and self.area:
                sess.area = str(self.area)
            if got:
                self.notice.emit(f"已读取角色：{sess.role_name}")
            else:
                self.notice.emit(
                    "已读取登录信息，但道聚城还没绑定角色"
                    "（英雄/星碑会自动走客户端）")
            try:
                login_mod.save_session(sess, login_mod.default_session_path())
            except Exception:
                pass
            self.finished_session.emit(sess)
        except Exception as e:
            self.notice.emit(f"读取失败：{type(e).__name__}")
            self.finished_session.emit(None)
        finally:
            try:
                if cdp:
                    cdp.close()
            except Exception:
                pass


class LoginDialog(QDialog):
    """内嵌浏览器的登录窗口。

    用法：
        dlg = LoginDialog(self)
        if dlg.exec() == QDialog.Accepted:
            sess = dlg.session
    """

    def __init__(self, parent=None, timeout: float = 300.0):
        super().__init__(parent)
        self.setWindowTitle("登录道聚城")
        self.setMinimumSize(1320, 920)
        self.session: Optional[Session] = None
        self._poller: Optional[LoginPoller] = None
        self._timeout = timeout

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # ---- 顶部说明 ----
        bar = QHBoxLayout()
        title = QLabel("登录道聚城")
        f = QFont()
        f.setPointSize(13)
        f.setBold(True)
        title.setFont(f)
        bar.addWidget(title)
        bar.addSpacing(12)
        self.lbl_status = QLabel("正在启动浏览器…")
        self.lbl_status.setStyleSheet(f"color:{C_TEXT2};font-size:12.5px;")
        bar.addWidget(self.lbl_status)
        bar.addStretch(1)

        self._lbl_area = QLabel("大区：")
        self._lbl_area.setStyleSheet("color:#8a919f;font-size:12.5px;")
        bar.addWidget(self._lbl_area)
        self.cmb_area = QComboBox()
        self.cmb_area.setMinimumWidth(132)
        self.cmb_area.setStyleSheet(
            "QComboBox{background:#fff;border:1px solid #e3e5e8;"
            "border-radius:8px;padding:5px 8px;font-size:12.5px;}")
        try:
            from core.market import AREAS
            for aid, nm in sorted(AREAS.items()):
                self.cmb_area.addItem(nm, str(aid))
        except Exception:
            pass
        self.cmb_area.setToolTip(
            "你所在的游戏大区。会自动从道聚城页面识别；"
            "识别不到就手动选。买炫彩必须选对。")
        bar.addWidget(self.cmb_area)

        self.lbl_bind = QLabel("绑定状态：检测中…")
        self.lbl_bind.setStyleSheet("color:#8a919f;font-size:12.5px;")
        bar.addWidget(self.lbl_bind)

        self.btn_recheck = QPushButton("检测绑定")
        self.btn_recheck.setToolTip("检测道聚城当前绑定了哪个大区、几个角色")
        self.btn_recheck.clicked.connect(self._check_bind)
        bar.addWidget(self.btn_recheck)

        self.btn_capture = QPushButton("我已登录，抓取")
        self.btn_capture.setStyleSheet(
            "QPushButton{background:#12b76a;color:#fff;border:none;"
            "border-radius:8px;padding:7px 18px;font-size:13px;font-weight:600;}")
        self.btn_capture.setToolTip(
            "在下方页面登录（如需买无原皮炫彩，先在道聚城绑定角色），"
            "然后点这个按钮读取登录信息")
        self.btn_capture.clicked.connect(self._manual_capture)
        bar.addWidget(self.btn_capture)

        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self._cancel)
        bar.addWidget(self.btn_cancel)
        root.addLayout(bar)

        # ---- 内嵌浏览器 ----
        self.browser = EmbeddedBrowser()
        root.addWidget(self.browser, 1)

        # ---- 手动模式面板（检测不到 Chromium 时显示）----
        self.manual = QWidget()
        ml = QVBoxLayout(self.manual)
        ml.setContentsMargins(10, 30, 10, 10)
        ml.setSpacing(14)

        t = QLabel(
            "没找到可用的 Chromium 内核浏览器（Edge / Chrome / 360极速 等）。\n\n"
            "这时没法自动读取 Cookie，只能手动复制一次。按下面三步做：")
        t.setStyleSheet("font-size:13.5px;line-height:1.7;")
        t.setWordWrap(True)
        ml.addWidget(t)

        self.btn_open_browser = QPushButton("① 用系统浏览器打开道聚城并登录")
        self.btn_open_browser.setStyleSheet(
            "QPushButton{background:#3482ff;color:#fff;border:none;"
            "border-radius:8px;padding:10px 18px;font-size:13.5px;font-weight:600;}"
            "QPushButton:hover{background:#2a72e8;}")
        self.btn_open_browser.clicked.connect(self._open_in_system_browser)
        ml.addWidget(self.btn_open_browser)

        step2 = QLabel(
            "② 登录成功后，在那個页面按 <b>F12</b> → 切到 <b>Console</b> → "
            "输入 <code>copy(document.cookie)</code> 回车<br>"
            "（若提示「允许粘贴」，先手动输入 <code>允许粘贴</code> 再回车）")
        step2.setStyleSheet("font-size:13px;")
        step2.setWordWrap(True)
        ml.addWidget(step2)

        step3 = QLabel("③ 回到这里按 <b>Ctrl+V</b> 粘贴，然后点提交")
        step3.setStyleSheet("font-size:13px;")
        ml.addWidget(step3)

        hb = QHBoxLayout()
        self.ed_cookie = QLineEdit()
        self.ed_cookie.setPlaceholderText("在这里粘贴 Cookie…")
        self.ed_cookie.setStyleSheet(
            "QLineEdit{border:1px solid #ebedf0;border-radius:8px;"
            "padding:8px 10px;font-family:Consolas;font-size:12px;}")
        hb.addWidget(self.ed_cookie, 1)
        self.btn_submit = QPushButton("提交")
        self.btn_submit.setStyleSheet(
            "QPushButton{background:#12b76a;color:#fff;border:none;"
            "border-radius:8px;padding:9px 24px;font-size:13.5px;font-weight:600;}")
        self.btn_submit.clicked.connect(self._submit_manual)
        hb.addWidget(self.btn_submit)
        ml.addLayout(hb)

        ml.addStretch(1)
        self.manual.setVisible(False)
        root.addWidget(self.manual, 1)

        self.tip = QLabel(
            "在下方页面扫码登录（微信 / QQ 均可）。登录成功后会自动关闭本窗口，"
            "无需手动复制任何东西。")
        self.tip.setStyleSheet(f"color:{C_TEXT2};font-size:12px;")
        root.addWidget(self.tip)

        self.browser.status.connect(self._on_status)
        self.browser.ready.connect(self._on_browser_ready)

    # ------------------------------------------------ 启动
    def showEvent(self, e):
        super().showEvent(e)
        if self.browser.proc is None:
            # 等窗口真正显示出来（winId 才有效）再启动
            QTimer.singleShot(120, self._start)

    def _start(self):
        ok = self.browser.start(
            "https://daoju.qq.com/lol/",
            profile_name="ChromaShopBrowser",
            window_size=(1300, 840))
        if not ok:
            return
        # 不自动抓取，等用户点「我已登录，抓取」
        self.lbl_status.setText("请先在下方页面登录；如需买无原皮炫彩，"
                                "先在页面点「立即绑定」选好大区")
        QTimer.singleShot(6000, self._check_bind)

    @Slot(str)
    def _on_status(self, m: str):
        self.lbl_status.setText(m)

    @Slot(bool)
    def _on_browser_ready(self, ok: bool):
        if ok:
            return
        # 内嵌失败（通常是没有任何 Chromium）→ 降级为手动模式
        self._enter_manual()

    def _enter_manual(self):
        """切到手动模式：隐藏浏览器区域，显示引导面板。"""
        if getattr(self, "_manual_mode", False):
            return
        self._manual_mode = True
        # 停掉轮询（没有浏览器可控制）
        if self._poller is not None:
            try:
                self._poller.stop()
            except Exception:
                pass
            self._poller = None
        try:
            self.browser.hide()
        except Exception:
            pass
        self.manual.setVisible(True)
        self.lbl_status.setText("手动模式：请按下面步骤操作")
        try:
            self.tip.setText(
                "手动模式下：登录后复制一次 Cookie 即可，之后会自动记住登录状态。")
        except Exception:
            pass
        # 顺便把残留的浏览器进程清掉
        try:
            self.browser.stop()
        except Exception:
            pass

    def _open_in_system_browser(self):
        """用系统默认浏览器打开道聚城（这里才允许用默认浏览器）。"""
        import webbrowser
        try:
            webbrowser.open("https://daoju.qq.com/lol/", new=2)
            self.lbl_status.setText("已在浏览器打开，登录后回来粘贴 Cookie")
        except Exception as e:
            QMessageBox.warning(self, "打开失败",
                                f"没能打开浏览器：{e}\n请手动访问 daoju.qq.com/lol/")

    def _submit_manual(self):
        txt = self.ed_cookie.text().strip()
        if not txt:
            QMessageBox.information(self, "还没粘贴", "请先把 Cookie 粘贴到输入框里。")
            return
        try:
            sess = login_mod.session_from_cookie(txt)
        except Exception as e:
            QMessageBox.warning(self, "Cookie 无法解析",
                                f"{e}\n\n请确认复制的是完整的一整行。")
            return
        if not sess.ok:
            QMessageBox.warning(self, "Cookie 不完整",
                                "没读到 openid / access_token 等关键字段，"
                                "请重新复制整个 document.cookie。")
            return
        # 尝试补 roleid（道聚城不需要它也能读商品，买炫彩/英雄才需要）
        try:
            from core.daoju import DaoJu
            d = DaoJu(sess)
            roles = d.list_roles()
            if roles:
                r = roles[0]
                sess.role_id = getattr(r, "role_id", "") or ""
                sess.area = getattr(r, "area", "") or sess.area
                sess.role_name = getattr(r, "role_name", "") or ""
                sess.server_name = getattr(r, "server_name", "") or ""
        except Exception:
            pass
        try:
            login_mod.save_session(sess, login_mod.default_session_path())
        except Exception:
            pass
        self.session = sess
        self.accept()

    @Slot(object)
    def _on_session(self, sess):
        if sess is None:
            self.lbl_status.setText("登录未完成")
            return
        self.session = sess
        # 保存会话
        try:
            login_mod.save_session(sess, login_mod.default_session_path())
        except Exception:
            pass
        self.accept()

    def _check_bind(self):
        """从浏览器实时检测绑定状态（后台线程）。"""
        if getattr(self, "_chk_thread", None) is not None:
            return
        if self.browser.port <= 0:
            self.lbl_bind.setText("绑定状态：浏览器未就绪")
            return
        self.btn_recheck.setEnabled(False)
        self.lbl_bind.setText("绑定状态：检测中…")
        self.lbl_bind.setStyleSheet("color:#8a919f;font-size:12.5px;")
        self._chk_thread = BindCheckWorker(self.browser.port, self)
        self._chk_thread.done.connect(self._on_bind_checked)
        self._chk_thread.start()

    @Slot(bool, str, str)
    def _on_bind_checked(self, ok, text, detail):
        if getattr(self, "_chk_thread", None) is not None:
            try:
                self._chk_thread.wait(3000)
            except Exception:
                pass
            self._chk_thread = None
        self.btn_recheck.setEnabled(True)
        self.lbl_bind.setText(f"绑定状态：{text}")
        if not ok:
            self.lbl_bind.setStyleSheet("color:#f79009;font-size:12.5px;")
            if detail:
                self.lbl_status.setText(f"检测失败：{detail}")
            return
        if "未绑定" in text:
            self.lbl_bind.setStyleSheet("color:#f04438;font-size:12.5px;")
            self.lbl_status.setText(
                "道聚城未绑定角色。要买无原皮炫彩请点页面左侧「切换」"
                "绑定大区和角色；英雄/星碑不需要绑定")
        else:
            self.lbl_bind.setStyleSheet("color:#12b76a;font-size:12.5px;")
            self.lbl_status.setText("已绑定角色，点「我已登录，抓取」即可")
            # 同步大区下拉
            try:
                m = __import__("re").search(r"（([^·（）]+)·", text)
                if m:
                    from core.market import area_id_from_name
                    aid = area_id_from_name(m.group(1))
                    if aid:
                        idx = self.cmb_area.findData(aid)
                        if idx >= 0:
                            self.cmb_area.setCurrentIndex(idx)
            except Exception:
                pass

    def _manual_capture(self):
        """手动抓取 Cookie + 角色。"""
        if getattr(self, "_cap_thread", None) is not None:
            return
        if self.browser.port <= 0:
            self.lbl_status.setText("浏览器还没就绪，稍等一下")
            return
        self.btn_capture.setEnabled(False)
        self.btn_capture.setText("读取中…")
        self._cap_thread = CaptureWorker(
            self.browser.port, self,
            area=str(self.cmb_area.currentData() or ""))
        self._cap_thread.notice.connect(self._on_status)
        self._cap_thread.finished_session.connect(self._on_capture_done)
        self._cap_thread.start()

    @Slot(object)
    def _on_capture_done(self, sess):
        if getattr(self, "_cap_thread", None) is not None:
            try:
                self._cap_thread.wait(2000)
            except Exception:
                pass
            self._cap_thread = None
        self.btn_capture.setEnabled(True)
        self.btn_capture.setText("我已登录，抓取")
        if sess is None:
            return
        self.session = sess
        try:
            login_mod.save_session(sess, login_mod.default_session_path())
        except Exception:
            pass
        self.accept()

    def _cancel(self):
        self.reject()

    # ------------------------------------------------ 清理
    def _shutdown(self):
        t = getattr(self, "_cap_thread", None)
        if t is not None:
            try:
                t.wait(2000)
            except Exception:
                pass
            self._cap_thread = None
        if self._poller is not None:
            try:
                self._poller.stop()
                self._poller.wait(2500)
            except Exception:
                pass
            self._poller = None
        try:
            self.browser.stop()
        except Exception:
            pass

    def accept(self):
        self._shutdown()
        super().accept()

    def reject(self):
        self._shutdown()
        super().reject()

    def closeEvent(self, e):
        self._shutdown()
        super().closeEvent(e)
