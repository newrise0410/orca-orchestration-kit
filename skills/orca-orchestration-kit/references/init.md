# init 흐름 (새 프로젝트에 키트 적용)

`KIT` = `python3 <스킬 폴더>/scripts/kit.py`. 어느 단계든 `--dry-run`을 붙이면 쓰거나 실행하지 않고 계획만 출력한다.

1. **묻는다** (한 번에 묶어서, 권장 기본값을 같이 제시한다)
   - 대상 저장소 경로 (git 저장소여야 한다. 아니면 `git init`을 제안)
   - 프로젝트 이름, 짧은 slug(영소문자, 컨테이너·네트워크 접두)
   - 모듈 목록: `키:이름:약칭` (예: `api:API 서버:API,web:웹 UI:WEB`). 모듈 하나 = `int/<키>` 통합 브랜치 = L1 통합 세션 하나
   - **원격 운영:** 브랜치를 `origin`에 올리는가(기본), 아니면 로컬 전용인가(`--git-remote ''`: 원격 push가 운영 재배포를 일으키는 저장소). 원격이면 승인이 필요한 보호 브랜치(`--protected main`)와 **관문 통과 뒤 그 브랜치 push를 미리 승인할지**(`--gate-push auto`: 관문 통과·시험 실패 0·배포 제한 0건이면 매니저가 올리고 보고만 한다 / 기본 `ask`: 마스터를 거쳐 사용자 승인. 사용자가 자리를 비우는 시간이 길면 `auto`가 아니면 그 시간만큼 push가 밀린다)
   - 검토 단계: `none`(기본) / `defense`(SRR→SFR→PDR→CDR) / `product`(REQ→SPEC→DESIGN→RELEASE). 이름만 바꾸려면 설치 후 kit.yaml
   - 실행 격리(`--run`): 동시 세션이 빌드·시험·시뮬을 돌리면 권장. 프로필(예: `ros2`). 원격 머신(`--remote user@host`)
   - **모델 자동 라우팅에 쓸 구독**(`--agents claude,codex,antigravity,grok`). 기본은 설치된 CLI 전부. 목표는 balanced(설치 후 `orchestration/models.yaml`)
   - **키트 새 판(`--update-mode`):** `auto`(기본: 도는 작업이 없을 때 스스로 적용하고 로컬에 커밋한다. push는 하지 않는다) / `notify`(알리기만) / `off`. auto는 키트 저장소의 main에 올라온 코드를 이 장비에서 돌린다는 뜻이다 — 사용자에게 그대로 말하고 정하게 한다
   - 빌드·시험 명령, 배포 제한 파일 패턴(기본 `*.pdf,.orca/`)
   - **역할별 모델·effort**(기획·구현·검토·판단 세션): 기본은 모두 auto(라우팅이 작업마다 고른다)이고, 대부분 그대로 둔다. 정하고 싶은 것이 있는지만 묻는다(예: "구현은 claude-opus로", "검토는 high 이상"). 값은 설치 뒤 6단계에서 넣는다
2. **계획을 보여 준다:** `KIT init --target <경로> … --dry-run`. 파일 배치 목록을 사용자에게 요약한다.
3. **깐다:** 같은 명령에서 `--dry-run`을 뺀다. 이미 있는 파일은 덮어쓰지 않는다(필요하면 사용자 확인 후 `--force`).
4. **tasks.yaml W0 초안을 함께 만든다.**
   - init이 만든 초안(F-00a 기획 → F-00b 유사 오픈소스 조사·반영 → F-01 계약 → F-02 공통 라이브러리 → F-03 골격 → G-0 → I-<모듈> → S-01)을 사용자에게 보여 준다.
   - **기획과 유사 오픈소스 조사는 개발 착수 전의 기본 단계다.** 사용자가 따로 말하지 않아도 거친다. `F-00a`는 hold로 깔린다: 요구를 사용자와 인터뷰해(제품과 사용자, 핵심 기능, 실행 환경, 제약) 매니저에게 넘기고(`specs/F-00a.extra.md`) hold를 풀게 한다. `F-00b`가 낸 사용자 결정 사항(범위·모듈 구성·토대 프로젝트 채택·기술 스택의 큰 방향)을 확정받은 뒤에 `F-01`을 낸다. 요구·설계 문서가 이미 있는 프로젝트는 `F-00a`를 지우거나 merged로 두고 `F-00b`만 돌린다.
   - 실제 경로(`write_scope`)와 acceptance를 프로젝트에 맞게 고친다. 요구 문서가 있으면 요구사항마다 W1 L2 작업(`R-<약칭>-nnn`)을 넣고 I-<모듈> deps에 잇는다.
   - **계약이 먼저다.** 모듈 사이 인터페이스·공통 규약·골격을 W0에 넣어야 W1을 병렬로 돌릴 수 있다.
   - 작업마다 모델을 정하려면 `agent`·`model`·`effort`를 준다. 큰 구현은 4묶음 안팎으로 나눠 차수(`<ID>a`, `<ID>b`)로.
   - 고칠 때마다 `python3 <대상>/orchestration/tools/validate_dag.py --repo <대상>`이 오류 0이어야 한다.
   - RTM(`docs/<요구 폴더>/01_요구사항추적표_*.md`)에 같은 ID로 행을 넣는다.
