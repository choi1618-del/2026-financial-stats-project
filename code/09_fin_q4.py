import os
import re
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
DATA_DIR = Path("data/processed")
FIG_DIR = Path("figures")
DATA_DIR.mkdir(parents=True, exist_ok=True)
FIG_DIR.mkdir(parents=True, exist_ok=True)

MAP_PATH = DATA_DIR / "sector_map.csv"
STMT_PATH = DATA_DIR / "fin_stmt_panel.csv.gz"
EV_PATH = DATA_DIR / "fin_earnings_dates.csv"
GA_CODES = {"211050", "244920"}
NEW_IPO_CODES = {"031210"}  # 서울보증보험
ETF_ETN_SPAC_PAT = re.compile(r"(스팩|SPAC|ETF|ETN)", re.IGNORECASE)

preferred_fonts = [
    "NanumGothic", "NanumBarunGothic", "Noto Sans CJK KR",
    "Noto Sans KR", "Malgun Gothic", "AppleGothic", "UnDotum",
]
installed_fonts = {f.name for f in fm.fontManager.ttflist}
chosen_font = next((f for f in preferred_fonts if f in installed_fonts), None)
if chosen_font:
    plt.rcParams["font.family"] = chosen_font
plt.rcParams["axes.unicode_minus"] = False


def norm_dt(s):
    return pd.to_datetime(
        s.astype(str).str.replace(".", "-", regex=False).str.strip(),
        errors="coerce",
    ).dt.strftime("%Y-%m-%d")


def read_csv_auto(path, dtype=str):
    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return pd.read_csv(path, dtype=dtype, encoding=enc)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path, dtype=dtype, encoding="cp949", errors="replace")


def classify_group(code):
    if code in GA_CODES:
        return "GA 판매대리점 (별도)"
    if code in NEW_IPO_CODES:
        return "신규상장 원수사 (별도)"
    return "주 분석: 원수·재보험 (7개사)"


def short_tag(code):
    if code in GA_CODES:
        return " [GA]"
    if code in NEW_IPO_CODES:
        return " [신규]"
    return ""


def ann_vol(s):
    s = pd.Series(s).dropna()
    return float(s.std(ddof=1) * np.sqrt(252)) if len(s) >= 2 else np.nan


def safe_corr(x, y):
    m = np.isfinite(x) & np.isfinite(y)
    xv, yv = x[m], y[m]
    if len(xv) < 3 or np.std(xv) == 0 or np.std(yv) == 0:
        return (np.nan,) * 6
    pr, pp = stats.pearsonr(xv, yv)
    sr, sp = stats.spearmanr(xv, yv)
    reg = stats.linregress(xv, yv)
    return float(pr), float(pp), float(sr), float(sp), float(reg.slope), float(reg.intercept)


