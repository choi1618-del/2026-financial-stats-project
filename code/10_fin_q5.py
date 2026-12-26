# -*- coding: utf-8 -*-
"""
재무 질문 5: 업종 안에서 PBR이 1 아래인 종목은 2년 반 뒤 어떻게 됐는가?
- (1) 초기(t0) 저PBR(<1) 종목 수와 비중 (동일기간 9개사, 서울보증보험 별도)
- (2) 저PBR 내 초기 ROE > 0 vs ROE <= 0 비교 및 수익률 경로
- (3) 종료(t1) 저PBR 해소(>=1) vs 유지(<1) 판정 및 PBR 로그 분해
      ln(PBR1/PBR0) = ln(P1/P0) - ln(BPS1/BPS0) (+ 잔차 점검)

출력:
- data/processed/fin_q5_data_audit.csv
- data/processed/fin_q5_firm_summary.csv
- data/processed/fin_q5_cum_paths.csv
- data/processed/fin_q5_group_summary.csv
- data/processed/fin_q5_sensitivity.csv
- figures/fig20_fin_q5_low_pbr_share.png
- figures/fig21_fin_q5_cum_paths.png
- figures/fig22_fin_q5_pbr_and_decomp.png
"""

from pathlib import Path
import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.font_manager as fm
import matplotlib.ticker as mtick
from matplotlib.patches import Patch
from matplotlib.lines import Line2D


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "processed"
FIG_DIR = ROOT / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

GA_NAMES = {"인카금융서비스", "에이플러스에셋"}
NEW_LISTING_NAME = "서울보증보험"
MAX_PERIOD = "2026.09"


def norm_dt(s: pd.Series) -> pd.Series:
    return pd.to_datetime(
        s.astype(str).str.replace(".", "-", regex=False).str.strip(),
        errors="coerce",
    ).dt.strftime("%Y-%m-%d")


def to_num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(
        s.astype(str).str.replace(",", "", regex=False).str.strip(),
        errors="coerce",
    )


def setup_korean_font() -> str:
    candidates = [
        "NanumGothic",
        "Noto Sans CJK KR",
        "Noto Sans KR",
        "Malgun Gothic",
        "AppleGothic",
    ]
    available = {f.name for f in fm.fontManager.ttflist}
    chosen = None
    for name in candidates:
        if name in available:
            chosen = name
            break
    if chosen is None:
        for f in fm.fontManager.ttflist:
            if any(k in f.name for k in ["Nanum", "Noto Sans CJK", "Malgun", "AppleGothic"]):
                chosen = f.name
                break
    if chosen:
        plt.rcParams["font.family"] = chosen
    plt.rcParams["axes.unicode_minus"] = False
    return chosen or "default"


def get_biz_type(nm: str) -> str:
    if nm in GA_NAMES:
        return "GA 판매대리점"
    if nm == NEW_LISTING_NAME:
        return "신규상장 원수사(별도)"
    return "원수·재보험(7개사)"


def find_price_file() -> Path:
    for fname in ["q3_0_daily.csv.gz", "q4_0_daily.csv.gz", "q2_0_daily.csv.gz"]:
        p = DATA_DIR / fname
        if p.exists():
            return p
    cands = sorted(DATA_DIR.glob("*daily*.csv*"))
    if cands:
        return cands[0]
    raise FileNotFoundError(
        "data/processed/ 안에서 일별 주가 패널(q3_0_daily.csv.gz 등)을 찾지 못했습니다."
    )


def map_financials(
    px: pd.DataFrame,
    stmt: pd.DataFrame,
    codes_set: set,
    code_to_name: dict,
    freq_filter: str = "Q_FIRST",
    apply_first_backfill: bool = True,
):
    act = stmt[
        (stmt["code"].isin(codes_set))
        & (stmt["is_est"] == 0)
        & (stmt["period"] <= MAX_PERIOD)
    ].copy()

    if freq_filter == "Y_ONLY":
        act = act[act["freq"] == "Y"].copy()
    elif freq_filter == "Q_ONLY":
        act = act[act["freq"] == "Q"].copy()

    for col in ["PBR", "ROE", "BPS"]:
        act[col] = to_num(act[col])

    act = act[act["PBR"].notna() & act["ROE"].notna() & act["BPS"].notna()].copy()
    act["freq_rank"] = act["freq"].map({"Q": 1, "Y": 2}).fillna(3)
    act = act.sort_values(
        ["code", "date", "period", "freq_rank"],
        ascending=[True, True, False, True],
    )
    act_daily = act.drop_duplicates(["code", "date"], keep="first")[
        ["code", "date", "period", "freq", "PBR", "ROE", "BPS"]
    ].copy()

    px_sorted = px.copy()
    act_sorted = act_daily.copy()
    px_sorted["dt_obj"] = pd.to_datetime(px_sorted["date"])
    act_sorted["dt_obj"] = pd.to_datetime(act_sorted["date"])

    # merge_asof 기준 정렬: on(dt_obj) 우선
    px_sorted = px_sorted.sort_values(["dt_obj", "code"]).reset_index(drop=True)
    act_sorted = act_sorted.sort_values(["dt_obj", "code"]).reset_index(drop=True)

    panel = pd.merge_asof(
        px_sorted,
        act_sorted[["code", "dt_obj", "period", "freq", "PBR", "ROE", "BPS"]],
        on="dt_obj",
        by="code",
        direction="backward",
    )

    panel["is_backfilled"] = panel["PBR"].isna()
    n_pre_missing = int(panel["is_backfilled"].sum())
    backfill_detail = (
        panel[panel["is_backfilled"]]
        .groupby("code")
        .size()
        .to_dict()
    )

    if apply_first_backfill:
        act_first = (
            act_sorted.sort_values(["code", "dt_obj"])
            .groupby("code", as_index=True)
            .first()
        )
        for col in ["PBR", "ROE", "BPS", "period", "freq"]:
            first_map = act_first[col].to_dict()
            panel[col] = panel[col].fillna(panel["code"].map(first_map))
    else:
        panel = panel[panel["PBR"].notna() & panel["ROE"].notna() & panel["BPS"].notna()].copy()

    panel["종목명"] = panel["code"].map(code_to_name)
    panel = panel.sort_values(["code", "date"]).reset_index(drop=True)
    return panel, n_pre_missing, backfill_detail, act_daily


