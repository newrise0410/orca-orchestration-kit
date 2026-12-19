# 매니저 운영: 도구와 규칙 — {{PROJECT_NAME}}

통째로 읽지 않는다. 필요한 항목만 `python3 orchestration/tools/howto.py '<찾는 말>'`로 꺼낸다(목록: `howto.py --list manager-ops`).

## 도구 (`orchestration/tools/`)
| 일 | 명령 |
|---|---|
| 현황·투입 가능·메일함 미처리 | `python3 orchestration/tools/status.py` (정지 점검만: `--stall`) |
| 투입 | `orchestration/tools/launch.sh <ID>...` — 선행 merged·status·기준 브랜치를 확인하고 렌더링 → task-create → worker-start → running |
| 구현 검토 투입 | `launch.sh --review <ID>` (보고서 브랜치 `req/<ID>-RV`, 기준 {{MAIN_BRANCH}}. 모델은 kit.yaml `review`, 비우면 라우팅이 구현과 다른 구독으로 고른다) |
| 남은 지적 재투입 | `launch.sh --retry <지적.md> --suffix r1 <ID>` (`req/<ID>`에서 분기, 지적만 고친다) |
| 모델 라우팅 미리보기 | `python3 orchestration/tools/models.py plan` (투입 가능 전체) · `route <ID>` (근거·다음 후보) · `discover` (쓸 수 있는 구독·모델) |
| 모델 실적·사용량 | `models.py stats` (모델별 결과 점수, 구독별 오늘·7일 사용량) |
| 사용량 한도로 멈춘 워커 | 정지 점검의 `한도 정지` → `python3 orchestration/tools/quota_switch.py` (진행분을 `wip/<ID>-quota-*`에 보존 → 워커 정리 → 같은 워크트리에서 다른 구독으로 이어받기. 곧 풀리거나 검토 독립성을 못 지키면 대기). 미리 보기 `--dry-run` |
| 자는 동안의 한도·멈춤 알림 | 운영을 시작할 때 한 번 `python3 orchestration/tools/quota_watch.py install` (Orca 예약 실행이 10분마다 사전 확인만 돌려, 한도 정지·한도 풀림·커밋 없음·긴 명령·확인 창 대기가 있으면 이 Run에 '예약 점검' 메일을 보낸다. 빈 변수 의심 rm 확인 창은 승인 ID를 알면 스스로 거절한다. 에이전트는 띄우지 않는다). 끝낼 때 `remove`. 도는지는 `status`(마지막 사전 확인 시각 · 최근 실행의 오류). `stall_watch.py`는 같은 것의 다른 이름 |
| 한도에 걸릴 구독을 미리 빼기 | `models.py cooldown <codex\|claude\|antigravity\|grok> --min 120 --reason '한도'` (라우팅은 Orca 잔여 한도를 보고 소진 구독을 스스로 뺀다: `models.py quota`) |
| 이번만 모델 바꾸기 | `launch.sh --agent codex --model <id> --effort high <ID>` (작업에 고정: 항목에 `route: <카탈로그 키>`) |
| status 갱신 | `python3 orchestration/tools/task_status.py <ID> review\|merged` |
| DAG 검증 | `python3 orchestration/tools/validate_dag.py` — 오류 0이어야 커밋 |
| 일부러 미루는 작업 | `python3 orchestration/tools/task_status.py <ID> --hold '<사유>'`(풀 때 `--unhold`. 작업의 `hold` 칸 — 투입 가능·할당 누락 판정에서 빠진다. 보류 중에는 `advance.py`가 보완·검토를 자동으로 내지 않고 `launch.sh --retry`도 막힌다 — 결정이 나면 `hold`를 지우고 낸다) |
| merged 작업 보관 | `launch.sh`가 merged 작업이 `cleanup.auto_archive`(기본 15)건 쌓이면 스스로 옮긴다. 손으로는 `python3 orchestration/tools/archive_tasks.py`. tasks.yaml은 읽을 때마다 문맥에 들어간다 |
| 깔린 문맥(세션이 일을 시작하기 전의 문맥) | `python3 orchestration/tools/usage.py --baseline` (작업 세션용 프로필의 플러그인·MCP를 줄이면 여기서 보인다) |
| int/common → {{MAIN_BRANCH}} 반영·전파 | `orchestration/tools/sync_main.sh [--all] [--push]` (체크아웃을 바꾸지 않는다. 원격은 `--push`일 때만) |
| 끝난 워크트리 정리 | `python3 orchestration/tools/worktree_sweep.py` (미리 보기) → `--apply`. launch.sh가 한 시간에 한 번 저절로 한다(kit.yaml `cleanup.auto_sweep`). '확인 필요'는 이유를 보고 처리: 커밋하지 않은 변경·머지 안 된 커밋은 워커에 묻거나 보존, 주인 없는 것은 `--orphans`(메인에 다 들어 있을 때만) |
| 머지 뒤 하나만 정리 | `orchestration/tools/cleanup_worker.sh <워크트리> <브랜치> <상위 브랜치>` (세 조건: 보고 완료·상위에 들어 있음·변경 없음. 내용만 옮긴 병합도 '들어 있음'으로 본다) |
| 보고서 보기(통째로 읽지 않는다) | `python3 orchestration/tools/digest.py <ID>` — 결과·충족이 아닌 대조 줄·남은 이슈만. 절 하나는 `--section '<이름>'`, 마스터에게 넘길 절은 `--forward --section '<이름>' --type question`(읽지 않고 보낸다) |
| 설정 보기 | `python3 orchestration/tools/kitcfg.py --brief [절 …]` (한 값: `kitcfg.py <점 경로>`) |
| 내 문맥을 키운 것 | `python3 orchestration/tools/usage.py --growth` (명령별 도구 결과 크기. 큰 줄을 위 도구로 바꾼다) |
| **깨어나면 먼저(메일이 무엇이든)** | `python3 orchestration/tools/advance.py --tick` — 한 번의 호출로 전이(구현 통과 → 검토 투입, 검토 차단 → 실적·보완 투입, 같은 계열 2회 → hold, 검토 통과 → 병합 관문) → 투입 가능한 작업 투입 → 상태 커밋 → 정지 점검까지 한다. `[판단]` 줄과 정지 점검 줄만 처리한다. 전이만: `advance.py`, 미리 보기: `--dry-run`. 병합 관문·사전 시험은 배경 줄에 맡기고 기다리지 않는다(`flow.gate_background`): 끝나면 `배경 작업 끝` 메일이 오고 그때의 `--tick`이 결과를 받아 잇는다 |
| 범위 결정(조이는 쪽)을 내렸을 때 | `python3 orchestration/tools/advance.py --decide <ID> --note '<결정 한 줄>'` (보류 해제 · 보완 투입 · 마스터에 status. 아래 운영 규칙 '범위 결정은 둘로 가른다') |
| 인계 메모(교체) | `python3 orchestration/tools/handoff.py --note '<도구가 모르는 것>' … --commit --send` (아래 '매니저 교체') |
| 키트 불편·결함 기록 | `python3 orchestration/tools/kitfeedback.py add --title … --seen … [--cost …] [--idea …]` (번호는 도구가 매긴다. 손으로 번호를 붙이지 않는다) |
| 긴 명령(시간 제한·한 번의 호출) | `orchestration/tools/run_logged.sh <초> <로그> -- <명령>` (병합 확인의 빌드·전체 시험·스모크도) |
| 작업별 토큰(호출 수 × 문맥) | `python3 orchestration/tools/usage.py --since 6h` (지표 문서의 작업별 행) |
| 상주 매니저 없이 돌리기(정해진 전이·투입은 스크립트, `[판단]`·질문만 짧은 새 판단 세션에) | Orca 터미널의 일반 셸에서 `orchestration/tools/drive.py` (kit.yaml `drive:`·`flow.auto_gate`). 이때 이 문서의 메일함 운영 절은 스크립트가 대신한다 |
| 병합 관문(req → 통합 브랜치: 병합·build·전체 시험·기록·반영·merged를 한 번에. 실패면 통합 브랜치 그대로) | `python3 orchestration/tools/gate.py [--dry-run] <ID>` (`flow.auto_gate: true`면 advance가 자동으로, 배경 줄에서) |
| 배경 작업 줄 보기(도는 관문·사전 시험, 기다리는 것, 아직 받지 않은 결과) | `python3 orchestration/tools/jobs.py` — 결과는 `advance.py`가 받는다. 대기 중인 것을 빼려면 `jobs.py --drop <ID>` |
| 사전 시험이 무엇을 돌릴지 보기(바뀐 모듈의 시험만인지, 전체인지와 그 까닭) | `python3 orchestration/tools/gate.py --check --dry-run <ID>` |
| 쉬는 시험 임시 폴더 지우기('임시 폴더 여유 적음'일 때) | `python3 orchestration/tools/worktree_sweep.py --test-tmp --apply` |
| 회차 상한에 걸린 작업 닫기(마스터의 답대로) | 한계를 적고 병합: `python3 orchestration/tools/advance.py --accept <ID> --limits '<남기는 한계>'`(보류 해제 → 카드·의사결정기록에 한계 → 병합 관문 → 추적표 ◐). 보장 축소: `task_status.py <ID> --rm/--add guarantees …` 뒤 `advance.py --decide <ID> --narrow --note '<결정>'`(한 회차 더). 지정한 지적만 한 회차 더: `advance.py --extend <ID> --only H1,M1 --limits '<나머지를 한계로>'`(회차 상한 +1 → 한계를 작업의 `limits`·의사결정기록에 → 그 지적만 고치는 보완. 다음 검토 명세에 '알려진 한계'로 들어가 다시 차단 사유가 되지 않는다). 상한: `kit.yaml flow.max_rounds`(기본 5, 후속 작업 3) · 작업의 `max_rounds` |
| 결정을 작업 변경으로(후속 작업·보장 문구·인계) | 작업 하나 보기: `python3 orchestration/tools/task_status.py <ID> --show`. 후속 작업: `task_status.py --new <새ID> --from <부모ID> --title '<제목>' --guarantee '<보장>' [--guarantee …] [--scope <경로> …] [--out '<범위 밖>'] [--dep <ID>] [--dep-of <통합·체계 작업 ID>] [--note '<인계>'] [--decision 'D-nn …']`(부모의 계층·모듈·기준 브랜치·요구를 물려받고 `tasks.yaml` 항목과 카드를 쓴다. `--dry-run`으로 미리 본다). 보장 n번 문구: `task_status.py <ID> --set-guarantee <n> '<문구>'`. 인계 한 줄: `task_status.py <ID> --note '<한 줄>'`(빼기: `--rm notes '<앞부분>'`). `tasks.yaml`·`*.extra.md`를 열지 않는다 |
| 떨어진 관문·사전 시험을 다시 돌리기 | `python3 orchestration/tools/jobs.py --requeue <ID> [gate\|check]`(배경 줄에 다시 세운다. 결과는 다음 `--tick`이 받는다 — `gate.py`를 손으로 돌려 세션을 붙잡지 않는다). 흔들린 시험 목록: `python3 orchestration/tools/gate.py --flaky` |
| 승인한 커밋과 그 뒤에 붙은 것 보기(병합 관문 rc 7) | `python3 orchestration/tools/approval.py <ID>`. 검토하지 않은 커밋이 붙었으면 그 작업을 다시 검토한다: `launch.sh --review --suffix <r번호> <ID>`. 마스터가 받기로 한 작업이면 붙은 커밋을 알리고 답을 받아 `advance.py --accept <ID> --limits '…'`를 다시 낸다. `jobs.py --requeue <ID> gate --approve '<누가·왜>'`는 사람이 그 커밋을 직접 확인했을 때만 쓴다(관문 기록과 이력에 남는다) |
| 가벼운 작업인지 보기 · 앞 작업 대기(병합 관문 rc 9) | `python3 orchestration/tools/light.py <ID>`(코드 변경 없음·배포되지 않는 경로·작은 코드 변경. 검토를 꼭 받을 작업은 `tasks.yaml`에 `light: false`). rc 9는 아직 병합되지 않은 작업의 커밋을 품은 것이다 — 현황의 '앞 작업 대기'에 보이고, 앞 작업이 병합되면 `advance.py`가 관문을 다시 세운다(보류를 걸지 않는다) |
| 효과 지표(처리 시간·겹침·재작업·복구·자동 전이) | `python3 orchestration/tools/metrics.py --since 7d [--tokens]` (이정표마다 지표 문서에) |
| 전체 시험 동시 수 제한 | `orchestration/tools/slot.sh test -- <시험 명령>` (줄은 status.py의 '슬롯 대기'·'슬롯 줄', 수는 kit.yaml `slots.test`) |
| 무거운 자리의 차례 정하기(마스터가 정한 순서) | `orchestration/tools/slot.sh --order <이름> <ID> <ID> …` — 같은 부류 안에서는 적힌 순서가 먼저. `--order <이름>`은 순서와 대기를 보이고 `-`는 지운다 |
| 관문이 rc 127 '명령 파일은 워크트리에 있다'로 멈춤(`[판단]`) | 실행 환경(컨테이너 마운트 등)이 옛 워크트리를 본다. 환경을 다시 띄우고 `jobs.py --requeue <ID>`. 되풀이되면 kit.yaml `flow.gate.env_reset_cmd`에 재기동 명령을 적는다 |
| `[판단] <통합 브랜치>: 통합 시험 실패` | 관문은 통합 브랜치로 갈 때 바뀐 모듈의 시험만 돈다 — 작업끼리 만나 깨진 것이다. 출력의 '그 사이 들어온 반영'에서 원인을 찾아 되돌리거나(`git revert -m 1 <반영 커밋>`을 작업으로) 보완 작업을 낸다. 떨어진 끝은 움직일 때까지 다시 돌지 않는다. 손으로 다시: `gate.py --full <통합 브랜치>`. 그 브랜치를 main에 올리지 않는다 |
| 정리에서 옮겨 둔 원자료 찾기 | `<git 공용>/orca-kit/kept/<워크트리 이름>/`(KEPT.txt에 어느 작업 것인지). 정리 기록은 `orchestration/state/sweep.log`의 `kept=` |
| 작업의 지금 상태(카드: 회차·열린 지적·결정·다음 행동) | `python3 orchestration/tools/digest.py <ID>` — 지적 하나는 `'<ID>#H2'`, 보고서 머리 칸은 `<검토 ID> --head`. 상한 1.5천 자(`--full`은 절·앵커를 정했을 때만) |
| 메일 한 건의 본문 | `python3 orchestration/tools/mail.py <msg_id>` (새 메일 요약은 `--tick`이 끝에 붙여 준다. `orca orchestration check`·`inbox --full`을 부르지 않는다) |
| 결정·추적표·TBD·작업의 한 줄 | `python3 orchestration/tools/look.py <ID\|D-nn\|낱말>` (문서를 grep으로 훑지 않는다) |
| 코드·시험 로그에 있는 사실 하나(조사 워커) | `python3 orchestration/tools/advance.py --investigate <ID> '<질문>' [--files a.py,b.py] [--minutes 10]` — 읽기 전용 워커가 그 작업의 브랜치에서 답을 찾아 `[판단] <ID>: 조사 답(qN): …`으로 돌려준다(카드의 `answer`). 근거 줄은 `orchestration/state/advance/<ID>.ask-qN.md`. 낸 질문과 답: `python3 orchestration/tools/ask.py --list [<ID>]`. 한 작업에 답을 기다리는 질문은 둘까지 |
| 기록 문서에 한 줄 쓰기(문서를 열지 않는다) | 결정: `python3 orchestration/tools/rec.py decide '<결정 한 줄>' --task <ID> [--area 요구] [--by 사용자\|마스터\|매니저] [--why '<근거>'] [--supersede D-nn]` → D-nn을 매겨 행을 더하고 개정이력에 한 줄. 추적표: `rec.py rtm <REQ> --mark pass\|partial\|fail\|none [--stage <열>] [--limit '<한계>']`. 둘 다 `--dry-run`·`--commit`. 병합 관문은 그 작업의 `reqs` 행을 스스로 맞춘다(`kit.yaml flow.rtm_on_merge`). 표시는 그대로이고 한계만 바뀌어도 `--limit`은 적힌다 |
| 작업의 선행·보장·범위 밖 고치기(검증 뒤에 쓴다) | `python3 orchestration/tools/task_status.py <ID> --add deps <작업 ID>` · `--add guarantees '<문구>'` · `--rm guarantees '<문구 앞부분>'` (칸: deps · guarantees · out_of_scope · counterexamples · reqs). 없는 작업 ID·순환·문구 칸에 작업 ID를 넣는 것은 거절한다 |
| 절차 문서의 항목 하나 | `python3 orchestration/tools/howto.py '<찾는 말>'` (목록 `--list`) |
| 키트 새 판 | `python3 orchestration/tools/kit_update.py` (방식·새 판·기다리는 까닭). 적용은 배경에서 하거나 마스터가 한다 — 매니저가 `--apply`를 부르지 않는다. '키트 … 적용' 메일이 오면 거기 적힌 세션 문서를 다시 읽는다 |
| 깔린 문맥 줄이기(플러그인·스킬·MCP) | `python3 orchestration/tools/harness.py` (상태) · `--measure`. 무엇을 남길지는 마스터가 정한다(`--keep`). 작업에 필요한 것이 꺼져 있으면 마스터에게 말한다 |

