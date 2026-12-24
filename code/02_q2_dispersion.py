import os
import re
import sys
import glob
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from scipy import stats

# ==============================================================================
# [0] 경로 · 글꼴 · 분석 기준 설정
# ==============================================================================
REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data" / "processed"
FIG_DIR = REPO_ROOT / "figures"
DATA_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR.mkdir(parents=True, exist_ok=True)

try:
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env")
except ImportError:
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

RAW_DIR = os.getenv("RAW_DATA_DIR", "").strip()
if not RAW_DIR or not Path(RAW_DIR).is_dir():
    print("[오류] RAW_DATA_DIR 환경변수 또는 .env 파일의 경로가 올바르지 않습니다.")
    sys.exit(1)

SECTOR_MAP_PATH = DATA_DIR / "sector_map.csv"
END_DATE = pd.Timestamp("2026-09-01")
MIN_MONTH_TDAYS = 10          # 불완전 월(2025-07 1일, 2026-09 1일) 제외 기준
MIN_DAY_COV_RATIO = 0.70      # 일별 유효 종목 수 커버리지 기준 (공통 1과 동일)
MIN_SECTOR_STOCKS = 3         # 최소 업종 종목 수 (기본값 고정)
CA_RATIO_UP = 1.4             # 기업 이벤트 보정 기준 (기존 코드와 동일)
CA_RATIO_DN = 0.7
TARGET_SECTOR = "손해보험"    # 보고서 관심 업종 강조

def month_diff(p0, p1):
    return (p1.year - p0.year) * 12 + (p1.month - p0.month)

def setup_korean_font():
    preferred = ["NanumGothic", "Noto Sans CJK KR", "Malgun Gothic", "AppleGothic"]
    available = {f.name for f in font_manager.fontManager.ttflist}
    chosen = None
    for name in preferred:
        if name in available:
            chosen = name
            break
    if chosen is None:
        for f in font_manager.fontManager.ttflist:
            if any(k in f.name for k in ["Nanum", "Noto Sans CJK", "Malgun", "Gothic"]):
                chosen = f.name
                break
    if chosen:
        plt.rcParams["font.family"] = chosen
    plt.rcParams["axes.unicode_minus"] = False
    print(f"[설정] 선택된 글꼴: {chosen or '기본값'}")

def read_csv_safe(path):
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return pd.read_csv(path, encoding=enc)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path, encoding="cp949", errors="replace")

def to_num(s):
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")
    return pd.to_numeric(
        s.astype(str).str.replace(",", "", regex=False).str.strip(),
        errors="coerce",
    )

setup_korean_font()
print(f"[설정] 원자료 경로: {RAW_DIR}")

# ==============================================================================
# [1] 업종 매핑 로드 및 원자료 파일 매칭 (공통 1과 동일한 보통주 필터 적용)
# ==============================================================================
df_map = read_csv_safe(SECTOR_MAP_PATH)
df_map["종목코드"] = df_map["종목코드"].astype(str).str.strip().str.zfill(6)
df_map_valid = df_map[df_map["업종명"].notna() & (df_map["업종명"].astype(str).str.strip() != "업종별")].copy()
df_map_valid["업종명"] = df_map_valid["업종명"].astype(str).str.strip()
code_to_sector = dict(zip(df_map_valid["종목코드"], df_map_valid["업종명"]))
code_to_name = (
    dict(zip(df_map_valid["종목코드"], df_map_valid["종목명"].astype(str).str.strip()))
    if "종목명" in df_map_valid.columns
    else {}
)

all_files = sorted(glob.glob(os.path.join(RAW_DIR, "*_history.csv")))
n_total_files = len(all_files)
n_non_common_code = 0
n_unmapped_sector = 0
n_dup_files = 0
code_to_file = {}

for f in all_files:
    base = os.path.basename(f)
    m = re.search(r"(\d{6})_history\.csv$", base)
    if not m:
        n_non_common_code += 1
        continue
    code = m.group(1)
    if not code.endswith("0"):
        n_non_common_code += 1
        continue
    if code not in code_to_sector:
        n_unmapped_sector += 1
        continue
    if code in code_to_file:
        n_dup_files += 1
        if os.path.getsize(f) > os.path.getsize(code_to_file[code]):
            code_to_file[code] = f
    else:
        code_to_file[code] = f

n_read_fail = 0
n_missing_col = 0
n_no_rank_excl = 0
n_name_excl = 0
n_empty_valid = 0
n_mcap_ffill = 0
n_mcap_drop = 0
n_total_daily_rows = 0

raw_daily_list = []