def safe_log_ratio_pct(num: float, den: float) -> float:
    if pd.isna(num) or pd.isna(den) or num <= 0 or den <= 0:
        return np.nan
    return float(np.log(num / den) * 100.0)


def summarize_firms(panel: pd.DataFrame, pbr_col: str = "PBR", threshold: float = 1.0):
    rows = []
    path_rows = []

    for (code, nm), g in panel.groupby(["code", "종목명"]):
        g = g.sort_values("date").reset_index(drop=True)
        if len(g) < 2:
            continue

        dt0, dt1 = str(g["date"].iloc[0]), str(g["date"].iloc[-1])
        p0, p1 = float(g["close"].iloc[0]), float(g["close"].iloc[-1])
        if "ret" in g.columns and g["ret"].notna().any():
            r_s = g["ret"].fillna(0.0).astype(float).values
            adj_idx = np.cumprod(1.0 + r_s)
            adj_idx = adj_idx / adj_idx[0]
            cum_ret = (float(adj_idx[-1]) - 1.0) * 100.0
            dlog_px = float(np.log(adj_idx[-1]) * 100.0) if adj_idx[-1] > 0 else np.nan
        else:
            adj_idx = (g["close"].astype(float).values / p0)
            cum_ret = ((p1 / p0) - 1.0) * 100.0
            dlog_px = safe_log_ratio_pct(p1, p0)

        pbr0 = float(g[pbr_col].iloc[0])
        pbr1 = float(g[pbr_col].iloc[-1])
        roe0 = float(g["ROE"].iloc[0])
        roe1 = float(g["ROE"].iloc[-1])
        bps0 = float(g["BPS"].iloc[0])
        bps1 = float(g["BPS"].iloc[-1])

        calc_pbr0 = (p0 / bps0) if bps0 > 0 else np.nan
        calc_pbr1 = (p1 / bps1) if bps1 > 0 else np.nan

        is_low0 = pbr0 < threshold
        if not is_low0:
            status = "초기 고PBR(>=1)" if threshold == 1.0 else f"초기 고PBR(>={threshold:.1f})"
        elif pbr1 >= threshold:
            status = "저PBR 해소(>=1 도달)" if threshold == 1.0 else f"저PBR 해소(>={threshold:.1f} 도달)"
        else:
            status = "저PBR 유지(<1)" if threshold == 1.0 else f"저PBR 유지(<{threshold:.1f})"

        ever_resolved = bool((g[pbr_col] >= threshold).any()) if is_low0 else False
        first_cross_date = ""
        if is_low0 and ever_resolved:
            first_cross_date = str(g.loc[g[pbr_col] >= threshold, "date"].iloc[0])

        dlog_pbr = safe_log_ratio_pct(pbr1, pbr0)
        dlog_bps = safe_log_ratio_pct(bps1, bps0)
        if np.isfinite(dlog_pbr) and np.isfinite(dlog_px) and np.isfinite(dlog_bps):
            dlog_resid = dlog_pbr - (dlog_px - dlog_bps)
        else:
            dlog_resid = np.nan

        biz = get_biz_type(nm)
        rows.append({
            "종목코드": code,
            "종목명": nm,
            "업태구분": biz,
            "거래일수": int(len(g)),
            "시작일": dt0,
            "종료일": dt1,
            "초기결산기": str(g["period"].iloc[0]),
            "종료결산기": str(g["period"].iloc[-1]),
            "초기주기": str(g["freq"].iloc[0]),
            "종료주기": str(g["freq"].iloc[-1]),
            "역채움일수": int(g["is_backfilled"].sum()),
            "초기종가": round(p0, 2),
            "종료종가": round(p1, 2),
            "초기PBR": round(pbr0, 4),
            "종료PBR": round(pbr1, 4),
            "PBR변화": round(pbr1 - pbr0, 4),
            "초기ROE": round(roe0, 2),
            "종료ROE": round(roe1, 2),
            "ROE변화": round(roe1 - roe0, 2),
            "초기BPS": round(bps0, 1),
            "종료BPS": round(bps1, 1),
            "누적수익률": round(cum_ret, 2),
            "초기저PBR여부": "저PBR(<1)" if (is_low0 and threshold == 1.0) else (
                "고PBR(>=1)" if threshold == 1.0 else (
                    f"저PBR(<{threshold:.1f})" if is_low0 else f"고PBR(>={threshold:.1f})"
                )
            ),
            "초기ROE부호": "ROE>0" if roe0 > 0 else "ROE<=0",
            "2년반뒤상태": status,
            "기간중_기준선돌파": ever_resolved if is_low0 else False,
            "최초돌파일": first_cross_date,
            "ln_PBR비율": round(dlog_pbr, 2) if np.isfinite(dlog_pbr) else np.nan,
            "ln_주가변화": round(dlog_px, 2) if np.isfinite(dlog_px) else np.nan,
            "ln_BPS변화": round(dlog_bps, 2) if np.isfinite(dlog_bps) else np.nan,
            "ln_분해잔차": round(dlog_resid, 2) if np.isfinite(dlog_resid) else np.nan,
            "초기PBR_계산값": round(calc_pbr0, 4) if np.isfinite(calc_pbr0) else np.nan,
            "종료PBR_계산값": round(calc_pbr1, 4) if np.isfinite(calc_pbr1) else np.nan,
        })

        g_path = g[["date", "close", "PBR", "ROE", "BPS", "period", "freq"]].copy()
        g_path["종목코드"] = code
        g_path["종목명"] = nm
        g_path["업태구분"] = biz
        g_path["초기저PBR여부"] = rows[-1]["초기저PBR여부"]
        g_path["2년반뒤상태"] = status
        g_path["cum_ret_pct"] = (adj_idx - 1.0) * 100.0
        path_rows.append(
            g_path[
                [
                    "date", "종목코드", "종목명", "업태구분",
                    "초기저PBR여부", "2년반뒤상태", "period", "freq",
                    "close", "PBR", "ROE", "BPS", "cum_ret_pct",
                ]
            ]
        )

    order_map = {
        "원수·재보험(7개사)": 1,
        "GA 판매대리점": 2,
        "신규상장 원수사(별도)": 3,
    }
    df_sum = pd.DataFrame(rows)
    df_sum["_ord"] = df_sum["업태구분"].map(order_map).fillna(9)
    df_sum = (
        df_sum.sort_values(["_ord", "초기PBR"], ascending=[True, True])
        .drop(columns=["_ord"])
        .reset_index(drop=True)
    )
    df_paths = pd.concat(path_rows, ignore_index=True) if path_rows else pd.DataFrame()
    return df_sum, df_paths


