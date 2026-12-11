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
    # 道聚城商品对应的客户端商品（道聚城失败时用它保底购买）
    fallback_item: object = None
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
        """能否购买。

        炫彩需要「有英雄 + 有原皮」，服务端会校验
        purchase.summonerMissingRequiredItems。
        """
        if self.owned:
            return False
        if not self.be_buyable:
            return False
        # 只有「客户端来源」才受原皮肤/英雄限制
        # 道聚城渠道不校验原皮肤，所以不做这个判断
        if self.source == "lcu":
            it = self.lcu_item
            if self.category == CAT_CHROMA and it is not None:
                if getattr(it, "champion_owned", None) is False:
                    return False
                if getattr(it, "skin_owned", None) is False:
                    return False
            elif self.category == CAT_CHAMPION and it is not None:
                if getattr(it, "champion_owned", None) is True:
                    return False
        return True

    @property
    def lack_hint(self) -> str:
        """前置条件提示（只对客户端来源有意义）。"""
        if self.category != CAT_CHROMA or self.source != "lcu":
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
        if h:
            return h
        return "可购买 · 限购1" if self.buy_limit == 1 else "可购买"

    @property
    def group_champion(self) -> str:
        return self.champion_name or "未归类"


def _strip_champ(name: str, *champ_variants: str) -> str:
    """从商品名里去掉英雄名，剩下的当皮肤/炫彩名。"""
    out = name or ""
    for v in champ_variants:
        if v and v in out:
            out = out.replace(v, "")
    return out.strip(" -·")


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
        # iSubCategoryId: 1=皮肤  2=炫彩
        sub = str(g.raw.get("iSubCategoryId") or "")
        if sub == "2":
            return CAT_CHROMA
        # 皮肤（如 150000 精粹的海牛狼人/铁锈布里茨）归到「其他」
        return CAT_OTHER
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


# 国服 LoL 大区（道聚城的 areaid）
AREAS: dict = {
    1: "艾欧尼亚", 2: "祖安", 3: "诺克萨斯", 4: "班德尔城",
    5: "皮尔特沃夫", 6: "战争学院", 7: "巨神峰", 8: "雷瑟守备",
    9: "裁决之地", 10: "暗影岛", 11: "钢铁烈阳", 12: "水晶之痕",
    13: "均衡教派", 14: "黑色玫瑰", 15: "影流", 16: "守望者",
    17: "教育网", 18: "征服之海", 19: "卡拉曼达", 20: "皮城警备",
    21: "男爵领域", 22: "峡谷之巅", 23: "巨龙之巢", 24: "试炼之地",
}


def area_name(area: str) -> str:
    try:
        return AREAS.get(int(area), f"大区{area}")
    except Exception:
        return f"大区{area}"


def area_id_from_name(name: str) -> str:
    """从大区名反查 areaID（页面只给名字，如「艾欧尼亚电信」）。"""
    n = (name or "").strip()
    for suf in ("电信", "网通", "联通", "移动", "专区", "一区", "二区"):
        n = n.replace(suf, "")
    n = n.strip()
    if not n:
        return ""
    for k, v in AREAS.items():
        if v == n:
            return str(k)
    for k, v in AREAS.items():
        if v in n or n in v:
            return str(k)
    return ""


def find_area(dao: DaoJu, max_area: int = 20,
              prefer: str = "") -> str:
    """确定大区。

    prefer 非空时直接用它（用户手动选的），不再扫描。
    否则扫 area 1..N，取已拥有条目最多的那个。
    """
    if prefer:
        return str(prefer)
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


def _dedupe_offers(offers: list) -> list:
    """最后兜底：同一 item_id / 同归一化名字只留一条，优先道聚城。"""
    out: list = []
    seen_id: dict = {}
    seen_nm: dict = {}
    for o in offers:
        iid = str(getattr(o, "item_id", "") or "")
        nn = _norm_name(getattr(o, "name", ""))
        keep = True
        if iid and iid in seen_id:
            prev = seen_id[iid]
            # 已有道聚城那条就不加；否则替换
            if getattr(prev, "source", "") == "daoju":
                keep = False
        if keep and nn and nn in seen_nm:
            prev = seen_nm[nn]
            if getattr(prev, "source", "") == "daoju":
                keep = False
        if not keep:
            continue
        out.append(o)
        if iid:
            seen_id[iid] = o
        if nn:
            seen_nm[nn] = o
    return out


