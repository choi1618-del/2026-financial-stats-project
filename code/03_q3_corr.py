import os
import sys
import glob
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib import font_manager

# ==============================================================================
# [0] 경로 · 글꼴 · 분석 기준 설정 (공통 1·2 기간 통일, 발표 정의 + FR 보정)
# ==============================================================================
REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DATA = REPO_ROOT / "data" / "processed"
OUT_FIG = REPO_ROOT / "figures"
OUT_DATA.mkdir(parents=True, exist_ok=True)
OUT_FIG.mkdir(parents=True, exist_ok=True)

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

CSV_DIR = os.getenv("RAW_DATA_DIR", "").strip()
if not CSV_DIR or not Path(CSV_DIR).is_dir():
    print("[오류] RAW_DATA_DIR 환경변수 또는 .env 파일의 경로가 올바르지 않습니다.")
    sys.exit(1)

MAP_PATH = OUT_DATA / "sector_map.csv"
if not MAP_PATH.exists():
    MAP_PATH = REPO_ROOT / "sector_map.csv"

END_DATE = pd.Timestamp("2026-09-01")   # 공통 1·2와 분석 종료일 통일
MIN_STOCK_DAYS = 30
MIN_SECTOR_STOCKS = 3
COV_RATIO = 0.70
MAX_RET_ABS = 0.50
MAX_GAP_DAYS = 10   # 2025-07 결측(31일)·장기 거래정지 재개일의 가짜 1일 수익률 제외
SPLIT_HI, SPLIT_LO = 1.4, 0.7
BOOT_ITER = 1000
TARGET_SECTOR = "손해보험"

def setup_korean_font():
    available = {f.name for f in font_manager.fontManager.ttflist}
    for cand in ["NanumGothic", "Noto Sans CJK KR", "Malgun Gothic", "AppleGothic"]:
        if cand in available:
            plt.rcParams["font.family"] = cand
            plt.rcParams["axes.unicode_minus"] = False
            return cand
    for f in font_manager.fontManager.ttflist:
        if any(k in f.name for k in ["Nanum", "Noto Sans CJK", "Malgun", "Gothic"]):
            plt.rcParams["font.family"] = f.name
            plt.rcParams["axes.unicode_minus"] = False
            return f.name
    plt.rcParams["axes.unicode_minus"] = False
    return "default"

def read_csv_safe(path):
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return pd.read_csv(path, encoding=enc)
        except Exception:
            continue
    return None

def to_num(s):
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")
    return pd.to_numeric(
        s.astype(str).str.replace(",", "", regex=False).str.strip(),
        errors="coerce",
    )

def fmt_p(p):
    if p is None or (isinstance(p, float) and np.isnan(p)):
        return "-"
    return "<0.001" if p < 0.001 else f"{p:.3f}"

chosen_font = setup_korean_font()
print(f"[설정] 선택된 글꼴: {chosen_font}")
print(f"[설정] 원자료 경로: {CSV_DIR}")
print(f"[설정] 분석 종료일: {END_DATE.strftime('%Y-%m-%d')}")

# ==============================================================================
# [1] 업종 매핑 · 원자료 로드 · 결측 공백 점검 · 보정
# ==============================================================================
df_map = read_csv_safe(MAP_PATH)
if df_map is None:
    print(f"[오류] 매핑 파일을 읽을 수 없습니다: {MAP_PATH}")
    sys.exit(1)

df_map["종목코드"] = df_map["종목코드"].astype(str).str.strip().str.zfill(6)
df_map = df_map[
    df_map["업종명"].notna()
    & (~df_map["업종명"].astype(str).str.strip().isin(["업종별", "동일업종 PER"]))
].copy()
df_map["업종명"] = df_map["업종명"].astype(str).str.strip()

# 공통 1·2와 동일한 보통주 필터 (6자리 숫자 · 끝자리 0)
df_map = df_map[
    df_map["종목코드"].str.fullmatch(r"\d{6}") & df_map["종목코드"].str.endswith("0")
].copy()

n_etf_excl = 0
extra_flagged = []
if "종목명" in df_map.columns:
    df_map["종목명"] = df_map["종목명"].astype(str).str.strip()
    is_etf = df_map["종목명"].str.contains(r"ETF|ETN|스팩", regex=True, na=False)
    n_etf_excl = int(is_etf.sum())
    df_map = df_map[~is_etf].copy()

    # 추가 키워드 해당 종목은 자동 삭제하지 않고 터미널에서 확인만 수행
    m_extra = df_map["종목명"].str.contains(r"리츠|인버스|레버리지|선물|채권|합성|우$", regex=True, na=False)
    extra_flagged = df_map.loc[m_extra, ["종목코드", "종목명", "업종명"]].values.tolist()

code_to_sector = dict(zip(df_map["종목코드"], df_map["업종명"]))
code_to_name = dict(zip(df_map["종목코드"], df_map["종목명"])) if "종목명" in df_map.columns else {}

all_files = sorted(glob.glob(os.path.join(CSV_DIR, "*_history.csv")))
code_to_file = {}
n_dup_files = 0
for f in all_files:
    m = re.search(r"(\d{6})_history\.csv$", os.path.basename(f))
    if not m:
        continue
    c = m.group(1)
    if c not in code_to_sector:
        continue
    if c not in code_to_file:
        code_to_file[c] = f
    else:
        n_dup_files += 1
        if os.path.getsize(f) > os.path.getsize(code_to_file[c]):
            code_to_file[c] = f

records = []
n_read_fail = 0
n_col_miss = 0
n_short_skip = 0
n_mcap_ffill = 0
n_mcap_drop = 0