def build_group_summary(df_sum: pd.DataFrame) -> pd.DataFrame:
    base9 = df_sum[df_sum["업태구분"] != "신규상장 원수사(별도)"].copy()
    specs = [
        ("동일기간 전체 (9개사)", base9),
        ("원수·재보험 (7개사)", base9[base9["업태구분"] == "원수·재보험(7개사)"]),
        ("GA 판매대리점 (2개사)", base9[base9["업태구분"] == "GA 판매대리점"]),
        ("초기 저PBR(<1, 9개사 기준)", base9[base9["초기PBR"] < 1.0]),
        ("초기 고PBR(>=1, 9개사 기준)", base9[base9["초기PBR"] >= 1.0]),
        ("저PBR & 초기ROE>0", base9[(base9["초기PBR"] < 1.0) & (base9["초기ROE"] > 0)]),
        ("저PBR & 초기ROE<=0", base9[(base9["초기PBR"] < 1.0) & (base9["초기ROE"] <= 0)]),
        ("저PBR 해소(>=1 도달)", base9[(base9["초기PBR"] < 1.0) & (base9["종료PBR"] >= 1.0)]),
        ("저PBR 유지(<1)", base9[(base9["초기PBR"] < 1.0) & (base9["종료PBR"] < 1.0)]),
        ("신규상장 원수사(별도)", df_sum[df_sum["업태구분"] == "신규상장 원수사(별도)"]),
    ]
    out = []
    denom = len(base9) if len(base9) > 0 else 1
    for label, sub in specs:
        n = len(sub)
        out.append({
            "그룹": label,
            "종목수": n,
            "비중_9개사대비(%)": round(n / denom * 100.0, 1) if "별도" not in label else np.nan,
            "평균_누적수익률(%)": round(float(sub["누적수익률"].mean()), 2) if n else np.nan,
            "중앙_누적수익률(%)": round(float(sub["누적수익률"].median()), 2) if n else np.nan,
            "평균_초기PBR": round(float(sub["초기PBR"].mean()), 3) if n else np.nan,
            "평균_종료PBR": round(float(sub["종료PBR"].mean()), 3) if n else np.nan,
            "평균_초기ROE(%)": round(float(sub["초기ROE"].mean()), 2) if n else np.nan,
            "평균_종료ROE(%)": round(float(sub["종료ROE"].mean()), 2) if n else np.nan,
            "평균_lnPBR(%)": round(float(sub["ln_PBR비율"].mean()), 2) if n else np.nan,
            "평균_ln주가(%)": round(float(sub["ln_주가변화"].mean()), 2) if n else np.nan,
            "평균_lnBPS(%)": round(float(sub["ln_BPS변화"].mean()), 2) if n else np.nan,
            "종목목록": ", ".join(sub["종목명"].tolist()),
        })
    return pd.DataFrame(out)


def sens_row(label: str, sub: pd.DataFrame, pbr0_col: str, pbr1_col: str, thr: float, use_ever: bool = False, note: str = "") -> dict:
    valid = sub[sub[pbr0_col].notna() & sub[pbr1_col].notna()].copy()
    low = valid[valid[pbr0_col] < thr]
    high = valid[valid[pbr0_col] >= thr]
    if use_ever and "기간중_기준선돌파" in low.columns:
        res_cnt = int(low["기간중_기준선돌파"].sum())
    else:
        res_cnt = int((low[pbr1_col] >= thr).sum())
    keep_cnt = int(len(low) - res_cnt)
    n_tot = len(valid)
    n_low = len(low)
    return {
        "민감도구분": label,
        "모집단수": n_tot,
        "초기저PBR수": n_low,
        "초기저PBR비중(%)": round(n_low / n_tot * 100.0, 1) if n_tot else np.nan,
        "저PBR_ROE양수수": int((low["초기ROE"] > 0).sum()),
        "해소수": res_cnt,
        "저PBR내해소비중(%)": round(res_cnt / n_low * 100.0, 1) if n_low else np.nan,
        "유지수": keep_cnt,
        "저PBR평균수익률(%)": round(float(low["누적수익률"].mean()), 2) if n_low else np.nan,
        "저PBR중앙수익률(%)": round(float(low["누적수익률"].median()), 2) if n_low else np.nan,
        "고PBR평균수익률(%)": round(float(high["누적수익률"].mean()), 2) if len(high) else np.nan,
        "비고": note,
    }