def load_prices(all_codes):
    raw_dir = os.getenv("RAW_DATA_DIR", "").strip()
    hfiles = sorted(Path(raw_dir).glob("*_history.csv")) if raw_dir and Path(raw_dir).is_dir() else []

    if hfiles:
        frames = []
        for fp in hfiles:
            m = re.search(r"(\d{6})", fp.stem)
            fcode = m.group(1) if m else fp.stem
            df = read_csv_auto(fp, dtype=str)
            cmap = {}
            for c in df.columns:
                cl = c.lower().strip()
                if cl in ("code", "종목코드", "ticker"):
                    cmap[c] = "code"
                elif cl in ("date", "날짜", "일자", "dt"):
                    cmap[c] = "date"
                elif cl in ("close", "종가", "price") and "close" not in cmap.values():
                    cmap[c] = "close"
                elif cl in ("mktcap", "marcap", "market_cap", "시가총액", "시총") and "mktcap" not in cmap.values():
                    cmap[c] = "mktcap"
            df = df.rename(columns=cmap)
            if "date" not in df.columns or "close" not in df.columns:
                continue
            if "code" not in df.columns:
                df["code"] = fcode
            df["code"] = df["code"].astype(str).str.strip().str.zfill(6)
            df = df[df["code"].isin(all_codes)]
            if df.empty:
                continue
            cols = ["code", "date", "close"] + (["mktcap"] if "mktcap" in df.columns else [])
            frames.append(df[cols])

        if not frames:
            raise ValueError("RAW_DATA_DIR에서 유효한 보통주 주가 데이터를 찾지 못했습니다.")

        px = pd.concat(frames, ignore_index=True)
        px["date"] = norm_dt(px["date"])
        px["close"] = pd.to_numeric(px["close"].astype(str).str.replace(",", "", regex=False), errors="coerce")
        if "mktcap" in px.columns:
            px["mktcap"] = pd.to_numeric(px["mktcap"].astype(str).str.replace(",", "", regex=False), errors="coerce")
        else:
            px["mktcap"] = np.nan
        px = px[
            (px["date"] >= START_DATE) & (px["date"] <= END_DATE)
            & px["close"].notna() & (px["close"] > 0)
        ].sort_values(["code", "date"]).drop_duplicates(["code", "date"]).reset_index(drop=True)

        px["dt_obj"] = pd.to_datetime(px["date"])
        px["gap_days"] = px.groupby("code")["dt_obj"].diff().dt.days
        px["prev_close"] = px.groupby("code")["close"].shift(1)
        px["prev_cap"] = px.groupby("code")["mktcap"].shift(1)
        px["raw_ret"] = px["close"] / px["prev_close"] - 1.0
        px["shares"] = np.where(px["mktcap"] > 0, px["mktcap"] / px["close"], np.nan)
        px["share_ratio"] = px["shares"] / px.groupby("code")["shares"].shift(1)
        px["cap_ret"] = np.where(px["prev_cap"] > 0, px["mktcap"] / px["prev_cap"] - 1.0, np.nan)

        is_corp = (px["raw_ret"].abs() > 0.25) & ((px["share_ratio"] - 1.0).abs() > 0.10) & px["cap_ret"].notna()
        px["is_corp_event"] = is_corp
        px["ret"] = np.where(is_corp, px["cap_ret"], px["raw_ret"]) * 100.0
        n_gap = int((px["gap_days"] > 10).sum())
        valid = px[px["gap_days"].notna() & (px["gap_days"] <= 10) & px["ret"].notna()].copy()
        n_ext = int((valid["ret"].abs() > 35.0).sum())
        return valid[valid["ret"].abs() <= 35.0].copy(), f"RAW_DATA_DIR ({len(hfiles)} files)", n_gap, n_ext

    fb = DATA_DIR / "q3_0_daily.csv.gz"
    if fb.exists():
        px = pd.read_csv(fb, dtype={"code": str})
        px["code"] = px["code"].astype(str).str.strip().str.zfill(6)
        px["date"] = norm_dt(px["date"])
        px = px[(px["date"] >= START_DATE) & (px["date"] <= END_DATE) & px["code"].isin(all_codes)]
        px = px.sort_values(["code", "date"]).drop_duplicates(["code", "date"]).reset_index(drop=True)
        px["prev_cap"] = pd.to_numeric(
            px["mcap_prev"] if "mcap_prev" in px.columns else px.groupby("code")["mktcap"].shift(1),
            errors="coerce",
        )
        px["ret"] = pd.to_numeric(px["ret"], errors="coerce")
        valid_ret = px["ret"].dropna()
        if len(valid_ret) > 0 and valid_ret.abs().median() < 0.2:
            px["ret"] = px["ret"] * 100.0
        px["is_corp_event"] = False
        n_gap = int((px["gap_days"] > 10).sum()) if "gap_days" in px.columns else 0
        valid = px[px["ret"].notna()].copy()
        if "gap_days" in valid.columns:
            valid = valid[valid["gap_days"] <= 10].copy()
        n_ext = int((valid["ret"].abs() > 35.0).sum())
        return valid[valid["ret"].abs() <= 35.0].copy(), str(fb), n_gap, n_ext

    raise FileNotFoundError("RAW_DATA_DIR(*_history.csv)와 data/processed/q3_0_daily.csv.gz를 모두 찾지 못했습니다.")


def map_dr(px_df, stmt_df, y_only=False):
    act = stmt_df[stmt_df["is_est"] == 0].copy()
    if y_only:
        act = act[act["freq"] == "Y"].copy()
    act["debt_ratio"] = pd.to_numeric(act["부채비율"].astype(str).str.replace(",", "", regex=False), errors="coerce")
    act = act[act["debt_ratio"].notna() & np.isfinite(act["debt_ratio"])].copy()
    act["freq_rank"] = act["freq"].map({"Q": 1, "Y": 2}).fillna(3)
    act = act.sort_values(["code", "date", "period", "freq_rank"], ascending=[True, True, False, True])
    ad = act.drop_duplicates(["code", "date"], keep="first")[["code", "date", "period", "debt_ratio"]].copy()
    ad["dt_obj"] = pd.to_datetime(ad["date"])
    left = px_df.copy()
    left["dt_obj"] = pd.to_datetime(left["date"])
    left = left.sort_values(["dt_obj", "code"]).reset_index(drop=True)
    right = ad[["code", "dt_obj", "period", "debt_ratio"]].sort_values(["dt_obj", "code"]).reset_index(drop=True)
    return pd.merge_asof(left, right, on="dt_obj", by="code", direction="backward")


def split_med(df_sub, dr_col="debt_ratio", fixed_init=False):
    d = df_sub.copy()
    if fixed_init:
        d["_dr_use"] = d["code"].map(d.sort_values("date").groupby("code")[dr_col].first().to_dict())
    else:
        d["_dr_use"] = d[dr_col]
    d = d[d["_dr_use"].notna()].copy()
    d["_med"] = d.groupby("date")["_dr_use"].transform("median")
    d["dr_group"] = np.where(d["_dr_use"] >= d["_med"], "고부채 상위군", "저부채 하위군")
    return d


