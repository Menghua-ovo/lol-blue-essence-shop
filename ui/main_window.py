"""
精粹商店助手 —— Qt 原生主窗口（MIUIX 风格，固定 1280×720）

作者：Github@menghua-ovo
"""
from __future__ import annotations

import os
import sys
import threading
import time
import traceback
from typing import Optional

from PySide6.QtCore import (QObject, QRunnable, QSize, Qt, QThread, QThreadPool,
                            QTimer, Signal, Slot)
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QDialog,
                               QInputDialog,
                               QDialogButtonBox, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton,
                               QSizePolicy, QSpinBox, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from core import daoju as daoju_mod
from core import login as login_mod
from core import market as market_mod
from core import loot as loot_mod
from core import purchase_dao
from core.daoju import DaoJu, Session
from core.lcu import ClientNotFound, LCU
from core.market import (CAT_CHAMPION, CAT_CHROMA, CAT_ICON, CAT_LOOT,
                         CAT_OTHER, CAT_STATSTONE, CATEGORY_ORDER, Market,
                         Offer)
from core.purchase_dao import BuyResult
from ui.cart import CartDialog
from ui.login_dialog import LoginDialog

APP_TITLE = "精粹商店助手"
AUTHOR = "Github@menghua-ovo"
FEEDBACK_QQ = "1252529672"
FOOTER_TEXT = f"BUG反馈请联系QQ：{FEEDBACK_QQ}    本软件免费，请勿用于商业用途"

WIN_W, WIN_H = 1280, 720


def _safe_slot(where: str):
    """把槽函数的异常兜住，避免 Qt terminate 整个进程。"""
    def deco(fn):
        import functools

        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                return fn(*a, **kw)
            except BaseException as e:
                try:
                    _write_crash(where, e)
                except Exception:
                    pass
                # 尽量在界面上留个痕迹
                for obj in a:
                    try:
                        if hasattr(obj, "_log"):
                            obj._log(
                                f"⚠ 内部错误（{where}）：{type(e).__name__}: "
                                f"{str(e)[:120]}")
                            break
                    except Exception:
                        continue
                return None
        return wrapper
    return deco


def _write_crash(where: str, exc: BaseException) -> None:
    """把工作线程里的异常写进 crash.log（同时 stdout 打一份）。"""
    import os
    import traceback
    try:
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        d = os.path.join(root, "ChromaShopHelper")
        os.makedirs(d, exist_ok=True)
        for _name in ("crash.log", "crash_history.log"):
            try:
                with open(os.path.join(d, _name), "a",
                          encoding="utf-8") as f:
                    f.write("\n" + "=" * 60 + "\n")
                    f.write(f"[{where}] {type(exc).__name__}: {exc}\n")
                    traceback.print_exception(type(exc), exc,
                                              exc.__traceback__, file=f)
            except Exception:
                pass
    except Exception:
        pass
    try:
        traceback.print_exception(type(exc), exc, exc.__traceback__)
    except Exception:
        pass

GROUP_MODES = ["按英雄", "按分类", "按皮肤", "按价格"]

C_BG = "#f2f3f5"
C_CARD = "#ffffff"
C_LINE = "#ebedf0"
C_TEXT = "#0d1117"
C_TEXT2 = "#5b6472"
C_TEXT3 = "#8d97a5"
C_BLUE = "#3482ff"
C_BLUE_SOFT = "#e8f1ff"
C_ORANGE = "#ff6900"
C_GREEN = "#12b76a"
C_RED = "#f04438"


def make_swatch(colors, size: int = 26, radius: float = 0.30) -> QPixmap:
    """炫彩色块：整块纯色（取主要配色），圆角方块。

    不用渐变/双色拼接——小尺寸下拼接会显得像「两粒药丸」。
    单一颜色铺满，视觉上就是一个干净的色块标记。
    """
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)

    cols = [c for c in (colors or ()) if QColor(c).isValid()]
    base = QColor(cols[0]) if cols else QColor("#c8ced8")

    rect = pm.rect().adjusted(1, 1, -1, -1)
    r = max(3, int(size * radius))
    p.setBrush(base)
    p.setPen(QPen(base.darker(118), 1))
    p.drawRoundedRect(rect, r, r)
    p.end()
    return pm


