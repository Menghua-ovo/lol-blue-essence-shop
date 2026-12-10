"""
购买引擎：批量下单，支持 dry-run、限速、降级重试。

作者：Github@menghua-ovo

关键的请求体格式（踩坑记录，别再改错）：
  POST /lol-purchase-widget/v2/purchaseItems
  {
    "items": [{
      "itemKey": {"inventoryType": "CHAMPION_SKIN", "itemId": 10011},
      "inventoryType": "CHAMPION_SKIN",
      "itemId": 10011,
      "quantity": 1,
      "purchaseCurrencyInfo": {
          "currencyType": "IP",
          "price": 2000,          # ★ 必须叫 price，叫 cost 会报 purchase.itemOrder.cost.required
          "purchasable": true
      }
    }]
  }

服务端最终会 POST 到 <storeUrl>/storefront/v3/purchase，由 LCU 把 items 转成 itemOrder，
itemOrder.cost 就是从这里的 price 来的。缺了 price 就会 400 BAD_ENTITY_PARAMETER。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from .catalog import Item
from .lcu import LCU


@dataclass
class BuyResult:
    item: Item
    ok: bool
    message: str = ""
    skipped: bool = False


def build_body(item: Item, *, currency: str = "IP") -> dict:
    price = item.price if currency == "IP" else (item.rp_price or item.price)
    return {
        "items": [{
            "itemKey": {"inventoryType": item.inv_type, "itemId": item.item_id},
            "inventoryType": item.inv_type,
            "itemId": item.item_id,
            "quantity": 1,
            "purchaseCurrencyInfo": {
                "currencyType": currency,
                "price": int(price),
                "purchasable": True,
            },
        }]
    }


def build_body_no_key(item: Item, *, currency: str = "IP") -> dict:
    """降级格式：不带 itemKey。"""
    price = item.price if currency == "IP" else (item.rp_price or item.price)
    return {
        "items": [{
            "inventoryType": item.inv_type,
            "itemId": item.item_id,
            "quantity": 1,
            "purchaseCurrencyInfo": {
                "currencyType": currency,
                "price": int(price),
                "purchasable": True,
            },
        }]
    }


def _explain(msg: str) -> str:
    """把服务端英文错误翻译成用户能看懂的话。"""
    low = msg.lower()
    if "alreadyowned" in low:
        return "已拥有，跳过"
    if "not_enough_currency" in low or "insufficient" in low:
        return "蓝色精粹不足"
    if "cost.required" in low:
        return "请求缺少价格字段（程序 bug，请反馈）"
    if "not available" in low or "notavailable" in low:
        return "当前不可购买"
    if "disabled" in low:
        return "商品已下架"
    if "requirement" in low or "prerequisite" in low:
        return "缺少前置（英雄/原皮肤）"
    return msg


def buy_one(lcu: LCU, item: Item, *, dry_run: bool = False,
            currency: str = "IP", timeout: float = 20.0) -> BuyResult:
    if dry_run:
        return BuyResult(item, True, f"[预演] 将花费 {item.price} 蓝色精粹", skipped=True)
    if item.owned:
        return BuyResult(item, True, "已拥有，跳过", skipped=True)

    try:
        lcu.purchase(build_body(item, currency=currency)["items"], timeout=timeout)
        return BuyResult(item, True, "购买成功")
    except Exception as e1:
        msg1 = str(e1)
        if "alreadyOwned" in msg1 or "already owned" in msg1.lower():
            item.owned = True
            return BuyResult(item, True, "已拥有，跳过", skipped=True)

        # 连接类错误：不要立刻重试，交给上层重连后再试
        if _is_conn_error(msg1):
            return BuyResult(item, False, "客户端无响应（已断连）", skipped=False)

        # 业务错误：用降级格式再试一次
        try:
            lcu.purchase(build_body_no_key(item, currency=currency)["items"],
                         timeout=timeout)
            return BuyResult(item, True, "购买成功（降级格式）")
        except Exception as e2:
            msg2 = str(e2)
            if _is_conn_error(msg2):
                return BuyResult(item, False, "客户端无响应（已断连）")
            return BuyResult(item, False, _explain(msg2))


def _is_conn_error(msg: str) -> bool:
    """判断是否为「连不上/超时」这类连接问题（不是业务失败）。"""
    low = msg.lower()
    return any(k in low for k in (
        "read timed out", "connection aborted", "connection refused",
        "failed to establish", "max retries", "newconnectionerror",
        "remote end closed", "10061", "10054", "timeout", "timed out",
    ))


def wait_client_back(lcu_holder: dict, max_wait: float = 45.0,
                     allow_restart: bool = True,
                     on_notice: Optional[Callable[[str], None]] = None) -> bool:
    """客户端断连后等待恢复。顺序：重建 Session → 重新发现 → 软重启 Ux。"""

    def note(m):
        if on_notice:
            on_notice(m)

    import time as _t
    from .lcu import (LCU as _LCU, ClientNotFound as _CNF,
                      restart_ux, wait_ux_back)

    # 1) 先原地等一会儿（很多情况下只是这一笔慢）
    deadline = _t.time() + max_wait * 0.4
    while _t.time() < deadline:
        cur = lcu_holder.get("lcu")
        if cur is not None:
            try:
                cur.reset_session()
            except Exception:
                pass
            if cur.ping(timeout=4):
                lcu_holder["lcu"] = cur
                return True
        try:
            fresh = _LCU()
            if fresh.ping(timeout=4):
                lcu_holder["lcu"] = fresh
                return True
        except _CNF:
            pass
        except Exception:
            pass
        _t.sleep(2.0)

    if not allow_restart:
        return False

    # 2) 还是不行 → 软重启客户端 Ux 进程
    note("LCU 卡死，正在自动重启客户端界面（不会退出登录，不会关闭客户端）…")
    if not restart_ux():
        note("重启 UI 失败（可能权限不足，可手动点「重启界面」）")
        return False

    if wait_ux_back(max_wait * 1.8):
        try:
            lcu_holder["lcu"] = _LCU()
        except Exception:
            return False
        note("客户端界面已重启，继续购买")
        return True

    note("客户端重启后仍未恢复，可尝试手动点「重启界面」")
    return False


def buy_many(
    lcu: LCU,
    items: list[Item],
    *,
    dry_run: bool = False,
    delay: float = 0.8,
    currency: str = "IP",
    batch_size: int = 8,
    on_progress: Optional[Callable[[int, int, BuyResult], None]] = None,
    should_stop: Optional[Callable[[], bool]] = None,
    on_reconnect: Optional[Callable[[str], None]] = None,
) -> list[BuyResult]:
    """顺序下单，自动按批处理。

    LCU 的 purchase 服务在连续下单约 7~9 笔后会**僵死**（端口仍在监听但不再响应），
    只能重启 LeagueClientUx 才能恢复。所以这里主动分批：

        每批 batch_size 笔（默认 8）→ 休息 2 秒
        → 重启 Ux 等它回来（避免撞上僵死）
        → 继续下一批

    另外每笔之前做余额预检：LCU 对「余额不足」只会返回一个笼统的 500，
    与其白跑一趟还浪费时间，不如本地先算好直接跳过。
    """
    results: list[BuyResult] = []
    total = len(items)
    holder = {"lcu": lcu}
    idx = 0
    attempt = 0
    batch_count = 0
    balance: Optional[int] = None

    def note(m):
        if on_reconnect:
            on_reconnect(m)

    def read_balance() -> Optional[int]:
        try:
            w = holder["lcu"].wallet()
            return int(w.get("lol_blue_essence") or w.get("IP") or 0)
        except Exception:
            return None

    def ensure_healthy() -> bool:
        cur = holder.get("lcu")
        if cur is not None and cur.ping(timeout=4):
            return True
        return wait_client_back(holder, 40.0, allow_restart=True, on_notice=note)

    if not dry_run:
        balance = read_balance()

    while idx < total:
        if should_stop and should_stop():
            break

        # ---- 到达批边界：主动重启，避免撞上僵死（预演不需要重启）----
        if not dry_run and batch_count and batch_count % batch_size == 0:
            note(f"已完成 {batch_count} 笔，重启客户端界面以防卡死"
                 "（不会退出登录，不会关闭客户端）…")
            time.sleep(2.0)
            from .lcu import restart_ux, wait_ux_back
            if restart_ux() and wait_ux_back(90):
                try:
                    holder["lcu"] = LCU()
                except Exception:
                    pass
                note("已就绪，继续下一批")
                if not dry_run:
                    balance = read_balance()
            else:
                note("重启未成功，尝试继续（可能会失败）")
                ensure_healthy()

        it = items[idx]

        # ---- 余额预检 ----
        if not dry_run and balance is not None and it.price > balance:
            results.append(BuyResult(it, False, "蓝色精粹不足，已跳过"))
            if on_progress:
                on_progress(len(results), total, results[-1])
            idx += 1
            attempt = 0
            continue

        res = buy_one(holder["lcu"], it, dry_run=dry_run,
                      currency=currency, timeout=15.0)

        if not res.ok and _is_conn_error(res.message):
            attempt += 1
            note(f"客户端无响应，正在恢复…（第 {attempt} 次）")
            if attempt <= 2 and ensure_healthy():
                note("已恢复，继续购买")
                if not dry_run:
                    balance = read_balance()
                continue
            results.append(BuyResult(it, False, "客户端无响应，已跳过"))
            if on_progress:
                on_progress(len(results), total, results[-1])
            idx += 1
            attempt = 0
            continue

        # 成功一笔就扣掉余额
        if res.ok and not res.skipped and not dry_run and balance is not None:
            balance = max(0, balance - it.price)

        attempt = 0
        idx += 1
        batch_count += 1
        results.append(res)
        if res.ok and not res.skipped:
            it.owned = True
        if on_progress:
            on_progress(idx, total, res)
        if not dry_run and idx < total:
            time.sleep(max(0.0, delay))

    return results
