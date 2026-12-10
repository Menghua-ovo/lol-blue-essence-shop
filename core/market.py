"""
双通道市场：道聚城为主（购买 + 独家商品），LCU 为辅（图片 / 名称 / 拥有状态）

为什么这么设计：
    道聚城（腾讯商城）能拿到 LCU 商店目录里根本没有的商品
    —— 神秘Q版图标、图标、守卫、头衔等，而且购买走 Web 接口，
       **不会出现 LCU 买 8 个就僵死的问题**。
    LCU 只做只读辅助：英雄中文名、皮肤原画、图标、精粹余额。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .daoju import DaoJu, Goods
from .lcu import ClientNotFound, LCU

CAT_CHROMA = "炫彩"
CAT_CHAMPION = "英雄"
CAT_ICON = "图标"
CAT_LOOT = "神秘Q版图标"
CAT_STATSTONE = "永恒星碑"
CAT_OTHER = "其他"

CATEGORY_ORDER = [CAT_ICON, CAT_LOOT, CAT_CHROMA, CAT_CHAMPION,
                  CAT_STATSTONE, CAT_OTHER]


@dataclass
class Offer:
    """一个可购买条目

    source 决定走哪条购买通道：
        "daoju" → 道聚城 Web 接口（不卡死，能买神秘Q版图标等独家商品）
        "lcu"   → 客户端 LCU 接口（2000 精粹的普通炫彩只能这样买）
    """
    goods: Optional[Goods] = None
    lcu_item: object = None          # LCU catalog 的原始 Item
    source: str = "daoju"
    name: str = ""
    price: int = 0
    category: str = CAT_OTHER
    champion_name: str = ""
    skin_name: str = ""
    pic: str = ""
    item_id: str = ""
    buy_limit: int = 0
    owned: Optional[bool] = None
    note: str = ""
    colors: tuple[str, ...] = ()

    @property
    def goods_id(self) -> int:
        if self.goods:
            return self.goods.goods_id
        if self.lcu_item is not None:
            return int(getattr(self.lcu_item, "item_id", 0) or 0)
        return 0

    @property
    def action_id(self) -> int:
        return self.goods.action_id if self.goods else 0

    @property
    def item_key(self) -> int:
        # 用 (source, id) 组合避免两条通道 id 撞车
        return hash((self.source, self.goods_id)) & 0x7FFFFFFF

    # ---- 兼容旧 UI 的字段名 ----
    @property
    def preview_path(self) -> str:
        return self.pic

    @property
    def icon_path(self) -> str:
        return self.pic

    @property
    def be_buyable(self) -> bool:
        if self.price <= 0:
            return False
        if self.source == "lcu":
            return self.lcu_item is not None
        return bool(self.goods) and self.goods.action_id > 0

    @property
    def source_label(self) -> str:
        return "商城" if self.source == "daoju" else "客户端"

    @property
    def purchasable(self) -> bool:
        """能否购买。实测：炫彩没有原皮/英雄也能买，服务端只校验余额。"""
        return self.be_buyable and not self.owned

    @property
    def lack_hint(self) -> str:
        """前置条件提示（不影响购买）。"""
        if self.category != CAT_CHROMA:
            return ""
        it = self.lcu_item
        if it is None:
            return ""
        if getattr(it, "champion_owned", None) is False:
            return "缺英雄"
        if getattr(it, "skin_owned", None) is False:
            return "缺原皮"
        return ""

    @property
    def status(self) -> str:
        if self.owned:
            return "已拥有"
        if self.note:
            return self.note
        if not self.be_buyable:
            return "不可购买"
        h = self.lack_hint
        base = "可购买 · 限购1" if self.buy_limit == 1 else "可购买"
        return f"{base} · {h}" if h else base

    @property
    def group_champion(self) -> str:
        return self.champion_name or "未归类"


def classify(g: Goods) -> str:
    n = g.name or ""
    cid = g.category_id
    if "神秘Q版" in n:
        return CAT_LOOT
    if "图标" in n:
        return CAT_ICON
    if "星碑" in n:
        return CAT_STATSTONE
    if cid == "1":
        return CAT_CHAMPION
    if cid == "4":
        return CAT_LOOT
    if cid == "2":
        # 皮肤类里区分炫彩
        if any(k in n for k in ("炫彩", "炫装")) or g.price in (10000,):
            return CAT_CHROMA
        return CAT_CHROMA
    return CAT_OTHER


@dataclass
class Market:
    offers: list[Offer] = field(default_factory=list)
    blue_essence: int = 0
    summoner_name: str = ""
    summoner_level: int = 0
    area: str = ""
    lcu_ok: bool = False
    note: str = ""

    def count_by(self, cat: str) -> int:
        return sum(1 for o in self.offers if o.category == cat and o.be_buyable)

    @property
    def be_items(self) -> list[Offer]:
        return [o for o in self.offers if o.be_buyable]

    @property
    def purchasable(self) -> list[Offer]:
        return [o for o in self.offers if o.purchasable]

    def prices(self, cat: Optional[str] = None) -> list[int]:
        src = self.be_items
        if cat:
            src = [o for o in src if o.category == cat]
        return sorted({o.price for o in src if o.price > 0})


def find_area(dao: DaoJu, max_area: int = 20) -> str:
    """扫 area 1..N，取已拥有条目最多的那个（即用户所在大区）。"""
    best = ("1", -1)
    for a in range(1, max_area + 1):
        try:
            items = dao.owned_items(str(a))
            n = sum(len(v) for v in items.values())
            if n > best[1]:
                best = (str(a), n)
            if n > 500:      # 已经很有把握，提前结束
                break
        except Exception:
            continue
    return best[0]


def build(dao: Optional[DaoJu], lcu: Optional[LCU] = None, *, progress=None,
          include_lcu: bool = True) -> Market:
    """构建市场：**LCU 为主，道聚城补充**。

    dao 可以为 None（未登录道聚城）：
        · LCU 商品照常加载并购买（2000 精粹炫彩、英雄、星碑）
        · 道聚城独家商品（神秘Q版图标等）从**内置商品库**读出来展示，
          但标记为「需登录」不能买
    """
    def tick(stage, cur=0, total=0):
        if progress:
            progress(stage, cur, total)

    m = Market()
    offers: list[Offer] = []
    n_lcu = 0
    n_dao = 0

    # ---------- 1. LCU 商品（主）----------
    if include_lcu and lcu is not None:
        try:
            tick("读取客户端商城")
            from . import catalog as lcu_cat
            cat = lcu_cat.build(lcu, progress=lambda s, c, t: tick(s, c, t))
            m.summoner_name = cat.summoner_name
            m.summoner_level = cat.summoner_level
            m.blue_essence = cat.blue_essence
            m.lcu_ok = True

            for it in cat.items:
                if not it.be_buyable:
                    continue
                cname = it.category if it.category in CATEGORY_ORDER else CAT_OTHER
                offers.append(Offer(
                    lcu_item=it, source="lcu", name=it.name,
                    price=it.price, category=cname,
                    champion_name=getattr(it, "champion_name", "") or "",
                    skin_name=getattr(it, "skin_name", "") or "",
                    pic=getattr(it, "preview_path", "") or "",
                    item_id=str(it.item_id),
                    owned=it.owned,
                    colors=tuple(getattr(it, "colors", ()) or ()),
                ))
                n_lcu += 1
            tick(f"客户端商品 {n_lcu} 个")
        except ClientNotFound:
            m.note = "客户端未连接：只能显示商城商品"
        except Exception as e:
            m.note = f"客户端数据读取失败：{type(e).__name__}"

    # ---------- 2. 道聚城商品（补充 LCU 没有的）----------
    tick("加载商城商品库")
    goods: list[Goods] = []
    if dao is not None:
        try:
            if not dao.sess.area:
                dao.sess.area = find_area(dao)
            m.area = dao.sess.area
            goods = dao.download_goods(progress=tick)
        except Exception as e:
            m.note = m.note or f"商城数据加载失败：{type(e).__name__}"
    if not goods:
        # 未登录 / 网络失败 → 用内置商品库，保证能展示
        try:
            goods = _load_builtin_goods()
            if goods:
                tick(f"使用内置商品库 {len(goods)} 项")
        except Exception:
            goods = []

    try:
        have = {o.name for o in offers}
        tick("补充商城独占商品")
        for g in goods:
            if g.price <= 0:
                continue
            if g.name in have:
                continue
            o = Offer(
                goods=g, source="daoju", name=g.name, price=g.price,
                category=classify(g), pic=g.pic, item_id=g.item_id,
                buy_limit=g.buy_limit,
            )
            if dao is None or not dao.sess.ok:
                o.note = "需登录"
            offers.append(o)
            n_dao += 1
        tick(f"补充商城商品 {n_dao} 个")
    except Exception:
        pass

    if not m.summoner_name and dao is not None and dao.sess.role_name:
        m.summoner_name = dao.sess.role_name
    if not m.blue_essence and lcu is not None:
        try:
            w = lcu.wallet()
            m.blue_essence = int(w.get("lol_blue_essence") or 0)
        except Exception:
            pass

    tick("排序")
    offers.sort(key=lambda x: (CATEGORY_ORDER.index(x.category)
                               if x.category in CATEGORY_ORDER else 99,
                               x.champion_name, x.price, x.name))
    m.offers = offers
    tick("完成", len(offers), len(offers))
    return m


def _load_builtin_goods() -> list[Goods]:
    """读内置商品库（不需要登录）。"""
    import gzip
    import os
    import sys
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, "assets", "goods.json.gz")
    if not os.path.isfile(p):
        return []
    from .daoju import parse_goodsfile
    with gzip.open(p, "rb") as f:
        raw = f.read().decode("utf-8", "ignore")
    return parse_goodsfile(raw)


def refresh_owned(m: Market, lcu: LCU) -> int:
    """**增量刷新**：只重查「已拥有」状态和余额，不重建商品列表。

    买完之后用这个，比完整 build 快一个数量级（0.3s vs 2s+）。
    返回被标记为已拥有的条目数。
    """
    if lcu is None or not m.offers:
        return 0
    changed = 0
    try:
        # 余额
        try:
            w = lcu.wallet()
            m.blue_essence = int(w.get("lol_blue_essence") or 0)
        except Exception:
            pass

        # 各类库存
        inv_cache: dict[str, set[int]] = {}

        def inv(t: str) -> set[int]:
            if t not in inv_cache:
                try:
                    inv_cache[t] = lcu.inventory_ids(t)
                except Exception:
                    inv_cache[t] = set()
            return inv_cache[t]

        # 炫彩：需要重建「炫彩 id → owned」映射，走 champions 轻量接口
        chroma_owned: dict[int, bool] = {}
        skin_owned: dict[int, bool] = {}
        champion_owned: dict[int, bool] = {}
        try:
            su = lcu.summoner()
            sid = su.get("summonerId")
            if sid:
                for c in lcu.champions(sid) or []:
                    cid = c.get("id")
                    if not isinstance(cid, int):
                        continue
                    champion_owned[cid] = bool(
                        (c.get("ownership") or {}).get("owned"))
                    for sk in c.get("skins") or []:
                        skid = sk.get("id")
                        if isinstance(skid, int):
                            skin_owned[skid] = bool(
                                (sk.get("ownership") or {}).get("owned"))
                        for cr in sk.get("chromas") or []:
                            crid = cr.get("id")
                            if isinstance(crid, int):
                                chroma_owned[crid] = bool(
                                    (cr.get("ownership") or {}).get("owned"))
        except Exception:
            pass

        for o in m.offers:
            if o.source == "lcu" and o.lcu_item is not None:
                it = o.lcu_item
                was = o.owned
                # 炫彩
                if o.category == CAT_CHROMA:
                    crid = getattr(it, "item_id", None)
                    if crid in chroma_owned:
                        it.owned = chroma_owned[crid]
                        o.owned = chroma_owned[crid]
                    if getattr(it, "skin_id", None) in skin_owned:
                        it.skin_owned = skin_owned[it.skin_id]
                    if getattr(it, "champion_id", None) in champion_owned:
                        it.champion_owned = champion_owned[it.champion_id]
                elif o.category == CAT_CHAMPION:
                    cid = getattr(it, "item_id", None)
                    if cid in champion_owned:
                        it.owned = champion_owned[cid]
                        o.owned = champion_owned[cid]
                elif o.category == CAT_STATSTONE:
                    s = inv("STATSTONE")
                    if s:
                        it.owned = getattr(it, "item_id", None) in s
                        o.owned = it.owned
                if o.owned and not was:
                    changed += 1
            elif o.source == "daoju" and o.goods is not None:
                # 道聚城商品没有本地库存，保持原状（购买时服务端会判）
                pass
    except Exception:
        pass
    return changed
