# `benchmarks/ab_prove` — 단독 세션 vs 오케스트레이션(v0.16.0) 재현형 A/B 실증 스위트

단독 최고 모델 세션(**Arm A**)과 다중 구독 자동 라우팅 오케스트레이션(**Arm B**, `orca-orchestration-kit v0.16.0`)을 **100% 동일한 시드 커밋·동일한 요구/보장/반례 명세** 위에서 실행하고, 에이전트에게 숨겨진 **50문항 결정적 채점 스위트**로 객관 검증하는 벤치마크 하네스다.

## 구성 파일
- `seed_project.py` — **EventLedger**(다중 모듈 계측·폴트 감지·속도 제한/격리·종량 정산·시계열 질의 엔진) 시드 저장소 및 10개 작업(`T-01`~`T-10`) 정본
- `setup_ab.py` — `<dir>/arm-a`(단독 세션용)와 `<dir>/arm-b`(v0.16.0 키트 오케스트레이션용) 대칭 환경 생성기 `--register-orca`로 만들 때 `arm-b`를 Grok 신뢰 폴더 목록(`~/.grok/trusted_folders.toml`)에 넣는다(새 저장소에서 Grok 워커가 신뢰 확인 창에 멈추지 않게).
- `hidden_eval.py` — 에이전트에게 노출되지 않는 **50문항 결정적 채점기** (기능 수용 20 + 반례·오탐 방지 20 + 교차 모듈·공용 파일 통합 10)
- `compare_ab.py` — 벽시계 완료 시간 · 호출당 문맥 팽창 곡선 · 누적 토큰 · 구독 분산 · 50문항 점수를 대조해 마크다운/JSON 보고서를 산출

## 작업 그래프 설계 의도 (10작업 · 3웨이브 `4 → 4 → 2`)
1. **Wave 1 (`T-01`~`T-04`, 4병렬):** 파서(`parser.py`), 고정 윈도 집계(`rollup.py`), 누진/일할/크레딧 과금(`rating.py`), 시계열 저장소(`store.py`)
2. **Wave 2 (`T-05`~`T-08`, 4병렬):**
   - **공용 파일 병렬 수정 검증:** `T-05`(정규화기, Section A)와 `T-08`(경보 싱크, Section B)이 동시에 `eventledger/plugins.py`를 수정 → `v0.16.0` `gate.py`의 `git merge-tree --write-tree` 3방향 무충돌 병합 정렬 검증
   - **판정·차단 반례 검증:** `T-06`(STALE·SPIKE·FLATLINE 폴트 감지기)과 `T-07`(토큰 버킷·불량 비율 격리기)에 워밍업·이산 메트릭·최소 표본·격리 해제 등 정상 입력 오탐 함정 배치
3. **Wave 3 (`T-09`~`T-10`, 2병렬):** LOCF 결측 보간·커서 페이지네이션 질의(`query.py`), 6개 하위 모듈 종단 통합 파이프라인(`pipeline.py`)

## 실행 절차
```bash
# 1) 대칭 환경 생성 (Orca 저장소 등록 포함)
python3 benchmarks/ab_prove/setup_ab.py --dir /tmp/orca-ab-run --register-orca --master-run <COORD_RUN_ID>

# 2) Arm A (단독 최고 모델 세션) 및 Arm B (drive.py --create-run) 동시 기동

# 3) 완료 후 50문항 숨은 채점 및 A/B 정량 비교
python3 benchmarks/ab_prove/compare_ab.py --arm-a /tmp/orca-ab-run/arm-a --arm-b /tmp/orca-ab-run/arm-b --out /tmp/orca-ab-run/report.md
```
