# orca-orchestration-kit

AI 에이전트 다중 세션으로 소프트웨어를 개발하는 **오케스트레이션 하네스이자 워크플로 키트**다.
템플릿 저장소·제어 도구·Claude Code 스킬로 되어 있으며, 사람 1명과 AI 세션 수십 개가 함께 일하는 실전 프로젝트에서 검증한 운영 방식을 일반화했다.

- 세션 3계층 + 자율 루프: **마스터**(사용자 소통·결정) → **자율 운영 루프(`drive.py`) · 예외 전담 판단 세션(`judge-spec.md`)** (또는 상시 매니저) → **작업 세션**(요구사항 1개 = 세션 1개)
- 작업 DAG와 웨이브: W0 기획·유사 오픈소스 조사·계약 → G-0 기반 머지 → W1 요구사항(병렬) → W2 모듈 통합 → W3 체계 통합. `guarantees`·`out_of_scope`·`counterexamples`를 투입 전에 점검
- 결정론적 전이·병합 관문: `advance.py`가 구현 통과 → **검토 전 사전 시험(`gate.py --check`)** → 독립 교차 검토 → **세션 재사용 보완(`--terminal`)** → **사전 충돌 정렬(`gate.py --plan`)·원스톱 병합 관문(`gate.py`)** 을 평시 조율 토큰 `0`으로 실행
- SQLite 상태 저장소(`store.py` · `kit.db`): 작업·투입·검토 판정(dispatch 연결)·한도 전환·이력·루프 상태를 한 트랜잭션으로 관리하고, 텍스트 파일(`tasks.yaml`·`state/*.tsv`)은 Git 커밋용 내보내기이자 사람이 직접 고치는 창구로 양방향 동기화
- 모델 자동 라우팅(`routing.py`): 구독 CLI(Claude·Codex·Antigravity·Grok)의 Terminal-Bench 품질·적정 배치(Right-sizing)·주간 여유 한도·동시 부하·실적·작업 폴더 신뢰 확인 창(`flow.auto_trust`)을 반영해 배정하고, 한도 정지·필터 중단 시 `quota_switch.py`로 진행분을 보존해 다른 구독으로 이어받기
- 단일 HTML 대시보드(오프라인, 작업 보드), 실행 격리 모듈(선택), 검토 단계 모듈(선택), 10작업 대칭 A/B 실증 스위트(`benchmarks/ab_prove/`)
- 배경 줄(`jobs.py`): 병합 관문과 사전 시험을 자율 루프 밖에서 돌린다. 통합 브랜치가 다른 병합은 함께 돌고, 시험 자리는 관문 → 사전 시험 → 워커 순으로 준다. 실행기가 바뀌어도 도는 일은 이어받는다
- 커밋에 묶인 승인(`approval.py`): 검토한(또는 마스터가 받기로 한) 바로 그 커밋만 병합한다. 그 뒤에 검토하지 않은 구현 커밋이 붙었으면 관문이 멈추고 다시 묻는다
- 배포: Claude Code 플러그인 마켓플레이스(자동 업데이트) 또는 심볼릭 링크. 프로젝트에 깔린 키트도 새 판을 스스로 받거나 알린다([2.4](#24-프로젝트에-깔린-키트의-자동-업데이트))

버전: **v0.38.2** (2026-12-22) · 라이선스: [Apache-2.0](LICENSE) · 회귀 시험: `tests/smoke.sh` (806건 · macOS에서는 Linux /proc 전용 4건이 빠진다) · 이식성 점검: `tests/compat.py`

---

## 1. 개념도

### 1.1 세션 3계층과 자율 운영 루프
```
 사용자
   │  방향·제약·결정
   ▼
 마스터 세션 ───────────── 사용자와 소통 · 결정 · 지시. 저장소에 쓰지 않는다. 구현하지 않는다
   │   ▲
   │   └── run:<마스터 Run> 메일함 ◄── 보고·질문 (사용자 결정이 필요한 것만 위로)
   ▼ send --to run:<작업 Run>
 작업관리 계층 (L0) ────── 두 가지 운영 방식 중 선택 (구현하지 않는다)
   │   ├─ 자율 루프 (drive.py): 정해진 전이(advance)·투입(launch)·관문(gate)·고아 재조정·
   │   │  주기 감시를 토큰 0으로 실행. 비정형 예외만 단발 판단 세션(judge-spec.md)에 위임 → requests.jsonl
   │   └─ 상시 매니저 (MANAGER.md): worker-abandon 후 메일함 운영. 직접 판단·투입·병합
   ├─ L1 모듈 통합 세션 ×모듈 수 ─ 모듈 게이트 때 뜬다(req 병합은 gate.py 자동 관문). 모듈 스모크·머지 거부 권한 (상시 운영: flow.l1_launch: standing)
   └─ L2 요구사항 세션 ×N ──────── 요구사항 1개 = 작업 1개 = 세션 1개 = 브랜치 1개 = 워크트리 1개
```

### 1.2 브랜치
```
 main ◄──────────── int/common ◄── W0 작업(F-xx)          머지: --no-ff, 첫 줄 [작업ID] / [G] / [L0]
  │  ▲                                                    rebase·force push 금지
  │  └──── int/<모듈 A> ◄── req/<ID> ◄── L2 세션           하위는 상위를 merge로 따라간다
  │  └──── int/<모듈 B> ◄── req/<ID>
  └ 머지 주체: int/* → main 매니저, req/* → int/<모듈> L1 통합 세션 또는 gate.py(자동 관문)
```

### 1.3 웨이브
```
 W0 기획·계약·공통 기반 ► G-0 기반 머지 ─► W1 요구사항(병렬) ─► W2 모듈 통합 ─► W3 체계 통합
 F-00a 기획             int/common → main  req/<ID> ×N          I-<모듈>(모듈 게이트, S-01 종단
 F-00b 유사 오픈소스     int/<모듈> 생성     deps 풀린 것부터     req마다 점진 머지)    S-02 확장·검증
       조사·반영
 F-01 계약/인터페이스
 F-02 공통 라이브러리
 F-03 골격·빌드
```

---

## 2. 빠른 시작

### 2.1 설치

**A. 플러그인 마켓플레이스 (사용자용, 권장)**: 이 저장소에 push된 새 커밋을 자동으로 받는다. `<owner>/orca-orchestration-kit`은 이 저장소의 GitHub 주소(소유자/이름)로 바꿔 쓴다.
```
/plugin install orca-orchestration-kit --marketplace <owner>/orca-orchestration-kit
```
Claude Code 2.1.275 이전이면 두 단계로 한다:
```
/plugin marketplace add <owner>/orca-orchestration-kit
/plugin install orca-orchestration-kit@orca-kit
```
- **자동 업데이트는 한 번 켜야 한다.** `/plugin` → Marketplaces → `orca-kit` → auto-update 켜기. 켜면 세션을 시작할 때 새 커밋을 받는다. 켜지 않았으면 `/plugin marketplace update orca-kit`으로 받는다. 팀 플랜 관리자는 managed settings의 `extraKnownMarketplaces`에 `"autoUpdate": true`로 모두에게 켤 수 있다.
- **버전:** `plugin.json`에 `version`을 두지 않았다. 그래서 커밋마다 새 판으로 본다(버전을 올리지 않아도 갱신된다).
- **Orca 프로필:** Orca는 계정 프로필마다 Claude 설정 폴더가 따로다. 마스터로 쓸 프로필마다 한 번씩 설치한다.
- **스킬 이름:** 플러그인 스킬은 `/orca-orchestration-kit:orca-orchestration-kit`이다. "orchestration kit init"처럼 말로 불러도 된다.
- **프로젝트 파일은 따로 올라간다:** 여기서 자동으로 바뀌는 것은 스킬과 키트 본체다. 각 프로젝트에 깔린 `orchestration/`은 그 프로젝트의 `kit_update.py`가 맡는다([2.4](#24-프로젝트에-깔린-키트의-자동-업데이트)).
- 비공개 저장소로 바꾸면 사용자 머신에 git 자격 증명이 저장돼 있어야 한다(`gh auth login` → `gh auth setup-git`).

**B. 심볼릭 링크 (키트를 고치는 사람용)**: 이 저장소를 직접 받아 링크를 건다. A와 함께 쓰면 스킬이 두 번 잡히므로 하나만 쓴다.
```bash
./install.sh --dry-run          # 어디에 걸리는지 확인
./install.sh                    # Orca 프로필: $ORCA_CLAUDE_CONFIG_DIR/skills/  · 일반 Claude Code: ~/.claude/skills/
./install.sh --dir ~/.claude/skills   # 경로 직접 지정
./install.sh --uninstall
```
링크라서 이 저장소를 `git pull`하면 스킬도 바로 최신이 된다.

필요: Python 3.9 이상 + PyYAML, git, flock(`slot.sh` 동시 실행 제한 — Linux는 util-linux, macOS는 `brew install flock`. 없으면 제한 없이 돌고 정지 점검이 알린다), (실행 격리) docker·rsync·ssh. macOS 기본 `/bin/bash` 3.2·`/usr/bin/python3` 3.9에서 돈다(`tests/compat.py`가 확인). 모델 자동 라우팅은 쓸 구독 CLI(claude·codex·agy·grok), JEV 난이도 판정(선택)은 `TYPESAFE_API_KEY`.

### 2.2 새 프로젝트에 적용
Claude Code(마스터가 될 세션)에서: **"새 프로젝트를 오케스트레이션으로 시작"**, **"orchestration kit init"**, **"3계층 세션으로 개발"**.
스킬이 묻고 → 깔고 → W0 초안을 같이 만들고 → Orca Run·매니저를 띄운다. 직접 돌리려면:
```bash
K=skills/orca-orchestration-kit/scripts/kit.py
python3 $K init --target ~/src/my-app --name "내 앱" --slug myapp \
    --modules "api:API 서버:API,web:웹 UI:WEB" --review-preset none --run --dry-run   # 계획만
    # 원격 push가 배포를 일으키는 저장소: --git-remote ''(로컬 전용) 또는 --protected main(승인 필요 브랜치)
    # 키트 새 판을 받는 방식: --update-mode auto(기본) | notify(알리기만) | off
python3 $K init --target ~/src/my-app ...                                      # 설치
python3 ~/src/my-app/orchestration/tools/validate_dag.py --repo ~/src/my-app    # W0 초안 검증
git -C ~/src/my-app branch int/common main                       # W0 브랜치 (커밋 뒤)
python3 $K bootstrap --target ~/src/my-app --step hooks          # pre-push 훅(로컬 전용·보호 브랜치·배포 제한 파일)
python3 $K bootstrap --target ~/src/my-app --step master-run     # 마스터 Run
python3 $K bootstrap --target ~/src/my-app --step manager        # 매니저 워커 → 기동 보고를 기다린다
python3 $K bootstrap --target ~/src/my-app --step abandon --work-run <매니저 Run>   # 메일함 운영으로 전환
python3 $K bootstrap --target ~/src/my-app --step dashboard      # http://127.0.0.1:8765/
python3 $K bootstrap --target ~/src/my-app --step attach         # 새 마스터 세션이 기존 마스터 Run을 이어받을 때
python3 $K status  --target ~/src/my-app [--stall]               # 현황·정지 점검·메일함 미처리(메시지 ID)
python3 $K upgrade --target ~/src/my-app [--apply]               # 키트 새 버전을 손으로 반영(diff → 확인 → 적용, 3방향 병합). 평소에는 2.4절
```
`bootstrap`은 한 번에 한 단계다(`--step` 필수). 매니저 기동 보고를 받기 전에는 abandon하지 않는다.
`bootstrap`에 `--dry-run`을 붙이면 Orca 명령을 실행하지 않고 출력만 한다.

### 2.3 설치 후 일상 운영 (자율 루프 · 매니저)
```bash
# ── 자율 루프·자동 전이·병합 관문
python3 orchestration/tools/drive.py --create-run            # 메일함 대기 자율 루프(전이·투입·고아 재조정·주기 감시·예외만 단발 판단 세션)
python3 orchestration/tools/drive.py --dry-run               # 한 바퀴 실행 계획만 미리 보기(잠금·커밋 없음)
python3 orchestration/tools/advance.py [--dry-run]           # worker_done → 사전 시험 → 검토 → 보완 → 병합 관문 자동 전이
python3 orchestration/tools/gate.py --plan [--json]          # review 작업의 3방향 충돌 예측과 비겹침 병합 순서 미리 보기
python3 orchestration/tools/gate.py --ready                  # 검토 통과 기록이 있는 통합 대상 작업을 순서대로 병합·build·시험·merged
python3 orchestration/tools/gate.py --check R-API-001        # 통합 브랜치에 합친 상태로 build·test만 사전 점검(반영 안 함)
python3 orchestration/tools/gate.py R-API-001                # 지정 작업 단건·다중 병합 관문 실행

# ── 상태 저장소·DAG·투입·현황
python3 orchestration/tools/store.py status                  # SQLite 상태 저장소(kit.db) 표별 행 수·텍스트 파일 일치 점검(rebuild · export)
python3 orchestration/tools/status.py [--stall]              # 현황·투입 가능·메일함 미처리·정지 점검(범위 결정·긴 명령·확인 창·한도 정지)
python3 orchestration/tools/validate_dag.py                  # DAG·보장(guarantees)·범위 밖(out_of_scope)·반례(counterexamples) 검증
python3 orchestration/tools/task_status.py R-API-001 ready   # 상태 변경 · 보류(--hold "사유" / --unhold)
orchestration/tools/launch.sh R-API-001 R-WEB-001            # 선행·신뢰 폴더 확인 → 자동 라우팅 → 렌더링 → task-create → worker-start
orchestration/tools/launch.sh --review R-API-001             # 구현 검토(보고서 브랜치 req/R-API-001-RV, 2회차부터 effort 자동 하향)
orchestration/tools/launch.sh --retry 지적.md --suffix r1 R-API-001  # 보완 투입(가능하면 앞 구현 워커 터미널에 이어 붙이기)

# ── 모델 라우팅·한도 전환·지표·정리
python3 orchestration/tools/models.py plan                   # 투입 가능 작업의 구독·모델·effort 배분 미리보기(route <ID> · discover · stats)
python3 orchestration/tools/models.py quota                  # 구독별 잔여 한도(Orca 집계)와 라우팅 영향(소진 제외·페이스 벌점·여유 가점)
python3 orchestration/tools/models.py feedback R-API-001 pass --dispatch <id>  # 검토 판정·차단 계열(--category) 기록
python3 orchestration/tools/models.py cooldown codex --min 120   # 사용량 한도·장애 구독 일시 제외(--clear로 해제)
python3 orchestration/tools/models.py bench [--aa]           # 품질 근거(Terminal-Bench, 선택 Artificial Analysis) 갱신
python3 orchestration/tools/models.py update [--check]       # 구독 CLI 업데이트 → 모델 목록·카탈로그 대조(launch.sh가 하루 한 번 자동)
python3 orchestration/tools/quota_switch.py [--dry-run]      # 한도 정지·필터 중단 워커 WIP 보존 → 다른 구독 이어받기(--due로 사전 확인)
python3 orchestration/tools/quota_watch.py install           # Orca 예약 실행: 10분마다 사전 확인, 한도·멈춤·빈 변수 rm 확인 창 자동 대응
python3 orchestration/tools/worktree_sweep.py [--apply]      # 끝난 워커 워크트리 안전 정리(launch.sh가 한 시간에 한 번 자동)
python3 orchestration/tools/metrics.py --since 14d --tokens  # 처리 시간·겹침 배수·재작업·자동 전이·작업별 토큰 지표
python3 orchestration/tools/usage.py --since 6h              # 세션 JSONL 기반 호출 수·문맥 크기·시험 비중 실측
python3 orchestration/tools/usage.py --growth                # 매니저 세션의 문맥을 키운 명령(결과 크기 순)
python3 orchestration/tools/digest.py R-API-001              # 작업 카드(회차·열린 지적·결정·다음 행동). '<ID>#H1'은 그 지적의 절, --head는 보고서 머리 칸, --forward로 마스터에 절 전달
python3 orchestration/tools/mail.py <msg_id>                 # 메일 한 건의 본문(새 메일 요약은 advance.py --tick 끝에 붙는다)
python3 orchestration/tools/look.py D-07                     # 결정·추적표·TBD·작업의 한 줄 조회
python3 orchestration/tools/howto.py '한도 정지'             # 절차 문서의 항목 하나
python3 orchestration/tools/harness.py [--keep '<남길 것>'|--apply|--measure]   # 세션에 깔리는 문맥(플러그인·스킬·MCP·시작 훅) 줄이기와 실측. 마스터가 남길 것을 정해야 켜진다
python3 orchestration/tools/kit_update.py [--check|--apply|--mode auto|notify|off]   # 키트 새 판: 지금 방식·새 판·기다리는 까닭 / 확인 / 적용 / 방식 바꾸기
python3 orchestration/tools/advance.py --investigate R-API-001 '<질문>'   # 조사 워커에게 사실 하나를 묻는다(매니저는 코드를 읽지 않는다)
python3 orchestration/tools/rec.py decide '<결정 한 줄>' --task R-API-001   # 의사결정기록에 행 추가 · rec.py rtm <REQ> --mark pass|partial
python3 orchestration/tools/task_status.py R-API-001 --add deps F-03    # 작업의 선행·보장을 검증한 뒤에 고친다
python3 orchestration/tools/jobs.py                          # 배경 줄(병합 관문·사전 시험): 도는 것·기다리는 것·받지 않은 결과
python3 orchestration/tools/gate.py --check --dry-run R-API-001   # 사전 시험이 무엇을 돌릴지(바뀐 모듈의 시험만인지, 전체인지와 그 까닭)
python3 orchestration/tools/worktree_sweep.py --test-tmp     # 쉬는 시험 임시 폴더(--apply면 지운다)
python3 orchestration/tools/task_status.py --new R-API-001b --from R-API-001 --title '…' --guarantee '…' --dep-of I-API   # 결정 → 후속 작업(부모에서 물려받는다. --set-guarantee · --note · --show)
python3 orchestration/tools/advance.py --extend R-API-001 --only H1,M1 --limits '<남기는 지적>'   # 회차 상한: 지정한 지적만 한 회차 더(마스터 결정)
python3 orchestration/tools/jobs.py --requeue R-API-001 [gate|check]   # 떨어진 병합 관문·사전 시험을 배경 줄에 다시 세운다
python3 orchestration/tools/gate.py --flaky                  # 흔들린 시험(떨어졌다가 따로 다시 돌려 통과한 것. 최근 7일)
python3 orchestration/tools/approval.py R-API-001             # 병합 승인: 승인한 커밋과 그 뒤에 붙은 것(관문 rc 7일 때)
python3 orchestration/tools/advance.py --accept R-API-001b --limits '<한계>'   # 회차 상한에 걸린 작업을 한계를 적고 병합(마스터의 답대로)
python3 orchestration/tools/archive_tasks.py                 # merged 작업을 tasks.archive.yaml로 분리
orchestration/tools/sync_main.sh [--all] [--push]            # int/common → main (체크아웃을 바꾸지 않음, 원격은 --push일 때만)
orchestration/tools/cleanup_worker.sh r-api-001 req/R-API-001 int/api  # 머지 직후 정리(3조건: 보고 완료·내용이 상위에 있음·변경 없음)
orchestration/tools/slot.sh test -- npm test                 # 워크트리 사이 전체 시험 동시 수 제한(빈 슬롯 우선)
orchestration/tools/run_logged.sh 300 /tmp/t.log -- pytest   # 시간 제한·SIGABRT 스택 덤프·프로세스 묶음 정리·한 줄 요약
python3 orchestration/tools/evidence_lint.py                 # 증적 위생(환경 변수 덤프·홈 경로·이메일·비밀값)
orchestration/tools/dashboard/serve.sh --orca                # 대시보드
```

### 2.4 프로젝트에 깔린 키트의 자동 업데이트
v0.34.0부터 설치본이 6시간에 한 번 키트 저장소의 `main`에 새 판이 나왔는지 본다. 무엇을 할지는 프로젝트의 `kit.yaml` `update.mode`가 정한다.

| 방식 | 새 판이 나오면 |
|---|---|
| `auto` (새로 설치할 때의 기본) | 하루(`delay_h`) 뒤, 조용할 때 스스로 적용하고 점검한다. 점검이 새로 떨어지면 모두 되돌린다. 커밋은 로컬에만 하고 push하지 않는다 |
| `notify` (`update.mode`가 없는 설치본) | 마스터에게 한 번 알린다. 적용은 마스터가 때를 골라 `--apply`로 한다 |
| `off` | 보지 않는다 |

```bash
python3 orchestration/tools/kit_update.py                    # 지금 방식 · 설치된 판 · 새 판 · 기다리는 까닭
python3 orchestration/tools/kit_update.py --apply            # 지금 적용(점검 · 되돌리기 · 키트 경로만 커밋)
python3 orchestration/tools/kit_update.py --mode auto        # 방식 바꾸기(auto | notify | off). 바뀐 kit.yaml은 커밋한다
```
- **조용할 때**란 도는 작업과 키트 도구가 없고, 메인 체크아웃이 기본 브랜치에 있고, 바꿀 파일에 커밋하지 않은 변경이 없고, 손으로 합칠 파일이 없을 때다. 늘 바쁜 프로젝트는 스스로 적용되지 않으니 `--apply`를 쓴다.
- 새 판을 보는 것은 자율 루프(`advance.py --tick` · `drive.py`)와 예약 점검이다. 쉬는 프로젝트는 다시 돌 때 받는다.
- 오케스트레이션을 `project.main_branch`가 아닌 브랜치에서 돌리면 `update.branch`에 그 브랜치를 적는다.
- `auto`는 키트 저장소의 `main`에 올라온 코드를 이 장비에서 돌린다는 뜻이다. 믿는 저장소에만 쓴다.
- v0.34.0보다 옛 설치본에는 이 도구가 없다. 처음 한 번은 키트 저장소에서 `python3 tools/kit_update.py --apply --repo <프로젝트>` 또는 `kit.py upgrade --apply`로 올린다. 판마다 할 일은 [`docs/UPGRADE-NOTES.md`](docs/UPGRADE-NOTES.md)에 있다.
- Windows는 파일 잠금이 없어 `auto`여도 알리기만 한다.

키트 시험: `tests/smoke.sh`(임시 폴더에서 돌고 Orca는 필요 없다. 여섯 묶음을 함께 돌린다 — 하나만: `tests/smoke.sh trust`, 모두 보이기: `-v`) · `tests/compat.py`. 푸시와 PR마다 GitHub Actions가 Linux·macOS에서 같은 것을 돌린다(`.github/workflows/test.yml`).

---

## 3. 모듈 목록

| 모듈 | 키트 경로 | 설치 위치 | 내용 |
|---|---|---|---|
| 세션 체계 | `templates/sessions/` | `orchestration/sessions/`, `orchestration/templates/` | `MASTER.md`, `MANAGER.md`(상시 핵심), `judge-spec.md`(예외 전담 판단 세션), `procedures/`(필요할 때 읽는 절차: 매니저 기동·운영, 검토, 병합 관문, 정지 점검, 멈춤, 채점), `worker-spec.md`(L2, 무인 세션 확인 창 금지·반례 시험 절), `integration-spec.md`(L1), `review-spec.md`(검토). 프로젝트 규칙은 `*.local.md` 덧붙임 |
| 자율 루프·전이·관문 | `tools/drive.py`, `advance.py`, `gate.py`, `approval.py` | `orchestration/tools/` | `drive.py`: 메일함 대기 루프·고아 워커 재조정(`_reconcile`)·내장 주기 감시(`watch_s`)·정형 요청(`requests.jsonl`) 검증 반영·판단 세션 시간 제한(`worker-stop`)·신뢰 확인 창 자동 우회. `advance.py`: 구현 통과 → 사전 시험(`gate.py --check`) → 검토 → 보완 → 병합 관문 자동 전이. `gate.py`: `git merge-tree` 사전 충돌 정렬(`--plan`)·검토 통과 일괄 병합(`--ready`)·사전 시험(`--check`)·관문 기록·반영. `approval.py`: 승인한 커밋과 합칠 커밋이 같은지 본다(`flow.gate.approval`) |
| 배경 줄 | `tools/jobs.py`, `slot.sh` | `orchestration/tools/` | 병합 관문·사전 시험을 실행기 하나가 여럿 함께 돌린다: 같은 통합 브랜치의 병합은 차례로, 관문을 사전 시험보다 먼저, 장비 부하가 높으면 줄인다. 설정이 바뀌면 다시 읽고, 키트를 올리면 도는 일을 이어받은 새 실행기로 바뀐다 |
| 키트 업데이트 | `tools/kit_update.py`, `scripts/kit.py` | `orchestration/tools/`, `.orca-kit/installed.json` | 새 판 확인과 `auto`·`notify`·`off`(2.4절). 프로젝트가 고친 파일은 3방향으로 합치고, 합치지 못하면 건드리지 않고 알린다 |
| 세션 문맥 줄이기 | `tools/harness.py` | `orchestration/tools/`, `.claude/settings.local.json` | 세션마다 깔리는 플러그인·스킬·MCP를 끈다. 마스터가 남길 것을 정한 뒤에만 켜진다(`--keep`) |
| 상태 저장소 | `tools/store.py` | `orchestration/tools/`, `orchestration/state/kit.db` | 작업·투입·검토 판정(`did` 연결)·한도 전환·이력·루프 상태를 SQLite 한 트랜잭션으로 관리(`kit.db`는 Git 미추적). 텍스트 파일(`tasks.yaml`·`state/*.tsv`)은 원자적 내보내기이자 사람이 직접 고치면 자동 들여오기. `store.py status \| rebuild \| export` |
| 작업 DAG | `templates/orchestration/tasks.yaml`, `checklist.md`, `tools/` | `orchestration/` | 스키마(`guarantees`·`out_of_scope`·`counterexamples`·`notes`·`limits`·`hold`·`agent/model/effort`), `checklist.md`(핵심 약속 점검표), `validate_dag.py`(반례·열린 약속 경고), `render_spec.py`, `launch.sh`(=`launch.py`, 보완 세션 재사용·신뢰 폴더 확인), `status.py`(정지 점검·범위 결정), `archive_tasks.py`, `task_status.py`, `worktree_sweep.py`, `cleanup_worker.sh`, `sync_main.sh` |
| 모델 라우팅 | `tools/routing.py`, `models.py`, `bench.py`, `model_catalog.yaml`, `bench_scores.yaml`, `quota_switch.py`, `templates/orchestration/models.yaml` | `orchestration/tools/`, `orchestration/models.yaml` | 구독(Claude·Codex·Antigravity·Grok)·모델·effort 자동 선택. Terminal-Bench 4.1 품질·적정 배치(차등 `cost`·과잉 스펙 절제)·`pool.work`·`min_effort`/`max_first_effort`·주간 여유 가점(`headroom_bonus`)·동시 부하 분산·실적 학습·교차 검토(`cross_review`)·작업 폴더 신뢰(`flow.auto_trust`) 반영. 선택: JEV 난이도 판정(`jev:`), CLI 자동 업데이트(`auto_update`), 한도 정지·필터 중단 이어받기(`quota_switch.py`), 예약 감시(`quota_watch.py`/`stall_watch.py`) |
| 운영 보호·지표 | `tools/` | `orchestration/tools/` | `slot.sh`(빈 슬롯 우선 동시 실행 제한), `run_logged.sh`(시간 제한·SIGABRT 스택 덤프·프로세스 묶음 정리), `evidence_lint.py`(증적 위생), `hooks/pre-push` + `install_hooks.sh`(로컬 전용·보호 브랜치·배포 제한 파일), `metrics.py`(처리 시간·겹침 배수·재작업·토큰), `usage.py`(세션 JSONL 문맥·토큰) |
| 구조·규약 | `templates/orchestration/README.md` | `orchestration/README.md` | 계층, 브랜치·머지, 웨이브, 쓰기 범위 소유권 표, 동시 실행, 완료 기준, 소통, 종료 정리, 상태 저장소 |
| 공통 규칙 | `templates/AGENTS.md`, `CLAUDE.md` | 저장소 루트 | 개인 이메일 금지, 배포 제한 파일 금지, 컨테이너 빌드, 무인 셸 명령(시간 제한·프로세스 정리), 쓰기 범위 밖은 ask |
| 문서 체계 | `templates/docs/` | `docs/` | 번호 폴더, 파일명·개정이력·보관 사본 규칙, RTM, TBD 관리대장, 증적 양식, 과정 기록 3종(프로세스·지표 / 의사결정 / 운영 이슈·교훈) |
| 검토 단계 (선택) | `templates/docs/review-stages/` | `docs/01~04_*`, kit.yaml | 프리셋 `defense`(SRR/SFR/PDR/CDR), `product`(REQ/SPEC/DESIGN/RELEASE). 이름만 바꿔 쓰기 가능 |
| 대시보드 | `tools/dashboard/` | `orchestration/tools/dashboard/` | 설정 기반 단일 HTML 생성기. 개요는 작업 보드(현재 웨이브, 구독·한도 칩, 접는 웨이브 × 모듈 격자, 모듈 거르기, 상태 열 카드에 배정 모델·투입 명령 복사), `serve.sh`, `snapshot.sh`, systemd user 서비스 예시, `tailscale serve` 사설망 공개 절차 |
| 실행 격리 (선택) | `tools/run/` | `scripts/run/` | 워크트리별 컨테이너 + 전용 네트워크, 격리 변수 훅, 원격 실행(rsync → 원격 컨테이너 → 결과 회수, 배포 제한 패턴 제외), GPU 지정, HEAVY 슬롯(flock), 지표 수집 |
| ROS 2 프로필 (선택) | `tools/run/profiles/ros2/` | `scripts/run/profiles/ros2/` | `ROS_DOMAIN_ID`·`GZ_PARTITION` 격리, setup 자동 source, colcon test 순차 |
| 스킬 | `skills/orca-orchestration-kit/`, `.claude-plugin/` | 플러그인 캐시(마켓플레이스) 또는 사용자 스킬 경로(링크) | `SKILL.md`(흐름 고르기·status·이어받기), `references/init.md`·`upgrade.md`, `scripts/kit.py` |
| 예제·벤치마크 | `examples/demo-project/`, `benchmarks/ab_prove/` | - | 데모 앱 적용 예(`examples/demo-project/`) 및 단독 세션 vs 키트 10작업 대칭 A/B 실증 스위트(`benchmarks/ab_prove/`, 숨은 50문항 채점) |

파일 배치의 정본은 [`kit-manifest.yaml`](kit-manifest.yaml)이다. `managed`는 키트 소유(upgrade 대상), `seed`는 한 번 깔고 프로젝트 소유다.
프로젝트별 값은 `orchestration/kit.yaml`(모델 라우팅 정책만 `orchestration/models.yaml`)에 있다(모듈, 웨이브, 경로, git 원격·보호 브랜치·배포 제한 패턴, 검증 단계, 검토 단계·검토 모델, 슬롯, Orca Run ID, 실행 격리, 대시보드).

연계(선택): 요구사항 세션 안에서 `claude-codex-workflow` 플러그인(Claude 기획 → Codex 구현 → Claude 검수)을 쓸 수 있다. 의존성은 아니다(SKILL.md '연계').

---

## 4. 실전에서 얻은 교훈 (일반화)

**세션 구조**
- **1 task = 1 session의 목적은 컨텍스트 관리다.** 코디네이터가 "직접 해"를 문구대로 받아 구현하면 컨텍스트가 비대해진다. 지시는 문구가 아니라 운영 원칙의 목적으로 해석한다. 코디네이터 컨텍스트에는 결과 요약만 남긴다.
- **사람과 대화하는 창구와 일을 돌리는 루프는 분리한다.** 한 세션이 겸하면 한쪽이 막힐 때 다른 쪽도 멈춘다 → 마스터/매니저 분리.
- **상시 세션은 작업 단위 워커와 생명주기가 다르다.** 상시 매니저를 워커로 두면 턴마다 '보고 없이 멈춤' 경고가 쌓인다 → `worker-abandon` 후 Run 메일함(`send --to run:`)으로 소통. 기존 Run은 `run-use`로 인수한다. 대기 경고는 무시한다.
- **장기 세션은 대화(터미널) 단위와 작업(디스패치) 단위가 다르다.** 보내기 전에 최신 디스패치를 확인한다. 닫힌 디스패치로 거부된 보고는 원문으로 처리한다.
- **사용자 결정만 위로 올린다.** 요구 해석·범위·비용·외부 선택만 사용자에게. 내부 인터페이스·기술 판단은 하위에서 끝내고 사후 보고한다.

**병렬 개발**
- **계약보다 먼저 기획과 유사 오픈소스 조사를 한다.** 비슷한 공개 프로젝트를 보지 않고 계약을 고정하면, 가져다 쓸 수 있는 것을 새로 만들거나 이미 알려진 구조 문제를 되풀이한다 → W0 초안의 `F-00a`·`F-00b`.
- **계약 우선이 병렬화의 전제다.** 인터페이스·공통 규약·모듈 골격(진입점까지)·쓰기 범위를 먼저 고정해야 세션 수십 개를 동시에 돌린다.
- **관례는 아는 즉시 하류 명세로 흘려보낸다.** 계약의 관례가 구현보다 늦게 정해지면 같은 워커에 보완이 여러 번 간다 → 투입 전 인계 사항(`specs/<ID>.extra.md`).
- **공통 결함은 한 곳에서 고친다.** 여러 워커가 같은 인프라 결함을 겪으면 각자 우회시키지 말고 인프라 작업으로 추가한다. 운영 도구는 결국 문제를 겪은 하위 세션의 보고에서 나온다.
- **통합 스모크가 단위시험의 빈틈을 메운다.** 입력 순서·타이밍 경합, 모듈 사이 약속 불일치, 측정 착시는 통합 단계에서만 드러났다 → L1에 머지 거부 권한.
- **'모의로 먼저, 실제로 다시'를 명시한다.** 인프라가 덜 됐을 때 모의 입력으로 진행하되 보고서·RTM에 '부분(모의)'을 숨기지 않는다(◐).

**자원과 격리**
- **세션 수가 아니라 무거운 작업이 병목이다.** 동시성 단위는 자원 종류별 슬롯(HEAVY, flock)이다. 한도는 2개씩 늘려 실측한다.
- **격리는 처음부터 넣는다.** 동시 시뮬 컨테이너의 토픽 혼선은 간헐적이라 늦게 발견되고 머지된 결과까지 재검증하게 만든다. 해시 기반 ID는 충돌한다 → 전용 네트워크. 같은 컨테이너 안의 병렬 시험도 섞인다 → 시험 기본 순차.
- **무거운 일은 원격으로, 로컬은 세션 호스트로.** 보낼 때 배포 제한 파일 패턴은 제외 목록에 넣는다.

**템플릿과 측정**
- **템플릿에 들어간 값은 복제된다.** 개인 이메일이 든 템플릿은 확인 프롬프트를 띄워 자율 실행을 멈췄다 → 공용 주소. 골격 코드의 결함(종료 경합)도 수십 곳에 복제됐다 → 처음부터 공용 도우미.
- **지연은 계기별로 나눠 잰다.** 서로 다른 입력의 시각을 섞어 재면 수십 배 과대 측정된다.
- **임계값은 실제 쓰일 데이터 분포에서 검증한다.** 합성 데이터로 정한 값이 실제 장면을 전부 '불가'로 판정한 사례가 있다.
- **모의 입력은 실제보다 많이 알 때가 많다.** 시나리오 시험의 데이터 흐름 전제(누가 무엇을 받는가)를 실제 구성과 대조한다.
- **스크립트 함정:** `tr` 문자 범위(`.-\n`이 범위로 해석), GPU 모델 번호(`3090`)를 장치 인덱스로 해석 — 키트 스크립트에 반영했다.

**관문·검토·대기 (v0.2, 상세는 [`docs/LESSONS.md`](docs/LESSONS.md) L-01 ~ L-13)**
- **main 머지 관문 = 범위 확인 → build → 전체 시험 → 체계 스모크.** 스모크는 기본 설정으로(덧씌움 금지) 돈다. 관문 체크아웃은 끝날 때까지 건드리지 않는다. 시뮬 관문은 실시간 비율·부하 기준 미달이면 PASS라도 무효다. 관문 도구는 전제 상태를 기다리고 실패 로그를 남긴다.
- **범위 확인은 실패하면 멈추게 쓴다.** `;`로 이은 확인은 출력만 하고 머지를 막지 못한다. 비ASCII 경로는 `core.quotePath=false`가 있어야 비교된다.
- **검토 보고서 브랜치는 기준 브랜치에서 만든다.** 대상 위에 커밋한 보고서를 머지하면 검토가 막은 코드까지 들어온다. 보고서는 경로만 가져온다.
- **코드 검토는 실행으로 재현되는 반례만 차단한다.** 설계 검토는 수렴 모양을 보고 마지막 좁은 검토로 닫는다. 같은 계열 지적이 반복되면 구조 수정, 그래도면 범위 축소를 사용자에게 묻는다. 결함 수정과 새 기능은 섞지 않는다.
- **끝난 작업 뒤의 일은 새 작업으로 낸다.** 실행 중 워커에 보낸 메시지는 후속 작업이 된다. '이어서 하라'를 보내면 양쪽이 서로를 기다린다. 대기 전에 실행 중 워커가 있는지 확인하고, 정지 점검으로 멈춘 이유를 한 줄로 분류한다. 마스터 보고는 `--to run:`.
- **큰 구현은 세션당 4묶음 안팎으로 쪼갠다.** 문맥이 모자라면 부분 완료 + 남은 목록으로 끝낸다.
- **무인 셸 명령:** `pgrep -f` 패턴은 자기 명령줄과 맞는다(pid로 기다린다). 변수 경로 rm은 `"${VAR:?}"`로 쓴다(훅 프롬프트에 멈추지 않게).

**효율·보호 (v0.3, L-14 ~ L-19, 두 번째 실사용 프로젝트)**
- **세션이 매번 읽는 문서를 작게 둔다.** 워커는 명세와 AGENTS.md만 읽는다. merged 작업은 보관 파일로 옮긴다(103KB → 8KB 실측). 절차는 필요할 때 여는 파일로.
- **전체 시험은 슬롯으로 제한한다.** 워크트리마다 동시에 돌리면 메모리가 부족해 IDE까지 죽는다.
- **원격 push가 배포를 일으키는 저장소는 로컬 전용으로 운영한다.** 명세가 `git push . HEAD:<브랜치>`를 쓰고 pre-push 훅이 막는다. 메시지 본문은 작은따옴표로(백틱이 실행된다).
- **증적에 환경 변수·홈 경로를 남기지 않는다.** 보고 전 `evidence_lint.py`.

**자율 전이·범위·저장소·신뢰 (v0.9 ~ v0.18, L-20 ~ L-24)**
- **정해진 전이는 LLM이 아니라 스크립트가 돌린다.** 상주 매니저가 메일마다 큰 문맥으로 깨어나면 조율 토큰이 절반을 넘는다 → `advance.py`·`gate.py`·`drive.py`가 정형 경로를 토큰 `0`으로 처리하고, 판단 세션은 비정형 예외에만 단발 기동한다.
- **검토 전에 시험하고, 보완은 앞 세션에 이어 붙인다.** 깨진 코드를 검토 세션에 보내는 낭비를 `gate.py --check`로 앞에서 막고, 보완은 코드를 이미 읽은 터미널(`--terminal`)에 이어 붙여 초기 문맥 비용을 줄인다.
- **약속(`guarantees`)과 정상 입력 반례(`counterexamples`)를 투입 전에 닫는다.** 열린 약속은 끝없는 검토 차단을 부른다 → 닫힌 보장 목록과 같은 계열 연속 차단 시 `hold`로 범위 결정을 위로 올린다.
- **상태 정본은 SQLite(`kit.db`) 한 트랜잭션으로, 텍스트는 내보내기·창구로.** 줄 단위 YAML/TSV 편집과 초 단위 시각 비교는 경합·파손을 만든다 → DB 트랜잭션 + 원자적 파일 교체 + `dispatch` ID 연결로 닫는다.
- **무인 워커가 확인 창에 멈추지 않게 앞에서 거른다.** 새 저장소 신뢰 창(`flow.auto_trust`·신뢰 목록 조회·창 정지 감지)과 빈 변수 `rm` 확인 창(`auto_deny_rm`)을 자동 감지·우회한다.

**문맥·처리량·스스로 바뀌기 (v0.24 ~ v0.35, L-26 ~ L-86에서 추림)**
- **일을 시작하기 전에 깔리는 문맥이 가장 크다.** 재어 보고 끈다. 다만 무엇을 남길지는 쓰는 쪽이 정한 뒤에 켠다(L-52 · L-82).
- **상시 세션은 읽은 만큼 계속 낸다.** 요약은 쓰는 쪽이 머리 칸에 한 번 쓰고, 읽는 쪽은 카드만 읽는다. 사실 확인은 조사 워커에게 맡긴다(L-38 · L-54 · L-59).
- **긴 일은 한 바퀴 밖에서 돌린다.** 줄은 부딪치는 것끼리만 세우고, 좁은 자리는 온 순서가 아니라 무엇을 푸는지로 준다(L-63 · L-66 · L-78).
- **고치기에는 상한이 있다.** 닿으면 한 번 더 고치지 말고 묻는다. 부하에서만 떨어지는 시험은 따로 한 번 더 돌려 가린다(L-65 · L-69).
- **오래 떠 있는 것은 설정을 다시 읽고, 일을 잃지 않고 바뀔 수 있어야 한다.** 결과는 띄운 쪽의 메모리가 아니라 그 일이 스스로 파일에 남긴다(L-77 · L-84).
- **승인은 작업이 아니라 커밋에 한다.** 확인한 것과 반영하는 것이 다르면 멈추고 다시 묻는다(L-85).
- **스스로 바꾸는 도구는 조용할 때만, 되돌릴 수 있게 움직인다.** 도는 도중에는 판을 바꾸지 않는다(L-60 · L-83).
- **받치지 못하는 기능은 켜진 척하지 않는다.** 꺼진 길로 돌리고 한 줄로 말한다(L-74).

---

## 5. 저장소 구조
```
README.md  LICENSE  install.sh  kit-manifest.yaml  VERSION
.claude-plugin/   plugin.json  marketplace.json   (플러그인 마켓플레이스 배포: 저장소 루트 = 플러그인)
templates/
  AGENTS.md  CLAUDE.md
  sessions/       MASTER.md  MANAGER.md  judge-spec.md  procedures/*.md  worker-spec.md  integration-spec.md  review-spec.md
  orchestration/  README.md  tasks.yaml  kit.yaml  models.yaml  checklist.md  state/  templates/{evidence.md, blocks/*.md}
  docs/           README.md  requirements/  evidence/  process/  review-stages/
tools/
  kitlib.py kitcfg.py store.py validate_dag.py render_spec.py task_status.py launch.sh launch.py
  status.py archive_tasks.py advance.py gate.py approval.py drive.py
  routing.py models.py bench.py model_catalog.yaml bench_scores.yaml quota_switch.py quota_watch.py stall_watch.py
  metrics.py usage.py digest.py hosts.py worktree_sweep.py cleanup_worker.sh sync_main.sh slot.sh run_logged.sh
  harness.py report.py mail.py look.py howto.py guard.py ask.py rec.py jobs.py kit_update.py
  setup.py handoff.py grade.py kitfeedback.py
  evidence_lint.py install_hooks.sh hooks/pre-push
  dashboard/      build.py serve.sh snapshot.sh dashboard.example.yaml README.md systemd/
  run/            run.sh run.conf.example cleanup_hook.sh metrics.sh README.md profiles/ros2/
skills/orca-orchestration-kit/   SKILL.md  references/{init,upgrade}.md  scripts/kit.py
tests/                           smoke.sh (회귀 시험: smoke/의 묶음을 함께 돌린다) · smoke/{lib,core,flow,field1,field2,update,trust}.sh · compat.py (bash 3.2·Python 3.9 이식성 점검)
.github/workflows/test.yml       푸시·PR마다 compat와 smoke (Linux·macOS)
benchmarks/ab_prove/             seed_project.py setup_ab.py hidden_eval.py compare_ab.py README.md RESULTS.md
examples/demo-project/           answers.yaml tasks·RTM·TBD·증적, specs/, dashboard/index.html, make_demo.sh
docs/                            VERIFY.md  DESIGN-NOTES.md  LESSONS.md  UPGRADE-NOTES.md
```

---

## 6. 버전·변경 이력

| 버전 | 일자 | 내용 |
|---|---|---|
| v0.38.2 | 2026-12-22 | **매니저가 알림을 못 받는 채로 멈추지 않게 한다.** 재기동·업데이트로 매니저 터미널이 바뀌어 작업 Run 묶음이 풀리면 바퀴(`advance.py --tick`)가 `[판단]`으로 `run-use`를 안내하고, 예약 점검이 작업 Run을 쥔 터미널이 죽은 것을 찾아 마스터 Run에 알린다. 매니저 교체(`--step swap`)는 작업 Run을 쥔 터미널을 닫고 닫혔는지 확인하며, 마스터가 먼저 읽은 기동 보고도 찾는다. `drive.py`는 시작할 때 작업 Run에 스스로 묶는다. 그 밖에 결함 수정: `--accept`로 받은 한계를 검토가 다시 막지 않음 · 관문이 한글 파일 이름을 따옴표 없이 읽음 · 지정 순서가 Orca 워커 브랜치에서도 작업 ID를 읽음 · 크레딧 소진을 한도 정지로 잡음 · 통합 시험·묶음 관문도 실행 환경 불일치면 재기동 명령을 돌림 |
| v0.38.1 | 2026-12-19 | **계정 전환 뒤 멈춘 Claude 세션을 알아본다.** 계정을 바꾸면 열린 Claude 세션이 'This session belongs to another account' 창에서 멈춘다. 정지 점검이 이것을 '계정 확인 창'으로 한도 정지보다 먼저 가려내고(한도 전환으로 넘기지 않는다), 캐시로 찾은 한도 정지는 새로 읽어 확인한다. `account_check.py`가 계정을 바꾸기 전에 이 장비에서 도는 Claude 세션(다른 프로젝트 것까지)과 확인 창 설정(`CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG`)을 보이고, 사용자가 정하면 `--enable`로 넣는다. 설치·현황은 설정이 없으면 켤지 물으라고 안내만 한다 |
| v0.38.0 | 2026-12-18 | **관문 병목을 푼다.** 통합 브랜치(int/…)로 가는 병합 관문은 바뀐 모듈의 시험만 돈다(`flow.gate.test_scope: affected`, 사전 시험과 같은 규칙). 전체 시험은 통합 시험(`gate.py --full <통합 브랜치>`)이 통합 브랜치 끝에서 `flow.gate.full_every_min`(60)분마다 배경 줄로 돌고, 떨어지면 그 사이 반영을 보이며 [판단]으로 올린다. main으로 가는 관문은 늘 전체 시험이고, 모듈 게이트는 main에 올리기 전에 `--full`이 통과해야 한다. 묶음 관문은 반영 단계에서 멈출 작업(보류·승인·범위·앞 작업 대기)을 후보에 넣지 않고, 그래도 중간에 멈추면 통합 시험을 바로 세운다. 줄이 길면 `flow.gate.batch_max`(8)까지 묶는다. v0.37.0의 사전 시험 판별 회귀를 되돌리고, 키트 업그레이드 기록(`.orca-kit/`)만 들어온 이동에는 관문을 다시 돌리지 않는다 |
| v0.37.0 | 2026-12-18 | **현장 피드백 여섯 건.** 워크트리 정리가 git이 무시하는 실물 원자료(`out/`·`data/`·녹화 파일)를 지우지 않고 `<git 공용>/orca-kit/kept/`로 옮긴다(`cleanup.keep_ignored` · `kept_dir`). `advance.py --accept`는 검토를 한 번도 받지 않은 작업을 닫지 않고, 결정 주체를 `--by`로 받는다. 사전 시험이 경로를 받지 않는 시험 명령에 경로를 넘기던 판별을 고치고, 좁힌 명령이 시험 결과 없이 떨어지면 전체로 다시 돌린다. `--investigate`의 동시 상한을 현황과 같게 세고 `--agent`를 받으며, `launch.sh --agent`에 준 라우트 이름을 에이전트로 푼다. `slot.sh --order <이름> <ID>…`로 무거운 자리의 차례를 정한다. 관문 단계가 rc 127인데 명령 파일이 워크트리에 있으면 실행 환경 불일치로 보고 `flow.gate.env_reset_cmd`를 돌린 뒤 다시 시도한다 |
| v0.36.3 | 2026-12-18 | **업그레이드할 때마다 작업 명세가 충돌하던 것.** 문서의 빌드·시험 명령(`{{BUILD_CMD}}` · `{{TEST_CMD}}`)을 설치 당시 답변으로 렌더링해, 설치 뒤 `kit.yaml`과 작업 명세의 명령을 함께 바꾼 프로젝트는 키트가 그 줄을 고칠 때마다 충돌했다. 이제 `kit.yaml project.build_cmd` · `test_cmd`(정본)로 렌더링하고, 3방향 병합의 기준도 그 값으로 다시 만든다 |
| v0.36.2 | 2026-12-18 | **좁은 검토(`flow.light.review: once`) 뒤의 보완을 관문이 다시 검토하라고 하던 것.** advance가 보완 보고를 처리하면 그 커밋에 가벼운 승인을 적지만, 매니저가 보고를 손으로 처리하고 관문을 바로 부르면 승인 기록이 없어 '다시 검토'로 멈췄다. 기록이 없으면 관문이 같은 규칙(`light.py`)으로 지금 브랜치 끝을 판정한다: 검토를 건너뛰는 등급이거나, 좁은 검토의 판정이 나고 그 뒤에 보완이 나간 배포되지 않는 경로 |
| v0.36.1 | 2026-12-18 | **같은 메일을 바퀴마다 다시 처리하던 것.** `advance.py`가 처리한 메일 기록을 ID 글자 순으로 정렬해 뒤 1000개만 남겨, 글자 순으로 앞인 메일이 기록에서 빠지고 받은편지함에 있는 동안 다시 처리됐다(현장: 마스터가 받기로 한 작업에 회차 상한 보류·조사·같은 질문이 2분마다). 처리한 순서로 남기고, 이미 판정한 검토 보고는 다시 판정하지 않으며, 같은 투입의 판정이 여러 줄이어도 한 번으로 센다. **Windows에서 예약 점검이 한 번도 돌지 않던 것:** Orca가 사전 확인 명령을 cmd.exe로 돌리는데 POSIX 셸 꼴로 적어 매번 구문 오류로 끝났다(사전 확인은 원래 1로 끝나 드러나지 않았다). Windows에서는 셸 문법 없이 적고, `install`이 등록된 옛 명령을 고치며, `status`가 최근 실행의 오류와 마지막 사전 확인 시각을 보인다. 검토 보고를 손으로 처리해 판정 기록이 없으면 승인 메시지가 적을 명령을 보인다. **macOS에서 대시보드를 내리지 못하던 것**도 고쳤다(`/proc`가 없으면 `ps`로 읽는다). [LESSONS](docs/LESSONS.md) L-89 · L-90 |
| v0.36.0 | 2026-12-18 | **간단한 작업은 가볍게, 같은 줄의 관문은 묶어서.** 구현이 통과하면 바뀐 경로와 줄 수만 보고 가른다(`tools/light.py`): 코드를 바꾸지 않은 작업은 검토·사전 시험 없이 관문으로 가고 관문의 시험도 건너뛴다 · 배포되지 않는 경로(`flow.light.paths`)는 좁은 검토 한 번과 빠른 시험 · 한 모듈 안의 작은 코드 변경은 `kit.yaml`에 줄 수를 적은 곳에서만 검토 없이 전체 시험. 승인은 판정한 커밋에 묶는다. 같은 통합 브랜치의 관문을 넷까지 한 후보에 합쳐 전체 시험을 한 번만 돌고, 떨어지면 원인 작업만 가린다(`flow.gate.batch`). 아직 병합되지 않은 작업의 커밋을 품은 작업은 관문이 기다렸다가 앞 작업이 병합되면 다시 선다(rc 9). 관문 도중 문서만 들어오면 다시 시험하지 않는다. 사전 시험을 import로 좁힌다(`flow.pretest.scope: imports`, `tools/affected.py`). macOS에서 대시보드가 뜨지 않던 원인(`setsid`)을 고쳤다 |
| v0.35.1 | 2026-12-17 | **CI 첫 실행에서 나온 이식성 결함.** 대시보드 서버가 시작할 때 자기 주소의 이름을 찾지 않는다 — 이름 풀이가 느린 장비(macOS에서 자주)에서는 포트를 잡고도 수십 초 동안 응답하지 않아 기동 확인이 실패했다. 이식성 점검(`tests/compat.py`)이 BSD `sed`·`wc`에서 다르게 도는 꼴을 잡는다. 시험 코드의 macOS 결함과 CI의 실행 환경(Python 3.9가 있는 Ubuntu 24.04)을 고쳤다 |
| v0.35.0 | 2026-12-17 | **검토한 커밋만 병합한다(외부 검토 반영).** 병합 승인(검토 통과 · 마스터의 한계 병합 · 직접 확인)을 커밋에 묶는다: 그 뒤에 검토하지 않은 구현 커밋이 붙었으면 관문이 멈춘다(rc 7, `approval.py`, `flow.gate.approval`). 통합 브랜치를 합친 병합과 증적 커밋은 받는다. 통합 브랜치는 확인할 때 읽은 값 그대로일 때만 옮긴다 — 마지막 순간에 들어온 커밋을 덮어쓰던 틈을 닫았다. 동시성·보안·무결성 시험은 다시 돌려 통과해도 흔들림으로 넘기지 않는다(`flow.gate.flaky_never`). 긴 시험이 도는 동안 업그레이드 잠금을 놓아 키트 적용이 관문을 기다리지 않는다. 회귀 시험을 여섯 묶음으로 나눠 함께 돌리고, GitHub Actions로 Linux·macOS에서 돌린다. [LESSONS](docs/LESSONS.md) L-85 · L-86 |
| v0.34.1 | 2026-12-17 | **배경 실행기를 바꿔도 도는 일을 잃지 않는다.** 관문·사전 시험이 pid와 종료 코드를 스스로 남기고, 새 실행기는 살아 있는 일을 이어받는다(종전에는 처음부터 다시 돌리고 두 번째에는 rc 97). 키트를 올려 실행기의 코드가 바뀌면 다음 바퀴가 실행기만 새로 띄운다 — 줄이 비기를 기다리지 않는다 |
| v0.34.0 | 2026-12-17 | **키트 자동 업데이트.** `kit_update.py`가 키트 저장소의 main에 새 판이 나왔는지 보고(6시간에 한 번, 바퀴를 붙잡지 않는 배경 프로세스), `kit.yaml update.mode`대로 한다: `auto`(새 설치의 기본) = 도는 작업이 없고 손으로 합칠 파일이 없을 때 적용·점검하고 키트 경로만 로컬에 커밋한 뒤 마스터·매니저에게 알린다. 점검이 새로 떨어지면 모두 되돌리고 그 판은 다시 시도하지 않는다. `notify`(칸이 없는 설치본) = 새 판마다 한 번 알린다. `--apply`로 사람이 부를 수도 있다. 나온 지 하루가 지난 판만 적용하고(`delay_h`), 키트 쪽에서 `auto_update: false`로 멈출 수 있다. 커밋하지 않은 개발 중인 코드는 깔리지 않는다. [LESSONS](docs/LESSONS.md) L-83 |
| v0.33.0 | 2026-12-17 | **시험 자리와 배경 줄의 처리량(실사용 프로젝트 피드백 첫 묶음) · 가벼운 하네스는 마스터가 정한 뒤에 켠다.** 시험 자리를 병합 관문 → 사전 시험 → 워커 순으로 준다(`flow.slot_age_min` 90분을 넘긴 대기는 관문과 같은 순위). 자리 수와 배경 실행기의 설정은 도는 중에도 다시 읽는다. `flow.tick.max_running`은 일하는 작업만 센다(관문·사전 시험만 기다리는 작업은 뺀다). 떨어진 시험은 그것만 통합 브랜치에서 돌려 가르고, 하나라도 새로 떨어졌으면 구현 실패다. 손으로 멈춘 시험은 결과로 남기지 않는다. 손으로 다시 세운 사전 시험은 지워지지 않고 '부분' 보고 뒤에도 검토로 이어진다. 설치·업그레이드는 플러그인·스킬·MCP·커넥터를 알아서 끄지 않고 후보(설명 · 최근에 쓴 횟수)를 보이며, 마스터가 `harness.py --keep '<남길 것>'`으로 정하면 켜진다(이미 쓰던 설치본은 그대로). [LESSONS](docs/LESSONS.md) L-77 ~ L-82 |
| v0.32.3 | 2026-12-17 | **Codex 모델 기본값 최신화 · 구현 후보에 Astra.** 새 설치의 구현 워커 후보(`routing.pool.work`)에 `codex-astra`를 더했다(Terminal-Bench 4.1 68.2%로 표의 1위). 카탈로그의 기본 ID를 `gpt-6.3-astra`·`gpt-6.2-sol`로 올렸다(종전 `gpt-6-astra`·`gpt-6.1-sol`. terra 6.1·luna 6은 지금도 그 계열의 최신이다). 라우팅은 원래 CLI 목록에서 계열의 가장 높은 판을 고르므로, 달라지는 것은 목록을 읽지 못할 때 쓰는 판이다. Terminal-Bench 표를 다시 받았다(점수 변화 없음). 카탈로그 키 없이 남은 투입 기록도 같은 계열이면 실적에 센다(종전에는 판이 오르면 옛 판의 실적이 빠졌다) |
| v0.32.2 | 2026-12-15 | **다른 실사용 프로젝트(Windows 11 · Git Bash)의 피드백 8건.** 보류(hold)된 작업은 검토를 통과해도 병합 관문에 세우지 않는다(`[판단]`으로 알림 — 종전에는 관문 길만 보류를 보지 않았다). 정지 점검이 작업 Run 메일함의 오래된 미처리 메일('매니저 메일 미처리')과 메일함 조회 실패를 줄로 올린다. 매니저 교체가 새 매니저를 마스터 Run에 띄우고(`worker-start --run`), 다른 Run에 붙었으면 두 Run에서 기동 보고를 기다린다. Windows: 자식 프로세스 출력을 UTF-8로 읽는다(cp949에서 메일함 조회가 통째로 실패하던 것) · `.sh` 도구를 Git Bash로 부른다(`KIT_BASH`) · 도구를 못 띄워도 바퀴가 끊기지 않는다 · 파일 잠금이 없는 장비에서는 배경 줄을 쓰지 않고 바퀴 안에서 돌리며 그렇게 알린다 · 지킴이 훅이 실행마다 하나씩 늘던 것 · 원격 탐침 스크립트의 줄 끝. **Windows 쪽은 판정 함수와 모의로만 확인했다(이 장비는 Linux).** `docs/LESSONS.md` L-73 ~ L-76 · `docs/DESIGN-NOTES.md` 28장 · `docs/VERIFY.md` 66장 |
| v0.32.1 | 2026-12-15 | **구독별 동시 워커 상한의 기본을 무제한으로(사용자 결정).** 동시 수는 한도를 재지 않는다 — 한도가 모자라면 그때 다른 구독으로 넘기거나 더 사거나 멈춘다(`routing.quota`). 새 프로젝트의 `models.yaml`은 `routing.max_concurrent: {}`. 이미 설치한 프로젝트는 적힌 상한이 그대로이므로 `setup.py --set concurrency=unlimited`로 푼다(한 구독만: `concurrency.<구독>=<수\|unlimited>` · 지금 값은 `setup.py`의 '구독별 동시 상한' 줄). 값 읽기를 한곳으로(`routing.concurrent_caps`: 적지 않음·빈 값·`unlimited`·음수는 무제한, `0`은 종전대로 '내지 않는다'). 전체 동시 수(`flow.tick.max_running`)·장비 정책·한도 처리는 그대로. `docs/LESSONS.md` L-72 · `docs/DESIGN-NOTES.md` 27장 · `docs/VERIFY.md` 65장 |
| v0.32.0 | 2026-12-14 | **결정을 실행하는 손일을 도구로(KF-58 ~ 61 · KF-51): 결정이 몰리는 시간에 매니저 수명이 절반으로 줄던 것을 푼다.** 결정 → 작업 변경을 도구 한 번으로: `task_status.py --new <새ID> --from <부모ID>`(부모에서 물려받고 검증한 뒤 부모 바로 뒤에 끼운다 · 통합 작업의 선행에 더하기 `--dep-of`) · `--set-guarantee` · `--note`(명세 '인계 사항' — `*.extra.md` 없이) · `--show`. 지킴이가 매니저의 `tasks.yaml`·`*.extra.md` 직접 열기를 알린다. 줄 편집이 여러 줄 목록 칸에서 파일을 통째 다시 써 주석을 지우던 것을 고쳤다. 회차 상한 질문에 셋째 답 '지정한 지적만 한 회차 더'(`advance.py --extend <ID> --only … --limits …` — 그 작업의 상한 +1 · 남기는 지적은 `limits` → 명세 '알려진 한계') · 조사 답의 지적 분류로 권고. 떨어진 시험만 한 번 따로 다시 돌려 통과하면 '흔들림'으로 적고 통과(`flow.gate.flaky_rerun` · `gate.py --flaky` · 현황 '흔들린 시험'), 떨어진 관문·사전 시험을 줄에 다시 세우기(`jobs.py --requeue`). 결정이 났거나 관문 줄에 선 작업은 '검토 반복'·'범위 결정 필요'에서 빠지고, 관문 실패는 '실패 n(ID)'로 멈춤과 갈라 보인다. 손 투입의 자리 대기를 다음 바퀴가 잇는다. 매니저 문맥을 파일별로 센다. 교훈 L-68 ~ L-71 |
| v0.31.0 | 2026-12-14 | **관문 처리량(KF-54 ~ 56): 줄 하나에서 하나씩, 사전 시험마다 전체 시험을 돌리던 것을 푼다.** 사전 시험은 바뀐 모듈의 시험과 늘 도는 시험(계약·공용)만 돌리고 전체 시험은 병합 관문에 둔다(`flow.pretest`. 어느 모듈에도 들지 않는 변경은 전체 · `gate.py --check --dry-run`이 무엇을 돌릴지 보인다). 관문 잠금을 통합 브랜치별로 나눠 서로 다른 통합 브랜치의 병합이 함께 돌고, 사전 시험은 시험 자리 수(`slots.test`)까지 함께 돈다(`flow.gate.parallel` · 사전 시험 워크트리 `<브랜치>.c1` …). 장비 부하가 코어 수를 넘으면 동시 실행을 줄인다(`flow.gate.load`). 현황에 '관문 처리(최근 1시간)'(대기·실행 시간, 검토 투입 수), 정지 점검에 '배경 작업 대기'. 깨우는 메일은 건너뛰지 않고 묶는다. 시험 임시 폴더: 메모리에 둔 `/tmp`면 디스크로 옮기고, 워크트리가 없어진 것·오래 쉰 것을 바퀴가 치운다(`worktree_sweep.py --test-tmp`) · 정지 점검 '임시 폴더 여유 적음'. 한도 문구에 주간·일간 한도. 교훈 L-66 ~ L-67 |
| v0.30.0 | 2026-12-14 | **긴 일을 바퀴 밖으로(KF-49 · 50 · 52): 매니저의 한 바퀴가 전체 시험에 20분씩 붙잡히던 것을 푼다.** 병합 관문·사전 시험은 배경 줄(`jobs.py`)에서 하나씩 돌고, `advance.py`는 기다리지 않고 투입·커밋·정지 점검으로 넘어간다. 끝나면 깨우는 메일이 오고 다음 바퀴가 결과를 받아 잇는다(`flow.gate_background`). 한 실행의 시간 상한(`flow.tick.max_minutes`) · 정지 점검 '바퀴 지연'·'배경 작업 지연'·'배경 결과 미수령'. 일시 용량 오류(`resource-exhausted`)는 한도와 갈라 같은 워커를 한 번 재개시키고(쿨다운 없음), 되풀이되면 넘긴다. 검토 회차 상한(`flow.max_rounds`: 기본 5 · 후속 작업 3): 닿으면 보완을 멈추고 조사 워커에게 물은 뒤 마스터에 '한계를 적고 병합 \| 보장 축소'를 묻는다(`advance.py --accept` · `--decide --narrow`). `rec.py rtm`은 표시가 그대로여도 한계를 적는다 · `task_status.py --add write_scope` · 메인 체크아웃의 git 구간 잠금. 교훈 L-63 ~ L-65 |
| v0.29.0 | 2026-12-14 | **매니저의 역할 경계(KF-44 ~ 48): 읽기 상한을 돌아가던 직접 조사와 손 편집을 대신할 길로 바꾼다.** 매니저 명세 맨 위에 역할 경계(소스·시험 로그·보고서 전문을 읽지 않고, 회차별 기준 파일을 쓰지 않는다). 조사 워커: `advance.py --investigate <ID> '<질문>'`이 읽기 전용 워커를 띄우고 답 한 줄이 `[판단]`과 작업 카드로 온다(`ask.py`). 지킴이: PreToolUse 훅 `guard.py`가 매니저 세션에서만 경계를 넘는 호출에 대신 쓸 명령을 알린다(`harness.guard: warn\|block\|off`). 회귀 신호: 요약 도구 밖에서 읽은 글·손으로 쓴 명세·도구 입력·시작 훅을 세션마다 재서 정지 점검('매니저 직접 조사')과 교체 기록에 남긴다. 업그레이드 잠금: `upgrade --apply`가 도는 `advance`·`gate`·`launch`를 기다리고(`--wait`) 그동안 새로 시작하는 도구는 물러난다 · 파일은 바꿔 끼운다 · 시험 요약이 실패 0인데 종료 코드가 0이 아니면 다시 돌리고 또 그러면 `[판단]`(rc 6). 훅 주입: `harness.py`가 세션 시작 훅(ai-memory)의 끄기 표식을 쓰고 남은 양을 잰다(`keep.hooks`). 장부 쓰기: `rec.py decide`·`rec.py rtm`, 병합 관문의 추적표 갱신(`flow.rtm_on_merge`), `task_status.py --add/--rm`(검증 뒤에 쓴다). 교훈 L-58 ~ L-62 |
| v0.28.0 | 2026-12-14 | **세션 문맥 비용 구조 개선(KF-41 ~ 43): 깔린 문맥·매번 읽히는 명세·읽는 글에 상한.** 가벼운 하네스: `harness.py`가 `kit.yaml harness.mode: lean`(기본)이면 메인 체크아웃의 `.claude/settings.local.json`(커밋되지 않는다)에 플러그인·사용자 스킬·동기화 스킬·사용자 MCP 서버·claude.ai 커넥터 끄기를 적는다(init·upgrade가 적용, `harness.keep`으로 남길 것 지정, `--measure`로 전후 실측. 실측 31.5k → 21.6k). 저장소와 워크트리에서 그 장비로 여는 모든 Claude 세션에 적용된다. 매니저 명세: 20.7천 자 → 4.4천 자(핵심만) + 절차 문서 셋(`manager-start`·`manager-ops`·`stall`)을 `howto.py '<찾는 말>'`로 항목 하나씩. 보고서 머리 칸(영문 YAML: 판정·지적·보장·남은 일)이 요약의 단일 원천이고 `evidence_lint.py`가 형식을 검사한다. 작업 카드(`state/cards/<ID>.yaml`)를 `advance.py`가 회차마다 덮어쓰고 `digest.py <ID>`는 카드만 보인다(`'<ID>#H1'`은 그 지적의 절, 기본 상한 1.5천 자). 에이전트끼리의 글은 짧은 영문(`project.agent_lang: en`, 판정 줄은 영문·한국어 둘 다 읽는다). `--tick`이 새 메일을 한 건에 한 줄로 붙이고(`mail.py <msg_id>`로 본문), `look.py`가 결정·추적표·TBD를 한 줄로 조회한다. 매니저 교체 기준이 기본선 기준(첫 호출 + `status.manager_context_grow_k` 130k)이 되고, 교체마다 기본 문맥·증가분 구성을 `state/manager_ctx.tsv`에 남겨 현황에 보인다. KF-41: `run_logged.sh`가 시험 임시 폴더를 워크트리마다 따로 주고(`PYTEST_DEBUG_TEMPROOT`), 병합 관문은 실패 0·임시 폴더 오류만이면 한 번 다시 돌린다. KF-42: `--tick` 워크트리 정리가 밀리면 수가 아니라 시간(20초)으로 자르고, 병합 관문이 merged 직후 그 작업의 워크트리를 치운다. 교훈 L-52 ~ L-57 |
| v0.27.0 | 2026-12-14 | **검토 회차·범위 결정 위임·워크트리 정리·상한 초과·장비 자원: 4차 실사용 프로젝트 피드백 셋째 묶음(KF-36 ~ 40).** 검토 회차(요구 9개 가운데 7개가 3 ~ 4회): 검토 명세에 전수 대조(차단 H를 찾아도 보장 항목을 끝까지, 계열 수 제한 없음, 이웃 경로) · 보완 명세에 '지적 줄만 고치지 않는다 — 같은 꼴의 이웃 경로'(보고서 '이웃 경로' 절) · 구현 명세에 '구현 전에 반례 목록'(보고서 '반례 점검' 절) · 2회차의 '앞 회차 누락' 표시 · 현황에 '검토 회차' 줄(끝난 작업 평균·분포·한 번에 통과 수, `status.py --json`의 `review_rounds`). 범위 결정을 둘로: 조이는 결정(기본 거부·허용 목록, 인터페이스·요구 문구·보장 그대로)은 매니저가 `advance.py --decide <ID> --note …`로 내리고 마스터에 status만(보류 해제·결정문을 붙인 보완 투입까지 한 번에), 줄이는 결정은 마스터 질문(`review.scope_decide`). 워크트리: `advance.py --tick`이 한 바퀴에 `cleanup.tick_sweep`(4)개씩 치운다 · merged 작업의 워크트리는 10분만 쉬어도 정리(`cleanup.merged_idle_min`) · `worktree_sweep.py --limit·--budget(기본 90초)·--brief` · 같은 워크트리의 후속 디스패치 터미널도 해제. 라우팅: 쓸 구독이 모두 동시 상한이면 **넘겨 내지 않고 기다린다**(`routing.overcommit: 0`, 전에는 상한 무시) — `advance.py`가 미뤄진 검토·보완을 대기 목록에 두고 다음 실행에 다시 낸다(현황 '자리 대기', 고아·전이 누락으로 올리지 않는다) · 넘겨 돌면 현황에 '(초과 투입)'. 장비 자원: inotify 인스턴스 사용률(`kitlib.inotify_usage`)을 설치 때 장비 점검과 정지 점검에(`status.inotify_warn_pct`, 80%) — 올리는 명령을 보이고 사용자에게 올리게 한다. v0.26.0의 `--step swap`·매니저 문맥 측정은 현장에서 확인됨(VERIFY 59절). 교훈 L-47 ~ L-51, 시험 557건 |
| v0.26.0 | 2026-12-14 | **매니저 수명·정지 점검 오탐·보완/검토 기계 결함: 4차 실사용 프로젝트 피드백 16건(KF-19 ~ 35).** 매니저의 한 바퀴: `advance.py --tick`이 전이 → 투입 가능한 작업 투입(`flow.tick.max_running`) → 상태 커밋(상태·명세 경로만) → 정지 점검을 한 번의 호출로. 교체: `handoff.py --note … --commit --send`(보류·결정 대기·최근 판단은 도구가 채운다) + `bootstrap --step swap`(띄우기·앞 터미널 닫기·기동 보고 확인·해제·답장을 한 번에). '매니저 문맥 큼'이 마스터 세션을 재던 것: 세션의 첫 글로 매니저·마스터·판단·워커를 가린다(`orca.manager_dispatch` 일치가 우선, `usage.py --roles`·`--role`·`--session`). '범위 결정 필요'는 결정 뒤 보완이 나가면 내린다(현황 '결정 반영됨'). L1 통합 세션은 모듈의 req가 모두 merged일 때 뜬다(`flow.l1_launch: gate` 기본, 예전 방식은 `standing`) · 대기 중인 상시 통합 세션은 구독 동시 상한에 세지 않는다 · 새 프로젝트는 `flow.auto_gate: true`. 보호 브랜치 push: 설치 질문 `--gate-push ask|auto`(`project.gate_push`), push 승인 대기가 다음 웨이브를 막지 않는다(`MASTER.md` 2.4 사전 승인). 기계 결함: `advance.py --dry-run`이 같은 계열 2회째에도 보완 투입을 보이던 것 · 계열 이름을 가운뎃점에서 자르던 것 · 멈춘 투입을 회차로 세던 것 · 보완의 로컬 기준 브랜치가 원격보다 뒤처져 옛 커밋에서 시작하던 것(`launch.py`가 당긴다) · 검토 2회차 명세에 `<ID>.review.extra.md`가 안 붙던 것(앞 회차 보고서 위치·보완 커밋 범위도 넣는다) · 검토 범위 확인이 원격 이름 기준이라 push를 미루는 저장소에서 매번 멈추던 것(갈라진 자리 기준) · `worktree_sweep.py`·`cleanup_worker.sh`가 로컬 메인에만 있는 커밋을 '기준에 없음'으로 보던 것. 명세: 막는 보장은 허용 목록(구현 명세·점검표 기본 항목·검토 권고) · 검토 반례 파일은 `repro_*` · '모든 유한 값' 경고. 쿨다운 줄에 이유·줄어든 슬롯. `kitfeedback.py`(피드백 번호를 잠금 아래에서 매긴다). 교훈 L-41 ~ L-46, 시험 527건 |
| v0.25.0 | 2026-12-14 | **운영 효율(왕복·수동 단계·오탐·문맥): 4차 실사용 프로젝트 피드백 18건.** 매니저 교체: `bootstrap --step manager --handover [--memo]`(작업 Run 인수 · 인계 메모 · 새 매니저가 뜬 뒤 앞 터미널 닫기), `--step abandon`은 `--work-run` 없이. 대시보드: `--step dashboard`가 포트 충돌을 피하고 응답까지 확인(`--persist` systemd 사용자 유닛 · `--tailnet` · `--stop`), `serve.sh`는 PID 파일·종료 시 자식 정리. 정지 점검: 워커 보고 직후의 틈을 '전이 중'으로(여유 `status.transition_grace_min`, 넘기면 '전이 누락'). 정리: 워커 브랜치가 상위에 들어 있는지를 내용으로 판정(원격 푸시 불필요, 해시가 달라도 됨) · merged가 되면 끝난 워커 터미널 해제. 문맥: `digest.py`(보고서 요약·절 전달) · `kitcfg.py --brief` · `usage.py --growth` · 매니저 명세의 통째 읽기 제거. 명세: 계약 수정 금지에 쓰기 범위 예외 · 골격 전 작업 `build: none` · 여유가 있으면 부분으로 끝내지 않기 · 구현이 있는 L0의 `guarantees` 경고 · 부분 완료 판단 줄에 워커 문맥. 그 밖: 매니저 기동·인계 보고를 `question`으로 · `project.restricted_allow` · F-00b가 이미 정한 결정을 거르고 '상호 의존'을 조합별로 풀기 · 호스트 대장의 역할(`role=`)·ssh 전용 호스트·`hosts probe`. 벤치 점수 갱신(Terminal-Bench 4.1에 GPT-6.3 Astra 68.2% 추가, 12-14 받음). v0.23.1(macOS·Python 3.9 하한)과 합침. 시험 488건. |
| v0.24.0 | 2026-12-12 | **현장 피드백 반영(3차 실사용 프로젝트, 3주 운영).** 결함: `launch.py`가 원격에만 있는 기준 브랜치를 그대로 넘겨 워커 기동이 실패하던 것(투입 전에 로컬 브랜치를 만든다) · `worktree_sweep.py`·`status.py`가 심볼릭 링크로 등록된 저장소에서 `repo_not_found`(`orca.repo` → 경로 → Orca 등록 목록의 실경로 대조) · `pre-push`가 키트 이전 커밋의 워크트리에서 push를 막던 것(메인 체크아웃의 설정으로 검사) · `evidence_lint.py`가 `id@1.1.3`·`mAP@0.5`를 이메일로 잡던 것 · `cleanup_worker.sh`가 호출한 루프의 표준 입력을 먹던 것 · `status.py`의 미처리 메일이 항상 0이던 것(Orca의 `inbox --full` 목록에는 처리 표시·`createdAt`이 없다 — 기본 목록에서 채우고 `created_at`도 읽는다). 점검: 현황 맨 위 '사용자 결정 대기'(`state/decisions_pending.md`), 정지 점검에 '상태 미갱신'(뒤 작업이 모두 merged인데 review·blocked·running)·'인터프리터 불일치'(워크트리 가상 환경의 인터프리터가 서로 다름, `kit.yaml env.python`)·'마스터 메일 미처리'(`status.mail_stale_hours`). 부하: `run_logged.sh`가 실행 중 최대 load를 남기고 `slot.sh --max-load N`이 시작을 미룬다, 통합 브랜치 병합의 부하 탓 헛실패 인정 기준(`merge-gate.md` 9 · `state/load_sensitive_tests.md`). 절차: 잠정 중단·재개(`procedures/pause.md`), 계정 전환·`/model`이 장비·계정 전체에 번지는 것(`MASTER.md` 2.2 · 한도 문구), 질문 창으로 마스터를 세워 두지 않기, 인터프리터·전역 도구 설치 금지(AGENTS.md). `launch.py`는 모델 없이 띄우면 알리고 `kit.yaml orca.model`을 쓴다(매니저 기동은 `orca.manager_model`). `advance.py`는 지난 실행 뒤에 온 보고를 하루가 넘었어도 처리한다. 교훈 L-26 ~ L-34. 시험판: `kit.py hosts`(호스트 대장·배치 제안, 읽기 전용). 한도 단계별 검토 모델 낮추기 자동화는 다음 후보(DESIGN-NOTES 17.3) |
| v0.23.1 | 2026-12-05 | **macOS 현장 결함 넷(v0.3.0 → v0.20.1 적용에서 drive.py가 돌지 못함).** (1) bash 3.2 + UTF-8 로캘에서 중괄호 없는 `$pid에`·`$n개`의 한글 첫 바이트가 변수 이름으로 읽혀 `set -u`로 죽던 것 — `run_logged.sh`가 시간 제한 때 명령을 죽이기 전에 rc 1로 끝나 명령이 계속 돌았다. `slot.sh`·`sync_main.sh`·`cleanup_worker.sh`까지 `${이름}`으로. (2) `drive.py`의 f-string 식 안 역슬래시가 Python 3.12 전에서 SyntaxError. 최소 판을 **Python 3.9**(macOS 기본)로 정했다(`kitlib.MIN_PYTHON`). (3) `worktree_sweep.py`·launch 한 시간 정리가 연결된 워크트리에서 `--repo path:<그 워크트리>`로 물어 repo_not_found — kit.yaml `orca.repo`, 없으면 메인 체크아웃 경로로 묻는다(상태는 도는 워크트리에). (4) drive 첫 실행이 시작점 0으로 지난 메일 전부를 판단 안건으로 올리던 것 — 첫 바퀴 시각을 시작점으로 잡고 `--dry-run`이 건너뛴 수를 보인다(`--replay`로 되살림, advance에는 `--since`). 원인을 찾다 드러난 것: Orca `inbox --full`의 `created_at`(ISO)·`read`를 읽지 못해 메일 나이 검사가 늘 꺼져 있었다(`kitlib.msg_epoch`·`msg_handled`). flock이 없으면 정지 점검에 '슬롯 제한 꺼짐'(`brew install flock`). 새 `tests/compat.py`(셸 `$이름`+비ASCII·bash 4 기능·`bash -n`·3.9 컴파일·3.9 긴 줄). `tests/smoke.sh`가 macOS에서도 돈다(GNU 전용 `cp --parents`·`sed -i`·`date -d`·`${x^^}`·`wc` 공백). v0.22.0·v0.23.0 위에 합치며 그쪽 새 시험의 GNU 전용 `sed -i`·`wc` 공백·bash 3.2가 못 읽는 `$( )` 안 heredoc의 백틱도 고치고 compat이 GNU 전용 옵션을 찾게 했다. 회귀 시험 373건(macOS에서는 Linux /proc 전용 4건을 빼고 369건) |
| v0.23.0 | 2026-12-05 | **문맥(토큰) 절감.** 비용은 호출 수 × 그때의 문맥이다. `launch.py`: `tasks.yaml`에 merged 작업이 `cleanup.auto_archive`(기본 15)만큼 쌓이면 보관 파일로 옮긴다(모의 실행: 112KB → 6KB). `status.py`: 저장소 루트의 상시 세션(매니저)의 지금 문맥이 `status.manager_context_warn_k`(기본 200)천 토큰을 넘으면 정지 점검이 '매니저 문맥 큼'으로 알린다(모의 실행의 매니저: 호출 1,680회, 호출당 평균 23만 토큰). `advance.py`: 보완 지시에 검토 보고서 전문 대신 판정·지적·재현과 충족이 아닌 대조 줄만 붙인다(`flow.retry_report: full`로 되돌림, 실제 보고서 38건에서 21% 감소). `usage.py --baseline`: 세션이 일을 시작하기 전에 깔리는 문맥(첫 호출)과 그것 × 호출 수가 합계에서 차지하는 몫 |
| v0.22.0 | 2026-12-05 | **독립 채점 단계.** `tools/grade.py`: 기준 커밋에서 자체 판정·증적·검토 기록·`orchestration/`·세션 지시문을 뺀 사본 브랜치(`grade/<시각>`, 부모 없는 커밋)를 만들고, 구현에 쓰지 않은 구독 가운데 라우팅이 한도 여유를 보고 고른 세션에 원 요구 문서와 그 사본만 주어 요구사항별로 판정하게 한다(충족·모의 충족·부분·미충족). 독립 구독이 없으면 멈춘다(`--allow-used`로 띄우면 '독립성 약함'이 남는다). `grade.py compare`가 채점 보고서와 자체 충족표를 번호로 맞춰 자체 기호가 더 높은 행이 있으면 종료코드 1. 절차 `procedures/grade.md`, 명세 `grade-spec.md`, 설정 `kit.yaml grade:`. 검토·구현 명세에 '원 요구 문장과 대조하고 쓰는 자리에서 켜 본다', 매니저 명세에 '보장을 좁히면 그 차이를 충족표 한계에 적는다'를 넣었다. 계기: 모의 실행에서 검토 121회를 거친 자체 충족표(충족 21)와 독립 채점(충족 5 · 부분 8)의 차이 |
| v0.21.0 | 2026-12-05 | **공고 모의 실행(작업 69건·투입 276회)에서 자동화를 멈추게 한 결함.** `gate.py`: 관문 워크트리를 저장소 `.git` 밖으로(기본 `~/.cache/orca-kit/gate/<저장소>-<해시>`, `flow.gate.worktree_root`·`KIT_GATE_ROOT`) — `.git` 아래에서는 vite가 모듈을 내주지 않아 web 시험이 항상 떨어져 병합 85건이 전부 수동이었다 · 체계 작업(`layer: L0`, `sys/<ID>` → main)을 관문 대상으로, 초기 `S-01`의 branch를 `sys/S-01`로. `advance.py`·`launch.py`: 보류(`hold`) 중인 작업에는 보완·검토를 자동으로 내지 않고 `--retry`도 막는다 · 투입 실패 원인(Orca가 거절한 이유)을 `[판단]` 줄과 `state/advance/launch-fail-<ID>.log`에 남긴다 · 사전 시험 명령을 실행하지 못하면(rc 126·127) 검토를 막지 않는다. `launch.py`: 고른 모델이 받지 않는 effort를 맞추거나 빼고, Orca가 거절하면 effort 없이 한 번 더(`claude-haiku`의 efforts를 비움). `status.py`·`quota_switch.py`: 사용량 조회에 안 나오는 한도(화면 문구로만 보이는 개인 한도)를 한도 정지로 넘기고 그 구독을 쿨다운 · merged 작업의 옛 오류 중단은 알리지 않는다. `kit.py bootstrap --step manager`: Orca에 등록되지 않은 저장소면 `orca repo add` 뒤 다시 띄운다 |
| v0.20.1 | 2026-12-01 | **v0.19.0~v0.20.0 검토 반영(Codex gpt-6.2-astra, 재현된 18건).** `gate.py`: 연결된 워크트리마다 관문 잠금이 따로 잡히던 것을 공용 잠금 하나로 · 기준 확인을 따로 둔 워크트리(`<관문 워크트리>.base`)에서 돌려 합친 상태의 산출물이 기준 결과를 바꾸지 않게 · 기준 결과의 키에 단계 이름을 넣고 실패 로그를 결과별로 보관. `setup.py`: 편집기를 YAML 원본 위치 기반으로 바꿔 따옴표 붙은 키·값 안의 `#`·null 부모·빈 맵·CRLF·파일 끝을 지킨다 · 동시 실행에서 값을 잃지 않고 파일 권한을 유지 · `--config`로 지정한 파일에 쓴다 · 두 파일 중 하나가 거절되면 둘 다 쓰지 않는다 · `--json`은 고칠 때도 JSON 하나 · 같은 명령 안의 마지막 지정이 이긴다 · effort가 모델 ID에 들어가는 판단 모델은 그 effort의 ID로 맞춘다 · `--dry-run`이 상태 파일을 만들지 않는다. `routing.py`: 영어 역할 낱말을 낱말 단위로 본다(airplane·planet이 기획으로 가던 것). `advance.py --message`: 오래된 메일도 다시 처리하고 없는 ID는 rc 1. `kit.py setup`: `--target`과 `--repo`를 함께 주면 거절. 회귀 시험 341건 |
| v0.20.0 | 2026-12-01 | **사전 시험의 기준선 확인.** 구현 '결과: 통과' 뒤의 사전 시험(`gate.py --check`)이 떨어지면, 통합 브랜치 단독으로 같은 단계까지 한 번 더 돌린다. 거기서도 같은 단계가 떨어지면 구현 탓이 아니므로 종료 코드 5로 끝내고, `advance.py`는 모델 실적에 실패로 적지 않고 보완·검토도 내지 않은 채 `[판단]`(통합 브랜치를 먼저 고친 뒤 `advance.py --message <메일 ID>`)으로 올린다. 전에는 통합 브랜치가 이미 깨져 있어도 워커 실적에 fail이 적히고 보완이 상한까지 나갔다. 기준 확인 결과는 (통합 브랜치 커밋, 명령)별로 남겨 같은 커밋 위의 다른 워커가 전체 시험을 다시 돌리지 않는다. 시간 제한·명령 실행 불가는 근거로 쓰지 않는다. 끄기: `flow.gate.baseline_check: false`. 병합 관문(반영하는 쪽)은 그대로다. 회귀 시험 321건 |
| v0.19.1 | 2026-12-01 | **명세·증적 양식 보강.** 공개 방법론(obra/superpowers)의 구현자·검토자 지시문과 대조해 빠져 있던 규칙을 넣었다. 구현 명세: 완료 판정을 항목으로 나눠 증적 보고서 '완료 판정 대조' 표에 항목마다 입증 시험을 적는다('시험 통과'만으로는 충족 근거가 아니다) · 하위 에이전트에게 구현을 나누거나 자기 작업을 검토시키지 않는다 · 명세에 없는 기능을 덧붙이지 않는다. 검토 명세: 완료 판정 항목별 명세 대조 표와 '추가 구현' 지적(실행 반례가 없으면 M) · 구현 보고의 해명으로 심각도를 낮추지 않는다. 기획(F-00a): 작업 초안마다 고칠 경로·주고받는 것의 이름과 형식·확인 명령을 적는다. 도구 동작은 그대로다. 회귀 시험 318건 |
| v0.19.0 | 2026-12-01 | **역할별 모델·effort 설정(`setup`).** 기획·구현·검토·판단 세션에 쓸 모델과 effort 범위를 설치 때든 진행 중이든 한 명령으로 보고 바꾼다. 기본은 모두 auto(라우팅이 작업마다 고른다). `orchestration/tools/setup.py`(스킬에서는 `kit.py setup --target <경로>`): 인자 없이 부르면 지금 값의 표, `--set work.model=claude-opus --set review.min_effort=high`로 바꾸고, 값에 `auto`·`--reset`으로 되돌리고, `-i`는 하나씩 묻는다. 값은 새 저장 형식 없이 기존 자리(`models.yaml` `routing.pin`·`min_effort`·`max_first_effort`·`objective`, `kit.yaml` `drive.judge`)에 주석을 지키며 그 줄만 고쳐 적고, 다시 읽어 의도한 값만 바뀌었는지 확인한 뒤에 쓴다. 라우팅에 **기획 역할(`plan`)**이 생겼다: 작업 항목 `phase: plan`(init의 F-00a·F-00b에 붙는다) 또는 제목에 기획·설계·조사가 있고 '구현'이 없는 작업. `plan`에 값이 없으면 구현(`work`) 값을 따르므로 설정하지 않은 프로젝트의 배분은 그대로다. `routing.pin`이 역할 키(`work`·`plan`)도 받고(보완·이어받기 포함), 고정한 모델은 `pool` 밖이어도 후보가 된다. 쓸 수 없으면(미설치·한도·쿨다운) 전처럼 그 투입만 자동. 회귀 시험 317건 |
| v0.18.5 | 2026-11-30 | **작업 폴더 신뢰 확인 창 대응.** 새 저장소에서 Grok 워커가 신뢰 확인 창에 멈춰 10분 뒤에야 시작 실패로 처리되고 그동안 뒤 작업이 묶이던 문제(v0.18.4 벤치). `launch.py`가 투입 전에 Grok 신뢰 목록(`~/.grok/trusted_folders.toml`, 저장소 루트 기준)을 본다: 신뢰가 없으면 자동 라우팅에서 그 에이전트를 빼고(이 저장소에서 24시간 쿨다운) 다른 구독을 고른다. `kit.yaml` `flow.auto_trust: [grok]`이면 대신 등록한다(기본 꺼짐 — 폴더 신뢰는 저장소의 훅·MCP 설정 실행을 허용한다. 사용자가 거절로 적어 둔 폴더는 덮지 않는다). 신뢰가 등록되면 다음 투입 때 쿨다운이 풀린다. `drive.py`는 Orca의 '신뢰 확인 창에서 시작 못 함' 알림이 오면 판단 세션 없이 그 워커를 세우고 에이전트를 쿨다운에 넣은 뒤 같은 작업을 다시 투입한다(다른 에이전트의 신뢰 창에도 적용). |
| v0.18.4 | 2026-11-30 | **v0.18.3 라우팅 검토 반영.** 주간 여유 가점 기본값을 0.9 → 0.4로 낮춰 능력·비용 점수가 비슷한 후보 사이에서만 순서를 가르게 했다(벤치 10작업 미리 보기 배분은 0.4와 0이 같고 0.9에서 1건만 달랐다). 가점은 기간보다 앞서 쓸수록 줄어 `pace_margin`에서 0이 된다(경계에서 통째로 사라지지 않는다). 한도를 읽지 못한 구독은 가점을 중간값으로 친다. 실적 보정은 성공 쪽 최대 +1.0, 실패 쪽은 가파르게 최대 −2.5 — 연속 실패한 모델이 여유 가점으로 다시 1위가 되지 않는다. |
| v0.18.3 | 2026-11-30 | **적정 배치(Right-sizing)·주간 여유 가점 라우팅 + 저장소 경계 보강.** (1) `routing.py`·`model_catalog.yaml`·`models.yaml`: 능력 대비 차등 `cost`(`grok 1.5` · `codex-terra`/`agy-gemini-neon 2` · `codex-sol`/`agy-gemini-carbon 2.5`)와 과잉 스펙 절제(`q − d > 1.5` 벌점, 안전 마진 상한 `0.5`)로 쉬운 작업(`d ≤ 2.9`)은 할 수 있는 하위·여유 모델에 넘기고 상위 구독을 아낀다. `pool.work`에 `claude-sonnet`·`agy-gemini-carbon`을 넣고, 보편 태그 `coding`은 특화 가점에서 빼며, 페이스 여유가 있는 구독에 남은 주간 비율 비례 가점(`headroom_bonus: 0.9`, 다중 창 단일 적용)을 주고 동시 부하 벌점을 `−0.7`/워커로 높였다. (2) `store.py`·`gate.py`·`quota_switch.py`·`kitlib.py`: 깨진 `drive.json`·`advance.json`이 DB 상태를 지우지 않게 보호, `store.export`가 쓴 바이트로 해시를 기록하고 `tasks_dup`·`tasks_src`를 갱신, `_parse_dispatch`가 헤더 줄을 행으로 세지 않게 제외, `gate.py --plan`·`quota_switch.py --due` 무잠금, `kitlib.reset_dry()` 추가. |
| v0.18.2 | 2026-11-30 | **0.18.1에서 남긴 것 닫기.** 쓰기 직전에 `tasks.yaml`이 그 사이 바뀌었는지 보고, 바뀌었으면 덮지 않고 들여와 다시 고친다. 덧붙이기의 해시는 '읽은 내용 + 덧붙인 줄'로 적어 그 사이의 수정을 놓치지 않고, 끝 줄바꿈이 없던 파일에 줄이 이어 붙지 않는다. 미리 보기(`--dry-run`)는 들여올 것이 있어도 잠금 파일을 만들지 않는다. 사전 시험이 시간 제한(rc 124)에 걸리면 실적에 실패로 적지 않고 보완 없이 `[판단]`으로 올린다. 시험 추가: 강제 종료(SIGKILL) 뒤 DB와 파일의 일치, 옛 판 도구가 덧붙인 줄, 이어 붙이기 부분 실패, 사전 시험 재시도 횟수. |
| v0.18.1 | 2026-11-30 | **상태 저장소 보강(v0.17.0·v0.18.0 외부 검토 2건 반영).** DB 수정·파일 쓰기·해시 기록을 한 트랜잭션으로 묶어 파일을 못 쓰면 DB도 되돌리고, 파일은 임시 파일을 바꿔치기해 쓴다. 들여오기 확인과 덧붙이기를 한 잠금으로 묶었고, 해시는 들여온 그 내용으로 적는다. `tasks.yaml`이 사라지거나 비면 DB를 비우지 않고 멈춘다(`store.py export`로 되살린다 — export는 파일을 먼저 들여오지 않고 tsv·jsonl·json까지 다시 쓴다). `rebuild`는 DB 파일을 지우지 않는다. 잠금은 스레드끼리도 막는다. 경로를 절대 경로로 맞추고, 작업 파일 설정이 바뀌면 다시 들여온다. TSV 칸의 탭·줄바꿈을 공백으로 바꾸고, 날짜·숫자 키를 잃지 않게 담고, ID가 겹친 파일은 고치지 않는다. `drive.py`가 `kit.db*`를 커밋하지 않는다(`.gitignore`가 옛 판이어도). 세션 재사용은 `--effort`·`--worktree`를 명시했거나 라우터가 더 높은 effort를 골랐으면 하지 않고, 이어 붙이다 dispatch가 생긴 채 실패하면 새 워커를 또 띄우지 않는다. 사전 시험: 명령을 실행하지 못한 것(rc 126·127)과 통합 브랜치 충돌은 모델 실적에 실패로 적지 않고, 검토 지적으로 낸 보완은 사전 시험 재시도 횟수에서 뺀다. 첫 시도 effort 상한은 보완에는 걸지 않고, 모델이 받는 effort가 드물어도 넘겨 고르지 않는다. |
| v0.18.0 | 2026-11-30 | **상태 저장소를 SQLite로.** 작업(정의·status·hold)·투입 기록·검토 판정·한도 전환 기록·이력·루프 상태(drive·advance)를 `orchestration/state/kit.db` 하나에 둔다(`tools/store.py`). 도구는 DB를 읽고 한 트랜잭션으로 바꾼다. DB는 Git에 넣지 않고, `tasks.yaml`·`dispatch.tsv`·`route_feedback.tsv`·`quota_switch.tsv`는 DB를 바꿀 때마다 같이 고쳐 쓰는 내보내기로 남아 지금처럼 커밋된다. 사람이 그 파일을 고치면(작업 추가·명세 수정) 다음 도구 실행 때 DB로 들여오고, 새로 clone한 저장소는 첫 실행 때 파일에서 DB를 만든다. status·hold 변경은 가능하면 `tasks.yaml`의 그 줄만 고쳐 주석·서식을 지키고, 줄 단위로 못 고치는 항목(여러 줄 값 등)은 파일을 통째 다시 쓴다(0.16.4에서는 거부했다). 투입 순서는 행 번호로 보고, 검토 판정에 dispatch ID를 적어(`models.py feedback --dispatch`) 병합 관문이 '마지막 검토의 판정'을 ID로 찾는다. `store.py status | rebuild | export`. |
| v0.17.0 | 2026-11-30 | **검토 전에 시험 · 보완은 앞 세션에 이어서.** (1) `advance.py`가 구현 '결과: 통과' 뒤 검토를 내기 전에 `gate.py --check`(통합 브랜치에 합친 상태로 build·test만, 아무것도 반영 안 함)를 돌린다. 떨어지면 검토 세션을 쓰지 않고 실패 출력을 지적으로 보완을 낸다(`flow.test_before_review`·`pretest_max_retries`). (2) `launch.py --retry`는 직전 구현 워커가 같은 에이전트·모델로 정상 종료했고 터미널이 남아 있으면 그 세션에 이어 붙인다(`worker-start --terminal`, `flow.retry_reuse_session`). 실제 Orca에서 앞 대화가 이어지는 것을 확인했다. (3) 워커·검토 명세에 '무인 세션이라 확인 창을 눌러 줄 사람이 없다'를 넣었다. v0.16.3 A/B 실기동에서 나온 두 가지: Orca가 워크트리 이름에 접미사(`t-01-3`)를 붙이면 토큰 집계가 0이 되던 것(`launch.py`가 실제 이름을 기록, `metrics.py`가 예전 기록도 매칭) · 첫 시도의 effort 상한 high(`routing.max_first_effort`, 가장 어려운 작업에 xhigh가 바로 붙어 직렬 꼬리가 길어지던 것). |
| v0.16.6 | 2026-11-30 | **구현 워커 effort 하한 기본값 high → medium.** `templates/orchestration/models.yaml`의 `routing.min_effort.work`. 새로 설치하는 프로젝트에 적용된다(upgrade는 models.yaml을 덮어쓰지 않는다). 난이도가 높은 작업은 전처럼 그 위 effort를 받는다. v0.15.0·v0.16.0 벤치의 품질 수치는 하한 high에서 잰 것이라 medium 하한의 품질은 아직 재지 않았다. |
| v0.16.5 | 2026-11-30 | **남겨 둔 한계 정리.** 미리 보기(`drive.py`·`advance.py --dry-run`, `gate.py --plan`·`--dry-run`)가 잠금 파일과 Git 객체를 남기지 않는다(병합 예측 객체는 임시 객체 폴더에). `gate.py --plan`이 `git merge-tree --write-tree`가 없는 Git(2.38 미만)에서도 옛 3인자 merge-tree의 충돌 표식으로 실제 충돌만 가린다. `launch.py --dry-run`이 진행 중 워커를 조회한다(읽기만). `launch.py --review`·`--retry`는 그 작업의 같은 종류 워커가 아직 돌고 있으면 또 내지 않는다(`--force`·이어받기 제외). `drive.py`는 판단 세션이 같은 요청을 두 번 적어도 한 번만 실행한다. 메일 시각 변환을 `kitlib.msg_epoch`로 모았다. |
| v0.16.4 | 2026-11-30 | **세 번째 검토(Gemini) 지적 9건 수정.** 관문 대상 판정(`kitlib.is_gate_target`)이 통합 브랜치에서 직접 하는 작업(`branch`가 `int/…`이거나 `base`와 같음)을 빼고, `gate.py --ready` 후보와 `advance.py`가 같은 판정을 쓴다 — `advance.py`는 관문 대상이 아닌 작업의 통과를 `gate.py`로 보내지 않고 `status merged`로 닫으라고 안내한다. `task_status.py`: 여러 줄에 걸친 흐름형 값은 고치지 않고 거부하고, `set_field`·`unset_field`가 결과의 YAML 유효성과 작업 ID 목록 보존을 직접 확인한다(모든 호출 경로) · 평문 값 안의 `#`을 주석으로 보지 않는다. `launch.py`: 한 작업의 task-create·worker-start·명세 렌더링 실패가 뒤 작업을 막지 않는다. `drive.py`: launch가 닿지 못한 작업에 앞 작업의 오류를 붙이지 않는다 · 판단 세션의 새 투입 요청이 실패하면 status를 `running`으로 되돌린다(같은 바퀴의 자동 투입이 가로채지 않게) · 끝나지 못한 판단 세션이 남긴 요청은 실행하지 않고 `requests.unrun-N.jsonl`로 옮겨 다음 세션 안건에 알린다 · 못 멈췄던 시간 초과 세션을 나중에 멈추면 이벤트와 회복 알림을 남긴다 · 예전 상태의 안건 복구는 '처리할 일' 절만 읽는다. `advance.py`: 뒤 투입 여부를 dispatch 줄 순서로 보고, 숫자가 아닌 `createdAt`에 죽지 않는다. |
| v0.16.3 | 2026-11-30 | **v0.16.1·v0.16.2 이중 검토 지적 수정.** `models.py route`가 작업 Run이 설정된 프로젝트에서 `NameError`로 죽던 것(0.16.2) · 관문 대상이 아닌 작업(L0 공통 등)의 `status: merged` 요청을 거부해 닫을 길이 없던 것(0.16.2, 판정을 `kitlib.is_gate_target`으로 `gate.py`와 공유) · glob 문자 클래스가 `/`를 넘거나 `[]]`에서 예외를 내던 것(0.16.2)을 고쳤다. `drive.py`: 시간 초과한 판단 세션은 `worker-stop`으로 멈춘 것이 확인될 때만 풀고, 못 멈추면 풀지 않고 마스터에 알린다 · `outcome: failed`로 보고한 판단 세션의 안건을 되돌린다 · 재시도 횟수를 안건별로 센다 · `handed` 칸이 없던 예전 상태의 안건은 판단 명세에서 되살리고 못 되살리면 알린다 · 업그레이드 전의 메일이라도 처리 표시가 없으면 안건으로 올린다 · launch 요청의 작업 ID를 `launch.py` 파서로 가린다(ID 뒤 옵션·없는 ID) · 고아 감지는 작업 전체의 최신 시도를 보고, 검토를 투입했는데 status가 `running`에 남은 작업은 `review`로 맞춘다 · 일괄 투입 출력은 stdout·stderr를 나온 순서대로 받는다. `gate.py --ready`의 검토 통과 판정은 dispatch 줄 순서로 본다(같은 초의 검토·보완). `task_status.py`는 흐름형 항목을 따옴표를 따라 훑어 값 안의 `hold: …` 글자를 건드리지 않고, `|2-` 같은 블록 지시자를 알아보며, 저장 전에 YAML로 읽히는지 확인한다. `scope_flags`의 연속 수는 검토 차단만 센다. `compare_ab.py`는 관문 기록 커밋(`req/<ID> 병합 관문 기록`)을 완료 시각에 넣는다. |
| v0.16.2 | 2026-11-30 | **v0.16.0 이중 검토의 나머지 지적 수정.** `drive.py`: 여러 ID를 한 번에 낸 검토·보완 투입 요청은 투입된 작업마다 status를 맞춘다 · 고아 감지는 최신 시도만 보고(예전 시도가 살아 있어도 잡는다) 승인 창 같은 중간 escalation을 최종 보고로 치지 않는다 · 0.16 전 상태 파일로 처음 돌 때 그 전의 `status`·`reply` 메일을 안건으로 재생하지 않는다 · 일괄 투입 실패 원인을 작업별 출력 구간에서 뽑는다 · `gate`·`quota_switch` 요청은 작업 ID만 받고 통합 대상 작업의 `status: merged` 요청은 거부한다(병합은 관문으로). `gate.py`: 다중 실행 전에 fetch하고, 지정한 ID를 처리하지 못하면 종료 코드 2 · 범위 glob을 경로 glob으로(`*`는 한 마디 안, `**`는 마디를 넘는다) · 후보 간 충돌 예측의 병합 기준을 실제 공통 조상으로. `status.py`: 워커 실패로 남은 계열 없는 `fail`이 '같은 계열 연속 차단 → hold' 판정을 끊지 않는다. `routing.py`·`models.py`: 결과가 있는 직전 시도는 실패로 어림하지 않고, `models.py route` 미리보기가 진행 중 워커를 확인한다. `task_status.py`: 블록 스칼라(`hold: \|`) 해제·교체가 본문을 남기지 않고, 따옴표 안의 `\"`를 처리한다. `validate_dag.py`: '비정상'을 정상 입력 반례 조건으로 치지 않는다. `benchmarks/ab_prove`: 완료 시각을 작업의 마지막 커밋·관문 통과 기록으로 잡고, `RESULTS.md`에 측정 한계 절을 추가했다(수치는 재측정하지 않음). 시험 259/259(+7). |
| v0.16.1 | 2026-11-30 | **v0.16.0 이중 검토(Claude·Codex) 결함 수정.** (1) `gate.py --ready`가 `review` 상태만 보고 검토가 진행 중이거나 차단된 작업까지 병합하던 것을 막았다: 마지막 검토 투입 뒤 보완 투입이 없고 그 검토의 판정이 pass·minor로 기록된 작업만 병합하고, 나머지는 이유와 함께 제외한다(ID를 직접 주면 예전처럼 실행). (2) `drive.py`: 사유 없는 `hold` 요청이 기존 보류를 **해제**하던 것을 거부로 바꿨다(해제는 `unhold`로만). (3) `drive.py`: 판단 세션에 시간 제한(`drive.judge.max_s`, 기본 1800초)을 두어 승인 창 등에 멈춘 세션이 전이·투입·감시를 끝없이 막지 않게 했다. (4) `drive.py`: 판단 세션이 오류·보고 없는 종료·시간 초과로 끝나면 넘겼던 안건을 한 번 되돌려 다시 넘기고, 또 실패하면 `issues.md`와 마스터로 올린다(전에는 안건이 사라졌다). (5) `drive.py`: 예전 판이 커밋해 둔 `state/drive.json`·`state/drive/`를 한 번 추적 해제하고(파일은 유지) 이후 커밋에서 뺀다. 시험 252/252(+8). |
| v0.16.0 | 2026-11-29 | **사전 충돌 정렬·정형 판단 액션·상태 재조정·반례 점검 + 코드 검토 결함 수정(DESIGN-NOTES 14장).** (1) **비LLM 사전 충돌 감지·병합 순서 결정(`gate.py`·`advance.py`)**: `git merge-tree --write-tree` 인메모리 3방향 병합으로 워크트리를 건드리지 않고 기준 충돌·후보 간 충돌·같은 파일 깨끗한 병합을 미리 재어 `이미 포함 → 비겹침 작은 변경 → 같은 파일 깨끗한 병합 → 후보 간 충돌(작은 쪽 먼저) → 기준 충돌` 순으로 정렬한다(`gate.py --plan [--json]`, `gate.py --ready`, 다중 작업 일괄 병합, `advance.py` 자동 관문 정렬). 원격 미반영 재시도 push와 범위 밖 경로 접두 오판(`R-01` vs `R-01-RV`)·잠금 안 재계산도 바로잡았다. (2) **판단 세션 정형 액션 커널(`drive.py`·`task_status.py`)**: 판단 세션이 파일을 직접 고치다 내는 문법·경합 오류를 막기 위해 `requests.jsonl`에 `status`·`hold`·`unhold`·`issue`·`extra`·`gate`·`launch`·`reply`·`send`·`quota_switch`를 지원하고 `validate_dag` 오류 0일 때만 원자 반영한다(`task_status.py --hold/--unhold` 추가). (3) **자가 치유 상태 재조정(`drive.py`)**: 메일함 이벤트만 믿지 않고 매 바퀴 Orca `worker-list`와 `tasks.yaml`·`dispatch.tsv`·`events.jsonl`을 대조해 무응답 종료 고아를 감지하고, `orca automations` 예약 실행 없이도 `drive.watch_s`(기본 180초)마다 한도·필터·빈 변수 `rm` 확인 창·멈춤을 자체 점검한다. 판단 세션 무응답 종료 시 `active` 해제, 메인 체크아웃 경합 방지, 마스터 `status`·`reply` 전달, `state/drive*` 커밋·추적 제외, `hold` 작업 슬롯 제외, `G-*`·`L1` 경계 알림도 함께 반영했다. (4) **투입 전 명세 반례·경계 검증(`validate_dag.py`·`render_spec.py`)**: `out_of_scope` 누락, 모호한 약속(`적절히` 등), 판정·차단·가림·폴트 작업의 정상 입력 오탐 방지 조건(`counterexamples`) 누락을 경고하고 명세에 `### 반례·경계 시험` 절을 렌더링한다. 또한 검토 없이 재투입할 때 직전 실패·거절 모델을 피하고(`/usr/bin/orca` 회피·`metrics.py` 조율 토큰 포함), `VERSION`과 매니페스트를 맞췄다. 스모크 244. |
| v0.15.0 | 2026-11-29 | **구현 워커 후보 묶음과 effort 하한.** 벤치에서 낮은 effort의 값싼 워커(terra low·sonnet low)는 검토·보완을 붙여도 12~14점, opus 워커는 15~16점이었다(DESIGN-NOTES 13.5~13.6). models.yaml `routing.pool.work`(구현·보완·이어받기 후보 카탈로그 키)와 `routing.min_effort.work`(effort 하한)를 더했고, 새 설치의 기본값은 `[claude-opus, codex-sol, codex-terra, agy-gemini-neon, grok]`·`high`다. 검토는 `pool.review`·`min_effort.review`로 따로(기본 제한 없음). 묶음 밖 모델은 `models.py route`의 제외 사유에 `routing.pool.work 밖`으로 보인다. 기존 프로젝트의 models.yaml은 그대로다(손으로 더한다). 스모크 224. |
| v0.14.2 | 2026-11-29 | **판단 세션의 투입 요청.** 판단 세션은 워커라서 Run에 워커를 띄울 수 없다(Orca `worker_cannot_coordinate`). 벤치 C1b에서 거절당한 보완의 재투입을 판단 세션이 못 내고 hold만 건 채 40분이 섰다. 판단 세션은 `state/drive/requests.jsonl`에 `{"launch": [launch.sh 인자…]}`를 적고, `drive.py`가 세션이 끝난 뒤 그대로 낸다(실패하면 다음 판단으로). 스모크 223. |
| v0.14.1 | 2026-11-29 | **drive·gate를 실제 Orca에서 돌려 나온 결함 둘.** (1) `drive.py`가 여러 줄로 찍히는 `inbox --json`을 마지막 줄만 읽어 메일함을 못 읽었다(판단 세션 보고·워커 질문을 놓친다). (2) `gate.py`가 잠금을 잡기 전에 통합 브랜치를 읽어, 두 관문이 겹치면 뒤 관문이 '그 사이 움직임'(rc 4)으로 멈췄다 — 잠금 안에서 다시 읽는다. `drive.py --create-run`: 작업 Run은 만든 터미널에 묶이므로(다른 터미널이 대신 만들 수 없다) 루프가 직접 만들어 kit.yaml에 적는다. 벤치 C에서 Run 생성·투입·`check --wait`·자동 관문·메인 체크아웃 판단 세션까지 끝까지 돈 것을 확인했다(DESIGN-NOTES 13.5). |
| v0.14.0 | 2026-11-29 | **메일함 대기 루프(`drive.py`)와 판단 세션.** 상주 매니저는 메일마다 큰 문맥으로 깨어난다(벤치 토큰의 52%, 현장은 상주 세션이 81%). `tools/drive.py`를 Orca 터미널의 일반 셸에서 띄워 두면 한 바퀴마다 advance(검토 투입·보완 투입·병합 관문)와 투입 가능한 작업 투입(`drive.auto_launch`, `max_running`)을 돌리고 `orca orchestration check --wait`로 다음 메일까지 잔다(토큰을 쓰지 않는다). `[판단]` 줄과 워커 질문·escalation만 모아 **짧은 새 세션 하나**(`templates/judge-spec.md`, 메인 체크아웃, 한 번에 하나)에 넘긴다 — 판단 세션은 이전 기억이 없으므로 결정은 `state/issues.md`에 남긴다. 상태 변경은 `[L0] drive: …`로 커밋하고, 모든 작업이 merged면 마스터에 알리고 끝난다. advance는 판단 세션의 보고를 건드리지 않는다. 스모크 222. **실제 Orca에서는 아직 돌리지 않았다**(다음 벤치에서 확인). |
| v0.13.0 | 2026-11-29 | **병합 관문을 한 번의 호출로(`gate.py`).** 벤치 분해(DESIGN-NOTES 13.2)에서 매니저 토큰의 3분의 1이 손으로 하는 병합 관문(관문 하나에 열 호출 안팎)이었다. `tools/gate.py <ID>`가 req → 통합 브랜치 병합·build·전체 시험·(스모크)·관문 기록·반영·status merged를 관문 전용 워크트리에서 판단 없이 순서대로 한다. 충돌·실패·통합 브랜치가 그 사이 움직임이면 통합 브랜치를 그대로 두고 멈춘다(종료 코드 1·3·4). `flow.auto_gate: true`면 advance.py가 검토 통과(또는 `review: false` 작업의 구현 통과)에서 관문까지 [자동]으로 간다(기본 꺼짐 — L1 통합 세션이 병합을 맡는 모듈과 겹치지 않게). 스모크 216. |
| v0.12.3 | 2026-11-28 | **usage.py가 Orca 안에서 codex 워커 기록을 놓치던 결함.** Orca 세션의 `CODEX_HOME`은 계정 폴더(`codex-accounts/<id>/home`)를 가리키는데 Orca가 띄운 codex 워커의 기록은 `~/.codex/sessions`에 남아, 매니저가 재는 토큰에서 codex 워커가 통째로 빠졌다(벤치: 48.4M 중 23.1M). 이제 `~/.codex`·`$CODEX_HOME`·Orca codex 계정 폴더를 모두 본다. antigravity 기록(protobuf)은 아직 읽지 못한다 |
| v0.12.2 | 2026-11-28 | **예약 점검이 첫 실행에서 스스로 꺼지던 결함.** `quota_watch.py`의 안전장치(예약 실행이 에이전트를 띄웠으면 끈다)가 사전 확인 중인 자기 실행(Orca 상태 `dispatching`, 아직 띄우지 않음)을 '띄운 실행'으로 세어, 설치한 뒤 첫 실행에서 늘 꺼졌다. 이제 `dispatchedAt`·세션 ID가 있는 실행만 센다. 벤치마크(단일 대 키트) 중 매니저가 알려 찾았다(VERIFY 30장) |
| v0.12.1 | 2026-11-28 | **효과 지표와 전이 실패 처리.** `metrics.py`: 키트가 이미 남기는 기록(dispatch.tsv·tasks.yaml·git 병합·quota_switch·route_feedback·events.jsonl)만으로 처리 시간(첫 투입 → 첫 병합, 중앙값·p90), 겹침 배수(작업 기간 합 ÷ 열려 있던 시간), 재작업(보완 없이 병합·작업당 보완·다시 띄움·1회 검토 통과·판정 분포), 복구(이어받기 뒤 병합까지 갔나), 자동 전이(advance [자동]·[판단] 수), `--tokens`로 작업별 토큰. 단일 에이전트 기준선을 만드는 법은 DESIGN-NOTES 13장. `advance.py`: 검토 투입이 실패하면 status를 바꾸지 않는다(전에는 review로 먼저 바꿨다). launch가 실패로 끝났어도 dispatch가 기록됐으면 review, `[판단]`에 다시 낼 명령을 적는다 |
| v0.12.0 | 2026-11-28 | **정해진 전이는 도구가(L-24, LangGraph 비교 — DESIGN-NOTES 12장).** `advance.py`: 작업 Run 메일함의 worker_done을 읽어 구현 `결과: 통과` → status review + 검토 투입(2회차부터 `--suffix rN`), 검토 `판정: 차단 · 계열: X` → 실적 major·계열 기록 + 보고서를 지적으로 보완 투입(status running), 같은 계열이 `review.scope_escalate_after`회 연속이면 보완 대신 hold + `[판단]` 범위 결정, 검토 통과 → 실적 pass/minor + `[판단]` 병합 관문. 부분·실패·형식 없음·L1·게이트·`review: false`는 `[판단]`. 처리한 메일·기대 상태·뒤따른 투입·24시간으로 두 번 전이를 막는다. `--dry-run`. 구현·검토 명세 '종료'에 보고 첫 줄 꼴 고정. 전이 이력 `state/events.jsonl`(dispatch·status·feedback·switch·advance). `task_status.set_field`로 hold 같은 칸도 주석 보존 수정. kit.yaml `flow.{auto_review, auto_retry, max_age_hours}` |
| v0.11.0 | 2026-11-26 | **시험 토큰과 긴 명령의 멈춤(현장 개선 요청, L-23).** (1) `run_logged.sh <초> <로그> -- <명령>`: 새 프로세스 묶음으로 띄워 그 자리에서 기다리고, 제한에 걸리면 묶음 전체에 SIGABRT(pytest faulthandler 스택이 로그에) → SIGKILL, 끝난 뒤 남은 묶음도 정리. 표준 출력은 종료 코드·걸린 시간·실패한 시험 이름·로그 끝 줄만(시험 한 번 = 호출 한 번). (2) AGENTS.md 셸 명령: 긴 명령은 시간 제한·한 번의 호출, timeout을 쓰면 timeout의 pid를 기다림, 시간 제한 없는 배경 명령을 둔 채 턴을 끝내지 않음, 삭제는 다른 명령과 한 줄에 묶지 않음. (3) 구현 명세: 통과 로그는 마지막 커밋에서 한 번씩, 작업 중엔 자기 폴더 시험만. (4) 검토 명세: 전체 시험은 매니저가 병합 때 한 번, 검토자는 반례·지정 확인만, 증적 삭제 문장 고정. `launch.sh --review` 2회차부터 effort 한 단계 낮춤(`kit.yaml review.recheck_effort_step`). (5) 정지 점검 '긴 명령'(워커 워크트리에서 시간 제한 없이 30분 넘게 도는 시험·빌드, Linux /proc, `kill -ABRT` 대상 pid)·'긴 명령 제한 넘김'·'확인 창 대기'(Orca worker-show, 빈 변수 의심 rm이면 고쳐 쓸 꼴과 deny 명령) → 예약 점검(`quota_watch.py`, 별칭 `stall_watch.py`)이 이것들로도 매니저를 깨우고, 승인 ID를 알면 빈 변수 의심 rm 확인 창을 스스로 거절한다(`kit.yaml watch.*`). (6) `usage.py`: 세션 기록(Claude Code·Codex)에서 작업별 호출 수·호출당 문맥·합계·시험 관련 비중. 현황 워커 줄에 지금 문맥·호출 수, 30만 토큰(`status.context_warn_k`) 넘으면 '문맥 큼'. (7) `models.py quota` 계정별: Orca는 고른 계정의 한도만 주므로 계정마다 마지막 값을 남기고(codex는 세션 기록의 rate_limits로 채움), 이 세션·최근 워커가 어느 계정인지 적는다 |
| v0.10.1 | 2026-11-25 | **전체 시험 슬롯(현장 피드백).** `slot.sh`가 슬롯이 여러 개일 때 1번 잠금만 기다리던 결함: 이제 `KIT_SLOT_POLL`초(기본 5)마다 모든 슬롯을 다시 보고 먼저 빈 것을 잡는다. 기다리는 동안·잡은 뒤 `<공용 git>/orca-kit/slots/`에 표시 파일(시각·워크트리·명령)을 남기고, `status.py`가 그것으로 워커 줄에 '슬롯 대기 N분째'를 붙이고 정지 점검에 '슬롯 대기'(그 워커의 '커밋 없음' 대신)와 '슬롯 줄'(대기 ≥ 슬롯 수이거나 10분 넘게: 잡은 쪽·대기 수·이 기계 기준 제안 슬롯 수)을 보인다. 설치 때 `slots.test`를 기계의 코어·메모리로 제안한다(코어 4개·메모리 8 GiB당 1, 1~8, `--test-slots`로 지정). 종료코드는 명령 그대로 |
| v0.10.0 | 2026-11-25 | **워크트리 정리(`worktree_sweep.py`)**: Orca 워크트리가 쌓이는 문제(실사용 저장소 하나에 워커 워크트리 59개). 이 저장소의 Orca 워크트리마다 어느 작업 것인지(Orca 워커 → dispatch.tsv 워크트리 이름 → 브랜치 `req/<ID>`) 찾고 '정리 / 확인 필요 / 남겨 둠'으로 나눈다. **정리**는 잃을 것이 없을 때만: 메인·고정(pin)·자식 있는 워크트리가 아니고, 진행 중 디스패치 없음, 커밋하지 않은 변경 없음, 1시간 넘게 쉼, 그리고 구현은 작업 merged + HEAD가 기준·메인에 들어 있음, 검토는 보고서 폴더가 메인에 들어왔거나 대상 merged, 통합(L1)은 merged + HEAD가 메인에. 지울 때 끝난 워커 터미널 해제 → `orca worktree rm --delete-branch`(워크트리 로컬 브랜치만, `req/*`·`int/*`는 이력이라 둔다) → 정리 훅 → 그 작업의 한도 전환 보존 브랜치. 주인 없는 워크트리는 `--orphans`로만(HEAD가 메인에 다 있을 때). `launch.sh`가 한 시간에 한 번 '정리'만 저절로 한다(`kit.yaml cleanup.auto_sweep`, 기본 true). 정지 점검에 '워크트리 정리 / 확인 필요' 줄. 설정이 없는 저장소는 메인 워크트리의 현재 브랜치(예: master)를 메인으로 본다 |
| v0.9.1 | 2026-11-25 | **코드 검토 지적 반영.** `cleanup_worker.sh`가 워커 목록을 페이지를 넘겨 전부 읽는다(100개 넘는 Run에서 끝나지 않은 디스패치를 놓치던 것). `hooks/pre-push`가 kit.yaml·PyYAML을 못 읽으면 **막는다**(전에는 빈 설정으로 통과해 보호가 조용히 꺼졌다. 설정 없이 쓰는 저장소는 `KIT_HOOK_NO_CONFIG_OK=1`). `launch.py`가 Orca ID를 JSON으로 읽고(정규식은 대비책), dispatch.tsv·tasks.yaml 쓰기를 파일 잠금(`state/.state.lock`)으로 감싸며(task_status·quota_switch도), task-create 뒤 worker-start가 실패하면 Orca Task를 `failed/cancelled`로 닫는다(고아 Task). `evidence_lint`의 이메일 허용 도메인을 정확히 비교한다(`notexample.com`이 `example.com`으로 통과하던 것). `quota_watch` 안전장치: 예약 실행 기록에 에이전트 실행이 생기면(사전 확인 의미가 바뀜) 스스로 끄고 매니저에게 알린다. `auto_update`는 기본 daily를 유지하고 재현성이 필요한 구간에서 off를 쓰라고 적었다 |
| v0.9.0 | 2026-11-25 | **범위 관리(교훈 L-22, 현장: 투입의 약 80%가 보완·검토)**. (1) tasks.yaml `guarantees`(보장하는 것)·`out_of_scope`(범위 밖) 닫힌 목록: 구현 명세에 절로 붙고 검토 명세는 그 항목을 깨는 실행 반례만 차단으로 삼는다. `validate_dag`가 L1·L2 투입 전 작업에 목록이 없거나 '언제나·모든·완전히' 같은 열린 약속이 있으면 경고. (2) 핵심 약속 점검표 `orchestration/checklist.md`(seed, '## 항목' 절): 구현·보완·이어받기 명세에 붙어 워커가 항목마다 시험 이름을 보고하고, 검토 명세에도 붙어 먼저 본다. (3) `models.py feedback --category`로 차단 계열을 남기면 같은 작업에서 같은 계열이 2회 연속(`kit.yaml review.scope_escalate_after`)일 때 정지 점검이 '범위 결정 필요', 계열이 달라도 3회 연속이면 '검토 반복'(--no-orca에서도). (4) 검토 대체 `routing.cross_review: model`: 독립 구독이 모자라면 같은 구독의 다른 모델 허용(한도 전환 포함). 구현한 모델 자신은 어느 설정에서도 −3 더 깎인다. 현장 적용은 이정표에 묶는다(`docs/UPGRADE-NOTES.md`) |
| v0.8.5 | 2026-11-25 | **결함(현장):** 메일에서 필터 중단을 찾지 못했다. 메일함을 `--full` 없이 읽어 본문이 221자에서 잘렸고(Last output 없음, payload에 stopReason 없음), `--full`이면 payload가 JSON 문자열이라 `.get`에서 오류가 났다. 이제 `inbox --full`로 읽고 `kitlib.msg_payload`가 문자열 payload를 풀며, errored 판정에 제목('Worker stopped on an error')과 본문('ended its turn on an error')을 넣었다. 한도로 멈춘 워커의 errored 메일('quota reached … Resets in …')은 필터·오류 중단으로 잡지 않는다(한도 정지가 맡는다). 시험의 가짜 Orca를 실제 꼴(잘린 본문·문자열 payload)로 바꿨다. **운영 절차(L-21):** 키트 적용 중 매니저의 기록 커밋에 키트 변경이 섞였다 → `upgrade.md`에 적용 직전·끝 알림 단계, `kit.py upgrade --apply`가 끝에 `git add -- <키트가 바꾼 경로>`를 출력, MANAGER.md에 '기록 커밋은 경로를 지정해 담는다' |
| v0.8.4 | 2026-11-25 | **필터 중단을 화면·메일에서도 찾는다**(현장: codex 안전 필터 안내는 transcript에 남지 않고 터미널 화면에만 찍힌다. Orca escalation 메일 `stopReason=errored`의 "Last output:"에 남는다). 감지 입력: (1) transcript 마지막 응답(전과 같음) (2) 진행 중 워커의 터미널 화면 끝(`worker-read --source terminal`의 `terminal.tail`) (3) 작업 Run 메일함의 errored escalation 본문 Last output — 이미 멈춘 워커도 잡는다. 화면·메일은 검토 대상 문서 글이 섞이므로 안내 블록의 고정 줄(`ⓘ This content can’t be shown`, `We take extra care with some … requests`, Claude `API Error: … Usage Policy`)과 **줄 전체가** 맞을 때만, 곧은·굽은 따옴표 모두. errored인데 한도도 차단 문구도 아니면 `오류 중단`으로 알려 사람이 본다. 이미 멈춘 워커는 worker-stop을 건너뛰고 이어받기, 넘긴 dispatch와 같은 작업의 옛 dispatch 메일은 다시 잡지 않는다 |
| v0.8.3 | 2026-11-25 | 현장 피드백 둘. **'커밋 없음' 오탐:** 보완 워커가 앞 차수와 같은 브랜치를 쓰면 앞 차수 커밋 시각으로 재서, 투입 28분째 워커가 '마지막 커밋 61분 전'으로 잡혔다. 이제 마지막 커밋과 이 투입의 시작(dispatch.tsv) 중 늦은 쪽으로 잰다. **필터 중단:** 한도가 아닌 이유(안전 필터·이용 정책 차단)로 턴이 끊기면 워커는 살아 보여도 일하지 않는다. 정지 점검이 워커의 마지막 응답(`worker-read`, assistant 글·오류 블록만, 도구 결과는 보지 않는다)에서 차단 문구를 찾아 `필터 중단`으로 알리고, `quota_switch.py`가 한도 전환과 같은 절차(보존 → 정리 → 다른 구독으로 이어받기)로 넘긴다. 기다려도 풀리지 않아 대기 판정은 없고, 그 모델은 그 작업의 재투입 후보에서 뺀다(`quota_switch.tsv` 9번째 칸 filter). 이어받기 메모에 같은 입력을 되풀이하지 말라는 지시를 넣는다. 설정 `routing.on_filter: switch|wait`. 예약 점검(`quota_watch`)도 필터 중단을 알린다. 보존 브랜치 이름에 dispatch 끝자리를 붙여 같은 초에 두 번 넘겨도 겹치지 않게 했다 |
| v0.8.2 | 2026-11-25 | **결함(현장 보고):** Orca가 워커의 workspace를 `<워크스페이스 ID>::<경로>`로 주는데 키트가 그 값을 그대로 경로로 써서, 한도 전환이 "워커 워크트리를 찾지 못했다"로 보류되고(진행분 보존·이어받기가 안 일어남) 정지 점검이 워커의 마지막 커밋을 못 읽었다('커밋 없음' 판정 누락). `kitlib.workspace_path`가 `::` 뒤를 경로로 풀고 status·quota_switch·cleanup_worker가 같이 쓴다. 시험의 가짜 Orca도 실제 꼴로 바꿨다 |
| v0.8.1 | 2026-11-25 | **한도 전환이 곧 다시 찰 구독으로 넘기지 않는다**(현장 피드백: 독립 검토 구독이 둘뿐인 구성에서 전환이 대부분 대기로 끝나 매니저가 기본값을 wait로 바꿨다). 넘겨받을 후보는 창마다 `switch_min_headroom`(30%) 이상 남고, 5시간 창은 지금까지의 소모 속도로 `switch_need_minutes`(120분)·앞 워커가 풀릴 때까지 중 짧은 쪽 안에 다시 차지 않아야 한다. 검토 이어받기는 구현한 구독을 점수 감점이 아니라 후보에서 아예 빼서, 다른 독립 후보가 있으면 그쪽으로 넘긴다(전에는 감점된 구현 구독이 1순위로 남아 대기가 됐다). 고른 구독을 `launch.sh`에 그대로 넘겨 `kit.yaml review.agent` 고정이 한도 찬 구독을 다시 고르던 결함을 고쳤다. 대기 이유에 나머지 후보가 빠진 까닭을 같이 적는다. 기본값은 switch 그대로 |
| v0.8.0 | 2026-11-25 | **한도 전환**: 정지 점검(`status.py --stall`)이 도는 워커의 구독(그 모델의 창)이 한도 100%면 `한도 정지`로 알린다. `quota_switch.py`가 매니저가 손으로 하던 절차를 한 번에 한다: worker-stop → 진행분(커밋 + 커밋하지 않은 변경)을 임시 브랜치 `wip/<ID>-quota-<시각>`에 스냅샷(작업 브랜치·작업 트리는 그대로) → worker-release → 같은 워크트리에서 `launch.sh --handoff`(새 모드: 이어받기 명세, 작업 항목의 모델 고정은 쓰지 않고 라우팅이 한도 찬 모델을 뺀다). 대기 판정: 설정 `routing.quota.on_exhausted: wait`(기본 switch), 막은 창이 `wait_minutes`(기본 30분) 안에 풀림, 다른 구독도 한도, 검토 워커인데 남은 후보가 구현한 구독뿐(검토 독립성). 멈춘 투입은 실적에서 빼고 handoff는 새 투입처럼 센다. 교차 검토는 이어받기 앞뒤 구독을 모두 피한다. `cleanup_worker.sh`가 머지 뒤 보존 브랜치도 지운다. **대기 뒤 재개**: 대기 판정이면 풀리는 시각을 기록하고, 그 뒤 `quota_switch.py`가 워커에 '이어서 하라'를 보낸다(정지 점검 '한도 풀림'). **예약 점검** `quota_watch.py install`: Orca 예약 실행(10분)의 사전 확인만 써서 할 일이 있으면 매니저 Run에 메일을 보내 깨우고, 사전 확인이 언제나 1로 끝나 에이전트는 띄우지 않는다(구독 소모 없음) |
| v0.7.0 | 2026-11-25 | **잔여 한도 라우팅**: Orca가 모으는 구독별 사용률(`orca account list --json`의 rateLimits: 5시간 세션·주간·Claude Fable 주간·Antigravity 모델 묶음)을 5분 캐시해 본다. 창 하나라도 98% 이상이면 초기화까지 제외(다른 계정에 여유가 있으면 알림), 세션 70% 넘으면 벌점, 주간이 기간보다 앞서 쓰이면 벌점, 곧 초기화되는데 많이 남으면 가점. 쓸 수 있는 구독이 모두 소진이면 launch.sh가 보류. 대시보드 구독 칩에 사용률. `models.py quota`. **품질 = 공개 벤치마크**: `models.py bench`가 Terminal-Bench 4.1(CLI 에이전트 × 모델 × effort 공식 리더보드)에서 카탈로그에 맞는 줄만 `bench_scores.yaml`에 출처와 함께 남기고, 품질 = 5 × 해결률/최고 해결률. 다른 CLI의 점수는 빌리지 않고, 새 판에 점수가 없으면 바로 아래 판 점수를 쓴다. Artificial Analysis 무료 API는 키(`AA_API_KEY`)가 있을 때만 참고값으로. **동점 규칙**: 점수가 같으면(부동소수 오차 포함) 부하 → 이 대역 실적 → 소모 → 품질 → 키 이름 순으로 가리고 근거에 남긴다(전에는 카탈로그 순서·오차가 갈랐다). 임계 경로 작업의 실적 조회 대역을 기록 대역과 맞췄다. **구독 CLI 자동 업데이트**: `launch.sh`가 하루 한 번(`routing.auto_update: daily`, weekly·off) 워커를 띄우기 전에 각 CLI의 자체 업데이트(`claude/codex/agy/grok update`)를 돌리고 모델 목록을 다시 읽는다. 수동은 `models.py update [--check]`. snap 설치본은 건너뛴다. **카탈로그 계열 따라가기**: `family: gpt-{v}-sol`처럼 적은 항목은 CLI 목록에서 가장 높은 판을 쓴다(effort가 ID에 든 계열은 `{effort}`). `discover`는 계열 옛 판을 알림에서 빼고 새 계열만 알린다. 프로젝트가 `models.yaml`에서 model을 정하면 그 항목은 고정. **카탈로그 정리**: Antigravity는 Gemini 4 Neon·Carbon과 claude-opus-5-5(3.8 Flash 뺌), Grok은 grok-4.7 하나(effort low~high, build-fast 뺌), Codex는 계열로 6.2판을 쓴다. Antigravity는 공식 설치본(`curl -fsSL https://antigravity.google/cli/install.sh \| bash`)을 권한다 |
| v0.6.0 | 2026-11-24 | **W0 초안에 기획 두 단계를 기본으로 넣었다**(교훈 L-20): `F-00a` 기획(요구 정리·기능 정의·구조 설계 초안, 마스터가 사용자 요구를 넘길 때까지 hold) → `F-00b` 유사 오픈소스 조사·반영(라이선스·최근 활동·겹치는 요구, 직접 구현 대 가져다 쓰기 대 토대로 삼기 비교, 사용자 결정이 필요한 변경은 제안으로) → `F-01` 계약. init 흐름(`references/init.md`)과 매니저 명세가 '사용자 결정 확정 뒤 F-01'을 따른다. **기존 설치본:** tasks.yaml은 프로젝트 소유라 바뀌지 않는다. 아직 계약 전이면 두 작업을 손으로 넣는다. 검증: `docs/VERIFY.md` 14장 |
| v0.5.2 | 2026-11-24 | **결함:** 키트가 `.gitignore`에 넣던 `dashboard/`가 저장소 루트의 대시보드 출력뿐 아니라 `orchestration/tools/dashboard/`(대시보드 도구)까지 무시해서, 도구가 프로젝트 git에 올라가지 않았다(새로 받은 클론에 도구가 없고 upgrade로 바뀐 도구가 이력에 남지 않는다) → `/dashboard/`로 고쳤다. `upgrade`가 `.gitignore`의 키트 블록을 매니페스트 목록과 맞춘다(블록 밖의 줄은 그대로, v0.5.0에서 늘어난 `jev_cache.json` 줄도 이때 들어간다). **기존 설치본:** `upgrade --apply` 뒤 `git add orchestration/tools/dashboard`로 도구를 올린다. 검증: `docs/VERIFY.md` 13장 |
| v0.5.1 | 2026-11-24 | 공개 배포 준비: Apache-2.0 라이선스, 공개 전 보안 점검(`docs/VERIFY.md` 12장). 문서의 원 프로젝트 출처 표기를 일반 표현으로 바꾸고 git 이력도 같은 기준으로 다시 썼다(커밋 해시가 바뀌었다) |
| v0.5.0 | 2026-11-24 | **플러그인 마켓플레이스 배포**(`.claude-plugin/`, 2.1절): `/plugin install`로 설치하고 auto-update를 켜면 push마다 자동 갱신(버전 미지정 = 커밋 추적). **대시보드 개요를 작업 보드로**(`docs/VERIFY.md` 11장): 현재 웨이브·머지 진행 막대, 구독 칩(동시 실행/상한·쿨다운·snap 제외·오늘 토큰), 접을 수 있는 웨이브 × 모듈 격자(노드를 누르면 보드 카드 표시, 접은 상태 기억), 모듈 거르기, 대기·착수 가능·진행·검토·머지 열 보드(카드에 배정 모델·경과 시간, 착수 가능 카드에 라우팅 예정 모델과 투입 명령 복사). 라우팅 정보는 models.yaml이 있을 때만, CLI를 새로 돌리지 않고 캐시만 읽는다. **JEV 난이도 판정(선택, 기본 꺼짐)**: `models.yaml jev.enabled`와 `TYPESAFE_API_KEY`가 있으면 작업 제목·완료 조건만 TypeSafe JEV에 보내 난이도를 한 번 더 본다. `mode: shadow`(기본)는 기록만 하고 `models.py stats`가 규칙 분류와 결과를 비교, `live`는 신뢰도 0.6 이상일 때 적용. 키·네트워크가 없거나 실패하면 규칙 분류만 쓴다 |
| v0.4.1 | 2026-11-16 | Orca 실기동 반영(`docs/VERIFY.md` 10장): Orca에서 꺼진 에이전트(`agent_unconfigured`)는 쿨다운 후 다시 라우팅, snap 격리 설치본(워커가 orca CLI를 못 부름)은 라우팅에서 뺀다 |
| v0.4.0 | 2026-11-16 | **모델 자동 라우팅**(`docs/DESIGN-NOTES.md` 6장). `launch.sh`가 agent/model 없는 작업을 분류(난이도 1~5·태그·임계 경로)해 구독 CLI(claude·codex·antigravity·grok)·모델·effort를 점수로 고른다. 카탈로그 `tools/model_catalog.yaml`(키트 소유) + 정책 `orchestration/models.yaml`(seed: 쓸 구독·목표·동시 상한·교차 검토·고정·덮어쓰기). 가용성은 각 CLI의 모델 목록으로 확인(`models.py discover`), 실적은 dispatch.tsv × tasks.yaml 결과 × 검토 판정(`models.py feedback`)으로 학습, 한도는 `models.py cooldown`, 사용량은 Orca 집계(`models.py stats`). tasks.yaml `difficulty`·`tags`·`objective`·`route` 추가, dispatch.tsv 칸 추가(에이전트·모델·effort·키·난이도), status.py에 구독별 진행 수·쿨다운. **기존 설치본:** upgrade하면 models.yaml이 새로 생기고 라우팅이 켜진다(끄려면 `routing.enabled: false`). 검증: `docs/VERIFY.md` 9장 |
| v0.3.0 | 2026-11-12 | 효율 검토 반영(`docs/DESIGN-NOTES.md` 4장, 교훈 L-14 ~ L-19). **결함:** upgrade가 키트 밖 파일을 덮어쓰던 것(→ `.kit-new`), status·cleanup의 진행 워커 오판·100개 잘림, launch가 선행·status를 안 보던 것, bootstrap `all`이 기동 보고 전에 abandon하던 것, 매니저 기동에 기존 워크트리 생성 플래그(`--display-name`), sync_main의 체크아웃 전환·자동 push. **효율:** 워커 고정 읽기 축소(AGENTS '읽을 것'), merged 보관(`archive_tasks.py`), MANAGER 분할(`procedures/`), SKILL 분할(`references/`), 정지 점검 도구(`status.py`, `hold`), 작업별 `agent/model/effort`, `launch.sh --review/--retry`, `slot.sh`, `evidence_lint.py`, pre-push 훅, 로컬 전용 운영(`project.git_remote`), 덧붙임 파일(`*.local.md`), upgrade 3방향 자동 병합·새 버전 알림, 회귀 시험 `tests/smoke.sh`. **기존 설치본:** `upgrade` 미리보기 → 로컬 전용이었으면 kit.yaml에 `git_remote: ""`부터 넣는다(`references/upgrade.md`). 검증: `docs/VERIFY.md` 8장 |
| v0.2.0 | 2026-11-09 | 실전 프로젝트 후반 교훈 13건 반영(`docs/LESSONS.md` L-01 ~ L-13, 근거 `docs/DESIGN-NOTES.md` 3장). MANAGER.md에 main 머지 관문(범위 확인·체크아웃 분리·유효 회차·미추적 증적)·검토 작업·대기와 정지 점검 장 추가, 후속 작업·실행 중 send·수정/기능 분리·작업 크기 규칙. 검토 명세 `review-spec.md` 신설(기준 브랜치·읽기 전용 대상·실행 재현 H), `render_spec.py`가 작업별 `spec_template`·`{target}`을 읽음. worker-spec에 범위·부분 완료, AGENTS에 '셸 명령'(pid 대기, `${VAR:?}`), integration-spec·sim 블록에 관문 유효성, MASTER에 정지 점검·범위 축소 선택지, 구조 문서 완료 기준·소통 표 갱신, 스킬에 '운영 점검'. **기존 설치본:** `upgrade`로 managed 파일 갱신, AGENTS.md(seed)는 `--include-seed` diff를 보고 '셸 명령' 절을 손으로 옮긴다. 검증: `docs/VERIFY.md` 7장 |
| v0.1.0 | 2026-11-06 | 최초 추출: 세션 3계층 명세, tasks.yaml 스키마·DAG 검증기·렌더러·투입·정리 도구, 브랜치·머지 규약, 문서 체계(RTM·TBD·증적·과정 기록 3종, 검토 단계 선택 모듈), 설정 기반 대시보드, 실행 격리 모듈(+ROS 2 프로필), Claude Code 스킬(init·bootstrap·status·upgrade), 예제 프로젝트. 검증: `docs/VERIFY.md` |

다음 버전 후보와 일반화 판단 기록: [`docs/DESIGN-NOTES.md`](docs/DESIGN-NOTES.md).
