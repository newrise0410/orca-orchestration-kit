# v0.1.0 검증 기록 (증적)

| 항목 | 내용 |
|---|---|
| 일자 | 2026-11-06 |
| 환경 | Linux, Python 3 + PyYAML 6.0.3, git, docker |
| 원본 프로젝트 | 실전 프로젝트 저장소를 **읽기만** 했다. 검증 설정·출력은 `/tmp` 아래 임시 폴더에만 썼다. 검증 전후 원본의 HEAD와 작업 트리 상태가 같음을 확인했다 |

## 1. DAG 검증기 (`tools/validate_dag.py`)

| 대상 | 작업 | 의존 간선 | 시작점 | 끝점 | 최장 사슬 | 오류 | 경고 | 종료코드 |
|---|---|---|---|---|---|---|---|---|
| 예제 `examples/demo-project/orchestration/tasks.yaml` | 7 (W0 1 · G-0 1 · W1 2 · W2 2 · W3 1) | 7 | 1 | 1 | 5 | **0** | 0 | 0 |
| 실전 프로젝트 tasks.yaml (읽기만) | 46 (W0 12 · G-0 1 · W1 28 · W2 3 · W3 2) | 87 | 2 | 7 | 11 | **0** | 11 | 0 |
| 키트 템플릿 `templates/orchestration/tasks.yaml` | 9 | 12 | 1 | 1 | 7 | **0** | 0 | 0 |
| init이 만든 W0 초안 (모듈 2) | 7 | 10 | 1 | 1 | 6 | **0** | 0 | 0 |

- 실전 프로젝트 경고 11건의 내역: 웨이브 미지정 작업의 추정 역행 4건(G-0 뒤에 추가된 인프라 작업이 규칙상 W0로 추정됨 → `wave` 명시 권고), 동시 실행 가능한 작업끼리 `write_scope` 접두 겹침 7건(공용 시뮬 패키지 경로). 둘 다 정보성 경고이고 오류가 아니다.
- 실패 사례 검증(임시 파일): 중복 ID, 없는 선행작업, 자기 의존, 2개 작업 순환, 한 작업 안의 중복 키(`status` 두 번)를 모두 오류로 잡고 종료코드 1을 냈다.
- 작업 수가 작업 시작 시점(43)과 다른 것은 실전 프로젝트가 검증 중에도 다른 세션에서 진행 중이었기 때문이다.

## 2. 명세 렌더링 (`tools/render_spec.py`)
`examples/demo-project/make_demo.sh`가 예제 저장소에서 렌더링했다. 결과는 `examples/demo-project/orchestration/specs/`.

| 명세 | 템플릿 | 확인한 것 |
|---|---|---|
| `R-API-001.md` | worker-spec (L2) | `perf: true` → 계기별 p50/p95 문구, 요구사항 2개, 쓰기 범위, 선행 G-0(merged), `git push origin HEAD:req/R-API-001` |
| `R-WEB-001.md` | worker-spec (L2) | `env: [sim]` + `runtime.sim: false` → `sim.pending.md`('모의로 먼저, 실제로 다시') 블록, `{base}` 치환(int/web) |
| `I-WEB.md` | integration-spec (L1) | 머지 절차(`[G]` 동기화 메시지, `--no-ff`, 스모크 실패 시 머지 거부), 증적 경로 |

남은 자리표시자 없음(알려진 이름만 치환, 나머지 중괄호는 보존).

## 3. 대시보드 생성기 (`tools/dashboard/build.py`)

| 대상 | 설정 | 결과 | 종료코드 |
|---|---|---|---|
| 예제 (make_demo 저장소) | init이 만든 `orchestration/kit.yaml` | 작업 7 (merged 2 · running 1 · ready 1 · todo 3), RTM 3행, TBD 2건, 문서 8개 **경고 0**, 커밋 4, 브랜치 5, 증적 1 → `examples/demo-project/dashboard/index.html` | 0 |
| 실전 프로젝트 (읽기만, 출력 `/tmp`) | `/tmp`의 별도 설정 파일(모듈 3, 메인 `master`, 검토 단계 4, 상위 요구사항 패턴) | 작업 46, RTM 44행 + 파생 5행, TBD 14건, 문서 179개 **경고 0**, 커밋 30, 브랜치 52, 증적 30 | 0 |
| 검토 단계 `defense` 프리셋 설치본 | init 생성 kit.yaml | '검토 단계별 산출물' 카드 표시, 문서 경고 0 | 0 |

- **동등성:** 같은 시점에 실전 프로젝트의 원래 생성기와 키트 생성기를 나란히 돌려 요약 수치(작업 상태 분포, RTM·TBD·문서·커밋·브랜치·증적 수)가 모두 같았다.
- 원본 저장소용 설정 파일은 키트에 넣지 않았다(고유 정보 포함).

## 4. 스킬 init (임시 디렉터리의 빈 git 저장소)
```
git init -b main <tmp>/empty
kit.py init --target <tmp>/empty --answers examples/demo-project/answers.yaml --run --profile ros2 --dry-run
kit.py init --target <tmp>/empty --answers examples/demo-project/answers.yaml --run --profile ros2
kit.py bootstrap --target <tmp>/empty --dry-run
```
- `--dry-run`: 배치 계획 54줄(+) 출력, 대상에는 `.git` 외 아무것도 생기지 않음(종료코드 0).
- 실제 설치: 파일 55개(계획 54 + `.gitignore`). 폴더: `docs/01_requirements` `02_interface` `03_design` `04_test` `05_reports` `06_evidence` `07_process/snapshots`, `orchestration/{sessions,specs,state,templates/blocks,tools/dashboard/systemd}`, `scripts/run/profiles/ros2`, `.orca-kit/installed.json`. 예제 배치 목록: `examples/demo-project/installed-tree.txt`.
- bootstrap dry-run 출력(Orca 명령은 실행하지 않음):
  - `[master-run]` `orca orchestration run-create --objective '할 일 관리 웹앱 마스터 Run (사용자 소통·결정)' --json`
  - `[manager]` `orca orchestration worker-start --spec-file <tmp>/empty/.git/orca-kit/MANAGER.launch.md --task-title '작업관리 매니저' --display-name '매니저' --agent claude --worktree path:<tmp>/empty --json`
  - `[abandon]` `orca orchestration worker-abandon --dispatch <manager_dispatch> --json`
  - `[dashboard]` `setsid nohup <tmp>/empty/orchestration/tools/dashboard/serve.sh --orca -p 8765 > .git/orca-kit/dashboard.log 2>&1 &`
- 추가 확인
  - 설치본에서 `validate_dag` 오류 0, `render_spec I-API` 정상, 대시보드 생성 종료코드 0.
  - `defense` 프리셋 + 원격 + ros2: `docs/01_SRR`~`04_CDR` 생성, RTM·TBD가 `01_SRR`에, W0 계약 작업의 쓰기 범위가 `docs/02_SFR/`, `run.conf`에 원격 기본값과 배포 제한 제외 패턴.
  - `upgrade`: 설치 뒤 키트 템플릿을 바꾸고 설치본 파일 하나를 사용자가 고친 상태에서 미리보기 → '키트 갱신' 1건, '충돌' 1건과 unified diff. `--apply` → 갱신 파일은 교체, 충돌 파일은 `<파일>.kit-new`로 기록, 다시 미리보기하면 충돌만 남음.
  - 심볼릭 링크로 연 스킬 경로에서 `kit.py`가 키트 본체를 찾음(설치 방식 검증, 실제 사용자 스킬 경로에는 설치하지 않음. `install.sh --dry-run`만 실행).
  - `launch.sh --dry-run`: task-create → worker-start(L2는 `--base-branch int/<모듈>`, L1은 `--keep-open`) → `task_status.py` 순서 출력. `task_status.py`는 블록형 항목의 status 한 줄만 바꿈.
  - `cleanup_worker.sh --dry-run`: 조건 불충족(워크트리 없음)이면 아무것도 지우지 않고 종료코드 1.
  - `scripts/run/run.sh` (로컬 docker, ros2 프로필, 로컬 이미지): 전용 네트워크(`NetworkMode=<접두>-<워크트리>`, 라벨 `kit.isolated=1`), 컨테이너 안 `ROS_DOMAIN_ID`·`GZ_PARTITION`·전달 변수 확인, `RUN_HEAVY=1` 슬롯 획득, `--stop` 후 네트워크 제거.

## 5. 반입 금지어 검사
작업 지시서의 금지어 패턴(원 프로젝트 이름·모듈 약어·도메인 단어·내부 호스트·사설망 주소·개인 이메일·계정명, 10개 항목)으로
`grep -rniE '<패턴>' --exclude-dir=.git .` 와 `git grep --cached -niE '<패턴>'`(커밋 대상 전체)를 돌렸다. 패턴 원문은 이 기록에 적지 않는다(적으면 이 문서가 걸린다).

결과 **0건** (GNU grep, 커밋 직전). `.git/` 안의 4건은 원격 저장소 주소(git 메타데이터)이고 키트 파일이 아니다. 출처 표기 한 줄 예외도 쓰지 않았다(README는 '실전 프로젝트에서 검증'으로 표기).
- 대소문자 무시 검사라 흔한 영단어 안의 철자도 걸린다. 대시보드 CSS는 해당 속성 이름을 CSS 이스케이프로 적었다(`docs/DESIGN-NOTES.md`).

## 6. 하지 않은 것
- 스킬 실제 설치(사용자가 정한다). 설치 명령: `./install.sh` (Orca 프로필 경로 `$ORCA_CLAUDE_CONFIG_DIR/skills/`), 일반 Claude Code는 `./install.sh --dir ~/.claude/skills`.
- 실제 Orca Run 생성·워커 기동(dry-run으로 명령만 확인), 원격 머신 실행(ssh 대상 없음), `tailscale serve` 실제 공개, systemd 서비스 등록.

## 7. v0.2.0 검증 (2026-11-09)
키트 저장소에는 별도 시험 폴더가 없다(v0.3 후보 13). 아래 검사를 돌렸다. 출력은 세션 임시 폴더에만 썼다.

| 항목 | 명령·방법 | 결과 |
|---|---|---|
| 파이썬 문법 | `python3 -m py_compile tools/*.py tools/dashboard/build.py skills/orca-orchestration-kit/scripts/kit.py` | 통과 |
| init 설치 | 빈 git 저장소에 `kit.py init --answers examples/demo-project/answers.yaml --run --profile ros2` | 종료코드 0, `orchestration/templates/review-spec.md` 설치, 남은 자리표시자는 bootstrap이 채우는 `MASTER_RUN`·`WORK_RUN`뿐 |
| DAG 검증 | 설치본 `validate_dag.py` / 키트 템플릿 tasks.yaml | 오류 0 · 경고 0 / 오류 0 (경고 4: 템플릿 예시 모듈 alpha·beta가 예제 kit.yaml에 없음, 정보성) |
| 검토 명세 렌더링 | 설치본 tasks.yaml에 `REV-01`(layer L0, base main, `target: origin/int/api`, `spec_template: review-spec.md`) 추가 → `validate_dag.py`, `render_spec.py --stdout REV-01` | 오류 0. review-spec으로 렌더링, `{target}`·`{base}`·`{evidence_dir}` 치환, 남은 `{이름}` 0 |
| L2 명세 | `render_spec.py --stdout F-01`, 예제 R-API-001·R-WEB-001 | '범위는 이 명세가 전부'·'문맥이 모자랄 때(부분 완료)' 절 포함 |
| 범위 확인 명령(L-08) | 임시 저장소, 한글 경로 보고서만 든 브랜치와 코드가 섞인 브랜치 | `core.quotePath=false`: 보고서만 → 통과, 코드 포함 → 멈춤. quotePath 기본값: 보고서만인데도 멈춤(교훈에 적은 오탐 재현) |
| upgrade | v0.1.0(274b01f)로 설치한 저장소에 v0.2.0 `upgrade` 미리보기 | 키트 갱신: MASTER·MANAGER·worker-spec·integration-spec·README(orchestration)·blocks/sim, 새 파일: review-spec, seed 변경 알림: AGENTS.md·kit.yaml |
| 예제 재생성 | `examples/demo-project/make_demo.sh <임시 폴더>` | validate_dag 오류 0, 대시보드 경고 0. 바뀐 결과물: installed-tree(+review-spec), 렌더링 명세 3개(새 절), 대시보드(생성 시각·커밋 해시. 바닥글의 임시 경로는 v0.1 표기와 같은 꼴로 바꿈) |
| 반입 검사 | 추가·변경 줄에서 원 프로젝트 도메인 단어·모듈 약어·내부 호스트·사설 주소·이메일·디스패치 ID 패턴 검사 | 0건. 출처 표기는 '실전 프로젝트 I-nn/D-nnn' 꼴만 쓴다(작업 지시에 따른 예외, v0.1의 '출처 표기 없음'에서 바뀜) |

## 8. v0.3.0 검증 (2026-11-12)
출력은 세션 임시 폴더에만 썼다. 실사용 프로젝트는 **읽기만** 했고(복제본으로 시험), 검증 뒤 그 저장소의 `git status`가 비어 있음을 확인했다.

| 항목 | 명령·방법 | 결과 |
|---|---|---|
| 문법 | `python3 -m py_compile tools/*.py tools/dashboard/build.py tools/hooks/pre-push skills/.../kit.py`, `bash -n` 셸 스크립트 전부 | 통과 |
| 회귀 시험 | `tests/smoke.sh` — init(로컬 전용), 자리표시자 잔여, 렌더링(`{push}`), launch 투입 조건(선행·게이트·hold·기준 브랜치·기존 워크트리 생성 플래그·L1 `--keep-open`), `--review`·`--retry`, effort 경고, 보관·보관 뒤 검증·status·대시보드, sync_main(체크아웃 유지·ff), pre-push(로컬 전용·`git push .` 통과·보호 브랜치·`KIT_PUSH_OK`·배포 제한 파일), evidence_lint, slot, bootstrap(`--step` 필수·manager 플래그·abandon `--work-run`), cleanup 보류, upgrade(3방향 자동 병합·키트 밖 파일 보존) | **48/48 통과** |
| 정지 점검(실사용, 읽기 전용) | `kit.py status --target <실사용> --stall` | 진행 중 0(이전 판은 끝난 워커 9개를 '진행'으로 셈) · 전체 367개 페이지 순회(이전 판은 100에서 잘림) · '할당 누락' 3건(마스터 승인·이월로 미룬 작업 → `hold` 필드로 구분) · 키트 새 버전 알림 |
| 보관(실사용 복제본) | `archive_tasks.py` (작업 75개, 주석·흐름형 혼합) | 71개 이동, tasks.yaml 103,276B → 8,017B, 검산 통과, `validate_dag` 오류 0(경고 183 → 1: 끝난 작업끼리의 쓰기 범위 겹침이 빠짐), 보관 작업을 선행으로 둔 명세 렌더링 정상 |
| upgrade(실사용 복제본, v0.1.0 → v0.3.0) | `kit.py upgrade --summary` → `git_remote: ""` 추가 후 `--apply` | 자동 병합 1(orchestration/README.md), 키트 갱신 8, 새 파일 9, 충돌 5(로컬 push 문구와 겹친 명세·도구 → 병합 표시 든 `.kit-new`), 키트 밖 파일 2(프로젝트 자체 review-spec·evidence_lint 보존 + `.kit-new`), seed 3 알림 |
| 문맥 크기 | v0.2 → v0.3 바이트 | SKILL.md 9,725 → 4,476 · MANAGER.md 17,423 → 12,551(관문·검토 절차는 필요할 때 여는 파일로) · AGENTS.md 4,152 → 4,735(읽을 것·위생 규칙 추가) · 렌더된 L2 명세 4,381 → 4,421. 워커가 처음에 읽던 tasks.yaml·구조 문서(실사용 103KB + 10KB)를 읽지 않게 했다 |
| 예제 재생성 | `examples/demo-project/make_demo.sh <임시 폴더>` | validate_dag 오류 0, 대시보드 경고 0. 바뀐 결과물: installed-tree(+procedures·새 도구), 렌더링 명세 3개, 대시보드. 작업 폴더 경로는 스크립트가 `/tmp/kit-verify/demo`로 바꾼다 |
| 반입 검사 | 추가·변경 파일 전체에서 실사용 프로젝트 이름·호스트·계정·이메일·Run/dispatch/terminal ID·사설 주소 패턴 | 0건(시험 픽스처의 가짜 경로 `/home/someone/` 1건은 의도) |

**하지 않은 것:** Orca 실기동(워커 생성, 실행 중·끝난 워커에 send 했을 때의 의미 재확인). dry-run과 Orca 1.4.255 CLI 도움말·오케스트레이션 가이드 대조만 했다. 실사용 프로젝트에 upgrade를 실제로 적용하지 않았다(사용자 결정).

## 9. v0.4.0 검증: 모델 자동 라우팅 (2026-11-16)
출력은 세션 임시 폴더에만 썼다. 실사용 프로젝트는 `git clone`한 복제본으로만 돌렸고, 원본 저장소의 `git status`가 비어 있음을 확인했다.

| 항목 | 명령·방법 | 결과 |
|---|---|---|
| Orca 연동 근거 | Orca 1.4.259 `worker-start --help`, `agent hooks status`, `agent-context --json` | `--agent`가 claude·codex·antigravity·grok 등을 받고, `--model`은 Claude·Codex·Antigravity·Grok 모델 ID를 받는다(`--effort`는 `--model`이 있어야 한다). OpenCode는 쓰지 않는다 |
| 구독 CLI 모델 목록 | `codex debug models`(JSON), `agy models`(탭 구분), `grok models`, Claude는 별칭(`--model fable/opus/sonnet`) | 이 머신에서 `models.py discover`: codex 10, antigravity 6, grok 4, 카탈로그 12개 모두 ✓, 카탈로그에 없는 모델 알림(구 세대 등). 4.1초(이후 하루 캐시) |
| 회귀 시험 | `tests/smoke.sh` — 기존 48 + 라우팅 20(구독 CLI 대역으로 이 머신과 분리): discover·새 모델 알림·캐시 gitignore, 체계 통합 품질 4 이상, 쉬운 작업 저가 모델, 근거 출력, `difficulty` 검증 경고, `route:` 고정, launch 연결·`--no-route`·`--explain`, agy 모델 ID 변형, 교차 검토, 실패 이력(난이도 올림·실패 모델 회피), 쿨다운, 동시 상한, `routing.agents`, 학습 점수(merged·retry·재투입·검토 판정), feedback·stats, Orca 사용량 집계, status.py | **68/68 통과** |
| 분류 보정(실사용 복제본, 작업 74개) | 모든 작업을 `routing.route`로 돌려 분포를 봤다 | 첫 판: 난이도 4~5가 80%, Opus 39건(분야 일상어 '계약'·'권한'·'성능'과 긴 완료 조건이 부풀림). 빈도 거르기(작업 30% 초과 단어 제외)·문턱 조정·balanced 가중 조정 뒤: 난이도 2:11 · 3:36 · 4:17 · 5:10, balanced 배분 codex 32 · claude 21 · antigravity 19 · grok 2(정적 평가라 동시 상한에 따른 분산은 빠져 있다). economy는 antigravity 44, quality는 claude 39 |
| 예제 재생성 | `examples/demo-project/make_demo.sh <임시 폴더>` | 바뀐 결과물: installed-tree(+models.yaml·routing.py·models.py·model_catalog.yaml), 대시보드(생성 시각·커밋 해시) |
| 반입 검사 | 추가·변경 파일 전체에서 실사용 프로젝트 이름·호스트·계정·이메일·Orca 계정 ID·홈 경로 | 0건 |

**하지 않은 것:** 라우팅으로 Orca 워커를 실제로 띄우지 않았다(dry-run 명령까지만). 특히 Antigravity·Grok 워커를 Orca로 띄웠을 때 `--model` 값이 그대로 먹는지, Grok에 `--effort`가 먹는지는 실기동으로 확인해야 한다. 카탈로그 점수는 추정이고 실적이 쌓이기 전에는 보정되지 않는다.

## 10. v0.4.1: Orca 실기동 (2026-11-16)
시험 전용 Run(`run-create`)을 만들고, 키트 저장소의 현재 워크트리에서 읽기 전용 확인 작업("쓰는 모델을 한 줄로 보고")을 띄웠다. 끝난 뒤 워커를 멈추고 해제했으며 저장소 변경은 없었다.

| 에이전트 | 명령 | 결과 |
|---|---|---|
| grok | `worker-start --agent grok --model grok-4.7 --effort low` | **거부:** `agent_unconfigured`(Orca 설정에서 Grok 에이전트가 꺼져 있음). 워커를 만들기 전에 거부되어 남는 자원 없음 |
| antigravity | `worker-start --agent antigravity --model gemini-3.8-flash-low` | Orca가 모델 ID를 그대로 넘겼다(프로세스 `agy --dangerously-skip-permissions --model gemini-3.8-flash-low`, 화면 "Gemini 3.8 Flash · low"). 처음엔 **작업 폴더 신뢰 확인 창**에서 `agent_readiness` 실패. snap 설치본은 신뢰 목록을 `~/snap/antigravity-cli/common/.gemini/antigravity-cli/settings.json`에서 읽는다. 시험 동안만 그 목록에 키트 저장소를 넣자 시작했고, 모델을 "Gemini 3.8 Flash (Reasoning Effort: Low)"로 답했다. **그러나 snap 격리 때문에 Orca CLI 심(`~/.config/orca/…`)을 실행하지 못해 `worker_done`을 보내지 못했다**(워커 스스로 Permission denied를 보고). 시험 뒤 신뢰 목록은 원래대로 되돌렸다 |

**키트 반영(v0.4.1):**
- `launch.sh`: `agent_unconfigured`를 받으면 그 구독을 24시간 쿨다운하고, 자동 라우팅이었으면 한 번 다시 골라 같은 Orca 작업에 띄운다.
- `models.py discover`/라우팅: snap 격리 설치본(`/snap/…`, `/usr/bin/snap` 링크)을 '워커로 못 씀'으로 표시하고 뺀다. 모델 목록 캐시 형식에 판(`v: 2`)을 넣어 옛 캐시를 버린다.
- 회귀 시험 70/70(+ snap 격리 제외, 꺼진 에이전트 재라우팅).

**사용자 할 일(구독을 라우팅에 넣으려면):** Grok은 Orca 설정에서 에이전트를 켠다. Antigravity는 snap이 아닌 설치본으로 바꾼다(그 전까지 라우팅이 자동으로 뺀다). Codex·Claude는 이번에 띄워 보지 않았다(기존 운영에서 쓰던 경로).

## 11. v0.5.0: 대시보드 개요 = 작업 보드 (2026-11-24)
- 회귀 시험 77/77: 기존 70 + 개요 보드·격자·구독 칩(쿨다운)·투입 작업의 모델 칩, `models.yaml`이 없을 때 보드만 나오고 구독 칩이 빠지는지, JEV 5건(기본 꺼짐이면 호출 없음, shadow는 기록만, 캐시 재사용, live는 신뢰도 기준 이상일 때 적용, 호출 실패 시 규칙 분류). JEV는 로컬 가짜 서버로 시험했고 실제 TypeSafe API는 키가 없어 부르지 않았다(요청·응답 형식은 TypeSafe 문서 기준).
- 예제(`examples/demo-project/dashboard/index.html`)를 다시 만들고 헤드리스 Chrome으로 1440px·390px 화면을 확인했다. 휴대폰 폭에서는 보드 열이 세로로 쌓이고 격자는 상자 안에서 가로로 스크롤된다.
- 같은 파일에 시험 스크립트를 붙여 동작을 확인했다: 모듈 거르기(API → 카드 2장, 열 개수 갱신, 빈 열 문구, 다른 모듈 격자 칸 흐리게), 격자 노드 선택(거르기를 풀고 카드 표시, 다시 누르면 해제), 격자 접기 상태 저장.
- 하지 않은 것: 실제 Orca 진행 중 워커가 있는 저장소에서 `--orca`로 띄워 보지 않았다(모델 칩은 dispatch.tsv 기준이라 `--orca` 유무와 무관하다).

## 12. v0.5.1: 공개 배포 전 보안 점검 (2026-11-24)
현재 파일과 git 이력 전체(모든 브랜치, 커밋 메시지·작성자 포함)를 검사했다.

| 항목 | 결과 |
|---|---|
| 비밀값(API 키·토큰·개인 키·비밀번호 모양) | 0건. 걸린 것은 시험용 가짜 값과 `evidence_lint.py`의 탐지 정규식뿐 |
| 개인 정보(개인 이메일·홈 경로·사설/Tailscale IP·Orca 계정·Run/dispatch ID) | 0건. `/home/someone`(시험 픽스처), `*.ts.net`(문서 자리표시)은 의도 |
| 원 프로젝트 출처 표기 | 문서 3개(LESSONS·DESIGN-NOTES·VERIFY)와 커밋 메시지 3개, 첫 커밋 작성자에 있었다 → 일반 표현으로 바꾸고 **이력 전체를 다시 썼다**(git filter-repo: 내용·메시지 치환, 작성자 통일). 강제 push 뒤 이력 재검사 0건 |
| 플러그인 자동 실행 요소 | 없음(루트에 hooks·commands·agents·MCP 설정 없음, 스킬만 등록) |
| 대시보드 | 127.0.0.1 바인드, 문서 본문 HTML 이스케이프, 링크는 http(s)만 |
| 코드 | `shell=True`·`os.system`·`eval` 없음 |
| 외부 전송 | JEV(선택)만. 기본 꺼짐, 켜도 작업 제목·완료 조건만 보낸다 |
| 라이선스 | Apache-2.0 (`LICENSE`, `plugin.json`) |

- 이력을 다시 쓰기 전 상태는 로컬 번들로만 보관했다(저장소에 넣지 않는다).
- 이력을 다시 쓰기 전 저장소가 이미 공개 상태였다. GitHub는 강제 push로 참조가 끊긴 옛 커밋을 해시로 한동안 보여 줄 수 있다. 완전히 지우려면 GitHub 지원에 캐시된 뷰 삭제를 요청한다.
- 키트를 고친 사람이 새로 넣는 문서에도 같은 기준(원 프로젝트 이름·내부 번호의 출처 표기 금지)을 적용한다.

## 13. v0.5.2: .gitignore 키트 블록 (2026-11-24)
- 현상: 실사용 설치본에서 `git ls-files orchestration/tools/dashboard`가 0건이었다. 키트 블록의 `dashboard/`는 앞에 `/`가 없어 어느 깊이의 `dashboard` 폴더에나 맞는다.
- 수정: 매니페스트를 `/dashboard/`로 바꿨다. `kit.py`의 `gitignore_plan`이 블록을 매니페스트와 맞추고, init과 upgrade(미리보기는 diff만, `--apply`일 때 쓴다)가 같이 쓴다. 끝 표시가 없는 블록은 사람이 고친 것으로 보고 손대지 않는다.
- 회귀 시험 83/83: 기존 77 + 6(init 뒤 도구는 추적되고 루트 출력만 무시, 옛 블록에서 결함 재현, 미리보기에 갱신 표시, 미리보기는 파일을 안 바꿈, 적용 뒤 블록 갱신과 블록 밖 줄 보존, 다시 돌리면 변화 없음).
- 하지 않은 것: 대시보드 출력 경로를 `--out`으로 루트 밖에 둔 프로젝트는 그 경로를 직접 무시 목록에 넣어야 한다(키트는 기본 경로만 안다).

## 14. v0.6.0: W0 초안의 기획·유사 오픈소스 조사 (2026-11-24)
- 바뀐 것: `kit.py init`이 만드는 W0 초안이 `F-00a` 기획(hold) → `F-00b` 유사 오픈소스 조사·반영 → `F-01` 계약으로 시작한다. 두 작업의 쓰기 범위는 요구·인터페이스(기능 정의)·설계 문서 폴더 세 곳이고, 검토 단계 프리셋을 쓰면 그 폴더 이름을 따른다(`defense`: `01_SRR`·`02_SFR`·`03_PDR`, `product`: `01_REQ`·`02_SPEC`·`03_DESIGN`으로 확인).
- 회귀 시험 89/89: 기존 83 + 6(초안의 순서와 hold, 기획이 보류면 투입 가능 작업 없음, `F-00a`는 hold라 투입 보류, `F-01`은 조사 전 선행 미완료로 보류, `F-00b`가 조사 태그로 분류됨, tasks.yaml에 YAML 앵커 없음). 보관 시험의 merged 수는 4 → 6으로 고쳤다.
- 시험이 잡은 결함: 두 작업이 같은 목록 객체를 쓰기 범위로 함께 써서 tasks.yaml에 YAML 앵커(`&id001`)가 찍혔고 `archive_tasks.py`가 작업을 하나씩 읽다가 실패했다. 작업마다 목록을 복사해 넣게 고치고 앵커 검사를 시험에 넣었다.
- 하지 않은 것: 예제(`examples/demo-project`)는 자체 tasks.yaml을 덮어쓰는 구성이라 그대로 뒀다(기획 단계가 없는 축약 예제다). 기존 설치본의 tasks.yaml은 seed라 upgrade로 바뀌지 않는다. 실제 Orca에서 `F-00a` → `F-00b` → `F-01`을 차례로 투입해 보지는 않았다.

