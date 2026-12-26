import re
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm

START_DATE = "2024-04-15"
END_DATE = "2026-09-02"
DATA_DIR = Path("data/processed")
FIG_DIR = Path("figures")
DATA_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR.mkdir(parents=True, exist_ok=True)

MAP_PATH = DATA_DIR / "sector_map.csv"
STMT_PATH = DATA_DIR / "fin_stmt_panel.csv.gz"
EV_PATH = DATA_DIR / "fin_earnings_dates.csv"
GA_CODES = {"211050", "244920"}
ETF_ETN_SPAC_PAT = re.compile(r"(스팩|SPAC|ETF|ETN)", re.IGNORECASE)


def norm_dt(s):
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
if chosen_font:
    plt.rcParams["font.family"] = chosen_font
plt.rcParams["axes.unicode_minus"] = False

# 1. 마스터 및 패널 로드
df_map = pd.read_csv(MAP_PATH, dtype={"종목코드": str})
df_map = df_map[df_map["업종명"] != "업종별"].copy()
df_map["종목코드"] = df_map["종목코드"].str.strip().str.zfill(6)
df_map["종목명"] = df_map["종목명"].astype(str).str.strip()
is_common = df_map["종목코드"].str.match(r"^\d{5}0$")
is_fund = df_map["종목명"].str.contains(ETF_ETN_SPAC_PAT, na=False, regex=True)
non_life = df_map[(df_map["업종명"] == "손해보험") & is_common & (~is_fund)].copy()
valid_codes = set(non_life["종목코드"].tolist())

stmt = pd.read_csv(STMT_PATH, dtype={"code": str})
stmt["code"] = stmt["code"].str.strip().str.zfill(6)
stmt = stmt[stmt["code"].isin(valid_codes)].copy()
stmt["date"] = norm_dt(stmt["date"])
stmt["period"] = stmt["period"].astype(str).str.strip()

n_est_after = int(((stmt["date"] >= "2025-08-01") & (stmt["is_est"] == 1)).sum())
if n_est_after == 0:
    raise ValueError("2025-08-01 이후 is_est=1 행이 0건입니다. fin_stmt_panel.csv.gz 복원 상태를 확인하세요.")

ev_df = pd.read_csv(EV_PATH, dtype={"종목코드": str})
ev_df["종목코드"] = ev_df["종목코드"].str.strip().str.zfill(6)
ev_df = ev_df[ev_df["종목코드"].isin(valid_codes)].copy()
date_col = "변경일" if "변경일" in ev_df.columns else "실적발표일(표변경일)"
ev_df["발표일_표준"] = norm_dt(ev_df[date_col])

q_stmt = stmt[stmt["freq"] == "Q"].copy()

def extract_q_tags(row):
    parts = []
    for col in ("추정→확정결산기", "신규확정결산기"):
        if col in row and pd.notna(row[col]):
            parts.append(str(row[col]))
    return sorted(set(re.findall(r"Q:(\d{4}\.\d{2})", ", ".join(parts))))

ev_df["q_tags"] = ev_df.apply(extract_q_tags, axis=1)
q_events = ev_df[ev_df["q_tags"].apply(lambda x: len(x) > 0)].copy().reset_index(drop=True)

total_q_by_firm = (
    q_events.groupby(["종목코드", "종목명"], as_index=False)
    .agg(전체분기발표수=("발표일_표준", "count"))
)

excl = {
    "no_stmt_period": 0,
    "no_act_row": 0,
    "no_est_hist": 0,
    "zero_or_nan_op": 0,
}
records = []
rev_trajectories = []