# 1. 마스터 · 재무 · 발표일 · 주가 로드
df_map = pd.read_csv(MAP_PATH, dtype={"종목코드": str})
df_map = df_map[df_map["업종명"] != "업종별"].copy()
df_map["종목코드"] = df_map["종목코드"].astype(str).str.strip().str.zfill(6)
df_map["종목명"] = df_map["종목명"].astype(str).str.strip()
df_common = df_map[
    df_map["종목코드"].str.match(r"^\d{5}0$")
    & (~df_map["종목명"].str.contains(ETF_ETN_SPAC_PAT, na=False, regex=True))
].copy()
all_codes = set(df_common["종목코드"])
non_life = df_common[df_common["업종명"] == "손해보험"].copy()
codes_set = set(non_life["종목코드"])
code_to_name = dict(zip(non_life["종목코드"], non_life["종목명"]))

stmt = pd.read_csv(STMT_PATH, dtype={"code": str})
stmt["code"] = stmt["code"].astype(str).str.strip().str.zfill(6)
stmt = stmt[stmt["code"].isin(codes_set)].copy()
stmt["date"] = norm_dt(stmt["date"])
stmt["period"] = stmt["period"].astype(str).str.strip()
n_est_after = int(((stmt["date"] >= "2025-08-01") & (stmt["is_est"] == 1)).sum())
if n_est_after == 0:
    raise ValueError("2025-08-01 이후 is_est=1 행이 0건입니다.")

ev_dates_set = set()
if EV_PATH.exists():
    ev_df = pd.read_csv(EV_PATH, dtype={"종목코드": str})
    ev_df["종목코드"] = ev_df["종목코드"].astype(str).str.strip().str.zfill(6)
    ev_df = ev_df[ev_df["종목코드"].isin(codes_set)].copy()
    dcol = "변경일" if "변경일" in ev_df.columns else "실적발표일(표변경일)"
    ev_df["cdt"] = norm_dt(ev_df[dcol])
    for _, r in ev_df.dropna(subset=["종목코드", "cdt"]).iterrows():
        ev_dates_set.add((r["종목코드"], r["cdt"]))

px_all, price_source, n_gap_gt10, n_ext_gt35 = load_prices(all_codes)
mv = px_all[px_all["prev_cap"].notna() & (px_all["prev_cap"] > 0)].copy()
mv["w_ret"] = mv["ret"] * mv["prev_cap"]
mkt_daily = mv.groupby("date", as_index=False).agg(
    w_sum=("w_ret", "sum"), cap_sum=("prev_cap", "sum"), n_mkt_stocks=("code", "count")
)
mkt_daily["mkt_ret"] = mkt_daily["w_sum"] / mkt_daily["cap_sum"]
mkt_daily = mkt_daily[["date", "mkt_ret", "n_mkt_stocks"]].sort_values("date").reset_index(drop=True)

px_nl = px_all[px_all["code"].isin(codes_set)].copy().reset_index(drop=True)
n_nl_corp = int(px_nl["is_corp_event"].sum())
nl_corp_list = px_nl[px_nl["is_corp_event"]][["code", "date"]].values.tolist()

# 2. 확정 부채비율 backward 매핑 · 시장 급락 구간 정의
panel_raw = map_dr(px_nl, stmt, y_only=False)
n_miss_dr = int(panel_raw["debt_ratio"].isna().sum())
panel = panel_raw[panel_raw["debt_ratio"].notna()].copy()
panel = pd.merge(panel, mkt_daily[["date", "mkt_ret"]], on="date", how="inner")
panel["ex_ret"] = panel["ret"] - panel["mkt_ret"]
panel["종목명"] = panel["code"].map(code_to_name)
panel["분석구분"] = panel["code"].map(classify_group)
panel = panel.sort_values(["code", "date"]).reset_index(drop=True)

panel_y = map_dr(px_nl, stmt, y_only=True)
panel = pd.merge(
    panel,
    panel_y[["code", "date", "debt_ratio"]].rename(columns={"debt_ratio": "debt_ratio_y"}),
    on=["code", "date"], how="left",
)

dt_list = sorted(panel["date"].unique())
dt_idx = {d: i for i, d in enumerate(dt_list)}
ev_win = set()
for c_ev, d_ev in ev_dates_set:
    if d_ev in dt_idx:
        idx = dt_idx[d_ev]
        for off in (-1, 0, 1):
            if 0 <= idx + off < len(dt_list):
                ev_win.add((c_ev, dt_list[idx + off]))
panel["is_ev_window"] = [(c, d) in ev_win for c, d in zip(panel["code"], panel["date"])]