## 15. v0.7.0: 벤치마크 품질·잔여 한도·구독 CLI 자동 업데이트·카탈로그 계열 (2026-11-25)

| 항목 | 결과 |
|---|---|
| `tests/smoke.sh` | 107/107 통과(KIT-09까지 89 + 이번 18). 동점 규칙·임계 경로 실적 대역 추가. 벤치·한도 추가분: Terminal-Bench 줄 고르기(옛 판·다른 CLI 안 빌림)·models.yaml 품질 고정·꼴이 바뀐 페이지 실패·AA 무료 API(가짜 서버)·키 없으면 건너뜀, 한도 소진 제외(초기화 시각·다른 계정 알림)·Fable 주간은 Fable에만·Antigravity 묶음·세션 벌점·곧 초기화 가점·캐시에 이메일 없음·모두 소진이면 launch 보류·대시보드 칩. 그 밖의 v0.7 추가분: 추가: 계열의 가장 높은 판(gpt-6.2-sol)·옛 판 알림 제외, route: 고정도 계열 판, models.yaml model 지정 시 고정, `{effort}` 계열 재구성·`5-5` 판 읽기, `update` 판 기록·`--check`·snap 건너뜀, launch.sh 하루 한 번 업데이트 |
| 실제 CLI (이 머신) | `models.py update`: claude 2.1.331 최신, codex 0.169.0 → 0.172.0, agy 1.5.16 최신, grok 1.0.92 최신 (14초). 입력 없이 끝났다 |
| 실제 계열 판 | codex-astra → gpt-6.2-astra, codex-sol → gpt-6.2-sol, terra 6.1, luna 6, agy neon·carbon 4, agy claude-opus 5-5, grok 4.7. 새 계열 알림: codex-auto-review·gpt-reserve, Antigravity argon·hydrogen·claude-sonnet 등, grok-4.7-build-fast |
| Antigravity | snap 커뮤니티 포장본(1.4.12) 대신 공식 설치 스크립트를 읽고 실행 → `~/.local/bin/agy` 1.5.16(sha512 검증, 자체 업데이트). PATH에서 snap보다 앞선다 |
| Terminal-Bench 4.1 실데이터 | 리더보드 67줄 중 카탈로그에 맞는 36줄. 품질(5 × 해결률/최고): fable·opus 5.0, sonnet 4.9, carbon 4.9, astra·sol·neon 4.7, terra 4.1, haiku 3.0, grok 2.9, luna 1.2. agy-claude-opus는 벤치 없음(카탈로그 4) |
| 잔여 한도 실데이터 | Orca rateLimits: claude 주간 30%·Fable 주간 26%, codex 세션 100%(초기화 시각까지 제외, 다른 계정 여유 알림)·주간 48%, antigravity Gemini 묶음 세션 90%·주간 38%(벌점 −2.7), Claude and GPT 묶음 0%, grok 주간 0%. 캐시 파일에 이메일 없음 확인 |
| 실제 결정 | 데모 F-01(계약·임계 경로) → claude-sonnet high, S-01(체계 통합) → claude-opus high. codex는 세션 소진으로 제외 |

## 16. v0.7.0 실기동: Antigravity 공식 설치본 워커 (2026-11-25)
v0.4.1(10장)에서 snap 설치본은 작업 폴더 신뢰 확인 창에 막혔고, 시작한 뒤에도 Orca CLI 심을 실행하지 못해 `worker_done`을 보내지 못했다. snap 판을 지우고 공식 설치본으로 바꾼 뒤 같은 시험을 다시 했다.

| 항목 | 결과 |
|---|---|
| 명령 | `worker-start --environment local --worktree current --agent antigravity --model claude-opus-5-5-low` (읽기 전용 확인 작업) |
| 시작 | 확인 창 없이 바로 `ready` (신뢰 목록 손대지 않음) |
| 실행 파일 | 워커가 보고: `readlink -f "$(command -v agy)"` → `~/.local/bin/agy`, `agy --version` → 1.5.16 |
| 모델 | 워커가 보고: Claude Opus 5.5 · low. Orca가 카탈로그 모델 ID를 그대로 넘겼다 |
| `worker_done` | 도착(outcome `succeeded`). 워커는 끝난 뒤 스스로 닫혔다 |
| 저장소 변경 | 없음 |

- 시험한 한도 묶음은 Antigravity의 "Claude and GPT models"(그때 0%)다. Gemini Neon·Carbon은 같은 실행 파일이고 모델 ID만 다르지만 직접 띄우지는 않았다(Gemini 묶음 세션 90%라 아꼈다).
- 결론: 공식 설치본 Antigravity는 Orca 워커로 쓸 수 있고, 라우팅 후보에 들어간다. snap 설치본은 계속 자동으로 뺀다.

## 17. v0.8.0: 한도 전환 (2026-11-25)

| 항목 | 결과 |
|---|---|
| `tests/smoke.sh` | 129/129(이전 107 + 22). 가짜 Orca(워커 목록·한도·stop/release/start/send 기록)와 실제 git 워크트리로 시험 |
| 예약 점검(가짜 Orca) | precheck: 할 일 없으면 1·메일 없음, 한도 정지면 `send --to run:<work_run> --type status`(한도 점검) 뒤에도 1, 같은 내용 재알림 안 함. install: `automations create --trigger */10 … --precheck 'cd <저장소> && ORCA_CLI_COMMAND=<절대 경로> <python3> …/quota_watch.py precheck'`·상태 기록, 이미 있으면 다시 만들지 않음, remove |
| 예약 점검(실제 Orca) | 1분 간격 시험 예약 실행을 만들어 확인하고 지웠다: 사전 확인이 매분 돌았고 세 번 모두 `skipped_precheck`("Precheck exited with code 1") — 에이전트가 뜨지 않았다. 사전 확인 환경: 작업 폴더에서 실행, 셸 명령(`cd /tmp && X=compound …`가 됐다), `ORCA_CLI_COMMAND` 없음, PATH의 `orca`는 `/usr/bin/orca` |
| 대기 뒤 재개 | 대기 판정 때 `quota_wait.json`에 풀리는 시각 기록 → 정지 점검이 '대기 중(HH:MM에 풀리면 재개 메시지)' → 시각이 지나면 '한도 풀림' → `quota_switch.py`가 `send --to dispatch:<id> --type status`('이어서 하라')를 보내고 기록을 지운다(worker-stop 없음). `--due`는 할 일이 있으면 0, 없으면 1 |
| 감지 | 정지 점검: `한도 정지 X-SW (dispatch): codex 세션 100%(HH:MM 초기화) · codex-sol → quota_switch.py` |
| 미리 보기 | `--dry-run`은 계획만 출력, Orca 변경 호출 없음 |
| 대기 | 30분 안에 풀림 · `on_exhausted: wait` · 검토 워커인데 남은 후보가 구현한 구독(검토 독립성) — 셋 다 worker-stop을 부르지 않는다 |
| 전환 | worker-stop → 보존 → worker-release → 같은 워크트리(`--worktree path:`)로 worker-start, 에이전트는 codex가 아님 |
| 보존 | `wip/X-SW-quota-*`에 커밋하지 않은 파일까지 들어 있고, 작업 브랜치 HEAD·작업 트리·미커밋 파일은 그대로 |
| 기록 | dispatch.tsv `X-SW handoff-h1`, quota_switch.tsv, `specs/X-SW.handoff-h1.md`(이어받기 절·보존 브랜치), tasks.yaml status running 유지 |
| 실적 | 멈춘 dispatch는 outcomes에서 빠지고, 머지되면 handoff 투입이 1.0 |
| 정리 | `cleanup_worker.sh --dry-run`이 보존 브랜치 삭제를 포함 |

- 실제 Orca에서 한도로 멈춘 워커를 전환해 보지는 않았다(그 순간을 만들 수 없었다). Orca 명령(worker-stop·worker-release·worker-start `--worktree path:`)은 v0.4.1·v0.7.0 실기동에서 쓴 것과 같다.

## 18. v0.8.1: 넘겨받을 구독의 여유 (2026-11-25)

| 항목 | 결과 |
|---|---|
| `tests/smoke.sh` | 132/132(이전 129 + 3) |
| 여유 판정 | 남은 20% < 30% → 안 넘김 · 세션 60%가 100분 만에 참(0.6%/분) → 67분 뒤 다시 참 < 120분 → 안 넘김 · 20%면 넘김 · 막 열린 창(10분)은 속도를 안 믿음 · 필요 시간이 30분이면 같은 창도 넘김 |
| 대기 | 다른 구독이 모두 '곧 다시 찬다'면 `[대기] … 넘겨받을 구독도 곧 다시 찬다: …`, worker-stop 없음 |
| 검토 이어받기 | `kit.yaml review.agent: codex`(한도 찬 구독)로 고정해도 고른 구독으로 넘기고, 구현한 구독(codex·grok)은 후보에서 빠진다 |
| 시험이 잡은 시험 결함 | `update` 시험이 snap PATH로 모델 캐시를 다시 써서 뒤 시험에서 agy가 제외돼 있었다(도구는 맞게 대기했다). 그 시험 뒤에 캐시를 원래 PATH로 되돌린다 |

## 19. v0.8.2: Orca workspace 값 (2026-11-25)
- 현상(현장 보고): switch로 미리 보기를 돌리면 판정은 "전환"인데 "워커 워크트리를 찾지 못했다"로 보류됐다. 정지 점검도 워커의 마지막 커밋을 읽지 못했다.
- 원인: Orca `worker-list`의 `workspace`는 `<워크스페이스 ID>::<경로>`다(이 머신에서 실제 값 `7909a5da-…::/home/…/orca-orchestration-kit` 확인). 키트는 그 값을 경로로 썼다. 시험의 가짜 Orca가 경로만 줘서 시험이 잡지 못했다.
- 수정: `kitlib.workspace_path`(`::` 뒤를 경로로, Windows `C:`는 그대로)를 status·quota_switch·cleanup_worker가 쓴다. 가짜 Orca도 실제 꼴로 준다.
- 시험 134/134: 값 풀기(ID 붙은 꼴·경로만·Windows 경로·dict), status가 그 꼴에서 경로와 마지막 커밋을 읽음, 한도 전환 전체 흐름이 실제 꼴로 통과.

## 20. v0.8.3: 커밋 없음 기준·필터 중단 (2026-11-25)
- 시험 139/139(이전 134 + 5): 투입 28분째 워커는 앞 차수 커밋(61분 전)으로 '커밋 없음'이 아니고, 투입이 70분 전이면 '커밋 없음 · 투입 …'. 필터 중단: 도구 결과 속 'usage policy'는 오탐하지 않음, 마지막 응답의 차단 문구는 `필터 중단 X (dispatch): "API Error: … Usage Policy"`, quota_switch가 같은 절차로 넘기고 기록 kind=filter, 그 모델(claude-sonnet)은 그 작업의 후보에서 빠지고 다른 작업은 그대로.
- `worker-read` 실제 꼴: 작은 워커(claude haiku, 읽기 전용)를 띄워 확인하고 해제했다. `result.transcript.messages[]`, 메시지마다 `role`(user/assistant/tool)·`blocks[]`(text·tool-call·tool-result)·`timestamp`. 판정은 이 꼴을 쓴다.
- 시험이 잡은 결함: 같은 작업을 같은 초에 두 번 넘기면 보존 브랜치 이름이 겹쳐 보존이 실패했다(시험이 가끔 실패). 이름에 dispatch 끝자리를 붙였다.
- 실제 필터 중단 화면으로는 시험하지 못했다(일부러 만들 수 없었다). 문구 목록이 현장 CLI의 실제 차단 문구를 못 맞추면 정지 점검에 안 나온다 — 그때는 그 문구를 알려 주면 목록에 넣는다.

## 21. v0.8.4: 필터 중단을 화면·메일에서 (2026-11-25)
- 현장 보고: codex 안전 필터 안내는 transcript에 없다(`worker-read --limit 8`·`--limit 40` 모두 마지막 블록이 tool-call·tool-result). 화면과 escalation 메일(stopReason=errored)의 Last output에만 있다. 원문(메일 3통 동일): `ⓘ This content can’t be shown` / `We take extra care with some cybersecurity requests. If you’re doing authorized security work, apply for Daybreak to` …
- `worker-read --source terminal` 실제 꼴: 작은 워커(claude haiku, keep-open)를 띄워 읽고 해제했다. `result.terminal = {handle, status, tail: [화면 줄…]}`, `result.status = {worker, terminal, liveness}`.
- 시험 146/146(이전 139 + 7): 화면 안내 줄 판정(굽은·곧은 따옴표, 아이콘 떼기, 문장 속 인용 무시, Claude Usage Policy), 화면 끝에서 필터 중단, 메일 Last output에서 멈춘 워커의 필터 중단, 문서 인용만 있는 메일은 오류 중단, 멈춘 워커는 stop 생략하고 이어받기(codex-sol은 그 작업 후보에서 제외), 넘긴 dispatch의 메일은 다시 안 잡음, errored인데 문구 없음 → 오류 중단.

## 22. v0.8.5: 실제 escalation 메일 꼴·키트 적용 커밋 (2026-11-25)
- 현장 확인(실제 메일 3통에 키트 함수를 돌림): `inbox`를 `--full` 없이 읽으면 본문이 221자에서 `… (truncated; --full)`로 잘리고 payload는 `{taskId, dispatchId}`뿐. `--full`이면 본문 전체(1,274자)와 `"stopReason":"errored"`가 오지만 payload가 JSON 문자열. '…stopped on an error…'는 제목에만 있고 본문은 '… ended its turn on an error'. 필터 메일 2통의 Last output에서는 `This content can’t be shown`이 잡혔고, 한도 메일(agy `⚠ Individual quota reached … Resets in 2h22m45s.`)은 안 잡혔다.
- 수정: `inbox --full`, `kitlib.msg_payload`(문자열이면 JSON으로), errored = payload stopReason · 제목 · 본문 문구, 한도 문구가 있는 Last output은 건너뜀.
- 시험 150/150(이전 146 + 4): 가짜 Orca가 실제 꼴로 준다(`--full` 없으면 잘린 본문·stopReason 없는 dict, `--full`이면 문자열 payload). payload 풀기·errored 판정, 한도 메일은 필터·오류 중단 아님, `upgrade --apply`가 `git add -- <키트가 바꾼 경로>`(.gitignore·installed.json 포함, `-A`·`.`·`orchestration/` 없음)를 출력, 미리보기 끝에 '적용 직전에 매니저에게 알린다'.

## 23. v0.9.0: 범위 관리 (2026-11-25)
- 시험 157/157(이전 150 + 7): guarantees 없음·열린 약속('언제나') 경고, 구현 명세에 보장/범위 밖 절과 점검표('## 항목' 절만, `- [예]` 제외, 종료 절 앞), 검토 명세는 '보장 항목을 깨는 실행 반례만 차단'과 '점검표를 먼저 본다', 같은 계열 차단 2회 → 범위 결정 필요, 계열이 달라도 3회 → 검토 반복, 통과 판정이 오면 연속이 끊김(`--no-orca`), 검토에서 구현한 모델 −3 추가·이번 결정에서 뺀 모델은 '검토 독립성' 이유로 제외.
- 실제 운영 효과(첫 검토 차단 수, 보완 횟수)는 현장 적용 뒤 이정표 지표로 본다.

## 24. v0.9.1: 코드 검토 지적 (2026-11-25)
- 지적 6건을 현재 코드에서 모두 확인했다(이전 판 지적이 아니었다). 5건은 고쳤고 `auto_update` 기본값은 사용자 결정(자동 업데이트 요청)대로 daily를 두고 off 사용처를 적었다.
- 시험 165/165(이전 157 + 8): 이메일 도메인(example.com·하위 도메인 통과, notexample.com 걸림), pre-push(설정 못 읽으면 막고 이유 출력, `KIT_HOOK_NO_CONFIG_OK=1`이면 통과), cleanup(둘째 쪽 워커 목록의 진행 중 디스패치로 보류, `--cursor` 호출), launch(JSON `result.task.id`로 Task ID — 출력 속 다른 `task_…` 문자열에 속지 않음, worker-start 실패면 `task-update --status failed --result cancelled`), 쓰기 잠금(두 스레드가 차례로, 잠금 파일은 .gitignore), quota_watch 안전장치(실행 기록에 completed가 있으면 `automations edit --disabled`와 매니저 알림, 사전 확인은 그래도 1).
- 시험이 잡은 시험 결함: pre-push 시험이 상대 경로로 훅을 불러 `cd` 뒤 파일을 못 찾았고, '막는다' 시험은 그 오류(종료코드 2)로 잘못 통과하고 있었다. 절대 경로로 부르고 막은 이유 문구까지 확인한다.

## 48. v0.19.0: 역할별 모델·effort 설정 (2026-12-01)
- 계기: 기획·검토·구현에 쓸 모델과 최소 effort를 사용자가 정하려면 `models.yaml`의 `pin`·`min_effort`·`max_first_effort`와 `kit.yaml`의 `drive.judge`를 각각 알고 손으로 고쳐야 했다. 구현 전체(보완 포함)를 한 모델로 묶는 키와 기획 작업만 따로 다루는 길은 없었다.
- 변경: `tools/setup.py`(+ `kit.py setup`, 대상에 설치된 도구로 넘긴다). 값은 기존 자리에 적는다 — 새 설정 파일을 두지 않았다(같은 값을 두 곳에서 읽으면 어느 쪽이 이기는지 다시 설명해야 한다). 줄 단위로 그 키만 고치고(블록 꼴·한 줄 맵 `{…}` 꼴, 키가 없으면 블록 끝에 더함), 고친 본문을 다시 읽어 '의도한 경로만 바뀐 설정'과 같을 때만 원자적으로 쓴다. `routing.py`: `task_kind`(review·plan·work), `kind_cfg`(plan은 work로 넘어감), `pin`을 투입 모드 → 역할 → (기획이면 work) → 계층 순으로 찾고, 고정한 키는 `pool` 검사를 건너뛴다.
- 기획 판별을 태그가 아니라 제목으로 한 까닭: 분류 태그는 완료 조건 문구까지 읽어서 init의 기획 작업(F-00a: '기능 정의', F-00b: '직접 구현 … 비교')에도 coding 태그가 붙는다. 그래서 `phase: plan`을 명시하게 하고(init이 F-00a·F-00b에 붙인다), 명시가 없을 때만 제목의 기획·설계·조사('구현'이 있으면 제외)로 가린다.
- 시험 317/317(이전 309 + 8): 기본 표는 auto이고 파일을 건드리지 않음 / `--dry-run`은 알리기만 / 없는 모델 키·틀린 effort 거절 / `--set` 뒤 주석 줄이 하나도 바뀌지 않고 바뀐 줄의 뒤 주석도 남음·`drive.judge`의 다른 키(`max_s`) 유지 / 라우팅이 `pin.work`(보완 포함)·`pin.plan`(+ effort 하한)·`pin.review`를 따름·제목에 '구현'이 있으면 구현·기획은 값이 없으면 구현 값·고정 모델은 pool 밖이어도 후보 / 고정한 모델이 쿨다운이면 그 투입만 자동 / `--reset`이 `models.yaml`을 바이트까지 같게 되돌림(판단 세션 값은 빈 값으로 남고, 없던 키를 새로 만들지는 않음) / 키가 없는 옛 설정 파일에 블록을 더함 / `kit.py setup --json`.
- 확인하지 못한 것: 실제 워커 투입으로는 돌려 보지 않았다(라우팅 결정과 파일 쓰기만 시험). 판단 세션 모델은 설정 시점에 CLI 목록으로 푼 모델 ID를 적으므로, 그 뒤 CLI가 새 판을 내도 따라가지 않는다(다시 `--set judge.model=…`). 줄 단위 편집은 키트 템플릿 꼴(2칸 들여쓰기, 블록·한 줄 맵)을 전제한다 — 여러 줄에 걸친 `{…}`나 앵커를 쓴 파일은 검증에서 걸려 쓰지 않고 '직접 고친다'로 끝난다. 매니저 세션(상주)의 모델은 이 도구가 다루지 않는다(`orca.agent`). `-i`(묻는 방식)는 자동 시험이 없다.

## 47. v0.18.5: 작업 폴더 신뢰 확인 창 (2026-11-30)
- 계기: v0.18.4 벤치 1차에서 grok 워커가 새 저장소의 신뢰 확인 창에 멈췄다. Orca는 10분 뒤에야 시작 실패로 처리했고, 그 작업에 기대는 작업들이 8분 묶였다. v0.18.3부터 grok에 일이 더 간다.
- 확인한 사실: Grok의 폴더 신뢰는 `~/.grok/trusted_folders.toml`의 `[folders."<경로>"]` · `trusted = true`이고, 저장소 루트를 넣으면 그 저장소의 워크트리에서 띄운 Grok도 창 없이 시작한다(시험용 저장소 + 워크트리에서 화면으로 확인, v0.18.4 벤치 2차에서 워커로 확인).
- 변경: `kitlib.folder_trust(agent, repo, add)`(지금은 grok만, 그 밖은 '알 수 없음'으로 통과). `launch.py`: 자동 라우팅이 신뢰 없는 에이전트를 고르면 쿨다운(24시간, 사유 '작업 폴더 신뢰 확인 창') 뒤 다시 고른다. `flow.auto_trust`에 있으면 등록한다. 사람이 고른 에이전트(`--agent`·작업 항목·`route:`)는 경고만 하고 띄운다. 그 사유의 쿨다운은 신뢰가 등록되면 다음 투입 때 푼다. `drive.py`: escalation 메일에 `trust prompt`·`before it can start`가 있으면 `worker-stop` → 쿨다운 → `requests.jsonl`에 재투입·이슈 기록 → 마스터에 status(판단 세션 없음). 멈추지 못했거나 투입 기록에 없는 dispatch면 전처럼 판단 안건으로 간다.
- 시험 309/309(이전 306 + 3): 신뢰 목록 조회는 쓰지 않음·모르는 에이전트는 통과 / 신뢰 없는 grok은 빠지고 claude로 투입·쿨다운 사유 기록 / `auto_trust`면 저장소 루트 등록·쿨다운 해제·grok 투입·중복 등록 없음·거절로 적힌 폴더는 그대로 / 신뢰 창 메일 판별(권한 창·다른 종류는 아님)·세우기·재투입 요청·처리한 dispatch로 기록·세우지 못하면 넘김.
- 확인하지 못한 것: `drive.py`의 재투입 경로를 실제 Orca에서 돌려 보지 않았다(가짜 응답으로만). Orca 알림 문구(영문)에 기대므로 Orca가 문구를 바꾸면 판단 세션으로 넘어간다. `GROK_HOME`을 Grok이 실제로 따르는지는 문서 언급만 보았다(시험은 이 변수로 격리했다). Antigravity 등 다른 에이전트의 신뢰 목록은 읽는 법을 몰라 미리 걸러 내지 못하고, 멈춘 뒤에 세우는 것만 된다.

## 46. v0.18.4: v0.18.3 라우팅 검토 반영 (2026-11-30)
- 계기: v0.18.3 검토에서 (1) 여유 가점 최대 0.9가 상위 후보 사이의 본점수 차(0.05~0.5)보다 커서 남은 한도가 순위를 정하고, (2) 한도를 읽지 못한 구독은 가점 0이라 통째로 밀리고, (3) 페이스 경계에서 가점이 한 번에 사라져 점수가 약 1점 뛰고, (4) 실적 보정이 ±1.0으로 묶여 4번 연속 실패(−0.8)가 여유 가점으로 뒤집히는 것을 확인했다.
- 워커 없는 배분 평가(벤치 EventLedger 10작업을 `launch.py --dry-run`으로 웨이브 4·4·2씩, 한도는 그때 실제 값 — Claude 주간 4%·Codex 37%·Grok 0%·Antigravity 90%): v0.18.2는 Codex 8·Grok 1·Claude 1, v0.18.3은 Codex 4(전부 terra)·Grok 3·Claude 3(sonnet 2·opus 1). `headroom_bonus` 0과 0.4는 배분이 같고 0.9에서 T-04 한 건만 terra → grok. 분산은 가점이 아니라 점수 재조정(차등 cost·coding 가점 제외·부하 벌점)에서 나온다.
- 변경: `headroom_bonus` 기본 0.4. 가점 = 0.4 × 남은 비율 × (1 − 앞선 정도/`pace_margin`). 한도 정보 없음·주간 창 없음은 0.2. 실적 보정은 `rate ≥ 0.6`이면 `min(1.0, 3(rate−0.6))`, 아니면 `max(−2.5, 5(rate−0.6))`.
- 시험 306/306(이전 305 + 1): 가점 0.4·페이스 40% 지남에 사용 45%면 줄고 50%면 0·51%부터 벌점 / 정보 없는 구독 0.2·한도 기능을 끄면 0 / 0/4 실패는 무이력보다 1.2 넘게 낮음·6/6 성공은 +1.0 이하.
- 실제 벤치(Arm B만, EventLedger 10작업, `/tmp/orca-ab-v0184`, Run `run_4e3ff555f11f`, 17:45:28 첫 투입 → 18:02:09 전부 병합 = 16.7분): 숨은 채점 49/50(기능 20/20·반례 19/20·통합 10/10), 보완 0회, 자동 전이 10/10. 투입 11건 = codex-terra 5 · claude-sonnet 4 · claude-opus 1(재투입) · grok 1(실패). 틀린 1문항은 T-06(claude-sonnet high)의 `T06-C2` — 정상 입력 `warmup_count`를 `ValueError`로 거부했다. T-10(난이도 5)은 첫 웨이브 뒤 실적 4/4가 붙은 claude-sonnet(벤치 보정 품질 4.9)으로 갔고 통과했다.
- 벤치에서 드러난 문제: T-02를 받은 grok 워커가 새 저장소의 작업 폴더 신뢰 확인 창에서 멈춰 10분 뒤 시작 실패로 처리됐다(17:45:28 → 17:55:18). 판단 세션이 claude-opus로 다시 투입해 1.6분에 끝났지만, T-02에 기대는 T-06·T-09가 그동안 못 나가 둘째 웨이브 끝(17:49:40)에서 셋째 투입(17:57:45)까지 8분이 비었다. v0.18.3부터 grok에 일이 더 가므로 새 저장소에서는 되풀이될 수 있다 — 대응은 아직 없다.
- 다시 돌린 벤치(같은 조건, `setup_ab.py`가 `arm-b`를 Grok 신뢰 폴더 목록에 미리 넣음 — `trust_for_grok`. `/tmp/orca-ab-v0184b`, Run `run_f0d8135396a8`, 18:07:04 첫 투입 → 18:20:04 전부 병합 = 13.0분): 숨은 채점 50/50(기능 20/20·반례 20/20·통합 10/10), 보완 0회·다시 띄움 0, 판단 세션 0회, 자동 전이 10/10. 투입 10건 = codex-terra 5 · claude-sonnet 4 · grok 1. grok 워커는 신뢰 창 없이 시작해 T-02를 끝냈다(7.4분 — 같은 웨이브의 다른 세 작업은 1.5~2.3분). 신뢰는 저장소 루트 기준이라 워크트리의 워커에 통한다(시험용 저장소로 따로 확인).
- 두 실행에서 읽히는 것: 품질은 49/50 · 50/50이라 앞 실행의 한 문항은 편차로 보는 것이 맞다(표본 2회). 시간은 가장 느린 작업이 정한다 — 이번에는 T-02(grok 7.4분)가 T-06을, T-05(codex-terra medium 7.8분)가 셋째 웨이브를 붙잡았다. 구독을 나눈 것 자체는 시간을 줄이지 않았다.
- 확인하지 못한 것: Arm A(단독 세션)는 돌리지 않아 같은 날 기준선이 없다. grok·codex-terra의 느린 두 건이 그 모델의 평소 속도인지 그때의 부하인지(각 1회). 신뢰 창이 없었을 때의 시간(약 8~9분으로 어림되지만 잰 값이 아니다). 49/50이 라우팅 변경 탓인지 한 번의 편차인지(표본 1회). 한도가 고르게 찬 상태의 배분, v0.18.3이 인용한 v0.18.2 벤치 수치(11.48분·50/50)는 `benchmarks/ab_prove/RESULTS.md`에 없어 대조하지 못했다. 페이스 경계의 기존 벌점 시작값(−0.5)은 그대로라 그 계단은 남는다.