def build(dao: Optional[DaoJu], lcu: Optional[LCU] = None, *, progress=None,
          include_lcu: bool = True) -> Market:
    """构建市场：**道聚城为主，LCU 补充**。

    为什么道聚城为主：
        · 道聚城不校验原皮肤 → 缺原皮的炫彩也能买（LCU 会拒绝）
        · LCU 连续下单会僵死，道聚城通道更稳
        · 道聚城 queryuserinfo 能精确判断已拥有

    LCU 只负责：
        · 读取账号信息（名字/等级/精粹余额）
        · 补充道聚城没有的商品
        · 提供英雄中文名和原画

    dao 可以为 None（未登录道聚城）：此时只能用 LCU + 内置商品库。
    """
    def tick(stage, cur=0, total=0):
        if progress:
            progress(stage, cur, total)

    m = Market()
    offers: list[Offer] = []
    n_dao = 0
    n_lcu = 0

    # ---------- 1. 道聚城商品（主）----------
    tick("加载商城商品库")
    goods: list[Goods] = []
    if dao is not None:
        try:
            if not dao.sess.area:
                dao.sess.area = find_area(dao)
            m.area = dao.sess.area
            goods = dao.download_goods(progress=tick)
        except Exception as e:
            m.note = f"商城数据加载失败：{type(e).__name__}"
    if not goods:
        try:
            goods = _load_builtin_goods()
            if goods:
                tick(f"使用内置商品库 {len(goods)} 项")
        except Exception:
            goods = []

    # 已拥有清单（道聚城 UUID + 客户端库存，双来源）
    owned_uuid_set: set = set()
    if dao is not None:
        try:
            tick("读取已拥有清单")
            owned_uuid_set = dao.owned_uuids()
            tick(f"已拥有 {len(owned_uuid_set)} 项")
        except Exception:
            owned_uuid_set = set()

    # 微信账号的道聚城清单常为空，才需要客户端库存兜底。
    # QQ 账号 owned_uuids 通常有几千条，没必要再查 LCU（省 1~2 分钟）。
    lcu_owned: set[int] = set()
    need_lcu_inv = include_lcu and lcu is not None and len(owned_uuid_set) < 100
    if need_lcu_inv:
        tick("读取客户端库存")
        lcu_owned = _lcu_owned_ids(lcu, need=True, timeout=12.0)
        if lcu_owned:
            tick(f"客户端库存 {len(lcu_owned)} 项")
    elif include_lcu and lcu is not None:
        tick(f"道聚城清单已有 {len(owned_uuid_set)} 项，跳过客户端库存查询")

    tick("整理商城商品")
    for g in goods:
        if g.price <= 0:
            continue
        gcat = classify(g)
        owned = bool(g.uuid and g.uuid in owned_uuid_set)
        if not owned and lcu_owned:
            _iid = str(getattr(g, "item_id", "") or "")
            if _iid.isdigit() and int(_iid) in lcu_owned:
                owned = True
        o = Offer(
            goods=g, source="daoju", name=g.name, price=g.price,
            category=gcat, pic=g.pic, item_id=g.item_id,
            buy_limit=g.buy_limit, owned=owned,
        )
        if dao is None or not dao.sess.ok:
            o.note = "需登录"
        offers.append(o)
        n_dao += 1
    tick(f"商城精粹商品 {n_dao} 个")

    # ---------- 2. LCU（补充 + 账号信息）----------
    if include_lcu and lcu is not None:
        try:
            tick("读取账号信息")
            try:
                su = lcu.summoner()
                nm = (su.get("gameName") or su.get("displayName") or "")
                if su.get("tagLine"):
                    nm += f"#{su.get('tagLine')}"
                m.summoner_name = nm
                m.summoner_level = int(su.get("summonerLevel") or 0)
            except Exception:
                pass
            try:
                w = lcu.wallet()
                m.blue_essence = int(w.get("lol_blue_essence") or 0)
            except Exception:
                pass
            m.lcu_ok = True

            # 补充道聚城没有的商品
            tick("读取客户端商城")
            from . import catalog as lcu_cat
            cat = lcu_cat.build(lcu, progress=lambda st, c, t: tick(st, c, t))
            if not m.summoner_name:
                m.summoner_name = cat.summoner_name
            if not m.blue_essence:
                m.blue_essence = cat.blue_essence

            # 建索引用于挂保底 + 去重（三种键：原名 / 归一化名 / item_id）
            lcu_by_name: dict = {}
            lcu_by_key: dict = {}
            for it in cat.items:
                if not it.be_buyable:
                    continue
                if it.name not in lcu_by_name:
                    lcu_by_name[it.name] = it
                nn = _norm_name(it.name)
                if nn and nn not in lcu_by_key:
                    lcu_by_key[nn] = it
                iid = str(getattr(it, "item_id", "") or "")
                if iid and ("id:" + iid) not in lcu_by_key:
                    lcu_by_key["id:" + iid] = it
            if lcu_by_name:
                n_fb = 0
                for o in offers:
                    if o.source != "daoju" or o.fallback_item is not None:
                        continue
                    it = (lcu_by_name.get(o.name)
                          or lcu_by_key.get(_norm_name(o.name)))
                    if it is None:
                        _oid = str(getattr(o, "item_id", "") or "")
                        if _oid:
                            it = lcu_by_key.get("id:" + _oid)
                    if it is not None:
                        o.fallback_item = it
                        # 客户端数据比道聚城准（尤其账号没绑角色时）
                        if getattr(it, "owned", None) is True:
                            o.owned = True
                        n_fb += 1
                if n_fb:
                    tick(f"挂载客户端保底 {n_fb} 个")

            have_ids = {str(getattr(o, "item_id", "") or "")
                        for o in offers}
            have_ids.discard("")
            have_norm = {_norm_name(o.name) for o in offers}
            have_norm.discard("")
            tick("补充客户端独有商品")
            for it in cat.items:
                if not it.be_buyable:
                    continue
                # ① item_id 相同 → 已有（道聚城那条，保留它）
                _iid = str(getattr(it, "item_id", "") or "")
                if _iid and _iid in have_ids:
                    continue
                # ② 归一化名字相同 → 已有
                _nn = _norm_name(it.name)
                if _nn and _nn in have_norm:
                    continue
                if it.name in {o.name for o in offers[-30:]}:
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
            tick(f"补充客户端商品 {n_lcu} 个")
        except ClientNotFound:
            m.note = m.note or "客户端未连接：仅显示商城商品"
        except Exception as e:
            m.note = m.note or f"客户端数据读取失败：{type(e).__name__}"

    # ---------- 3. 给道聚城商品补英雄名（归属列 + 按英雄分组）----------
    if lcu is not None:
        try:
            champ_by_id: dict = {}
            champ_names = set()
            try:
                for c in lcu.get(
                        "/lol-game-data/assets/v1/champion-summary.json",
                        timeout=40) or []:
                    cid = c.get("id")
                    if not isinstance(cid, int) or cid <= 0:
                        continue
                    title = (c.get("name") or "").strip()
                    real = (c.get("description") or "").strip()
                    champ_by_id[cid] = {
                        "display": f"{title} {real}".strip()
                        if real and real != title else title,
                        "real": real or title,
                        "title": title,
                    }
                    for v in (title, real):
                        if v:
                            champ_names.add(v)
            except Exception:
                pass

            tick("补充英雄归属")
            ordered = sorted(champ_names, key=len, reverse=True)
            for o in offers:
                if o.source != "daoju" or o.champion_name:
                    continue
                # 英雄类：商品名本身就是英雄名
                if o.category == CAT_CHAMPION:
                    o.champion_name = o.name.strip()
                    continue
                # 只有「炫彩」和「永恒星碑」才按英雄归属
                # （神秘Q版图标是地区主题、图标/守卫/符文页也不是英雄专属）
                if o.category not in (CAT_CHROMA, CAT_STATSTONE):
                    continue
                # 优先用商品自带的英雄 ID（最准）
                yx = None
                if o.goods is not None:
                    yx = o.goods.raw.get("yx_relation_itemid")
                try:
                    cid = int(yx) if yx not in (None, "", 0) else 0
                except Exception:
                    cid = 0
                if cid and cid in champ_by_id:
                    info = champ_by_id[cid]
                    o.champion_name = info["real"] or info["display"]
                    o.skin_name = _strip_champ(o.name, info["title"],
                                               info["real"])
                    continue
                # 兜底：名字匹配（单字名要求独立成词）
                toks = o.name.replace("-", " ").split()
                hit = None
                for cn in ordered:
                    if len(cn) == 1:
                        if cn in toks:
                            hit = cn
                            break
                    elif cn in o.name:
                        hit = cn
                        break
                if hit is None:
                    # 前缀兜底：「蒙多」→「蒙多医生」，「烈娜塔」→「烈娜塔·格拉斯克」
                    for tk in toks:
                        if len(tk) < 2 or "礼包" in tk or "星碑" in tk:
                            continue
                        for cn in ordered:
                            if len(cn) > len(tk) and cn.startswith(tk):
                                hit = cn
                                break
                        if hit:
                            break
                if hit:
                    o.champion_name = hit
                    o.skin_name = o.name.replace(hit, "").strip(" -·")
        except Exception:
            pass

    # 兜底账号信息
    if not m.summoner_name and dao is not None and dao.sess.role_name:
        m.summoner_name = dao.sess.role_name

    # 兜底去重：同一 item_id / 归一化名字只保留一条（优先道聚城）
    _before = len(offers)
    offers = _dedupe_offers(offers)
    if len(offers) != _before:
        tick(f"去重 {_before - len(offers)} 条")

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


