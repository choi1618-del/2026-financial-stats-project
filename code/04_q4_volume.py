import os
import glob
import re
import json
import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

warnings.filterwarnings("ignore", category=FutureWarning)

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ==============================================================================
# [설정] 경로 · 분석 기준 (공통 1~3과 동일 기준 통일)
# ==============================================================================
THIS_DIR = Path(__file__).resolve().parent
ROOT = THIS_DIR.parent if THIS_DIR.name == "code" else Path.cwd()
CSV_DIR = os.getenv("RAW_DATA_DIR", "/home/s202420495/stock_csv_results")

PROC_DIR = ROOT / "data" / "processed"
FIG_DIR = ROOT / "figures"
REP_DIR = ROOT / "report"
for d in (PROC_DIR, FIG_DIR, REP_DIR):
    d.mkdir(parents=True, exist_ok=True)

MAP_PATH = PROC_DIR / "sector_map.csv"
if not MAP_PATH.exists() and (ROOT / "sector_map.csv").exists():
    MAP_PATH = ROOT / "sector_map.csv"

END_DATE = pd.Timestamp("2026-09-01")
MIN_STOCKS_PER_SECTOR = 3
GAP_LIMIT_DAYS = 10
VOL_MA20_FLOOR = 1000
COOLDOWN_DAYS = 5

ETF_ETN_SPAC_PAT = re.compile(
    r"(ETF|ETN|스팩|SPAC|KODEX|TIGER|KBSTAR|RISE|ACE|SOL|HANARO|KOSEF|"
    r"ARIRANG|KIWOOM|PLUS|TIMEFOLIO|WOORI|BNK|FOCUS|TREX|SMART|VITA|TRUSTON|"
    r"UNICORN|WON|KoAct|KTOP|VIX|히어로즈|마이티|파워|에셋플러스|네비게이터)",
    re.IGNORECASE,
)
EXTRA_KW_PAT = re.compile(r"(리츠|인버스|레버리지|선물|채권|합성|우$)")

def setup_korean_font():
    preferred = ["NanumGothic", "Noto Sans CJK KR", "Malgun Gothic", "AppleGothic"]
    available = {f.name: f.fname for f in fm.fontManager.ttflist}
    for name in preferred:
        if name in available:
            plt.rcParams["font.family"] = name
            plt.rcParams["axes.unicode_minus"] = False
            return name
    for f in fm.fontManager.ttflist:
        if any(k in f.name for k in ["Nanum", "Noto Sans CJK", "Malgun", "Gothic"]):
            plt.rcParams["font.family"] = f.name
            plt.rcParams["axes.unicode_minus"] = False
            return f.name
    plt.rcParams["axes.unicode_minus"] = False
    return "default"

FONT_NAME = setup_korean_font()

def nw_tstat(vals, max_lag=19):
    """Bartlett 커널 기반 Newey-West(lag=max_lag) 일별 평균 t-통계량 및 양측 p값."""
    arr = np.asarray(vals, dtype=float)
    arr = arr[np.isfinite(arr)]
    n = len(arr)
    if n < 5:
        return np.nan, np.nan, np.nan
    mu = float(arr.mean())
    e = arr - mu
    gamma0 = float(np.dot(e, e) / n)
    nw_var = gamma0
    lag_cap = min(max_lag, n - 1)
    for lag in range(1, lag_cap + 1):
        w = 1.0 - lag / (lag_cap + 1.0)
        nw_var += 2.0 * w * float(np.dot(e[lag:], e[:-lag]) / n)
    se = math.sqrt(max(nw_var, 1e-12) / n)
    t_val = mu / se
    p_val = float(2.0 * (1.0 - stats.t.cdf(abs(t_val), df=n - 1)))
    return mu, t_val, p_val

def sanitize_json(obj):
    if isinstance(obj, dict):
        return {k: sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_json(v) for v in obj]
    if isinstance(obj, (float, np.floating)):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    return obj

audit = []
def add_audit(item, value):
    audit.append({"item": item, "value": value})

print(f"[설정] 글꼴: {FONT_NAME}")
print(f"[설정] 원자료 경로: {CSV_DIR}")
print(f"[설정] 매핑 파일: {MAP_PATH}")
print(f"[설정] 분석 종료일: {END_DATE.strftime('%Y-%m-%d')}")

# ==============================================================================
# [0단계] 업종 매핑 · 보통주 필터 · 최대 용량 CSV 매칭 · 공백/분할 보정
# ==============================================================================
df_map = pd.read_csv(MAP_PATH, dtype={"종목코드": str}, encoding="utf-8-sig")
df_map["종목코드"] = df_map["종목코드"].astype(str).str.strip().str.zfill(6)
df_map["업종명"] = df_map["업종명"].astype(str).str.strip()
if "종목명" in df_map.columns:
    df_map["종목명"] = df_map["종목명"].astype(str).str.strip()
else:
    df_map["종목명"] = df_map["종목코드"]

df_map = df_map[~df_map["업종명"].isin(["업종별", "동일업종 PER", "", "nan"])].dropna(subset=["업종명"]).copy()
df_map = df_map[df_map["종목코드"].str.fullmatch(r"\d{5}0")].copy()

etf_mask = df_map["종목명"].str.contains(ETF_ETN_SPAC_PAT, na=False)
n_etf_excluded = int(etf_mask.sum())
df_map = df_map[~etf_mask].copy().drop_duplicates("종목코드", keep="first")

kw_hits = df_map[df_map["종목명"].str.contains(EXTRA_KW_PAT, na=False)][["종목코드", "종목명", "업종명"]]

code_to_sector = dict(zip(df_map["종목코드"], df_map["업종명"]))
code_to_name = dict(zip(df_map["종목코드"], df_map["종목명"]))

all_files = glob.glob(os.path.join(CSV_DIR, "*_history.csv"))
code_to_file = {}
n_dup_files = 0
for f in all_files:
    m = re.search(r"(\d{6})_history\.csv$", os.path.basename(f))
    if m and m.group(1) in code_to_sector:
        c = m.group(1)
        if c in code_to_file:
            n_dup_files += 1
            if os.path.getsize(f) > os.path.getsize(code_to_file[c]):
                code_to_file[c] = f
        else:
            code_to_file[c] = f

add_audit("전체 *_history.csv 파일 수", len(all_files))
add_audit("매핑·끝자리0·ETF제외 후 중복 파일 수(큰 파일 채택)", n_dup_files)
add_audit("ETF·ETN·스팩 제외 종목 수", n_etf_excluded)
add_audit("추가 점검 키워드 해당 종목 수(미제외)", len(kw_hits))

records = []
n_read_fail, n_col_miss, n_short = 0, 0, 0
for code, fpath in sorted(code_to_file.items()):
    df = None
    for enc in ("utf-8-sig", "cp949", None):
        try:
            df = pd.read_csv(fpath, encoding=enc) if enc else pd.read_csv(fpath)
            break
        except Exception:
            continue
    if df is None:
        n_read_fail += 1
        continue

    pcol = "현재가(종가)" if "현재가(종가)" in df.columns else ("종가" if "종가" in df.columns else None)
    if pcol is None or "거래량" not in df.columns or "날짜" not in df.columns:
        n_col_miss += 1
        continue

    has_mcap = "시가총액" in df.columns
    cols = ["날짜", pcol, "거래량"] + (["시가총액"] if has_mcap else [])
    sub = df[cols].copy()
    sub.columns = ["date", "close", "vol"] + (["mktcap"] if has_mcap else [])

    for c in ["close", "vol"] + (["mktcap"] if has_mcap else []):
        if sub[c].dtype == object:
            sub[c] = pd.to_numeric(sub[c].astype(str).str.replace(",", "", regex=False), errors="coerce")

    sub["date"] = pd.to_datetime(sub["date"], errors="coerce")
    sub = sub.dropna(subset=["date", "close", "vol"]).query("close > 0 and vol >= 0")
    sub = sub[sub["date"] <= END_DATE].sort_values("date").drop_duplicates("date", keep="last")
    if len(sub) < 30:
        n_short += 1
        continue

    sub["code"] = code
    sub["name"] = code_to_name.get(code, code)
    sub["sector"] = code_to_sector[code]
    records.append(sub)

add_audit("읽기 실패 / 필수 열 누락 / 30일 미만 제외 종목 수", f"{n_read_fail} / {n_col_miss} / {n_short}")

df_all = pd.concat(records, ignore_index=True).sort_values(["code", "date"]).reset_index(drop=True)

# 공식 업종 필터 (보통주 3종목 이상)
sec_cnt = df_all.groupby("sector")["code"].nunique()
official_sectors = sec_cnt[sec_cnt >= MIN_STOCKS_PER_SECTOR].index
df_all = df_all[df_all["sector"].isin(official_sectors)].copy().sort_values(["code", "date"]).reset_index(drop=True)

