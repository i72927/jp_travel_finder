@echo off
chcp 65001 >nul
echo ====================================================
echo  正在打包免安裝綠色版 JPTravelFinder.exe (Windows)
echo ====================================================

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 建立虛擬環境並安裝相依套件...
    python -m venv .venv
)

call .venv\Scripts\activate.bat
pip install --upgrade pip
pip install -r requirements.txt pyinstaller

echo [2/3] 執行 PyInstaller 封裝（採用 onedir 綠色資料夾模式，啟動最快）...
pyinstaller ^
  --noconfirm ^
  --clean ^
  --onedir ^
  --name JPTravelFinder ^
  --collect-all streamlit ^
  --collect-all altair ^
  --collect-all jpholiday ^
  --collect-all taiwan_holidays ^
  --copy-metadata streamlit ^
  --add-data "app.py;." ^
  --add-data "jp_travel_finder;jp_travel_finder" ^
  --add-data ".env.example;." ^
  launcher.py

echo [3/3] 複製範例設定檔至輸出目錄...
copy /Y ".env.example" "dist\JPTravelFinder\.env.example" >nul

echo.
echo ====================================================
echo  打包完成！免安裝資料夾位於：dist\JPTravelFinder\
echo  雙擊 dist\JPTravelFinder\JPTravelFinder.exe 即可執行
echo ====================================================
pause