mkt_panel = panel[["date", "mkt_ret"]].drop_duplicates().sort_values("date")
q10_th = float(mkt_panel["mkt_ret"].quantile(0.10))
q05_th = float(mkt_panel["mkt_ret"].quantile(0.05))
q90_th = float(mkt_panel["mkt_ret"].quantile(0.90))
abs90_th = float(mkt_panel["mkt_ret"].abs().quantile(0.90))
panel["regime"] = np.where(panel["mkt_ret"] <= q10_th, "급락 구간 (하위 10%)", "보통 구간 (상위 90%)")

# 3. 종목별 요약 및 상관·회귀
firm_rows = []
for (c, nm, grp), g in panel.groupby(["code", "종목명", "분석구분"]):
    g = g.sort_values("date")
    gn = g[g["regime"] == "보통 구간 (상위 90%)"]
    gc = g[g["regime"] == "급락 구간 (하위 10%)"]
    va, vn, vc = ann_vol(g["ret"]), ann_vol(gn["ret"]), ann_vol(gc["ret"])
    wealth = (1.0 + g["ret"] / 100.0).cumprod()
    firm_rows.append({
        "종목코드": c, "종목명": nm, "분석구분": grp,
        "관측시작일": str(g["date"].iloc[0]), "관측종료일": str(g["date"].iloc[-1]),
        "거래일수": int(len(g)), "초기결산기": str(g["period"].iloc[0]), "최종결산기": str(g["period"].iloc[-1]),
        "초기부채비율(%)": round(float(g["debt_ratio"].iloc[0]), 1),
        "최종부채비율(%)": round(float(g["debt_ratio"].iloc[-1]), 1),
        "평균부채비율(%)": round(float(g["debt_ratio"].mean()), 1),
        "최소부채비율(%)": round(float(g["debt_ratio"].min()), 1),
        "최대부채비율(%)": round(float(g["debt_ratio"].max()), 1),
        "연율화변동성(%)": round(va, 2),
        "누적수익률(%)": round((float(wealth.iloc[-1]) - 1.0) * 100.0, 2),
        "최대낙폭MDD(%)": round(float(((wealth / wealth.cummax()) - 1.0).min() * 100.0), 2),
        "보통구간_일수": int(len(gn)), "보통구간_변동성(%)": round(vn, 2),
        "급락구간_일수": int(len(gc)), "급락구간_변동성(%)": round(vc, 2),
        "변동성배율(급락/보통)": round(vc / vn, 2) if (pd.notna(vn) and vn > 0) else np.nan,
        "급락일_평균수익률(%)": round(float(gc["ret"].mean()), 2) if len(gc) else np.nan,
        "급락일_공시겹침수": int(gc["is_ev_window"].sum()),
    })
df_firm = pd.DataFrame(firm_rows)
df_firm["_ord"] = df_firm["분석구분"].map(
    {"주 분석: 원수·재보험 (7개사)": 0, "신규상장 원수사 (별도)": 1, "GA 판매대리점 (별도)": 2}
)
df_firm = df_firm.sort_values(["_ord", "평균부채비율(%)"], ascending=[True, False]).drop(columns="_ord").reset_index(drop=True)

corr_rows = []
for sname, sub_f in [
    ("주 분석: 원수·재보험 (7개사)", df_firm[df_firm["분석구분"] == "주 분석: 원수·재보험 (7개사)"]),
    ("원수·재보험 전체 (8개사, 서울보증 포함)", df_firm[df_firm["분석구분"] != "GA 판매대리점 (별도)"]),
    ("전체 (10개사, GA 포함)", df_firm),
]:
    for xc in ("평균부채비율(%)", "초기부채비율(%)", "최종부채비율(%)"):
        for yc in ("연율화변동성(%)", "최대낙폭MDD(%)", "급락구간_변동성(%)"):
            pr, pp, sr, sp, sl, ic = safe_corr(sub_f[xc].values, sub_f[yc].values)
            corr_rows.append({
                "표본": sname, "종목수": int(len(sub_f)), "설명변수": xc, "반응변수": yc,
                "pearson_r": round(pr, 4) if pd.notna(pr) else np.nan,
                "pearson_p": round(pp, 4) if pd.notna(pp) else np.nan,
                "spearman_rho": round(sr, 4) if pd.notna(sr) else np.nan,
                "spearman_p": round(sp, 4) if pd.notna(sp) else np.nan,
                "slope": round(sl, 6) if pd.notna(sl) else np.nan,
                "intercept": round(ic, 4) if pd.notna(ic) else np.nan,
            })
df_corr = pd.DataFrame(corr_rows)

# 4. 급락 vs 보통 구간 요약 · 민감도 (검정값은 CSV 내부 확인용)
main_7 = panel[panel["분석구분"] == "주 분석: 원수·재보험 (7개사)"].copy()
no_ga_8 = panel[panel["분석구분"] != "GA 판매대리점 (별도)"].copy()
main_panel = split_med(main_7, "debt_ratio", False)
print("=== [점검] 주 분석 7개사 일별 고부채/저부채 그룹 편입 일수 ===")
print(main_panel.groupby(["종목명", "dr_group"]).size().unstack(fill_value=0).to_string())