for code, fpath in sorted(code_to_file.items()):
    df = read_csv_safe(fpath)
    if df is None:
        n_read_fail += 1
        continue
    pcol = "현재가(종가)" if "현재가(종가)" in df.columns else ("종가" if "종가" in df.columns else None)
    if pcol is None or "날짜" not in df.columns:
        n_col_miss += 1
        continue

    has_mcap = "시가총액" in df.columns
    cols = ["날짜", pcol] + (["시가총액"] if has_mcap else [])
    sub = df[cols].copy()
    sub.columns = ["date", "close"] + (["mktcap"] if has_mcap else [])

    sub["date"] = pd.to_datetime(sub["date"], errors="coerce")
    sub["close"] = to_num(sub["close"])
    if has_mcap:
        sub["mktcap"] = to_num(sub["mktcap"])

    sub = sub.dropna(subset=["date", "close"])
    sub = sub[(sub["date"] <= END_DATE) & (sub["close"] > 0)].copy()
    sub = sub.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    if len(sub) < MIN_STOCK_DAYS:
        n_short_skip += 1
        continue

    if has_mcap:
        # 미래 주식수(iloc[-1]) 누수 방지: 과거 유효 상장주식수 ffill만 사용
        shares_obs = (sub["mktcap"] / sub["close"]).where((sub["mktcap"] > 0) & (sub["close"] > 0), np.nan)
        shares_prev = shares_obs.ffill()
        need_fill = (sub["mktcap"].isna() | (sub["mktcap"] <= 0)) & shares_prev.notna()
        n_mcap_ffill += int(need_fill.sum())
        sub.loc[need_fill, "mktcap"] = sub.loc[need_fill, "close"] * shares_prev.loc[need_fill]

        bad_m = sub["mktcap"].isna() | (sub["mktcap"] <= 0)
        n_mcap_drop += int(bad_m.sum())
        sub = sub[~bad_m].copy()
        if len(sub) < MIN_STOCK_DAYS:
            n_short_skip += 1
            continue

    sub["code"] = code
    sub["name"] = code_to_name.get(code, code)
    sub["sector"] = code_to_sector[code]
    records.append(sub)

df_all = pd.concat(records, ignore_index=True).sort_values(["code", "date"]).reset_index(drop=True)
n_raw_rows = len(df_all)

# 일별 커버리지 필터 (70% 이상)
cov = df_all.groupby("date")["code"].nunique().sort_index()
valid_dates = cov[cov >= cov.median() * COV_RATIO].index.sort_values()
n_dates_before = len(cov)
n_dates_drop_cov = n_dates_before - len(valid_dates)

# 거래일 달력 공백 점검 (5일 이상 출력, 10일 초과 시 시장 공백 직후일 제외)
date_diffs = valid_dates.to_series().diff().dt.days
gaps_5p = [
    (date_diffs.index[i - 1].strftime("%Y-%m-%d"), date_diffs.index[i].strftime("%Y-%m-%d"), int(date_diffs.iloc[i]))
    for i in range(1, len(date_diffs))
    if date_diffs.iloc[i] >= 5
]
mkt_gap_dates = valid_dates[date_diffs.fillna(0).values > MAX_GAP_DAYS]

df_all = df_all[df_all["date"].isin(valid_dates)].copy().sort_values(["code", "date"]).reset_index(drop=True)

# 수익률 · 분할보정 · mcap_prev를 필터 전에 함께 계산 (shift 밀림 방지)
g_code = df_all.groupby("code")
df_all["prev_date"] = g_code["date"].shift(1)
df_all["gap_days"] = (df_all["date"] - df_all["prev_date"]).dt.days
df_all["p_ratio"] = df_all["close"] / g_code["close"].shift(1)

if "mktcap" in df_all.columns:
    df_all["mcap_prev"] = g_code["mktcap"].shift(1)
    df_all["shares"] = df_all["mktcap"] / df_all["close"]
    df_all["s_ratio"] = df_all["shares"] / df_all.groupby("code")["shares"].shift(1)
    is_split = (
        ((df_all["p_ratio"] > SPLIT_HI) & (df_all["s_ratio"] < SPLIT_LO))
        | ((df_all["p_ratio"] < SPLIT_LO) & (df_all["s_ratio"] > SPLIT_HI))
    ).fillna(False)
    use_adj = is_split & df_all["s_ratio"].notna()
    df_all["ret"] = np.where(use_adj, df_all["p_ratio"] * df_all["s_ratio"] - 1.0, df_all["p_ratio"] - 1.0)
else:
    df_all["mcap_prev"] = np.nan
    use_adj = pd.Series(False, index=df_all.index)
    df_all["ret"] = df_all["p_ratio"] - 1.0

in_mkt_gap = df_all["date"].isin(mkt_gap_dates)
is_stock_gap = (~in_mkt_gap) & df_all["gap_days"].notna() & (df_all["gap_days"] > MAX_GAP_DAYS)
is_extreme = (~in_mkt_gap) & df_all["gap_days"].notna() & (df_all["gap_days"] <= MAX_GAP_DAYS) & (df_all["ret"].abs() > MAX_RET_ABS)

n_split_adj = int((use_adj & df_all["ret"].notna() & (~in_mkt_gap) & (df_all["gap_days"] <= MAX_GAP_DAYS)).sum())
n_mkt_gap_rows = int(in_mkt_gap.sum())
n_stock_gap_rows = int(is_stock_gap.sum())
n_extreme_rows = int(is_extreme.sum())

ok_mask = (
    df_all["ret"].notna()
    & (~in_mkt_gap)
    & (df_all["gap_days"] <= MAX_GAP_DAYS)
    & (df_all["ret"].abs() <= MAX_RET_ABS)
)
if "mktcap" in df_all.columns:
    ok_mask &= df_all["mcap_prev"].notna() & (df_all["mcap_prev"] > 0)

df_v = df_all.loc[ok_mask].copy()

# 공식 업종 필터 (보통주 3개 이상)
sec_counts = df_v.groupby("sector")["code"].nunique()
valid_sectors = sorted(sec_counts[sec_counts >= MIN_SECTOR_STOCKS].index)
df_v = df_v[df_v["sector"].isin(valid_sectors)].copy()

save_cols_0 = ["date", "code", "name", "sector", "close"] + (["mktcap", "mcap_prev"] if "mktcap" in df_v.columns else []) + ["gap_days", "ret"]
df_v[save_cols_0].to_csv(OUT_DATA / "q3_0_daily.csv.gz", index=False, compression="gzip", encoding="utf-8-sig")

