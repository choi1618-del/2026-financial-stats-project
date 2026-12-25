import os
import re
import glob
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

START_DATE = "2024-04-15"
END_DATE = "2026-09-02"
RAW_DATA_DIR = Path(os.getenv("RAW_DATA_DIR", "/home/s202420495/stock_csv_results"))
DATA_DIR = Path("data/processed")
FIG_DIR = Path("figures")
for d in (DATA_DIR, FIG_DIR):
    d.mkdir(parents=True, exist_ok=True)

MAP_PATH = DATA_DIR / "sector_map.csv"
STMT_PATH = DATA_DIR / "fin_stmt_panel.csv.gz"
EV_PATH = DATA_DIR / "fin_earnings_dates.csv"
GA_CODES = {"211050", "244920"}
ETF_ETN_SPAC_PAT = re.compile(r"(스팩|SPAC|ETF|ETN)", re.IGNORECASE)

def norm_date(s):
    return pd.to_datetime(
        s.astype(str).str.replace(".", "-", regex=False).str.strip(),
        errors="coerce"
    ).dt.strftime("%Y-%m-%d")

preferred_fonts = [
    "NanumGothic", "NanumBarunGothic", "Noto Sans CJK KR",
    "Noto Sans KR", "Malgun Gothic", "AppleGothic", "UnDotum",
]
installed_fonts = {f.name for f in fm.fontManager.ttflist}
chosen_font = next((f for f in preferred_fonts if f in installed_fonts), None)
if chosen_font is None:
    kr_cands = sorted(
        n for n in installed_fonts
        if any(k in n for k in ("Nanum", "Noto Sans CJK", "Noto Sans KR", "Malgun", "AppleGothic", "UnDotum"))
    )
    chosen_font = kr_cands[0] if kr_cands else None
if chosen_font:
    plt.rcParams["font.family"] = chosen_font
plt.rcParams["axes.unicode_minus"] = False

df_map = pd.read_csv(MAP_PATH, dtype={"종목코드": str})
df_map = df_map[df_map["업종명"] != "업종별"].copy()
df_map["종목코드"] = df_map["종목코드"].str.strip().str.zfill(6)
df_map["종목명"] = df_map["종목명"].astype(str).str.strip()

is_common = df_map["종목코드"].str.match(r"^\d{5}0$")
is_fund = df_map["종목명"].str.contains(ETF_ETN_SPAC_PAT, na=False)
df_map_valid = df_map[is_common & (~is_fund)].copy()

code_to_sector = dict(zip(df_map_valid["종목코드"], df_map_valid["업종명"]))
non_life_codes = set(df_map_valid.loc[df_map_valid["업종명"] == "손해보험", "종목코드"].tolist())

all_files = glob.glob(str(RAW_DATA_DIR / "*_history.csv"))
code_files = {}
for f in all_files:
    m = re.search(r"(\d{6})_history\.csv$", os.path.basename(f))
    if m and m.group(1) in code_to_sector:
        code_files.setdefault(m.group(1), []).append(f)

print(f"[글꼴] {chosen_font or 'DejaVu Sans'} | 매핑 보통주 파일 수: {len(code_files)}개 | 손해보험: {len(non_life_codes)}개")
print("[1/3] 전 종목 시총가중 시장수익률 산출 중...")

records = []
read_fail = 0
dup_file_cnt = 0
for code, flist in sorted(code_files.items()):
    if len(flist) > 1:
        dup_file_cnt += len(flist) - 1
    dfs = []
    for f in flist:
        try:
            dfs.append(pd.read_csv(f, low_memory=False))
        except Exception:
            read_fail += 1
            continue
    if not dfs:
        continue

    df = pd.concat(dfs, ignore_index=True)
    df.columns = [c.replace("\ufeff", "").strip() for c in df.columns]
    pcol = "현재가(종가)" if "현재가(종가)" in df.columns else "종가"
    if "날짜" not in df.columns or pcol not in df.columns:
        continue

    df["date"] = pd.to_datetime(df["날짜"].astype(str).str.replace(".", "-", regex=False), errors="coerce")
    df = df.dropna(subset=["date"])
    df = df[(df["date"] >= START_DATE) & (df["date"] <= END_DATE)].copy()
    if df.empty:
        continue

    df["non_na"] = df.notna().sum(axis=1)
    df = df.sort_values(["date", "non_na"]).drop_duplicates(subset=["date"], keep="last").sort_values("date")

    keep_cols = ["date", pcol, "시가총액"]
    if "거래량" in df.columns:
        keep_cols.append("거래량")
    sub = df[keep_cols].copy().rename(columns={pcol: "close", "시가총액": "mktcap", "거래량": "vol"})

    for c in [col for col in sub.columns if col != "date"]:
        if sub[c].dtype == object:
            sub[c] = pd.to_numeric(sub[c].astype(str).str.replace(",", ""), errors="coerce")

    sub = sub.dropna(subset=["close"]).query("close > 0").sort_values("date")
    if len(sub) < 30:
        continue

    sub["code"] = code
    records.append(sub)