for code, fpath in sorted(code_to_file.items()):
    name = code_to_name.get(code, code)
    if re.search(r"ETF|ETN|스팩", name, flags=re.IGNORECASE):
        n_name_excl += 1
        continue
    try:
        df = read_csv_safe(fpath)
    except Exception:
        n_read_fail += 1
        continue
    if df.empty or "날짜" not in df.columns or "시가총액" not in df.columns:
        n_missing_col += 1
        continue
    price_col = "현재가(종가)" if "현재가(종가)" in df.columns else ("종가" if "종가" in df.columns else None)
    if price_col is None:
        n_missing_col += 1
        continue

    if "시가총액순위" in df.columns:
        rk_num = to_num(df["시가총액순위"])
        if rk_num.notna().sum() == 0:
            n_no_rank_excl += 1
            continue

    df["date"] = pd.to_datetime(df["날짜"], errors="coerce")
    df["close"] = to_num(df[price_col])
    df["mktcap"] = to_num(df["시가총액"])
    df = df.dropna(subset=["date", "close"])
    df = df[(df["date"] <= END_DATE) & (df["close"] > 0)].copy()
    if df.empty:
        n_empty_valid += 1
        continue

    df = df.sort_values("date").drop_duplicates(subset=["date"], keep="last").reset_index(drop=True)

    # 미래 주식수(iloc[-1]) 누수 방지: 과거 유효 상장주식수(ffill)만 사용해 결측 시가총액 보완
    shares_obs = (df["mktcap"] / df["close"]).where((df["mktcap"] > 0) & (df["close"] > 0), np.nan)
    shares_prev = shares_obs.ffill()
    fill_mask = df["mktcap"].isna() & shares_prev.notna()
    n_mcap_ffill += int(fill_mask.sum())
    df.loc[fill_mask, "mktcap"] = df.loc[fill_mask, "close"] * shares_prev.loc[fill_mask]

    before_len = len(df)
    df = df.dropna(subset=["mktcap"])
    df = df[df["mktcap"] > 0].copy()
    n_mcap_drop += (before_len - len(df))
    if df.empty:
        n_empty_valid += 1
        continue

    n_total_daily_rows += len(df)
    sub = df[["date", "close", "mktcap"]].copy()
    sub["code"] = code
    raw_daily_list.append(sub)

df_daily = pd.concat(raw_daily_list, ignore_index=True)
df_daily["sector"] = df_daily["code"].map(code_to_sector)
df_daily["name"] = df_daily["code"].map(lambda c: code_to_name.get(c, c))

# 일별 커버리지 필터 (공통 1과 동일)
d_counts = df_daily.groupby("date")["code"].nunique().sort_index()
min_day_stocks = d_counts.median() * MIN_DAY_COV_RATIO
valid_dates = d_counts[d_counts >= min_day_stocks].index
n_days_raw = len(d_counts)
n_days_drop = n_days_raw - len(valid_dates)
df_daily = df_daily[df_daily["date"].isin(valid_dates)].copy()

# 월별 거래일 수·시작/종료일 점검 -> 불완전 월(거래일 < 10일) 제외
df_daily["ym"] = df_daily["date"].dt.to_period("M")
m_info = df_daily.groupby("ym")["date"].agg(n_days="nunique", first_date="min", last_date="max").sort_index()
excluded_partial_months = m_info[m_info["n_days"] < MIN_MONTH_TDAYS]
valid_full_ym = sorted(m_info[m_info["n_days"] >= MIN_MONTH_TDAYS].index)
df_daily_full = df_daily[df_daily["ym"].isin(valid_full_ym)].copy()

# 월 커버리지 최종 점검 (valid_full_ym 기준)
m_cov = df_daily_full.groupby("ym")["code"].nunique().sort_index()
min_m_stocks = max(500, m_cov.median() * MIN_DAY_COV_RATIO)
valid_months = sorted(m_cov[m_cov >= min_m_stocks].index)
df_daily_full = df_daily_full[df_daily_full["ym"].isin(valid_months)].copy()

t_cum_arr = np.array([month_diff(valid_months[0], m) for m in valid_months], dtype=int)
elapsed_arr = np.array([0] + [month_diff(valid_months[i - 1], valid_months[i]) for i in range(1, len(valid_months))], dtype=int)
elapsed_map = {str(valid_months[i]): int(elapsed_arr[i]) for i in range(len(valid_months))}
n_total_elapsed_months = int(t_cum_arr[-1])
n_obs_intervals = len(valid_months) - 1
n_1m_intervals = int((elapsed_arr[1:] == 1).sum())
gap_months = [(str(valid_months[i - 1]), str(valid_months[i]), int(elapsed_arr[i])) for i in range(1, len(valid_months)) if elapsed_arr[i] != 1]

# ==============================================================================
# [2] 월말 종가·시총 패널 (valid_months 기준 정렬 → 2025-07 결측 시 2025-08이
#     2025-06 말→2025-08 말 실제 2개월 변동을 유지하도록 처리!)
# ==============================================================================
monthly_records = []
ca_records = []