# ==============================================================================
# [2] 업종 일별 수익률 (VW · EW · 시장 차감 초과수익률 R_s - R_m)
# ==============================================================================
if "mktcap" in df_v.columns:
    df_v["w_ret"] = df_v["ret"] * df_v["mcap_prev"]
    g_sec = df_v.groupby(["date", "sector"])[["w_ret", "mcap_prev"]].sum()
    sec_vw = (g_sec["w_ret"] / g_sec["mcap_prev"]).unstack().reindex(columns=valid_sectors)
    g_mkt = df_v.groupby("date")[["w_ret", "mcap_prev"]].sum()
    mkt_ret = g_mkt["w_ret"] / g_mkt["mcap_prev"]
else:
    sec_vw = df_v.groupby(["date", "sector"])["ret"].mean().unstack().reindex(columns=valid_sectors)
    mkt_ret = df_v.groupby("date")["ret"].mean()

sec_ew = df_v.groupby(["date", "sector"])["ret"].mean().unstack().reindex(columns=valid_sectors)

common_dates = sec_vw.dropna(how="all").index.intersection(mkt_ret.dropna().index).sort_values()
n_nan_sec_cells = int(sec_vw.loc[common_dates].isna().sum().sum())

sec_vw = sec_vw.loc[common_dates].fillna(0.0) * 100.0
sec_ew = sec_ew.loc[common_dates].fillna(0.0) * 100.0
mkt_ret = mkt_ret.loc[common_dates] * 100.0

# 시장 차감 초과수익률 (R_s,t - R_m,t)
sec_ex = sec_vw.sub(mkt_ret, axis=0)

# 국면 임계값 (상위/하위 10% 메인 + 상위/하위 5% 보조)
abs_mkt = mkt_ret.abs()
q90_abs = float(abs_mkt.quantile(0.90))
q70_abs = float(abs_mkt.quantile(0.70))
q10_ret = float(mkt_ret.quantile(0.10))
q90_ret = float(mkt_ret.quantile(0.90))
q05_ret = float(mkt_ret.quantile(0.05))
q95_ret = float(mkt_ret.quantile(0.95))

