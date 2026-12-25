import os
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
DATA_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR.mkdir(parents=True, exist_ok=True)

STMT_PATH = DATA_DIR / "fin_stmt_panel.csv.gz"
EARN_PATH = DATA_DIR / "fin_earnings_dates.csv"
MAP_PATH = DATA_DIR / "sector_map.csv"

if not STMT_PATH.exists():
    raise FileNotFoundError(f"{STMT_PATH} 없음. 먼저 code/05_fin_earnings_dates.py 실행 필요")

preferred_fonts = [
    "NanumGothic", "NanumBarunGothic", "Noto Sans CJK KR",
    "Noto Sans KR", "Malgun Gothic", "AppleGothic", "UnDotum",
]
installed_fonts = {f.name for f in fm.fontManager.ttflist}
chosen_font = next((f for f in preferred_fonts if f in installed_fonts), None)
if chosen_font is None:
    kr_cands = sorted(
        n for n in installed_fonts
        if any(k in n for k in ("Nanum", "Noto Sans CJK", "Noto Sans KR", "Malgun", "AppleGothic", "UnDotum", "Gulim", "Dotum", "Batang", "Pretendard", "Spoqa", "D2Coding"))
    )
    chosen_font = kr_cands[0] if kr_cands else None
if chosen_font:
    plt.rcParams["font.family"] = chosen_font
plt.rcParams["axes.unicode_minus"] = False

df_map = pd.read_csv(MAP_PATH, dtype={"종목코드": str})
df_map["종목코드"] = df_map["종목코드"].str.strip().str.zfill(6)
non_life = df_map[df_map["업종명"] == "손해보험"].copy()
codes = non_life["종목코드"].tolist()
code_to_name = dict(zip(non_life["종목코드"], non_life["종목명"]))
ga_codes = {"211050", "244920"}

df_stmt = pd.read_csv(STMT_PATH, dtype={"code": str})
df_stmt["code"] = df_stmt["code"].str.strip().str.zfill(6)
n_est_before = int(((df_stmt["date"] < "2025-08-01") & (df_stmt["is_est"] == 1)).sum())
n_est_after = int(((df_stmt["date"] >= "2025-08-01") & (df_stmt["is_est"] == 1)).sum())
if n_est_after == 0:
    raise ValueError("2025-08-01 이후 is_est=1 행이 0건입니다. 복원된 fin_stmt_panel.csv.gz를 확인하세요.")

act_y = df_stmt[(df_stmt["freq"] == "Y") & (df_stmt["is_est"] == 0)].copy()
act_y["직접계산_OPM"] = np.where(
    act_y["매출액"].notna() & (act_y["매출액"] != 0) & act_y["영업이익"].notna(),
    (act_y["영업이익"] / act_y["매출액"]) * 100.0,
    act_y["영업이익률"],
)
latest_y = (
    act_y.sort_values(["code", "date", "period"])
    .groupby(["code", "date"], as_index=False)
    .last()
)

rows = []
adj_logs = []

for c in codes:
    p = pd.read_csv(RAW_DATA_DIR / f"{c}_history.csv", low_memory=False)
    p["날짜"] = pd.to_datetime(p["날짜"]).dt.strftime("%Y-%m-%d")
    p = p[(p["날짜"] >= START_DATE) & (p["날짜"] <= END_DATE)].sort_values("날짜").reset_index(drop=True)

    p["raw_ret"] = p["현재가(종가)"].pct_change()
    if "시가총액" in p.columns:
        p["shares"] = p["시가총액"] / p["현재가(종가)"]
        p["share_ratio"] = p["shares"] / p["shares"].shift(1)
        p["share_chg"] = (p["share_ratio"] - 1.0).abs()
    else:
        p["share_ratio"] = 1.0
        p["share_chg"] = 0.0

    split_events = p[(p["raw_ret"].abs() > 0.25) & (p["share_chg"] > 0.10)].copy()
    p["adj_close"] = p["현재가(종가)"].astype(float)
    for idx_ev, ev_row in split_events.iterrows():
        s_ratio = ev_row["share_ratio"]
        if pd.notna(s_ratio) and s_ratio > 0:
            adj_factor = 1.0 / s_ratio
            p.loc[:idx_ev - 1, "adj_close"] *= adj_factor
            adj_logs.append(f"{code_to_name[c]}({c}) {ev_row['날짜']} 비율={s_ratio:.4f} 보정={adj_factor:.4f}")

    m = pd.merge(p, latest_y[latest_y["code"] == c], left_on="날짜", right_on="date", how="left")
    cum_ret = (m["adj_close"].iloc[-1] / m["adj_close"].iloc[0] - 1.0) * 100.0

    valid_y = m[m["직접계산_OPM"].notna()].copy()
    init_opm = float(valid_y["직접계산_OPM"].iloc[0])
    last_opm = float(valid_y["직접계산_OPM"].iloc[-1])
    mean_opm = float(valid_y["직접계산_OPM"].mean())
    chg_opm = last_opm - init_opm

    rows.append({
        "종목코드": c,
        "종목명": code_to_name[c],
        "유형": "GA(대리점)" if c in ga_codes else "원수·재보험",
        "관측시작일": m["날짜"].iloc[0],
        "관측종료일": m["날짜"].iloc[-1],
        "관측거래일수": int(len(m)),
        "초기결산기": valid_y["period"].iloc[0],
        "최종결산기": valid_y["period"].iloc[-1],
        "초기OPM(%)": round(init_opm, 2),
        "최종OPM(%)": round(last_opm, 2),
        "OPM변화(%p)": round(chg_opm, 2),
        "평균OPM_보조(%)": round(mean_opm, 2),
        "누적수익률(%)": round(float(cum_ret), 2),
    })

