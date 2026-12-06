from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EvidenceGrade:
    grade: str
    executable_historical_evidence: bool
    reasons: tuple[str, ...]


def grade_historical_evidence(
    *, has_historical_bid_ask_depth: bool,
    has_historical_trades: bool,
    has_historical_mark_or_kline: bool,
    has_data_gaps: bool,
) -> EvidenceGrade:
    """Grade only observed data; never infer a missing order book."""
    if has_data_gaps:
        return EvidenceGrade("D", False, ("历史数据存在缺口",))
    if has_historical_bid_ask_depth:
        return EvidenceGrade("A", True, ("存在真实历史双边盘口及深度记录",))
    if has_historical_trades:
        return EvidenceGrade("B", False, ("存在历史成交记录，但缺少完整历史盘口",))
    if has_historical_mark_or_kline:
        return EvidenceGrade("C", False, ("仅有历史K线或Mark Price，不能验证可成交性",))
    return EvidenceGrade("D", False, ("没有可用的真实历史证据",))


def valid_order_book(book: dict[str, Any]) -> bool:
    bids, asks = book.get("bids"), book.get("asks")
    if not isinstance(bids, list) or not isinstance(asks, list) or not bids or not asks:
        return False
    try:
        best_bid = float(bids[0][0])
        best_ask = float(asks[0][0])
        return best_bid > 0 and best_ask > 0 and best_bid <= best_ask
    except (TypeError, ValueError, IndexError):
        return False