for _, ev in q_events.iterrows():
    c, nm, cdt = ev["종목코드"], ev["종목명"], ev["발표일_표준"]
    tp = ev["q_tags"][-1]

    sub_p = q_stmt[(q_stmt["code"] == c) & (q_stmt["period"] == tp)].sort_values("date").reset_index(drop=True)
    if sub_p.empty:
        excl["no_stmt_period"] += 1
        continue

    act_rows = sub_p[(sub_p["date"] == cdt) & (sub_p["is_est"] == 0)]
    if act_rows.empty:
        excl["no_act_row"] += 1
        continue
    aop = act_rows["영업이익"].iloc[0]
    if pd.isna(aop):
        excl["zero_or_nan_op"] += 1
        continue

    est_hist = sub_p[(sub_p["date"] < cdt) & (sub_p["is_est"] == 1) & (sub_p["영업이익"].notna())].copy()
    if est_hist.empty:
        excl["no_est_hist"] += 1
        continue

    eop_t1 = float(est_hist.iloc[-1]["영업이익"])
    aop_f = float(aop)
    if abs(eop_t1) == 0 or abs(aop_f) == 0:
        excl["zero_or_nan_op"] += 1
        continue

    mpe_t1 = ((aop_f - eop_t1) / abs(eop_t1)) * 100.0
    ape_t1 = abs(mpe_t1)
    diff_amt = aop_f - eop_t1
    direction = "상회(Beat)" if aop_f > eop_t1 else ("하회(Miss)" if aop_f < eop_t1 else "일치(Inline)")

    n_est = len(est_hist)
    init_idx = max(0, n_est - 60)
    e_init = float(est_hist.iloc[init_idx]["영업이익"])
    rev_60_to_1 = ((eop_t1 - e_init) / abs(e_init)) * 100.0 if abs(e_init) > 0 else np.nan
    ape_init = (abs(aop_f - e_init) / abs(e_init)) * 100.0 if abs(e_init) > 0 else np.nan
    delta_ape = ape_t1 - ape_init if pd.notna(ape_init) else np.nan

    est_vals = est_hist["영업이익"].values
    n_revisions = int(np.sum(np.diff(est_vals) != 0)) if len(est_vals) > 1 else 0

    records.append({
        "종목코드": c,
        "종목명": nm,
        "유형": "GA(대리점)" if c in GA_CODES else "원수·재보험",
        "결산분기": tp,
        "발표일": cdt,
        "직전추정일": str(est_hist.iloc[-1]["date"]),
        "추정관측일수": n_est,
        "추정수정횟수": n_revisions,
        "초기추정": round(e_init, 1),
        "직전추정": round(eop_t1, 1),
        "확정영업이익": round(aop_f, 1),
        "오차금액": round(diff_amt, 1),
        "MPE": round(mpe_t1, 2),
        "APE": round(ape_t1, 2),
        "APE_init": round(ape_init, 2) if pd.notna(ape_init) else np.nan,
        "ΔAPE": round(delta_ape, 2) if pd.notna(delta_ape) else np.nan,
        "수정률60일": round(rev_60_to_1, 2) if pd.notna(rev_60_to_1) else np.nan,
        "방향": direction,
    })

    traj = {"종목명": nm, "결산분기": tp, "방향": direction}
    for k in range(-60, 0):
        idx = n_est + k
        if idx >= 0:
            val_k = float(est_hist.iloc[idx]["영업이익"])
            traj[f"d{k}"] = round(((val_k - aop_f) / abs(aop_f)) * 100.0, 2)
        else:
            traj[f"d{k}"] = np.nan
    rev_trajectories.append(traj)

df_err = pd.DataFrame(records).sort_values(["발표일", "종목코드"]).reset_index(drop=True)
df_traj = pd.DataFrame(rev_trajectories)

by_firm = df_err.groupby(["종목코드", "종목명"], as_index=False).agg(
    유효분기수=("결산분기", "count"),
    MAPE=("APE", "mean"),
    MedAPE=("APE", "median"),
    최대APE=("APE", "max"),
    MPE=("MPE", "mean"),
    중앙MPE=("MPE", "median"),
    평균오차금액=("오차금액", "mean"),
    Beat=("방향", lambda x: (x == "상회(Beat)").sum()),
    Miss=("방향", lambda x: (x == "하회(Miss)").sum()),
    Inline=("방향", lambda x: (x == "일치(Inline)").sum()),
    평균수정횟수=("추정수정횟수", "mean"),
    평균60일수정률=("수정률60일", "mean"),
    평균ΔAPE=("ΔAPE", "mean"),
)
cov_table = pd.merge(total_q_by_firm, by_firm, on=["종목코드", "종목명"], how="left")
cov_table["유효분기수"] = cov_table["유효분기수"].fillna(0).astype(int)
cov_table["커버리지"] = (cov_table["유효분기수"] / cov_table["전체분기발표수"] * 100.0).round(1)
cov_table = cov_table.sort_values(["MAPE", "전체분기발표수"], ascending=[False, False]).reset_index(drop=True)

