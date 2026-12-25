import os
import re
import html
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path("/mnt/data/stock")
START_DATE = "2024-04-15"
END_DATE = "2026-09-02"

OUT_DIR = Path("data/processed")
OUT_DIR.mkdir(parents=True, exist_ok=True)

SECTOR_MAP_CANDS = [
    Path("data/processed/sector_map.csv"),
    Path.home() / "sector_map.csv",
]
sector_map_path = next((p for p in SECTOR_MAP_CANDS if p.exists()), None)
if sector_map_path is None:
    raise FileNotFoundError("sector_map.csv를 찾을 수 없습니다.")

df_map = pd.read_csv(sector_map_path, dtype={"종목코드": str})
df_map["종목코드"] = df_map["종목코드"].str.strip().str.zfill(6)
non_life = df_map[df_map["업종명"] == "손해보험"].copy()
target_codes = dict(zip(non_life["종목코드"], non_life["종목명"]))
print(f"[설정] sector_map={sector_map_path} | 손해보험 {len(target_codes)}종목")

date_dirs = sorted(
    d for d in os.listdir(ROOT)
    if re.match(r"^\d{4}-\d{2}-\d{2}$", d) and START_DATE <= d <= END_DATE
)

CHECK_COLS = ["매출액", "영업이익", "영업이익률", "ROE", "부채비율", "EPS", "BPS"]


def clean_text(raw_html_cell: str) -> str:
    txt = re.sub(r"<[^>]+>", "", raw_html_cell)
    txt = html.unescape(txt)
    txt = re.sub(r"\s+", "", txt)
    return txt


def clean_val(txt: str):
    if not txt:
        return np.nan
    s = str(txt).strip().replace(",", "")
    if s in {"", "-", "N/A", "nan", "None"}:
        return np.nan
    try:
        return float(s)
    except ValueError:
        return np.nan