for code, g in df_daily_full.groupby("code", sort=True):
    g = g.sort_values("date")
    gm = g.groupby("ym")[["close", "mktcap"]].last()
    # period_range 대신 valid_months로 reindex:
    # - 시장 전체 결측월(2025-07)은 건너뛰어 2025-06→2025-08 2개월 수익률 보존
    # - 정상 월에 개별 종목이 거래정지/미관측이면 NaN 유지해 수익률 왜곡 방지
    gm = gm.reindex(valid_months)

    price_ratio = gm["close"] / gm["close"].shift(1)
    raw_ret = price_ratio - 1.0
    shares = gm["mktcap"] / gm["close"]
    share_ratio = shares / shares.shift(1)

    is_ca = (
        ((price_ratio > CA_RATIO_UP) & (share_ratio < CA_RATIO_DN))
        | ((price_ratio < CA_RATIO_DN) & (share_ratio > CA_RATIO_UP))
    ).fillna(False)
    adj_ret = np.where(is_ca & share_ratio.notna(), price_ratio * share_ratio - 1.0, raw_ret)

    if is_ca.any():
        for ym_ev in gm.index[is_ca]:
            ca_records.append({
                "ym": str(ym_ev),
                "elapsed_m": elapsed_map[str(ym_ev)],
                "code": code,
                "name": code_to_name.get(code, code),
                "sector": code_to_sector[code],
                "price_ratio": round(float(price_ratio.loc[ym_ev]), 4),
                "share_ratio": round(float(share_ratio.loc[ym_ev]), 4),
                "raw_ret_pct": round(float(raw_ret.loc[ym_ev]) * 100, 2),
                "adj_ret_pct": round(float(price_ratio.loc[ym_ev] * share_ratio.loc[ym_ev] - 1.0) * 100, 2),
            })

    gm["ret"] = adj_ret
    gm["mcap_prev"] = gm["mktcap"].shift(1)
    gm["is_ca"] = is_ca.astype(int)
    gm.index.name = "ym"
    gm = gm.reset_index()
    gm["code"] = code
    gm["sector"] = code_to_sector[code]
    monthly_records.append(gm[["ym", "sector", "code", "mktcap", "mcap_prev", "ret", "is_ca"]])

df_all = pd.concat(monthly_records, ignore_index=True)
df_ca = pd.DataFrame(ca_records).sort_values(["ym", "code"]) if ca_records else pd.DataFrame(
    columns=["ym", "elapsed_m", "code", "name", "sector", "price_ratio", "share_ratio", "raw_ret_pct", "adj_ret_pct"]
)

sec_cnt = df_all.dropna(subset=["mktcap"]).groupby("sector")["code"].nunique()
valid_sectors = sorted(sec_cnt[sec_cnt >= MIN_SECTOR_STOCKS].index)
sec_cnt = sec_cnt.loc[valid_sectors]
df_all = df_all[df_all["sector"].isin(valid_sectors)].copy()

n_sectors = len(valid_sectors)
n_stocks_base = int(df_all.dropna(subset=["mktcap"])["code"].nunique())

# ==============================================================================
# [3] 업종별 수익률 · 누적수익률 (VW, EW, 시장상대, 로그)
# ==============================================================================
vr = df_all.dropna(subset=["ret", "mcap_prev"]).copy()
vr = vr[vr["mcap_prev"] > 0].copy()
vr["wret"] = vr["ret"] * vr["mcap_prev"]

g_sec = vr.groupby(["ym", "sector"])[["wret", "mcap_prev"]].sum()
r_vw = (g_sec["wret"] / g_sec["mcap_prev"]).unstack().reindex(index=valid_months, columns=valid_sectors)
r_ew = vr.groupby(["ym", "sector"])["ret"].mean().unstack().reindex(index=valid_months, columns=valid_sectors)
n_m = vr.groupby(["ym", "sector"])["code"].nunique().unstack().reindex(index=valid_months, columns=valid_sectors).fillna(0).astype(int)

g_mkt = vr.groupby("ym")[["wret", "mcap_prev"]].sum()
r_mkt = (g_mkt["wret"] / g_mkt["mcap_prev"]).reindex(valid_months).fillna(0.0)
r_mkt.iloc[0] = 0.0

r_vw.iloc[0] = 0.0
r_ew.iloc[0] = 0.0
r_vw_f = r_vw.fillna(0.0)
r_ew_f = r_ew.fillna(0.0)
for tbl in (r_vw_f, r_ew_f, n_m):
    tbl.index.name = "ym"

cum_vw = ((1.0 + r_vw_f).cumprod() - 1.0) * 100.0
cum_ew = ((1.0 + r_ew_f).cumprod() - 1.0) * 100.0
cum_mkt = ((1.0 + r_mkt).cumprod() - 1.0) * 100.0
cum_rel = ((1.0 + cum_vw / 100.0).div(1.0 + cum_mkt / 100.0, axis=0) - 1.0) * 100.0
cum_log = np.log(np.maximum(1.0 + cum_vw / 100.0, 1e-6)) * 100.0
mon_log = np.log(np.maximum(1.0 + r_vw_f, 1e-6)) * 100.0
for tbl in (cum_vw, cum_ew, cum_rel, cum_log, mon_log):
    tbl.index.name = "ym"

