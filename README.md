# 금융통계 기말 프로젝트 최종 보고서

- **최종 보고서:** [최종 보고서 보기](report/report.md)
- **AI 사용 기록:** [AI 사용 기록 보기](docs/ai_log.md)
- **저장소 주소:** https://github.com/choi1618-del/2026-financial-stats-project

---

## 핵심 결론 요약 (질문 9개)

- **공통 1:** 약 2년 반 동안 한국 보통주 상위 30위 중 19개(63.3%)가 잔류하고 11개(36.7%)가 교체되었으며(무작위 재배치 기대 0.36개의 53.4배), 전기장비·조선 진입과 화학 이탈, 업종 기준으로는 출판(10종목 이상 기준 전기장비)의 상대 순위 이동이 가장 컸다.

- **공통 2:** 2024-04 말~2026-08 말(경과 28개월, 2025-07 결측·보간 없음, 2025-06→08 2개월 실측 반영) 71개 업종(2,527종목)에서 업종 간 수익률 격차는 모든 지표(누적 VW SD 9.62→85.22%p, 월별 VW SD 7.40→12.82%p 1.73배)에서 확대되었으며, 상위 5개 업종이 전체 분산의 61.29%를 만들었다(손해보험 16위, +87.91%).

- **공통 3:** 2024-04-16~2026-09-01(573거래일, 2025-07 결측·2025-08-01 제외) 71개 업종(2,527종목·2,485쌍)의 전체 평균 쌍별 상관은 0.4117(보통 날 0.2623)이며, 충격일(|Rm| 상위 10%, 0.6764, p<0.001)과 급등일(0.3663)의 초과 동조는 Forbes·Rigobon 보정(발표 이후 추가) 후 사라진 반면(0.1809·0.1957), 급락일만 양(+)의 초과 동조가 남았다(하위 10% 0.3222, 하위 5% 0.4154; 손해보험–은행 0.6096 최고).

- **공통 4:** 기간 내(71개 업종·2,492종목)에서 거래량 급증(직전 20일 평균의 3배 이상, 34,059건)은 가격을 앞서기보다 당일에 함께 움직였으며(당일 +4.72%, 급증 뒤 5·10·20일 평균 +0.58%·+0.77%·+0.80%, 20일 중앙값 -1.76%, 20일 뒤 주가가 오른 비율 43.1%로 평상일 43.6%와 비슷), 급증 기준을 5가지 정의·12개 조합으로 바꿔도 20일 중앙값이 모두 음수(-2.73%에서 -1.23%)여서 결론은 바뀌지 않았다.

- **재무 1:** 기간 내(8종목 583거래일, 인카금융서비스 579거래일, 신규 상장 서울보증보험 2025-03-14 이후 348거래일) 손해보험 보통주 10종목에서 T0 초기 확정 연간 영업이익률(주지표, 중앙값 9.84%)과 누적수익률은 음(-)의 상관(r=-0.6824, p=0.0297; ρ=-0.5636, p=0.0897)을 보인 반면, 동시기 ΔOPM은 강한 양(+)의 상관(r=0.8149, p=0.0041; ρ=0.6364, p=0.0479; 원수·재보험 8종목 r=0.8940, p=0.0027, ρ=0.5476, p=0.1600)을 나타내어 초기 고마진·마진 둔화 그룹(5개사, 평균 +45.96%, 중앙값 +35.94%)보다 초기 저마진·마진 개선 그룹(5개사, 평균 +128.34%, 중앙값 +101.17%)의 수익률이 높았다.

- **재무 2:** 기간 내 손해보험 분기 t* 90건 중 직전일 영업이익 추정치(E)와 ±10거래일 창을 모두 확보한 27건(6개사: Beat 14, Miss 13, Inline 0; GA 2개사 12건·원수·재보험 4개사 15건)의 시장조정 CAR(기준 시장수익률 R_m: 보통주 2,537사 시총가중) 격차는 t+0 +0.04%p에서 t+10 +3.99%p(Beat -2.31% vs Miss -6.30%, Welch p=0.1279, MWU p=0.1204)로 벌어졌으나 전 구간 비유의였고, t+10 격차의 62.7%(2.50%p)는 발표 시점 장세 차이(RawCR 격차 +1.49%p)에서 비롯되었으며, 표 반영일 부근 거래량 중앙값(0.64~0.85배)이 낮아 반영 시차(Reporting Lag) 한계상 10일 내 반응 종료를 특정할 수 없었다.

