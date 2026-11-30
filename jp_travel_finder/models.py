"""核心強型別資料模型（不依賴外部套件，原生支援 Python 3.10+）。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal


@dataclass(slots=True)
class FlightLeg:
    """單段航程（支援不同出發地與不同點進出）。"""

    origin: str  # 例如 "TPE", "KHH", "TSA"
    destination: str  # 例如 "KIX", "NRT", "HND", "FUK", "CTS"
    depart_date: date

    def to_dict(self) -> dict[str, Any]:
        return {
            "origin": self.origin.upper(),
            "destination": self.destination.upper(),
            "depart_date": self.depart_date.isoformat(),
        }


@dataclass(slots=True)
class FlightQuery:
    """機票查詢條件。"""

    trip_type: Literal["round_trip", "multi_city"]
    legs: list[FlightLeg]
    flex_days: int = 7  # 查詢日前後 N 天（預設前後一週 = 15 天）
    direct_only: bool = False  # True=僅直飛, False=可含轉機
    require_checked_bag: bool = True  # True=計算含 20-23kg 托運行李總價
    airlines: list[str] = field(default_factory=list)  # 空列表=查所有航空
    adults: int = 1
    currency: str = "TWD"


@dataclass(slots=True)
class FlightOffer:
    """單筆航空公司報價與時刻。"""

    airline_code: str
    airline_name: str
    is_lcc: bool
    stops: int  # 0=直飛, 1+=轉機次數
    outbound_depart: str  # 例如 "08:30"
    outbound_arrive: str  # 例如 "12:15"
    return_depart: str | None = None
    return_arrive: str | None = None
    duration_minutes: int = 0
    base_price_twd: int = 0
    checked_bag_included: bool = False
    estimated_bag_fee_twd: int = 0
    total_with_bag_twd: int = 0
    source: str = "demo"  # "serpapi" | "fast_flights" | "demo"
    booking_url: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DayHolidayInfo:
    """單日台灣與日本假日資訊。"""

    target_date: date
    tw_holiday_name: str | None = None
    tw_is_off: bool = False
    tw_is_makeup_workday: bool = False
    tw_span_label: str | None = None  # 若屬於 >=3 天連假則標記名稱
    jp_holiday_name: str | None = None
    jp_is_off: bool = False
    jp_span_label: str | None = None
    overlap_level: Literal["NONE", "TW_ONLY", "JP_ONLY", "BOTH_PEAK"] = "NONE"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["target_date"] = self.target_date.isoformat()
        return d


@dataclass(slots=True)
class RoomGroup:
    """單組東橫INN房型需求（可同時設定多組，例如雙人禁煙 + 單人禁煙）。"""

    label: str  # 例如 "雙人禁煙" / "單人禁煙"
    room_type: Literal["single", "double", "twin", "economy_double"]
    smoking: bool = False
    adults: int = 2
    rooms: int = 1


@dataclass(slots=True)
class StaySegment:
    """單段住宿行程（支援不同天移動到不同東橫INN分店）。"""

    prefecture: str  # 例如 "大阪府" / "京都府" / "東京都"
    branch_name: str  # 例如 "東横INN大阪なんば"
    toyoko_code: str  # 例如 "00269"
    rakuten_hotel_no: str | None = None
    offset_start_day: int = 0  # 相對於出發日的第幾天入住（0=首日）
    nights: int = 1


@dataclass(slots=True)
class RoomTypeAvailability:
    """特定房型之可訂狀態與價格。"""

    room_type: str
    room_name: str
    smoking: bool
    available: bool
    price_jpy: int | None = None
    remaining_rooms: int | None = None


@dataclass(slots=True)
class SegmentNightResult:
    """某一段住宿在特定入住期間的房態比對結果。"""

    segment: StaySegment
    checkin_date: date
    checkout_date: date
    status: Literal["FULL_MATCH", "PARTIAL", "SOLD_OUT", "UNVERIFIED"]
    matched_groups: list[str]
    missing_groups: list[str]
    available_room_types: list[RoomTypeAvailability]
    source: str  # "rakuten_api" | "toyoko_xhr" | "serpapi_hotels" | "deeplink_only" | "demo"
    official_search_url: str
    fallback_note: str | None = None


@dataclass(slots=True)
class DailyMatrixRow:
    """前後一週比對矩陣中的單一出發日綜合列。"""

    offset_days: int  # -7 .. +7
    depart_date: date
    return_date: date
    holiday_summary: list[DayHolidayInfo]
    overlap_peak_days: int
    tw_holiday_tags: list[str]
    jp_holiday_tags: list[str]
    flight_offers: list[FlightOffer]
    cheapest_base_twd: int | None
    cheapest_with_bag_twd: int | None
    cheapest_airline: str | None
    hotel_segments: list[SegmentNightResult]
    hotel_overall_status: Literal["FULL_MATCH", "PARTIAL", "SOLD_OUT", "UNVERIFIED"]


@dataclass(slots=True)
class TripSearchPlan:
    """完整同步查詢計畫。"""

    flight: FlightQuery
    room_groups: list[RoomGroup]
    stays: list[StaySegment]
