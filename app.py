"""日本機票與東橫INN同步查詢工具 — Streamlit 互動介面。

啟動方式：
    streamlit run app.py
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from jp_travel_finder.flights.adapter import FlightSearchService
from jp_travel_finder.flights.baggage_rules import AIRLINE_RULES
from jp_travel_finder.models import (
    FlightLeg,
    FlightQuery,
    RoomGroup,
    StaySegment,
    TripSearchPlan,
)
from jp_travel_finder.orchestrator import TripOrchestrator
from jp_travel_finder.toyoko.adapter import ToyokoInnService
from jp_travel_finder.toyoko.branches_data import ToyokoBranchCatalog

st.set_page_config(
    page_title="日本機票 × 東橫INN 同步查詢工具",
    page_icon="✈️",
    layout="wide",
)

st.title("✈️ 日本機票 × 🏨 東橫INN 同步查詢工具")
st.caption("同步比對查詢日前後一週票價、台日連續假期重疊區間，以及東橫INN多組房型與跨館移動空房狀態。")

catalog = ToyokoBranchCatalog()
prefectures = catalog.prefectures_with_branches()

# ---------- Sidebar: 查詢模式與機票設定 ----------
with st.sidebar:
    st.header("1. 資料來源模式")
    flight_mode = st.selectbox(
        "機票引擎",
        options=["auto", "demo", "fast_flights", "serpapi"],
        format_func=lambda x: {
            "auto": "自動選擇（SerpApi → fast-flights → 示範）",
            "demo": "離線示範模式（免 API Key）",
            "fast_flights": "fast-flights（免費開源）",
            "serpapi": "SerpApi Google Flights API",
        }[x],
    )
    hotel_mode = st.selectbox(
        "東橫INN查詢引擎",
        options=["auto", "demo", "rakuten", "serpapi_hotels", "deeplink_only"],
        format_func=lambda x: {
            "auto": "自動降級（樂天API → Google Hotels → 示範/連結）",
            "demo": "離線示範模式（免 API Key）",
            "rakuten": "樂天旅遊官方 API",
            "serpapi_hotels": "SerpApi Google Hotels",
            "deeplink_only": "僅產生官網預填連結",
        }[x],
    )

    st.divider()
    st.header("2. 機票條件")
    trip_type = st.radio(
        "行程類型",
        options=["round_trip", "multi_city"],
        format_func=lambda x: "同點來回" if x == "round_trip" else "不同出發地 / 不同點進出",
        horizontal=True,
    )

    tw_airports = ["TPE", "KHH", "TSA", "RMQ"]
    jp_airports = ["KIX", "NRT", "HND", "FUK", "CTS", "NGO", "OKA", "SDJ"]

    col_a, col_b = st.columns(2)
    out_origin = col_a.selectbox("去程出發機場", tw_airports, index=1)  # 預設 KHH
    out_dest = col_b.selectbox("去程抵達機場", jp_airports, index=0)  # 預設 KIX

    if trip_type == "multi_city":
        col_c, col_d = st.columns(2)
        ret_origin = col_c.selectbox("回程出發機場", jp_airports, index=1)  # 預設 NRT
        ret_dest = col_d.selectbox("回程抵達機場", tw_airports, index=0)  # 預設 TPE
    else:
        ret_origin, ret_dest = out_dest, out_origin

    default_dep = date.today() + timedelta(days=45)
    dep_date = st.date_input("基準出發日期", value=default_dep)
    nights_total = st.slider("總住宿晚數", min_value=2, max_value=14, value=5)
    ret_date = dep_date + timedelta(days=nights_total)
    flex_days = st.slider("前後比對天數（±天）", min_value=1, max_value=7, value=7)

    direct_only = st.checkbox("僅顯示直飛航班（不含轉機）", value=False)
    require_bag = st.checkbox("計入托運行李（含廉航 20kg 估算加價）", value=True)
    selected_airlines = st.multiselect(
        "篩選航空公司（留空表示全部）",
        options=list(AIRLINE_RULES.keys()),
        format_func=lambda c: f"{c} - {AIRLINE_RULES[c].name}",
    )

# ---------- 主畫面：東橫INN 多組房型 & 跨館移動設定 ----------
col_rooms, col_stays = st.columns(2)

with col_rooms:
    st.subheader("3. 東橫INN 多組房型需求")
    room_group_count = st.number_input("同時查詢幾組房型？", min_value=1, max_value=4, value=2)
    room_groups: list[RoomGroup] = []
    default_presets = [
        ("雙人禁煙房", "double", False, 2, 1),
        ("單人禁煙房", "single", False, 1, 1),
        ("雙床禁煙房", "twin", False, 2, 1),
        ("經濟雙人禁煙房", "economy_double", False, 2, 1),
    ]
    for i in range(int(room_group_count)):
        preset = default_presets[i % len(default_presets)]
        with st.expander(f"房型組別 #{i + 1}：{preset[0]}", expanded=(i < 2)):
            c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
            label = c1.text_input("名稱", value=preset[0], key=f"rg_lbl_{i}")
            rtype = c2.selectbox(
                "房型",
                options=["single", "double", "twin", "economy_double"],
                index=["single", "double", "twin", "economy_double"].index(preset[1]),
                format_func=lambda x: {
                    "single": "單人房",
                    "double": "雙人房",
                    "twin": "雙床房",
                    "economy_double": "經濟雙人房",
                }[x],
                key=f"rg_type_{i}",
            )
            smoking = c3.checkbox("吸煙", value=preset[2], key=f"rg_smk_{i}")
            rooms_qty = c4.number_input("間數", min_value=1, max_value=5, value=preset[4], key=f"rg_qty_{i}")
            room_groups.append(
                RoomGroup(
                    label=label,
                    room_type=rtype,  # type: ignore[arg-type]
                    smoking=smoking,
                    adults=1 if rtype == "single" else 2,
                    rooms=int(rooms_qty),
                )
            )

with col_stays:
    st.subheader("4. 跨日跨館移動設定（東橫INN分店）")
    stay_count = st.number_input("行程中入住幾間不同東橫INN？", min_value=1, max_value=5, value=2)
    stays: list[StaySegment] = []
    default_prefs = ["大阪府", "京都府", "東京都", "福岡県", "北海道"]
    cur_offset = 0
    for i in range(int(stay_count)):
        pref_default = default_prefs[i % len(default_prefs)]
        pref_idx = prefectures.index(pref_default) if pref_default in prefectures else 0
        with st.expander(f"住宿段 #{i + 1}（第 {cur_offset + 1} 天起）", expanded=(i < 2)):
            s1, s2, s3 = st.columns([2, 3, 1])
            pref = s1.selectbox("都道府縣", options=prefectures, index=pref_idx, key=f"st_pref_{i}")
            branches = catalog.by_prefecture(pref)
            branch = s2.selectbox(
                "東橫INN分店",
                options=branches,
                format_func=lambda b: f"{b.name} ({b.toyoko_code})",
                key=f"st_br_{i}",
            )
            seg_nights = s3.number_input(
                "晚數",
                min_value=1,
                max_value=max(1, nights_total),
                value=min(2 if i == 0 else max(1, nights_total - cur_offset), nights_total),
                key=f"st_n_{i}",
            )
            stays.append(
                StaySegment(
                    prefecture=pref,
                    branch_name=branch.name,
                    toyoko_code=branch.toyoko_code,
                    rakuten_hotel_no=branch.rakuten_hotel_no,
                    offset_start_day=cur_offset,
                    nights=int(seg_nights),
                )
            )
            cur_offset += int(seg_nights)

# ---------- 執行同步查詢 ----------
if st.button("🚀 開始同步查詢（前後一週機票 × 台日連假 × 東橫INN）", type="primary", use_container_width=True):
    legs = [
        FlightLeg(origin=out_origin, destination=out_dest, depart_date=dep_date),
        FlightLeg(origin=ret_origin, destination=ret_dest, depart_date=ret_date),
    ]
    plan = TripSearchPlan(
        flight=FlightQuery(
            trip_type=trip_type,  # type: ignore[arg-type]
            legs=legs,
            flex_days=int(flex_days),
            direct_only=direct_only,
            require_checked_bag=require_bag,
            airlines=selected_airlines,
        ),
        room_groups=room_groups,
        stays=stays,
    )

    orchestrator = TripOrchestrator(
        flight_service=FlightSearchService(mode=flight_mode),
        toyoko_service=ToyokoInnService(mode=hotel_mode),
    )

    with st.spinner("正在非同步掃描前後一週票價、計算台日連假並比對東橫INN房態..."):
        rows = asyncio.run(orchestrator.run(plan))

    st.session_state["matrix_rows"] = rows

if "matrix_rows" in st.session_state:
    rows = st.session_state["matrix_rows"]
    st.divider()
    st.subheader("📊 前後一週同步比對矩陣（機票 × 台日連假 × 東橫INN多館房況）")

    status_badge = {
        "FULL_MATCH": "✅ 全房型滿足",
        "PARTIAL": "⚠️ 部分有房",
        "SOLD_OUT": "❌ 滿房",
        "UNVERIFIED": "🔗 需點連結確認",
    }

    table_data = []
    for r in rows:
        table_data.append(
            {
                "偏移": f"D{r.offset_days:+d}" if r.offset_days != 0 else "基準日 D0",
                "出發日": r.depart_date.isoformat(),
                "回程日": r.return_date.isoformat(),
                "台灣連假/假日": "、".join(r.tw_holiday_tags) or "—",
                "日本連休/祝日": "、".join(r.jp_holiday_tags) or "—",
                "台日重疊天數": r.overlap_peak_days,
                "最低票價(含行李估算)": r.cheapest_with_bag_twd or 0,
                "最低票面價": r.cheapest_base_twd or 0,
                "最低價航空": r.cheapest_airline or "無符合航班",
                "東橫INN整趟房況": status_badge[r.hotel_overall_status],
            }
        )

    df = pd.DataFrame(table_data)
    st.line_chart(df.set_index("出發日")[["最低票價(含行李估算)", "最低票面價"]])
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.subheader("🔍 單一出發日明細（多家航空時刻表 ＋ 各分店可訂房型）")
    selected_idx = st.selectbox(
        "選擇要展開檢視的出發日",
        options=range(len(rows)),
        index=min(len(rows) // 2, len(rows) - 1),
        format_func=lambda idx: (
            f"{rows[idx].depart_date.isoformat()} → {rows[idx].return_date.isoformat()} "
            f"({status_badge[rows[idx].hotel_overall_status]} | 最低 NT${rows[idx].cheapest_with_bag_twd or 0:,})"
        ),
    )
    chosen = rows[selected_idx]

    tab_f, tab_h = st.tabs(["✈️ 多家航空公司價格與時間", "🏨 東橫INN各段分店與可訂房型"])
    with tab_f:
        if chosen.flight_offers:
            fdf = pd.DataFrame(
                [
                    {
                        "航空公司": o.airline_name,
                        "類型": "廉航" if o.is_lcc else "傳航",
                        "轉機": "直飛" if o.stops == 0 else f"轉機 {o.stops} 次",
                        "去程時間": f"{o.outbound_depart} → {o.outbound_arrive}",
                        "回程時間": f"{o.return_depart or '-'} → {o.return_arrive or '-'}",
                        "票面價(TWD)": o.base_price_twd,
                        "托運行李": "含托運" if o.checked_bag_included else f"預估加價 +{o.estimated_bag_fee_twd}",
                        "含行李總價(TWD)": o.total_with_bag_twd,
                        "資料來源": o.source,
                    }
                    for o in chosen.flight_offers
                ]
            )
            st.dataframe(fdf, use_container_width=True, hide_index=True)
            st.markdown(f"👉 [點此開啟 Google Flights 驗證當日即時票價]({chosen.flight_offers[0].booking_url})")
        else:
            st.warning("此日期無符合篩選條件的航班。")

    with tab_h:
        for seg_res in chosen.hotel_segments:
            st.markdown(
                f"#### {seg_res.segment.prefecture} · {seg_res.segment.branch_name} "
                f"(`{seg_res.checkin_date}` ~ `{seg_res.checkout_date}`) — {status_badge[seg_res.status]}"
            )
            st.write(
                f"- **已滿足房型組別**：{', '.join(seg_res.matched_groups) or '無'}\n"
                f"- **缺房組別**：{', '.join(seg_res.missing_groups) or '無'}\n"
                f"- **資料來源**：`{seg_res.source}`"
            )
            if seg_res.fallback_note:
                st.info(seg_res.fallback_note)
            if seg_res.available_room_types:
                rdf = pd.DataFrame(
                    [
                        {
                            "房型分類": rm.room_type,
                            "房型名稱": rm.room_name,
                            "禁煙/吸煙": "吸煙" if rm.smoking else "禁煙",
                            "參考房價(JPY)": rm.price_jpy or "—",
                            "剩餘間數": rm.remaining_rooms or "—",
                        }
                        for rm in seg_res.available_room_types
                    ]
                )
                st.dataframe(rdf, use_container_width=True, hide_index=True)
            st.markdown(f"🔗 [開啟東橫INN官網預填查詢頁（一鍵確認與訂房）]({seg_res.official_search_url})")
            st.divider()
