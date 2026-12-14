# 현장 적용 묶음 (이정표 때 한 번에)

키트는 계속 고치고 올리지만, 운영 중인 프로젝트에는 **이정표(예: 1차 관문)에서 한 번에** 적용한다. 적용·확인·매니저 재학습이
작업 중간에 끼어드는 비용이 크기 때문이다(하루 오전에 여섯 번 올린 적이 있다). 예외는 지금 동작이 현장을 해치는 결함뿐이다.

적용 절차는 `skills/orca-orchestration-kit/references/upgrade.md`(적용 직전·끝에 매니저에게 알리고, 키트가 바꾼 경로만 커밋).
아래는 매니저가 **한 번만 다시 익히면 되게** 묶음마다 바뀐 운영을 모은 것이다.

## 다음 묶음: v0.8.4 → v0.23.1 (v0.8.5 · v0.9.0 · v0.9.1 · v0.10.0 · v0.10.1 · v0.11.0 · v0.12.0 · v0.12.1 · v0.12.2 · v0.12.3 · v0.13.0 · v0.14.0 · v0.14.1 · v0.14.2 · v0.15.0 · v0.16.0 · v0.16.1 · v0.16.2 · v0.16.3 · v0.16.4 · v0.16.5 · v0.16.6 · v0.17.0 · v0.18.0 · v0.18.1 · v0.18.2 · v0.18.3 · v0.18.4 · v0.18.5 · v0.19.0 · v0.19.1 · v0.20.0 · v0.20.1 · v0.21.0 · v0.22.0 · v0.23.0 · v0.23.1)

### 매니저가 새로 할 일
1. **투입 전에 약속과 반례를 닫는다.** L1·L2 작업에 `guarantees`(보장하는 것)와 `out_of_scope`(범위 밖)를 적고, 판정·차단·가림·폴트 작업은 정상 입력에서 오판하지 않는 조건을 `counterexamples`(또는 `guarantees`)에 적는다. `validate_dag.py`가 빠진 항목과 열린·모호한 약속('언제나', '적절히' 등)을 경고한다(v0.9.0 · v0.16.0). 이미 돌고 있는 작업은 다음 차수(보완·이어받기)를 낼 때 적는다.
2. **검토 판정에 계열을 남긴다.** `models.py feedback <ID> major|fail --category <계열>`(같은 구조적 원인이면 같은 이름). 정지 점검에 '범위 결정 필요'가 나오면 보완을 한 번 더 내지 말고 범위 선택지를 마스터에 올리고 작업에 `hold`.
3. **핵심 약속 점검표를 채운다.** 적용하면 `orchestration/checklist.md`가 새로 생긴다(예시 줄만 있음). 지금까지 검토가 되풀이해 잡은 지적(영역 분리, CLI 차단, 승인 무결성 등)을 '## 항목'에 한 줄씩 넣는다. 다음 구현·보완 명세부터 붙는다.
4. **pre-push 훅을 다시 깐다**: `orchestration/tools/install_hooks.sh`(훅은 복사본이라 upgrade만으로는 안 바뀐다). 새 훅은 kit.yaml·PyYAML을 못 읽으면 push를 막는다(v0.9.1).
5. **워크트리를 정리한다(v0.10.0).** 적용 뒤 `python3 orchestration/tools/worktree_sweep.py`로 미리 보고 `--apply`. 그다음부터 launch.sh가 한 시간에 한 번 '정리'(merged·변경 없음·진행 중 없음)만 저절로 지운다. '확인 필요'(커밋하지 않은 변경, 머지 안 된 커밋, 주인 없음)는 이정표마다 목록을 보고 닫는다. 끄려면 kit.yaml `cleanup.auto_sweep: false`.
6. **전체 시험 슬롯 수를 정한다(v0.10.1).** kit.yaml은 프로젝트 소유라 `slots.test: 1`이 그대로 남는다. 정지 점검의 '슬롯 줄'이 이 기계 기준 제안값을 보이면(코어 4개·메모리 8 GiB당 1) 시험 하나의 최대 메모리를 한 번 재 보고 `slots.test`를 올린다. 이제 슬롯이 여럿이어도 먼저 빈 것을 잡는다.
7. **긴 명령은 `run_logged.sh`로(v0.11.0).** 병합 관문의 빌드·전체 시험·스모크를 `orchestration/tools/run_logged.sh <초> <로그> -- …`로 돌린다(전에 손으로 쓰던 step() 대신). 워커·검토자 규칙은 AGENTS.md와 명세가 바뀌어 새 투입부터 따른다. 이미 도는 워커에는 필요하면 `send`로 한 줄 알린다.
8. **예약 점검을 켠다/다시 깐다(v0.11.0).** `quota_watch.py install`(= `stall_watch.py`)이 이제 한도 말고 '커밋 없음'(60분)·'긴 명령'(시간 제한 없이 30분)·'확인 창 대기'로도 매니저를 깨우고, 빈 변수 의심 rm 확인 창은 승인 ID를 찾으면 스스로 거절한다. 이미 깔았으면 그대로 새 판정이 적용된다. 처음 '확인 창 대기'가 걸리면 `status.py --json`의 `human_wait`(승인 ID를 찾았는지)를 키트에 알려 준다.
9. **작업 크기를 문맥으로 본다(v0.11.0).** 현황 워커 줄의 '문맥 Nk·호출 M', 정지 점검 '문맥 큼'(30만 토큰). 작업별 실측은 `usage.py --since 6h`(지표 문서의 작업별 행).
10. **worker_done이 오면 먼저 `advance.py`(v0.12.0).** 처음에는 `--dry-run`으로 몇 번 보고 맞으면 그냥 돌린다. `[자동]`은 손으로 다시 하지 않고 `[판단]`만 처리한다. 새 명세부터 워커 보고 첫 줄이 `결과: …` / `판정: … · 계열: …`로 고정되므로, 적용 전에 낸 워커의 보고는 `[판단]`으로 나온다(예전처럼 손으로). 검토 없이 가는 작업은 tasks.yaml에 `review: false`.
11. **기록 커밋은 경로를 지정해 담는다**(`git add -- <파일>`, `git add -A`·`orchestration/` 통째 금지). 키트 적용 중 커밋 섞임(v0.8.5, L-21).
12. **적용 전후로 `metrics.py`를 한 번씩(v0.12.1).** 적용 직전 `metrics.py --since 14d --tokens` 출력을 지표 문서에 남기고, 2주 뒤 다시 돌려 비교한다(처리 시간·매니저 토큰·[판단] 수). 예전 기록은 보완을 새 ID로 냈으면 재작업이 0으로 나온다(측정 공백).