meta_df = pd.DataFrame({
    "date": common_dates,
    "mkt_ret_pct": mkt_ret.round(3).values,
    "abs_mkt_ret_pct": abs_mkt.round(3).values,
    "is_shock_10": (abs_mkt >= q90_abs).values,
    "is_crash_10": (mkt_ret <= q10_ret).values,
    "is_surge_10": (mkt_ret >= q90_ret).values,
    "is_crash_05": (mkt_ret <= q05_ret).values,
    "is_surge_05": (mkt_ret >= q95_ret).values,
})
df_panel_out = pd.concat([
    meta_df,
    sec_vw.reset_index(drop=True).round(3).add_prefix("raw_"),
    sec_ex.reset_index(drop=True).round(3).add_prefix("ex_"),
], axis=1)
df_panel_out.to_csv(OUT_DATA / "q3_1_sector_daily.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# 유틸리티: 상관행렬 요약 (피어슨 기본 · 스피어만 비교 · PC1 · 유효 업종 수 K_eff)
# ==============================================================================
K = len(valid_sectors)
triu_idx = np.triu_indices(K, k=1)

def summarize_corr_matrix(df_mat):
    arr = df_mat.values.astype(float)
    stds = np.std(arr, axis=0, ddof=1)
    valid_cols = stds > 1e-12
    k_eff = int(valid_cols.sum())
    if k_eff < 2:
        return {
            "pairs": np.array([]), "pairs_sp": np.array([]),
            "mean": np.nan, "median": np.nan,
            "sp_mean": np.nan, "sp_median": np.nan,
            "pos_pct": np.nan, "pc1_pct": np.nan, "k_eff": k_eff,
        }
    sub_arr = arr[:, valid_cols]
    with np.errstate(invalid="ignore", divide="ignore"):
        cmat_p = np.nan_to_num(np.corrcoef(sub_arr, rowvar=False), nan=0.0)
        ranked = np.apply_along_axis(rankdata, 0, sub_arr)
        cmat_s = np.nan_to_num(np.corrcoef(ranked, rowvar=False), nan=0.0)
    idx_sub = np.triu_indices(k_eff, k=1)
    pairs_p = cmat_p[idx_sub]
    pairs_s = cmat_s[idx_sub]
    eigvals = np.linalg.eigvalsh(cmat_p)
    pc1_ratio = float(np.max(eigvals) / np.sum(eigvals) * 100.0) if np.sum(eigvals) > 0 else 0.0
    return {
        "pairs": pairs_p,
        "pairs_sp": pairs_s,
        "mean": float(np.mean(pairs_p)),
        "median": float(np.median(pairs_p)),
        "sp_mean": float(np.mean(pairs_s)),
        "sp_median": float(np.median(pairs_s)),
        "pos_pct": float(np.mean(pairs_p > 0) * 100.0),
        "pc1_pct": pc1_ratio,
        "k_eff": k_eff,
    }

# ==============================================================================
# [3] 전체 기간 쌍별 상관계수 (q3_2_corr_pairs.csv)
# ==============================================================================
full_raw = summarize_corr_matrix(sec_vw)
full_ex = summarize_corr_matrix(sec_ex)
full_ew = summarize_corr_matrix(sec_ew)

pair_rows = []
for idx_p, (u, v) in enumerate(zip(triu_idx[0], triu_idx[1])):
    pair_rows.append({
        "sector_a": valid_sectors[u],
        "sector_b": valid_sectors[v],
        "corr_raw_pearson": round(float(full_raw["pairs"][idx_p]), 4),
        "corr_raw_spearman": round(float(full_raw["pairs_sp"][idx_p]), 4),
        "corr_ex_mkt": round(float(full_ex["pairs"][idx_p]), 4),
        "corr_ew": round(float(full_ew["pairs"][idx_p]), 4),
    })
df_pairs = pd.DataFrame(pair_rows).sort_values("corr_raw_pearson", ascending=False).reset_index(drop=True)
df_pairs.to_csv(OUT_DATA / "q3_2_corr_pairs.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [4] 60일·20일 롤링 상관(시각화) & 비겹침 분기 요약 & 60일→20일 롤링 민감도
# ==============================================================================
roll_rows = []
dates_list = list(common_dates)
for t in range(59, len(dates_list)):
    r60_raw = summarize_corr_matrix(sec_vw.iloc[t - 59:t + 1])
    r60_ex = summarize_corr_matrix(sec_ex.iloc[t - 59:t + 1])
    r20_raw = summarize_corr_matrix(sec_vw.iloc[t - 19:t + 1])
    r20_ex = summarize_corr_matrix(sec_ex.iloc[t - 19:t + 1])
    roll_rows.append({
        "date": dates_list[t].strftime("%Y-%m-%d"),
        "roll60_raw": round(r60_raw["mean"], 4),
        "roll60_raw_sp": round(r60_raw["sp_mean"], 4),
        "roll60_ex_mkt": round(r60_ex["mean"], 4),
        "roll60_pc1_pct": round(r60_raw["pc1_pct"], 2),
        "roll60_k_eff": r60_raw["k_eff"],
        "roll20_raw": round(r20_raw["mean"], 4),
        "roll20_raw_sp": round(r20_raw["sp_mean"], 4),
        "roll20_ex_mkt": round(r20_ex["mean"], 4),
        "roll20_k_eff": r20_raw["k_eff"],
    })
df_roll = pd.DataFrame(roll_rows)
df_roll.to_csv(OUT_DATA / "q3_3_rolling_corr.csv", index=False, encoding="utf-8-sig")

# 7번 민감도: 동일 날짜 구간(t>=59)에서 60거래일 -> 20거래일 롤링 비교만 산출
rs_rows = []
for label, c60, c20 in [
    ("원수익률 피어슨", "roll60_raw", "roll20_raw"),
    ("원수익률 스피어만", "roll60_raw_sp", "roll20_raw_sp"),
    ("시장 차감(R-Rm)", "roll60_ex_mkt", "roll20_ex_mkt"),
]:
    pair_corr = float(df_roll[c60].corr(df_roll[c20]))
    for win_name, col in [("60거래일", c60), ("20거래일", c20)]:
        s = df_roll[col]
        i_min, i_max = int(s.idxmin()), int(s.idxmax())
        rs_rows.append({
            "series": label,
            "window": win_name,
            "n_dates": len(df_roll),
            "mean": round(float(s.mean()), 4),
            "sd": round(float(s.std(ddof=1)), 4),
            "min": round(float(s.min()), 4),
            "min_date": df_roll.loc[i_min, "date"],
            "max": round(float(s.max()), 4),
            "max_date": df_roll.loc[i_max, "date"],
            "range_width": round(float(s.max() - s.min()), 4),
            "corr_60_vs_20": round(pair_corr, 4),
        })
df_roll_sens = pd.DataFrame(rs_rows)
df_roll_sens.to_csv(OUT_DATA / "q3_6_rolling_sensitivity.csv", index=False, encoding="utf-8-sig")

# 비겹침 연도-분기별 상관 요약
qtr_series = common_dates.to_period("Q")
qtr_rows = []
for q_per in sorted(qtr_series.unique()):
    q_mask = (qtr_series == q_per)
    n_q = int(q_mask.sum())
    if n_q < 15:
        continue
    q_dates = common_dates[q_mask]
    qs_raw = summarize_corr_matrix(sec_vw.loc[q_dates])
    qs_ex = summarize_corr_matrix(sec_ex.loc[q_dates])
    mkt_q_cum = float(((1.0 + mkt_ret.loc[q_dates] / 100.0).prod() - 1.0) * 100.0)
    qtr_rows.append({
        "quarter": str(q_per),
        "n_days": n_q,
        "k_eff": qs_raw["k_eff"],
        "first_date": q_dates[0].strftime("%Y-%m-%d"),
        "last_date": q_dates[-1].strftime("%Y-%m-%d"),
        "mkt_ret_cum_pct": round(mkt_q_cum, 2),
        "mkt_vol_ann": round(float(mkt_ret.loc[q_dates].std(ddof=1) * np.sqrt(252)), 2),
        "corr_raw_mean": round(qs_raw["mean"], 4),
        "corr_raw_med": round(qs_raw["median"], 4),
        "corr_raw_sp": round(qs_raw["sp_mean"], 4),
        "corr_ex_mean": round(qs_ex["mean"], 4),
        "pc1_pct": round(qs_raw["pc1_pct"], 1),
    })
df_qtr = pd.DataFrame(qtr_rows)
df_qtr.to_csv(OUT_DATA / "q3_3_quarter_corr.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [5] 국면별 상관 비교 · 보통일 1,000회 부트스트랩 · Forbes-Rigobon 보정(6번 비교용)
# ==============================================================================
mask_norm = abs_mkt < q90_abs
mask_shock = abs_mkt >= q90_abs
mask_vol_match = (abs_mkt >= q70_abs) & (abs_mkt < q90_abs)
mask_crash10 = mkt_ret <= q10_ret
mask_surge10 = mkt_ret >= q90_ret
mask_crash05 = mkt_ret <= q05_ret
mask_surge05 = mkt_ret >= q95_ret
mask_mid80 = (~mask_crash10) & (~mask_surge10)
mask_mid90 = (~mask_crash05) & (~mask_surge05)

n_shock = int(mask_shock.sum())
n_crash = int(mask_crash10.sum())
n_surge = int(mask_surge10.sum())

rng = np.random.default_rng(2026)
norm_idx = np.where(mask_norm.values)[0]
arr_vw = sec_vw.values
arr_ex = sec_ex.values

def boot_normal(sample_size, n_iter=BOOT_ITER):
    b_raw = np.empty(n_iter)
    b_ex = np.empty(n_iter)
    for b in range(n_iter):
        idx_b = rng.choice(norm_idx, size=sample_size, replace=False)
        with np.errstate(invalid="ignore", divide="ignore"):
            c_r = np.corrcoef(arr_vw[idx_b], rowvar=False)
            c_e = np.corrcoef(arr_ex[idx_b], rowvar=False)
        b_raw[b] = float(np.nanmean(c_r[triu_idx]))
        b_ex[b] = float(np.nanmean(c_e[triu_idx]))
    return b_raw, b_ex

b_shock_raw, b_shock_ex = boot_normal(n_shock)
b_crash_raw, b_crash_ex = boot_normal(n_crash)
if n_surge == n_crash:
    b_surge_raw, b_surge_ex = b_crash_raw, b_crash_ex
else:
    b_surge_raw, b_surge_ex = boot_normal(n_surge)

boot_dict = {
    "sim_id": np.arange(1, BOOT_ITER + 1),
    "boot_shock_raw": np.round(b_shock_raw, 4),
    "boot_shock_ex": np.round(b_shock_ex, 4),
    "boot_crash_raw": np.round(b_crash_raw, 4),
    "boot_crash_ex": np.round(b_crash_ex, 4),
}
if n_surge != n_crash:
    boot_dict["boot_surge_raw"] = np.round(b_surge_raw, 4)
    boot_dict["boot_surge_ex"] = np.round(b_surge_ex, 4)
pd.DataFrame(boot_dict).to_csv(OUT_DATA / "q3_5_boot_dist.csv", index=False, encoding="utf-8-sig")

regime_specs = [
    ("1. 보통 날 (Normal, 하위 90%)", mask_norm, None, None),
    ("2. 변동성 유사 보통일 (q70~q90)", mask_vol_match, None, None),
    ("3. 크게 흔들린 날 (Shock, 상위 10%)", mask_shock, b_shock_raw, b_shock_ex),
    ("4. 급락 충격일 (Crash, 하위 10%)", mask_crash10, b_crash_raw, b_crash_ex),
    ("5. 급등 충격일 (Surge, 상위 10%)", mask_surge10, b_surge_raw, b_surge_ex),
    ("6. 극단 급락일 (Crash, 하위 5%)", mask_crash05, None, None),
    ("7. 극단 급등일 (Surge, 상위 5%)", mask_surge05, None, None),
]

regime_rows = []
for r_name, msk, b_r, b_e in regime_specs:
    s_raw = summarize_corr_matrix(sec_vw.loc[msk])
    s_ex = summarize_corr_matrix(sec_ex.loc[msk])
    s_ew = summarize_corr_matrix(sec_ew.loc[msk])
    if b_r is not None:
        ci_r = f"[{np.percentile(b_r, 2.5):.3f}, {np.percentile(b_r, 97.5):.3f}]"
        p_r = round(float(np.mean(b_r >= s_raw["mean"])), 4)
        p_e = round(float(np.mean(b_e >= s_ex["mean"])), 4)
    else:
        ci_r, p_r, p_e = "-", None, None
    regime_rows.append({
        "regime": r_name,
        "n_days": int(msk.sum()),
        "k_eff": s_raw["k_eff"],
        "mkt_ret_mean": round(float(mkt_ret.loc[msk].mean()), 2),
        "mkt_abs_mean": round(float(abs_mkt.loc[msk].mean()), 2),
        "corr_raw": round(s_raw["mean"], 4),
        "corr_raw_sp": round(s_raw["sp_mean"], 4),
        "med_raw": round(s_raw["median"], 4),
        "pos_pair_pct": round(s_raw["pos_pct"], 1),
        "pc1_pct": round(s_raw["pc1_pct"], 1),
        "corr_ex_mkt": round(s_ex["mean"], 4),
        "corr_ew": round(s_ew["mean"], 4),
        "boot_ci_95": ci_r,
        "p_val_raw": p_r,
        "p_val_ex": p_e,
    })

df_regime = pd.DataFrame(regime_rows)
df_regime.to_csv(OUT_DATA / "q3_4_regime_compare.csv", index=False, encoding="utf-8-sig")

# Forbes-Rigobon 보정 (원수익률 피어슨 기준, 시장 분산 비 delta 일괄 근사)
def fr_stats(m_hi, m_lo, label, role):
    s_hi = summarize_corr_matrix(sec_vw.loc[m_hi])
    s_lo = summarize_corr_matrix(sec_vw.loc[m_lo])
    v_hi = float(np.var(mkt_ret.loc[m_hi].values, ddof=1))
    v_lo = float(np.var(mkt_ret.loc[m_lo].values, ddof=1))
    delta = (v_hi / v_lo - 1.0) if v_lo > 0 else np.nan
    p_hi = s_hi["pairs"]
    rho_hi = s_hi["mean"]
    rho_lo = s_lo["mean"]

    denom_pair = 1.0 + delta * (1.0 - p_hi ** 2)
    denom_mean = 1.0 + delta * (1.0 - rho_hi ** 2)
    n_bad_pair = int(np.sum(denom_pair <= 0)) if np.isfinite(delta) else len(p_hi)

    fr_pair = float(np.mean(p_hi / np.sqrt(denom_pair))) if (np.isfinite(delta) and n_bad_pair == 0) else np.nan
    fr_mean = float(rho_hi / np.sqrt(denom_mean)) if (np.isfinite(delta) and denom_mean > 0) else np.nan

    flags = []
    if np.isfinite(delta) and delta < 0:
        flags.append("delta<0(단방향 꼬리 분산 축소 주의)")
    if n_bad_pair > 0:
        flags.append(f"분모<=0 쌍 {n_bad_pair}개")
    note = "; ".join(flags) if flags else "정상"

    return {
        "role": role,
        "comparison": label,
        "n_hi": int(m_hi.sum()),
        "n_lo": int(m_lo.sum()),
        "k_eff_hi": s_hi["k_eff"],
        "k_eff_lo": s_lo["k_eff"],
        "var_hi": round(v_hi, 3),
        "var_lo": round(v_lo, 3),
        "delta": round(delta, 4) if np.isfinite(delta) else np.nan,
        "rho_hi_pearson": round(rho_hi, 4),
        "rho_hi_spearman": round(s_hi["sp_mean"], 4),
        "rho_lo_pearson": round(rho_lo, 4),
        "fr_pair_mean": round(fr_pair, 4) if np.isfinite(fr_pair) else np.nan,
        "fr_on_mean": round(fr_mean, 4) if np.isfinite(fr_mean) else np.nan,
        "diff_raw": round(rho_hi - rho_lo, 4),
        "diff_after_fr": round(fr_pair - rho_lo, 4) if np.isfinite(fr_pair) else np.nan,
        "note": note,
    }

fr_rows = [
    fr_stats(mask_shock, mask_norm, "충격 10% vs 보통 90% (|Rm|)", "메인(양방향)"),
    fr_stats(mask_crash10, mask_norm, "급락 10% vs 보통 90% (|Rm|)", "보조(방향분리)"),
    fr_stats(mask_surge10, mask_norm, "급등 10% vs 보통 90% (|Rm|)", "보조(방향분리)"),
    fr_stats(mask_crash10, mask_mid80, "급락 10% vs 중간 80% (q10~q90)", "보조(대조군변경)"),
    fr_stats(mask_surge10, mask_mid80, "급등 10% vs 중간 80% (q10~q90)", "보조(대조군변경)"),
    fr_stats(mask_crash05, mask_mid90, "극단급락 5% vs 중간 90% (q05~q95)", "보조(극단5%)"),
    fr_stats(mask_surge05, mask_mid90, "극단급등 5% vs 중간 90% (q05~q95)", "보조(극단5%)"),
]
df_fr = pd.DataFrame(fr_rows)
df_fr.to_csv(OUT_DATA / "q3_7_forbes_rigobon.csv", index=False, encoding="utf-8-sig")

# 감사 요약 CSV
fr_main = fr_rows[0]
audit_rows = [
    ("전체 *_history.csv 파일 수", len(all_files)),
    ("매핑·끝자리0·ETF제외 후 중복 파일 수(큰 파일 채택)", n_dup_files),
    ("ETF·ETN·스팩 제외 종목 수", n_etf_excl),
    ("추가 점검 키워드 해당 종목 수(미제외)", len(extra_flagged)),
    ("읽기 실패 / 필수 열 누락 / 30일 미만 제외 종목 수", f"{n_read_fail} / {n_col_miss} / {n_short_skip}"),
    ("결측 시가총액 ffill 보완 / 보완 불가 제외 행 수", f"{n_mcap_ffill} / {n_mcap_drop}"),
    ("유효 일별 총 행 수(커버리지 필터 전)", n_raw_rows),
    ("일별 커버리지 필터 전 / 제외 / 후 거래일", f"{n_dates_before} / {n_dates_drop_cov} / {len(valid_dates)}"),
    ("달력 공백(10일 초과) 시장 제외일", ", ".join(d.strftime("%Y-%m-%d") for d in mkt_gap_dates) if len(mkt_gap_dates) else "없음"),
    ("시장 공백 직후 제외 행 수", n_mkt_gap_rows),
    ("개별 장기 공백(10일 초과) 제외 행 수", n_stock_gap_rows),
    ("기업 이벤트 보정 건수(1.4/0.7)", n_split_adj),
    ("일간 ±50% 초과 이상치 제외 행 수", n_extreme_rows),
    ("업종 일별 결측(fillna 0) 셀 수", n_nan_sec_cells),
    ("최종 분석 기간", f"{common_dates[0].strftime('%Y-%m-%d')} ~ {common_dates[-1].strftime('%Y-%m-%d')}"),
    ("최종 유효 거래일 수", len(common_dates)),
    ("최종 분석 업종 수 K / 종목 수(업종>=3)", f"{K}개 업종 / {df_v['code'].nunique()}종목"),
    ("전체 업종 쌍 수 K(K-1)/2", len(df_pairs)),
    ("롤링 최소 유효 업종 수 K_eff (60일 / 20일)", f"{int(df_roll['roll60_k_eff'].min())}/{K} , {int(df_roll['roll20_k_eff'].min())}/{K}"),
    ("국면 임계값 q90(|Rm|) / q70(|Rm|)", f"{q90_abs:.2f}% / {q70_abs:.2f}%"),
    ("국면 임계값 q10 / q90 / q05 / q95 (Rm)", f"{q10_ret:.2f}% / {q90_ret:.2f}% / {q05_ret:.2f}% / {q95_ret:.2f}%"),
    ("전체 기간 원수익률 평균/중앙 상관(피어슨)", f"{full_raw['mean']:.4f} / {full_raw['median']:.4f}"),
    ("전체 기간 원수익률 평균 상관(스피어만)", f"{full_raw['sp_mean']:.4f}"),
    ("전체 기간 원수익률 PC1 설명력", f"{full_raw['pc1_pct']:.1f}%"),
    ("전체 기간 시장차감 평균 상관 / PC1", f"{full_ex['mean']:.4f} / {full_ex['pc1_pct']:.1f}%"),
    ("전체 기간 동일가중(EW) 평균 상관 / PC1", f"{full_ew['mean']:.4f} / {full_ew['pc1_pct']:.1f}%"),
    ("FR 보정 메인(충격10% vs 보통90%)", f"delta={fr_main['delta']:.4f}, {fr_main['rho_hi_pearson']:.4f} -> {fr_main['fr_pair_mean']:.4f} (보통 {fr_main['rho_lo_pearson']:.4f})"),
]
df_audit = pd.DataFrame(audit_rows, columns=["item", "value"])
df_audit.to_csv(OUT_DATA / "q3_data_audit.csv", index=False, encoding="utf-8-sig")

# ==============================================================================
# [6] 정적 PNG 그림 2장 (fig05, fig06) - GitHub report/report.md 삽입용
# ==============================================================================
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.8, 5.2), dpi=160)
fig.patch.set_facecolor("white")

bins = np.linspace(-0.4, 0.9, 36)
ax1.hist(full_raw["pairs"], bins=bins, alpha=0.55, color="#2563eb", edgecolor="white", label=f"원수익률 피어슨 (평균 {full_raw['mean']:.3f})")
ax1.hist(full_raw["pairs_sp"], bins=bins, histtype="step", linewidth=1.9, color="#7c3aed", label=f"원수익률 스피어만 (평균 {full_raw['sp_mean']:.3f})")
ax1.hist(full_ex["pairs"], bins=bins, alpha=0.50, color="#f59e0b", edgecolor="white", label=f"시장 차감 R-Rm (평균 {full_ex['mean']:.3f})")
ax1.axvline(full_raw["mean"], color="#1d4ed8", linestyle="--", linewidth=1.3)
ax1.axvline(full_ex["mean"], color="#b45309", linestyle="--", linewidth=1.3)
ax1.axvline(0, color="#64748b", linewidth=0.9)
ax1.set_title(f"(A) 전체 {len(df_pairs):,}개 업종 쌍 상관계수 분포 (K={K})", fontsize=12, fontweight="bold", pad=10)
ax1.set_xlabel("쌍별 상관계수")
ax1.set_ylabel("업종 쌍 수")
ax1.legend(fontsize=8.5, frameon=True, facecolor="white", edgecolor="#cbd5e1")
ax1.grid(axis="y", linestyle=":", alpha=0.5)

roll_dates = pd.to_datetime(df_roll["date"])
ax2.plot(roll_dates, df_roll["roll60_raw"], color="#1d4ed8", linewidth=2.0, label="원수익률 60일 (피어슨)")
ax2.plot(roll_dates, df_roll["roll20_raw"], color="#60a5fa", linewidth=1.1, alpha=0.9, label="원수익률 20일 (피어슨)")
ax2.plot(roll_dates, df_roll["roll60_raw_sp"], color="#7c3aed", linewidth=1.2, linestyle="--", label="원수익률 60일 (스피어만)")
ax2.plot(roll_dates, df_roll["roll60_ex_mkt"], color="#f59e0b", linewidth=1.7, label="시장 차감 60일 (R-Rm)")
ax2.axvspan(pd.Timestamp("2025-07-02"), pd.Timestamp("2025-07-31"), color="#cbd5e1", alpha=0.55, label="2025-07 결측 구간")
ax2.axhline(0, color="#64748b", linewidth=0.9)
ax2.set_title("(B) 60거래일 · 20거래일 롤링 평균 상관 추이 (시각화 전용)", fontsize=12, fontweight="bold", pad=10)
ax2.set_ylabel("평균 쌍별 상관계수")
ax2.xaxis.set_major_locator(mdates.MonthLocator(interval=4))
ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
ax2.tick_params(axis="x", rotation=25)
ax2.legend(fontsize=8.0, frameon=True, facecolor="white", edgecolor="#cbd5e1", loc="best")
ax2.grid(True, linestyle=":", alpha=0.5)

plt.tight_layout(pad=1.8)
fig.savefig(OUT_FIG / "fig05_q3_corr_dist_and_rolling.png", bbox_inches="tight")
plt.close(fig)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.0, 5.5), dpi=160)
fig.patch.set_facecolor("white")