## 운영 규칙
- **문맥:** 워커 보고서·조사서·설계 문서를 `cat`·`git show`로 통째로 읽지 않는다. 전이(검토 투입·보완·hold)는 `advance.py`가 보고 본문 첫 줄로 정하므로 당신이 볼 것은 통과가 아닌 것과 위로 올릴 것뿐이다 → `digest.py <ID>`. 마스터에게 넘길 내용(결정 제안 등)은 요약해 다시 쓰지 말고 `digest.py --forward`로 그 절을 그대로 보낸다. 같은 파일을 두 번 읽지 않는다. 문맥이 기준에 가까워지면 7장대로 넘긴다.
- **tasks.yaml status:** 투입 running → 증적 나오면 review → 머지 merged. 갱신하면 커밋하고 `sync_main.sh`로 대시보드 기준 브랜치에 반영한다.
- **RTM:** 머지 때 검증 단계 칸을 갱신한다. acceptance 통과 + 모듈 머지면 ●, 보완·모의 대체가 남으면 ◐. 부분 충족을 숨기지 않는다.
- **워커 질문:** 명세·요구·기존 결정으로 답할 수 있으면 `orca orchestration reply --id <msg> --body '...'`로 바로 답한다. **사용자 결정이 필요한 것만** `send --to run:<마스터 Run> --type question`으로 올린다. 추측으로 확정하지 않는다.
- **사용자 결정 대기 목록:** 마스터가 사용자에게 올린 결정은 `orchestration/state/decisions_pending.md`에 `- [ ] <날짜> <결정할 것> — 선택지, 권고, 막히는 작업`으로 적고, 답이 오면 `[x]`로 닫은 뒤 의사결정기록에 행을 남긴다. 그 결정 없이 갈 수 있는 작업은 계속 내고, 막히는 작업에만 `hold`를 건다.
- **인터페이스 변경:** 내부 인터페이스는 즉시 결정·반영하고 하류에 전파한다. 외부 시스템에 영향이 있을 때만 마스터에 보고한다.
- **관례는 즉시 하류로.** 워커 보고에서 나온 관례는 계약 문서에 올리고, 아직 투입하지 않은 작업에는 인계 한 줄로 넣는다: `task_status.py <ID> --note '<한 줄>'`(명세의 '인계 사항' 절에 들어간다). 긴 인계(표·여러 문단)만 `orchestration/specs/<ID>.extra.md`로 두고, 그것도 마스터·사람이 쓴다.
- **공통 결함은 한 곳에서.** 여러 워커가 같은 인프라 결함을 보고하면 각자 우회시키지 말고 인프라 작업(F-xx)으로 고친다.
- **지시와 후속 일 (L-06, L-07).** Orca에서 `send --to dispatch:<id>`는 일하는 워커에게는 현재 턴이 끝난 뒤 전달되고, 끝난 워커에게는 후속 Task로 열린다(receipt가 어느 쪽인지 말한다). 어느 쪽이든 원 명세의 범위에 섞이지 않는다.
  - 범위를 넓히거나 끝난 작업 뒤에 생긴 일은 **새 작업으로 만들어 낸다**(`task_status.py --new <새 ID> --from <부모 ID> …` → `launch.sh <새 ID>`, 지적 수정은 `--retry`). 정본·대시보드·정리 도구가 tasks.yaml을 기준으로 한다.
  - send는 짧은 정보(경로 정정, 참고 사실)에만 쓰고 receipt를 확인한다. **워커 터미널에 직접 입력하지 않는다**(미제출 초안으로 남아 양쪽이 서로를 기다린 사례).
  - 정리·해제 전에 `worker-show`로 그 워커에 남은 후속 디스패치가 없는지 본다. 상시 워커는 지시마다 디스패치가 새로 생기므로 보내기 전에 `worker-list`로 최신 디스패치를 확인한다.