df_q1 = pd.DataFrame(rows).sort_values("초기OPM(%)", ascending=False).reset_index(drop=True)
med_init = float(df_q1["초기OPM(%)"].median())

def classify_quad(r):
    high_lvl = r["초기OPM(%)"] >= med_init
    improved = r["OPM변화(%p)"] > 0
    if high_lvl and improved:
        return "1. 초기 고마진 + 마진 개선"
    if high_lvl and not improved:
        return "2. 초기 고마진 + 마진 둔화"
    if not high_lvl and improved:
        return "3. 초기 저마진 + 마진 개선"
    return "4. 초기 저마진 + 마진 둔화"

df_q1["그룹구분"] = df_q1.apply(classify_quad, axis=1)
df_q1.to_csv(DATA_DIR / "fin_q1_table.csv", index=False, encoding="utf-8-sig")

stat_rows = []
for label, sub_df in [("전체10종목", df_q1), ("원수재보험8종목", df_q1[df_q1["유형"] == "원수·재보험"])]:
    for col in ["초기OPM(%)", "OPM변화(%p)", "평균OPM_보조(%)"]:
        r, pv = stats.pearsonr(sub_df[col], sub_df["누적수익률(%)"])
        rho, spv = stats.spearmanr(sub_df[col], sub_df["누적수익률(%)"])
        slope, intercept = np.polyfit(sub_df[col], sub_df["누적수익률(%)"], 1)
        stat_rows.append({
            "표본": label,
            "설명변수": col,
            "pearson_r": round(float(r), 4),
            "pearson_p": round(float(pv), 4),
            "spearman_rho": round(float(rho), 4),
            "spearman_p": round(float(spv), 4),
            "slope": round(float(slope), 4),
            "intercept": round(float(intercept), 4),
        })
df_stats = pd.DataFrame(stat_rows)
df_stats.to_csv(DATA_DIR / "fin_q1_stats.csv", index=False, encoding="utf-8-sig")

n_earn = len(pd.read_csv(EARN_PATH, dtype={"종목코드": str})) if EARN_PATH.exists() else -1
sgi_row = df_q1[df_q1["종목코드"] == "031210"]
sgi_start = sgi_row["관측시작일"].iloc[0] if not sgi_row.empty else "없음"
sgi_days = int(sgi_row["관측거래일수"].iloc[0]) if not sgi_row.empty else 0
full_days = int(df_q1.loc[df_q1["종목코드"] != "031210", "관측거래일수"].max())

audit_items = [
    ("start_date", START_DATE),
    ("end_date", END_DATE),
    ("raw_data_dir", str(RAW_DATA_DIR)),
    ("stmt_panel_path", str(STMT_PATH)),
    ("panel_rows", len(df_stmt)),
    ("is_est_1_before_20250801", n_est_before),
    ("is_est_1_after_20250801", n_est_after),
    ("n_stocks_total", len(df_q1)),
    ("n_stocks_insurer", int((df_q1["유형"] == "원수·재보험").sum())),
    ("n_stocks_ga", int((df_q1["유형"] == "GA(대리점)").sum())),
    ("sgi_start_date", sgi_start),
    ("sgi_trade_days", sgi_days),
    ("full_period_trade_days", full_days),
    ("adj_event_count", len(adj_logs)),
    ("adj_event_detail", " | ".join(adj_logs) if adj_logs else "없음"),
    ("median_init_opm_pct", round(med_init, 2)),
    ("earnings_dates_adopted", n_earn),
]
df_audit = pd.DataFrame(audit_items, columns=["item", "value"])
df_audit.to_csv(DATA_DIR / "fin_q1_data_audit.csv", index=False, encoding="utf-8-sig")

