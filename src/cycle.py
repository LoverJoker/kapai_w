from __future__ import annotations

from .config import CardName

# 卡牌轮转顺序（固定）：蓝 → 红 → 黄 → 蓝 …
CARD_ORDER: tuple[CardName, ...] = ("blue", "red", "yellow")


def card_steps(start: CardName, target: CardName) -> int:
    """从 start 起跳到 target 需要经过几步（同色为 0）。"""
    return (CARD_ORDER.index(target) - CARD_ORDER.index(start)) % len(CARD_ORDER)


def card_at(start: CardName, elapsed_s: float, period_s: float) -> CardName:
    """按起跳牌与经过时间，推算当前应显示的牌。"""
    if period_s <= 0:
        return start
    idx = int(max(0.0, elapsed_s) / period_s) % len(CARD_ORDER)
    base = CARD_ORDER.index(start)
    return CARD_ORDER[(base + idx) % len(CARD_ORDER)]


def is_card(name: str | None) -> bool:
    return name in CARD_ORDER