df_all = pd.concat(records, ignore_index=True).sort_values(["code", "date"]).reset_index(drop=True)
cov = df_all.groupby("date")["code"].nunique()
valid_dates = cov[cov >= cov.median() * 0.7].index
dropped_cov_dates = int((cov < cov.median() * 0.7).sum())
df_all = df_all[df_all["date"].isin(valid_dates)].copy().sort_values(["code", "date"]).reset_index(drop=True)

df_all["gap_days"] = df_all.groupby("code")["date"].diff().dt.days
df_all["p_ratio"] = df_all.groupby("code")["close"].pct_change() + 1.0
if "mktcap" in df_all.columns:
    df_all["shares"] = df_all["mktcap"] / df_all["close"]
    df_all["s_ratio"] = df_all.groupby("code")["shares"].pct_change() + 1.0
    is_event = ((df_all["p_ratio"] > 1.4) & (df_all["s_ratio"] < 0.7)) | ((df_all["p_ratio"] < 0.7) & (df_all["s_ratio"] > 1.4))
    df_all["ret"] = np.where(is_event, df_all["p_ratio"] * df_all["s_ratio"] - 1.0, df_all["p_ratio"] - 1.0)
else:
    is_event = pd.Series(False, index=df_all.index)
    df_all["ret"] = df_all["p_ratio"] - 1.0

n_corp_events = int(is_event.sum())
n_gap_rows = int((df_all["gap_days"] > 10).sum())
n_outlier_rows = int((df_all["ret"].abs() > 0.50).sum())

df_all.loc[df_all["gap_days"] > 10, "ret"] = np.nan
df_all.loc[df_all["ret"].abs() > 0.50, "ret"] = np.nan

df_all["w_prev"] = df_all.groupby("code")["mktcap"].shift(1)
df_all.loc[df_all["gap_days"] > 10, "w_prev"] = np.nan

valid_w = df_all.dropna(subset=["w_prev", "ret"]).copy()
valid_w["wy"] = valid_w["ret"] * valid_w["w_prev"]
mkt_vw = valid_w.groupby("date")[["wy", "w_prev"]].sum()
mkt_vw_map = (mkt_vw["wy"] / mkt_vw["w_prev"]).to_dict()

n_mkt_stocks = int(valid_w["code"].nunique())
n_mkt_days = int(len(mkt_vw_map))

df_all["mkt_ret_vw"] = df_all["date"].map(mkt_vw_map)
df_all["ar_mkt"] = (df_all["ret"] - df_all["mkt_ret_vw"]) * 100.0
df_all["raw_ret_pct"] = df_all["ret"] * 100.0
df_all["date_str"] = df_all["date"].dt.strftime("%Y-%m-%d")

price_dict = {}
for c, grp in df_all[df_all["code"].isin(non_life_codes)].groupby("code"):
    g = grp.sort_values("date").reset_index(drop=True).copy()
    if "vol" in g.columns:
        v_pos = g["vol"].where(g["vol"] > 0, np.nan)
        v_ma20 = v_pos.shift(1).rolling(20, min_periods=10).mean()
        g["vol_ratio20"] = np.where((v_ma20.notna()) & (v_ma20 > 0), g["vol"] / v_ma20, np.nan)
    else:
        g["vol_ratio20"] = np.nan
    price_dict[c] = g

print(f"[2/3] 시장수익률 산출 완료: 유효 종목 {n_mkt_stocks}개, 유효 거래일 {n_mkt_days}일 (공백제거 {n_gap_rows}행, ±50% 이상치 {n_outlier_rows}행)")

