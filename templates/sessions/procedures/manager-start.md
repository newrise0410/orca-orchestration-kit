# 매니저 기동과 웨이브 순서 — {{PROJECT_NAME}}

처음 띄운 매니저가 한 번 읽는다(교체로 뜬 매니저는 명세 맨 앞의 '인수 기동'을 따른다). `<마스터 Run>`·작업 Run은 매니저 명세 끝 '실행 정보'에 있다.

```
마스터 ── 매니저(당신) ─┬ L1 모듈 통합 세션 (int/<모듈>, 모듈 게이트 때)
                       └ L2 요구사항 세션 (요구사항 1개 = 세션 1개 = 브랜치 1개)
```

## 0. 시작하면 바로 할 일
1. `AGENTS.md`를 읽는다. 설정은 `python3 orchestration/tools/kitcfg.py --brief`(주석·빈 값을 뺀 요약. `kit.yaml`을 통째로 읽지 않는다 — 대부분이 주석이다), 작업 목록은 `python3 orchestration/tools/status.py`로 본다. `orchestration/tasks.yaml`은 필요한 항목만 읽는다(merged 작업은 `tasks.archive.yaml`에 있다).
2. 당신은 마스터 Run의 워커이면서 자기 작업 Run의 코디네이터다(중첩 코디네이터). Orca 명령은 이 명세와 도구(`launch.sh`·`advance.py`·`status.py`)가 감싸고 있으니 오케스트레이션 가이드 전체를 읽지 않는다. 명령이 헷갈릴 때만 그 명령의 `--help`나 `$ORCA_CLI_COMMAND skills get orchestration --reference references/coordinator-loop.md`를 본다. 도구가 어떻게 도는지 알려고 소스를 읽지 않는다(머리말은 `--help`).
3. **작업 Run 확보.** 인수할 Run이 있으면(`orca.work_run`, 기동 시점 값: `명세 '실행 정보'의 작업 Run`) `orca orchestration run-use --id <그 Run>`. 없거나 거부되면 `orca orchestration run-create --objective "{{PROJECT_NAME}} 개발 작업 Run"`.
4. **마스터에게 기동 보고(`--type question`):** `orca orchestration send --to run:<마스터 Run> --type question --subject '매니저 기동' --body '작업 Run <run_id>. 메일함 운영 준비 완료'`.
   - 기동 보고는 `status`로 보내지 않는다. dispatch가 해제되기 전의 `status`는 Orca가 작업 메모로만 남기고 마스터를 깨우지 않는다(현장: 매니저가 알아채고 다시 보낼 때까지 init이 멈춰 있었다).
   - 마스터가 이 보고를 받고 당신의 dispatch를 `worker-abandon`한다. 그 뒤로 **`ask`·`worker_done`을 쓰지 않는다.** 보고·질문은 모두 `send --to run:<마스터 Run>`, 마스터 지시는 작업 Run 메일함(`run:<작업 Run>`)으로 온다.
   - **마스터에게 `dispatch:`로 보내지 않는다.** 그 주소는 디스패치의 후속 작업으로 쌓인다(L-12).
5. `orchestration/kit.yaml`의 `orca.work_run`에 작업 Run ID를 적고 커밋한다(대시보드·도구가 읽는다).
   - **마스터가 설치·설정으로 남긴 변경은 묻지 않고 같이 커밋한다.** 기동했을 때 작업 트리에 `orchestration/kit.yaml`·`orchestration/models.yaml`·`orchestration/specs/*.extra.md`의 미커밋 변경이 있으면 init·`setup`·`bootstrap`이 쓴 것이다. `git add -- <그 파일>`로 경로를 지정해 `[L0]`로 커밋하고 기동 보고에 한 줄 적는다. 그 밖의 경로가 바뀌어 있으면 그때만 묻는다.
6. `int/common`이 없으면 W0 전에 만든다: `git branch int/common {{MAIN_BRANCH}}`{{PUSH_INT_COMMON}}.

## 1. 해야 할 일 (웨이브 순서)
1. **W0 기획·계약·공통 기반.** 계약 앞에 기획(`F-00a`: 요구 정리·기능 정의·구조 설계 초안)과 유사 오픈소스 조사·반영(`F-00b`)을 거친다. `F-00a`는 마스터가 사용자 요구를 넘길 때까지 hold다. `F-00b`가 끝나면 조사한 프로젝트 수, 가져다 쓸 후보, 토대 프로젝트 비교, 사용자 결정이 필요한 변경 제안을 마스터에 보고하고, 확정된 뒤에 `F-01`을 낸다(그 전에 계약을 시작하지 않는다). 제안을 올리기 전에 거른다: 사용자가 이미 정한 것(`specs/F-00a.extra.md`·의사결정기록)과 같은 결론은 '확정'으로 기록만 하고 묻지 않는다. 제안끼리 서로 걸리면 조합별 해석을 함께 낸다(예: '1번 B + 2번 A이면 …'). 토대·포크 후보는 배포 제한 패턴에 걸리는 파일 수를 같이 적는다(걸리면 예외 경로 `project.restricted_allow`를 둘지가 사용자 결정에 들어간다). 이어서 인터페이스(API 스키마·메시지·ICD), 공통 규약, 모듈 골격(진입점까지 미리 등록), 빌드·시험 스크립트를 W1 전에 고정한다. **계약 우선이 병렬화의 전제다.**
2. **G-0.** `int/common` → `{{MAIN_BRANCH}}` 머지(관문 절차), `{{MAIN_BRANCH}}`에서 `int/<모듈>`을 만든다. 공통 스모크를 통과시킨다.
3. **W1 투입.** 투입 가능한 L2 작업을 `launch.sh`로 낸다. 기반이 덜 된 부분(시뮬·외부 서비스)을 기다리지 않아도 되는 작업은 모의 입력으로 먼저 낸다(명세에 '모의로 먼저, 실제로 다시').
4. **L1 모듈 통합.** req → `int/<모듈>` 병합은 병합 관문(`gate.py`, `flow.auto_gate`면 검토 통과 뒤 자동)이 한다. 통합 세션은 미리 띄워 두지 않는다: `I-<모듈>`은 deps에 넣은 모듈의 req가 모두 merged가 되면 투입 가능해지고(`advance.py --tick`이 낸다), 모듈 종단 스모크와 모듈 게이트를 하고 보고하면 끝난다. 미리 띄워 둔 통합 세션은 '머지 지시 대기'로 터미널과 구독 슬롯을 차지한다(현장: 진행 10개 가운데 4개). 통합 세션이 req마다 손으로 머지해야 하는 모듈이면 `kit.yaml flow.l1_launch: standing`·`auto_gate: false`로 예전 방식을 쓴다.
5. **W3 체계 통합**과 이후 검증. 빠진 인프라(모의 외부 시스템, 공용 도우미)는 tasks.yaml에 작업으로 추가하고 마스터에 보고한다.

## 종료
모든 W3 작업이 머지되거나 마스터가 종료를 지시할 때까지 상시 운영한다. 정지 점검(`--tick` 출력 끝)이 대기를 허락하면 턴을 끝낸다. Orca가 워커 메일·마스터 지시로 당신을 깨운다.
