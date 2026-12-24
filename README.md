# 금융통계 기말 프로젝트 최종 보고서 (손해보험 업종)

- **최종 보고서:** `report/report.md`
- **AI 사용 기록:** `docs/ai_log.md`
- **저장소 주소:** https://github.com/choi1618-del/2026-financial-stats-project

## 핵심 결론 요약 (질문 9개)

- **공통 1:** 약 2년 반 동안 한국 보통주 상위 30위 중 19개(63.3%)가 잔류하고 11개(36.7%)가 교체되었으며(무작위 재배치 기대 0.36개의 53.4배), 전기장비·조선 진입과 화학 이탈, 업종 기준으로는 출판(10종목 이상 기준 전기장비)의 상대 순위 이동이 가장 컸다.
- **공통 2:** 2024-04 말~2026-08 말(경과 28개월, 2025-07 결측·보간 없음, 2025-06→08 2개월 실측 반영) 71개 업종(2,527종목)에서 업종 간 수익률 격차는 모든 지표(누적 VW SD 9.62→85.22%p, 월별 VW SD 7.40→12.82%p 1.73배)에서 확대되었으며, 상위 5개 업종이 전체 분산의 61.29%를 만들었다(손해보험 16위, +87.91%).
- **공통 3:** 2024-04-16~2026-09-01(573거래일, 2025-07 결측·2025-08-01 제외) 71개 업종(2,527종목·2,485쌍)의 전체 평균 쌍별 상관은 0.4117(보통 날 0.2623)이며, 충격일(|Rm| 상위 10%, 0.6764, p<0.001)과 급등일(0.3663)의 초과 동조는 Forbes·Rigobon 보정(발표 이후 추가) 후 사라진 반면(0.1809·0.1957), 급락일만 양(+)의 초과 동조가 남았다(하위 10% 0.3222, 하위 5% 0.4154; 손해보험–은행 0.6096 최고).
- **공통 4:** (작성 예정)
- **재무 1:** (작성 예정)
- **재무 2:** (작성 예정)
- **재무 3:** (작성 예정)
- **재무 4:** (작성 예정)
- **재무 5:** (작성 예정)

## 실행 방법

### 1. 저장소 내려받기 및 패키지 설치

```bash
git clone https://github.com/choi1618-del/2026-financial-stats-project.git
cd 2026-financial-stats-project
python3 -m pip install -r requirements.txt
```

- 리눅스 서버에서는 `python` 대신 `python3`를 사용한다.
- 주요 필요 패키지: `pandas`, `numpy`, `matplotlib`, `scipy`, `python-dotenv` (리눅스 한글 깨짐 방지 시 `NanumGothic` 또는 `Noto Sans CJK KR` 글꼴 필요)

### 2. 원자료 위치 설정

수업 아카이브 원자료(`*_history.csv`)는 용량과 자료 보호를 위해 저장소에 올리지 않았으며, 업종 매핑 파일(`data/processed/sector_map.csv`)만 저장소에 포함되어 있다.

`.env.example`을 `.env`로 복사한 뒤, 원자료(`*_history.csv` 파일들이 모여 있는 폴더) 경로를 `RAW_DATA_DIR`에 적는다.

```bash
cp .env.example .env
# .env 파일 안에 아래처럼 입력 (.env는 .gitignore로 제외됨)
# RAW_DATA_DIR=/path/to/stock_csv_results
```

### 3. 코드 실행 순서

저장소 루트 폴더에서 순서대로 실행한다.

```bash
# 공통 1: 시가총액 순위 변화 -> fig01, fig02 및 q1_*.csv 생성
python3 code/01_q1_rank.py

# 공통 2: 업종 간 수익률 분산 변화 -> fig03, fig04 및 q2_*.csv 생성
python3 code/02_q2_dispersion.py

# 공통 3: 업종 간 상관 변화 · 국면 비교 · Forbes·Rigobon 보정 -> fig05, fig06 및 q3_*.csv 생성
python3 code/03_q3_corr.py
```

- `.env` 파일 없이 바로 실행하려면 앞에 경로를 붙여 돌린다:
  `RAW_DATA_DIR=/path/to/stock_csv_results python3 code/01_q1_rank.py`
- 공통 4~재무 5 스크립트는 확정되는 대로 이 아래에 순서대로 추가한다.

## 그림 · 코드 · CSV 대응표

모든 스크립트는 `RAW_DATA_DIR/*_history.csv`와 `data/processed/sector_map.csv`를 입력으로 읽어 아래 파일들을 생성한다.