- **재무 3:** 손해보험 분기 t* 90건 중 발표 전 추정치(E) 이력을 확보한 6개사 35건(Beat 19, Miss 16, Inline 0; GA 2개사 17건·원수·재보험 4개사 18건) 기준 평균 MAPE는 35.49%(중앙값 MedAPE 13.33%), 평균 MPE는 +9.94%(중앙값 +0.64%), 평균 ΔAPE는 -1.98%p였다. 단일 분기 극단치인 현대해상(n=1, MAPE 251.72%, MPE -251.72%)을 제외하면 다수 분기(n≥3) 기준 에이플러스에셋(n=9, MAPE 69.72%, Beat 8/Miss 1)의 오차가 가장 컸고 삼성화재(n=9, MAPE 6.54%, MedAPE 3.53%, 평균 수정 4.33회, ΔAPE -3.91%p)가 가장 정확했으며, 오차 상위 5건은 모두 발표 전 수정 0회였고 분기별 방향 반전(2024.03·06 전원 상회 → 2024.12·2025.09 전원 하회) 및 유형별 부호 반전(GA MPE +37.32% vs 원수·재보험 -15.92%)이 확인돼 일관된 업종 전체 편향으로 보기 어려웠다.

- **재무 4:** 손해보험 원수·재보험 7개사(573거래일)에서 평균 부채비율이 높을수록 연율화 변동성(r=0.67, ρ=0.46)보다 최대낙폭 MDD(r=-0.94, ρ=-1.00, 1~7위 순위 일치)가 더 깊었고, 급락일(하위 10%, Rm≤-1.80%, 58일)에도 고부채 4개사가 저부채 3개사보다 변동성(51.68% vs 47.18%, 보통일 47.73% vs 40.71%)·일평균 수익률(-2.22% vs -1.60%)·하방 5% VaR(-7.26% vs -5.88%) 모두 불리했으나 시장차감(-1.31%p)과 GA 포함 10개사(-5.59%p) 기준에서는 변동성 격차 부호가 역전되었다.

- **재무 5:** 동일기간 손해보험 9개사(573거래일) 중 8개사(88.9%)가 초기 저PBR(<1, 전원 ROE>0)이었고 2년 반 뒤 평균 +100.37%(중앙값 +106.81%) 상승했으나, 종료 확정 PBR 기준 해소는 에이플러스에셋 1개사(12.5%, 0.65→1.31, +250.35%)뿐이고 원수·재보험 7개사는 모두 1 미만에 머물렀다(초기 고PBR 인카금융서비스 1개사 +195.71%). 별도 추가한 로그 분해 결과 롯데손해보험·흥국화재의 PBR 상승은 주가가 아닌 BPS 감소에서 비롯됐다.

---

## 실행 방법

### 1. 저장소 내려받기 및 패키지 설치

```bash
git clone [https://github.com/choi1618-del/2026-financial-stats-project.git](https://github.com/choi1618-del/2026-financial-stats-project.git)
cd 2026-financial-stats-project
python3 -m pip install -r requirements.txt
```

- 리눅스 서버에서는 `python` 대신 `python3`를 사용한다.
- 주요 필요 패키지: `pandas`, `numpy`, `matplotlib`, `scipy`, `python-dotenv` (리눅스 한글 깨짐 방지 시 `NanumGothic` 또는 `Noto Sans CJK KR` 글꼴 필요)

### 2. 원자료 위치 설정

수업 아카이브 원자료(`*_history.csv`, 일별 HTML)는 용량과 자료 보호를 위해 저장소에 올리지 않았으며, 업종 매핑 파일(`data/processed/sector_map.csv`)과 손해보험 재무 패널(`data/processed/fin_stmt_panel.csv.gz`, 약 196 KB)만 저장소에 포함되어 있다.

`.env.example`을 `.env`로 복사한 뒤, 원자료(`*_history.csv` 파일들이 모여 있는 폴더) 경로를 `RAW_DATA_DIR`에 적는다.

```bash
cp .env.example .env
# .env 파일 안에 아래처럼 입력 (.env는 .gitignore로 제외됨)
# RAW_DATA_DIR=/path/to/stock_csv_results
```

- `code/05_fin_earnings_dates.py`는 HTML 원자료 폴더 `/mnt/data/stock`을 직접 읽어 `fin_stmt_panel.csv.gz`와 `fin_earnings_*.csv`를 재생성한다(다른 환경에서 재실행할 경우 스크립트 상단 `ROOT` 경로를 수정한다).

### 3. 코드 실행 순서

저장소 루트 폴더에서 순서대로 실행한다.