5. **커밋과 W0 브랜치:** 사용자 확인 뒤 `git add -A && git commit -m "[L0] orchestration kit v<버전> init"`, 이어서 `git branch int/common <메인>`(원격 운영이면 `git push origin <메인> int/common`은 사용자에게 묻는다).
   이 뒤의 단계(모델 설정·`specs/F-00a.extra.md`·bootstrap)가 `models.yaml`·`kit.yaml`을 다시 바꾼다. 그 변경은 매니저가 기동하면서 `[L0]`로 묻지 않고 커밋한다(`MANAGER.md` 0-5). 마스터가 따로 커밋하거나 매니저에게 묻게 두지 않는다.
6. **모델 확인:** `python3 <대상>/orchestration/tools/models.py discover` — 구독별 CLI·모델 목록. ✗인 카탈로그 모델은 이유를 사용자에게 알린다(로그인 안 됨, 구독에 없는 모델). 이어서 `models.py plan`으로 W0 배분을 보여 준다.
   사용자가 역할별 모델·effort를 정했으면 `KIT setup --target <경로> --set work.model=<카탈로그 키> --set review.min_effort=high …`로 넣고(`--dry-run`으로 먼저 본다), 정하지 않았으면 `KIT setup --target <경로>`로 지금 값(auto)만 보여 준다. 나중에 언제든 같은 명령으로 바꿀 수 있다고 알린다.
   **깔린 문맥 줄이기를 정한다(매니저를 띄우기 전에):** `python3 <대상>/orchestration/tools/harness.py`가 끌 후보(플러그인·스킬·MCP·커넥터·시작 훅)를 설명·최근에 쓴 횟수와 함께 보인다. init은 끄지 않는다. 계획한 작업과 이 저장소에서 여는 세션(사용자가 직접 여는 것 포함)에 필요한 것을 당신이 골라 `harness.py --keep '<이름,…>'`(없으면 `--keep none`)로 적용하고, 남긴 것과 끈 것을 사용자에게 한 줄로 알린다.
7. **훅:** `KIT bootstrap --target <경로> --step hooks` — pre-push 훅(로컬 전용·보호 브랜치·배포 제한 파일 검사)을 공용 git 디렉터리에 깐다. 다른 훅이 있으면 멈추니 사용자와 정한다.
8. **마스터 Run:** `KIT bootstrap --target <경로> --step master-run` → kit.yaml `orca.master_run`.
9. **매니저 워커:** `KIT bootstrap --target <경로> --step manager`. `MANAGER.md`(+`MANAGER.local.md`)에 Run ID를 채운 명세로 워커를 띄운다.
   **턴을 끝낸다.** 매니저가 `run:<마스터 Run>`으로 '매니저 기동'(작업 Run ID 포함)을 `question`으로 보내면 Orca가 깨운다.
10. **메일함 운영으로 전환:** `KIT bootstrap --target <경로> --step abandon --work-run <매니저가 보고한 Run>`.
   `worker-abandon`은 감독만 해제하고 프로세스는 둔다. 이후 매니저와는 `send --to run:<작업 Run>`으로만 주고받는다. kit.yaml이 바뀌었으니 매니저에게 커밋을 지시한다.
11. **대시보드:** `KIT bootstrap --target <경로> --step dashboard` → `http://127.0.0.1:<port>/`. 포트를 다른 프로세스가 쓰고 있으면 빈 포트로 옮기고(`kit.yaml dashboard.port` — 매니저에게 커밋 지시), 이 프로젝트의 대시보드가 답하는지 확인한 뒤에만 주소를 낸다(안 뜨면 오류와 로그 끝).
   - 재부팅·로그아웃 뒤에도 띄우려면 `--persist`(systemd user 서비스 설치·linger 확인·앞서 띄운 서버 정리까지 한 번에).
   - 같은 tailnet의 기기에서 보게 하려면 `--tailnet`(빈 HTTPS 포트에 `tailscale serve`. Funnel은 쓰지 않는다). **공개는 사용자 결정이다.** 주소는 화면에만 나오고 저장소에 적지 않는다.
   - 내리기: `--stop`(`--tailnet`을 같이 주면 공개도 내린다). `pkill -f`로 찾아 끄지 않는다(부른 셸과도 맞는다).
12. 사용자에게 보고: 설치한 모듈, 원격 운영 방식, W0 작업 수, Run ID, 대시보드 주소, 다음 할 일(매니저가 W0 투입).
