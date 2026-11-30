# 日本機票 × 東橫INN 同步查詢工具 (`jp_travel_finder`)

這是一套模組化的 Python 同步查詢工具，能在同一條時間軸上整合：
1. **日本機票查詢**：支援同點來回、不同出發地／不同點進出（Open-Jaw）、多家航空公司、直飛／轉機篩選、托運行李加價估算，以及查詢日前後 7 天（15 天窗口）非同步比價與 SQLite 快取。
2. **台日連假同步標記**：結合台灣行政機關辦公日曆（含補班日）與日本國定祝日、盂蘭盆節、年末年始，自動合併 ≥3 天連假並標註「台日重疊警戒日」。
3. **東橫INN 300+ 分店與多組房型／跨館移動**：依 47 都道府縣分類，可同時設定多組房型需求（例如 1 間雙人禁煙 ＋ 1 間單人禁煙）與不同天換住不同分店，並內建四層降級抓取策略（樂天旅遊官方 API → Google Hotels → 官網預填深度連結）。

---

## 方式 A：雲端自動產出 Windows 免安裝執行檔（本機完全免裝 Python）

本專案已內建 `.github/workflows/build-windows-exe.yml`：
1. 在 GitHub 建立一個新 Repository（公開或私人皆可），將此資料夾內容推送上去。
2. 進入 Repository 的 **Actions** 分頁，點選 **Build Windows Portable EXE**（推送後會自動執行，也可手動點 **Run workflow**）。
3. 等待約 3–5 分鐘完成後，下載 Artifact 中的 `JPTravelFinder-Windows-Portable.zip`，解壓縮後雙擊 `JPTravelFinder.exe` 即可自動開啟瀏覽器介面。

## 方式 B：Windows 11 本機一鍵打包免安裝綠色版

若本機已安裝 Python 3.10+，直接雙擊專案內的 `build_exe.bat`，即會自動以 PyInstaller 產出免安裝資料夾 `dist\JPTravelFinder\`（雙擊其中的 `JPTravelFinder.exe` 即可執行，且比單檔模式啟動更快、不易被防毒誤報）。

## 方式 C：以 Python 原始碼直接啟動（開發模式）

```powershell
cd jp_travel_finder
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

## 切換為真實即時資料

1. 複製 `.env.example` 為 `.env`（若使用免安裝 `.exe`，請放在與 `JPTravelFinder.exe` 同層資料夾），依需求填入：
   - `SERPAPI_API_KEY`（[SerpApi](https://serpapi.com/) 免費方案 250 次/月，供 Google Flights 多點進出與 Google Hotels 備援）
   - `RAKUTEN_APP_ID`（[Rakuten Web Service](https://webservice.rakuten.co.jp/) 免費申請，供東橫INN樂天旅遊官方 API 空房初篩）
2. 執行以下指令，將內建熱門分店擴充為官網最新全部 300+ 間東橫INN分店並配對樂天 `hotelNo`：

```powershell
python scripts/sync_toyoko_branches.py --map-rakuten
```

## 執行單元測試

```powershell
python -m unittest discover -s tests -v
```