```bash
# 공통 1: 시가총액 순위 변화 -> fig01, fig02 및 q1_*.csv 생성
python3 code/01_q1_rank.py

# 공통 2: 업종 간 수익률 분산 변화 -> fig03, fig04 및 q2_*.csv 생성
python3 code/02_q2_dispersion.py

# 공통 3: 업종 간 상관 변화 · 국면 비교 · Forbes·Rigobon 보정 -> fig05, fig06 및 q3_*.csv 생성
python3 code/03_q3_corr.py

# 공통 4: 거래량 급증 전·당일·사후 수익률 및 정의 민감도 -> fig07, fig08 및 q4_*.csv 생성
python3 code/04_q4_volume.py

# 재무 공통: 손해보험 10종목 기업실적분석표 HTML 엔티티(&#40;E&#41;) 복원 및 실적 발표일(t*) 90건 탐지
python3 code/05_fin_earnings_dates.py

# 재무 1: 초기 연간 OPM·동시기 ΔOPM vs 누적수익률 -> fig09~fig11 및 fin_q1_*.csv 생성
python3 code/06_fin_q1.py

# 재무 2: 분기 실적 발표 전후(t-10~t+10) 시장조정 CAR · 시차 진단 -> fig12~fig14 및 fin_q2_*.csv 생성
python3 code/07_fin_q2.py

# 재무 3: 분기 영업이익 추정 오차 분포 · 발표 전 60일 수정 궤적 · 방향 쏠림 -> fig15~fig17 및 fin_q3_*.csv 생성
python3 code/08_fin_q3.py

# 재무 4: 확정 부채비율 vs 연율화 변동성·MDD 및 시장 급락 구간 비교 -> fig18~fig19 및 fin_q4_*.csv 생성
python3 code/09_fin_q4.py

# 재무 5: 초기 저PBR(<1) 비중·ROE 양수 수익률 경로·해소/유지 및 로그 분해(별도 추가) -> fig20~fig22 및 fin_q5_*.csv 생성
python3 code/10_fin_q5.py
```

- `.env` 파일 없이 바로 실행하려면 앞에 경로를 붙여 돌린다: `RAW_DATA_DIR=/path/to/stock_csv_results python3 code/01_q1_rank.py`
- `code/08_fin_q3.py`는 `RAW_DATA_DIR`을 쓰지 않고 `data/processed/sector_map.csv`, `fin_stmt_panel.csv.gz`, `fin_earnings_dates.csv`만 입력으로 사용한다. *(단, 저장소의 `fig15~fig17` 최종 이미지는 `fin_q3_*.csv`를 바탕으로 이중축 제거·기준선·하단 출처 형식으로 별도 재작도한 버전이므로 `code/08_fin_q3.py`를 재실행하면 기존 그래프 형식으로 덮어써진다.)*
- `code/09_fin_q4.py`와 `code/10_fin_q5.py`는 본 실행에서 `code/03_q3_corr.py`가 생성한 `data/processed/q3_0_daily.csv.gz` 폴백 주가 패널을 사용했다.

---

## 그림 · 코드 · CSV 대응표

모든 스크립트는 `RAW_DATA_DIR/*_history.csv`와 `data/processed/sector_map.csv`(재무 스크립트는 `fin_stmt_panel.csv.gz` 추가; `08_fin_q3.py`는 `RAW_DATA_DIR` 미사용, `09_fin_q4.py`·`10_fin_q5.py`는 본 실행에서 `q3_0_daily.csv.gz` 사용)를 입력으로 읽어 아래 파일들을 생성한다.

