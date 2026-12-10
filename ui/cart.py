"""
购物车面板

设计目标：
    替代原来那个「只能看不能改」的确认框。
    用户加进来的东西都在这一个页面里，可以：
        · 改数量
        · 单个删除
        · 清空
        · 直接结算

    这样就不用「想取消某个还要回去列表里找」了。
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QMenu, QMessageBox,
                               QPushButton, QSpinBox, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

C_BG = "#f2f3f5"
C_CARD = "#ffffff"
C_LINE = "#ebedf0"
C_TEXT = "#0d1117"
C_TEXT2 = "#8a919f"
C_BLUE = "#3482ff"
C_ORANGE = "#ff6900"
C_GREEN = "#12b76a"
C_RED = "#f04438"


def fmt_int(n: int) -> str:
    return f"{n:,}"


class CartDialog(QDialog):
    """购物车。返回 Accepted 表示用户点了「结算」。"""

    def __init__(self, cart_items: list, essence: int, parent=None):
        """cart_items: [(offer, qty), ...]"""
        super().__init__(parent)
        self.setWindowTitle("购物车")
        self.setMinimumSize(760, 560)
        self.setStyleSheet(f"""
            QDialog {{ background: {C_BG}; }}
            QLabel {{ color: {C_TEXT}; }}
        """)

        self.essence = essence
        self._rows: list[tuple[object, QSpinBox, QTreeWidgetItem]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        # ---- 标题 ----
        head = QHBoxLayout()
        title = QLabel("购物车")
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        title.setFont(f)
        head.addWidget(title)
        head.addSpacing(10)
        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet(f"color:{C_TEXT2};font-size:13px;")
        head.addWidget(self.lbl_count)
        head.addStretch(1)
        root.addLayout(head)

        # ---- 表格 ----
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:{C_CARD};border:1px solid {C_LINE};"
            f"border-radius:12px; }}")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(10, 10, 10, 10)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(6)
        self.tree.setHeaderLabels(["名称", "分类", "单价", "数量", "小计", ""] )
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.setStyleSheet(f"""
            QTreeWidget {{
                border: none; background: transparent;
                font-size: 13px;
                outline: 0;
            }}
            QTreeWidget::item {{ height: 42px; }}
            QHeaderView::section {{
                background: transparent; border: none;
                border-bottom: 1px solid {C_LINE};
                color: {C_TEXT2}; font-size: 12.5px;
                padding: 6px 4px;
            }}
        """)
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.Fixed)
        hdr.setSectionResizeMode(3, QHeaderView.Fixed)
        hdr.setSectionResizeMode(4, QHeaderView.Fixed)
        self.tree.setColumnWidth(1, 100)
        self.tree.setColumnWidth(2, 90)
        self.tree.setColumnWidth(3, 110)
        self.tree.setColumnWidth(4, 100)
        self.tree.setColumnWidth(5, 66)
        hdr.setSectionResizeMode(5, QHeaderView.Fixed)
        cl.addWidget(self.tree)
        root.addWidget(card, 1)

        # ---- 落底信息 ----
        info = QFrame()
        info.setStyleSheet(
            f"QFrame {{ background:{C_CARD};border:1px solid {C_LINE};"
            f"border-radius:12px; }}")
        il = QHBoxLayout(info)
        il.setContentsMargins(16, 12, 16, 12)
        il.setSpacing(16)

        self.lbl_total = QLabel("")
        self.lbl_total.setStyleSheet("font-size:14px;")
        il.addWidget(self.lbl_total)
        il.addStretch(1)

        self.lbl_ess = QLabel("")
        self.lbl_ess.setStyleSheet(f"color:{C_TEXT2};font-size:13px;")
        il.addWidget(self.lbl_ess)

        self.lbl_left = QLabel("")
        self.lbl_left.setStyleSheet("font-size:13.5px;font-weight:600;")
        il.addWidget(self.lbl_left)
        root.addWidget(info)

        # ---- 按钮 ----
        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.btn_clear = QPushButton("清空购物车")
        self.btn_clear.clicked.connect(self._clear)
        btns.addWidget(self.btn_clear)

        btns.addStretch(1)

        self.btn_continue = QPushButton("继续挑选")
        self.btn_continue.clicked.connect(self.reject)
        btns.addWidget(self.btn_continue)

        self.btn_checkout = QPushButton("结算")
        self.btn_checkout.setObjectName("Primary")
        self.btn_checkout.setStyleSheet(f"""
            QPushButton#Primary {{
                background: {C_BLUE}; color: white; border: none;
                border-radius: 8px; padding: 9px 30px;
                font-size: 14px; font-weight: 600;
            }}
            QPushButton#Primary:hover {{ background: #2a72e8; }}
            QPushButton#Primary:disabled {{
                background: #c8cdd6; color: #fff;
            }}
        """)
        self.btn_checkout.clicked.connect(self._checkout)
        btns.addWidget(self.btn_checkout)
        root.addLayout(btns)

        self._fill(cart_items)

    # ------------------------------------------------ 构建
    def _fill(self, cart_items):
        self.tree.clear()
        self._rows.clear()
        bold = QFont()
        bold.setBold(True)

        for offer, qty in cart_items:
            node = QTreeWidgetItem(self.tree)
            node.setText(0, offer.name)
            node.setText(1, offer.category)
            node.setText(2, fmt_int(offer.price))

            # 数量 spin（单次限购 1 的商品不给调）
            spin = QSpinBox()
            spin.setRange(1, max(1, offer.buy_limit or 20))
            spin.setValue(max(1, min(qty, spin.maximum())))
            spin.setFixedWidth(78)
            spin.setStyleSheet(
                f"QSpinBox {{ border:1px solid {C_LINE};border-radius:6px;"
                f"padding:3px 6px;font-size:12.5px; }}")
            spin.valueChanged.connect(
                lambda v, o=offer, it=node: self._on_qty(o, v, it))
            self.tree.setItemWidget(node, 3, self._wrap(spin))

            node.setFont(4, bold)

            btn = QPushButton("移除")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ border:none;background:transparent;"
                f"color:{C_TEXT2};font-size:12px; }}"
                f"QPushButton:hover {{ color:{C_RED};text-decoration:underline; }}")
            btn.clicked.connect(lambda _=False, n=node: self._remove_row(n))
            self.tree.setItemWidget(node, 5, self._wrap(btn, 2))

            self._rows.append((offer, spin, node))

        self._refresh_totals()

    def _wrap(self, w: QWidget, margin: int = 6) -> QWidget:
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(margin, 0, margin, 0)
        lay.addWidget(w)
        return box

    def _context_menu(self, pos):
        """右键菜单：移除此项 / 清空。"""
        node = self.tree.itemAt(pos)
        menu = QMenu(self)
        if node is not None:
            a_del = menu.addAction("移除此项")
            a_del.triggered.connect(lambda: self._remove_row(node))
            menu.addSeparator()
        a_clear = menu.addAction("清空购物车")
        a_clear.triggered.connect(self._clear)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def keyPressEvent(self, e):
        """Delete 键删除选中行。"""
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            node = self.tree.currentItem()
            if node is not None:
                self._remove_row(node)
                return
        super().keyPressEvent(e)

    def _remove_row(self, node):
        """单独删除一行。"""
        idx = self.tree.indexOfTopLevelItem(node)
        if idx < 0:
            return
        self.tree.takeTopLevelItem(idx)
        self._rows = [r for r in self._rows if r[2] is not node]
        self._refresh_totals()

    # ------------------------------------------------ 交互
    def _on_qty(self, offer, v, node):
        node.setText(4, fmt_int(offer.price * v))
        self._refresh_totals()

    def _clear(self):
        if not self._rows:
            return
        if QMessageBox.question(
                self, "清空购物车", "确定要清空购物车里的所有商品吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        self.tree.clear()
        self._rows.clear()
        self._refresh_totals()

    def _refresh_totals(self):
        total = 0
        n = 0
        limit_note = []
        for offer, spin, node in self._rows:
            q = spin.value()
            sub = offer.price * q
            node.setText(4, fmt_int(sub))
            total += sub
            n += q
            if offer.buy_limit == 1 and q > 1:
                limit_note.append(offer.name)

        self.lbl_count.setText(f"{len(self._rows)} 种 · 共 {n} 件")
        self.lbl_total.setText(f"合计 <b style='color:{C_ORANGE};"
                               f"font-size:18px'>{fmt_int(total)}</b> 蓝色精粹")
        self.lbl_ess.setText(f"余额 {fmt_int(self.essence)}")

        left = self.essence - total
        if left >= 0:
            self.lbl_left.setText(f"剩余 {fmt_int(left)}")
            self.lbl_left.setStyleSheet(
                f"color:{C_GREEN};font-size:13.5px;font-weight:600;")
        else:
            self.lbl_left.setText(f"缺 {fmt_int(-left)}")
            self.lbl_left.setStyleSheet(
                f"color:{C_RED};font-size:13.5px;font-weight:600;")

        has = bool(self._rows)
        self.btn_checkout.setEnabled(has)
        self.btn_clear.setEnabled(has)

    def _checkout(self):
        if not self._rows:
            return
        total = sum(o.price * s.value() for o, s, _ in self._rows)
        if total > self.essence:
            QMessageBox.warning(
                self, "余额不足",
                f"合计需要 {fmt_int(total)} 蓝色精粹，"
                f"当前只有 {fmt_int(self.essence)}。\n\n"
                "请减少商品或数量后再结算。")
            return
        self.accept()

    # ------------------------------------------------ 结果
    def result_items(self) -> list[tuple]:
        """返回 [(offer, qty), ...]"""
        return [(o, s.value()) for o, s, _ in self._rows]