# 결측 시가총액 ffill 보완 (미래 역참조 없음)
n_mcap_ffill, n_mcap_drop = 0, 0
if "mktcap" in df_all.columns:
    miss_before = int(df_all["mktcap"].isna().sum())
    df_all["shares_raw"] = np.where(df_all["mktcap"] > 0, df_all["mktcap"] / df_all["close"], np.nan)
    df_all["shares"] = df_all.groupby("code")["shares_raw"].ffill()
    df_all["mktcap"] = np.where(
        df_all["mktcap"].isna() & df_all["shares"].notna(),
        df_all["shares"] * df_all["close"],
        df_all["mktcap"],
    )
    miss_after = int(df_all["mktcap"].isna().sum())
    n_mcap_ffill = miss_before - miss_after
    n_mcap_drop = miss_after
    if miss_after > 0:
        df_all = df_all.dropna(subset=["mktcap"]).copy().reset_index(drop=True)
add_audit("결측 시가총액 ffill 보완 / 보완 불가 제외 행 수", f"{n_mcap_ffill} / {n_mcap_drop}")
add_audit("유효 일별 총 행 수(커버리지 필터 전)", len(df_all))

# 유효 거래일 필터링 (종목 수 중앙값의 70% 이상)
cov = df_all.groupby("date")["code"].nunique().sort_index()
valid_dates = cov[cov >= cov.median() * 0.7].index.sort_values()
add_audit("일별 커버리지 필터 전 / 제외 / 후 거래일", f"{len(cov)} / {len(cov) - len(valid_dates)} / {len(valid_dates)}")

df_all = df_all[df_all["date"].isin(valid_dates)].copy().sort_values(["code", "date"]).reset_index(drop=True)

# 시장 달력 공백(>10일) 점검 (2025-07 결측 -> 2025-08-01)
vdate_s = pd.Series(valid_dates)
vdate_gap = vdate_s.diff().dt.days
mkt_gap_dates = set(vdate_s[vdate_gap > GAP_LIMIT_DAYS])
mkt_gap_str = ", ".join(d.strftime("%Y-%m-%d") for d in sorted(mkt_gap_dates)) if mkt_gap_dates else "없음"
add_audit("달력 공백(10일 초과) 시장 제외일", mkt_gap_str)

# 종목별 직전 거래일 간격, 분할·병합·무상감자 보정
df_all["gap_days"] = df_all.groupby("code")["date"].diff().dt.days
df_all["is_mkt_gap_after"] = df_all["date"].isin(mkt_gap_dates)
df_all["is_indiv_gap"] = (df_all["gap_days"] > GAP_LIMIT_DAYS).fillna(False)

df_all["p_ratio"] = df_all.groupby("code")["close"].pct_change() + 1.0
if "shares" in df_all.columns:
    df_all["s_ratio"] = df_all.groupby("code")["shares"].pct_change() + 1.0
    is_split = (
        ((df_all["p_ratio"] > 1.4) & (df_all["s_ratio"] < 0.7))
        | ((df_all["p_ratio"] < 0.7) & (df_all["s_ratio"] > 1.4))
    ).fillna(False)
    df_all["ret"] = np.where(
        is_split & df_all["s_ratio"].notna(),
        df_all["p_ratio"] * df_all["s_ratio"] - 1.0,
        df_all["p_ratio"] - 1.0,
    )
else:
    is_split = ((df_all["p_ratio"] > 1.5) | (df_all["p_ratio"] < 0.5)).fillna(False)
    df_all["ret"] = df_all["p_ratio"] - 1.0

df_all["ret"] = df_all["ret"].fillna(0.0)
is_extreme = (df_all["ret"].abs() > 0.50) & (~is_split)

add_audit("시장 공백 직후 제외 행 수", int(df_all["is_mkt_gap_after"].sum()))
add_audit("개별 장기 공백(10일 초과, 시장공백 제외) 행 수", int((df_all["is_indiv_gap"] & (~df_all["is_mkt_gap_after"])).sum()))
add_audit("기업 이벤트 보정 건수(1.4/0.7)", int(is_split.sum()))
add_audit("비분할 일간 ±50% 초과 이상치 행 수", int(is_extreme.sum()))

# 이벤트 제외 플래그 (시계열 행은 삭제하지 않아 shift(-20) 보존)
df_all["raw_excl"] = (is_split | is_extreme | df_all["is_indiv_gap"] | df_all["is_mkt_gap_after"]).astype(bool)
prev_excl = df_all.groupby("code")["raw_excl"].shift(1).fillna(False).astype(bool)
df_all["is_corp_event"] = df_all["raw_excl"] | prev_excl

# 수정주가 누적지수 (장기공백·비분할이상치는 0으로 막고, 해당 날이 낀 [t-5, t+20] 창은 clean_win으로 배제)
df_all["is_bad_path"] = (is_extreme | df_all["is_indiv_gap"] | df_all["is_mkt_gap_after"]).astype(int)
df_all["ret_capped"] = np.where(df_all["is_bad_path"] == 1, 0.0, df_all["ret"])
df_all["adj_idx"] = (1.0 + df_all["ret_capped"]).clip(lower=1e-6).groupby(df_all["code"]).cumprod()

# 시장 일별 시총가중 수익률
if "mktcap" in df_all.columns:
    df_all["w"] = df_all.groupby("code")["mktcap"].shift(1)
    mkt_src = df_all[df_all["w"].notna() & (df_all["w"] > 0) & (df_all["is_bad_path"] == 0)].copy()
    mkt_src["wy"] = mkt_src["ret_capped"] * mkt_src["w"]
    mkt_g = mkt_src.groupby("date")[["wy", "w"]].sum()
    mkt_ret = (mkt_g["wy"] / mkt_g["w"]).reindex(valid_dates, fill_value=0.0).rename("mkt_ret")
else:
    mkt_ret = (
        df_all[df_all["is_bad_path"] == 0]
        .groupby("date")["ret_capped"].mean()
        .reindex(valid_dates, fill_value=0.0)
        .rename("mkt_ret")
    )

mkt_idx_series = (1.0 + mkt_ret.fillna(0.0)).cumprod()

save_cols_0 = (
    ["date", "code", "name", "sector", "close", "vol"]
    + (["mktcap"] if "mktcap" in df_all.columns else [])
    + ["gap_days", "ret_capped", "adj_idx", "is_corp_event", "is_bad_path"]
)
df_all[save_cols_0].to_csv(PROC_DIR / "q4_0_daily.csv.gz", index=False, compression="gzip", encoding="utf-8-sig")

# ==============================================================================
# [1단계] 거래정지 제외 이동평균 · k×c 후보 · First Trigger 판정
# ==============================================================================
df_all["vol_active"] = df_all["vol"].where(df_all["vol"] > 0, np.nan)
df_all["turnover_active"] = (df_all["vol"] * df_all["close"]).where(df_all["vol"] > 0, np.nan)

g_va_prev = df_all.groupby("code")["vol_active"].shift(1)
g_ta_prev = df_all.groupby("code")["turnover_active"].shift(1)

for k, mp in [(5, 4), (10, 8), (20, 15), (60, 40)]:
    df_all[f"vol_ma{k}"] = (
        g_va_prev.groupby(df_all["code"]).rolling(k, min_periods=mp).mean()
        .reset_index(level=0, drop=True).reindex(df_all.index)
    )
    df_all[f"vol_ratio{k}"] = df_all["vol_active"] / df_all[f"vol_ma{k}"]

df_all["vol_sd60"] = (
    g_va_prev.groupby(df_all["code"]).rolling(60, min_periods=40).std()
    .reset_index(level=0, drop=True).reindex(df_all.index)
)
df_all["vol_sd60"] = df_all["vol_sd60"].where(df_all["vol_sd60"] > 0, np.nan)
df_all["vol_z60"] = (df_all["vol_active"] - df_all["vol_ma60"]) / df_all["vol_sd60"]

df_all["to_ma20"] = (
    g_ta_prev.groupby(df_all["code"]).rolling(20, min_periods=15).mean()
    .reset_index(level=0, drop=True).reindex(df_all.index)
)
df_all["to_ma20"] = df_all["to_ma20"].where(df_all["to_ma20"] > 0, np.nan)
df_all["to_ratio20"] = df_all["turnover_active"] / df_all["to_ma20"]

# 전·당일·사후 수익률 및 동일 종료일 매칭 시장 초과수익률(CAR)
g = df_all.groupby("code")
df_all["ret_pre5"] = (g["adj_idx"].shift(1) / g["adj_idx"].shift(6) - 1.0) * 100.0
df_all["ret_d0"] = df_all["ret_capped"] * 100.0

mkt_idx_t = df_all["date"].map(mkt_idx_series)
for h in [5, 10, 20]:
    raw_fwd = (g["adj_idx"].shift(-h) / df_all["adj_idx"] - 1.0) * 100.0
    date_fwd = g["date"].shift(-h)
    mkt_fwd = (date_fwd.map(mkt_idx_series) / mkt_idx_t - 1.0) * 100.0
    df_all[f"fwd_{h}d"] = raw_fwd
    df_all[f"car_{h}d"] = raw_fwd - mkt_fwd

