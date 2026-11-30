"""從東橫INN官方飯店一覽 (https://www.toyoko-inn.com/hotel_list/) 抓取全 300+ 分店，
依 47 都道府縣整理並輸出至 data/toyoko_branches.json。

若環境變數已設定 RAKUTEN_APP_ID，還可加上 `--map-rakuten` 自動透過樂天旅遊
SimpleHotelSearch API 配對各分店的 rakuten_hotel_no。

使用方式（在 Windows 11 本機終端機執行）：
    python scripts/sync_toyoko_branches.py
    python scripts/sync_toyoko_branches.py --map-rakuten
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

import httpx
from bs4 import BeautifulSoup

HOTEL_LIST_URL = "https://www.toyoko-inn.com/hotel_list/"
RAKUTEN_KEYWORD_API = "https://app.rakuten.co.jp/services/api/Travel/KeywordHotelSearch/20170426"


def fetch_official_branches() -> list[dict[str, str | None]]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ja,zh-TW;q=0.9,en;q=0.8",
    }
    resp = httpx.get(HOTEL_LIST_URL, headers=headers, timeout=25.0, follow_redirects=True)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    branches: list[dict[str, str | None]] = []
    seen_codes: set[str] = set()
    current_pref = "未分類"

    for el in soup.find_all(["h2", "h3", "h4", "a"]):
        text = el.get_text(" ", strip=True)
        if el.name in ("h2", "h3", "h4") and re.search(r"(北海道|東京都|京都府|大阪府|.+県)$", text):
            current_pref = text
            continue
        if el.name == "a" and el.has_attr("href"):
            m = re.search(r"/search/detail/(\d{5})/?", el["href"])
            if m and m.group(1) not in seen_codes and "東横" in text:
                code = m.group(1)
                seen_codes.add(code)
                branches.append(
                    {
                        "region": "",
                        "prefecture": current_pref,
                        "name": text,
                        "toyoko_code": code,
                        "rakuten_hotel_no": None,
                        "address": "",
                    }
                )
    return branches


def enrich_rakuten_ids(branches: list[dict[str, str | None]], app_id: str) -> None:
    """禮貌限速（每筆間隔 1.1 秒）配對樂天旅遊 hotelNo。"""
    with httpx.Client(timeout=15.0) as client:
        for idx, b in enumerate(branches, 1):
            try:
                resp = client.get(
                    RAKUTEN_KEYWORD_API,
                    params={
                        "applicationId": app_id,
                        "format": "json",
                        "formatVersion": 2,
                        "keyword": b["name"],
                        "hits": 1,
                    },
                )
                if resp.status_code == 200:
                    hotels = resp.json().get("hotels", [])
                    if hotels and isinstance(hotels[0], list):
                        info = hotels[0][0].get("hotelBasicInfo", {})
                        if info.get("hotelNo"):
                            b["rakuten_hotel_no"] = str(info["hotelNo"])
            except Exception:
                pass
            if idx % 20 == 0:
                print(f"已配對 {idx}/{len(branches)} 間分店...")
            time.sleep(1.1)


def main() -> None:
    parser = argparse.ArgumentParser(description="同步東橫INN官方全部分店清單")
    parser.add_argument("--output", default="data/toyoko_branches.json")
    parser.add_argument("--map-rakuten", action="store_true", help="同時配對樂天旅遊 hotelNo")
    args = parser.parse_args()

    print("正在從東橫INN官網抓取全部分店清單...")
    branches = fetch_official_branches()
    print(f"共抓到 {len(branches)} 間分店。")

    if args.map_rakuten:
        app_id = os.getenv("RAKUTEN_APP_ID", "").strip()
        if not app_id:
            raise SystemExit("請先設定環境變數 RAKUTEN_APP_ID 再使用 --map-rakuten。")
        enrich_rakuten_ids(branches, app_id)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(branches, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已儲存至 {out_path.resolve()}")


if __name__ == "__main__":
    main()
