"""台日航線常見航空公司托運行李規則與廉航加價估算表。

說明：Google Flights API（包含 SerpApi 與 fast-flights）的 bags 參數僅對應隨身行李，
無法直接篩選廉航托運行李加價；因此透過航空公司規則表補算含 20-23kg 托運行李總價。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AirlineBaggageRule:
    code: str
    name: str
    is_lcc: bool
    checked_bag_included: bool
    est_roundtrip_bag_fee_twd: int  # 來回 20kg 托運行李估算參考價（新台幣）


AIRLINE_RULES: dict[str, AirlineBaggageRule] = {
    # 傳統航空（FSC：通常含 1-2 件 23kg 托運行李）
    "BR": AirlineBaggageRule("BR", "長榮航空 EVA Air", False, True, 0),
    "CI": AirlineBaggageRule("CI", "中華航空 China Airlines", False, True, 0),
    "JX": AirlineBaggageRule("JX", "星宇航空 STARLUX", False, True, 0),
    "JL": AirlineBaggageRule("JL", "日本航空 Japan Airlines", False, True, 0),
    "NH": AirlineBaggageRule("NH", "全日空 ANA", False, True, 0),
    "CX": AirlineBaggageRule("CX", "國泰航空 Cathay Pacific", False, True, 0),
    # 廉價航空（LCC：基本票價通常不含托運，估算來回 20kg 加購費）
    "IT": AirlineBaggageRule("IT", "台灣虎航 Tigerair Taiwan", True, False, 2400),
    "MM": AirlineBaggageRule("MM", "樂桃航空 Peach Aviation", True, False, 2500),
    "TR": AirlineBaggageRule("TR", "酷航 Scoot", True, False, 2600),
    "GK": AirlineBaggageRule("GK", "捷星日本 Jetstar Japan", True, False, 2400),
    "FD": AirlineBaggageRule("FD", "亞洲航空 AirAsia", True, False, 2400),
    "SL": AirlineBaggageRule("SL", "泰國獅子航空 Thai Lion Air", True, False, 2200),
    "OD": AirlineBaggageRule("OD", "峇迪航空 Batik Air", True, False, 2200),
}


def resolve_baggage_pricing(
    airline_code: str,
    airline_name: str,
    base_price_twd: int,
    require_checked_bag: bool,
) -> tuple[bool, bool, int, int]:
    """回傳 (is_lcc, checked_bag_included, est_bag_fee_twd, total_with_bag_twd)。"""
    code = airline_code.upper().strip()
    rule = AIRLINE_RULES.get(code)
    if rule is None:
        # 未知航空公司：以名稱關鍵字粗略判別廉航，否則預設為傳統航空
        lcc_keywords = ("tiger", "peach", "scoot", "jetstar", "airasia", "zipair", "虎航", "樂桃", "酷航", "捷星")
        is_lcc = any(k in airline_name.lower() for k in lcc_keywords)
        included = not is_lcc
        fee = 2400 if (is_lcc and require_checked_bag) else 0
        return is_lcc, included, fee, base_price_twd + fee

    fee = rule.est_roundtrip_bag_fee_twd if (require_checked_bag and not rule.checked_bag_included) else 0
    return rule.is_lcc, rule.checked_bag_included, fee, base_price_twd + fee