## 45. v0.18.3: 적정 배치·주간 여유 가점 라우팅 + v0.18.2 경계 보강 (2026-11-30)
- 계기: v0.18.2 EventLedger 10작업 실기동(Arm B `11.48분`, `50/50`, 비용 `2.1×~6.2×` 절감)에서 품질·속도·비용 모두 단독 Opus를 앞섰으나, `coding`/`test` 상시 가점·동일 `cost 2`·`pool.work` 누락 때문에 10건 전량이 Codex에 몰렸다(Claude 주간 3%, Grok 0% 미활용).
- 변경: (1) 차등 `cost`(`grok 1.5`, `codex-sol 2.5`)·`pool.work` 확장(`claude-sonnet`·`agy-gemini-carbon` 추가), (2) `balanced`에서 안전 마진 상한 `0.5`·오버스펙 절제(`q − d > 1.5` 벌점)·보편 `coding` 태그 가점 제외·동시 부하 벌점 `−0.7`/워커·완만한 학습 사전 표본`(tot+3)/(n+5)`, (3) 페이스 여유 구독에 남은 주간 비율 비례 가점(`headroom_bonus: 0.9`, 다중 주간 창은 최소 잔여 1회만 적용), (4) `store.kv_get` 깨진 JSON 시 DB 상태 유지·`store.export` 쓴 바이트 해시 및 `tasks_dup`/`tasks_src` 갱신·`_parse_dispatch` 헤더 제외·`gate --plan`·`quota_switch --due` 무잠금·`kitlib.reset_dry()`.
- 시험 305/305(이전 302 + 3): 적정 배치·여유 가점(쉬운 일 `grok`·최상 난이도 `claude`·다중 창 단일 적용·`coding` 편향 제거) / 깨진 `drive.json` DB 보존·`export` `tasks_dup` 초기화·`dispatch` 헤더 제외 / `gate --plan` 무잠금.

## 44. v0.18.2: 43절에서 남긴 것 닫기 (2026-11-30)
- 닫은 것: (1) 미리 보기의 잠금 파일 — `kitlib.set_dry()`를 `--dry-run`으로 도는 도구(drive·advance·launch·gate·quota_switch)가 부르고, 저장소 계층이 안에서 잡는 잠금도 파일을 만들지 않는다(DB 쓰기는 SQLite 트랜잭션이 막는다). (2) 사람의 저장과 도구의 바꿔치기가 겹치는 경우 — 바꿔치기 직전에 파일이 읽은 내용 그대로인지 보고, 아니면 DB를 되돌리고 새 내용을 들여와 다시 고친다(최대 4번). (3) 덧붙이기 직후 해시를 재는 사이의 수정 — 해시를 '읽은 내용 + 덧붙인 줄'로 적는다. (4) 시간 제한(rc 124)으로 떨어진 사전 시험 — 실적에 적지 않고 보완 없이 `[판단]`. (5) 시험 없던 수정 두 건(이어 붙이기 부분 실패, 재시도 횟수 계산)에 시험을 붙였다.
- 시험 302/302(이전 299 + 3): 옛 판 도구가 줄바꿈 없이 덧붙인 줄 뒤에 새 줄을 더해도 둘 다 제 순서로 DB에 있음 / 줄 편집 도중 사람이 주석을 더하면 그 주석이 남고 변경도 반영 / 자식 프로세스를 SIGKILL로 죽임 — 파일을 쓰기 전이면 DB·파일 모두 이전 값, 파일을 쓴 뒤 COMMIT 전이면 둘 다 새 값 / 들여올 것이 있는 미리 보기 뒤 잠금 파일 없음 / rc 124는 실적·보완 없음 / 가짜 Orca가 `--terminal` 시작에 dispatch ID가 든 실패를 돌려주면 worker-start는 한 번뿐이고 기록 없음 / `pretest_tried` 경우들.
- 아직 남은 것: 바꿔치기 직전 확인과 바꿔치기 사이의 틈(확인 뒤 `os.replace`까지, 한 시스템 호출 간격)은 사람 쪽이 잠금을 잡지 않는 한 0이 되지 않는다. 전원 차단·디스크 오류 뒤의 WAL 복구는 SQLite에 맡기고 따로 시험하지 않았다(프로세스 강제 종료만 시험). 이어 붙이기 부분 실패의 실제 Orca 응답 꼴은 가짜 응답으로만 확인했다.

## 43. v0.18.1: 상태 저장소 보강 — 외부 검토 2건 반영 (2026-11-30)
- 계기: v0.17.0·v0.18.0을 Gemini(9건)와 Codex `gpt-6-astra`(15건)가 검토했다. 겹치는 것을 합치면 20건이고, 19건을 고치고 1건(미리 보기의 잠금 파일)은 문서로 남겼다.
- 저장소(`store.py`): (1) DB 수정 → 임시 파일을 바꿔치기해 쓰기 → 해시 기록 → COMMIT을 한 트랜잭션·한 잠금으로. 파일을 못 쓰면 DB가 되돌아가고, 파일은 썼는데 COMMIT을 못 했으면 해시가 안 맞아 다음 읽기 때 파일을 들여온다. (2) 들여오기 확인과 덧붙이기를 한 잠금으로, 잠금을 얻은 뒤 변경 여부를 다시 본다. (3) 해시는 들여온·쓴 그 내용으로 적는다(파일을 다시 읽지 않는다). `update_task`는 들여온 내용과 지금 파일이 같을 때만 고친다. (4) `tasks.yaml`이 없거나 비었는데 DB에 작업이 있으면 멈춘다. `export`는 파일을 먼저 들여오지 않고 모든 내보내기 파일을 다시 쓰며, 들여온 적 없는 빈 DB에서는 거부한다. (5) `rebuild`는 DB 파일을 지우지 않고 잠금 안에서 표를 비운 뒤 들여온다. (6) 저장소 경로는 절대 경로, 해시 키는 저장소 기준 상대 경로. 작업 파일 설정(`paths.tasks`)이 바뀌면 다시 들여온다. (7) TSV 칸의 탭·줄바꿈은 공백으로. (8) 작업 값의 날짜·시각·문자열 아닌 키는 표시를 붙여 JSON에 담아 그대로 되돌린다. (9) ID가 겹친 `tasks.yaml`은 `update_task`가 거부한다. (10) 이력 접두 검색은 `substr` 비교.
- 잠금(`kitlib.locked`): 경로별 `RLock`으로 같은 프로세스의 스레드를 직렬화하고, fork한 자식은 부모의 잠금을 물려받은 것으로 치지 않는다.
- 그 밖: `drive.py` 런타임 상태 목록과 판단 세션 커밋 안내에 `kit.db`·`-wal`·`-shm`. 세션 재사용은 `--effort`·`--worktree` 명시나 라우터의 effort 상향이 있으면 하지 않고, 이어 붙이다 dispatch가 만들어진 채 실패하면 새 워커를 띄우지 않고 실패로 둔다. 사전 시험에서 명령 실행 불가(rc 126·127)는 `[판단]`으로만 올리고, 충돌(rc 3)은 실적에 실패로 적지 않으며, 재시도 횟수는 검토 바로 뒤의 보완 하나를 뺀다. 첫 시도 effort 상한은 `retry`에 걸지 않고, 받는 effort 후보를 하한·상한 범위 안에서 먼저 고른다.
- 시험 299/299(이전 288 + 11): 파일 유실 시 멈춤과 export 복구 / 쓰기 실패 시 DB 되돌림 / 스레드 잠금 / 상대·절대 경로 / 줄바꿈 칸·접두 검색 / 통째 다시 쓰기 경로를 실제로 탐(42절 시험은 줄 단위 경로만 탔다)·날짜·숫자 키 보존 / 겹친 ID 거부·들여오는 사이의 수정·작업 파일 설정 전환 / `RUNTIME_STATE` / `--retry --effort` 새 워커 / rc 127은 실적·보완 없음 / 드문 effort 목록의 상한.
- 고치지 않고 남긴 것: 미리 보기(`--dry-run`)라도 파일을 들여와야 하는 때(파일이 바뀐 뒤 첫 실행)에는 `kit.db`와 함께 잠금 파일도 만든다(42절의 '잠금 파일은 여전히 없다'는 들여올 것이 없을 때만 맞다).
- 확인하지 못한 것: 실제 프로세스 강제 종료·전원 차단 뒤의 WAL 복구, 사람이 편집기로 저장하는 순간과 도구의 바꿔치기가 겹치는 경우(사람 쪽은 잠금을 잡지 않아 수 ms 창이 남는다), 덧붙이기 직후 해시를 재는 사이의 수정, 재사용 실패의 실제 Orca 부분 실패 응답 꼴(가짜 응답 없이 코드 경로만 고쳤다 — 시험 없음), 검토 지적 보완을 뺀 재시도 횟수 계산(시험 없음), 시간 제한(rc 124)으로 떨어진 사전 시험은 여전히 구현 실패로 적는다.

## 42. v0.18.0: 상태 저장소 SQLite (2026-11-30)
- 결정: 범위는 '작업 정의까지 전부', Git 처리는 'DB는 미추적, 텍스트 내보내기 커밋'. 그래서 `tasks.yaml`을 없애지 않았다 — 작업의 원본은 DB지만 내보내기이자 사람이 고치는 창구로 남는다(고치면 들여온다). 작업을 DB에만 두고 파일을 없애면 clone·이력·사람의 명세 작성 경로가 다 끊긴다.
- 시험 288/288(이전 283 + 5, 기존 1건은 판정 줄에 dispatch 칸이 붙어 패턴만 고침). 기존 시험 283건은 손대지 않고 통과했다: 시험들이 `tasks.yaml`·tsv를 직접 덧붙이고 직접 읽는데, 들여오기·내보내기가 그 둘을 매번 맞춘다는 뜻이다. 새 시험: DB 생성·gitignore·표별 일치 / 손으로 더한 작업 들여오기와 줄 단위 반영(주석·줄 끝 주석·따옴표 안 `hold:` 글자 보존) / 여러 줄 값 항목은 통째 다시 쓰기 / 6개 프로세스 동시 status 변경 / 행 번호 순서·같은 초 판정의 ID 연결·DB 삭제 뒤 재구성.
- DB로 옮긴 것: 작업, 투입(dispatch), 검토 판정(feedback, dispatch 칸 추가), 한도 전환 기록, 이력(events), `drive.json`·`advance.json`. 읽기·쓰기 경로는 `kitlib.all_tasks`·`log_event`, `routing.read_*`, `store.update_task`·`add_*`·`kv_*`.
- 옮기지 않은 것: 캐시·쿨다운류(`models_cache`·`quota_cache`·`jev_cache`·`cooldown`·`cli_update`·`sweep`·`quota_wait`·`quota_accounts`), `dispatch_accounts.tsv`, `issues.md`, 명세·증적 파일. 그리고 일부 읽기 도구는 아직 내보내기 파일을 직접 읽는다(`metrics.py`·`compare_ab.py`의 events.jsonl, `validate_dag.py`·`archive_tasks.py`의 tasks.yaml 본문). 파일이 DB와 맞춰져 있어 결과는 같지만 DB 질의로 바꾸지는 않았다.
- 알려 둘 동작: 미리 보기(`--dry-run`)도 읽으려면 DB를 만든다(v0.16.5의 '미리 보기는 아무것도 쓰지 않는다'에서 kit.db는 예외다. 잠금 파일·Git 객체는 여전히 없다). 보관된 작업(tasks.archive.yaml)의 칸을 도구로 바꾸면 DB에만 반영되고 다음 들여오기 때 보관 파일 값으로 돌아간다. 이벤트를 한 줄 더할 때마다 events.jsonl 전체 해시를 다시 잰다(파일이 수십 MB가 되면 느려질 수 있다 — 재지 않았다).
- 확인하지 못한 것: 실제 프로젝트(현장)의 큰 상태 파일로 들여오기, 네트워크 파일시스템 위의 SQLite(WAL), 여러 PC가 같은 저장소를 번갈아 돌릴 때의 들여오기 충돌(양쪽에서 텍스트 파일이 달라진 채 pull하면 Git 병합 결과를 그대로 들여온다).

## 41. v0.17.0: 검토 전에 시험 · 보완 세션 재사용 (2026-11-30)
- 계기: Orkestra(github.com/andyyaro/orkestra)와의 비교. 같은 기능인데 그쪽이 싸게 하는 세 가지(시험을 검토 앞에, 고치는 차수는 같은 세션에서, 무인 세션에 확인 창 금지 명시)를 옮겼다. 그리고 v0.16.3 A/B 실기동(10작업)의 결과: 품질 50/50 동률, 8작업 병렬 구간은 키트가 앞섬, 총 완료는 단독 세션이 2.3분 앞섬, 총토큰은 키트가 1.9배(워커 10개가 저장소를 매번 새로 읽는 고정비).
- 시험 283/283(이전 277 + 6): `gate.py --check` 실패 시 rc 1·통합 브랜치와 status 그대로·`pretest` 이벤트 / `advance.py` 실제 실행으로 '통과 보고 → 사전 시험 실패 → 검토 dispatch 없음 → 보완 명세에 실패 출력' / 보완 투입이 `worker-start --task … --terminal term_pt1`로 나가고 `--agent` 호출이 없음 / 고친 뒤 두 번째 보고에서 사전 시험 통과 → 검토 투입 / 재사용 조건 다섯 경우 / effort 상한과 접미사 매칭.
- 실제 Orca 확인(세션 재사용): 끝난 벤치 Run에서 `--keep-open` 워커에 낱말을 기억시키고 끝낸 뒤, 같은 터미널에 `worker-start --spec … --terminal <핸들>`로 새 작업을 넣었다. 새 dispatch ID로 시작됐고 `worker_done` 본문에 앞 대화의 낱말이 그대로 왔다. 워커 목록의 칸은 `terminal`·`terminalState`(retained·released).
- 재지 않은 것: 사전 시험과 세션 재사용이 토큰·시간을 실제로 얼마나 줄이는지(벤치는 재시도 0회로 끝나 두 경로가 돌지 않았다). `--keep-open` 없이 새 워크트리에서 끝난 워커의 터미널이 얼마 동안 남는지(Orca의 autoReleaseAt)는 확인하지 않았다 — 닫혔으면 새 워커로 뜬다. effort 상한은 벤치 한 번의 관찰(T-10 xhigh 6.3분)에 근거한 것이고 상한 뒤의 품질은 재지 않았다.
- 하지 않은 것: 벤치가 지적한 구독 쏠림(Claude 주간 2%인데 10건 모두 Codex). 진행 중 워커 수 벌점(구독당 −0.4)은 이미 있어서, 그 실행의 라우팅 근거(`launch.sh --explain` 출력)를 보기 전에는 가중치를 고치지 않았다.

## 40. v0.16.6: 구현 워커 effort 하한 기본값 medium (2026-11-30)
- 템플릿 `routing.min_effort.work`를 high → medium으로 바꿨다. 시험 277/277(설치 기본값 시험을 'medium이 적혀 있고 low·minimal로 내려가지 않는다'로 고침).
- 재지 않은 것: medium 하한에서의 품질. `benchmarks/ab_prove/RESULTS.md`와 DESIGN-NOTES 13.5~13.7의 수치는 하한 high 구성의 결과다.

## 39. v0.16.5: 남겨 둔 한계 정리 (2026-11-30)
- 36~38절의 '아직 남은 것'을 닫았다. 시험 277/277(이전 273 + 4): 미리 보기 네 가지를 돌린 뒤 잠금 파일 없음·`git count-objects` 불변 / 같은 요청 줄 한 번만 실행 / 옛 Git 경로(`KIT_OLD_MERGE_TREE=1`로 강제)와 새 경로가 같은 판정(같은 줄 충돌은 충돌, 같은 파일의 떨어진 줄은 깨끗함)·객체 미기록 / `createdAt` 변환 / 도는 검토 워커가 있으면 `--review` 보류·끝났으면 투입 / `launch.py --dry-run`의 워커 조회.
- 닫은 것: (36절) `launch.py --dry-run`의 진행 중 여부 미확인, Git 2.38 미만의 '충돌 예상' 과대 표시, 미리 보기의 잠금 파일·Git 객체 쓰기. (38절) 같은 조치를 두 번 적은 요청의 중복 실행, 시험 없던 `createdAt` 방어.
- 고치지 않기로 한 것 1: 워커 조회가 실패했을 때(live 여부 모름) 직전 같은 종류 시도를 실패로 어림하는 것. status가 running·review면 어림하지 않게 바꿔 봤더니 '실패한 워커를 다시 내는' 본래 경우(status running 그대로)가 깨졌다(기존 시험 2건). 재투입을 내는 시점에는 직전 시도가 죽었다고 보는 쪽이 맞아 되돌렸다. 미리 보기와 `models.py route`는 이제 조회하므로 남는 것은 Orca 조회 자체가 실패한 경우뿐이다.
- 고치지 않기로 한 것 2: `validate_dag`의 반례·모호함 경고는 낱말 기준이다. 의미 판정은 모델이 있어야 하고 검증기는 모델 없이 돌아야 하므로 구조상 한계로 둔다(경고이지 오류가 아니다).
- 실제 Orca 확인(`worker-stop`): 끝난 벤치 Run(LIG 벤치 B 마스터 Run, 살아 있는 워커 없음)에 `sleep 900`만 하는 시험 워커 하나를 띄우고, drive가 쓰는 함수 그대로(`drive.orca(["orchestration", "worker-stop", "--dispatch", <id>])` · `status.all_workers`) 돌렸다. 멈추기 전 `state: ready · liveness: live`(끝나지 않은 상태로 판정됨) → `worker-stop`이 `ok: true`, `state: stopped`, `processAction: closed_agent_terminal`, `ptyKilled: true` → 바로 다음 조회에서 `state: stopped · liveness: exited`(`SETTLED_WORKER_STATES`에 듦). 이미 멈춘 dispatch에 다시 보내도 `ok: true`(`alreadySettled: true`)라 다음 바퀴의 재시도가 안전하다. 확인하지 못한 것: `worker-stop`이 실패(`stop_unknown`)하는 실제 상황(가짜 Orca로만), drive.py 전체 루프 안에서의 시간 초과(키트가 설치된 벤치 저장소가 남아 있지 않아 함수 단위로 확인). 옛 Git 경로는 Git 2.53에서 강제 실행으로만 확인했고 실제 2.38 미만에서는 돌려 보지 않았다.

## 38. v0.16.4: 세 번째 검토(Gemini) 지적 수정 (2026-11-30)
- v0.16.1~v0.16.3을 Gemini가 따로 검토해 9건(P1 5 · P2 2 · P3 2)을 냈다. 코드에서 모두 확인했고 모두 고쳤다. 37절이 '저장 전 YAML 확인이 깨진 결과를 막는다'고 적은 것은 틀렸다: 여러 줄 흐름형 값에서 `unset_field`가 문법상 유효하지만 작업 ID가 바뀐 결과를 냈다.
- 시험 273/273(이전 267 + 6, 기존 3건 보강): `advance.py` 실제 실행 2건(같은 초의 뒤 투입은 줄 순서로 건너뜀, 관문 대상 아닌 작업은 gate.py 없이 `[판단]`) / 못 멈췄던 세션의 회복 알림·이벤트 / 관문 대상 판정과 `--ready` 후보 / 여러 줄 값 거부·ID 변조 거부·평문 `#` / 실패한 새 투입 요청의 status 복원(launch 호출 시점엔 ready, 실패 뒤 running) / 끝나지 못한 세션의 요청 보관과 안건 순서 / `launch.py` 두 작업 연속 실패가 각자 구간으로 남음 / 안건 복구가 다른 절의 더 긴 번호 목록을 무시하고 여러 줄 안건을 잇는다.
- 설계 선택: 끝나지 못한 판단 세션의 요청은 일부만 골라 실행하지 않고 전부 보류한다(어느 안건의 조치까지 적었는지 알 수 없다). 그 대가로 그 세션이 이미 정한 조치를 다음 세션이 다시 정해야 한다.
- 아직 남은 것: 36절의 네 항목과 37절의 `worker-stop` 실기동 미확인. `advance.py`의 숫자가 아닌 `createdAt` 방어는 시험 없이 넣었다. 한 판단 세션이 정상 종료하며 남긴 요청 안에서 같은 조치가 두 번 적힌 경우는 그대로 두 번 실행된다(`launch.py --review`·`--retry`에 status 가드가 없다).

## 37. v0.16.3: v0.16.1·v0.16.2 이중 검토 지적 수정 (2026-11-30)
- v0.16.1·v0.16.2 커밋을 Codex(gpt-6-astra, 읽기 전용)가 다시 검토해 15건을 냈다. 그중 3건은 0.16.2가 새로 만든 회귀였다(`models.py route`의 `os` import 누락, 관문 대상이 아닌 작업의 `merged` 거부, glob 문자 클래스). 15건을 모두 고쳤다.
- 시험 267/267(이전 259 + 8, 기존 시험 4건 보강): 시간 초과 세션을 멈추지 못하면 풀지 않음(새 세션·투입 없음, 마스터 보고 한 번) / `outcome: failed` 보고의 안건 복구 / 안건별 재시도(두 번 실패한 것만 포기, 마스터 전송 확인) / `handed` 없는 예전 상태의 안건을 명세에서 복구·불가 시 알림 / `models.py route` 실제 실행 / 관문 대상 판정 공유(`X-L0` merged 허용, `gate.py X-L0` 거부) / 같은 초의 검토·보완·판정 / YAML 수정 반례 / launch 인자(뒤 옵션·없는 ID) / status↔최신 시도 재조정 / 실제 자식 프로세스의 stdout·stderr 순서 / glob 문자 클래스 / 처리 표시 없는 옛 답장 / 관문 기록 커밋의 완료 시각.
- 앞 판 시험이 놓친 이유: `models.cmd_route`를 부르지 않았고(순수 함수만), 일괄 투입 원인은 이미 섞인 문자열로, 비교기는 실제와 다른 커밋 제목으로 시험했다. 이번에 실제 경로로 바꿨다.
- 설계 선택: status와 최신 시도가 어긋날 때 자동으로 고치는 것은 '검토를 투입했는데 `running`' 한 방향뿐이다. 반대(`review`인데 최신 시도가 구현)는 사람이 직접 옮겼을 수 있어 status는 두고 고아 판정만 최신 시도로 한다. 검토 판정은 dispatch ID에 묶여 있지 않아, 검토 투입과 같은 초의 판정은 이전 차수 것으로 본다.
- 아직 남은 것: 36절의 네 항목 그대로. 추가로, `worker-stop`이 실패하는 동안은 판단 세션이 끝날 때까지 전이·투입이 멈춘다(동시 쓰기보다 멈춤을 택했다). 흐름형 항목의 값이 여러 줄에 걸치면 `task_status.py`는 그 줄까지만 바꾼다(0.16.4에서 여러 줄 값은 거부하고 모든 호출 경로가 확인을 거치게 고쳤다 — 38절). 실제 Orca에서 `worker-stop`으로 판단 세션을 멈추는 경로는 가짜 Orca로만 확인했다.

## 36. v0.16.2: 이중 검토 나머지 지적 수정 (2026-11-30)
- 35절에 '남긴 것'으로 적은 항목을 고쳤다. 시험 259/259(이전 252 + 7): 범위 glob·블록 스칼라·비정상≠정상·일괄 투입 원인·계열 교집합(실제 `scope_flags` 호출) 단위 확인 / 요청 검증(gate 옵션·status merged·quota_switch 옵션 거부)과 여러 ID 검토 투입 status / 고아 감지 네 경우(승인 창 escalation 뒤, 살아 있는 예전 시도, 오류 중단 메일 제외, 살아 있는 최신 시도 제외) / 다중 관문 종료 코드 2 / 결과 있는 직전 시도를 실패로 어림하지 않음 / 0.16 전 상태에서 옛 status 메일 미재생 / 벤치 비교기 완료 시각.
- 아직 남은 것: `launch.py --dry-run`과 워커 조회 실패 때는 진행 중 여부를 몰라 직전 시도를 실패로 어림한다(실투입은 조회 성공 시 정상). `gate.py --plan`은 `git merge-tree`가 없는 Git(2.38 미만)에서 파일이 겹치는 쌍을 모두 '충돌 예상'으로 보인다. `--dry-run` 경로에도 잠금 파일 생성과 계획용 merge-tree의 Git 객체 쓰기는 남는다. `validate_dag`의 반례·모호함 경고는 낱말 기준이라 의미까지 보지는 않는다.
- 벤치마크 수치는 다시 재지 않았다. `benchmarks/ab_prove/RESULTS.md` 4절에 측정 한계를 적었다.

## 35. v0.16.1: v0.16.0 이중 검토 결함 수정 (2026-11-30)
- v0.16.0 커밋을 Claude와 Codex(gpt-6-astra, 읽기 전용)가 따로 검토했다. 이번 판은 그중 운영에 해로운 다섯 가지만 고쳤다.
- 시험 252/252(이전 244 + 8): 사유 없는 hold 거부·기존 보류 유지 / `gate --ready`가 검토 중·차단·보완 뒤·투입 기록 없음 작업을 제외하고 통과 기록이 있는 것만 병합 / 판단 세션 비정상 종료 시 안건 복구 → 두 번째 실패는 issues.md·마스터 / 메일 없는 succeeded는 정상 종료 / `judge.max_s` 시간 초과 해제 / 제한 안에서는 대기 / 추적 중이던 `state/drive*` 추적 해제(파일 유지·사용자 스테이징 보존·이후 커밋 제외).
- 고치지 않고 남긴 것(다음 판 후보): 다중 `--review` 투입 요청은 마지막 ID만 status 반영, `_reconcile`이 과거 escalation·살아 있는 이전 시도 때문에 최신 고아를 놓침, 0.16부터 안건이 되는 `status`·`reply` 메일의 처리 여부·시각 미확인(업그레이드 직후 옛 메일 재생), 다중 관문에서 없는 ID가 종료 코드 0으로 제외됨, 워커 실패 `fail` 기록이 '같은 계열 연속 차단 → hold' 판정을 끊음, `in_scope` glob이 경로 glob과 다름, 일괄 투입 실패 원인 오귀속, `gate`·`status` 요청 의미 검증 부족, `unset_field`의 블록 스칼라, `models.py route` 미리보기의 live 미확인.
- `benchmarks/ab_prove/`의 한계: `compare_ab.py`는 작업 ID가 처음 나온 커밋 시각을 완료 시각으로 잡아 병합·관문 시간이 빠지고, 사람이 돌린 `gate.py`도 자동 관문으로 센다. 숨은 50문항은 산출물만 채점한다. 따라서 `RESULTS.md`의 '관문 포함 시간'과 '무개입·자가 치유·선형 확장'은 이 도구들의 측정만으로는 뒷받침되지 않는다(재측정 전까지 참고값).

## 34. v0.16.0: 사전 충돌 정렬·정형 판단 액션·상태 재조정·반례 점검 및 10작업 실기동 A/B 검증 (2026-11-30)
- 스모크 244/244: (1) `gate.py --plan [--json]` 및 다중 작업 정렬 병합(비겹침 → 같은 파일 깨끗한 3방향 병합 → 충돌 작은 변경 우선), (2) `task_status.py --hold/--unhold` 및 `drive.py` 정형 `requests.jsonl`(`status`·`hold`·`unhold`·`issue`·`extra`·`gate` 원자 반영 및 잘못된 `status` 거부), (3) `drive.py` `_reconcile` 무응답 종료 고아 감지 및 내장 주기 점검(`watch_s`, 빈 변수 `rm` 확인 창 자동 거절), (4) `validate_dag.py`·`render_spec.py`의 `out_of_scope` 누락·모호한 약속·판정 작업 반례(`counterexamples`) 누락 경고 및 명세 렌더링, (5) 앞선 코드 검토 결함 수정 포함 전수 통과.
- 실제 Orca `1.4.277` 10작업 대칭 A/B 실기동(`benchmarks/ab_prove/`, EventLedger 10작업·숨은 채점 50문항):
  - **Run 1(장애 자가 치유 확인):** `T-04`(`grok`)가 `/tmp` 신뢰 확인 창에서 멈췄으나 나머지 병렬 작업은 계속 병합됐고, 판단 세션이 `grok` 쿨다운 + `requests.jsonl`(`status`·`launch`·`issue`·`gate`)로 `T-04`를 `codex-terra`에 재투입해 `10/10 merged`·숨은 채점 **50/50(100%)** 완주. 실기동에서 드러난 코디네이터 `send --type escalation` 거부(`_send_orca` 자동 강등), `_reconcile` 틱 내 `inbox` 도착 경합(재조회 + `succeeded` 1틱 유예), `drive.py` 일괄 `launch.sh` 호출을 즉시 수정.
  - **Run 2(대칭 산출물 무개입 대조):** Arm A(단독 `claude-opus-5-5 high`) **50/50** vs Arm B(`v0.16.0` 다중 구독 라우팅) **50/50**. Arm B는 **판단 세션 0회(조율 토큰 0) · 재시도 0회 · 자동 전이 10/10 · 공용 `plugins.py` 3방향 무충돌 병합(`T-05`+`T-08`)** 으로 완주했고, 호출당 최대 문맥 **`180.6k → 75.2k`(`2.40×` 감소)**, 8개 작업 완료 시점 **`10.43분 → 8.03분`(`1.30×` 단축, 5개 시점 `1.52×` 단축)**, 고갈 직전(94%)이던 Claude 주간 한도 **소모 0**(Codex 자동 분산)을 실측으로 입증(`benchmarks/ab_prove/RESULTS.md`).