labels_short = [
    f"보통 날\n(90%, n={regime_rows[0]['n_days']})",
    f"유사변동\n(q70-90, n={regime_rows[1]['n_days']})",
    f"충격일\n(10%, n={regime_rows[2]['n_days']})",
    f"급락\n(하10%, n={regime_rows[3]['n_days']})",
    f"급등\n(상10%, n={regime_rows[4]['n_days']})",
    f"극단급락\n(하5%, n={regime_rows[5]['n_days']})",
    f"극단급등\n(상5%, n={regime_rows[6]['n_days']})",
]
x = np.arange(len(labels_short))
w = 0.26
b1 = ax1.bar(x - w, df_regime["corr_raw"], width=w, color="#2563eb", label="원수익률 피어슨")
b2 = ax1.bar(x, df_regime["corr_raw_sp"], width=w, color="#7c3aed", label="원수익률 스피어만")
b3 = ax1.bar(x + w, df_regime["corr_ex_mkt"], width=w, color="#f59e0b", label="시장 차감 R-Rm")
for bar in b1:
    h = bar.get_height()
    ax1.text(bar.get_x() + bar.get_width() / 2, h + 0.012, f"{h:.2f}", ha="center", va="bottom", fontsize=7.4, color="#1e3a8a", fontweight="bold")