m_long = cum_vw.reset_index().melt(id_vars="ym", var_name="sector", value_name="cum_vw_pct")
m_long["ym"] = m_long["ym"].astype(str)
m_long["elapsed_m"] = m_long["ym"].map(elapsed_map).astype(int)
m_long["n_stocks_m"] = n_m.reset_index().melt(id_vars="ym", value_name="v")["v"].values
m_long["ret_vw_pct"] = (r_vw_f.reset_index().melt(id_vars="ym", value_name="v")["v"].values * 100.0).round(4)
m_long["ret_ew_pct"] = (r_ew_f.reset_index().melt(id_vars="ym", value_name="v")["v"].values * 100.0).round(4)
m_long["cum_vw_pct"] = m_long["cum_vw_pct"].round(3)
m_long["cum_ew_pct"] = cum_ew.reset_index().melt(id_vars="ym", value_name="v")["v"].values.round(3)
m_long["cum_rel_mkt_pct"] = cum_rel.reset_index().melt(id_vars="ym", value_name="v")["v"].values.round(3)
m_long["cum_log_pct"] = cum_log.reset_index().melt(id_vars="ym", value_name="v")["v"].values.round(3)
m_long = m_long[[
    "ym", "elapsed_m", "sector", "n_stocks_m",
    "ret_vw_pct", "ret_ew_pct", "cum_vw_pct", "cum_ew_pct", "cum_rel_mkt_pct", "cum_log_pct",
]]
m_long.to_csv(DATA_DIR / "q2_1_monthly.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [4] 횡단면 분산 · SD · IQR · 랜덤워크(√t) 기준선
#     (2025-08 등 elapsed_m != 1 구간은 1개월 mon_*에서 NaN 처리, interval_sd_vw에 별도 보관)
# ==============================================================================
mon_log_sd_1m = np.array([
    np.std(mon_log.iloc[i].values, ddof=1)
    for i in range(1, len(valid_months))
    if elapsed_arr[i] == 1
])
rms_mon_log_sd = float(np.sqrt(np.mean(mon_log_sd_1m ** 2)))

disp_rows = []
for i in range(1, len(valid_months)):
    t_c = int(t_cum_arr[i])
    el = int(elapsed_arr[i])
    is_1m = (el == 1)

    cvw = cum_vw.iloc[i].values
    cew = cum_ew.iloc[i].values
    crel = cum_rel.iloc[i].values
    clog = cum_log.iloc[i].values
    mvw = r_vw_f.iloc[i].values * 100.0
    mew = r_ew_f.iloc[i].values * 100.0
    mlog = mon_log.iloc[i].values

    disp_rows.append({
        "t_cum": t_c,
        "elapsed_m": el,
        "ym": str(valid_months[i]),
        "mkt_cum_pct": round(float(cum_mkt.iloc[i]), 2),
        "cum_var_vw": round(float(np.var(cvw, ddof=1)), 2),
        "cum_sd_vw": round(float(np.std(cvw, ddof=1)), 2),
        "cum_iqr_vw": round(float(np.percentile(cvw, 75) - np.percentile(cvw, 25)), 2),
        "cum_range_vw": round(float(np.max(cvw) - np.min(cvw)), 2),
        "cum_sd_ew": round(float(np.std(cew, ddof=1)), 2),
        "cum_iqr_ew": round(float(np.percentile(cew, 75) - np.percentile(cew, 25)), 2),
        "cum_sd_rel_mkt": round(float(np.std(crel, ddof=1)), 2),
        "cum_sd_log": round(float(np.std(clog, ddof=1)), 2),
        "rw_base_log_sd": round(rms_mon_log_sd * np.sqrt(t_c), 2),
        "interval_sd_vw": round(float(np.std(mvw, ddof=1)), 2),
        "mon_sd_vw": round(float(np.std(mvw, ddof=1)), 2) if is_1m else np.nan,
        "mon_iqr_vw": round(float(np.percentile(mvw, 75) - np.percentile(mvw, 25)), 2) if is_1m else np.nan,
        "mon_sd_ew": round(float(np.std(mew, ddof=1)), 2) if is_1m else np.nan,
        "mon_iqr_ew": round(float(np.percentile(mew, 75) - np.percentile(mew, 25)), 2) if is_1m else np.nan,
        "mon_sd_log": round(float(np.std(mlog, ddof=1)), 2) if is_1m else np.nan,
    })

df_disp = pd.DataFrame(disp_rows)
df_disp.to_csv(DATA_DIR / "q2_2_dispersion.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [5] 최종 업종 요약표 & 상위/하위 k개 제외 시 분산 감소율
# ==============================================================================
final_vw = cum_vw.iloc[-1].sort_values(ascending=False)
final_ew = cum_ew.iloc[-1]
final_log = cum_log.iloc[-1]

summary_rows = []
for rank, (sec, ret) in enumerate(final_vw.items(), 1):
    ew_val = float(final_ew[sec])
    cagr = (((1.0 + ret / 100.0) ** (12.0 / n_total_elapsed_months)) - 1.0) * 100.0 if (1.0 + ret / 100.0) > 0 else np.nan
    summary_rows.append({
        "rank_end": rank,
        "sector": sec,
        "n_stocks": int(sec_cnt[sec]),
        "cum_vw_pct": round(float(ret), 2),
        "cum_ew_pct": round(ew_val, 2),
        "vw_ew_diff": round(float(ret) - ew_val, 2),
        "cum_log_pct": round(float(final_log[sec]), 2),
        "cagr_pct": round(cagr, 2) if pd.notna(cagr) else np.nan,
    })
df_summary = pd.DataFrame(summary_rows)
df_summary.to_csv(DATA_DIR / "q2_3_sector_summary.csv", index=False, encoding="utf-8-sig")

total_var = float(final_vw.var(ddof=1))
final_bot = final_vw.sort_values(ascending=True)
topk_rows = []
for k in range(1, 16):
    red_top = (1.0 - float(final_vw.iloc[k:].var(ddof=1)) / total_var) * 100.0
    red_bot = (1.0 - float(final_bot.iloc[k:].var(ddof=1)) / total_var) * 100.0
    topk_rows.append({
        "k": k,
        "removed_top_sector": final_vw.index[k - 1],
        "top_ret_pct": round(float(final_vw.iloc[k - 1]), 2),
        "var_red_top_pct": round(red_top, 2),
        "removed_bot_sector": final_bot.index[k - 1],
        "bot_ret_pct": round(float(final_bot.iloc[k - 1]), 2),
        "var_red_bot_pct": round(red_bot, 2),
    })
df_topk = pd.DataFrame(topk_rows)
df_topk.to_csv(DATA_DIR / "q2_4_topk_contrib.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [6] 7번 민감도 검증 (기업 이벤트 보정 고정 · 하나씩 정의 변경 + 추세 검정)
#     - 누적 지표: 27개 관측 시점 (t_cum 기준 회귀/상관)
#     - 월별 지표: elapsed_m == 1인 순수 1개월 구간 26개만 사용
# ==============================================================================
sens_defs = [
    ("cum_sd_vw", "기본: 시총가중(VW) 누적 SD (%p)"),
    ("cum_sd_ew", "가중 변경: 동일가중(EW) 누적 SD (%p)"),
    ("cum_sd_rel_mkt", "스케일 보정: 시장상대 누적 SD (%p)"),
    ("cum_sd_log", "복리 보정: 로그 누적 SD (%p)"),
    ("cum_iqr_vw", "산포 측도: 시총가중(VW) 누적 IQR (%p)"),
    ("mon_sd_vw", "기간 단위: 월별 VW 수익률 SD (%p)"),
    ("mon_iqr_vw", "기간·측도: 월별 VW 수익률 IQR (%p)"),
    ("mon_sd_ew", "기간·가중: 월별 EW 수익률 SD (%p)"),
]
half_cut = n_total_elapsed_months / 2.0  # 14 (2024-05~2025-06 vs 2025-08~2026-08)
sens_rows = []
for col, label in sens_defs:
    sub = df_disp.dropna(subset=[col])
    t_sub = sub["t_cum"].values
    y = sub[col].values
    rho, sp_p = stats.spearmanr(t_sub, y)
    lr = stats.linregress(t_sub, y)
    f6 = float(y[:6].mean())
    l6 = float(y[-6:].mean())
    h1 = float(sub.loc[sub["t_cum"] <= half_cut, col].mean())
    h2 = float(sub.loc[sub["t_cum"] > half_cut, col].mean())
    sens_rows.append({
        "metric": col,
        "label": label,
        "n_pts": len(sub),
        "first_6m": round(f6, 2),
        "last_6m": round(l6, 2),
        "diff_6m": round(l6 - f6, 2),
        "ratio_6m": round(l6 / f6, 2) if f6 > 0 else np.nan,
        "half1": round(h1, 2),
        "half2": round(h2, 2),
        "spearman_rho": round(float(rho), 3),
        "spearman_p": float(f"{sp_p:.3e}"),
        "ols_slope_pm": round(float(lr.slope), 3),
        "ols_p": float(f"{lr.pvalue:.3e}"),
    })
df_sens = pd.DataFrame(sens_rows)
df_sens.to_csv(DATA_DIR / "q2_5_sensitivity.csv", index=False, encoding="utf-8-sig")
df_ca.to_csv(DATA_DIR / "q2_corp_actions.csv", index=False, encoding="utf-8-sig")

rw_end = float(df_disp["rw_base_log_sd"].iloc[-1])
clog_end = float(df_disp["cum_sd_log"].iloc[-1])
gap_desc = ", ".join([f"{a}→{b}({e}개월)" for a, b, e in gap_months]) if gap_months else "없음"
gap_sd_txt = ", ".join([
    f"{r['ym']}({r['elapsed_m']}개월 interval_sd_vw={r['interval_sd_vw']:.2f}%p)"
    for _, r in df_disp[df_disp["elapsed_m"] != 1].iterrows()
]) or "없음"

audit_rows = [
    ("전체 *_history.csv 파일 수", n_total_files),
    ("6자리 숫자·끝자리 0 제외 파일 수", n_non_common_code),
    ("업종 미매핑·업종별 제외 파일 수", n_unmapped_sector),
    ("중복 종목코드 파일 수(큰 파일 채택)", n_dup_files),
    ("ETF·ETN·스팩 이름 제외 종목 수", n_name_excl),
    ("시가총액순위 전체 결측 제외 종목 수", n_no_rank_excl),
    ("읽기 실패 파일 수", n_read_fail),
    ("필수 열 누락·빈 파일 수", n_missing_col),
    ("유효 행 없음 종목 수", n_empty_valid),
    ("결측 시가총액 ffill 보완 행 수", n_mcap_ffill),
    ("보완 불가 시총 결측 제외 행 수", n_mcap_drop),
    ("유효 일별 총 행 수(필터 전)", n_total_daily_rows),
    ("일별 커버리지 필터 전/제외/후 거래일", f"{n_days_raw} / {n_days_drop} / {len(valid_dates)}"),
    ("불완전 월 제외(거래일<10일)", ", ".join([f"{k}({int(r['n_days'])}일)" for k, r in excluded_partial_months.iterrows()]) or "없음"),
    ("기준월(0%) ~ 종료월 (경과 개월 / 관측 구간)", f"{valid_months[0]} 말 ~ {valid_months[-1]} 말 ({n_total_elapsed_months}개월 / {n_obs_intervals}구간, 1개월 {n_1m_intervals}개)"),
    ("다개월 연결 구간 (누적 보존 · 월별 제외)", gap_desc),
    ("다개월 구간 업종 간 횡단면 SD", gap_sd_txt),
    ("최종 분석 업종 수 / 종목 수(업종≥3)", f"{n_sectors}개 업종 / {n_stocks_base}종목"),
    ("기업 이벤트 보정 적용 건수(1.4/0.7 기준)", len(df_ca)),
    ("전체 시장 누적수익률(VW)", f"{float(cum_mkt.iloc[-1]):+.2f}%"),
    ("누적 VW SD (첫달 → 마감)", f"{float(df_disp['cum_sd_vw'].iloc[0]):.2f}%p → {float(df_disp['cum_sd_vw'].iloc[-1]):.2f}%p"),
    ("누적 로그 SD 마감 vs 랜덤워크 √t 기준선", f"{clog_end:.2f}%p vs {rw_end:.2f}%p ({clog_end/rw_end:.2f}배)"),
    ("월별 로그 SD RMS 평균 (1개월 26구간)", f"{rms_mon_log_sd:.2f}%p"),
    ("상위 5개 / 하위 5개 제외 시 분산 감소율", f"{df_topk.loc[4,'var_red_top_pct']:.2f}% / {df_topk.loc[4,'var_red_bot_pct']:.2f}%"),
]
df_audit = pd.DataFrame(audit_rows, columns=["item", "value"])
df_audit.to_csv(DATA_DIR / "q2_data_audit.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [7] 정적 PNG 그림 2장 생성 (GitHub report/report.md 임베딩용)
# ==============================================================================
tick_t = [0, 4, 8, 12, 16, 20, 24, 28]
tick_t = [t for t in tick_t if t <= n_total_elapsed_months]
t_to_ym = {int(t_cum_arr[i]): str(valid_months[i]) for i in range(len(valid_months))}
t_to_ym[15] = "2025-07(결측)"
def fmt_tick(t):
    if t in t_to_ym:
        return t_to_ym[t]
    base_dt = valid_months[0].to_timestamp() + pd.DateOffset(months=t)
    return base_dt.strftime("%Y-%m")

# 그림 3: (A) 누적 SD vs 랜덤워크 √t 기준선 / (B) 월별 횡단면 SD & IQR 추세
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 5.6))

t_line_rw = np.arange(0, n_total_elapsed_months + 1)
ax1.axvspan(14.5, 15.5, color="#e2e8f0", alpha=0.85, zorder=0, label="2025-07 원자료 결측")
ax1.plot(df_disp["t_cum"], df_disp["cum_sd_vw"], marker="o", ms=4, lw=2.3, color="#dc2626", label="누적 시총가중(VW) SD")
ax1.plot(df_disp["t_cum"], df_disp["cum_sd_ew"], marker="s", ms=3.5, lw=1.9, color="#0f766e", ls="--", label="누적 동일가중(EW) SD")
ax1.plot(df_disp["t_cum"], df_disp["cum_sd_log"], marker="^", ms=3.5, lw=2.1, color="#2563eb", label="누적 로그수익률(VW) SD")
ax1.plot(t_line_rw, rms_mon_log_sd * np.sqrt(t_line_rw), lw=2.0, color="#111827", ls=":", label=f"랜덤워크 기준선 (RMS {rms_mon_log_sd:.1f}%p·√t)")
ax1.set_title("(A) 누적수익률 업종 간 SD vs 랜덤워크(√t) 기준선", fontsize=12, fontweight="bold")
ax1.set_ylabel("횡단면 표준편차 (%p)")
ax1.set_xticks([t for t in tick_t if t >= 1])
ax1.set_xticklabels([fmt_tick(t) for t in tick_t if t >= 1], rotation=30, ha="right", fontsize=8.5)
ax1.grid(axis="y", alpha=0.3)
ax1.legend(loc="upper left", fontsize=8.2)

sub_mvw = df_disp.dropna(subset=["mon_sd_vw"])
mon_vw_row = df_sens[df_sens["metric"] == "mon_sd_vw"].iloc[0]
lr_vw = stats.linregress(sub_mvw["t_cum"], sub_mvw["mon_sd_vw"])
ax2.axvspan(14.5, 16.5, color="#e2e8f0", alpha=0.85, zorder=0, label="2025-07 결측(2025-08은 2개월 구간 제외)")
ax2.plot(df_disp["t_cum"], df_disp["mon_sd_vw"], marker="o", ms=4, lw=2.2, color="#ea580c", label="월별 VW SD (1개월 26구간)")
ax2.plot(df_disp["t_cum"], df_disp["mon_iqr_vw"], marker="s", ms=3.5, lw=1.8, color="#475569", ls="--", label="월별 VW IQR")
ax2.plot(df_disp["t_cum"], df_disp["mon_sd_ew"], lw=1.7, color="#0f766e", alpha=0.85, ls="-.", label="월별 EW SD")
ax2.plot(t_line_rw[1:], lr_vw.intercept + lr_vw.slope * t_line_rw[1:], lw=1.8, color="#7c2d12", ls=":", label=f"VW SD 추세선 (월 {lr_vw.slope:+.2f}%p)")
ax2.set_title("(B) 월별 업종 수익률 횡단면 SD · IQR 추세", fontsize=12, fontweight="bold")
ax2.set_ylabel("월별 횡단면 퍼짐 (%p)")
ax2.set_xticks([t for t in tick_t if t >= 1])
ax2.set_xticklabels([fmt_tick(t) for t in tick_t if t >= 1], rotation=30, ha="right", fontsize=8.5)
ax2.grid(axis="y", alpha=0.3)
ax2.legend(loc="upper left", fontsize=7.9)
ax2.text(
    0.98, 0.04,
    f"월별 VW SD Spearman ρ={mon_vw_row['spearman_rho']:+.3f} (p={mon_vw_row['spearman_p']:.3g})",
    transform=ax2.transAxes, ha="right", va="bottom", fontsize=8.8,
    bbox=dict(boxstyle="round,pad=0.3", facecolor="#fff7ed", edgecolor="#fdba74"),
)

fig.suptitle(f"공통 질문 2: 업종 간 수익률 분산 추이 ({valid_months[0]} 말 기준 ~ {valid_months[-1]} 말, 경과 {n_total_elapsed_months}개월, {n_sectors}개 업종)", fontsize=13.2, fontweight="bold", y=1.02)
plt.tight_layout()
fig.savefig(FIG_DIR / "fig03_q2_dispersion_trend.png", dpi=160, bbox_inches="tight")
plt.close(fig)

# 그림 4: (A) 주요 업종 누적수익률 팬 차트 / (B) 상위 k vs 하위 k 업종 제외 시 분산 감소율
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 6.0))