## 33. v0.14.0: 메일함 대기 루프·판단 세션 (2026-11-29)
- 스모크 222(루프 6건 추가): --dry-run 투입 계획과 max_running, [판단] 줄+워커 질문을 판단 세션 하나에, 세션이 도는 동안 온 일은 쌓기, 세션 보고 수신 뒤 다음 세션, 할 일 없으면 상태 커밋만, advance가 판단 세션 보고를 건드리지 않음.
- 가짜 Orca로만 확인했다. 실제 Orca에서 `check --wait` 대기, 메인 체크아웃 판단 세션, 끝까지 한 묶음 완주는 미확인.

## 32. v0.13.0: 병합 관문 한 번에 (2026-11-29)
- 스모크 216(관문 8건 추가): --dry-run 계획·범위 밖 변경 경고, 시험 실패 시 통합 브랜치·status 그대로, 통과 시 [G] 병합 커밋과 관문 기록 커밋·status merged·체크아웃 그대로, 충돌 rc 3, 이미 포함된 브랜치, L1 거부, advance의 auto_gate 꺼짐/켬.
- 아직 현장·벤치에서 돌리지 않았다(원격 컨테이너 빌드·시험 명령으로는 미확인). 다음 벤치에서 확인한다.

## 31. v0.12.3: codex 세션 기록 위치 (2026-11-28)
- 실데이터(벤치 B): Orca 안 세션의 `CODEX_HOME=…/codex-accounts/6185…/home`이고 그 sessions는 비어 있었다. codex 워커 9개(gpt-6.1-terra·gpt-6.2-sol)의 기록은 `~/.codex/sessions/2026/11/28/`에 있었다(session_meta.cwd = 워커 워크트리). 고친 뒤 B 토큰 25.3M → 48.4M(claude 매니저·워커 + codex 워커). 시험 208/208(시험은 KIT_CODEX_SESSIONS로 고정해 영향 없음).
- 남은 것: antigravity(`~/.gemini/antigravity-cli/conversations/*.db`, protobuf)는 생성 횟수만 셀 수 있고 토큰은 못 읽는다.

## 30. v0.12.2: 예약 점검 안전장치 오판 (2026-11-28)
- 실제 Orca: 벤치 저장소에 설치한 예약 점검의 첫 실행 기록은 `skipped_precheck`(사전 확인 종료코드 1, `dispatchedAt` 없음)인데, 사전 확인 안에서 본 같은 실행은 `dispatching`이었다 → 안전장치가 그것을 '에이전트를 띄운 실행'으로 세어 예약을 껐다(`guard_status: dispatching`). 이 결함은 v0.9.1부터 있었다.
- 시험 208/208(이전 207 + 1): 가짜 Orca 실행 기록 `dispatching`(dispatchedAt 없음)으로는 끄지 않고, `completed`(dispatchedAt·terminalSessionId)이면 끈다.

## 29. v0.12.1: 효과 지표와 전이 실패 처리 (2026-11-28)
- 시험 207/207(이전 204 + 3): 가짜 Orca의 worker-start 실패 → advance가 status를 running 그대로 두고 `[판단]`에 `tools/launch.sh --review X-AD`를 적는다(검토 dispatch 없음). metrics: 'Merge req/X-AD(전이 시험) → int/api' 병합 커밋에서 처리 시간, 보완 1·검토 2·판정 major 2, advance [자동] 3·[판단] 4, X-SW 이어받기 7회, 표의 절 제목.
- 실데이터(LIG, 지난 60일, 작업 105개): 처리 시간 중앙값 0.8시간·p90 6.4시간(94개, 그중 52개는 병합 커밋이 없어 마지막 `[ID]` 커밋으로 어림, L1·게이트 3개 뺌), 겹침 배수 3.54(작업 기간 합 232시간 ÷ 열려 있던 66시간), 토큰 합계 6.7G·시험 관련 30%·병합 작업당 중앙값 19M. 처음 판은 병합 커밋 제목 `req/R-SWDS-SFR-009(보완…`과 `Merge L0-BOM12 …`를 놓쳐 76개가 비었고, 병합 시각을 모르는 작업을 '지금까지 열림'으로 세어 겹침 배수가 70이 나왔다 → 고쳤다.
- 한계: LIG는 예전 기록 꼴이라 보완을 새 ID(`S-03c`)·별도 검토 작업(`REV-*`)으로 냈다 → '보완 없이 병합 100%'는 측정 공백이지 품질이 아니다. 이어받기 기록(quota_switch.tsv)도 없었다. v0.12 이후 기록(retry·review 투입, events.jsonl)부터 재작업·자동 전이가 제대로 잡힌다.

## 28. v0.12.0: 정해진 전이 (2026-11-28)
- 시험 204/204(이전 197 + 7): 가짜 Orca 메일함의 worker_done(payload는 JSON 문자열, Orca 실제 꼴)으로 한 작업의 사슬을 끝까지 돌렸다 — `--dry-run`은 상태·투입 그대로, 구현 `결과: 통과` → status review·검토 투입(dispatch `X-AD-RV`)·이력(advance·dispatch 이벤트), 같은 메일 다시 처리 안 함, 검토 `판정: 차단 · H 1 · M 2 · 계열: 영역분리` → route_feedback에 major·계열, 검토 워커 워크트리의 보고서가 보완 명세(`X-AD.retry-r1.md`)에 들어감, status running, 보완 통과 → 2회차 검토(`X-AD-RV-r2`), 같은 계열 두 번째 차단 → 보완을 내지 않고 hold(YAML 유효) + `[판단] 범위 결정 필요`, 모르는 dispatch·형식 없는 보고는 `[판단]`. 한도 전환 기록에 이벤트를 더하다 낸 인자 충돌(kind 두 번)은 기존 한도 전환 시험 6개가 잡았다.
- 확인하지 못한 것: 실제 Orca worker_done 메일의 payload 키(`outcome`·`reportPath`)와 `createdAt` 이름. 없으면 본문 첫 줄과 기본 증적 경로로 동작하고, 시각을 모르면 나이 검사를 건너뛴다(기대 상태·뒤따른 투입 검사는 그대로).

## 27. v0.11.0: 시험 토큰과 긴 명령의 멈춤 (2026-11-26)
- 시험 197/197(이전 180 + 17). run_logged: 2초 제한에 걸린 `python3 -X faulthandler` 무한 반복 → rc 124, 로그에 `File "<string>", line 3 in spin` 스택, 요약에 `FAILED tests/test_a.py::test_x`, 셸의 '코어 덤프됨' 알림 없음, 남은 프로세스 없음. 정상 종료는 종료코드 그대로(3), 출력은 로그로만, 배경으로 남긴 자식 프로세스 정리, 실행 표시 파일 정리.
- 정지 점검: 워커 워크트리에서 도는 `bash -c 'sleep 60; :' fakepytest` → '긴 명령 … 시간 제한 없음 (pid N)'·`kill -ABRT N`, 예약 점검이 '멈춤 1'로 매니저 Run에 알림. 같은 명령을 run_logged로 띄우면 경보 없이 워커 줄에 '긴 명령 0분째(제한 1분)', run_logged를 TERM으로 끄면 묶음도 끝남. 확인 창 대기(가짜 Orca worker-show agentWait, 프롬프트 `rm -f "$EV/$f.raw.log"`) → 고쳐 쓸 꼴과 deny 명령(승인 ID), 예약 점검이 `orchestration deny --dispatch … --prompt apr_1 --reason …`을 한 번만 보낸다. 문맥: 가짜 Claude 세션 기록(호출 2, 마지막 401k) → 워커 줄 '문맥 401k·호출 2 (기준 넘음)', '문맥 큼', usage.py 표 행(호출당 301k, 시험 관련 67%). 검토 2회차 effort high → medium, `--effort`를 주면 그대로. 계정별 한도: 고른 계정은 지금 값, 다른 계정은 마지막 값과 나이, 이 세션 표시.
- 실데이터: usage.py — 이 키트 세션(호출 521, 호출당 339k, 시험 관련 26%), 실사용 저장소(LIG) 30일 — 매니저 세션 하나가 호출 4480·호출당 379k·1.7G, 구현 세션들 호출당 31만~56만·시험 관련 27~42%(현장 표와 같은 꼴). models.py quota 계정별 — claude 계정 2개 중 고른 계정만 값, codex는 고르지 않은 계정의 값을 세션 기록에서 채움(이 세션의 codex 계정이 Orca가 고른 계정과 달랐다: 현장 7번 제안과 같은 상황).
- 확인하지 못한 것: 실제 확인 창 escalation 메일의 승인 ID 키 이름(키 이름에 approval이 든 값을 찾는다)과 worker-show `observation.agentWait`의 실제 꼴. 현장에서 처음 걸릴 때 `status.py --json`의 human_wait를 보고 맞춘다. 승인 ID를 못 찾으면 자동 거절은 하지 않고 deny 명령만 보인다. '긴 명령' 프로세스 감시는 Linux만(/proc).

## 26. v0.10.1: 전체 시험 슬롯 (2026-11-25)
- 시험 180/180(이전 172 + 8): 슬롯 2개 중 1번 8초·2번 1초 점유 → 기다리는 쪽이 약 1초에 2번을 잡는다(예전 코드는 1번을 기다려 7초 넘게). 종료코드 보존. 다른 워크트리가 슬롯을 잡은 동안 가짜 Orca 워커의 워크트리에서 기다리면 정지 점검이 '슬롯 대기 … 1번째 · 사용 중 1/1'(`--stale-min 0`에서도 '커밋 없음' 아님)과 '슬롯 줄'을, 현황이 워커 줄 '슬롯 대기'와 '## 슬롯' 요약을 보이고, 슬롯이 비면 표시 파일이 지워져 사라진다. 제안값 표(16코어·64 GiB → 4, 4·8 → 1, 16·16 → 2, 상한 8), 설치한 kit.yaml에 제안값과 근거 주석.
- 실제 기계(24코어·30 GiB)의 제안값은 3. 시험 하나의 메모리를 모르므로 보수적으로 잡았고, 줄이 길 때 정지 점검이 이 값을 같이 보인다.
- 실행 격리 모듈(`run.sh` RUN_HEAVY)은 원래 모든 슬롯을 돌며 기다린다. 원격일 수 있어 표시 파일은 넣지 않았다.

## 25. v0.10.0: 워크트리 정리 (2026-11-25)
- 시험 172/172(이전 165 + 7): 실제 git 워크트리 8개와 가짜 Orca로 판정 — merged·깨끗함 → 정리, 검토 보고서가 main에 → 정리, 진행 중 디스패치·고정·최근 활동 → 남겨 둠, merged인데 커밋하지 않은 변경·머지 안 된 커밋 → 확인 필요, 주인 없음(main에 있음) → 확인 필요(`--orphans`). 미리 보기는 지우지 않고, `--apply`는 정리만(끝난 워커 터미널 해제 → `worktree rm --delete-branch`, sweep.log 기록), `--orphans`는 주인 없는 것까지. 정지 점검 줄, launch 자동 정리 주기·끄기.
- 실데이터 미리 보기(지우지 않음): kit.yaml이 없는 실사용 저장소(메인 master)의 워커 워크트리 59개 → 정리 13, 확인 필요 36(주인 없음이지만 master에 다 있음 20 — `--orphans`로 정리 가능, 주인 없음 + master에 없는 커밋 15, merged인데 변경 남음 1), 남겨 둠 10. 처음엔 메인을 'main'으로만 찾아 거의 전부 '확인 필요'였다 → 설정이 없거나 그 브랜치가 없으면 메인 워크트리의 현재 브랜치를 쓴다.

## 49. v0.19.1: 명세·증적 양식 보강 (2026-12-01)
- 계기: 같은 문제(작업 분해 → 작업별 새 세션 → 검토)를 지시문으로 푸는 obra/superpowers(`22f0b46`)의 구현자·검토자 지시문, 계획·워크트리·검증 스킬을 우리 템플릿과 대조했다. 완료 전 검증, 보고 불신, 해당 시험만 돌리기, 막히면 묻기, 재투입 때 모델 올리기는 이미 도구나 명세에 있었고, 빠진 것은 아래 다섯이었다.
- 변경(템플릿 문구만, 도구 동작 그대로): `worker-spec.md` — 완료 판정 항목별 대조 표 요구, 하위 에이전트로 구현 분할·자체 검토 금지(찾기·읽기는 허용), 명세에 없는 기능 금지. `review-spec.md` — 명세 대조(항목별 충족/미충족/확인 불가 + 추가 구현, 실행 반례 없으면 M이라 차단 기준은 그대로), 구현 보고의 해명으로 심각도를 낮추지 않음, 하위 에이전트로 검토 분할 금지. `evidence.md` — 2절에 '완료 판정 대조' 표. F-00a 완료 판정 — 작업 초안마다 고칠 경로·주고받는 것의 이름과 형식·확인 명령.
- 가져오지 않은 것: 워커가 시작할 때 전체 시험으로 기준선 확인(워커마다 전체 시험 한 번이 는다 — 실패했을 때만 확인하는 쪽을 v0.20.0에서), 단계마다 실패 시험 먼저(TDD) 강제, 2~5분 단위 계획(우리 단위는 작업 하나 = 세션 하나).
- 시험 318/318(이전 317 + 1): 렌더링한 구현·검토 명세와 증적 양식에 새 문구가 들어가고 치환 안 된 자리표시가 없다.
- 확인하지 못한 것: 실제 워커·검토 세션이 이 문구를 따르는지는 돌려 보지 않았다(문구가 명세에 실리는 것만 확인). '추가 구현' 지적이 검토 M 수를 얼마나 늘리는지, 대조 표가 보고서 길이를 얼마나 늘리는지도 재지 않았다.

## 50. v0.20.0: 사전 시험의 기준선 확인 (2026-12-01)
- 계기: superpowers의 워크트리 스킬은 작업 전에 시험 기준선이 깨끗한지 먼저 본다("깨진 기준선은 뒤의 모든 실패를 모호하게 만든다"). 우리 사전 시험은 합친 상태만 돌려서, 통합 브랜치가 이미 깨져 있어도 실패를 구현 탓으로 실적에 적고 보완을 `pretest_max_retries`까지 냈다. 병합은 관문을 거치므로 드문 경우지만(관문을 거치지 않은 직접 커밋, 환경이 바뀌어 깨진 시험), 생기면 그 통합 브랜치 위의 워커 전부가 헛보완을 돈다.
- 변경: `gate.py` `baseline_fails` — 사전 시험(`--check`)에서 단계가 떨어지면(124·126·127 제외) 관문 워크트리를 통합 브랜치 끝으로 되돌려 build부터 그 단계까지 돌린다. 같은 단계가 떨어지면 종료 코드 5. 결과(통과도)는 `<공용 git>/orca-kit/gate/baseline.json`에 (커밋, 명령 해시)로 30건까지 남긴다. `advance.py`는 rc 5를 `[판단]`으로 올리고 실적·보완·검토를 내지 않는다. 워커가 시작할 때마다 기준선을 돌리는 방식(superpowers)은 워커마다 전체 시험이 한 번 늘어 쓰지 않았다.
- 시험 321/321(이전 318 + 3): 통합 브랜치 단독으로도 떨어지는 명령 → rc 5·통합 브랜치 그대로·두 번째 호출은 기준 확인을 다시 돌리지 않음(명령 실행 횟수 2 → 3) / `advance.py`가 실적·투입 줄 수를 늘리지 않고 판단으로 올림 / `baseline_check: false`면 rc 1 그대로·합친 상태가 통과하면 rc 0. 통합 브랜치는 통과하고 합친 상태만 떨어지는 경우(rc 1 → 보완)는 기존 시험이 그대로 통과한다.
- 확인하지 못한 것: 실제 프로젝트의 빌드·시험으로는 돌려 보지 않았다(가짜 명령으로만). 불안정한(가끔 떨어지는) 시험은 구분하지 못한다 — 합친 상태에서만 우연히 떨어지면 전처럼 구현 실패가 되고, 통합 브랜치에서 우연히 떨어지면 그 커밋은 '깨짐'으로 남는다(`baseline.json`을 지우면 다시 잰다). 통합 브랜치가 다른 단계에서 떨어지는 경우(예: 합친 상태는 test, 기준은 build)는 rc 1로 둔다. 병합 관문(반영하는 쪽)에는 넣지 않았다.

## 51. v0.20.1: v0.19.0~v0.20.0 검토 반영 (2026-12-01)
- 계기: `bd987f4..3dcb830`(v0.19.0·v0.19.1·v0.20.0)을 Codex `gpt-6.2-astra`가 쓰기 권한으로 검토했다. 지적마다 실행으로 재현하고, 재현된 18건(H 7 · M 8 · L 3)을 건당 커밋 하나로 고쳤다(`[KIT-56]` 18개). 설정하지 않은 프로젝트의 라우팅(이전 판과 16건 비교), 고정·쿨다운 우선순위, rc 5를 읽는 다른 호출자(`drive.py`, `advance.run_gate`), 템플릿 변경에서는 결함이 나오지 않았다.
- H: 연결된 워크트리마다 관문 잠금이 따로라 `baseline.json` 기록이 유실됨 / 합친 상태가 만든 무시되는 파일이 남아 멀쩡한 기준이 떨어짐(헛 rc 5) / 같은 명령이 build·test 자리를 옮기면 앞 결과를 재사용 / `setup.py` 동시 실행에서 값 유실·파일 권한이 넓어짐 / `--config`로 읽고 기본 파일에 씀 / `kit.py setup --target A --repo B`가 A의 도구로 B를 고침 / 따옴표 붙은 키를 못 찾아 같은 키를 하나 더 붙임.
- M·L: 날짜 꼴 키가 YAML 날짜로 적힘 / 두 파일 중 뒤쪽이 거절돼도 앞쪽은 이미 씀 / 저장된 기준 실패가 덮어쓰인 로그를 가리킴 / rc 5 뒤에 권한 `advance.py --message`가 오래된 메일을 건너뜀 / effort가 모델 ID에 들어가는 판단 모델의 ID 불일치 / `plan` 부분 문자열(airplane, planet) / `--json`에 사람용 줄이 섞임 / 같은 명령 안의 뒤 지정이 무시됨 / CRLF가 LF로 바뀜 / `--dry-run`이 `models_cache.json`을 만듦 / `models.yaml` 없는 프로젝트에서 objective 지정이 Traceback.
- 검토 수정에서 다시 고친 것: 기준 확인 전후로 관문 워크트리를 `git clean -fdx`하던 것(무시되는 빌드 산출물·설치된 의존성까지 사전 시험마다 지워 증분 빌드를 잃는다)을 버리고, 기준 확인만 따로 둔 워크트리(`.base`)에서 돌리게 했다. 기준 결과 키에 환경 변수 전체가 들어가 있던 것(세션마다 값이 달라 저장 결과가 거의 맞지 않는다)을 (커밋, 단계 이름·명령, 시간 제한)으로 줄였다. 시험 이름·주석은 한글로 맞췄다.
- 시험 341/341(이전 321 + 20). Codex 쪽 실행은 337 통과·4 실패였는데, 넷 모두 샌드박스가 로컬 HTTP 소켓을 막아 생긴 것(bench --aa, JEV 3건)이고 여기서는 통과한다.
- 확인하지 못한 것: `.base` 워크트리에서 의존성 설치가 빌드 명령 밖에서 이뤄지는 프로젝트(관문 워크트리에 손으로 설치해 둔 경우)는 기준 빌드가 다른 이유로 떨어질 수 있다 — 같은 단계(build)에서 떨어지면 rc 5로 읽힌다. 실제 프로젝트 빌드로는 돌려 보지 않았다. `setup.py` 편집기는 다시 쓰였고(YAML 원본 위치 기반), 새 시험 12건과 기존 8건이 통과하지만 현장 설정 파일로는 돌려 보지 않았다.

## 52. v0.21.0: 공고 모의 실행에서 자동화를 멈추게 한 결함 (2026-12-05)
- 계기: 마감된 공공 공고 한 건을 v0.20.1 그대로 써서 '공고 → 데모'로 돌렸다(2026-12-03 ~ 12-05, 작업 69건·투입 276회·검토 121건). 키트는 고치지 않고 막힌 지점을 기록만 했다(그 프로젝트의 운영이슈 I-01~I-29). 여기서는 그중 매니저가 손으로 대신해야 했던 것을 고친다.
- 변경(운영이슈 번호): I-05 관문 워크트리를 `.git` 밖으로(`kitlib.gate_root`) / I-11 보류 중인 작업에 보완이 자동으로 나감(`advance.py` `held_reason`, `launch.py --retry`) / I-02 투입 실패 원인 유실(`advance.launch_why`) / I-06 빌드 스크립트가 없는 단계에서 사전 시험이 검토를 막음 / I-01 라우팅이 고른 모델에 받지 않는 effort(`launch.py` effort 맞춤·거절 시 재시도, 카탈로그 `claude-haiku`) / I-13·I-14 체계 작업이 main 브랜치로 잡혀 워커가 못 쓰고 advance가 '병합 없이 닫기'를 권함(`is_gate_target`, `S-01` → `sys/S-01`) / I-23 화면 문구로만 보이는 한도를 `quota_switch`가 못 봄(`turn_stops`의 `quota_screen`, 구독 쿨다운) / I-18 끝난 작업의 오류 중단을 계속 알림 / 설치 직후 매니저 기동 실패(`kit.py` `orca repo add`).
- 실제 재현: 그 프로젝트(React·vitest)의 같은 커밋을 옛 자리(`.git/orca-kit/gate/…`)와 새 자리에 워크트리로 두고 `npx vitest run`을 돌렸다. 옛 자리는 `Cannot find module '/@vite/env'`(ERR_MODULE_NOT_FOUND)로 실패, 새 자리는 9파일 151건 통과.
- 시험 348/348(이전 341 + 7): 관문 워크트리 자리(`.git` 밖·환경 변수·설정) · 체계 작업 관문 대상 판정 / 투입 실패 원인 고르기·화면 문구 한도·끝난 작업 제외·남은 시간 읽기 / 보류 중 `--retry` 거절 / 받지 않는 effort 빼기 / 등록되지 않은 저장소에서 매니저 기동 / (기존 시험 고침) rc 127이면 `[참고]` 뒤 검토 투입. 새 시험이 구현 결함 하나를 잡았다: 원인 줄 고르기가 Orca의 오류 줄이 아니라 launch의 안내 줄('…failedStage를 확인하라')을 골랐다.
- Codex 검토(코드 변경만, 읽기 전용) 지적 8건(H 1 · M 6 · L 1)을 모두 반영했다. H: 체계 작업 관문이 main 체크아웃의 미커밋 변경(도구가 쓰는 tasks.yaml·실적 기록) 때문에 항상 rc 4로 막힌다 → 관문이 바꾼 파일과 겹칠 때만 막는다(종단 시험 추가). M: 검토 독립성이 model 단위면 한도가 찬 구독 제외가 지워짐 / 사전 시험 도중 걸린 보류를 놓침 / `efforts: null`에서 예외 / `KIT_GATE_ROOT`를 여러 저장소가 같이 쓰면 워크트리가 섞임(지정 루트 아래에도 저장소별 폴더) / 옛 자리에서 잰 기준 실패 결과를 새 자리에서 재사용(키에 자리 포함) / 시험 출력 속 'rate limit'을 한도로 분류(CLI 안내 문장만 받고 나머지는 오류 중단으로). L: 예약 알림 문구.
- 고치지 않은 것: I-08·I-24(끝난 디스패치에 보내면 Orca가 새 작업을 연다 — Orca 동작), I-12(Orca 호출 시간 초과), I-07(특정 모델의 부분 완료 반복 — 실적 점수가 반영한다), I-03(codex 자체 갱신 실패).
- 확인하지 못한 것: 고친 `gate.py`로 실제 병합을 끝까지 돌려 보지는 않았다(그 프로젝트는 작업이 모두 병합돼 대상이 없다 — 워크트리 자리와 vitest만 확인). 화면 문구 한도의 전환(worker-stop → 보존 → 이어받기)은 단위 판정까지만 시험했고 실제 워커로는 돌리지 않았다. `claude-haiku`가 effort를 전혀 받지 않는지, 일부 단계만 받지 않는지는 모른다(확인한 것은 `high` 거절 한 건) — 그래서 비웠고, 카탈로그가 틀려도 거절 시 effort 없이 다시 띄운다.

## 53. v0.22.0: 독립 채점 단계 (2026-12-05)
- 계기: 52장의 모의 실행에서 자체 충족표(충족 21 · 모의 3 · 부분 0)와, 충족표·증적 없이 공고와 저장소만 받은 Codex의 채점(충족 5 · 모의 충족 11 · 부분 8)이 크게 어긋났다. 원인(그 프로젝트 운영이슈 I-21): 검토·전수 대조가 본 것은 우리가 좁혀 쓴 보장 문구였고, 원 요구 문장에서 출발해 결과물을 밖에서 켜 보는 단계가 없었다. 수정 뒤 재채점은 자체 11·11·2 ↔ 채점 10·11·3으로 24행 중 19행이 같았다. 그때 마스터가 손으로 한 절차(가린 사본 → 다른 구독에 채점 지시 → 표 대조)를 도구로 옮겼다.
- 변경: `tools/grade.py`(launch·prepare·compare·status), `templates/sessions/grade-spec.md`·`procedures/grade.md`, `kit.yaml grade:`, `advance.py`가 채점 워커의 보고를 '독립 채점 보고 → grade.py compare'로 알린다. `worker-spec.md`·`review-spec.md`·`MANAGER.md`에 원 요구 대조·보장을 좁힐 때의 기록 규칙.
- 설계에서 고른 것: 가린 사본은 따로 둔 저장소가 아니라 같은 저장소의 부모 없는 커밋 브랜치다(Orca 워커는 등록된 저장소의 워크트리에서만 뜨고, 저장소 등록은 지울 수 없어 채점마다 등록하면 목록에 쌓인다). 그래서 채점자가 git으로 다른 브랜치를 읽는 것을 기술적으로 막지는 못한다 — 명세로 금하고 보고서의 실행 명령으로 확인한다. 채점 구독은 '구현에 쓰지 않은 구독 중 한도 여유가 있는 것'(사용자 결정).
- Codex 검토(코드만, 읽기 전용) 지적 12건(H 4 · M 6 · L 2) 가운데 11건을 반영했다. H: 원 요구 문서가 가린 폴더 안에 있으면 사본에서 사라진다(파일 단위로 가리고 요구 문서는 남기며, 만든 트리에서 다시 확인) / 근거 칸의 '충족하지 못함'을 충족으로 읽어 과대 행이 통과한다(판정 열을 머리글로 정하고 낱말·기호가 정확히 같을 때만) / `SFR 001`·`1.2.3`·한글 번호가 조용히 빠진다(번호 꼴을 가리지 않고 `grade.ids`를 기준으로) / 채점 보고서가 대상 번호를 빠뜨려도 통과한다(`[채점 없음]`·`[자체 없음]`으로 실패). M: 경로 무늬가 `/`를 넘음 / `--agent`가 `--allow-used` 검사를 우회 / dispatch가 만들어진 채 실패하면 기록이 없음 / 작업 Run 없이 투입 / 보고서 브랜치를 `--contains`로만 찾음(그 회차 워크트리의 브랜치, 지난 `GRADE.md`는 사본에서 뺌) / 앞 회차의 보고를 채점 보고로 못 알아봄(회차별 기록). 반영하지 않은 것(L): `launch --dry-run`이 모델·한도 캐시 파일을 쓴다 — 라우팅 도구 공통 동작이라 여기서만 끄지 않았다.
- 시험 356/356(이전 348 + 8): 가린 사본(부모 없는 커밋 하나 · 가린 폴더 안의 요구 문서는 남음 · 무늬는 구간 단위 · 지난 채점 보고서 제외) / 작업 트리·HEAD·staged 변경 그대로 / 채점 구독 고르기·경로 무늬·표 읽기 단위 / 구현에 쓴 구독은 자동·`--agent` 모두 `--allow-used`가 있어야 / Orca 대역으로 실제 투입(명세 표준 입력, 회차·dispatch 기록, dispatch가 만들어진 채 실패) / 그 회차 워커 브랜치의 보고서를 찾아 대조·과대 행 종료코드 1 / 과대 행을 내리면 통과·대상 번호를 빠뜨린 보고서는 실패 / 회차별 기록.
- 실제 자료로 미리 돌려 본 것: 모의 저장소에 `launch --dry-run` — 가린 경로 10개(충족표·추적표·분류표·증적·검토 기록·`orchestration/`·세션 지시문)가 잡혔고, 그 저장소는 네 구독을 모두 구현에 써서 '독립 구독 없음'으로 멈췄다. 모의 실행에서 채점에 쓴 Codex도 구현 투입이 21회였다 — 그때의 채점은 이 도구 기준으로는 '독립성 약함'이다.
- 확인하지 못한 것: 실제 Orca로 채점 워커를 띄워 끝까지 돌려 보지 않았다(Orca 대역과 dry-run까지). Orca가 새 워크트리의 폴더 이름을 `--name` 그대로 주는지에 보고서 찾기가 기대고 있다(다르면 `--report <파일>`로 지정한다). 채점자가 판정 표를 정한 꼴로 쓰지 않으면 `compare`가 표 문제로 실패한다. 자체 충족표의 판정 열은 머리글에 '판정'이 든 열이다 — 다른 이름이면 `grade.table_column`이나 `--own-column`으로 알려야 한다.