df_stmt = pd.read_csv(STMT_PATH, dtype={"code": str})
df_stmt["code"] = df_stmt["code"].str.strip().str.zfill(6)
df_stmt["date"] = norm_date(df_stmt["date"])
df_stmt["period"] = df_stmt["period"].astype(str).str.strip()

n_est_after = int(((df_stmt["date"] >= "2025-08-01") & (df_stmt["is_est"] == 1)).sum())
if n_est_after == 0:
    raise ValueError("2025-08-01 이후 is_est=1 행이 0건입니다. 복원 패널을 확인하세요.")

q_stmt = df_stmt[df_stmt["freq"] == "Q"].copy()

df_events = pd.read_csv(EV_PATH, dtype={"종목코드": str})
df_events["종목코드"] = df_events["종목코드"].str.strip().str.zfill(6)
date_col = "변경일" if "변경일" in df_events.columns else "실적발표일(표변경일)"
df_events["발표일_표준"] = norm_date(df_events[date_col])
if "직전거래일" in df_events.columns:
    df_events["직전거래일"] = norm_date(df_events["직전거래일"])

def extract_q_tags(row):
    parts = []
    for col in ("추정→확정결산기", "신규확정결산기"):
        if col in row and pd.notna(row[col]):
            parts.append(str(row[col]))
    joined = ", ".join(parts)
    return sorted(set(re.findall(r"Q:(\d{4}\.\d{2})", joined)))

df_events["q_tags"] = df_events.apply(extract_q_tags, axis=1)
df_events["has_q"] = df_events["q_tags"].apply(lambda x: len(x) > 0)
real_q_events = df_events[df_events["has_q"]].copy().reset_index(drop=True)

event_records = []
excl = {
    "no_price_date": 0,
    "window_short": 0,
    "no_act_row": 0,
    "no_est_prev": 0,
    "op_nan_or_zero": 0,
    "gap_or_nan_in_window": 0,
}
excl_details = []
multi_q_days = 0
lag_all_rows = []
lag_matched_rows = []

def collect_lag(p_sub, idx0, tag_group, meta):
    for k in range(-40, 11):
        j = idx0 + k
        if 0 <= j < len(p_sub):
            ar_v = p_sub.loc[j, "ar_mkt"]
            vr_v = p_sub.loc[j, "vol_ratio20"]
            lag_row = {
                "group": tag_group,
                "k": k,
                "code": meta[0],
                "date": meta[1],
                "abs_ar": abs(float(ar_v)) if pd.notna(ar_v) else np.nan,
                "vol_ratio20": float(vr_v) if pd.notna(vr_v) else np.nan,
            }
            if tag_group == "ALL_Q_TSTAR":
                lag_all_rows.append(lag_row)
            else:
                lag_matched_rows.append(lag_row)

def build_car(p_sub, idx0, col):
    car_map = {-1: 0.0}
    cum_post = 0.0
    for k in range(0, 11):
        cum_post += float(p_sub.loc[idx0 + k, col])
        car_map[k] = cum_post
    cum_pre = 0.0
    for k in range(-2, -11, -1):
        cum_pre -= float(p_sub.loc[idx0 + k + 1, col])
        car_map[k] = cum_pre
    return car_map

def build_car_allow_nan(p_sub, idx0, col):
    car_map = {-1: 0.0}
    cum_post = 0.0
    for k in range(0, 11):
        v = p_sub.loc[idx0 + k, col]
        cum_post += float(v) if pd.notna(v) else 0.0
        car_map[k] = cum_post
    cum_pre = 0.0
    for k in range(-2, -11, -1):
        v = p_sub.loc[idx0 + k + 1, col]
        cum_pre -= float(v) if pd.notna(v) else 0.0
        car_map[k] = cum_pre
    return car_map

gap_kept_records = []