# [t-5, t+20] 창 안에 장기공백·비분할이상치가 없는 깨끗한 표본 플래그
bad_cum = df_all.groupby("code")["is_bad_path"].cumsum()
g_bad = bad_cum.groupby(df_all["code"])
bad_pre5 = g_bad.shift(1) - g_bad.shift(6)
bad_fwd20 = g_bad.shift(-20) - bad_cum
df_all["clean_win"] = (bad_pre5 == 0) & (bad_fwd20 == 0) & (df_all["is_bad_path"] == 0)

# 연속 거래일 시계열 상에서 First Trigger (직전 5거래일 쿨다운) 판정
def first_trigger_full(df, raw_bool, cooldown=COOLDOWN_DAYS):
    valid_raw = (
        raw_bool.fillna(False)
        & (~df["is_corp_event"])
        & (df["vol"] > 0)
        & (df["vol_ma20"] >= VOL_MA20_FLOOR)
    )
    s = valid_raw.astype(int)
    s_prev = s.groupby(df["code"]).shift(1)
    prev_max = (
        s_prev.groupby(df["code"]).rolling(cooldown, min_periods=1).max()
        .reset_index(level=0, drop=True).reindex(df.index).fillna(0)
    )
    return (s == 1) & (prev_max == 0)

df_all["trig_base_3x"] = first_trigger_full(df_all, df_all["vol_ratio20"] >= 3.0)
df_all["trig_alt_2x"]  = first_trigger_full(df_all, df_all["vol_ratio20"] >= 2.0)
df_all["trig_alt_5x"]  = first_trigger_full(df_all, df_all["vol_ratio20"] >= 5.0)
df_all["trig_z60_3"]   = first_trigger_full(df_all, df_all["vol_z60"] >= 3.0)
df_all["trig_to_3x"]   = first_trigger_full(df_all, df_all["to_ratio20"] >= 3.0)

KC_KS = [5, 10, 20, 60]
KC_CS = [2.0, 3.0, 5.0]
kc_cols = {}
for k in KC_KS:
    for c in KC_CS:
        cname = f"kc_{k}_{int(c)}x"
        df_all[cname] = first_trigger_full(df_all, df_all[f"vol_ratio{k}"] >= c)
        kc_cols[(k, c)] = cname

pre_clean_mask = (
    (~df_all["is_corp_event"])
    & (df_all["vol"] > 0)
    & (df_all["vol_ma20"] >= VOL_MA20_FLOOR)
    & df_all["fwd_20d"].notna()
    & df_all["car_20d"].notna()
    & df_all["ret_pre5"].notna()
)
n_dropped_badwin = int((pre_clean_mask & (~df_all["clean_win"])).sum())
base = df_all[pre_clean_mask & df_all["clean_win"]].copy()
base["quarter"] = base["date"].dt.to_period("Q").astype(str)

add_audit("최종 원자료 기간", f"{valid_dates.min().strftime('%Y-%m-%d')} ~ {valid_dates.max().strftime('%Y-%m-%d')} ({len(valid_dates)}일)")
add_audit("이벤트 판정 가능 기간([t-5,t+20] 충족)", f"{base['date'].min().strftime('%Y-%m-%d')} ~ {base['date'].max().strftime('%Y-%m-%d')} ({base['date'].nunique()}일)")
add_audit("창 내부 공백·비분할이상치로 제외된 표본 행 수", n_dropped_badwin)
add_audit("최종 분석 업종 수 K / 종목 수 / 유효 행 수", f"{base['sector'].nunique()}개 업종 / {base['code'].nunique()}종목 / {len(base):,}행")

sig_cols = [
    "date", "quarter", "code", "sector", "vol_ratio20", "ret_pre5", "ret_d0",
    "fwd_5d", "fwd_10d", "fwd_20d", "car_5d", "car_10d", "car_20d",
    "trig_base_3x", "trig_alt_2x", "trig_alt_5x", "trig_z60_3", "trig_to_3x",
]
base[sig_cols].to_csv(PROC_DIR / "q4_1_signals.csv.gz", index=False, compression="gzip", encoding="utf-8-sig")

# ==============================================================================
# [2단계] 5가지 급증 정의별 요약 (+ Newey-West 일별 CAR 검정)
# ==============================================================================
def summarize_subset(sub):
    if len(sub) == 0:
        return {}
    daily_c20 = sub.groupby("date")["car_20d"].mean().sort_index()
    d_mu, d_t, d_p = nw_tstat(daily_c20.values, max_lag=19)
    return {
        "n_events": int(len(sub)),
        "n_dates": int(len(daily_c20)),
        "pre5_mean": round(float(sub["ret_pre5"].mean()), 2),
        "d0_mean": round(float(sub["ret_d0"].mean()), 2),
        "fwd5_mean": round(float(sub["fwd_5d"].mean()), 2),
        "fwd10_mean": round(float(sub["fwd_10d"].mean()), 2),
        "fwd20_mean": round(float(sub["fwd_20d"].mean()), 2),
        "fwd5_med": round(float(sub["fwd_5d"].median()), 2),
        "fwd10_med": round(float(sub["fwd_10d"].median()), 2),
        "fwd20_med": round(float(sub["fwd_20d"].median()), 2),
        "car5_mean": round(float(sub["car_5d"].mean()), 2),
        "car10_mean": round(float(sub["car_10d"].mean()), 2),
        "car20_mean": round(float(sub["car_20d"].mean()), 2),
        "car20_med": round(float(sub["car_20d"].median()), 2),
        "car20_date_mean": round(float(d_mu), 2) if pd.notna(d_mu) else np.nan,
        "car20_nw_t": round(float(d_t), 2) if pd.notna(d_t) else np.nan,
        "car20_nw_p": round(float(d_p), 4) if pd.notna(d_p) else np.nan,
        "win20_pct": round(float((sub["fwd_20d"] > 0).mean() * 100.0), 1),
        "car20_win_pct": round(float((sub["car_20d"] > 0).mean() * 100.0), 1),
    }

def_specs = [
    ("ma20_3x", "1. 기본: 20일 평균 거래량 3배 이상", "trig_base_3x"),
    ("ma20_2x", "2. 비교(하향): 20일 평균 거래량 2배 이상", "trig_alt_2x"),
    ("ma20_5x", "3. 비교(상향): 20일 평균 거래량 5배 이상", "trig_alt_5x"),
    ("z60_3",   "4. 비교(표준화): 60일 거래량 Z-점수 3.0 이상", "trig_z60_3"),
    ("to20_3x", "5. 비교(금액): 20일 평균 거래대금 3배 이상", "trig_to_3x"),
]

def_rows = []
for d_id, d_label, col_flag in def_specs:
    row = {"def_id": d_id, "definition": d_label}
    row.update(summarize_subset(base[base[col_flag]]))
    def_rows.append(row)

normal_row = {"def_id": "normal", "definition": "기준선: 평상일 (기본 비급증)"}
normal_row.update(summarize_subset(base[~base["trig_base_3x"]]))