| 그림 번호 | 파일명 | 생성 코드 | 입력·대응 CSV (`data/processed/`) |
| :--- | :--- | :--- | :--- |
| 그림 1 | `figures/fig01_q1_top30_dumbbell.png` | `code/01_q1_rank.py` | `q1_top30_start.csv`, `q1_data_audit.csv` |
| 그림 2 | `figures/fig02_q1_sector_moves.png` | `code/01_q1_rank.py` | `q1_sector_moves.csv`, `q1_sector_turnover.csv`, `q1_data_audit.csv` |
| 그림 3 | `figures/fig03_q2_dispersion_trend.png` | `code/02_q2_dispersion.py` | `q2_2_dispersion.csv`, `q2_5_sensitivity.csv`, `q2_data_audit.csv` |
| 그림 4 | `figures/fig04_q2_sector_fan_and_contrib.png` | `code/02_q2_dispersion.py` | `q2_1_monthly.csv`, `q2_3_sector_summary.csv`, `q2_4_topk_contrib.csv` |
| 그림 5 | `figures/fig05_q3_corr_dist_and_rolling.png` | `code/03_q3_corr.py` | `q3_2_corr_pairs.csv`, `q3_3_rolling_corr.csv`, `q3_data_audit.csv` |
| 그림 6 | `figures/fig06_q3_regime_and_boot.png` | `code/03_q3_corr.py` | `q3_4_regime_compare.csv`, `q3_5_boot_dist.csv`, `q3_7_forbes_rigobon.csv`, `q3_data_audit.csv` |

*(공통 4~재무 5 그림 생성 후 아래에 행 추가 예정)*

## 저장한 CSV 파일 목록

- 모든 중간 CSV는 `encoding="utf-8-sig"`, `index=False`(`reset_index()` 적용)로 저장했다.
- 앞자리 0이 사라지지 않도록 다시 읽을 때 `sector_map.csv`는 `dtype={"종목코드": str}`, `q1_*.csv`·`q2_corp_actions.csv`·`q3_0_daily.csv.gz`는 `dtype={"code": str}`로 읽는다. (용량이 큰 파일이 생기면 `.csv.gz`로 저장)