## 54. v0.23.0: 문맥 절감 (2026-12-05)
- 계기: 52장의 모의 실행에서 Claude 세션만 캐시 읽기 약 10억 7천만 토큰·출력 약 680만 토큰을 썼다(출력이 1% 미만). 사용자가 다른 프로젝트에서 "시작할 때 깔리는 토큰이 너무 많다"고 알렸다.
- 잰 것(그 프로젝트의 세션 기록): 작업 세션의 첫 호출 문맥 5만 7천~7만 토큰, 그중 키트 명세는 5~6천(검토 세션 하나의 첫 사용자 글 14.7KB). 나머지는 에이전트 자체와 프로필(스킬 목록·MCP 안내문·플러그인)이다 — 키트 코드로는 못 줄인다. 매니저 세션은 호출 1,680회에 합계 3억 9천만(호출당 평균 23만), 그중 깔린 문맥 × 호출 수는 28%이고 나머지는 세션이 오래 살며 불어난 문맥이다. `tasks.yaml`은 69건 112KB(전부 merged).
- 변경과 효과: (1) merged 작업 자동 보관 — 그 저장소에 미리 돌려 보니 112KB → 6KB. 보관 도구는 전부터 있었지만 손으로 돌려야 해서 매니저가 한 번도 돌리지 않았다. (2) 매니저 문맥 알림 — 가장 큰 몫인데 지금까지는 워커의 문맥만 봤다. (3) 보완 지시의 보고서 줄이기 — 실제 보고서 38건 476KB → 378KB(21%). 지적 본문이 대부분이라 더 줄이지 않았다. 보완 49회 기준 전체 사용량에 주는 영향은 작다(0.1% 안쪽으로 어림). (4) `usage.py --baseline` — 프로필을 줄였을 때 효과를 재는 도구.
- 하지 않은 것: 보완을 앞 세션에 이어 붙일 때 원 명세를 다시 보내지 않는 것(보완당 약 4천 토큰). Orca 작업을 만든 뒤에 이어 붙일지가 정해져서 순서를 바꿔야 하고, 이어 붙이기가 실패하면 새 워커에 짧은 명세만 가게 된다 — 얻는 것에 비해 위험이 커서 미뤘다.
- Codex 검토(코드만, 읽기 전용) 지적 12건(H 2 · M 9 · L 1)을 반영했다. H: 자동 보관이 읽은 뒤의 변경(다른 launch의 status 갱신, 매니저의 작업 추가)을 덮어쓴다(`archive_tasks.py`가 상태 잠금 안에서 돌고, 쓰기 직전에 파일이 바뀌었으면 그만둔다) / 이번에 투입하려는 작업까지 보관해 status 갱신이 `tasks.yaml`에 닿지 않는다(투입 대상은 `--keep`). M: 전부 옮기면 `tasks:`가 비어 다음 검증이 막힘(`tasks: []`) / 보관 파일만 쓰이고 `tasks.yaml` 쓰기가 실패하면 같은 ID가 둘(보관 파일 되돌림, launch는 보관 뒤 다시 검증하고 어긋나면 투입하지 않음) / 보고서 줄이기가 모르는 판정('일부'·'FAIL')을 충족으로 보고 지움(판정이 명시적으로 충족인 줄만 뺀다) · 머리글에 낱말이 섞인 지적 절을 지움(이름이 그대로인 절만) · 코드 블록 안의 `## `를 절 경계로 봄 · 표 밖 설명을 지움 / 깔린 문맥이 조회 기간의 첫 호출로 잡힘 · 합계 0에서 나눗셈 / 보관 시험이 launch 실패에도 통과. L: 끝난 옛 세션 기록을 매번 읽음(한 시간 안에 움직인 파일만).
- 시험 361/361(이전 356 + 5): 보고서 줄이기(판정·지적·재현은 그대로, 대조 표는 명시적으로 충족인 줄만, 모르는 절·읽지 못한 줄·코드 블록·표 밖 설명은 남김, 전문 위치)·매니저 문맥 알림 문구 / dry-run·`KIT_NO_SWEEP`은 보관하지 않음 / 기준만큼 쌓이면 보관하고 보관된 작업을 선행으로 둔 작업이 실제로 투입돼 running / `--keep`·전부 옮긴 뒤 빈 목록 / 깔린 문맥(조회 기간으로 앞이 잘려도 세션의 첫 호출).
- 확인하지 못한 것: 매니저 문맥 알림은 저장소 루트의 가장 최근 세션을 본다 — 마스터 세션이 같은 폴더에서 돌면 그 세션이 잡힌다(가르지 못한다). 알림이 나온 뒤 새 매니저로 넘기는 절차를 실제로 돌려 보지는 않았다. 프로필에서 플러그인·MCP를 끄면 얼마가 줄어드는지는 재지 않았다(세션당 3만 토큰 안팎으로 어림).

