"""核心模組單元測試（不依賴外部網路，可直接在 CI 或本機快速驗證）。"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from datetime import date
from pathlib import Path

from jp_travel_finder.cache import SQLiteTTLCache
from jp_travel_finder.flights.adapter import FlightSearchService
from jp_travel_finder.flights.baggage_rules import resolve_baggage_pricing
from jp_travel_finder.holidays_engine import HolidayEngine
from jp_travel_finder.models import (
    FlightLeg,
    FlightQuery,
    RoomGroup,
    RoomTypeAvailability,
    StaySegment,
    TripSearchPlan,
)
from jp_travel_finder.orchestrator import TripOrchestrator
from jp_travel_finder.toyoko.adapter import ToyokoInnService
from jp_travel_finder.toyoko.branches_data import ToyokoBranchCatalog


class TestCoreModules(unittest.TestCase):
    def test_holiday_engine_merges_tw_and_jp_spans(self) -> None:
        engine = HolidayEngine()
        # 2026 年清明連假（4/3-4/6）與日本黃金週（5/2-5/6）
        days = engine.get_range(date(2026, 4, 1), date(2026, 5, 10))
        by_date = {d.target_date: d for d in days}

        self.assertIsNotNone(by_date[date(2026, 4, 4)].tw_span_label)
        self.assertEqual(by_date[date(2026, 4, 4)].overlap_level, "TW_ONLY")

        self.assertIsNotNone(by_date[date(2026, 5, 4)].jp_span_label)
        self.assertEqual(by_date[date(2026, 5, 4)].overlap_level, "JP_ONLY")

    def test_baggage_pricing_lcc_vs_fsc(self) -> None:
        is_lcc, inc, fee, total = resolve_baggage_pricing("IT", "台灣虎航", 9000, True)
        self.assertTrue(is_lcc)
        self.assertFalse(inc)
        self.assertGreater(fee, 0)
        self.assertEqual(total, 9000 + fee)

        is_lcc_br, inc_br, fee_br, total_br = resolve_baggage_pricing("BR", "長榮航空", 14000, True)
        self.assertFalse(is_lcc_br)
        self.assertTrue(inc_br)
        self.assertEqual(fee_br, 0)
        self.assertEqual(total_br, 14000)

    def test_sqlite_ttl_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SQLiteTTLCache(Path(tmp) / "test.db")
            cache.set("flights", {"k": 1}, {"price": 12345}, ttl_seconds=60)
            self.assertEqual(cache.get("flights", {"k": 1}), {"price": 12345})
            self.assertIsNone(cache.get("flights", {"k": 2}))

    def test_toyoko_multi_room_intersection(self) -> None:
        seg = StaySegment("東京都", "東横INN東京駅八重洲北口", "00269", offset_start_day=0, nights=2)
        groups = [
            RoomGroup("雙人禁煙", "double", smoking=False, adults=2, rooms=1),
            RoomGroup("單人禁煙", "single", smoking=False, adults=1, rooms=1),
        ]
        # 情境 1：兩組皆有房
        rooms_full = [
            RoomTypeAvailability("double", "禁煙ダブル", False, True, 12000, 2),
            RoomTypeAvailability("single", "禁煙シングル", False, True, 9000, 3),
        ]
        res_full = ToyokoInnService._evaluate_match(
            seg, date(2026, 12, 10), date(2026, 12, 12), groups, rooms_full, "demo", "https://example.com", None
        )
        self.assertEqual(res_full.status, "FULL_MATCH")
        self.assertEqual(res_full.missing_groups, [])

        # 情境 2：只有單人禁煙，缺雙人禁煙（即使有雙人吸煙也不應誤判）
        rooms_partial = [
            RoomTypeAvailability("double", "喫煙ダブル", True, True, 11500, 2),
            RoomTypeAvailability("single", "禁煙シングル", False, True, 9000, 3),
        ]
        res_partial = ToyokoInnService._evaluate_match(
            seg, date(2026, 12, 10), date(2026, 12, 12), groups, rooms_partial, "demo", "https://example.com", None
        )
        self.assertEqual(res_partial.status, "PARTIAL")
        self.assertEqual(res_partial.matched_groups, ["單人禁煙"])
        self.assertEqual(res_partial.missing_groups, ["雙人禁煙"])

    def test_full_orchestrator_15_day_open_jaw_multi_hotel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SQLiteTTLCache(Path(tmp) / "orch.db")
            orchestrator = TripOrchestrator(
                flight_service=FlightSearchService(cache=cache, mode="demo"),
                toyoko_service=ToyokoInnService(cache=cache, mode="demo"),
            )
            plan = TripSearchPlan(
                flight=FlightQuery(
                    trip_type="multi_city",
                    legs=[
                        FlightLeg("KHH", "KIX", date(2026, 4, 3)),
                        FlightLeg("NRT", "TPE", date(2026, 4, 8)),
                    ],
                    flex_days=7,
                    direct_only=False,
                    require_checked_bag=True,
                ),
                room_groups=[
                    RoomGroup("雙人禁煙", "double", smoking=False, adults=2, rooms=1),
                    RoomGroup("單人禁煙", "single", smoking=False, adults=1, rooms=1),
                ],
                stays=[
                    StaySegment("大阪府", "東横INN大阪なんば", "00321", offset_start_day=0, nights=2),
                    StaySegment("京都府", "東横INN京都四条烏丸", "00053", offset_start_day=2, nights=3),
                ],
            )
            rows = asyncio.run(orchestrator.run(plan))
            self.assertEqual(len(rows), 15)  # D-7 .. D+7
            center = [r for r in rows if r.offset_days == 0][0]
            self.assertGreater(len(center.flight_offers), 0)
            self.assertEqual(len(center.hotel_segments), 2)
            self.assertTrue(any("清明" in t or "兒童" in t for t in center.tw_holiday_tags))

    def test_branch_catalog_has_prefectures(self) -> None:
        cat = ToyokoBranchCatalog()
        prefs = cat.prefectures_with_branches()
        self.assertIn("東京都", prefs)
        self.assertIn("大阪府", prefs)
        self.assertGreater(len(cat.by_prefecture("東京都")), 0)


if __name__ == "__main__":
    unittest.main()