# FR 보정 다이아몬드 표시 (delta >= 0 인 경우에만, 기준 대조군 보통 90%)
fr_label_used = False
for bar_idx, row_fr in [(2, fr_rows[0]), (3, fr_rows[1]), (4, fr_rows[2])]:
    val_fr = row_fr["fr_pair_mean"]
    if pd.notna(row_fr["delta"]) and row_fr["delta"] >= 0 and pd.notna(val_fr):
        ax1.scatter(
            x[bar_idx] - w, val_fr, marker="D", s=46,
            color="#dc2626", edgecolor="white", linewidth=0.9, zorder=5,
            label="FR 보정 ρ* (vs 보통90%, δ≥0)" if not fr_label_used else None,
        )
        fr_label_used = True
        ax1.annotate(
            f"*{val_fr:.2f}", (x[bar_idx] - w, val_fr),
            textcoords="offset points", xytext=(0, -13), ha="center",
            fontsize=6.9, fontweight="bold", color="#7f1d1d",
            bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="#fca5a5", alpha=0.9),
        )

ax1.axhline(0, color="#475569", linewidth=0.9)
ax1.set_xticks(x)
ax1.set_xticklabels(labels_short, fontsize=8.2)
ax1.set_ylabel("평균 쌍별 상관계수")
ax1.set_title("(A) 시장 국면별 업종 평균 상관 & FR 보정(ρ*)", fontsize=12, fontweight="bold", pad=10)
ax1.legend(fontsize=7.9, frameon=True, facecolor="white", edgecolor="#cbd5e1", loc="upper left")
ax1.grid(axis="y", linestyle=":", alpha=0.5)
ymax = max(0.75, float(df_regime[["corr_raw", "corr_raw_sp"]].max().max()) + 0.12)
ymin = min(-0.08, float(df_regime["corr_ex_mkt"].min()) - 0.05)
ax1.set_ylim(ymin, ymax)