def make_fig20(df_sum: pd.DataFrame, start_dt: str, end_dt: str, out_path: Path):
    base9 = df_sum[df_sum["업태구분"] != "신규상장 원수사(별도)"].copy()
    new_df = df_sum[df_sum["업태구분"] == "신규상장 원수사(별도)"].copy()

    low = base9[base9["초기PBR"] < 1.0].copy()
    high = base9[base9["초기PBR"] >= 1.0].copy()
    n_low, n_high = len(low), len(high)
    pct_low = n_low / len(base9) * 100.0
    n_pos = int((low["초기ROE"] > 0).sum())
    n_nonpos = int((low["초기ROE"] <= 0).sum())

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.8), gridspec_kw={"width_ratios": [1.0, 1.25]})
    fig.patch.set_facecolor("white")

    # Left: Donut chart
    vals = [v for v in [n_low, n_high] if v > 0]
    labels = []
    colors = []
    if n_low > 0:
        labels.append(f"저PBR(<1.0)\n{n_low}개 ({pct_low:.1f}%)")
        colors.append("#1e3a8a")
    if n_high > 0:
        labels.append(f"고PBR(≥1.0)\n{n_high}개 ({n_high/len(base9)*100:.1f}%)")
        colors.append("#dc2626")

    wedges, _ = ax1.pie(
        vals,
        colors=colors,
        startangle=90,
        counterclock=False,
        radius=0.88,
        wedgeprops={"width": 0.40, "edgecolor": "white", "linewidth": 2.5},
    )
    ax1.set_aspect("equal")
    ax1.text(0, 0.04, "동일기간", ha="center", va="center", fontsize=11.5, fontweight="bold", color="#475569")
    ax1.text(0, -0.14, f"{len(base9)}개사", ha="center", va="center", fontsize=15, fontweight="bold", color="#0f172a")
    ax1.set_title("① 초기(t0) 저PBR(<1.0) 종목 수와 비중", fontsize=11.5, fontweight="bold", pad=10, color="#0f172a")

    legend_lines = []
    if n_low > 0:
        legend_lines.append(
            f"저PBR(<1.0): {n_low}개 ({pct_low:.1f}%) | 평균 누적수익률 {low['누적수익률'].mean():+.2f}%"
        )
        legend_lines.append(f"  · 전원 ROE>0 {n_pos}개 / ROE≤0 {n_nonpos}개")
    if n_high > 0:
        legend_lines.append(
            f"고PBR(≥1.0): {n_high}개 ({n_high/len(base9)*100:.1f}%) | 평균 {high['누적수익률'].mean():+.2f}% ({', '.join(high['종목명'])})"
        )
    if len(new_df) > 0:
        nr = new_df.iloc[0]
        legend_lines.append(
            f"별도(제외): {nr['종목명']} (초기 PBR {nr['초기PBR']:.2f} → {nr['종료PBR']:.2f}, {int(nr['거래일수'])}일)"
        )

    handles = [Patch(facecolor=c, edgecolor="none") for c in colors]
    short_leg = [
        f"저PBR(<1.0): {n_low}개 ({pct_low:.1f}%) | 평균 {low['누적수익률'].mean():+.1f}%"
    ]
    if n_high > 0:
        short_leg.append(
            f"고PBR(≥1.0): {n_high}개 ({n_high/len(base9)*100:.1f}%) | 평균 {high['누적수익률'].mean():+.1f}%"
        )
    ax1.legend(handles, short_leg, loc="lower center", bbox_to_anchor=(0.5, -0.14), frameon=False, fontsize=9.2)
    ax1.text(
        0.5, -0.25,
        "\n".join(legend_lines[1:] if len(legend_lines) > 1 else []),
        transform=ax1.transAxes, ha="center", va="top", fontsize=8.0, color="#475569", linespacing=1.45,
    )

    # Right: Scatter Initial ROE vs 2.5y Cum Return
    x_min = 0.0
    x_max = max(38.0, float(base9["초기ROE"].max()) * 1.15)
    y_min = min(-55.0, float(base9["누적수익률"].min()) - 25.0)
    y_max = max(230.0, float(base9["누적수익률"].max()) + 30.0)
    x_span = x_max - x_min
    y_span = y_max - y_min

    ax2.axhline(0, color="#475569", linestyle="--", linewidth=1.1, zorder=1)
    ax2.grid(True, linestyle=":", color="#cbd5e1", linewidth=0.8, zorder=0)

    pts = []
    for _, r in base9.iterrows():
        is_high = r["초기PBR"] >= 1.0
        is_ga = r["업태구분"] == "GA 판매대리점"
        col = "#dc2626" if is_high else "#1e3a8a"
        mk = "s" if is_ga else "o"
        ax2.scatter(
            r["초기ROE"], r["누적수익률"],
            s=85, c=col, marker=mk, edgecolors="white", linewidths=1.3, zorder=4
        )
        pts.append((float(r["초기ROE"]), float(r["누적수익률"]), r["종목명"], col, float(r["초기PBR"])))

    # Simple greedy non-overlap placement in data coordinates
    placed = []
    for x, y, nm, col, pbr0 in sorted(pts, key=lambda t: (t[1], t[0])):
        ha = "right" if x > x_max - 0.17 * x_span else "center"
        dy = 0.036 * y_span
        tx, ty = x, y + dy
        for px0, py0 in placed:
            if abs(tx - px0) < 0.16 * x_span and abs(ty - py0) < 0.068 * y_span:
                ty = py0 + 0.072 * y_span
                if ty > y_max - 0.04 * y_span:
                    ty = y - 0.055 * y_span
        placed.append((tx, ty))
        ax2.annotate(
            f"{nm}\n(PBR {pbr0:.2f})",
            xy=(x, y), xytext=(tx, ty),
            ha=ha, va="center", fontsize=7.8, fontweight="bold", color=col,
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.6},
            zorder=5,
        )

    ax2.set_xlim(x_min, x_max)
    ax2.set_ylim(y_min, y_max)
    ax2.set_xlabel("초기 확정 ROE (%) — 9개사 전원 흑자(ROE > 0)", fontsize=9.8, fontweight="bold", color="#334155")
    ax2.set_ylabel("2년 반 누적수익률 (%)", fontsize=9.8, fontweight="bold", color="#334155")
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.set_title("②-A 초기 ROE(%) vs 누적수익률(%) (동일기간 9개사)", fontsize=11.5, fontweight="bold", pad=10, color="#0f172a")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    leg2 = [
        Line2D([0], [0], marker="o", color="w", label="저PBR 원수·재보험", markerfacecolor="#1e3a8a", markersize=8.5),
        Line2D([0], [0], marker="s", color="w", label="저PBR GA", markerfacecolor="#1e3a8a", markersize=8.0),
        Line2D([0], [0], marker="s", color="w", label="고PBR GA(≥1.0)", markerfacecolor="#dc2626", markersize=8.0),
    ]
    ax2.legend(handles=leg2, loc="upper left", frameon=True, facecolor="#f8fafc", edgecolor="#e2e8f0", fontsize=8.0)

    title_txt = (
        f"그림 20. 동일기간 9개사 중 {n_low}개사({pct_low:.1f}%)가 초기 저PBR(<1)이었고 전원 흑자(ROE>0)였다"
    )
    fig.suptitle(title_txt, fontsize=13.5, fontweight="bold", y=0.98, color="#0f172a")
    fig.text(
        0.5, 0.012,
        f"자료: data/processed/fin_stmt_panel.csv.gz (is_est=0, 분기 Q 우선), 주가 패널 | 기간: {start_dt} ~ {end_dt} | 신규상장 서울보증보험은 t0 모집단 제외(별도 표기)",
        ha="center", fontsize=8.0, color="#64748b",
    )
    fig.tight_layout(rect=[0.0, 0.07, 1.0, 0.93])
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)


