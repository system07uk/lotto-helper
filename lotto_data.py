# -*- coding: utf-8 -*-
"""로또 6/45 당첨 이력 수집·캐시·Excel 관리 모듈.

데이터 흐름:
  1) lotto_history.csv 캐시가 있으면 그대로 읽는다.
  2) 캐시가 없으면 폴더의 '로또 회차별 당첨번호_*.xlsx'(동행복권 다운로드 파일)로 초기화한다.
  3) update_history()가 동행복권 API에서 신규 회차만 받아 캐시에 추가한다.

동행복권 API (2025년 사이트 개편 이후):
  GET /lt645/selectPstLt645Info.do?srchStrLtEpsd=시작회차&srchEndLtEpsd=끝회차
  사전 세션 쿠키가 필요하므로 /lt645/result 페이지를 먼저 GET 한다.
"""

import csv
import datetime as dt
import glob
import os
import re
import sys

try:
    # 회사 프록시의 SSL 검사 대응: Windows 인증서 저장소를 신뢰 체인으로 사용
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

import requests

# exe(PyInstaller)로 실행 중이면 데이터 파일을 exe 옆에, 아니면 소스 옆에 둔다
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HISTORY_CSV = os.path.join(BASE_DIR, "lotto_history.csv")
MANAGED_XLSX = os.path.join(BASE_DIR, "로또번호관리.xlsx")
SEED_PATTERN = os.path.join(BASE_DIR, "로또 회차별 당첨번호_*.xlsx")

FIRST_DRAW_DATE = dt.date(2002, 12, 7)  # 1회 추첨일 (매주 토요일)

RESULT_PAGE = "https://www.dhlottery.co.kr/lt645/result"
DATA_API = "https://www.dhlottery.co.kr/lt645/selectPstLt645Info.do"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

FIELDS = ["draw_no", "date", "n1", "n2", "n3", "n4", "n5", "n6",
          "bonus", "first_winners", "first_amount"]
INT_FIELDS = [f for f in FIELDS if f != "date"]


def draw_date(draw_no):
    """회차 번호로 추첨일 계산 (1회 = 2002-12-07, 매주 토요일)."""
    return FIRST_DRAW_DATE + dt.timedelta(weeks=draw_no - 1)