top5_secs = list(final_vw.head(5).index)
bot3_secs = list(final_bot.head(3).index)
top_colors = ["#dc2626", "#ea580c", "#d97706", "#059669", "#0284c7"]

ax1.axvspan(14.5, 15.5, color="#e2e8f0", alpha=0.85, zorder=0, label="2025-07 결측")
for i, s in enumerate(top5_secs):
    y = cum_vw[s].values
    ax1.plot(t_cum_arr, y, lw=2.2, color=top_colors[i], label=f"{i+1}위 {s} ({y[-1]:+.1f}%)")
for i, s in enumerate(bot3_secs):
    y = cum_vw[s].values
    ax1.plot(t_cum_arr, y, lw=1.6, ls="--", color=["#475569", "#64748b", "#94a3b8"][i], label=f"하위 {s} ({y[-1]:+.1f}%)")
if TARGET_SECTOR in cum_vw.columns and TARGET_SECTOR not in top5_secs and TARGET_SECTOR not in bot3_secs:
    y_t = cum_vw[TARGET_SECTOR].values
    rk_t = int(df_summary.loc[df_summary["sector"] == TARGET_SECTOR, "rank_end"].iloc[0])
    ax1.plot(t_cum_arr, y_t, lw=2.0, ls="-.", color="#7c3aed", label=f"{rk_t}위 {TARGET_SECTOR} ({y_t[-1]:+.1f}%)")

