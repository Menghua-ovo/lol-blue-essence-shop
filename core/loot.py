"""
LCU 战利品 / 开箱

为什么需要：
    道聚城买到的「神秘Q版图标」其实是一个**宝箱**（CHEST_xxx），
    买完只是进到战利品里（redeemableStatus=NOT_REDEEMABLE），
    必须用 LCU 的 loot craft 接口「开启」才会变成真正的图标。

    开箱接口：
        POST /lol-loot/v1/recipes/{lootId}_OPEN/craft?repeat={n}
        body: ["CHEST_372"]          ← 字符串数组，不是对象

    例：CHEST_372 → CHEST_372_OPEN → 随机得到 SUMMONER_ICON_4551
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from .lcu import LCU


@dataclass
class Chest:
    loot_id: str = ""
    name: str = ""
    count: int = 0
    status: str = ""
    icon: str = ""
    desc: str = ""

    @property
    def openable(self) -> bool:
        return bool(self.loot_id) and self.count > 0


@dataclass
class OpenResult:
    chest: Optional[Chest] = None
    ok: bool = False
    message: str = ""
    got: list[dict] = field(default_factory=list)   # 开出的东西


def list_chests(lcu: LCU) -> list[Chest]:
    """列出战利品里可开启的宝箱。"""
    try:
        loot = lcu.get("/lol-loot/v1/player-loot", timeout=40)
    except Exception:
        return []

    out: list[Chest] = []
    for it in loot or []:
        lid = str(it.get("lootId") or "")
        typ = str(it.get("type") or "").upper()
        cnt = int(it.get("count") or 0)
        if cnt <= 0:
            continue
        # 只要宝箱类
        if typ != "CHEST" and not lid.startswith("CHEST_"):
            continue
        # 排除不可开启的系统宝箱
        if lid in ("CHEST_champion_mastery", "CHEST_generic"):
            continue
        out.append(Chest(
            loot_id=lid,
            name=(it.get("localizedName") or it.get("itemDesc") or lid),
            count=cnt,
            status=str(it.get("redeemableStatus") or ""),
            icon=it.get("shadowPath") or it.get("splashPath") or "",
            desc=it.get("itemDesc") or "",
        ))
    return out


def open_chest(lcu: LCU, chest: Chest, repeat: int = 1) -> OpenResult:
    """开启一个宝箱。"""
    if not chest.openable:
        return OpenResult(chest, False, "没有可开启的宝箱")
    n = max(1, min(repeat, chest.count))
    recipe = f"{chest.loot_id}_OPEN"
    try:
        r = lcu.post(
            f"/lol-loot/v1/recipes/{recipe}/craft?repeat={n}",
            [chest.loot_id],            # 字符串数组！
            timeout=40)
    except Exception as e:
        return OpenResult(chest, False, f"{type(e).__name__}: {str(e)[:90]}")

    got = []
    for x in (r or {}).get("redeemed") or []:
        pl = x.get("playerLoot") or {}
        got.append({
            "name": pl.get("itemDesc") or pl.get("localizedName") or "",
            "lootId": pl.get("lootId") or "",
            "storeItemId": pl.get("storeItemId"),
            "icon": pl.get("splashPath") or pl.get("shadowPath") or "",
            "tags": pl.get("tags") or "",
        })

    names = "、".join(g["name"] for g in got if g["name"]) or "（无）"
    return OpenResult(chest, True, f"开出 {len(got)} 个：{names}", got)


def open_all(lcu: LCU, *, repeat_all: bool = True,
             on_progress: Optional[Callable[[int, int, OpenResult], None]] = None,
             should_stop: Optional[Callable[[], bool]] = None) -> list[OpenResult]:
    """一键开启战利品里所有宝箱。"""
    chests = list_chests(lcu)
    if not chests:
        return []

    total = len(chests)
    results: list[OpenResult] = []
    for i, c in enumerate(chests, 1):
        if should_stop and should_stop():
            break
        n = c.count if repeat_all else 1
        res = open_chest(lcu, c, repeat=n)
        results.append(res)
        if on_progress:
            on_progress(i, total, res)
    return results