def expected_latest_draw(today=None):
    """오늘 날짜 기준으로 존재할 수 있는 최신 회차."""
    today = today or dt.date.today()
    return max(1, (today - FIRST_DRAW_DATE).days // 7 + 1)


# ---------------------------------------------------------------- 캐시 입출력

def load_history():
    """캐시 CSV를 읽는다. 없으면 다운로드해 둔 xlsx로 초기화한다."""
    if os.path.exists(HISTORY_CSV):
        rows = []
        with open(HISTORY_CSV, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                rows.append({k: (int(r[k]) if k in INT_FIELDS else r[k]) for k in FIELDS})
        rows.sort(key=lambda r: r["draw_no"])
        return rows

    rows = sorted(_seed_from_excel(), key=lambda r: r["draw_no"])
    if rows:
        save_history(rows)
    return rows


def save_history(rows):
    rows = sorted(rows, key=lambda r: r["draw_no"])
    with open(HISTORY_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


def _seed_from_excel():
    """동행복권에서 내려받은 '로또 회차별 당첨번호_*.xlsx'로 캐시를 초기화한다."""
    files = sorted(glob.glob(SEED_PATTERN))
    if not files:
        return []
    import openpyxl
    wb = openpyxl.load_workbook(files[-1], read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        # 열: No, 회차, 번호1~6, 보너스, 순위, 당첨게임수, 1게임당 당첨금액
        if row[1] is None:
            continue
        try:
            draw_no = int(row[1])
            nums = sorted(int(row[i]) for i in range(2, 8))
            bonus = int(row[8])
        except (TypeError, ValueError):
            continue
        winners = _digits(row[10])
        amount = _digits(row[11])
        rows.append({
            "draw_no": draw_no,
            "date": draw_date(draw_no).isoformat(),
            "n1": nums[0], "n2": nums[1], "n3": nums[2],
            "n4": nums[3], "n5": nums[4], "n6": nums[5],
            "bonus": bonus,
            "first_winners": winners,
            "first_amount": amount,
        })
    wb.close()
    return rows


def _digits(value):
    """'11 명', '2,441,919,375 원' 같은 문자열에서 숫자만 추출."""
    if value is None:
        return 0
    s = re.sub(r"[^0-9]", "", str(value))
    return int(s) if s else 0


# ---------------------------------------------------------------- 온라인 갱신

def update_history(rows=None, timeout=15):
    """동행복권 API에서 캐시 이후의 신규 회차를 받아 추가한다.

    Returns:
        (rows, added_count)
    Raises:
        requests.RequestException: 네트워크/사이트 오류 시.
    """
    if rows is None:
        rows = load_history()
    last = max((r["draw_no"] for r in rows), default=0)
    target = expected_latest_draw()
    if last >= target:
        return rows, 0

    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    s.get(RESULT_PAGE, timeout=timeout)  # 세션 쿠키 확보

    resp = s.get(
        DATA_API,
        params={"srchStrLtEpsd": str(last + 1), "srchEndLtEpsd": str(target)},
        headers={"X-Requested-With": "XMLHttpRequest",
                 "Referer": RESULT_PAGE,
                 "Accept": "application/json"},
        timeout=timeout,
    )
    resp.raise_for_status()
    data = resp.json().get("data") or {}
    items = data.get("list") or []

    known = {r["draw_no"] for r in rows}
    added = 0
    for it in items:
        no = int(it["ltEpsd"])
        if no in known:
            continue
        nums = sorted(int(it[f"tm{i}WnNo"]) for i in range(1, 7))
        ymd = str(it.get("ltRflYmd") or "")
        date = (f"{ymd[0:4]}-{ymd[4:6]}-{ymd[6:8]}" if len(ymd) == 8
                else draw_date(no).isoformat())
        rows.append({
            "draw_no": no,
            "date": date,
            "n1": nums[0], "n2": nums[1], "n3": nums[2],
            "n4": nums[3], "n5": nums[4], "n6": nums[5],
            "bonus": int(it["bnsWnNo"]),
            "first_winners": int(it.get("rnk1WnNope") or 0),
            "first_amount": int(it.get("rnk1WnAmt") or 0),
        })
        known.add(no)
        added += 1

    if added:
        rows.sort(key=lambda r: r["draw_no"])
        save_history(rows)
    return rows, added


# ---------------------------------------------------------------- 구매 번호 (영수증)

_QR_RE = re.compile(r"v=(\d{1,5})((?:[a-z]\d{12})+)")


def parse_ticket_qr(text):
    """영수증 QR 내용에서 (회차, 게임 목록)을 꺼낸다. 형식이 다르면 (0, []).

    QR 예: http://qr.dhlottery.co.kr/?v=1252q030816222642q0506...q011015182029<거래번호>
    게임마다 구분 글자 1개(q=자동, m=수동 등) + 두 자리 번호 6개.
    """
    m = _QR_RE.search(text or "")
    if not m:
        return 0, []
    games = []
    for chunk in re.findall(r"[a-z](\d{12})", m.group(2)):
        nums = sorted({int(chunk[i:i + 2]) for i in range(0, 12, 2)})
        if len(nums) == 6 and 1 <= nums[0] and nums[-1] <= 45:
            games.append(nums)
    return int(m.group(1)), games


def read_ticket_image(file):
    """영수증 사진(경로 또는 파일 객체)의 QR을 읽어 (회차, 게임 목록)을 돌려준다.

    Raises:
        RuntimeError: QR 인식 라이브러리가 없을 때.
        ValueError: 사진에서 로또 QR을 찾지 못했을 때.
    """
    try:
        import zxingcpp
        from PIL import Image, ImageOps
    except ImportError as e:
        raise RuntimeError("QR 인식 라이브러리(zxing-cpp)가 설치되어 있지 않습니다. "
                           "setup.bat을 다시 실행해주세요.") from e

    img = ImageOps.exif_transpose(Image.open(file)).convert("RGB")
    # 원본 → 축소본 순으로 시도 (큰 사진은 줄였을 때 더 잘 읽히는 경우가 있다)
    for limit in (None, 2000, 1200):
        target = img
        if limit and max(img.size) > limit:
            target = img.copy()
            target.thumbnail((limit, limit))
        elif limit:
            continue
        for res in zxingcpp.read_barcodes(target):
            draw_no, games = parse_ticket_qr(res.text)
            if games:
                return draw_no, games
    raise ValueError("사진에서 로또 QR코드를 찾지 못했습니다. QR이 선명하게 나오도록 "
                     "다시 찍거나 번호를 직접 입력해주세요.")


def parse_games_text(text):
    """줄마다 한 게임씩 적힌 글에서 게임 목록을 읽는다.

    'A 자동 03 08 16 22 26 42'처럼 앞에 글자가 붙어도 숫자만 본다.
    Returns: (games, errors) — errors는 사람이 읽을 안내문 목록.
    """
    games, errors = [], []
    for line_no, line in enumerate((text or "").splitlines(), 1):
        if not line.strip():
            continue
        nums = [int(s) for s in re.findall(r"\d+", line)]
        if len(nums) != 6:
            errors.append(f"{line_no}번째 줄: 번호가 {len(nums)}개입니다 (6개여야 합니다).")
        elif len(set(nums)) != 6:
            errors.append(f"{line_no}번째 줄: 같은 번호가 두 번 들어 있습니다.")
        elif min(nums) < 1 or max(nums) > 45:
            errors.append(f"{line_no}번째 줄: 1~45를 벗어난 번호가 있습니다.")
        else:
            games.append(sorted(nums))
    return games, errors


def games_to_text(games):
    return "\n".join(" ".join(f"{n:02d}" for n in g) for g in games)


def shape_of(numbers):
    """조합의 '모양' = (홀수 개수, 구간별 개수 1~10/11~20/21~30/31~40/41~45)."""
    bands = [0, 0, 0, 0, 0]
    for n in numbers:
        bands[min((n - 1) // 10, 4)] += 1
    return sum(n % 2 for n in numbers), tuple(bands)


# ---------------------------------------------------------------- 산출 기록 · 당첨 판별

RECORDS_CSV = os.path.join(BASE_DIR, "lotto_records.csv")
RECORD_FIELDS = ["saved_at", "draw_no", "kind", "cond", "set_no",
                 "n1", "n2", "n3", "n4", "n5", "n6", "reserve"]
RECORD_INT_FIELDS = ["draw_no", "set_no", "n1", "n2", "n3", "n4", "n5", "n6", "reserve"]
KIND_GEN, KIND_BOUGHT = "생성", "구매"
SALES_CLOSE_HOUR = 20                   # 추첨일(토) 20시에 판매 마감
RANK_LABELS = {1: "1등", 2: "2등", 3: "3등", 4: "4등", 5: "5등", 0: "낙첨"}


def target_draw(when=None):
    """그 시각에 번호를 정했을 때 응모하게 되는 회차 (토요일 20시 이후면 다음 회차)."""
    when = when or dt.datetime.now()
    n = expected_latest_draw(when.date())
    if draw_date(n) == when.date() and when.hour < SALES_CLOSE_HOUR:
        return n
    return n + 1


def draw_of_week(when=None):
    """번호를 저장한 주의 추첨 회차 (일요일~토요일이 한 주, 그 주 토요일 추첨).

    산출해서 저장한 번호에 쓰는 규칙. 토요일에 저장한 번호는 시각과 상관없이
    그날 추첨과 대조한다.
    """
    when = when or dt.datetime.now()
    n = expected_latest_draw(when.date())
    return n if draw_date(n) == when.date() else n + 1


def judge(numbers, win):
    """본번호 6개를 당첨 기록 한 건과 대조한다.

    Returns: (일치 개수, 보너스 일치 여부, 등수) — 등수 0은 낙첨.
    """
    win_set = {win[f"n{i}"] for i in range(1, 7)}
    nums = set(numbers)
    match = len(nums & win_set)
    bonus_hit = win["bonus"] in nums
    if match == 6:
        rank = 1
    elif match == 5:
        rank = 2 if bonus_hit else 3
    elif match == 4:
        rank = 4
    elif match == 3:
        rank = 5
    else:
        rank = 0
    return match, bonus_hit, rank


def load_records(path=None):
    path = path or RECORDS_CSV
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                rows.append({k: (int(r[k] or 0) if k in RECORD_INT_FIELDS else (r[k] or ""))
                             for k in RECORD_FIELDS})
            except (KeyError, ValueError):
                continue                # 손상된 줄은 건너뛴다
    return rows


def _write_records(rows, path=None):
    path = path or RECORDS_CSV
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=RECORD_FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def _record_key(r):
    return (r["draw_no"], r["kind"]) + tuple(r[f"n{i}"] for i in range(1, 7))


def add_records(sets, draw_no, kind, cond="", saved_at=None, path=None):
    """세트 목록을 기록 파일에 추가한다. 세트는 본번호 6개(+예비 1개) 묶음.

    같은 회차·종류에 본번호 6개가 같은 기록이 이미 있으면 건너뛴다.
    Returns: (추가된 건수, 건너뛴 건수)
    """
    rows = load_records(path)
    known = {_record_key(r) for r in rows}
    saved_at = saved_at or dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    added = skipped = 0
    for idx, numbers in enumerate(sets, 1):
        main = sorted(int(n) for n in numbers[:6])
        rec = {"saved_at": saved_at, "draw_no": int(draw_no), "kind": kind,
               "cond": cond, "set_no": idx,
               "reserve": int(numbers[6]) if len(numbers) > 6 else 0}
        rec.update({f"n{i + 1}": n for i, n in enumerate(main)})
        key = _record_key(rec)
        if key in known:
            skipped += 1
            continue
        known.add(key)
        rows.append(rec)
        added += 1
    if added:
        _write_records(rows, path)
    return added, skipped


def delete_batch(saved_at, kind, draw_no, path=None):
    """한 번에 저장한 묶음(저장일시·종류·회차가 같은 기록)을 지운다. Returns: 지운 건수."""
    rows = load_records(path)
    keep = [r for r in rows
            if not (r["saved_at"] == saved_at and r["kind"] == kind
                    and r["draw_no"] == int(draw_no))]
    if len(keep) != len(rows):
        _write_records(keep, path)
    return len(rows) - len(keep)


def move_batch(saved_at, kind, draw_no, new_draw, path=None):
    """한 묶음의 응모 회차를 바꾼다. Returns: 바꾼 건수."""
    rows = load_records(path)
    moved = 0
    for r in rows:
        if r["saved_at"] == saved_at and r["kind"] == kind and r["draw_no"] == int(draw_no):
            r["draw_no"] = int(new_draw)
            moved += 1
    if moved:
        seen, keep = set(), []
        for r in rows:                      # 옮긴 회차에 같은 번호가 이미 있으면 하나만 남긴다
            key = _record_key(r)
            if key not in seen:
                seen.add(key)
                keep.append(r)
        _write_records(keep, path)
    return moved


def import_records_from_excel(xlsx_path=None, path=None):
    """'로또번호관리.xlsx'의 [생성기록] 시트를 기록 파일로 가져온다.

    Excel에는 회차가 없으므로 줄마다 그 줄의 생성일시로 회차를 정한다(draw_of_week).
    전에 다른 회차로 가져온 같은 줄이 있으면 그 회차를 새 규칙대로 고친다.
    Returns: (추가된 건수, 건너뛴 건수, 회차를 고친 건수)
    Raises: FileNotFoundError, PermissionError(Excel에서 열려 있을 때), KeyError(시트 없음)
    """
    import openpyxl
    xlsx_path = xlsx_path or MANAGED_XLSX
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        ws = wb["생성기록"]
        batches = {}
        for row in ws.iter_rows(min_row=2, values_only=True):
            # 열: 생성일시, 범위, 세트, 번호1~6, 예비
            try:
                stamp = str(row[0])[:19]
                when = dt.datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
                nums = [int(v) for v in row[3:9]]
                reserve = int(row[9]) if len(row) > 9 and row[9] is not None else 0
            except (TypeError, ValueError, IndexError):
                continue
            if len(set(nums)) != 6 or min(nums) < 1 or max(nums) > 45:
                continue                # 1~45 범위 밖으로 뽑은 세트는 로또 대조 대상이 아님
            batches.setdefault((stamp, draw_of_week(when), str(row[1] or "")), []
                               ).append(nums + [reserve])
    finally:
        wb.close()

    # 전에 가져온 같은 줄(저장일시·번호가 같음)이 다른 회차로 들어가 있으면 회차를 고친다
    want = {}
    for (stamp, draw_no, _), sets in batches.items():
        for numbers in sets:
            want[(stamp,) + tuple(sorted(numbers[:6]))] = draw_no
    rows = load_records(path)
    fixed = 0
    for r in rows:
        if r["kind"] != KIND_GEN:
            continue
        target = want.get((r["saved_at"],) + tuple(r[f"n{i}"] for i in range(1, 7)))
        if target and r["draw_no"] != target:
            r["draw_no"] = target
            fixed += 1
    if fixed:
        _write_records(rows, path)

    added = skipped = 0
    for (stamp, draw_no, cond), sets in batches.items():
        a, s = add_records(sets, draw_no, KIND_GEN, cond=cond, saved_at=stamp, path=path)
        added += a
        skipped += s
    return added, skipped - fixed, fixed


# ---------------------------------------------------------------- 설정 성적 비교 (과거 회차 대입)

# 비교할 설정 후보: 범위(최소~최대) × 핫넘버 기준(0 = 전체, 숫자 = 최근 N회)
#                   × 후보 개수 × 포함 개수 × 콜드 제외
BT_HOT_SCOPES = (0, 10, 30, 52)
BT_HOT_POOLS = (5, 10, 15)
BT_HOT_YS = (1, 2, 3)
BT_COLD_NS = (0, 5, 10)
BT_RANGE_LOS = (1, 5, 10)                        # 최소값 후보
BT_RANGE_HIS = (45, 40, 35)                      # 최대값 후보
RANDOM_AVG_MATCH = 6 * 6 / 45                      # 무작위 1게임의 평균 일치 개수 (0.8)


def _hot_ranking(prior, recent, lo, hi):
    """prior(그 회차 이전 이력)에서 출현 빈도순 번호 목록. 앱 화면과 같은 방식으로 센다."""
    import pandas as pd
    base = prior if not recent else prior[-recent:]
    flat = [r[f"n{i}"] for r in base for i in range(1, 7)]
    counts = pd.Series(flat).value_counts()
    return [int(n) for n in counts.index if lo <= int(n) <= hi]


def _cold_ranking(prior, lo, hi):
    """가장 오래 안 나온 순서의 번호 목록 (전체 이력 기준)."""
    last_seen = {}
    for rec in prior:
        for i in range(1, 7):
            last_seen[rec[f"n{i}"]] = rec["draw_no"]
    latest_no = prior[-1]["draw_no"]
    gaps = sorted(((latest_no - last_seen.get(n, 0), n) for n in range(1, 46)),
                  key=lambda t: (-t[0], t[1]))
    return [n for _, n in gaps if lo <= n <= hi]


def plan_pools(hot_rank, cold_rank, lo, hi, hot_pool_n, hot_y, cold_n):
    """생성 화면과 같은 규칙으로 (핫 후보, 실제 포함 개수, 콜드 제외, 자유 추첨 번호)를 정한다."""
    hot_pool = hot_rank[:hot_pool_n]
    y = min(hot_y, len(hot_pool))
    skip = set(hot_pool) if y else set()
    cold_exclude = [n for n in cold_rank if n not in skip][:cold_n]
    banned = set(cold_exclude) | skip
    free = [n for n in range(lo, hi + 1) if n not in banned]
    return hot_pool, y, cold_exclude, free


def _hyper(pool, good, draw):
    """pool개 중 good개가 당첨번호일 때 draw개를 뽑아 k개 맞을 확률 목록 [P(0), P(1), ...]."""
    import math
    total = math.comb(pool, draw)
    return [math.comb(good, k) * math.comb(pool - good, draw - k) / total
            for k in range(draw + 1)]


def _expected_result(hot_pool, y, free, win_set):
    """한 회차에서 이 설정으로 1게임을 뽑았을 때 (평균 일치 개수, 3개 이상 맞을 확률).

    본번호 = 핫 후보에서 y개 + 자유 번호에서 (6-y)개. 뽑기를 흉내 내지 않고 확률로 계산한다.
    """
    ph = _hyper(len(hot_pool), len(win_set & set(hot_pool)), y) if y else [1.0]
    pf = _hyper(len(free), len(win_set & set(free)), 6 - y)
    avg = p3 = 0.0
    for h, a in enumerate(ph):
        for f, b in enumerate(pf):
            avg += (h + f) * a * b
            if h + f >= 3:
                p3 += a * b
    return avg, p3


def backtest_ranges(extra=None):
    """비교할 (최소값, 최대값) 후보. extra로 현재 쓰는 범위를 넘기면 함께 비교한다."""
    ranges = [(lo, hi) for lo in BT_RANGE_LOS for hi in BT_RANGE_HIS]
    if extra:
        lo, hi = max(int(extra[0]), 1), min(int(extra[1]), 45)
        if hi - lo + 1 >= 7 and (lo, hi) not in ranges:
            ranges.append((lo, hi))
    return ranges


def backtest_settings(history, weeks=(5, 10), ranges=None):
    """최근 회차들에 설정 후보를 하나씩 대입해 성적을 비교한다.

    후보 = 범위(최소값~최대값) × 핫넘버 옵션 × 콜드넘버 옵션.
    각 회차마다 '그 회차 직전까지의 이력'으로 핫/콜드를 다시 정하고, 그 설정으로
    뽑은 1게임이 실제 당첨번호와 얼마나 맞았을지를 확률로 계산해 회차 평균을 낸다.

    Returns: 후보별 dict 목록. 키: lo, hi, hot_recent(0=전체), hot_pool_n, hot_y, cold_n,
             label, avg{주}(평균 일치 개수), win{주}(5등 이상 확률) — 주는 weeks의 각 값.
    """
    ranges = ranges or backtest_ranges()
    span = max(weeks)
    if len(history) < span + 10:
        return []

    combos = [(0, 0, 0, c) for c in BT_COLD_NS]
    combos += [(s, p, y, c) for s in BT_HOT_SCOPES for p in BT_HOT_POOLS
               for y in BT_HOT_YS for c in BT_COLD_NS]

    per_draw = []                                   # 최근 회차부터 과거 순
    for back in range(1, span + 1):
        idx = len(history) - back
        prior, target = history[:idx], history[idx]
        win_set = {target[f"n{i}"] for i in range(1, 7)}
        # 순위는 1~45 전체로 한 번만 구하고, 범위마다 걸러 쓴다(화면과 같은 결과)
        hot_full = {s: _hot_ranking(prior, s, 1, 45) for s in BT_HOT_SCOPES}
        cold_full = _cold_ranking(prior, 1, 45)
        row = {}
        for lo, hi in ranges:
            hot_ranks = {s: [n for n in r if lo <= n <= hi] for s, r in hot_full.items()}
            cold_rank = [n for n in cold_full if lo <= n <= hi]
            for combo in combos:
                s, p, y, c = combo
                hot_pool, y_eff, _, free = plan_pools(hot_ranks[s], cold_rank, lo, hi, p, y, c)
                if y_eff < y or len(free) < 7 - y_eff:
                    row[(lo, hi) + combo] = None    # 이 범위에서는 만들 수 없는 설정
                else:
                    row[(lo, hi) + combo] = _expected_result(hot_pool, y_eff, free, win_set)
        per_draw.append(row)

    results = []
    for lo, hi in ranges:
        for combo in combos:
            key = (lo, hi) + combo
            if any(row[key] is None for row in per_draw):
                continue
            s, p, y, c = combo
            parts = [f"범위 {lo}~{hi}"]
            if y:
                parts.append(f"핫({'전체' if not s else f'최근 {s}회'}) 상위 {p}개 중 {y}개 포함")
            if c:
                parts.append(f"콜드 {c}개 제외")
            if len(parts) == 1:
                parts.append("핫/콜드 없음")
            res = {"lo": lo, "hi": hi, "hot_recent": s, "hot_pool_n": p, "hot_y": y,
                   "cold_n": c, "label": " · ".join(parts)}
            for w in weeks:
                vals = [per_draw[i][key] for i in range(w)]
                res[f"avg{w}"] = sum(v[0] for v in vals) / w
                res[f"win{w}"] = sum(v[1] for v in vals) / w
            results.append(res)
    return results


# ---------------------------------------------------------------- Excel 관리

# 동행복권 공식 볼 색상 (lotto_app.BALL_COLORS와 동일, ARGB 없이 RGB hex)
BALL_FILLS = [
    (10, "FBC400", "5C4A00"),
    (20, "69C8F2", "0B3A52"),
    (30, "FF7272", "5B1010"),
    (40, "AAAAAA", "2E2E2E"),
    (45, "B0D840", "324A00"),
]


def _ball_fill(n):
    for limit, bg, fg in BALL_FILLS:
        if n <= limit:
            return bg, fg
    return "8B7AD9", "FFFFFF"          # 45 초과 범위는 보라


def export_to_excel(sets, lo, hi, history=None, path=MANAGED_XLSX, condition=""):
    """생성된 세트를 관리용 통합문서에 누적 기록한다.

    [생성기록] 시트: 생성일시·범위·세트별 번호 7개를 계속 누적.
    [당첨이력] 시트: 캐시된 전체 당첨 이력으로 갱신.

    Returns: 저장된 파일 경로.
    Raises: PermissionError (파일이 Excel에서 열려 있을 때 등).
    """
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    if os.path.exists(path):
        wb = openpyxl.load_workbook(path)
    else:
        wb = openpyxl.Workbook()
        wb.remove(wb.active)

    bold = Font(bold=True)
    center = Alignment(horizontal="center")

    # ---- [생성기록] 누적 ----
    gen_headers = (["생성일시", "범위", "세트"]
                   + [f"번호{i}" for i in range(1, 7)] + ["예비"])
    if "생성기록" in wb.sheetnames:
        ws = wb["생성기록"]
    else:
        ws = wb.create_sheet("생성기록", 0)
        for c, h in enumerate(gen_headers, 1):
            cell = ws.cell(row=1, column=c, value=h)
            cell.font = bold
            cell.alignment = center
        widths = [19, 30, 6] + [8] * 7
        for c, wdt in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(c)].width = wdt
        ws.freeze_panes = "A2"

    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    range_label = f"{lo}~{hi}" + (f" ({condition})" if condition else "")
    start = ws.max_row + 1
    white_fill = PatternFill("solid", start_color="FFFFFF")
    thick_bottom = Border(bottom=Side(style="thick", color="000000"))
    n_cols = len(gen_headers)
    for idx, numbers in enumerate(sets, 1):
        row = [now, range_label, idx] + list(numbers)
        r = start + idx - 1
        for c, v in enumerate(row, 1):
            cell = ws.cell(row=r, column=c, value=v)
            if c >= 3:
                cell.alignment = center
            if 4 <= c <= 9:                     # 본번호 6개: 볼 색상 배경
                bg, fg = _ball_fill(v)
                cell.fill = PatternFill("solid", start_color=bg)
                cell.font = Font(bold=True, color=fg)
            elif c == 10:                       # 예비번호: 흰색 배경
                cell.fill = white_fill
        if idx % 5 == 0:                        # 세트 5개마다 굵은 선으로 구분
            for c in range(1, n_cols + 1):
                ws.cell(row=r, column=c).border = thick_bottom

    # ---- [당첨이력] 갱신 ----
    if history:
        if "당첨이력" in wb.sheetnames:
            wb.remove(wb["당첨이력"])
        ws2 = wb.create_sheet("당첨이력")
        headers = ["회차", "추첨일", "번호1", "번호2", "번호3", "번호4", "번호5", "번호6",
                   "보너스", "1등 당첨자수", "1등 당첨금"]
        for c, h in enumerate(headers, 1):
            cell = ws2.cell(row=1, column=c, value=h)
            cell.font = bold
            cell.alignment = center
        for r, rec in enumerate(sorted(history, key=lambda x: -x["draw_no"]), 2):
            vals = [rec["draw_no"], rec["date"], rec["n1"], rec["n2"], rec["n3"],
                    rec["n4"], rec["n5"], rec["n6"], rec["bonus"],
                    rec["first_winners"], rec["first_amount"]]
            for c, v in enumerate(vals, 1):
                ws2.cell(row=r, column=c, value=v)
        widths2 = [7, 11] + [7] * 7 + [12, 15]
        for c, wdt in enumerate(widths2, 1):
            ws2.column_dimensions[get_column_letter(c)].width = wdt
        ws2.freeze_panes = "A2"
        for r in range(2, ws2.max_row + 1):
            ws2.cell(row=r, column=11).number_format = "#,##0"

    wb.save(path)
    return path


if __name__ == "__main__":
    # 단독 실행/디버깅용: 캐시 로드 → 온라인 갱신 → 최신 회차 출력
    hist = load_history()
    print(f"캐시 로드: {len(hist)}건 (1~{hist[-1]['draw_no']}회)" if hist else "캐시 없음")
    try:
        hist, added = update_history(hist)
        print(f"온라인 갱신: 신규 {added}건, 최신 {hist[-1]['draw_no']}회 ({hist[-1]['date']})")
    except Exception as e:
        print(f"온라인 갱신 실패: {e}")
    if hist:
        latest = hist[-1]
        nums = [latest[f"n{i}"] for i in range(1, 7)]
        print(f"최신 당첨번호: {nums} + 보너스 {latest['bonus']}")