df_def_sum = pd.DataFrame(def_rows + [normal_row])
df_def_sum.to_csv(PROC_DIR / "q4_2_def_summary.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [3단계] 당일(t=0) 주가 방향별 분리 요약 (보합 포함)
# ==============================================================================
b_sub = base[base["trig_base_3x"]]
dir_specs = [
    ("전체 급증 (Vol >= 3x MA20)", b_sub),
    ("상승 동반 급증 (Day0 > 0%)", b_sub[b_sub["ret_d0"] > 0]),
    ("하락 동반 급증 (Day0 < 0%)", b_sub[b_sub["ret_d0"] < 0]),
    ("보합 동반 급증 (Day0 = 0%)", b_sub[b_sub["ret_d0"] == 0]),
    ("평상일 (비급증 기준선)", base[~base["trig_base_3x"]]),
]

dir_rows = []
for lbl, sub in dir_specs:
    if len(sub) == 0:
        continue
    row = {"direction": lbl}
    row.update(summarize_subset(sub))
    dir_rows.append(row)

dir_lookup = {r["direction"]: r for r in dir_rows}
df_dir_sum = pd.DataFrame(dir_rows)
df_dir_sum.to_csv(PROC_DIR / "q4_3_dir_summary.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [4단계] 업종별 급증 사후 20일 CAR 요약 (n>=20)
# ==============================================================================
sec_rows = []
for sec, grp in b_sub.groupby("sector"):
    if len(grp) < 20:
        continue
    row = {"sector": sec}
    row.update(summarize_subset(grp))
    sec_rows.append(row)

df_sec_sum = pd.DataFrame(sec_rows).sort_values("car20_mean", ascending=False).reset_index(drop=True)
df_sec_sum["rank_car20"] = np.arange(1, len(df_sec_sum) + 1)
df_sec_sum.to_csv(PROC_DIR / "q4_4_sector_summary.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [5단계] k x c 민감도 격자 (12조합)
# ==============================================================================
kc_rows = []
for k in KC_KS:
    for c in KC_CS:
        cname = kc_cols[(k, c)]
        sub = base[base[cname]]
        row = {"k_days": k, "c_mult": c}
        row.update(summarize_subset(sub))
        kc_rows.append(row)

df_kc = pd.DataFrame(kc_rows)
df_kc.to_csv(PROC_DIR / "q4_6_kc_sensitivity.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [6단계] 인터랙티브 필터링용 업종×분기×방향×정의 집계
# ==============================================================================
quarters = sorted(base["quarter"].unique())
sectors_sorted = sorted(base["sector"].unique())

agg_records = []
for d_id, d_label, col_flag in def_specs:
    sub_d = base[base[col_flag]].copy()
    sub_d["dir"] = np.where(sub_d["ret_d0"] > 0, "up", np.where(sub_d["ret_d0"] < 0, "down", "flat"))
    grp = sub_d.groupby(["sector", "quarter", "dir"]).agg(
        n=("ret_d0", "count"),
        pre5=("ret_pre5", "sum"),
        d0=("ret_d0", "sum"),
        f5=("fwd_5d", "sum"),
        f10=("fwd_10d", "sum"),
        f20=("fwd_20d", "sum"),
        c5=("car_5d", "sum"),
        c10=("car_10d", "sum"),
        c20=("car_20d", "sum"),
        w20=("fwd_20d", lambda x: int((x > 0).sum())),
    ).reset_index()
    grp["def_id"] = d_id
    agg_records.append(grp)

agg_df = pd.concat(agg_records, ignore_index=True)
for col in ["pre5", "d0", "f5", "f10", "f20", "c5", "c10", "c20"]:
    agg_df[col] = agg_df[col].round(2)
agg_df.to_csv(PROC_DIR / "q4_5_interactive_agg.csv", index=False, encoding="utf-8-sig")

# 감사 로그 저장
n_up = dir_lookup.get("상승 동반 급증 (Day0 > 0%)", {}).get("n_events", 0)
n_dn = dir_lookup.get("하락 동반 급증 (Day0 < 0%)", {}).get("n_events", 0)
n_fl = dir_lookup.get("보합 동반 급증 (Day0 = 0%)", {}).get("n_events", 0)
add_audit("기본 급증(20일 3배) 건수 / 일수", f"{def_rows[0]['n_events']:,}건 / {def_rows[0]['n_dates']}일")
add_audit("기본 급증 상승 / 하락 / 보합 건수", f"{n_up:,} / {n_dn:,} / {n_fl:,}")
df_audit = pd.DataFrame(audit)
df_audit.to_csv(PROC_DIR / "q4_data_audit.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [7단계] 정적 그림 2장 (report/report.md용) 저장
#   fig07: (A) 전·당일·사후 원수익률 궤적 + 전체 급증 CAR(5·10·20일)
#          (B) 급증 정의 5종 vs 평상일 비교
#   fig08: (A) 업종별 사후 20일 CAR 상위 10 · 하위 10 (일반 비교)
#          (B) k x c 12조합 민감도 히트맵
# ==============================================================================
fig, axes = plt.subplots(1, 2, figsize=(15.2, 6.0), dpi=160)

ax = axes[0]
xs = np.arange(5)
x_lbls = ["직전 5일\n(t-5~t-1)", "급증 당일\n(t=0)", "사후 5일\n(t+5)", "사후 10일\n(t+10)", "사후 20일\n(t+20)"]
plot_dirs = [
    ("전체 급증 (원수익률)", "전체 급증 (Vol >= 3x MA20)", "#1d4ed8", "o", "-"),
    ("상승 동반 (Day0>0%)", "상승 동반 급증 (Day0 > 0%)", "#dc2626", "s", "-"),
    ("하락 동반 (Day0<0%)", "하락 동반 급증 (Day0 < 0%)", "#2563eb", "^", "--"),
    ("평상일 기준선", "평상일 (비급증 기준선)", "#64748b", "d", ":"),
]

end_items = []
y_all_vals = [0.0]
for label, key, color, marker, ls in plot_dirs:
    if key not in dir_lookup:
        continue
    r = dir_lookup[key]
    ys = [r["pre5_mean"], r["d0_mean"], r["fwd5_mean"], r["fwd10_mean"], r["fwd20_mean"]]
    y_all_vals.extend(ys)
    ax.plot(xs, ys, label=f"{label} (n={r['n_events']:,})", color=color, marker=marker, linestyle=ls, linewidth=2.1, markersize=6.3)
    if key in ("상승 동반 급증 (Day0 > 0%)", "하락 동반 급증 (Day0 < 0%)", "전체 급증 (Vol >= 3x MA20)"):
        off_y = 9 if (ys[1] >= 0 and key != "전체 급증 (Vol >= 3x MA20)") else (-13 if ys[1] < 0 else 8)
        if key == "전체 급증 (Vol >= 3x MA20)":
            off_y = 10 if ys[1] >= 0 else -13
        ax.annotate(f"{ys[1]:+.2f}%", (xs[1], ys[1]), textcoords="offset points", xytext=(0, off_y),
                    ha="center", fontsize=7.6, color=color, fontweight="bold")
    short_tag = label.split(" (")[0]
    end_items.append((ys[4], f"{short_tag} {ys[4]:+.2f}%", color))

# 전체 급증 CAR(t+5, t+10, t+20) 선 추가
all_r = dir_lookup.get("전체 급증 (Vol >= 3x MA20)")
if all_r is not None:
    ys_car = [all_r["car5_mean"], all_r["car10_mean"], all_r["car20_mean"]]
    y_all_vals.extend(ys_car)
    ax.plot(xs[2:5], ys_car, label="전체 급증 CAR (초과수익률)", color="#0f766e",
            marker="D", linestyle="-.", linewidth=2.1, markersize=6.2)
    end_items.append((ys_car[2], f"전체 CAR {ys_car[2]:+.2f}%", "#0f766e"))

# 우측 끝(t+20) 라벨 겹침 방지 자동 정렬
y_span = max(y_all_vals) - min(y_all_vals)
min_gap = max(y_span * 0.068, 0.55)
end_items.sort(key=lambda t: t[0])
adj_y = [t[0] for t in end_items]
for i in range(1, len(adj_y)):
    if adj_y[i] - adj_y[i - 1] < min_gap:
        adj_y[i] = adj_y[i - 1] + min_gap
center_shift = np.mean([t[0] for t in end_items]) - np.mean(adj_y)
adj_y = [y + center_shift for y in adj_y]
for (orig_y, txt, col), target_y in zip(end_items, adj_y):
    ax.annotate(
        txt,
        xy=(xs[4], orig_y),
        xytext=(xs[4] + 0.16, target_y),
        va="center",
        ha="left",
        fontsize=7.7,
        color=col,
        fontweight="bold" if "CAR" in txt or "전체 급증" in txt else "normal",
        arrowprops=dict(arrowstyle="-", color=col, alpha=0.4, lw=0.75),
    )

ax.axhline(0, color="#334155", linewidth=0.9)
ax.set_xticks(xs)
ax.set_xticklabels(x_lbls, fontsize=9.3)
ax.set_xlim(-0.35, 5.15)
ax.set_ylabel("평균 누적 수익률 / CAR (%)", fontsize=10)
ax.set_title("(A) 급증 전·당일·사후 수익률 궤적 및 전체 CAR", fontsize=11.5, fontweight="bold", pad=10)
ax.grid(axis="y", linestyle="--", alpha=0.4)
ax.legend(fontsize=7.9, loc="best", frameon=True)

ax = axes[1]
def_plot_labels = ["20일 3배\n(기본)", "20일 2배\n(하향)", "20일 5배\n(상향)", "60일\nZ>=3.0", "거래대금\n20일 3배", "평상일\n(기준선)"]
all_def_rows = def_rows + [normal_row]
xd = np.arange(len(all_def_rows))
bw = 0.20
b_d0 = [r["d0_mean"] for r in all_def_rows]
b_f20 = [r["fwd20_mean"] for r in all_def_rows]
b_m20 = [r["fwd20_med"] for r in all_def_rows]
b_c20 = [r["car20_mean"] for r in all_def_rows]

bars1 = ax.bar(xd - 1.5 * bw, b_d0, width=bw, color="#ef4444", alpha=0.86, label="당일(t=0) 평균")
bars2 = ax.bar(xd - 0.5 * bw, b_f20, width=bw, color="#1d4ed8", alpha=0.86, label="사후 20일 평균")
bars3 = ax.bar(xd + 0.5 * bw, b_m20, width=bw, color="#60a5fa", alpha=0.86, label="사후 20일 중앙값")
bars4 = ax.bar(xd + 1.5 * bw, b_c20, width=bw, color="#0f766e", alpha=0.86, label="사후 20일 CAR")

for bars in (bars1, bars2, bars4):
    for bar in bars:
        v = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            v + (0.10 if v >= 0 else -0.13),
            f"{v:+.1f}",
            ha="center",
            va="bottom" if v >= 0 else "top",
            fontsize=6.6,
            color="#1e293b",
        )

ax.axhline(0, color="#334155", linewidth=0.9)
ax.set_xticks(xd)
ax.set_xticklabels(def_plot_labels, fontsize=8.8)
ax.set_ylabel("수익률 / 초과수익률 (%)", fontsize=10)
ax.set_title("(B) 급증 정의 5종 vs 평상일 비교 (당일 · 사후 20일)", fontsize=11.5, fontweight="bold", pad=10)
ax.grid(axis="y", linestyle="--", alpha=0.4)
ax.legend(fontsize=8.1, loc="upper right", frameon=True)

fig.suptitle(
    f"공통 질문 4: 거래량 급증 전·당일·사후 수익률 및 정의별 비교 ({base['date'].min().strftime('%Y-%m-%d')}~{base['date'].max().strftime('%Y-%m-%d')}, K={base['sector'].nunique()}개 업종)",
    fontsize=12.5, fontweight="bold", y=1.01,
)
plt.tight_layout()
fig.savefig(FIG_DIR / "fig07_q4_volume_trajectory_and_defs.png", bbox_inches="tight", dpi=160)
plt.close(fig)

# fig08: (A) 업종별 사후 20일 CAR 상위 10 · 하위 10 (손해보험 강조 없음)  (B) k x c 민감도 히트맵
fig, axes = plt.subplots(1, 2, figsize=(15.2, 6.5), dpi=160, gridspec_kw={"width_ratios": [1.28, 1.0]})

ax = axes[0]
top10 = df_sec_sum.head(10).copy()
bot10 = df_sec_sum.tail(10).copy()
plot_sec = pd.concat([top10, bot10], ignore_index=True).drop_duplicates("sector").sort_values("car20_mean", ascending=True).reset_index(drop=True)

colors_sec = ["#dc2626" if v >= 0 else "#2563eb" for v in plot_sec["car20_mean"]]
y_pos = np.arange(len(plot_sec))
ax.barh(y_pos, plot_sec["car20_mean"], color=colors_sec, alpha=0.88, height=0.72)
y_labels = [f"{r.sector} ({r.rank_car20}위, n={r.n_events})" for r in plot_sec.itertuples()]
ax.set_yticks(y_pos)
ax.set_yticklabels(y_labels, fontsize=8.3)

vmin_s = float(plot_sec["car20_mean"].min())
vmax_s = float(plot_sec["car20_mean"].max())
pad_s = max(abs(vmin_s), abs(vmax_s), 1.0) * 0.30
ax.set_xlim(min(vmin_s - pad_s, -pad_s), max(vmax_s + pad_s, pad_s))
txt_off = max(abs(vmin_s), abs(vmax_s), 1.0) * 0.03
for i, v in enumerate(plot_sec["car20_mean"]):
    ax.text(v + (txt_off if v >= 0 else -txt_off), i, f"{v:+.2f}%", va="center", ha="left" if v >= 0 else "right", fontsize=7.6)
ax.axvline(0, color="#334155", linewidth=0.9)
ax.set_xlabel("급증 후 20일 시장 초과수익률 CAR (%)", fontsize=10)
ax.set_title("(A) 업종별 사후 20일 CAR 상위 10 · 하위 10", fontsize=11.5, fontweight="bold", pad=10)
ax.grid(axis="x", linestyle="--", alpha=0.4)

ax = axes[1]
piv_car = df_kc.pivot(index="k_days", columns="c_mult", values="car20_mean").loc[KC_KS, KC_CS]
piv_d0 = df_kc.pivot(index="k_days", columns="c_mult", values="d0_mean").loc[KC_KS, KC_CS]
piv_n = df_kc.pivot(index="k_days", columns="c_mult", values="n_events").loc[KC_KS, KC_CS]
vmax = max(abs(piv_car.values.min()), abs(piv_car.values.max()), 1.5)
im = ax.imshow(piv_car.values, cmap="RdBu_r", vmin=-vmax, vmax=vmax, aspect="auto")

ax.set_xticks(np.arange(len(KC_CS)))
ax.set_xticklabels([f"c = {int(c)}배" for c in KC_CS], fontsize=9.8)
ax.set_yticks(np.arange(len(KC_KS)))
ax.set_yticklabels([f"k = {k}일" for k in KC_KS], fontsize=9.8)
for i in range(len(KC_KS)):
    for j in range(len(KC_CS)):
        vc = piv_car.values[i, j]
        vd = piv_d0.values[i, j]
        vn = int(piv_n.values[i, j])
        tcol = "#ffffff" if abs(vc) > vmax * 0.55 else "#0f172a"
        ax.text(j, i, f"CAR {vc:+.2f}%\n(d0 {vd:+.2f}%)\nn={vn:,}", ha="center", va="center", fontsize=8.3, fontweight="bold", color=tcol)

cbar = fig.colorbar(im, ax=ax, shrink=0.82)
cbar.set_label("사후 20일 평균 CAR (%)", fontsize=9)
ax.set_xlabel("급증 배수 문턱값 c", fontsize=10)
ax.set_ylabel("이동평균 창 길이 k", fontsize=10)
ax.set_title("(B) 정의 민감도 격자 (k × c 조합별 20일 CAR)", fontsize=11.5, fontweight="bold", pad=10)

plt.tight_layout()
fig.savefig(FIG_DIR / "fig08_q4_sector_car_and_kc_heatmap.png", bbox_inches="tight", dpi=160)
plt.close(fig)

# ==============================================================================
# [8단계] 인터랙티브 HTML 리포트 (report/q4_index.html) 생성
# ==============================================================================
base_m = def_rows[0]
up_m = dir_lookup.get("상승 동반 급증 (Day0 > 0%)", base_m)
dn_m = dir_lookup.get("하락 동반 급증 (Day0 < 0%)", base_m)
flat_m = dir_lookup.get("보합 동반 급증 (Day0 = 0%)", {"n_events": 0})
norm_m = normal_row

html_dir_keys = [
    "전체 급증 (Vol >= 3x MA20)",
    "상승 동반 급증 (Day0 > 0%)",
    "하락 동반 급증 (Day0 < 0%)",
    "평상일 (비급증 기준선)",
]
html_dir_rows = [dir_lookup[k] for k in html_dir_keys if k in dir_lookup]

payload = sanitize_json({
    "n_sectors": int(base["sector"].nunique()),
    "n_stocks": int(base["code"].nunique()),
    "raw_start": valid_dates.min().strftime("%Y-%m-%d"),
    "raw_end": valid_dates.max().strftime("%Y-%m-%d"),
    "sig_start": base["date"].min().strftime("%Y-%m-%d"),
    "sig_end": base["date"].max().strftime("%Y-%m-%d"),
    "sectors": sectors_sorted,
    "quarters": quarters,
    "defs": {x[0]: x[1] for x in def_specs},
    "def_summary": def_rows,
    "normal_row": norm_m,
    "dir_summary": html_dir_rows,
    "flat_cnt": int(flat_m.get("n_events", 0)),
    "sec_bar": plot_sec.to_dict(orient="records"),
    "rows": agg_df.to_dict(orient="records"),
    "base_m": base_m,
    "up_m": up_m,
    "dn_m": dn_m,
})

html_template = r"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>공통질문 4: 거래량은 가격을 앞서는가, 뒤따르는가?</title>
  <script src="https://cdn.plot.ly/plotly-2.32.0.min.js"></script>
  <script>
    window.MathJax = { tex: { inlineMath: [['$', '$'], ['\\(', '\\)']] } };
  </script>
  <script id="MathJax-script" async src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-mml-chtml.js"></script>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Malgun Gothic", "Noto Sans KR", sans-serif; margin: 0; background: #f8fafc; color: #0f172a; line-height: 1.65; }
    .container { max-width: 1320px; margin: 0 auto; padding: 24px; }
    h1 { font-size: 24px; margin: 0 0 6px 0; color: #0f172a; }
    h2 { font-size: 16px; margin: 0 0 12px 0; color: #1e3a8a; border-bottom: 2px solid #dbeafe; padding-bottom: 6px; }
    .subtitle { color: #475569; font-size: 13.5px; margin-bottom: 20px; }
    .section-card { background: #fff; padding: 20px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); margin-bottom: 20px; }
    .def-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 16px; }
    .def-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px; font-size: 13px; }
    .def-box strong { color: #1e40af; display: block; margin-bottom: 6px; font-size: 14px; }
    .formula-box { background: #fff; border-left: 3px solid #3b82f6; padding: 8px 12px; margin: 8px 0; font-size: 13px; overflow-x: auto; }
    .pipe-table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 8px; }
    .pipe-table th { background: #eff6ff; color: #1e3a8a; text-align: left; padding: 8px 10px; border-bottom: 2px solid #bfdbfe; }
    .pipe-table td { padding: 7px 10px; border-bottom: 1px solid #e2e8f0; }
    .pipe-table code { background: #f1f5f9; padding: 2px 5px; border-radius: 4px; font-size: 12px; }
    .verdict-box { background: #eff6ff; border-left: 5px solid #2563eb; padding: 16px 20px; border-radius: 8px; margin-bottom: 20px; }
    .verdict-title { font-weight: 700; font-size: 15.5px; color: #1e40af; margin-bottom: 8px; }
    .verdict-list { margin: 0; padding-left: 18px; font-size: 13.8px; color: #1e293b; }
    .verdict-list li { margin-bottom: 6px; }
    .controls { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; background: #fff; padding: 16px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); margin-bottom: 16px; border: 1px solid #e2e8f0; }
    .ctrl-group label { display: block; font-size: 12px; font-weight: 700; color: #334155; margin-bottom: 6px; }
    select { width: 100%; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 13px; background: #fff; }
    .live-banner { background: #f0fdf4; border-left: 4px solid #16a34a; padding: 12px 16px; border-radius: 8px; font-size: 13.5px; color: #14532d; margin-bottom: 16px; }
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 20px; }
    .kpi { background: #fff; padding: 14px; border-radius: 10px; box-shadow: 0 1px 2px rgba(0,0,0,0.06); text-align: center; }
    .kpi .lbl { font-size: 12px; color: #64748b; }
    .kpi .val { font-size: 18.5px; font-weight: 800; margin-top: 4px; }
    .charts-row { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 20px; }
    @media (max-width: 1000px) { .charts-row { grid-template-columns: 1fr; } }
    .card { background: #fff; padding: 16px; border-radius: 12px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }
    .chart-note { background: #f8fafc; border-top: 1px solid #e2e8f0; margin-top: 8px; padding: 10px 12px; border-radius: 0 0 8px 8px; font-size: 12.6px; color: #334155; }
    .useful-tag { display: inline-block; background: #dbeafe; color: #1e40af; font-weight: 700; font-size: 11.5px; padding: 1px 6px; border-radius: 4px; margin-right: 4px; }
  </style>
</head>
<body>
<div class="container">
  <h1>공통질문 4: 거래량은 가격을 앞서는가, 뒤따르는가?</h1>
  <div class="subtitle" id="subtitle-info"></div>

  <div class="section-card">
    <h2>1. 분석 정의, 수식 및 예외 처리 기준</h2>
    <div class="def-grid">
      <div class="def-box">
        <strong>① 거래량 급증 정의 (당일 제외 20일 이동평균 대비 3배)</strong>
        <div class="formula-box">
          $$\text{VolRatio}_{i,t} = \frac{V_{i,t}}{\bar{V}_{i, t-20:t-1}} \ge 3.0$$
        </div>
        • 전일 대비($V_t/V_{t-1}$)가 아닌 <b>당일 제외 직전 20거래일 평균 대비 배수</b>를 사용해 거래 부진 후 정상화 착시를 차단했고, <b>직전 5거래일 내 급증 이력이 없는 최초 발생일(First Trigger)</b>만 집계했다.
      </div>
      <div class="def-box">
        <strong>② 선행·후행 판정: 전·당일·사후 수익률 및 시장 초과수익률(CAR)</strong>
        <div class="formula-box">
          $$\text{FwdRet}_{i,t}^{(h)} = \frac{\text{AdjIdx}_{i,t+h}}{\text{AdjIdx}_{i,t}} - 1, \qquad \text{CAR}_{i,t}^{(h)} = \text{FwdRet}_{i,t}^{(h)} - R_{m,t}^{(h)}$$
        </div>
        • 급증일 종가($t=0$) 기준 $t+5, t+10, t+20$ 누적 원수익률과 동일 종료일 매칭 시장 초과수익률(CAR), <b>중앙값·승률·Newey–West(lag=19) $t$값</b>을 함께 본다.
      </div>
      <div class="def-box">
        <strong>③ 예외 구간 정제 (거래정지 · 장기공백 · 액면분할)</strong>
        <div class="formula-box">
          $$V_{i,t} > 0, \quad \bar{V}_{i,t-20:t-1} \ge 1{,}000\text{주}, \quad \text{gap}_{[t-5,t+20]} \le 10\text{일}$$
        </div>
        • 거래정지($V=0$)는 이동평균에서 제외하고, 2025-07 장기 결측(31일) 및 비분할 ±50% 이상치가 [t-5, t+20] 창 내부에 걸리는 표본을 배제해 가짜 누적 수익률을 차단했다.
      </div>
    </div>
  </div>

  <div class="section-card">
    <h2>2. 원본 CSV → 단계별 중간 산출물 변환 파이프라인 (q4_0 ~ q4_6)</h2>
    <table class="pipe-table">
      <thead>
        <tr>
          <th style="width:22%;">파일명</th>
          <th style="width:16%;">한 행의 의미</th>
          <th style="width:32%;">주요 열</th>
          <th style="width:30%;">핵심 처리</th>
        </tr>
      </thead>
      <tbody>
        <tr><td><code>q4_data_audit.csv</code></td><td>감사 항목</td><td><code>item, value</code></td><td>필터·공백·이상치·제외 건수 검증</td></tr>
        <tr><td><code>q4_0_daily.csv.gz</code></td><td>종목의 하루</td><td><code>date, code, sector, close, vol, adj_idx, is_bad_path</code></td><td>보통주·ETF제외·분할보정·시계열 보존</td></tr>
        <tr><td><code>q4_1_signals.csv.gz</code></td><td>유효 거래일 표본</td><td><code>date, code, sector, ret_pre5, ret_d0, fwd_*, car_*, trig_*</code></td><td>First Trigger 5종 및 공백 청정창 필터</td></tr>
        <tr><td><code>q4_2_def_summary.csv</code></td><td>급증 정의(5종)+기준선</td><td><code>definition, n_events, n_dates, d0, fwd20, car20_nw_t/p</code></td><td>정의별 평균·중앙값·일별 NW 검정</td></tr>
        <tr><td><code>q4_3_dir_summary.csv</code></td><td>당일 방향(보합 포함)</td><td><code>direction, n_events, pre5, d0, fwd*, car*, win20</code></td><td>전체/상승/하락/보합 vs 평상일 비교</td></tr>
        <tr><td><code>q4_4_sector_summary.csv</code></td><td>업종 (n≥20)</td><td><code>sector, rank_car20, n_events, car20_mean, win20_pct</code></td><td>업종별 사후 20일 CAR 순위</td></tr>
        <tr><td><code>q4_5_interactive_agg.csv</code></td><td>업종×분기×방향×정의</td><td><code>sector, quarter, dir, def_id, n, pre5..c20, w20</code></td><td>대시보드 실시간 필터링용 합계</td></tr>
        <tr><td><code>q4_6_kc_sensitivity.csv</code></td><td>k×c 조합(12개)</td><td><code>k_days, c_mult, n_events, d0_mean, car20_mean</code></td><td>이동평균 창(k)·배수(c) 민감도 격자</td></tr>
      </tbody>
    </table>
  </div>

  <div class="verdict-box">
    <div class="verdict-title">전체 시장 실증 분석 핵심 요약 (실제 계산 결과 자동 반영)</div>
    <ul class="verdict-list" id="verdict-list"></ul>
  </div>

  <div class="section-card">
    <h2>3. 인터랙티브 조건 탐색기 (업종 · 급증 정의 · 당일 주가 방향 · 분기 전환)</h2>
    <div class="controls">
      <div class="ctrl-group"><label>1. 대상 업종 선택</label><select id="sel-sector"><option value="ALL">전체 업종 합계</option></select></div>
      <div class="ctrl-group"><label>2. 거래량 급증 정의 (5종)</label><select id="sel-def"></select></div>
      <div class="ctrl-group">
        <label>3. 급증 당일(t=0) 주가 방향</label>
        <select id="sel-dir">
          <option value="ALL">전체 급증 이벤트 (상승+하락+보합)</option>
          <option value="up">상승 동반 급증 (당일 &gt; 0%)</option>
          <option value="down">하락 동반 급증 (당일 &lt; 0%)</option>
          <option value="flat">보합 동반 급증 (당일 = 0%)</option>
        </select>
      </div>
      <div class="ctrl-group"><label>4. 시작 분기</label><select id="sel-q-start"></select></div>
      <div class="ctrl-group"><label>5. 종료 분기</label><select id="sel-q-end"></select></div>
    </div>

    <div class="live-banner" id="verdict-text"></div>

    <div class="kpi-grid">
      <div class="kpi"><div class="lbl">포착된 독립 급증 건수</div><div class="val" id="kpi-n">-</div></div>
      <div class="kpi"><div class="lbl">급증 직전 5일 (t-5~t-1)</div><div class="val" id="kpi-pre5">-</div></div>
      <div class="kpi"><div class="lbl">급증 당일 (t=0)</div><div class="val" id="kpi-d0">-</div></div>
      <div class="kpi"><div class="lbl">급증 후 5일 (t+5)</div><div class="val" id="kpi-f5">-</div></div>
      <div class="kpi"><div class="lbl">급증 후 10일 (t+10)</div><div class="val" id="kpi-f10">-</div></div>
      <div class="kpi"><div class="lbl">급증 후 20일 (t+20 / CAR)</div><div class="val" id="kpi-f20">-</div></div>
    </div>

    <div class="charts-row">
      <div class="card" style="box-shadow:none; border:1px solid #e2e8f0;">
        <div id="chart-traj" style="height:380px;"></div>
        <div class="chart-note">
          <b>[그래프 1 — 선택 조건의 급증 전·당일·사후 수익률 궤적]</b><br/>
          <span class="useful-tag">유용성</span> 당일(t=0) 막대와 사후(t+5~t+20) 원수익률·시장초과수익률(CAR)을 비교해 거래량 급증이 선행 신호인지 동행·후행 반응인지 즉시 판별합니다.
        </div>
      </div>
      <div class="card" style="box-shadow:none; border:1px solid #e2e8f0;">
        <div id="chart-sens" style="height:380px;"></div>
        <div class="chart-note">
          <b>[그래프 2 — 5가지 급증 정의별 사후 수익률 민감도]</b><br/>
          <span class="useful-tag">유용성</span> 배수(2x·3x·5x), 60일 Z-점수, 거래대금 기준으로 바꿔도 패턴이 유지되는지 검증합니다.
        </div>
      </div>
    </div>
  </div>

  <div class="charts-row">
    <div class="card">
      <div id="chart-dir-compare" style="height:430px;"></div>
      <div class="chart-note">
        <b>[그래프 3 — 상승 동반 vs 하락 동반 vs 평상일 비교 (평균 &amp; 중앙값)]</b><br/>
        <span class="useful-tag">유용성</span> 상승·하락 급증을 분리하여 단기 추격 매수 부담과 급락 후 반등 여부를 구분합니다.
      </div>
    </div>
    <div class="card">
      <div id="chart-sector-car" style="height:430px;"></div>
      <div class="chart-note">
        <b>[그래프 4 — 업종별 사후 20일 CAR 상위 10 · 하위 10]</b><br/>
        <span class="useful-tag">유용성</span> 시장 전체 평균과 달리 모멘텀이 지속되는 업종과 단기 반락하는 업종을 식별합니다.
      </div>
    </div>
  </div>
</div>

<script>
const DATA = __PAYLOAD__;

document.getElementById('subtitle-info').textContent =
  `분석 대상: KRX ${DATA.n_sectors}개 업종, ${DATA.n_stocks.toLocaleString()}종목 | 원자료: ${DATA.raw_start} ~ ${DATA.raw_end} (신호 가능: ${DATA.sig_start} ~ ${DATA.sig_end}, 2025-07 장기공백 창 제외) | First Trigger 5일 쿨다운`;

function fmt(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return '-';
  return (v > 0 ? '+' : '') + v.toFixed(2) + '%';
}

const b = DATA.base_m, u = DATA.up_m, d = DATA.dn_m, nm = DATA.normal_row;
const nwTxt = (b.car20_nw_p !== null && b.car20_nw_p < 0.05)
  ? `유의(p=${b.car20_nw_p.toFixed(4)})`
  : `비유의(p=${b.car20_nw_p !== null ? b.car20_nw_p.toFixed(4) : '-'})`;

const defShort = r => {
  const parts = r.definition.split(':');
  return (parts.length > 1 ? parts[1] : r.definition).trim().replace(' 이상', '');
};

const vList = document.getElementById('verdict-list');
const bullets = [
  `<b>[기본 기준(20일 평균 3배 이상)]</b> 총 <b>${b.n_events.toLocaleString()}건</b>(${b.n_dates}일, 보합 ${DATA.flat_cnt.toLocaleString()}건 포함): 직전 5일 <b>${fmt(b.pre5_mean)}</b>, 당일(t=0) <b>${fmt(b.d0_mean)}</b>, 사후 5·10·20일 평균 <b>${fmt(b.fwd5_mean)} → ${fmt(b.fwd10_mean)} → ${fmt(b.fwd20_mean)}</b>(중앙값 <b>${fmt(b.fwd20_med)}</b>, 승률 <b>${b.win20_pct}%</b>). 20일 CAR은 <b>${fmt(b.car20_mean)}</b>(일별 평균 <b>${fmt(b.car20_date_mean)}</b>, NW t=${b.car20_nw_t !== null ? b.car20_nw_t.toFixed(2) : '-'}, ${nwTxt}). 평상일 20일 평균은 <b>${fmt(nm.fwd20_mean)}</b>(CAR <b>${fmt(nm.car20_mean)}</b>).`,
  `<b>[당일 방향별 분리]</b> 상승 동반(${u.n_events.toLocaleString()}건)은 당일 <b>${fmt(u.d0_mean)}</b> 후 20일 평균 <b>${fmt(u.fwd20_mean)}</b>(중앙값 <b>${fmt(u.fwd20_med)}</b>, CAR <b>${fmt(u.car20_mean)}</b>) / 하락 동반(${d.n_events.toLocaleString()}건)은 당일 <b>${fmt(d.d0_mean)}</b> 후 20일 평균 <b>${fmt(d.fwd20_mean)}</b>(중앙값 <b>${fmt(d.fwd20_med)}</b>, CAR <b>${fmt(d.car20_mean)}</b>).`,
  `<b>[정의 변경 점검(5종)]</b> ` + DATA.def_summary.map(r => `${defShort(r)}(d0 ${fmt(r.d0_mean)}, 20일 ${fmt(r.fwd20_mean)}, CAR ${fmt(r.car20_mean)})`).join(' / ')
];
bullets.forEach(html => {
  const li = document.createElement('li');
  li.innerHTML = html;
  vList.appendChild(li);
});

const selSector = document.getElementById('sel-sector');
DATA.sectors.forEach(s => {
  const opt = document.createElement('option');
  opt.value = s; opt.textContent = s;
  selSector.appendChild(opt);
});

const selDef = document.getElementById('sel-def');
Object.entries(DATA.defs).forEach(([k, v]) => {
  const opt = document.createElement('option');
  opt.value = k; opt.textContent = v;
  selDef.appendChild(opt);
});

const selQS = document.getElementById('sel-q-start');
const selQE = document.getElementById('sel-q-end');
DATA.quarters.forEach(q => {
  const o1 = document.createElement('option'); o1.value = q; o1.textContent = q;
  const o2 = document.createElement('option'); o2.value = q; o2.textContent = q;
  selQS.appendChild(o1); selQE.appendChild(o2);
});
selQS.value = DATA.quarters[0];
selQE.value = DATA.quarters[DATA.quarters.length - 1];

function colorVal(el, v, extraText = '') {
  el.textContent = fmt(v) + extraText;
  el.style.color = v > 0.05 ? '#dc2626' : (v < -0.05 ? '#2563eb' : '#0f172a');
}

function aggregate(sector, defId, dir, qStart, qEnd) {
  let n=0, pre5=0, d0=0, f5=0, f10=0, f20=0, c5=0, c10=0, c20=0, w20=0;
  for (const r of DATA.rows) {
    if (r.def_id !== defId) continue;
    if (sector !== 'ALL' && r.sector !== sector) continue;
    if (dir !== 'ALL' && r.dir !== dir) continue;
    if (r.quarter < qStart || r.quarter > qEnd) continue;
    n += r.n; pre5 += r.pre5; d0 += r.d0;
    f5 += r.f5; f10 += r.f10; f20 += r.f20;
    c5 += r.c5; c10 += r.c10; c20 += r.c20; w20 += r.w20;
  }
  if (n === 0) return { n:0, pre5:0, d0:0, f5:0, f10:0, f20:0, c5:0, c10:0, c20:0, win20:0 };
  return { n, pre5: pre5/n, d0: d0/n, f5: f5/n, f10: f10/n, f20: f20/n, c5: c5/n, c10: c10/n, c20: c20/n, win20: (w20/n)*100 };
}

function update() {
  const sector = selSector.value;
  const defId = selDef.value;
  const dir = document.getElementById('sel-dir').value;
  let qStart = selQS.value, qEnd = selQE.value;
  if (qStart > qEnd) { const tmp = qStart; qStart = qEnd; qEnd = tmp; }

  const res = aggregate(sector, defId, dir, qStart, qEnd);
  document.getElementById('kpi-n').textContent = res.n.toLocaleString() + '건';
  colorVal(document.getElementById('kpi-pre5'), res.pre5);
  colorVal(document.getElementById('kpi-d0'), res.d0);
  colorVal(document.getElementById('kpi-f5'), res.f5);
  colorVal(document.getElementById('kpi-f10'), res.f10);
  colorVal(document.getElementById('kpi-f20'), res.f20, ` (CAR ${fmt(res.c20)})`);

  const secLabel = sector === 'ALL' ? `전체 ${DATA.n_sectors}개 업종` : `[${sector}] 업종`;
  let verdict = '';
  if (res.n === 0) {
    verdict = '선택한 조건에 해당하는 거래량 급증 이벤트가 없습니다.';
  } else {
    const desc = (Math.abs(res.d0) > Math.abs(res.c20) && Math.abs(res.c20) < 1.2)
      ? '당일 가격 충격이 사후 초과수익을 크게 웃도는 동행·후행 반응 중심입니다.'
      : (res.c20 >= 1.2 ? '급증 이후 시장 대비 추가 상승(단기 모멘텀)이 관찰됩니다.'
         : '급증 이후 단기 반락(시장 대비 초과 하락)이 관찰됩니다.');
    verdict = `<b>[실시간 조건 요약]</b> ${secLabel} (${qStart}~${qEnd}, ${DATA.defs[defId]}) 기준 <b>${res.n.toLocaleString()}건</b>: `
      + `직전 5일 <b>${fmt(res.pre5)}</b>, 당일 <b>${fmt(res.d0)}</b> → 사후 5일 <b>${fmt(res.f5)}</b>, 10일 <b>${fmt(res.f10)}</b>, 20일 <b>${fmt(res.f20)}</b> (CAR <b>${fmt(res.c20)}</b>, 20일 승률 <b>${res.win20.toFixed(1)}%</b>). → <b>${desc}</b>`;
  }
  document.getElementById('verdict-text').innerHTML = verdict;

  const xLabels = ['직전 5일<br>(t-5~t-1)', '급증 당일<br>(t=0)', '급증 후 5일<br>(t+5)', '급증 후 10일<br>(t+10)', '급증 후 20일<br>(t+20)'];
  Plotly.newPlot('chart-traj', [
    { x: xLabels, y: [res.pre5, res.d0, res.f5, res.f10, res.f20], type: 'bar', name: '평균 원수익률 (%)', marker: { color: '#2563eb' } },
    { x: xLabels, y: [null, null, res.c5, res.c10, res.c20], type: 'scatter', mode: 'lines+markers', name: '시장 초과수익률 (CAR, %)', line: { color: '#dc2626', width: 3 } }
  ], {
    title: `그래프 1: ${secLabel} 급증 전·당일·사후 수익률 궤적`,
    yaxis: { title: '평균 수익률 (%)', zeroline: true },
    margin: { t: 45, l: 50, r: 20, b: 55 },
    legend: { orientation: 'h', y: -0.22 }
  }, { responsive: true });

  const defKeys = Object.keys(DATA.defs);
  const defNames = ['기본: 20일 3배', '하향: 20일 2배', '상향: 20일 5배', '60일 Z>=3.0', '거래대금 3배'];
  const y5 = [], y10 = [], y20 = [];
  defKeys.forEach(dk => {
    const r = aggregate(sector, dk, dir, qStart, qEnd);
    y5.push(r.f5); y10.push(r.f10); y20.push(r.f20);
  });
  Plotly.newPlot('chart-sens', [
    { x: defNames, y: y5, type: 'bar', name: '급증 후 5일 (%)', marker: { color: '#93c5fd' } },
    { x: defNames, y: y10, type: 'bar', name: '급증 후 10일 (%)', marker: { color: '#3b82f6' } },
    { x: defNames, y: y20, type: 'bar', name: '급증 후 20일 (%)', marker: { color: '#1e3a8a' } }
  ], {
    title: `그래프 2: ${secLabel} 5가지 급증 정의별 사후 수익률 비교`,
    barmode: 'group',
    yaxis: { title: '사후 평균 수익률 (%)', zeroline: true },
    margin: { t: 45, l: 50, r: 20, b: 60 },
    legend: { orientation: 'h', y: -0.22 }
  }, { responsive: true });
}

['sel-sector', 'sel-def', 'sel-dir', 'sel-q-start', 'sel-q-end'].forEach(id => {
  document.getElementById(id).addEventListener('change', update);
});
update();

const dirLabelMap = {
  '전체 급증 (Vol >= 3x MA20)': '전체 급증<br>(Vol>=3x)',
  '상승 동반 급증 (Day0 > 0%)': '상승 동반 급증<br>(Day0 > 0%)',
  '하락 동반 급증 (Day0 < 0%)': '하락 동반 급증<br>(Day0 < 0%)',
  '평상일 (비급증 기준선)': '평상일<br>(비급증 기준선)'
};
const dirCats = DATA.dir_summary.map(r => dirLabelMap[r.direction] || r.direction);
Plotly.newPlot('chart-dir-compare', [
  { x: dirCats, y: DATA.dir_summary.map(r => r.d0_mean), type: 'bar', name: '당일(t=0) 평균', marker: { color: '#ef4444' } },
  { x: dirCats, y: DATA.dir_summary.map(r => r.fwd5_mean), type: 'bar', name: '사후 5일 평균', marker: { color: '#93c5fd' } },
  { x: dirCats, y: DATA.dir_summary.map(r => r.fwd20_mean), type: 'bar', name: '사후 20일 평균', marker: { color: '#1d4ed8' } },
  { x: dirCats, y: DATA.dir_summary.map(r => r.fwd20_med), type: 'bar', name: '사후 20일 중앙값', marker: { color: '#64748b' } },
  { x: dirCats, y: DATA.dir_summary.map(r => r.car20_mean), type: 'bar', name: '사후 20일 CAR', marker: { color: '#0f766e' } }
], {
  title: '그래프 3: 당일 주가 방향별 평균·중앙값·CAR 비교 (전체 시장)',
  barmode: 'group',
  yaxis: { title: '수익률 (%)', zeroline: true },
  margin: { t: 48, l: 55, r: 20, b: 68 },
  legend: { orientation: 'h', y: -0.25 }
}, { responsive: true });

const sb = DATA.sec_bar;
const carVals = sb.map(r => r.car20_mean);
const maxAbs = Math.max(...carVals.map(v => Math.abs(v)), 1);
Plotly.newPlot('chart-sector-car', [{
  y: sb.map(r => `${r.sector} (${r.rank_car20}위)`),
  x: carVals,
  type: 'bar',
  orientation: 'h',
  text: sb.map(r => ` ${fmt(r.car20_mean)} (n=${r.n_events})`),
  textposition: 'outside',
  cliponaxis: false,
  marker: { color: carVals.map(v => v >= 0 ? '#dc2626' : '#2563eb') }
}], {
  title: '그래프 4: 업종별 사후 20일 CAR 상위 10 · 하위 10',
  xaxis: { title: '사후 20일 시장 초과수익률 CAR (%)', zeroline: true, range: [-maxAbs * 1.45, maxAbs * 1.45] },
  margin: { t: 48, l: 195, r: 95, b: 48 }
}, { responsive: true });
</script>
</body>
</html>
"""

payload_json = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("</", "<\\/")
html_out = html_template.replace("__PAYLOAD__", payload_json)
html_path = REP_DIR / "q4_index.html"
html_path.write_text(html_out, encoding="utf-8")

# ==============================================================================
# 콘솔 검증 로그 출력
# ==============================================================================
print("=" * 100)
print("[공통 질문 4 감사 요약]")
print(df_audit.to_string(index=False))

print("\n[5가지 급증 정의 + 평상일 요약 (q4_2_def_summary.csv)]")
show_d = ["definition", "n_events", "n_dates", "pre5_mean", "d0_mean", "fwd5_mean", "fwd10_mean", "fwd20_mean", "fwd20_med", "car20_mean", "car20_date_mean", "car20_nw_t", "car20_nw_p", "win20_pct"]
print(df_def_sum[show_d].to_string(index=False))

print("\n[당일(t=0) 방향별 요약 (q4_3_dir_summary.csv)]")
print(df_dir_sum[["direction", "n_events", "pre5_mean", "d0_mean", "fwd5_mean", "fwd10_mean", "fwd20_mean", "fwd20_med", "car20_mean", "car20_nw_t", "car20_nw_p", "win20_pct"]].to_string(index=False))

print("\n[k x c 민감도 격자 (q4_6_kc_sensitivity.csv)]")
print(df_kc[["k_days", "c_mult", "n_events", "d0_mean", "fwd20_mean", "fwd20_med", "car20_mean", "car20_nw_t", "car20_nw_p", "win20_pct"]].to_string(index=False))

print("\n[업종별 사후 20일 CAR TOP 5 / BOTTOM 5]")
cols_s = ["rank_car20", "sector", "n_events", "pre5_mean", "d0_mean", "fwd20_mean", "fwd20_med", "car20_mean", "win20_pct"]
print("--- TOP 5 ---")
print(df_sec_sum[cols_s].head(5).to_string(index=False))
print("--- BOTTOM 5 ---")
print(df_sec_sum[cols_s].tail(5).to_string(index=False))

print("\n[추가 키워드 점검 목록 (미제외)]")
print(kw_hits.to_string(index=False) if len(kw_hits) else "없음")

print("\n[저장 완료]")
for fpath in [
    PROC_DIR / "q4_data_audit.csv",
    PROC_DIR / "q4_0_daily.csv.gz",
    PROC_DIR / "q4_1_signals.csv.gz",
    PROC_DIR / "q4_2_def_summary.csv",
    PROC_DIR / "q4_3_dir_summary.csv",
    PROC_DIR / "q4_4_sector_summary.csv",
    PROC_DIR / "q4_5_interactive_agg.csv",
    PROC_DIR / "q4_6_kc_sensitivity.csv",
    FIG_DIR / "fig07_q4_volume_trajectory_and_defs.png",
    FIG_DIR / "fig08_q4_sector_car_and_kc_heatmap.png",
    html_path,
]:
    sz = fpath.stat().st_size / 1024.0
    print(f"- {fpath.relative_to(ROOT)}: {sz:.1f} KB")