y_mean = cum_vw.mean(axis=1).values
ax1.plot(t_cum_arr, y_mean, lw=2.3, ls=":", color="#111827", label=f"업종 평균 ({y_mean[-1]:+.1f}%)")
ax1.axhline(0, color="#9ca3af", lw=0.8)
ax1.set_title("(A) 주요 업종 복리 누적수익률 (VW, 기준월=0%)", fontsize=12, fontweight="bold")
ax1.set_ylabel("누적수익률 (%)")
ax1.set_xticks(tick_t)
ax1.set_xticklabels([fmt_tick(t) for t in tick_t], rotation=30, ha="right", fontsize=8.5)
ax1.grid(axis="y", alpha=0.3)
ax1.legend(loc="upper left", fontsize=7.9, ncol=1)

ax2.plot(df_topk["k"], df_topk["var_red_top_pct"], marker="o", lw=2.4, color="#dc2626", label="상위 k개 업종 제외")
ax2.plot(df_topk["k"], df_topk["var_red_bot_pct"], marker="s", lw=2.1, ls="--", color="#2563eb", label="하위 k개 업종 제외")
ax2.axhline(50, color="#94a3b8", ls=":", lw=1.3)
for k_mark in (1, 3, 5, 10):
    val = float(df_topk.loc[df_topk["k"] == k_mark, "var_red_top_pct"].iloc[0])
    ax2.annotate(f"{val:.1f}%", (k_mark, val), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8.5, color="#991b1b")