def make_swatch_round(colors, size: int = 26) -> QPixmap:
    """圆形色块版本（备用）。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    cols = [c for c in (colors or ()) if QColor(c).isValid()]
    base = QColor(cols[0]) if cols else QColor("#c8ced8")
    rect = pm.rect().adjusted(1, 1, -1, -1)
    p.setBrush(base)
    p.setPen(QPen(base.darker(118), 1))
    p.drawEllipse(rect)
    p.end()
    return pm


def fmt_int(n) -> str:
    return "—" if n is None else f"{int(n):,}"


_LOG_LOCK = threading.Lock()
_LOG_DIR_CACHE: list = []


def _logfile(msg: str) -> None:
    """写诊断日志（线程安全）。

    修复：多个工作线程同时写同一个文件会导致 access violation
    （实测 crash.log 里出现过 Windows fatal exception），
    所以加锁，且目录只创建一次。
    """
    try:
        if not _LOG_DIR_CACHE:
            root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
            d = os.path.join(root, "ChromaShopHelper")
            try:
                os.makedirs(d, exist_ok=True)
            except Exception:
                pass
            _LOG_DIR_CACHE.append(d)
        d = _LOG_DIR_CACHE[0]
        p = os.path.join(d, "app.log")
        with _LOG_LOCK:
            try:
                if os.path.getsize(p) > 512 * 1024:
                    os.replace(p, p + ".1")
            except Exception:
                pass
            with open(p, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


class LoadWorker(QObject):
    """后台：连接道聚城 + LCU（只读）+ 构建商品"""
    progress = Signal(str, int, int)
    finished = Signal(object, object, object)   # (dao, lcu, market)
    failed = Signal(str)
    connect_failed = Signal(str)

    def __init__(self, sess, wait: float = 10.0):
        super().__init__()
        self.sess = sess      # 可以是 None（未登录道聚城）
        self.wait = wait

    @Slot()
    def run(self):
        # 1) 道聚城（没登录时为 None，只用 LCU + 内置商品库）
        dao = None
        if self.sess is not None:
            try:
                dao = DaoJu(self.sess)
            except Exception:
                dao = None

        # 2) LCU 只读（失败不影响）
        lcu = None
        try:
            lcu = LCU(wait=self.wait)
        except Exception:
            lcu = None

        # 3) 构建市场
        try:
            m = market_mod.build(
                dao, lcu,
                progress=lambda st, c, t: self.progress.emit(st, c, t))
            self.finished.emit(dao, lcu, m)
        except Exception as e:
            self.failed.emit(f"{e}\n{traceback.format_exc(limit=3)}")


class BuyWorker(QObject):
    progress = Signal(int, int, object)
    finished = Signal(object)
    notice = Signal(str)

    def __init__(self, dao, offers, dry_run: bool, delay: float, quantity: int = 1, lcu=None):
        super().__init__()
        self.dao, self.offers = dao, offers
        self.dry_run, self.delay, self.quantity = dry_run, delay, quantity
        self.lcu = lcu
        self._stop = False

    @Slot()
    def run(self):
        # 注意：Qt 槽函数里抛未捕获异常会让 C++ 层 std::terminate，
        # 直接导致整个进程退出（用户看到的就是"软件直接挂掉"）。
        # 所以这里必须兜住所有异常。
        try:
            res = purchase_dao.buy_many(
                self.dao, self.offers, dry_run=self.dry_run,
                delay=self.delay, quantity=self.quantity, lcu=self.lcu,
                on_progress=lambda i, t, r: self.progress.emit(i, t, r),
                on_reconnect=lambda m: self.notice.emit(m),
                should_stop=lambda: self._stop)
        except BaseException as e:
            import traceback
            try:
                self.notice.emit(f"购买线程异常：{type(e).__name__}: {e}")
            except Exception:
                pass
            try:
                _write_crash("BuyWorker.run", e)
            except Exception:
                pass
            res = []
        try:
            self.finished.emit(res)
        except Exception:
            pass


class OpenWorker(QObject):
    """后台开箱（LCU 战利品 craft）。"""
    progress = Signal(int, int, object)
    finished = Signal(object)

    def __init__(self, lcu):
        super().__init__()
        self.lcu = lcu
        self._stop = False

    @Slot()
    def run(self):
        try:
            res = loot_mod.open_all(
                self.lcu,
                on_progress=lambda i, t, r: self.progress.emit(i, t, r),
                should_stop=lambda: self._stop)
        except BaseException as e:
            try:
                _write_crash("OpenWorker.run", e)
            except Exception:
                pass
            res = []
        try:
            self.finished.emit(res)
        except Exception:
            pass


class RefreshWorker(QObject):
    """后台刷新拥有状态（避免 LCU 慢时卡死界面）。"""

    finished = Signal(int)      # 新增已拥有数量
    failed = Signal(str)
    relinked = Signal(object)   # 重新发现的 LCU 连接（可能为 None）

    def __init__(self, catalog, lcu, dao=None):
        super().__init__()
        self.catalog = catalog
        self.lcu = lcu
        self.dao = dao

    @Slot()
    def run(self):
        # 先重新发现客户端连接（客户端可能重登过，旧端口已失效）
        lcu = self.lcu
        try:
            from core.lcu import LCU as _L
            cand = _L(wait=4)
            if cand.ping(timeout=5):
                if cand is not lcu:
                    try:
                        self.relinked.emit(cand)
                    except Exception:
                        pass
                lcu = cand
        except Exception:
            pass

        try:
            n = market_mod.refresh_owned(self.catalog, lcu, self.dao)
        except BaseException as e:
            try:
                _write_crash("RefreshWorker.run", e)
            except Exception:
                pass
            try:
                self.failed.emit(f"{type(e).__name__}: {e}")
            except Exception:
                pass
            return
        try:
            self.finished.emit(int(n or 0))
        except Exception:
            pass


class ConfirmDialog(QDialog):
    def __init__(self, items, essence: int, dry_run: bool, parent=None,
                 quantity: int = 1):
        super().__init__(parent)
        self.setWindowTitle("确认预演" if dry_run else "确认购买")
        self.setMinimumSize(580, 460)
        total = sum(i.price for i in items) * quantity
        left = essence - total

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)

        parts = []
        if dry_run:
            parts.append("<b>预演模式</b>：不会真的下单，仅展示将购买的内容。")
        qtxt = f" x <b>{quantity}</b>" if quantity > 1 else ""
        parts.append(f"共 <b>{len(items)}</b> 项{qtxt}，合计 "
                     f"<span style='color:{C_ORANGE};font-size:18px;font-weight:700'>"
                     f"{fmt_int(total)}</span> 蓝色精粹")
        parts.append(f"当前余额 <b>{fmt_int(essence)}</b> → " +
                     (f"购买后剩余 <b>{fmt_int(left)}</b>" if left >= 0
                      else f"<span style='color:{C_RED}'>不足，还差 {fmt_int(-left)}</span>"))
        info = QLabel("<br>".join(parts))
        info.setWordWrap(True)
        lay.addWidget(info)

        if not dry_run:
            tip = QLabel(
                f"<span style='color:{C_TEXT3}'>购买走腾讯商城接口，不会卡死客户端。"
                "部分商品有购买次数限制（如神秘Q版图标限购 1 个）。</span>")
            tip.setWordWrap(True)
            lay.addWidget(tip)

        box = QPlainTextEdit()
        box.setReadOnly(True)
        lines = []
        for i in items:
            q = f" x{quantity}" if quantity > 1 else ""
            lines.append(f"{fmt_int(i.price):>8}   {i.name}{q}")
        box.setPlainText("\n".join(lines))
        lay.addWidget(box, 1)

        bb = QDialogButtonBox()
        ok = bb.addButton("开始预演" if dry_run else "开始购买",
                          QDialogButtonBox.AcceptRole)
        bb.addButton("取消", QDialogButtonBox.RejectRole)
        if not dry_run and left < 0:
            ok.setEnabled(False)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class MainWindow(QMainWindow):
    # 后台线程取到图片字节后，用信号抛回主线程再建 QPixmap
    # （QPixmap 只能在 GUI 线程创建，否则会静默失败——之前很多图不显示就是这个原因）
    sig_asset = Signal(str, bytes)

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE}  ·  {AUTHOR}")
        self.setFixedSize(WIN_W, WIN_H)
        # 只要 关闭 + 最小化，彻底不要最大化按钮
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint |
                            Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)

        try:
            ico = os.path.join(
                getattr(sys, "_MEIPASS",
                        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                "assets", "app.ico")
            if os.path.isfile(ico):
                self.setWindowIcon(QIcon(ico))
        except Exception:
            pass

        self.lcu: Optional[LCU] = None
        self.dao: Optional[DaoJu] = None
        self.sess: Optional[Session] = None
        self.catalog: Optional[Market] = None
        self.item_by_id: dict[int, Offer] = {}
        self.checked: set[int] = set()
        self._build_by_id: dict[int, QTreeWidgetItem] = {}

        self.cat_filter: Optional[str] = None
        self.price_filter: Optional[int] = None

        self._load_thread: Optional[QThread] = None
        self._load_worker: Optional[LoadWorker] = None
        self._buy_thread: Optional[QThread] = None
        self._login_thread: Optional[QThread] = None
        self.cart: dict = {}
        self._reload_pending = False
        self._manual_essence = 0
        self._asset_failed: set = set()
        self._reload_pending_force = False
        self._open_thread: Optional[QThread] = None
        self._open_worker = None
        self._login_worker = None
        self._buy_worker = None
        self._loading = False

        self._pm_cache: dict[str, QPixmap] = {}
        self._pending_icons: dict[str, set] = {}
        self._thumb_requested: set[int] = set()
        self._cur_preview_path = ""
        self.sig_asset.connect(self._on_asset)
        self._pool = QThreadPool.globalInstance()
        self._pool.setMaxThreadCount(6)

        self._cat_buttons: list = []
        self._price_buttons: list = []

        self._build_ui()
        self._apply_style()
        QTimer.singleShot(120, self.reload)

    # ---------------- 界面 ----------------
    def _card(self):
        f = QFrame()
        f.setObjectName("Card")
        lay = QHBoxLayout(f)
        lay.setContentsMargins(14, 9, 14, 9)
        lay.setSpacing(10)
        return f, lay

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("Root")
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # 顶栏
        top, tl = self._card()
        self.lbl_account = QLabel("正在连接客户端…")
        self.lbl_account.setObjectName("Account")
        tl.addWidget(self.lbl_account)
        tl.addStretch(1)
        self.lbl_essence = QLabel("蓝色精粹 —")
        self.lbl_essence.setObjectName("Essence")
        tl.addWidget(self.lbl_essence)
        tl.addSpacing(10)
        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.setToolTip("刷新数据 (F5)")
        self.btn_refresh.clicked.connect(self.reload)
        tl.addWidget(self.btn_refresh)

        self.btn_open = QPushButton("开箱")
        self.btn_open.setToolTip(
            "开启战利品里所有可开的宝箱（神秘Q版图标买完要开箱才能拿到）")
        self.btn_open.clicked.connect(self.do_open_chests)
        tl.addWidget(self.btn_open)

        self.btn_login = QPushButton("登录")
        self.btn_login.setToolTip(
            "打开道聚城登录窗口。\n"
            "在里面可以：扫码登录、绑定角色、查看绑定状态、抓取信息")
        self.btn_login.setToolTip("登录道聚城（微信/QQ），用于读取商城商品")
        self.btn_login.clicked.connect(self.do_login)
        tl.addWidget(self.btn_login)
        root.addWidget(top)

        # 过滤（两行）
        bar = QFrame()
        bar.setObjectName("Card")
        bv = QVBoxLayout(bar)
        bv.setContentsMargins(14, 9, 14, 9)
        bv.setSpacing(8)

        row1 = QHBoxLayout()
        row1.setSpacing(10)
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("搜索英雄 / 皮肤 / 炫彩名…")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.setFixedWidth(210)
        self.ed_search.textChanged.connect(self._schedule_rebuild)
        row1.addWidget(self.ed_search)

        self.seg_frame = QFrame()
        self.seg_frame.setObjectName("Segment")
        self.seg_lay = QHBoxLayout(self.seg_frame)
        self.seg_lay.setContentsMargins(3, 3, 3, 3)
        self.seg_lay.setSpacing(2)
        row1.addWidget(self.seg_frame)
        row1.addStretch(1)

        self.cb_group = QPushButton("按英雄")
        self.cb_group.clicked.connect(self._show_group_menu)
        row1.addWidget(self.cb_group)

        self.chk_buyable = QCheckBox("只看可购买")
        self.chk_buyable.setChecked(True)
        self.chk_buyable.stateChanged.connect(self._schedule_rebuild)
        row1.addWidget(self.chk_buyable)

        self.chk_unowned = QCheckBox("只看未拥有")
        self.chk_unowned.stateChanged.connect(self._schedule_rebuild)
        row1.addWidget(self.chk_unowned)
        bv.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(8)
        lab = QLabel("价格")
        lab.setObjectName("Hint")
        row2.addWidget(lab)
        self.chips_frame = QFrame()
        self.chips_frame.setObjectName("Chips")
        self.chips_lay = QHBoxLayout(self.chips_frame)
        self.chips_lay.setContentsMargins(0, 0, 0, 0)
        self.chips_lay.setSpacing(6)
        row2.addWidget(self.chips_frame)
        row2.addStretch(1)
        bv.addLayout(row2)
        root.addWidget(bar)

        # 主体
        body = QHBoxLayout()
        body.setSpacing(10)

        list_card = QFrame()
        list_card.setObjectName("Card")
        lc = QVBoxLayout(list_card)
        lc.setContentsMargins(0, 0, 0, 0)
        lc.setSpacing(0)

        head = QFrame()
        head.setObjectName("ListHead")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 8, 16, 8)
        self.lbl_summary = QLabel("加载中…")
        self.lbl_summary.setObjectName("Summary")
        hl.addWidget(self.lbl_summary)
        hl.addStretch(1)
        tip = QLabel("勾选后购买 · 右键分组批量选择")
        tip.setObjectName("Hint")
        hl.addWidget(tip)
        lc.addWidget(head)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["名称", "归属", "价格", "状态"])
        self.tree.setUniformRowHeights(True)
        self.tree.setIconSize(QSize(26, 26))       # 色块放大
        self.tree.setIndentation(16)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemSelectionChanged.connect(self._on_select)
        self.tree.setObjectName("Tree")
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Fixed)
        h.setSectionResizeMode(2, QHeaderView.Fixed)
        h.setSectionResizeMode(3, QHeaderView.Fixed)
        self.tree.setColumnWidth(1, 210)
        self.tree.setColumnWidth(2, 84)
        self.tree.setColumnWidth(3, 72)
        # 滚动时继续补可见行的缩略图（节流）
        self.tree.verticalScrollBar().valueChanged.connect(self._schedule_thumbs)
        lc.addWidget(self.tree, 1)
        body.addWidget(list_card, 1)

        prev = QFrame()
        prev.setObjectName("Card")
        prev.setFixedWidth(300)
        pv = QVBoxLayout(prev)
        pv.setContentsMargins(10, 10, 10, 10)
        pv.setSpacing(8)
        self.lb_preview = QLabel("选中条目查看预览")
        self.lb_preview.setAlignment(Qt.AlignCenter)
        self.lb_preview.setObjectName("Preview")
        self.lb_preview.setFixedHeight(200)
        pv.addWidget(self.lb_preview)
        self.lb_ptitle = QLabel("")
        self.lb_ptitle.setWordWrap(True)
        self.lb_ptitle.setObjectName("PTitle")
        self.lb_ptitle.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        pv.addWidget(self.lb_ptitle, 1)
        body.addWidget(prev)
        root.addLayout(body, 1)

        # 底部
        bottom, blo = self._card()
        self.lbl_sel = QLabel("已选 0 项 · 合计 0")
        self.lbl_sel.setObjectName("Sel")
        blo.addWidget(self.lbl_sel)
        self.pbar = QProgressBar()
        self.pbar.setVisible(False)
        self.pbar.setFixedWidth(160)
        self.pbar.setFixedHeight(8)
        blo.addWidget(self.pbar)
        blo.addStretch(1)
        for text, mode in (("全选可购买", "buyable"),
                           ("全选当前筛选", "filtered"),
                           ("清空", "none")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, m=mode: self._select_all(m))
            blo.addWidget(b)

        self.btn_budget = QPushButton("按余额全选")
        self.btn_budget.setToolTip(
            "自动勾选当前精粹买得起的商品（便宜的优先，尽量多买）；已放进购物车的会先扣掉")
        self.btn_budget.clicked.connect(self._select_by_budget)
        blo.addWidget(self.btn_budget)
        self.btn_cart = QPushButton("购物车 (0)")
        self.btn_cart.setToolTip("查看/修改购物车，结算下单")
        self.btn_cart.clicked.connect(self.open_cart)
        blo.addWidget(self.btn_cart)

        self.btn_add = QPushButton("加入购物车")
        self.btn_add.setObjectName("Primary")
        self.btn_add.setToolTip("把勾选的商品放进购物车")
        self.btn_add.clicked.connect(self.add_to_cart)
        blo.addWidget(self.btn_add)
        root.addWidget(bottom)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(150)          # 原来是 60，加大方便看
        # 限制最大行数，防止长时间运行日志无限增长吃内存
        self.log.setMaximumBlockCount(2000)
        self.log.setObjectName("Log")

        # 日志框 + 右侧「抓日志」按钮（同一行，按钮贴日志框）
        log_row = QHBoxLayout()
        log_row.setSpacing(8)
        log_row.addWidget(self.log, 1)
        self.btn_logs = QPushButton("诊断/日志")
        self.btn_logs.setToolTip(
            "查看连接诊断信息、最近的日志，并可直接打开日志文件夹\n"
            "（闪退后把 crash_history.log 发给作者）")
        self.btn_logs.setFixedWidth(96)
        self.btn_logs.setFixedHeight(34)
        self.btn_logs.clicked.connect(self.show_diag)
        # 贴日志框右上角，不要被拉伸
        log_row.addWidget(self.btn_logs, 0, Qt.AlignTop)
        root.addLayout(log_row)

        self.setCentralWidget(central)
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        # 右下角常驻：反馈 + 免费声明
        self.lbl_footer = QLabel(FOOTER_TEXT)
        self.lbl_footer.setObjectName("Footer")
        self.lbl_footer.setToolTip(FOOTER_TEXT)
        sb.addPermanentWidget(self.lbl_footer)
        sb.showMessage(f"{APP_TITLE} · {AUTHOR}")
        _logfile("=" * 50)
        _logfile(f"启动 {APP_TITLE} v2.8.5  frozen={getattr(sys,'frozen',False)}")
        self._rebuild_cat_buttons()

    def _apply_style(self):
        self.setStyleSheet(f"""
        QWidget#Root, QMainWindow {{ background: {C_BG}; }}
        QWidget {{ font-family: "MiSans","HarmonyOS Sans SC","Microsoft YaHei UI","Microsoft YaHei";
                   font-size: 12px; color: {C_TEXT}; }}
        QFrame#Card {{ background: {C_CARD}; border: 1px solid {C_LINE}; border-radius: 14px; }}
        QFrame#ListHead {{ background: transparent; border: none; border-bottom: 1px solid #f2f4f6; }}
        QLabel#Account {{ font-size: 14px; font-weight: 600; }}
        QLabel#Essence {{ color: {C_BLUE}; font-weight: 600; }}
        QLabel#RP {{ color: {C_ORANGE}; font-weight: 600; }}
        QLabel#Sel {{ font-size: 13px; font-weight: 600; }}
        QLabel#Summary {{ color: {C_TEXT2}; }}
        QLabel#Hint {{ color: {C_TEXT3}; font-size: 11.5px; }}
        QLabel#Footer {{ color: {C_TEXT3}; font-size: 11px; padding-right: 8px; }}
        QLabel#Preview {{ background: #fafbfc; border-radius: 10px; color: {C_TEXT3}; }}
        QLabel#PTitle {{ color: {C_TEXT2}; font-size: 12px; }}

        QPushButton {{ padding: 6px 15px; border: 1px solid {C_LINE}; border-radius: 999px;
                       background: {C_CARD}; color: {C_TEXT2}; }}
        QPushButton:hover {{ background: {C_BLUE_SOFT}; border-color: #cfe0ff; color: {C_BLUE}; }}
        QPushButton:disabled {{ color: #b9c0cb; background: #f7f8fa; }}
        QPushButton#Primary {{ background: {C_BLUE}; color: #fff; border: none;
                               font-weight: 600; padding: 7px 24px; font-size: 13px; }}
        QPushButton#Primary:hover {{ background: #2568e8; }}
        QPushButton#Primary:disabled {{ background: #c8d2e0; }}

        QFrame#Segment {{ background: #e9ebef; border-radius: 999px; }}
        QFrame#Segment QPushButton {{ border: none; background: transparent; border-radius: 999px;
                                      padding: 5px 13px; color: {C_TEXT2}; }}
        QFrame#Segment QPushButton:hover {{ color: {C_TEXT}; background: transparent; }}
        QFrame#Segment QPushButton:checked {{ background: {C_CARD}; color: {C_TEXT}; font-weight: 600; }}

        QFrame#Chips QPushButton {{ padding: 5px 11px; border-radius: 999px; border: 1px solid {C_LINE};
                                    background: {C_CARD}; color: {C_TEXT2}; font-size: 11.5px; }}
        QFrame#Chips QPushButton:checked {{ background: {C_BLUE}; border-color: {C_BLUE};
                                            color: #fff; font-weight: 600; }}

        QLineEdit {{ padding: 6px 13px; border: 1px solid {C_LINE}; border-radius: 999px;
                     background: {C_CARD}; }}
        QLineEdit:focus {{ border-color: #c3d9ff; }}

        QCheckBox {{ spacing: 6px; color: {C_TEXT2}; }}
        QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px;
                                border: 1.5px solid #c8ced8; background: #fff; }}
        QCheckBox::indicator:checked {{ background: {C_BLUE}; border-color: {C_BLUE}; }}

        QTreeWidget#Tree {{ background: {C_CARD}; border: none; outline: none; padding: 2px 6px; }}
        QTreeWidget#Tree::item {{ height: 34px; border-radius: 7px; }}
        QTreeWidget#Tree::item:selected {{ background: {C_BLUE_SOFT}; color: {C_TEXT}; }}
        QTreeWidget#Tree::item:hover {{ background: #fafbfc; }}
        QHeaderView::section {{ background: {C_CARD}; border: none; border-bottom: 1px solid #f2f4f6;
                                padding: 6px 8px; color: {C_TEXT3}; font-size: 11.5px; font-weight: 500; }}

        QPlainTextEdit#Log {{ background: #14181f; color: #93a4b8; border-radius: 12px; border: none;
                              padding: 8px 12px; font-family: Consolas, "Cascadia Mono", monospace;
                              font-size: 11px; }}
        QProgressBar {{ border: none; border-radius: 4px; background: {C_LINE}; }}
        QProgressBar::chunk {{ background: {C_BLUE}; border-radius: 4px; }}

        QScrollBar:vertical {{ width: 9px; background: transparent; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: #d8dce2; border-radius: 4px; min-height: 28px; }}
        QScrollBar::handle:vertical:hover {{ background: #c3c9d2; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

        QStatusBar {{ background: transparent; color: {C_TEXT3}; border-top: 1px solid {C_LINE}; }}
        QMenu {{ background: {C_CARD}; border: 1px solid {C_LINE}; border-radius: 10px; padding: 5px; }}
        QMenu::item {{ padding: 6px 22px 6px 14px; border-radius: 6px; }}
        QMenu::item:selected {{ background: {C_BLUE_SOFT}; color: {C_BLUE}; }}
        QDialog, QMessageBox {{ background: {C_CARD}; }}
        """)

    # ---------------- 分类 / 价格 ----------------
    def _fixed_btn(self, text: str) -> QPushButton:
        b = QPushButton(text)
        b.setCheckable(True)
        b.setAutoExclusive(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return b

    def _rebuild_cat_buttons(self):
        for b, _ in self._cat_buttons:
            self.seg_lay.removeWidget(b)
            b.deleteLater()
        self._cat_buttons.clear()

        total = len(self.catalog.offers) if self.catalog else 0
        entries = [("全部", None, total)]
        if self.catalog:
            for c in CATEGORY_ORDER:
                n = self.catalog.count_by(c)
                if n:
                    entries.append((c, c, n))

        for text, cat, n in entries:
            b = self._fixed_btn(f"{text} {n}" if n else text)
            b.setChecked(self.cat_filter == cat)
            b.clicked.connect(lambda _=False, c=cat: self._set_cat(c))
            self.seg_lay.addWidget(b)
            self._cat_buttons.append((b, cat))

    def _set_cat(self, cat):
        self.cat_filter = cat
        self.price_filter = None
        self._rebuild_price_chips()
        self._rebuild()

    def _rebuild_price_chips(self):
        for b, _ in self._price_buttons:
            self.chips_lay.removeWidget(b)
            b.deleteLater()
        self._price_buttons.clear()
        if not self.catalog:
            return

        # 「全部」页要显示全站所有价格档位；分类页只显示该分类的
        prices = self.catalog.prices(self.cat_filter)
        prices = [p for p in prices if p > 0]
        # 档位太多时折叠：保留低价档 + 高价档，避免一行塞不下
        MAX_CHIPS = 12
        if len(prices) > MAX_CHIPS:
            head = prices[:MAX_CHIPS - 3]
            tail = prices[-3:]
            prices = head + tail
        b0 = self._fixed_btn("全部价格")
        b0.setChecked(self.price_filter is None)
        b0.clicked.connect(lambda: self._set_price(None))
        self.chips_lay.addWidget(b0)
        self._price_buttons.append((b0, None))

        for p in prices:
            b = self._fixed_btn(fmt_int(p))
            b.setChecked(self.price_filter == p)
            b.clicked.connect(lambda _=False, v=p: self._set_price(v))
            self.chips_lay.addWidget(b)
            self._price_buttons.append((b, p))

    def _set_price(self, price):
        self.price_filter = price
        for b, v in self._price_buttons:
            b.setChecked(v == price)
        self._rebuild()

    def _show_group_menu(self):
        m = QMenu(self)
        for mode in GROUP_MODES:
            m.addAction(mode, lambda x=mode: self._set_group(x))
        m.exec(self.cb_group.mapToGlobal(self.cb_group.rect().bottomLeft()))

    def _set_group(self, mode: str):
        self.cb_group.setText(mode)
        self._rebuild()

    # ---------------- 日志 / 诊断 ----------------
    def _log(self, msg: str):
        self.log.appendPlainText(f"[{time.strftime('%H:%M:%S')}] {msg}")
        _logfile(msg)

    def restart_ux_ui(self):
        """手动软重启客户端界面进程（LCU 卡死时用）。"""
        box = QMessageBox(self)
        box.setWindowTitle("重启客户端界面")
        box.setIcon(QMessageBox.Question)
        box.setText("要重启客户端界面吗？")
        box.setInformativeText(
            "仅重启 LeagueClientUx 界面进程，客户端会自动把它拉起来。\n\n"
            "· 不会退出登录\n"
            "· 不会关闭客户端\n"
            "· 不会影响对局\n\n"
            "界面会黑屏约 5~15 秒，属正常现象。")
        b_ok = box.addButton("重启", QMessageBox.AcceptRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not b_ok:
            return

        self.btn_restart.setEnabled(False)
        self._log("⟳ 正在重启客户端界面（不会关闭客户端）…")
        self.statusBar().showMessage("正在重启客户端界面…")

        from core.lcu import restart_ux, wait_ux_back
        if not restart_ux():
            self._log("✗ 重启失败：没找到 LeagueClientUx 进程，或权限不足")
            self.btn_restart.setEnabled(True)
            return

        if wait_ux_back(90):
            self._log("✓ 客户端界面已恢复，重新读取数据…")
            self.btn_restart.setEnabled(True)
            self.reload(force=True)
        else:
            self._log("✗ 客户端界面 90 秒内未恢复，请手动重启客户端")
            self.btn_restart.setEnabled(True)
            self.statusBar().showMessage("客户端未恢复")

    def open_logs_folder(self):
        """打开日志文件夹，方便闪退后找到 crash.log。"""
        import subprocess
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        d = os.path.join(root, "ChromaShopHelper")
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass

        crash = os.path.join(d, "crash.log")

        # 判断 crash.log 里是否真的有崩溃记录
        has_crash = False
        try:
            if os.path.isfile(crash) and os.path.getsize(crash) > 0:
                txt = open(crash, encoding="utf-8", errors="ignore").read()
                markers = ("[主线程未捕获异常]", "[子线程未捕获异常]",
                           "Fatal Python error", "BuyWorker", "OpenWorker",
                           "Current thread", "Stack overflow")
                has_crash = any(m in txt for m in markers)
        except Exception:
            pass

        # 没有就创建一个占位文件，让用户知道该发哪个
        if not os.path.isfile(crash):
            try:
                with open(crash, "w", encoding="utf-8") as f:
                    f.write("（暂无崩溃记录）\n\n"
                            "如果软件闪退过，这个文件里会有内容，"
                            "请把它发给作者 QQ 1252529672。\n")
            except Exception:
                pass

        opened = False
        try:
            os.startfile(d)          # Windows 资源管理器打开文件夹
            opened = True
        except Exception:
            try:
                subprocess.Popen(["explorer", d])
                opened = True
            except Exception:
                pass

        self._log(f"日志文件夹：{d}")
        if has_crash:
            QMessageBox.information(
                self, "发现崩溃记录",
                f"检测到崩溃日志！\n\n"
                f"请把下面这个文件发给作者（QQ 1252529672）：\n\n"
                f"{crash}")
        elif not opened:
            QMessageBox.information(
                self, "日志文件夹位置",
                f"日志文件夹：\n\n{d}\n\n"
                f"（可以把这个路径复制到文件资源管理器地址栏打开）")

    @_safe_slot("show_diag")
    def show_diag(self):
        import json as _json
        try:
            from core.lcu import diag
            info = diag()
        except Exception as e:
            info = {"error": f"{type(e).__name__}: {e}"}
        txt = _json.dumps(info, ensure_ascii=False, indent=2)

        # 附上最近日志（方便直接看出错在哪）
        tail = ""
        try:
            import os as _os
            d = _os.path.join(
                _os.environ.get("LOCALAPPDATA") or _os.path.expanduser("~"),
                "ChromaShopHelper")
            for fn in ("crash.log", "crash_history.log"):
                fp = _os.path.join(d, fn)
                if _os.path.exists(fp) and _os.path.getsize(fp) > 0:
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        lines = f.readlines()[-40:]
                    tail += f"\n\n===== {fn}（末尾 {len(lines)} 行）=====\n"
                    tail += "".join(lines)
                    break
            ap = _os.path.join(d, "app.log")
            if _os.path.exists(ap):
                with open(ap, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.readlines()[-25:]
                tail += "\n\n===== app.log（末尾 25 行）=====\n" + "".join(lines)
        except Exception:
            pass

        box = QMessageBox(self)
        box.setWindowTitle("诊断 / 日志")
        box.setIcon(QMessageBox.Information)
        box.setText("自动检测结果")
        summary = (
            f"账号：{getattr(self.sess, 'role_name', '') or '未登录'}\n"
            f"大区：{getattr(self.catalog, 'area', '-') if self.catalog else '-'}\n"
            f"商品：{len(self.catalog.offers) if self.catalog else 0} 个\n"
            f"精粹：{fmt_int(self.catalog.blue_essence) if self.catalog else 0}\n\n"
            "若 ux_processes 为空或 admin 为 false，请「以管理员身份重启」。\n"
            "点「Show Details」可看诊断 JSON 与最近日志。")
        box.setInformativeText(summary)
        box.setDetailedText(txt + tail)
        b_log = box.addButton("打开日志文件夹", QMessageBox.ActionRole)
        box.addButton("关闭", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is b_log:
            self.open_logs_folder()

    # ---------------- 加载 ----------------
    @_safe_slot("quick_refresh")
    def quick_refresh(self):
        """买完之后的**增量刷新**（后台线程，绝不阻塞界面）。

        只重查「拥有状态 + 余额」，不重建商品列表。
        """
        if not self.catalog or (not self.lcu and not self.dao):
            return
        if getattr(self, "_refresh_thread", None) is not None:
            return          # 上一次还在跑，忽略

        self._refresh_t0 = time.time()
        self._log("正在刷新拥有状态…")
        # 看门狗：超过 15 秒还在跑就提示一次，避免用户以为卡死
        self._refresh_watch = QTimer(self)
        self._refresh_watch.setInterval(15000)
        self._refresh_watch.timeout.connect(self._on_refresh_slow)
        self._refresh_watch.start()
        self._refresh_thread = QThread(self)
        self._refresh_worker = RefreshWorker(self.catalog, self.lcu, self.dao)
        self._refresh_worker.moveToThread(self._refresh_thread)
        self._refresh_thread.started.connect(self._refresh_worker.run)
        self._refresh_worker.finished.connect(self._on_refresh_done)
        self._refresh_worker.failed.connect(self._on_refresh_fail)
        self._refresh_worker.relinked.connect(self._on_relinked)
        self._refresh_thread.start()

    @_safe_slot("_on_refresh_slow")
    @Slot(object)
    def _on_relinked(self, new_lcu):
        """客户端重连成功，换掉旧的失效连接。"""
        try:
            if new_lcu is not None:
                self.lcu = new_lcu
                self._log("已重新连接游戏客户端")
        except Exception:
            pass

    def _on_refresh_slow(self):
        """刷新超时提示。"""
        dt = time.time() - getattr(self, "_refresh_t0", time.time())
        self._log(f"  刷新较慢（已 {dt:.0f}s），仍在进行，请稍候…")
        self.statusBar().showMessage(f"正在刷新（{dt:.0f}s）…")

    @_safe_slot("_on_refresh_done")
    @Slot(int)
    def _on_refresh_done(self, n):
        w = getattr(self, "_refresh_watch", None)
        if w is not None:
            w.stop()
            self._refresh_watch = None
        self._graveyard: list = []
        self._bought_ids: set = set()   # 本次会话已买到
        if self._refresh_thread:
            self._refresh_thread.quit()
            self._refresh_thread.wait(1500)
            self._refresh_thread = None
            self._retire(self._refresh_worker)
        if not self.catalog:
            return
        gone = {o.item_key for o in self.catalog.offers if o.owned}
        self.checked -= gone
        self.lbl_essence.setText(
            f"蓝色精粹 {fmt_int(self.catalog.blue_essence)}")
        self._rebuild_cat_buttons()
        self._rebuild()
        dt = time.time() - getattr(self, "_refresh_t0", time.time())
        self._log(f"✓ 刷新完成（新增 {n} 项已拥有，用时 {dt:.1f}s）")

    @_safe_slot("_on_refresh_fail")
    @Slot(str)
    def _on_refresh_fail(self, msg):
        w = getattr(self, "_refresh_watch", None)
        if w is not None:
            w.stop()
            self._refresh_watch = None
        if self._refresh_thread:
            self._refresh_thread.quit()
            self._refresh_thread.wait(1500)
            self._refresh_thread = None
            self._retire(self._refresh_worker)
        self._log(f"刷新失败：{msg.splitlines()[0]}")
        self._log("（客户端可能没响应，稍后按 F5 重试即可，不影响已买到的）")

    @_safe_slot("reload")
    def reload(self, force: bool = False):
        """刷新。已有数据时走增量刷新（快），force=True 才完整重建。"""
        if self._loading:
            # 正在加载时又来了新请求（比如启动时先 reload 了 sess=None，
            # 随后 _auto_start 拿到会话又要 reload）→ 记下来，等这次加载完重跑
            self._reload_pending = True
            self._reload_pending_force = force
            return
        # 已有数据 → 只刷拥有状态，秒出
        if self.catalog is not None and self.lcu is not None and not force:
            self.quick_refresh()
            return
        if not self.sess or not self.sess.ok:
            self._log("未登录道聚城：客户端商品照常可买，商城独家商品需登录")

        self._loading = True
        self.btn_refresh.setEnabled(False)
        self.lbl_account.setText("正在读取商城…")
        self._log("开始读取商城数据…")

        self._load_thread = QThread(self)
        self._load_worker = LoadWorker(self.sess, wait=6)
        self._load_worker.moveToThread(self._load_thread)
        self._load_thread.started.connect(self._load_worker.run)
        self._load_worker.progress.connect(self._on_load_progress)
        self._load_worker.finished.connect(self._on_load_ok)
        self._load_worker.failed.connect(self._on_load_fail)
        self._load_worker.connect_failed.connect(self._on_connect_failed)
        self._load_thread.start()

    @Slot(str)
    def _on_connect_failed(self, msg: str):
        self._loading = False
        self.btn_refresh.setEnabled(True)
        self._log("✗ " + msg.replace("\n", " "))
        self.statusBar().showMessage("客户端未连接（不影响购买）")

    @Slot(str, int, int)
    def _on_load_progress(self, stage, cur, total):
        self.statusBar().showMessage(f"{stage}  {cur}/{total}" if total else stage)

    @Slot(object, object, object)
    def _apply_bought_ids(self):
        """把本次会话已买到的商品标记为已拥有（客户端可能还没同步）。"""
        if not self.catalog or not getattr(self, "_bought_ids", None):
            return
        n = 0
        for o in self.catalog.offers:
            try:
                iid = str(getattr(o, "item_id", "") or "")
            except Exception:
                continue
            if iid and iid in self._bought_ids and not o.owned:
                o.owned = True
                n += 1
        if n:
            self._log(f"（本次已买到 {len(self._bought_ids)} 项，"
                      f"其中 {n} 项已标为已拥有）")

    def _on_load_ok(self, dao, lcu, m):
        self._loading = False
        self.btn_refresh.setEnabled(True)
        self.dao = dao
        self.lcu = lcu
        self.catalog = m
        self.item_by_id = {o.item_key: o for o in m.offers}
        self.checked.clear()
        # 本次会话已买到的，直接标成已拥有（客户端可能还没同步）
        self._apply_bought_ids()

        name = m.summoner_name or (self.sess.role_name if self.sess else "")
        lv = f"  ·  Lv.{m.summoner_level}" if m.summoner_level else ""
        self.lbl_account.setText(f"{name}{lv}" if name else "已登录")
        self.lbl_essence.setText(f"蓝色精粹 {fmt_int(m.blue_essence)}"
                                 if m.blue_essence else "蓝粹未知")

        # 默认选中第一个有商品的分类
        if self.cat_filter is None:
            for c in CATEGORY_ORDER:
                if m.count_by(c):
                    self.cat_filter = c
                    break

        self._rebuild_cat_buttons()
        self._rebuild_price_chips()
        be = len(m.be_items)
        self._log(f"✓ 共 {be} 个蓝色精粹商品" +
                  "（" + "、".join(
                      f"{c} {m.count_by(c)}" for c in CATEGORY_ORDER
                      if m.count_by(c)) + "）")
        if m.note:
            self._log("ℹ " + m.note)
        self._rebuild()

        if self._load_thread:
            self._load_thread.quit()
            self._load_thread.wait(2000)
            self._load_thread = None
            self._retire(self._load_worker)

        # 加载期间有新请求（如启动时 sess=None 的首次加载）→ 用新会话重跑
        if getattr(self, "_reload_pending", False):
            self._reload_pending = False
            f = getattr(self, "_reload_pending_force", True)
            QTimer.singleShot(50, lambda: self.reload(force=f))

    def _on_load_fail(self, msg):
        self._loading = False
        self.btn_refresh.setEnabled(True)
        self._log(f"✗ 读取失败：{msg.splitlines()[0]}")
        self.statusBar().showMessage("读取失败")
        if self._load_thread:
            self._load_thread.quit()
            self._load_thread = None

    # ---------------- 连接兜底 ----------------
    def _ask_admin(self, reason: str):
        """连不上时给提示。用「非模态」弹窗，主窗口的关闭按钮保持可用。"""
        box = QMessageBox(self)
        box.setWindowTitle("连接客户端失败")
        box.setIcon(QMessageBox.Warning)
        box.setModal(False)
        box.setText("没能连接到英雄联盟客户端")
        box.setInformativeText(
            reason + "\n\n"
            "先「重试」；不行就「以管理员身份重启」；\n"
            "也可以「手动连接」自己填端口和令牌。")
        b_retry = box.addButton("重试", QMessageBox.AcceptRole)
        b_admin = box.addButton("以管理员身份重启", QMessageBox.ActionRole)
        b_manual = box.addButton("手动连接", QMessageBox.ActionRole)
        box.addButton("关闭", QMessageBox.RejectRole)

        def on_click(btn):
            if btn is b_retry:
                box.close()
                QTimer.singleShot(50, self.reload)
            elif btn is b_admin:
                from core.lcu import relaunch_as_admin
                if relaunch_as_admin():
                    QApplication.quit()
                else:
                    QMessageBox.warning(self, "提权失败",
                                        "用户取消了 UAC，或系统拒绝提权。")
            elif btn is b_manual:
                box.close()
                self._manual_connect()

        box.buttonClicked.connect(on_click)
        self._connect_box = box          # 保持引用，避免被回收
        box.show()

    def _manual_connect(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("手动连接客户端")
        dlg.setMinimumWidth(480)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)

        tip = QLabel(
            "填入客户端本地接口的端口和令牌。\n\n"
            "获取方法：\n"
            "① 最省事：用「以管理员身份重启」本程序，自动就能读到；\n"
            "② 或者：任务管理器 → 详细信息 → 找到 LeagueClientUx.exe →\n"
            "   右键「打开文件位置」，在该目录的日志里搜索\n"
            "   --app-port= 与 --remoting-auth-token= 。")
        tip.setWordWrap(True)
        tip.setObjectName("PTitle")
        lay.addWidget(tip)

        ed_port = QLineEdit()
        ed_port.setPlaceholderText("端口 port，例如 54398")
        lay.addWidget(ed_port)
        ed_token = QLineEdit()
        ed_token.setPlaceholderText("令牌 remoting-auth-token")
        lay.addWidget(ed_token)

        bb = QDialogButtonBox()
        bb.addButton("连接", QDialogButtonBox.AcceptRole)
        bb.addButton("取消", QDialogButtonBox.RejectRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)

        if dlg.exec() != QDialog.Accepted:
            return
        port = ed_port.text().strip()
        token = ed_token.text().strip()
        if not port or not token:
            QMessageBox.warning(self, "提示", "端口和令牌都要填。")
            return
        from core.lcu import set_manual
        set_manual(port, token)
        self._log(f"使用手动连接：端口 {port}")
        self.reload(force=True)

    # ---------------- 过滤 / 建树 ----------------
    def _schedule_rebuild(self, *a):
        QTimer.singleShot(30, self._rebuild)

    def _filtered(self):
        if not self.catalog:
            return []
        kw = self.ed_search.text().strip().lower()
        only_buyable = self.chk_buyable.isChecked()
        only_unowned = self.chk_unowned.isChecked()
        out = []
        for i in self.catalog.offers:
            if not i.be_buyable:
                continue                      # 只要蓝色精粹可买的
            if self.cat_filter and i.category != self.cat_filter:
                continue
            if self.price_filter is not None and i.price != self.price_filter:
                continue
            if only_buyable and not i.purchasable:
                continue
            if only_unowned and i.owned:
                continue
            if kw and kw not in f"{i.name} {i.champion_name} {i.skin_name}".lower():
                continue
            out.append(i)
        return out

    def _group_key(self, it: Offer):
        mode = self.cb_group.text()
        if mode == "按英雄":
            return (it.category, it.group_champion)
        if mode == "按皮肤":
            return (it.category, it.group_champion, it.skin_name or "（无皮肤）")
        if mode == "按价格":
            return (f"{fmt_int(it.price)} 精粹",)
        return (it.category,)

    def _sort_key(self, key):
        order = {c: n for n, c in enumerate(CATEGORY_ORDER)}
        k0 = key[0]
        if k0 in order:
            return (0, order[k0], key[1:])
        try:
            v = int(str(k0).split()[0].replace(",", ""))
        except Exception:
            v = 0
        return (1, v, key[1:])

    @_safe_slot("_rebuild")
    def _rebuild(self):
        if not self.catalog:
            return
        # 1842 项建树，关掉重绘/信号能快好几倍
        self.tree.setUpdatesEnabled(False)
        try:
            self._rebuild_inner()
        finally:
            self.tree.setUpdatesEnabled(True)

    def _rebuild_inner(self):
        cur = set(self.checked)
        self.tree.blockSignals(True)
        self.tree.clear()
        self._build_by_id.clear()

        items = self._filtered()
        self.lbl_summary.setText(
            f"当前筛选 {len(items)} 项 / 全部 {len(self.catalog.offers)} 项")

        buckets: dict = {}
        for it in items:
            buckets.setdefault(self._group_key(it), []).append(it)

        bold = QFont()
        bold.setBold(True)

        for key in sorted(buckets, key=lambda k: self._sort_key(k)):
            group = buckets[key]
            total_price = sum(i.price for i in group)
            node = QTreeWidgetItem([" / ".join(str(k) for k in key),
                                    f"{len(group)} 项", fmt_int(total_price), ""])
            node.setFont(0, bold)
            node.setFlags(node.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            node.setCheckState(0, Qt.Unchecked)
            node.setForeground(2, QColor(C_ORANGE))
            self.tree.addTopLevelItem(node)

            for it in sorted(group, key=lambda i: (i.price, i.name)):
                who = (f"{it.champion_name} · {it.skin_name}"
                       if it.category == CAT_CHROMA else it.category)
                price_txt = fmt_int(it.price)
                leaf = QTreeWidgetItem([it.name, who, price_txt, it.status])
                leaf.setData(0, Qt.UserRole, it.item_key)
                leaf.setFlags(leaf.flags() | Qt.ItemIsUserCheckable)
                leaf.setCheckState(0, Qt.Checked if it.item_key in cur else Qt.Unchecked)
                leaf.setToolTip(0, it.name)
                leaf.setToolTip(1, who)
                if it.owned:
                    leaf.setForeground(0, QColor("#98a2b3"))
                    leaf.setForeground(3, QColor("#98a2b3"))
                elif it.purchasable:
                    leaf.setForeground(3, QColor(C_GREEN))
                else:
                    leaf.setForeground(3, QColor("#b26a00"))
                if it.colors and it.category == CAT_CHROMA:
                    leaf.setIcon(0, QIcon(make_swatch(it.colors)))
                self._build_by_id[it.item_key] = leaf
                node.addChild(leaf)

        self.tree.blockSignals(False)
        self.tree.expandAll()
        self._pending_icons.clear()
        self._thumb_requested.clear()
        self._refresh_icons()
        QTimer.singleShot(60, self._visible_thumbs)
        self._update_sel()

    def _refresh_icons(self):
        """英雄用头像作为列表图标（一次性）。"""
        if not self.catalog or not self.lcu:
            return
        for it in self.catalog.offers:
            if (it.category == CAT_CHAMPION and it.icon_path
                    and it.item_key in self._build_by_id):
                self._load_thumb(it, it.icon_path)

    def _load_thumb(self, it: Offer, path: str):
        if not path:
            return
        if path in self._pm_cache:
            w = self._build_by_id.get(it.item_key)
            if w:
                w.setIcon(0, QIcon(self._pm_cache[path]))
            return
        if it.item_key in self._thumb_requested:
            return
        self._thumb_requested.add(it.item_key)
        self._pending_icons.setdefault(path, set()).add(it.item_key)
        self._fetch_asset(path)

    def _schedule_thumbs(self, *a):
        if getattr(self, "_thumb_timer", None) is None:
            self._thumb_timer = QTimer(self)
            self._thumb_timer.setSingleShot(True)
            self._thumb_timer.setInterval(120)
            self._thumb_timer.timeout.connect(self._visible_thumbs)
        self._thumb_timer.start()

    def _visible_thumbs(self):
        """英雄行补头像即可。

        炫彩行一律用纯色块（make_swatch）——立绘是 272x304 的大图，
        角色只占中间一小部分，缩到 26px 后基本是一团透明，反而更难看。
        想看细节就点行，右侧大预览会显示炫彩立绘。
        """
        return

    def _fetch_asset(self, key: str):
        """后台线程只负责取字节，QPixmap 由主线程创建。

        key 有两种：
            · LCU 资源路径（/lol-game-data/assets/…）→ 本地取
            · 道聚城图片 URL（https://game.gtimg.cn/…）→ 网络下载
        """
        if not key:
            return
        is_url = key.startswith(("http://", "https://", "//"))
        if not is_url and not self.lcu:
            return
        if not is_url and key in self._asset_failed:
            return

        lcu = self.lcu
        outer = self

        class R(QRunnable):
            def run(self):
                data = b""
                try:
                    if is_url:
                        import requests
                        url = ("https:" + key) if key.startswith("//") else key
                        r = requests.get(
                            url, timeout=12,
                            headers={
                                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; "
                                              "Win64; x64) AppleWebKit/537.36 "
                                              "Chrome/120 Safari/537.36",
                                "Referer": "https://daoju.qq.com/",
                            })
                        if r.status_code == 200:
                            data = r.content
                    else:
                        data = lcu.asset(key)
                except Exception:
                    data = b""
                try:
                    outer.sig_asset.emit(key, data or b"")
                except RuntimeError:
                    pass

        self._pool.start(R())

    def _load_icon_async(self, it: Offer):
        self._load_thumb(it, it.icon_path)

    @_safe_slot("_on_asset")
    @Slot(str, bytes)
    def _on_asset(self, key: str, data: bytes):
        pm = QPixmap()
        if not data or not pm.loadFromData(data):
            try:
                self._asset_failed.add(key)
            except Exception:
                pass
            if key == self._cur_preview_path:
                self.lb_preview.setText("预览加载失败")
            return
        self._pm_cache[key] = pm

        # 用于列表小图标
        ids = self._pending_icons.pop(key, None)
        if ids:
            small = pm.scaled(26, 26, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._pm_cache[key + "#18"] = small
            for iid in ids:
                w = self._build_by_id.get(iid)
                if w:
                    w.setIcon(0, QIcon(small))

        # 用于右侧预览
        if key == self._cur_preview_path:
            self._show_preview_pixmap(pm)

    def _show_preview_pixmap(self, pm: QPixmap):
        box_w, box_h = self.lb_preview.width(), self.lb_preview.height()
        scaled = pm.scaled(max(1, box_w - 8), max(1, box_h - 8),
                           Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.lb_preview.setPixmap(scaled)

    # ---------------- 勾选 ----------------
    def _on_item_changed(self, item, col):
        if col != 0:
            return
        iid = item.data(0, Qt.UserRole)
        if iid is None:
            return
        if item.checkState(0) == Qt.Checked:
            self.checked.add(int(iid))
        else:
            self.checked.discard(int(iid))
        self._update_sel()

    def _update_sel(self):
        items = [self.item_by_id[i] for i in self.checked if i in self.item_by_id]
        total = sum(i.price for i in items)
        ess = self.catalog.blue_essence if self.catalog else 0
        if not ess and getattr(self, "_manual_essence", 0):
            ess = self._manual_essence
        txt = f"已选 {len(items)} 项 · 合计 {fmt_int(total)} 蓝色精粹"
        if items and ess:
            left = ess - total
            txt += (f"（余额 {fmt_int(ess)}，" +
                    (f"剩余 {fmt_int(left)}" if left >= 0
                     else f"<span style='color:{C_RED}'>缺 {fmt_int(-left)}</span>") + "）")
        self.lbl_sel.setText(txt)
        self.btn_add.setEnabled(bool(items) and not self._loading)

    @_safe_slot("_select_by_budget")
    def _select_by_budget(self):
        """按当前精粹余额自动全选（便宜的优先，尽量多买）。

        会先扣掉购物车里已占用的精粹，只选当前筛选结果里买得起的。
        """
        if not self.catalog:
            QMessageBox.information(self, "提示", "数据还没加载完，稍等一下。")
            return
        ess = self.catalog.blue_essence or 0
        if ess <= 0:
            # 客户端没连上时读不到余额 → 让用户手动填一个
            v, ok = QInputDialog.getInt(
                self, "手动输入精粹余额",
                "没读到你的蓝色精粹余额（游戏客户端可能没连上）。\n\n"
                "你可以手动输入当前精粹数量，软件会按这个数额全选：",
                0, 0, 100000000, 1000)
            if not ok or v <= 0:
                return
            ess = v
            self._manual_essence = v
            self._log(f"手动设置精粹余额：{fmt_int(v)}")

        cart_total = sum(o.price * q for o, q in self._cart_offers())
        budget = max(0, ess - cart_total)
        if budget <= 0:
            QMessageBox.information(
                self, "余额已用完",
                f"购物车已占用 {fmt_int(cart_total)} 精粹，"
                f"余额 {fmt_int(ess)} 不够再买了。")
            return

        items = [o for o in self._filtered()
                 if o.purchasable and not o.owned
                 and o.item_key not in self.cart]
        if not items:
            QMessageBox.information(
                self, "没有可买的",
                "当前筛选结果里没有可购买的商品。\n\n"
                "试试换个分类或清掉搜索条件。")
            return

        # 便宜的优先 → 同样余额买得更多
        items.sort(key=lambda o: (o.price, o.name))
        chosen, used = [], 0
        for o in items:
            if used + o.price <= budget:
                chosen.append(o)
                used += o.price

        if not chosen:
            cheapest = items[0]
            QMessageBox.information(
                self, "余额不够",
                f"剩余可用 {fmt_int(budget)} 精粹，"
                f"最便宜的也要 {fmt_int(cheapest.price)}。")
            return

        self.checked = {o.item_key for o in chosen}
        self.tree.blockSignals(True)
        for iid, w in self._build_by_id.items():
            w.setCheckState(0, Qt.Checked if iid in self.checked else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update_sel()
        self._log(
            f"按余额全选：勾选 {len(chosen)} 项，合计 {fmt_int(used)} 精粹"
            f"（可用 {fmt_int(budget)}，剩余 {fmt_int(budget - used)}）")

    def _select_all(self, mode: str):
        if not self.catalog:
            return
        if mode == "none":
            self.checked.clear()
        elif mode == "buyable":
            self.checked = {i.item_key for i in self.catalog.offers if i.purchasable}
        elif mode == "filtered":
            self.checked = {i.item_key for i in self._filtered() if i.purchasable}
        self.tree.blockSignals(True)
        for iid, w in self._build_by_id.items():
            w.setCheckState(0, Qt.Checked if iid in self.checked else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._update_sel()

    # ---------------- 右键 ----------------
    def _tree_menu(self, pos):
        if not self.catalog:
            return
        node = self.tree.itemAt(pos)
        m = QMenu(self)
        m.addAction("全选可购买", lambda: self._select_all("buyable"))
        m.addAction("全选当前筛选", lambda: self._select_all("filtered"))
        m.addAction("清空选择", lambda: self._select_all("none"))
        m.addSeparator()
        if node is not None:
            parent = node.parent() or node

            def pick():
                ids = [int(parent.child(k).data(0, Qt.UserRole))
                       for k in range(parent.childCount())
                       if parent.child(k).data(0, Qt.UserRole) is not None]
                self.checked |= set(ids)
                self.tree.blockSignals(True)
                for iid in ids:
                    w = self._build_by_id.get(iid)
                    if w:
                        w.setCheckState(0, Qt.Checked)
                self.tree.blockSignals(False)
                self._update_sel()

            def invert():
                for k in range(parent.childCount()):
                    ch = parent.child(k)
                    if ch.data(0, Qt.UserRole) is None:
                        continue
                    ch.setCheckState(0, Qt.Unchecked if ch.checkState(0) == Qt.Checked
                                     else Qt.Checked)

            m.addAction("勾选整个分组", pick)
            m.addAction("反选整个分组", invert)
            m.addSeparator()
            m.addAction("展开全部", self.tree.expandAll)
            m.addAction("收起全部", self.tree.collapseAll)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ---------------- 预览 ----------------
    @_safe_slot("_on_select")
    def _on_select(self):
        nodes = self.tree.selectedItems()
        if not nodes:
            return
        node = nodes[0]
        iid = node.data(0, Qt.UserRole)
        if iid is None:
            self.lb_ptitle.setText(f"<b>{node.text(0)}</b><br>{node.text(1)}")
            return
        it = self.item_by_id.get(int(iid))
        if not it:
            return

        rows = [f"<b style='font-size:13px'>{it.name}</b>"]
        rows.append(f"价格：<b style='color:{C_ORANGE}'>{fmt_int(it.price)}</b> 蓝色精粹")
        if it.champion_name:
            rows.append(f"英雄：{it.champion_name}")
        if it.skin_name:
            rows.append(f"皮肤：{it.skin_name}")
        rows.append(f"分类：{it.category}")
        rows.append(f"状态：{it.status}")
        if it.colors:
            rows.append("配色：" + "".join(
                f"<span style='color:{c}'>&#9632;</span>" for c in it.colors))
        self.lb_ptitle.setText("<br>".join(rows))

        path = it.preview_path or it.splash_path
        if path:
            self._show_preview(path, it.colors)
        elif it.colors:
            self._cur_preview_path = ""
            self.lb_preview.setPixmap(make_swatch(it.colors, 150))
        else:
            self._cur_preview_path = ""
            self.lb_preview.setText("暂无预览")

    def _show_preview(self, path: str, colors=()):
        self._cur_preview_path = path
        cached = self._pm_cache.get(path)
        if cached:
            self._show_preview_pixmap(cached)
            return
        if colors:
            self.lb_preview.setPixmap(make_swatch(colors, 150))
        self.lb_preview.setText("加载中…")
        self._fetch_asset(path)

    # ---------------- 购买 ----------------
    # ---------------- 购物车 ----------------
    @_safe_slot("add_to_cart")
    def add_to_cart(self):
        """把勾选的商品放进购物车。"""
        if not self.catalog:
            QMessageBox.information(self, "提示", "数据还没加载完，稍等一下。")
            return
        if self._loading:
            QMessageBox.information(self, "提示", "正在读取数据，稍等一下。")
            return
        offers = [self.item_by_id[i] for i in self.checked if i in self.item_by_id]
        if not offers:
            QMessageBox.information(
                self, "还没选商品",
                "请先在列表里勾选要加购物车的商品。\n\n"
                "也可以点「全选可购买」或「全选当前筛选」。")
            return

        added = 0
        for o in offers:
            if not o.purchasable:
                continue
            if o.item_key in self.cart:
                continue
            self.cart[o.item_key] = 1
            added += 1

        # 加完清空列表勾选，方便继续挑别的分类
        self.checked.clear()
        self._rebuild()
        self._update_cart_btn()

        skip = len(offers) - added
        msg = f"已加入购物车 {added} 项"
        if skip:
            msg += f"（{skip} 项已在车里或不可买，跳过）"
        self._log(msg)
        self.statusBar().showMessage(msg, 4000)

    def _cart_offers(self):
        """购物车里的 [(offer, qty), ...]"""
        out = []
        for key, qty in self.cart.items():
            o = self.item_by_id.get(key)
            if o is not None:
                out.append((o, qty))
        out.sort(key=lambda x: x[0].price)
        return out

    @_safe_slot("_update_cart_btn")
    def _retire(self, obj):
        """把 worker 收进停尸房，避免在主线程析构子线程的对象。

        Qt 规定：不能在 A 线程 delete 属于 B 线程的 QObject。
        置 None 会触发析构 → 未定义行为 → 闪退。
        这里改成长期持有（内存代价可忽略）。
        """
        if obj is None:
            return
        try:
            g = getattr(self, "_graveyard", None)
            if g is None:
                g = []
                self._graveyard = g
            g.append(obj)
        except Exception:
            pass

    def _update_cart_btn(self):
        n = len(self.cart)
        self.btn_cart.setText(f"购物车 ({n})" if n else "购物车")
        total = sum(o.price * q for o, q in self._cart_offers())
        if n:
            self.btn_cart.setToolTip(
                f"购物车 {n} 种，合计 {fmt_int(total)} 蓝色精粹\n点击查看/修改")
        else:
            self.btn_cart.setToolTip("购物车是空的")

    @_safe_slot("open_cart")
    def open_cart(self):
        """打开购物车面板（可增删改数量、结算）。"""
        items = self._cart_offers()
        if not items:
            QMessageBox.information(
                self, "购物车是空的",
                "先在列表里勾选商品，点「加入购物车」。")
            return
        ess = self.catalog.blue_essence if self.catalog else 0
        dlg = CartDialog(items, ess, self)
        accepted = dlg.exec() == QDialog.Accepted
        final = dlg.result_items()

        # 无论结算还是关闭，都把改动同步回来
        self.cart = {o.item_key: q for o, q in final}
        self._update_cart_btn()

        if not accepted or not final:
            return

        # 道聚城独家商品需要登录
        need_login = [o for o, _ in final if getattr(o, "source", "") == "daoju"]
        if need_login and (not self.dao or not self.sess or not self.sess.ok):
            box = QMessageBox(self)
            box.setWindowTitle("需要登录")
            box.setIcon(QMessageBox.Information)
            box.setText(f"购物车里有 {len(need_login)} 个商品需要登录道聚城")
            box.setInformativeText(
                "（神秘Q版图标、图标、守卫、头衔等是商城独家商品）\n\n"
                "要先登录，还是只结算客户端商品？")
            b_login = box.addButton("去登录", QMessageBox.AcceptRole)
            b_drop = box.addButton("只结算客户端商品", QMessageBox.ActionRole)
            box.addButton("取消", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is b_login:
                self.do_login()
                return
            if clicked is b_drop:
                final = [(o, q) for o, q in final
                         if getattr(o, "source", "") != "daoju"]
                if not final:
                    return
            else:
                return

        self._start_buy(final)

    @_safe_slot("_start_buy")
    def _start_buy(self, items):
        """真正下单。items = [(offer, qty), ...]"""
        total = sum(o.price * q for o, q in items)
        n = sum(q for _, q in items)
        if QMessageBox.question(
                self, "确认结算",
                f"即将花费 {fmt_int(total)} 蓝色精粹，"
                f"购买 {len(items)} 种共 {n} 件。\n\n确定吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return

        offers = []
        for o, q in items:
            try:
                o.cart_qty = int(q)
            except Exception:
                pass
            offers.append(o)

        self.pbar.setVisible(True)
        self.pbar.setMaximum(len(offers))
        self.pbar.setValue(0)
        self.btn_add.setEnabled(False)
        self.btn_cart.setEnabled(False)
        self._log(f"开始购买：{len(offers)} 种共 {n} 件，合计 {fmt_int(total)} 蓝色精粹")
        try:
            import psutil
            p = psutil.Process()
            self._log(f"  [诊断] 购买前内存 {p.memory_info().rss/1024/1024:.0f} MB")
        except Exception:
            pass
        for i, (o, q) in enumerate(items[:50], 1):
            self._log(f"  {i}. {getattr(o,'name','?')} x{q} "
                      f"({getattr(o,'price',0)} x{q} = "
                      f"{getattr(o,'price',0)*q}) "
                      f"[{getattr(o,'source_label','')}]")

        self._buy_thread = QThread(self)
        self._buy_worker = BuyWorker(self.dao, offers, False, 0.8, 1, self.lcu)
        self._buy_worker.moveToThread(self._buy_thread)
        self._buy_thread.started.connect(self._buy_worker.run)
        self._buy_worker.progress.connect(self._on_buy_progress)
        self._buy_worker.notice.connect(lambda m: self._log("⚠ " + m))
        self._buy_worker.finished.connect(self._on_buy_done)
        self._buy_thread.start()


    def _on_buy_progress(self, idx, total, res: BuyResult):
        self.pbar.setValue(idx)
        name = getattr(res.offer, "name", "?")
        price = getattr(res.offer, "price", 0)
        qty = getattr(res.offer, "cart_qty", 1)
        src = getattr(res.offer, "source_label", "")
        self._log(
            f"{'OK' if res.ok else 'X'} [{idx}/{total}] {name} "
            f"({price}x{qty}{'/'+src if src else ''}) — {res.message}")
        # 每 5 笔记录一次内存，方便判断是不是内存爆掉
        if idx % 5 == 0:
            try:
                import psutil
                p = psutil.Process()
                mem = p.memory_info().rss / 1024 / 1024
                thr = p.num_threads()
                self._log(f"  [诊断] 内存 {mem:.0f} MB, 线程 {thr}")
            except Exception:
                pass

    @Slot(object)
    def _on_buy_done(self, results):
        ok = sum(1 for r in results if r.ok and not r.skipped)
        skip = sum(1 for r in results if r.skipped)
        fail = sum(1 for r in results if not r.ok)
        self._log(f"完成：成功 {ok}，跳过 {skip}，失败 {fail}")

        # 已买到/已拥有的从购物车移除
        bought_keys = set()
        for r in results:
            if (r.ok or r.skipped) and r.offer is not None:
                bought_keys.add(getattr(r.offer, "item_key", None))
                # 记住 item_id，防止刷新后又被当成未拥有
                try:
                    iid = str(getattr(r.offer, "item_id", "") or "")
                    if iid:
                        self._bought_ids.add(iid)
                except Exception:
                    pass
        if bought_keys:
            for k in list(self.cart.keys()):
                if k in bought_keys:
                    self.cart.pop(k, None)
            self._update_cart_btn()

        # 买了盲盒（神秘Q版图标/宝箱类）→ 提示去开箱
        bought_chest = False
        for r in results:
            if r.ok and not r.skipped and r.offer is not None:
                cat = getattr(r.offer, "category", "")
                if cat == CAT_LOOT or "神秘Q版" in getattr(r.offer, "name", ""):
                    bought_chest = True
                    break
        if bought_chest:
            self._log("提示：盲盒已买好，记得点「开箱」才能拿到图标！")
            box = QMessageBox(self)
            box.setWindowTitle("买好了，还要开箱")
            box.setIcon(QMessageBox.Information)
            box.setText("盲盒购买成功")
            box.setInformativeText(
                "神秘Q版图标买到后是「宝箱」，要开启才会随机变成图标。\n\n"
                "现在就去开箱吗？")
            b_now = box.addButton("立即开箱", QMessageBox.AcceptRole)
            box.addButton("稍后", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_now:
                self.do_open_chests()
        self.pbar.setVisible(False)
        self.btn_add.setEnabled(True)
        self.btn_cart.setEnabled(True)
        if self._buy_thread:
            self._buy_thread.quit()
            self._buy_thread.wait(2000)
            self._buy_thread = None
        if ok:
            # 延迟到事件循环下一轮再刷新，避免在槽函数里重入
            QTimer.singleShot(0, self.quick_refresh)
            QMessageBox.information(self, "完成", f"成功购买 {ok} 项。\n已刷新拥有状态。")
        else:
            self._rebuild()

    # ---------------- 杂项 ----------------
    def showEvent(self, e):
        super().showEvent(e)
        try:
            import ctypes
            hwnd = int(self.winId())
            dwm = ctypes.windll.dwmapi
            zero = ctypes.c_int(0)
            dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(zero), 4)
            col = ctypes.c_int(0x00F5F3F2)
            dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(col), 4)
            col2 = ctypes.c_int(0x00101010)
            dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(col2), 4)
        except Exception:
            pass

    # ---------------- 开箱 ----------------
    @_safe_slot("do_open_chests")
    def do_open_chests(self):
        """一键开启战利品里所有宝箱。"""
        if not self.lcu:
            QMessageBox.information(self, "提示", "需要先连接游戏客户端才能开箱。")
            return
        if getattr(self, "_open_thread", None) is not None:
            return

        self.statusBar().showMessage("正在读取战利品…")
        QApplication.processEvents()
        try:
            chests = loot_mod.list_chests(self.lcu)
        except Exception as e:
            self._log(f"✗ 读取战利品失败：{e}")
            self.statusBar().showMessage("读取战利品失败")
            return
        self.statusBar().clearMessage()

        if not chests:
            QMessageBox.information(
                self, "没有可开启的宝箱",
                "战利品里没有可开启的宝箱。\n\n"
                "神秘Q版图标买完后会进入战利品，需要在这里开启才能拿到图标。")
            return

        total_items = sum(c.count for c in chests)
        box = QMessageBox(self)
        box.setWindowTitle("确认开箱")
        box.setIcon(QMessageBox.Question)
        box.setText(f"找到 {len(chests)} 种宝箱，共 {total_items} 个")
        box.setInformativeText(
            "\n".join(f"{c.name}  x{c.count}" for c in chests[:8]) +
            ("\n…" if len(chests) > 8 else "") +
            "\n\n全部开启后会随机得到图标/皮肤等奖励。")
        b_ok = box.addButton("全部开启", QMessageBox.AcceptRole)
        box.addButton("取消", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not b_ok:
            return

        self.btn_open.setEnabled(False)
        self.pbar.setVisible(True)
        self.pbar.setMaximum(len(chests))
        self.pbar.setValue(0)
        self._log(f"开始开箱：{len(chests)} 种，共 {total_items} 个")

        self._open_thread = QThread(self)
        self._open_worker = OpenWorker(self.lcu)
        self._open_worker.moveToThread(self._open_thread)
        self._open_thread.started.connect(self._open_worker.run)
        self._open_worker.progress.connect(self._on_open_progress)
        self._open_worker.finished.connect(self._on_open_done)
        self._open_thread.start()

    @Slot(int, int, object)
    def _on_open_progress(self, idx, total, res):
        self.pbar.setValue(idx)
        flag = "OK" if res.ok else "X"
        name = res.chest.name if res.chest else ""
        self._log(f"{flag} [{idx}/{total}] {name} — {res.message}")

    @Slot(object)
    def _on_open_done(self, results):
        if self._open_thread:
            self._open_thread.quit()
            self._open_thread.wait(1500)
            self._open_thread = None
            self._retire(self._open_worker)
        self.btn_open.setEnabled(True)
        self.pbar.setVisible(False)
        ok = sum(1 for r in results if r.ok)
        got = sum(len(r.got) for r in results)
        self._log(f"开箱完成：{ok} 个成功，共开出 {got} 个奖励")
        try:
            self.quick_refresh()
        except Exception:
            pass

    # ---------------- 登录 ----------------
    @_safe_slot("do_login")
    def do_login(self):
        """打开**内嵌浏览器**登录道聚城。

        浏览器直接嵌在对话框里（SetParent 方案），扫码即完成，
        不弹独立窗口、不跳系统默认浏览器、不用复制 Cookie。
        """
        self.btn_login.setEnabled(False)
        self._log("正在打开内置登录窗口…")
        self.statusBar().showMessage("等待扫码登录…")
        QApplication.processEvents()
        try:
            dlg = LoginDialog(self, timeout=300)
            accepted = dlg.exec() == QDialog.Accepted
            sess = dlg.session
        except Exception as e:
            self._log(f"✗ 登录窗口异常：{type(e).__name__}: {e}")
            self.btn_login.setEnabled(True)
            return
        finally:
            self.btn_login.setEnabled(True)

        if not accepted or not sess:
            self._log("✗ 登录取消或超时")
            self.statusBar().showMessage("未登录")
            return

        # 直接复用已有的成功回调（它会保存 session 并刷新数据）
        self._on_login_done(sess)

    @Slot(object)
    def _on_login_done(self, sess):
        if self._login_thread:
            self._login_thread.quit()
            self._login_thread.wait(1500)
            self._login_thread = None
            self._retire(self._login_worker)
        self.btn_login.setEnabled(True)

        if not sess:
            self._log("✗ 登录超时或取消")
            self.statusBar().showMessage("未登录")
            self.lbl_account.setText("未登录")
            return

        self.sess = sess
        try:
            login_mod.save_session(sess, login_mod.default_session_path())
        except Exception:
            pass

        who = sess.role_name or (sess.uin[:12] if sess.uin else "已登录")
        area = f"（{sess.server_name}）" if sess.server_name else ""
        warn = ("" if sess.role_id else
                "  [道聚城未绑定角色：英雄/星碑/有原皮炫彩自动走客户端；"
                "无原皮炫彩请点「登录」]")
        self._log(f"✓ 登录成功：{who}{area}{warn}")
        self.reload(force=True)

    def _need_login(self):
        self.lbl_account.setText("未登录")
        self.statusBar().showMessage("请先登录")
        self._log("需要先登录道聚城才能读取商品")
        self.do_login()

    def _auto_start(self):
        """启动时：读本地会话，有效就直接加载，否则弹登录。"""
        self._log("检查本地登录状态…")
        path = login_mod.default_session_path()
        sess = login_mod.load_session(path)
        if sess and sess.ok:
            self.sess = sess
            self._log(f"使用上次登录：{sess.role_name or sess.uin[:12]}")
        else:
            self.sess = None
            self._log("未登录道聚城：先加载客户端商品")
        self.reload(force=True)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_F5:
            self.reload()
        elif e.key() == Qt.Key_F and e.modifiers() & Qt.ControlModifier:
            self.ed_search.setFocus()
            self.ed_search.selectAll()
        else:
            super().keyPressEvent(e)


def _find_guide() -> str:
    """找使用说明.txt（打包后在 exe 同目录）。"""
    import sys as _sys
    cands = []
    try:
        if getattr(_sys, "frozen", False):
            base = os.path.dirname(os.path.abspath(_sys.executable))
            cands.append(os.path.join(base, "使用说明.txt"))
        else:
            here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            cands.append(os.path.join(here, "使用说明.txt"))
    except Exception:
        pass
    try:
        meipass = getattr(_sys, "_MEIPASS", "")
        if meipass:
            cands.append(os.path.join(meipass, "使用说明.txt"))
    except Exception:
        pass
    # 兜底：当前工作目录
    try:
        cands.append(os.path.join(os.getcwd(), "使用说明.txt"))
    except Exception:
        pass
    for p in cands:
        try:
            if os.path.isfile(p):
                return p
        except Exception:
            continue
    return ""


def _open_guide(parent):
    """用系统默认程序打开使用说明。"""
    p = _find_guide()
    try:
        if p:
            os.startfile(p)          # Windows 默认程序打开
            return True
    except Exception:
        pass
    # 打开失败 → 手动找
    try:
        QMessageBox.information(
            parent, "使用说明",
            "没找到「使用说明.txt」。\n\n"
            "它应该和 exe 放在同一个文件夹里。\n"
            "如果解压时漏了，请重新解压整个压缩包。")
    except Exception:
        pass
    return False


def _show_about(parent):
    """启动时的作者/反馈声明弹窗。点「确定」自动打开使用说明。"""
    box = QMessageBox(parent)
    box.setWindowTitle("使用前请先阅读使用说明")
    box.setIcon(QMessageBox.Warning)
    box.setText(
        f"本工具作者：{AUTHOR}\n"
        f"BUG反馈请联系QQ：{FEEDBACK_QQ}\n"
        "本软件免费，请勿用于商业用途")
    box.setInformativeText(
        "★ 点「确定」会自动打开《使用说明.txt》，建议先看一遍。\n"
        "（里面写了怎么登录、怎么绑定角色、买不了怎么办）")
    box.setStandardButtons(QMessageBox.Ok)
    btn = box.button(QMessageBox.Ok)
    if btn is not None:
        btn.setText("确定（打开使用说明）")
    box.setModal(False)
    parent._about_box = box          # 保住引用，防止被回收

    # 点确定 → 打开使用说明
    try:
        btn.clicked.connect(lambda: _open_guide(parent))
    except Exception:
        pass

    box.show()


class SafeApplication(QApplication):
    """把界面事件里的所有异常都兜住，避免进程直接消失。"""

    def notify(self, receiver, event):
        try:
            return super().notify(receiver, event)
        except BaseException as e:
            try:
                _write_crash("Qt.notify", e)
            except Exception:
                pass
            return False


def main():
    app = SafeApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    w = MainWindow()
    w.show()
    _show_about(w)
    QTimer.singleShot(300, w._auto_start)
    sys.exit(app.exec())