by_qtr = (
    df_err.groupby("결산분기", as_index=False)
    .agg(
        유효종목수=("종목명", "count"),
        Beat=("방향", lambda x: (x == "상회(Beat)").sum()),
        Miss=("방향", lambda x: (x == "하회(Miss)").sum()),
        Inline=("방향", lambda x: (x == "일치(Inline)").sum()),
        상회비율=("방향", lambda x: round((x == "상회(Beat)").mean() * 100.0, 1)),
        하회비율=("방향", lambda x: round((x == "하회(Miss)").mean() * 100.0, 1)),
        일치비율=("방향", lambda x: round((x == "일치(Inline)").mean() * 100.0, 1)),
        평균MPE=("MPE", lambda x: round(x.mean(), 2)),
        중앙MPE=("MPE", lambda x: round(x.median(), 2)),
        평균MAPE=("APE", lambda x: round(x.mean(), 2)),
    )
    .sort_values("결산분기")
    .reset_index(drop=True)
)

days_axis = list(range(-60, 0))
d_cols = [f"d{k}" for k in days_axis]
traj_rows = []
for grp_name, gdf in [
    ("전체 평균 (All)", df_traj),
    ("실적 상회 (Beat)", df_traj[df_traj["방향"] == "상회(Beat)"]),
    ("실적 하회 (Miss)", df_traj[df_traj["방향"] == "하회(Miss)"]),
]:
    for k, col in zip(days_axis, d_cols):
        s = gdf[col].dropna() if not gdf.empty else pd.Series(dtype=float)
        traj_rows.append({
            "그룹": grp_name,
            "k": k,
            "n": int(len(s)),
            "mean_gap_pct": round(float(s.mean()), 2) if len(s) else np.nan,
            "median_gap_pct": round(float(s.median()), 2) if len(s) else np.nan,
        })
df_traj_summary = pd.DataFrame(traj_rows)

audit_rows = [
    ("start_date", START_DATE),
    ("end_date", END_DATE),
    ("is_est_1_after_20250801", n_est_after),
    ("valid_nonlife_common_stocks", len(valid_codes)),
    ("q_events_total", len(q_events)),
    ("excl_no_stmt_period", excl["no_stmt_period"]),
    ("excl_no_act_row", excl["no_act_row"]),
    ("excl_no_est_hist", excl["no_est_hist"]),
    ("excl_zero_or_nan_op", excl["zero_or_nan_op"]),
    ("valid_events", len(df_err)),
    ("valid_firms", int(df_err["종목코드"].nunique()) if not df_err.empty else 0),
    ("beat_count", int((df_err["방향"] == "상회(Beat)").sum()) if not df_err.empty else 0),
    ("miss_count", int((df_err["방향"] == "하회(Miss)").sum()) if not df_err.empty else 0),
    ("inline_count", int((df_err["방향"] == "일치(Inline)").sum()) if not df_err.empty else 0),
    ("mean_mape", round(float(df_err["APE"].mean()), 2) if not df_err.empty else np.nan),
    ("median_mape", round(float(df_err["APE"].median()), 2) if not df_err.empty else np.nan),
    ("mean_mpe", round(float(df_err["MPE"].mean()), 2) if not df_err.empty else np.nan),
    ("median_mpe", round(float(df_err["MPE"].median()), 2) if not df_err.empty else np.nan),
    ("mean_delta_ape", round(float(df_err["ΔAPE"].mean()), 2) if not df_err.empty else np.nan),
]
df_audit = pd.DataFrame(audit_rows, columns=["item", "value"])

df_audit.to_csv(DATA_DIR / "fin_q3_data_audit.csv", index=False, encoding="utf-8-sig")
df_err.to_csv(DATA_DIR / "fin_q3_events.csv", index=False, encoding="utf-8-sig")
cov_table.to_csv(DATA_DIR / "fin_q3_by_firm.csv", index=False, encoding="utf-8-sig")
by_qtr.to_csv(DATA_DIR / "fin_q3_by_qtr.csv", index=False, encoding="utf-8-sig")
df_traj_summary.to_csv(DATA_DIR / "fin_q3_traj_summary.csv", index=False, encoding="utf-8-sig")