def make_fig21(df_sum: pd.DataFrame, df_paths: pd.DataFrame, start_dt: str, end_dt: str, out_path: Path):
    base9 = df_sum[df_sum["업태구분"] != "신규상장 원수사(별도)"].copy()
    low_firms = base9[(base9["초기PBR"] < 1.0) & (base9["초기ROE"] > 0)].sort_values("누적수익률", ascending=False)
    low_names = low_firms["종목명"].tolist()
    high_names = base9[base9["초기PBR"] >= 1.0]["종목명"].tolist()

    palette = ["#16a34a", "#1e3a8a", "#2563eb", "#0284c7", "#7c3aed", "#d97706", "#dc2626", "#475569"]

    fig, ax = plt.subplots(figsize=(13.0, 6.2))
    fig.patch.set_facecolor("white")

    # Detect large missing trading gap (e.g. 2025-07)
    all_dates = sorted(pd.to_datetime(df_paths[df_paths["종목명"].isin(low_names)]["date"].unique()))
    gap_labeled = False
    for d_prev, d_curr in zip(all_dates[:-1], all_dates[1:]):
        if (d_curr - d_prev).days > 10:
            ax.axvspan(
                d_prev, d_curr, color="#e2e8f0", alpha=0.65, zorder=0,
                label="거래 공백(결측)" if not gap_labeled else None
            )
            gap_labeled = True

    ax.axhline(0, color="#0f172a", linestyle="--", linewidth=1.1, zorder=1)
    ax.grid(True, linestyle=":", color="#cbd5e1", linewidth=0.8, zorder=0)

    end_items = []
    ymin_all, ymax_all = 0.0, 0.0
    max_dt = None
    for idx, nm in enumerate(low_names):
        sub = df_paths[df_paths["종목명"] == nm].sort_values("date").copy()
        dts = pd.to_datetime(sub["date"])
        rets = sub["cum_ret_pct"].values
        row_meta = low_firms[low_firms["종목명"] == nm].iloc[0]
        is_resolved = row_meta["종료PBR"] >= 1.0
        col = "#16a34a" if is_resolved else palette[(idx + 1) % len(palette)]
        lw = 2.8 if is_resolved else 1.75
        ls = "--" if row_meta["업태구분"] == "GA 판매대리점" else "-"
        tag = "[해소]" if is_resolved else "[유지]"
        ax.plot(dts, rets, color=col, linewidth=lw, linestyle=ls, zorder=4 if is_resolved else 3, alpha=0.95)
        last_dt = dts.iloc[-1]
        last_val = float(rets[-1])
        ax.scatter([last_dt], [last_val], s=26, color=col, zorder=5)
        max_dt = last_dt if (max_dt is None or last_dt > max_dt) else max_dt
        ymin_all = min(ymin_all, float(np.nanmin(rets)))
        ymax_all = max(ymax_all, float(np.nanmax(rets)))
        end_items.append((last_val, f"{nm} {tag} ({last_val:+.1f}%)", col, last_dt, is_resolved))

    y_lo = min(-65.0, np.floor(ymin_all / 20.0) * 20.0 - 10.0)
    y_hi = max(210.0, np.ceil(ymax_all / 20.0) * 20.0 + 18.0)
    ax.set_ylim(y_lo, y_hi)

    # Non-overlapping right-side endpoint labels
    end_items.sort(key=lambda t: t[0])
    min_gap = (y_hi - y_lo) * 0.048
    adj_ys = []
    for val, _, _, _, _ in end_items:
        y_pos = val
        if adj_ys and y_pos - adj_ys[-1] < min_gap:
            y_pos = adj_ys[-1] + min_gap
        adj_ys.append(y_pos)
    if adj_ys and adj_ys[-1] > y_hi - min_gap * 0.55:
        shift = adj_ys[-1] - (y_hi - min_gap * 0.55)
        adj_ys = [y - shift for y in adj_ys]

    label_x = max_dt + pd.Timedelta(days=18)
    for (val, text, col, ldt, is_res), ay in zip(end_items, adj_ys):
        ax.plot([ldt, label_x - pd.Timedelta(days=4)], [val, ay], color="#94a3b8", lw=0.7, zorder=2)
        ax.text(
            label_x, ay, text, va="center", ha="left",
            fontsize=8.3, fontweight="bold" if is_res else "normal", color=col
        )

    first_dt = all_dates[0]
    ax.set_xlim(first_dt - pd.Timedelta(days=10), max_dt + pd.Timedelta(days=230))
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax.set_ylabel("초기(t0) 대비 누적수익률 (%)", fontsize=10.0, fontweight="bold", color="#334155")
    ax.set_xlabel("거래일", fontsize=10.0, fontweight="bold", color="#334155")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    top_row = low_firms.iloc[0]
    bot_row = low_firms.iloc[-1]
    res_cnt = int((low_firms["종료PBR"] >= 1.0).sum())
    title_txt = (
        f"그림 21. 초기 저PBR(전원 ROE>0) {len(low_names)}개사 중 {res_cnt}개사만 해소됐고 누적수익률은 "
        f"{bot_row['누적수익률']:+.1f}%~{top_row['누적수익률']:+.1f}%로 갈렸다"
    )
    ax.set_title(title_txt, fontsize=12.6, fontweight="bold", pad=12, color="#0f172a")
    high_note = f"고PBR(≥1.0) 제외: {', '.join(high_names)}" if high_names else "고PBR(≥1.0) 없음"
    fig.text(
        0.5, 0.012,
        f"자료: data/processed/fin_q5_cum_paths.csv | 기간: {start_dt} ~ {end_dt} | {high_note} · 서울보증보험(신규상장) 제외 | 점선은 GA 판매대리점, 회색 띠는 거래 공백(결측)",
        ha="center", fontsize=8.0, color="#64748b",
    )
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.98])
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)