### 저절로 바뀌는 것
- escalation 메일을 `--full`로 읽어 필터 중단(codex 안전 필터)을 메일 Last output에서 잡는다. 한도 메일(quota reached·Resets in)은 필터·오류 중단으로 잡지 않는다(v0.8.5).
- 검토 라우팅에서 구현한 모델 자신은 더 뒤로 간다.
- (v0.11.0) 검토 2회차부터 effort가 한 단계 낮아진다(`--effort`를 주면 그것). `models.py quota`가 계정별로(고른 계정 말고 매니저·마스터가 도는 계정도, 마지막 값과 나이) 보인다.
- (v0.10.1) 슬롯 줄에 선 워커는 '진행 중·최근 커밋'이나 '커밋 없음' 대신 '슬롯 대기 N분째'로 보인다.
- `kit.py upgrade --apply`가 끝에 매니저 커밋용 `git add -- <키트가 바꾼 경로>`를 출력한다.
- (v0.9.1) launch가 worker-start 실패 때 Orca 고아 Task를 닫고, dispatch.tsv·tasks.yaml 쓰기를 잠근다. cleanup이 워커 목록 전부를 본다. evidence_lint 이메일 도메인 비교가 엄격해져 전에 통과하던 증적이 걸릴 수 있다. quota_watch는 예약 실행이 에이전트를 띄우면 스스로 꺼진다.

### 고를 수 있는 설정 (models.yaml · kit.yaml, 프로젝트 소유라 upgrade가 안 바꾼다)
- `routing.cross_review: model` — 독립 검토 구독(codex·agy)이 모자랄 때 같은 구독의 다른 모델로 검토를 허용한다(예: sonnet 구현 → opus 검토). 기본 `true`(다른 구독 우선, 없으면 대기).
- `routing.auto_update: off` — 관문·측정처럼 재현성이 중요한 구간에서는 CLI 자동 업데이트를 끈다(기본 daily).
- `kit.yaml review.scope_escalate_after: 2` — 범위 결정을 권하는 연속 차단 수(없으면 2).
- (v0.11.0) kit.yaml에 없으면 기본값으로 돈다: `review.recheck_effort_step: 1`, `watch.{stall: true, stale_min: 60, long_cmd_min: 30, long_cmd_pattern, auto_deny_rm: true}`, `status.context_warn_k: 300`. 바꾸려면 그 키를 적는다.
- 쉬는 구독(grok)을 Orca에서 켜 두면 검토 대기가 준다. grok은 계정 설정에서 학습용 데이터 보관(coding data retention)을 꺼 둔다.