regime_rows = []
for reg in ("보통 구간 (상위 90%)", "급락 구간 (하위 10%)"):
    ms = mkt_panel[mkt_panel["mkt_ret"] <= q10_th] if "급락" in reg else mkt_panel[mkt_panel["mkt_ret"] > q10_th]
    mv_ann = ann_vol(ms["mkt_ret"])
    for grp in ("고부채 상위군", "저부채 하위군"):
        g = main_panel[(main_panel["regime"] == reg) & (main_panel["dr_group"] == grp)]
        gn = g[~g["is_ev_window"]]
        regime_rows.append({
            "시장구간": reg, "부채그룹": grp, "거래일수": int(g["date"].nunique()), "관측치수": int(len(g)),
            "시장연율화변동성(%)": round(mv_ann, 2), "일평균수익률(%)": round(float(g["ret"].mean()), 3),
            "연율화변동성_풀링(%)": round(ann_vol(g["ret"]), 2),
            "연율화변동성_종목평균(%)": round(float(g.groupby("code")["ret"].apply(ann_vol).mean()), 2),
            "하방5%VaR(%)": round(float(g["ret"].quantile(0.05)), 2),
            "공시제외_관측치수": int(len(gn)), "공시제외_일평균(%)": round(float(gn["ret"].mean()), 3),
            "공시제외_변동성(%)": round(ann_vol(gn["ret"]), 2), "시장차감_변동성(%)": round(ann_vol(g["ex_ret"]), 2),
        })
df_regime = pd.DataFrame(regime_rows)


def eval_contrast(label, df_sub, mask_fn, ret_col="ret", dr_col="debt_ratio", fixed_init=False, excl_ev=False):
    d = split_med(df_sub, dr_col=dr_col, fixed_init=fixed_init)
    if excl_ev:
        d = d[~d["is_ev_window"]].copy()
    sub = d[mask_fn(d)].copy()
    hi = sub[sub["dr_group"] == "고부채 상위군"][ret_col].dropna()
    lo = sub[sub["dr_group"] == "저부채 하위군"][ret_col].dropna()
    if len(hi) < 5 or len(lo) < 5:
        return None
    vh, vl = ann_vol(hi), ann_vol(lo)
    _, lp = stats.levene(hi, lo, center="median")
    daily = sub.groupby(["date", "dr_group"])[ret_col].mean().unstack().dropna()
    if len(daily) >= 3 and "고부채 상위군" in daily.columns and "저부채 하위군" in daily.columns:
        _, tp = stats.ttest_rel(daily["고부채 상위군"], daily["저부채 하위군"])
        _, mp = stats.mannwhitneyu(hi, lo, alternative="two-sided")
        mdiff = float((daily["고부채 상위군"] - daily["저부채 하위군"]).mean())
    else:
        tp, mp, mdiff = np.nan, np.nan, np.nan
    return {
        "민감도구분": label, "거래일수": int(sub["date"].nunique()),
        "고부채_n": int(len(hi)), "저부채_n": int(len(lo)),
        "고부채_변동성(%)": round(vh, 2), "저부채_변동성(%)": round(vl, 2),
        "변동성격차(%p)": round(vh - vl, 2),
        "변동성비율(고/저)": round(vh / vl, 2) if vl > 0 else np.nan,
        "Levene_p": round(float(lp), 4),
        "고부채_일평균(%)": round(float(hi.mean()), 3), "저부채_일평균(%)": round(float(lo.mean()), 3),
        "일별평균격차(%p)": round(mdiff, 3) if pd.notna(mdiff) else np.nan,
        "대응t_p": round(float(tp), 4) if pd.notna(tp) else np.nan,
        "MWU_p": round(float(mp), 4) if pd.notna(mp) else np.nan,
    }


sens_list = [
    eval_contrast("기준: 급락일 하위 10% (7개사)", main_7, lambda d: d["mkt_ret"] <= q10_th),
    eval_contrast("비교: 보통일 상위 90% (7개사)", main_7, lambda d: d["mkt_ret"] > q10_th),
    eval_contrast("극단 급락: 하위 5% (7개사)", main_7, lambda d: d["mkt_ret"] <= q05_th),
    eval_contrast("양방향 충격일: |Rm| 상위 10% (7개사)", main_7, lambda d: d["mkt_ret"].abs() >= abs90_th),
    eval_contrast("비대칭 점검: 급등일 상위 10% (7개사)", main_7, lambda d: d["mkt_ret"] >= q90_th),
    eval_contrast("공시 ±1일 제외: 급락일 하위 10% (7개사)", main_7, lambda d: d["mkt_ret"] <= q10_th, excl_ev=True),
    eval_contrast("시장차감 수익률(r-Rm): 급락일 하위 10% (7개사)", main_7, lambda d: d["mkt_ret"] <= q10_th, ret_col="ex_ret"),
    eval_contrast("연간(Y) 부채비율 기준: 급락일 하위 10% (7개사)", main_7, lambda d: d["mkt_ret"] <= q10_th, dr_col="debt_ratio_y"),
    eval_contrast("초기 고정 부채비율 기준: 급락일 하위 10% (7개사)", main_7, lambda d: d["mkt_ret"] <= q10_th, fixed_init=True),
    eval_contrast("표본 확장: 서울보증 포함 8개사 급락일 하위 10%", no_ga_8, lambda d: d["mkt_ret"] <= q10_th),
    eval_contrast("표본 확장: GA 포함 10개사 급락일 하위 10%", panel, lambda d: d["mkt_ret"] <= q10_th),
]
df_sens = pd.DataFrame([x for x in sens_list if x is not None])