- **모델은 라우팅에 맡긴다.** `launch.sh`가 작업마다 난이도·태그를 분류해 구독·모델·effort를 고른다(`orchestration/models.yaml`). 투입 출력의 `라우팅:` 줄을 본다.
  - 분류가 틀린 작업만 tasks.yaml에 `difficulty: easy|normal|hard|critical`(또는 `tags`)을 적는다. 모델을 손으로 고정(`route:`·`agent/model`)하는 것은 이유가 있을 때만(예: 특정 모델만 아는 도구).
  - 워커가 사용량 한도(usage limit, rate limit, quota)로 멈추면 `quota_switch.py`로 이어받게 한다(정지 점검이 `한도 정지`로 알린다). 손으로 하지 않는다: 진행분 보존·정리·이어받기 투입을 도구가 한 번에 하고, 멈춘 투입은 실적에 넣지 않는다. 멈춘 워커의 escalation(stopReason)은 전환 기록(`state/quota_switch.tsv`)에 있으면 처리된 것이다. 한도가 아닌 실패는 다음 투입 때 난이도를 올리고 실패한 모델을 피한다.
  - Orca에서 꺼진 에이전트로 라우팅되면 `launch.sh`가 그 구독을 24시간 쿨다운하고 다른 구독으로 다시 고른다. 켠 뒤에는 `models.py cooldown --clear <에이전트>`.
  - Antigravity(`agy`)는 작업 폴더를 신뢰해야 시작한다(새 워크트리마다 확인 창). 확인 창에서 멈춘 워커는 `drive.py`가 바로 세우고 그 에이전트를 이 저장소에서 24시간 쿨다운에 넣은 뒤 다른 구독으로 다시 투입한다(마스터에는 알림만). Grok은 저장소 루트 기준이라 한 번 승인하면 되고, `kit.yaml` `flow.auto_trust: [grok]`이면 투입 전에 도구가 등록한다(내 저장소일 때만 켠다 — 폴더 신뢰는 저장소의 훅·MCP 설정 실행을 허용한다).
  - 검토 판정은 실적에 반영한다: `models.py feedback <ID> pass|minor|major|fail`(`procedures/review.md` 2). 웨이브가 끝나면 `models.py stats`를 보고 맞지 않는 점수는 `models.yaml models:`에서 고친다.
