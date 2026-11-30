# -*- coding: utf-8 -*-
"""핸드폰으로 영수증을 찍어 PC로 보내는 기능의 뒷부분.

흐름: PC 화면에 접속용 QR 표시 → 같은 와이파이의 핸드폰이 그 주소로 접속 →
핸드폰이 영수증 사진을 올림 → PC가 QR을 읽어 Hub에 넣음 → PC 화면이 Hub에서 꺼내 감.

- Hub: PC 화면과 핸드폰 화면은 서로 다른 Streamlit 세션이라, 프로그램 전체가
  함께 쓰는 보관함이 필요하다. 접속 주소에 넣는 암호(token)도 여기서 만든다.
- 방화벽: 다른 기기가 접속하려면 Windows 방화벽이 이 프로그램의 포트를 열어 줘야 한다.
  규칙을 넣고 빼는 일은 관리자 승인(UAC)이 필요하므로, 사용자가 버튼을 눌렀을 때만 한다.
"""

import io
import ipaddress
import secrets
import socket
import subprocess
import sys
import threading

RULE_NAME = "Lotto Helper - phone input"
IS_WINDOWS = sys.platform == "win32"
_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0      # CREATE_NO_WINDOW


# ---------------------------------------------------------------- 보관함

class Hub:
    """핸드폰이 보낸 게임을 PC 화면이 가져갈 때까지 맡아 두는 곳."""

    def __init__(self):
        self.token = secrets.token_urlsafe(9)     # 프로그램을 켤 때마다 바뀐다
        self._lock = threading.Lock()
        self._items = []                          # (순번, 회차, 게임 목록)
        self.seq = 0

    def check(self, token):
        return isinstance(token, str) and secrets.compare_digest(token, self.token)

    def push(self, draw_no, games):
        with self._lock:
            self.seq += 1
            self._items.append((self.seq, int(draw_no), [list(g) for g in games]))
            del self._items[:-50]                 # 오래된 것은 버린다
            return self.seq

    def since(self, seq):
        """seq보다 뒤에 들어온 것들. Returns: [(순번, 회차, 게임 목록), ...]"""
        with self._lock:
            return [item for item in self._items if item[0] > seq]


def merge_games(old_games, old_draw, items):
    """PC에 있던 구매 번호에 핸드폰이 보낸 것(items)을 합친다.

    같은 회차 영수증이면 뒤에 이어 붙이고(같은 게임은 한 번만), 회차가 다르면
    지난 회차 것을 지우고 새로 시작한다. Returns: (게임 목록, 회차, 새로 더한 게임 수)
    """
    games, draw, added = [list(g) for g in old_games], old_draw, 0
    for _seq, item_draw, item_games in items:
        if item_draw != draw:
            games, draw = [], item_draw
        for g in item_games:
            if g not in games:
                games.append(g)
                added += 1
    return games, draw, added


# ---------------------------------------------------------------- 접속 주소

def _rank(ip):
    """집 공유기에서 흔한 주소일수록 앞에 오도록 매기는 순서."""
    if ip.startswith("192.168."):
        return 0
    if ip.startswith("172."):
        return 1
    return 2                                      # 10.x 는 VPN인 경우가 많다


def lan_addresses():
    """핸드폰이 접속해 볼 만한 이 PC의 내부 주소 목록 (그럴듯한 것부터)."""
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:                                          # 기본 경로로 나가는 주소 (보내는 것은 없다)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            found.add(s.getsockname()[0])
    except OSError:
        pass
    usable = []
    for ip in found:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if addr.is_private and not addr.is_loopback and not addr.is_link_local:
            usable.append(ip)
    return sorted(usable, key=lambda ip: (_rank(ip), ip))


def is_local_client(ip):
    """접속한 쪽이 이 PC 자신인가. Streamlit은 localhost 접속이면 None을 준다."""
    return ip in (None, "", "localhost", "127.0.0.1", "::1", "::ffff:127.0.0.1")


def qr_png(text, size=240):
    """글(text)을 담은 QR 그림을 PNG 바이트로 만든다."""
    import numpy as np
    import zxingcpp
    from PIL import Image

    bitmap = np.array(zxingcpp.write_barcode(zxingcpp.BarcodeFormat.QRCode, text,
                                             quiet_zone=2))
    img = Image.fromarray(bitmap).convert("L")
    scale = max(1, size // img.width)
    img = img.resize((img.width * scale, img.height * scale), Image.NEAREST)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------- Windows 방화벽

def _program():
    return sys.executable


def firewall_status(port):
    """이 프로그램용 허용 규칙의 상태: 'ok' | 'stale'(위치·포트가 바뀜) | 'none' | 'unknown'"""
    if not IS_WINDOWS:
        return "unknown"
    try:
        out = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE_NAME}", "verbose"],
            capture_output=True, timeout=10, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if out.returncode != 0:
        return "none"
    text = out.stdout.decode("mbcs", "replace").lower()
    if _program().lower() in text and str(port) in text:
        return "ok"
    return "stale"


def _run_elevated(command_line):
    """cmd 명령을 관리자 권한으로 실행하고 끝날 때까지 기다린다.

    Windows가 사용자에게 승인 창(UAC)을 띄운다. Returns: 승인되어 성공하면 True.
    """
    import ctypes
    from ctypes import wintypes

    class ShellExecuteInfo(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG),
                    ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                    ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE),
                    ("hProcess", wintypes.HANDLE)]

    info = ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x00000040                       # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = "cmd.exe"
    info.lpParameters = f'/c "{command_line}"'
    info.nShow = 0                                # 창 숨김
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        return False                              # 승인 창에서 '아니요'
    kernel32 = ctypes.windll.kernel32
    kernel32.WaitForSingleObject(wintypes.HANDLE(info.hProcess), 30000)
    code = wintypes.DWORD(1)
    kernel32.GetExitCodeProcess(wintypes.HANDLE(info.hProcess), ctypes.byref(code))
    kernel32.CloseHandle(wintypes.HANDLE(info.hProcess))
    return code.value == 0


def firewall_allow(port):
    """같은 네트워크의 기기가 이 프로그램의 포트 하나에만 접속하도록 허용한다.

    - 대상: 이 프로그램(실행 파일) + TCP port 하나
    - 범위: 같은 네트워크(localsubnet)에서 오는 접속만
    Returns: 성공 여부 (사용자가 승인 창에서 거절하면 False)
    """
    if not IS_WINDOWS:
        return False
    delete = f'netsh advfirewall firewall delete rule name="{RULE_NAME}"'
    add = (f'netsh advfirewall firewall add rule name="{RULE_NAME}" dir=in action=allow '
           f'protocol=TCP localport={int(port)} remoteip=localsubnet profile=any '
           f'program="{_program()}"')
    return _run_elevated(f"{delete} & {add}")


def firewall_remove():
    """firewall_allow로 넣은 규칙을 지운다."""
    if not IS_WINDOWS:
        return False
    return _run_elevated(f'netsh advfirewall firewall delete rule name="{RULE_NAME}"')