c7_vol = df_corr[(df_corr["표본"] == "주 분석: 원수·재보험 (7개사)") & (df_corr["설명변수"] == "평균부채비율(%)") & (df_corr["반응변수"] == "연율화변동성(%)")].iloc[0]
c7_mdd = df_corr[(df_corr["표본"] == "주 분석: 원수·재보험 (7개사)") & (df_corr["설명변수"] == "평균부채비율(%)") & (df_corr["반응변수"] == "최대낙폭MDD(%)")].iloc[0]
mkt_all_vol = ann_vol(mkt_panel["mkt_ret"])
nl7_mean_vol = float(df_firm[df_firm["분석구분"] == "주 분석: 원수·재보험 (7개사)"]["연율화변동성(%)"].mean())

df_audit = pd.DataFrame([
    ("start_date", START_DATE), ("end_date", END_DATE), ("price_source", price_source),
    ("is_est_1_after_20250801", n_est_after), ("n_mkt_stocks_mean", round(float(mkt_daily["n_mkt_stocks"].mean()), 1)),
    ("n_gap_gt10_dropped_all", n_gap_gt10), ("n_extreme_gt35_dropped_all", n_ext_gt35),
    ("n_nonlife_corp_actions", n_nl_corp), ("nonlife_corp_actions_list", str(nl_corp_list)),
    ("n_missing_before_first_dr", n_miss_dr), ("n_trade_days_panel", int(mkt_panel["date"].nunique())),
    ("n_crash_days_q10", int((mkt_panel["mkt_ret"] <= q10_th).sum())),
    ("n_normal_days_q90", int((mkt_panel["mkt_ret"] > q10_th).sum())),
    ("q10_thresh_pct", round(q10_th, 3)), ("q05_thresh_pct", round(q05_th, 3)),
    ("q90_thresh_pct", round(q90_th, 3)), ("abs90_thresh_pct", round(abs90_th, 3)),
    ("mkt_ann_vol_all_pct", round(mkt_all_vol, 2)), ("main7_mean_ann_vol_pct", round(nl7_mean_vol, 2)),
    ("main7_pearson_r_dr_vol", c7_vol["pearson_r"]), ("main7_pearson_p_dr_vol", c7_vol["pearson_p"]),
    ("main7_spearman_rho_dr_vol", c7_vol["spearman_rho"]), ("main7_spearman_p_dr_vol", c7_vol["spearman_p"]),
    ("main7_pearson_r_dr_mdd", c7_mdd["pearson_r"]), ("main7_spearman_rho_dr_mdd", c7_mdd["spearman_rho"]),
    ("n_ev_overlap_crash_main7", int(main_panel[main_panel["regime"] == "급락 구간 (하위 10%)"]["is_ev_window"].sum())),
    ("n_ev_overlap_normal_main7", int(main_panel[main_panel["regime"] == "보통 구간 (상위 90%)"]["is_ev_window"].sum())),
], columns=["item", "value"])

df_audit.to_csv(DATA_DIR / "fin_q4_data_audit.csv", index=False, encoding="utf-8-sig")
df_firm.to_csv(DATA_DIR / "fin_q4_firm_summary.csv", index=False, encoding="utf-8-sig")
df_corr.to_csv(DATA_DIR / "fin_q4_corr_stats.csv", index=False, encoding="utf-8-sig")
df_regime.to_csv(DATA_DIR / "fin_q4_regime_summary.csv", index=False, encoding="utf-8-sig")
df_sens.to_csv(DATA_DIR / "fin_q4_sensitivity.csv", index=False, encoding="utf-8-sig")

