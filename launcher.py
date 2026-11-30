"""PyInstaller 封裝專用啟動入口（雙擊 JPTravelFinder.exe 自動啟動本機介面並開啟瀏覽器）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def resolve_base_dir() -> Path:
    """同時相容原始碼執行與 PyInstaller 封裝後的 _MEIPASS 路徑。"""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def main() -> None:
    base_dir = resolve_base_dir()
    app_path = base_dir / "app.py"

    # 若與執行檔同層有 .env，自動載入環境變數
    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else base_dir
    env_file = exe_dir / ".env"
    if env_file.exists():
        try:
            from dotenv import load_dotenv

            load_dotenv(env_file)
        except Exception:
            pass

    os.environ.setdefault("STREAMLIT_GLOBAL_DEVELOPMENT_MODE", "false")
    os.environ.setdefault("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")

    from streamlit.web import cli as stcli

    sys.argv = [
        "streamlit",
        "run",
        str(app_path),
        "--global.developmentMode=false",
        "--server.headless=false",
        "--server.port=8501",
    ]
    raise SystemExit(stcli.main())


if __name__ == "__main__":
    main()
