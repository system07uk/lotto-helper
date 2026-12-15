# -*- coding: utf-8 -*-
"""LottoHelper.exe 진입점 — 번들된 lotto_app.py를 Streamlit으로 구동.

PyInstaller onefile 빌드용 (build_exe.bat 참고).
- frozen 상태에서는 앱 스크립트를 임시 추출 폴더(sys._MEIPASS)에서 찾고,
  작업 폴더는 exe가 있는 곳으로 옮겨 데이터 파일(캐시/설정/Excel)이
  exe 옆에 생기도록 한다.
- onefile exe는 켤 때마다 약 200MB를 임시 폴더(_MEI…)에 풀고 정상 종료 때 지운다.
  강제로 꺼지면 남아 쌓이므로, 다음에 켤 때 예전 것을 지운다.
"""

import glob
import os
import shutil
import sys
import threading
import time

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


STALE_AFTER = 600      # 초. 막 켜지는 중인 다른 실행분을 건드리지 않기 위한 여유


def clean_old_bundles(current, now=None):
    """강제 종료로 남은 이 프로그램의 예전 임시 폴더를 지운다. Returns: 지운 폴더 목록

    같은 자리에 다른 PyInstaller 프로그램의 _MEI 폴더나 지금 실행 중인 로또 도우미의
    폴더가 있을 수 있으므로, 다음을 모두 만족할 때만 지운다.
    - lotto_app.py가 들어 있다 (이 프로그램의 폴더라는 표시)
    - 만들어진 지 STALE_AFTER초가 지났다
    - python DLL이 지워진다 (실행 중이면 Windows가 막으므로 아무것도 지우지 않고 넘어간다)
    """
    now = time.time() if now is None else now
    removed = []
    for folder in glob.glob(os.path.join(glob.escape(os.path.dirname(current)), "_MEI*")):
        marker = os.path.join(folder, "lotto_app.py")
        try:
            if os.path.normcase(folder) == os.path.normcase(current):
                continue
            if os.path.islink(folder) or os.path.isjunction(folder):
                continue
            if not os.path.isfile(marker) or now - os.path.getctime(folder) < STALE_AFTER:
                continue
            # 실행 중이면 반드시 잡혀 있는 python3XX.dll부터. python3.dll은 안 잡혀 있을 수 있다.
            dlls = glob.glob(os.path.join(glob.escape(folder), "python3*.dll"))
            for dll in sorted(dlls, key=len, reverse=True):
                os.remove(dll)
            # 표시 파일은 맨 나중에 지운다. 도중에 꺼져도 다음에 이어서 지울 수 있다.
            for entry in list(os.scandir(folder)):
                if entry.is_dir(follow_symlinks=False):
                    shutil.rmtree(entry.path)
                elif entry.path != marker:
                    os.remove(entry.path)
            os.remove(marker)
            os.rmdir(folder)
            removed.append(folder)
        except OSError:
            continue        # 사용 중이거나 권한이 없으면 그대로 둔다
    return removed


def main():
    if getattr(sys, "frozen", False):
        bundle_dir = sys._MEIPASS
        # 지우는 데 몇 초 걸리므로 화면이 뜨는 것을 막지 않게 따로 돌린다
        threading.Thread(target=clean_old_bundles, args=(bundle_dir,), daemon=True).start()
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