# 5. 정적 그림 2장 (단일축 · 문장형 제목 · 기준선 · 하단 출처)
foot = (
    f"자료: fin_stmt_panel.csv.gz(확정 부채비율 backward 매핑) + {price_source} | "
    f"기간: {mkt_panel['date'].iloc[0]}~{mkt_panel['date'].iloc[-1]} ({int(mkt_panel['date'].nunique())}거래일) | "
    f"주 분석 원수·재보험 7개사 (서울보증보험·GA 2사 별도 표시)"
)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.6, 5.8))
grp_style = {
    "주 분석: 원수·재보험 (7개사)": ("#1e3a8a", "o", 95, "full"),
    "신규상장 원수사 (별도)": ("#64748b", "s", 85, "none"),
    "GA 판매대리점 (별도)": ("#dc2626", "D", 85, "none"),
}
for ax, ycol, ylabel, bval, blbl, rv, rhov, sl, ic in [
    (ax1, "연율화변동성(%)", "연율화 수익률 변동성 (%)", mkt_all_vol, f"시장 전체 변동성 ({mkt_all_vol:.1f}%)",
     c7_vol["pearson_r"], c7_vol["spearman_rho"], c7_vol["slope"], c7_vol["intercept"]),
    (ax2, "최대낙폭MDD(%)", "최대낙폭 MDD (%)",
     float(df_firm[df_firm["분석구분"] == "주 분석: 원수·재보험 (7개사)"]["최대낙폭MDD(%)"].mean()),
     "원수·재보험 7개사 평균 MDD", c7_mdd["pearson_r"], c7_mdd["spearman_rho"], c7_mdd["slope"], c7_mdd["intercept"]),
]:
    for grp, (col, mk, sz, fs) in grp_style.items():
        sub = df_firm[df_firm["분석구분"] == grp]
        if sub.empty:
            continue
        ax.errorbar(
            sub["평균부채비율(%)"], sub[ycol],
            xerr=[sub["평균부채비율(%)"] - sub["최소부채비율(%)"], sub["최대부채비율(%)"] - sub["평균부채비율(%)"]],
            fmt="none", ecolor=col, alpha=0.28, elinewidth=1.6, capsize=3, zorder=1,
        )
        ax.scatter(
            sub["평균부채비율(%)"], sub[ycol], s=sz, marker=mk,
            facecolors=col if fs == "full" else "none", edgecolors=col, linewidths=1.8, label=grp, zorder=3,
        )
        for _, r in sub.iterrows():
            ax.annotate(
                f"{r['종목명']}{short_tag(r['종목코드'])}",
                (r["평균부채비율(%)"], r[ycol]), xytext=(5, 4), textcoords="offset points", fontsize=8.0, color="#1e293b",
            )
    if pd.notna(sl) and pd.notna(ic):
        sub7 = df_firm[df_firm["분석구분"] == "주 분석: 원수·재보험 (7개사)"]
        xs = np.linspace(sub7["평균부채비율(%)"].min() * 0.9, sub7["평균부채비율(%)"].max() * 1.05, 50)
        ax.plot(xs, ic + sl * xs, color="#1e3a8a", ls="--", lw=1.4, alpha=0.75, label=f"7개사 추세선 (r={rv:.2f}, ρ={rhov:.2f})")
    ax.axhline(bval, color="#059669", ls=":", lw=1.3, label=blbl)
    ax.set_xlabel("평균 부채비율 (%, 가로선은 기간 최소~최대 범위)")
    ax.set_ylabel(ylabel)
    ax.grid(True, ls=":", alpha=0.5)
    ax.legend(fontsize=7.8, loc="best")