# 2. 정적 그림 3장 생성 (fig15~17)
fv = cov_table[cov_table["유효분기수"] > 0].copy()
fig, ax = plt.subplots(figsize=(10.5, 5.4))
x = np.arange(len(fv))
w = 0.34
ax.bar(x - w/2, fv["MAPE"], width=w, color="#1e3a8a", label="MAPE (평균 절대오차 %)")
ax.bar(x + w/2, fv["MedAPE"], width=w, color="#60a5fa", label="MedAPE (중앙값 절대오차 %)")
ax.plot(x, fv["MPE"], color="#dc2626", marker="o", lw=2.2, label="MPE (부호오차 편향 %)")
ax.axhline(0, color="#64748b", lw=0.9)
ax.set_xticks(x)
ax.set_xticklabels([f"{r['종목명']}\n(n={r['유효분기수']})" for _, r in fv.iterrows()], fontsize=9.5)
ax.set_ylabel("오차율 (%)")
ax.set_title("그림 15. 손해보험 종목별 분기 영업이익 추정 오차(MAPE·MedAPE) 및 편향(MPE)", fontsize=12.2, fontweight="bold")
ax.grid(axis="y", ls=":", alpha=0.55)
ax.legend(fontsize=9, loc="best")
fig.tight_layout()
fig.savefig(FIG_DIR / "fig15_fin_q3_firm_errors.png", dpi=200)
plt.close(fig)

fig, ax1 = plt.subplots(figsize=(10.8, 5.4))
xq = np.arange(len(by_qtr))
ax1.bar(xq, by_qtr["상회비율"], color="#dc2626", alpha=0.82, label="상회(Beat) 비중 %")
ax1.bar(xq, by_qtr["일치비율"], bottom=by_qtr["상회비율"], color="#94a3b8", alpha=0.82, label="일치(Inline) 비중 %")
ax1.bar(xq, by_qtr["하회비율"], bottom=by_qtr["상회비율"] + by_qtr["일치비율"], color="#2563eb", alpha=0.82, label="하회(Miss) 비중 %")
ax1.set_ylim(0, 108)
ax1.set_ylabel("방향 비중 (%)")
ax1.set_xticks(xq)
ax1.set_xticklabels([f"{r['결산분기']}\n(n={r['유효종목수']})" for _, r in by_qtr.iterrows()], fontsize=9)

ax2 = ax1.twinx()
ax2.plot(xq, by_qtr["평균MPE"], color="#0f172a", marker="D", lw=2.2, label="분기 평균 MPE (%)")
ax2.axhline(0, color="#0f172a", lw=0.8, ls="--")
ax2.set_ylabel("분기 평균 MPE (%)")

h1, l1 = ax1.get_legend_handles_labels()
h2, l2 = ax2.get_legend_handles_labels()
ax1.legend(h1 + h2, l1 + l2, fontsize=8.8, loc="upper right")
ax1.set_title("그림 16. 결산분기별 추정치 방향 쏠림(Beat·Miss 비중) 및 평균 MPE", fontsize=12.2, fontweight="bold")
fig.tight_layout()
fig.savefig(FIG_DIR / "fig16_fin_q3_qtr_bias.png", dpi=200)
plt.close(fig)

fig, ax = plt.subplots(figsize=(10.8, 5.2))
styles = {
    "전체 평균 (All)": ("#0f172a", "-", 2.6),
    "실적 상회 (Beat)": ("#dc2626", "--", 2.2),
    "실적 하회 (Miss)": ("#2563eb", ":", 2.2),
}
for grp, (col, ls, lw) in styles.items():
    sub = df_traj_summary[df_traj_summary["그룹"] == grp].sort_values("k")
    if sub.empty:
        continue
    ax.plot(sub["k"], sub["mean_gap_pct"], color=col, ls=ls, lw=lw, label=f"{grp} (최대 n={sub['n'].max()})")
ax.axhline(0, color="#0f172a", lw=1.0)
ax.set_xticks(range(-60, 0, 5))
ax.set_xlabel("실적 발표일(t=0) 대비 경과 거래일 (t-60 ~ t-1)")
ax.set_ylabel("괴리율: (추정 - 실제) / |실제| (%)")
ax.set_title("그림 17. 발표 전 60거래일 추정치 수정 경로 괴리율 추이", fontsize=12.2, fontweight="bold")
ax.grid(True, ls=":", alpha=0.55)
ax.legend(fontsize=9, loc="best")
fig.tight_layout()
fig.savefig(FIG_DIR / "fig17_fin_q3_traj_gap.png", dpi=200)
plt.close(fig)

print(f"[완료] 유효 {len(df_err)}건 ({df_err['종목코드'].nunique() if not df_err.empty else 0}개사) | CSV 5개(fin_q3_*.csv), 그림 3장(fig15~17)")
