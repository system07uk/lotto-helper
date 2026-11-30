# -*- coding: utf-8 -*-
"""로또 6/45 도우미 — 당첨번호 분석 · 설정 추천 · 번호 생성 · 당첨 확인 (Streamlit).

실행: run.bat  (또는 streamlit run lotto_app.py)
"""

import base64
import json
import math
import os
import random
from urllib.parse import urlparse

import altair as alt
import pandas as pd
import streamlit as st

import lotto_data
import lotto_phone

# 브라우저 탭 아이콘: 소스 옆(또는 exe 번들 안)의 lotto_helper.png, 없으면 클로버.
# 파일 경로를 그대로 넘기면 Streamlit이 임시 주소로 바꿨다가 곧 지워 아이콘이 사라지므로
# 그림을 data 주소로 직접 넣는다.
def _page_icon():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lotto_helper.png")
    try:
        with open(path, "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
    except OSError:
        return "🍀"


st.set_page_config(page_title="로또 6/45 도우미", page_icon=_page_icon(), layout="wide")

# ---------------------------------------------------------------- 설정 저장/복원

SETTINGS_FILE = os.path.join(lotto_data.BASE_DIR, "lotto_settings.json")

# 메뉴는 작업 흐름 순서: 지난 결과 보기 → 설정 정하기 → 번호 뽑기 → 당첨 확인
PAGE_ANALYSIS = "① 당첨번호 분석"
PAGE_RECOMMEND = "② 설정 추천 (최근 성적)"
PAGE_GEN = "③ 번호 생성"
PAGE_RECORDS = "④ 산출 기록 · 당첨 확인"
PAGES = [PAGE_ANALYSIS, PAGE_RECOMMEND, PAGE_GEN, PAGE_RECORDS]

SETTING_DEFAULTS = {
    "page": PAGE_ANALYSIS,                         # 마지막으로 보던 페이지
    "ana_scope": "전체", "ana_recent": 52,          # 분석 페이지
    "gen_lo": 1, "gen_hi": 45, "gen_count": 5,     # 생성 페이지 기본 입력
    "hot_scope": "전체", "hot_recent": 52,          # 핫/콜드 옵션
    "hot_pool_n": 10, "hot_y": 0, "cold_n": 0,
    # 구매 번호와 다른 조합 옵션
    "bought_text": "",        # 구매한 게임 (줄마다 번호 6개)
    "bought_draw": 0,         # QR에서 읽은 회차 (모르면 0)
    "bought_max": -1,         # 게임당 겹침 허용 개수 (-1 = 사용 안 함)
    "bought_shape": False,    # 홀짝·구간 분포가 같은 조합도 제외
}
SETTING_RANGES = {
    "ana_recent": (10, 500), "gen_lo": (1, 9999), "gen_hi": (1, 9999),
    "gen_count": (1, 1000), "hot_recent": (10, 500),
    "hot_pool_n": (0, 20), "hot_y": (0, 6), "cold_n": (0, 20),
    "bought_draw": (0, 99999), "bought_max": (-1, 2),
}


def _sanitize_setting(key, value):
    if key == "page":
        if value in PAGES:
            return value
        # 메뉴 번호가 바뀌기 전에 저장된 이름("② 번호 생성" 등)은 제목으로 찾아 준다
        title = value.split(" ", 1)[-1] if isinstance(value, str) else ""
        return next((p for p in PAGES if p.split(" ", 1)[-1] == title),
                    SETTING_DEFAULTS[key])
    if key in ("ana_scope", "hot_scope"):
        return value if value in ("전체", "최근 N회") else SETTING_DEFAULTS[key]
    if key == "bought_text":
        return value[:5000] if isinstance(value, str) else ""
    if key == "bought_shape":
        return value if isinstance(value, bool) else False
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return SETTING_DEFAULTS[key]
    low, high = SETTING_RANGES[key]
    return min(max(int(value), low), high)


# 영구 설정은 st.session_state.settings(dict)에 따로 보관한다.
# Streamlit은 렌더링되지 않은 위젯의 상태를 버리고 키 값을 과거 주입값으로
# 되돌리기 때문에(페이지 전환 시), 위젯 키를 그대로 믿을 수 없다.
# 그래서 (1) 위젯 변경 순간 on_change 콜백으로 settings에 기록하고,
# (2) 매 실행 시작 때 settings 값을 위젯 키에 무조건 재주입한다.
if "settings" not in st.session_state:
    saved = {}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        pass
    st.session_state.settings = {
        k: _sanitize_setting(k, saved.get(k, default))
        for k, default in SETTING_DEFAULTS.items()
    }

for _k, _v in st.session_state.settings.items():
    st.session_state[_k] = _v


def persist(key):
    """위젯 on_change 콜백: 바뀐 값을 settings에 기록."""
    st.session_state.settings[key] = st.session_state[key]


def save_settings():
    payload = json.dumps(st.session_state.settings, ensure_ascii=False, indent=2)
    if st.session_state.get("_settings_last") == payload:
        return
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            f.write(payload)
        st.session_state._settings_last = payload
    except OSError:
        pass

# ---- 차트 공통 스타일 (단일 계열: 파랑) ----
SERIES = "#2a78d6"
INK_MUTED = "#898781"
GRID = "#e1e0d9"
BASELINE = "#c3c2b7"

# 동행복권 공식 볼 색상 (1~45), 45 초과 범위는 보라로 표시
BALL_COLORS = [
    (10, "#fbc400", "#5c4a00"),
    (20, "#69c8f2", "#0b3a52"),
    (30, "#ff7272", "#5b1010"),
    (40, "#aaaaaa", "#2e2e2e"),
    (45, "#b0d840", "#324a00"),
]


def ball_color(n):
    for limit, bg, fg in BALL_COLORS:
        if n <= limit:
            return bg, fg
    return "#8b7ad9", "#ffffff"


def balls_html(numbers, size=36, extra=None, hits=None, ring=None):
    """숫자 목록을 색상 볼로 렌더링. extra는 보너스처럼 '+' 뒤에 붙는 번호.

    hits(집합)를 주면 거기 없는 번호는 흐리게 그린다(맞은 번호 강조).
    ring(번호)은 보너스 번호와 일치한 볼에 테두리를 두른다.
    """
    def one(n):
        bg, fg = ball_color(n)
        dim = "opacity:.28;" if hits is not None and n not in hits and n != ring else ""
        edge = f"outline:2px solid {SERIES};outline-offset:1px;" if n == ring else ""
        return (f'<span style="display:inline-block;width:{size}px;height:{size}px;'
                f'border-radius:50%;background:{bg};color:{fg};text-align:center;'
                f'line-height:{size}px;font-weight:700;font-size:{int(size*0.42)}px;'
                f'margin:2px;box-shadow:inset -2px -3px 4px rgba(0,0,0,.18);{dim}{edge}">{n}</span>')
    html = "".join(one(n) for n in numbers)
    if extra is not None:
        html += (f'<span style="display:inline-block;margin:0 6px;color:{INK_MUTED};'
                 f'font-weight:700;vertical-align:middle;">+</span>') + one(extra)
    return html


def style_chart(chart):
    return (chart
            .configure_view(strokeWidth=0)
            .configure_axis(gridColor=GRID, domainColor=BASELINE,
                            labelColor=INK_MUTED, titleColor=INK_MUTED,
                            labelFontSize=11, titleFontSize=12))


# ---------------------------------------------------------------- 핸드폰 입력 화면

@st.cache_resource
def _phone_hub():
    """PC 화면과 핸드폰 화면이 함께 쓰는 보관함 (프로그램이 켜져 있는 동안 하나)."""
    return lotto_phone.Hub()


def _phone_page(hub):
    """핸드폰 전용 화면: 영수증 사진을 올리면 PC가 QR을 읽어 PC 화면으로 넘긴다."""
    st.subheader("🎫 로또 영수증 보내기")
    st.caption("아래 버튼을 눌러 영수증을 찍거나 찍어 둔 사진을 고르세요. "
               "오른쪽 위 QR이 선명하게 나오면 됩니다. 여러 장을 한꺼번에 골라도 됩니다.")
    files = st.file_uploader("영수증 사진", type=["jpg", "jpeg", "png"],
                             accept_multiple_files=True, key="phone_upload",
                             label_visibility="collapsed")
    done = st.session_state.setdefault("_phone_done", {})
    for f in files or []:
        if f.file_id in done:
            continue
        try:
            draw_no, games = lotto_data.read_ticket_image(f)
            hub.push(draw_no, games)
            done[f.file_id] = ("ok", draw_no, games)
        except (RuntimeError, ValueError) as e:
            done[f.file_id] = ("err", str(e), None)
        except Exception as e:
            done[f.file_id] = ("err", f"사진을 읽지 못했습니다: {e}", None)
    for f in files or []:
        kind, a, games = done[f.file_id]
        if kind == "ok":
            st.success(f"{a}회 {len(games)}게임을 PC로 보냈습니다.")
            st.markdown("".join(f'<div style="white-space:nowrap;">{balls_html(g, size=30)}</div>'
                                for g in games), unsafe_allow_html=True)
        else:
            st.error(a)
    if not files:
        st.info("사진을 보내면 PC 화면의 '읽은 게임'에 바로 나타납니다.")


_phone_token = st.query_params.get("phone")
if _phone_token is not None or not lotto_phone.is_local_client(st.context.ip_address):
    # 다른 기기에서는 PC 화면의 QR에 든 암호가 맞을 때만, 그것도 이 화면만 열어 준다.
    if _phone_hub().check(_phone_token):
        _phone_page(_phone_hub())
    else:
        st.error("이 주소로는 열 수 없습니다. PC 화면의 QR을 다시 찍어 주세요. "
                 "(프로그램을 다시 켜면 QR이 바뀝니다)")
    st.stop()

# ---------------------------------------------------------------- 데이터 로드

@st.cache_data(show_spinner=False)
def _initial_load():
    return lotto_data.load_history()


if "history" not in st.session_state:
    st.session_state.history = _initial_load()

if "auto_updated" not in st.session_state:
    st.session_state.auto_updated = True
    try:
        rows, added = lotto_data.update_history(st.session_state.history)
        st.session_state.history = rows
        st.session_state.update_msg = (
            f"신규 {added}개 회차를 받아왔습니다." if added else "이미 최신 상태입니다.")
        st.session_state.update_ok = True
    except Exception as e:
        st.session_state.update_msg = f"온라인 갱신 실패(오프라인 데이터 사용): {e}"
        st.session_state.update_ok = False

history = st.session_state.history

# ---------------------------------------------------------------- 사이드바

with st.sidebar:
    st.title("🍀 로또 6/45 도우미")
    page = st.radio("페이지", PAGES,
                    label_visibility="collapsed", key="page",
                    on_change=persist, args=("page",))
    st.divider()
    if history:
        st.caption(f"보유 데이터: 1~{history[-1]['draw_no']}회 ({len(history)}건)")
    msg = st.session_state.get("update_msg", "")
    if msg:
        (st.caption if st.session_state.get("update_ok") else st.warning)(msg)
    if st.button("🔄 당첨번호 갱신", key="btn_refresh", width="stretch"):
        try:
            with st.spinner("동행복권에서 확인 중..."):
                rows, added = lotto_data.update_history(st.session_state.history)
            st.session_state.history = rows
            st.session_state.update_msg = (
                f"신규 {added}개 회차를 받아왔습니다." if added else "이미 최신 상태입니다.")
            st.session_state.update_ok = True
        except Exception as e:
            st.session_state.update_msg = f"갱신 실패: {e}"
            st.session_state.update_ok = False
        st.rerun()

if not history:
    st.error("당첨 이력 데이터가 없습니다. 인터넷 연결 후 사이드바의 [당첨번호 갱신]을 누르거나, "
             "동행복권에서 내려받은 '로또 회차별 당첨번호_*.xlsx' 파일을 이 폴더에 넣어주세요.")
    st.stop()

df = pd.DataFrame(history)

# ================================================================ 분석 페이지

if page == PAGE_ANALYSIS:
    latest = history[-1]

    st.subheader(f"최신 {latest['draw_no']}회 · {latest['date']} 추첨")
    c1, c2 = st.columns([3, 2])
    with c1:
        nums = [latest[f"n{i}"] for i in range(1, 7)]
        st.markdown(balls_html(nums, size=44, extra=latest["bonus"]),
                    unsafe_allow_html=True)
        st.caption("당첨번호 6개 + 보너스")
    with c2:
        m1, m2 = st.columns(2)
        m1.metric("1등 당첨자", f"{latest['first_winners']}명")
        m2.metric("1등 당첨금(1인)", f"{latest['first_amount']:,}원")

    st.divider()

    # ---- 분석 범위 ----
    fc1, fc2 = st.columns([1, 3])
    with fc1:
        scope = st.radio("분석 범위", ["전체", "최근 N회"], horizontal=True,
                         key="ana_scope", on_change=persist, args=("ana_scope",))
    with fc2:
        n_recent = st.slider("최근 N회", 10, 500, step=1, key="ana_recent",
                             on_change=persist, args=("ana_recent",),
                             disabled=(scope == "전체"))
    sub = df if scope == "전체" else df.tail(n_recent)
    st.caption(f"분석 대상: {sub.iloc[0]['draw_no']}회 ~ {sub.iloc[-1]['draw_no']}회 "
               f"({len(sub)}회분, 보너스 번호 제외)")

    num_cols = ["n1", "n2", "n3", "n4", "n5", "n6"]
    all_nums = sub[num_cols].to_numpy().ravel()
    freq = pd.Series(all_nums).value_counts().reindex(range(1, 46), fill_value=0)
    freq_df = pd.DataFrame({"번호": freq.index, "출현": freq.values})

    # ---- 출현 빈도 ----
    st.subheader("번호별 출현 빈도")
    bar = (alt.Chart(freq_df)
           .mark_bar(color=SERIES, cornerRadiusTopLeft=3, cornerRadiusTopRight=3,
                     width={"band": 0.7})
           .encode(x=alt.X("번호:O", axis=alt.Axis(labelAngle=0, title=None)),
                   y=alt.Y("출현:Q", axis=alt.Axis(title="출현 횟수")),
                   tooltip=[alt.Tooltip("번호:O"), alt.Tooltip("출현:Q", title="출현 횟수")])
           .properties(height=280))
    mean_rule = (alt.Chart(pd.DataFrame({"y": [freq.mean()]}))
                 .mark_rule(color=INK_MUTED, strokeDash=[4, 3])
                 .encode(y="y:Q"))
    st.altair_chart(style_chart(bar + mean_rule), width="stretch")
    st.caption(f"점선 = 평균 출현 횟수 {freq.mean():.1f}회")

    # ---- 핫 / 콜드 ----
    h1, h2 = st.columns(2)
    with h1:
        st.subheader("🔥 핫 넘버")
        st.caption("선택 범위에서 가장 자주 나온 번호")
        hot = freq.sort_values(ascending=False).head(7)
        st.markdown(balls_html(list(hot.index)), unsafe_allow_html=True)
        st.caption(" · ".join(f"{n}번 {c}회" for n, c in hot.items()))
    with h2:
        st.subheader("🧊 콜드 넘버")
        st.caption("마지막 출현 이후 가장 오래 쉬고 있는 번호 (전체 이력 기준)")
        last_seen = {}
        for rec in history:
            for i in range(1, 7):
                last_seen[rec[f"n{i}"]] = rec["draw_no"]
        latest_no = history[-1]["draw_no"]
        gaps = {n: latest_no - last_seen.get(n, 0) for n in range(1, 46)}
        cold = sorted(gaps.items(), key=lambda kv: -kv[1])[:7]
        st.markdown(balls_html([n for n, _ in cold]), unsafe_allow_html=True)
        st.caption(" · ".join(f"{n}번 {g}회째 미출현" for n, g in cold))

    st.divider()

    # ---- 홀짝 / 구간 / 번호합 ----
    g1, g2, g3 = st.columns([1, 2, 2])

    with g1:
        st.subheader("홀 / 짝")
        odd = int((all_nums % 2 == 1).sum())
        even = int(len(all_nums) - odd)
        st.metric("홀수", f"{odd}개", f"{odd / len(all_nums) * 100:.1f}%",
                  delta_color="off")
        st.metric("짝수", f"{even}개", f"{even / len(all_nums) * 100:.1f}%",
                  delta_color="off")

    with g2:
        st.subheader("구간별 분포")
        bands = ["1~10", "11~20", "21~30", "31~40", "41~45"]
        band_idx = pd.cut(all_nums, bins=[0, 10, 20, 30, 40, 45], labels=bands)
        band_df = (pd.Series(band_idx).value_counts().reindex(bands, fill_value=0)
                   .rename_axis("구간").reset_index(name="출현"))
        band_chart = (alt.Chart(band_df)
                      .mark_bar(color=SERIES, cornerRadiusTopLeft=3,
                                cornerRadiusTopRight=3, width={"band": 0.6})
                      .encode(x=alt.X("구간:O", sort=bands,
                                      axis=alt.Axis(labelAngle=0, title=None)),
                              y=alt.Y("출현:Q", axis=alt.Axis(title="출현 횟수")),
                              tooltip=["구간:O", alt.Tooltip("출현:Q", title="출현 횟수")])
                      .properties(height=240))
        st.altair_chart(style_chart(band_chart), width="stretch")

    with g3:
        st.subheader("번호합 분포")
        sums = sub[num_cols].sum(axis=1)
        sum_df = pd.DataFrame({"번호합": sums})
        sum_chart = (alt.Chart(sum_df)
                     .mark_bar(color=SERIES, cornerRadiusTopLeft=3,
                               cornerRadiusTopRight=3)
                     .encode(x=alt.X("번호합:Q", bin=alt.Bin(step=15),
                                     axis=alt.Axis(title="당첨번호 6개의 합")),
                             y=alt.Y("count():Q", axis=alt.Axis(title="회차 수")),
                             tooltip=[alt.Tooltip("번호합:Q", bin=alt.Bin(step=15),
                                                  title="번호합 구간"),
                                      alt.Tooltip("count():Q", title="회차 수")])
                     .properties(height=240))
        st.altair_chart(style_chart(sum_chart), width="stretch")
        st.caption(f"평균 {sums.mean():.0f} · 최소 {sums.min()} · 최대 {sums.max()}")

    st.divider()

    # ---- 최근 당첨번호 ----
    st.subheader("최근 당첨번호")
    for rec in history[-1:-11:-1]:
        r1, r2 = st.columns([1, 5])
        r1.markdown(f"**{rec['draw_no']}회**<br/>"
                    f"<span style='color:{INK_MUTED};font-size:12px'>{rec['date']}</span>",
                    unsafe_allow_html=True)
        r2.markdown(balls_html([rec[f"n{i}"] for i in range(1, 7)], size=30,
                               extra=rec["bonus"]), unsafe_allow_html=True)

    with st.expander("전체 이력 표로 보기"):
        show = df.sort_values("draw_no", ascending=False).rename(columns={
            "draw_no": "회차", "date": "추첨일", "bonus": "보너스",
            "first_winners": "1등 당첨자수", "first_amount": "1등 당첨금",
            **{f"n{i}": f"번호{i}" for i in range(1, 7)}})
        st.dataframe(show, width="stretch", hide_index=True, height=420)

# ================================================================ 생성 페이지

elif page == PAGE_GEN:
    st.subheader("번호 생성")
    st.caption("범위 내에서 중복 없이 7개를 뽑아 본번호 6개는 오름차순으로 정렬하고, "
               "예비 1개는 뒤에 따로 표시합니다. 같은 조합(7개 기준)의 세트는 자동으로 제외됩니다.")

    i1, i2, i3 = st.columns(3)
    lo = int(i1.number_input("최소값", min_value=1, max_value=9999, step=1,
                             key="gen_lo", on_change=persist, args=("gen_lo",)))
    hi = int(i2.number_input("최대값", min_value=1, max_value=9999, step=1,
                             key="gen_hi", on_change=persist, args=("gen_hi",)))
    count = int(i3.number_input("세트 수", min_value=1, max_value=1000, step=1,
                                key="gen_count", on_change=persist, args=("gen_count",)))

    # ---- 구매 번호와 다른 조합 옵션 ----
    BOUGHT_LABELS = {-1: "사용 안 함", 0: "0개 (구매 번호를 아예 안 씀)",
                     1: "1개까지", 2: "2개까지"}
    bought_games, bought_max, bought_shape = [], -1, False

    with st.expander("🎫 구매한 번호와 다른 조합으로 뽑기",
                     expanded=st.session_state.settings["bought_max"] >= 0):
        st.caption("이미 산 게임이 모두 낙첨(0~2개 일치)이라고 보고, 그 게임들과 "
                   "많이 겹치지 않는 조합만 뽑습니다. 당첨 확률을 높여 주지는 않고, "
                   "이미 산 번호와 중복되지 않게 골라 주는 기능입니다.")

        # 넓은 화면을 고르게 쓰도록 3단으로 나눈다: 번호 넣기 | 읽은 게임 | 뽑기 조건·저장
        col_in, col_games, col_opt = st.columns([5, 5, 4], gap="large")

        # ---- 1단: 번호 넣기 ----
        with col_in:
            st.markdown("**1. 구매 번호 넣기**")

            # 핸드폰이 보낸 영수증이 있으면 먼저 반영한다 (아래 입력 칸을 그리기 전에)
            hub = _phone_hub()
            st.session_state.setdefault("_phone_seq", hub.seq)
            phone_items = hub.since(st.session_state._phone_seq)
            if phone_items:
                st.session_state._phone_seq = phone_items[-1][0]
                old_games, _ = lotto_data.parse_games_text(
                    st.session_state.settings["bought_text"])
                merged, m_draw, _ = lotto_phone.merge_games(
                    old_games, st.session_state.settings["bought_draw"], phone_items)
                text = lotto_data.games_to_text(merged)
                st.session_state.settings["bought_text"] = text
                st.session_state.settings["bought_draw"] = m_draw
                st.session_state["bought_text"] = text
                st.session_state.pop("_bought_saved", None)
                st.session_state._bought_msg = (
                    "ok", f"핸드폰에서 {m_draw}회 영수증을 받았습니다. (모두 {len(merged)}게임)")

            up = st.file_uploader("영수증 사진에서 QR로 읽기 (jpg / png)",
                                  type=["jpg", "jpeg", "png"], key="bought_upload")
            if up is not None:
                stamp = (up.name, up.size)
                if st.session_state.get("_bought_stamp") != stamp:
                    st.session_state._bought_stamp = stamp
                    try:
                        qr_draw, qr_games = lotto_data.read_ticket_image(up)
                        text = lotto_data.games_to_text(qr_games)
                        st.session_state.settings["bought_text"] = text
                        st.session_state.settings["bought_draw"] = qr_draw
                        st.session_state["bought_text"] = text
                        st.session_state.pop("_bought_saved", None)
                        st.session_state._bought_msg = (
                            "ok", f"{qr_draw}회 영수증에서 {len(qr_games)}게임을 읽었습니다.")
                    except (RuntimeError, ValueError) as e:
                        st.session_state._bought_msg = ("err", str(e))
                    except Exception as e:
                        st.session_state._bought_msg = ("err", f"사진을 읽지 못했습니다: {e}")
            else:
                st.session_state.pop("_bought_stamp", None)
            bmsg = st.session_state.get("_bought_msg")
            if bmsg:
                (st.success if bmsg[0] == "ok" else st.error)(bmsg[1])

            # ---- 핸드폰으로 찍어서 넣기: 접속용 QR을 보여 주고, 들어오면 화면을 새로 그린다 ----
            if st.toggle("📱 핸드폰으로 찍어서 넣기", key="phone_on"):
                port = urlparse(st.context.url or "").port or st.get_option("server.port")
                addrs = lotto_phone.lan_addresses()
                if not addrs:
                    st.warning("이 PC의 내부 주소를 찾지 못했습니다. 와이파이나 랜선 연결을 확인해주세요.")
                else:
                    ip = addrs[0]
                    if len(addrs) > 1:
                        ip = st.selectbox("PC 주소 (핸드폰에서 안 열리면 다른 주소로)", addrs,
                                          key="phone_ip")
                    phone_url = f"http://{ip}:{port}/?phone={hub.token}"
                    q_col, t_col = st.columns([2, 3])
                    q_col.image(lotto_phone.qr_png(phone_url), width=170)
                    t_col.markdown(
                        "1. 핸드폰을 PC와 **같은 와이파이**에 연결\n"
                        "2. 핸드폰 카메라로 이 QR 찍기\n"
                        "3. 열린 화면에서 영수증 찍기")
                    st.caption("보낸 번호는 여기에 바로 들어옵니다. QR은 프로그램을 켤 때마다 바뀌며, "
                               "이 QR 없이는 다른 기기에서 프로그램을 열 수 없습니다.")

                    if lotto_phone.IS_WINDOWS:
                        fw = lotto_phone.firewall_status(port)
                        if fw == "ok":
                            st.caption("🛡️ Windows 방화벽: 허용 규칙이 들어 있습니다.")
                            if st.button("허용 규칙 지우기", key="btn_fw_remove"):
                                lotto_phone.firewall_remove()
                                st.rerun()
                        else:
                            st.caption(
                                "핸드폰에서 화면이 열리지 않으면 Windows 방화벽이 막고 있는 것입니다. "
                                "아래 버튼을 누르고 승인 창에서 '예'를 누르면, 같은 네트워크의 기기가 "
                                f"이 프로그램(포트 {port})에만 접속할 수 있게 됩니다."
                                + (" (프로그램 위치나 포트가 바뀌어 다시 허용해야 합니다)"
                                   if fw == "stale" else ""))
                            if st.button("🛡️ 방화벽에서 허용하기", key="btn_fw_allow"):
                                if lotto_phone.firewall_allow(port):
                                    st.rerun()
                                st.warning("허용하지 못했습니다. 승인 창에서 '예'를 눌러야 합니다.")

                    @st.fragment(run_every=2)
                    def _phone_watch():
                        if _phone_hub().seq > st.session_state.get("_phone_seq", 0):
                            st.rerun()

                    _phone_watch()

            def _bought_text_changed():
                persist("bought_text")
                st.session_state.settings["bought_draw"] = 0   # 손으로 고치면 회차는 알 수 없음
                st.session_state.pop("_bought_msg", None)
                st.session_state.pop("_bought_saved", None)

            st.text_area("또는 직접 입력 (한 줄에 한 게임, 번호 6개)", key="bought_text",
                         height=160, placeholder="03 08 16 22 26 42\n05 06 09 15 23 43",
                         on_change=_bought_text_changed)
            bought_games, bought_errors = lotto_data.parse_games_text(
                st.session_state.settings["bought_text"])
            for err in bought_errors:
                st.warning(err)

        bought_draw = st.session_state.settings["bought_draw"]

        # ---- 2단: 읽은 게임 (그 회차 추첨 결과가 있으면 몇 개 맞았는지 함께) ----
        with col_games:
            st.markdown(f"**2. 읽은 게임** ({len(bought_games)}게임)")
            if bought_games:
                win = next((r for r in history if r["draw_no"] == bought_draw), None)
                win_set = {win[f"n{i}"] for i in range(1, 7)} if win else None
                # 게임 한 줄 = 이름 + 볼 6개 + 일치 개수. 창이 좁아도 볼이 두 줄로
                # 갈라지지 않도록 한 덩어리 HTML로 그린다
                game_rows = []
                for gi, g in enumerate(bought_games):
                    name = chr(65 + gi) if gi < 26 else str(gi + 1)
                    hit = (f"<span style='color:{INK_MUTED};font-size:13px;margin-left:8px'>"
                           f"{len(win_set & set(g))}개 일치</span>") if win_set is not None else ""
                    game_rows.append(
                        "<div style='display:flex;align-items:center;flex-wrap:wrap;"
                        "margin-bottom:6px'>"
                        f"<span style='font-weight:700;width:22px'>{name}</span>"
                        f"<span style='white-space:nowrap'>{balls_html(g, size=28)}</span>"
                        f"{hit}</div>")
                st.markdown("".join(game_rows), unsafe_allow_html=True)
                used = sorted(set().union(*bought_games))
                if win is not None:
                    st.markdown(f"<span style='color:{INK_MUTED};font-size:13px'>"
                                f"{bought_draw}회 당첨번호</span><br/>"
                                + balls_html([win[f"n{i}"] for i in range(1, 7)], size=24,
                                             extra=win["bonus"]), unsafe_allow_html=True)
                elif bought_draw:
                    st.caption(f"{bought_draw}회는 아직 추첨 결과가 없어 대조하지 못했습니다.")
                st.caption(f"구매 게임에 쓰인 번호 {len(used)}개 · 안 쓰인 번호 {45 - len(used)}개")
            else:
                st.caption("왼쪽에 사진을 올리거나 번호를 적으면 여기에 표시됩니다.")

        # ---- 3단: 뽑기 조건 + 기록 저장 ----
        with col_opt:
            st.markdown("**3. 뽑기 조건**")
            bought_max = st.selectbox(
                "구매 게임 하나와 겹쳐도 되는 번호 개수", [-1, 0, 1, 2],
                format_func=BOUGHT_LABELS.get, key="bought_max",
                on_change=persist, args=("bought_max",))
            bought_shape = st.checkbox(
                "홀짝·구간 분포가 같은 조합도 제외", key="bought_shape",
                on_change=persist, args=("bought_shape",),
                help="구매 게임과 홀수 개수, 구간별(1\\~10/11\\~20/21\\~30/31\\~40/41\\~45) 개수가 "
                     "모두 같은 조합을 뺍니다.")
            st.caption("겹침은 본번호 6개 기준으로 셉니다(예비 번호 제외). "
                       "0개를 고르면 예비 번호에도 구매 번호를 쓰지 않습니다.")

            st.markdown("**구매 기록 남기기**")
            if st.button("📌 구매 번호를 기록에 저장", key="btn_save_bought",
                         disabled=not bought_games, width="stretch"):
                b_draw = bought_draw or lotto_data.target_draw()
                try:
                    added, skipped = lotto_data.add_records(
                        bought_games, b_draw, lotto_data.KIND_BOUGHT)
                    st.session_state._bought_saved = (
                        "ok", f"{b_draw}회 구매 기록으로 {added}게임 저장"
                        + (f" (이미 있던 {skipped}게임은 건너뜀)" if skipped else "")
                        + ". [④ 산출 기록]에서 당첨 여부를 볼 수 있습니다.")
                except OSError as e:
                    st.session_state._bought_saved = ("err", f"저장 실패: {e}")
            bsaved = st.session_state.get("_bought_saved")
            if bsaved:
                (st.success if bsaved[0] == "ok" else st.error)(bsaved[1])
            if bought_games and not bought_draw:
                st.caption(f"회차를 알 수 없어 저장 시 다음 추첨 "
                           f"{lotto_data.target_draw()}회로 기록됩니다.")

    bought_on = bought_max >= 0 and bool(bought_games)
    if bought_max >= 0 and not bought_games:
        st.warning("구매한 번호가 입력되지 않아 '구매 번호와 다른 조합' 옵션이 적용되지 않습니다.")
    bought_sets = [set(g) for g in bought_games] if bought_on else []
    bought_union = set().union(*bought_sets) if bought_sets else set()
    bought_shapes = ({lotto_data.shape_of(g) for g in bought_games}
                     if bought_on and bought_shape else set())

    # ---- 핫 / 콜드 넘버 옵션 ----
    hc_lo, hc_hi = max(lo, 1), min(hi, 45)
    hc_applicable = hc_lo <= hc_hi
    hot_pool, cold_top = [], []          # 핫 후보(상위 10), 콜드 후보(상위 10, (번호, 미출현) 쌍)
    counts = None

    with st.expander("🔥🧊 핫 / 콜드 넘버 옵션", expanded=True):
        st.caption("당첨 이력(1~45) 기반 옵션입니다. 핫넘버 상위 N개를 후보로 정하면, "
                   "세트마다 그중 Y개를 랜덤으로 골라 본번호에 포함합니다. "
                   "콜드넘버 상위 N개는 추첨 대상에서 제외됩니다.")
        b1, b2 = st.columns([1, 2])
        with b1:
            hot_scope = st.radio("핫넘버 기준", ["전체", "최근 N회"], horizontal=True,
                                 key="hot_scope", on_change=persist, args=("hot_scope",))
        with b2:
            hot_recent = st.slider("최근 N회", min_value=10, max_value=500,
                                   key="hot_recent", on_change=persist,
                                   args=("hot_recent",), disabled=(hot_scope == "전체"))

        hc1, hc2, hc3 = st.columns(3)
        hot_pool_n = int(hc1.number_input("핫넘버 후보 개수 (상위 N)", min_value=0,
                                          max_value=20, step=1, key="hot_pool_n",
                                          on_change=persist, args=("hot_pool_n",)))
        hot_y = int(hc2.number_input("세트당 랜덤 포함 개수 (Y)", min_value=0,
                                     max_value=6, step=1, key="hot_y",
                                     on_change=persist, args=("hot_y",)))
        cold_n = int(hc3.number_input("콜드넘버 상위 N개 제외", min_value=0,
                                      max_value=20, step=1, key="cold_n",
                                      on_change=persist, args=("cold_n",)))
        st.caption("콜드넘버 = 마지막 출현 이후 가장 오래 쉬고 있는 번호 (전체 이력 기준). "
                   "핫넘버 후보와 겹치는 번호는 제외 대상에서 빠집니다.")

        if hc_applicable:
            base = df if hot_scope == "전체" else df.tail(hot_recent)
            counts = pd.Series(
                base[[f"n{i}" for i in range(1, 7)]].to_numpy().ravel()).value_counts()
            ranked = [int(n) for n in counts.index if hc_lo <= int(n) <= hc_hi]
            hot_pool = ranked[:hot_pool_n]

            last_seen = {}
            for rec in history:
                for i in range(1, 7):
                    last_seen[rec[f"n{i}"]] = rec["draw_no"]
            latest_no = history[-1]["draw_no"]
            gaps = sorted(((latest_no - last_seen.get(n, 0), n) for n in range(1, 46)),
                          key=lambda t: (-t[0], t[1]))
            cold_top = [(n, g) for g, n in gaps if hc_lo <= n <= hc_hi][:10]

            p1, p2 = st.columns(2)
            with p1:
                st.markdown(f"**🔥 핫넘버 후보 (상위 {len(hot_pool)}개)**")
                if hot_pool:
                    st.markdown(balls_html(hot_pool, size=28), unsafe_allow_html=True)
                    st.caption(" · ".join(f"{n}번 {int(counts[n])}회" for n in hot_pool))
                else:
                    st.caption("후보 개수 N을 1 이상으로 설정하면 표시됩니다.")
            with p2:
                st.markdown("**🧊 콜드넘버 후보 (상위 10)**")
                st.markdown(balls_html([n for n, _ in cold_top], size=28),
                            unsafe_allow_html=True)
                st.caption(" · ".join(f"{n}번 {g}회째 미출현" for n, g in cold_top))
        else:
            st.info("선택한 범위가 1~45와 겹치지 않아 핫/콜드 옵션을 사용할 수 없습니다.")

    if (hot_y or cold_n) and not hc_applicable:
        st.warning("선택한 범위가 1~45와 겹치지 않아 핫/콜드 옵션이 적용되지 않습니다.")
        hot_y = cold_n = 0

    if bought_on and bought_max == 0 and hot_y:
        dropped = [n for n in hot_pool if n in bought_union]
        if dropped:
            hot_pool = [n for n in hot_pool if n not in bought_union]
            st.caption("구매 번호와 겹치는 핫넘버 후보 "
                       + ", ".join(map(str, sorted(dropped))) + "번은 후보에서 뺐습니다.")

    hot_y_eff = min(hot_y, len(hot_pool))
    if hot_y and hot_y_eff < hot_y:
        st.warning(f"핫넘버 후보가 {len(hot_pool)}개뿐이라 세트당 포함 개수를 "
                   f"{hot_y_eff}개로 줄였습니다.")

    cold_exclude = []
    if cold_n:
        skip = set(hot_pool) if hot_y_eff else set()          # 핫을 쓰는 동안엔 후보 전체 보호
        cand = [n for n, _ in cold_top if n not in skip]
        # cold_top은 상위 10개뿐이므로 더 필요하면 전체 순위에서 이어서 가져온다
        if len(cand) < cold_n:
            extra = [n for _, n in
                     sorted(((latest_no - last_seen.get(n, 0), n) for n in range(1, 46)),
                            key=lambda t: (-t[0], t[1]))
                     if hc_lo <= n <= hc_hi and n not in skip and n not in cand]
            cand += extra
        cold_exclude = cand[:cold_n]

    if cold_exclude:
        st.markdown("**적용될 제외 (콜드):** " + balls_html(sorted(cold_exclude), size=26),
                    unsafe_allow_html=True)

    # ---- 입력 검증 ----
    pool = hi - lo + 1
    need_free = 7 - hot_y_eff                       # 자유 추첨으로 채울 개수 (예비 포함)
    banned = set(cold_exclude) | (set(hot_pool) if hot_y_eff else set())
    if bought_on and bought_max == 0:
        banned |= bought_union                      # 구매 번호를 아예 쓰지 않음
    free_nums = [n for n in range(lo, hi + 1) if n not in banned]

    error = None
    if lo >= hi:
        error = "최소값은 최대값보다 작아야 합니다."
    elif pool < 7:
        error = f"범위에 숫자가 {pool}개뿐입니다. 중복 없이 7개를 뽑으려면 범위가 7개 이상이어야 합니다."
    elif len(free_nums) < need_free:
        error = (f"핫/콜드 적용 후 자유 추첨 가능한 숫자가 {len(free_nums)}개뿐입니다. "
                 f"{need_free}개가 필요하니 후보/제외 개수를 조정해주세요.")

    max_combos = (math.comb(len(free_nums), need_free)
                  * math.comb(len(hot_pool), hot_y_eff)) if not error else 0
    if error:
        st.error(error)
    elif count > max_combos:
        st.warning(f"이 조건에서 만들 수 있는 서로 다른 조합은 최대 {max_combos:,}개입니다. "
                   f"{max_combos:,}개까지만 생성됩니다.")

    if st.button("🎲 번호 생성", type="primary", key="btn_generate", disabled=bool(error)):
        want = min(int(count), max_combos)
        sets, seen = [], set()
        attempts = 0
        # 구매 번호 조건은 뽑은 뒤 걸러내므로 시도 횟수를 넉넉히 준다
        max_attempts = max(want * (2000 if bought_on else 200), 20000 if bought_on else 0)
        while len(sets) < want and attempts < max_attempts:
            attempts += 1
            # 핫 후보(상위 N)에서 Y개 랜덤 선택 + 나머지는 자유 추첨
            hot_pick = random.sample(hot_pool, hot_y_eff)
            free_pick = random.sample(free_nums, need_free)
            key = tuple(sorted(hot_pick + free_pick))  # 같은 7개 조합이면 중복으로 간주
            if key in seen:
                continue
            # 본번호 6개 = 핫넘버 + 자유 추첨, 정렬 / 예비번호는 별도 보관
            main = tuple(sorted(hot_pick + free_pick[:6 - hot_y_eff]))
            if bought_on:
                main_set = set(main)
                if any(len(main_set & b) > bought_max for b in bought_sets):
                    continue                           # 구매 게임과 너무 많이 겹침
                if bought_shapes and lotto_data.shape_of(main) in bought_shapes:
                    continue                           # 구매 게임과 모양이 같음
            seen.add(key)
            reserve = free_pick[-1]
            sets.append(main + (reserve,))
        st.session_state.gen_short = (
            f"조건에 맞는 조합을 {len(sets)}세트만 찾았습니다 (요청 {want}세트). "
            "겹침 허용 개수를 늘리거나 다른 옵션을 완화해보세요."
            if len(sets) < want else "")
        cond_parts = []
        if bought_on:
            cond_parts.append(f"구매 {len(bought_games)}게임과 {bought_max}개 이하 겹침"
                              + (", 같은 모양 제외" if bought_shapes else ""))
        if hot_y_eff:
            cond_parts.append(f"핫 상위{len(hot_pool)}개 중 {hot_y_eff}개 포함")
        if cold_exclude:
            cond_parts.append("콜드 " + ",".join(map(str, sorted(cold_exclude))) + " 제외")
        st.session_state.gen_sets = sets
        st.session_state.gen_range = (lo, hi)
        st.session_state.gen_cond = " / ".join(cond_parts)
        st.session_state.pop("saved_msg", None)
        st.session_state.pop("rec_msg", None)

    if st.session_state.get("gen_short"):
        st.warning(st.session_state.gen_short)

    sets = st.session_state.get("gen_sets")
    if sets:
        glo, ghi = st.session_state.gen_range
        st.divider()
        cond = st.session_state.get("gen_cond", "")
        st.markdown(f"**생성 결과 {len(sets)}세트** (범위 {glo}~{ghi}, 본번호 6개 + 예비 1개)"
                    + (f" — {cond}" if cond else ""))
        for idx, numbers in enumerate(sets, 1):
            r1, r2 = st.columns([1, 8])
            r1.markdown(f"**세트 {idx}**")
            r2.markdown(balls_html(numbers[:6], size=32, extra=numbers[6]),
                        unsafe_allow_html=True)

        st.divider()
        st.markdown("**📌 기록에 저장** — 저장한 세트는 [④ 산출 기록 · 당첨 확인]에서 "
                    "추첨 결과와 자동으로 대조됩니다.")
        k1, k2, k3 = st.columns([1, 1, 3])
        rec_draw = int(k1.number_input("응모 회차", min_value=1, max_value=99999, step=1,
                                       value=lotto_data.draw_of_week(), key="rec_draw",
                                       help="기본값은 이번 주(일~토) 토요일 추첨 회차입니다."))
        k2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        over45 = any(n > 45 or n < 1 for numbers in sets for n in numbers[:6])
        if k2.button("📌 기록에 저장", type="primary", key="btn_record", disabled=over45):
            try:
                added, skipped = lotto_data.add_records(
                    sets, rec_draw, lotto_data.KIND_GEN,
                    cond=f"{glo}~{ghi}" + (f" ({cond})" if cond else ""))
                st.session_state.rec_msg = (
                    "ok", f"{rec_draw}회 기록으로 {added}세트 저장"
                    + (f" (이미 있던 {skipped}세트는 건너뜀)" if skipped else ""))
            except OSError as e:
                st.session_state.rec_msg = ("err", f"저장 실패: {e}")
        if over45:
            k3.warning("1~45를 벗어난 번호가 있어 로또 기록으로는 저장할 수 없습니다.")
        rec_msg = st.session_state.get("rec_msg")
        if rec_msg:
            (k3.success if rec_msg[0] == "ok" else k3.error)(rec_msg[1])

        with st.expander("보조 기능: Excel 파일로도 내보내기"):
            st.caption("'로또번호관리.xlsx'의 [생성기록] 시트에 누적합니다. "
                       "당첨 확인은 위의 기록 저장만으로 충분합니다.")
            e1, e2 = st.columns([1, 3])
            if e1.button("📥 Excel로 저장", type="secondary", key="btn_export"):
                try:
                    path = lotto_data.export_to_excel(
                        sets, glo, ghi, history=history,
                        condition=st.session_state.get("gen_cond", ""))
                    st.session_state.saved_msg = ("ok", path)
                except PermissionError:
                    st.session_state.saved_msg = (
                        "err", "'로또번호관리.xlsx' 파일이 Excel에서 열려 있습니다. 닫고 다시 시도해주세요.")
                except Exception as e:
                    st.session_state.saved_msg = ("err", f"저장 실패: {e}")
            saved = st.session_state.get("saved_msg")
            if saved:
                if saved[0] == "ok":
                    e2.success(f"저장 완료 → {saved[1]}  ([생성기록] 시트에 누적, [당첨이력] 시트 갱신)")
                else:
                    e2.error(saved[1])

# ================================================================ 기록 페이지

elif page == PAGE_RECORDS:
    st.subheader("산출 기록 · 당첨 확인")
    st.caption("[③ 번호 생성]에서 '기록에 저장'한 세트와 구매 번호를 추첨 결과와 대조합니다. "
               "본번호 6개로 판별하며 예비 번호는 대조하지 않습니다. "
               "줄마다 그 번호를 저장한 주(일~토)의 토요일 추첨과 대조합니다.")

    records = lotto_data.load_records()
    hist_by_no = {r["draw_no"]: r for r in history}

    with st.expander("Excel [생성기록] 가져오기 · 기록 지우기", expanded=not records):
        x1, x2 = st.columns([1, 3])
        if x1.button("📂 Excel 생성기록 가져오기", key="btn_import"):
            try:
                added, skipped, fixed = lotto_data.import_records_from_excel()
                st.session_state.imp_msg = (
                    "ok", f"{added}세트를 가져왔습니다"
                    + (f" (이미 있던 {skipped}세트는 건너뜀)" if skipped else "")
                    + (f" · 전에 가져온 {fixed}세트의 회차를 저장한 주 기준으로 고쳤습니다"
                       if fixed else "") + ".")
            except FileNotFoundError:
                st.session_state.imp_msg = ("err", "'로또번호관리.xlsx' 파일이 없습니다.")
            except PermissionError:
                st.session_state.imp_msg = (
                    "err", "'로또번호관리.xlsx' 파일이 Excel에서 열려 있습니다. 닫고 다시 시도해주세요.")
            except KeyError:
                st.session_state.imp_msg = ("err", "Excel 파일에 [생성기록] 시트가 없습니다.")
            except Exception as e:
                st.session_state.imp_msg = ("err", f"가져오기 실패: {e}")
            st.rerun()
        imp = st.session_state.get("imp_msg")
        if imp:
            (x2.success if imp[0] == "ok" else x2.error)(imp[1])
        st.caption("Excel에는 회차가 없어서 줄마다 그 줄을 생성한 주(일\\~토)의 토요일 추첨 "
                   "회차로 기록합니다(생성한 주가 다르면 회차도 다릅니다). "
                   "1\\~45를 벗어난 세트는 가져오지 않습니다.")

        if records:
            batches = {}
            for r in records:
                key = (r["saved_at"], r["kind"], r["draw_no"])
                batches[key] = batches.get(key, 0) + 1
            keys = sorted(batches, reverse=True)
            d1, d2, d3 = st.columns([3, 2, 1])
            pick = d1.selectbox(
                "지울 묶음 (한 번에 저장한 단위)", keys, key="del_pick",
                format_func=lambda k: f"{k[0]} · {k[2]}회 · {k[1]} {batches[k]}건")
            d2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            sure = d2.checkbox("이 묶음을 지웁니다", key="del_sure")
            d3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if d3.button("🗑 지우기", key="btn_delete", disabled=not sure):
                n = lotto_data.delete_batch(*pick)
                st.session_state.imp_msg = ("ok", f"{pick[2]}회 {pick[1]} 기록 {n}건을 지웠습니다.")
                del st.session_state["del_sure"]
                st.rerun()

            v1, v2, v3 = st.columns([3, 2, 1])
            mv_pick = v1.selectbox(
                "회차를 바꿀 묶음", keys, key="mv_pick",
                format_func=lambda k: f"{k[0]} · {k[2]}회 · {k[1]} {batches[k]}건")
            mv_to = int(v2.number_input("바꿀 회차", min_value=1, max_value=99999, step=1,
                                        value=int(mv_pick[2]), key=f"mv_to_{mv_pick[2]}"))
            v3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if v3.button("✏️ 회차 바꾸기", key="btn_move", disabled=(mv_to == mv_pick[2])):
                n = lotto_data.move_batch(*mv_pick, mv_to)
                st.session_state.imp_msg = (
                    "ok", f"{mv_pick[0]} {mv_pick[1]} 기록 {n}건을 "
                          f"{mv_pick[2]}회에서 {mv_to}회로 옮겼습니다.")
                st.rerun()
            st.caption("회차가 실제 구매한 주와 다르게 잡힌 묶음은 여기서 고칠 수 있습니다.")

    if not records:
        st.info("아직 저장된 기록이 없습니다. [③ 번호 생성]에서 번호를 만든 뒤 "
                "'📌 기록에 저장'을 누르거나, 위에서 Excel 생성기록을 가져오세요.")
    else:
        # ---- 판별 ----
        judged = []
        for r in records:
            nums = [r[f"n{i}"] for i in range(1, 7)]
            win = hist_by_no.get(r["draw_no"])
            match, bonus_hit, rank = lotto_data.judge(nums, win) if win else (None, False, None)
            judged.append({**r, "nums": nums, "match": match,
                           "bonus_hit": bonus_hit, "rank": rank})

        done = [j for j in judged if j["rank"] is not None]
        wins = [j for j in done if j["rank"]]
        m = st.columns(7)
        m[0].metric("저장된 게임", f"{len(judged):,}")
        m[1].metric("추첨 전", f"{len(judged) - len(done):,}")
        for col, rk in zip(m[2:], (1, 2, 3, 4, 5)):
            col.metric(lotto_data.RANK_LABELS[rk],
                       f"{sum(1 for j in wins if j['rank'] == rk):,}")
        st.caption("1등 6개 · 2등 5개+보너스 · 3등 5개 · 4등 4개 · 5등 3개 일치")

        # ---- 필터 ----
        draws = sorted({j["draw_no"] for j in judged}, reverse=True)
        f1, f2, f3 = st.columns([1, 1, 1])
        f_draw = f1.selectbox("회차", ["전체"] + draws, key="rec_f_draw",
                              format_func=lambda v: v if v == "전체" else f"{v}회")
        f_kind = f2.selectbox("종류", ["전체", lotto_data.KIND_GEN, lotto_data.KIND_BOUGHT],
                              key="rec_f_kind")
        f3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        f_win = f3.checkbox("당첨만 보기", key="rec_f_win")

        shown = [j for j in judged
                 if (f_draw == "전체" or j["draw_no"] == f_draw)
                 and (f_kind == "전체" or j["kind"] == f_kind)
                 and (not f_win or j["rank"])]
        if not shown:
            st.info("조건에 맞는 기록이 없습니다.")

        BALL_ROWS = 30                       # 회차마다 볼 그림으로 보여 줄 최대 줄 수
        for draw_no in sorted({j["draw_no"] for j in shown}, reverse=True):
            rows = [j for j in shown if j["draw_no"] == draw_no]
            win = hist_by_no.get(draw_no)
            st.divider()
            h1, h2 = st.columns([1, 3])
            if win:
                n_win = sum(1 for j in rows if j["rank"])
                h1.markdown(f"<div style='font-size:22px;font-weight:700'>{draw_no}회</div>"
                            f"<span style='color:{INK_MUTED};font-size:12px'>{win['date']} 추첨 · "
                            f"{len(rows)}게임 중 당첨 {n_win}건</span>", unsafe_allow_html=True)
                h2.markdown(balls_html([win[f"n{i}"] for i in range(1, 7)], size=34,
                                       extra=win["bonus"]), unsafe_allow_html=True)
                h2.caption("당첨번호 6개 + 보너스")
                win_set = {win[f"n{i}"] for i in range(1, 7)}
                rows.sort(key=lambda j: (j["rank"] or 9, -j["match"], j["saved_at"], j["set_no"]))
            else:
                h1.markdown(f"<div style='font-size:22px;font-weight:700'>{draw_no}회</div>"
                            f"<span style='color:{INK_MUTED};font-size:12px'>"
                            f"{lotto_data.draw_date(draw_no).isoformat()} 추첨 예정 · "
                            f"{len(rows)}게임</span>", unsafe_allow_html=True)
                h2.info("아직 추첨 결과가 없습니다. 추첨 후 사이드바의 [당첨번호 갱신]을 눌러주세요.")
                win_set = None
                rows.sort(key=lambda j: (j["saved_at"], j["kind"], j["set_no"]))

            for j in rows[:BALL_ROWS]:
                c1, c2, c3 = st.columns([2, 4, 3])
                c1.markdown(f"**{j['kind']} {j['set_no']}**<br/>"
                            f"<span style='color:{INK_MUTED};font-size:12px'>{j['saved_at']}</span>",
                            unsafe_allow_html=True)
                c2.markdown(balls_html(
                    j["nums"], size=30, hits=win_set,
                    ring=win["bonus"] if win and j["bonus_hit"] and j["match"] == 5 else None),
                    unsafe_allow_html=True)
                if j["rank"] is None:
                    c3.markdown(f"<span style='color:{INK_MUTED}'>추첨 전</span>",
                                unsafe_allow_html=True)
                elif j["rank"]:
                    c3.markdown(f"**🎉 {lotto_data.RANK_LABELS[j['rank']]}** · {j['match']}개 일치"
                                + (" + 보너스" if j["rank"] == 2 else ""))
                else:
                    c3.markdown(f"<span style='color:{INK_MUTED}'>낙첨 · {j['match']}개 일치</span>",
                                unsafe_allow_html=True)

            if len(rows) > BALL_ROWS:
                st.caption(f"{'일치 개수가 많은 순으로 ' if win else ''}{BALL_ROWS}게임만 그림으로 "
                           f"보여 줍니다. 전체 {len(rows)}게임은 아래 표에 있습니다.")
            with st.expander(f"{draw_no}회 {len(rows)}게임 표로 보기"):
                table = pd.DataFrame([{
                    "저장일시": j["saved_at"], "종류": j["kind"], "세트": j["set_no"],
                    **{f"번호{i + 1}": n for i, n in enumerate(j["nums"])},
                    "예비": j["reserve"] or None,
                    "일치": j["match"],
                    "결과": ("추첨 전" if j["rank"] is None
                             else lotto_data.RANK_LABELS[j["rank"]]),
                    "조건": j["cond"],
                } for j in rows])
                st.dataframe(table, width="stretch", hide_index=True,
                             height=min(420, 38 + 35 * len(table)))

# ================================================================ 설정 추천 페이지

else:
    st.subheader("설정 추천 (최근 성적)")
    st.caption("[③ 번호 생성]의 최소값·최대값(범위)과 핫/콜드 옵션 조합을 최근 회차에 "
               "하나씩 대입해, 어떤 설정이 "
               "실제 당첨번호와 가장 잘 맞았는지 비교합니다. 회차마다 그 회차 직전까지의 "
               "이력만 써서 핫/콜드 번호를 다시 정하고, 그 설정으로 뽑을 수 있는 모든 조합의 "
               "평균 성적을 공식으로 계산합니다(실제로 번호를 뽑아 보지는 않습니다).")

    WEEKS = (5, 10)
    s_lo = max(int(st.session_state.settings["gen_lo"]), 1)
    s_hi = min(int(st.session_state.settings["gen_hi"]), 45)

    @st.cache_data(show_spinner="최근 회차에 설정 후보를 대입하는 중...")
    def _backtest(latest_no, weeks, ranges):
        return lotto_data.backtest_settings(history, weeks, list(ranges))

    bt_ranges = lotto_data.backtest_ranges((s_lo, s_hi))
    results = _backtest(history[-1]["draw_no"], WEEKS, tuple(bt_ranges))

    if not results:
        st.warning("보유한 당첨 이력이 너무 적어 비교할 수 없습니다. "
                   "사이드바의 [당첨번호 갱신]을 눌러주세요.")
    else:
        o1, o2 = st.columns([1, 1])
        base_w = o1.radio("순위 기준 기간", WEEKS, horizontal=True, key="rec_weeks",
                          format_func=lambda w: f"최근 {w}주")
        metric = o2.radio("순위 기준 값", ["win", "avg"], horizontal=True, key="rec_metric",
                          format_func={"win": "5등 이상 확률", "avg": "평균 일치 개수"}.get)
        first = history[-base_w]
        st.caption(f"대상: {first['draw_no']}회({first['date']}) ~ "
                   f"{history[-1]['draw_no']}회({history[-1]['date']}) · "
                   f"범위 후보 {len(bt_ranges)}가지 × 핫/콜드 조합 = "
                   f"설정 후보 {len(results)}가지")

        other = "avg" if metric == "win" else "win"
        ranked = sorted(results, key=lambda r: (-r[f"{metric}{base_w}"],
                                                -r[f"{other}{base_w}"]))
        best = ranked[0]
        plain = next(r for r in results if not r["hot_y"] and not r["cold_n"]
                     and (r["lo"], r["hi"]) == (1, 45))
        current = next((r for r in results
                        if (r["lo"], r["hi"]) == (s_lo, s_hi)
                        and r["hot_y"] == st.session_state.settings["hot_y"]
                        and r["cold_n"] == st.session_state.settings["cold_n"]
                        and (not r["hot_y"] or (
                            r["hot_pool_n"] == st.session_state.settings["hot_pool_n"]
                            and r["hot_recent"] == (
                                0 if st.session_state.settings["hot_scope"] == "전체"
                                else st.session_state.settings["hot_recent"])))), None)
        plain_rank = ranked.index(plain) + 1

        st.markdown(f"#### 🏆 최근 {base_w}주에 가장 잘 맞았던 설정")
        st.markdown(f"**{best['label']}**")
        bm = st.columns(4)
        bm[0].metric("최소값", best["lo"])
        bm[1].metric("최대값", best["hi"])
        bm[2].metric("핫넘버", f"{best['hot_pool_n']}개 중 {best['hot_y']}개"
                     if best["hot_y"] else "사용 안 함",
                     ("전체" if not best["hot_recent"] else f"최근 {best['hot_recent']}회")
                     if best["hot_y"] else None, delta_color="off")
        bm[3].metric("콜드넘버", f"{best['cold_n']}개 제외" if best["cold_n"] else "사용 안 함")
        b = st.columns(4)
        b[0].metric("5등 이상 확률 (1게임)", f"{best[f'win{base_w}'] * 100:.2f}%",
                    f"{(best[f'win{base_w}'] - plain[f'win{base_w}']) * 100:+.2f}%p (무작위 대비)")
        b[1].metric("평균 일치 개수 (1게임)", f"{best[f'avg{base_w}']:.3f}개",
                    f"{best[f'avg{base_w}'] - plain[f'avg{base_w}']:+.3f}개 (무작위 대비)")
        b[2].metric("1~45 무작위의 5등 이상 확률", f"{plain[f'win{base_w}'] * 100:.2f}%")
        b[3].metric("1~45 무작위의 순위", f"{plain_rank}위 / {len(ranked)}")

        st.warning(f"설정 후보 {len(results)}가지 중 가장 잘 맞은 것을 고르는 것이라 1위는 운만으로도 "
                   "항상 높게 나옵니다. "
                   "5주·10주는 표본이 매우 작아서 순위의 대부분은 우연입니다. 로또는 회차마다 "
                   "독립이라, 과거에 잘 맞았던 설정이 다음 회차에도 잘 맞는다는 근거는 없습니다. "
                   "5주와 10주 순위가 크게 다르다면 그만큼 우연에 좌우된다는 뜻입니다.")

        st.markdown("#### 상위 10개 설정")
        rank_in = {w: {id(r): i + 1 for i, r in enumerate(
            sorted(results, key=lambda r: (-r[f"{metric}{w}"], -r[f"{other}{w}"])))}
            for w in WEEKS}
        top = ranked[:10]
        for extra_row in (current, plain):
            if extra_row is not None and extra_row not in top:
                top = top + [extra_row]
        table = pd.DataFrame([{
            "순위": rank_in[base_w][id(r)],
            "설정": r["label"] + (" ← 현재 설정" if r is current else ""),
            "최소": r["lo"], "최대": r["hi"],
            **{f"{w}주 5등 이상(%)": round(r[f"win{w}"] * 100, 2) for w in WEEKS},
            **{f"{w}주 평균 일치": round(r[f"avg{w}"], 3) for w in WEEKS},
            **{f"{w}주 순위": rank_in[w][id(r)] for w in WEEKS if w != base_w},
        } for r in top])
        st.dataframe(table, width="stretch", hide_index=True,
                     height=38 + 35 * len(table))
        st.caption("현재 설정(후보에 있을 때)과 '범위 1\\~45 · 핫/콜드 없음'은 비교 기준으로 "
                   "항상 표에 넣습니다. "
                   f"1\\~45 무작위 1게임의 이론값은 5등 이상 2.38%, 평균 일치 "
                   f"{lotto_data.RANDOM_AVG_MATCH:.1f}개입니다.")

        st.markdown("#### 설정 적용")
        a1, a2 = st.columns([3, 1])
        choice = a1.selectbox("적용할 설정", range(len(top)), key="rec_apply_pick",
                              format_func=lambda i: f"{rank_in[base_w][id(top[i])]}위 · "
                                                    f"{top[i]['label']}")
        a2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        if a2.button("✅ 적용하고 번호 생성으로", type="primary", key="btn_apply_rec"):
            r = top[choice]
            cfg = st.session_state.settings
            cfg["gen_lo"], cfg["gen_hi"] = r["lo"], r["hi"]
            if r["hot_y"]:
                cfg["hot_scope"] = "최근 N회" if r["hot_recent"] else "전체"
                if r["hot_recent"]:
                    cfg["hot_recent"] = r["hot_recent"]
                cfg["hot_pool_n"] = r["hot_pool_n"]
            cfg["hot_y"] = r["hot_y"]
            cfg["cold_n"] = r["cold_n"]
            cfg["page"] = PAGE_GEN
            st.rerun()
        st.caption("최소값·최대값과 핫/콜드 옵션을 바꿉니다. 세트 수와 구매 번호 옵션은 그대로 둡니다. "
                   "'구매 번호와 다른 조합' 옵션은 과거 구매 기록이 없어 비교 대상에서 뺐습니다.")

# 마지막 설정값 저장 (값이 바뀌었을 때만 파일에 기록)
save_settings()