| 파일명 (`data/processed/`) | 한 행의 정의 | 열 이름 | 행 수 |
| :--- | :--- | :--- | :---: |
| `sector_map.csv` | 종목코드 1개의 현재 기준 업종 매핑 | `종목코드, 종목명, 업종명` | 3,515 |
| `q1_data_audit.csv` | 공통 1 원자료 로드·필터·기준선 감사 항목 1개 | `item, value` | 32 |
| `q1_top30_start.csv` | 출발 시점(2024-04-15) 시총 상위 30위 종목 1개 | `code, name, sector, r0, r1, rank_diff, log_diff, mcap0_tril, mcap1_tril, status` | 30 |
| `q1_top30_entered.csv` | 마감 시점(2026-09-01) 상위 30위 신규 진입 종목 1개 | `code, name, sector, r0, r1, rank_diff, log_diff, mcap0_tril, mcap1_tril, is_ipo` | 11 |
| `q1_sector_turnover.csv` | 상위 30위 진입·이탈이 1건 이상 발생한 업종 1개 | `sector, in_cnt, out_cnt, net, in_names, out_names` | 15 |
| `q1_sector_moves.csv` | 양쪽 시점 존재·매핑 종목이 5개 이상인 업종 1개 | `sector, cnt, log_abs_med, log_dir_med, w_log_move, abs_med, abs_mean, mcap0_sum_tril, mcap1_sum_tril, sec_r0, sec_r1, sec_rank_diff` | 67 |
| `q1_sensitivity.csv` | 정의를 하나 바꾼 민감도 점검 케이스 1개 | `check_item, baseline_setting, alt_setting, metric, value` | 6 |
| `q2_data_audit.csv` | 공통 2 원자료 로드·필터·결측월(2025-07)·기준선 감사 항목 1개 | `item, value` | 24 |
| `q2_corp_actions.csv` | 기업 이벤트 보정(1.4/0.7) 적용 종목×월 1건 | `ym, elapsed_m, code, name, sector, price_ratio, share_ratio, raw_ret_pct, adj_ret_pct` | 422 |
| `q2_1_monthly.csv` | 관측 월 × 업종 1개 (28개 관측월 × 71업종) | `ym, elapsed_m, sector, n_stocks_m, ret_vw_pct, ret_ew_pct, cum_vw_pct, cum_ew_pct, cum_rel_mkt_pct, cum_log_pct` | 1,988 |
| `q2_2_dispersion.csv` | 관측 구간 1개 (2025-08은 2개월 실측, `mon_*`는 NaN) | `t_cum, elapsed_m, ym, mkt_cum_pct, cum_var_vw, cum_sd_vw, cum_iqr_vw, cum_range_vw, cum_sd_ew, cum_iqr_ew, cum_sd_rel_mkt, cum_sd_log, rw_base_log_sd, interval_sd_vw, mon_sd_vw, mon_iqr_vw, mon_sd_ew, mon_iqr_ew, mon_sd_log` | 27 |
| `q2_3_sector_summary.csv` | 최종 시점 업종 1개 | `rank_end, sector, n_stocks, cum_vw_pct, cum_ew_pct, vw_ew_diff, cum_log_pct, cagr_pct` | 71 |
| `q2_4_topk_contrib.csv` | 상위·하위 제외 업종 수 k 1개 | `k, removed_top_sector, top_ret_pct, var_red_top_pct, removed_bot_sector, bot_ret_pct, var_red_bot_pct` | 15 |
| `q2_5_sensitivity.csv` | 정의 변경 및 추세 검정 지표 1개 | `metric, label, n_pts, first_6m, last_6m, diff_6m, ratio_6m, half1, half2, spearman_rho, spearman_p, ols_slope_pm, ols_p` | 8 |
| `q3_0_daily.csv.gz` | 공통 3 필터 통과 종목×거래일 1건 (약 25 MB, `.gitignore` 제외·로컬 생성) | `date, code, name, sector, close, mktcap, mcap_prev, gap_days, ret` | 로컬 생성 |
| `q3_data_audit.csv` | 공통 3 원자료 로드·필터·공백일·FR 보정 감사 항목 1개 | `item, value` | 27 |
| `q3_1_sector_daily.csv` | 거래일 1개 (시장 수익률·국면 플래그·71업종 원/시장차감 수익률) | `date, mkt_ret_pct, abs_mkt_ret_pct, is_shock_10, is_crash_10, is_surge_10, is_crash_05, is_surge_05, raw_<업종명>(71), ex_<업종명>(71)` | 573 |
| `q3_2_corr_pairs.csv` | 전체 기간 업종 쌍 1개 (71×70/2) | `sector_a, sector_b, corr_raw_pearson, corr_raw_spearman, corr_ex_mkt, corr_ew` | 2,485 |
| `q3_3_rolling_corr.csv` | 롤링 기준 거래일 1개 (60일·20일 비교) | `date, roll60_raw, roll60_raw_sp, roll60_ex_mkt, roll60_pc1_pct, roll60_k_eff, roll20_raw, roll20_raw_sp, roll20_ex_mkt, roll20_k_eff` | 514 |
| `q3_3_quarter_corr.csv` | 비겹침 연도-분기 1개 (15거래일 이상) | `quarter, n_days, k_eff, first_date, last_date, mkt_ret_cum_pct, mkt_vol_ann, corr_raw_mean, corr_raw_med, corr_raw_sp, corr_ex_mean, pc1_pct` | 10 |
| `q3_4_regime_compare.csv` | 시장 국면 1개 (보통·유사변동·충격·급락·급등·극단 5%) | `regime, n_days, k_eff, mkt_ret_mean, mkt_abs_mean, corr_raw, corr_raw_sp, med_raw, pos_pair_pct, pc1_pct, corr_ex_mkt, corr_ew, boot_ci_95, p_val_raw, p_val_ex` | 7 |
| `q3_5_boot_dist.csv` | 보통일 무작위 추출 시뮬레이션 1회 (시드 2026) | `sim_id, boot_shock_raw, boot_shock_ex, boot_crash_raw, boot_crash_ex` | 1,000 |
| `q3_6_rolling_sensitivity.csv` | 롤링 창 길이 민감도 비교 지표×창 길이 1개 | `series, window, n_dates, mean, sd, min, min_date, max, max_date, range_width, corr_60_vs_20` | 6 |
| `q3_7_forbes_rigobon.csv` | Forbes·Rigobon 변동성 보정 비교 쌍 1개 | `role, comparison, n_hi, n_lo, k_eff_hi, k_eff_lo, var_hi, var_lo, delta, rho_hi_pearson, rho_hi_spearman, rho_lo_pearson, fr_pair_mean, fr_on_mean, diff_raw, diff_after_fr, note` | 7 |

*(공통 4~재무 5 CSV 생성 후 아래에 행 추가 예정)*