for _, ev in real_q_events.iterrows():
    c = ev["종목코드"]
    nm = ev["종목명"]
    chg_dt = ev["발표일_표준"]
    q_tags = ev["q_tags"]
    if len(q_tags) > 1:
        multi_q_days += 1
    target_p = q_tags[-1]
    ev_type = ev["유형"] if "유형" in ev else ""

    if c not in price_dict:
        excl["no_price_date"] += 1
        excl_details.append((nm, chg_dt, target_p, "no_price_date"))
        continue

    p_sub = price_dict[c]
    idx_list = p_sub.index[p_sub["date_str"] == chg_dt].tolist()
    if not idx_list:
        excl["no_price_date"] += 1
        excl_details.append((nm, chg_dt, target_p, "no_price_date"))
        continue
    idx0 = idx_list[0]

    collect_lag(p_sub, idx0, "ALL_Q_TSTAR", (c, chg_dt))

    if idx0 < 10 or idx0 + 10 >= len(p_sub):
        excl["window_short"] += 1
        excl_details.append((nm, chg_dt, target_p, "window_short"))
        continue

    prev_dt = ev["직전거래일"] if ("직전거래일" in ev and pd.notna(ev["직전거래일"])) else p_sub.loc[idx0 - 1, "date_str"]

    act_row = q_stmt[(q_stmt["code"] == c) & (q_stmt["date"] == chg_dt) & (q_stmt["period"] == target_p) & (q_stmt["is_est"] == 0)]
    if act_row.empty:
        excl["no_act_row"] += 1
        excl_details.append((nm, chg_dt, target_p, "no_act_row"))
        continue

    est_prev = q_stmt[(q_stmt["code"] == c) & (q_stmt["date"] == prev_dt) & (q_stmt["period"] == target_p) & (q_stmt["is_est"] == 1)]
    if est_prev.empty:
        excl["no_est_prev"] += 1
        excl_details.append((nm, chg_dt, target_p, "no_est_prev"))
        continue

    act_op = act_row["영업이익"].iloc[0]
    est_op = est_prev["영업이익"].iloc[0]
    if pd.isna(act_op) or pd.isna(est_op) or abs(est_op) == 0:
        excl["op_nan_or_zero"] += 1
        excl_details.append((nm, chg_dt, target_p, "op_nan_or_zero"))
        continue

    surp_pct = ((float(act_op) - float(est_op)) / abs(float(est_op))) * 100.0
    if act_op > est_op:
        grp = "Beat"
    elif act_op < est_op:
        grp = "Miss"
    else:
        grp = "Inline"

    win_ar = p_sub.loc[idx0 - 9 : idx0 + 10, "ar_mkt"]
    has_bad = bool(win_ar.isna().any())

    if has_bad:
        bad_dates = p_sub.loc[idx0 - 9 : idx0 + 10].loc[win_ar.isna(), "date_str"].tolist()
        excl["gap_or_nan_in_window"] += 1
        excl_details.append((nm, chg_dt, target_p, f"gap_or_nan:{','.join(bad_dates)}"))
        car_map_nan = build_car_allow_nan(p_sub, idx0, "ar_mkt")
        rec_nan = {"구분": grp, "유형": "GA" if c in GA_CODES else "원수·재보험", "서프라이즈율(%)": surp_pct}
        for k in range(-10, 11):
            rec_nan[f"t{k:+d}"] = round(car_map_nan[k], 3)
        gap_kept_records.append(rec_nan)
        continue

    car_map = build_car(p_sub, idx0, "ar_mkt")
    raw_map = build_car(p_sub, idx0, "raw_ret_pct")
    collect_lag(p_sub, idx0, "MATCHED_CLEAN", (c, chg_dt))

    rec = {
        "종목코드": c,
        "종목명": nm,
        "업종유형": "GA(대리점)" if c in GA_CODES else "원수·재보험",
        "이벤트유형": ev_type,
        "결산분기": target_p,
        "동일일_Q개수": len(q_tags),
        "발표일": chg_dt,
        "직전거래일": prev_dt,
        "추정영업이익": round(float(est_op), 1),
        "확정영업이익": round(float(act_op), 1),
        "서프라이즈율(%)": round(surp_pct, 2),
        "구분": grp,
        "abs_surp_ge5": bool(abs(surp_pct) >= 5.0),
    }
    for k in range(-10, 11):
        rec[f"t{k:+d}"] = round(car_map[k], 3)
    for k in range(-10, 11):
        rec[f"raw_t{k:+d}"] = round(raw_map[k], 3)
    event_records.append(rec)