| 그림 번호 | 파일명 | 생성 코드 | 입력·대응 CSV (`data/processed/`) |
| :--- | :--- | :--- | :--- |
| 그림 1 | `figures/fig01_q1_top30_dumbbell.png` | `code/01_q1_rank.py` | `q1_top30_start.csv`, `q1_data_audit.csv` |
| 그림 2 | `figures/fig02_q1_sector_moves.png` | `code/01_q1_rank.py` | `q1_sector_moves.csv`, `q1_sector_turnover.csv`, `q1_data_audit.csv` |
| 그림 3 | `figures/fig03_q2_dispersion_trend.png` | `code/02_q2_dispersion.py` | `q2_2_dispersion.csv`, `q2_5_sensitivity.csv`, `q2_data_audit.csv` |
| 그림 4 | `figures/fig04_q2_sector_fan_and_contrib.png` | `code/02_q2_dispersion.py` | `q2_1_monthly.csv`, `q2_3_sector_summary.csv`, `q2_4_topk_contrib.csv` |
| 그림 5 | `figures/fig05_q3_corr_dist_and_rolling.png` | `code/03_q3_corr.py` | `q3_2_corr_pairs.csv`, `q3_3_rolling_corr.csv`, `q3_data_audit.csv` |
| 그림 6 | `figures/fig06_q3_regime_and_boot.png` | `code/03_q3_corr.py` | `q3_4_regime_compare.csv`, `q3_5_boot_dist.csv`, `q3_7_forbes_rigobon.csv`, `q3_data_audit.csv` |
| 그림 7 | `figures/fig07_q4_volume_trajectory_and_defs.png` | `code/04_q4_volume.py` | `q4_2_def_summary.csv`, `q4_3_dir_summary.csv`, `q4_data_audit.csv` |
| 그림 8 | `figures/fig08_q4_sector_car_and_kc_heatmap.png` | `code/04_q4_volume.py` | `q4_4_sector_summary.csv`, `q4_6_kc_sensitivity.csv`, `q4_data_audit.csv` |
| 그림 9 | `figures/fig09_fin_q1_init_vs_ret.png` | `code/06_fin_q1.py` | `fin_q1_table.csv`, `fin_q1_stats.csv`, `fin_q1_data_audit.csv` |
| 그림 10 | `figures/fig10_fin_q1_delta_vs_ret.png` | `code/06_fin_q1.py` | `fin_q1_table.csv`, `fin_q1_stats.csv`, `fin_q1_data_audit.csv` |
| 그림 11 | `figures/fig11_fin_q1_quadrant_bar.png` | `code/06_fin_q1.py` | `fin_q1_table.csv`, `fin_q1_data_audit.csv` |
| 그림 12 | `figures/fig12_fin_q2_car_curve.png` | `code/07_fin_q2.py` | `fin_q2_curves.csv`, `fin_q2_events.csv`, `fin_q2_data_audit.csv` |
| 그림 13 | `figures/fig13_fin_q2_beat_miss_gap.png` | `code/07_fin_q2.py` | `fin_q2_speed.csv`, `fin_q2_data_audit.csv` |
| 그림 14 | `figures/fig14_fin_q2_lag_diag.png` | `code/07_fin_q2.py` | `fin_q2_lag_diag.csv`, `fin_q2_data_audit.csv` |
| 그림 15 | `figures/fig15_fin_q3_firm_errors.png` | `code/08_fin_q3.py` (CSV 재작도본) | `fin_q3_by_firm.csv`, `fin_q3_data_audit.csv` |
| 그림 16 | `figures/fig16_fin_q3_qtr_bias.png` | `code/08_fin_q3.py` (CSV 재작도본) | `fin_q3_by_qtr.csv`, `fin_q3_data_audit.csv` |
| 그림 17 | `figures/fig17_fin_q3_traj_gap.png` | `code/08_fin_q3.py` (CSV 재작도본) | `fin_q3_traj_summary.csv`, `fin_q3_data_audit.csv` |
| 그림 18 | `figures/fig18_fin_q4_dr_vs_vol.png` | `code/09_fin_q4.py` | `fin_q4_firm_summary.csv`, `fin_q4_corr_stats.csv`, `fin_q4_data_audit.csv` |
| 그림 19 | `figures/fig19_fin_q4_regime_vol.png` | `code/09_fin_q4.py` | `fin_q4_regime_summary.csv`, `fin_q4_firm_summary.csv`, `fin_q4_sensitivity.csv`, `fin_q4_data_audit.csv` |
| 그림 20 | `figures/fig20_fin_q5_low_pbr_share.png` | `code/10_fin_q5.py` | `fin_q5_firm_summary.csv`, `fin_q5_group_summary.csv`, `fin_q5_data_audit.csv` |
| 그림 21 | `figures/fig21_fin_q5_cum_paths.png` | `code/10_fin_q5.py` | `fin_q5_cum_paths.csv`, `fin_q5_firm_summary.csv`, `fin_q5_data_audit.csv` |
| 그림 22 | `figures/fig22_fin_q5_pbr_and_decomp.png` | `code/10_fin_q5.py` | `fin_q5_firm_summary.csv`, `fin_q5_sensitivity.csv`, `fin_q5_data_audit.csv` |

---

## 저장한 CSV 파일 목록

- 모든 중간 CSV는 `encoding="utf-8-sig"`, `index=False`(`reset_index()` 적용)로 저장했다.
- 앞자리 `0`이 사라지지 않도록 다시 읽을 때 `sector_map.csv`·`fin_earnings_all_changes.csv`·`fin_earnings_dates.csv`·`fin_est_only_changes.csv`·`fin_q1_table.csv`·`fin_q2_events.csv`·`fin_q3_events.csv`·`fin_q3_by_firm.csv`·`fin_q4_firm_summary.csv`·`fin_q5_firm_summary.csv`·`fin_q5_cum_paths.csv`는 `dtype={"종목코드": str}`, `q1_*.csv`·`q2_corp_actions.csv`·`q3_0_daily.csv.gz`·`q4_0_daily.csv.gz`·`q4_1_signals.csv.gz`·`fin_stmt_panel.csv.gz`는 `dtype={"code": str}`로 읽는다. (용량이 큰 파일이 생기면 `.csv.gz`로 저장)