## 55. v0.23.1: macOS 현장 결함 넷 (2026-12-05)
- 계기: macOS 프로젝트를 v0.3.0에서 v0.20.1로 올렸더니 drive.py가 돌지 못했다. 환경: `/bin/bash` 3.2.57, 로캘 UTF-8(ko_KR), `/usr/bin/python3` 3.9.6, Homebrew python 3.14(PyYAML 없음), flock 없음(그 뒤 Homebrew flock 0.4.0 설치).
- 재현(고치기 전 파일): `LC_ALL=ko_KR.UTF-8 /bin/bash run_logged.sh 2 <로그> -- sleep 7.1` → rc 1, `sleep`이 살아 있음(`$pid에`가 변수 `pid에`로 읽혀 set -u). 고친 뒤 rc 124와 요약, 남은 프로세스 없음. `slot.sh`는 슬롯이 다 찼을 때 `n<깨진 바이트>: unbound variable`로 죽었다. 고친 뒤 기다렸다 슬롯 1/1을 잡는다. `drive.py`는 3.9에서 853행 SyntaxError(f-string 식 안 역슬래시). 실제 Orca에서 `orca worktree list --repo path:<연결된 워크트리>` → `repo_not_found`, `path:<메인 체크아웃>` → ok.
- 원인을 찾다 드러난 것: 실제 Orca `inbox --full` 메일은 `created_at`(ISO 문자열)·`read`(0·1)이고 `createdAt`·`handled`가 없다(짧은 보기는 `handled`만, 시각 없음). 메일 300통에서 `handled` ↔ `read`가 모두 일치했다. 도구는 `createdAt`만 읽어 시각이 늘 0이었고, 그래서 advance의 `flow.max_age_hours`와 drive의 `msg_since`가 한 번도 걸리지 않았다(지난 worker_done 282건이 안건이 된 직접 원인).
- 변경: 셸 9곳을 `${이름}`으로(`run_logged.sh` 1·`slot.sh` 1·`sync_main.sh` 5·`cleanup_worker.sh` 2). `drive.py` f-string 정리, `kitlib.MIN_PYTHON = (3, 9)`. `kitlib.orca_repo_selector`(kit.yaml `orca.repo`·`KIT_REPO` → `path:<git-common-dir의 부모>`)를 `worktree_sweep`·`status`가 쓴다. 자기 워크트리·메인 체크아웃은 정리 판정에서 뺀다. `main_repo_root`가 `--path-format`(git 2.31+) 없이 돈다. `kitlib.msg_epoch`가 `created_at`·ISO(Z·시간대·9자리 소수 초)를, `msg_handled`가 `read`를 읽는다. drive 첫 실행은 시작점을 지금으로(`since_all`), `[시작점]` 줄, `--replay`. advance `--since`(건너뛰되 처리했다고 적지 않는다). status '슬롯 제한 꺼짐'(예약 점검을 깨우지는 않는다). install.sh가 Python 판·PyYAML·flock을 알린다.
- 새 점검 `tests/compat.py`: 셸 `$이름`+비ASCII, bash 4 기능, `/bin/bash -n`, 3.9 인터프리터로 모든 .py 컴파일, 비ASCII가 든 1000바이트 넘는 .py 줄. 고치기 전 파일에 돌리면 `run_logged.sh:40`·`drive.py:853`·smoke의 `${x^^}`를 잡는다. 3.9의 긴 줄 결함은 이번에 따로 찾았다: 3.9는 스크립트 파일을 직접 실행할 때 한 줄에 한글이 약 1 KiB를 넘으면 'Non-UTF-8 code'로 거절한다(`compile()`·import로는 재현되지 않는다). 지금 키트 파일에는 그런 줄이 없다.
- 시험: smoke가 macOS에서 처음으로 돈다. 고치기 전에는 `cp --parents`(GNU 전용)에서 키트 사본이 비어 통과 41 · 실패 296이었다. `sedi`·`ago` 도우미, `tar`로 사본, `${x^^}` → `tr`, BSD `wc` 공백을 고쳤다. 결과: 이 Mac(bash 3.2 · python 3.9.6 · flock 0.4.0)에서 369/369(v0.23.0의 361 + 새 12, Linux /proc 전용 4건은 macOS에서 돌지 않는다 — Linux에서는 373). 새 시험: compat(실제 트리 · 음성 픽스처 2) · UTF-8 로캘의 `/bin/bash`로 run_logged 시간 제한 · slot.sh 대기 · flock 없을 때의 정지 점검 줄 · 연결된 워크트리의 sweep(메인 체크아웃 경로로 묻고 상태는 그 워크트리에) · `orca.repo` id · drive 첫 실행 dry-run/실행/--replay(Orca `--full` 실제 꼴의 메일) · advance `--since`와 ISO 나이 검사 · msg_epoch·msg_handled 단위. 기존 drive 시험 하나는 방금 온 메일을 묶는 것을 보므로 `--replay`로 돌린다.
- v0.22.0 위에 합치기(처음에는 v0.20.1 위의 v0.20.2로 만들었다. 그사이 main이 v0.21.0·v0.22.0으로, 다시 v0.23.0으로 나아가 v0.22.1을 거쳐 v0.23.1로 옮겼다): 겹친 코드는 `status.py`의 새 한도 화면 판정 한 줄이 `handled`를 직접 읽던 것뿐이라 `kitlib.msg_handled`로 바꿨다. `msg_epoch`·drive 시작점과 겹치는 새 코드는 없다(v0.21.0·v0.22.0은 메일 시각을 읽지 않는다). 그쪽 새 시험을 macOS에서 돌리니 7건이 떨어졌다: 인자 없는 `sed -i` 3곳(뒤따르는 advance·launch 시험 넷과 grade compare가 함께 떨어짐), BSD `wc` 앞 공백을 문자열로 비교한 2곳. 고치고 `tests/compat.py`가 GNU 전용 옵션(인자 없는 `sed -i`, `date -d`, `cp --parents`, `readlink -f`, `stat -c`)을 찾게 했다(음성 픽스처 한 줄 추가). 그러다 걸린 `examples/demo-project/make_demo.sh`의 `sed -i`도 고쳤다.
- v0.23.0 위에 다시 합치기: 겹친 코드 없음(v0.23.0의 보고서 줄이기·매니저 문맥 알림·자동 보관은 메일 시각·처리 표시·drive 상태를 읽지 않는다). compat의 `/bin/bash -n`이 v0.23.0 단위 시험을 잡았다: `$( )` 안 heredoc 본문의 백틱(```` ``` ```` 펜스)을 bash 3.2가 짝 맞추려다 smoke.sh 전체가 문법 오류가 된다. 본문을 파일로 쓰고 따로 돌리게 고쳤다.
- 확인하지 못한 것: Linux에서 smoke를 다시 돌리지 않았다(이 기계에 Linux·docker 없음). GNU sed 쪽 `sedi`는 원래 `sed -i` 그대로라 동작은 같을 것으로 본다. 현장 프로젝트에서 drive를 다시 돌려 보지 않았다. drive가 판단 세션을 띄울 때 쓰는 `--worktree path:<도는 워크트리>`와 quota_watch 예약의 `--workspace path:<…>`는 Orca가 그 워크트리를 알 때만 된다(Orca가 만든 워크트리면 된다는 것만 확인). 연결된 dev 워크트리를 Orca 밖에서 만들었다면 같은 repo_not_found가 날 수 있다.

## 56. v0.24.0: 3차 실사용 프로젝트 피드백 (2026-12-12)
- 계기: v0.20.1로 3주 운영한 프로젝트가 피드백 두 묶음을 보냈다(운영 9건, v0.23.0 코드에서 재현되는 결함 6건, 교훈 후보 4건).
- 재현하고 고친 것(각각 고치기 전 코드에서 실패를 확인한 사례를 시험에 넣었다): 원격에만 있는 기준 브랜치 · 심볼릭 링크 저장소의 `repo_not_found` · 키트 이전 커밋 워크트리의 pre-push · `id@1.1.3`·`mAP@0.5` 이메일 오탐 · `while read` 루프 안의 `cleanup_worker.sh`(표준 입력을 읽는 orca 대역으로 재현).
- 조사하다 찾은 것: 이 장비의 Orca(1.4.287)에서 `orchestration inbox --full`의 메시지에는 `handled`·`createdAt`이 없고 `read`·`created_at`·`sequence`가 온다(기본 목록에는 `handled`가 있다). `status.py`의 미처리 메일이 항상 0이었고 `advance.py`는 메일을 ID 순으로 처리했다. 실제 메일함으로 두 목록을 대조해 확인했다.
- 실제 장비에서 본 것: `run_logged.sh` 요약의 최대 load, `slot.sh --max-load`의 대기·시간 초과 뒤 시작·숫자 검사.
- 시험 413/413(이전 361 + 52): 설치(절차 문서·상태 파일·규칙·설정 키) / 기준 브랜치(dry-run은 만들지 않음, 실제 투입 전에 생김, 있으면 다시 만들지 않음) / 모델 없이 띄울 때 알림·`orca.model` / 저장소 선택자(등록 목록 대조, `orca.repo` 우선) / pre-push(메인 설정으로 통과, 보호 검사 유지, 깨진 설정은 막음) / 이메일 표기 / cleanup 루프 / 상태 미갱신(워커가 도는 running 제외)·메일 시각·처리 표시 / 사용자 결정 대기 / 인터프리터 불일치(다수 기준·`env.python` 기준·가상 환경 없음) / `--full` 목록의 처리 표시 채우기·묵은 마스터 메일·끄기 / 최대 load 기록 / `--max-load`(미룸·바로 시작·거부·예전 꼴) — 여기까지 28건. 아래 적대적 검토에서 11건. 나머지 13건은 호스트 대장·배치 제안(DESIGN-NOTES 17장: 있는 환경 먼저, 찬 호스트 건너뛰기, 적지 않은 도구는 '모름', 중복 환경 찾기).
- 적대적 검토(같은 날, 자기 변경을 깨 보는 쪽으로): 고친 것 6가지.
  - **메일 시각을 읽게 되면서 `advance.py`의 나이 기준(24시간)이 처음으로 켜졌다.** 지금까지 현장에서는 시각을 못 읽어 꺼져 있던 기준이다. 그대로 두면 잠정 중단·결정 대기로 하루 넘게 쉰 뒤 재개할 때 그사이 온 보고가 아무 말 없이 버려진다(이번에 넣은 중단·재개 절차와 맞물린다). 지난 실행 뒤에 온 메일은 나이와 무관하게 처리하고, 건너뛴 것은 한 번 알리게 했다(재현: 30시간 전 보고 · 지난 실행 3일 전 → 전에는 무출력, 지금은 `[판단]`).
  - 이메일 규칙을 좁히면서 `계정@IP`(ssh 대상)가 같이 빠졌다 → 따로 잡는다. 네 마디 숫자(`x@0.5.0.1`)는 IP로 본다.
  - `slot.sh --max-load`로 기다리는 동안 대기 표시가 없어 현황에 '커밋 없음'으로 보인다 → 대기 표시를 남긴다. `KIT_SLOT_LOAD_WAIT`가 숫자가 아니면 끝없이 기다린다 → 기본값으로.
  - 최대 load만으로는 시험 자신이 만든 부하와 가를 수 없다 → 시작할 때의 load도 남기고 병합 관문 9에 읽는 법을 적었다.
  - 인터프리터 점검: 동수(1 대 1)일 때 한쪽을 '다수'로 지목했다 → 둘 다 보인다. `env.python`이 다른 폴더의 링크면 전부 불일치로 나왔다 → 실제 인터프리터 폴더도 맞는 것으로 본다.
  - 매니저 기동(`bootstrap --step manager`)이 모델을 주지 않아 `/model`로 바뀐 계정 기본값을 그대로 받는다 → `orca.manager_model`·`manager_effort`. uv는 명령을 치지 않아도 인터프리터를 내려받고 받아 둔 것을 먼저 고른다 → AGENTS 규칙에 환경 변수 둘. 중단 절차에 자동화(advance·예약 점검) 끄기가 빠져 있었다.
  - 실제로 돌려 본 것: v0.23.0을 깐 저장소에 upgrade 적용(새 파일 3개 생김, seed인 AGENTS.md·kit.yaml은 그대로) · 설치한 훅으로 실제 `git push`(키트 이전 브랜치 워크트리에서 통과, 보호 브랜치는 막음, 메인 체크아웃에도 설정이 없으면 막음) · 실제 메일함 4개 1,420건의 두 목록 대조.
- 확인하지 못한 것: 실제 메일함 1,420건은 `read`와 `handled`가 모두 같았지만 전부 처리된 메일이었다 — 안 읽힌 메일에서 두 값이 어떻게 나오는지는 못 봤다. `handled`는 '답했다'가 아니라 '읽혔다'에 가까워 보인다(질문 193건이 전부 True) — 현황의 '미답 질문'은 '안 읽힌 질문'으로 읽어야 한다. `launch.py`가 만든 로컬 기준 브랜치는 그 뒤 원격이 앞서가도 따라가지 않는다(다른 장비에서 그 브랜치에 push하는 구성이면 낡은 기준에서 시작할 수 있다). 계정 전환 뒤 절차(`MASTER.md` 2.2)와 잠정 중단·재개 절차는 문서만 썼고 실제 세션으로 돌려 보지 않았다. 원격 기준 브랜치는 가짜 Orca로 확인했다 — 실제 Orca에서 로컬 브랜치가 있으면 워커 기동이 되는지는 피드백의 관찰(손으로 만들면 됐다)에 기댄다. Codex 검토는 하지 않았다.

## 57. v0.25.0: 운영 효율 피드백 (2026-12-14)
- 계기: v0.24.0 작업본으로 새 프로젝트를 시작한 현장이 첫 이틀 동안 피드백 18건을 보냈다(기동·대시보드·정지 점검·매니저 문맥·교체·정리·명세). 기준은 왕복·수동 단계·오탐·문맥 비용이다.
- 원인을 실제 기록으로 확인한 것:
  - '고아' 오탐: 현황을 워커 보고 44초 뒤, 검토 워커가 뜨기 전에 돌렸다(제목 해석 문제가 아니라 전이 틈). 작업 Run 메일의 `worker_done` payload(`dispatchId`)와 `created_at`으로 보고 시각을 알 수 있다.
  - 매니저 문맥: 세션 기록에서 첫 호출 6만 토큰(받은 명세 1.9만 자 포함), 105회 뒤 22만. 키운 것은 보고서 통째 읽기(`git show …report.md`) · 메일 본문 · `cat kit.yaml`(1.3만 자, 대부분 주석) · Orca 가이드(1.1만 자) · 도구 소스 grep이었다.
  - 기동 보고 누락: 작업이 도는 동안 워커가 조율 Run에 보낸 `status`는 메모로만 남고 받는 세션의 턴을 깨우지 않는다(마스터 세션 기록과 대조). `question`은 깨운다.
  - 정리 보류: Orca가 지은 워커 브랜치는 원격에 올린 적이 없고, 관문이 내용만 옮겨 커밋하면 해시가 달라 조상 검사도 실패한다. `git cherry`·`git merge-tree --write-tree`로 내용을 본다(체리픽·스쿼시·뒤에 더 고친 경우는 '들어 있음', 안 들어간 커밋이 있으면 아님을 임시 저장소로 확인).
- 실제 장비에서 본 것: `--handover`는 현장 마스터가 이 작업본으로 실제 매니저 교체에 썼다(작업 Run 인수, 앞 터미널 닫힘). 그때 날짜가 붙은 메모 이름이 거절돼 `--memo`와 `manager*.md` 최근 것 고르기를 더했다. `kitcfg.py --brief`는 실제 설정 13,176자 → 2,884자, `digest.py`는 실제 보고서 12.8천 → 3.8천 자, 22천 → 5천 자. `usage.py --growth`는 실제 매니저 세션 기록으로 확인.
- 시험 477/477(이전 413 + 64): 설치 키·명세 문구 / 전이 중·전이 누락·고아 가르기 / merged 때 터미널 해제(전에는 안 함, 이미 해제된 것 제외, 설정으로 끔) / 내용 기준 병합 판정과 정리(스쿼시 → 정리, 새 커밋 → 보류) / pre-push 예외 경로 / 설정 요약 / 보고서 요약·절 고르기·전달(화면에 안 찍힘) / 문맥을 키운 것 / 교체(작업 Run 없음·메모 없음에서 멈춤, 메모 이름, 인수 절차, 띄운 뒤에 닫는 순서, abandon 기본값) / 대시보드(남의 포트 → 옮김, 이미 떠 있음, tailnet 포트 고르기·재사용·Funnel 거부·내리기, 유닛 설치·linger, 유닛이 관리하는 서버 보호, 안 뜨면 오류) / 골격 전 작업(`build: none`)·L0 경고·부분 완료의 워커 문맥 / 호스트 역할·ssh 전용·probe.
- 시험이 잡은 것: `build` 칸이 없는 작업을 `str(None)`이 `"none"`이 되어 전부 '골격 전'으로 보던 것(시험에서 F-03 명세로 드러났다).
- 벤치 점수(`tools/bench_scores.yaml`)를 12-14에 다시 받았다: 새 줄은 Codex · GPT-6.3 Astra max 68.18% 하나, 나머지는 같다. Codex CLI 0.177.4가 `gpt-6.3-astra`를 목록에 내고, `models.py discover`에서 `codex-astra`가 그 판과 그 점수(q5.0)로 잡히는 것을 이 장비에서 확인했다. 최고 점수가 바뀌어 다른 모델의 품질 값이 0.1~0.2씩 내려간다(Fable·Opus 5.0 → 4.8). 0.172.0은 6.3을 목록에 내지 않는다.
- 대역으로만 본 것(실제로 돌리지 않았다): `--persist`의 systemd 유닛 설치·linger, `--tailnet`의 `tailscale serve`, `hosts probe`의 ssh 접속(닿지 않는 호스트의 오류 경로만 실제로 봤다).
- 확인하지 못한 것: 터미널 해제가 Orca의 열린 터미널 수를 실제로 줄이는지(호출이 나가는 것까지만 본다). 워커 문맥 기준(절반)이 부분 완료를 가르는 데 맞는 값인지는 운영 기록이 더 필요하다.
- v0.23.1과 합치기(같은 날): 이 묶음은 v0.23.0 위에서 만들었는데 그사이 원격 main이 v0.23.1(macOS 결함 넷, 55절)로 나아가 있었다. 15개 파일이 충돌했다.
  - 두 쪽이 같은 결함을 따로 고친 곳: 메일 시각·처리 표시(`kitlib.msg_epoch`·`msg_handled`)는 v0.23.1 쪽을 썼다(소수 초·공백 구분·문자열 값까지 읽는다). 저장소 선택자는 둘을 이었다 — `orca.repo` → 메인 체크아웃 경로(v0.23.1: 연결된 워크트리) → 도는 경로 → 등록 목록에서 실경로가 같은 것(v0.24.0: 심볼릭 링크).
  - 번호: 먼저 나간 v0.23.1의 번호를 그대로 두고 이 묶음 쪽을 뒤로 밀었다(교훈 L-26 ~ L-40, 설계 노트 17 ~ 19, 이 문서 56 ~ 57).
  - `tests/compat.py`가 이 묶음의 새 코드에서 잡은 것: 시험 스크립트의 GNU 전용 `sed -i` 17곳·`readlink -f` 1곳, 한글 앞의 중괄호 없는 변수 2곳(`cleanup_worker.sh`·`serve.sh`). 고친 뒤 0건.
  - 합친 뒤 시험 488/488(Linux). **macOS·Python 3.9에서는 돌려 보지 못했다**: 이 장비의 가장 낮은 판인 3.10으로 컴파일하고 3.9 문법 검사(`ast`)만 했다. 이 묶음의 새 시험([fb]·[hosts]·[kf])과 대시보드 기동(`setsid`)·`hosts probe`가 macOS에서 도는지는 현장 확인이 남았다.

## 58. v0.26.0: 매니저 수명·오탐·보완/검토 기계 결함 (2026-12-14)
- 계기: 같은 현장이 첫 요구사항 웨이브(병렬 워커 10개)에서 피드백 16건을 더 보냈다(KF-19 ~ 35, 번호 하나는 비어 있다). 매니저 교체 주기 13~15분, 대기 중인 통합 세션이 슬롯 10 가운데 4, 관문 push 승인 대기로 4시간 15분 정지, 정지 점검 오탐 둘.
- 원인을 실제 기록·코드로 확인한 것:
  - '매니저 문맥 큼' 오탐: `status.py`가 저장소 루트의 가장 최근 세션을 쟀고 그것이 마스터였다. 두 세션 기록의 첫 사용자 글을 대조했다(매니저는 Orca 워커 머리말 + 매니저 명세 제목 + 투입 ID, 마스터는 사용자의 첫 요청).
  - '범위 결정 필요'가 남던 것: 보류가 풀리면 `scope_flags`가 과거 판정만으로 다시 계산했다(그 뒤의 보완 투입을 보지 않았다).
  - `advance.py --dry-run`: 판정을 적지 않으므로 같은 계열 2회째를 계산하지 못하고 '보완 투입'을 보였다(실제 실행은 보류). 계열 정규식이 이름 안의 가운뎃점에서 잘랐다.
  - 검토 워커가 매번 멈추던 것: 범위 확인이 `origin/<메인>...HEAD`였다. 그 저장소는 보호 브랜치 push를 미뤄 로컬 메인이 수십 커밋 앞서 있었다.
  - 검토 2회차 명세: 렌더러가 `<ID>.review-rN.extra.md`만 찾고 `<ID>.review.extra.md`는 붙이지 않았다.
- 시험 527/527(이전 488 + 39): 설치 키·명세 문구 / 세션 가리기(옛 매니저·지금 매니저·`MANAGER.md`를 읽은 마스터, 투입 ID가 안 맞을 때) / 정지 점검이 마스터 250k에는 조용하고 매니저 231k에는 세션 ID와 함께 알림 / `usage.py --roles`·`--role`·`--session` / 계열 파싱·멈춘 투입 제외 / 범위 표지(2회 → 알림, 보완 뒤 내림, 다시 막히면 올림) · 현황 '결정 반영됨' / dry-run 판정 / L1 투입 조건(gate·standing·req 없는 L1)과 동시 상한 제외 / 쿨다운 줄 / 뒤처진 기준 브랜치 당기기(dry-run은 그대로, 갈라졌으면 멈춤) / 로컬 메인에만 있는 커밋(sweep·cleanup) / 검토 명세(범위 기준, 메인이 움직여도 같은 명세, 반례 파일 이름, 2회차의 extra·앞 회차 절) / 허용 목록 문구·열린 범위 경고 / `--tick`(dry-run, 투입·커밋·정지 점검, 도구 변경은 커밋에 안 담김, 상한) / `handoff.py`(초안, 커밋·전송, 커밋 없는 전송 거부) / `--step swap`(한 번에, 보고 없으면 rc 3·해제 안 함, dry-run) / `--gate-push auto` / `kitfeedback.py`(여섯 개 동시에 적어도 번호가 안 겹친다).
- 기존 시험 가운데 기본값이 바뀌어 고친 것: L1 투입 조건 넷(기본이 gate가 됐다 — standing으로 바꿔 예전 동작을 본다), `auto_gate` 꺼짐 시험(새 기본이 true), 매니저 문맥 줄 문구 둘.
- 시험이 잡은 것: 검토 명세에 렌더링 시점의 메인 해시를 넣었더니 `drive.py` 시험에서 작업 트리가 더러워졌다(명세를 다시 만들 때마다 추적 파일이 바뀐다). 해시를 빼고 실행 시점의 `git merge-base`로 바꿨다. `handoff.py --send`만 주면 초안을 찍고 0으로 끝나던 것(인자 검사 순서).
- 이식성: `tests/compat.py` 0건. Python 3.9 문법 검사(`ast`) 0건. **macOS·Python 3.9에서는 돌려 보지 못했다**(이 장비의 가장 낮은 판은 3.10).
- 대역으로만 본 것(실제 Orca에서 돌리지 않았다): `--step swap`의 메일함 기다리기·해제·답장, `handoff.py --send`, `advance.py --tick`의 실제 투입(`worker-start`), 대기 중인 통합 세션을 상한에서 뺀 뒤의 라우팅. → 앞의 셋은 그 뒤 현장에서 확인됐다(59절).
- 확인하지 못한 것: `--tick`으로 매니저 교체 주기가 실제로 얼마나 늘어나는지(현장 지표로 재야 한다. 목표는 호출 수이고, 깔린 문맥은 키트 밖이다). 도는 프로젝트를 상주 매니저에서 `drive.py`로 옮기는 절차. 세션 가리기는 Claude Code·Codex 기록 꼴만 본다(다른 에이전트의 매니저 세션은 '매니저 표식 없음'으로 재지 않는다).

## 59. v0.27.0: 검토 회차·범위 결정 위임·워크트리 정리·상한 초과·장비 자원 (2026-12-14)
- 계기: 같은 현장의 셋째 묶음(KF-36 ~ 40)과 v0.26.0 적용 뒤의 측정.
- **v0.26.0에서 대역으로만 본 것의 현장 확인(58절 보충):** `bootstrap --step swap`은 실제 Orca에서 5회 모두 32초에 끝났다(기동 보고 수신·해제·답장 정상, 실패 0. 전에는 왕복 2회에 5 ~ 10분). 정지 점검의 '매니저 문맥 큼'이 매니저 세션을 맞게 짚었고 세션 기록 실측과 값이 같았다. `--tick` 뒤의 매니저 수명은 23·26·14·13분(전 13 ~ 19분)으로, 처리량과 매니저가 맡는 결정 수에 따라 흔들린다 — 뚜렷이 늘었다고 하기에는 표본이 작다. `handoff.py --send`와 `--tick`의 실제 투입도 그 운영에서 쓰였다.
- 호출 수 표기 차이(현황 52 · 현장 스크립트 121)는 결함이 아니다: 세션 기록은 API 호출 하나를 내용 블록마다 여러 줄로 남긴다. 현황·`usage.py`는 메시지 ID로 묶어 센다(최근 세션 셋에서 줄 수 ÷ 고유 ID = 1.66 ~ 2.34).
- KF-36(dry-run이 같은 계열 2회째를 보완 투입으로 보임)은 v0.26.0의 수정으로 풀려 있다. 시험 `advance --dry-run: 같은 계열 2회째 차단이면 … 범위 결정으로 보인다`가 그 경우다.
- 코드로 확인한 원인: 라우터의 `open_c = … or cands`(모두 상한이면 전부를 후보로) · 워크트리 정리가 `launch.py`의 한 시간 간격과 쉼 60분에만 걸려 있던 것 · `release_terminals`가 `dispatch.tsv`에 있는 디스패치만 보던 것(메일로 생긴 후속 디스패치의 터미널이 남았다).
- 시험 557/557(이전 527 + 30): 설치 때 장비 점검(찬 한도·낮은 한도·넉넉한 한도) / 새 설정 키·문서 문구 / 명세 문구 넷(반례 목록·전수 대조·이웃 경로·앞 회차 누락) / 검토 회차 지표(평균·분포·멈춘 투입 제외) / 라우터(모두 상한 → 후보 없음, `overcommit: 1` → 넘겨 내고 표시) / 대기 목록(미뤄짐 → 현황 '자리 대기'·고아 아님 → 아직 자리 없음 → 자리가 나면 투입·status 갱신, dry-run은 보이기만) / `--decide`(결정 없음 거부, dry-run, 투입 실패 시 보류 되돌림, 한 번에 반영, `scope_decide: master` 거부) / 워크트리(merged 10분 기준, 주인 모르는 것 그대로, 후속 디스패치 터미널, `--limit`·`--brief`·남은 수, `--tick`이 이어서 치움·다시 안 돌림·끔) / inotify 정지 점검 / 현황의 '(초과 투입)'·검토 회차 줄.
- 기존 시험에서 고친 것: 한도 소진 보류 문구(표식이 붙었다). `run_logged` 시험이 장비의 다른 `sleep 300` 프로세스에 걸려 드문드문 실패하던 것(이 장비에서 다른 세션이 같은 명령을 돌리고 있었다 — 고치기 전 트리에서도 3회 가운데 1회 실패) → 겹치지 않는 값으로 바꿨다.
- 이 장비에서 실제로 본 것: `kitlib.inotify_usage()`가 196/512를 0.06초에 읽는다(프로세스별 fd를 센다).
- 대역으로만 본 것: 대기 목록·`--decide`의 투입(시험은 `launch.sh`를 대역으로 바꿔 '자리 없음'·실패·성공을 낸다), `--tick`의 워크트리 정리(가짜 Orca의 `worktree rm`), '(초과 투입)' 표시.
- 확인하지 못한 것: 명세 문구 셋이 요구당 평균 회차를 실제로 줄이는지(현황의 '검토 회차' 줄로 현장에서 잰다). 기다림으로 바꾼 뒤 구독이 오래 차 있을 때 검토가 얼마나 밀리는지. inotify 수는 포크로 물려받은 fd를 겹쳐 세어 실제보다 크게 나올 수 있다. macOS·Python 3.9에서는 돌려 보지 못했다(문법 검사와 `compat.py`만).

## 60. v0.28.0: 세션 문맥 비용 — 하네스·명세 다이어트·머리 칸과 카드·읽기 상한·기본선 기준 교체 (2026-12-14)
- 계기: 같은 현장의 넷째 묶음(KF-41 ~ 43)과 사용자 지시('시스템적으로 개선').
- **적용 전 값(현장 세션 기록, 읽기만):** 매니저 첫 호출 중앙값 66k(16세션), 구현 55k(15세션). 매니저 한 세션의 증가분 142k 구성: 보고서 42% · 문서 24% · 메일 15% · 기타 11% · 도구 8%. 교체 19회.
- **이 장비에서 실제로 잰 것(임시 저장소, 실제 호출):** 하네스 31.5k → 21.6k(−9.9k). 연결된 워크트리 세션도 21.6k. 내장 스킬을 끄면 29.8k로 는다. `harness.py --apply`·`--off`·`--measure`를 실제 설정 폴더로 돌렸다. `mail.py`의 `orca orchestration check --peek`가 실제 Orca에서 읽음 표시 없이 돌고, 실제 메일의 칸(`id`·`type`·`from`·`subject`·`body`)이 도구가 읽는 것과 같다.
- **크기:** 매니저 명세 20,660자 → 4,374자(시험이 8천 자 상한을 지킨다). 구현 명세 4,967 → 6,276자, 검토 명세 5,214 → 6,819자(보고 형식 절).
- 옮긴 글 확인: 옛 매니저 명세의 항목·표 줄 가운데 절차 문서 셋에 없는 것은 '실행 정보'와 문서 안내 표 10줄뿐이고, 그것은 새 명세 끝에 있다.
- 시험 599/599(이전 557 + 42): 하네스(설치 dry-run은 쓰지 않음·끌 것·남길 것·사용자가 적은 항목 보존·걷기·연결된 워크트리·`mode: full`·깨진 설정·측정 기록) / 명세 크기와 절차 문서 / `howto`(항목 하나·목록·없는 말) / 머리 칸 검사(없음·형식·`header: off`) / `digest`(머리 칸·앵커·없는 앵커·옛 보고서 대체 표시·상한·절 상한) / 명세의 보고 형식 절(영문·한국어)과 보장 번호 / 영문 판정 줄로 전이 · 머리 칸으로 판정 채우기 / 작업 카드(검토 차단·보완 보고·범위 결정) / `--tick` 메일 요약 · `mail.py` / `look.py` / 기본선 기준 교체(170k에서 걸림·0이면 절대 상한만) · 교체 기록 · 현황의 문맥 줄 · 갈래별 몫 / 임시 폴더(워크트리별·이미 정해진 값 보존·`tmp_vanished` 네 경우) / 정리(밀리면 시간으로만·`only=<ID>`).
- 시험이 잡은 결함: `report.header: off`가 YAML에서 false로 읽혀 끄기가 듣지 않았다(→ `kitlib.header_on`). `howto.py`가 딸린 항목을 못 찾고 매니저 명세의 예시 줄을 먼저 냈다.
- 기존 시험에서 고친 것 6건: 매니저 명세 문구를 찾던 시험 넷(옮긴 자리로), 깨끗한 증적(머리 칸이 있어야 0건), `--decide`의 메일 제목(영문).
- 대역으로만 본 것: 카드·전이(가짜 Orca의 메일함과 대역 `launch.sh`), `--tick`의 메일 요약(가짜 `check`), 기본선 기준·교체 기록(만든 세션 기록), 병합 관문의 정리와 다시 돌리기(함수 단위).
- 확인하지 못한 것: **현장의 적용 뒤 값 전부** — 매니저 첫 호출이 35k 아래로 내려가는지, 증가 속도가 40% 줄고 수명이 두 배가 되는지, '보고서' 몫이 43%에서 얼마나 내려가는지(현황의 '기본 문맥'·'매니저 문맥(최근 교체)' 줄로 잰다). 워커·검토자가 머리 칸을 형식대로 쓰는지, 영문 채널이 판정 품질에 영향을 주는지. claude.ai 커넥터 끄기는 임시 저장소의 한 번 호출에서는 차이가 보이지 않았다(현장 측정 −2.7k를 따라 넣었다). 병합 관문의 다시 돌리기는 실제 pytest 실패로 보지 못했다. macOS·Python 3.9에서는 돌려 보지 못했다(문법 검사와 `compat.py`만).

## 61. v0.29.0: 매니저 역할 경계 — 조사 워커·지킴이·회귀 신호·업그레이드 잠금·훅 주입 끄기·장부 쓰기 (2026-12-14)
- 계기: 같은 현장의 다섯째 묶음(KF-44 ~ 48)과 사용자 지시('키트 피드백 반영').
- **v0.28.0의 현장 결과(현장 세션 기록, 읽기만):** 매니저 첫 호출 68.1k → 43.2k(−37%. 목표 35k에는 못 미쳤다), 첫 사용자 글 26.2천 자 → 10.1천 자. 한 세션의 증가는 144k로 그대로, 수명 20분(66호출) 그대로 — 증가 −40%·수명 2배 목표는 이루지 못했다. 증가분 구성: 문서 67k · 보고서 66k · 명세 21k · 도구 13k · 메일 11k.
- **역할 경계를 지시로만 준 다음 세션(현장):** 수명 33분(+65%), 95호출, 보고서 66k → 15k, 새 기준 파일 0개. 남은 1위는 장부(문서 70k · 도구 입력 51천 자).
- **이 장비에서 실제로 돌린 것:** 훅의 입력·출력 꼴(매니저처럼 시작한 세션에는 알림이 붙고 워커처럼 시작한 세션에는 붙지 않는다 · deny는 막는다). 임시 저장소에서 `harness.py --apply --measure`: 지킴이 훅이 설정에 들어가고, 끄기 표식이 메인 체크아웃과 워크트리 부모 폴더에 생기고, 세션 시작 훅의 글이 4,308자 → 2,188자, 첫 호출 21.7k → 21.3k. 회귀 신호를 현장의 매니저 기록으로 계산(읽기만): 직접 읽기 94.7천 자(25회) · 손으로 쓴 명세 8개 · 시작 훅 7.9천 자.
- **모의로만 돌린 것:** 조사 워커의 투입과 답(모의 Orca), 업그레이드 잠금(만든 보유자·만든 대기 표식), 관문의 rc 6(만든 시험 명령), 장부 도구(시험용 문서와 작업 목록), 병합 뒤 추적표 갱신(함수 호출).
- 크기: 매니저 명세 4,374자 → 5,426자(역할 경계 절과 도구 표 두 줄. 시험이 8천 자 상한을 지킨다). 조사 명세 978자.
- 시험 637/637(이전 599 + 38): 매니저 명세의 역할 경계 · 새 설정 키 / 조사 워커(dry-run · 투입 · 명세 · 답의 `[판단]`과 카드·근거 파일 · `--list` · 질문 수 상한 · 없는 작업 · 시간 넘김 · 끝난 조사 워크트리 정리) / 지킴이(읽기·쓰기 알림 · 조용한 호출 · 워커 세션 · block · 줄인 알림 · 세션 기록으로 가리기 · 장부 편집) / 하네스(훅 넣기와 사용자 훅 보존 · 표식 두 곳과 함께 쓰는 폴더 제외 · 측정에 훅 글 · 상태 줄 · `keep.hooks`와 `guard: off` · 사용자 표식 보존 · `--off`) / 회귀 신호(세기 · 정지 점검 줄 · 끄기 · 교체 기록과 현황) / 잠금(대기 표식이면 한 바퀴 건너뜀·관문 중단·자식과 미리 보기는 통과 · 죽은 표식 치움 · 도는 도구가 있으면 적용 거절 · `--wait`로 기다렸다 적용) / 바꿔 끼우기(열린 옛 파일 보존 · 권한) / 관문(요약 판정 · 다시 돌려 통과 · 두 번이면 rc 6과 `[판단]`) / 장부(결정 행 · 표준 양식의 개정이력과 대체됨 · 추적표 칸 · 병합 뒤 갱신 · 작업 목록 칸 검증).
- 시험이 잡은 결함: 명세 파일에 쓰는 셸 명령(`cat > …`)을 '직접 읽기' 횟수로 셌다(결과가 0자인 호출은 세지 않게). 조사 워커의 '조사 시간 넘김'이 뜨지 않았다 — Orca가 제목을 주지 않은 투입은 제목이 비어 조사 워커인지 몰랐다(투입 기록의 제목으로 채우게). 결정 기록의 번호 열 이름이 양식마다 달라 표를 못 찾았다(열 이름이 아니라 첫 칸의 D-nn으로 찾게).
- 기존 시험에서 고친 것 1건: `--decide`의 출력(결정 기록에 행을 '남기라'는 안내 → 도구가 쓴 행).
- 이식성 점검 0건(`tests/compat.py`), Python 3.9 문법 확인(`ast`, 도구 전부).
- **확인하지 못한 것:** 조사 워커가 실제 Orca에서 뜨고 답이 그 꼴로 오는지. 잠금이 실제 주기(매니저의 한 바퀴와 적용이 겹치는 때)에서 굶지 않는지. 기억 도구의 인계 안내 줄(약 2.2천 자)은 표식으로 꺼지지 않는다. 첫 호출 35k 이하. 이번 판이 매니저의 증가를 얼마나 줄이는지 — 다음 현장 세션의 `manager_ctx.tsv`가 답한다.

## 62. v0.30.0: 긴 일을 바퀴 밖으로 — 배경 관문·사전 시험, 일시 용량 오류, 회차 상한 (2026-12-14)
- 계기: 같은 현장의 여섯째 묶음(KF-49 · 50 · 52, 그리고 KF-51의 한 갈래와 `rec.py rtm` 결함 보고)과 사용자 지시('반영하고 머지 푸쉬').
- **v0.29.0의 현장 결과(마스터의 보고):** 매니저 한 세션 97분(이전 20 ~ 33분), 149호출에 43k → 180k, 호출당 0.92k(이전 1.5 ~ 2.2k), 요약 도구 밖 읽기 24천 자, 손으로 쓴 명세 0개, 도구 입력 42천 자. 첫 조사 워커가 답했고 범위 결정의 근거가 됐다. 지킴이와 회귀 신호가 돌았다.
- **현장이 알려 준 문제(KF-52):** 한 바퀴가 23분·24분(연속 두 번). 사전 시험과 병합 관문(전체 시험 약 1,600건)을 바퀴 안에서 기다렸다. 그동안 검토 대기 6 ~ 7건에 워커 2개, 빈 자리 11개, 읽지 않은 매니저 메일 5 ~ 8건.
- **이 장비에서 실제로 돌린 것:** 임시 저장소에서 배경 실행기를 실제 프로세스로 띄웠다(바퀴에서 떨어져 돌고, 실제 `gate.py`가 실제 git으로 통합 브랜치에 합친다). 순서(관문 먼저)·결과 기록·줄 비우기·실행기 종료를 그 프로세스로 확인했다. Orca는 모의이고 시험 명령은 만든 것(금방 끝난다)이다.
- **모의로만 돌린 것:** 깨우는 메일(모의 Orca의 호출 기록으로 확인), 일시 오류의 분류와 재개(만든 escalation 메일·만든 워커 목록), 회차 상한의 조사 워커와 마스터 질문(모의 Orca), `--accept`의 병합(만든 작업과 추적표), 시간 상한(상한을 0에 가깝게 준 실행), '바퀴 지연'(만든 표식).
- 크기: 매니저 명세 5,426자 → 5,938자(배경 관문·회차 상한·일시 오류. 시험이 8천 자 상한을 지킨다).
- 시험 659/659(이전 637 + 22): 새 설정 키와 명세 / `--dry-run`은 줄에 넣지 않는다 / 사전 시험·관문을 맡기고 넘어간다(그 보고는 처리했다고 적지 않는다) / 실행기의 순서와 깨우는 메일 / 받지 않은 결과의 표시 / 다음 실행이 결과를 받아 잇는다(merged · 검토 투입 · 보완 투입) / 배경 관문의 실제 병합 / 시간 상한 / 죽은 실행기의 일 되살리기와 rc 97 · 안 쓰는 대기 일 빼기 · 요약과 정지 점검 줄 / 줄에 있는 작업은 고아·전이 누락이 아니다 · '바퀴 지연' / 일시 오류 가르기(한도 문구 먼저 · 재개 뒤 · 반복) / 재개 한 번(기다림 · 이미 이어진 워커 · 점검 줄에서 빼기) / `--tick`의 재개 / `round_cap` / 상한에서 hold와 조사 워커 / 조사 답 뒤 마스터 질문 한 번 / 상한에 걸린 작업의 `--decide` 거절 / `--accept` / `--decide --narrow` / 추적표 한계만 바꾸기 / `--add write_scope`.
- 기존 시험 637건은 바퀴 안에서 기다리는 방식(`KIT_GATE_SYNC=1`)으로 그대로 돈다 — 그 길도 남아 있고(`gate_background: false`) 시험된다.
- 시험이 잡은 결함: 도는 도구의 표식에 하는 일이 비어 있으면 '바퀴 지연' 줄에 시작 시각의 기본값(`0`)이 하는 일로 나왔다(칸을 자리로 읽게).
- 시험 없이 넣은 것: 메인 체크아웃의 git 구간 잠금(`kitlib.main_git`: 배경 관문의 추적표 커밋·통합 브랜치 반영과 바퀴의 상태 커밋이 겹치지 않게). 겹치는 순간을 만드는 시험은 없다 — 기존 시험이 그 길을 지나가는 것까지만 확인했다.
- 이식성 점검 0건(`tests/compat.py`), Python 3.10 컴파일 확인(도구 전부. 이 장비에 3.9가 없다).
- **확인하지 못한 것:** 실제 Orca 세션에서 띄운 실행기가 그 도구 호출이 끝난 뒤에도 사는지(새 세션으로 떼어 띄우지만 에이전트의 샌드박스가 자식 프로세스를 거두면 죽는다 — 그때는 '배경 작업 실행기 없음'이 뜨고 다음 바퀴가 다시 띄운다. 계속 그러면 `gate_background: false`). 전체 시험이 10분을 넘는 관문에서의 순서와 대기 시간. 깨우는 메일이 실제로 쉬는 매니저를 깨우는지. 공급자의 일시 오류 문구가 escalation 메일의 Last output에 실제로 그 꼴로 실리는지(현장이 본 것은 터미널 화면이다). 회차 상한의 질문에 마스터가 답하는 데 걸리는 시간과 그동안 묶이는 작업 수. 한 바퀴가 실제로 몇 분으로 줄었는지 — 다음 현장 점검의 '바퀴 지연' 줄과 `jobs.py`가 답한다.

## 63. v0.31.0: 관문 처리량 — 사전 시험 범위·통합 브랜치별 병합·동시 실행·부하, 시험 임시 폴더, 주간 한도 문구 (2026-12-14)
- 계기: 같은 현장의 일곱째 묶음(KF-54 ~ 56)과 사용자 지시('요청하고 커밋뒤 머지푸쉬 함께' — 관문 병렬화. KF-54·56은 마스터가 같은 판에 넣어 달라고 했다).
- **현장이 알려 준 것(KF-55):** v0.30.0의 줄은 하나이고 한 번에 하나를 돌린다. 사전 시험마다 전체 시험(약 1,600건). 통합 브랜치가 다른 병합도 서로를 기다린다. 관문 중 load 31 ~ 43(24코어), 시험 자리 3, 메모리 30GiB. 검토 투입은 시간당 여섯 건 언저리로 추정.
- **현장이 알려 준 것(KF-56):** 시험 임시 폴더 132개에 8.0GB — 메모리에 둔 `/tmp`(16G)의 80%가 차서 워커 하나가 멈췄다. 워크트리가 지워진 폴더 84개(1.7GB)가 남아 있었다. 이 판을 만드는 동안 이 장비에서도 같은 일이 났다(임시 폴더 할당량 초과로 명령 출력이 사라졌다).
- **현장 저장소에 대어 본 것(읽기만):** 진행 중인 병합 대상 작업 7건의 실제 변경에 범위 판정을 돌렸다. 7건 모두 '영향 범위'(그 모듈의 시험 + `common/tests` · `contracts/tests` · `tests/` 바로 아래의 시험 파일 4개)로 나왔고, 현장의 시험 스크립트(인자를 pytest에 넘긴다)를 스스로 알아봤다. 기본 브랜치의 시험 함수 수로 어림하면 한 모듈의 사전 시험은 전체의 40% 안팎이다(인지 모듈: 417/1,040). 줄어드는 폭은 그 프로젝트의 공용 시험 크기에 달렸다 — 열에 하나로 줄지는 않는다.
- **이 장비에서 실제로 돌린 것:** 임시 저장소에서 실행기를 실제 프로세스로 돌렸다(실제 `gate.py`, 실제 git 병합, 잠금은 실제 파일 잠금). 통합 브랜치가 다른 병합 둘이 겹쳐 돌고 같은 통합 브랜치의 병합은 차례로 도는 것, 사전 시험 둘이 워크트리 둘에서 겹쳐 도는 것, 부하가 높다고 알려 주면 하나씩 도는 것을 시작·끝 시각으로 확인했다. 시험 명령은 만든 것(1.2초 잠)이고 Orca는 모의다. `run_logged.sh`의 자리 고르기는 만든 `df`로 확인했다.
- **모의로만 돌린 것:** 깨우는 메일의 묶음(모의 Orca의 호출 기록), 부하(파일로 준 load·코어 수), 임시 폴더 정리(만든 폴더와 고친 변경 시각), 임시 폴더 여유 경고(기준을 100%로 준 실행).
- 시험 677/677(이전 659 + 18): 새 설정 키와 문서 / 동시 실행 수와 부하(`gate_parallel`·`gate_cap`) / 시험 명령 알아보기 / 범위 판정(모듈·늘 도는 시험·무관한 변경·전체가 되는 경우·`map`·`full_on`·`ignore`·`scope: full`·작업의 `pretest: full`) / `--check --dry-run` / 고른 시험만 돌리기와 전체로 돌리기 / 시험 0건이면 전체로 다시 / 새로 만든 시험 경로와 기준 확인 / 워크트리 잠금 / 통합 브랜치가 다른 병합의 겹침과 같은 통합 브랜치의 차례 / 깨우는 메일 묶음 / 부하에 따른 하나씩·함께 / 현황의 '관문 처리' 줄과 `jobs.stats` / '배경 작업 대기' / 한도 문구 / 임시 폴더 자리 / 쉬는 임시 폴더 정리 / '임시 폴더 여유 적음'.
- 기존 시험에서 고친 것 2건: 관문 잠금 시험(저장소에 잠금 하나 → 공용 git 폴더의 워크트리별 잠금), 배경 실행기의 '하나씩' 시험(동시 실행 1로 고정 — 시험 자리 수가 장비마다 다르다).
- 시험이 잡은 결함: `flow.gate.parallel: 1`이 '자동'으로 읽혔다(파이썬에서 `1 == True`). 모듈 목록을 문자열 목록으로 바꿔 읽어 모듈이 하나도 없는 것으로 나왔다(모든 사전 시험이 전체로 돌 뻔했다).
- 이식성 점검 0건(`tests/compat.py`), Python 3.10 컴파일 확인(도구 전부).
- **확인하지 못한 것:** 실제 처리량 — 한 시간에 검토 투입이 몇 건으로 느는지, 대기 시간이 얼마나 주는지(현황의 '관문 처리' 줄이 답한다). 사전 시험이 통과한 작업이 병합 관문에서 다른 모듈의 시험으로 떨어지는 빈도(범위를 줄인 값이다). 사전 시험 워크트리의 첫 빌드가 현장에서 얼마나 걸리는지와 디스크 사용. 시험 셋이 함께 돌 때의 메모리(시험 자리 수는 종전과 같으므로 워커의 시험과 합친 상한은 그대로다). load 기준(코어 수의 1.0·1.5배)이 이 장비에 맞는지 — 평소 load가 코어 수를 넘는 장비에서는 늘 줄어든 채로 돈다. 임시 폴더를 디스크로 옮긴 뒤 시험 시간이 느는지. macOS에서의 `df -P` 출력 꼴(파일 시스템 이름이 tmpfs가 아니면 종전 자리를 쓴다).

## 64. v0.32.0: 결정 → 작업 변경 · 지정한 지적만 한 회차 더 · 흔들린 시험·다시 줄 세우기 · 닫힌 결정의 점검 줄 (2026-12-14)
- 계기: 같은 현장의 여덟째 묶음(KF-58 ~ 61, KF-51의 뒤 절반)과 사용자 지시('키트 피드백 반영하고 머지 푸쉬' — 마스터 세션의 기록에서 확인했다).
- **현장이 알려 준 것(KF-61):** 결정이 몰린 30분에 매니저 세션 하나가 호출 128회로 교체됐다. 문맥 증가의 70%가 명세·문서였고, 작업 목록 파일을 26번 · 손으로 쓰는 명세 덧붙임 파일 셋을 27번 · 의사결정기록을 7번 열었다. 결정 넷이 새 작업 넷 · 선행 고치기 · 보장 문구 고치기 · 메모가 됐다. 매니저 수명은 30 ~ 55분(조용한 시간에는 97 ~ 119분).
- **현장이 알려 준 것(KF-58 · 59 · 60):** 회차 상한의 첫 실제 질문에서 맞는 답('목적에 닿는 지적만 한 회차 더')을 실행할 도구가 없었다. 결정으로 닫힌 작업 둘이 병합 전까지 '검토 반복'·'범위 결정 필요'로 떴다. 타이밍 시험 하나가 load 27.6(24코어)의 관문에서 떨어지고 혼자서는 3/3 통과했다 — 관문 한 번(약 15분)을 버렸고 매니저가 `gate.py`를 붙잡고 다시 돌렸다.
- **이 장비에서 실제로 돌린 것:** 임시 저장소에서 실제 `gate.py`(실제 git 병합)로 흔들린 시험의 세 갈래(다시 돌려 통과 · 다시 돌려도 실패 · 끔)를 돌렸다. `jobs.py --requeue`는 실행기를 실제 프로세스로 띄워 관문 통과 → `merged`, 사전 시험 통과 → 검토 투입까지 이었다. 작업 목록 편집(`--new` · `--set-guarantee` · `--note`)은 실제 저장소(DB)와 파일에 썼고, 끼운 뒤의 파일이 DB와 같게 읽히는지 · 주석 수가 그대로인지를 확인했다. **떨어진 시험 읽기는 실제 pytest로도 확인했다**(임시 폴더의 시험 넷: 매개변수 ID에 빈칸이 든 시험 · 클래스 안의 시험 · 모으기 오류 파일. `-q`와 `-v -ra` 두 꼴. 읽은 ID를 그대로 넘겨 다시 돌리면 그 시험만 돈다).
- **모의로만 돌린 것:** Orca(메일 보내기 · 메일함 · 투입)는 모의다. 관문 시험의 시험 명령은 만든 스크립트다(pytest 꼴의 요약 줄을 찍는다). 조사 워커의 분류 답은 손으로 준 문자열이다. 매니저 문맥의 파일별 집계는 만든 세션 기록으로 확인했다. 지킴이는 판정 함수와 훅 입출력(JSON)으로 확인했다 — 실제 세션의 훅으로 띄워 보지는 않았다.
- 시험 696/696(이전 677 + 19): 새 설정 키·문서·커밋하지 않는 상태 파일 / 항목 끼우기(주석 · 흐름형 부모 · 여러 줄 목록 칸의 줄 편집) / `--new`(물려받기 · `--dep-of` · 카드 · `--dry-run`) / `--new`의 거부 일곱 가지 / `--set-guarantee` · `--note` · `--show` · 명세의 '인계 사항' / 지킴이 / 파일별 문맥 집계 / `--extend`의 거부와 `--dry-run` / `--extend`(상한 +1 · `limits` · 결정 파일 · 보완 투입 · 마스터에 알림 · 의사결정기록 · 검토 명세의 '알려진 한계') / 질문의 선택지 셋과 권고 / 떨어진 시험 읽기 / 다시 돌려 통과(요약 · 병합 기록 · 목록 · 현황) / 다시 돌려도 실패 · 많으면 안 돌림 · 끔 / 실패와 멈춤 가르기 / `--requeue` 두 종류와 그 뒤의 바퀴 / `--requeue`의 거부 / 닫힌 결정의 점검 줄(결정 세 종류 · 관문 줄 · 차단보다 앞선 결정) / 손 투입의 자리 대기 적기 / 다음 바퀴가 잇기.
- 기존 시험에서 고친 것 3건: 회차 상한 질문의 문구(선택지 둘 → 셋) · 교체 기록의 줄 끝(열두째 칸) · `tasks.yaml` 고치기에 대한 지킴이 알림 문구(쓰기 도구 안내 → 열지 않기 안내. 추적표·의사결정기록은 그대로).
- 시험이 잡은 결함: `--dep-of`로 통합 작업의 선행을 고치자 `tasks.yaml`이 통째로 다시 쓰여 주석 64줄이 1줄이 됐다. 새 코드의 결함이 아니라 종전부터 있던 것이다 — 여러 줄로 적힌 목록 칸을 줄 편집으로 고치면 늘 그랬다(`task_status.py <ID> --add deps <ID>`도 같다). 줄 편집을 고쳤다(`_drop_value`).
- 기존 시험이 잡은 결함: 회차별 기준 파일(`<ID>.retry-rN.extra.md`)을 손으로 쓰는 것에도 새 알림이 먼저 나가, 종전의 알림(지적은 결정 도구로)이 가려졌다. 회차별 파일은 종전 알림을 그대로 낸다.
- 만드는 중에 찾은 것: 새 상태 파일(`launch_wait.json`)이 커밋하지 않는 목록에 없었다(자동 커밋에 섞일 뻔했다). 시험 코드에 현장의 작업 ID가 섞여 들어가 일반 이름으로 바꿨다.
- 이식성 점검 0건(`tests/compat.py`), Python 3.10 컴파일 확인(도구 전부).
- **확인하지 못한 것:** 실제 매니저 세션에서 호출 수와 수명이 얼마나 주는지(교체 기록의 파일 칸과 현황 '매니저 문맥'이 답한다). 매니저가 지킴이의 알림을 받고 실제로 도구로 옮겨 가는지. 조사 워커가 분류 줄을 그 꼴로 답하는지와 분류의 정확도 — 꼴이 다르면 권고 없이 질문만 나간다. 실제 부하에서 흔들린 시험이 다시 돌릴 때 통과하는 비율, 다시 돌리는 동안의 부하(같은 관문 자리에서 곧바로 돌린다 — 부하가 그대로면 또 떨어질 수 있다). `PYTEST_XDIST_AUTO_NUM_WORKERS`가 현장의 시험 스크립트에서 듣는지(`-n auto`가 아니면 듣지 않는다). 매개변수 ID에 ' - '가 든 시험은 ID가 잘려 읽힌다(다시 돌리면 '시험 0건'이 되어 실패 그대로다). pytest가 아닌 시험 도구.

## 65. v0.32.1: 구독별 동시 상한의 기본을 무제한으로 (2026-12-15)
- 계기: 사용자 지시('계정 상한을 무제한으로 바꿔 — 잔여량이 부족하면 그때 전환하든 추가 결제하든 멈추든 해야 한다').
- **이 장비에서 실제로 돌린 것:** 본보기에서 만든 `models.yaml`과, 예전 꼴(구독마다 한 줄씩 적은 블록 맵 · 줄 끝 주석)의 파일 사본에 `setup.py`의 편집을 돌렸다. 예전 꼴은 상한 네 줄만 지워지고 주석 수가 그대로였다. 본보기 꼴은 한 구독 묶기 → 전체 묶기 → 한 구독 풀기 → 전체 풀기 뒤에 바이트까지 처음과 같았다. 라우팅은 실제 `routing.route`로 구독마다 진행 50을 얹어도 후보를 골랐다(상한 대기 아님).
- **모의로만 돌린 것:** 구독 CLI·Orca는 모의다. 실제 구독에 워커를 상한 없이 여럿 띄워 보지는 않았다.
- 시험 699/699(이전 696 + 3): 기본이 무제한(본보기 · `setup.py` 표시 · 진행 수와 무관한 선택 · 값 읽기 아홉 가지) / `concurrency=<수>`(0의 뜻을 알린다) / `concurrency=unlimited`(처음 파일로 · 모르는 구독·틀린 값 거절).
- 기존 시험에서 고친 것: 상한 시험 셋이 본보기의 `codex: 4` 줄을 `sed`로 고쳐 상한을 만들었다. 본보기에 그 줄이 없어져 `setup.py --set concurrency…`로 만든다(시험하는 동작은 같다: 찬 구독 제외 · 모두 차면 기다림 · `overcommit`).
- 첫 전체 실행은 696 통과 · 3 실패였다. 둘은 예전 기본값을 전제한 시험이다: 대시보드 구독 칩 `0/2` → `0/∞`, 현황의 '(초과 투입)'(상한 2를 `setup.py`로 적고 본 뒤 푼다. 상한이 없을 때 진행 수만 보이는 것도 같이 본다).
- **시험이 잡은 종전 결함(시험 쪽):** 나머지 하나는 이번 변경과 무관했다. 의사결정기록 시험이 어제 날짜가 박힌 이름으로 문서를 만들어, 날짜가 바뀌자 설치가 만든 오늘 날짜 문서와 둘이 됐다(번호 매기기 시험이 엉뚱한 문서를 봤다). 어제까지는 두 이름이 같아 드러나지 않았다. 시험이 문서를 만들기 전에 있던 것을 치우게 고쳤다 — 도구의 결함은 아니다.
- 이식성 점검 0건(`tests/compat.py`), Python 3.10 컴파일 확인(바뀐 도구 넷).
- **확인하지 못한 것:** 상한 없이 돌 때 한 구독의 5시간 창이 실제로 얼마나 빨리 차는지, 한 구독의 워커 여럿이 같은 때 한도에 걸릴 때 넘겨받기가 모두 이어지는지. 사용률 캐시(5분) 사이에 여러 워커를 내 98%를 넘기는 경우.

## 66. v0.32.2: Windows 이식성 · 보류와 관문 · 매니저 메일 방치 · 교체의 Run (2026-12-15)
- 계기: 다른 실사용 프로젝트(Windows 11 · Git Bash · 시스템 코드페이지 cp949)의 피드백 8건. 사용자가 피드백 파일을 그대로 건넸다.
- **이 장비에서 실제로 돌린 것:** 보류된 작업의 검토 통과 → `[판단]`은 실제 `advance.py`(모의 메일함)로 돌렸다. 못 읽는 바이트를 내는 자식 프로세스를 실제로 띄워 text 호출이 죽지 않는 것, 없는 실행 파일로 `advance.run_tool`·`gate.stage`가 예외 없이 rc 127을 돌려주는 것, `fcntl`을 들일 수 없게 만든 프로세스에서 배경 줄이 꺼지고 실행기가 한 줄을 남기고 끝나는 것을 확인했다. 교체는 모의 Orca의 호출 기록으로 `--run <master_run>`이 붙는 것을 봤다.
- **확인하지 못한 것 — Windows 전부:** 이 장비는 Linux다. Windows에서는 한 줄도 돌리지 못했다. Git Bash 찾기(`bash_exe`)와 `.sh` 앞에 bash 붙이기(`sh_argv`)는 인자로 받은 가짜 경로로 판정만 시험했다 — 실제 Windows에서 그 경로에 bash가 있는지, bash가 받은 경로(`C:/…/launch.sh`)를 여는지, `launch.sh` 안의 `python3`가 Windows에서 풀리는지는 모른다. 자식 파이썬의 UTF-8 모드(`PYTHONUTF8`)와 파이프 출력 바꾸기는 Windows에서만 도는 가지라 실행해 보지 못했다. 지킴이 훅은 역슬래시로 적힌 옛 명령을 알아보는 것만 시험했다. 원격 탐침은 바이트에 CR이 없는 것만 봤고 ssh로 보내 보지 않았다.
- **확인하지 못한 것 — 그 밖:** Orca가 다른 Run에 묶인 터미널의 `worker-start --run <master_run>`을 받는지(받지 않으면 Run 없이 다시 띄우게 해 뒀다). '매니저 메일 미처리' 줄이 실제 작업 Run 메일함에서 오탐을 내는지 — 매니저가 처리하지 않고 두는 종류의 메일이 있으면 두 시간 뒤 줄이 뜬다.
- 시험 705/705(이전 699 + 6): 보류된 작업의 관문 / 자식 출력의 글자 꼴·Git Bash 찾기·`.sh` 인자 / 띄우기 실패(투입 · 관문은 중단으로) / 파일 잠금 없는 장비의 배경 줄 / 지킴이 훅 중복·탐침 줄 끝 / 정지 점검의 메일 줄 넷.
- 기존 시험에서 고친 것 1건: 교체 시험의 `worker-start` 기대 문구에 `--run`을 더했다.
- 첫 전체 실행은 702 통과 · 3 실패였다. 셋 모두 새 시험 쪽의 잘못이다: 시험 묶음이 배경 줄을 끄는 환경 변수를 켜 두고 도는 것을 놓쳤고, `hosts.py`는 프로젝트에 깔리지 않는 도구인데 깔린 자리에서 찾았고, 정지 점검 함수에 줄 입력을 덜 줬다. 도구는 고치지 않았다.
- 만드는 중에 찾은 것: 새 시험에 현장의 작업 ID가 보류 사유 문구로 들어가 일반 이름으로 바꿨다. 관문에서 실행기를 못 띄운 것을 처음에는 0이 아닌 rc로만 돌려줬는데, 그러면 '시험 실패'로 읽혀 보완이 나간다 — 중단으로 올리게 고쳤다.
- 이식성 점검 0건(`tests/compat.py`), Python 3.10 컴파일 확인(바뀐 도구).

## 67. v0.32.3: Codex 모델 기본값 최신화 (2026-12-17)
- 계기: 사용자 지시(Codex 라우팅 쪽 모델 목록 최신화).
- **이 장비에서 실제로 돌린 것:** Codex CLI 0.177.4의 모델 목록과 카탈로그를 대조했다(`models.py discover`): astra 6.3 · sol 6.2 · terra 6.1 · luna 6. `gpt-reserve`·`codex-auto-review`는 CLI가 숨긴 모델이라 넣지 않았다. Terminal-Bench 4.1을 다시 받았다(전체 73줄 중 37줄, 점수는 12-14와 같다).
- 첫 전체 실행은 701 통과 · 4 실패였다. 하나는 도구의 종전 결함이다: `key_of_row`가 카탈로그 키 없는 투입 기록을 모델 ID가 똑같을 때만 알아봐, 판이 오르면 옛 판의 실적이 빠졌다 → 같은 계열이면 센다. 셋은 한 시험 묶음이다: 카탈로그의 판을 그대로 쓰는 라우팅 시험이 최고점 모델이 6.3 Astra로 바뀌며 0.03점 차로 뒤집혔다 → 시험의 판을 묶었다(여유 가점 기본값 0.4에서는 옛 판·새 판 모두 같은 모델을 고른다).
- 구현 후보에 `codex-astra`를 더했다(사용자 결정). 넣기 전후를 실제 `routing.route`로 비교했다(구독 넷의 주간 사용률을 같게 둔 가상 한도 · 난이도 2~5): `balanced`에서는 네 난이도 모두 선택이 그대로이고 난이도 5에서 2순위로 올라온다(1순위와 0.03 차). `quality`에서는 난이도 5가 claude-opus에서 codex-astra로 바뀐다.
- **확인하지 못한 것:** 실제 구현 작업에서 Astra의 품질과 한도 소모. cost 4는 사람이 정한 추정값이다.
- 고친 뒤 시험 705/705, 이식성 점검 0건(`tests/compat.py`, Python 3.9 컴파일 확인은 인터프리터가 없어 건너뜀).

## 68. v0.33.0: 시험 자리의 차례 · 떠 있는 실행기의 설정 · 기준 확인 · 하네스의 결정 (2026-12-17)
- 계기: 실사용 프로젝트 피드백의 첫 묶음(KF-62 ~ KF-105 가운데 시험 자리와 배경 줄)과 사용자 지시(가벼운 하네스를 켜기 전에 마스터가 필요한 것을 남기게 한다).
- **이 장비에서 실제로 돌린 것:** `slot.sh`는 실제 프로세스 여럿을 띄워 순서·자리 수 바꾸기·죽은 대기를 봤다. 하네스의 후보 목록은 실제 설정 폴더와 lean으로 쓰던 실제 저장소를 읽기만 해서 봤다: 꺼 둔 것을 다시 묻지 않고, 기록을 비운 것으로 치면 후보 52개를 설명과 함께 1초에 보인다. 쓴 횟수는 실제 세션 기록에서 세어지는 것을 봤다.
- 첫 전체 실행은 714 통과 · 1 실패였다. 시험 쪽이다: 관문 코드의 줄 순서를 글자로 견주는 시험이, 새로 생긴 비슷한 문구(신호로 끝난 시험)를 먼저 찾았다. 도구는 고치지 않았다.
- 시험 722/722(이전 705 + 17): 시험 자리·배경 줄·기준 확인 10, 하네스의 결정 7.
- 기존 시험에서 고친 것: '동시 실행' 문구, 손으로 세운 사전 시험의 보고(부분), init이 하네스를 바로 켠다는 기대(이제 켜지 않는다), 하네스 시험의 첫 적용(`--keep none`).
- **확인하지 못한 것:** 실제 현장의 부하에서 관문 대기가 얼마나 주는지. 옛 판 `slot.sh`를 쓰는 워크트리와 섞여 도는 동안의 순서(상한은 지켜지고 순위만 없다). 마스터 세션이 실제로 목록을 보고 정하는 것.
- 이식성 점검 0건(`tests/compat.py`, Python 3.9 컴파일 확인은 인터프리터가 없어 건너뜀).

## 69. v0.34.0: 키트 자동 업데이트 (2026-12-17)
- 계기: 사용자 지시(키트가 깔린 모든 곳에 자동 업데이트. 한 곳은 알리기만).
- **이 장비에서 실제로 돌린 것:** 실제 프로젝트 셋의 복제본(/tmp)에 이 판을 `--apply`로 올렸다. v0.20.1 → v0.34.0(파일 62개, 4초)과 v0.31.0 → v0.34.0(5초)은 점검을 통과해 한 커밋으로 들어갔고, v0.1.0은 손으로 합칠 파일 일곱 개 때문에 아무것도 바꾸지 않고 알렸다. 실제 원격(GitHub)에서 판을 확인하는 것도 돌렸다. 원본 저장소들에는 읽기만 했다.
- 복제본 시험이 잡은 것: 한 저장소는 `project.main_branch`에 키트가 없고 다른 브랜치에서 오케스트레이션을 돌렸다 → 기본 브랜치 조건만으로는 영원히 기다린다. `update.branch`를 더하고, 그런 저장소에는 그 칸을 알려 준다.
- 회귀 시험이 잡은 것: 키트 파일을 고치는 도중이면 '손으로 합칠 파일'로 알렸다(기다리면 풀린다 → 기다림으로) · `--check`가 auto에서 적용까지 했다(확인만 하게) · 멈춤 신호로 끊긴 적용을 결함이 있는 판으로 적어 다시 시도하지 않았다(다시 시도하게).
- 시험 741/741(이전 722 + 19). 이 판부터 서로 기대지 않는 네 묶음으로 나눠 함께 돌렸다([1]~[11] · [fb]~[kf2] · [kf3]~[kf10] · [kf11]). 묶음마다 `[1]`을 앞에 두므로 그 8건은 합계에서 한 번만 센다.
- **확인하지 못한 것:** 실제 현장의 바퀴가 새 판을 알아채 적용하기까지의 전 과정(다음 판이 나와야 본다). 실제 Orca로 가는 알림 메일(모의 Orca로 봤다). Windows와 macOS. 키트 저장소가 로그인이 필요한 원격일 때(묻지 않고 실패로 적게만 해 뒀다).
- 이식성 점검 0건(`tests/compat.py`, Python 3.9 컴파일 확인은 인터프리터가 없어 건너뜀).

## 70. v0.34.1: 배경 실행기 이어받기 (2026-12-17)
- 계기: 4차 실사용 프로젝트의 요청(줄이 비지 않아 새 코드를 받지 못하고, 다시 띄우면 도는 일을 잃는다). 현장의 실행기를 읽기만 해서 확인했다: 21시간 33분째 옛 코드로 돌고 있었고 도는 일 6건 · 대기 8건이었다.
- **이 장비에서 실제로 돌린 것:** 임시 저장소에 v0.34.0의 `jobs.py`를 그대로 깔아 실제 프로세스로 띄우고, 도는 중에 이 판을 덮었다. 옛 `gate.py`로 도는 일이 있는 동안은 바꾸지 않았고, 그 일이 끝난 뒤의 호출에서 실행기만 바뀌었다. 일 네 건이 모두 한 번씩만 돌았고 종료 코드(0 · 1)와 로그가 남았다. 일은 자는 흉내이고 시험 명령은 돌리지 않았다.
- 시험 747/747(이전 741 + 6). 이어받기를 끈 사본에서는 새 시험 6건 가운데 관계된 5건이 떨어졌다. 다섯 묶음으로 나눠 함께 돌렸다([1]~[11] · [fb]~[kf2] · [kf3]~[kf10] · [kf11] · [kf12], `[1]`의 8건은 한 번만 센다).
- **확인하지 못한 것:** 실제 현장에서 관문 여럿이 도는 실행기가 바뀌는 것(적용한 뒤에 본다). macOS(시작 표식과 명령 줄을 `ps`로 읽는 길). Windows는 배경 실행기를 쓰지 않는다.
- 이식성 점검 0건(`tests/compat.py`, Python 3.9 컴파일 확인은 인터프리터가 없어 건너뜀).

## 71. v0.35.0: 승인과 병합의 커밋 일치 (2026-12-17)
- 계기: v0.34.1에 대한 외부 검토(P0 둘: 검토한 커밋과 병합한 커밋이 다를 수 있다 · 통합 브랜치를 옮기는 순간의 경합)와 4차 실사용 프로젝트의 피드백(긴 관문 때문에 키트를 올리지 못한다). 지적은 고치기 전에 확인했다.
- **지적 확인:** 현장 기록(읽기만)에서 병합 146건 가운데 검토·승인한 커밋과 같은 것 105건, 다른 것 4건(3건은 마스터가 받기로 한 것, 1건은 받기로 한 뒤에 붙은 것 — 시험을 고친 커밋 3개와 손으로 푼 충돌 — 이 검토 없이 들어감), 견줄 기록이 없는 것 37건. 경합은 마지막 확인과 옮기기 사이에 커밋을 끼워 넣어 재현했다(그 커밋이 사라졌다). 상태 저장소는 쓰는 도중 강제로 끝내기를 252번 되풀이해 DB와 텍스트가 3번 어긋났고 모두 다음 호출에서 맞춰졌다 — 이번에 고치지 않았다.
- **새 규칙을 지난 기록에 대 보기:** 현장 저장소의 복사본에서 통과한 관문 147건에 새 판정을 돌렸다. 커밋이 맞아 통과 94건, 견줄 커밋이 없어 적고 진행 49건, 그때의 커밋을 찾지 못함 2건, 멈췄을 것 2건. 멈췄을 것은 위의 1건과, 검토는 그 커밋으로 통과했지만 판정이 기록에 옮겨지기 전에 손으로 병합된 1건이다(뒤의 것은 문제가 아니었다. 새 규칙에서는 검토 보고를 처리하면 풀린다). 충돌을 풀어 합친 정상 병합이 잘못 멈춘 경우는 없었다.
- 시험 758/758(이전 747 + 새 묶음 `trust` 11. 여섯 묶음을 함께 돌려 169초, 그때 장비 load 29~40). Python 3.9.25에서는 마지막 문서·시험 손질 전의 코드로 759건 가운데 1건이 떨어졌다: 배경 실행기 시험이 장비 부하 때문에 동시 실행을 줄여서였고, 시험이 부하를 따로 읽게 고친 뒤에는 떨어지지 않았다.
- 고친 것을 하나씩 되돌린 사본에서 새 시험이 떨어지는지 봤다: 승인 확인 4건 · 잠금 놓기 1건 · 모듈 미리 불러 두기 2건 · `flaky_never` 1건 · 통합 브랜치 옮기기 1건. 마지막 것은 처음에 잡지 못해 시험이 커밋을 끼워 넣는 시점을 고쳤다.
- 이식성 점검 0건(`tests/compat.py --strict`). 실제 Python 3.9로 .py 46개를 컴파일한 것은 이번이 처음이다.
- v0.34.1을 깐 임시 저장소를 이 판으로 올렸다: 바뀐 경로 12개, 합칠 파일 없음, 올린 뒤 현황·계획·배경 줄·DAG 점검이 돌았다.
- **확인하지 못한 것:** GitHub Actions는 아직 한 번도 돌지 않았다(푸시해야 돈다). macOS의 회귀 시험. 실제 현장에서 긴 관문이 도는 동안 키트를 올리는 것(시험은 짧은 흉내로 봤다).

## 72. v0.35.1: CI 첫 실행에서 나온 이식성 결함 (2026-12-17)
- 계기: v0.35.0을 푸시하고 처음 돈 GitHub Actions. Linux 작업은 모두 Python 설치에서 멈췄고(`ubuntu-latest`가 26.04로 바뀌었고 거기에는 Python 3.9가 없다), macOS는 이식성 점검과 `flow`·`trust` 묶음이 통과하고 네 묶음에서 23건이 떨어졌다.
- **원인:** 워크플로가 준 정리되지 않은 작업 폴더 경로(`…/../smoke`) 8건 · 시험 코드의 BSD `sed`·`wc` 차이 2건 · Python `http.server`가 포트를 잡은 뒤 자기 주소의 이름을 찾느라 멈추는 것 13건. 마지막 것은 대시보드 서버에도 있는 제품 결함이다.
- **원인을 확인한 방법:** macOS 장비가 없어 Linux 컨테이너(Python 3.9.25)에 같은 조건을 만들었다. 경로를 같은 꼴로 주자 같은 8건이 떨어졌고, 이름 찾기를 60초로 늦추자 `core`의 같은 4건과 대시보드 시험 9건이 떨어졌다(macOS와 8건이 같다). BSD `sed`는 흉내 내지 못해 코드로만 판단했다.
- 고친 뒤 세 조건(경로 · 느린 이름 찾기 · 빈칸을 붙이는 `wc`)을 한꺼번에 준 컨테이너에서 759/759. 이 장비의 Python 3.14로 `core`·`field1`·`trust` 416/416.
- 이식성 점검의 새 규칙은 v0.35.0의 코드에서 고친 두 곳만 잡는다.
- **확인하지 못한 것:** 실제 macOS에서 모두 통과하는지(다음 푸시의 CI에서 본다).
- **정정(v0.36.0):** 다음 CI에서 macOS `field1`의 대시보드 9건이 그대로 떨어졌다. 그 9건의 원인은 이름 찾기가 아니라 대시보드를 띄우는 `setsid` 명령(macOS에 없다)이었다. 위의 '같은 9건'은 Linux에서 다른 원인으로 같은 시험이 떨어진 것이었다(L-88). 이름 찾기를 고친 것은 `core`의 4건에는 맞았다.

## 73. v0.36.0: 가벼운 작업 · 묶음 관문 · 앞 작업 대기 (2026-12-18)
- 계기: 사용자 지적(간단한 작업도 검토·반복으로 오래 걸린다)과 실사용 프로젝트 둘의 요청(4차: 관문 줄 · 부분 시험 범위 · 슬롯 수 표시, Windows: 경로로 가르는 가벼운 길 · 품은 순서 · 역슬래시 경로). 수치는 현장 기록을 읽기만 해서 쟀다(DESIGN-NOTES 33.1).
- 시험 775/775(이전 758 + `trust` 6 + `core` 11). 여섯 묶음을 함께 돌려 146초. 새 시험: 가벼운 작업 세 등급과 빠지는 경우 · 앞 작업 대기와 다시 세우기 · 묶음 관문(통과 · 원인 가려내기 · 하나씩 · 바퀴 안 · 끔) · 배경 줄의 묶음 · 도중에 움직인 통합 브랜치에 다시 반영 · import로 고르는 사전 시험 범위 · 슬롯 수 표시 · `affected.py`.
- **새 시험이 잡은 결함(고친 뒤 통과):** ① 앞 작업 판정이 방향을 몰라 합쳐진 앞 작업도 뒤 작업을 기다렸다(서로 기다림) → 첫째 부모 줄기로 주인을 가린다. ② 묶음 관문이 원인 작업을 빼고 다시 묶을 때 자기가 쥔 관문 자리를 다시 기다리며 멈췄다. ③ 관문이 `light.py`를 거쳐 디스크의 `gate.py`를 다시 읽어, 도는 동안 키트가 바뀌면 판이 섞였다(v0.35의 잠금 시험이 잡았다). ④ 대시보드를 `bash serve.sh`로 띄우게 바꾸자 실행 권한이 없는 스크립트도 떠서 '뜨지 않으면 오류' 시험이 떨어졌다 → 적힌 명령 그대로 띄운다.
- 옛 시험은 시험 환경에서 두 기능을 끄고 돈다(`KIT_LIGHT=off` · `KIT_GATE_BATCH=0`). 견본 설정을 쓰는 옛 시험 18건이 검토를 건너뛰거나 관문을 묶어 떨어졌기 때문이다 — 결함이 아니라 옛 흐름을 보는 시험이다. 켜고 보는 것은 [kf13]의 새 시험이다.
- macOS 흉내: 실행하면 127로 끝나는 `setsid`를 PATH 앞에 두고 `field1` 153/153. 이식성 점검 0건. 모든 .py를 Python 3.9 문법으로 읽었다(이 장비에 3.9 인터프리터가 없어 실제 3.9 실행은 CI가 본다).
- **확인하지 못한 것:** 실제 현장에서 묶음 관문이 원인 작업을 가려내는 데 드는 시간(시험은 1초짜리 가짜 시험으로 봤다) · Windows에서의 가벼운 작업·묶음 관문(바퀴 안 묶음은 Linux에서 `KIT_GATE_SYNC=1`로 봤다) · 실제 macOS.

## 74. v0.36.1: 같은 메일을 바퀴마다 다시 처리하던 것 · Windows 예약 점검 · macOS 대시보드 내리기 (2026-12-18)
- 계기: 4차 실사용 프로젝트 마스터의 결함 보고. 회차 상한에 걸린 작업을 마스터가 `--accept`로 받기로 한 뒤에도, 다음 바퀴가 이미 판정한 검토 차단 보고를 다시 처리했다 — 회차 상한 보류가 다시 걸려 손으로 건 보류를 덮었고, 한 결정에 같은 선택지 메일 다섯 통·조사 워커 세 번·같은 결정 기록 두 건이 생겼다.
- **원인(현장 상태를 읽어서 확인):** `advance.py`가 처리한 메일 ID를 `sorted(done)[-1000:]`로 남겼다. ID는 무작위 16진이라 글자 순으로 뒤 1000개만 남고, 앞인 메일은 처리했는데도 기록에서 빠졌다. 현장 기록 1000개가 모두 되풀이된 메일 ID보다 글자 순으로 뒤였다. 그 메일이 받은편지함 창(최근 500통 · 24시간) 안에 있는 동안 바퀴마다 다시 처리됐고, 실적 기록에도 같은 판정이 바퀴마다 쌓였다. v0.12.0(2026-11-28)부터 있던 결함이다 — 현장에서 v0.36.0을 올리기 전에도 같은 되풀이가 기록돼 있다.
- 고친 것: 처리 기록은 지난 기록의 순서를 지키고 이번 바퀴에 처리한 메일을 뒤에 붙여 오래된 것부터 버린다(상한 `max(2000, 4 × 한도)`). 검토 보고는 그 투입 ID의 판정이 실적 기록에 있으면 다시 판정하지 않는다(`--message`로 콕 집으면 처리한다) — 처리 기록이 어떤 이유로 빠져도 같은 판정이 되풀이되지 않게 두 겹으로 막았다. '같은 계열 연속 차단'은 투입마다 마지막 판정 하나로 센다.
- 새 확인([kf13] replay): 글자 순으로 뒤인 처리 기록 2500개가 있는 상태에서 새 검토 보고를 처리하면 그 메일이 기록에 남고 다음 바퀴에 다시 처리하지 않는다 · 기록에서 그 메일을 지워도 '이미 판정했다'로 넘기고 실적 기록은 한 줄 그대로 · 같은 투입의 판정을 한 줄 더 적어도 범위 결정 줄이 서지 않는다.

### Windows에서 예약 점검이 한 번도 돌지 않던 것
- 계기: Windows 실사용 프로젝트 마스터에게 예약 점검을 시험해 달라고 부탁했다. `install --dry-run`은 '이미 등록됨'이었고, 실제로 도는지는 그쪽에서 확인할 길이 없었다. 짝 지은 Orca 서버의 예약 실행 기록을 읽었다(읽기만).
- **원인:** 최근 실행이 모두 `skipped_precheck`이고 사전 확인이 18~25ms 만에 1로 끝났다. 오류 출력은 cmd.exe의 '파일 이름, 디렉터리 이름 또는 볼륨 레이블 구문이 잘못되었습니다.' — 키트가 적은 명령은 `cd '<저장소>' && ORCA_CLI_COMMAND='<orca>' '<python3>' …`(POSIX 셸 꼴)인데, Windows의 Orca는 이것을 cmd.exe로 돌린다. 사전 확인은 할 일이 없을 때도 1로 끝나므로 실패와 정상이 같은 종료코드였다. 등록 뒤로 한 번도 돌지 않았고, 그 안에서 부르던 키트 새 판 확인도 돌지 않았다.
- 고친 것: Windows에서는 셸 문법 없이 `"<python>" "<저장소>\orchestration\tools\quota_watch.py" precheck --repo "<저장소>" --orca "<orca>"`로 적는다(`--orca`는 새 인자 — 환경 변수 대신). `install`은 이미 등록돼 있으면 명령이 이 OS에서 돌 수 없는 꼴일 때만 고친다(Linux에서는 경로가 달라도 손대지 않는다). 사전 확인은 시작할 때 시각을 남기고, `status`는 최근 실행 세 개의 상태·사전 확인 시간·오류 출력과 마지막 사전 확인 시각(간격의 세 배를 넘으면 '오래됐다')을 보인다.
- 새 확인 5건(core): Windows 꼴 명령(따옴표·`&&`·`VAR=값` 없음) · Windows에서 옛 꼴 등록을 고친다 · Linux에서는 고치지 않는다 · `status`가 cmd.exe 오류 출력과 마지막 사전 확인을 보인다 · `--repo`·`--orca`로 다른 폴더에서 환경 변수 없이 불러도 그 저장소와 그 Orca CLI를 쓴다.
- **확인하지 못한 것:** 고친 명령이 실제 Windows Orca에서 도는지(현장 마스터에게 `install` 뒤 `status`를 부탁한다). cmd.exe에서 `%`가 든 경로는 다르게 읽힐 수 있다.

### 검토 보고를 손으로 처리한 작업의 승인
- Windows 실사용 프로젝트에서 매니저가 검토 메일을 손으로 처리한 작업이 관문에서 '검토 판정 기록 없음'으로 멈췄고 `--approve`로 넘겼다. 판정을 적는 길(`models.py feedback <ID> pass --dispatch <검토 투입 ID>`)은 있었지만 메시지가 알려 주지 않았다. 이제 메시지가 그 작업의 마지막 검토 투입 ID로 명령을 보인다(flow 묶음의 `gate --ready` 확인에 더했다).

### macOS에서 대시보드를 내리지 못하던 것
- 계기: v0.36.0의 CI. Linux 일곱 작업과 macOS의 이식성 점검·`core`·`flow`·`field2`·`trust`·`update`가 통과했고, macOS `field1`은 9건에서 3건으로 줄었다(`setsid` 수정). 남은 3건은 모두 대시보드를 내리는 시험이었다.
- **원인:** `kit.py`가 PID 파일의 서버가 대시보드인지 `/proc/<pid>/cmdline`으로만 확인했다. macOS에는 `/proc`가 없어 서버를 못 찾고 내리지 않았다. 내린 뒤 기다리는 고리도 `/proc/<pid>`가 없으면 바로 끝났다. 뒤의 두 건은 앞 건이 서버를 남겨 이어 떨어진 것으로 본다.
- 고친 것: `/proc`를 못 읽으면 `ps -o command= -p <pid>`로 읽는다. 내린 뒤 끝났는지도 명령 줄로 본다. 신호 0(`os.kill(pid, 0)`)은 쓰지 않는다 — Windows에서 0은 Ctrl+C 이벤트라 이 길을 새로 타게 하지 않는다(Windows는 전처럼 서버를 찾지 못하고 내리지 않는다). 새 확인 하나: `/proc` 경로를 못 읽게 막은 상태에서 명령 줄을 `ps`로 읽고, 없는 pid는 빈 값이다.
- 시험 782/782(위 세 가지를 합친 판). 다른 `/proc` 사용(`kitlib`의 메모리·inotify·프로세스 시작 시각)은 이미 대체 경로가 있다.
- **확인하지 못한 것:** 실제 macOS에서 세 건이 사라지는지(다음 CI). 뒤의 두 건이 앞 건 때문이라는 것은 추정이다. 메일 되풀이 수정을 현장에 올린 뒤 실제로 되풀이가 멎는지(현장 마스터에게 확인을 부탁한다).

## 75. v0.36.2: 좁은 검토 뒤의 보완을 관문이 다시 검토하라고 하던 것 (2026-12-18)
- 계기: Windows 실사용 프로젝트. `flow.light.review: once`인 작업이 좁은 검토에서 막히고 보완 r1이 끝나자, 관문의 승인 확인이 '마지막 검토 뒤에 보완 투입이 있다(다시 검토 전)'로 멈췄다. 명세상 once는 보완 뒤 다시 검토하지 않는다. 매니저가 `--approve`와 까닭으로 넘겼다.
- **재현:** 새 확인([kf13] once)으로 두 길을 돌렸다. advance가 보완 보고를 처리하는 길은 v0.36.1에서도 '좁은 검토 뒤 보완'으로 가벼운 승인을 적고 병합했다. 보완 보고를 처리하지 않고 관문을 바로 부르는 길은 rc 7로 현장과 같은 문구를 냈다. 현장 매니저가 보고를 손으로 처리했다고 본다(같은 현장의 다른 작업도 검토 메일을 손으로 처리했다) — 현장 기록으로 확인하지는 않았다.
- 고친 것: 승인 기록이 없고 검토 통과도 아니면, 관문이 `light.classify`로 지금 브랜치 끝을 판정한다. 검토를 건너뛰는 등급(코드 변경 없음 · 작은 코드 변경 · `review: skip`인 배포되지 않는 경로)이면 승인, `once`인 배포되지 않는 경로는 마지막 검토의 판정이 실적 기록에 있고 그 뒤에 보완·재투입이 나갔을 때만 승인이다. 기록하지 않고 그 확인에서만 쓰며, 관문 기록에 '관문이 판정'으로 남긴다.
- 새 확인(trust 1건, 여섯 경우): advance가 처리한 보완 → 병합 · 관문을 바로 부른 보완 → 병합(관문 기록에 '좁은 검토 뒤 보완'·'관문이 판정') · 막힌 커밋 그대로(보완 전) → rc 7 · 판정 전의 검토 → rc 7 · 보완이 배포되는 코드를 건드림 → rc 7 · 코드 변경 없음을 관문에 바로 → 병합.
- 시험 783/783.
- v0.36.1 CI: macOS `field1`이 3건에서 2건으로 줄었다(`--stop --tailnet`이 통과 — `ps`로 명령 줄을 읽는 수정이 맞았다). 남은 2건은 가짜 `systemctl`로 systemd 유닛을 흉내 내는 `--persist`와 그 뒤의 `--force`다. systemd는 macOS에 없어 macOS 사용자에게 닿는 길은 아니다. 실패 출력이 남지 않아 원인을 못 봤다 → 두 확인이 떨어지면 kit.py 출력과 유닛 로그를 보이게 했다(다음 CI에서 본다).
- **확인하지 못한 것:** 현장에서 그 작업이 실제로 어느 길로 관문에 갔는지(현장 마스터에게 물었다). 보완 투입이 아직 도는 중에 관문을 손으로 부르면 그 시점의 브랜치 끝을 판정한다 — 손으로 부르는 쪽이 끝났는지 본다는 전제다(`--approve`와 같다).

## 76. v0.36.3: 업그레이드할 때마다 작업 명세가 충돌하던 것 (2026-12-18)
- 계기: 4차 실사용 프로젝트 마스터. 그 프로젝트는 빌드·시험을 저장소의 스크립트로 바꿔 `kit.yaml`과 작업 명세에 적었다. 작업 명세 템플릿은 설치 당시 답변(다른 명령)으로 렌더링되어, 키트가 그 줄을 고칠 때마다 충돌했다.
- **원인:** `upgrade_plan`이 이름 · 메인 브랜치 · 원격 · 보호 브랜치 · 모듈은 `kit.yaml`에서 다시 읽으면서 빌드·시험 명령은 설치 답변을 그대로 썼다. 3방향 병합의 기준(설치 당시 렌더링)은 그 답변으로 되살리므로, 프로젝트의 명령 줄은 '사용자 수정'이 되고 키트의 같은 줄 변경과 겹쳤다.
- 고친 것: 두 명령을 `kit.yaml`에서 읽어 렌더링한다. 기준은 지금 값으로 sha가 맞지 않으면 설치 당시 답변으로 그때의 원본을 찾고(sha 확인), 찾은 그 원본을 지금 값으로 다시 렌더링해 쓴다 — 명령을 `kit.yaml`대로 고친 줄은 사용자 수정이 아니게 된다. 적용하면 설치 기록의 답변도 `kit.yaml` 값으로 남아 다음 판부터는 바로 맞는다.
- 새 확인 3건(core [9]): 설치 뒤 `kit.yaml`과 작업 명세의 명령을 바꾼 프로젝트에서 키트가 그 줄을 고치면 자동 병합 · 적용 뒤 작업 명세에 `kit.yaml`의 명령과 키트의 새 줄이 함께 있고 손대지 않은 통합 명세도 `kit.yaml`의 명령 · 다시 미리보기에 작업 명세가 없다. 고치기 전 코드로는 세 건 모두 떨어졌다.
- macOS CI의 남은 2건(systemd 흉내 `--persist` · `--force`): v0.36.2에서 넣은 진단은 `check`가 출력을 버려 보이지 않았다. 진단을 파일로 남기고 확인 뒤에 들여 써서 로그에 보이게 했다(이 장비에서 떨어지는 확인으로 출력이 보이는 것을 봤다).
- 시험 786/786. 이식성 점검 0건.
- **확인하지 못한 것:** 그 프로젝트의 실제 설치 기록으로 미리보기를 돌려 보지 않았다(현장 마스터에게 적용 전 미리보기를 부탁한다).

## 80. v0.38.2: 매니저 Run 묶음 · 매니저 교체 · 결함 수정 (2026-12-22)
- 계기: 실사용 프로젝트 둘의 12-18~12-19 피드백. 한 프로젝트는 매니저 터미널 ID가 바뀐 뒤 작업 Run 알림이 새 터미널에 닿지 않아 매니저가 약 20시간 깨어나지 못했다(배경 결과 16건·메일 17건이 쌓이고 워커 0). 범위는 두 모델(서로 다른 회사)에게 따로 검토받아 정했다.
- **바퀴의 묶음 확인(`advance.tick_binding`):** `run-current`가 비었고, `run-show --full`의 `coordinator_handle`이 이 터미널이 아니면서 살아 있지도 않을 때만 `[판단]`. 다른 Run(마스터)에 묶였거나 살아 있는 다른 터미널이 쥐었으면 조용하다. 스스로 `run-use`하지 않는다 — 재기동은 마스터 묶음도 풀어, 묶이지 않은 마스터가 바퀴를 돌다 작업 Run을 가져가면 매니저가 영영 받지 못한다.
- **예약 점검(`quota_watch.holder_lost`):** 바퀴는 매니저가 깨어 있어야 돈다. 사전 확인이 작업 Run을 쥔 터미널이 `terminal list`에 없으면 알림을 작업 Run이 아니라 마스터 Run에 question으로 보낸다(그 줄이 맨 앞). 확인하지 못하면(조회 실패) 아무것도 하지 않는다.
- **swap:** 닫을 대상 = 띄우기 전 `run-show`의 `coordinator_handle` + 앞 dispatch의 터미널(재기동 뒤 낡을 수 있다). 이 터미널과 새 매니저의 터미널은 빼고, 이미 없는 것은 건너뛰고, 닫은 뒤 `terminal list`로 확인한다. 기동 보고는 새 dispatch의 터미널(`worker-show`)이 보낸 것, 그 터미널을 아직 모르면 이번 교체 뒤에 앞 매니저가 아닌 쪽이 보낸 것.
- **drive.py:** 시작(그리고 바퀴마다) `ensure_bound` — 묶였으면 그대로, 살아 있는 다른 터미널이 쥐었으면 rc 3, 아니면 `run-use`. 이 터미널은 drive 전용이라 가져가도 되는 경우다.
- **결함 수정:** `accept()`가 `limits`에 `lim[:200]`(카드와 같은 길이 — 추적표 중복 거르기) · `gate.git`이 `-c core.quotePath=false`(경로를 내는 호출 전부), `split()`으로 나누던 두 곳은 줄 단위로 · `slot.sh`의 작업 ID는 브랜치의 마지막 마디에서 `-rv`·`-retry-`·`-handoff-` 꼬리를 떼고 대문자로, 지정 순서와 현황 정렬도 대소문자 무시 · `CREDIT_RX`('out of credits' 등)를 한도 문구 둘에 · `env_retry`를 단독 관문·묶음 관문·통합 시험이 같이 쓴다(통합 시험의 `{module}`은 통합 브랜치 이름의 뒤 마디).
- 새 확인 9건: field1 5(swap 둘 · drive 둘 · 바퀴 묶음) · core 2(예약 점검 끊김 · 살아 있음) · field2 2(한글 경로 · Orca 브랜치 지정 순서). trust `envreset`에 통합 시험 두 경우를 더했다.
- **하지 않은 것:** 예약 점검이 대신 묶기(`run-use --from`) — Orca가 밖에서 부른 `--from`을 받는지, 재기동 뒤 `coordinator_handle` 값을 시험 Run에서 먼저 확인한다. 그래서 마스터와 매니저가 둘 다 닫혀 있으면 이번 판도 알림을 받을 사람이 없다. 통합 시험 기록 위치(워크트리마다 생김)는 연결된 워크트리 설치를 같이 봐야 해 미뤘다. 화면 글로 멈춤을 판단하지 않는 것은 절차 한 줄만 넣었다(Orca의 `lastOutputAt`이 이 장비에서 비어 있다).

## 79. v0.38.1: 계정 전환 뒤 계정 확인 창 (2026-12-19)
- 계기: 5차 실사용 프로젝트의 마스터가 보낸 KF-27(키트 v0.38.0, Claude Code 2.1.353). 계정을 바꾸자 그 장비의 Claude 세션 8개(다른 프로젝트 3개 포함)가 'This session belongs to another account' 창에서 멈췄다. 이 장비의 Claude Code 2.1.353 실행 파일에 그 창 문구와 `CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG`가 들어 있는 것을 확인했다.
- **정지 점검:** `turn_stop`이 화면 끝 30줄에서 그 창 문구를 먼저 찾고(`account_match`), errored escalation의 Last output도 본다. 사용량 조회가 '한도 정지'로 잡은 워커도 화면을 한 번 더 봐서 창이면 '계정 확인 창'으로 바꾼다. 이 워커는 `quota_stalls`에서 빠지고 `quota_switch.py`가 넘기지 않는다(줄만 보인다). 예약 점검(`quota_watch`)도 이 줄로 깨운다.
- **한도 정지 확인:** `quota_stalls`가 캐시(5분)로 정지를 찾았고 캐시가 60초보다 오래됐으면 한 번 새로 읽어 다시 판정한다(`routing.quota_age`). 정지가 없을 때는 새로 읽지 않는다.
- **`account_check.py`:** Claude 설정 폴더(`~/.claude` · `CLAUDE_CONFIG_DIR` · Orca 계정 폴더)마다 settings.json env를 본다. Orca의 설정 동기화는 env를 옮기지 않아 폴더마다 넣는다. 도는 Claude 세션은 Linux `/proc`(comm `claude`, 같은 사용자)에서 작업 폴더로 프로젝트를 묶고, 그 밖에서는 `ps`로 수만 센다. `--enable`은 없는 곳에만 넣고 다른 키는 그대로 둔다. 설치(`machine_check`)·현황은 없으면 한 줄로 '사용자에게 묻는다'를 보인다(`status.account_dialog_check: false`로 끈다).
- **하지 않은 것:** 무거운 실행 감싸개(`run_logged.sh`·`slot.sh`)를 워커 세션과 떼어 띄우기(제안 5)는 구조 변경이라 이번 판에 넣지 않았다. 세션을 시작한 계정에 묶는 것(제안 6)은 Orca 쪽 기능이다.
- 새 확인 2건(trust): `account_check`(폴더별 상태 · `--enable` 미리 보기와 적용 · 다른 키 보존 · 세션 묶기 · 안내 줄) · 정지 점검(화면과 메일의 창 → 계정 확인 창, 한도 정지·확인 창 대기보다 먼저 · 대화 속 긴 인용은 받지 않음 · 캐시 확인은 오래된 캐시일 때만).
- **확인하지 못한 것:** 그 설정으로 창이 실제로 뜨지 않는지(그 프로젝트가 다음 계정 전환 때 본다). 실제 창이 떠 있는 Orca 화면 꼴(`terminal.tail`)은 문구만 맞춰 봤다.

## 78. v0.38.0: 관문 병목 — 작업마다 전체 시험을 통합 시험으로 (2026-12-18)
- 계기: 실사용 프로젝트 셋의 피드백 143건 분류와 한 프로젝트의 3일 실적(작업 110 · 병합 88)을 두 모델(서로 다른 회사)에게 따로 검토받았다. 둘 다 느린 원인을 검토가 아니라 시험으로 봤다: 관문의 시험 시간 중앙값이 나흘 사이 1 → 25 → 54 → 84 → 87분, 장비 1분 부하 중앙 31(코어 24), 같은 통합 브랜치의 관문은 하나씩 돌아 관문 대기 평균 82분. 병렬로 워커를 늘려도 관문 줄이 그대로라 번 시간을 다 썼다.
- **관문 시험 좁히기:** `gate_scoped(cfg, dst)` — 통합 브랜치(main이 아님)이고 `flow.gate.test_scope`가 affected(기본)이면 `run_one`의 관문도 사전 시험과 같은 `pretest_scope`를 쓴다. 가벼운 작업(tool·docs)·묶음 후보와 같은 코드는 전과 같다. 좁힌 명령이 시험을 돌리지 않으면 전체로 다시 돈다(사전 시험과 같은 받침).
- **통합 시험(`inttest.py`, `gate.py --full`):** 통합 브랜치 끝에서 build·전체 test·smoke. 사전 시험 자리(`<브랜치>.cN`)에서 돌아 그 브랜치의 병합 관문을 막지 않는다. 결과는 kit.db kv `inttest`(sha·rc·ok_sha·due). 세우기는 `advance.py --tick`(배경 줄이 켜진 곳만): 끝이 마지막 통과에서 움직였고 마지막 시작에서 `full_every_min`분이 지났을 때. 움직인 커밋이 코드가 아니면 돌리지 않고 통과로 적는다. 떨어진 끝은 움직일 때까지 다시 돌지 않는다. 결과는 배경 줄의 `full` 종류로 받아 실패면 [판단]. main 보호는 두 곳: main으로 가는 관문은 늘 전체 · 모듈 게이트 명세(`integration-spec.md`)는 `--full`이 0이어야 한다.
- **묶음 관문(검토 지적):** 후보는 모두 합친 상태만 시험하고 작업마다 하나씩 반영한다 — 중간에 멈추면 통합 브랜치에 시험하지 않은 상태가 남는다. 시험 전에 알 수 있는 멈춤(`batch_unready`: 상태·보류·범위 막음·승인·묶음 밖 앞 작업)은 후보에서 뺀다. 그래도 멈추면 `inttest.mark_due`로 통합 시험을 바로 세운다. 한 번에 반영하는 길(시험한 후보 커밋을 그대로 반영)은 작업마다의 기록·상태 전이를 다시 짜야 해 이번에 하지 않았다.
- **묶음 크기:** `kitlib.gate_batch(cfg, waiting)` — 같은 브랜치 대기가 `batch`보다 많으면 `batch_max`(8)까지.
- **v0.37.0 회귀 되돌림:** `auto_pretest_cmd`의 '같은 줄' 규칙이 한 프로젝트의 `test.sh`(인자를 검사한 뒤 넘김)를 놓쳐 사전 시험이 매번 전체(평균 46분)가 될 뻔했다. 그 프로젝트에는 적용 전에 보류를 알렸다. 파일 안에 함께 있으면 받는다는 v0.36 규칙으로 되돌리고, 틀린 짐작은 `no_test_output` 받침에 맡긴다.
- **`.orca-kit/`:** `light.docs_set`에 늘 넣는다(`relandable`·통합 시험·가벼운 작업 판정). 관문 도중 키트를 세 번 올리자 main 관문이 rc 4로 버려졌다(검토자가 현장 기록에서 찾음).
- CI: trust `t_lock`은 동시 실행 1(CI)에서 T-18이 `gate/.lock`을 먼저 기다리는 것을 못 봤다 → 두 잠금 모두 본다. `tests/smoke.sh`에 `KIT_SMOKE_PART_MIN`(CI 30분): 묶음이 넘기면 마지막 출력과 도는 프로세스를 남기고 끝낸다(macOS field1이 40분 제한에 걸려 로그 없이 취소됐다).
- 새 확인 1건: trust `inttest`(관문 좁히기 · test_scope full · 묶음에서 보류 작업 빼기 · 묶음 후보 좁히기 · `--full` 통과/이미/실패와 그 사이 반영 · 코드 아닌 이동 · 간격 · 떨어진 끝 다시 안 돎 · 현황 줄 · 바퀴가 배경 줄에 세우고 [판단] · `gate_batch` 키우기 · `.orca-kit/`). `auto_pretest_cmd` 확인의 다른 줄 `"$@"` 사례는 받는 쪽으로 옮겼다.
- **확인하지 못한 것:** 실제 프로젝트에서 좁힌 관문 + 통합 시험이 처리 시간을 얼마나 줄이는지. 통합 시험이 떨어질 때 원인 반영을 찾는 일은 매니저 판단에 남는다(자동 되돌리기 없음). macOS field1 멈춤의 원인은 다음 CI 로그로 본다.

## 77. v0.37.0: 5차 실사용 프로젝트 피드백 여섯 건 (2026-12-18)
- 계기: 5차 실사용 프로젝트(컨테이너 안 빌드·시험, 키트 v0.32.3)의 매니저가 `kitfeedback.py`로 남긴 KF-01~06. 키트 담당이 그 장비에서 피드백 파일을 직접 읽었다.
- **KF-05 정리가 원자료를 지웠다:** `worktree_sweep`은 `git status --porcelain`(추적·추적 안 함)만 보고 깨끗하면 지웠다. git이 무시하는 `out/` 아래 실물 녹화는 보지 않았다. 이제 `cleanup.keep_ignored`에 드는 무시 대상을 지우기 전에 `kept_dir`로 옮기고(미리 보기에 수를 보인다), 옮기지 못하면 지우지 않는다. `cleanup_worker.sh`도 같은 길(`worktree_sweep.py --keep`)을 탄다.
- **KF-04 `--accept`가 검토 없이 관문으로:** 회차 상한을 닫는 결정인데 검토 투입이 0건인 작업도 받았다. 검토 투입이 없으면 rc 2로 검토를 먼저 내라고 하고, `--force`일 때만 닫는다. 결정 주체는 `--by`(카드·이벤트·의사결정기록).
- **KF-03 사전 시험이 경로를 받지 않는 스크립트에 경로를 넘겼다:** 판별이 파일 어딘가의 `pytest`와 `"$@"`만 봤다(그 스크립트의 `"$@"`는 컨테이너로 넘기는 줄에 있었다). 이제 같은 줄이어야 한다. 그리고 좁힌 명령이 시험 결과 하나 없이 떨어지면(rc 2 사용법) 기준 비교로 가지 않고 전체로 다시 돌린다 — 전에는 기준도 같은 명령으로 떨어져 '통합 브랜치가 원래 깨져 있다'(rc 5)로 판정했다.
- **KF-02 조사 워커의 구독 판정:** `ask.pick`이 진행 중 워커를 Orca에 묻지 않아 tasks.yaml로 어림했다(현황 2/4인데 상한 4로 거부). `launch.live_dispatches`로 센다. 거부 문구가 안내하던 `--agent`를 `advance.py --investigate`가 받고, 라우트 이름은 그 에이전트·모델로 푼다(`launch.sh --agent`도). '조사에 codex가 오르지 않는다'는 검토 라우팅 후보의 문제라 이번에 다루지 않았다.
- **KF-06 heavy 순서:** `slot.sh`의 차례는 부류 → 온 시각뿐이라 마스터가 정한 순서를 손으로 지켰다. `<이름>.order`(작업 ID 목록)를 두고 같은 부류 안에서는 그 순서가 온 시각보다 앞선다. 기다리는 쪽은 차례가 바뀔 때 몇 번째·바로 앞을 적고, `status.py`의 대기 목록·슬롯 줄도 같은 차례로 보인다.
- **KF-01 관문 컨테이너가 옛 경로를 마운트:** 키트는 그 컨테이너를 모른다. 대신 rc 127인데 명령 파일이 관문 워크트리에 있으면 '구현 실패(rc 1)'가 아니라 환경 불일치로 판정하고, `flow.gate.env_reset_cmd`가 있으면 한 번 돌린 뒤 다시 시도한다(없으면 rc 6 [판단]).
- macOS CI(v0.36.3)의 남은 실패: field1의 systemd 흉내가 서버를 `nohup … &`로 띄웠는데 CI에서 pid 파일이 생기지 않았다(추정: `nohup`이 떼어 내지 못하고 끝남) → Python `start_new_session`으로 띄운다. `--persist` 진단의 인자 번호가 하나씩 밀려 있던 것도 고쳤다. trust `t_lock`은 T-18을 띄우고 1.5초만 기다린 뒤 도구를 덮어써, 느린 장비에서 아직 모듈을 읽던 T-18이 'mixed versions'로 끝났다 → T-18이 관문 워크트리 잠금을 연 것(= preload 뒤 차례 대기)을 확인한 뒤 덮어쓴다. 키트 코드는 그대로다.
- 새 확인 8건: core 3(정리 미리 보기·옮기기, `--agent` 라우트 이름), field2 4(`--accept` 검토 0회, 좁힌 명령 rc 2 → 전체, `--investigate --agent`, `slot.sh --order`), trust 1(rc 127 환경 불일치 → [판단] / 재기동 뒤 병합). `auto_pretest_cmd` 확인에 다른 줄의 `"$@"` 사례를 더했다.
- **확인하지 못한 것:** macOS CI에서 두 실패가 사라졌는지는 이번 push의 CI로 본다. 그 프로젝트의 실제 컨테이너로 `env_reset_cmd`를 돌려 보지 않았다.
