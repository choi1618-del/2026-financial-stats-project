"""
공통 질문 1: 시가총액 순위는 2년 반 동안 얼마나 바뀌었는가? (보고서 최종본)

주요 설계:
- 단독 종목 CSV(*_history.csv)에서 끝자리 '0'인 6자리 코드 중,
  분석 기간 내 시가총액순위가 1회 이상 존재하는 보통주만 로드
  (ETF·리츠·인프라펀드 등 시가총액순위 전체 결측 1,069개 계열 제외,
   합병·상장폐지된 미등재 보통주는 유지해 생존편향 방지)
- 액면분할·병합 불변인 시가총액 기준 윈도우 중앙값 사용
  (목표: 출발 ±10거래일 / 마감 직전 20거래일, 데이터 첫날 절단분은 실제 일수 명시)
- 출발/마감 각 시점 상장 전체 보통주에서 독립 순위 산출 후 외부 결합
- 상위 30위 잔류 수 기준선: 순위 유지력이 0이라고 가정한 무작위 재배치(초기하분포)
  X ~ Hypergeometric(N1, K, 30), E[X] = 30 * (K / N1)
- 업종별 순위 이동 크기: 로그 순위 변동폭(|ΔlnRank|) 중앙값과 전체 보통주 중앙값 비교
- 민감도 분석(척도·시점·Top N·최소 업종 크기) 및 보고서용 PNG 2종·중간 CSV 6종 생성

실행 방법:
  1) .env 파일에 RAW_DATA_DIR=<종목별 history CSV 폴더 경로> 설정
  2) data/processed/sector_map.csv 준비
  3) 저장소 루트에서: python3 code/01_q1_rank.py
"""

from __future__ import annotations

import os
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # 서버(비GUI) 환경 대응
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
import numpy as np
import pandas as pd
from scipy.stats import hypergeom, spearmanr

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None


