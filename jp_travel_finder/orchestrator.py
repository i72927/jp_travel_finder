"""雙軌同步協調器：將前後一週機票、台日連假與多館多組房型整合為單一矩陣。"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Literal

from .flights.adapter import FlightSearchService
from .holidays_engine import HolidayEngine
from .models import DailyMatrixRow, TripSearchPlan
from .toyoko.adapter import ToyokoInnService


class TripOrchestrator:
    """同時驅動機票掃描、台日連假標記與東橫INN跨館多房型比對。"""

    def __init__(
        self,
        flight_service: FlightSearchService | None = None,
        toyoko_service: ToyokoInnService | None = None,
        holiday_engine: HolidayEngine | None = None,
    ) -> None:
        self.flight_service = flight_service or FlightSearchService()
        self.toyoko_service = toyoko_service or ToyokoInnService()
        self.holiday_engine = holiday_engine or HolidayEngine()

    async def run(self, plan: TripSearchPlan) -> list[DailyMatrixRow]:
        """回傳 [-flex_days .. +flex_days] 的完整同步比對矩陣。"""
        if not plan.flight.legs:
            raise ValueError("至少需要設定一段出發航程。")

        base_depart = plan.flight.legs[0].depart_date
        base_return = plan.flight.legs[-1].depart_date
        trip_nights = max(1, (base_return - base_depart).days)
        flex = plan.flight.flex_days
        offsets = list(range(-flex, flex + 1))

        # 1. 平行掃描前後 N 天機票 + 各出發日對應的多館東橫INN房態
        flight_task = asyncio.create_task(self.flight_service.scan_flex_window(plan.flight))
        hotel_tasks = {
            offset: asyncio.create_task(
                self.toyoko_service.check_itinerary_for_departure(
                    base_depart + timedelta(days=offset),
                    plan.stays,
                    plan.room_groups,
                )
            )
            for offset in offsets
        }

        flights_by_offset = await flight_task
        hotels_by_offset = {o: await t for o, t in hotel_tasks.items()}

        # 2. 一次性計算整個視窗的台日連假日曆
        win_start = base_depart - timedelta(days=flex)
        win_end = base_return + timedelta(days=flex)
        all_days = self.holiday_engine.get_range(win_start, win_end)
        day_map = {d.target_date: d for d in all_days}

        # 3. 組裝統一矩陣
        rows: list[DailyMatrixRow] = []
        for offset in offsets:
            dep = base_depart + timedelta(days=offset)
            ret = dep + timedelta(days=trip_nights)
            span_days = [
                day_map[dep + timedelta(days=i)]
                for i in range(trip_nights + 1)
                if (dep + timedelta(days=i)) in day_map
            ]
            overlap_peaks = sum(1 for d in span_days if d.overlap_level == "BOTH_PEAK")
            tw_tags = sorted(
                {
                    d.tw_span_label or d.tw_holiday_name
                    for d in span_days
                    if (d.tw_span_label or d.tw_holiday_name)
                }
            )
            jp_tags = sorted(
                {
                    d.jp_span_label or d.jp_holiday_name
                    for d in span_days
                    if (d.jp_span_label or d.jp_holiday_name)
                }
            )

            offers = flights_by_offset.get(offset, [])
            cheapest = offers[0] if offers else None

            seg_results = hotels_by_offset.get(offset, [])
            overall: Literal["FULL_MATCH", "PARTIAL", "SOLD_OUT", "UNVERIFIED"]
            if not seg_results:
                overall = "UNVERIFIED"
            elif all(s.status == "FULL_MATCH" for s in seg_results):
                overall = "FULL_MATCH"
            elif any(s.status == "SOLD_OUT" for s in seg_results) and not any(
                s.status in ("FULL_MATCH", "PARTIAL") for s in seg_results
            ):
                overall = "SOLD_OUT"
            elif all(s.status == "UNVERIFIED" for s in seg_results):
                overall = "UNVERIFIED"
            else:
                overall = "PARTIAL"

            rows.append(
                DailyMatrixRow(
                    offset_days=offset,
                    depart_date=dep,
                    return_date=ret,
                    holiday_summary=span_days,
                    overlap_peak_days=overlap_peaks,
                    tw_holiday_tags=tw_tags,
                    jp_holiday_tags=jp_tags,
                    flight_offers=offers,
                    cheapest_base_twd=cheapest.base_price_twd if cheapest else None,
                    cheapest_with_bag_twd=cheapest.total_with_bag_twd if cheapest else None,
                    cheapest_airline=cheapest.airline_name if cheapest else None,
                    hotel_segments=seg_results,
                    hotel_overall_status=overall,
                )
            )
        return rows
