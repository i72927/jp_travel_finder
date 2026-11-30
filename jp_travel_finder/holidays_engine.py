"""台灣與日本國定假日、補班日及連續假期自動合併引擎。

優先使用已安裝的 taiwan-holidays / jpholiday 套件；
若環境尚未安裝或離線，自動降級使用內建 2026-2027 台日重要國定假日與日本連休規則，
確保任何環境下都能準確標註連假與台日重疊警戒日。
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from .models import DayHolidayInfo

try:
    import jpholiday  # type: ignore
except ImportError:
    jpholiday = None

try:
    import taiwan_holidays  # type: ignore
except ImportError:
    taiwan_holidays = None


# 內建 2026-2027 台灣主要國定假日（離線備援；正式環境建議安裝 taiwan-holidays 或載入政府開放資料 JSON）
BUILTIN_TW_HOLIDAYS: dict[date, str] = {
    # 2026
    date(2026, 1, 1): "元旦",
    date(2026, 2, 16): "農曆除夕",
    date(2026, 2, 17): "春節初一",
    date(2026, 2, 18): "春節初二",
    date(2026, 2, 19): "春節初三",
    date(2026, 2, 20): "春節補假",
    date(2026, 2, 27): "和平紀念日補假",
    date(2026, 2, 28): "和平紀念日",
    date(2026, 4, 3): "兒童節補假",
    date(2026, 4, 4): "兒童節",
    date(2026, 4, 5): "清明節",
    date(2026, 4, 6): "清明節補假",
    date(2026, 6, 19): "端午節",
    date(2026, 9, 25): "中秋節",
    date(2026, 10, 9): "國慶日補假",
    date(2026, 10, 10): "國慶日",
    # 2027
    date(2027, 1, 1): "元旦",
    date(2027, 2, 5): "農曆除夕",
    date(2027, 2, 6): "春節初一",
    date(2027, 2, 7): "春節初二",
    date(2027, 2, 8): "春節初三",
    date(2027, 2, 9): "春節補假",
    date(2027, 2, 10): "春節補假",
    date(2027, 2, 28): "和平紀念日",
    date(2027, 3, 1): "和平紀念日補假",
    date(2027, 4, 4): "兒童節",
    date(2027, 4, 5): "清明節",
    date(2027, 4, 6): "兒童節補假",
    date(2027, 6, 9): "端午節",
    date(2027, 9, 15): "中秋節",
    date(2027, 10, 10): "國慶日",
    date(2027, 10, 11): "國慶日補假",
}

BUILTIN_TW_MAKEUP_WORKDAYS: set[date] = set()

# 內建 2026-2027 日本主要祝日（當 jpholiday 未安裝時備援）
BUILTIN_JP_HOLIDAYS: dict[date, str] = {
    # 2026
    date(2026, 1, 1): "元日",
    date(2026, 1, 12): "成人の日",
    date(2026, 2, 11): "建国記念の日",
    date(2026, 2, 23): "天皇誕生日",
    date(2026, 3, 20): "春分の日",
    date(2026, 4, 29): "昭和の日",
    date(2026, 5, 3): "憲法記念日",
    date(2026, 5, 4): "みどりの日",
    date(2026, 5, 5): "こどもの日",
    date(2026, 5, 6): "振替休日",
    date(2026, 7, 20): "海の日",
    date(2026, 8, 11): "山の日",
    date(2026, 9, 21): "敬老の日",
    date(2026, 9, 22): "国民の休日",
    date(2026, 9, 23): "秋分の日",
    date(2026, 10, 12): "スポーツの日",
    date(2026, 11, 3): "文化の日",
    date(2026, 11, 23): "勤労感謝の日",
    # 2027
    date(2027, 1, 1): "元日",
    date(2027, 1, 11): "成人の日",
    date(2027, 2, 11): "建国記念の日",
    date(2027, 2, 23): "天皇誕生日",
    date(2027, 3, 21): "春分の日",
    date(2027, 3, 22): "振替休日",
    date(2027, 4, 29): "昭和の日",
    date(2027, 5, 3): "憲法記念日",
    date(2027, 5, 4): "みどりの日",
    date(2027, 5, 5): "こどもの日",
    date(2027, 7, 19): "海の日",
    date(2027, 8, 11): "山の日",
    date(2027, 9, 20): "敬老の日",
    date(2027, 9, 23): "秋分の日",
    date(2027, 10, 11): "スポーツの日",
    date(2027, 11, 3): "文化の日",
    date(2027, 11, 23): "勤労感謝の日",
}


class HolidayEngine:
    """合併台灣與日本行事曆，並自動識別 >=3 天的連續假期與重疊警戒區。"""

    def __init__(self, include_jp_obon_newyear: bool = True) -> None:
        self.include_jp_obon_newyear = include_jp_obon_newyear

    def _tw_day(self, d: date) -> tuple[str | None, bool, bool]:
        """回傳 (假日名稱, 是否放假, 是否補班日)。"""
        if taiwan_holidays is not None:
            try:
                is_off = bool(taiwan_holidays.is_holiday(d))
                name = getattr(taiwan_holidays, "get_holiday_name", lambda _: None)(d)
                is_makeup = (d.weekday() >= 5) and (not is_off)
                return name, is_off, is_makeup
            except Exception:
                pass

        if d in BUILTIN_TW_MAKEUP_WORKDAYS:
            return "補行上班日", False, True
        if d in BUILTIN_TW_HOLIDAYS:
            return BUILTIN_TW_HOLIDAYS[d], True, False
        return None, d.weekday() >= 5, False

    def _jp_day(self, d: date) -> tuple[str | None, bool]:
        """回傳 (日本祝日/大型連休名稱, 是否屬於放假/高房價旺日)。"""
        name: str | None = None
        if jpholiday is not None:
            try:
                name = jpholiday.is_holiday_name(d)
            except Exception:
                name = None
        if name is None:
            name = BUILTIN_JP_HOLIDAYS.get(d)

        # 額外標記非國定但東橫INN極易客滿的盂蘭盆節與年末年始
        if name is None and self.include_jp_obon_newyear:
            if (d.month == 8 and 13 <= d.day <= 16):
                name = "お盆休み（盂蘭盆節）"
            elif (d.month == 12 and d.day >= 29) or (d.month == 1 and d.day <= 3):
                name = "年末年始"

        is_off = (name is not None) or (d.weekday() >= 5)
        return name, is_off

    def get_range(self, start_date: date, end_date: date) -> list[DayHolidayInfo]:
        """計算區間內每日台日假日與 >=3 天連假合併標記。"""
        # 前後各多掃描 7 天，確保跨邊界的連假長度能被正確識別
        pad_start = start_date - timedelta(days=7)
        pad_end = end_date + timedelta(days=7)
        total_days = (pad_end - pad_start).days + 1
        days = [pad_start + timedelta(days=i) for i in range(total_days)]

        tw_flags: list[tuple[str | None, bool, bool]] = [self._tw_day(d) for d in days]
        jp_flags: list[tuple[str | None, bool]] = [self._jp_day(d) for d in days]

        tw_spans = self._extract_spans(days, [x[1] for x in tw_flags], [x[0] for x in tw_flags], "台灣連假")
        jp_spans = self._extract_spans(days, [x[1] for x in jp_flags], [x[0] for x in jp_flags], "日本連休")

        results: list[DayHolidayInfo] = []
        for idx, d in enumerate(days):
            if d < start_date or d > end_date:
                continue
            tw_name, tw_off, tw_makeup = tw_flags[idx]
            jp_name, jp_off = jp_flags[idx]
            tw_span = tw_spans.get(d)
            jp_span = jp_spans.get(d)

            has_tw_peak = bool(tw_span or tw_name)
            has_jp_peak = bool(jp_span or jp_name)

            overlap: Literal["NONE", "TW_ONLY", "JP_ONLY", "BOTH_PEAK"]
            if has_tw_peak and has_jp_peak:
                overlap = "BOTH_PEAK"
            elif has_tw_peak:
                overlap = "TW_ONLY"
            elif has_jp_peak:
                overlap = "JP_ONLY"
            else:
                overlap = "NONE"

            results.append(
                DayHolidayInfo(
                    target_date=d,
                    tw_holiday_name=tw_name,
                    tw_is_off=tw_off,
                    tw_is_makeup_workday=tw_makeup,
                    tw_span_label=tw_span,
                    jp_holiday_name=jp_name,
                    jp_is_off=jp_off,
                    jp_span_label=jp_span,
                    overlap_level=overlap,
                )
            )
        return results

    @staticmethod
    def _extract_spans(
        days: list[date],
        is_off_list: list[bool],
        names: list[str | None],
        default_prefix: str,
        min_length: int = 3,
    ) -> dict[date, str]:
        """將連續 >= min_length 天的放假日合併為連假標記。"""
        span_map: dict[date, str] = {}
        n = len(days)
        i = 0
        while i < n:
            if not is_off_list[i]:
                i += 1
                continue
            j = i
            while j < n and is_off_list[j]:
                j += 1
            length = j - i
            if length >= min_length:
                named = [nm for nm in names[i:j] if nm]
                primary = named[0] if named else default_prefix
                label = f"{primary}（{length}連休）"
                for k in range(i, j):
                    span_map[days[k]] = label
            i = j
        return span_map