### 확인
- `python3 orchestration/tools/validate_dag.py` — 투입 전 작업의 guarantees 경고 목록
- `python3 orchestration/tools/status.py --stall` — 범위 결정 필요·검토 반복, 필터 중단(메일), 긴 명령·확인 창 대기·문맥 큼
- `orchestration/tools/run_logged.sh 5 /tmp/t.log -- sleep 10` — rc 124와 요약 한 덩어리가 나오면 된다
- `python3 orchestration/tools/advance.py --dry-run` — 지난 24시간 worker_done이 어떻게 처리될지(이미 진행된 것은 건너뜀)
- `python3 orchestration/tools/metrics.py --since 14d` — 처리 시간·겹침 배수·재작업 절이 나오면 된다
- `orca automations runs --id <예약 ID>` — 설치 뒤 첫 실행이 `skipped_precheck`이고 예약이 켜져 있으면 된다(v0.12.2 전에는 첫 실행에 스스로 꺼졌다)
- `python3 orchestration/tools/gate.py --dry-run <review 상태 작업>` — 병합 계획(브랜치·명령·기록 경로)이 나오면 된다. kit.yaml에 `flow.auto_gate`·`flow.gate` 키를 손으로 더한다(upgrade는 kit.yaml을 덮어쓰지 않는다). L1 통합 세션을 쓰는 동안은 `auto_gate: false`로 두고, L1 세션 없이 가는 모듈부터 켠다(v0.13.0)
- (v0.23.1, macOS) `python3 orchestration/tools/status.py --stall`에 '슬롯 제한 꺼짐'이 없으면 된다(flock이 PATH에 있다). `/bin/bash orchestration/tools/run_logged.sh 2 /tmp/t.log -- sleep 7`이 한국어 로캘에서도 rc 124로 끝나고 `sleep`이 남지 않으면 된다
- `python3 orchestration/tools/drive.py --dry-run` — 한 바퀴에 할 일(전이·투입·판단 세션에 넘길 것)이 나오면 된다. kit.yaml에 `drive:` 절을 손으로 더한다. **현장은 벤치에서 확인된 뒤에만 drive로 바꾼다** — 그 전에는 지금의 매니저 운영을 그대로 둔다(v0.14.0)
- models.yaml `routing:`에 `pool: {work: [claude-opus, codex-sol, codex-terra, agy-gemini-neon, grok]}`와 `min_effort: {work: medium}`(v0.16.6부터 기본값. 그 전 안내는 high)를 손으로 더한다(upgrade는 models.yaml을 덮어쓰지 않는다). `python3 orchestration/tools/models.py route <ID>`의 선택이 묶음 안·effort high 이상이고 제외 사유에 `routing.pool.work 밖`이 보이면 된다. grok은 Orca 설정에서 에이전트가 켜져 있어야 후보가 된다(v0.15.0)
- `python3 orchestration/tools/gate.py --plan` — `review` 상태 작업들의 파일 겹침·3방향 병합 가능 여부와 추천 병합 순서가 나오면 된다. `drive.py`를 쓰는 프로젝트는 `drive.{reconcile: true, watch_s: 180}`이 기본값으로 켜져 무응답 종료 고아와 주기 한도·멈춤 점검을 함께 돈다(v0.16.0)
- (v0.16.1) `drive.py`를 쓰던 프로젝트는 적용 뒤 첫 바퀴에 `[L0] drive: 런타임 상태(state/drive*) 추적 해제` 커밋이 한 번 생긴다(예전 판이 커밋해 둔 `orchestration/state/drive.json`·`state/drive/`를 추적에서만 뺀다. 파일은 남는다). `git ls-files orchestration/state/drive.json`이 비면 된다.
- (v0.16.1) `gate.py --ready`는 검토 통과 기록(`route_feedback.tsv`의 pass·minor)이 있는 작업만 병합한다. 손으로 검토를 확인한 작업은 ID를 지정한다. 판단 세션은 `drive.judge.max_s`(기본 1800초, kit.yaml에 없으면 기본값)를 넘기면 풀리고 마스터에 알림이 간다 — 알림이 오면 멈춘 판단 세션 창을 닫는다.
- (v0.16.2) `write_scope`의 glob이 경로 glob으로 읽힌다: `*`는 한 폴더 안에서만, 하위 폴더까지는 `**`(예: `src/**/*.py`) 또는 폴더 경로(`src/`)로 적는다. `scope: block`을 쓰는 프로젝트는 `*`로 하위 폴더를 허용하던 항목이 있는지 한 번 본다. `gate.py`에 ID를 여러 개 줄 때 없는 ID·브랜치가 섞이면 종료 코드 2로 끝난다. `drive.py`를 0.15 이하에서 올리면 그 전에 온 `status`·`reply` 메일은 판단 안건으로 올라오지 않는다.
- (v0.16.3) 판단 세션이 `drive.judge.max_s`를 넘기면 drive가 그 세션을 `worker-stop`으로 멈춘 뒤 진행한다(0.16.1의 '알림이 오면 창을 닫는다'를 대신한다). 멈추지 못하면 풀지 않고 마스터에 한 번 알린다 — 그때는 알림에 적힌 `orca orchestration worker-stop --dispatch <id>`를 돌리거나 창을 닫는다. 판단 세션은 관문 대상이 아닌 작업(L0 공통 등)을 `{"status": {"task": …, "value": "merged"}}`로 닫는다. `write_scope`의 `[…]` 문자 클래스는 `/`에 맞지 않는다.
- (v0.16.4) tasks.yaml에 흐름형 항목(`- {id: …}`)의 값이 여러 줄에 걸친 곳이 있으면 한 줄로 고친다 — `task_status.py`가 그 칸의 수정을 거부한다. 판단 세션이 오류·시간 초과·실패 보고로 끝나면 그 세션이 적어 둔 요청은 실행되지 않고 `orchestration/state/drive/requests.unrun-N.jsonl`에 남는다(다음 판단 세션이 안건으로 받는다). 통합 브랜치에서 직접 하는 작업(`branch: int/…`)은 관문 대상이 아니다: `gate.py`가 받지 않고 `status merged`로 닫는다. 판단 명세 틀(`judge-spec.md`)을 고쳐 쓴 프로젝트는 안건 절 제목 '## 처리할 일'을 유지한다.
- (v0.16.5) 검토·보완 워커가 도는 작업에 `launch.sh --review`·`--retry`를 다시 내면 보류된다. 일부러 하나 더 띄우려면 `--force`.
- (v0.17.0) 구현 통과 보고가 오면 검토 전에 build·전체 시험이 한 번 돈다(시험 슬롯 사용, drive 한 바퀴가 그만큼 길어진다). `project.build_cmd`·`test_cmd`가 비어 있으면 건너뛴다. 끄려면 kit.yaml `flow.test_before_review: false`(kit.yaml은 프로젝트 소유라 키가 없으면 켜진 것으로 본다). 보완 워커는 앞 구현 워커의 터미널에서 이어진다 — 끝난 구현 워커의 터미널을 손으로 닫으면 새 워커로 뜬다. 끄려면 `flow.retry_reuse_session: false`. models.yaml에 `max_first_effort: {work: high}`를 더하지 않아도 기본값이 high다(xhigh를 첫 시도부터 쓰려면 `max_first_effort: {}`).
- (v0.18.0) 상태 저장소가 SQLite(`orchestration/state/kit.db`)가 된다. 따로 옮길 것은 없다: 적용 뒤 처음 도는 도구가 지금 있는 `tasks.yaml`·`state/*.tsv`·`events.jsonl`·`drive.json`·`advance.json`을 읽어 DB를 만든다. `.gitignore`에 `kit.db`·`kit.db-wal`·`kit.db-shm`가 더해지는지 확인한다(apply가 넣는다). `tasks.yaml`은 전처럼 손으로 고쳐도 된다(다음 실행 때 들여온다). 다만 도구가 줄 단위로 못 고치는 항목이 있으면 파일을 통째 다시 써서 그때 주석·서식이 사라진다. 이상하면 `python3 orchestration/tools/store.py status`로 보고 `rebuild`로 파일에서 다시 만든다. 여러 PC에서 같은 저장소를 돌릴 때 이력은 전처럼 커밋된 텍스트 파일로 따라온다.
- (v0.18.1) `tasks.yaml`이 사라지거나 빈 파일이 되면 도구가 멈추고 안내한다: 되살리려면 `python3 orchestration/tools/store.py export`(DB 내용으로 `tasks.yaml`·`state/*.tsv` 등을 다시 쓴다), 정말 비우려면 `store.py rebuild`. `tasks.yaml`에 같은 ID가 둘 있으면 status·hold 변경이 거부된다(먼저 파일을 바로잡는다). 사전 시험 명령을 실행하지 못하면(명령 없음 등) `[판단]`으로 올라오고 보완은 나가지 않는다 — `kit.yaml`의 `project.build_cmd`·`test_cmd`와 실행 환경을 고친다. 판단 세션이 직접 커밋할 때 `state/kit.db*`도 뺀다(명세에 반영됨).
- (v0.18.2) 사전 시험이 시간 제한에 걸리면 `[판단]`으로 올라오고 보완은 나가지 않는다 — 로그를 보고 구현이 멈춘 것이면 보완을 내고, 느린 것이면 `flow.gate.timeout_s`를 늘린다.
- (v0.18.3) 라우팅이 능력 하한을 넘긴 후보 가운데 적정 티어·남는 주간 한도 구독을 우선한다(`routing.quota.headroom_bonus`, v0.18.4부터 기본 `0.4`, 끄려면 `0`). 기존 프로젝트의 `models.yaml` `pool.work`에 `claude-sonnet`·`agy-gemini-carbon`을 더하면 구현 분산 폭이 넓어진다.
- (v0.18.5) Grok을 이 저장소에서 처음 쓰면 작업 폴더 신뢰가 필요하다. 아무것도 안 하면 Grok은 자동 라우팅에서 빠진다(`models.py cooldown`에 '작업 폴더 신뢰 확인 창' 사유로 보인다). 쓰려면 둘 중 하나: 저장소에서 `grok`을 한 번 열어 승인하거나, `kit.yaml` `flow.auto_trust: [grok]`을 넣는다(도구가 `~/.grok/trusted_folders.toml`에 저장소 루트를 등록한다). 신뢰 확인 창에서 멈춘 워커가 생기면 `drive.py`가 세우고 다른 구독으로 다시 투입한 뒤 마스터에 알린다.
- (v0.19.0) 역할별 모델·effort는 `python3 orchestration/tools/setup.py`로 보고 바꾼다(기획 `plan` · 구현 `work` · 검토 `review` · 판단 세션 `judge`, 기본 auto). 적용만으로는 배분이 바뀌지 않는다. 달라지는 것 하나: `routing.pin`에 적어 둔 모델은 이제 `pool` 밖이어도 후보가 된다(전에는 pool이 먼저 걸러 고정이 무시됐다). 사용자가 모델을 정해 달라고 하면 `--set <역할>.<항목>=<값>`으로 넣고 `models.yaml`·`kit.yaml`을 커밋한다. 기획 작업으로 다루려면 작업 항목에 `phase: plan`(제목에 기획·설계·조사가 있고 '구현'이 없으면 저절로).
- (v0.19.1) 명세 템플릿(`worker-spec.md`·`review-spec.md`)과 증적 양식(`evidence.md`)이 바뀐다. 적용 뒤에 내는 작업부터 증적 보고서 2절에 '완료 판정 대조' 표가, 검토 보고서에 '명세 대조' 표가 들어온다. 이미 도는 워커의 명세는 그대로다. 템플릿을 프로젝트에서 고쳐 썼다면 3방향 병합 결과를 확인한다.
- (v0.20.0) 사전 시험이 떨어지면 통합 브랜치 단독으로 한 번 더 돌린다(실패했을 때만 전체 시험 한 번이 는다). `[판단] … 통합 브랜치(…)가 원래 깨져 있다`가 나오면 워커를 다시 내지 말고 통합 브랜치를 먼저 고친 뒤 `advance.py --message <메일 ID>`로 다시 처리한다. `kit.yaml`은 프로젝트 소유라 `flow.gate.baseline_check` 줄은 저절로 생기지 않는다 — 없으면 켜진 것으로 본다.
- (v0.20.1) 관문 잠금 파일이 `<공용 git>/orca-kit/gate/.lock`으로 옮겨 갔다. 적용 도중에 옛 판 관문이 돌고 있으면 잠금이 겹치지 않으니, 도는 관문이 없을 때 적용한다. 기준 확인용 워크트리 `<공용 git>/orca-kit/gate/<브랜치>.base`가 처음 실패 때 생긴다(통합 브랜치 체크아웃 하나만큼 디스크).
- (v0.21.0) 관문 워크트리가 저장소 `.git` 밖(`~/.cache/orca-kit/gate/<저장소>-<해시>/<브랜치>`)으로 옮겨 간다. 옛 자리(`<공용 git>/orca-kit/gate/<브랜치>`·`.base`)의 워크트리는 다음 관문이 치운다. 첫 관문은 증분 빌드 산출물이 없어 한 번 느리다. 다른 자리에 두려면 `kit.yaml` `flow.gate.worktree_root`(프로젝트 소유 파일이라 손으로 더한다) 또는 환경 변수 `KIT_GATE_ROOT` — 그 아래에 저장소별 폴더(`<저장소>-<해시>`)가 생긴다. 로그·잠금·기준 결과는 `<공용 git>/orca-kit/gate`에 그대로다.
- (v0.21.0) 보류(`hold`)를 건 작업에는 `advance.py`가 보완·검토를 자동으로 내지 않고 `launch.sh --retry`도 거절한다. 결정이 나면 `hold`를 지우고 낸다(급하면 `--force`). 사전 시험 명령을 실행하지 못한 경우(rc 126·127)는 이제 `[참고]`만 남기고 검토로 간다.
- (v0.21.0) 체계 작업은 `layer: L0`에 `branch: sys/<ID>`·`base: main`으로 적으면 병합 관문(`gate.py <ID>`)이 main에 반영한다. 이미 `branch: main`으로 적은 `S-01`은 프로젝트 소유 `tasks.yaml`이라 그대로다 — 투입 전에 `sys/S-01`로 고친다(main은 매니저 체크아웃이라 워커가 쓸 수 없다).
- (v0.21.0) `models.yaml`에서 `claude-haiku`를 `exclude`로 빼 두었다면 지워도 된다(effort를 붙이지 않는다).
- (v0.22.0) 독립 채점을 쓰려면 프로젝트 소유 `kit.yaml`에 `grade:` 절을 손으로 더한다(`source` 원 요구 문서 · `table` 자체 충족표 · `ids` 판정 대상). 절이 없어도 다른 도구는 그대로 돈다. 채점 한 번은 구독 한도를 많이 쓰고, 구현에 쓰지 않은 구독이 있어야 독립 채점이 된다 — 채점에 쓸 구독 하나를 `models.yaml routing.pool`의 구현(`work`) 묶음에서 빼 두는 것을 권한다. 절차: `orchestration/sessions/procedures/grade.md`.
- (v0.22.0) 명세 템플릿(`worker-spec.md`·`review-spec.md`)에 '원 요구 대조' 항목이 생긴다. 적용 뒤에 내는 작업부터다.
- (v0.23.0) `launch.sh`가 `tasks.yaml`의 merged 작업이 15건을 넘으면 보관 파일(`tasks.archive.yaml`)로 옮긴다. 도구는 보관 파일도 읽으므로 동작은 같다. `tasks.yaml`이 바뀌니 다음 `[L0]` 커밋에 `tasks.archive.yaml`을 같이 넣는다. merged 작업을 `tasks.yaml`에 남겨 두고 직접 읽는 스크립트가 있으면 `cleanup.auto_archive: 0`(프로젝트 소유 `kit.yaml`에 손으로 더한다).
- (v0.23.0) 정지 점검에 '매니저 문맥 큼'이 생긴다(기준 20만 토큰, `status.manager_context_warn_k`). 나오면 진행 중인 일을 기록하고 `kit.py bootstrap --step manager`로 새 매니저 세션을 띄운다. 저장소 루트에서 마스터 세션도 같이 돌면 그 세션의 문맥이 잡힐 수 있다.
- (v0.23.0) 보완 지시의 검토 보고서가 줄어든다(판정·지적·재현·충족이 아닌 대조 줄). 전문이 필요하면 지시 끝의 `git show …` 줄로 읽는다. 전처럼 전문을 붙이려면 `kit.yaml flow.retry_report: full`.
- (v0.23.0) 작업 세션이 시작할 때 깔리는 문맥은 키트가 아니라 그 세션이 쓰는 프로필(플러그인·스킬·MCP 서버)에서 대부분 온다. `python3 orchestration/tools/usage.py --baseline`으로 재고, 작업 세션용 프로필에서 안 쓰는 것을 끈다.
- (v0.23.1) macOS(기본 `/bin/bash` 3.2 · `/usr/bin/python3` 3.9)에서 도구가 돈다. 키트가 약속하는 가장 낮은 판은 **Python 3.9**다. 고친 것: `run_logged.sh`가 UTF-8 로캘에서 시간 제한 때 명령을 죽이기 전에 rc 1로 끝나 명령이 계속 돌던 것(`slot.sh`·`sync_main.sh`·`cleanup_worker.sh`의 같은 꼴 포함), `drive.py`가 Python 3.12 전에서 SyntaxError로 뜨지 않던 것.
- (v0.23.1) **macOS는 `brew install flock`.** flock이 없으면 `slot.sh`가 제한 없이 돌아 병합 관문·전체 시험이 한꺼번에 돈다. 이제 `status.py --stall`이 '슬롯 제한 꺼짐'으로 알린다. 워커·drive가 도는 셸의 PATH(`/opt/homebrew/bin`)에서 보여야 한다.
- (v0.23.1) 키트를 연결된 워크트리(예: `dev` 줄기 워크트리)에 둔 프로젝트: `worktree_sweep.py`와 launch의 한 시간 정리가 `repo_not_found`로 돌지 않던 것이 풀린다. Orca에는 kit.yaml `orca.repo`(예: `id:<repoId>`)가 있으면 그것, 없으면 메인 체크아웃 경로로 묻는다. `sweep.json`·`kit.db`는 전처럼 도구가 도는 워크트리에 쓴다.
- (v0.23.1) **drive를 처음 돌리는 프로젝트**(`state/drive.json`이 없던 곳)는 첫 바퀴 시각이 시작점이 된다: 그 전에 온 질문·escalation·status·reply와 worker_done은 판단 안건·전이로 올리지 않는다. `drive.py --dry-run`의 `[시작점]` 줄이 건너뛴 메일 수(종류별·읽지 않음)를 보인다. 지난 메일까지 처리하려면 `drive.py --replay`(worker_done은 그래도 `flow.max_age_hours` 안의 것만, 하나씩은 `advance.py --message <ID>`). 이미 drive를 돌리던 프로젝트는 그대로다.
- (v0.23.1) 메일 시각을 이제 실제로 읽는다. Orca `inbox --full`은 `created_at`(ISO 문자열)·`read`(0·1)를 주는데 도구는 `createdAt`·`handled`만 읽어, 시각이 늘 0이라 나이 검사가 꺼져 있었다. 그래서 `advance.py`의 `flow.max_age_hours`(기본 24시간)가 처음으로 효과를 낸다: 하루 넘은 worker_done은 건너뛴다(필요하면 `advance.py --message <ID>`). 정지 점검의 '미처리' 메일 수도 실제 값(읽지 않음)이 된다.
- (v0.24.0) **pre-push 훅을 다시 깐다**: `orchestration/tools/install_hooks.sh`. 새 훅은 키트를 깔기 전에 갈라진 브랜치의 워크트리에서도 메인 체크아웃의 `kit.yaml`로 검사한다(`KIT_HOOK_NO_CONFIG_OK=1`로 우회하던 곳은 이제 그 변수를 뺀다).
- (v0.24.0) `AGENTS.md`는 프로젝트 소유라 저절로 바뀌지 않는다. '환경' 절에 **인터프리터·전역 도구 설치 금지** 규칙을 손으로 더한다(키트의 `templates/AGENTS.md` '환경'에서 그 항목을 옮긴다. uv를 쓰는 프로젝트는 build·test 스크립트에 `UV_PYTHON_DOWNLOADS=never`·`UV_NO_MANAGED_PYTHON=1`도 건다). `kit.yaml`에 `env: {python: "<시스템 인터프리터 경로>", venv: .venv}`를 적으면 정지 점검이 그 인터프리터를 기준으로 워크트리의 가상 환경을 대조한다(없으면 워크트리끼리 다수와 비교). build·test 스크립트가 같은 경로를 쓰게 맞춘다.
- (v0.24.0) 새 상태 파일 둘은 없을 때만 생긴다: `orchestration/state/decisions_pending.md`(사용자 결정 대기 — 매니저가 적고 닫는다. 현황 맨 위와 정지 점검에 보인다) · `orchestration/state/load_sensitive_tests.md`(부하 탓 헛실패로 인정한 시험). 지금 열려 있는 사용자 결정을 한 번 옮겨 적는다.
- (v0.24.0) 정지 점검에 줄이 는다: '상태 미갱신'(뒤 작업이 모두 merged인데 review·blocked·running — 끝난 것이면 `task_status.py <ID> merged`. 첫 적용 때 몇 건 나오면 한 번 닫는다) · '인터프리터 불일치' · '사용자 결정 대기' · '마스터 메일 미처리'(기본 2시간, `kit.yaml status.mail_stale_hours`, 0이면 끔). 현황의 '미처리' 메일 수가 전에는 항상 0이었다 — 적용 뒤 숫자가 나오면 실제로 쌓인 것이다.
- (v0.24.0) `run_logged.sh` 요약 줄 끝에 `시작 load <값> · 최대 load <값> (코어 <수>)`가 붙고 로그 끝에 한 줄이 더 남는다(요약 줄을 정규식으로 읽는 스크립트가 있으면 확인). 부하가 높은 장비에서는 `slot.sh --max-load <N> test -- …`로 전체 시험 시작을 미룬다. 통합 브랜치 병합의 부하 탓 헛실패는 `procedures/merge-gate.md` 9의 세 조건으로만 인정한다(프로젝트에서 따로 정한 기준이 있으면 그 문서를 이것으로 맞춘다).
- (v0.24.0) 잠정 중단·재개는 `orchestration/sessions/procedures/pause.md`. 계정 전환과 세션에 보내는 `/model`은 `MASTER.md` 2.2(전환 전 진행 중 워커·배경 시험 0, 전환 뒤 `bootstrap --step attach`). 모델을 지정하지 않고 띄우는 경로(`--no-route`, 라우팅을 끈 프로젝트)가 있으면 `kit.yaml`에 `orca: {model: "<모델>", effort: "<effort>"}`를 손으로 더한다 — 없으면 투입 때 "모델을 지정하지 않고 띄운다"고 알린다.
- (v0.24.0) `launch.sh`가 원격에만 있는 기준 브랜치의 로컬 브랜치를 저절로 만든다. 투입 전에 손으로 `git branch <기준> origin/<기준>`을 하던 절차는 뺀다. Orca에 저장소가 심볼릭 링크 경로로 등록돼 있어도 워크트리 정리·현황이 돈다(`kit.yaml orca.repo`를 적어 두면 목록 조회 없이 바로 쓴다).
- (v0.24.0) `advance.py`가 메일 시각을 읽게 되면서 `flow.max_age_hours`(기본 24)가 실제로 적용된다(전에는 시각을 못 읽어 적용되지 않았다). 적용 뒤 첫 실행에 `[참고] 24시간 넘은 메일 N건은 건너뛰었다`가 한 번 나올 수 있다 — 처리해야 할 보고가 섞여 있으면 `advance.py --message <메일 ID>`. 지난 실행 뒤에 온 보고는 하루가 넘었어도 처리한다. 메일은 이제 보낸 순서로 처리된다.
- (v0.24.0) 매니저 모델을 고정하려면 `kit.yaml`에 `orca: {manager_model: "<모델>", manager_effort: "<effort>"}`를 손으로 더한다(다음 `bootstrap --step manager`부터). 증적에 `계정@IP`가 있으면 `evidence_lint.py`가 '계정@IP'로 잡는다(전에는 '이메일'로 잡혔다).
- (v0.25.0) **매니저 교체는 명령 하나다.** 앞 매니저가 인계 메모(`orchestration/state/handoff/manager.md`, 20줄 안)를 커밋하고 `--type question --subject '인계 준비 완료'`로 알리면, 마스터가 `kit.py bootstrap --target . --step manager --handover`를 돌린다(작업 Run 그대로 · 명세 앞에 인수 절차 · 새 매니저가 뜬 뒤에 앞 터미널을 닫는다). 메모 이름이 다르면 `--memo <경로>`(안 주면 `handoff/manager*.md` 가운데 최근 것). 절차는 `MANAGER.md` 7장 · `MASTER.md` 2.3. 교체 뒤 `--step abandon`은 `--work-run` 없이 돌린다.
- (v0.25.0) `MANAGER.md`·`MASTER.md`·명세 템플릿이 바뀐다(upgrade가 갱신한다). **이미 떠 있는 매니저는 옛 명세로 일하고 있으니** 적용을 알릴 때 바뀐 점을 같이 적는다: 기동 보고·인계 보고는 `--type question`(작업이 도는 동안의 `status`는 마스터 턴을 깨우지 않는다) · 설정은 `cat kit.yaml` 대신 `kitcfg.py --brief` · 도구 소스·Orca 가이드를 통째로 읽지 않는다 · 마스터가 남긴 변경(`kit.yaml`·`models.yaml`·`specs/*.extra.md`)은 묻지 않고 `[L0]` 커밋 · 7장(인계).
- (v0.25.0) 정지 점검: 워커가 보고한 뒤 다음 워커가 뜨기 전의 틈은 '전이 중'으로만 적는다(`status.transition_grace_min`, 기본 10분). 그 시간을 넘기면 '전이 누락 <ID> → advance.py'. 보고 기록이 없는 running만 'running 고아'다.
- (v0.25.0) **워커 정리가 원격 푸시를 요구하지 않는다.** `cleanup_worker.sh`·`worktree_sweep.py`가 워커 브랜치의 내용이 상위(작업·통합 브랜치)에 다 들어 있는지를 본다(조상이거나, 해시가 달라도 내용이 같으면 된다 — 내용만 옮겨 커밋한 경우). 손으로 `worktree rm`·`branch -D`를 하던 절차는 뺀다. 작업이 merged가 되면 그 작업의 끝난 워커 터미널을 바로 해제한다(`cleanup.release_on_merge`, 끄려면 `false`).
- (v0.25.0) 대시보드는 `kit.py bootstrap --target . --step dashboard`가 응답까지 확인한다(포트가 남의 것이면 빈 포트로 옮기고 `kit.yaml`을 고친다 → 그 변경을 커밋한다). 재부팅 뒤에도 띄우려면 `--persist`(systemd 사용자 유닛 + linger), tailnet 안에 열려면 `--tailnet`(쓰는 포트·Funnel 포트를 피한다), 내릴 때 `--stop [--tailnet]`.
- (v0.25.0) 매니저 문맥: 보고서는 `digest.py <ID>`(결과·충족이 아닌 줄·남은 이슈), 마스터에 올릴 절은 `digest.py <ID> --forward --section <이름> --type question --subject …`(본문을 읽지 않고 보낸다), 무엇이 문맥을 키웠는지는 `usage.py --growth`.
- (v0.25.0) 고를 수 있는 설정(프로젝트 소유 `kit.yaml`에 손으로): `status: {transition_grace_min: 10}` · `cleanup: {release_on_merge: true}` · `project: {restricted_allow: ["<경로>/"]}`(배포 제한 패턴에 걸리지만 올려도 되는 공개 출처 파일의 경로. **pre-push 훅을 다시 깐다**).
- (v0.25.0) 이미 등록된 작업에는 저절로 붙지 않는다: 프로젝트의 빌드·시험 골격이 생기기 전 작업(기획·계약·공통 라이브러리)에 `build: none`을 적으면 명세가 전체 빌드·시험 로그를 요구하지 않는다. 구현이 있는 L0 작업도 투입 전에 `guarantees`(만들 것의 닫힌 목록)를 적는다(`validate_dag.py`가 경고한다).
- (v0.25.0) `advance.py`의 부분 완료 판단 줄에 그 워커의 마지막 문맥이 붙는다. 기준의 절반 아래면 새 차수 대신 `launch.sh --retry <남은 목록 파일> --suffix p1 <ID>`(같은 세션에 이어 붙는다)를 먼저 본다.
- (v0.25.0) 호스트 대장: `~/.config/orca-kit/hosts.yaml`에 `roles: [train]`을 적으면 `hosts place --needs role=train`이 그 호스트만 고른다. Orca에 짝짓지 않은 호스트는 `ssh: <주소>`(계정은 `ssh_user`)로 적고 `hosts probe <이름>`으로 GPU·Docker GPU 런타임·Python을 한 번에 본다. 접속 주소·계정은 이 파일에만 둔다(저장소·캐시에 남지 않는다).
- (v0.26.0) **매니저는 깨어나면 `advance.py --tick` 한 번으로 시작한다.** 전이 → 투입 가능한 작업 투입 → 상태 커밋(tasks·specs·state 경로만) → 정지 점검이 한 출력에 나온다. `[판단]` 줄과 정지 점검 줄이 없으면 다른 명령 없이 턴을 끝낸다. 처음 몇 번은 `--tick --dry-run`으로 본다. 한 번에 내는 수는 `kit.yaml`에 `flow: {tick: {launch: true, max_running: 6, commit: true}}`를 손으로 더해 정한다(없으면 `drive.max_running`, 투입·커밋 켬). 손으로 투입·커밋하던 운영을 그대로 두려면 `launch: false`·`commit: false`.
- (v0.26.0) **매니저 교체: 넘기는 쪽 `handoff.py --note '<도구가 모르는 것>' … --commit --send`, 마스터 `kit.py bootstrap --target . --step swap`.** swap이 새 매니저를 띄우고 앞 터미널을 닫고 기동 보고를 기다렸다가(`--wait`, 기본 240초) 해제·답장까지 한다. kit.yaml(`orca.manager_dispatch`) 커밋은 새 매니저가 기동하면서 한다. rc 3이면 보고가 온 뒤 `--step abandon`. 예전 두 단계(`--step manager --handover` → `--step abandon`)도 그대로 된다.
- (v0.26.0) **'매니저 문맥 큼'이 매니저 세션만 잰다**(전에는 저장소 루트의 가장 최근 세션 — 마스터일 수 있었다). 줄에 잰 세션 ID가 찍힌다. 확인: `usage.py --roles`. 마스터 세션을 키운 것은 `usage.py --growth --role master`.
- (v0.26.0) **L1 통합 세션의 기본이 '모듈 게이트 때 뜬다'로 바뀐다**(`flow.l1_launch`가 없으면 `gate`): `I-<모듈>`은 deps의 L2가 모두 merged일 때 투입 가능하고, deps에 L2가 없으면 투입 가능이 아니다. **통합 세션을 미리 띄워 req마다 머지를 지시하는 운영을 계속하려면 적용할 때 `kit.yaml`에 `flow: {l1_launch: standing}`을 적는다**(이미 떠 있는 통합 세션은 그대로 돈다. 다음 투입부터의 조건이다). gate로 가려면 `I-<모듈>`의 deps에 그 모듈의 req를 적고 `flow.auto_gate: true`(검토 통과 → `gate.py`)를 켠다. 어느 쪽이든 L2가 다 끝나지 않은 통합 세션은 구독 동시 상한에 세지 않는다.
- (v0.26.0) **보호 브랜치 push 정책.** `kit.yaml`에 `project: {gate_push: ask}`(기본) 또는 `auto`를 적고 `upgrade`를 다시 돌리면 매니저 문서의 '원격 push'가 따라온다. `auto`는 관문 통과·전체 시험 실패 0·배포 제한 0건이면 매니저가 올리고 보고만 한다(사용자가 미리 승인한 경우에만 적는다). `ask`여도 push 승인을 기다리는 동안 다음 웨이브를 세워 두지 않는다: 통합 브랜치(`int/*`)는 로컬 메인에서 만들어 올린다. 자리를 비우기 전에 받을 것은 `MASTER.md` 2.4.
- (v0.26.0) 정지 점검: '범위 결정 필요'는 결정 뒤 보완·재투입이 나가면 내려가고 현황에 '결정 반영됨'으로 남는다(그 보완의 검토가 같은 계열로 또 막으면 다시 올라온다). 쿨다운 줄에 이유와 줄어든 슬롯 수가 붙는다. `advance.py --dry-run`이 같은 계열 2회째를 '범위 결정 필요'로 보인다(전에는 보완 투입으로 보였다). 계열 이름에 가운뎃점을 써도 된다(구분은 쉼표·슬래시).
- (v0.26.0) 보완·검토: `launch.sh --retry`가 로컬 작업 브랜치가 원격보다 뒤처졌으면 당긴 뒤 워크트리를 만든다(갈라졌으면 멈추고 알린다 — 손으로 `git branch -f` 하던 절차는 뺀다). 검토 2회차 명세에 `<ID>.review.extra.md`가 붙고(회차 전용은 `<ID>.review-r2.extra.md`) 앞 회차 보고서 위치·보완 커밋 범위가 들어간다. 검토 범위 확인의 기준이 워크트리가 갈라진 자리로 바뀐다 — **`orchestration/templates/review-spec.md`의 그 자리를 프로젝트에서 고쳐 썼으면 3방향 병합이 충돌한다: 키트 쪽을 받고, 프로젝트만의 규칙은 `review-spec.local.md`로 옮긴다.** 검토 반례 파일은 `repro_*`로 둔다(시험 수집 이름이면 뒤 작업의 전체 시험이 떨어진다). 이미 가져온 보고서 폴더에 `test_*` 반례가 있으면 이름을 바꾼다.
- (v0.26.0) 명세: 구현 명세의 보장 절과 점검표 기본 항목에 '막는 보장은 허용 목록'이 들어간다. `checklist.md`·`tasks.yaml`은 프로젝트 소유라 저절로 바뀌지 않는다 — 점검표 '## 항목'에 한 줄을 손으로 더하고(키트의 `templates/orchestration/checklist.md`에서 옮긴다), 투입 전 작업의 금지 목록형 `guarantees`를 허용 목록으로 고친다. `validate_dag.py`가 '모든 유한 값'·'임의의 입력' 같은 열린 범위를 경고한다. 전체 시험이 증적 폴더(`docs/`)를 수집하지 않게 설정한다(pytest `norecursedirs`·`testpaths`).
- (v0.26.0) 정리: `worktree_sweep.py`·`cleanup_worker.sh`가 원격 메인에는 없어도 로컬 메인에 들어 있는 커밋을 '들어 있음'으로 본다(push를 미루는 저장소의 '확인 필요' 오탐).
- (v0.26.0) 키트 피드백은 `python3 orchestration/tools/kitfeedback.py add --title … --seen … [--cost …] [--idea …]`로 적는다(번호는 도구가 잠금 아래에서 매긴다. 파일은 `<공용 git>/orca-kit/kit-feedback.md`, 커밋되지 않는다). 손으로 번호를 붙이지 않는다.
- 커밋: `[L0] orchestration kit v0.26.0 upgrade`(apply 출력의 경로만)