ax2.set_title("(B) 상위 k개 vs 하위 k개 업종 제외 시 분산 감소율", fontsize=12, fontweight="bold")
ax2.set_xlabel("제외한 업종 수 k (개)")
ax2.set_ylabel("전체 업종 간 분산 감소율 (%)")
ax2.set_xticks(range(1, 16))
ax2.set_ylim(-5, 100)
ax2.grid(axis="y", alpha=0.3)
ax2.legend(loc="lower right", fontsize=9.0)

fig.suptitle(f"공통 질문 2: 업종별 누적수익률 확산 및 격차 기여도 ({valid_months[0]} 말 ~ {valid_months[-1]} 말)", fontsize=13.5, fontweight="bold", y=1.02)
plt.tight_layout()
fig.savefig(FIG_DIR / "fig04_q2_sector_fan_and_contrib.png", dpi=160, bbox_inches="tight")
plt.close(fig)

# ==============================================================================
# [8] 터미널 확인용 요약 출력
# ==============================================================================
print("\n" + "=" * 78)
print("[월별 거래일 수·마지막 거래일 점검 (2025-05 ~ 2025-09 및 제외 월)]")
print("=" * 78)
print(m_info.loc[((m_info.index.astype(str) >= "2025-04") & (m_info.index.astype(str) <= "2025-09")) | (m_info["n_days"] < MIN_MONTH_TDAYS)].to_string())

