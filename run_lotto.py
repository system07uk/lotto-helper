# -*- coding: utf-8 -*-
"""LottoHelper.exe 진입점 — 번들된 lotto_app.py를 Streamlit으로 구동.

PyInstaller onefile 빌드용 (build_exe.bat 참고).
- frozen 상태에서는 앱 스크립트를 임시 추출 폴더(sys._MEIPASS)에서 찾고,
  작업 폴더는 exe가 있는 곳으로 옮겨 데이터 파일(캐시/설정/Excel)이
  exe 옆에 생기도록 한다.
"""

import os
import sys

# PyInstaller 의존성 분석용 명시 임포트
# (lotto_app.py/lotto_data.py/lotto_phone.py는 --add-data로 들어가 분석 대상이 아니므로,
#  이들이 쓰는 라이브러리를 여기서 임포트해 번들에 포함시킨다)
import ctypes.wintypes  # noqa: F401  (방화벽 허용 버튼)
import altair          # noqa: F401
import numpy           # noqa: F401  (접속용 QR 그리기)
import openpyxl        # noqa: F401
import pandas          # noqa: F401
import requests        # noqa: F401
import truststore      # noqa: F401
import zxingcpp        # noqa: F401  (영수증 QR 인식)
import PIL.Image       # noqa: F401
import PIL.ImageOps    # noqa: F401

import streamlit.web.cli as stcli


def main():
    if getattr(sys, "frozen", False):
        bundle_dir = sys._MEIPASS
        os.chdir(os.path.dirname(sys.executable))   # 데이터 파일은 exe 옆에 생성
    else:
        bundle_dir = os.path.dirname(os.path.abspath(__file__))

    app_path = os.path.join(bundle_dir, "lotto_app.py")
    sys.argv = [
        "streamlit", "run", app_path,
        "--global.developmentMode=false",
        "--server.fileWatcherType=none",
        "--browser.gatherUsageStats=false",
    ]
    sys.exit(stcli.main())


if __name__ == "__main__":
    main()
