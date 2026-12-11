"""
道聚城批量购买引擎

相比 LCU 通道的优势：
    · 走 Web 接口，不占 LCU 的 purchase 服务
    · **不存在「买 8 个就僵死」的问题**
    · 有频率限制（返回「系统繁忙」），用退避重试处理

错误处理：
    -6113 / "已经拥有"     → 跳过，标记已拥有
    "系统繁忙"/"人数过多"    → 退避重试（最多 3 次，间隔递增）
    其他                    → 记失败，继续下一个
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .daoju import DaoJu, DaoJuError, Goods


@dataclass
class BuyResult:
    offer: object = None
    ok: bool = False
    skipped: bool = False
    message: str = ""
    quantity: int = 1
    # 道聚城说余额不足（可能是没绑角色导致的误报）
    balance_short: bool = False


def _is_busy(msg: str) -> bool:
    """限流/繁忙类错误，重试有意义。"""
    return any(k in msg for k in ("系统繁忙", "人数过多", "稍后再试", "繁忙",
                                  "请稍后", "-990512", "-9905"))


def _is_fatal(msg: str) -> bool:
    """明确失败，重试无用。"""
    return any(k in msg for k in ("不支持该支付方式", "不支持三级代币",
                                  "不支持免费支付", "登录态"))


def _needs_client_restart(msg: str) -> bool:
    """客户端购买服务进入异常状态，重启 Ux 才能恢复。"""
    m = msg or ""
    return ("RPC_ERROR" in m or "HTTP 500" in m
            or "httpStatus" in m and "500" in m
            or "purchase" in m.lower() and "error" in m.lower())


def _is_balance(msg: str) -> bool:
    """道聚城说余额不足。

    注意：没绑定角色时道聚城也会报这个，所以不能当成真没钱，
    要先用客户端试一下。
    """
    return ("余额不足" in msg or "余额不够" in msg
            or "-61374" in msg or "-9904" in msg)


def _is_owned(msg: str) -> bool:
    return ("已经拥有" in msg or "已拥有" in msg or "already" in msg.lower()
            or "-6113" in msg)


_FALLBACK_HINTS = (
    "角色列表为空", "未查询到您的角色", "请先绑定角色",
    "不支持金币支付", "不支持该支付方式", "价格检查错误",
    "配置不支持", "该道具不支持",
)


def _try_lcu_fallback(lcu, offer, quantity: int, why: str):
    """道聚城失败时改用客户端接口买同名商品。

    返回 BuyResult 表示已尝试；None 表示没有保底可用。
    """
    it = getattr(offer, "fallback_item", None)
    if it is None:
        return None
    if lcu is None:
        return BuyResult(offer, False, False,
                         f"{why}（客户端未连接，无法保底）", quantity)
    try:
        from .purchase import buy_one as lcu_buy_one
        r = lcu_buy_one(lcu, it, dry_run=False, timeout=15.0)
    except Exception as e:
        return BuyResult(offer, False, False,
                         f"{why}；客户端保底失败：{type(e).__name__}", quantity)
    if r.ok and not r.skipped:
        offer.owned = True
        return BuyResult(offer, True, False,
                         "道聚城不可用，已用客户端购买成功", quantity)
    if r.skipped:
        offer.owned = True
        return BuyResult(offer, True, True, "已拥有，跳过", quantity)
    return BuyResult(offer, False, False,
                     f"{why}；客户端保底失败：{getattr(r,'message','')}", quantity)


def buy_one(dao: DaoJu, offer, *, quantity: int = 1,
            dry_run: bool = False, retries: int = 5,
            lcu=None, dao_dead: bool = False) -> BuyResult:
    """买一个商品。

    按 offer.source 分流：
        daoju → 道聚城 Web 接口（不卡死，快速）
        lcu   → 客户端 LCU purchase（2000 精粹炫彩只能这样买）
    """
    if dry_run:
        total = offer.price * quantity
        src = getattr(offer, "source_label", "")
        tag = f"（{src}）" if src else ""
        return BuyResult(offer, True, False,
                         f"[预演] 将花费 {total} 蓝色精粹{tag}", quantity)

    # ---- LCU 通道 ----
    if getattr(offer, "source", "daoju") == "lcu":
        if lcu is None:
            return BuyResult(offer, False, False, "客户端未连接，无法购买该项", quantity)
        try:
            from .purchase import buy_one as lcu_buy_one
            r = lcu_buy_one(lcu, offer.lcu_item, dry_run=False, timeout=15.0)
            offer.owned = bool(r.ok and not r.skipped) or offer.owned
            return BuyResult(offer, r.ok, r.skipped, r.message, quantity)
        except Exception as e:
            return BuyResult(offer, False, False,
                             f"{type(e).__name__}: {str(e)[:80]}", quantity)

    # ---- 熔断：道聚城已确认余额不足，本批不再试它 ----
    if dao_dead and getattr(offer, "fallback_item", None) is not None:
        fb = _try_lcu_fallback(lcu, offer, quantity, "道聚城余额不足")
        if fb is not None:
            return fb

    # ---- 道聚城没角色 → 优先用客户端（客户端不需要 roleid）----
    no_role = not (dao is not None
                   and getattr(dao.sess, "role_id", ""))
    if no_role and dao is not None and lcu is not None:
        # 顺手试一下：用客户端账号 ID 当 roleid（有些账号这样能过）
        try:
            su = lcu.summoner()
            aid = su.get("accountId") or su.get("summonerId")
            if aid and not getattr(dao.sess, "role_id", ""):
                dao.sess.role_id = str(aid)
        except Exception:
            pass
    if no_role and getattr(offer, "fallback_item", None) is not None:
        fb = _try_lcu_fallback(lcu, offer, quantity, "道聚城未绑定角色")
        if fb is not None and (fb.ok or fb.skipped):
            return fb
        # 保底没成，继续试着走道聚城

    # ---- 道聚城通道 ----
    last = ""
    for attempt in range(retries):
        try:
            dao.buy(offer.goods, quantity=quantity)
            offer.owned = True
            return BuyResult(offer, True, False, "购买成功", quantity)
        except DaoJuError as e:
            msg = str(e)
            last = msg
            if _is_owned(msg):
                offer.owned = True
                return BuyResult(offer, True, True, "已拥有，跳过", quantity)
            if _is_fatal(msg):
                return BuyResult(offer, False, False, msg, quantity)
            if _is_busy(msg) and attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            # 道聚城这条路走不通 → 试试客户端保底
            fb = _try_lcu_fallback(lcu, offer, quantity, msg)
            if fb is not None:
                fb.balance_short = _is_balance(msg)
                return fb
            # 没绑角色时道聚城会误报余额不足，给用户说明白
            show = msg
            if _is_balance(msg) and no_role:
                show = ("道聚城报「余额不足」（该账号未绑定角色，属误报）"
                        "；客户端也未能买到")
            return BuyResult(offer, False, False, show, quantity,
                             balance_short=_is_balance(msg))
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            return BuyResult(offer, False, False, last, quantity)
    return BuyResult(offer, False, False, last or "未知错误", quantity)


def _safe_wallet(lcu, timeout: float = 6.0):
    """安全读精粹余额（客户端死了就返回 None）。"""
    if lcu is None:
        return None
    try:
        w = lcu.wallet(timeout=timeout)
        v = w.get("lol_blue_essence")
        return int(v) if v is not None else None
    except Exception:
        return None


def _restart_client(lcu_holder: dict, note, reason: str = "") -> bool:
    """恢复客户端连接。**优先重连，绝不轻易杀进程。**

    顺序：
        1. 重新发现 LCU（客户端重登后端口/token 会变）→ 能 ping 通就用它
        2. 还不通 → 调 restart_ux()（它内部有健康检查 + 90 秒年龄保护）
        3. 等 Ux 回来
    """
    # ---------- 1. 先尝试重新连接（不杀任何进程）----------
    try:
        from .lcu import LCU as _L
        try:
            probe = _L(wait=6)
            if probe.ping(timeout=6):
                lcu_holder["lcu"] = probe
                note("已重新连上客户端（无需重启）")
                return True
        except Exception:
            pass
    except Exception:
        pass

    # ---------- 2. 确实连不上，才考虑重启（内部有保护）----------
    try:
        from .lcu import restart_ux, wait_ux_back
        if reason:
            note(f"{reason}，尝试重启客户端界面…")
        else:
            note("尝试重启客户端界面…")
        did = restart_ux()
        if not did:
            # 没有可安全重启的进程（比如刚登录的），只等它自己好
            note("客户端可能是刚启动的，先不动它，等待恢复…")
        if wait_ux_back(60):
            from .lcu import LCU as _L
            lcu_holder["lcu"] = _L()
            note("客户端已恢复")
            return True
        note("客户端仍未就绪")
    except Exception as e:
        note(f"恢复客户端失败：{type(e).__name__}")
    return False


def buy_many(
    dao: DaoJu,
    offers: list,
    *,
    dry_run: bool = False,
    delay: float = 0.7,
    quantity: int = 1,
    lcu=None,
    batch_size: int = 4,          # 兼容旧调用，已不再用于主动重启
    on_progress: Optional[Callable[[int, int, BuyResult], None]] = None,
    should_stop: Optional[Callable[[], bool]] = None,
    on_reconnect: Optional[Callable[[str], None]] = None,
) -> list[BuyResult]:
    """顺序下单，自动按通道分流。

    重启策略（v2.8.0 起）：
        不主动重启。只有某笔真的失败（RPC_ERROR / 500 / 断连）才考虑：
            ① 先原地重试 2 次（不碰客户端）
            ② 仍失败 → 重启客户端一次，然后再试
        且有冷却（COOLDOWN 秒内不重复重启）和上限（一批最多 MAX_RESTARTS 次），
        避免把客户端本身拖死。
    """
    results: list[BuyResult] = []
    total = len(offers)
    lcu_holder = {"lcu": lcu}
    lcu_done = 0
    balance = None
    dao_dead = False          # 道聚城余额不足熔断
    short_streak = 0
    # 重启闸门
    COOLDOWN = 90.0           # 两次重启之间至少间隔（秒）
    MAX_RESTARTS = 3          # 一批最多重启次数
    last_restart = [0.0]
    restarts = [0]

    def try_restart(reason: str) -> bool:
        """受冷却与次数限制的重启。返回是否真的重启并成功。"""
        if _needs_client_restart_disabled:
            return False
        if restarts[0] >= MAX_RESTARTS:
            note(f"{reason}，但本批已重启 {restarts[0]} 次，不再重启，继续尝试")
            return False
        gap = time.time() - last_restart[0]
        if last_restart[0] and gap < COOLDOWN:
            note(f"{reason}，{COOLDOWN - gap:.0f}s 前刚重启过，先不重启，直接重试")
            return False
        restarts[0] += 1
        last_restart[0] = time.time()
        return _restart_client(lcu_holder, note, reason)

    _needs_client_restart_disabled = False

    def note(m):
        if on_reconnect:
            on_reconnect(m)

    if not dry_run and lcu is not None:
        try:
            w = lcu.wallet()
            balance = int(w.get("lol_blue_essence") or 0)
        except Exception:
            balance = None

    for i, o in enumerate(offers, 1):
        if should_stop and should_stop():
            break

        src = getattr(o, "source", "daoju")
        # 注意：不再做「每 N 笔主动重启」。频繁重启会把客户端拖死。

        q = int(getattr(o, "cart_qty", quantity) or 1)
        res = buy_one(dao, o, quantity=q, dry_run=dry_run,
                      lcu=lcu_holder.get("lcu"), dao_dead=dao_dead)

        # 余额不足：先判断是「真的没钱」还是「道聚城误报」
        if getattr(res, "balance_short", False):
            short_streak += 1
            price = int(getattr(o, "price", 0) or 0)
            bal = _safe_wallet(lcu_holder.get("lcu"), timeout=6.0)
            if bal is not None and price and bal < price:
                # 真没钱了 → 整批立刻停止，别再一条条白等
                left = total - i
                note(f"精粹不足：余额 {bal}，需要 {price}。"
                     f"本批剩余 {left} 项不再尝试（已买到的不会丢）")
                results.append(res)          # 当前这笔也记下来
                if on_progress:
                    on_progress(i, total, res)
                for rest in offers[i:]:
                    results.append(BuyResult(
                        rest, False, True,
                        f"精粹不足（余额 {bal}），未购买", 1))
                if on_progress:
                    on_progress(total, total, results[-1])
                return results
            if short_streak >= 2 and not dao_dead:
                dao_dead = True
                if bal is not None and price and bal >= price:
                    note(f"道聚城报余额不足，但客户端余额 {bal} 足够 —— "
                         f"多半是道聚城未绑定角色。本批改走客户端；"
                         f"建议点「登录」里的「立即绑定」绑一次")
                else:
                    note("道聚城连续报余额不足，本批改为只用客户端购买")
        else:
            short_streak = 0

        # 保底购买也算客户端下单（否则永远不会触发重启）
        if "客户端" in (res.message or ""):
            lcu_done += 1

        # 失败处理：先原地重试（不碰客户端），仍不行才考虑重启一次
        if (not res.ok and not res.skipped
                and _needs_client_restart(res.message)):
            qq = int(getattr(o, "cart_qty", q) or q)
            # ① 原地重试 2 次，间隔 2s / 4s
            for _try in range(2):
                note(f"客户端暂时异常，{2 * (_try + 1)}s 后原地重试"
                     f"（{_try + 1}/2）…")
                time.sleep(2.0 * (_try + 1))
                res = buy_one(dao, o, quantity=qq, dry_run=dry_run,
                              lcu=lcu_holder.get("lcu"), dao_dead=dao_dead)
                if res.ok or res.skipped:
                    break
            # ② 还不行 → 受闸门限制地重启一次，再试
            if not res.ok and not res.skipped:
                if try_restart("客户端确实卡住了"):
                    res = buy_one(dao, o, quantity=qq, dry_run=dry_run,
                                  lcu=lcu_holder.get("lcu"),
                                  dao_dead=dao_dead)
                else:
                    # 不重启也给最后一次机会
                    res = buy_one(dao, o, quantity=qq, dry_run=dry_run,
                                  lcu=lcu_holder.get("lcu"),
                                  dao_dead=dao_dead)
            if res.ok:
                lcu_done += 1

        # 纯断连（超时/无响应）：等它自己回来，不重启
        if (not res.ok and not res.skipped
                and any(k in res.message for k in
                        ("timed out", "10061", "10054", "无响应", "Connection"))):
            note("客户端无响应，等待它自己恢复…")
            try:
                from .purchase import wait_client_back
                if wait_client_back(lcu_holder, 15.0):
                    note("已恢复，重试")
                    res = buy_one(dao, o,
                                  quantity=int(getattr(o, "cart_qty", 1) or 1),
                                  dry_run=dry_run,
                                  lcu=lcu_holder.get("lcu"),
                                  dao_dead=dao_dead)
            except Exception:
                pass

        if src == "lcu":
            lcu_done += 1

        results.append(res)
        if on_progress:
            on_progress(i, total, res)
        if not dry_run and i < total:
            time.sleep(max(0.0, delay))
    return results