ax2.hist(b_shock_raw, bins=28, alpha=0.55, color="#94a3b8", edgecolor="white", label=f"보통일 무작위 {n_shock}일 (1,000회)")
obs_shock = regime_rows[2]["corr_raw"]
obs_crash = regime_rows[3]["corr_raw"]
obs_surge = regime_rows[4]["corr_raw"]
ci_lo, ci_hi = np.percentile(b_shock_raw, [2.5, 97.5])
ax2.axvspan(ci_lo, ci_hi, color="#cbd5e1", alpha=0.35, label=f"95% 구간 [{ci_lo:.3f}, {ci_hi:.3f}]")
ax2.axvline(obs_shock, color="#dc2626", linewidth=2.2, label=f"충격일 10% (n={n_shock}): {obs_shock:.3f} (p={fmt_p(regime_rows[2]['p_val_raw'])})")
ax2.axvline(obs_crash, color="#7c3aed", linewidth=2.0, linestyle="--", label=f"급락일 10% (n={n_crash}): {obs_crash:.3f} (별도 p={fmt_p(regime_rows[3]['p_val_raw'])})")
ax2.axvline(obs_surge, color="#059669", linewidth=2.0, linestyle=":", label=f"급등일 10% (n={n_surge}): {obs_surge:.3f} (별도 p={fmt_p(regime_rows[4]['p_val_raw'])})")
ax2.set_title("(B) 보통일 부트스트랩 대비 실제 충격일 (원수익률)", fontsize=12, fontweight="bold", pad=10)
ax2.set_xlabel("평균 쌍별 상관계수")
ax2.set_ylabel("시뮬레이션 빈도 (회)")
ax2.legend(fontsize=7.9, frameon=True, facecolor="white", edgecolor="#cbd5e1", loc="best")
ax2.grid(axis="y", linestyle=":", alpha=0.5)