df_q2 = pd.DataFrame(event_records).sort_values(["발표일", "종목코드"]).reset_index(drop=True)
df_q2_gap_all = pd.concat(
    [df_q2[["구분", "서프라이즈율(%)"] + [f"t{k:+d}" for k in range(-10, 11)]], pd.DataFrame(gap_kept_records)],
    ignore_index=True
) if gap_kept_records else df_q2.copy()

if df_q2.empty:
    raise RuntimeError(f"유효 이벤트 0건! 제외 상세: {excl_details[:10]}")

ks = list(range(-10, 11))
beat_df = df_q2[df_q2["구분"] == "Beat"]
miss_df = df_q2[df_q2["구분"] == "Miss"]
inline_df = df_q2[df_q2["구분"] == "Inline"]

def summarize_curves(df_in, prefix=""):
    rows = []
    for k in ks:
        col = f"{prefix}t{k:+d}"
        for gname in ("Beat", "Miss", "Inline"):
            sub = df_in.loc[df_in["구분"] == gname, col].dropna()
            if len(sub) == 0:
                continue
            rows.append({
                "구분": gname,
                "k": k,
                "시점": f"t{k:+d}",
                "n": int(len(sub)),
                "mean": round(float(sub.mean()), 3),
                "median": round(float(sub.median()), 3),
                "se": round(float(sub.std(ddof=1) / np.sqrt(len(sub))), 3) if len(sub) >= 2 else 0.0,
            })
    return pd.DataFrame(rows)

df_curves = summarize_curves(df_q2, "")

def build_speed_table(df_in, prefix=""):
    out = []
    b_df = df_in[df_in["구분"] == "Beat"]
    m_df = df_in[df_in["구분"] == "Miss"]
    for k in [0, 1, 2, 3, 4, 5, 7, 10]:
        col = f"{prefix}t{k:+d}"
        bv = b_df[col].dropna()
        mv = m_df[col].dropna()
        gap_mean = float(bv.mean() - mv.mean()) if (len(bv) and len(mv)) else np.nan
        gap_med = float(bv.median() - mv.median()) if (len(bv) and len(mv)) else np.nan
        if len(bv) >= 2 and len(mv) >= 2:
            t_stat, t_p = stats.ttest_ind(bv, mv, equal_var=False)
            _, u_p = stats.mannwhitneyu(bv, mv, alternative="two-sided")
            _, b_p0 = stats.ttest_1samp(bv, 0.0)
            _, m_p0 = stats.ttest_1samp(mv, 0.0)
        else:
            t_stat = t_p = u_p = b_p0 = m_p0 = np.nan
        out.append({
            "시점": f"t{k:+d}",
            "Beat_n": int(len(bv)),
            "Beat_평균(%)": round(float(bv.mean()), 2) if len(bv) else np.nan,
            "Beat_중앙값(%)": round(float(bv.median()), 2) if len(bv) else np.nan,
            "Beat_p0": round(float(b_p0), 4) if pd.notna(b_p0) else np.nan,
            "Miss_n": int(len(mv)),
            "Miss_평균(%)": round(float(mv.mean()), 2) if len(mv) else np.nan,
            "Miss_중앙값(%)": round(float(mv.median()), 2) if len(mv) else np.nan,
            "Miss_p0": round(float(m_p0), 4) if pd.notna(m_p0) else np.nan,
            "평균격차(%p)": round(gap_mean, 2) if pd.notna(gap_mean) else np.nan,
            "중앙값격차(%p)": round(gap_med, 2) if pd.notna(gap_med) else np.nan,
            "Welch_t": round(float(t_stat), 3) if pd.notna(t_stat) else np.nan,
            "t_pvalue": round(float(t_p), 4) if pd.notna(t_p) else np.nan,
            "MWU_pvalue": round(float(u_p), 4) if pd.notna(u_p) else np.nan,
        })
    return pd.DataFrame(out)

df_speed = build_speed_table(df_q2, "")

sens_cases = [
    ("1_기본(시장조정CAR·전체)", df_q2, ""),
    ("2_원수재보험만(GA제외)", df_q2[df_q2["업종유형"] == "원수·재보험"], ""),
    ("3_서프라이즈5%이상만", df_q2[df_q2["abs_surp_ge5"]], ""),
    ("4_시장미조정(RawCR)", df_q2, "raw_"),
]
if gap_kept_records:
    sens_cases.append(("5_공백창포함(참고·NaN0대체)", df_q2_gap_all, ""))