ax1.set_title("부채비율 vs 연율화 수익률 변동성 (주지표)", fontsize=10.8, fontweight="bold")
ax2.set_title("부채비율 vs 최대낙폭 MDD (보조 지표)", fontsize=10.8, fontweight="bold")
dw = "양(+)" if c7_vol["pearson_r"] >= 0 else "음(-)"
fig.suptitle(
    f"그림 18. 원수·재보험 7개사에서 부채비율과 연율화 변동성은 {dw}의 상관(r={c7_vol['pearson_r']:.2f}, ρ={c7_vol['spearman_rho']:.2f})을 보였다",
    fontsize=12.0, fontweight="bold", y=0.98,
)
fig.text(0.5, 0.01, foot, ha="center", fontsize=8.2, color="#475569")
fig.tight_layout(rect=[0, 0.035, 1, 0.935])
fig.savefig(FIG_DIR / "fig18_fin_q4_dr_vs_vol.png", dpi=200)
plt.close(fig)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.8, 6.0), gridspec_kw={"width_ratios": [1.0, 1.25]})
regs = ["보통 구간 (상위 90%)", "급락 구간 (하위 10%)"]
xr, w = np.arange(len(regs)), 0.34
hi_rows = [df_regime[(df_regime["시장구간"] == rg) & (df_regime["부채그룹"] == "고부채 상위군")].iloc[0] for rg in regs]
lo_rows = [df_regime[(df_regime["시장구간"] == rg) & (df_regime["부채그룹"] == "저부채 하위군")].iloc[0] for rg in regs]
ax1.bar(xr - w/2, [r["연율화변동성_풀링(%)"] for r in hi_rows], width=w, color="#dc2626", alpha=0.88, label="고부채 상위군 (4개사, 전체)")
ax1.bar(xr + w/2, [r["연율화변동성_풀링(%)"] for r in lo_rows], width=w, color="#2563eb", alpha=0.88, label="저부채 하위군 (3개사, 전체)")
ax1.scatter(xr - w/2, [r["공시제외_변동성(%)"] for r in hi_rows], color="#0f172a", marker="D", s=42, zorder=5, label="공시 ±1일 제외 변동성")
ax1.scatter(xr + w/2, [r["공시제외_변동성(%)"] for r in lo_rows], color="#0f172a", marker="D", s=42, zorder=5)
for i, r in enumerate(hi_rows):
    ax1.hlines(r["시장연율화변동성(%)"], i - 0.42, i + 0.42, colors="#059669", linestyles="--", lw=1.8, label="시장 연율화 변동성" if i == 0 else None)
    ax1.text(i - w/2, r["연율화변동성_풀링(%)"] + 1.0, f"{r['연율화변동성_풀링(%)']:.1f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
for i, r in enumerate(lo_rows):
    ax1.text(i + w/2, r["연율화변동성_풀링(%)"] + 1.0, f"{r['연율화변동성_풀링(%)']:.1f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold")
ax1.set_xticks(xr)
ax1.set_xticklabels([
    f"보통 구간 (상위 90%)\n(n={hi_rows[0]['거래일수']}일)",
    f"급락 구간 (하위 10%)\n(n={hi_rows[1]['거래일수']}일, Rm≤{q10_th:.2f}%)",
], fontsize=9.0)
ax1.set_ylabel("연율화 변동성 (%)")
ax1.set_title("원수·재보험 7개사 부채 그룹별 변동성", fontsize=10.8, fontweight="bold")
ax1.grid(axis="y", ls=":", alpha=0.5)
ax1.legend(fontsize=7.8, loc="upper left")

plot_f = df_firm.copy().reset_index(drop=True)
y_pos = np.arange(len(plot_f))[::-1]
for idx, r in plot_f.iterrows():
    yp = y_pos[idx]
    ax2.plot([r["보통구간_변동성(%)"], r["급락구간_변동성(%)"]], [yp, yp], color="#94a3b8", lw=2.0, zorder=1)
    ax2.scatter(r["보통구간_변동성(%)"], yp, color="#2563eb", s=65, zorder=3, label="보통 구간 (상위 90%)" if idx == 0 else None)
    ax2.scatter(r["급락구간_변동성(%)"], yp, color="#dc2626", s=65, zorder=3, label="급락 구간 (하위 10%)" if idx == 0 else None)
    ax2.text(
        max(r["보통구간_변동성(%)"], r["급락구간_변동성(%)"]) + 1.2, yp,
        f"{r['급락구간_변동성(%)']:.1f}% ({r['변동성배율(급락/보통)']:.2f}배)", va="center", fontsize=7.8, color="#334155",
    )
ax2.axhline((plot_f["분석구분"] != "주 분석: 원수·재보험 (7개사)").sum() - 0.5, color="#475569", ls="--", lw=1.0)
ax2.set_yticks(y_pos)
ax2.set_yticklabels([f"{r['종목명']}{short_tag(r['종목코드'])} ({r['평균부채비율(%)']:.0f}%)" for _, r in plot_f.iterrows()], fontsize=8.6)
ax2.set_xlabel("연율화 변동성 (%)")
ax2.set_xlim(left=0, right=float(np.nanmax(plot_f[["보통구간_변동성(%)", "급락구간_변동성(%)"]].to_numpy())) * 1.28)
ax2.set_title("종목별 보통 → 급락 구간 변동성 이동 (괄호=평균 부채비율)", fontsize=10.8, fontweight="bold")
ax2.grid(axis="x", ls=":", alpha=0.5)
ax2.legend(fontsize=8.2, loc="lower right")
chi, clo = hi_rows[1]["연율화변동성_풀링(%)"], lo_rows[1]["연율화변동성_풀링(%)"]
fig.suptitle(
    f"그림 19. 급락 구간(하위 10%)에서 고부채 상위군 변동성({chi:.1f}%)은 저부채 하위군({clo:.1f}%)보다 {'더 컸다' if chi > clo else '더 작았다'}",
    fontsize=12.0, fontweight="bold", y=0.98,
)
fig.text(0.5, 0.01, foot + " | 좌·우 패널은 모두 연율화 변동성(%) 단일축", ha="center", fontsize=8.2, color="#475569")
fig.tight_layout(rect=[0, 0.035, 1, 0.935])
fig.savefig(FIG_DIR / "fig19_fin_q4_regime_vol.png", dpi=200)
plt.close(fig)
print(f"[완료] 가격 출처: {price_source} | 급락일(Q10≤{q10_th:.2f}%): {int((mkt_panel['mkt_ret']<=q10_th).sum())}일 | CSV 5개, 그림 2장")