palette = {"원수·재보험": "#1d4ed8", "GA(대리점)": "#d97706"}
markers = {"원수·재보험": "o", "GA(대리점)": "s"}

offsets_fig9 = {
    "에이플러스에셋": (10, -2, "left"),
    "현대해상": (0, -14, "center"),
    "한화손해보험": (10, 9, "left"),
    "코리안리": (10, -7, "left"),
    "인카금융서비스": (-8, 10, "right"),
    "DB손해보험": (-6, -15, "right"),
    "삼성화재": (8, 9, "left"),
    "흥국화재": (0, 10, "center"),
    "롯데손해보험": (0, 10, "center"),
    "서울보증보험": (-4, 10, "center"),
}

offsets_fig10 = {
    "롯데손해보험": (8, 8, "left"),
    "흥국화재": (0, -15, "center"),
    "서울보증보험": (0, 10, "center"),
    "DB손해보험": (-12, -13, "right"),
    "삼성화재": (-10, 10, "right"),
    "한화손해보험": (8, -14, "left"),
    "인카금융서비스": (10, 10, "left"),
    "코리안리": (11, 2, "left"),
    "현대해상": (8, -13, "left"),
    "에이플러스에셋": (-10, 8, "right"),
}

def make_scatter(x_col, title, xlabel, line_color, offsets, xlim, out_name):
    fig, ax = plt.subplots(figsize=(8.6, 5.6))
    for g_type, grp in df_q1.groupby("유형"):
        ax.scatter(
            grp[x_col], grp["누적수익률(%)"],
            c=palette[g_type], marker=markers[g_type],
            s=115, edgecolors="#0f172a", linewidths=1.0, label=g_type, zorder=4
        )
        for _, r in grp.iterrows():
            dx, dy, ha = offsets.get(r["종목명"], (0, 8, "center"))
            ax.annotate(
                r["종목명"], (r[x_col], r["누적수익률(%)"]),
                textcoords="offset points", xytext=(dx, dy),
                ha=ha, va="center", fontsize=9.2, color="#0f172a"
            )

    xs = np.linspace(df_q1[x_col].min() - 0.8, df_q1[x_col].max() + 0.8, 100)
    s_all = df_stats[(df_stats["표본"] == "전체10종목") & (df_stats["설명변수"] == x_col)].iloc[0]
    s_sub = df_stats[(df_stats["표본"] == "원수재보험8종목") & (df_stats["설명변수"] == x_col)].iloc[0]

    ax.plot(
        xs, s_all["slope"] * xs + s_all["intercept"],
        linestyle="--", color=line_color, lw=2.2,
        label=f"전체 10종목 (r={s_all['pearson_r']:.2f}, p={s_all['pearson_p']:.3f}, ρ={s_all['spearman_rho']:.2f})"
    )
    ax.plot(
        xs, s_sub["slope"] * xs + s_sub["intercept"],
        linestyle=":", color="#475569", lw=1.8,
        label=f"원수·재보험 8종목 (r={s_sub['pearson_r']:.2f}, p={s_sub['pearson_p']:.3f}, ρ={s_sub['spearman_rho']:.2f})"
    )

    ax.axhline(0, color="#94a3b8", lw=0.9)
    ax.axvline(0 if "변화" in x_col else med_init, color="#cbd5e1", lw=1.0, linestyle="-.")
    ax.set_xlim(*xlim)
    ax.set_ylim(-60, 275)
    ax.set_title(title, fontsize=12.5, fontweight="bold", pad=12)
    ax.set_xlabel(xlabel, fontsize=10.5)
    ax.set_ylabel("누적수익률 (%)", fontsize=10.5)
    ax.grid(True, linestyle=":", alpha=0.55)
    ax.legend(fontsize=8.8, frameon=True, facecolor="#f8fafc", loc="best")
    fig.text(
        0.5, 0.01,
        f"기간: {START_DATE} ~ {END_DATE} (8종목 {full_days}거래일·인카금융서비스 579거래일, 서울보증보험 {sgi_start} 상장 이후 {sgi_days}거래일) | 출처: fin_stmt_panel.csv.gz",
        ha="center", fontsize=8, color="#64748b"
    )
    fig.tight_layout(rect=[0, 0.03, 1, 1])
    out_path = FIG_DIR / out_name
    fig.savefig(out_path, dpi=200)
    plt.close(fig)
    return out_path

f9 = make_scatter(
    "초기OPM(%)",
    "그림 9. T0 초기 연간 영업이익률(주지표) vs 누적수익률",
    "T0 초기 확정 연간 영업이익률 (%)",
    "#dc2626", offsets_fig9, (0.5, 22.8),
    "fig09_fin_q1_init_vs_ret.png"
)