_NAME_STRIP = " \t-_·．.（）()［］[]【】:：,，。!！?？\"'“”‘’"

def _norm_name(n: str) -> str:
    """把商品名归一化，用于跨来源去重。"""
    t = (n or "").strip().lower()
    for ch in _NAME_STRIP:
        t = t.replace(ch, "")
    return t


def _lcu_owned_ids(lcu, need: bool = True,
                   timeout: float = 12.0) -> set:
    """取客户端已拥有 itemId 集合。

    快速失败：任一类型出错就停止，避免连续超时拖死刷新。
    need=False 时直接返回空集合（不需要就别查）。
    """
    if lcu is None or not need:
        return set()
    out: set = set()
    types = ("CHAMPION_SKIN", "CHAMPION", "WARD_SKIN",
             "EMOTE", "STATSTONE", "SKIN_BORDER")
    for t in types:
        try:
            data = lcu.get(
                "/lol-inventory/v1/inventory?inventoryTypes="
                + __import__("urllib.parse", fromlist=["quote"]).quote(
                    '["' + t + '"]', safe=""),
                timeout=timeout) or []
        except Exception:
            # LCU 不健康 → 后面的都别问了
            break
        if not isinstance(data, list):
            break
        for x in data:
            if isinstance(x, dict) and x.get("owned"):
                try:
                    out.add(int(x.get("itemId")))
                except (TypeError, ValueError):
                    pass
    return out


