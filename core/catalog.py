"""
目录构建：把 LCU 的商店目录、英雄/皮肤资料、库存拥有状态合成为可展示条目。

作者：Github@menghua-ovo
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .lcu import LCU

CAT_CHROMA = "炫彩"
CAT_CHAMPION = "英雄"
CAT_STATSTONE = "永恒星碑"
CAT_OTHER = "其他商品"

CATEGORY_ORDER = [CAT_CHROMA, CAT_CHAMPION, CAT_STATSTONE, CAT_OTHER]

# 「全英雄基础星碑礼包」系列 itemId：买了它就不该再单买基础星碑
BUNDLE_IDS = {66700001, 66700002, 66700003}


@dataclass
class Item:
    item_id: int
    category: str
    name: str
    price: int                       # 蓝色精粹价格（0 = 只能点券）
    rp_price: Optional[int] = None
    discount: float = 0.0
    currency: str = "IP"             # "IP" 精粹可买 / "RP" 只能点券

    inv_type: str = ""
    sub_inv_type: str = ""

    champion_id: Optional[int] = None
    champion_name: str = ""
    skin_id: Optional[int] = None
    skin_name: str = ""

    owned: Optional[bool] = None
    champion_owned: Optional[bool] = None
    skin_owned: Optional[bool] = None

    colors: tuple[str, ...] = ()
    splash_path: str = ""        # 皮肤原画（LCU 资源路径）
    preview_path: str = ""       # 优先用于预览：炫彩用 chromaPath，其它用原画
    icon_path: str = ""          # 英雄头像等
    note: str = ""

    @property
    def be_buyable(self) -> bool:
        """能否用蓝色精粹购买"""
        return self.currency == "IP" and self.price > 0

    @property
    def purchasable(self) -> bool:
        """能否购买。

        实测结论（客户端日志）：
            余额不足      → purchase.notEnoughCurrency
            缺前置物品    → purchase.summonerMissingRequiredItems
        服务端校验顺序是「先余额、后前置物品」。

        所以炫彩必须同时满足：有该英雄 + 有该皮肤（原皮），否则买不了。
        """
        if self.owned:
            return False
        if self.category == CAT_CHROMA:
            if not self.champion_owned:
                return False
            if not self.skin_owned:
                return False
        elif self.category == CAT_CHAMPION:
            if self.champion_owned:
                return False
        return self.be_buyable

    @property
    def status(self) -> str:
        if self.owned:
            return "已拥有"
        if self.note:
            return self.note
        if not self.be_buyable:
            return "仅点券"
        if self.category == CAT_CHROMA:
            if not self.champion_owned:
                return "缺英雄"
            if not self.skin_owned:
                return "缺原皮"
        return "可购买"

    @property
    def group_champion(self) -> str:
        return self.champion_name or "未归类"


@dataclass
class Catalog:
    items: list[Item] = field(default_factory=list)
    summoner_name: str = ""
    summoner_level: int = 0
    blue_essence: int = 0
    rp: int = 0

    def count_by(self, cat: str) -> int:
        """某分类下「精粹可买」的条目数"""
        return sum(1 for i in self.items if i.category == cat and i.be_buyable)

    @property
    def be_items(self) -> list[Item]:
        return [i for i in self.items if i.be_buyable]

    @property
    def purchasable(self) -> list[Item]:
        return [i for i in self.items if i.purchasable]

    def prices(self, cat: Optional[str] = None) -> list[int]:
        src = [i for i in self.items if i.be_buyable]
        if cat is not None:
            src = [i for i in src if i.category == cat]
        return sorted({i.price for i in src if i.price > 0})


def _ip_price(it: dict) -> Optional[int]:
    for p in it.get("prices") or []:
        if p.get("currency") == "IP":
            return int(p.get("cost") or 0)
    return None


def _rp_price(it: dict) -> Optional[int]:
    for p in it.get("prices") or []:
        if p.get("currency") == "RP":
            return int(p.get("cost") or 0)
    return None


def _zh(it: dict) -> str:
    loc = (it.get("localizations") or {}).get("zh_CN") or {}
    return (loc.get("name") or "").strip()


def _classify(inv: str, sub: str) -> str:
    if inv == "CHAMPION_SKIN" and sub == "RECOLOR":
        return CAT_CHROMA
    if inv == "CHAMPION":
        return CAT_CHAMPION
    if inv == "STATSTONE":
        return CAT_STATSTONE
    return CAT_OTHER


def build(lcu: LCU, *, progress=None) -> Catalog:
    """拉取并合成完整目录。progress: callable(stage, cur, total)"""

    def tick(stage: str, cur: int = 0, total: int = 0):
        if progress:
            progress(stage, cur, total)

    cat = Catalog()

    tick("读取召唤师信息")
    summ = lcu.summoner()
    cat.summoner_name = summ.get("displayName") or summ.get("gameName") or "（未知）"
    cat.summoner_level = int(summ.get("summonerLevel") or 0)
    sid = summ.get("summonerId")

    tick("读取蓝色精粹余额")
    try:
        w = lcu.wallet()
        cat.blue_essence = int(w.get("lol_blue_essence") or w.get("IP") or 0)
        cat.rp = int(w.get("RP") or 0)
    except Exception:
        pass

    tick("读取英雄资料")
    champ_meta: dict[int, dict] = {}
    try:
        for c in lcu.get("/lol-game-data/assets/v1/champion-summary.json",
                         timeout=45) or []:
            cid = c.get("id")
            if not isinstance(cid, int) or cid <= 0:
                continue
            title = (c.get("name") or "").strip()
            real = (c.get("description") or "").strip()
            display = f"{title} {real}".strip() if real and real != title else title
            champ_meta[cid] = {
                "display": display or f"#{cid}",
                "title": title,
                "real": real,
                "icon": c.get("squarePortraitPath") or "",
            }
    except Exception:
        pass

    tick("读取英雄与皮肤拥有状态")
    champs = lcu.champions(sid) if sid else []

    champ_by_id: dict[int, dict] = {}
    chroma_index: dict[int, dict] = {}
    skin_splash: dict[int, str] = {}

    def cname(cid_: int, fallback: str = "") -> str:
        m = champ_meta.get(cid_)
        return m["display"] if m else (fallback or "")

    for c in champs:
        cid = c.get("id")
        if not isinstance(cid, int) or cid <= 0:
            continue
        champ_by_id[cid] = c
        for sk in c.get("skins") or []:
            skid = sk.get("id")
            if isinstance(skid, int):
                sp = (sk.get("splashPath") or sk.get("uncenteredSplashPath")
                      or sk.get("loadScreenPath") or "")
                if sp:
                    skin_splash[skid] = sp
            for cr in sk.get("chromas") or []:
                crid = cr.get("id")
                if not isinstance(crid, int):
                    continue
                chroma_index[crid] = {
                    "champion_id": cid,
                    "champion_name": cname(cid, c.get("name") or ""),
                    "champion_owned": bool((c.get("ownership") or {}).get("owned")),
                    "skin_id": skid,
                    "skin_name": sk.get("name") or "",
                    "skin_owned": bool((sk.get("ownership") or {}).get("owned")),
                    "owned": bool((cr.get("ownership") or {}).get("owned")),
                    "colors": tuple(cr.get("colors") or ()),
                    "splash": sk.get("splashPath") or sk.get("loadScreenPath") or "",
                    # 炫彩自己的立绘（透明 PNG），比皮肤原画更准确
                    "chroma_path": cr.get("chromaPath") or "",
                }

    tick("读取库存拥有状态")
    owned_sets: dict[str, set[int]] = {}
    for t in ("CHAMPION", "CHAMPION_SKIN", "STATSTONE", "SUMMONER_ICON",
              "EMOTE", "WARD_SKIN"):
        try:
            owned_sets[t] = lcu.inventory_ids(t)
        except Exception:
            owned_sets[t] = set()

    statstone_covered = bool(owned_sets.get("STATSTONE", set()) & BUNDLE_IDS)

    tick("读取商店目录")
    raw = lcu.catalog()
    total = len(raw)
    tick("合成条目", 0, total)

    out: list[Item] = []
    for idx, it in enumerate(raw):
        if idx % 600 == 0:
            tick("合成条目", idx, total)

        if not it.get("active", True):
            continue

        ip = _ip_price(it)
        # 只要蓝色精粹可买的（IP > 0），点券商品与无价条目一律不收
        if ip is None or ip <= 0:
            continue
        price, currency = ip, "IP"

        inv = it.get("inventoryType") or ""
        sub = it.get("subInventoryType") or ""
        name = _zh(it)
        if not name:
            continue

        item_id = int(it.get("itemId") or 0)
        category = _classify(inv, sub)
        prices = it.get("prices") or [{}]

        entry = Item(
            item_id=item_id,
            category=category,
            name=name,
            price=price,
            rp_price=_rp_price(it),
            discount=float(prices[0].get("discount") or 0.0),
            currency=currency,
            inv_type=inv,
            sub_inv_type=sub,
        )

        if category == CAT_CHROMA and item_id in chroma_index:
            m = chroma_index[item_id]
            entry.champion_id = m["champion_id"]
            entry.champion_name = m["champion_name"]
            entry.champion_owned = m["champion_owned"]
            entry.skin_id = m["skin_id"]
            entry.skin_name = m["skin_name"]
            entry.skin_owned = m["skin_owned"]
            entry.owned = m["owned"]
            entry.colors = m["colors"]
            entry.splash_path = m["splash"]
            entry.preview_path = m["chroma_path"] or m["splash"]

        elif category == CAT_CHAMPION:
            cid = item_id
            c = champ_by_id.get(cid)
            entry.champion_id = cid
            entry.champion_name = cname(cid, (c or {}).get("name") or "")
            if c:
                entry.champion_owned = bool((c.get("ownership") or {}).get("owned"))
                entry.owned = entry.champion_owned
                entry.splash_path = c.get("splashPath") or ""
                # 英雄的 splashPath 经常为空，取「基础皮肤」的原画
                if not entry.splash_path:
                    for sk in c.get("skins") or []:
                        if sk.get("isBase"):
                            entry.splash_path = (sk.get("splashPath")
                                                 or sk.get("uncenteredSplashPath")
                                                 or sk.get("loadScreenPath") or "")
                            break
                    if not entry.splash_path:
                        for sk in c.get("skins") or []:
                            sp = sk.get("splashPath") or ""
                            if sp:
                                entry.splash_path = sp
                                break
                entry.preview_path = entry.splash_path
            entry.icon_path = (champ_meta.get(cid) or {}).get("icon") or ""
            if not entry.preview_path:
                entry.preview_path = entry.icon_path

        elif category == CAT_STATSTONE:
            m = re.match(r"^\s*(.+?)\s*[-–—]\s*(.+)$", name)
            if m:
                who = m.group(1).strip()
                entry.champion_name = who
                for cid_, meta in champ_meta.items():
                    if who in (meta["title"], meta["real"], meta["display"]):
                        entry.champion_id = cid_
                        entry.champion_name = meta["display"]
                        entry.icon_path = meta["icon"]
                        entry.champion_owned = bool(
                            (champ_by_id.get(cid_, {}).get("ownership") or {}).get("owned"))
                        break
            entry.preview_path = entry.icon_path

        # 库存接口是拥有状态的最终依据
        oset = owned_sets.get(inv)
        if oset:
            entry.owned = item_id in oset

        # 其他分类里的皮肤类条目（如 150000 精粹的绝版皮肤）也给张预览图
        if not entry.preview_path and inv == "CHAMPION_SKIN":
            entry.preview_path = skin_splash.get(item_id, "")

        # 已买「全英雄基础星碑礼包」→ 基础星碑整体视作已拥有
        if statstone_covered and category == CAT_STATSTONE and item_id not in BUNDLE_IDS:
            entry.owned = True
            entry.note = "全英雄礼包已包含"

        out.append(entry)

    tick("完成", total, total)
    out.sort(key=lambda i: (CATEGORY_ORDER.index(i.category), i.champion_name,
                            i.skin_name, i.price, i.name))
    cat.items = out
    return cat
