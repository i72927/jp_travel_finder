"""機票查詢雙引擎適配器（SerpApi Google Flights + fast-flights + 離線示範模式）。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

from ..cache import SQLiteTTLCache
from ..models import FlightLeg, FlightOffer, FlightQuery
from .baggage_rules import AIRLINE_RULES, resolve_baggage_pricing

try:
    import httpx  # type: ignore
except ImportError:
    httpx = None


class FlightSearchService:
    """整合多點進出、前後 7 天非同步掃描、托運行李補算與 SQLite 快取。"""

    def __init__(
        self,
        cache: SQLiteTTLCache | None = None,
        serpapi_key: str | None = None,
        mode: str = "auto",  # "auto" | "serpapi" | "fast_flights" | "demo"
        max_concurrency: int = 3,
    ) -> None:
        self.cache = cache or SQLiteTTLCache()
        self.serpapi_key = serpapi_key or os.getenv("SERPAPI_API_KEY", "").strip()
        self.mode = mode
        self.max_concurrency = max_concurrency

    def _effective_mode(self) -> str:
        if self.mode != "auto":
            return self.mode
        if self.serpapi_key and httpx is not None:
            return "serpapi"
        try:
            import fast_flights  # type: ignore  # noqa: F401

            return "fast_flights"
        except ImportError:
            return "demo"

    @staticmethod
    def shift_query(query: FlightQuery, offset_days: int) -> FlightQuery:
        """將整組航程（包含來回或多點進出）同步平移 offset_days 天。"""
        shifted_legs = [
            FlightLeg(
                origin=leg.origin.upper(),
                destination=leg.destination.upper(),
                depart_date=leg.depart_date + timedelta(days=offset_days),
            )
            for leg in query.legs
        ]
        return FlightQuery(
            trip_type=query.trip_type,
            legs=shifted_legs,
            flex_days=query.flex_days,
            direct_only=query.direct_only,
            require_checked_bag=query.require_checked_bag,
            airlines=list(query.airlines),
            adults=query.adults,
            currency=query.currency,
        )

    async def scan_flex_window(
        self, query: FlightQuery
    ) -> dict[int, list[FlightOffer]]:
        """非同步掃描 [-flex_days .. +flex_days] 共 (2*flex_days + 1) 組出發日。"""
        sem = asyncio.Semaphore(self.max_concurrency)
        offsets = list(range(-query.flex_days, query.flex_days + 1))

        async def _worker(offset: int) -> tuple[int, list[FlightOffer]]:
            async with sem:
                shifted = self.shift_query(query, offset)
                offers = await self.search_single(shifted)
                return offset, offers

        pairs = await asyncio.gather(*[_worker(o) for o in offsets])
        return dict(pairs)

    async def search_single(self, query: FlightQuery) -> list[FlightOffer]:
        """查詢單一日期組合，優先命中 SQLite 1 小時快取。"""
        engine = self._effective_mode()
        cache_params = {
            "engine": engine,
            "trip_type": query.trip_type,
            "legs": [leg.to_dict() for leg in query.legs],
            "direct_only": query.direct_only,
            "require_checked_bag": query.require_checked_bag,
            "airlines": sorted(query.airlines),
            "adults": query.adults,
            "currency": query.currency,
        }
        cached = self.cache.get("flights", cache_params)
        if cached is not None:
            return [FlightOffer(**item) for item in cached]

        if engine == "serpapi":
            offers = await self._search_serpapi(query)
        elif engine == "fast_flights":
            offers = await self._search_fast_flights(query)
        else:
            offers = self._generate_demo_offers(query)

        # 套用航空公司與直飛/轉機篩選
        if query.direct_only:
            offers = [o for o in offers if o.stops == 0]
        if query.airlines:
            allowed = {a.upper() for a in query.airlines}
            offers = [o for o in offers if o.airline_code.upper() in allowed]

        offers.sort(
            key=lambda o: o.total_with_bag_twd if query.require_checked_bag else o.base_price_twd
        )
        self.cache.set("flights", cache_params, [o.to_dict() for o in offers], ttl_seconds=3600)
        return offers

    async def _search_serpapi(self, query: FlightQuery) -> list[FlightOffer]:
        """呼叫 SerpApi Google Flights API（支援來回與 multi_city_json）。"""
        if httpx is None or not self.serpapi_key:
            return self._generate_demo_offers(query)

        params: dict[str, Any] = {
            "engine": "google_flights",
            "api_key": self.serpapi_key,
            "currency": query.currency,
            "hl": "zh-tw",
            "adults": query.adults,
            "stops": 1 if query.direct_only else 0,  # 1=Nonstop only, 0=Any
        }
        if query.airlines:
            params["include_airlines"] = ",".join(a.upper() for a in query.airlines)

        if query.trip_type == "round_trip" and len(query.legs) >= 2:
            params["type"] = 1
            params["departure_id"] = query.legs[0].origin.upper()
            params["arrival_id"] = query.legs[0].destination.upper()
            params["outbound_date"] = query.legs[0].depart_date.isoformat()
            params["return_date"] = query.legs[1].depart_date.isoformat()
        else:
            params["type"] = 3
            params["multi_city_json"] = json.dumps(
                [
                    {
                        "departure_id": leg.origin.upper(),
                        "arrival_id": leg.destination.upper(),
                        "date": leg.depart_date.isoformat(),
                    }
                    for leg in query.legs
                ]
            )

        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.get("https://serpapi.com/search.json", params=params)
            resp.raise_for_status()
            data = resp.json()

        raw_groups = data.get("best_flights", []) + data.get("other_flights", [])
        search_url = data.get("search_metadata", {}).get("google_flights_url", "")
        offers: list[FlightOffer] = []
        for item in raw_groups:
            segs = item.get("flights", [])
            if not segs:
                continue
            first_seg = segs[0]
            last_seg = segs[-1]
            airline_name = first_seg.get("airline", "Unknown")
            flight_no = first_seg.get("flight_number", "")
            airline_code = flight_no.split(" ")[0][:2].upper() if flight_no else "XX"
            base_price = int(item.get("price", 0) or 0)
            stops = max(0, len(segs) - 1)
            is_lcc, bag_inc, bag_fee, total_price = resolve_baggage_pricing(
                airline_code, airline_name, base_price, query.require_checked_bag
            )
            offers.append(
                FlightOffer(
                    airline_code=airline_code,
                    airline_name=airline_name,
                    is_lcc=is_lcc,
                    stops=stops,
                    outbound_depart=first_seg.get("departure_airport", {}).get("time", ""),
                    outbound_arrive=last_seg.get("arrival_airport", {}).get("time", ""),
                    duration_minutes=int(item.get("total_duration", 0) or 0),
                    base_price_twd=base_price,
                    checked_bag_included=bag_inc,
                    estimated_bag_fee_twd=bag_fee,
                    total_with_bag_twd=total_price,
                    source="serpapi",
                    booking_url=search_url,
                )
            )
        return offers

    async def _search_fast_flights(self, query: FlightQuery) -> list[FlightOffer]:
        """呼叫開源免費 fast-flights 套件（若解析失敗自動安全降級至示範資料）。"""
        try:
            from fast_flights import FlightData, Passengers, get_flights  # type: ignore

            flight_data = [
                FlightData(
                    date=leg.depart_date.isoformat(),
                    from_airport=leg.origin.upper(),
                    to_airport=leg.destination.upper(),
                )
                for leg in query.legs
            ]
            trip_arg = "round-trip" if query.trip_type == "round_trip" else "multi-city"
            result = await asyncio.to_thread(
                get_flights,
                flight_data=flight_data,
                trip=trip_arg,
                seat="economy",
                passengers=Passengers(adults=query.adults),
            )
            offers: list[FlightOffer] = []
            for f in getattr(result, "flights", []):
                price_digits = "".join(ch for ch in str(getattr(f, "price", "0")) if ch.isdigit())
                base_price = int(price_digits) if price_digits else 0
                airline_name = str(getattr(f, "name", "Unknown"))
                airline_code = self._guess_airline_code(airline_name)
                stops_raw = getattr(f, "stops", 0)
                stops = int(stops_raw) if isinstance(stops_raw, int) else (0 if "nonstop" in str(stops_raw).lower() else 1)
                is_lcc, bag_inc, bag_fee, total_price = resolve_baggage_pricing(
                    airline_code, airline_name, base_price, query.require_checked_bag
                )
                offers.append(
                    FlightOffer(
                        airline_code=airline_code,
                        airline_name=airline_name,
                        is_lcc=is_lcc,
                        stops=stops,
                        outbound_depart=str(getattr(f, "departure", "")),
                        outbound_arrive=str(getattr(f, "arrival", "")),
                        duration_minutes=0,
                        base_price_twd=base_price,
                        checked_bag_included=bag_inc,
                        estimated_bag_fee_twd=bag_fee,
                        total_with_bag_twd=total_price,
                        source="fast_flights",
                        booking_url=self.build_google_flights_url(query),
                    )
                )
            return offers if offers else self._generate_demo_offers(query)
        except Exception:
            return self._generate_demo_offers(query)

    @staticmethod
    def _guess_airline_code(name: str) -> str:
        low = name.lower()
        for code, rule in AIRLINE_RULES.items():
            if code.lower() in low or rule.name.split(" ")[0] in name:
                return code
        return "XX"

    @staticmethod
    def build_google_flights_url(query: FlightQuery) -> str:
        """建立一鍵開啟 Google Flights 驗證的搜尋網址。"""
        if not query.legs:
            return "https://www.google.com/travel/flights"
        first = query.legs[0]
        q_text = f"Flights from {first.origin} to {first.destination} on {first.depart_date.isoformat()}"
        if len(query.legs) >= 2:
            second = query.legs[1]
            q_text += f" returning {second.origin} to {second.destination} on {second.depart_date.isoformat()}"
        return f"https://www.google.com/travel/flights?{urlencode({'q': q_text, 'curr': query.currency, 'hl': 'zh-TW'})}"

    def _generate_demo_offers(self, query: FlightQuery) -> list[FlightOffer]:
        """零 API Key 離線測試模式：依出發日星期與航線產生穩定可重現的多航司比價樣本。"""
        dep = query.legs[0].depart_date
        weekend_premium = 2800 if dep.weekday() in (4, 5) else (1200 if dep.weekday() == 6 else 0)
        open_jaw_premium = 900 if query.trip_type == "multi_city" else 0
        seed = int(hashlib.md5(f"{query.legs[0].origin}-{query.legs[0].destination}-{dep.isoformat()}".encode()).hexdigest()[:6], 16)
        jitter = (seed % 7) * 350

        templates = [
            ("IT", "台灣虎航 Tigerair Taiwan", 0, "06:40", "10:15", "11:20", "13:30", 155, 8600),
            ("MM", "樂桃航空 Peach Aviation", 0, "09:15", "12:55", "15:10", "17:20", 160, 9100),
            ("CI", "中華航空 China Airlines", 0, "08:30", "12:15", "13:15", "15:25", 165, 13400),
            ("BR", "長榮航空 EVA Air", 0, "08:50", "12:35", "14:00", "16:15", 165, 13900),
            ("JX", "星宇航空 STARLUX", 0, "09:20", "13:05", "14:15", "16:25", 165, 14500),
            ("CX", "國泰航空 Cathay Pacific（香港轉機）", 1, "07:05", "15:40", "16:30", "23:10", 455, 11800),
        ]

        booking_url = self.build_google_flights_url(query)
        offers: list[FlightOffer] = []
        for code, name, stops, od, oa, rd, ra, dur, base in templates:
            price = base + weekend_premium + open_jaw_premium + jitter
            is_lcc, bag_inc, bag_fee, total = resolve_baggage_pricing(
                code, name, price, query.require_checked_bag
            )
            offers.append(
                FlightOffer(
                    airline_code=code,
                    airline_name=name,
                    is_lcc=is_lcc,
                    stops=stops,
                    outbound_depart=od,
                    outbound_arrive=oa,
                    return_depart=rd,
                    return_arrive=ra,
                    duration_minutes=dur,
                    base_price_twd=price,
                    checked_bag_included=bag_inc,
                    estimated_bag_fee_twd=bag_fee,
                    total_with_bag_twd=total,
                    source="demo",
                    booking_url=booking_url,
                )
            )
        return offers