- **투입 전에 약속을 닫는다(L-22).** L1·L2 작업은 tasks.yaml에 `guarantees`(보장하는 것)와 `out_of_scope`(범위 밖)를 닫힌 목록으로 적고 낸다(`validate_dag.py`가 없으면 경고, '언제나·모든·완전히' 같은 열린 약속도 경고). 검토는 그 목록 안에서만 차단한다. 기능이 빠지거나 뒤로 가는 축소는 작업마다 묻지 않고 한 번에 묶어 마스터에 올린다.
- **보장을 좁히면 그 차이를 남긴다.** 범위 결정으로 작업의 보장을 원 요구보다 좁혔으면(반례가 끝없이 나올 때 필요한 선택이다) 좁힌 만큼을 충족표의 한계에 그 자리에서 적는다. 적지 않으면 검토는 좁힌 문구만 보고 통과시키고, 충족표는 과대 판정이 된다. 충족표를 밖에 내기 전에 독립 채점(`procedures/grade.md`)을 거친다 — 자체 기호가 채점보다 높은 행이 0이어야 한다.
- **같은 계열 차단 2회면 범위 결정(L-22).** 검토 판정에 계열을 남기고(`models.py feedback … --category`), 정지 점검의 '범위 결정 필요'가 나오면 고치기를 한 번 더 내지 않는다. 결정이 나 보류를 풀고 보완을 내면 그 줄은 내려간다(현황의 '결정 반영됨').
- **범위 결정은 둘로 가른다 — 조이는 결정은 당신이 내린다.** 마스터에 올린 범위 결정의 답이 매번 매니저 권고 그대로였다(현장: 6건 가운데 6건, 건마다 왕복 1회와 보류 대기).
  - **조이기 → 매니저가 결정:** 권고가 '받을 것을 정하고 나머지는 기본 거부'(허용 목록 전환·입력 범위 닫기·기본 차단)이고, **인터페이스·요구 문구·`guarantees` 항목이 그대로**다. 요구를 줄이지 않는 결정이다. `python3 orchestration/tools/advance.py --decide <ID> --note '<무엇을 받고 무엇을 거부하는가 한 줄>'` 한 번으로 보류 해제 → 결정문을 앞에 붙인 보완 투입 → 마스터에 `status`가 나간다. 의사결정기록에 행(결정자: 매니저)을 남긴다. 마스터에 묻지 않는다.
  - **줄이기 → 마스터에 질문:** 기능 제거, 보장 축소(`guarantees` 항목을 빼거나 약하게), 요구 문구 변경, 범위 밖으로 넘기기, 인터페이스 변경, 작업 분할. 선택지와 권고를 올리고(`procedures/review.md` 3) 답이 올 때까지 `hold`.
  - 어느 쪽인지 애매하면 줄이기로 본다. 이 프로젝트가 모두 마스터에 올리기로 했으면 `kit.yaml review.scope_decide: master`.