| 파일명 (`data/processed/`) | 한 행의 정의 | 열 이름 | 행 수 |
| :--- | :--- | :--- | :---: |
| `sector_map.csv` | 종목코드 1개의 현재 기준 업종 매핑 | 종목코드, 종목명, 업종명 | 3,515 |
| `q1_data_audit.csv` | 공통 1 원자료 로드·필터·기준선 감사 항목 1개 | item, value | 32 |
| `q1_top30_start.csv` | 출발 시점(2024-04-15) 시총 상위 30위 종목 1개 | code, name, sector, r0, r1, rank_diff, log_diff, mcap0_tril, mcap1_tril, status | 30 |
| `q1_top30_entered.csv` | 마감 시점(2026-09-01) 상위 30위 신규 진입 종목 1개 | code, name, sector, r0, r1, rank_diff, log_diff, mcap0_tril, mcap1_tril, is_ipo | 11 |
| `q1_sector_turnover.csv` | 상위 30위 진입·이탈이 1건 이상 발생한 업종 1개 | sector, in_cnt, out_cnt, net, in_names, out_names | 15 |
| `q1_sector_moves.csv` | 양쪽 시점 존재·매핑 종목이 5개 이상인 업종 1개 | sector, cnt, log_abs_med, log_dir_med, w_log_move, abs_med, abs_mean, mcap0_sum_tril, mcap1_sum_tril, sec_r0, sec_r1, sec_rank_diff | 67 |
| `q1_sensitivity.csv` | 정의를 하나 바꾼 민감도 점검 케이스 1개 | check_item, baseline_setting, alt_setting, metric, value | 6 |
| `q2_data_audit.csv` | 공통 2 원자료 로드·필터·결측월(2025-07)·기준선 감사 항목 1개 | item, value | 24 |
| `q2_corp_actions.csv` | 기업 이벤트 보정(1.4/0.7) 적용 종목×월 1건 | ym, elapsed_m, code, name, sector, price_ratio, share_ratio, raw_ret_pct, adj_ret_pct | 422 |
| `q2_1_monthly.csv` | 관측 월 × 업종 1개 (28개 관측월 × 71업종) | ym, elapsed_m, sector, n_stocks_m, ret_vw_pct, ret_ew_pct, cum_vw_pct, cum_ew_pct, cum_rel_mkt_pct, cum_log_pct | 1,988 |
| `q2_2_dispersion.csv` | 관측 구간 1개 (2025-08은 2개월 실측, `mon_*`는 NaN) | t_cum, elapsed_m, ym, mkt_cum_pct, cum_var_vw, cum_sd_vw, cum_iqr_vw, cum_range_vw, cum_sd_ew, cum_iqr_ew, cum_sd_rel_mkt, cum_sd_log, rw_base_log_sd, interval_sd_vw, mon_sd_vw, mon_iqr_vw, mon_sd_ew, mon_iqr_ew, mon_sd_log | 27 |
| `q2_3_sector_summary.csv` | 최종 시점 업종 1개 | rank_end, sector, n_stocks, cum_vw_pct, cum_ew_pct, vw_ew_diff, cum_log_pct, cagr_pct | 71 |
| `q2_4_topk_contrib.csv` | 상위·하위 제외 업종 수 k 1개 | k, removed_top_sector, top_ret_pct, var_red_top_pct, removed_bot_sector, bot_ret_pct, var_red_bot_pct | 15 |
| `q2_5_sensitivity.csv` | 정의 변경 및 추세 검정 지표 1개 | metric, label, n_pts, first_6m, last_6m, diff_6m, ratio_6m, half1, half2, spearman_rho, spearman_p, ols_slope_pm, ols_p | 8 |
| `q3_0_daily.csv.gz` | 공통 3 필터 통과 종목×거래일 1건 (약 25 MB, `.gitignore` 제외·로컬 생성) | date, code, name, sector, close, mktcap, mcap_prev, gap_days, ret | 로컬 생성 |
| `q3_data_audit.csv` | 공통 3 원자료 로드·필터·공백일·FR 보정 감사 항목 1개 | item, value | 27 |
| `q3_1_sector_daily.csv` | 거래일 1개 (시장 수익률·국면 플래그·71업종 원/시장차감 수익률) | date, mkt_ret_pct, abs_mkt_ret_pct, is_shock_10, is_crash_10, is_surge_10, is_crash_05, is_surge_05, raw_<업종명>(71), ex_<업종명>(71) | 573 |
| `q3_2_corr_pairs.csv` | 전체 기간 업종 쌍 1개 (71×70/2) | sector_a, sector_b, corr_raw_pearson, corr_raw_spearman, corr_ex_mkt, corr_ew | 2,485 |
| `q3_3_rolling_corr.csv` | 롤링 기준 거래일 1개 (60일·20일 비교) | date, roll60_raw, roll60_raw_sp, roll60_ex_mkt, roll60_pc1_pct, roll60_k_eff, roll20_raw, roll20_raw_sp, roll20_ex_mkt, roll20_k_eff | 514 |
| `q3_3_quarter_corr.csv` | 비겹침 연도-분기 1개 (15거래일 이상) | quarter, n_days, k_eff, first_date, last_date, mkt_ret_cum_pct, mkt_vol_ann, corr_raw_mean, corr_raw_med, corr_raw_sp, corr_ex_mean, pc1_pct | 10 |
| `q3_4_regime_compare.csv` | 시장 국면 1개 (보통·유사변동·충격·급락·급등·극단 5%) | regime, n_days, k_eff, mkt_ret_mean, mkt_abs_mean, corr_raw, corr_raw_sp, med_raw, pos_pair_pct, pc1_pct, corr_ex_mkt, corr_ew, boot_ci_95, p_val_raw, p_val_ex | 7 |
| `q3_5_boot_dist.csv` | 보통일 무작위 추출 시뮬레이션 1회 (시드 2026) | sim_id, boot_shock_raw, boot_shock_ex, boot_crash_raw, boot_crash_ex | 1,000 |
| `q3_6_rolling_sensitivity.csv` | 롤링 창 길이 민감도 비교 지표×창 길이 1개 | series, window, n_dates, mean, sd, min, min_date, max, max_date, range_width, corr_60_vs_20 | 6 |
| `q3_7_forbes_rigobon.csv` | Forbes·Rigobon 변동성 보정 비교 쌍 1개 | role, comparison, n_hi, n_lo, k_eff_hi, k_eff_lo, var_hi, var_lo, delta, rho_hi_pearson, rho_hi_spearman, rho_lo_pearson, fr_pair_mean, fr_on_mean, diff_raw, diff_after_fr, note | 7 |
| `q4_0_daily.csv.gz` | 공통 4 필터 통과 종목×거래일 1건 (약 35.7 MB, `.gitignore` 제외·로컬 생성) | date, code, name, sector, close, vol, mktcap, gap_days, ret_capped, adj_idx, is_corp_event, is_bad_path | 로컬 생성 |
| `q4_1_signals.csv.gz` | `[t-5, t+20]` 충족 유효 거래일 표본 1건 (약 90.8 MB, `.gitignore` 제외·로컬 생성) | date, quarter, code, sector, vol_ratio20, ret_pre5, ret_d0, fwd_5d, fwd_10d, fwd_20d, car_5d, car_10d, car_20d, trig_base_3x, trig_alt_2x, trig_alt_5x, trig_z60_3, trig_to_3x | 로컬 생성 |
| `q4_data_audit.csv` | 공통 4 원자료 로드·필터·공백·이상치·급증 건수 감사 항목 1개 | item, value | 19 |
| `q4_2_def_summary.csv` | 급증 정의 1개 (5종 + 평상일 기준선, 일별 NW 검정 포함) | def_id, definition, n_events, n_dates, pre5_mean, d0_mean, fwd5_mean, fwd10_mean, fwd20_mean, fwd5_med, fwd10_med, fwd20_med, car5_mean, car10_mean, car20_mean, car20_med, car20_date_mean, car20_nw_t, car20_nw_p, win20_pct, car20_win_pct | 6 |
| `q4_3_dir_summary.csv` | 당일(`t=0`) 주가 방향 1개 (전체·상승·하락·보합·평상일) | direction, n_events, n_dates, pre5_mean, d0_mean, fwd5_mean, fwd10_mean, fwd20_mean, fwd5_med, fwd10_med, fwd20_med, car5_mean, car10_mean, car20_mean, car20_med, car20_date_mean, car20_nw_t, car20_nw_p, win20_pct, car20_win_pct | 5 |
| `q4_4_sector_summary.csv` | 업종 1개 (기본 급증 20건 이상, 사후 20일 CAR 순) | sector, n_events, n_dates, pre5_mean, d0_mean, fwd5_mean, fwd10_mean, fwd20_mean, fwd5_med, fwd10_med, fwd20_med, car5_mean, car10_mean, car20_mean, car20_med, car20_date_mean, car20_nw_t, car20_nw_p, win20_pct, car20_win_pct, rank_car20 | 71 |
| `q4_5_interactive_agg.csv` | 업종×분기×방향×정의 집계 1개 (조건별 합계 집계) | sector, quarter, dir, n, pre5, d0, f5, f10, f20, c5, c10, c20, w20, def_id | 8,324 |
| `q4_6_kc_sensitivity.csv` | 이동평균 창(k)×배수(c) 조합 1개 (4×3=12조합 민감도) | k_days, c_mult, n_events, n_dates, pre5_mean, d0_mean, fwd5_mean, fwd10_mean, fwd20_mean, fwd5_med, fwd10_med, fwd20_med, car5_mean, car10_mean, car20_mean, car20_med, car20_date_mean, car20_nw_t, car20_nw_p, win20_pct, car20_win_pct | 12 |
| `fin_stmt_panel.csv.gz` | 종목×거래일×주기(Y/Q)×결산기 기업실적분석표 1행 (`&#40;E&#41;` 복원본, 약 196 KB) | date, code, name, freq, period, is_est, 매출액, 영업이익, 당기순이익, 영업이익률, ROE, 부채비율, EPS, PER, BPS, PBR, 주당배당금, 배당수익률, 배당성향 | 55,737 |
| `fin_earnings_audit.csv` | 실적표 파싱 복원 및 변경일 탐지 감사 요약 1건 | start_date, end_date, n_trade_days, n_stocks, panel_rows, panel_cols, dup_key_rows, read_fail, no_table, colspan_fallback, strong_but_not_est, is_est_1_before_20250801, is_est_1_after_20250801, actual_future_period_gt, actual_future_period_ge_with_val, total_actual_change_days, adopted_t_star, est_to_actual_days, new_actual_days, filled_empty_days, existing_update_days, est_only_change_days | 1 |
| `fin_earnings_all_changes.csv` | 확정 실적표(`is_est=0`)가 전일 대비 바뀐 종목×거래일 1건 | 종목코드, 종목명, 변경일, 직전거래일, 공백일수, 공백재개(>10일), 유형, 신규확정결산기, 추정→확정결산기, 빈추가결산기, 수정결산기, 수정항목, Q포함, Y포함, 미래결산기경고, 채택_t* | 104 |
| `fin_earnings_dates.csv` | 채택된 실적 발표일(t*: 추정→확정전환 89건 + 신규확정등장 1건) 1건 | 종목코드, 종목명, 변경일, 직전거래일, 공백일수, 공백재개(>10일), 유형, 신규확정결산기, 추정→확정결산기, 빈추가결산기, 수정결산기, 수정항목, Q포함, Y포함, 미래결산기경고, 채택_t* | 90 |
| `fin_est_only_changes.csv` | 확정 실적은 그대로고 추정치 `(E)`만 바뀐 종목×거래일 1건 | 종목코드, 종목명, 변경일, 직전거래일, 공백일수 | 197 |
| `fin_q1_data_audit.csv` | 재무 1 원자료·복원 패널·자본이벤트 보정·중앙값 감사 항목 1개 | item, value | 17 |
| `fin_q1_table.csv` | 손해보험 보통주 종목 1개 (초기·최종 OPM, 변화폭, 누적수익률, 4분면) | 종목코드, 종목명, 유형, 관측시작일, 관측종료일, 관측거래일수, 초기결산기, 최종결산기, 초기OPM(%), 최종OPM(%), OPM변화(%p), 평균OPM_보조(%), 누적수익률(%), 그룹구분 | 10 |
| `fin_q1_stats.csv` | 표본(전체 10·원수재보험 8) × 설명변수 상관·회귀 통계 1행 | 표본, 설명변수, pearson_r, pearson_p, spearman_rho, spearman_p, slope, intercept | 6 |
| `fin_q2_data_audit.csv` | 재무 2 원자료·시장수익률·제외 내역·시차 진단 감사 항목 1개 | item, value | 32 |
| `fin_q2_events.csv` | 재무 2 유효 분기 실적 발표 이벤트 1건 (±10일 시장조정·미조정 CAR) | 종목코드, 종목명, 업종유형, 이벤트유형, 결산분기, 동일일_Q개수, 발표일, 직전거래일, 추정영업이익, 확정영업이익, 서프라이즈율(%), 구분, abs_surp_ge5, t-10~t+10(21열), raw_t-10~raw_t+10(21열) | 27 |
| `fin_q2_curves.csv` | 재무 2 그룹(Beat·Miss) × 경과일(k=-10~+10) CAR 요약 1행 | 구분, k, 시점, n, mean, median, se | 42 |
| `fin_q2_speed.csv` | 재무 2 경과 시점별 Beat vs Miss CAR·격차·유의성 검정 1행 | 시점, Beat_n, Beat_평균(%), Beat_중앙값(%), Beat_p0, Miss_n, Miss_평균(%), Miss_중앙값(%), Miss_p0, 평균격차(%p), 중앙값격차(%p), Welch_t, t_pvalue, MWU_pvalue | 8 |
| `fin_q2_sensitivity.csv` | 재무 2 민감도 조건(4종) × 주요 시점(5개) 요약 1행 | 민감도구분, 시점, Beat_n, Miss_n, Beat_평균(%), Miss_평균(%), 평균격차(%p), 중앙값격차(%p), t_pvalue, MWU_pvalue | 20 |
| `fin_q2_lag_diag.csv` | 재무 2 표 반영일(t*) 시차 진단 그룹(2종) × k(-40~+10) 1행 | group, k, n_ar, abs_ar_mean, abs_ar_med, n_vol, vol_ratio_mean, vol_ratio_med | 102 |
| `fin_q3_data_audit.csv` | 재무 3 복원 검증·표본 제외 내역·전체 오차 요약 감사 항목 1개 | item, value | 19 |
| `fin_q3_events.csv` | 재무 3 유효 분기 추정치 오차·수정횟수·ΔAPE 이벤트 1건 | 종목코드, 종목명, 유형, 결산분기, 발표일, 직전추정일, 추정관측일수, 추정수정횟수, 초기추정, 직전추정, 확정영업이익, 오차금액, MPE, APE, APE_init, ΔAPE, 수정률60일, 방향 | 35 |
| `fin_q3_by_firm.csv` | 재무 3 손해보험 종목 1개 (유효 6개사 + 미제공 4개사) | 종목코드, 종목명, 전체분기발표수, 유효분기수, MAPE, MedAPE, 최대APE, MPE, 중앙MPE, 평균오차금액, Beat, Miss, Inline, 평균수정횟수, 평균60일수정률, 평균ΔAPE, 커버리지 | 10 |
| `fin_q3_by_qtr.csv` | 재무 3 결산분기(`2024.03`~`2026.06`) 1개 | 결산분기, 유효종목수, Beat, Miss, Inline, 상회비율, 하회비율, 일치비율, 평균MPE, 중앙MPE, 평균MAPE | 10 |
| `fin_q3_traj_summary.csv` | 재무 3 그룹(All·Beat·Miss) × 발표 전 k(-60~-1) 괴리율 요약 1행 | 그룹, k, n, mean_gap_pct, median_gap_pct | 180 |
| `fin_q4_data_audit.csv` | 재무 4 원자료·복원 검증·급락 임계값·상관 감사 항목 1개 | item, value | 27 |
| `fin_q4_firm_summary.csv` | 손해보험 종목 1개 (원수·재보험 7 + 신규 1 + GA 2) | 종목코드, 종목명, 분석구분, 관측시작일, 관측종료일, 거래일수, 초기결산기, 최종결산기, 초기부채비율(%), 최종부채비율(%), 평균부채비율(%), 최소부채비율(%), 최대부채비율(%), 연율화변동성(%), 누적수익률(%), 최대낙폭MDD(%), 보통구간_일수, 보통구간_변동성(%), 급락구간_일수, 급락구간_변동성(%), 변동성배율(급락/보통), 급락일_평균수익률(%), 급락일_공시겹침수 | 10 |
| `fin_q4_corr_stats.csv` | 표본(3종) × 설명변수(3종) × 반응변수(3종) 상관·회귀 1행 | 표본, 종목수, 설명변수, 반응변수, pearson_r, pearson_p, spearman_rho, spearman_p, slope, intercept | 27 |
| `fin_q4_regime_summary.csv` | 시장 구간(보통·급락) × 부채 그룹(고·저) 요약 1행 | 시장구간, 부채그룹, 거래일수, 관측치수, 시장연율화변동성(%), 일평균수익률(%), 연율화변동성_풀링(%), 연율화변동성_종목평균(%), 하방5%VaR(%), 공시제외_관측치수, 공시제외_일평균(%), 공시제외_변동성(%), 시장차감_변동성(%) | 4 |
| `fin_q4_sensitivity.csv` | 재무 4 민감도 점검 조건 1개 (내부 확인용 검정 열 포함) | 민감도구분, 거래일수, 고부채_n, 저부채_n, 고부채_변동성(%), 저부채_변동성(%), 변동성격차(%p), 변동성비율(고/저), Levene_p, 고부채_일평균(%), 저부채_일평균(%), 일별평균격차(%p), 대응t_p, MWU_p | 11 |
| `fin_q5_data_audit.csv` | 재무 5 원자료·복원 검증·저PBR/해소 수·로그 분해 잔차 감사 항목 1개 | item, value | 25 |
| `fin_q5_firm_summary.csv` | 손해보험 종목 1개 (동일기간 9 + 신규 1, 로그 분해 별도 추가 포함) | 종목코드, 종목명, 업태구분, 거래일수, 시작일, 종료일, 초기결산기, 종료결산기, 초기주기, 종료주기, 역채움일수, 초기종가, 종료종가, 초기PBR, 종료PBR, PBR변화, 초기ROE, 종료ROE, ROE변화, 초기BPS, 종료BPS, 누적수익률, 초기저PBR여부, 초기ROE부호, 2년반뒤상태, 기간중_기준선돌파, 최초돌파일, ln_PBR비율, ln_주가변화, ln_BPS변화, ln_분해잔차, 초기PBR_계산값, 종료PBR_계산값 | 10 |
| `fin_q5_cum_paths.csv` | 종목 × 거래일 누적수익률 경로 및 확정 재무 1행 | date, 종목코드, 종목명, 업태구분, 초기저PBR여부, 2년반뒤상태, period, freq, close, PBR, ROE, BPS, cum_ret_pct | 5,501 |
| `fin_q5_group_summary.csv` | 재무 5 그룹(전체·업태·저/고PBR·ROE·해소/유지·별도) 요약 1행 | 그룹, 종목수, 비중_9개사대비(%), 평균_누적수익률(%), 중앙_누적수익률(%), 평균_초기PBR, 평균_종료PBR, 평균_초기ROE(%), 평균_종료ROE(%), 평균_lnPBR(%), 평균_ln주가(%), 평균_lnBPS(%), 종목목록 | 10 |
| `fin_q5_sensitivity.csv` | 재무 5 민감도 조건 1개 (업태·역채움·주기·PBR대체·기준선·돌파) | 민감도구분, 모집단수, 초기저PBR수, 초기저PBR비중(%), 저PBR_ROE양수수, 해소수, 저PBR내해소비중(%), 유지수, 저PBR평균수익률(%), 저PBR중앙수익률(%), 고PBR평균수익률(%), 비고 | 9 |