sens_rows = []
for sname, sdf, pref in sens_cases:
    st = build_speed_table(sdf, pref)
    for pt in ("t+0", "t+1", "t+3", "t+5", "t+10"):
        r = st[st["시점"] == pt].iloc[0]
        sens_rows.append({
            "민감도구분": sname,
            "시점": pt,
            "Beat_n": r["Beat_n"],
            "Miss_n": r["Miss_n"],
            "Beat_평균(%)": r["Beat_평균(%)"],
            "Miss_평균(%)": r["Miss_평균(%)"],
            "평균격차(%p)": r["평균격차(%p)"],
            "중앙값격차(%p)": r["중앙값격차(%p)"],
            "t_pvalue": r["t_pvalue"],
            "MWU_pvalue": r["MWU_pvalue"],
        })
df_sens = pd.DataFrame(sens_rows)

df_lag_raw = pd.DataFrame(lag_all_rows + lag_matched_rows)
lag_summary = (
    df_lag_raw.groupby(["group", "k"], as_index=False)
    .agg(
        n_ar=("abs_ar", "count"),
        abs_ar_mean=("abs_ar", "mean"),
        abs_ar_med=("abs_ar", "median"),
        n_vol=("vol_ratio20", "count"),
        vol_ratio_mean=("vol_ratio20", "mean"),
        vol_ratio_med=("vol_ratio20", "median"),
    )
)
for col in ("abs_ar_mean", "abs_ar_med", "vol_ratio_mean", "vol_ratio_med"):
    lag_summary[col] = lag_summary[col].round(3)

lag_all = lag_summary[lag_summary["group"] == "ALL_Q_TSTAR"].sort_values("k")
peak_vol_k = int(lag_all.loc[lag_all["vol_ratio_mean"].idxmax(), "k"]) if not lag_all.empty else 0
peak_vol_v = float(lag_all["vol_ratio_mean"].max()) if not lag_all.empty else np.nan
peak_ar_k = int(lag_all.loc[lag_all["abs_ar_mean"].idxmax(), "k"]) if not lag_all.empty else 0
peak_ar_v = float(lag_all["abs_ar_mean"].max()) if not lag_all.empty else np.nan
k0_vol_v = float(lag_all.loc[lag_all["k"] == 0, "vol_ratio_mean"].iloc[0]) if (lag_all["k"] == 0).any() else np.nan
k0_ar_v = float(lag_all.loc[lag_all["k"] == 0, "abs_ar_mean"].iloc[0]) if (lag_all["k"] == 0).any() else np.nan

audit_items = [
    ("start_date", START_DATE),
    ("end_date", END_DATE),
    ("raw_data_dir", str(RAW_DATA_DIR)),
    ("is_est_1_after_20250801", n_est_after),
    ("mapped_common_stock_files", len(code_files)),
    ("dup_files_merged", dup_file_cnt),
    ("read_fail_files", read_fail),
    ("dropped_low_cov_dates", dropped_cov_dates),
    ("n_mkt_stocks_used", n_mkt_stocks),
    ("n_mkt_trade_days", n_mkt_days),
    ("corp_events_14_07", n_corp_events),
    ("gap_days_gt10_rows_nan", n_gap_rows),
    ("outlier_ret_gt50pct_nan", n_outlier_rows),
    ("total_t_star_events", len(df_events)),
    ("q_included_t_star_events", len(real_q_events)),
    ("multi_q_same_day_events", multi_q_days),
    ("excl_no_price_date", excl["no_price_date"]),
    ("excl_window_short", excl["window_short"]),
    ("excl_no_act_row", excl["no_act_row"]),
    ("excl_no_est_prev", excl["no_est_prev"]),
    ("excl_op_nan_or_zero", excl["op_nan_or_zero"]),
    ("excl_gap_or_nan_in_window", excl["gap_or_nan_in_window"]),
    ("valid_clean_events", len(df_q2)),
    ("beat_count", len(beat_df)),
    ("miss_count", len(miss_df)),
    ("inline_count", len(inline_df)),
    ("lag_peak_vol_k_all_q", peak_vol_k),
    ("lag_peak_vol_ratio_mean", round(peak_vol_v, 3)),
    ("lag_k0_vol_ratio_mean", round(k0_vol_v, 3)),
    ("lag_peak_abs_ar_k_all_q", peak_ar_k),
    ("lag_peak_abs_ar_mean_pct", round(peak_ar_v, 3)),
    ("lag_k0_abs_ar_mean_pct", round(k0_ar_v, 3)),
]
df_audit = pd.DataFrame(audit_items, columns=["item", "value"])