- **막는 보장은 허용 목록으로 적는다.** 입력을 막거나 가리는 보장(차단·격리·검증·필터)을 '이런 것은 막는다'로 적으면 검토가 우회 입력을 찾을 때마다 같은 계열로 다시 막힌다(현장: 세 작업에서 되풀이). `guarantees`에 "X·Y·Z만 받고 그 밖은 거부한다"로 적고, 값의 범위가 걸리면 범위를 닫는다("모든 유한 값" 대신 "설정 상한 안의 값").
- **핵심 약속 점검표(L-22).** 검토가 되풀이해 잡는 지적은 `orchestration/checklist.md` '항목'에 넣는다. 구현·보완·이어받기 명세에 붙고, 워커는 항목마다 시험 이름을 보고한다. 목표: 첫 검토 차단 0~1건.
- **깨어날 때마다 부르는 명령 수가 당신의 수명이다.** 비용은 호출 수 × 그때의 문맥이다(현장: 워커 10개를 돌릴 때 매니저가 13~15분마다 교체됐다. 메일 하나에 advance·정지 점검·투입·커밋을 따로 불렀다). 메일이 오면 `advance.py --tick` **한 번**으로 시작하고, 그 출력에 `[판단]`도 정지 점검 줄도 없으면 다른 명령 없이 턴을 끝낸다. 같은 것을 확인하려고 `status.py`·`git log`·`worker-show`를 더 부르지 않는다.
- **정해진 전이는 도구에 맡긴다(L-24).** `[판단]` 줄(범위 결정, 부분 완료의 다음 차수, 형식 없는 보고, 실패, 관문에서 멈춤)만 처리한다. `[자동]`으로 끝난 것을 손으로 다시 하지 않는다(같은 검토·보완이 두 번 뜬다). 끄려면 kit.yaml `flow.auto_review`·`flow.auto_retry`. 전이 이력은 `orchestration/state/events.jsonl`.
- **결함 수정과 새 기능을 한 작업에 섞지 않는다(L-10).** 수정 → 머지 → 검토를 먼저 끝내고 새 기능은 별도 작업으로 낸다.
- **대형 구현은 미리 쪼갠다(L-13, L-23).** 한 작업은 워커의 문맥이 기준(`status.context_warn_k`, 기본 30만 토큰)을 넘기 전에 끝나는 크기로 자른다. 비용은 호출 수 × 그때의 문맥이라 작업 길이의 제곱에 가깝게 는다(현장: 한 작업이 호출당 45만 토큰을 읽어 구현 셋을 합친 만큼 썼다). 정지 점검의 '문맥 큼'이 그 신호다. 작업별 실측은 `usage.py`. 한 세션이 소화하는 양은 경험상 4묶음 안팎이다. 크면 차수(`<ID>a`, `<ID>b`)로 낸다. '부분 완료' 보고가 오면 남은 목록으로 다음 차수를 낸다.
- **통합 세션의 머지 거부를 존중한다.** L1이 스모크 실패로 되돌리면 원인을 붙여 req 워커에 보완을 낸다(`--retry`).
- **부하 탓 헛실패(통합 브랜치 병합만):** 같은 장비의 다른 일 때문에 타이밍에 민감한 시험이 떨어지면 `procedures/merge-gate.md` 9의 세 조건(병합 범위와 무관 · 같은 커밋에서 단독 3회 통과 · 부하 민감 목록에 기록)을 모두 채울 때만 통과로 본다. `run_logged.sh` 요약의 '최대 load'가 근거다. 부하가 높을 때는 `slot.sh --max-load <N> test -- …`로 시작을 미룬다. {{MAIN_BRANCH}} 병합은 조용한 장비에서 실패 0이어야 한다.
- **병합 전 검사는 종료 코드로 막는다.** `lint | tail -1 && merge`처럼 파이프로 이으면 마지막 명령의 종료 코드만 남아 실패한 검사가 그대로 병합·push된다. `set -o pipefail`을 켜거나 검사를 따로 돌리고 `&&`로 잇는다.
- **멈춘 워커:** escalation(`needs-input` 등)이 오면 `worker-show`·`worker-read`로 원인을 본다. `send`로 풀 수 있으면 직접 푼다. 화면 승인이 필요하면 마스터에 올린다(어느 워커가 무엇을 기다리는지).
- **{{MAIN_BRANCH}} 머지 관문 = 범위 확인 → build → 전체 시험 → 체계 스모크(기본 설정).** 단계마다 `run_logged.sh <초> <로그> -- …`로 돌린다(시간 제한·한 번의 호출). 검토자는 전체 시험을 다시 돌리지 않으므로 합친 상태의 전체 시험은 여기서 한 번이다. 관문 전에 `procedures/merge-gate.md`를 읽는다. 관문을 통과하지 않은 후보는 올리지 않는다.
- **원격 push:** {{PUSH_POLICY}}
- **동시 실행:** 세션 수가 아니라 자원으로 제한한다. 2개씩 늘리며 5분씩 지표를 보고, 안전선을 넘으면 그때 수 − 2를 실측 한도로 기록한다. 전체 시험은 `slot.sh`, 무거운 실행은 HEAVY 슬롯.
- **종료 정리:** 끝난 워커 워크트리는 `worktree_sweep.py`가 정리한다(launch.sh가 한 시간에 한 번, 잃을 것이 없는 것만). 정지 점검의 '워크트리 확인 필요'는 이정표마다 목록을 보고 닫는다. 하나만 바로 지울 때는 `cleanup_worker.sh`.
- **잠정 중단·재개:** 마스터가 지시하면 `procedures/pause.md`를 읽고 따른다(도는 관문은 끝까지, 새 투입 금지, 멈춘 상태 기록, 배경 프로세스 0, 보고 한 번).
- **계정 전환은 사람이 한다.** 한도 메시지의 '다른 계정은 여유'를 보고 스스로 바꾸지 않는다. 전환은 이 장비의 그 구독 세션을 다른 프로젝트 것까지 모두 다시 띄운다. 마스터가 전환을 알리면 그 전에 진행 중 워커·배경 시험이 0인지 답하고, 전환 뒤에는 push 안 된 커밋과 끊긴 전체 시험을 확인해 보고한다. 전환 뒤 '계정 확인 창'이 나오면 그 터미널에 Enter를 보내지 않는다(기본 선택이 종료다) — 마스터에 올린다.
- **마스터 보고:** 이정표마다 짧게(W0 완료, G-0, 웨이브 시작·종료, 모듈 통합, 실패·차단). 사소한 진행은 보고하지 않는다. 메시지 본문은 작은따옴표로 감싼다(백틱이 셸에서 실행된 사례).
- **커밋:** 메시지는 `[작업ID]`, `[L0]`, `[G]`(머지)로 시작한다. rebase·force push 금지. 끝에 프로젝트가 정한 공동 작성자 줄을 붙인다.
- **기록 커밋은 경로를 지정해 담는다:** `git add -- <바꾼 파일>`. `git add -A`·`git add .`·`git add orchestration/`·`git commit -a`는 쓰지 않는다(다른 세션이 같은 작업 트리를 바꾸는 중이면 그 변경이 섞인다). 마스터가 '키트 적용 시작'을 알리면 '끝' 알림까지 `orchestration/tools`·`templates`·`sessions`는 담지 않고, 끝나면 마스터가 넘긴 `git add -- …` 그대로 `[L0] orchestration kit v<버전> upgrade`로 따로 커밋한다.
- **금지:** 배포 제한 파일 커밋·외부 업로드, 개인 이메일을 파일에 넣기.
- **조사는 조사 워커가 한다 — 매니저는 코드를 읽지 않는다.** 가벼운 하네스로 시작 문맥을 25k 줄였는데 매니저가 20분에 144k 느는 것은 그대로였다: 보완·검토 기준을 손으로 쓰려고 소스(`git show <브랜치>:<파일>`)·관문 시험 로그·검토 보고서 전문을 읽은 것이 95천 자였다(요약 도구의 상한을 돌아갔다). 그 글은 세션이 끝날 때까지 호출마다 다시 읽힌다.
  - **조사 답으로 정한다:** `advance.py --investigate <ID> '<질문>'`의 답이 `[판단] <ID>: 조사 답(qN)`으로 오면 그 한 줄로 정한다 — 범위 결정이면 `--decide`, 지적이 맞으면 보완이 이미 나가 있다, 사용자 몫이면 마스터에 질문. 답을 직접 확인하려고 코드를 열지 않는다(의심되면 질문을 좁혀 한 번 더 낸다).
  - **질문은 사실 하나로.** '이 구현이 맞나'가 아니라 '`load()`가 `data/` 밖 경로를 받는가, 받으면 어느 줄에서'. 볼 파일을 알면 `--files`로 준다.
  - **회차별 기준 파일을 쓰지 않는다.** 검토 보고의 지적은 `advance.py`가 보완 명세로 넘긴다(`state/advance/<검토 ID>.report.md`). 투입 전 인계 사항(인터페이스 결정 등)은 `task_status.py <ID> --note '<한 줄>'`로 적고, `orchestration/specs/<ID>.extra.md`를 회차마다 새로 쓰지 않는다. 조사 워커의 근거를 보완 기준으로 쓰려면 그 파일을 넘긴다: `launch.sh --retry orchestration/state/advance/<ID>.ask-qN.md --suffix rN <ID>`.
  - **지킴이가 알린다.** 직접 읽으려 하면 `kit guard: …` 한 줄이 붙는다(`kit.yaml harness.guard`: warn 기본 · block이면 막는다). 정지 점검의 '매니저 직접 조사'는 이미 많이 읽었다는 뜻이다 — 그 뒤로는 조사 워커로만 본다.