# ---------------------------------------------------------------------------
# 1. 경로 및 분석 파라미터 설정
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_env_fallback(env_path: Path) -> None:
    """python-dotenv 미설치 환경에서도 .env의 KEY=VALUE를 읽어온다."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


env_file = PROJECT_ROOT / ".env"
if load_dotenv is not None and env_file.exists():
    load_dotenv(env_file)
else:
    load_env_fallback(env_file)

RAW_DATA_DIR_STR = os.environ.get("RAW_DATA_DIR", "").strip()
if not RAW_DATA_DIR_STR:
    raise RuntimeError(
        "환경변수 RAW_DATA_DIR가 비어 있습니다. "
        ".env.example을 .env로 복사한 뒤 RAW_DATA_DIR를 지정해 주세요."
    )
RAW_DATA_DIR = Path(RAW_DATA_DIR_STR)
if not RAW_DATA_DIR.exists():
    raise FileNotFoundError(f"RAW_DATA_DIR 경로를 찾을 수 없습니다: {RAW_DATA_DIR}")

SECTOR_MAP_PATH = PROJECT_ROOT / "data" / "processed" / "sector_map.csv"
if not SECTOR_MAP_PATH.exists():
    raise FileNotFoundError(
        f"업종 매핑 파일이 없습니다: {SECTOR_MAP_PATH}\n"
        "data/processed/sector_map.csv 위치에 복사해 주세요."
    )

OUT_DATA_DIR = PROJECT_ROOT / "data" / "processed"
OUT_FIG_DIR = PROJECT_ROOT / "figures"
OUT_DATA_DIR.mkdir(parents=True, exist_ok=True)
OUT_FIG_DIR.mkdir(parents=True, exist_ok=True)

TARGET_START_DATE = "2024-04-15"
TARGET_END_DATE = "2026-09-01"
COV_RATIO_MIN = 0.70          # 거래일 유효 종목 수 중앙값의 70% 미만 날짜 제외
MIN_WIN_OBS = 3               # 기준 윈도우 내 최소 관측일 수
MIN_SECTOR_SIZE = 5           # 업종별 순위 이동 기본 최소 종목 수
TOP_N_MAIN = 30
UNMAPPED_LABEL = "업종미매핑(상폐·신규)"


# ---------------------------------------------------------------------------
# 2. 유틸리티 함수
# ---------------------------------------------------------------------------
def configure_korean_font() -> str:
    """설치된 한글 글꼴을 자동 선택하고 음수 부호 깨짐을 방지한다."""
    candidates = [
        "NanumGothic",
        "NanumBarunGothic",
        "Noto Sans CJK KR",
        "Noto Sans KR",
        "Malgun Gothic",
        "AppleGothic",
        "UnDotum",
        "DejaVu Sans",
    ]
    installed = {f.name for f in fm.fontManager.ttflist}
    chosen = "DejaVu Sans"
    for name in candidates:
        if name in installed:
            chosen = name
            break
    if chosen == "DejaVu Sans":
        for f in fm.fontManager.ttflist:
            if any(k in f.name for k in ["Nanum", "CJK", "Malgun", "UnDotum", "Gothic"]):
                chosen = f.name
                break
        else:
            print("[경고] 한글 글꼴을 찾지 못했습니다. 'fc-list :lang=ko'로 확인해 주세요.")

    plt.rcParams["font.family"] = chosen
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["font.size"] = 12
    plt.rcParams["axes.titlesize"] = 13
    plt.rcParams["axes.labelsize"] = 12
    plt.rcParams["xtick.labelsize"] = 12
    plt.rcParams["ytick.labelsize"] = 12
    plt.rcParams["figure.facecolor"] = "white"
    plt.rcParams["axes.facecolor"] = "white"
    return chosen


def read_csv_safe(path: Path, **kwargs) -> pd.DataFrame:
    """UTF-8-SIG 우선, 인코딩 오류 시 CP949로 CSV를 읽는다."""
    try:
        return pd.read_csv(path, encoding="utf-8-sig", **kwargs)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="cp949", **kwargs)


def normalize_code(series: pd.Series) -> pd.Series:
    """종목코드 앞자리 0이 사라지지 않도록 6자리 문자열로 정규화한다."""
    s = series.astype(str).str.strip()
    return s.apply(lambda x: x.zfill(6) if x.isdigit() else x)


def format_p(p: float) -> str:
    """극소 p-value를 읽기 쉽게 포맷팅한다."""
    if p <= 0.0:
        return "< 1e-300"
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def compute_rank_table(df_r: pd.DataFrame, col0: str, col1: str) -> pd.DataFrame:
    """출발/마감 시점별로 상장 전체 보통주에서 독립 순위를 매겨 외부 결합한다."""
    d0 = (
        df_r.dropna(subset=[col0])
        .sort_values([col0, "code"], ascending=[False, True])
        .reset_index(drop=True)
    )
    d0["r0"] = d0.index + 1

    d1 = (
        df_r.dropna(subset=[col1])
        .sort_values([col1, "code"], ascending=[False, True])
        .reset_index(drop=True)
    )
    d1["r1"] = d1.index + 1

    merged = pd.merge(df_r, d0[["code", "r0"]], on="code", how="left")
    merged = pd.merge(merged, d1[["code", "r1"]], on="code", how="left")
    return merged


def compute_hypergeom_baseline(
    n_end: int,
    k_eligible: int,
    n_draw: int,
    obs_stay: int,
) -> dict[str, float]:
    """
    순위 유지력이 0이라고 가정한 무작위 재배치 기준선(초기하분포).
    X ~ Hypergeometric(M=n_end, n=k_eligible, N=n_draw)
    """
    if n_end <= 0 or k_eligible < 0 or n_draw <= 0:
        return {
            "expected": np.nan,
            "simple_expected": np.nan,
            "sd": np.nan,
            "p_ge": np.nan,
            "ratio": np.nan,
        }
    expected = float(hypergeom.mean(M=n_end, n=k_eligible, N=n_draw))
    sd = float(hypergeom.std(M=n_end, n=k_eligible, N=n_draw))
    p_ge = 1.0 if obs_stay <= 0 else float(hypergeom.sf(obs_stay - 1, M=n_end, n=k_eligible, N=n_draw))
    simple_expected = float((n_draw * n_draw) / n_end)
    ratio = float(obs_stay / expected) if expected > 0 else np.nan
    return {
        "expected": expected,
        "simple_expected": simple_expected,
        "sd": sd,
        "p_ge": p_ge,
        "ratio": ratio,
    }


# ---------------------------------------------------------------------------
# 3. 원자료 로드 및 감사 통계 수집
# ---------------------------------------------------------------------------
def load_universe() -> tuple[pd.DataFrame, dict[str, str], dict]:
    all_files = sorted(RAW_DATA_DIR.glob("*_history.csv"))
    audit = {
        "total_history_files": len(all_files),
        "excluded_non_common_code": 0,
        "read_fail_or_empty": 0,
        "missing_required_cols": 0,
        "no_valid_rows_after_filter": 0,
        "excluded_no_mktcap_rank": 0,
        "loaded_codes_raw": 0,
        "loaded_rows_raw": 0,
    }

    records = []
    csv_name_map: dict[str, str] = {}

    for file_path in all_files:
        code = file_path.name.replace("_history.csv", "")
        if not (code.isdigit() and len(code) == 6 and code.endswith("0")):
            audit["excluded_non_common_code"] += 1
            continue

        try:
            df = read_csv_safe(file_path, dtype={"종목코드": str})
        except Exception:
            audit["read_fail_or_empty"] += 1
            continue

        if df.empty:
            audit["read_fail_or_empty"] += 1
            continue

        df.columns = [c.replace("\ufeff", "").strip() for c in df.columns]
        if "날짜" not in df.columns or "시가총액" not in df.columns:
            audit["missing_required_cols"] += 1
            continue

        df["date"] = pd.to_datetime(df["날짜"], errors="coerce")
        df = df.dropna(subset=["date"])
        df = df[df["date"] <= TARGET_END_DATE].copy()
        if df.empty:
            audit["no_valid_rows_after_filter"] += 1
            continue

        # ETF·리츠·인프라펀드는 시가총액순위 열이 전체 기간 NaN으로 비어 있음
        if "시가총액순위" not in df.columns:
            audit["excluded_no_mktcap_rank"] += 1
            continue
        rank_num = pd.to_numeric(
            df["시가총액순위"].astype(str).str.replace(",", "", regex=False),
            errors="coerce",
        )
        if not rank_num.notna().any():
            audit["excluded_no_mktcap_rank"] += 1
            continue

        df = (
            df.sort_values("date")
            .drop_duplicates(subset=["date"], keep="last")
            .reset_index(drop=True)
        )

        if "종목코드" in df.columns:
            named = df["종목코드"].dropna().astype(str)
            named = named[named.str.contains("_", regex=False)]
            if len(named) > 0:
                csv_name_map[code] = named.iloc[0].split("_")[0]

        sub = df[["date", "시가총액"]].rename(columns={"시가총액": "mktcap"}).copy()
        if sub["mktcap"].dtype == object:
            sub["mktcap"] = pd.to_numeric(
                sub["mktcap"].astype(str).str.replace(",", "", regex=False),
                errors="coerce",
            )
        sub = sub.dropna(subset=["mktcap"]).query("mktcap > 0").sort_values("date")
        if sub.empty:
            audit["no_valid_rows_after_filter"] += 1
            continue

        sub["code"] = code
        records.append(sub)
        audit["loaded_codes_raw"] += 1
        audit["loaded_rows_raw"] += len(sub)

    if not records:
        raise RuntimeError("유효한 종목 CSV 데이터를 하나도 불러오지 못했습니다.")

    df_all = pd.concat(records, ignore_index=True).sort_values(["code", "date"]).reset_index(drop=True)
    cov = df_all.groupby("date")["code"].nunique()
    valid_dates = cov[cov >= cov.median() * COV_RATIO_MIN].index

    audit["dates_before_cov_filter"] = int(len(cov))
    audit["dates_dropped_low_cov"] = int(len(cov) - len(valid_dates))
    audit["cov_median_codes"] = float(cov.median())

    df_all = df_all[df_all["date"].isin(valid_dates)].reset_index(drop=True)
    audit["rows_after_cov_filter"] = int(len(df_all))
    audit["codes_after_cov_filter"] = int(df_all["code"].nunique())
    audit["first_date"] = df_all["date"].min().strftime("%Y-%m-%d")
    audit["last_date"] = df_all["date"].max().strftime("%Y-%m-%d")
    audit["valid_dates_count"] = int(df_all["date"].nunique())

    return df_all, csv_name_map, audit


# ---------------------------------------------------------------------------
# 4. 그림 생성 (GitHub Markdown 규격: 가로 1,600px 안팎, 흰 배경, 12pt 이상)
# ---------------------------------------------------------------------------
def plot_fig01_top30_dumbbell(
    m_real: pd.DataFrame,
    t0_str: str,
    t1_str: str,
    n_start: int,
    n_end: int,
    k_eligible: int,
    stayed_cnt: int,
    entered_cnt: int,
    stayed_pct: float,
    baseline: dict[str, float],
    out_path: Path,
) -> None:
    df_top = m_real[m_real["r0"] <= TOP_N_MAIN].sort_values("r0").copy()
    # 위에서 아래로 1위 -> 30위 순서가 되도록 역순 배치
    df_top = df_top.iloc[::-1].reset_index(drop=True)

    y_pos = np.arange(len(df_top))
    y_labels = [f"{int(r.r0):2d}위 {r.name}" for r in df_top.itertuples()]

    valid_r1 = df_top["r1"].dropna()
    max_r1 = float(valid_r1.max()) if len(valid_r1) > 0 else 40.0
    x_clip = int(min(max(60, np.ceil(max_r1 / 10.0) * 10 + 10), 160))

    fig, ax = plt.subplots(figsize=(8, 10.8), dpi=200)
    fig.set_facecolor("white")
    ax.set_facecolor("white")

    # 연결 선분
    for i, r in enumerate(df_top.itertuples()):
        if pd.notna(r.r1):
            x_end = min(float(r.r1), x_clip)
            ax.plot([float(r.r0), x_end], [i, i], color="#CBD5E1", linewidth=2.0, zorder=1)

    # 출발 순위 점
    ax.scatter(
        df_top["r0"],
        y_pos,
        color="#64748B",
        marker="o",
        s=58,
        zorder=3,
        label=f"출발 순위 ({t0_str})",
    )

    stayed_mask = df_top["r1"].notna() & (df_top["r1"] <= TOP_N_MAIN)
    exited_mask = df_top["r1"].notna() & (df_top["r1"] > TOP_N_MAIN)
    delist_mask = df_top["r1"].isna()

    if stayed_mask.any():
        ax.scatter(
            df_top.loc[stayed_mask, "r1"],
            y_pos[stayed_mask.to_numpy()],
            color="#2563EB",
            marker="o",
            s=72,
            edgecolor="white",
            linewidth=0.6,
            zorder=4,
            label=f"마감: 30위 내 잔류 ({int(stayed_mask.sum())}개)",
        )
    if exited_mask.any():
        ex_x = np.minimum(df_top.loc[exited_mask, "r1"].to_numpy(dtype=float), x_clip)
        ax.scatter(
            ex_x,
            y_pos[exited_mask.to_numpy()],
            color="#DC2626",
            marker="D",
            s=66,
            edgecolor="white",
            linewidth=0.6,
            zorder=4,
            label=f"마감: 30위 밖 이탈 ({int(exited_mask.sum())}개)",
        )
    if delist_mask.any():
        ax.scatter(
            np.full(int(delist_mask.sum()), float(TOP_N_MAIN)),
            y_pos[delist_mask.to_numpy()],
            color="#475569",
            marker="x",
            s=70,
            linewidth=2.0,
            zorder=4,
            label=f"마감: 자료 없음·상폐 ({int(delist_mask.sum())}개)",
        )

    for i, r in enumerate(df_top.itertuples()):
        if pd.isna(r.r1):
            ax.text(TOP_N_MAIN + 2.0, i, "결측·상폐", va="center", ha="left", fontsize=9.5, color="#475569")
            continue
        r0_v, r1_v = int(r.r0), int(r.r1)
        color = "#1E3A8A" if r1_v <= TOP_N_MAIN else "#991B1B"
        if r1_v > x_clip:
            ax.text(x_clip + 1.2, i, f"→{r1_v}위", va="center", ha="left", fontsize=9.5, color=color, fontweight="bold")
        elif r1_v == r0_v:
            ax.text(r1_v + 1.5, i, "유지", va="center", ha="left", fontsize=9.0, color=color)
        elif r1_v < r0_v:
            ax.text(r1_v - 1.5, i, f"{r1_v}위", va="center", ha="right", fontsize=9.2, color=color)
        else:
            ax.text(r1_v + 1.5, i, f"{r1_v}위", va="center", ha="left", fontsize=9.2, color=color)

    # Top 30 경계 기준선
    ax.axvline(TOP_N_MAIN, color="#DC2626", linestyle="--", linewidth=1.8, zorder=2)
    ax.text(
        TOP_N_MAIN + 1.0,
        len(df_top) - 0.9,
        "Top 30 경계",
        color="#DC2626",
        fontsize=10.5,
        fontweight="bold",
        va="center",
        ha="left",
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.85, "pad": 1.5},
    )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(y_labels, fontsize=12)
    ax.set_ylim(-0.8, len(df_top) - 0.2)

    x_ticks = [t for t in range(10, x_clip + 1, 10)]
    if 1 not in x_ticks:
        x_ticks = [1] + x_ticks
    ax.set_xticks(x_ticks)
    ax.set_xlim(-10, x_clip + 12)
    ax.set_xlabel("시가총액 순위 (위, 왼쪽일수록 상위권)", fontsize=12, labelpad=8)
    ax.set_title(
        f"그림 1. 출발 상위 30위 중 {stayed_cnt}개({stayed_pct:.1f}%)가 잔류하고 {entered_cnt}개가 교체됐다",
        fontsize=13,
        fontweight="bold",
        pad=28,
    )
    ax.text(
        0.5,
        1.012,
        f"무작위 재배치 기준선(초기하분포, N1={n_end:,}, K={k_eligible}): "
        f"기대 잔류 {baseline['expected']:.2f}개 (관측값은 약 {baseline['ratio']:.1f}배)",
        transform=ax.transAxes,
        ha="center",
        va="bottom",
        fontsize=10.5,
        color="#475569",
    )

    ax.grid(axis="x", color="#E2E8F0", linestyle=":", linewidth=0.9, zorder=0)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.48, -0.065),
        ncol=2,
        frameon=False,
        fontsize=11,
    )

    fig.text(
        0.5,
        0.005,
        f"출처: 수업 아카이브(네이버 금융 보통주, ETF·리츠·스팩 제외) | 기간: {t0_str} ~ {t1_str} | "
        f"출발 {n_start:,} · 마감 {n_end:,}종목 | SD {baseline['sd']:.2f}, p {format_p(baseline['p_ge'])}",
        ha="center",
        va="bottom",
        fontsize=10.0,
        color="#475569",
    )

    plt.subplots_adjust(left=0.29, right=0.96, top=0.90, bottom=0.12)
    fig.savefig(out_path, dpi=200, facecolor="white", transparent=False, bbox_inches="tight", pad_inches=0.22)
    plt.close(fig)


def plot_fig02_sector_moves(
    sec_df: pd.DataFrame,
    turn_df: pd.DataFrame,
    overall_abs_log_med: float,
    t0_str: str,
    t1_str: str,
    n_mapped: int,
    out_path: Path,
) -> None:
    top_sec = sec_df.sort_values("log_abs_med", ascending=False).head(15).iloc[::-1].reset_index(drop=True)
    turn_plot = turn_df.sort_values(["net", "in_cnt"], ascending=[False, False]).iloc[::-1].reset_index(drop=True)

    h_top = 6.0
    h_bot = max(4.3, len(turn_plot) * 0.32 + 1.2)
    fig, (ax1, ax2) = plt.subplots(
        2,
        1,
        figsize=(8, h_top + h_bot),
        dpi=200,
        gridspec_kw={"height_ratios": [h_top, h_bot]},
    )
    fig.set_facecolor("white")

    # ---- 패널 A: 업종별 |ΔlnRank| 중앙값 상위 15개 vs 전체 보통주 중앙값 ----
    ax1.set_facecolor("white")
    y1 = np.arange(len(top_sec))
    y1_labels = [f"{r.sector} ({int(r.cnt)})" for r in top_sec.itertuples()]

    bar_colors = [
        "#0F766E" if v > overall_abs_log_med else "#94A3B8"
        for v in top_sec["log_abs_med"]
    ]
    ax1.barh(
        y1,
        top_sec["log_abs_med"],
        color=bar_colors,
        height=0.68,
        zorder=3,
    )
    ax1.axvline(
        overall_abs_log_med,
        color="#DC2626",
        linestyle="--",
        linewidth=1.8,
        zorder=4,
        label=f"전체 보통주 중앙값 ({overall_abs_log_med:.3f})",
    )

    x_right_max = max(float(top_sec["log_abs_med"].max()), overall_abs_log_med)
    for i, r in enumerate(top_sec.itertuples()):
        ax1.text(
            r.log_abs_med + x_right_max * 0.015,
            i,
            f"{r.log_abs_med:.3f}",
            va="center",
            ha="left",
            fontsize=10.5,
            color="#0F172A",
        )

    n_above = int((top_sec["log_abs_med"] > overall_abs_log_med).sum())
    if n_above == len(top_sec):
        title_a = f"그림 2-A. 상위 {len(top_sec)}개 변동 업종은 모두 전체 중앙값({overall_abs_log_med:.3f})을 웃돌았다"
    else:
        title_a = f"그림 2-A. 상위 {len(top_sec)}개 변동 업종 중 {n_above}개가 전체 중앙값({overall_abs_log_med:.3f})을 웃돌았다"

    ax1.set_yticks(y1)
    ax1.set_yticklabels(y1_labels, fontsize=12)
    ax1.set_xlim(0, x_right_max * 1.18)
    ax1.set_xlabel("로그 순위 변동폭 |ΔlnRank| 중앙값", fontsize=12, labelpad=6)
    ax1.set_title(title_a, fontsize=12.5, fontweight="bold", pad=28)
    ax1.grid(axis="x", color="#E2E8F0", linestyle=":", linewidth=0.9, zorder=0)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.005),
        frameon=False,
        fontsize=10.5,
    )

    # ---- 패널 B: 상위 30위 신규 진입(+) vs 이탈(-) 업종 세대교체 ----
    ax2.set_facecolor("white")
    y2 = np.arange(len(turn_plot))
    ax2.barh(
        y2,
        turn_plot["in_cnt"],
        color="#DC2626",
        height=0.68,
        label="30위권 신규 진입 (+)",
        zorder=3,
    )
    ax2.barh(
        y2,
        -turn_plot["out_cnt"],
        color="#2563EB",
        hatch="//",
        edgecolor="white",
        linewidth=0.5,
        height=0.68,
        label="30위권 밖 이탈 (-)",
        zorder=3,
    )
    ax2.axvline(0, color="#0F172A", linewidth=1.2, zorder=4)

    for i, r in enumerate(turn_plot.itertuples()):
        if r.in_cnt > 0:
            ax2.text(r.in_cnt + 0.08, i, f"+{int(r.in_cnt)}", va="center", ha="left", fontsize=10.5, color="#991B1B")
        if r.out_cnt > 0:
            ax2.text(-r.out_cnt - 0.08, i, f"-{int(r.out_cnt)}", va="center", ha="right", fontsize=10.5, color="#1E3A8A")

    max_turn = int(max(turn_plot["in_cnt"].max(), turn_plot["out_cnt"].max(), 1)) if not turn_plot.empty else 1
    ax2.set_yticks(y2)
    ax2.set_yticklabels(turn_plot["sector"], fontsize=12)
    ax2.set_xlim(-(max_turn + 0.9), max_turn + 0.9)
    ax2.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax2.set_xlabel("종목 수 (개, 왼쪽: 이탈 / 오른쪽: 신규 진입)", fontsize=12, labelpad=6)
    ax2.set_title(
        "그림 2-B. 상위 30위 신규 진입·이탈 업종의 종목 수 분포",
        fontsize=12.5,
        fontweight="bold",
        pad=28,
    )
    ax2.grid(axis="x", color="#E2E8F0", linestyle=":", linewidth=0.9, zorder=0)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(
        loc="lower center",
        bbox_to_anchor=(0.5, 1.005),
        ncol=2,
        frameon=False,
        fontsize=10.5,
    )

    fig.text(
        0.5,
        0.008,
        f"출처: 수업 아카이브(네이버 금융 보통주·현재 업종 분류 사후 적용) | 기간: {t0_str} ~ {t1_str} | "
        f"양쪽 시점 매핑 보통주 {n_mapped:,}종목 (업종별 최소 {MIN_SECTOR_SIZE}종목)",
        ha="center",
        va="bottom",
        fontsize=10.0,
        color="#475569",
    )

    plt.subplots_adjust(left=0.31, right=0.95, top=0.93, bottom=0.09, hspace=0.42)
    fig.savefig(out_path, dpi=200, facecolor="white", transparent=False, bbox_inches="tight", pad_inches=0.22)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 5. 메인 실행
# ---------------------------------------------------------------------------
def main() -> None:
    chosen_font = configure_korean_font()
    print(f"[설정] 선택된 글꼴: {chosen_font}")
    print(f"[설정] 원자료 경로: {RAW_DATA_DIR}")

    # 1) 전체 원자료 로드
    df_all, csv_name_map, audit = load_universe()

    dates = sorted(df_all["date"].unique())
    t0_dt = [d for d in dates if d <= pd.to_datetime(TARGET_START_DATE)][-1]
    t1_dt = [d for d in dates if d <= pd.to_datetime(TARGET_END_DATE)][-1]
    t0_idx = dates.index(t0_dt)
    t1_idx = dates.index(t1_dt)

    s_win_dates = dates[max(0, t0_idx - 10) : min(len(dates) - 1, t0_idx + 10) + 1]
    e_win_dates = dates[max(0, t1_idx - 19) : t1_idx + 1]
    s_win_start, s_win_end = s_win_dates[0], s_win_dates[-1]
    e_win_start, e_win_end = e_win_dates[0], e_win_dates[-1]
    n_s_win = len(s_win_dates)
    n_e_win = len(e_win_dates)

    ipo_cut_dt = dates[min(19, len(dates) - 1)]
    surv_cut = dates[-3]

    max_raw_mcap = float(df_all["mktcap"].max())
    med_raw_mcap = float(df_all["mktcap"].median())
    div = 1e12 if max_raw_mcap > 1e12 else 1e4
    raw_unit_label = "원(→조 원)" if div == 1e12 else "억 원(→조 원)"

    t0_str = t0_dt.strftime("%Y-%m-%d")
    t1_str = t1_dt.strftime("%Y-%m-%d")

    # 2) 종목별 출발/마감 시가총액 중앙값(및 민감도용 당일 값) 산출
    rows = []
    for code, grp in df_all.groupby("code", sort=False):
        grp = grp.sort_values("date").reset_index(drop=True)
        is_ipo = len(grp[grp["date"] <= ipo_cut_dt]) < 5
        is_surv = bool(grp["date"].iloc[-1] >= surv_cut)

        s_win = grp[(grp["date"] >= s_win_start) & (grp["date"] <= s_win_end)]
        e_win = grp[(grp["date"] >= e_win_start) & (grp["date"] <= e_win_end)]

        mcap0_med = float(s_win["mktcap"].median()) / div if len(s_win) >= MIN_WIN_OBS else np.nan
        mcap1_med = float(e_win["mktcap"].median()) / div if (is_surv and len(e_win) >= MIN_WIN_OBS) else np.nan

        day0 = grp[grp["date"] == t0_dt]["mktcap"]
        day1 = grp[grp["date"] == t1_dt]["mktcap"]
        mcap0_day = float(day0.iloc[0]) / div if len(day0) > 0 else np.nan
        mcap1_day = float(day1.iloc[0]) / div if (is_surv and len(day1) > 0) else np.nan

        rows.append({
            "code": code,
            "is_ipo": is_ipo,
            "is_surv": is_surv,
            "mcap0": mcap0_med,
            "mcap1": mcap1_med,
            "mcap0_day": mcap0_day,
            "mcap1_day": mcap1_day,
        })
    df_r = pd.DataFrame(rows)

    # 3) 업종 매핑 사후 조인 및 스팩/ETF/ETN 제외 (끝자리 0 필터 완료 후 '우' 끝글자 오삭제 제거)
    df_map = read_csv_safe(SECTOR_MAP_PATH, dtype={"종목코드": str})
    df_map["종목코드"] = normalize_code(df_map["종목코드"])
    df_map = df_map[~df_map["업종명"].isin(["업종별", "동일업종 PER"])].dropna(subset=["업종명"]).copy()
    code_to_sector = dict(zip(df_map["종목코드"], df_map["업종명"]))
    map_name_dict = dict(zip(df_map["종목코드"], df_map["종목명"])) if "종목명" in df_map.columns else {}

    df_r["name"] = df_r["code"].map(map_name_dict).fillna(df_r["code"].map(csv_name_map)).fillna(df_r["code"])
    valid_mask = ~df_r["name"].astype(str).str.contains("ETF|ETN|스팩", regex=True)
    excluded_df = df_r[~valid_mask][["code", "name"]].reset_index(drop=True)
    df_r = df_r[valid_mask].reset_index(drop=True)
    df_r["sector"] = df_r["code"].map(code_to_sector).fillna(UNMAPPED_LABEL)

    # 4) 독립 순위 산출 및 Top 30 변동 + 초기하 무작위 재배치 기준선
    m_real = compute_rank_table(df_r, "mcap0", "mcap1")

    top0_real = set(m_real[m_real["r0"] <= TOP_N_MAIN]["code"])
    top1_real = set(m_real[m_real["r1"] <= TOP_N_MAIN]["code"])
    stayed_codes = top0_real & top1_real
    entered_codes = top1_real - top0_real
    exited_codes = top0_real - top1_real

    n_start = int(m_real["r0"].notna().sum())
    n_end = int(m_real["r1"].notna().sum())
    stayed_cnt = len(stayed_codes)
    entered_cnt = len(entered_codes)
    stayed_pct = round(stayed_cnt / TOP_N_MAIN * 100, 1)
    entered_pct = round(entered_cnt / TOP_N_MAIN * 100, 1)

    tot_mcap0 = float(m_real["mcap0"].dropna().sum())
    tot_mcap1 = float(m_real["mcap1"].dropna().sum())
    top30_mcap0 = float(m_real[m_real["r0"] <= TOP_N_MAIN]["mcap0"].sum())
    top30_mcap1 = float(m_real[m_real["r1"] <= TOP_N_MAIN]["mcap1"].sum())
    top30_share0 = round(top30_mcap0 / tot_mcap0 * 100, 1)
    top30_share1 = round(top30_mcap1 / tot_mcap1 * 100, 1)

    k_eligible = int(m_real[(m_real["r0"] <= TOP_N_MAIN) & (m_real["r1"].notna())].shape[0])
    baseline_main = compute_hypergeom_baseline(
        n_end=n_end,
        k_eligible=k_eligible,
        n_draw=TOP_N_MAIN,
        obs_stay=stayed_cnt,
    )

    # Top 30 출발 표
    top30_start = m_real[m_real["r0"] <= TOP_N_MAIN].sort_values("r0").copy()
    top30_start["rank_diff"] = top30_start["r0"] - top30_start["r1"]
    top30_start["log_diff"] = np.log(top30_start["r0"]) - np.log(top30_start["r1"])
    top30_start["status"] = np.where(
        top30_start["code"].isin(stayed_codes),
        "잔류",
        np.where(top30_start["r1"].isna(), "자료없음·상폐", "30위 이탈"),
    )
    top30_start_out = top30_start[[
        "code", "name", "sector", "r0", "r1", "rank_diff", "log_diff", "mcap0", "mcap1", "status"
    ]].rename(columns={"mcap0": "mcap0_tril", "mcap1": "mcap1_tril"}).copy()
    for c in ["r0", "r1", "rank_diff"]:
        top30_start_out[c] = top30_start_out[c].astype("Int64")

    # Top 30 신규 진입 표
    entered_df = m_real[m_real["code"].isin(entered_codes)].sort_values("r1").copy()
    entered_df["rank_diff"] = entered_df["r0"] - entered_df["r1"]
    entered_df["log_diff"] = np.log(entered_df["r0"]) - np.log(entered_df["r1"])
    entered_out = entered_df[[
        "code", "name", "sector", "r0", "r1", "rank_diff", "log_diff", "mcap0", "mcap1", "is_ipo"
    ]].rename(columns={"mcap0": "mcap0_tril", "mcap1": "mcap1_tril"}).copy()
    for c in ["r0", "r1", "rank_diff"]:
        entered_out[c] = entered_out[c].astype("Int64")

    # 업종별 진입/이탈 세대교체 표
    ent_sub = m_real[m_real["code"].isin(entered_codes)]
    ext_sub = m_real[m_real["code"].isin(exited_codes)]
    turn_rows = []
    for s in sorted(set(ent_sub["sector"]).union(set(ext_sub["sector"]))):
        in_grp = ent_sub[ent_sub["sector"] == s].sort_values("r1")
        out_grp = ext_sub[ext_sub["sector"] == s].sort_values("r0")
        turn_rows.append({
            "sector": s,
            "in_cnt": int(len(in_grp)),
            "out_cnt": int(len(out_grp)),
            "net": int(len(in_grp) - len(out_grp)),
            "in_names": ", ".join(in_grp["name"].tolist()) if len(in_grp) else "-",
            "out_names": ", ".join(out_grp["name"].tolist()) if len(out_grp) else "-",
        })
    turn_df = pd.DataFrame(turn_rows).sort_values(["net", "in_cnt"], ascending=[False, False]).reset_index(drop=True)

    # 5) 업종별 순위 이동 요약
    both_all = m_real.dropna(subset=["r0", "r1"]).copy()
    both_all["rank_diff"] = both_all["r0"] - both_all["r1"]
    both_all["abs_diff"] = both_all["rank_diff"].abs()
    both_all["log_diff"] = np.log(both_all["r0"]) - np.log(both_all["r1"])
    both_all["abs_log_diff"] = both_all["log_diff"].abs()

    overall_abs_log_med = float(both_all["abs_log_diff"].median())
    overall_abs_log_mean = float(both_all["abs_log_diff"].mean())
    overall_abs_diff_med = float(both_all["abs_diff"].median())

    both_mapped = both_all[both_all["sector"] != UNMAPPED_LABEL].copy()

    sec_rows = []
    for sec, grp in both_mapped.groupby("sector", sort=True):
        w = (grp["mcap0"] + grp["mcap1"]) / 2.0
        w_sum = float(w.sum())
        sec_rows.append({
            "sector": sec,
            "cnt": int(len(grp)),
            "log_abs_med": float(grp["abs_log_diff"].median()),
            "log_dir_med": float(grp["log_diff"].median()),
            "w_log_move": float((grp["abs_log_diff"] * w).sum() / w_sum) if w_sum > 0 else 0.0,
            "abs_med": float(grp["abs_diff"].median()),
            "abs_mean": float(grp["abs_diff"].mean()),
            "mcap0_sum_tril": float(grp["mcap0"].sum()),
            "mcap1_sum_tril": float(grp["mcap1"].sum()),
        })
    sec_all = pd.DataFrame(sec_rows)
    sec_all["sec_r0"] = sec_all["mcap0_sum_tril"].rank(ascending=False, method="min").astype(int)
    sec_all["sec_r1"] = sec_all["mcap1_sum_tril"].rank(ascending=False, method="min").astype(int)
    sec_all["sec_rank_diff"] = sec_all["sec_r0"] - sec_all["sec_r1"]

    sec_filtered = (
        sec_all[sec_all["cnt"] >= MIN_SECTOR_SIZE]
        .sort_values("log_abs_med", ascending=False)
        .reset_index(drop=True)
    )

    # 6) 민감도 분석 (정의를 하나씩 바꿨을 때 결과 변화)
    sens_rows = []

    # (1) 척도 비교: 로그 순위 변동폭(|ΔlnRank|) vs 단순 순위 변동폭(|ΔRank|)
    rho_scale, p_scale = spearmanr(sec_filtered["log_abs_med"], sec_filtered["abs_med"])
    top10_log = set(sec_filtered.sort_values("log_abs_med", ascending=False).head(10)["sector"])
    top10_raw = set(sec_filtered.sort_values("abs_med", ascending=False).head(10)["sector"])
    sens_rows.append({
        "check_item": "척도 변경(|ΔlnRank| vs |ΔRank|)",
        "baseline_setting": "|ΔlnRank| 중앙값",
        "alt_setting": "|ΔRank| 중앙값",
        "metric": "업종 순위 스피어만 상관 / 상위10 겹침",
        "value": f"rho={rho_scale:.3f} (p={format_p(float(p_scale))}), 겹침 {len(top10_log & top10_raw)}/10개",
    })

    # (2) 시총 측정 방식: 윈도우 중앙값 vs 단일 거래일
    m_day = compute_rank_table(df_r, "mcap0_day", "mcap1_day")
    day_top0 = set(m_day[m_day["r0"] <= TOP_N_MAIN]["code"])
    day_top1 = set(m_day[m_day["r1"] <= TOP_N_MAIN]["code"])
    day_stay = len(day_top0 & day_top1)
    sens_rows.append({
        "check_item": "시점 측정(중앙값 vs 당일)",
        "baseline_setting": f"출발 {n_s_win}일 / 마감 {n_e_win}일 중앙값",
        "alt_setting": f"{t0_str} / {t1_str} 단일일",
        "metric": "Top 30 잔류 개수",
        "value": f"중앙값 {stayed_cnt}/30 ({stayed_pct:.1f}%) vs 당일 {day_stay}/30 ({day_stay/30*100:.1f}%)",
    })

    # (3) 상위 기준 N 변경: Top 20 / 30 / 50 (초기하 기대 잔류 수 포함)
    for top_k in [20, 30, 50]:
        s_k = len(set(m_real[m_real["r0"] <= top_k]["code"]) & set(m_real[m_real["r1"] <= top_k]["code"]))
        k_elig = int(m_real[(m_real["r0"] <= top_k) & (m_real["r1"].notna())].shape[0])
        b_k = compute_hypergeom_baseline(n_end=n_end, k_eligible=k_elig, n_draw=top_k, obs_stay=s_k)
        sens_rows.append({
            "check_item": f"상위 기준 변경(Top {top_k})",
            "baseline_setting": "Top 30",
            "alt_setting": f"Top {top_k}",
            "metric": f"Top {top_k} 잔류(비율) vs 초기하 E[X]",
            "value": f"{s_k}/{top_k} ({s_k / top_k * 100:.1f}%) vs E[X]={b_k['expected']:.2f} ({b_k['ratio']:.1f}배)",
        })

    # (4) 최소 업종 종목 수 변경: cnt >= 5 vs cnt >= 10
    sec_10 = sec_filtered[sec_filtered["cnt"] >= 10]
    top1_5 = sec_filtered.iloc[0]
    if not sec_10.empty:
        top1_10 = sec_10.iloc[0]
        min_cnt_val = (
            f"5개↑: {top1_5['sector']}({top1_5['log_abs_med']:.3f}, 업종 {len(sec_filtered)}개) | "
            f"10개↑: {top1_10['sector']}({top1_10['log_abs_med']:.3f}, 업종 {len(sec_10)}개)"
        )
    else:
        min_cnt_val = f"5개↑: {top1_5['sector']}({top1_5['log_abs_med']:.3f}, 업종 {len(sec_filtered)}개) | 10개↑: 해당 없음"

    sens_rows.append({
        "check_item": "업종 최소 종목 수(5 vs 10)",
        "baseline_setting": "cnt >= 5",
        "alt_setting": "cnt >= 10",
        "metric": "|ΔlnRank| 1위 업종 / 대상 업종 수",
        "value": min_cnt_val,
    })
    sens_df = pd.DataFrame(sens_rows)

    # 7) 감사 요약 CSV 구성
    audit_items = [
        ("전체 *_history.csv 파일 수", audit["total_history_files"]),
        ("6자리 숫자·끝자리 0 조건 제외 파일 수", audit["excluded_non_common_code"]),
        ("읽기 실패·빈 파일 수", audit["read_fail_or_empty"]),
        ("날짜·시가총액 열 누락 파일 수", audit["missing_required_cols"]),
        ("유효 행 없음 파일 수", audit["no_valid_rows_after_filter"]),
        ("시가총액순위 전체 결측 제외(ETF·리츠·펀드 등)", audit["excluded_no_mktcap_rank"]),
        ("1차 로드 종목 수", audit["loaded_codes_raw"]),
        ("1차 로드 총 행 수", audit["loaded_rows_raw"]),
        ("커버리지 필터 전 거래일 수", audit["dates_before_cov_filter"]),
        (f"커버리지<{int(COV_RATIO_MIN*100)}% 제외 거래일 수", audit["dates_dropped_low_cov"]),
        ("분석 유효 거래일 수", audit["valid_dates_count"]),
        ("데이터 첫날~끝날", f"{audit['first_date']} ~ {audit['last_date']}"),
        ("ETF·ETN·스팩 이름 제외 종목 수", len(excluded_df)),
        ("최종 보통주 모집단 종목 수", len(df_r)),
        (f"출발 윈도우(실제 {n_s_win}거래일)", f"{s_win_start.strftime('%Y-%m-%d')} ~ {s_win_end.strftime('%Y-%m-%d')} (기준 {t0_str})"),
        (f"마감 윈도우(직전 {n_e_win}거래일)", f"{e_win_start.strftime('%Y-%m-%d')} ~ {e_win_end.strftime('%Y-%m-%d')} (기준 {t1_str})"),
        ("원자료 시총 최대값 / 중앙값 / 환산단위", f"{max_raw_mcap:,.0f} / {med_raw_mcap:,.0f} / {raw_unit_label}"),
        ("출발 시총 유효 종목 수(r0)", n_start),
        ("마감 시총 유효 종목 수(N1, r1)", n_end),
        ("양쪽 시점 공통 종목 수(전체/업종매핑)", f"{len(both_all)} / {len(both_mapped)}"),
        ("업종 미매핑 보통주 수(전체 모집단)", int((df_r["sector"] == UNMAPPED_LABEL).sum())),
        ("신규상장(IPO) 추정 종목 수", int(df_r["is_ipo"].sum())),
        ("마감 시점 미생존(상폐·합병 등) 종목 수", int((~df_r["is_surv"]).sum())),
        ("Top 30 잔류 / 신규진입(이탈·상폐) 수", f"{stayed_cnt} / {entered_cnt} ({stayed_pct:.1f}% / {entered_pct:.1f}%)"),
        ("Top 30 합산 시총 중앙값 (전체 대비 비중)", f"{top30_mcap0:,.1f}조({top30_share0}%) → {top30_mcap1:,.1f}조({top30_share1}%)"),
        ("출발 Top 30 중 마감 유효 종목 수(K)", k_eligible),
        ("무작위 재배치 기대 잔류 수 E[X]=30×K/N1", f"{baseline_main['expected']:.4f}개 (SD {baseline_main['sd']:.4f})"),
        ("단순 근사 기대 잔류 수 30×30/N1", f"{baseline_main['simple_expected']:.4f}개"),
        ("관측 잔류 / 기대 잔류 배수", f"{baseline_main['ratio']:.2f}배"),
        ("초기하검정 상방 p-value P(X ≥ 관측값)", format_p(baseline_main["p_ge"])),
        ("전체 |ΔlnRank| 중앙값 / 평균", f"{overall_abs_log_med:.4f} / {overall_abs_log_mean:.4f}"),
        ("전체 |ΔRank| 중앙값", f"{overall_abs_diff_med:.1f}"),
    ]
    audit_df = pd.DataFrame(audit_items, columns=["item", "value"])

    # 8) CSV 저장 (utf-8-sig, index=False, 종목코드 문자열 유지)
    audit_df.to_csv(OUT_DATA_DIR / "q1_data_audit.csv", index=False, encoding="utf-8-sig")
    top30_start_out.to_csv(OUT_DATA_DIR / "q1_top30_start.csv", index=False, encoding="utf-8-sig")
    entered_out.to_csv(OUT_DATA_DIR / "q1_top30_entered.csv", index=False, encoding="utf-8-sig")
    turn_df.to_csv(OUT_DATA_DIR / "q1_sector_turnover.csv", index=False, encoding="utf-8-sig")
    sec_filtered.to_csv(OUT_DATA_DIR / "q1_sector_moves.csv", index=False, encoding="utf-8-sig")
    sens_df.to_csv(OUT_DATA_DIR / "q1_sensitivity.csv", index=False, encoding="utf-8-sig")

    # 9) 그림 PNG 생성
    fig01_path = OUT_FIG_DIR / "fig01_q1_top30_dumbbell.png"
    fig02_path = OUT_FIG_DIR / "fig02_q1_sector_moves.png"

    plot_fig01_top30_dumbbell(
        m_real=m_real,
        t0_str=t0_str,
        t1_str=t1_str,
        n_start=n_start,
        n_end=n_end,
        k_eligible=k_eligible,
        stayed_cnt=stayed_cnt,
        entered_cnt=entered_cnt,
        stayed_pct=stayed_pct,
        baseline=baseline_main,
        out_path=fig01_path,
    )
    plot_fig02_sector_moves(
        sec_df=sec_filtered,
        turn_df=turn_df,
        overall_abs_log_med=overall_abs_log_med,
        t0_str=t0_str,
        t1_str=t1_str,
        n_mapped=len(both_mapped),
        out_path=fig02_path,
    )

    # 10) 콘솔 검증 출력
    print("\n" + "=" * 76)
    print("[공통 질문 1 감사 요약]")
    print("=" * 76)
    print(audit_df.to_string(index=False))

    print("\n[무작위 재배치 기준선(초기하분포)]")
    print(
        f"Hypergeom(N1={n_end:,}, K={k_eligible}, n={TOP_N_MAIN}) -> "
        f"E[X]={baseline_main['expected']:.3f}개, SD={baseline_main['sd']:.3f}, "
        f"관측={stayed_cnt}개 ({baseline_main['ratio']:.1f}배), "
        f"P(X >= {stayed_cnt})={format_p(baseline_main['p_ge'])}"
    )

    print("\n[valid_mask(ETF/ETN/스팩) 이름 제외 종목 확인]")
    if excluded_df.empty:
        print("없음")
    else:
        print(f"총 {len(excluded_df)}개 제외 (전체 표시):")
        print(excluded_df.to_string(index=False))

    unm_df = m_real[m_real["sector"] == UNMAPPED_LABEL].sort_values(["mcap0", "mcap1"], ascending=False)
    print(f"\n[잔류 업종 미매핑 보통주 확인: 총 {len(unm_df)}개 중 시총 상위 15개]")
    if not unm_df.empty:
        print(unm_df[["code", "name", "r0", "r1", "mcap0", "mcap1", "is_ipo", "is_surv"]].head(15).to_string(index=False))

    print("\n[업종별 |ΔlnRank| 중앙값 TOP 15]")
    cols_show = ["sector", "cnt", "log_abs_med", "log_dir_med", "w_log_move", "abs_med", "sec_r0", "sec_r1"]
    print(sec_filtered[cols_show].head(15).to_string(index=False))

    print("\n[민감도 검증 결과]")
    print(sens_df.to_string(index=False))

    print("\n[저장 완료]")
    print(f"- CSV 6종: {OUT_DATA_DIR}/q1_*.csv")
    print(f"- 그림 1 : {fig01_path}")
    print(f"- 그림 2 : {fig02_path}")


if __name__ == "__main__":
    main()