plt.tight_layout(pad=1.8)
fig.savefig(OUT_FIG / "fig06_q3_regime_and_boot.png", bbox_inches="tight")
plt.close(fig)

# ==============================================================================
# [7] 터미널 감사 출력
# ==============================================================================
print("\n" + "=" * 98)
print("[달력 공백 5일 이상 구간 점검 (유효 거래일 기준)]")
for d0, d1, gap in gaps_5p:
    flag = "  <-- [제외됨: 10일 초과]" if gap > MAX_GAP_DAYS else ""
    print(f"  {d0} -> {d1} ({gap}일){flag}")
if not gaps_5p:
    print("  (없음)")

print("\n[추가 키워드(리츠|인버스|레버리지|선물|채권|합성|우$) 해당 종목 점검 - 미제외]")
print(f"  총 {len(extra_flagged)}개:", extra_flagged[:20])

print("\n" + "=" * 98)
print("[공통 질문 3 감사 요약]")
print(df_audit.to_string(index=False))

print("\n[비겹침 연도-분기별 상관 요약 (q3_3_quarter_corr.csv)]")
print(df_qtr.to_string(index=False))

print("\n[시장 국면별 상관 비교 (q3_4_regime_compare.csv)]")
show_cols = ["regime", "n_days", "k_eff", "mkt_ret_mean", "mkt_abs_mean", "corr_raw", "corr_raw_sp", "corr_ex_mkt", "corr_ew", "pc1_pct", "boot_ci_95", "p_val_raw", "p_val_ex"]
print(df_regime[show_cols].to_string(index=False))

print("\n[6번 비교용: Forbes-Rigobon 변동성 보정 결과 (q3_7_forbes_rigobon.csv)]")
fr_cols = ["role", "comparison", "n_hi", "n_lo", "var_hi", "var_lo", "delta", "rho_hi_pearson", "rho_lo_pearson", "fr_pair_mean", "fr_on_mean", "diff_raw", "diff_after_fr", "note"]
print(df_fr[fr_cols].to_string(index=False))

print("\n[7번 민감도용: 60거래일 -> 20거래일 롤링 비교 (q3_6_rolling_sensitivity.csv)]")
print(df_roll_sens.to_string(index=False))

print("\n[전체 기간 원수익률 상관 TOP 10 / BOTTOM 10]")
print("--- TOP 10 ---")
print(df_pairs.head(10).to_string(index=False))
print("--- BOTTOM 10 ---")
print(df_pairs.tail(10).to_string(index=False))

print(f"\n[관심 업종({TARGET_SECTOR}) 동조 TOP 5 / LOW 5]")
df_tgt = df_pairs[(df_pairs["sector_a"] == TARGET_SECTOR) | (df_pairs["sector_b"] == TARGET_SECTOR)].copy()
df_tgt["partner"] = np.where(df_tgt["sector_a"] == TARGET_SECTOR, df_tgt["sector_b"], df_tgt["sector_a"])
t_cols = ["partner", "corr_raw_pearson", "corr_raw_spearman", "corr_ex_mkt", "corr_ew"]
print("--- TOP 5 ---")
print(df_tgt[t_cols].head(5).to_string(index=False))
print("--- LOW 5 ---")
print(df_tgt[t_cols].tail(5).to_string(index=False))

print("\n[저장 완료]")
for fpath in [
    OUT_DATA / "q3_data_audit.csv",
    OUT_DATA / "q3_0_daily.csv.gz",
    OUT_DATA / "q3_1_sector_daily.csv",
    OUT_DATA / "q3_2_corr_pairs.csv",
    OUT_DATA / "q3_3_rolling_corr.csv",
    OUT_DATA / "q3_3_quarter_corr.csv",
    OUT_DATA / "q3_4_regime_compare.csv",
    OUT_DATA / "q3_5_boot_dist.csv",
    OUT_DATA / "q3_6_rolling_sensitivity.csv",
    OUT_DATA / "q3_7_forbes_rigobon.csv",
    OUT_FIG / "fig05_q3_corr_dist_and_rolling.png",
    OUT_FIG / "fig06_q3_regime_and_boot.png",
]:
    print(f"- {fpath.name}: {fpath.stat().st_size / 1024:.1f} KB")
