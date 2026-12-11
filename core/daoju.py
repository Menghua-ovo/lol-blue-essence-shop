"""
道聚城（腾讯商城）接口层 —— 完整实现

逆向自「蓝色精粹杀手 1.0.6」+ 实测抓包确认。

接口清单：
    角色列表   app.role.bind_list        type=1&biz=lol
    商品库     goods.hs.res              _app_id=1006&_act_id=22565&set=2
               → 返回 sfilePath，下载 tblolGoods.json（7.9MB，4787 商品）
    已拥有     app.player.own_items      _biz_code=lol&area={area}
               act.gmall.lol.queryuserinfo  optype=1..12&area={area}
    购买       buy.plug.svr.sysc_ext     paytype=3(蓝色精粹)&iActionId=&propid=&buyNum=

价格字段：
    sPriceInfo.sJbPriceInfo.iPrice  ← 蓝色精粹价（jb = 金币）
    sPriceInfo.sDqPriceInfo.iPrice  ← 点券价

优势：不走 LCU 的 purchase 服务，**不会出现买几个就僵死的问题**。
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

BASE = "https://apps.game.qq.com/daoju/igw/main"
BASE_SLASH = "https://apps.game.qq.com/daoju/igw/main/"
BASE_APP = "https://djcapp.game.qq.com/daoju/igw/main/"

# 登录页（QQ / 微信均支持，页面可切换）
LOGIN_URL = (
    "https://xui.ptlogin2.qq.com/cgi-bin/xlogin"
    "?appid=21000501&daid=8&style=20&target=self"
    "&s_url=https%3A%2F%2Flol.qq.com%2Fclient%2Fclient_lcu_login.html"
    "%3FsServiceType%3Dlol%26appid%3Dwxf9ea31caaf128e45%26acc_type%3DQQ"
    "&proxy_url=https%3A%2F%2Fgame.qq.com%2Fcomm-htdocs%2Fmilo%2Fproxy.html"
)

PAYTYPE_BE = "3"      # 3 = 蓝色精粹
APP_ID = "1006"
APP_ID3 = "1003"
PLUG_ID = "72007"
ACT_ID = "22565"


def hash33(s: str) -> int:
    """QQ 经典 g_tk 算法，用于 p_tk 参数。"""
    h = 5381
    for ch in s:
        h = (h + (h << 5) + ord(ch)) & 0xFFFFFFFF
    return h & 0x7FFFFFFF


def calc_p_tk(access_token: str) -> int:
    """p_tk = hash33(access_token[22:32])"""
    return hash33((access_token or "")[22:32])


class DaoJuError(RuntimeError):
    pass


class NotLoggedIn(DaoJuError):
    pass


# ---------------------------------------------------------------- Cookie
_RE_UIN = re.compile(r"(?:^|;\s*)uin=o?(\d+)")
_RE_PUIN = re.compile(r"(?:^|;\s*)p_uin=o?(\d+)")

KEY_COOKIES = ("uin", "p_uin", "skey", "p_skey", "RK", "pt2gguin",
               "ptui_loginuin", "p_luin", "luin", "qlogin_uid", "openid",
               "access_token", "acctype", "appid", "eas_sid",
               "iegams_refresh_token", "_qpsvr_localtk", "login_origin",
               "wxcode", "ts_uid", "pgv_pvid", "appid")


def parse_cookies(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (raw or "").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        k, v = part.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            out[k] = v
    return out


@dataclass
class Session:
    """登录会话：支持 QQ(skey) 与 微信(access_token) 两种"""
    cookies: dict[str, str] = field(default_factory=dict)
    uin: str = ""              # QQ 号 或 openid
    acctype: str = ""          # "wx" 或空(QQ)
    area: str = ""             # 大区 ID
    role_id: str = ""          # 角色 ID
    role_name: str = ""        # 角色名
    server_name: str = ""

    @property
    def is_wechat(self) -> bool:
        """真正的微信登录（acctype=wx）。注意 qc（QQ快捷）也有 openid，
        但它必须传 acctype=qc，否则会报「微信登录态校验失败」。"""
        return self.acctype == "wx"

    @property
    def is_qc(self) -> bool:
        """QQ 快捷登录（acctype=qc），仍是 openid + access_token 体系。"""
        return self.acctype == "qc"

    @property
    def uses_openid(self) -> bool:
        """是否用 openid/access_token 体系（wx 或 qc），而不是 uin/skey。"""
        return self.acctype in ("wx", "qc") or bool(self.cookies.get("openid"))

    @property
    def ok(self) -> bool:
        if not self.uin:
            return False
        return bool(self.cookies.get("skey") or self.cookies.get("p_skey")
                    or self.cookies.get("access_token"))

    def cookie_header(self) -> str:
        return "; ".join(f"{k}={v}" for k, v in self.cookies.items() if v)

    def to_dict(self) -> dict:
        return {"cookies": self.cookies, "uin": self.uin,
                "acctype": self.acctype, "area": self.area,
                "role_id": self.role_id, "role_name": self.role_name,
                "server_name": self.server_name}

    @classmethod
    def from_dict(cls, d: dict) -> "Session":
        s = cls()
        s.cookies = d.get("cookies") or {}
        s.uin = str(d.get("uin") or "")
        s.acctype = d.get("acctype") or ""
        s.area = str(d.get("area") or "")
        s.role_id = str(d.get("role_id") or "")
        s.role_name = d.get("role_name") or ""
        s.server_name = d.get("server_name") or ""
        return s


def session_from_cookie(cookie_str: str) -> Session:
    ck = parse_cookies(cookie_str)
    if not ck:
        raise NotLoggedIn("没有解析到任何 Cookie")
    s = Session(cookies=ck)
    s.acctype = (ck.get("acctype") or "").strip()
    if ck.get("openid"):
        s.uin = ck["openid"]
        if not s.acctype:
            s.acctype = "wx"
    elif m := _RE_UIN.search(cookie_str):
        s.uin = m.group(1)
    elif ck.get("ptui_loginuin"):
        s.uin = ck["ptui_loginbei"] if False else ck["ptui_loginuin"].lstrip("o")
    if not s.uin:
        raise NotLoggedIn("Cookie 里没有 uin / openid，登录可能失败")
    if not (ck.get("skey") or ck.get("p_skey") or ck.get("access_token")):
        raise NotLoggedIn("Cookie 里没有 skey / access_token，登录态不完整")
    return s


# ---------------------------------------------------------------- 商品
@dataclass
class Goods:
    goods_id: int = 0
    action_id: int = 0
    name: str = ""
    price: int = 0          # 蓝色精粹价（sJbPriceInfo.iPrice）
    rp_price: int = 0       # 点券价（sDqPriceInfo.iPrice）
    jb_ok: bool = False     # 道聚城是否配置了「jb 支付」（能用精粹买）
    pay_price: int = 0      # 下单时 appext.user_price 要传的数额
    uuid: str = ""          # goods_data[0].sItemIdNew，用于比对已拥有
    category_id: str = ""
    item_id: str = ""
    pic: str = ""
    buy_limit: int = 0      # 0 = 不限
    begin: str = ""
    end: str = ""
    desc: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def be_buyable(self) -> bool:
        return self.price > 0 and self.goods_id > 0


CAT_NAMES = {
    "1": "英雄",
    "2": "皮肤",
    "3": "云顶之弈",
    "4": "战利品",
    "5": "其他",
    "6": "账号",
    "7": "抽奖宝箱",
}


def _goods_uuid(g: dict) -> str:
    """取商品的 UUID（goods_data[0].sItemIdNew），用于比对已拥有。"""
    gd = g.get("goods_data")
    if isinstance(gd, list) and gd and isinstance(gd[0], dict):
        return str(gd[0].get("sItemIdNew") or "").lower()
    return ""


def _price(g: dict) -> tuple[int, int, bool]:
    """返回 (精粹价, 点券价, 是否支持 jb 支付)

    sJbPriceInfo 的形态决定能不能用精粹买：
        {"sPayType":"jb",...} → 支持（即使 iPrice=0，也按点券价数额扣精粹）
        []                    → 不支持，只能点券
    """
    si = g.get("sPriceInfo") or {}
    gold = dq = 0
    jb_ok = False
    if isinstance(si, dict):
        jb = si.get("sJbPriceInfo")
        if isinstance(jb, dict):
            jb_ok = (str(jb.get("sPayType") or "").lower() == "jb")
            gold = int(jb.get("iPrice") or 0)
        d = si.get("sDqPriceInfo")
        if isinstance(d, dict):
            dq = int(d.get("iPrice") or 0)
    return gold, dq, jb_ok


def parse_goodsfile(raw: str) -> list[Goods]:
    """解析 tblolGoods.json（var goods_data={...}）"""
    m = re.match(r"^\s*var\s+\w+\s*=\s*(\{.*\})\s*;?\s*$", raw, re.S)
    txt = m.group(1) if m else raw
    j = json.loads(txt)

    def walk(o):
        if isinstance(o, dict):
            if "sGoodsName" in o and "iGoodsId" in o:
                yield o
            for v in o.values():
                yield from walk(v)
        elif isinstance(o, list):
            for v in o:
                yield from walk(v)

    seen = set()
    out: list[Goods] = []
    for g in walk(j):
        gid = g.get("iGoodsId")
        if not gid or gid in seen:
            continue
        seen.add(gid)
        gold, dq, jb_ok = _price(g)
        out.append(Goods(
            goods_id=int(gid),
            action_id=int(g.get("iActionId") or 0),
            name=(g.get("sGoodsName") or "").strip(),
            price=(gold if gold > 0 else (dq if jb_ok else 0)),
            rp_price=dq,
            jb_ok=jb_ok,
            pay_price=(gold if gold > 0 else (dq if jb_ok else 0)),
            category_id=str(g.get("iCategoryId") or ""),
            item_id=str(g.get("sItemId") or ""),
            pic=g.get("sGoodsPic") or "",
            uuid=_goods_uuid(g),
            buy_limit=int(g.get("iSingleBuyLimit") or 0),
            begin=g.get("dtShowBeginTime") or g.get("dtBeginTime") or "",
            end=g.get("dtShowEndTime") or g.get("dtEndTime") or "",
            desc=g.get("sGoodsDesc") or "",
            raw=g,
        ))
    return out


# ---------------------------------------------------------------- 客户端
class DaoJu:
    def __init__(self, sess: Optional[Session] = None):
        self.sess = sess or Session()
        self.http = requests.Session()
        self.http.verify = False
        self.http.headers.update({
            "User-Agent": UA,
            "Referer": "https://daoju.qq.com/lol/",
            "Accept": "application/json, text/javascript, */*; q=0.01",
        })
        self._goods_cache: Optional[list[Goods]] = None
        self._goods_ts = 0.0

    # ---------- 基础请求 ----------
    def _auth(self) -> dict:
        """把登录态拼成 query 参数。

        重要：acctype 必须原样传递（wx / qc），
        把 qc 当成 wx 会报「微信登录态校验失败」。
        """
        d = {}
        if self.sess.uses_openid:
            acc = self.sess.acctype or (
                "wx" if self.sess.cookies.get("acctype") == "wx" else "qc")
            at = self.sess.cookies.get("access_token", "")
            d["acctype"] = acc
            d["openid"] = self.sess.cookies.get("openid", "")
            d["appid"] = self.sess.cookies.get("appid", "")
            d["access_token"] = at
            # p_tk：openid 体系都要（微信尤其需要）
            if at:
                d["p_tk"] = str(calc_p_tk(at))
            # gopenid 转换参数。
            # 注意：_target_appid 必须用「登录时的 appid」，
            # 写死成 wxb406849bf1dd5 会让微信账号报 -997201「系统繁忙」。
            if acc == "wx":
                d["_need_trans_gopenid"] = "1"
                if d["appid"]:
                    d["_target_appid"] = d["appid"]
        return d

    def _cookie_hdr(self) -> dict:
        h = {}
        if self.sess.cookies:
            h["Cookie"] = self.sess.cookie_header()
        return h

    def _call(self, base: str, params: dict, *, timeout: float = 25.0) -> dict:
        p = dict(params)
        p.update(self._auth())
        r = self.http.get(base, params=p, headers=self._cookie_hdr(),
                          timeout=timeout)
        if r.status_code != 200:
            raise DaoJuError(f"HTTP {r.status_code}")
        txt = r.text.strip()
        m = re.search(r"^\s*var\s+\w+\s*=\s*(\{.*\})\s*;?\s*$", txt, re.S)
        if m:
            txt = m.group(1)
        try:
            return json.loads(txt)
        except Exception:
            raise DaoJuError(f"返回不是 JSON：{txt[:150]}")

    # ---------- 角色 ----------
    def list_roles(self) -> list[dict]:
        """取角色列表。

        注意：该接口对非浏览器请求有风控（requests 常返回 -997201）。
        这里仍然尝试一次，失败就返回空，由上层用 area 兜底。
        """
        p = {
            "_service": "app.role.bind_list", "type": "1", "biz": "lol",
            "_biz_code": "lol", "_output_fmt": "2", "_jsvar": "GetRoleList",
        }
        attempts: list[dict] = [dict(p)]

        if self.sess.uses_openid:
            p["p_tk"] = str(calc_p_tk(self.sess.cookies.get("access_token", "")))
            p["_need_trans_gopenid"] = "1"
            appid = self.sess.cookies.get("appid", "")

            # 顺序：微信优先登录 appid；qc 优先原硬编码（历史验证可用）
            order = []
            if appid:
                order.append(appid)
            order.append("wxb406849bf1dd5")
            if self.sess.acctype != "wx":
                order.reverse()

            attempts = []
            for aid in order:
                q = dict(p)
                q["_target_appid"] = aid
                attempts.append(q)

        j = {}
        for q in attempts:
            try:
                r = self._call(BASE_SLASH, q, timeout=15)
            except Exception:
                continue
            if str(r.get("ret")) == "0" and (r.get("data") or []):
                j = r
                break
            if not j:
                j = r

        if str(j.get("ret")) != "0":
            return []

        roles: list[dict] = []
        for d in (j.get("data") or []):
            if not isinstance(d, dict):
                continue
            ri = d.get("sRoleInfo") or {}
            if not ri.get("roleCode"):
                continue
            roles.append({
                "area": str(ri.get("areaID") or ""),
                "role_id": str(ri.get("roleCode") or ""),
                "name": ri.get("roleName") or "",
                "server": ri.get("areaName") or "",
                "raw": d,
            })
        return roles

    def pick_role(self) -> bool:
        """自动选第一个角色，写入 sess"""
        roles = self.list_roles()
        if not roles:
            return False
        r = roles[0]
        self.sess.area = r["area"]
        self.sess.role_id = r["role_id"]
        self.sess.role_name = r["name"]
        self.sess.server_name = r["server"]
        return True

    # ---------- 商品库 ----------
    def goods_file_url(self, set_id: str = "2") -> tuple[Optional[str], str]:
        """返回 (下载地址, 文件MD5)。"""
        j = self._call(BASE, {
            "_service": "goods.hs.res", "_app_id": APP_ID,
            "_act_id": ACT_ID, "_biz_code": "lol", "set": set_id,
            "reportUserUin": self.sess.uin or "0",
        })
        d = j.get("data") or {}
        url = d.get("sfilePath") or d.get("sfilePathZip")
        return url, str(d.get("sfileMD5") or "")

    @staticmethod
    def builtin_goods_path() -> Optional[str]:
        """内置商品库（打包在 exe 的 assets 里）。"""
        base = getattr(sys, "_MEIPASS", None) or os.path.dirname(
            os.path.dirname(os.path.abspath(__file__)))
        p = os.path.join(base, "assets", "goods.json.gz")
        return p if os.path.isfile(p) else None

    def download_goods(self, *, cache_dir: Optional[str] = None,
                       max_age: float = 6 * 3600.0,
                       progress=None, allow_network: bool = True) -> list[Goods]:
        """加载商品库。优先级：本地缓存 > 内置 > 联网下载。

        内置那份只有 0.87MB（gzip），启动几乎瞬间完成；
        超过 max_age 才联网刷新。
        """
        cache_dir = cache_dir or os.path.join(
            os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(),
            "ChromaShopHelper")
        os.makedirs(cache_dir, exist_ok=True)
        cache_file = os.path.join(cache_dir, "tblolGoods.json.gz")

        # 1) 本地缓存
        if (os.path.isfile(cache_file)
                and time.time() - os.path.getmtime(cache_file) < max_age):
            try:
                goods = self._load_gz(cache_file)
                if goods:
                    if progress:
                        progress(f"商品库 {len(goods)} 项（本地缓存）")
                    self._goods_cache = goods
                    return goods
            except Exception:
                pass

        # 2) 内置
        bp = self.builtin_goods_path()
        builtin_goods = None
        if bp:
            try:
                builtin_goods = self._load_gz(bp)
            except Exception:
                builtin_goods = None

        # 3) 联网刷新（失败就用内置兜底）
        if allow_network:
            try:
                if progress:
                    progress("检查商品库更新")
                url, md5 = self.goods_file_url()
                if url:
                    if progress:
                        progress("下载商品库（约 8MB）")
                    r = self.http.get(url, headers={"User-Agent": UA}, timeout=90)
                    if r.status_code == 200:
                        r.encoding = "utf-8"
                        raw = r.text
                        goods = parse_goodsfile(raw)
                        if goods:
                            try:
                                import gzip as _gz
                                with _gz.open(cache_file, "wb") as f:
                                    f.write(raw.encode("utf-8"))
                            except Exception:
                                pass
                            if progress:
                                progress(f"商品库 {len(goods)} 项（已更新）")
                            self._goods_cache = goods
                            return goods
            except Exception:
                pass

        if builtin_goods:
            if progress:
                progress(f"商品库 {len(builtin_goods)} 项（内置）")
            self._goods_cache = builtin_goods
            return builtin_goods

        raise DaoJuError("无法加载商品库（缓存/内置/网络都失败）")

    @staticmethod
    def _load_gz(path: str) -> list[Goods]:
        import gzip as _gz
        with _gz.open(path, "rb") as f:
            raw = f.read().decode("utf-8", "ignore")
        return parse_goodsfile(raw)

    # ---------- 已拥有 ----------
    def owned_uuids(self, timeout: float = 30.0) -> set:
        """道聚城「已拥有」的全部 UUID 集合（皮肤/炫彩/英雄/图标/头衔等）。"""
        p = {
            "_service": "act.gmall.lol.queryuserinfo",
            "optype": "10",
            "area": self.sess.area or "1",
        }
        p.update(self._auth())
        try:
            r = self.http.get(BASE, params=p, headers=self._cookie_hdr(),
                              timeout=timeout)
            j = json.loads(r.text)
        except Exception:
            return set()
        out = set()
        for k, v in (j or {}).items():
            if isinstance(v, list):
                for x in v:
                    if isinstance(x, str):
                        out.add(x.lower())
        return out

    def owned_items(self, area: Optional[str] = None) -> dict[str, set[str]]:
        """返回 {类型: {道具ID...}}"""
        j = self._call(BASE_SLASH, {
            "_service": "app.player.own_items", "_need_trans_gopenid": "1",
            "_biz_code": "lol", "area": area or self.sess.area or "1",
            "new_fmt": "2", "_jsvar": "player_item",
        })
        out: dict[str, set[str]] = {}
        data = j.get("data") or j
        arr = data if isinstance(data, list) else (data.get("list") or [])
        for x in arr:
            if not isinstance(x, dict):
                continue
            t = str(x.get("sType") or x.get("type") or "")
            iid = str(x.get("sItemId") or x.get("itemId") or "")
            if iid:
                out.setdefault(t, set()).add(iid)
        return out

    # ---------- 购买 ----------
    def buy(self, goods: Goods, *, quantity: int = 1,
            timeout: float = 30.0) -> dict:
        """购买商品（paytype=3 → 蓝色精粹）

        实测：roleid 可以留空，服务端靠 areaid + 登录态识别角色。
        """
        if not self.sess.area:
            raise DaoJuError("还没确定大区，无法购买")
        p = {
            "_service": "buy.plug.svr.sysc_ext",
            "paytype": PAYTYPE_BE,
            "iActionId": str(goods.action_id),
            "propid": str(goods.goods_id),
            "buyNum": str(quantity),
            "_app_id": APP_ID,
            "_plug_id": PLUG_ID,
            "_biz_code": "lol",
            "areaid": self.sess.area,
            "roleid": self.sess.role_id,
            "source": "",
            "ext": json.dumps({"p": "4_0", "pp": "list", "w": "",
                               "adidx": 0, "ridx": 0}, separators=(",", ":")),
            "appext": json.dumps({"sfileMD5": "", "user_price": goods.price},
                                 separators=(",", ":")),
            "reportUserUin": self.sess.uin or self.sess.cookies.get(
                "openid", ""),
        }
        p.update(self._auth())
        r = self.http.get(BASE, params=p, headers=self._cookie_hdr(),
                          timeout=timeout)
        txt = r.text.strip()
        m = re.search(r"^\s*var\s+\w+\s*=\s*(\{.*\})\s*;?\s*$", txt, re.S)
        if m:
            txt = m.group(1)
        try:
            j = json.loads(txt)
        except Exception:
            raise DaoJuError(f"购买返回异常：{txt[:150]}")

        ret = str(j.get("ret") if j.get("ret") is not None else j.get("result", ""))
        if ret not in ("0", "1"):
            msg = j.get("msg") or j.get("sMsg") or f"ret={ret}"
            raise DaoJuError(msg)
        return j


# ---------------------------------------------------------------- 持久化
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