def make_fig22(df_sum: pd.DataFrame, start_dt: str, end_dt: str, out_path: Path):
    base9 = df_sum[df_sum["업태구분"] != "신규상장 원수사(별도)"].copy()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.9), gridspec_kw={"width_ratios": [1.05, 1.1]})
    fig.patch.set_facecolor("white")

    # Left: Initial vs Final PBR across all 10 firms (with separator before new listing)
    n_all = len(df_sum)
    x = np.arange(n_all)
    w = 0.36
    colors_end = []
    for _, r in df_sum.iterrows():
        if r["업태구분"] == "신규상장 원수사(별도)":
            colors_end.append("#64748b")
        elif r["초기PBR"] < 1.0 and r["종료PBR"] >= 1.0:
            colors_end.append("#16a34a")
        elif r["초기PBR"] >= 1.0:
            colors_end.append("#dc2626")
        else:
            colors_end.append("#1e3a8a")

    ax1.bar(x - w / 2, df_sum["초기PBR"], width=w, color="#cbd5e1", edgecolor="#94a3b8", linewidth=0.5, label="초기 PBR (t0)")
    bars2 = ax1.bar(x + w / 2, df_sum["종료PBR"], width=w, color=colors_end, edgecolor="white", linewidth=0.5)
    ax1.axhline(1.0, color="#dc2626", linestyle="--", linewidth=1.6, zorder=4, label="PBR = 1.0 기준선")
    ax1.grid(True, axis="y", linestyle=":", color="#cbd5e1", linewidth=0.8, zorder=0)

    # Separator before 신규상장
    sep_idx = df_sum.index[df_sum["업태구분"] == "신규상장 원수사(별도)"].tolist()
    if sep_idx:
        ax1.axvline(sep_idx[0] - 0.5, color="#64748b", linestyle=":", linewidth=1.2)
        ax1.text(
            sep_idx[0], max(df_sum[["초기PBR", "종료PBR"]].max()) * 1.07,
            "별도\n(신규)", ha="center", va="bottom", fontsize=7.5, color="#475569"
        )

    for idx, b in enumerate(bars2):
        hv = b.get_height()
        ax1.text(b.get_x() + b.get_width() / 2, hv + 0.03, f"{hv:.2f}", ha="center", va="bottom", fontsize=6.9, color="#0f172a", fontweight="bold")

    y_top = max(2.2, float(df_sum[["초기PBR", "종료PBR"]].max().max()) * 1.20)
    ax1.set_ylim(0, y_top)
    ax1.set_xticks(x)
    ax1.set_xticklabels(df_sum["종목명"], rotation=32, ha="right", fontsize=8.4)
    ax1.set_ylabel("확정 PBR (배)", fontsize=9.8, fontweight="bold", color="#334155")
    ax1.set_title("③-A 종목별 초기(t0) vs 종료(t1) PBR (1.0 기준선)", fontsize=11.3, fontweight="bold", pad=10, color="#0f172a")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    leg1 = [
        Patch(facecolor="#cbd5e1", edgecolor="#94a3b8", label="초기 PBR"),
        Patch(facecolor="#1e3a8a", label="종료 PBR(유지)"),
        Patch(facecolor="#16a34a", label="종료 PBR(해소 ≥1.0)"),
        Patch(facecolor="#dc2626", label="종료 PBR(초기 고PBR)"),
        Line2D([0], [0], color="#dc2626", linestyle="--", lw=1.6, label="PBR=1.0"),
    ]
    ax1.legend(handles=leg1, loc="upper left", fontsize=7.5, frameon=True, facecolor="#f8fafc", edgecolor="#e2e8f0")

    # Right: Log decomposition for same-period 9 firms
    x2 = np.arange(len(base9))
    w2 = 0.35
    ax2.bar(x2 - w2 / 2, base9["ln_주가변화"], width=w2, color="#2563eb", label="ln(P1/P0) 주가 변화")
    ax2.bar(x2 + w2 / 2, base9["ln_BPS변화"], width=w2, color="#f59e0b", label="ln(BPS1/BPS0) BPS 변화")
    ax2.scatter(x2, base9["ln_PBR비율"], s=42, marker="D", color="#0f172a", zorder=5, label="ln(PBR1/PBR0) 표 PBR 변화")
    ax2.axhline(0, color="#0f172a", linewidth=1.0, zorder=2)
    ax2.grid(True, axis="y", linestyle=":", color="#cbd5e1", linewidth=0.8, zorder=0)

    vals_all = pd.concat([base9["ln_주가변화"], base9["ln_BPS변화"], base9["ln_PBR비율"]]).dropna()
    ax2.set_ylim(min(-70.0, float(vals_all.min()) - 20.0), max(120.0, float(vals_all.max()) + 22.0))
    ax2.set_xticks(x2)
    ax2.set_xticklabels(base9["종목명"], rotation=32, ha="right", fontsize=8.4)
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.set_ylabel("로그 변화율 (×100, %)", fontsize=9.8, fontweight="bold", color="#334155")
    ax2.set_title("③-B [별도 추가] 동일기간 9개사 PBR 로그 분해 (주가 vs BPS)", fontsize=11.3, fontweight="bold", pad=10, color="#0f172a")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper left", fontsize=7.8, frameon=True, facecolor="#f8fafc", edgecolor="#e2e8f0")

    low9 = base9[base9["초기PBR"] < 1.0]
    res_names = low9[low9["종료PBR"] >= 1.0]["종목명"].tolist()
    res_label = ", ".join(res_names) if res_names else "없음"
    title_txt = f"그림 22. 초기 저PBR {len(low9)}개사 중 해소 종목은 {len(res_names)}개사({res_label})였고 로그 분해로 주가·BPS 요인이 갈렸다"
    fig.suptitle(title_txt, fontsize=12.8, fontweight="bold", y=0.98, color="#0f172a")
    fig.text(
        0.5, 0.012,
        f"자료: data/processed/fin_q5_firm_summary.csv | 기간: {start_dt} ~ {end_dt} | 분해식: [별도 추가] ln(PBR1/PBR0) = ln(P1/P0) - ln(BPS1/BPS0) | 수익률·ln(P1/P0)는 q3_0_daily.csv.gz ret 누적(자본이벤트 보정)",
        ha="center", fontsize=8.0, color="#64748b",
    )
    fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.93])
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)