print("\n" + "=" * 78)
print("[공통 질문 2 감사 요약]")
print("=" * 78)
print(df_audit.to_string(index=False))

print("\n[2025-05 ~ 2025-10 연결 점검 (q2_2_dispersion.csv)]")
print(df_disp[df_disp["ym"].between("2025-05", "2025-10")][
    ["t_cum", "elapsed_m", "ym", "mkt_cum_pct", "cum_sd_vw", "interval_sd_vw", "mon_sd_vw", "mon_iqr_vw"]
].to_string(index=False))

print("\n[최종 누적수익률 TOP 10 / 하위 5 / 손해보험]")
print("--- TOP 10 ---")
print(df_summary.head(10).to_string(index=False))
print("--- BOTTOM 5 ---")
print(df_summary.tail(5).to_string(index=False))
if TARGET_SECTOR in df_summary["sector"].values:
    print(f"--- 관심 업종({TARGET_SECTOR}) ---")
    print(df_summary[df_summary["sector"] == TARGET_SECTOR].to_string(index=False))

print("\n[상위 k개 vs 하위 k개 제외 시 분산 감소율 (k=1~10)]")
print(df_topk.head(10).to_string(index=False))

print("\n[민감도 및 추세 검정 결과 (q2_5_sensitivity.csv)]")
print(df_sens[[
    "metric", "n_pts", "first_6m", "last_6m", "diff_6m", "ratio_6m",
    "half1", "half2", "spearman_rho", "spearman_p", "ols_slope_pm", "ols_p",
]].to_string(index=False))

print("\n[저장 완료]")
for fn in ["q2_data_audit.csv", "q2_corp_actions.csv", "q2_1_monthly.csv", "q2_2_dispersion.csv", "q2_3_sector_summary.csv", "q2_4_topk_contrib.csv", "q2_5_sensitivity.csv"]:
    p = DATA_DIR / fn
    print(f"- {p.name}: {len(pd.read_csv(p))}행 ({p.stat().st_size/1024:.1f} KB)")
print(f"- {FIG_DIR / 'fig03_q2_dispersion_trend.png'}")
print(f"- {FIG_DIR / 'fig04_q2_sector_fan_and_contrib.png'}")