df_audit.to_csv(DATA_DIR / "fin_q2_data_audit.csv", index=False, encoding="utf-8-sig")
df_q2.to_csv(DATA_DIR / "fin_q2_events.csv", index=False, encoding="utf-8-sig")
df_curves.to_csv(DATA_DIR / "fin_q2_curves.csv", index=False, encoding="utf-8-sig")
df_speed.to_csv(DATA_DIR / "fin_q2_speed.csv", index=False, encoding="utf-8-sig")
df_sens.to_csv(DATA_DIR / "fin_q2_sensitivity.csv", index=False, encoding="utf-8-sig")
lag_summary.to_csv(DATA_DIR / "fin_q2_lag_diag.csv", index=False, encoding="utf-8-sig")

print("[3/3] 보고서용 그림 3장(fig12~14) 생성 중...")

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.4), sharey=False)
g_style = {
    "Beat": ("#dc2626", "o", f"Beat (실적 > 추정치, n={len(beat_df)})"),
    "Miss": ("#2563eb", "s", f"Miss (실적 < 추정치, n={len(miss_df)})"),
}
if len(inline_df) >= 2:
    g_style["Inline"] = ("#64748b", "^", f"Inline (실적 = 추정치, n={len(inline_df)})")

for g, (col, mk, lbl) in g_style.items():
    sc = df_curves[df_curves["구분"] == g].sort_values("k")
    if sc.empty:
        continue
    ax1.plot(sc["k"], sc["mean"], color=col, marker=mk, lw=2.2, ms=5, label=lbl)
    ax1.fill_between(sc["k"], sc["mean"] - sc["se"], sc["mean"] + sc["se"], color=col, alpha=0.14)
    ax2.plot(sc["k"], sc["median"], color=col, marker=mk, lw=2.2, ms=5, label=lbl)

for ax, title in ((ax1, "(A) 그룹 평균 CAR (±1 SE 음영)"), (ax2, "(B) 그룹 중앙값 CAR")):
    ax.axvline(0, color="#0f172a", lw=1.2, ls="--")
    ax.axhline(0, color="#94a3b8", lw=0.9)
    ax.set_xticks(range(-10, 11, 2))
    ax.set_xlabel("발표일(t=0) 대비 경과 거래일 (t-1 = 0% 기준)")
    ax.set_ylabel("누적 초과수익률 CAR (%)")
    ax.set_title(title, fontsize=11.5, fontweight="bold")
    ax.grid(True, ls=":", alpha=0.55)
    ax.legend(fontsize=8.8, loc="best")

fig.suptitle(
    f"그림 12. 손해보험 분기 실적 발표 전후(t-10~t+10) 시장조정 CAR 궤적 (유효 {len(df_q2)}건, 공백창 제외)",
    fontsize=12.8, fontweight="bold"
)
fig.text(
    0.5, 0.01,
    f"기준: R_m = 보통주 {n_mkt_stocks}종목 시총가중 시장수익률 | (E) 복원 fin_stmt_panel.csv.gz | 2024-04-15 ~ 2026-09-02",
    ha="center", fontsize=8, color="#64748b"
)
fig.tight_layout(rect=[0, 0.03, 1, 0.93])
fig.savefig(FIG_DIR / "fig12_fin_q2_car_curve.png", dpi=200)
plt.close(fig)

fig, ax = plt.subplots(figsize=(9.8, 5.5))
x = np.arange(len(df_speed))
w = 0.34
ax.bar(x - w/2, df_speed["Beat_평균(%)"], width=w, color="#dc2626", alpha=0.88, edgecolor="#0f172a", lw=0.6, label=f"Beat 평균 CAR (n={len(beat_df)})")
ax.bar(x + w/2, df_speed["Miss_평균(%)"], width=w, color="#2563eb", alpha=0.88, edgecolor="#0f172a", lw=0.6, label=f"Miss 평균 CAR (n={len(miss_df)})")
ax.plot(x, df_speed["평균격차(%p)"], color="#0f172a", marker="D", lw=2.2, ms=6, label="Beat - Miss 평균 격차 (%p)", zorder=5)