def main():
    font_name = setup_korean_font()
    print(f"[Font] {font_name}")

    # 1. Load master sector map
    df_map = pd.read_csv(DATA_DIR / "sector_map.csv", dtype={"종목코드": str})
    df_map["종목코드"] = df_map["종목코드"].str.strip().str.zfill(6)
    non_life = df_map[(df_map["업종명"] == "손해보험") & (df_map["종목코드"].str.endswith("0"))].copy()
    codes_set = set(non_life["종목코드"])
    code_to_name = dict(zip(non_life["종목코드"], non_life["종목명"]))

    # 2. Load restored statement panel & verify &#40;E&#41; restoration
    stmt = pd.read_csv(DATA_DIR / "fin_stmt_panel.csv.gz", dtype={"code": str})
    stmt["code"] = stmt["code"].str.strip().str.zfill(6)
    stmt["date"] = norm_dt(stmt["date"])
    stmt["period"] = stmt["period"].astype(str).str.strip()
    stmt["freq"] = stmt["freq"].astype(str).str.strip()
    stmt["is_est"] = pd.to_numeric(stmt["is_est"], errors="coerce").fillna(-1).astype(int)

    est_after = int(((stmt["date"] >= "2025-08-01") & (stmt["is_est"] == 1)).sum())
    if est_after == 0:
        raise RuntimeError("fin_stmt_panel.csv.gz에서 2025-08-01 이후 is_est=1 복원 건수가 0건입니다.")

    # 3. Load daily price file (aligned with fin Q4: q3_0_daily.csv.gz)
    price_file = find_price_file()
    px_raw = pd.read_csv(price_file, dtype=str)
    col_map = {}
    for c in px_raw.columns:
        cl = c.lower().strip()
        if cl in ["code", "종목코드", "ticker"]:
            col_map[c] = "code"
        elif cl in ["date", "날짜", "일자", "dt"]:
            col_map[c] = "date"
        elif cl in ["close", "종가", "adj_close", "수정종가", "price"]:
            if "close" not in col_map.values():
                col_map[c] = "close"
        elif cl in ["ret", "return", "수익률"]:
            col_map[c] = "ret"
    px_raw = px_raw.rename(columns=col_map)
    px_raw["code"] = px_raw["code"].str.strip().str.zfill(6)
    px_raw["date"] = norm_dt(px_raw["date"])
    px_raw["close"] = to_num(px_raw["close"])
    if "ret" in px_raw.columns:
        px_raw["ret"] = to_num(px_raw["ret"])
    else:
        px_raw["ret"] = np.nan
    px = px_raw[
        px_raw["code"].isin(codes_set)
        & px_raw["date"].notna()
        & px_raw["close"].notna()
        & (px_raw["close"] > 0)
    ].copy()
    px = px.sort_values(["code", "date"]).drop_duplicates(["code", "date"]).reset_index(drop=True)

    print(f"[Price] {price_file.name} | 손해보험 {px['code'].nunique()}종목 | {px['date'].min()} ~ {px['date'].max()}")

    # 4. Baseline look-ahead controlled mapping (Q first, is_est=0, first_val backfill)
    panel, n_pre_missing, bf_detail, _ = map_financials(
        px, stmt, codes_set, code_to_name, freq_filter="Q_FIRST", apply_first_backfill=True
    )
    df_sum, df_paths = summarize_firms(panel, pbr_col="PBR", threshold=1.0)
    df_group = build_group_summary(df_sum)

    base9 = df_sum[df_sum["업태구분"] != "신규상장 원수사(별도)"].copy()
    low9 = base9[base9["초기PBR"] < 1.0].copy()
    start_dt = str(base9["시작일"].min())
    end_dt = str(base9["종료일"].max())

    # 5. Sensitivity table (one factor at a time)
    panel_nobf, n_nobf_drop, _, _ = map_financials(
        px, stmt, codes_set, code_to_name, freq_filter="Q_FIRST", apply_first_backfill=False
    )
    sum_nobf, _ = summarize_firms(panel_nobf, pbr_col="PBR", threshold=1.0)
    base9_nobf = sum_nobf[sum_nobf["업태구분"] != "신규상장 원수사(별도)"].copy()

    panel_y, n_y_missing, _, _ = map_financials(
        px, stmt, codes_set, code_to_name, freq_filter="Y_ONLY", apply_first_backfill=True
    )
    sum_y, _ = summarize_firms(panel_y, pbr_col="PBR", threshold=1.0)
    base9_y = sum_y[sum_y["업태구분"] != "신규상장 원수사(별도)"].copy()

    # Check unit ratio of (close / BPS) / reported PBR
    ratio_series = ((panel["close"] / panel["BPS"]) / panel["PBR"]).replace([np.inf, -np.inf], np.nan).dropna()
    ratio_med = float(ratio_series.median()) if len(ratio_series) else np.nan

    sens_rows = [
        sens_row("1. 기준: 동일기간 9개사 (표 PBR, Q우선, t0→t1)", base9, "초기PBR", "종료PBR", 1.0, False, "서울보증보험 제외"),
        sens_row("2. 업태분리: 원수·재보험 7개사만 (GA 제외)", base9[base9["업태구분"] == "원수·재보험(7개사)"], "초기PBR", "종료PBR", 1.0, False, "GA 2사 제외"),
        sens_row("3. 표본확장: 서울보증보험 포함 10개사", df_sum, "초기PBR", "종료PBR", 1.0, False, "신규상장 단기 관측 포함"),
        sens_row("4. 역채움제외: strict backward만 사용", base9_nobf, "초기PBR", "종료PBR", 1.0, False, f"제외 {n_nobf_drop}행"),
        sens_row("5. 재무주기: 연간(Y) 확정 지표만 사용", base9_y, "초기PBR", "종료PBR", 1.0, False, f"역채움 {n_y_missing}행"),
        sens_row("6. PBR대체: 실시간 계산 PBR (close/BPS)", base9, "초기PBR_계산값", "종료PBR_계산값", 1.0, False, f"(close/BPS)/표PBR 중앙값 {ratio_med:.3f}"),
        sens_row("7. 기준선변경: 초기 PBR < 0.8 (9개사)", base9, "초기PBR", "종료PBR", 0.8, False, "기준선 0.8"),
        sens_row("8. 기준선변경: 초기 PBR < 1.2 (9개사)", base9, "초기PBR", "종료PBR", 1.2, False, "기준선 1.2"),
        sens_row("9. 해소판정: 기간 중 1회 이상 PBR>=1.0 돌파 (9개사)", base9, "초기PBR", "종료PBR", 1.0, True, "종료 시점 아닌 기간 내 도달"),
    ]
    df_sens = pd.DataFrame(sens_rows)

    # 6. Audit log
    resid_abs_max = float(base9["ln_분해잔차"].abs().max()) if len(base9) else np.nan
    resid_mean = float(base9["ln_분해잔차"].mean()) if len(base9) else np.nan
    bf_text = ", ".join(f"{code_to_name.get(k, k)}:{v}일" for k, v in sorted(bf_detail.items())) if bf_detail else "없음"
    audit_items = [
        ("price_file", price_file.name),
        ("stmt_is_est_1_after_20250801", est_after),
        ("max_period_filter", MAX_PERIOD),
        ("freq_priority", "Q 우선 (동일 date·period 기준)"),
        ("n_nonlife_common_stocks", len(df_sum)),
        ("n_base_same_period", len(base9)),
        ("n_direct_ins_reins", int((base9["업태구분"] == "원수·재보험(7개사)").sum())),
        ("n_ga", int((base9["업태구분"] == "GA 판매대리점").sum())),
        ("n_new_listing_sep", int((df_sum["업태구분"] == "신규상장 원수사(별도)").sum())),
        ("base9_start_date", start_dt),
        ("base9_end_date", end_dt),
        ("base9_trade_days_min_max", f"{base9['거래일수'].min()}~{base9['거래일수'].max()}"),
        ("pre_first_act_backfilled_rows", n_pre_missing),
        ("pre_first_act_backfilled_detail", bf_text),
        ("low_pbr_lt1_cnt_base9", int(len(low9))),
        ("low_pbr_lt1_pct_base9", round(len(low9) / len(base9) * 100.0, 2)),
        ("high_pbr_ge1_cnt_base9", int((base9["초기PBR"] >= 1.0).sum())),
        ("low_pbr_roe_pos_cnt", int((low9["초기ROE"] > 0).sum())),
        ("low_pbr_roe_nonpos_cnt", int((low9["초기ROE"] <= 0).sum())),
        ("low_pbr_resolved_cnt_end", int((low9["종료PBR"] >= 1.0).sum())),
        ("low_pbr_kept_cnt_end", int((low9["종료PBR"] < 1.0).sum())),
        ("low_pbr_ever_crossed_1_cnt", int(low9["기간중_기준선돌파"].sum())),
        ("calc_vs_reported_pbr_ratio_med", round(ratio_med, 4)),
        ("ln_decomp_resid_mean_pct", round(resid_mean, 2)),
        ("ln_decomp_resid_abs_max_pct", round(resid_abs_max, 2)),
    ]
    df_audit = pd.DataFrame(audit_items, columns=["item", "value"])

    # 7. Save CSVs (utf-8-sig, index=False)
    df_audit.to_csv(DATA_DIR / "fin_q5_data_audit.csv", index=False, encoding="utf-8-sig")
    df_sum.to_csv(DATA_DIR / "fin_q5_firm_summary.csv", index=False, encoding="utf-8-sig")
    df_paths.to_csv(DATA_DIR / "fin_q5_cum_paths.csv", index=False, encoding="utf-8-sig")
    df_group.to_csv(DATA_DIR / "fin_q5_group_summary.csv", index=False, encoding="utf-8-sig")
    df_sens.to_csv(DATA_DIR / "fin_q5_sensitivity.csv", index=False, encoding="utf-8-sig")

    # 8. Save Figures
    make_fig20(df_sum, start_dt, end_dt, FIG_DIR / "fig20_fin_q5_low_pbr_share.png")
    make_fig21(df_sum, df_paths, start_dt, end_dt, FIG_DIR / "fig21_fin_q5_cum_paths.png")
    make_fig22(df_sum, start_dt, end_dt, FIG_DIR / "fig22_fin_q5_pbr_and_decomp.png")

    # 9. Concise terminal summary
    print("\n=== [fin_q5_data_audit] ===")
    print(df_audit.to_string(index=False))

    cols_show = [
        "종목코드", "종목명", "업태구분", "거래일수", "초기결산기", "종료결산기",
        "역채움일수", "초기PBR", "종료PBR", "초기ROE", "종료ROE",
        "초기BPS", "종료BPS", "누적수익률", "2년반뒤상태",
        "기간중_기준선돌파", "최초돌파일", "ln_PBR비율", "ln_주가변화", "ln_BPS변화", "ln_분해잔차",
        "초기PBR_계산값", "종료PBR_계산값",
    ]
    print("\n=== [fin_q5_firm_summary] ===")
    pd.set_option("display.max_columns", 30)
    pd.set_option("display.width", 220)
    print(df_sum[cols_show].to_string(index=False))

    print("\n=== [fin_q5_group_summary] ===")
    print(df_group.to_string(index=False))

    print("\n=== [fin_q5_sensitivity] ===")
    print(df_sens.to_string(index=False))

    print("\n[완료] CSV 5개 + fig20~fig22 생성 완료")


if __name__ == "__main__":
    main()