f10 = make_scatter(
    "OPM변화(%p)",
    "그림 10. 동시기 연간 영업이익률 변화폭(ΔOPM) vs 누적수익률",
    "동시기 연간 영업이익률 변화폭: 최종 - 초기 (%p)",
    "#059669", offsets_fig10, (-15.5, 4.8),
    "fig10_fin_q1_delta_vs_ret.png"
)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.0, 5.5), gridspec_kw={"width_ratios": [1.65, 1]})
d_sort = df_q1.sort_values("누적수익률(%)", ascending=True).reset_index(drop=True)
bar_colors = ["#dc2626" if x > 0 else "#2563eb" for x in d_sort["OPM변화(%p)"]]
bars = ax1.barh(d_sort["종목명"], d_sort["누적수익률(%)"], color=bar_colors, alpha=0.88, edgecolor="#0f172a", lw=0.6)
ax1.axvline(0, color="#334155", lw=0.9)
for b, (_, r) in zip(bars, d_sort.iterrows()):
    val = r["누적수익률(%)"]
    offset = 5 if val >= 0 else -5
    ha = "left" if val >= 0 else "right"
    ax1.text(
        val + offset, b.get_y() + b.get_height() / 2,
        f"{val:+.1f}% (Δ{r['OPM변화(%p)']:+.2f}%p)",
        va="center", ha=ha, fontsize=8.5
    )
ax1.set_title("종목별 누적수익률 (빨강: 마진 개선, 파랑: 마진 둔화)", fontsize=11, fontweight="bold")
ax1.set_xlabel("누적수익률 (%)")
ax1.set_xlim(min(d_sort["누적수익률(%)"].min() - 105, -135), d_sort["누적수익률(%)"].max() + 105)
ax1.grid(axis="x", linestyle=":", alpha=0.5)

grp_order = ["2. 초기 고마진 + 마진 둔화", "3. 초기 저마진 + 마진 개선"]
grp_means = [float(df_q1.loc[df_q1["그룹구분"] == g, "누적수익률(%)"].mean()) for g in grp_order]
grp_meds = [float(df_q1.loc[df_q1["그룹구분"] == g, "누적수익률(%)"].median()) for g in grp_order]
grp_cnts = [int((df_q1["그룹구분"] == g).sum()) for g in grp_order]
x_labels = [f"초기 고마진 +\n마진 둔화 (n={grp_cnts[0]})", f"초기 저마진 +\n마진 개선 (n={grp_cnts[1]})"]
x = np.arange(len(grp_order))
w = 0.34
b1 = ax2.bar(x - w / 2, grp_means, width=w, color="#1d4ed8", label="평균", edgecolor="#0f172a", lw=0.6)
b2 = ax2.bar(x + w / 2, grp_meds, width=w, color="#60a5fa", label="중앙값", edgecolor="#0f172a", lw=0.6)
for bs in (b1, b2):
    for b in bs:
        ax2.text(
            b.get_x() + b.get_width() / 2, b.get_height() + 3,
            f"{b.get_height():+.2f}%", ha="center", va="bottom", fontsize=9, fontweight="bold"
        )
ax2.set_xticks(x)
ax2.set_xticklabels(x_labels, fontsize=9.5)
ax2.set_ylabel("누적수익률 (%)")
ax2.set_title("그룹별 평균·중앙값 수익률 비교", fontsize=11, fontweight="bold")
ax2.set_ylim(0, max(max(grp_means), max(grp_meds)) + 28)
ax2.grid(axis="y", linestyle=":", alpha=0.5)
ax2.legend(fontsize=9)

fig.suptitle(
    f"그림 11. 손해보험 10종목 누적수익률 및 초기 고마진·마진 개선 그룹 비교 ({START_DATE} ~ {END_DATE})",
    fontsize=12.5, fontweight="bold"
)
fig.tight_layout(rect=[0, 0.02, 1, 0.94])
f11 = FIG_DIR / "fig11_fin_q1_quadrant_bar.png"
fig.savefig(f11, dpi=200)
plt.close(fig)

print(f"[글꼴] {chosen_font or '한글 글꼴 미탐지(DejaVu Sans)'}")
print(f"[감사] {len(df_audit)}항목 저장 -> data/processed/fin_q1_data_audit.csv")
print(f"[자본이벤트] {adj_logs}")
print(f"\n=== 종목별 결과 (초기 OPM 중앙값={med_init:.2f}%) ===")
print(df_q1.to_string(index=False))
print("\n=== 상관계수 요약 ===")
print(df_stats.to_string(index=False))
print("\n=== 그룹별 평균·중앙값 ===")
for g, m, md, n in zip(grp_order, grp_means, grp_meds, grp_cnts):
    print(f"  {g}: n={n}, mean={m:+.2f}%, median={md:+.2f}%")
print(f"\n[그림 저장] {f9}, {f10}, {f11}")