for i, r in df_speed.iterrows():
    gv = r["평균격차(%p)"]
    pv = r["t_pvalue"]
    if pd.notna(gv):
        star = "*" if (pd.notna(pv) and pv < 0.05) else ""
        yoff = 0.35 if gv >= 0 else -0.55
        ax.text(i, gv + yoff, f"{gv:+.2f}{star}", ha="center", va="bottom" if gv >= 0 else "top", fontsize=8.4, fontweight="bold", color="#0f172a")

ax.axhline(0, color="#64748b", lw=0.9)
ax.set_xticks(x)
ax.set_xticklabels(df_speed["시점"], fontsize=10)
ax.set_xlabel("발표 후 경과 거래일 (t-1 = 0% 기준)")
ax.set_ylabel("CAR (%) / 격차 (%p)")
ax.set_title("그림 13. 경과 시점별 Beat vs Miss 평균 CAR 및 격차 (* Welch t p<0.05)", fontsize=12.3, fontweight="bold", pad=12)
ax.grid(axis="y", ls=":", alpha=0.55)
ax.legend(fontsize=9.2, loc="best")
fig.tight_layout()
fig.savefig(FIG_DIR / "fig13_fin_q2_beat_miss_gap.png", dpi=200)
plt.close(fig)

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10.2, 6.6), sharex=True)
la = lag_summary[lag_summary["group"] == "ALL_Q_TSTAR"].sort_values("k")
ax1.plot(la["k"], la["vol_ratio_mean"], color="#1d4ed8", lw=2.0, label="평균 거래량 배수 (직전 20일 대비)")
ax1.plot(la["k"], la["vol_ratio_med"], color="#60a5fa", lw=1.6, ls="--", label="중앙값 거래량 배수")
ax1.axvline(0, color="#0f172a", lw=1.3, ls="--", label="표 반영일 (t*=0)")
ax1.axvline(peak_vol_k, color="#dc2626", lw=1.2, ls=":", label=f"최고점 k={peak_vol_k} ({peak_vol_v:.2f}배)")
ax1.axhline(1.0, color="#94a3b8", lw=0.8)
ax1.set_ylabel("거래량 배수 (배)")
ax1.set_title(f"(A) 거래량 배수 (전체 Q 포함 t*={len(real_q_events)}건 중 유효관측)", fontsize=11.2, fontweight="bold")
ax1.grid(True, ls=":", alpha=0.55)
ax1.legend(fontsize=8.5, loc="upper left")

ax2.plot(la["k"], la["abs_ar_mean"], color="#059669", lw=2.0, label="평균 |AR| (%)")
ax2.plot(la["k"], la["abs_ar_med"], color="#34d399", lw=1.6, ls="--", label="중앙값 |AR| (%)")
ax2.axvline(0, color="#0f172a", lw=1.3, ls="--")
ax2.axvline(peak_ar_k, color="#dc2626", lw=1.2, ls=":", label=f"최고점 k={peak_ar_k} ({peak_ar_v:.2f}%)")
ax2.set_xlabel("표 반영일(t*=0) 대비 경과 거래일 (k)")
ax2.set_ylabel("|초과수익률| (%)")
ax2.set_title("(B) 절대 초과수익률 |AR| (%)", fontsize=11.2, fontweight="bold")
ax2.grid(True, ls=":", alpha=0.55)
ax2.legend(fontsize=8.5, loc="upper left")

fig.suptitle("그림 14. 실적표 반영일(t*) 기준 발표 시차(Reporting Lag) 재진단 (k = -40 ~ +10)", fontsize=12.5, fontweight="bold")
fig.tight_layout(rect=[0, 0.01, 1, 0.94])
fig.savefig(FIG_DIR / "fig14_fin_q2_lag_diag.png", dpi=200)
plt.close(fig)

print(f"\n[저장 완료] 유효 {len(df_q2)}건 (Beat={len(beat_df)}, Miss={len(miss_df)}, Inline={len(inline_df)}) | CSV 6개(data/processed/fin_q2_*.csv), 그림 3장(figures/fig12~14_*.png)")