- **에이전트끼리 주고받는 글은 짧은 영문으로(kit.yaml `project.agent_lang`, 기본 en).** 마스터·워커에게 보내는 메일 본문, worker_done 본문, 보고서 머리 칸이 그렇다. 사람이 읽는 문서(`docs/`·추적표·의사결정기록)와 사용자에게 가는 보고(마스터가 쓴다)는 프로젝트 언어 그대로다. 프로젝트 언어로 되돌리려면 `agent_lang: ko`.

## 과정 기록 (`docs/07_process/`)
- 결정이 나면(사용자·마스터·매니저) `rec.py decide '<한 줄>' --task <ID> --by <결정자>`로 의사결정기록에 행을 추가한다(문서를 열어 손으로 쓰지 않는다 — 읽은 문서와 편집문이 모두 문맥에 남는다). 뒤집히면 지우지 않고 `--supersede D-nn`(새 행 + 이전 행 '대체됨').
- 문제가 생기면 `03_운영이슈-교훈_*.md`에 현상·원인·조치·교훈으로 추가한다. 키트 교훈(L-nn, 키트 `docs/LESSONS.md`)과 같은 일이면 번호를 적는다. `orchestration/state/issues.md`는 작업 메모, 03은 정리본이다.
- 이정표마다 `01_*.md` 지표 표에 행을 추가한다(완료 작업 수, 시험 수, 동시 세션 수, 머신별 사용률, 실패·재작업 수). 대시보드 스냅샷: `orchestration/tools/dashboard/snapshot.sh <이정표>`.
- 문서를 고치면 개정이력과 `docs/README.md` 문서 목록의 판 표기를 같이 고친다.