def parse_stmt(html_path: Path, audit: dict):
    try:
        s = html_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        audit["read_fail"] += 1
        return []

    m = re.search(r"기업실적분석.*?</table>", s, re.S)
    if not m:
        audit["no_table"] += 1
        return []

    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), re.S)
    if len(trs) < 4:
        return []

    # TR 0의 colspan으로 연간(Y) / 분기(Q) 열 개수 정확 파싱
    n_y, n_q = None, None
    for attrs, inner in re.findall(r"<th\b([^>]*)>(.*?)</th>", trs[0], re.S):
        txt = clean_text(inner)
        cm = re.search(r'colspan=["\']?(\d+)["\']?', attrs, re.I)
        span = int(cm.group(1)) if cm else 1
        if "연간" in txt:
            n_y = span
        elif "분기" in txt:
            n_q = span

    # 기간 헤더 행 탐색 (빈 th도 None으로 자리 유지해 열 밀림 방지)
    periods = []
    header_idx = -1
    for r_i in range(min(4, len(trs))):
        cells_raw = re.findall(r"<t[hd]\b([^>]*)>(.*?)</t[hd]>", trs[r_i], re.S)
        cand = []
        valid_cnt = 0
        for attrs, inner in cells_raw:
            txt = clean_text(inner)
            pm = re.search(r"(\d{4}\.\d{2})", txt)
            if pm:
                is_est = 1 if "(E)" in txt.upper() else 0
                is_strong = "cell_strong" in attrs.lower()
                if is_est == 0 and is_strong:
                    audit["strong_but_not_est"] += 1
                cand.append((pm.group(1), is_est))
                valid_cnt += 1
            else:
                cand.append(None)
        if valid_cnt >= 4:
            periods = cand
            header_idx = r_i
            break

    if not periods:
        return []

    if n_y is not None and n_q is not None and (n_y + n_q == len(periods)):
        freqs = ["Y"] * n_y + ["Q"] * n_q
    else:
        audit["colspan_fallback"] += 1
        seen_p = {}
        freqs = []
        for idx, item in enumerate(periods):
            if item is None:
                freqs.append(None)
                continue
            ym, _ = item
            cnt = seen_p.get(ym, 0)
            freqs.append("Y" if (idx < 4 and cnt == 0) else "Q")
            seen_p[ym] = cnt + 1

    metric_dict = {}
    for tr in trs[header_idx + 1:]:
        raw_cells = [clean_text(inner) for inner in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", tr, re.S)]
        if len(raw_cells) < 2:
            continue
        m_name = raw_cells[0]
        if m_name.startswith("매출액"): key = "매출액"
        elif m_name.startswith("영업이익률"): key = "영업이익률"
        elif m_name.startswith("영업이익"): key = "영업이익"
        elif m_name.startswith("당기순이익"): key = "당기순이익"
        elif m_name.startswith("ROE"): key = "ROE"
        elif m_name.startswith("부채비율"): key = "부채비율"
        elif m_name.startswith("EPS"): key = "EPS"
        elif m_name.startswith("PER"): key = "PER"
        elif m_name.startswith("BPS"): key = "BPS"
        elif m_name.startswith("PBR"): key = "PBR"
        elif m_name.startswith("주당배당금"): key = "주당배당금"
        elif "배당률" in m_name or "배당수익률" in m_name: key = "배당수익률"
        elif "배당성향" in m_name: key = "배당성향"
        else: continue

        vals = [clean_val(x) for x in raw_cells[1:1 + len(periods)]]
        if len(vals) == len(periods) and key not in metric_dict:
            metric_dict[key] = vals

    if not metric_dict:
        return []

    recs = []
    for idx, item in enumerate(periods):
        if item is None:
            continue
        ym, is_est = item
        rec = {"period": ym, "freq": freqs[idx], "is_est": is_est}
        for k, v_list in metric_dict.items():
            rec[k] = v_list[idx]
        recs.append(rec)
    return recs


audit = {"read_fail": 0, "no_table": 0, "colspan_fallback": 0, "strong_but_not_est": 0}
all_rows = []
for dt in date_dirs:
    for code, name in target_codes.items():
        hp = ROOT / dt / f"{code}.html"
        if hp.exists():
            for r in parse_stmt(hp, audit):
                r["date"], r["code"], r["name"] = dt, code, name
                all_rows.append(r)

df_stmt = pd.DataFrame(all_rows)
col_order = [
    c for c in [
        "date", "code", "name", "freq", "period", "is_est",
        "매출액", "영업이익", "당기순이익", "영업이익률", "ROE", "부채비율",
        "EPS", "PER", "BPS", "PBR", "주당배당금", "배당수익률", "배당성향",
    ] if c in df_stmt.columns
]
df_stmt = df_stmt[col_order].sort_values(["code", "date", "freq", "period"]).reset_index(drop=True)
dup_cnt = int(df_stmt.duplicated(subset=["code", "date", "freq", "period"]).sum())
df_stmt.to_csv(OUT_DIR / "fin_stmt_panel.csv.gz", index=False, compression="gzip", encoding="utf-8-sig")

check_cols = [c for c in CHECK_COLS if c in df_stmt.columns]


def make_map(sub_df):
    mp = {}
    has_val = {}
    for row in sub_df.itertuples(index=False):
        k = (row.freq, row.period)
        vals = tuple(
            round(float(getattr(row, c)), 2) if pd.notna(getattr(row, c)) else None
            for c in check_cols
        )
        mp[k] = vals
        has_val[k] = any(v is not None for v in vals)
    return mp, has_val


all_changes = []
est_only_rows = []

for (code, name), grp in df_stmt.groupby(["code", "name"], sort=True):
    dates = sorted(grp["date"].unique())
    ever_est_keys = set()
    prev_act_map, prev_act_has = None, None
    prev_est_map = None
    prev_dt = None

    for idx_d, dt in enumerate(dates):
        day = grp[grp["date"] == dt]
        act_day = day[day["is_est"] == 0]
        est_day = day[day["is_est"] == 1]

        curr_act_map, curr_act_has = make_map(act_day)
        curr_est_map, _ = make_map(est_day)

        if idx_d > 0:
            gap_days = (pd.to_datetime(dt) - pd.to_datetime(prev_dt)).days
            act_changed = curr_act_map != prev_act_map
            est_changed = curr_est_map != prev_est_map

            if act_changed:
                added = [k for k in curr_act_map if k not in prev_act_map]
                filled = [k for k in curr_act_map if (k in prev_act_map) and (not prev_act_has[k]) and curr_act_has[k]]
                modified = [k for k in curr_act_map if (k in prev_act_map) and prev_act_has[k] and (curr_act_map[k] != prev_act_map[k])]
                dropped = [k for k in prev_act_map if k not in curr_act_map]

                new_val_keys = sorted(set([k for k in added if curr_act_has[k]] + filled))
                new_empty_keys = sorted([k for k in added if not curr_act_has[k]])

                if new_val_keys:
                    est_to_act = [k for k in new_val_keys if k in ever_est_keys]
                    if est_to_act:
                        ctype = "추정→확정전환"
                    elif any(k in filled for k in new_val_keys):
                        ctype = "빈열→값채워짐"
                    else:
                        ctype = "신규확정등장"
                elif modified:
                    ctype = "기존확정치갱신"
                elif new_empty_keys:
                    ctype = "빈확정열추가"
                else:
                    ctype = "열제거만"

                mod_cols = set()
                for k in modified:
                    for c_i, c_name in enumerate(check_cols):
                        if curr_act_map[k][c_i] != prev_act_map[k][c_i]:
                            mod_cols.add(c_name)

                ym_now = dt[:7].replace("-", ".")
                has_future_lbl = any(p >= ym_now for _, p in new_val_keys)

                all_changes.append({
                    "종목코드": code,
                    "종목명": name,
                    "변경일": dt,
                    "직전거래일": prev_dt,
                    "공백일수": gap_days,
                    "공백재개(>10일)": gap_days > 10,
                    "유형": ctype,
                    "신규확정결산기": ", ".join(f"{f}:{p}" for f, p in new_val_keys) if new_val_keys else "",
                    "추정→확정결산기": ", ".join(f"{f}:{p}" for f, p in est_to_act) if new_val_keys and est_to_act else "",
                    "빈추가결산기": ", ".join(f"{f}:{p}" for f, p in new_empty_keys),
                    "수정결산기": ", ".join(f"{f}:{p}" for f, p in sorted(modified)),
                    "수정항목": ", ".join(sorted(mod_cols)),
                    "Q포함": any(f == "Q" for f, _ in new_val_keys),
                    "Y포함": any(f == "Y" for f, _ in new_val_keys),
                    "미래결산기경고": has_future_lbl,
                    "채택_t*": ctype in {"추정→확정전환", "신규확정등장", "빈열→값채워짐"},
                })
            elif est_changed:
                est_only_rows.append({
                    "종목코드": code,
                    "종목명": name,
                    "변경일": dt,
                    "직전거래일": prev_dt,
                    "공백일수": gap_days,
                })

        ever_est_keys.update(curr_est_map.keys())
        prev_act_map, prev_act_has = curr_act_map, curr_act_has
        prev_est_map = curr_est_map
        prev_dt = dt

df_all = pd.DataFrame(all_changes)
df_est_only = pd.DataFrame(est_only_rows)
df_adopt = df_all[df_all["채택_t*"]].copy().reset_index(drop=True)

df_all.to_csv(OUT_DIR / "fin_earnings_all_changes.csv", index=False, encoding="utf-8-sig")
df_adopt.to_csv(OUT_DIR / "fin_earnings_dates.csv", index=False, encoding="utf-8-sig")
df_est_only.to_csv(OUT_DIR / "fin_est_only_changes.csv", index=False, encoding="utf-8-sig")

# 사후 건전성 검증 지표
ym_col = df_stmt["date"].str[:7].str.replace("-", ".", regex=False)
act_rows = df_stmt[df_stmt["is_est"] == 0]
act_has_any = act_rows[check_cols].notna().any(axis=1)
act_future_ge = int((act_has_any & (act_rows["period"] >= ym_col.loc[act_rows.index])).sum())
act_future_gt = int((act_has_any & (act_rows["period"] > ym_col.loc[act_rows.index])).sum())

audit_summary = pd.DataFrame([{
    "start_date": START_DATE,
    "end_date": END_DATE,
    "n_trade_days": len(date_dirs),
    "n_stocks": len(target_codes),
    "panel_rows": len(df_stmt),
    "panel_cols": df_stmt.shape[1],
    "dup_key_rows": dup_cnt,
    "read_fail": audit["read_fail"],
    "no_table": audit["no_table"],
    "colspan_fallback": audit["colspan_fallback"],
    "strong_but_not_est": audit["strong_but_not_est"],
    "is_est_1_before_20250801": int(((df_stmt["date"] < "2025-08-01") & (df_stmt["is_est"] == 1)).sum()),
    "is_est_1_after_20250801": int(((df_stmt["date"] >= "2025-08-01") & (df_stmt["is_est"] == 1)).sum()),
    "actual_future_period_gt": act_future_gt,
    "actual_future_period_ge_with_val": act_future_ge,
    "total_actual_change_days": len(df_all),
    "adopted_t_star": len(df_adopt),
    "est_to_actual_days": int((df_all["유형"] == "추정→확정전환").sum()),
    "new_actual_days": int((df_all["유형"] == "신규확정등장").sum()),
    "filled_empty_days": int((df_all["유형"] == "빈열→값채워짐").sum()),
    "existing_update_days": int((df_all["유형"] == "기존확정치갱신").sum()),
    "est_only_change_days": len(df_est_only),
}])
audit_summary.to_csv(OUT_DIR / "fin_earnings_audit.csv", index=False, encoding="utf-8-sig")

print("\n=== [1] 패널 및 파싱 복원 감사 ===")
print(f"panel shape: {df_stmt.shape} | 중복키={dup_cnt} | colspan_fallback={audit['colspan_fallback']} | strong_but_not_est={audit['strong_but_not_est']}")
print("is_est 분포 (2025-08-01 전/후):")
print(pd.crosstab(df_stmt["date"] >= "2025-08-01", df_stmt["is_est"], margins=True))
print(f"확정(is_est=0) 중 값 있는 미래/당월 결산기: period > ym = {act_future_gt}, period >= ym = {act_future_ge}")

print("\n=== [2] 변경 유형별 건수 ===")
print(df_all["유형"].value_counts().to_string())
print(f"채택 발표일(t*) 합계: {len(df_adopt)} | 추정치(E)만 변경일(제외): {len(df_est_only)}")

print("\n=== [3] 종목별 요약 ===")
piv = pd.crosstab([df_all["종목코드"], df_all["종목명"]], df_all["유형"]).reset_index()
est_cnt = df_est_only.groupby("종목코드").size().rename("추정치(E)만변경") if not df_est_only.empty else pd.Series(dtype=int)
piv = piv.merge(est_cnt, on="종목코드", how="left").fillna({"추정치(E)만변경": 0})
piv["추정치(E)만변경"] = piv["추정치(E)만변경"].astype(int)
print(piv.to_string(index=False))

print("\n=== [4] 주의 날짜 점검 (2025-08-01, 2025-11-04, 2026-09-02, 공백재개, 미래결산기경고) ===")
chk = df_all[
    df_all["변경일"].isin(["2025-08-01", "2025-11-04", "2026-09-02"])
    | df_all["공백재개(>10일)"]
    | df_all["미래결산기경고"]
]
print(chk[["종목코드", "종목명", "변경일", "직전거래일", "유형", "신규확정결산기", "수정항목", "미래결산기경고"]].to_string(index=False) if not chk.empty else "해당 없음")

print("\n=== [5] 채택 발표일(t*) 전체 목록 ===")
print(df_adopt[["종목코드", "종목명", "변경일", "직전거래일", "유형", "신규확정결산기", "추정→확정결산기", "공백재개(>10일)"]].to_string(index=False))

old_path = Path.home() / "nonlife_earnings_dates.csv"
if old_path.exists():
    df_old = pd.read_csv(old_path, dtype=str, encoding="utf-8-sig")
    print(f"\n=== [6] 수정 전(~/nonlife_earnings_dates.csv) vs 수정 후 ===")
    print(f"수정 전: 전체 {len(df_old)}건 | 비-갱신 {int((~df_old['신규확정결산기'].fillna('').str.contains('기존확정치갱신')).sum())}건 | 기존갱신 {int(df_old['신규확정결산기'].fillna('').str.contains('기존확정치갱신').sum())}건")
    print(f"수정 후: 전체 {len(df_all)}건 | 채택(t*) {len(df_adopt)}건 (추정→확정 {int((df_all['유형']=='추정→확정전환').sum())}) | 기존갱신 {int((df_all['유형']=='기존확정치갱신').sum())}건")