def refresh_owned(m: Market, lcu: Optional[LCU] = None,
                  dao=None) -> int:
    """**增量刷新**：只重查「已拥有」状态和余额，不重建商品列表。

    买完之后用这个，比完整 build 快一个数量级（0.3s vs 2s+）。
    返回被标记为已拥有的条目数。
    """
    if not m.offers:
        return 0
    changed = 0

    # ---------- 道聚城清单优先（快）----------
    if dao is not None:
        uuids: set = set()
        try:
            uuids = dao.owned_uuids() or set()
        except Exception:
            uuids = set()

        # 道聚城清单不够用时才查客户端库存（微信账号场景）。
        # 买完一批后 LCU 常常僵死，查询会很慢，所以能省就省。
        lcu_owned = _lcu_owned_ids(lcu, need=(len(uuids) < 100), timeout=12.0)

        if uuids or lcu_owned:
            for o in m.offers:
                if o.source != "daoju" or o.goods is None:
                    continue
                uid = (getattr(o.goods, "uuid", "") or "").lower()
                iid = str(getattr(o.goods, "item_id", "") or "")
                hit = False
                if uid and uuids and uid in uuids:
                    hit = True
                if not hit and lcu_owned and iid.isdigit():
                    if int(iid) in lcu_owned:
                        hit = True
                if not hit:
                    continue
                was = o.owned
                o.owned = True
                if not was:
                    changed += 1

    if lcu is None:
        return changed
    try:
        # 余额
        try:
            # 短超时：客户端已僵死时不要卡 30 秒
            w = lcu.wallet(timeout=6.0)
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