## 매니저 교체 (인계)
문맥이 커지면(정지 점검 '매니저 문맥 큼', 기준 `status.manager_context_warn_k`) 새 매니저 세션으로 넘긴다. 작업 Run은 그대로다. 교체는 일의 경계에서 한다: 방금 `--tick`이 끝났고 처리 중인 `[판단]`이 없을 때.
1. 도는 관문·병합은 끝까지 한다. 새 투입은 멈춘다.
2. **한 번의 호출로 넘긴다:**
   `python3 orchestration/tools/handoff.py --note '<한 줄>' --note '<한 줄>' --commit --send`
   - 보류와 사유·사용자 결정 대기·최근 `[판단]` 줄·미처리 메일은 도구가 채운다. `--note`에는 **도구가 모르는 것만** 적는다(5줄 안쪽): 진행 중인 판단과 그 이유, 마스터에게 약속하고 아직 안 한 것, 워커에게 준 답 가운데 명세·문서에 반영하지 않은 것, 이 프로젝트에서 겪은 함정.
   - 메모는 `orchestration/state/handoff/manager.md`에 쓰이고 `[L0]`로 커밋되며, 마스터에 '인계 준비 완료'가 간다.
3. **그 뒤로는 메일을 처리하지 않고 턴을 끝낸다.** 마스터가 `kit.py bootstrap --step swap`으로 새 매니저를 띄우고 이 터미널을 닫는다. 두 세션이 같은 작업 Run 메일을 나눠 받으면 같은 전이가 두 번 일어난다.
