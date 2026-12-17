#!/usr/bin/env bash
# 키트 회귀 시험 (임시 폴더에서만 돈다. Orca·네트워크 불필요)
#   사용: tests/smoke.sh [작업 폴더]     종료코드 0 = 전부 통과
set -uo pipefail
KITSRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
W="${1:-$(mktemp -d)}"; mkdir -p "$W"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=dev@t.invalid GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=dev@t.invalid
# 하네스 설정(tools/harness.py)이 이 장비의 실제 Claude 설정을 읽지 않게 한다(빈 설정 폴더). 측정도 대역으로
mkdir -p "$W/hhome"; export KIT_HARNESS_HOMES="$W/hhome"; export KIT_HARNESS_MEASURE_CMD="echo '{\"usage\": {\"input_tokens\": 100, \"cache_creation_input_tokens\": 30000}}'"
unset ORCA_TERMINAL_HANDLE
export ORCA_CLI_COMMAND="$W/no-orca"; printf '#!/bin/sh\necho "{\\"ok\\":false}"; exit 1\n' > "$ORCA_CLI_COMMAND"; chmod +x "$ORCA_CLI_COMMAND"
# 구독 CLI 대역(모델 목록만 답한다) — 라우팅 시험을 이 머신의 실제 구독과 떼어 놓는다
B="$W/bin"; mkdir -p "$B"
cat > "$B/claude" <<'SH'
#!/bin/sh
exit 0
SH
cat > "$B/codex" <<'SH'
#!/bin/sh
echo '{"models":[{"slug":"gpt-6-astra"},{"slug":"gpt-6.1-sol"},{"slug":"gpt-6.2-sol"},{"slug":"gpt-6.1-terra"},{"slug":"gpt-6-luna"},{"slug":"gpt-9-new"}]}'
SH
cat > "$B/agy" <<'SH'
#!/bin/sh
printf 'gemini-4-neon-low\tL\ngemini-4-neon-medium\tM\ngemini-4-neon-high\tH\ngemini-4-neon-xhigh\tX\ngemini-4-carbon-low\tL\ngemini-4-carbon-medium\tM\ngemini-4-carbon-high\tH\ngemini-3.8-flash-low\tF\nclaude-opus-5-5-medium\tO\n'
SH
cat > "$B/grok" <<'SH'
#!/bin/sh
V="$(dirname "$0")/grok.ver"
case "$1" in
  --version) echo "grok $(cat "$V" 2>/dev/null || echo 1.0.0) (abc) [stable]" ;;
  update) echo "updated"; echo 1.0.1 > "$V" ;;
  *) echo "Available models:"; echo "  * grok-4.7 (default)"; echo "  - grok-4.7-build-fast"; echo "  - grok-4.6" ;;
esac
SH
chmod +x "$B"/*; export PATH="$B:$PATH" KIT_ORCA_HOME="$W/orca-home" XDG_CACHE_HOME="$W/cache"
unset KIT_GATE_ROOT
# 키트 새 판 확인(kit_update.py)은 [kf11]에서만 켠다: 다른 시험의 바퀴가 배경 프로세스를 띄우지 않게
export KIT_NO_UPDATE=1
# 앞의 시험들은 관문·사전 시험을 바퀴 안에서 돌린다(flow.gate_background: false와 같은 길). 배경 줄(jobs.py)은 [kf6]에서 따로 켜고 본다
export KIT_GATE_SYNC=1
# 이 장비의 진짜 임시 폴더는 건드리지 않는다(쉬는 시험 임시 폴더 정리 · 임시 폴더 여유 경고는 [kf7]에서 만든 자리로 본다)
export KIT_NO_TMP_SWEEP=1 KIT_TMP_WARN_PCT=0
pass=0; fail=0
ok()  { pass=$((pass+1)); echo "  ok   $1"; }
bad() { fail=$((fail+1)); echo "  FAIL $1"; }
check() { local name=$1; shift; if "$@" >/dev/null 2>&1; then ok "$name"; else bad "$name"; fi; }
has() { grep -q -- "$2" <<<"$1"; }
# GNU·BSD(macOS) 공용: GNU sed만 -i를 인자 없이 받고, GNU date만 -d를 안다. 시험은 이 둘로만 고치고 시각을 만든다
sedi() { if sed --version >/dev/null 2>&1; then sed -i "$@"; else sed -i '' "$@"; fi; }
ago() { python3 -c 'import sys,time;print(time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(time.time()-int(sys.argv[1]))))' "$1"; }   # ago <초> → 그만큼 전 '%F %T'

# 키트 사본(git 이력 1개)으로 시험한다 — upgrade 3방향 병합 시험에 이력이 필요하다
K="$W/kit"; rm -rf "${K:?}"; mkdir -p "$K"
(cd "$KITSRC" && git ls-files -co --exclude-standard -z | tar -cf - --null -T - 2>/dev/null) | tar -xf - -C "$K"   # cp --parents는 GNU 전용
git -C "$K" init -q -b main && git -C "$K" add -A && git -C "$K" commit -qm base
KIT="python3 $K/skills/orca-orchestration-kit/scripts/kit.py"

echo "[1] init (로컬 전용 운영)"
R="$W/proj"; rm -rf "${R:?}"; mkdir -p "$R"; git -C "$R" init -q -b main; git -C "$R" commit -q --allow-empty -m root
out=$($KIT init --target "$R" --answers "$K/examples/demo-project/answers.yaml" --git-remote '' 2>&1); echo "$out" | tail -3 >/dev/null
check "init 종료코드 0" test -f "$R/.orca-kit/installed.json"
check "VERSION 파일과 kit-manifest.yaml version 일치" test "$(tr -d '[:space:]' < "$K/VERSION")" = "$(python3 -c "import yaml;print(yaml.safe_load(open('$K/kit-manifest.yaml'))['version'])")"
check ".gitignore: drive 상태 파일(drive.json·drive/) 무시" bash -c "cd $R && git check-ignore -q orchestration/state/drive.json && git check-ignore -q orchestration/state/drive/requests.jsonl"
left=$(grep -rl '{{[A-Z_]*}}' "$R/orchestration" "$R/AGENTS.md" "$R/docs" | grep -v 'sessions/MANAGER.md' || true)
check "남은 {{자리표시자}} 없음(MANAGER 제외)" test -z "$left"
check "kit.yaml git_remote 빈 값" grep -q 'git_remote: ""' "$R/orchestration/kit.yaml"
check "AGENTS: 원격 push 금지 문구" grep -q '원격에 push하지 않는다' "$R/AGENTS.md"
check "procedures 설치" test -f "$R/orchestration/sessions/procedures/merge-gate.md"
check ".gitignore: 대시보드 도구는 추적, 루트 출력만 무시" bash -c "cd $R && ! git check-ignore -q orchestration/tools/dashboard/build.py && git check-ignore -q dashboard/index.html"
cd "$R" && git add -A && git commit -qm "[L0] init"
T=orchestration/tools

echo "[2] DAG·렌더링"
check "validate_dag 오류 0" python3 $T/validate_dag.py -q
# W0 초안: 기획(F-00a, hold) → 유사 오픈소스 조사·반영(F-00b) → 계약(F-01)
check "W0 초안: 기획 → 유사 오픈소스 조사 → 계약 순서" python3 -c "
import yaml; t={x['id']:x for x in yaml.safe_load(open('orchestration/tasks.yaml'))['tasks']}
assert t['F-00a']['deps']==[] and t['F-00a'].get('hold') and t['F-00b']['deps']==['F-00a'] and t['F-01']['deps']==['F-00b']
assert t['F-00b']['write_scope']==t['F-00a']['write_scope'] and all(p.startswith('docs/') for p in t['F-00a']['write_scope'])"
check "tasks.yaml에 YAML 앵커(&·*)가 없음" bash -c "! grep -nE '(: |- )[&*]id[0-9]' orchestration/tasks.yaml"
check "기획이 보류면 투입 가능 작업 없음" test -z "$(python3 $T/render_spec.py --list-ready)"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run F-00a 2>&1); check "F-00a는 hold라 투입 보류" has "$o" "보류 중"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run F-01 2>&1); check "F-01은 조사(F-00b) 전에는 보류" has "$o" "선행 미완료"
check "F-00b는 조사 태그로 분류" bash -c "python3 $T/models.py route F-00b 2>&1 | grep -q '태그.*research'"
for i in F-00a F-00b; do python3 $T/task_status.py $i merged >/dev/null; done
python3 $T/render_spec.py F-01 >/dev/null
check "F-01 명세: 로컬 push 명령" grep -q 'git push . HEAD:int/common' orchestration/specs/F-01.md
check "F-01 명세: 큰 문서 선독 지시 없음" bash -c "! grep -q 'orchestration/README.md\`(구조)를 읽어라' orchestration/specs/F-01.md"
check "--list-ready = F-01(W0 포함)" test "$(python3 $T/render_spec.py --list-ready)" = "F-01"

echo "[3] launch 투입 조건 (dry-run)"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run S-01 2>&1); check "S-01 선행 미완료로 보류" has "$o" "선행 미완료"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run F-01 2>&1); check "int/common 없으면 보류+안내" has "$o" "git branch int/common main"
git branch int/common main
o=$(KIT_RUN=run_x $T/launch.sh --dry-run F-01 2>&1); check "F-01 투입 명령(--base-branch int/common)" has "$o" "--base-branch int/common"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --worktree path:/x --force S-01 2>&1); check "기존 워크트리엔 생성 플래그 없음" bash -c "! grep -q -- '--name' <<<\"\$0\"" "$o"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run G-0 2>&1); check "게이트는 투입 거부" has "$o" "게이트"
for i in F-01 F-02 F-03 G-0; do python3 $T/task_status.py $i merged >/dev/null; done
check "L1(I-API)은 기본(flow.l1_launch: gate)에서 모듈의 req가 deps에 없으면 투입 가능이 아니다" bash -c "! python3 $T/render_spec.py --list-ready | grep -qx I-API"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run I-API 2>&1); check "기본(gate)에서 req 없는 L1 투입은 이유를 알리고 보류" has "$o" "모듈의 req(L2)가 deps에 없음"
sedi 's/^  l1_launch: gate/  l1_launch: standing/' orchestration/kit.yaml
check "flow.l1_launch: standing이면 L1(I-API)은 L2 선행을 기다리지 않음" bash -c "python3 $T/render_spec.py --list-ready | grep -qx I-API"
python3 - <<'PY'
import re
p='orchestration/tasks.yaml'; s=open(p,encoding='utf-8').read()
s=re.sub(r"(?m)^(\s*)- id: I-WEB\n", lambda m: f"{m.group(0)}{m.group(1)}  hold: 마스터 승인 대기\n", s, count=1); open(p,'w',encoding='utf-8').write(s)
PY
check "hold 작업은 투입 가능에서 빠짐" bash -c "! python3 $T/render_spec.py --list-ready | grep -qx I-WEB"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run I-API 2>&1); check "int/api 없으면 L1 보류" has "$o" "G-0에서 만든다"
git branch int/api main; git branch int/web main
o=$(KIT_RUN=run_x $T/launch.sh --dry-run I-API 2>&1); check "standing 운영의 L1 투입은 --keep-open" has "$o" "--keep-open"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --review F-01 2>&1); check "--review: 기준 main, req/F-01-RV" bash -c "grep -q -- '--base-branch main' <<<\"\$0\" && test -f orchestration/specs/F-01.review.md && grep -q 'req/F-01-RV' orchestration/specs/F-01.review.md" "$o"
cp orchestration/kit.yaml "$W/kit.yaml.pre-rv"; cp orchestration/state/dispatch.tsv "$W/dispatch.pre-rv"
sedi '/^review:/,/^[a-z]/{s/^  agent: ""/  agent: "claude"/;s/^  model: ""/  model: "claude-opus-5-5"/;s/^  effort: ""/  effort: "high"/;}' orchestration/kit.yaml
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --review F-01 2>&1); check "검토 1회차: kit.yaml review.effort 그대로(high)" bash -c '! grep -q "회차: 좁은 확인" <<<"$0" && grep -q -- "--effort high" <<<"$0"' "$o"
printf 'F-01-RV\ttask_r\tctx_r1\tf-01-rv\t2026-01-01 10:00:00\tclaude\tclaude-opus-5-5\thigh\t\t\t\n' >> orchestration/state/dispatch.tsv
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --review F-01 2>&1); check "검토 2회차: 좁은 확인이라 effort 한 단계 낮춤(high → medium)" bash -c 'grep -q "검토 2회차: 좁은 확인이라 effort high → medium" <<<"$0" && grep -q -- "--effort medium" <<<"$0"' "$o"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --review --effort high F-01 2>&1); check "검토 2회차라도 --effort를 주면 그것" bash -c '! grep -q "좁은 확인" <<<"$0" && grep -q -- "--effort high" <<<"$0"' "$o"
cp "$W/kit.yaml.pre-rv" orchestration/kit.yaml; cp "$W/dispatch.pre-rv" orchestration/state/dispatch.tsv
printf -- '- 오류 입력 처리 누락\n' > "$W/notes.md"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --retry "$W/notes.md" --suffix r1 F-01 2>&1); check "--retry 명세에 지적 포함" grep -q '오류 입력 처리 누락' orchestration/specs/F-01.retry-r1.md
check "task-yaml effort만 있으면 경고" bash -c "python3 - <<'PY'
import sys; sys.path.insert(0,'orchestration/tools'); import validate_dag
r=validate_dag.validate('tasks:\n  - {id: A, layer: L2, module: api, effort: high, acceptance: x}\n', {})
sys.exit(0 if any('effort' in w for w in r['warnings']) else 1)
PY"

echo "[4] 보관 (archive_tasks)"
before=$(python3 -c "import yaml;print(len(yaml.safe_load(open('orchestration/tasks.yaml'))['tasks']))")
check "archive 실행" python3 $T/archive_tasks.py
after=$(python3 -c "import yaml;print(len(yaml.safe_load(open('orchestration/tasks.yaml'))['tasks']))")
check "tasks.yaml에서 merged 6개가 빠짐" test $((before-after)) -eq 6
check "보관 뒤 validate 오류 0" python3 $T/validate_dag.py -q
check "보관 뒤 I-API 투입 가능 유지" bash -c "python3 $T/render_spec.py --list-ready | grep -qx I-API"
check "status.py --no-orca" bash -c "python3 $T/status.py --no-orca | grep -q '보관 6'"
check "대시보드가 보관 작업까지 읽음" bash -c "python3 $T/dashboard/build.py --out $W/dash.html >/dev/null 2>&1 && grep -q 'F-01' $W/dash.html"
git add -A && git commit -qm "[L0] archive"

echo "[5] sync_main (체크아웃을 바꾸지 않음)"
git worktree add -q "$W/l0" int/common
(cd "$W/l0" && echo x > docs/note.md && git add -A && git commit -qm "[L0] note")
cur=$(git branch --show-current)
o=$(cd "$W/l0" && orchestration/tools/sync_main.sh 2>&1); check "sync_main 성공" bash -c "git merge-base --is-ancestor int/common main"
check "현재 체크아웃 브랜치 그대로" test "$(git branch --show-current)" = "$cur"
check "main 체크아웃 파일도 갱신(ff)" test -f docs/note.md

echo "[6] pre-push 훅"
B="$W/remote.git"; git init -q --bare "$B"; git remote add origin "$B"
check "훅 설치" $T/install_hooks.sh
check "로컬 전용이면 원격 push 거부" bash -c "! git push -q origin main 2>/dev/null"
check "로컬 브랜치 갱신(git push .)은 통과" git push -q . main:refs/heads/tmp-local
sedi 's/git_remote: ""/git_remote: "origin"/; s/protected_branches: \[\]/protected_branches: [main]/' orchestration/kit.yaml
check "보호 브랜치는 승인 없이 거부" bash -c "! git push -q origin main 2>/dev/null"
check "KIT_PUSH_OK=1이면 통과" env KIT_PUSH_OK=1 git push -q origin main
git checkout -q -b req/x && mkdir -p customer && echo s > customer/a.txt && git add -A && git commit -qm "[x] restricted"
check "배포 제한 파일 push 거부" bash -c "! git push -q origin req/x 2>/dev/null"
git checkout -q main; git checkout -q -- . 2>/dev/null

echo "[7] evidence_lint · slot"
mkdir -p docs/06_evidence/F-01; printf 'ok\n' > docs/06_evidence/F-01/report.md
o=$(python3 $T/evidence_lint.py 2>&1); rc=$?
check "증적 보고서에 머리 칸이 없으면 걸린다(요약의 단일 원천)" bash -c 'test "$1" = 1 && grep -q "report.md:1: 머리_칸 — report header missing" <<<"$0"' "$o" "$rc"
printf -- '---\nkit_report: 1\nid: F-01\nkind: impl\nverdict: pass\ncommit: abc1234\nfindings: []\nguarantees:\n  - {id: G1, met: yes, by: test_a}\nremaining: []\n---\n# 보고서\nok\n' > docs/06_evidence/F-01/report.md
check "깨끗한 증적 0건" python3 $T/evidence_lint.py
printf -- '---\nkit_report: 1\nkind: review\nverdict: block\nfindings:\n  - {id: H1, sev: H, one: "x"}\n  - {id: M1, sev: M}\nguarantees:\n  - {id: G1, met: maybe}\n---\nok\n' > docs/06_evidence/F-01/report.md
o=$(python3 $T/evidence_lint.py 2>&1)
check "머리 칸 형식 검사: H에 계열 없음 · 한 줄 없음 · met 값" bash -c 'grep -q "findings\[1\] (H1): H needs .family." <<<"$0" && grep -q "findings\[2\]: need" <<<"$0" && grep -q "guarantees\[1\]: need" <<<"$0"' "$o"
cp orchestration/kit.yaml "$W/kit.pre-hdr"; sedi 's/^  header: require .*/  header: off/' orchestration/kit.yaml
check "report.header: off면 머리 칸을 검사하지 않는다" python3 $T/evidence_lint.py
cp "$W/kit.pre-hdr" orchestration/kit.yaml
printf -- '---\nkit_report: 1\nid: F-01\nkind: impl\nverdict: pass\nfindings: []\nguarantees: []\nremaining: []\n---\nok\n' > docs/06_evidence/F-01/report.md
printf 'log /home/someone/src/x\nPATH=/usr/bin\n' > docs/06_evidence/F-01/run.log
check "홈 경로·PATH 덤프 잡음" bash -c "! python3 $T/evidence_lint.py"
rm -f docs/06_evidence/F-01/run.log
printf 'a@example.com b@sub.example.com\n' > docs/06_evidence/F-01/ok.md
check "이메일 허용 도메인: example.com·하위 도메인은 통과" python3 $T/evidence_lint.py docs/06_evidence/F-01/ok.md
printf 'c@notexample.com\n' > docs/06_evidence/F-01/bad.md
check "이메일 허용 도메인: notexample.com은 걸린다(끝 글자만 맞는 도메인)" bash -c "! python3 $T/evidence_lint.py docs/06_evidence/F-01/bad.md"
rm -f docs/06_evidence/F-01/ok.md docs/06_evidence/F-01/bad.md
check "slot.sh 실행" bash -c "$T/slot.sh test -- true"
check "slot.sh 종료코드 그대로" bash -c "$T/slot.sh test -- sh -c 'exit 7'; test \$? -eq 7"
# 슬롯 2개: 1번은 오래, 2번은 잠깐 잡혀 있으면 기다리는 쪽은 2번이 비자마자 잡는다(예전: 1번 잠금만 기다렸다)
KIT_SLOT_POLL=1 $T/slot.sh -n 2 test -- sleep 8 2>/dev/null & sa=$!
KIT_SLOT_POLL=1 $T/slot.sh -n 2 test -- sleep 1 2>/dev/null & sb=$!
sleep 0.4; t0=$(date +%s)
KIT_SLOT_POLL=1 $T/slot.sh -n 2 test -- true 2>/dev/null; dt=$(( $(date +%s) - t0 ))
check "slot.sh: 여러 슬롯 중 먼저 빈 것을 잡는다(${dt}초 < 6초)" test "$dt" -lt 6
wait $sa $sb
check "kitlib.suggest_slots: 코어 4·메모리 8 GiB당 1, 1~8" python3 -c "
import sys; sys.path.insert(0,'$T'); import kitlib as k
assert (k.suggest_slots(16,64),k.suggest_slots(4,8),k.suggest_slots(2,4),k.suggest_slots(16,16),k.suggest_slots(128,1024))==(4,1,1,2,8)"
check "설치: kit.yaml slots.test에 기계 기준 제안값과 근거" grep -Eq '^  test: [1-8] +# 설치 기계\(코어 [0-9]+·메모리 [0-9]+ GiB\) 기준 제안' orchestration/kit.yaml
# run_logged: 시간 제한·한 번의 호출(요약만)·묶음 전체 정리
printf '#!/bin/bash\necho "FAILED tests/test_a.py::test_x - assert 1"\nexec python3 -X faulthandler -c "\ndef spin():\n    while True: pass\nspin()"\n' > "$W/hang.sh"; chmod +x "$W/hang.sh"
o=$(KIT_RUN_GRACE=2 $T/run_logged.sh 2 "$W/rl/hang.log" -- "$W/hang.sh"); rc=$?
check "run_logged: 시간 제한이면 rc 124 · SIGABRT로 파이썬 스택이 로그에 · 실패 이름 요약" bash -c 'test "$2" = 124 && grep -q "시간 제한 2초로 끝냄 rc=124" <<<"$0" && grep -q "FAILED tests/test_a.py::test_x" <<<"$0" && grep -q "in spin" "$1" && ! grep -q "코어 덤프" <<<"$0"' "$o" "$W/rl/hang.log" "$rc"
check "run_logged: 시간 제한 뒤 남은 프로세스 없음" bash -c '! pgrep -f "[d]ef spin" >/dev/null'
o=$($T/run_logged.sh 20 "$W/rl/ok.log" -- bash -c 'echo hi; (sleep 31337; :) & exit 3'); rc=$?
check "run_logged: 명령 종료코드 그대로 · 출력은 로그로만 · 남은 묶음 정리" bash -c 'test "$2" = 3 && grep -q "rc=3" <<<"$0" && grep -q "^hi$" "$1" && grep -Eq "남은 프로세스 [0-9]+개를 정리" "$1" && ! pgrep -f "[s]leep 31337" >/dev/null' "$o" "$W/rl/ok.log" "$rc"
check "run_logged: 끝나면 실행 표시 파일 없음" bash -c 'test -z "$(ls "$(git rev-parse --git-common-dir)/orca-kit/runs/" 2>/dev/null)"'
# v0.23.1 이식성(macOS 기본 /bin/bash 3.2 · /usr/bin/python3 3.9): bash 3.2는 UTF-8 로캘에서 중괄호 없는 `$이름` 바로 뒤 한글의 첫 바이트를
# 이름으로 읽어 set -u로 죽는다(현장: run_logged.sh가 시간 제한 때 명령을 죽이기 전에 rc 1로 끝나 명령이 계속 돌았다)
co=$(python3 "$K/tests/compat.py" "$K" 2>&1); crc=$?
check "compat: 셸 \$이름 뒤 비ASCII 없음 · bash 4 기능 없음 · bash -n · 최소 Python 컴파일" test "$crc" = 0
[ "$crc" = 0 ] || printf '%s\n' "$co" | sed 's/^/       /'
mkdir -p "$W/compat-neg/tools"; cp "$K/tools/kitlib.py" "$W/compat-neg/tools/"
printf '#!/usr/bin/env bash\nset -u\npid=1; echo "묶음 \044pid에"\necho "\044{x^^}"\nsed \055i "s/a/b/" t.txt\n' > "$W/compat-neg/t.sh"   # \044 = $ (이 파일이 compat에 걸리지 않게)
cat > "$W/compat-neg/tools/fs.py" <<'PY'
x = None
print(f"{x or 'kit.yaml에 \"\" 줄'}")
PY
co=$(python3 "$K/tests/compat.py" "$W/compat-neg" 2>&1); crc=$?
check "compat: 중괄호 없는 \$pid 뒤 한글 · bash 4 대문자 확장 · GNU 전용 옵션을 잡는다" bash -c 'test "$1" = 1 && grep -q "t.sh:3: \$pid 바로 뒤에 비ASCII" <<<"$0" && grep -q "t.sh:4: bash 4+ 기능" <<<"$0" && grep -q "t.sh:5: GNU 전용" <<<"$0"' "$co" "$crc"
if grep -q "인터프리터를 못 찾아" <<<"$co"; then echo "  skip compat: 최소 판 Python이 없어 f-string 역슬래시 컴파일 확인 생략(KIT_MIN_PYTHON)"
else check "compat: 최소 판 Python에서 f-string 식 안 역슬래시를 잡는다" bash -c 'grep -q "컴파일 실패 .*fs.py:2" <<<"$0"' "$co"; fi
U8=$(locale -a 2>/dev/null | grep -iE '^(ko_KR|en_US|C)\.utf-?8$' | head -1); U8=${U8:-C.UTF-8}
o=$(LC_ALL=$U8 /bin/bash $T/run_logged.sh 2 "$W/rl/u8.log" -- sleep 13); rc=$?
check "run_logged($U8 · /bin/bash): 시간 제한이면 rc 124와 요약 · 명령도 끝난다" bash -c 'test "$1" = 124 && grep -q "시간 제한 2초로 끝냄 rc=124" <<<"$0" && ! pgrep -fx "sleep 13" >/dev/null' "$o" "$rc"
if command -v flock >/dev/null; then
  LC_ALL=$U8 KIT_SLOT_POLL=1 /bin/bash $T/slot.sh -n 1 u8 -- sleep 3 2>/dev/null & sa=$!
  sleep 0.5
  o=$(LC_ALL=$U8 KIT_SLOT_POLL=1 /bin/bash $T/slot.sh -n 1 u8 -- sh -c 'exit 5' 2>&1); rc=$?
  wait $sa
  check "slot.sh($U8 · /bin/bash): 다 찬 슬롯을 기다려 잡고 종료 코드 그대로" bash -c 'test "$1" = 5 && grep -q "모두 사용 중이다" <<<"$0" && grep -q "기다려 슬롯 1/1" <<<"$0"' "$o" "$rc"
else
  echo "  skip slot.sh UTF-8 대기: flock 없음"
fi
o=$(python3 - "$T" <<'PY'
import io, shutil, sys, contextlib
sys.path.insert(0, sys.argv[1]); import status
real = shutil.which
shutil.which = lambda n, *a, **k: None if n == "flock" else real(n, *a, **k)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    status.main(["--stall", "--no-orca"])
print(buf.getvalue())
shutil.which = real
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    status.main(["--stall", "--no-orca"])
print("WITH-FLOCK " + ("슬롯 제한 꺼짐" in buf.getvalue() and "LINE" or "NONE") if real("flock") else "WITH-FLOCK NONE")
PY
)
check "정지 점검: flock이 없으면 '슬롯 제한 꺼짐'과 brew install flock 안내 · 있으면 없음" bash -c 'grep -q "슬롯 제한 꺼짐: flock이 없어 slot.sh가 제한 없이 돈다.*brew install flock" <<<"$0" && grep -q "WITH-FLOCK NONE" <<<"$0"' "$o"

echo "[8] bootstrap · cleanup"
check "bootstrap --step 필수" bash -c "! $KIT bootstrap --target $R --dry-run 2>/dev/null"
o=$($KIT bootstrap --target "$R" --step manager --dry-run 2>&1); check "manager: --display-name 없음" bash -c "! grep -q -- '--display-name' <<<\"\$0\"" "$o"
check "abandon은 --work-run 필요" bash -c "! $KIT bootstrap --target $R --step abandon 2>/dev/null"
check "cleanup: 없는 워크트리면 보류(1)" bash -c "! $T/cleanup_worker.sh --dry-run nope req/x int/api"

echo "[9] upgrade"
U="$W/up"; rm -rf "${U:?}"; mkdir -p "$U"; git -C "$U" init -q -b main; git -C "$U" commit -q --allow-empty -m root
$KIT init --target "$U" --answers "$K/examples/demo-project/answers.yaml" >/dev/null
printf '\n<!-- 프로젝트 끝줄 -->\n' >> "$U/orchestration/templates/worker-spec.md"      # 프로젝트 수정(끝)
sedi '1s/$/ (키트 새 판)/' "$K/templates/sessions/worker-spec.md"; git -C "$K" commit -qam "kit change"   # 키트 변경(첫 줄)
mkdir -p "$U/x"; echo "프로젝트 파일" > "$U/orchestration/templates/review-spec.md"
python3 - "$U" <<'PY'
import json,sys; p=sys.argv[1]+'/.orca-kit/installed.json'; d=json.load(open(p)); d['files'].pop('orchestration/templates/review-spec.md'); json.dump(d,open(p,'w'))
PY
o=$($KIT upgrade --target "$U" --summary 2>&1)
check "자동 병합 판정" has "$o" "worker-spec.md: 자동 병합"
check "키트 밖 파일 판정" has "$o" "review-spec.md: 키트 밖 파일과 겹침"
$KIT upgrade --target "$U" --apply --summary >/dev/null 2>&1
check "병합 결과에 양쪽 변경" bash -c "head -1 $U/orchestration/templates/worker-spec.md | grep -q '키트 새 판' && grep -q '프로젝트 끝줄' $U/orchestration/templates/worker-spec.md"
check "키트 밖 파일은 보존 + .kit-new" bash -c "grep -q '프로젝트 파일' $U/orchestration/templates/review-spec.md && test -f $U/orchestration/templates/review-spec.md.kit-new"
check "다시 미리보기: 남은 건 키트 밖 파일뿐" bash -c "$KIT upgrade --target $U --summary | grep -c '^===' | grep -qx 1"
# .gitignore 키트 블록: 옛 판(dashboard/)을 upgrade가 매니페스트와 맞추고, 블록 밖의 줄은 그대로 둔다
sedi 's#^/dashboard/$#dashboard/#' "$U/.gitignore"; echo "mine.log" >> "$U/.gitignore"
check "옛 블록이면 대시보드 도구가 무시됨(재현)" bash -c "cd $U && git check-ignore -q orchestration/tools/dashboard/build.py"
o=$($KIT upgrade --target "$U" --summary 2>&1)
check "upgrade 미리보기: .gitignore 키트 블록 갱신" has "$o" ".gitignore: 키트 블록 갱신"
check "미리보기는 .gitignore를 바꾸지 않음" grep -qx 'dashboard/' "$U/.gitignore"
o=$($KIT upgrade --target "$U" --apply --summary 2>&1)
check "upgrade 적용: 매니저 커밋용 'git add -- <키트가 바꾼 경로만>'" bash -c 'l=$(grep "^  git add -- " <<<"$0"); grep -q "\.gitignore" <<<"$l" && grep -q "\.orca-kit/installed.json" <<<"$l" && ! grep -q -- " -A\| \.$\| orchestration/ " <<<"$l" && grep -q "orchestration kit v.* upgrade" <<<"$0"' "$o"
check "upgrade 미리보기: 적용 전 매니저에게 알리라는 안내" bash -c "$KIT upgrade --target $U --summary | grep -q '적용 직전에 매니저에게 알린다'"
check "upgrade 적용: 블록 갱신 + 블록 밖 줄 보존" bash -c "cd $U && grep -qx '/dashboard/' .gitignore && grep -qx 'mine.log' .gitignore && ! git check-ignore -q orchestration/tools/dashboard/build.py && git check-ignore -q dashboard/index.html"
check "다시 적용해도 .gitignore는 그대로" bash -c "! $KIT upgrade --target $U --summary | grep -q '.gitignore'"

echo "[10] 모델 자동 라우팅"
cd "$R"
M="python3 $T/models.py"
first() { head -1 <<<"$1"; }
o=$($M discover 2>&1)
check "discover: CLI 모델 목록 읽음" bash -c 'grep -q "codex: 모델 6개" <<<"$0" && grep -q "✓ codex-sol" <<<"$0"' "$o"
check "discover: 계열의 가장 높은 판(gpt-6.2-sol)·옛 판은 알림에서 뺌" bash -c 'grep -q "codex-sol .*gpt-6.2-sol .*계열 gpt-{v}-sol → 6.2판" <<<"$0" && grep -q "codex-astra .*gpt-6-astra .*→ 6판, 카탈로그 gpt-6.3-astra" <<<"$0" && grep -q "옛 판" <<<"$0" && ! grep -q "grok-4.6" <<<"$0"' "$o"
check "discover: 카탈로그에 없는 모델 알림" has "$o" "gpt-9-new"
check "캐시는 .gitignore" grep -q 'models_cache.json' .gitignore
o=$($M route --json S-01 2>/dev/null)
check "체계 통합(S-01)은 품질 4 이상" python3 -c "import json,sys;d=json.loads(sys.argv[1]);sys.exit(0 if d['quality']>=4 else 1)" "$o"
cat >> orchestration/tasks.yaml <<'YAML'

- id: X-DOC
  title: README 오타 수정
  layer: L2
  module: api
  branch: req/X-DOC
  base: int/api
  deps: []
  write_scope: [README.md]
  acceptance: "README의 오타를 고친다"
  status: todo
- id: X-PIN
  title: 고정 라우팅
  layer: L2
  module: api
  branch: req/X-PIN
  base: int/api
  deps: []
  write_scope: [api/pin/]
  acceptance: "고정한 모델로 띄운다"
  route: codex-sol
  difficulty: hardest
  status: todo
YAML
o=$($M route X-DOC 2>&1)
check "설치 기본값: 구현 워커는 후보 묶음(opus·sonnet·astra·sol·terra·carbon·neon·grok) 안에서 effort medium부터(그 아래로는 안 감) · 묶음 밖은 제외 사유" bash -c 'grep -q "^    work: medium" orchestration/models.yaml && grep -q "work: .*codex-astra" orchestration/models.yaml && grep -Eq "^\[X-DOC\] (claude-opus|claude-sonnet|codex-astra|codex-sol|codex-terra|agy-gemini-carbon|agy-gemini-neon|grok) " <<<"$0" && ! grep -Eq "^\[X-DOC\] .*(· (low|minimal)|-(low|minimal))" <<<"$0" && grep -q "routing.pool.work 밖" <<<"$0"' "$o"
python3 - <<'PY'   # 아래 라우팅 시험은 제한 없는 후보로 본다
import re
p = "orchestration/models.yaml"; s = open(p, encoding="utf-8").read()
s2 = re.sub(r"(?m)^  pool:\n    work: .*\n  min_effort:\n    work: .*\n", "", s); assert s2 != s; open(p, "w", encoding="utf-8").write(s2)
PY
o=$($M route X-DOC 2>&1)
check "쉬운 작업은 저가 모델(cost 1)" bash -c 'grep -Eq "^\[X-DOC\] (claude-haiku|codex-luna|agy-gemini-carbon) " <<<"$0"' "$o"
check "근거 출력(난이도·선택·다음 후보)" bash -c 'grep -q "난이도 근거" <<<"$0" && grep -q "다음 후보" <<<"$0"' "$o"
check "validate_dag: 잘못된 difficulty 경고" bash -c "python3 $T/validate_dag.py 2>&1 | grep -q 'X-PIN: difficulty'"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run X-PIN 2>&1)
check "route: 고정 → codex 계열 최신 gpt-6.2-sol" bash -c 'grep -q "route: codex-sol" <<<"$0" && grep -q -- "--agent codex --model gpt-6.2-sol" <<<"$0"' "$o"
check "계열: models.yaml이 model을 정하면 따라가지 않음 · {effort} 계열은 판별 ID" python3 -c "
import sys, yaml, tempfile; sys.path.insert(0,'$T'); import routing
f=tempfile.NamedTemporaryFile('w',suffix='.yaml',delete=False); yaml.safe_dump({'models':{'codex-sol':{'model':'gpt-6.1-sol'}}},f); f.close()
cat,_=routing.load('.',policy_path=f.name)
disc={'codex':{'models':['gpt-6.1-sol','gpt-6.2-sol']},'antigravity':{'models':['gemini-4-neon-low','gemini-4-neon-high','gemini-5-neon-low','gemini-5-neon-medium']}}
r=routing.resolve_catalog(cat,disc)['models']
assert r['codex-sol']['model']=='gpt-6.1-sol', r['codex-sol']
n=r['agy-gemini-neon']; assert n['model']=='gemini-5-neon-medium' and n['model_by_effort']=={'low':'gemini-5-neon-low','medium':'gemini-5-neon-medium'}, n
assert routing.vkey('5-5')==(5,5) and routing.family_regex('claude-opus-{v}-{effort}').match('claude-opus-5-5-high')"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --explain X-DOC 2>&1)
check "launch: 라우팅 결과로 --agent/--model" bash -c 'grep -q "라우팅: " <<<"$0" && grep -q "선택 근거" <<<"$0" && grep -Eq -- "--agent (claude|codex|antigravity|grok) --model" <<<"$0"' "$o"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --no-route X-DOC 2>&1)
check "--no-route: orca.agent 기본값" bash -c '! grep -q "라우팅" <<<"$0" && grep -q -- "--agent claude --worktree" <<<"$0"' "$o"
check "agy는 effort 대신 모델 ID 변형" python3 -c "
import sys; sys.path.insert(0,'$T'); import routing
m={'agent':'antigravity','model':'g-m','model_by_effort':{'low':'g-l','medium':'g-m','high':'g-h'}}
e,mid,_=routing.pick_effort(m,4.6,'balanced',3); assert e is None and mid=='g-h', (e,mid)"
# 교차 검토: F-03을 claude가 구현했다고 기록
printf 'F-03\ttask_1\tctx_1\tf-03\t2026-01-01 10:00:00\tclaude\tsonnet\thigh\tclaude-sonnet\t3.5\n' >> orchestration/state/dispatch.tsv
o=$($M route --review F-03 2>&1)
check "교차 검토: 구현(claude)과 다른 구독" bash -c 'l=$(head -1 <<<"$0"); grep -q "→ " <<<"$l" && ! grep -q "→ claude " <<<"$l"' "$o"
# 실패 이력: S-01을 claude-opus로 띄웠는데 todo로 되돌아왔다
printf 'S-01\ttask_2\tctx_2\ts-01\t2026-01-01 11:00:00\tclaude\topus\thigh\tclaude-opus\t4.0\n' >> orchestration/state/dispatch.tsv
o=$($M route S-01 2>&1)
check "실패 이력: 난이도 올림 + 실패 모델 피함" bash -c 'grep -q "앞선 시도 실패 1회" <<<"$0" && ! grep -q "^\[S-01\] claude-opus " <<<"$0"' "$o"
$M cooldown claude --min 30 --reason '사용량 한도' >/dev/null
o=$($M route F-01 2>&1)
check "쿨다운 구독은 제외" bash -c '! grep -q "^\[F-01\] claude-" <<<"$0" && grep -q "쿨다운" <<<"$0"' "$o"
$M cooldown --clear claude >/dev/null
# v0.32.1: 구독별 동시 상한은 기본이 무제한이다(max_concurrent: {}). 묶을 때만 setup.py --set concurrency…로 적는다
cp orchestration/models.yaml "$W/models.nocap"
o=$(python3 $T/setup.py 2>&1)
check "models.yaml 기본: 구독별 동시 상한 없음(max_concurrent: {}) — setup이 '무제한'으로 보이고 라우팅은 진행 수와 무관하게 고른다" python3 - "$o" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import kitlib, routing
assert "구독별 동시 상한 concurrency: 무제한" in sys.argv[1], sys.argv[1]
assert any(l == "  max_concurrent: {}" for l in open("orchestration/models.yaml", encoding="utf-8").read().splitlines())
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
cat, pol = routing.load(repo)
assert routing.concurrent_caps(pol) == {}
_, tasks = kitlib.all_tasks(repo, cfg)
d = routing.route(repo, cfg, "F-01", tasks, catalog=cat, pol=pol, extra_running={a: 50 for a in cat["agents"]})
assert d.get("key") and not d.get("cap_blocked") and not d.get("overcommit"), d
P = lambda v: routing.concurrent_caps({"routing": {"max_concurrent": v}})
assert P({"a": 4, "b": "unlimited", "c": None, "d": -1, "e": 0, "f": "무제한", "g": "3", "h": "x", "i": True}) == {"a": 4, "e": 0, "g": 3}
assert P(None) == {} and P("unlimited") == {} and P(4) == {}
PY
python3 $T/setup.py --set concurrency.codex=0 >/dev/null 2>&1
o=$($M route --review F-03 2>&1)
check "동시 상한이 찬 구독은 제외" bash -c '! head -1 <<<"$0" | grep -q "→ codex " && grep -q "동시 상한" <<<"$0"' "$o"
cp orchestration/models.yaml "$W/models.pre-cap"
o=$(python3 $T/setup.py --set concurrency=0 2>&1)
check "setup --set concurrency=<수>: 쓰는 구독마다 그 수를 적는다(0이면 '내지 않는다'는 뜻임을 알린다)" bash -c 'grep -q "동시 상한 전체 = 0" <<<"$0" && grep -q "0은 그 구독에 내지 않는다" <<<"$0" && grep -q "^  max_concurrent: {.*claude: 0" orchestration/models.yaml'  "$o"
o=$($M route --json F-01 2>/dev/null)
check "모든 구독이 동시 상한이면 넘겨 내지 않고 후보 없음(cap_blocked) — 기다린다" python3 -c "import json,sys;d=json.loads(sys.argv[1]);sys.exit(0 if d.get('key') is None and d.get('cap_blocked') and any('동시 상한' in v for v in d['excluded'].values()) else 1)" "$o"
sedi 's/^  overcommit: 0 .*/  overcommit: 1/' orchestration/models.yaml
o=$($M route --json F-01 2>/dev/null); o2=$($M route F-01 2>&1)
check "routing.overcommit: 1이면 상한 + 1까지 넘겨 내고 결정에 '상한 초과 투입'을 적는다" bash -c 'python3 -c "import json,sys;d=json.loads(sys.argv[1]);sys.exit(0 if d.get(\"key\") and d.get(\"overcommit\") is True else 1)" "$0" && grep -q "상한 초과 투입(routing.overcommit)" <<<"$1"' "$o" "$o2"
cp "$W/models.pre-cap" orchestration/models.yaml
o=$(python3 $T/setup.py --set concurrency=unlimited 2>&1); o2=$(python3 $T/setup.py --set concurrency.nope=2 2>&1; python3 $T/setup.py --set concurrency.codex=many 2>&1)
check "setup --set concurrency=unlimited: 적힌 상한을 모두 지워 처음 파일로 돌아간다(주석·바이트까지) · 모르는 구독·틀린 값은 거절" bash -c 'grep -q "동시 상한 전체 = 무제한" <<<"$0" && cmp -s orchestration/models.yaml "$2" && grep -q "모르는 구독 nope" <<<"$1" && grep -q "0 이상의 정수 | unlimited" <<<"$1"' "$o" "$o2" "$W/models.nocap"
sedi 's/^  agents: .*/  agents: [codex]/' orchestration/models.yaml
o=$($M route F-01 2>&1)
check "routing.agents 밖 구독은 안 씀" bash -c 'grep -q "^\[F-01\] codex-" <<<"$0"' "$o"
check "학습: merged·retry·재투입·검토 판정 점수" python3 -c "
import sys; sys.path.insert(0,'$T'); import routing
rows=[dict(kit_id='A',mode='new',ts='1',agent='claude',model='opus',key='claude-opus',difficulty='4',did='d1'),
      dict(kit_id='A',mode='new',ts='2',agent='codex',model='gpt-6.1-sol',key='',difficulty='4',did='d2'),
      dict(kit_id='A',mode='retry',ts='3',agent='codex',model='gpt-6.1-sol',key='codex-sol',difficulty='3',did='d3')]
cat,_=routing.load('.')
o={r['did']:r['score'] for r in routing.outcomes(rows,{'A':{'status':'merged'}},[],cat['models'])}
assert o=={'d1':0.0,'d2':0.6,'d3':1.0}, o
o={r['did']:r['score'] for r in routing.outcomes(rows,{'A':{'status':'merged'}},[{'kit_id':'A','ts':'2.5','score':0.3}],cat['models'])}
assert o['d2']==0.3, o"
$M feedback F-03 minor --note '경계값 누락' >/dev/null
o=$($M stats 2>&1)
check "stats: 실적 표 · 검토 판정 기록" bash -c 'grep -q "claude-sonnet" <<<"$0" && grep -q "F-03" orchestration/state/route_feedback.tsv' "$o"
mkdir -p "$KIT_ORCA_HOME"; printf '{"dailyAggregates":[{"day":"%s","model":"claude-opus-5-5","outputTokens":3000000}]}' "$(date +%F)" > "$KIT_ORCA_HOME/orca-claude-usage.json"
o=$($M stats 2>&1)
check "stats: Orca 사용량(오늘 출력 토큰)" has "$o" "claude: 오늘 3000k"
o=$(python3 $T/status.py --no-orca 2>&1); check "status.py --no-orca (라우팅 포함 설치본)" test -n "$o"
sedi 's/^  agents: .*/  agents: [claude, codex, antigravity, grok]/' orchestration/models.yaml
# snap 격리 설치본(/snap/bin/x → /usr/bin/snap)은 워커로 못 쓴다: worker_done·ask를 보낼 orca CLI를 실행하지 못한다
mkdir -p "$W/fake/usr/bin" "$W/bin2"; cp "$W/bin/agy" "$W/fake/usr/bin/snap"; ln -sf "$W/fake/usr/bin/snap" "$W/bin2/agy"
o=$(PATH="$W/bin2:$PATH" $M discover 2>&1)
check "snap 격리 agy는 제외" bash -c 'grep -q "snap 격리" <<<"$0" && grep -q "✗ agy-gemini-neon" <<<"$0"' "$o"
$M discover >/dev/null 2>&1
# Orca에서 꺼진 에이전트(agent_unconfigured)는 쿨다운하고 다시 라우팅한다
cat > "$W/fake-orca" <<'SH'
#!/bin/sh
case "$*" in
  *task-create*) echo '{"ok":true,"result":{"id":"task_abc123"}}' ;;
  *worker-list*) echo '{"ok":true,"result":{"workers":[]}}' ;;
  *worker-start*"--agent $FAKE_DISABLED "*) echo '{"ok":false,"error":{"code":"agent_unconfigured","message":"Agent launcher is disabled"}}'; exit 1 ;;
  *worker-start*) echo '{"ok":true,"result":{"dispatchId":"ctx_def456","state":"ready"}}' ;;
  *) echo '{"ok":false}'; exit 1 ;;
esac
SH
chmod +x "$W/fake-orca"
first_ag=$($M route --json X-DOC | python3 -c 'import sys,json; print(json.load(sys.stdin)["agent"])')
rm -f orchestration/state/cli_update.json
o=$(FAKE_DISABLED=$first_ag ORCA_CLI_COMMAND="$W/fake-orca" KIT_RUN=run_x $T/launch.sh X-DOC 2>&1)
check "launch: 하루 한 번 구독 CLI 업데이트 뒤 투입" bash -c 'grep -q "구독 CLI 업데이트" <<<"$0" && python3 -c "import sys;sys.path.insert(0,\"$1\");import routing;c,p=routing.load(\".\");sys.exit(1 if routing.update_due(\".\",p) else 0)"' "$o" "$T"
check "꺼진 에이전트 → 쿨다운 후 다른 구독으로 투입" bash -c 'grep -q "다시 라우팅" <<<"$0" && grep -q "ctx_def456" <<<"$0" && grep -q "\"$1\"" orchestration/state/cooldown.json && ! tail -1 orchestration/state/dispatch.tsv | grep -q "	$1	"' "$o" "$first_ag"

check "동점: 부동소수 오차 무시 · 부하 → 소모 순으로 가림 · 임계 경로도 같은 대역 실적" python3 -c "
import sys; sys.path.insert(0,'$T'); import routing
cat,pol=routing.load('.'); cat=routing.apply_bench(cat)
c={'difficulty':3.0,'tags':['coding'],'critical':True,'reasons':[]}
ctx={'objective':'balanced','learned':{('codex-sol','mid'):(3.0,3)},'running':{},'usage':{},'failed':set(),'avoid_agents':[]}
s,why=routing.score('codex-sol',cat['models']['codex-sol'],c,pol,ctx)
assert any(w.startswith('실적 3.0/3') for w in why), why
a=(0.35000000000000001,'b-key',[],False); b=(0.35,'a-key',[],False)
assert round(a[0],6)==round(b[0],6)"
# 구독 CLI 업데이트: 자체 update 명령 → 버전 기록 → 모델 목록 다시 읽기. snap 설치본은 건너뛴다. launch.sh는 하루 한 번
rm -f "$W/bin/grok.ver"
o=$($M update grok 2>&1)
check "update: grok 1.0.0 → 1.0.1 · 기록 · 카탈로그 대조" bash -c 'grep -q "grok: 갱신 1.0.0 → 1.0.1" <<<"$0" && grep -q "\"after\": \"1.0.1\"" orchestration/state/cli_update.json && grep -q "# 카탈로그 모델" <<<"$0"' "$o"
o=$($M update --check grok 2>&1)
check "update --check: 업데이트하지 않음" bash -c 'grep -q "grok: 확인 1.0.1" <<<"$0"' "$o"
o=$(PATH="$W/bin2:$PATH" $M update antigravity 2>&1)
check "update: snap 설치본은 건너뜀" has "$o" "antigravity: 건너뜀"
$M discover >/dev/null 2>&1   # 위 시험이 snap PATH로 모델 캐시를 다시 썼다 → 원래 PATH로 되돌린다
# 잔여 한도: Orca rateLimits(orca account list --json). 소진은 초기화까지 제외, 빠듯하면 벌점, 묶음·모델별 창, 숫자만 캐시
cat > "$W/fake-orca-quota.py" <<'PY'
import json, os, sys, time
now = time.time() * 1000; h = 3600 * 1000
full = os.environ.get("FAKE_QUOTA") == "full"
def w(used, mins, resets_h): return {"usedPercent": used, "windowMinutes": mins, "resetsAt": now + resets_h * h}
rl = {"claude": {"provider": "claude", "status": "ok", "planType": "max", "weekly": w(100 if full else 20, 10080, 100), "fableWeekly": w(99, 10080, 100)},
      "codex": {"provider": "codex", "status": "ok", "session": w(100, 300, 2), "weekly": w(40, 10080, 120)},
      "antigravity": {"provider": "antigravity", "status": "ok", "session": w(100 if full else 90, 300, 3), "weekly": w(30, 10080, 160),
                      "buckets": [{"group": "Gemini Models", **w(100 if full else 90, 300, 3)}, {"group": "Gemini Models", **w(30, 10080, 160)},
                                  {"group": "Claude and GPT models", **w(100 if full else 0, 300, 3)}]},
      "grok": {"provider": "grok", "status": "ok", "weekly": w(100 if full else 10, 10080, 10)},
      "inactiveCodexAccounts": [{"rateLimits": {"provider": "codex", "status": "ok", "session": w(0, 300, 5)}}]}
if sys.argv[1:4] == ["account", "list", "--json"]:
    print(json.dumps({"ok": True, "result": {"claude": {"accounts": [{"email": "someone@example.invalid"}]}, "rateLimits": rl}}))
else:
    print('{"ok":false}'); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 %s "$@"\n' "$W/fake-orca-quota.py" > "$W/fake-orca-q"; chmod +x "$W/fake-orca-q"
rm -f orchestration/state/quota_cache.json
o=$(ORCA_CLI_COMMAND="$W/fake-orca-q" $M quota 2>&1)
check "quota: 소진 제외(초기화 시각·다른 계정 힌트) · 묶음·Fable 주간 · 세션 벌점 · 곧 초기화+주간 여유 가점" bash -c 'grep -q "codex-sol .*제외: codex 세션 한도 100% 소진 (.* 초기화) · 다른 codex 계정은 여유" <<<"$0" && grep -q "claude-fable .*제외: claude Fable 주간" <<<"$0" && ! grep -q "claude-opus .*제외" <<<"$0" && grep -q "agy-gemini-neon .*-" <<<"$0" && grep -q "agy-claude-opus .*+0.20 (주간 한도 정보 없음" <<<"$0" && grep -q "grok .*+0.86 (주간 90% 남고.*주간 여유 90%" <<<"$0"' "$o"
check "quota 캐시: 숫자만(계정 이메일 없음)" bash -c 'test -f orchestration/state/quota_cache.json && ! grep -q "@" orchestration/state/quota_cache.json'
python3 $T/dashboard/build.py --out $W/dash-q.html >/dev/null 2>&1
check "대시보드: 구독 칩에 잔여 한도(캐시) · 상한 없는 구독은 진행/∞ · 소진 구독은 쿨다운 칩" bash -c 'grep -q "Grok <b>0/∞</b> <span class=\"muted small\">주 10%" $0 && grep -q "Codex <span class=\"small\">한도 소진 · " $0' "$W/dash-q.html"
o=$($M route --json X-DOC 2>/dev/null)
check "route: 캐시된 한도로 소진 구독 제외" python3 -c "import json,sys;d=json.loads(sys.argv[1]);sys.exit(0 if d['agent']!='codex' and any('한도' in v for v in d['excluded'].values()) else 1)" "$o"
rm -f orchestration/state/quota_cache.json
o=$(FAKE_QUOTA=full ORCA_CLI_COMMAND="$W/fake-orca-q" KIT_RUN=run_x $T/launch.sh --dry-run --force X-DOC 2>&1)
check "launch: 모든 구독 한도 소진이면 기본 에이전트로 띄우지 않고 보류" bash -c 'grep -q "보류\[자리 대기\] X-DOC: 후보 없음" <<<"$0" && grep -q "한도가 모두 찼다" <<<"$0" && ! grep -q "worker-start" <<<"$0"' "$o"
rm -f orchestration/state/quota_cache.json
# 한도 전환: 도는 워커의 구독이 한도 100% → 정지 점검 '한도 정지' → quota_switch.py(대기 판정 또는 보존·정리·이어받기)
cat > "$W/fake-orca-sw.py" <<'PY'
import json, os, sys, time
a = " ".join(sys.argv[1:]); st = os.environ["FAKE_SW_DIR"]
open(st + "/calls.log", "a").write(a + "\n")
now, h = time.time() * 1000, 3600 * 1000
reset = now + (10 * 60 * 1000 if os.environ.get("FAKE_SW") == "soon" else 3 * h)
used = 20 if os.environ.get("FAKE_SW") == "free" else 100
tight = os.environ.get("FAKE_SW") == "tight"   # 다른 구독: 세션 60%가 100분 만에 찼다(0.6%/분) → 67분 뒤 다시 찬다
def out(o): print(json.dumps(o)); sys.exit(0)
if a.startswith("account list"):
    ok = lambda u, m, r: {"usedPercent": u, "windowMinutes": m, "resetsAt": r}
    accts = {}
    if os.environ.get("FAKE_SW_ACCTS"):   # Orca 실제 꼴: 계정 목록 + 고른 계정(readingAccount)의 한도만
        accts = {"claude": {"activeAccountId": "bbbbbbbb-2", "accounts": [{"id": "aaaaaaaa-1", "home": "/x/claude-profiles/aaaaaaaa-1/home"},
                                                                       {"id": "bbbbbbbb-2", "home": "/x/claude-profiles/bbbbbbbb-2/home"}]}}
    out({"ok": True, "result": {**accts, "rateLimits": {
        "codex": {"provider": "codex", "status": "ok", "session": ok(used, 300, reset), "weekly": ok(40, 10080, now + 100 * h)},
        **{p: dict({"provider": p, "status": "ok", "weekly": ok(10, 10080, now + 100 * h),
                    **({"usageMetadata": {"readingAccount": {"accountId": "bbbbbbbb-2"}}} if p == "claude" and accts else {})},
                   **({"session": ok(60, 300, now + 200 * 60 * 1000)} if tight else {})) for p in ("claude", "grok", "antigravity")}}}})
if "worker-list" in a:
    ws = [{"dispatchId": os.environ.get("FAKE_SW_DID", "ctx_5a1"), "taskId": "task_5a1", "state": "running",
           "liveness": "alive", "workspace": "ws-5a1::" + os.environ["FAKE_SW_WT"]}]
    if os.environ.get("FAKE_SW_MAIL_DID"):   # escalation을 보낸(이미 멈춘) 워커
        ws.append({"dispatchId": os.environ["FAKE_SW_MAIL_DID"], "taskId": "task_5a1", "state": "failed", "liveness": "exited",
                   "workspace": "ws-5a1::" + os.environ["FAKE_SW_WT"]})
    out({"ok": True, "result": {"workers": ws}})   # Orca 실제 꼴: <워크스페이스 ID>::<경로>
if "task-list" in a: out({"ok": True, "result": {"tasks": [{"id": "task_5a1", "title": os.environ.get("FAKE_SW_TITLE", "X-SW")}]}})
if "worker-show" in a:   # 확인 창 대기(Orca observation.agentWait)
    if os.environ.get("FAKE_SW_WAIT") == "rm":
        out({"ok": True, "result": {"waitingOnHuman": True, "observation": {"agentWait": {"evidence": "prompt-text",
             "prompt": 'Bash: rm -f "$EV/$f.raw.log" · Do you want to proceed?'}}}})
    out({"ok": True, "result": {"waitingOnHuman": False}})
if "orchestration deny" in a: out({"ok": True, "result": {"denied": True}})
if "worker-read" in a and "--source terminal" in a:
    scr = ["› 경계 입력을 만든다", "ⓘ This content can’t be shown", "  We take extra care with some cybersecurity requests. If you’re doing authorized", "› gpt-6.2-sol"] \
        if os.environ.get("FAKE_SW_SCREEN") == "filter" else ["› 시험을 돌린다", "ok"]
    out({"ok": True, "result": {"source": "terminal", "terminal": {"handle": "term_x", "status": "running", "tail": scr},
                                "status": {"worker": "running", "terminal": "running", "liveness": "live"}}})   # Orca 실제 꼴
if "worker-read" in a:
    rd = os.environ.get("FAKE_SW_READ", "")
    last = "API Error: Claude Code is unable to respond to this request, which appears to violate our Usage Policy." if rd == "filter" else "경계값 시험을 추가했다. 다음은 시험 실행."
    msgs = [{"role": "assistant", "blocks": [{"type": "tool-call", "name": "Read"}]},
            {"role": "tool", "blocks": [{"type": "tool-result", "output": "README: 이 도구는 usage policy를 따른다" if rd == "toolonly" else "ok"}]},
            {"role": "assistant", "blocks": [{"type": "text", "text": last}]}]
    out({"ok": True, "result": {"transcript": {"messages": msgs}}})
if "inbox" in a:
    mail = os.environ.get("FAKE_SW_MAIL", "")
    lo = {"filter": "› 경계 입력 시험을 이어 간다\n\nⓘ This content can’t be shown\n  We take extra care with some cybersecurity requests. If you’re doing authorized security work, apply for Daybreak to\n  get broader access.\n  Learn more: https://help.openai.com/en/articles/20001326\n\n› gpt-6.2-sol · 41% context left",
          "noise": "문서 3.2절: 차단되면 화면에 'This content can’t be shown'이 뜬다고 적혀 있다\n› 다음 절로 간다",
          "errored": "Error: stream disconnected before completion\n› 다시 시도하려면 Enter",
          "quota": "⚠ Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 2h22m45s.\n› gemini-4-neon"}.get(mail)
    # Orca 실제 꼴(현장 확인): --full이 없으면 본문이 221자에서 잘리고 payload는 taskId·dispatchId뿐.
    # --full이면 본문 전체, payload는 JSON 문자열(stopReason 포함). '…stopped on an error…'는 제목에만 있다.
    body = ("Dispatch " + os.environ.get("FAKE_SW_MAIL_DID", "") + " ended its turn on an error and did not send worker_done. "
            "The coordinator should inspect the worker, decide whether to retry, and release its terminal when done. "
            "Worker state: running; liveness: idle.\nLast output:\n" + (lo or ""))
    did_ = os.environ.get("FAKE_SW_MAIL_DID", "")
    if "--full" in a:
        pl = json.dumps({"taskId": "task_5a1", "dispatchId": did_, "stopReason": "errored"})
    else:
        body, pl = body[:221] + "… (truncated; --full)", {"taskId": "task_5a1", "dispatchId": did_}
    msgs = [{"id": "msg_stop_e5c1", "type": "escalation", "handled": True, "subject": "Worker stopped on an error without reporting",
             "body": body, "payload": pl}] if lo else []
    if os.environ.get("FAKE_SW_WAIT") == "rm" and os.environ.get("FAKE_SW_APPROVAL"):
        msgs.append({"id": "msg_perm_1", "type": "escalation", "handled": False, "subject": "Worker is waiting on a permission prompt",
                     "body": "rm -f \"$EV/$f.raw.log\"", "payload": json.dumps({"dispatchId": os.environ.get("FAKE_SW_DID", "ctx_5a1"),
                                                                                  "approvalId": os.environ["FAKE_SW_APPROVAL"]})})
    if os.path.exists(st + "/done.json"):   # worker_done 메일(advance.py 시험)
        msgs += json.load(open(st + "/done.json"))
    out({"ok": True, "result": {"messages": msgs}})
if "worker-stop" in a or "worker-release" in a or a.startswith("orchestration send"): out({"ok": True, "result": {}})
if a.startswith("automations create"): out({"ok": True, "result": {"automation": {"id": "auto-1", "enabled": True}}})
if a.startswith("automations show"): out({"ok": True, "result": {"automation": {"id": "auto-1", "name": "t", "enabled": True}}})
if a.startswith("automations remove") or a.startswith("automations edit"): out({"ok": True, "result": {}})
if a.startswith("automations runs"):
    st = os.environ.get("FAKE_SW_RUNS", "skipped_precheck")
    run = {"id": "r1", "status": st, "scheduledFor": 9999999999999, "dispatchedAt": None}
    if st == "completed":   # 에이전트를 띄운 실행(Orca 실제 꼴: dispatchedAt·terminalSessionId)
        run.update(dispatchedAt=9999999999999, terminalSessionId="term_x")
    out({"ok": True, "result": {"runs": [run]}})
if "task-create" in a: out({"ok": True, "result": {"id": "task_abc777"}})
if "worker-start" in a:
    if os.environ.get("FAKE_SW_START_FAIL"):
        print(json.dumps({"ok": False, "error": {"code": "worker_start_failed", "message": "failedStage spawn"}})); sys.exit(1)
    did = "ctx_def777"
    if os.environ.get("FAKE_SW_UNIQ"):   # 투입마다 다른 dispatch ID
        n = int(open(st + "/uniq").read()) + 1 if os.path.exists(st + "/uniq") else 1
        open(st + "/uniq", "w").write(str(n)); did = f"ctx_u{n:03d}"
    out({"ok": True, "result": {"dispatchId": did, "state": "ready"}})
print('{"ok":false}'); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 %s "$@"\n' "$W/fake-orca-sw.py" > "$W/fake-orca-sw"; chmod +x "$W/fake-orca-sw"
mkdir -p "$W/sw"; : > "$W/sw/calls.log"
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-SW
  title: 한도 전환 시험 작업
  layer: L2
  module: api
  branch: req/X-SW
  base: int/api
  deps: []
  write_scope: [api/sw/]
  acceptance: "api/sw/ 아래 기능을 만든다"
  status: running
YAML
git add -A >/dev/null && git commit -qm "[L0] X-SW" && git branch -f int/api HEAD
git worktree add -q -b req/X-SW "$W/wt-x-sw" int/api && mkdir -p "$W/wt-x-sw/api/sw"
echo a > "$W/wt-x-sw/api/sw/done.txt"; git -C "$W/wt-x-sw" add -A && git -C "$W/wt-x-sw" commit -qm "[X-SW] 절반"
echo b > "$W/wt-x-sw/api/sw/wip.txt"; swhead=$(git -C "$W/wt-x-sw" rev-parse HEAD)
printf 'X-SW\ttask_5a1\tctx_5a1\tx-sw\t2026-01-02 10:00:00\tcodex\tgpt-6.2-sol\tmedium\tcodex-sol\t3.0\t\n' >> orchestration/state/dispatch.tsv
cp orchestration/kit.yaml "$W/kit.yaml.pre-sw"; sedi 's/^  work_run: .*/  work_run: "run_sw"/' orchestration/kit.yaml
export FAKE_SW_DIR="$W/sw" FAKE_SW_WT="$W/wt-x-sw"
SW="env ORCA_CLI_COMMAND=$W/fake-orca-sw KIT_NO_CLI_UPDATE=1"
rm -f orchestration/state/quota_cache.json
check "workspace 값: <ID>::<경로>·경로만·Windows 경로·dict" python3 -c "
import sys; sys.path.insert(0,'$T'); import kitlib
f=kitlib.workspace_path
assert f('7909a5da-7dd8::/home/u/w') == '/home/u/w' and f('/home/u/w') == '/home/u/w'
b=chr(92); wp='C:'+b+'Users'+b+'PC'+b+'w'; assert f('5fac85ea::C:/Users/PC/orca/w') == 'C:/Users/PC/orca/w' and f(wp) == wp and f('id::'+wp) == wp
assert f({'path': '/x'}) == '/x' and f(None) == ''"
o=$($SW python3 $T/status.py --json 2>/dev/null)
check "status: Orca workspace(<ID>::<경로>)에서 워커 경로·마지막 커밋을 읽는다" python3 -c "
import json,sys; d=json.loads(sys.argv[1]); w=d['orca']['workers'][0]
assert w['workspace']==sys.argv[2] and w['last_commit'], w" "$o" "$W/wt-x-sw"
o=$($SW python3 $T/status.py --stall 2>&1)
check "정지 점검: 한도 정지(구독·창·초기화 시각 → quota_switch.py)" bash -c 'grep -q "한도 정지 X-SW (ctx_5a1): codex 세션 100%(.* 초기화) · codex-sol → python3 orchestration/tools/quota_switch.py" <<<"$0"' "$o"
o=$($SW python3 $T/quota_switch.py --dry-run 2>&1)
check "quota_switch --dry-run: 전환 계획만(Orca 변경 없음)" bash -c 'grep -q "^\[전환\] X-SW" <<<"$0" && grep -q "(dry-run) worker-stop --dispatch ctx_5a1" <<<"$0" && ! grep -q "worker-stop" "$1/calls.log"' "$o" "$W/sw"
o=$(FAKE_SW=soon $SW python3 $T/quota_switch.py 2>&1)
check "곧 풀리면(기준 30분) 대기" bash -c 'grep -q "^\[대기\] X-SW .*풀린다(.*분 뒤, 기준 30분)" <<<"$0" && ! grep -q "worker-stop" "$1/calls.log"' "$o" "$W/sw"
check "대기: 재개 예약(풀리는 시각 기록)" bash -c 'grep -q "재개 예약: .*에 풀리면" <<<"$0" && grep -q "\"ctx_5a1\"" orchestration/state/quota_wait.json' "$o"
rm -f orchestration/state/quota_cache.json
o=$(FAKE_SW=soon $SW python3 $T/status.py --stall 2>&1)
check "정지 점검: 대기 중인 한도 정지는 재개 예정 시각 표시" has "$o" "대기 중("
python3 -c "
import json; p='orchestration/state/quota_wait.json'; d=json.load(open(p)); d['ctx_5a1']['resets']-=3600; json.dump(d,open(p,'w'))"
rm -f orchestration/state/quota_cache.json
o=$(FAKE_SW=free $SW python3 $T/status.py --stall 2>&1)
check "정지 점검: 한도가 풀린 대기 → 한도 풀림" has "$o" "한도 풀림 X-SW (ctx_5a1)"
check "quota_switch --due: 할 일 있으면 0" bash -c "FAKE_SW=free $SW python3 $T/quota_switch.py --due >/dev/null"
o=$(FAKE_SW=free $SW python3 $T/quota_switch.py 2>&1)
check "재개: 워커에 '이어서 하라'를 보내고 대기 기록을 지운다" bash -c 'grep -q "^\[재개\] X-SW (ctx_5a1)" <<<"$0" && grep -q "orchestration send --to dispatch:ctx_5a1 --type status --subject 한도 풀림" "$1/calls.log" && ! grep -q "ctx_5a1" orchestration/state/quota_wait.json && ! grep -q "worker-stop" "$1/calls.log"' "$o" "$W/sw"
check "quota_switch --due: 할 일 없으면 1" bash -c "! FAKE_SW=free $SW python3 $T/quota_switch.py --due >/dev/null"
# 예약 점검(quota_watch): 사전 확인은 할 일이 있으면 매니저 Run에 메일, 언제나 1(에이전트를 띄우지 않는다), 같은 알림은 30분에 한 번
: > "$W/sw/calls.log"; rm -f orchestration/state/quota_cache.json orchestration/state/quota_watch.json
check "watch precheck: 할 일 없으면 1 · 메일 없음" bash -c "! FAKE_SW=free $SW python3 $T/quota_watch.py precheck && ! grep -q 'orchestration send' $W/sw/calls.log"
rm -f orchestration/state/quota_cache.json
check "watch precheck: 한도 정지면 매니저 Run에 알림 · 그래도 1" bash -c "! $SW python3 $T/quota_watch.py precheck && grep -q 'orchestration send --to run:run_sw --type status --subject 예약 점검: 한도 정지·필터 중단 1' $W/sw/calls.log"
check "watch precheck: 같은 내용은 다시 알리지 않음" bash -c "! $SW python3 $T/quota_watch.py precheck && test \$(grep -c 'orchestration send --to run:run_sw' $W/sw/calls.log) -eq 1"
o=$($SW python3 $T/quota_watch.py install --every 10 2>&1)
check "watch install: Orca 예약 실행(10분, 사전 확인 절대 경로) 등록·기록" bash -c 'grep -q "등록: .* (auto-1)" <<<"$0" && grep -q -- "automations create .*--trigger \*/10 \* \* \* \* .*--precheck cd .* && ORCA_CLI_COMMAND=.* orchestration/tools/quota_watch.py precheck" "$1/calls.log" && grep -q auto-1 orchestration/state/quota_watch.json' "$o" "$W/sw"
o=$($SW python3 $T/quota_watch.py install 2>&1); check "watch install: 이미 있으면 다시 만들지 않음" has "$o" "이미 등록됨"
: > "$W/sw/calls.log"
FAKE_SW_RUNS=dispatching $SW python3 $T/quota_watch.py precheck
check "watch 안전장치: 사전 확인 중인 자기 실행(dispatching, 아직 띄우지 않음)으로는 끄지 않는다" bash -c '! grep -q "automations edit --id auto-1 --disabled" "$0/calls.log" && ! grep -q guard_disabled orchestration/state/quota_watch.json' "$W/sw"
FAKE_SW_RUNS=completed $SW python3 $T/quota_watch.py precheck; rc=$?
check "watch 안전장치: 예약 실행이 에이전트를 띄웠으면 스스로 끄고 알린다(사전 확인은 그래도 1)" bash -c 'test "$2" = 1 && grep -q "automations edit --id auto-1 --disabled" "$1/calls.log" && grep -q "subject 한도 점검 예약을 껐다" "$1/calls.log" && grep -q guard_disabled orchestration/state/quota_watch.json' "" "$W/sw" "$rc"
o=$($SW python3 $T/quota_watch.py remove 2>&1); check "watch remove" bash -c 'grep -q "지움: auto-1" <<<"$0" && ! grep -q auto-1 orchestration/state/quota_watch.json' "$o"
rm -f orchestration/state/quota_cache.json orchestration/state/quota_watch.json
rm -f orchestration/state/quota_cache.json
cp orchestration/models.yaml "$W/models.yaml.pre-sw"
python3 -c "
import yaml; p='orchestration/models.yaml'; d=yaml.safe_load(open(p)); d['routing'].setdefault('quota',{})['on_exhausted']='wait'; yaml.safe_dump(d,open(p,'w'),allow_unicode=True,sort_keys=False)"
o=$($SW python3 $T/quota_switch.py 2>&1)
check "설정 on_exhausted: wait면 대기" has "$o" "on_exhausted: wait"
cp "$W/models.yaml.pre-sw" orchestration/models.yaml
check "넘겨받을 여유: 남은 % · 소모 속도 · 막 열린 창은 속도를 믿지 않음" python3 -c "
import sys,time; sys.path.insert(0,'$T'); import routing
ag={'codex':{}}; pol={'routing':{}}; now=time.time(); m={'agent':'codex'}
q=lambda used,left_min: {'codex':{'status':'ok','windows':{'session':{'used':used,'minutes':300,'resets':now+left_min*60}},'groups':{}}}
ok,why=routing.headroom(m,ag,q(80,100),pol,120); assert not ok and '남은 20%' in why, why
ok,why=routing.headroom(m,ag,q(60,200),pol,120); assert not ok and '다시 찬다' in why, why
ok,why=routing.headroom(m,ag,q(20,200),pol,120); assert ok, why
ok,why=routing.headroom(m,ag,q(50,290),pol,120); assert ok, why
ok,why=routing.headroom(m,ag,q(60,200),pol,30); assert ok, why"
rm -f orchestration/state/quota_cache.json
o=$(FAKE_SW=tight $SW python3 $T/quota_switch.py 2>&1)
check "넘겨받을 구독도 곧 다시 차면 전환하지 않고 대기" bash -c 'grep -q "^\[대기\] X-SW .*넘겨받을 구독도 곧 다시 찬다: .*다시 찬다" <<<"$0" && ! grep -q "worker-stop" "$1/calls.log"' "$o" "$W/sw"
rm -f orchestration/state/quota_cache.json
o=$($SW python3 $T/quota_switch.py 2>&1)
check "전환: 멈춤 → 보존 → 해제 → 같은 워크트리에서 다른 구독으로 이어받기" bash -c 'l=$(cat "$1/calls.log"); grep -q "worker-stop --dispatch ctx_5a1" <<<"$l" && grep -q "worker-release --dispatch ctx_5a1" <<<"$l" && grep -q -- "worker-start .*--worktree path:$2" <<<"$l" && ! grep -q -- "worker-start .*--agent codex" <<<"$l" && grep -q "보존: wip/X-SW-quota-" <<<"$0"' "$o" "$W/sw" "$W/wt-x-sw"
wip=$(git for-each-ref --format='%(refname:short)' 'refs/heads/wip/X-SW-quota-*' | head -1)
check "보존 브랜치에 커밋하지 않은 변경까지 · 작업 브랜치·작업 트리는 그대로" bash -c 'test -n "$0" && git show "$0:api/sw/wip.txt" | grep -qx b && test "$(git -C "$1" rev-parse HEAD)" = "$2" && test -f "$1/api/sw/wip.txt" && git -C "$1" status --porcelain | grep -q "wip.txt"' "$wip" "$W/wt-x-sw" "$swhead"
check "기록: dispatch(handoff-h1)·quota_switch.tsv·이어받기 명세·status는 running 그대로" bash -c 'tail -1 orchestration/state/dispatch.tsv | grep -q "^X-SW handoff-h1	task_abc777	ctx_def777" && grep -q "	X-SW	ctx_5a1	codex	codex-sol	" orchestration/state/quota_switch.tsv && grep -q "## 이어받기" orchestration/specs/X-SW.handoff-h1.md && grep -q "$0" orchestration/specs/X-SW.handoff-h1.md && grep -A9 "id: X-SW" orchestration/tasks.yaml | grep -q "status: running"' "$wip"
check "실적: 한도로 멈춘 투입은 셈에서 뺀다 · handoff는 새 투입처럼" python3 -c "
import sys; sys.path.insert(0,'$T'); import routing, kitlib
cfg=kitlib.load_config('.'); _,tasks=kitlib.all_tasks('.',cfg); cat,_=routing.load('.')
rows=routing.read_dispatch('.',set(tasks)); sk=routing.read_switches('.')
assert 'ctx_5a1' in sk, sk
assert [r['mode'] for r in rows if r['did']=='ctx_def777']==['handoff']
tasks['X-SW']['status']='merged'
o={x['did']:x['score'] for x in routing.outcomes(rows,tasks,[],cat['models'],skip=sk) if x['kit_id']=='X-SW'}
assert 'ctx_5a1' not in o and o.get('ctx_def777')==1.0, o"
# 검토 워커: 남은 후보가 구현한 구독뿐이면 검토 독립성 때문에 대기
printf 'X-SW-RV\ttask_5a2\tctx_5a2\tx-sw-rv\t2026-01-02 12:00:00\tcodex\tgpt-6.2-sol\tmedium\tcodex-sol\t3.0\t\n' >> orchestration/state/dispatch.tsv
impl=$(tail -2 orchestration/state/dispatch.tsv | head -1 | cut -f6)
sedi "s/^  agents: .*/  agents: [codex, $impl]/" orchestration/models.yaml
: > "$W/sw/calls.log"
o=$(FAKE_SW_DID=ctx_5a2 FAKE_SW_TITLE=X-SW-RV $SW python3 $T/quota_switch.py 2>&1)
check "검토 워커: 남은 후보가 구현한 구독이면 대기(검토 독립성)" bash -c 'grep -q "^\[대기\] X-SW .*검토 독립성" <<<"$0" && ! grep -q "worker-stop" "$1/calls.log"' "$o" "$W/sw"
# 검토 워커 이어받기: kit.yaml review.agent가 한도 찬 구독(codex)으로 고정돼 있어도 고른 구독으로 넘긴다
cp "$W/models.yaml.pre-sw" orchestration/models.yaml
python3 -c "
import yaml; p='orchestration/kit.yaml'; d=yaml.safe_load(open(p)); d['review']={'agent':'codex','model':'gpt-6.2-sol','effort':''}; yaml.safe_dump(d,open(p,'w'),allow_unicode=True,sort_keys=False)"
: > "$W/sw/calls.log"; rm -f orchestration/state/quota_cache.json
o=$(FAKE_SW_DID=ctx_5a2 FAKE_SW_TITLE=X-SW-RV $SW python3 $T/quota_switch.py 2>&1)
check "검토 이어받기: review.agent 고정(codex)보다 고른 구독 · 구현 구독도 피함" bash -c 'grep -q "^\[전환\] X-SW" <<<"$0" && l=$(grep "worker-start" "$1/calls.log"); test -n "$l" && ! grep -q -- "--agent codex" <<<"$l" && ! grep -q -- "--agent $2 " <<<"$l" && tail -1 orchestration/state/dispatch.tsv | grep -q "^X-SW-RV-h2	"' "$o" "$W/sw" "$impl"
# 커밋 없음: 마지막 커밋과 이 투입 시작 중 늦은 쪽으로 잰다(보완 워커가 앞 차수 브랜치를 쓰면 앞 차수 커밋이 마지막 커밋)
check "커밋 없음: 투입 28분째 워커는 앞 차수 커밋(61분 전)으로 오탐하지 않음" python3 -c "
import sys,time; sys.path.insert(0,'$T'); import status
now=time.time(); w=dict(dispatch='d1',kit_id='X',title='X',attention=[],last_commit=now-61*60,started=now-28*60)
s={'orca':{'workers':[w],'mail':{},'error':None},'running':[],'ready':[],'gates_ready':[]}
assert not any('커밋 없음' in l for l in status.stall_lines(s,60)), status.stall_lines(s,60)
w['started']=now-70*60; assert any('커밋 없음' in l and '투입' in l for l in status.stall_lines(s,60))
assert abs(status.started_ts('2026-01-02 10:00:00')-time.mktime((2026,1,2,10,0,0,0,0,-1)))<1 and status.started_ts('x') is None"
# 필터 중단: 워커 마지막 응답이 안전 필터·이용 정책 차단 → 별도 줄, 같은 절차로 이어받기, 그 모델은 이 작업 후보에서 뺀다
printf 'X-SW\ttask_5a3\tctx_5a3\tx-sw\t2026-01-02 13:00:00\tclaude\tsonnet\thigh\tclaude-sonnet\t3.0\t\n' >> orchestration/state/dispatch.tsv
$M cooldown --clear claude >/dev/null
export FAKE_SW_DID=ctx_5a3 FAKE_SW_TITLE=X-SW
rm -f orchestration/state/quota_cache.json
o=$(FAKE_SW=free FAKE_SW_READ=toolonly $SW python3 $T/status.py --stall 2>&1)
check "필터 중단: 도구 결과 속 문구는 오탐하지 않음" bash -c '! grep -q "필터 중단" <<<"$0"' "$o"
o=$(FAKE_SW=free FAKE_SW_READ=filter $SW python3 $T/status.py --stall 2>&1)
check "필터 중단: 정지 점검이 별도 줄로 알림(증거 문구)" bash -c 'grep -q "필터 중단 X-SW (ctx_5a3): \"API Error: .*Usage Policy" <<<"$0" && ! grep -q "한도 정지 X-SW (ctx_5a3)" <<<"$0"' "$o"
: > "$W/sw/calls.log"
o=$(FAKE_SW=free FAKE_SW_READ=filter $SW python3 $T/quota_switch.py 2>&1)
check "필터 중단: 같은 절차로 이어받기 · 그 모델은 이 작업 후보에서 뺌 · 기록 kind=filter" bash -c 'grep -q "^\[전환\] X-SW (ctx_5a3, claude-sonnet): 필터 중단" <<<"$0" && grep -q "worker-stop --dispatch ctx_5a3" "$1/calls.log" && grep -q "worker-start" "$1/calls.log" && tail -1 orchestration/state/quota_switch.tsv | grep -q "	ctx_5a3	claude	claude-sonnet	안전 필터: .*	filter$" && ! grep -q -- "worker-start .*--model sonnet" "$1/calls.log" && grep -q "같은 입력·표현을 그대로 되풀이하지 말고" orchestration/specs/X-SW.handoff-h*.md' "$o" "$W/sw"
check "필터 중단 모델은 그 작업의 재투입 후보에서 빠진다(다른 작업은 그대로)" python3 -c "
import sys; sys.path.insert(0,'$T'); import routing, kitlib
cfg=kitlib.load_config('.'); _,t=kitlib.all_tasks('.',cfg)
assert routing.read_filter_blocks('.').get('X-SW')=={'claude-sonnet'}
d=routing.route('.',cfg,'X-SW',t,'new',quota={}); assert d['excluded'].get('claude-sonnet')=='이 작업에서 안전 필터로 끊긴 모델', d['excluded']
d=routing.route('.',cfg,'X-DOC',t,'new',quota={}); assert 'claude-sonnet' not in d['excluded'] or '필터' not in d['excluded']['claude-sonnet']"
# codex 안전 필터는 응답 블록이 아니라 화면에만 찍힌다(현장): 화면 끝·escalation 메일의 Last output에서, 고정 안내 줄과 줄 전체가 맞을 때만
check "화면 안내 줄: 굽은·곧은 따옴표, 아이콘 떼고 줄 전체 · 문장 속 인용은 무시" python3 -c "
import sys; sys.path.insert(0,'$T'); import status
f=status.screen_match
assert f('ⓘ This content can’t be shown') == 'This content can’t be shown'
assert f(\"  This content can't be shown\") and f('  We take extra care with some cybersecurity requests. If you’re doing authorized security work, apply')
assert f('문서 3.2절: 차단되면 화면에 This content can’t be shown이 뜬다') is None and f('see: This content can’t be shown here') is None
assert f('API Error: Claude Code is unable to respond to this request, which appears to violate our Usage Policy (https://x)')"
printf 'X-SW\ttask_5a5\tctx_5a5\tx-sw\t2026-12-30 10:00:00\tcodex\tgpt-6.2-sol\thigh\tcodex-sol\t3.0\t\n' >> orchestration/state/dispatch.tsv
rm -f orchestration/state/quota_cache.json
o=$(FAKE_SW=free FAKE_SW_DID=ctx_5a5 FAKE_SW_SCREEN=filter $SW python3 $T/status.py --stall 2>&1)
check "필터 중단(화면): 응답 블록에 없어도 터미널 화면 끝에서 잡는다" has "$o" "필터 중단 X-SW (ctx_5a5): \"This content can’t be shown\" (화면)"
printf 'X-SW\ttask_5a4\tctx_5a4\tx-sw\t2026-12-31 10:00:00\tcodex\tgpt-6.2-sol\thigh\tcodex-sol\t3.0\t\n' >> orchestration/state/dispatch.tsv
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_MAIL=noise FAKE_SW_MAIL_DID=ctx_5a4 $SW python3 $T/status.py --stall 2>&1)
check "메일 Last output: 문서 속 인용은 필터 중단이 아니라 오류 중단(확인 필요)" bash -c '! grep -q "필터 중단" <<<"$0" && grep -q "오류 중단 X-SW (ctx_5a4): Orca escalation stopReason=errored" <<<"$0"' "$o"
: > "$W/sw/calls.log"
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_MAIL=filter FAKE_SW_MAIL_DID=ctx_5a4 $SW python3 $T/status.py --stall 2>&1)
check "필터 중단(메일): 멈춘 워커도 escalation의 Last output으로 잡는다" has "$o" "필터 중단 X-SW (ctx_5a4): \"This content can’t be shown\" (메일 Last output)"
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_MAIL=filter FAKE_SW_MAIL_DID=ctx_5a4 $SW python3 $T/quota_switch.py 2>&1)
check "필터 중단(메일): 이미 멈춘 워커는 stop 생략 · 이어받기 · codex-sol은 이 작업 후보에서 뺌" bash -c 'grep -q "^\[전환\] X-SW (ctx_5a4, codex-sol): 필터 중단" <<<"$0" && grep -q "worker-stop 생략" <<<"$0" && ! grep -q "worker-stop --dispatch ctx_5a4" "$1/calls.log" && grep -q "worker-start" "$1/calls.log" && ! grep -q -- "worker-start .*--model gpt-6.2-sol" "$1/calls.log" && tail -1 orchestration/state/quota_switch.tsv | grep -q "	ctx_5a4	codex	codex-sol	.*	filter$"' "$o" "$W/sw"
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_MAIL=filter FAKE_SW_MAIL_DID=ctx_5a4 $SW python3 $T/status.py --stall 2>&1)
check "넘긴 dispatch의 메일은 다시 잡지 않는다" bash -c '! grep -q "ctx_5a4" <<<"$0"' "$o"
check "메일: payload가 JSON 문자열이어도 · errored는 제목·본문(ended its turn on an error)으로도" python3 -c "
import sys; sys.path.insert(0,'$T'); import kitlib, status
assert kitlib.msg_payload({'payload': '{\"dispatchId\": \"d\", \"stopReason\": \"errored\"}'}) == {'dispatchId': 'd', 'stopReason': 'errored'}
assert kitlib.msg_payload({'payload': 'not json'}) == {} and kitlib.msg_payload({}) == {}
assert status.errored({'subject': 'Worker stopped on an error without reporting', 'payload': {'dispatchId': 'd'}})
assert status.errored({'body': 'Dispatch d ended its turn on an error and did not send worker_done.'})
assert not status.errored({'subject': 'done', 'body': 'ok', 'payload': '{}'})"
printf 'X-SW\ttask_5a8\tctx_5a8\tx-sw\t2026-12-31 12:00:00\tantigravity\tgemini-4-neon-medium\t\tagy-gemini-neon\t3.0\t\n' >> orchestration/state/dispatch.tsv
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_MAIL=quota FAKE_SW_MAIL_DID=ctx_5a8 $SW python3 $T/status.py --stall 2>&1)
check "메일: 한도로 멈춘 워커(quota reached·Resets in)는 필터 중단도 오류 중단도 아니다" bash -c '! grep -q "필터 중단\|오류 중단" <<<"$0"' "$o"
printf 'X-SW\ttask_5a7\tctx_5a7\tx-sw\t2027-01-01 10:00:00\tcodex\tgpt-6.2-sol\thigh\tcodex-sol\t3.0\t\n' >> orchestration/state/dispatch.tsv
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_MAIL=errored FAKE_SW_MAIL_DID=ctx_5a7 $SW python3 $T/status.py --stall 2>&1)
check "오류 중단: errored인데 한도도 차단 문구도 아니면 확인하라고 알림" has "$o" "오류 중단 X-SW (ctx_5a7)"
# 슬롯 대기: 다른 워크트리가 전체 시험 슬롯을 잡고 있고 이 워커는 줄에 서 있다 → '커밋 없음'이 아니라 '슬롯 대기'
KIT_SLOT_POLL=1 KIT_SLOTS_test=1 $T/slot.sh test -- sleep 5 2>/dev/null & sh1=$!
sleep 0.5
(cd "$W/wt-x-sw" && KIT_SLOT_POLL=1 KIT_SLOTS_test=1 $T/slot.sh test -- true) 2>/dev/null & sh2=$!
sleep 1
o=$(KIT_SLOTS_test=1 FAKE_SW=free FAKE_SW_DID=ctx_9z9 $SW python3 $T/status.py --stall --stale-min 0 2>&1)
check "정지 점검: 줄에 선 워커는 '슬롯 대기'(커밋 없음 아님)" bash -c 'grep -q "슬롯 대기 X-SW (ctx_9z9): .test. 0분째 · 1번째 · 사용 중 1/1" <<<"$0" && ! grep -q "커밋 없음 X-SW (ctx_9z9)" <<<"$0"' "$o"
check "정지 점검: 대기 ≥ 슬롯 수면 '슬롯 줄'(잡은 쪽·대기 수)" bash -c 'grep -q "슬롯 줄 .test.: 사용 1/1 (.* 0분) · 대기 1 · 최장 0분" <<<"$0"' "$o"
o=$(KIT_SLOTS_test=1 FAKE_SW=free FAKE_SW_DID=ctx_9z9 $SW python3 $T/status.py 2>&1)
check "현황: 워커 줄에 슬롯 대기, 슬롯 요약 줄" bash -c 'grep -q "^- X-SW ctx_9z9 .*· 슬롯 대기 .test. 0분째" <<<"$0" && grep -q "^## 슬롯 .test.: 사용 1/1 · 대기 1" <<<"$0"' "$o"
wait $sh2; wait $sh1
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 $SW python3 $T/status.py --stall 2>&1)
check "슬롯이 비면 표시가 사라진다(대기·잡음 표시 파일 정리)" bash -c '! grep -q "슬롯" <<<"$0" && ! ls "$(git rev-parse --git-common-dir)"/orca-kit/slots/ | grep -q "holder\|wait"' "$o"
# 확인 창 대기(빈 변수 의심 rm): 고쳐 쓸 꼴과 deny 명령 · 예약 점검은 승인 ID를 알면 스스로 거절(한 번만)
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_WAIT=rm FAKE_SW_APPROVAL=apr_1 $SW python3 $T/status.py --stall 2>&1)
check "정지 점검: 확인 창 대기 · 빈 변수 의심 rm → 고쳐 쓸 꼴 · deny 명령(승인 ID)" bash -c 'grep -q "확인 창 대기 X-SW (ctx_9z9): prompt-text" <<<"$0" && grep -q "{EV:?}" <<<"$0" && grep -q "orca orchestration deny --dispatch ctx_9z9 --prompt apr_1" <<<"$0"' "$o"
: > "$W/sw/calls.log"; rm -f orchestration/state/quota_watch.json orchestration/state/quota_cache.json
FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_WAIT=rm FAKE_SW_APPROVAL=apr_1 $SW python3 $T/quota_watch.py precheck; rc=$?
check "예약 점검: 빈 변수 의심 rm 확인 창을 거절하고 알린다(그래도 1)" bash -c 'test "$1" = 1 && grep -q "orchestration deny --dispatch ctx_9z9 --prompt apr_1 --reason 빈 변수 의심 rm" "$0/calls.log" && grep -q "subject 예약 점검: 멈춤 1 · 자동 거절 1" "$0/calls.log"' "$W/sw" "$rc"
FAKE_SW=free FAKE_SW_DID=ctx_9z9 FAKE_SW_WAIT=rm FAKE_SW_APPROVAL=apr_1 $SW python3 $T/quota_watch.py precheck
check "예약 점검: 같은 승인은 다시 거절하지 않음" test "$(grep -c '^orchestration deny' "$W/sw/calls.log")" -eq 1
rm -f orchestration/state/quota_watch.json
if [ -d /proc/self ]; then
  cp orchestration/kit.yaml "$W/kit.yaml.pre-lc"; sedi -E 's/^  long_cmd_min: 30([^0-9].*)?$/  long_cmd_min: 0/' orchestration/kit.yaml
  (cd "$W/wt-x-sw" && exec bash -c 'sleep 60; :' fakepytest) & lc=$!
  sleep 0.5
  o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 $SW python3 $T/status.py --stall 2>&1)
  check "정지 점검: 워커 워크트리에서 시간 제한 없이 도는 시험 → 긴 명령(pid·kill -ABRT)" bash -c 'grep -q "긴 명령 X-SW (ctx_9z9): .bash -c sleep 60; : fakepytest. 0분째, 시간 제한 없음 (pid $1)" <<<"$0" && grep -q "kill -ABRT $1" <<<"$0"' "$o" "$lc"
  : > "$W/sw/calls.log"; rm -f orchestration/state/quota_cache.json
  FAKE_SW=free FAKE_SW_DID=ctx_9z9 $SW python3 $T/quota_watch.py precheck
  check "예약 점검: 긴 명령도 매니저를 깨운다" bash -c 'grep -q "subject 예약 점검: 멈춤 1" "$0/calls.log" && grep -q "긴 명령 X-SW" "$0/calls.log"' "$W/sw"
  kill $lc 2>/dev/null; wait $lc 2>/dev/null; rm -f orchestration/state/quota_watch.json
  (cd "$W/wt-x-sw" && exec "$T/run_logged.sh" 60 "$W/rl/lc.log" -- bash -c 'sleep 60; :' fakepytest) >/dev/null & rl=$!
  sleep 1
  o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 $SW python3 $T/status.py 2>&1)
  check "run_logged로 띄운 시험은 '긴 명령' 경보가 아니라 제한과 함께 표시" bash -c '! grep -q "^- 긴 명령" <<<"$0" && grep -q "^- X-SW ctx_9z9 .*· 긴 명령 0분째(제한 1분)" <<<"$0"' "$o"
  kill -TERM $rl; wait $rl 2>/dev/null
  check "run_logged를 끄면 묶음도 끝난다" bash -c '! pgrep -f "[s]leep 60; : fakepytest" >/dev/null'
  cp "$W/kit.yaml.pre-lc" orchestration/kit.yaml
fi
# 문맥 크기: 진행 중 워커의 세션 기록(마지막 호출의 캐시 읽기+쓰기+입력) · usage.py 작업별 표
sl=$(python3 -c "import re,sys,os;print(re.sub(r'[^A-Za-z0-9]','-',os.path.realpath(sys.argv[1])))" "$W/wt-x-sw")
mkdir -p "$W/cc/projects/$sl"; now_iso=$(date -u +%Y-%m-%dT%H:%M:%S.000Z)
for i in 1 2; do printf '{"type":"assistant","timestamp":"%s","message":{"id":"m%s","model":"claude-opus-5-5","usage":{"input_tokens":10,"cache_creation_input_tokens":1000,"cache_read_input_tokens":%s},"content":[{"type":"tool_use","name":"Bash","input":{"command":"%s"}}]}}\n' "$now_iso" $i $((i * 200000)) "$([ $i = 2 ] && echo 'scripts/dev/test.sh api' || echo ls)"; done > "$W/cc/projects/$sl/s1.jsonl"
export KIT_TRANSCRIPT_DIRS="$W/cc" KIT_CODEX_SESSIONS="$W/codex-none"
o=$(FAKE_SW=free FAKE_SW_DID=ctx_9z9 $SW python3 $T/status.py 2>&1)
check "현황: 워커 줄에 지금 문맥·호출 수, 기준(300k) 넘으면 '문맥 큼'" bash -c 'grep -q "^- X-SW ctx_9z9 .*· 문맥 401k·호출 2 (기준 넘음)" <<<"$0" && grep -q "문맥 큼 X-SW (ctx_9z9): 지금 401k · 호출 2 (기준 300k)" <<<"$0"' "$o"
o=$(python3 $T/usage.py --since 1h 2>&1)
check "usage.py: 작업별 호출 수·호출당 문맥·합계·시험 관련 비중" bash -c 'grep -q "| X-SW | claude s1 | claude-opus-5-5 | 2 | 301k | 401k | 602k | 67% |" <<<"$0"' "$o"
unset KIT_TRANSCRIPT_DIRS KIT_CODEX_SESSIONS
# 계정별 한도: Orca는 고른 계정만 준다 → 다른 계정은 마지막으로 읽은 값, 이 세션의 계정 표시
python3 -c '
import json, time
json.dump({"claude": {"active": "aaaaaaaa-1", "accounts": {"aaaaaaaa-1": {"windows": {"weekly": {"used": 77.0, "minutes": 10080, "resets": 0}}, "seen": time.time() - 3600}}}},
          open("orchestration/state/quota_accounts.json", "w"))'
rm -f orchestration/state/quota_cache.json
o=$(CLAUDECODE=1 CLAUDE_CONFIG_DIR=/x/claude-profiles/aaaaaaaa-1/home FAKE_SW=free FAKE_SW_ACCTS=1 $SW python3 $T/models.py quota 2>&1)
check "models.py quota: 계정별 — 고른 계정은 지금 값, 다른 계정은 마지막 값과 나이, 이 세션 표시" bash -c 'grep -q "^- claude aaaaaaaa: weekly 77% (60분 전 값) · 이 세션$" <<<"$0" && grep -q "^- claude bbbbbbbb · 선택됨(새 워커가 쓴다): weekly 10%" <<<"$0"' "$o"
rm -f orchestration/state/quota_accounts.json orchestration/state/quota_cache.json
# 정해진 전이(advance.py): 구현 통과 → 검토 투입 → 검토 차단 → 실적·보완 투입 → 보완 통과 → 2회차 검토 → 같은 계열 차단 → hold·범위 결정
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-AD
  title: 전이 시험 작업
  layer: L2
  module: api
  branch: req/X-AD
  base: int/api
  deps: []
  write_scope: [api/ad/]
  acceptance: "api/ad/ 아래 기능을 만든다"
  status: running
YAML
git add -A >/dev/null && git commit -qm "[L0] X-AD" && git branch -f req/X-AD int/api
printf 'X-AD\ttask_ad\tctx_ad1\tx-ad\t%s\tclaude\tclaude-opus-5-5\thigh\t\t\t\n' "$(ago 3600)" >> orchestration/state/dispatch.tsv
done_msg() {   # done_msg <메일 ID> <dispatch> <본문 첫 줄> [보고서 경로] — worker_done 한 통을 메일함에 더한다(Orca 실제 꼴: payload는 JSON 문자열)
  python3 - "$W/sw/done.json" "$@" <<'PY'
import json, os, sys, time
p, mid, did, first = sys.argv[1:5]; rep = sys.argv[5] if len(sys.argv) > 5 else ""
ms = json.load(open(p)) if os.path.exists(p) else []
pl = {"taskId": "task_x", "dispatchId": did, "outcome": "succeeded"}
if rep: pl["reportPath"] = rep
ms.append({"id": mid, "type": "worker_done", "handled": True, "createdAt": int(time.time() * 1000), "subject": "done",
           "body": first + "\n증적: docs/06_evidence/X-AD/report.md · 남은 이슈 없음", "payload": json.dumps(pl)})
json.dump(ms, open(p, "w"), ensure_ascii=False)
PY
}
AD="env FAKE_SW=free FAKE_SW_UNIQ=1"
done_msg msg_d0 ctx_ad1 "결과: 통과"
o=$($AD FAKE_SW_START_FAIL=1 $SW python3 $T/advance.py --message msg_d0 2>&1)
check "advance: 검토 투입이 실패하면 status는 running 그대로 · 다시 낼 명령을 [판단]으로" bash -c 'grep -q "^\[판단\] X-AD: 구현 통과 → 검토 투입 실패, status는 running 그대로 → failedStage 확인 뒤 tools/launch.sh --review X-AD" <<<"$0" && grep -A12 "id: X-AD" orchestration/tasks.yaml | grep -q "status: running" && ! grep -q "^X-AD-RV	" orchestration/state/dispatch.tsv' "$o"
done_msg msg_d1 ctx_ad1 "결과: 통과"
o=$($AD $SW python3 $T/advance.py --dry-run 2>&1)
check "advance --dry-run: 할 일만(상태·투입 그대로)" bash -c 'grep -q "^\[자동\] X-AD: 구현 통과 → status review · 검토 투입" <<<"$0" && grep -A12 "id: X-AD" orchestration/tasks.yaml | grep -q "status: running" && ! grep -q msg_d1 orchestration/state/advance.json' "$o"
o=$($AD $SW python3 $T/advance.py 2>&1)
check "advance: 구현 '결과: 통과' → status review · 검토 투입(dispatch X-AD-RV) · 이력" bash -c 'grep -q "^\[자동\] X-AD: 구현 통과" <<<"$0" && grep -A12 "id: X-AD" orchestration/tasks.yaml | grep -q "status: review" && grep -q "^X-AD-RV	" orchestration/state/dispatch.tsv && grep -q "\"kind\": \"advance:자동\", \"task\": \"X-AD\"" orchestration/state/events.jsonl && grep -q "\"kind\": \"dispatch\", \"task\": \"X-AD\", \"mode\": \"review\"" orchestration/state/events.jsonl' "$o"
o=$($AD $SW python3 $T/advance.py 2>&1); check "advance: 처리한 메일은 다시 처리하지 않음" has "$o" "새 worker_done 없음"
rv1=$(awk -F'\t' '$1=="X-AD-RV"{d=$3} END{print d}' orchestration/state/dispatch.tsv)
mkdir -p "$W/wt-x-sw/docs/06_evidence/X-AD-RV"; printf '# 검토 X-AD\n- H1 영역분리: api/ad가 다른 모듈 상태를 바꾼다(재현: pytest tests/ad)\n' > "$W/wt-x-sw/docs/06_evidence/X-AD-RV/report.md"
done_msg msg_d2 "$rv1" "판정: 차단 · H 1 · M 2 · 계열: 영역분리" docs/06_evidence/X-AD-RV/report.md
o=$($AD FAKE_SW_DID=$rv1 $SW python3 $T/advance.py 2>&1)
check "advance: 검토 '판정: 차단 · 계열' → 실적 major·계열 기록 · 보고서를 지적으로 보완 투입 r1 · status running" bash -c 'grep -q "^\[자동\] X-AD: 검토 차단(계열 영역분리, H 1) → 실적 major 기록 · 보완 투입 --suffix r1" <<<"$0" && grep -q "	X-AD	.*영역분리	ctx_[0-9a-z_]*$" orchestration/state/route_feedback.tsv && grep -q "H1 영역분리" orchestration/specs/X-AD.retry-r1.md && grep -A12 "id: X-AD" orchestration/tasks.yaml | grep -q "status: running"' "$o"
rt1=$(awk -F'\t' '$1=="X-AD retry-r1"{d=$3} END{print d}' orchestration/state/dispatch.tsv)
done_msg msg_d3 "$rt1" "결과: 통과"
o=$($AD $SW python3 $T/advance.py 2>&1)
check "advance: 보완 통과 → 2회차 검토(--suffix r2)" bash -c 'grep -q "^\[자동\] X-AD: 구현 통과 → status review · 검토 투입 2회차" <<<"$0" && grep -q "^X-AD-RV-r2	" orchestration/state/dispatch.tsv' "$o"
rv2=$(awk -F'\t' '$1=="X-AD-RV-r2"{d=$3} END{print d}' orchestration/state/dispatch.tsv)
done_msg msg_d4 "$rv2" "판정: 차단 · H 2 · M 0 · 계열: 영역분리"
o=$($AD $SW python3 $T/advance.py 2>&1)
check "advance: 같은 계열 차단 2회 연속 → 보완을 내지 않고 hold · [판단] 범위 결정" bash -c 'grep -q "^\[판단\] X-AD: 범위 결정 필요: 계열 영역분리 2회 연속" <<<"$0" && grep -A14 "id: X-AD" orchestration/tasks.yaml | grep -q "hold: \"범위 결정 필요" && ! grep -q "^X-AD retry-r2" orchestration/state/dispatch.tsv && python3 -c "import yaml;yaml.safe_load(open(\"orchestration/tasks.yaml\"))"' "$o"
done_msg msg_d5 ctx_nowhere "결과: 통과"
done_msg msg_d6 "$rv2" "검토를 마쳤다. 자세한 것은 보고서"
o=$($AD $SW python3 $T/advance.py 2>&1)
check "advance: 모르는 투입·형식 없는 보고는 [판단]으로(아무것도 바꾸지 않음)" bash -c 'grep -q "^\[판단\] ctx_nowhere: dispatch.tsv에 없는" <<<"$0" && grep -q "^\[건너뜀\] X-AD\|^\[판단\] X-AD" <<<"$0"' "$o"
rm -f "$W/sw/done.json"
# 효과 지표(metrics.py): 키트 기록만으로 처리 시간·재작업·복구·자동 전이
git update-ref refs/heads/req/X-AD "$(git commit-tree -p req/X-AD -m "[X-AD] 구현" 'req/X-AD^{tree}')"
git update-ref refs/heads/int/api "$(git commit-tree -p int/api -p req/X-AD -m "[G] Merge req/X-AD(전이 시험) → int/api" 'req/X-AD^{tree}')"
o=$(python3 $T/metrics.py --since 3650d --json 2>&1)
check "metrics: X-AD — 'Merge req/X-AD(…' 병합 시각 · 보완 1 · 검토 2 · 자동 전이 수 · 이어받기(X-SW)" python3 -c '
import json, sys
m = json.loads(sys.argv[1]); x = m["per_task"]["X-AD"]
assert x["end"] and x["lead_h"] is not None and not x["approx"], x
assert x["retry"] == 1 and x["review"] == 2, x
assert m["advance"].get("자동", 0) >= 3 and m["advance"].get("판단", 0) >= 1, m["advance"]
assert m["recovery"]["tasks"] >= 1 and "X-SW" in [k for k, v in m["per_task"].items() if v["recovered"]], m["recovery"]
' "$o"
o=$(python3 $T/metrics.py --since 3650d 2>&1)
check "metrics: 표 — 처리 시간·겹침 배수·재작업·복구·자동 전이 절" bash -c 'for h in "## 처리 시간" "겹침 배수" "## 재작업" "## 복구" "## 자동 전이(advance)" "DESIGN-NOTES.md 13장"; do grep -qF "$h" <<<"$0" || exit 1; done' "$o"
# 병합 관문(gate.py): req → 통합 브랜치 병합·build·시험·기록·반영을 한 번에, 실패면 통합 브랜치 그대로
cp orchestration/kit.yaml "$W/kit.yaml.pre-gate"
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-GT
  title: 관문 시험 작업
  layer: L2
  module: api
  branch: req/X-GT
  base: int/api
  deps: []
  write_scope: [api/gt/]
  acceptance: "api/gt/ 아래 기능을 만든다"
  status: review
- id: X-GC
  title: 관문 충돌 작업
  layer: L2
  module: api
  branch: req/X-GC
  base: int/api
  deps: []
  write_scope: [api/gt/]
  acceptance: "충돌"
  status: review
- id: X-GA
  title: 관문 자동 전이 작업
  layer: L2
  module: api
  branch: req/X-GA
  base: int/api
  deps: []
  write_scope: [api/ga/]
  acceptance: "api/ga/ 아래 기능을 만든다"
  status: review
YAML
mk_req() {   # mk_req <브랜치> <경로> <내용> [범위 밖 경로] — int/api 위에 파일 하나를 더한 커밋(체크아웃을 건드리지 않는다)
  local tmp; tmp=$(mktemp -d); git worktree add -q --detach "$tmp/w" int/api
  ( cd "$tmp/w" && mkdir -p "$(dirname "$2")" && echo "$3" > "$2" && { [ -z "${4:-}" ] || { mkdir -p "$(dirname "$4")"; echo x > "$4"; }; } \
    && git add -A && git commit -qm "[${1#req/}] 구현" && git branch -f "$1" HEAD ) >/dev/null
  git worktree remove --force "$tmp/w"; rmdir "$tmp"
}
mk_req req/X-GT api/gt/a.txt one docs/outside.txt; mk_req req/X-GC api/gt/a.txt other; mk_req req/X-GA api/ga/a.txt one
GT="python3 $T/gate.py --no-push"
setcmd() { python3 - "$1" "$2" <<'PY'
import re, sys
p = "orchestration/kit.yaml"; s = open(p, encoding="utf-8").read()
s = re.sub(r'(?m)^  build_cmd: .*$', "  build_cmd: " + repr(sys.argv[1]), s); s = re.sub(r'(?m)^  test_cmd: .*$', "  test_cmd: " + repr(sys.argv[2]), s)
open(p, "w", encoding="utf-8").write(s)
PY
}
setcmd 'test -f api/gt/a.txt' 'false'
i0=$(git rev-parse int/api); cur=$(git branch --show-current)
o=$($GT --dry-run X-GT 2>&1); check "gate --dry-run: 할 일만(범위 밖 변경 경고 포함)" bash -c 'grep -q "req/X-GT(.*→ int/api(" <<<"$0" && grep -q "범위 밖 변경 1개(경고): docs/outside.txt" <<<"$0" && test "$(git rev-parse int/api)" = "$1"' "$o" "$i0"
o=$($GT X-GT 2>&1); rc=$?
check "gate: 시험 실패 → rc 1 · 통합 브랜치·status 그대로 · 로그 경로 · 이력" bash -c 'test "$1" = 1 && grep -q "관문 실패(X-GT): test 실패(rc 1" <<<"$0" && test "$(git rev-parse int/api)" = "$2" && grep -A12 "id: X-GT" orchestration/tasks.yaml | grep -q "status: review" && grep -q "\"kind\": \"gate\", \"task\": \"X-GT\", \"result\": \"fail\"" orchestration/state/events.jsonl' "$o" "$rc" "$i0"
setcmd 'test -f api/gt/a.txt' 'echo tests-ok'
o=$($GT X-GT 2>&1); rc=$?
check "gate: 통과 → [G] 병합 커밋 + 관문 기록 커밋이 int/api에 · status merged · 체크아웃 그대로" bash -c 'test "$1" = 0 && grep -q "^관문 통과(X-GT): req/X-GT → int/api .* build 통과.* test 통과" <<<"$0" && git log --format=%s -3 int/api | grep -q "^\[G\] Merge req/X-GT → int/api$" && git show int/api:docs/06_evidence/I-API/merge_X-GT.md | grep -q "범위 밖 변경(경고): docs/outside.txt" && grep -A12 "id: X-GT" orchestration/tasks.yaml | grep -q "status: merged" && test "$(git branch --show-current)" = "$2"' "$o" "$rc" "$cur"
i1=$(git rev-parse int/api)
o=$($GT X-GC 2>&1); rc=$?
check "gate: 충돌 → rc 3 · 충돌 파일 · 통합 브랜치 그대로" bash -c 'test "$1" = 3 && grep -q "충돌 req/X-GC → int/api: api/gt/a.txt" <<<"$0" && test "$(git rev-parse int/api)" = "$2"' "$o" "$rc" "$i1"
sedi 's/^    scope: warn.*/    scope: block/' orchestration/kit.yaml; python3 $T/task_status.py X-GT review >/dev/null
o=$($GT --force X-GT 2>&1); check "gate: 이미 포함된 브랜치는 status만 merged" has "$o" "이미 req/X-GT를 포함"
check "gate: 범위 밖 검사(in_scope) — R-01 허용이 R-01-RV·R-010·접두 폴더를 통과시키지 않는다" python3 -c "
import sys; sys.path.insert(0,'$T'); import gate
al=['api/gt','docs/06_evidence/X-GT/']
assert gate.in_scope('api/gt/a.txt',al) and gate.in_scope('docs/06_evidence/X-GT/report.md',al)
assert not gate.in_scope('api/gt2/a.txt',al) and not gate.in_scope('docs/06_evidence/X-GT-RV/report.md',al) and not gate.in_scope('docs/06_evidence/X-GT0/r.md',al)"
# 원격 push가 실패해 로컬 int/api만 앞서 있던 작업을 다시 돌리면 원격까지 반영한 뒤 merged로 닫는다
cp orchestration/kit.yaml "$W/kit.yaml.pre-gpush"; sedi "s/^  git_remote: .*/  git_remote: 'origin'/" orchestration/kit.yaml
git push -q origin "$(git rev-parse int/api~1):refs/heads/int/api"
python3 $T/task_status.py X-GT review >/dev/null
o=$(python3 $T/gate.py X-GT 2>&1)
check "gate: 로컬엔 이미 병합됐고 원격만 뒤처진 경우 재실행이 원격 push까지 마친다" bash -c 'grep -q "origin 반영" <<<"$0" && test "$(git rev-parse int/api)" = "$(git --git-dir="$1" rev-parse refs/heads/int/api)"' "$o" "$B"
cp "$W/kit.yaml.pre-gpush" orchestration/kit.yaml
o=$($GT I-API 2>&1); check "gate: L1·게이트 작업은 거부(rc 2)" has "$o" "병합 작업이 아니다"
# advance + flow.auto_gate: 검토 통과 → 관문까지 자동
printf 'X-GA-RV\ttask_ga\tctx_ga_rv\tx-ga-rv\t%s\tclaude\tclaude-opus-5-5\thigh\t\t\t\n' "$(ago 3600)" >> orchestration/state/dispatch.tsv
done_msg msg_g1 ctx_ga_rv "판정: 통과 · H 0 · M 0"
sedi 's/^  auto_gate: true.*/  auto_gate: false/' orchestration/kit.yaml   # 새 프로젝트 기본은 true(v0.26.0) — 꺼 둔 동작부터 본다
o=$($AD $SW python3 $T/advance.py 2>&1)
check "advance: auto_gate 꺼짐 → 검토 통과는 [판단](gate.py 안내)" bash -c 'grep -q "^\[판단\] X-GA: 검토 통과(실적 pass) → 병합 관문(tools/gate.py X-GA" <<<"$0" && grep -A12 "id: X-GA" orchestration/tasks.yaml | grep -q "status: review"' "$o"
sedi 's/^  auto_gate: false.*/  auto_gate: true/' orchestration/kit.yaml; sedi 's/^  git_remote: .*/  git_remote: ""/' orchestration/kit.yaml
o=$($AD $SW python3 $T/advance.py --message msg_g1 2>&1)
check "advance: auto_gate 켬 → 검토 통과 → 병합 관문 통과 · merged까지 [자동]" bash -c 'grep -q "^\[자동\] X-GA: 검토 통과(실적 pass) → 병합 관문 통과 · status merged: req/X-GA → int/api" <<<"$0" && grep -A12 "id: X-GA" orchestration/tasks.yaml | grep -q "status: merged" && git log --format=%s -3 int/api | grep -q "Merge req/X-GA → int/api"' "$o"
# 관문 대상이 아닌 작업(branch가 통합 브랜치 → main)은 auto_gate가 켜져 있어도 gate.py로 보내지 않는다 · 같은 초의 뒤 투입은 줄 순서로 가린다
cat >> orchestration/tasks.yaml <<'YAML'
- {id: X-GN, title: 공통 작업(관문 대상 아님), layer: L0, module: common, branch: int/api, base: main, deps: [], write_scope: [docs/], acceptance: "r", review: false, status: running}
YAML
gnts=$(ago 3600)
printf 'X-GN\ttask_gn\tctx_gn1\tx-gn\t%s\tclaude\tclaude-opus-5-5\thigh\t\t\t\n' "$gnts" >> orchestration/state/dispatch.tsv
printf 'X-GN retry-r1\ttask_gn2\tctx_gn2\tx-gn-r1\t%s\tclaude\tclaude-opus-5-5\thigh\t\t\t\n' "$gnts" >> orchestration/state/dispatch.tsv
done_msg msg_gn1 ctx_gn1 "결과: 통과"
o=$($AD $SW python3 $T/advance.py 2>&1)
check "advance: 같은 초에 적힌 뒤 투입이 있으면 앞 시도의 늦은 보고는 건너뛴다(줄 순서)" bash -c 'grep -q "X-GN: 이 보고(ctx_gn1) 뒤에 같은 작업 투입이 또 있다(ctx_gn2)" <<<"$0" && ! grep -q "관문" <<<"$0"' "$o"
done_msg msg_gn2 ctx_gn2 "결과: 통과"
o=$($AD $SW python3 $T/advance.py 2>&1)
check "advance: 관문 대상이 아닌 작업의 통과는 gate.py를 돌리지 않고 status merged로 닫으라고 [판단]" bash -c 'grep -q "^\[판단\] X-GN: 구현 통과(검토 없는 작업) → 병합 관문 대상이 아니다(branch int/api → base main)" <<<"$0" && ! grep -q "관문에서 멈춤\|tools/gate.py X-GN" <<<"$0"' "$o"
python3 $T/task_status.py X-GN merged >/dev/null
cp "$W/kit.yaml.pre-gate" orchestration/kit.yaml; rm -f "$W/sw/done.json"
# 메일함 대기 루프(drive.py): 정해진 전이는 스크립트, [판단]·질문만 새 판단 세션 하나에
cp orchestration/kit.yaml "$W/kit.yaml.pre-drive"
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-DR
  title: 루프 투입 시험 작업
  layer: L2
  module: api
  branch: req/X-DR
  base: int/api
  deps: []
  write_scope: [api/dr/]
  acceptance: "api/dr/ 아래 기능을 만든다"
  status: todo
YAML
o=$($AD $SW python3 $T/drive.py --dry-run 2>&1)
check "drive --dry-run: running·review가 max_running 이상이면 투입하지 않음 · 상태 파일 없음" bash -c '! grep -q "X-DR: 투입" <<<"$0" && ! test -f orchestration/state/drive.json' "$o"
sedi 's/^  max_running: 4.*/  max_running: 99/' orchestration/kit.yaml
o=$($AD $SW python3 $T/drive.py --dry-run 2>&1)
check "drive --dry-run: 자리가 있으면 투입 가능한 작업(X-DR)을 투입" has "$o" "X-DR: 투입(dry-run)"
sedi 's/^  auto_launch: true.*/  auto_launch: false/' orchestration/kit.yaml
add_msg() { python3 - "$W/sw/done.json" "$@" <<'PY'
import json, os, sys
p, mid, typ, did, body = sys.argv[1:6]
ms = json.load(open(p)) if os.path.exists(p) else []
ms.append({"id": mid, "type": typ, "handled": True, "createdAt": 0, "from": "term_w", "subject": "s-" + mid, "body": body, "payload": json.dumps({"dispatchId": did})})
json.dump(ms, open(p, "w"), ensure_ascii=False)
PY
}
done_msg msg_v1 ctx_nowhere2 "결과: 통과"; add_msg msg_q1 question ctx_ad1 "임계값을 설정으로 빼도 되나"
# drive 첫 실행은 시작점을 지금으로 잡아 그 전 메일을 건너뛴다(v0.23.1, 아래 '첫 실행' 시험). 여기서는 방금 온 메일을 묶는 것을 보므로 --replay
o=$($AD $SW python3 $T/drive.py --once --replay 2>&1)
jd=$(python3 -c 'import json; print(json.load(open("orchestration/state/drive.json"))["active"])')
check "drive: [판단] 줄과 워커 질문을 판단 세션 하나에(메인 체크아웃, 명세에 두 건)" bash -c 'grep -q "\[판단 세션\] 1번(ctx_u[0-9]*)에 2건" <<<"$0" && grep -q "dispatch.tsv에 없는 투입" orchestration/state/drive/judge-1.md && grep -q "메시지 msg_q1(question" orchestration/state/drive/judge-1.md && ! grep -q "{items}\|{n}\|{master_run}" orchestration/state/drive/judge-1.md && grep "worker-start" "$1/sw/calls.log" | tail -1 | grep -q -- "--worktree path:.* --agent claude"' "$o" "$W"
add_msg msg_q2 question ctx_ad1 "두 번째 질문"
o=$($AD $SW python3 $T/drive.py --once 2>&1)
check "drive: 판단 세션이 도는 동안 온 일은 쌓아 둔다(둘째 세션을 띄우지 않음 · 커밋도 미룸)" bash -c '! grep -q "판단 세션\] 2번" <<<"$0" && python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"active\"] and len(d[\"pending\"]) == 1 and d[\"n\"] == 1" && ! git log -1 --format=%s | grep -q "^\[L0\] drive:"' "$o"
python3 - "$W/sw/done.json" "$jd" <<'PY'
import json, sys
p, did = sys.argv[1:3]; ms = json.load(open(p))
ms.append({"id": "msg_j1", "type": "worker_done", "handled": True, "createdAt": 0, "subject": "done", "body": "판단: 질문에 답했다", "payload": json.dumps({"dispatchId": did, "outcome": "succeeded"})})
json.dump(ms, open(p, "w"), ensure_ascii=False)
PY
o=$($AD $SW python3 $T/drive.py --once 2>&1)
check "drive: 판단 세션 보고를 받으면 닫고(advance는 그 보고를 건드리지 않음) 밀린 일로 다음 세션" bash -c 'grep -q "\[판단 세션 끝\] .*판단: 질문에 답했다" <<<"$0" && ! grep -q "dispatch.tsv에 없는" <<<"$0" && grep -q "\[판단 세션\] 2번(ctx_u[0-9]*)에 1건" <<<"$0" && grep -q "msg_q2" orchestration/state/drive/judge-2.md' "$o"
jd2=$(python3 -c 'import json; print(json.load(open("orchestration/state/drive.json"))["active"])')
python3 - "$W/sw/done.json" "$jd2" <<'PY'
import json, sys
p, did = sys.argv[1:3]; ms = json.load(open(p))
ms.append({"id": "msg_j2", "type": "worker_done", "handled": True, "createdAt": 0, "subject": "done", "body": "판단: 답함", "payload": json.dumps({"dispatchId": did})})
json.dump(ms, open(p, "w"), ensure_ascii=False)
PY
o=$($AD $SW python3 $T/drive.py --once 2>&1)
check "drive: 할 일이 없으면 세션을 띄우지 않고 상태 변경을 [L0] drive: 로 커밋" bash -c '! grep -q "판단 세션\] 3번" <<<"$0" && git log -1 --format=%s | grep -q "^\[L0\] drive: " && test -z "$(git status --porcelain -- orchestration/tasks.yaml)"' "$o"
mkdir -p orchestration/state/drive; printf '{"launch": ["--dry-run", "--review", "X-AD"]}\nnot-json\n' > orchestration/state/drive/requests.jsonl
o=$($AD $SW python3 $T/drive.py --once 2>&1)
check "drive: 판단 세션이 남긴 투입 요청(requests.jsonl)을 launch.sh 인자 그대로 내고 잘못된 줄은 다음 판단으로" bash -c 'grep -q "판단 세션 요청 투입: launch.sh --dry-run --review X-AD → 됨" <<<"$0" && grep -q "투입 요청을 읽지 못했다: not-json" <<<"$0" && grep -q "\[판단 세션\] 3번" <<<"$0" && ! test -f orchestration/state/drive/requests.jsonl' "$o"
check "drive: drive.json·drive/는 git에 커밋되지 않아 sync_main이 막히지 않는다" bash -c 'test -z "$(git ls-files orchestration/state/drive.json orchestration/state/drive)" && test -z "$(git status --porcelain --untracked-files=no)"'
# master_run이 비어 있어도 판단 세션이 오류 중단(escalation)되면 active가 풀려 교착되지 않는다 + 마스터 status 답장과 예약 점검 처리 + running 작업 재투입
jd3=$(python3 -c 'import json; print(json.load(open("orchestration/state/drive.json"))["active"])')
python3 - "$W/sw/done.json" "$jd3" <<'PY'
import json, sys
p, did = sys.argv[1:3]; ms = json.load(open(p))
ms.append({"id": "msg_j3_err", "type": "escalation", "handled": True, "createdAt": 0, "subject": "Worker stopped on an error without reporting",
           "body": f"Dispatch {did} ended its turn on an error.", "payload": json.dumps({"dispatchId": did, "stopReason": "errored"})})
ms.append({"id": "msg_master_1", "type": "status", "handled": False, "createdAt": 0, "from": "run_master", "subject": "X-AD 범위 결정",
           "body": "범위 밖으로 두고 hold를 풀어라", "payload": "{}"})
json.dump(ms, open(p, "w"), ensure_ascii=False)
PY
o=$($AD $SW python3 $T/drive.py --once 2>&1)
check "drive: master_run 없이 판단 세션이 오류 중단돼도 active 해제 · 마스터 status 답장을 다음 판단 세션에 전달" bash -c 'grep -q "\[판단 세션 중단\] $1" <<<"$0" && grep -q "\[판단 세션\] 4번" <<<"$0" && grep -q "메시지 msg_master_1(status.*X-AD 범위 결정" orchestration/state/drive/judge-4.md' "$o" "$jd3"
jd4=$(python3 -c 'import json; print(json.load(open("orchestration/state/drive.json"))["active"])')
python3 - "$W/sw/done.json" "$jd4" <<'PY'
import json, sys
p, did = sys.argv[1:3]; ms = json.load(open(p))
ms.append({"id": "msg_j4", "type": "worker_done", "handled": True, "createdAt": 0, "subject": "done", "body": "판단: 완료", "payload": json.dumps({"dispatchId": did})})
ms.append({"id": "msg_watch_1", "type": "status", "handled": False, "createdAt": 0, "from": "watch", "subject": "예약 점검: 한도 풀림 1", "body": "예약 점검(quota_watch): 한도 풀림", "payload": "{}"})
json.dump(ms, open(p, "w"), ensure_ascii=False)
PY
python3 $T/task_status.py X-DR running >/dev/null
printf '{"launch": ["--agent", "claude", "X-DR"]}\n{"launch": "--review X-AD"}\n' > orchestration/state/drive/requests.jsonl
o=$($AD $SW python3 $T/drive.py --once 2>&1)
check "drive: running 작업의 새 재투입 요청도 거부되지 않고 투입 · 문자열 launch 오용 차단 · 예약 점검에 quota_switch 실행" bash -c 'grep -q "판단 세션 요청 투입: launch.sh --agent claude X-DR → 됨" <<<"$0" && grep -q "launch는 인자 배열이어야 한다" <<<"$0" && grep -q "\[자동\] 예약 점검 → quota_switch.py" <<<"$0" && grep -A10 "id: X-DR" orchestration/tasks.yaml | grep -q "status: running"' "$o"
check "status: review 상태에 hold가 걸린 작업(X-AD)도 보류 목록에 표시" bash -c 'python3 orchestration/tools/status.py --no-orca | grep -q "보류 X-AD: 범위 결정 필요"'
check "routing: 검토 없이 보완(retry)을 다시 낼 때 직전 실패·거절 모델을 피하고 난이도를 올린다" python3 -c "
import sys; sys.path.insert(0,'$T'); import routing, kitlib
cfg=kitlib.load_config('.'); _,tasks=kitlib.all_tasks('.',cfg)
open('orchestration/state/dispatch.tsv','a').write('X-DR retry-r1\ttask_dr1\tctx_dr_fail\tx-dr\t2027-01-02 10:00:00\tcodex\tgpt-6.2-sol\thigh\tcodex-sol\t3.0\t\n')
d=routing.route('.',cfg,'X-DR',tasks,'retry',quota={})
assert d['key']!='codex-sol' and any('앞선 시도 실패' in r for r in d['reasons']), d"
check "status·task_status·orca_cli: 복수 계열 교집합 판정 · 공백 값 뒤 주석 보존 · /usr/bin/orca 회피" python3 -c "
import os, sys, tempfile; sys.path.insert(0,'$T'); import kitlib, status, task_status
s=task_status.set_field('- id: A\n  hold: \"기다리는 중\" # 비고\n','A','hold','\"새 사유\"')
assert s.endswith('hold: \"새 사유\" # 비고\n'), s
d=tempfile.mkdtemp(); open(d+'/orca-ide','w').write('#!/bin/sh\n'); os.chmod(d+'/orca-ide',0o755)
old_cmd,old_path=os.environ.pop('ORCA_CLI_COMMAND',None),os.environ.get('PATH','')
try:
    os.environ['PATH']=d+':/usr/bin'
    assert kitlib.orca_cli().endswith('/orca-ide'), kitlib.orca_cli()
finally:
    if old_cmd is not None: os.environ['ORCA_CLI_COMMAND']=old_cmd
    os.environ['PATH']=old_path"
cp "$W/kit.yaml.pre-drive" orchestration/kit.yaml; rm -f "$W/sw/done.json"
unset FAKE_SW_DID FAKE_SW_TITLE
$M cooldown claude --min 1440 --reason 'Orca에서 꺼진 에이전트' >/dev/null   # 위에서 푼 쿨다운을 되돌린다(뒤 대시보드 시험이 쓴다)
cp "$W/models.yaml.pre-sw" orchestration/models.yaml; cp "$W/kit.yaml.pre-sw" orchestration/kit.yaml
rm -f orchestration/state/quota_cache.json; unset FAKE_SW_DIR FAKE_SW_WT
git branch req/X-CL int/api && git worktree add -q "$W/x-cl" req/X-CL && git branch wip/X-CL-quota-20260101-000000 req/X-CL
o=$(ORCA_CLI_COMMAND="$W/fake-orca-sw" FAKE_SW_DIR="$W/sw" FAKE_SW_WT="$W/wt-x-sw" $T/cleanup_worker.sh --dry-run x-cl req/X-CL int/api 2>&1)
check "cleanup: 머지된 작업의 한도 전환 보존 브랜치도 지운다" has "$o" "git branch -D wip/X-CL-quota-20260101-000000"
# 범위 관리(교훈 L-22): 보장하는 것/범위 밖 닫힌 목록 · 핵심 약속 점검표 · 같은 계열 차단 2회면 범위 결정 · 검토 대체(같은 구독 다른 모델)
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-GU
  title: 가림 처리
  layer: L2
  module: api
  branch: req/X-GU
  base: int/api
  deps: []
  write_scope: [api/mask/]
  acceptance: "로그의 주민번호 꼴을 가린다"
  guarantees: ["로그·응답 본문 두 곳에서 주민번호 꼴(6-7자리) 문자열을 *로 가린다", "언제나 원문이 새지 않는다"]
  out_of_scope: ["첨부 파일 속 원문", "외부 시스템 로그"]
  status: todo
- id: X-NG
  title: 보장 목록 없는 작업
  layer: L2
  module: api
  branch: req/X-NG
  base: int/api
  deps: []
  write_scope: [api/ng/]
  acceptance: "무언가 한다"
  status: todo
YAML
o=$(python3 $T/validate_dag.py 2>&1)
check "DAG 검증: guarantees 없음 경고 · 열린 약속('언제나') 경고" bash -c 'grep -q "X-NG: guarantees(보장하는 것) 없음" <<<"$0" && grep -q "X-GU: 열린 약속 .언제나 원문이 새지 않는다" <<<"$0" && ! grep -q "X-GU: guarantees" <<<"$0"' "$o"
printf '# 점검표\n설명 줄\n- 이 줄은 항목 절 밖이라 안 붙는다\n\n## 항목\n- [예] 예시는 안 붙는다\n- 영역 분리: 다른 영역 응답·로그에 안 나온다(교차 조회 시험)\n- CLI 차단: 비대화 실행에서 확인 창을 안 기다린다\n' > orchestration/checklist.md
python3 $T/render_spec.py X-GU >/dev/null; python3 $T/render_spec.py --review X-GU >/dev/null
check "명세: 보장/범위 밖 절과 점검표(항목 절만, 예시 제외)" bash -c 'f=orchestration/specs/X-GU.md; grep -q "## 보장하는 것 / 범위 밖 (닫힌 목록)" $f && grep -q "주민번호 꼴(6-7자리)" $f && grep -q "### 범위 밖" $f && grep -q "## 핵심 약속 점검표 (완료 보고 전에 스스로 확인)" $f && grep -q "영역 분리: 다른 영역" $f && ! grep -q "예시는 안 붙는다\|항목 절 밖" $f && grep -n "## 보장하는 것" $f | cut -d: -f1 | xargs -I{} test {} -lt $(grep -n "^## 종료" $f | cut -d: -f1)'
check "검토 명세: 보장 목록 안의 반례만 차단 · 점검표를 먼저 본다" bash -c 'f=orchestration/specs/X-GU.review.md; grep -q "머지를 막는 H는 \*\*아래 .보장하는 것. 항목을 깨는 실행 반례\*\*만" $f && grep -q "## 핵심 약속 점검표 (먼저 본다)" $f'
# v0.19.1: 명세·증적 양식 보강 — 완료 판정 대조 · 명세 대조(추가 구현) · 하위 에이전트 금지 (superpowers 대조에서 빠져 있던 규칙)
check "v0.19.1: 구현 명세에 완료 판정 대조·하위 에이전트 금지·추가 구현 금지, 검토 명세에 명세 대조·해명 불인정, 증적 양식에 대조 표" bash -c '
grep -q "완료 판정 대조" orchestration/specs/X-GU.md && grep -q "하위 에이전트에게 구현을 나눠" orchestration/specs/X-GU.md && grep -q "명세에 없는 기능·옵션을 덧붙이지" orchestration/specs/X-GU.md &&
grep -q "명세 대조:" orchestration/specs/X-GU.review.md && grep -q "해명은 근거가 아니다" orchestration/specs/X-GU.review.md && grep -q "하위 에이전트에게 검토를" orchestration/specs/X-GU.review.md &&
grep -q "^| 완료 판정 항목 | 입증 시험·로그 | 판정 |" orchestration/templates/evidence.md && ! grep -q "{[a-z_]*}" <(grep "하위 에이전트\|명세 대조" orchestration/specs/X-GU.md orchestration/specs/X-GU.review.md)'
$M feedback X-GU major --category 영역분리 --note 'a' >/dev/null; $M feedback X-GU fail --category 영역분리 --note 'b' >/dev/null
o=$(python3 $T/status.py --stall --no-orca 2>&1)
check "같은 계열 차단 2회 연속 → 범위 결정 필요" has "$o" "범위 결정 필요 X-GU: '영역분리' 차단 2회 연속"
$M feedback X-GU major --category 승인무결성 >/dev/null
o=$(python3 $T/status.py --stall --no-orca 2>&1)
check "계열이 달라도 차단 3회 연속 → 검토 반복" bash -c 'grep -q "검토 반복 X-GU: 차단 3회 연속(계열 승인무결성, 영역분리)" <<<"$0" && ! grep -q "범위 결정 필요 X-GU" <<<"$0"' "$o"
$M feedback X-GU pass >/dev/null
o=$(python3 $T/status.py --stall --no-orca 2>&1)
check "통과 판정이 오면 연속이 끊긴다" bash -c '! grep -q "X-GU" <<<"$0"' "$o"
check "검토: 구현한 모델은 같은 구독 감점과 별도로 더 깎는다 · cross_review: model이면 구현 모델만 뺀다" python3 -c "
import sys; sys.path.insert(0,'$T'); import routing, kitlib
cat,pol=routing.load('.'); cat=routing.apply_bench(cat); m=cat['models']['claude-sonnet']
c={'difficulty':3.0,'tags':['review'],'critical':False}
base={'objective':'balanced','learned':{},'running':{},'usage':{},'failed':set(),'avoid_agents':['claude'],'avoid_keys':[]}
s1,_=routing.score('claude-sonnet',m,c,pol,base); s2,w=routing.score('claude-sonnet',m,c,pol,dict(base,avoid_keys=['claude-sonnet']))
assert s2==s1-3 and '구현한 모델과 같음' in w, (s1,s2,w)
cfg=kitlib.load_config('.'); _,t=kitlib.all_tasks('.',cfg)
d=routing.route('.',cfg,'X-GU',t,'review',quota={},exclude_keys={'codex-sol'})
assert d['excluded'].get('codex-sol','').startswith('검토 독립성'), d['excluded']"
rm -f orchestration/checklist.md
# 코드 검토 지적: pre-push가 설정을 못 읽으면 막는다 · cleanup은 워커 목록 페이지를 넘긴다 · launch는 ID를 JSON으로·쓰기 잠금·고아 Task 닫기 · 예약 점검 안전장치
HG="$W/hookrepo"; rm -rf "$HG"; git init -q -b main "$HG" && git -C "$HG" commit -q --allow-empty -m r
sha=$(git -C "$HG" rev-parse HEAD); HOOK="$PWD/$T/hooks/pre-push"
o=$(cd "$HG" && printf 'refs/heads/main %s refs/heads/main 0000000000000000000000000000000000000000\n' "$sha" | python3 "$HOOK" origin https://x.invalid/r.git 2>&1; echo "rc=$?")
check "pre-push: kit.yaml을 못 읽으면 막는다(이유 출력)" bash -c 'grep -q "설정을 읽지 못해 push를 막았다" <<<"$0" && grep -q "rc=1" <<<"$0"' "$o"
check "pre-push: KIT_HOOK_NO_CONFIG_OK=1이면 통과" bash -c "cd $HG && printf 'refs/heads/main $sha refs/heads/main 0000000000000000000000000000000000000000\n' | KIT_HOOK_NO_CONFIG_OK=1 python3 $HOOK origin https://x.invalid/r.git"
cat > "$W/fake-orca-pg.py" <<'PY'
import json, os, sys
a = " ".join(sys.argv[1:]); open(os.environ["FAKE_PG_LOG"], "a").write(a + "\n")
def out(o): print(json.dumps(o, indent=2)); sys.exit(0)
if "worker-list" in a:
    if "--cursor c2" in a:
        out({"ok": True, "result": {"workers": [{"dispatchId": "ctx_live99", "state": "running", "workspace": "ws::" + os.environ["FAKE_PG_WS"]}]}})
    out({"ok": True, "result": {"workers": [{"dispatchId": f"ctx_d{i}", "state": "succeeded", "workspace": f"ws::/tmp/other{i}"} for i in range(100)],
                                "nextCursor": "c2"}})
if "task-create" in a: out({"ok": True, "result": {"task": {"id": "task_Zx91"}, "note": "ctx_wrong1 task_wrong2"}})
if "worker-start" in a: print(json.dumps({"ok": False, "error": {"code": "agent_readiness", "message": "timeout"}, "failedStage": "agent_readiness"})); sys.exit(1)
if "task-update" in a: out({"ok": True, "result": {}})
print('{"ok":false}'); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 %s "$@"\n' "$W/fake-orca-pg.py" > "$W/fake-orca-pg"; chmod +x "$W/fake-orca-pg"
export FAKE_PG_LOG="$W/pg.log" FAKE_PG_WS="$W/x-cl"; : > "$W/pg.log"
o=$(ORCA_CLI_COMMAND="$W/fake-orca-pg" $T/cleanup_worker.sh --dry-run x-cl req/X-CL int/api 2>&1)
check "cleanup: 워커 목록 둘째 쪽의 끝나지 않은 디스패치도 본다(100개 넘는 Run)" bash -c 'grep -q "끝나지 않은 디스패치 ctx_live99" <<<"$0" && grep -q -- "--cursor c2" "$1"' "$o" "$W/pg.log"
: > "$W/pg.log"
o=$(ORCA_CLI_COMMAND="$W/fake-orca-pg" KIT_RUN=run_x KIT_NO_CLI_UPDATE=1 $T/launch.sh --force --agent claude X-DOC 2>&1)
check "launch: Task ID는 JSON(result.task.id) · worker-start 실패면 고아 Task를 취소로 닫는다" bash -c 'grep -q "worker-start 실패(task_Zx91)" <<<"$0" && grep -q "orchestration task-update --run run_x --id task_Zx91 --status failed --result cancelled" "$1" && grep -q "취소로 닫았다" <<<"$0"' "$o" "$W/pg.log"
check "쓰기 잠금: 같은 이름 잠금은 차례로 · 잠금 파일은 무시 목록" bash -c "python3 -c \"
import sys,threading,time; sys.path.insert(0,'$T'); import kitlib
order=[]
def w(n):
    with kitlib.locked('.'):
        order.append(n+'+'); time.sleep(0.2); order.append(n+'-')
ts=[threading.Thread(target=w,args=(x,)) for x in 'ab']; [t.start() for t in ts]; [t.join() for t in ts]
assert order[1].endswith('-') and order[3].endswith('-'), order\" && grep -q 'orchestration/state/.\*.lock' .gitignore"
unset FAKE_PG_LOG FAKE_PG_WS
# 워크트리 정리(worktree_sweep): 잃을 것이 없을 때만 지운다 — merged·변경 없음·진행 중 디스패치 없음·오래 쉼·고정 안 됨
cat >> orchestration/tasks.yaml <<'YAML'
- {id: X-WA, title: 정리 A, layer: L2, module: api, branch: req/X-WA, base: int/api, deps: [], write_scope: [api/wa/], acceptance: "a", guarantees: ["a"], status: merged}
- {id: X-WB, title: 정리 B, layer: L2, module: api, branch: req/X-WB, base: int/api, deps: [], write_scope: [api/wb/], acceptance: "b", guarantees: ["b"], status: merged}
- {id: X-WC, title: 정리 C, layer: L2, module: api, branch: req/X-WC, base: int/api, deps: [], write_scope: [api/wc/], acceptance: "c", guarantees: ["c"], status: running}
- {id: X-WF, title: 정리 F, layer: L2, module: api, branch: req/X-WF, base: int/api, deps: [], write_scope: [api/wf/], acceptance: "f", guarantees: ["f"], status: merged}
- {id: X-WM, title: 정리 M, layer: L2, module: api, branch: req/X-WM, base: int/api, deps: [], write_scope: [api/wm/], acceptance: "m", guarantees: ["m"], status: merged}
YAML
mkdir -p docs/06_evidence/X-WA-RV && echo r > docs/06_evidence/X-WA-RV/report.md
git add -A >/dev/null && git commit -qm "[L0] 정리 시험" && git branch -f int/api HEAD
SWP="$W/swp"; mkdir -p "$SWP"
for x in a b c d f m; do git worktree add -q -b "req/X-W$(printf %s "$x" | tr a-z A-Z)" "$SWP/x-w$x" int/api; done   # 대문자 확장(bash 4)은 macOS bash 3.2에 없다
git worktree add -q -b req/X-WA-RV "$SWP/x-wa-rv" main
git worktree add -q -b scratch-e "$SWP/scratch-e" main
echo dirty > "$SWP/x-wb/new.txt"
echo extra > "$SWP/x-wm/m.txt"; git -C "$SWP/x-wm" add -A; git -C "$SWP/x-wm" commit -qm "[X-WM] 머지 안 된 커밋"
cat > "$W/fake-orca-swp.py" <<'PY'
import json, os, sys, time
a = " ".join(sys.argv[1:]); open(os.environ["FAKE_SWP_LOG"], "a").write(a + "\n")
def out(o): print(json.dumps(o, indent=2)); sys.exit(0)
P, now = os.environ["FAKE_SWP"], time.time() * 1000
old = now - 5 * 3600 * 1000
def wt(n, **k): return dict({"path": f"{P}/{n}", "branch": "", "isMainWorktree": False, "isPinned": False, "childWorktreeIds": [], "lastActivityAt": old}, **k)
if a.startswith("worktree list"):   # Orca는 저장소를 메인 체크아웃 경로(또는 id:)로만 안다 — 연결된 워크트리 경로면 repo_not_found
    sel = sys.argv[sys.argv.index("--repo") + 1]
    if not (sel == "id:repo_swp" or (sel.startswith("path:") and os.path.realpath(sel[5:]) == os.path.realpath(os.environ["FAKE_SWP_MAIN"]))):
        print(json.dumps({"ok": False, "error": {"code": "repo_not_found", "message": "repo_not_found: " + sel}})); sys.exit(1)
    dev = [wt(os.path.basename(os.environ["FAKE_SWP_DEV"]), path=os.environ["FAKE_SWP_DEV"], branch="refs/heads/swp-dev")] if os.environ.get("FAKE_SWP_DEV") else []
    out({"ok": True, "result": {"worktrees": [wt("x-wa"), wt("x-wb"), wt("x-wc"), wt("x-wd", isPinned=True), wt("x-wf", lastActivityAt=now - 60000),
                                              wt("x-wm"), wt("x-wa-rv", branch="refs/heads/req/X-WA-RV"), wt("scratch-e", branch="refs/heads/scratch-e"),
                                              {"path": os.environ["FAKE_SWP_MAIN"], "isMainWorktree": True}] + dev}})
if "worker-list" in a:
    out({"ok": True, "result": {"workers": [
        {"dispatchId": "ctx_wa1", "state": "succeeded", "terminalState": "open", "workspace": "ws::" + P + "/x-wa"},
        {"dispatchId": "ctx_wc1", "state": "running", "terminalState": "open", "workspace": "ws::" + P + "/x-wc"}]}})
if a.startswith("worktree rm") or "worker-release" in a: out({"ok": True, "result": {}})
if "task-list" in a or "inbox" in a: out({"ok": True, "result": {"tasks": [], "messages": []}})
print('{"ok":false}'); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 %s "$@"\n' "$W/fake-orca-swp.py" > "$W/fake-orca-swp"; chmod +x "$W/fake-orca-swp"
cp orchestration/kit.yaml "$W/kit.yaml.pre-swp"; sedi 's/^  work_run: .*/  work_run: "run_swp"/' orchestration/kit.yaml
export FAKE_SWP="$SWP" FAKE_SWP_LOG="$W/swp.log" FAKE_SWP_MAIN="$PWD"; : > "$W/swp.log"
WS="env ORCA_CLI_COMMAND=$W/fake-orca-swp"
o=$($WS python3 $T/worktree_sweep.py 2>&1)
check "정리 판정: merged·변경 없음 → 정리 · 검토 보고서가 main에 → 정리" bash -c 'grep -q "^- x-wa \[X-WA·new\]: 작업 X-WA merged" <<<"$0" && grep -q "^- x-wa-rv \[X-WA·review\]: 검토 보고서가 main에 들어왔다" <<<"$0"' "$o"
check "남겨 둠: 진행 중 디스패치 · 고정 · 최근 활동 · 확인 필요: merged인데 변경/머지 안 된 커밋 · 주인 없음(main에 있음)" bash -c 'grep -q "^- x-wc.*진행 중인 디스패치" <<<"$0" && grep -q "^- x-wd.*사용자가 고정함" <<<"$0" && grep -q "^- x-wf.*최근 활동" <<<"$0" && grep -q "^- x-wb.*커밋하지 않은 변경 1개" <<<"$0" && grep -q "^- x-wm.*merged인데 이 워크트리에 기준에 없는 커밋 1개" <<<"$0" && grep -q "^- scratch-e: 어느 작업 것인지 모른다 — HEAD가 main에 들어 있어 --orphans" <<<"$0"' "$o"
check "미리 보기는 아무것도 지우지 않는다" bash -c '! grep -q "worktree rm" "$0"' "$W/swp.log"
o=$($WS python3 $T/worktree_sweep.py --apply 2>&1)
check "--apply: '정리'만 지운다(끝난 워커 터미널 해제 → worktree rm --delete-branch), 주인 없는 것은 안 지움" bash -c 'l=$(cat "$1"); grep -q "worker-release --dispatch ctx_wa1" <<<"$l" && grep -q "worktree rm --worktree path:$2/x-wa --delete-branch" <<<"$l" && grep -q "worktree rm --worktree path:$2/x-wa-rv --delete-branch" <<<"$l" && ! grep -q "path:$2/\(x-wb\|x-wc\|x-wd\|x-wf\|x-wm\|scratch-e\) " <<<"$l" && grep -q "정리함 2" <<<"$0" && grep -q "x-wa	X-WA" orchestration/state/sweep.log' "$o" "$W/swp.log" "$SWP"
: > "$W/swp.log"
o=$($WS python3 $T/worktree_sweep.py --apply --orphans 2>&1)
check "--orphans: 주인 없지만 main에 다 들어 있는 것도" bash -c 'grep -q "worktree rm --worktree path:$1/scratch-e" "$0"' "$W/swp.log" "$SWP"
o=$($WS python3 $T/status.py --stall 2>&1)
sedi 's/^  tick_sweep: 4/  tick_sweep: 0/' orchestration/kit.yaml; o2=$($WS python3 $T/status.py --stall 2>&1); sedi 's/^  tick_sweep: 0/  tick_sweep: 4/' orchestration/kit.yaml
check "정지 점검: 워크트리 확인 필요 줄 · 정리 줄은 --tick이 치우는 동안 몇 개 남은 것으로는 내지 않는다(tick_sweep을 끄면 낸다)" bash -c '! grep -q "워크트리 정리 " <<<"$0" && grep -q "워크트리 확인 필요 .*개" <<<"$0" && grep -q "워크트리 정리 .*→ python3 orchestration/tools/worktree_sweep.py --apply" <<<"$1"' "$o" "$o2"
check "launch 자동 정리는 한 시간에 한 번(sweep_due) · cleanup.auto_sweep: false면 안 함" python3 -c "
import sys,json,time; sys.path.insert(0,'$T'); import worktree_sweep as w, kitlib
cfg=kitlib.load_config('.'); assert not w.sweep_due('.',cfg)
cfg['cleanup']={'auto_sweep': False}; assert not w.sweep_due('.',cfg)"
# v0.23.1: 키트가 연결된 워크트리(예: dev 줄기)에 있어도 Orca에는 메인 체크아웃 경로(또는 kit.yaml orca.repo)로 묻는다.
# 예전에는 path:<연결된 워크트리>로 물어 repo_not_found(현장). 상태(sweep.json·kit.db)는 도구가 도는 워크트리에 쓴다
DEV="$W/swp-dev"; git worktree add -q -b swp-dev "$DEV" HEAD
rm -f orchestration/state/sweep.json; : > "$W/swp.log"
o=$(cd "$DEV" && FAKE_SWP_DEV="$DEV" $WS python3 orchestration/tools/worktree_sweep.py 2>&1); rc=$?
check "worktree_sweep(연결된 워크트리): 메인 체크아웃 경로로 묻는다 · 자기 워크트리는 판정하지 않는다 · 상태는 그 워크트리에" bash -c '
test "$1" = 0 && ! grep -q repo_not_found <<<"$0" && grep -q "^- x-wa \[X-WA" <<<"$0" && ! grep -q "swp-dev" <<<"$0" &&
grep -q -- "worktree list --repo path:$(cd "$3" && pwd -P) " "$2" &&
test -f "$4/orchestration/state/sweep.json" && test -f "$4/orchestration/state/kit.db" && test ! -f orchestration/state/sweep.json' "$o" "$rc" "$W/swp.log" "$PWD" "$DEV"
: > "$W/swp.log"
o=$(cd "$DEV" && KIT_REPO=id:repo_swp $WS python3 orchestration/tools/worktree_sweep.py 2>&1); rc=$?
check "worktree_sweep: kit.yaml orca.repo(KIT_REPO) id:가 있으면 그것으로 묻는다" bash -c 'test "$1" = 0 && grep -q -- "worktree list --repo id:repo_swp " "$2"' "$o" "$rc" "$W/swp.log"
git worktree remove --force "$DEV"; git branch -q -D swp-dev
cp "$W/kit.yaml.pre-swp" orchestration/kit.yaml; unset FAKE_SWP FAKE_SWP_LOG FAKE_SWP_MAIN
# 공개 벤치마크 → 품질: Terminal-Bench 페이지(이스케이프된 리더보드 JSON)에서 카탈로그에 맞는 줄만, 다른 CLI 점수는 빌리지 않는다
python3 - "$W/tb.html" <<'PY'
import json, sys
rows = [("Claude Code", "Opus 5.5", "max", 66.0), ("Codex", "GPT-6.1 Sol", "max", 60.0), ("Codex", "GPT-6 Luna", "max", 15.0),
        ("Antigravity CLI", "Gemini 4 Neon", "xhigh", 61.0), ("Codex", "GPT-6 Astra", "high", 59.0), ("Codex", "GPT-6 Astra", "low", 50.0),
        ("GitHub Copilot", "Copilot Fusion", "max", 71.0)]
items = [{"id": f"r{i}", "rank": i + 1, "metadata": {"date": "2026-11-01", "agent_display": {"url": "u", "label": a},
          "model_display": {"url": "u", "label": m}, "reasoning_effort": e},
          "metrics": {"accuracy": acc, "n_trials": 10, "output_tokens": 1000000, "avg_trial_duration_sec": 600, "accuracy_ci95_half_width": 3}}
         for i, (a, m, e, acc) in enumerate(rows)]
blob = json.dumps({"lb": {"name": "4-1-0", "title": "Terminal-Bench 4.1"}, "entries": items}, separators=(",", ":"))
open(sys.argv[1], "w").write('<html><script>self.__next_f.push([1,"' + blob.replace('"', '\\"') + '"])</script></html>')
PY
o=$($M bench --tb-file "$W/tb.html" 2>&1)
check "bench: 카탈로그에 맞는 줄만 · 옛 판 · 다른 CLI 안 빌림" bash -c 'grep -q "전체 7줄 중 카탈로그에 맞는 6줄" <<<"$0" && grep -Eq "^codex-sol .*GPT-6.1 Sol max 60.0% \(옛 판\)" <<<"$0" && grep -Eq "^agy-claude-opus .*카탈로그 추정" <<<"$0" && grep -Eq "^claude-opus .* 5.0 " <<<"$0" && test -f orchestration/state/bench_scores.yaml' "$o"
o=$($M discover 2>&1)
check "discover: 품질 근거·벤치 출처 표시" bash -c 'grep -q "품질 근거: Terminal-Bench 4.1" <<<"$0" && grep -q "벤치 점수: Terminal-Bench 4.1 .*state/bench_scores.yaml" <<<"$0"' "$o"
check "models.yaml quality는 벤치로 바꾸지 않음" python3 -c "
import sys, yaml, tempfile; sys.path.insert(0,'$T'); import routing
f=tempfile.NamedTemporaryFile('w',suffix='.yaml',delete=False); yaml.safe_dump({'models':{'codex-luna':{'quality':3}}},f); f.close()
cat,_=routing.load('.',policy_path=f.name); r=routing.apply_bench(cat)['models']
assert r['codex-luna']['quality']==3 and r['codex-luna']['quality_src']=='models.yaml', r['codex-luna']
assert r['codex-astra']['quality']==round(5*59/66,1), r['codex-astra']"
printf '<html>nothing</html>' > "$W/tb-bad.html"
check "bench: 꼴이 바뀐 페이지는 실패로 알림" bash -c "! $M bench --tb-file $W/tb-bad.html --dry-run 2>&1 | grep -q '→'"
cat > "$W/fake-aa.py" <<'PY'
import http.server, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.headers.get("x-api-key") == "aa-key"
        out = {"tier": "free", "data": [{"name": "Gemini 4 Neon (Xhigh)", "slug": "gemini-4-neon", "evaluations": {"artificial_analysis_intelligence_index": 55.0},
               "performance_v3": {"mean_output_tokens_per_second": 120.0}}, {"name": "Other Model", "slug": "x", "evaluations": {}}], "pagination": {}} if ok else {"error": "auth"}
        self.send_response(200 if ok else 401); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(json.dumps(out).encode())
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
PY
AP=$(python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
python3 "$W/fake-aa.py" "$AP" & apid=$!; sleep 0.5
o=$(KIT_AA_URL="http://127.0.0.1:$AP/free" AA_API_KEY=aa-key $M bench --tb-file "$W/tb.html" --aa 2>&1)
check "bench --aa: 무료 API(키)로 지능 지수·속도 기록, 카탈로그 밖 모델은 뺌" bash -c 'grep -q "AA 1개" <<<"$0" && grep -q "intelligence: 55" orchestration/state/bench_scores.yaml && grep -q "artificialanalysis.ai" orchestration/state/bench_scores.yaml' "$o"
o=$($M bench --tb-file "$W/tb.html" --aa 2>&1)
check "bench --aa: 키 없으면 건너뜀" has "$o" "AA_API_KEY가 없어"
kill $apid 2>/dev/null; wait $apid 2>/dev/null
rm -f orchestration/state/bench_scores.yaml
# JEV(선택, 기본 꺼짐): 꺼져 있으면 부르지 않는다. 켜면 shadow는 기록만, live는 신뢰도 기준 이상일 때 난이도를 바꾼다.
cat > "$W/fake-jev.py" <<'PY'
import http.server, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); body = json.loads(self.rfile.read(n))
        ok = self.headers.get("Authorization") == "Bearer test-key" and body["questions"]["difficulty"]["type"] == "score"
        out = {"model": "jev-test", "answers": {"difficulty": {"type": "score", "score": 3.6, "confidence": 0.9}}} if ok else {"error": "auth"}
        self.send_response(200 if ok else 401); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps(out).encode()); open(sys.argv[2], "a").write("call\n")
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
PY
JP=$(python3 -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
python3 "$W/fake-jev.py" "$JP" "$W/jev-calls.log" & jpid=$!
sleep 0.5
o=$(TYPESAFE_API_KEY=test-key $M route --json X-DOC 2>/dev/null)
check "JEV 기본 꺼짐: 부르지 않음" bash -c '! test -s "$1" && python3 -c "import json,sys;d=json.loads(sys.argv[1]);sys.exit(0 if d.get(\"jev\") is None else 1)" "$0"' "$o" "$W/jev-calls.log"
cp orchestration/models.yaml "$W/models.yaml.pre-jev"
printf 'jev:\n  enabled: true\n  mode: shadow\n  url: http://127.0.0.1:%s/v1/systemone\n' "$JP" > "$W/jev.yaml"
python3 - "$W/jev.yaml" <<'PY'
import sys, yaml
p = "orchestration/models.yaml"; d = yaml.safe_load(open(p)); d["jev"] = yaml.safe_load(open(sys.argv[1]))["jev"]
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
base=$(python3 -c "import json,sys;print(json.loads(sys.argv[1])['difficulty'])" "$o")
o=$(TYPESAFE_API_KEY=test-key $M route --json X-DOC 2>/dev/null)
check "JEV shadow: 기록만(난이도 그대로)" python3 -c "import json,sys;d=json.loads(sys.argv[1]);j=d['jev'];sys.exit(0 if j['difficulty']==4.6 and not j['applied'] and d['difficulty']==float(sys.argv[2]) else 1)" "$o" "$base"
o=$($M route --json X-DOC 2>/dev/null)
check "JEV 캐시: 키 없이도 같은 판정, 다시 부르지 않음" bash -c 'python3 -c "import json,sys;sys.exit(0 if json.loads(sys.argv[1])[\"jev\"][\"cached\"] else 1)" "$0" && test "$(wc -l < "$1")" -eq 1' "$o" "$W/jev-calls.log"
sedi 's/^  mode: shadow$/  mode: live/' orchestration/models.yaml
o=$($M route --json X-DOC 2>/dev/null)
check "JEV live: 신뢰도 0.9 ≥ 0.6이면 난이도 적용" python3 -c "import json,sys;d=json.loads(sys.argv[1]);sys.exit(0 if d['jev']['applied'] and d['difficulty']==4.6 and d['rule_difficulty']==float(sys.argv[2]) else 1)" "$o" "$base"
rm -f orchestration/state/jev_cache.json
o=$(TYPESAFE_API_KEY=wrong $M route --json X-DOC 2>/dev/null)
check "JEV 실패하면 규칙 분류로" python3 -c "import json,sys;d=json.loads(sys.argv[1]);sys.exit(0 if 'error' in d['jev'] and d['difficulty']==float(sys.argv[2]) else 1)" "$o" "$base"
kill $jpid 2>/dev/null; wait $jpid 2>/dev/null
cp "$W/models.yaml.pre-jev" orchestration/models.yaml

# v0.16.0: (1) 비LLM 사전 충돌 감지·병합 순서 결정(gate.py --plan·다중 병합) (2) 정형 판단 액션(requests.jsonl·task_status --hold/--unhold)
#          (3) 자가 치유 상태 재조정(무응답 고아 감지·내장 주기 점검) (4) 투입 전 명세 반례·모호한 약속·out_of_scope 검증
echo "[11] v0.16 사전 충돌 정렬 · 정형 판단 액션 · 상태 재조정 · 반례 검증"
mkdir -p "$W/v16-bak"
cp orchestration/kit.yaml orchestration/tasks.yaml orchestration/state/dispatch.tsv orchestration/state/issues.md "$W/v16-bak/"
cp orchestration/state/events.jsonl "$W/v16-bak/events.jsonl" 2>/dev/null || true
v16_api_base=$(git rev-parse int/api)

# 11-1) gate.py --plan · 다중 작업 정렬 병합 (겹침 없음 → 같은 파일 깨끗한 3방향 병합 → 후보 간 충돌 작은 쪽 먼저)
git checkout -q int/api
mkdir -p api
printf 'L1\nL2\nL3\nL4\nL5\n' > api/shared.txt
git add api/shared.txt && git commit -qm "[I-API] shared base"
git checkout -q -b req/X-PA int/api && echo ok > api/disjoint.txt && git add api/disjoint.txt && git commit -qm "[X-PA] disjoint"
git checkout -q -b req/X-PB1 int/api && sedi '1s/L1/L1_PB1/' api/shared.txt && git add api/shared.txt && git commit -qm "[X-PB1] top"
git checkout -q -b req/X-PB2 int/api && sedi '5s/L5/L5_PB2/' api/shared.txt && git add api/shared.txt && git commit -qm "[X-PB2] bottom"
git checkout -q -b req/X-PC1 int/api && sedi '3s/L3/L3_PC1/' api/shared.txt && git add api/shared.txt && git commit -qm "[X-PC1] mid1"
git checkout -q -b req/X-PC2 int/api && sedi '3s/L3/L3_PC2/' api/shared.txt && echo a > api/c2a.txt && echo b > api/c2b.txt && git add api/ && git commit -qm "[X-PC2] mid2+2"
git checkout -q main
cat >> orchestration/tasks.yaml <<'YAML'
- {id: X-PA, title: 비겹침 변경, layer: L2, module: api, branch: req/X-PA, base: int/api, deps: [], write_scope: [api/], acceptance: "a", guarantees: ["a"], out_of_scope: ["x"], status: review}
- {id: X-PB1, title: 상단 수정, layer: L2, module: api, branch: req/X-PB1, base: int/api, deps: [], write_scope: [api/], acceptance: "b1", guarantees: ["b1"], out_of_scope: ["x"], status: review}
- {id: X-PB2, title: 하단 수정, layer: L2, module: api, branch: req/X-PB2, base: int/api, deps: [], write_scope: [api/], acceptance: "b2", guarantees: ["b2"], out_of_scope: ["x"], status: review}
- {id: X-PC1, title: 중단 충돌 소, layer: L2, module: api, branch: req/X-PC1, base: int/api, deps: [], write_scope: [api/], acceptance: "c1", guarantees: ["c1"], out_of_scope: ["x"], status: review}
- {id: X-PC2, title: 중단 충돌 대, layer: L2, module: api, branch: req/X-PC2, base: int/api, deps: [], write_scope: [api/], acceptance: "c2", guarantees: ["c2"], out_of_scope: ["x"], status: review}
YAML
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["git_remote"] = ""
d["project"]["build_cmd"] = "true"
d["project"]["test_cmd"] = "true"
d["flow"] = {"auto_review": True, "auto_retry": True, "auto_gate": True, "gate": {"evidence": False}}
d["drive"] = {"auto_launch": False, "reconcile": True, "watch_s": 60}
d["orca"]["work_run"] = "run_v16"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
pj=$(python3 $T/gate.py --plan --json X-PC2 X-PB2 X-PA X-PB1 X-PC1)
check "gate --plan --json: 비겹침 → 깨끗한 3방향 겹침 → 충돌(작은 변경 먼저) 순서" python3 -c '
import json, sys
d = json.loads(sys.argv[1])
assert d["order"] == ["X-PA", "X-PB1", "X-PB2", "X-PC1", "X-PC2"], d["order"]
assert any({o["a"], o["b"]} == {"X-PB1", "X-PB2"} and "api/shared.txt" in o["files"] for o in d["overlaps"]), d["overlaps"]
assert any({c["a"], c["b"]} == {"X-PC1", "X-PC2"} and "api/shared.txt" in c["files"] for c in d["conflicts"]), d["conflicts"]
' "$pj"
pt=$(python3 $T/gate.py --plan X-PC2 X-PB2 X-PA X-PB1 X-PC1 2>&1)
check "gate --plan 텍스트: 추천 순서·자동 병합 가능·충돌 예상 출력" bash -c 'grep -q "추천 순서: X-PA → X-PB1 → X-PB2 → X-PC1 → X-PC2" <<<"$0" && grep -q "같은 파일 수정(자동 병합 가능)" <<<"$0" && grep -q "! 충돌 예상 X-PC1 ↔ X-PC2" <<<"$0"' "$pt"
gm=$(python3 $T/gate.py --no-push X-PB2 X-PA X-PB1 2>&1)
check "gate 다중 실행: X-PA → X-PB1 → X-PB2 순으로 한 번에 병합·merged 전이" bash -c '
grep -q "병합 순서(비겹침·작은 변경 우선): X-PA → X-PB1 → X-PB2" <<<"$0" &&
python3 -c "import yaml; t={x[\"id\"]:x for x in yaml.safe_load(open(\"orchestration/tasks.yaml\"))[\"tasks\"]}; assert all(t[k][\"status\"]==\"merged\" for k in (\"X-PA\",\"X-PB1\",\"X-PB2\"))" &&
git show int/api:api/disjoint.txt | grep -qx ok &&
git show int/api:api/shared.txt | grep -qx L1_PB1 &&
git show int/api:api/shared.txt | grep -qx L5_PB2
' "$gm"

# 7-2) task_status --hold/--unhold · drive 정형 requests.jsonl(status·hold·unhold·issue·extra·gate·검증 거부) · 상태 재조정(_reconcile)
python3 $T/task_status.py X-PC1 --hold "충돌 조정 대기" >/dev/null
check "task_status --hold: 흐름형 항목에 hold 추가" python3 -c "import yaml; t={x['id']:x for x in yaml.safe_load(open('orchestration/tasks.yaml'))['tasks']}; assert t['X-PC1'].get('hold')=='충돌 조정 대기', t['X-PC1']"
python3 $T/task_status.py X-PC1 review --unhold >/dev/null
check "task_status --unhold: 흐름형 항목에서 hold 제거·status 유지" python3 -c "import yaml; t={x['id']:x for x in yaml.safe_load(open('orchestration/tasks.yaml'))['tasks']}; assert not t['X-PC1'].get('hold') and t['X-PC1']['status']=='review', t['X-PC1']"
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-ORP
  title: 무응답 종료 고아 작업
  layer: L2
  module: api
  branch: req/X-PC1
  base: int/api
  deps: []
  write_scope: [api/]
  acceptance: "고아 복구 확인"
  guarantees: ["고아 감지"]
  out_of_scope: ["외부"]
  status: running
YAML
printf 'X-ORP\ttask_orp\tctx_orp1\tx-orp\t2026-11-29 10:00:00\tclaude\tclaude-opus-5-5\thigh\tclaude-opus\t3.0\t\n' >> orchestration/state/dispatch.tsv
printf 'X-PC2\ttask_w2\tctx_rm1\tx-pc2\t2026-11-29 10:05:00\tclaude\tclaude-opus-5-5\thigh\tclaude-opus\t3.0\t\n' >> orchestration/state/dispatch.tsv
cat > "$W/fake-orca-v16.py" <<'PY'
import json, os, sys, time
a = " ".join(sys.argv[1:]); open(os.environ["FAKE_V16_LOG"], "a").write(a + "\n")
def out(o): print(json.dumps(o)); sys.exit(0)
now, h = time.time() * 1000, 3600 * 1000
if a.startswith("account list"):
    w = {"usedPercent": 20, "windowMinutes": 300, "resetsAt": now + 3 * h}
    out({"ok": True, "result": {"rateLimits": {p: {"provider": p, "status": "ok", "session": w, "weekly": w} for p in ("claude", "codex", "grok", "antigravity")}}})
if "worker-list" in a:
    out({"ok": True, "result": {"workers": [
        {"dispatchId": "ctx_orp1", "taskId": "task_orp", "state": "failed", "liveness": "exited", "workspace": "ws::/tmp/x-orp"},
        {"dispatchId": "ctx_rm1", "taskId": "task_w2", "state": "running", "liveness": "alive", "workspace": "ws::/tmp/x-pc2"}]}})
if "task-list" in a:
    out({"ok": True, "result": {"tasks": [{"id": "task_orp", "title": "X-ORP"}, {"id": "task_w2", "title": "X-PC2"}]}})
if "worker-show" in a and "ctx_rm1" in a:
    out({"ok": True, "result": {"waitingOnHuman": True, "observation": {"agentWait": {"evidence": "prompt-text",
         "prompt": 'Bash: rm -rf "$EMPTY/out" · Do you want to proceed?'}}}})
if "worker-show" in a:
    out({"ok": True, "result": {"waitingOnHuman": False}})
if "worker-read" in a:
    out({"ok": True, "result": {"transcript": {"messages": []}, "terminal": {"tail": ["ok"]}}})
if "orchestration deny" in a:
    out({"ok": True, "result": {"denied": True}})
if a.startswith("worktree list"):
    out({"ok": True, "result": {"worktrees": []}})
if "inbox" in a:
    out({"ok": True, "result": {"messages": [
        {"id": "msg_perm_v16", "type": "escalation", "handled": False, "subject": "Worker is waiting on a permission prompt",
         "body": 'rm -rf "$EMPTY/out"', "payload": json.dumps({"dispatchId": "ctx_rm1", "approvalId": "apr_v16"})}]}})
if "worker-start" in a:
    out({"ok": True, "result": {"dispatchId": "ctx_judge_v16"}})
if "orchestration send" in a or "orchestration reply" in a:
    out({"ok": True, "result": {}})
out({"ok": False, "error": {"message": "unhandled: " + a}})
PY
printf '#!/bin/sh\nexec python3 %s "$@"\n' "$W/fake-orca-v16.py" > "$W/fake-orca-v16"; chmod +x "$W/fake-orca-v16"
mkdir -p orchestration/state/drive
cat > orchestration/state/drive.json <<'JSON'
{"seen": ["msg_perm_v16"], "pending": [], "judges": [], "active": null, "n": 0, "done_sent": false, "last_watch": 1}
JSON
cat > orchestration/state/drive/requests.jsonl <<'JSONL'
{"hold": {"task": "X-PC1", "reason": "임시 보류"}}
{"unhold": "X-PC1", "status": {"task": "X-PC1", "value": "review"}}
{"issue": "X-PC1 먼저 병합하고 X-PC2는 기준 동기화하기로 결정"}
{"extra": {"task": "X-PC2", "text": "## 추가 지시\napi/shared.txt 3행 충돌을 정리한다."}}
{"status": {"task": "X-PC2", "value": "invalid_state"}}
{"gate": ["X-PC1"]}
JSONL
: > "$W/v16.log"
do_out=$(ORCA_CLI_COMMAND="$W/fake-orca-v16" FAKE_V16_LOG="$W/v16.log" python3 $T/drive.py --once 2>&1)
check "drive requests.jsonl: hold→unhold→status·issue·extra·gate 원자 반영 + 잘못된 status 거부" bash -c '
python3 -c "import yaml; t={x[\"id\"]:x for x in yaml.safe_load(open(\"orchestration/tasks.yaml\"))[\"tasks\"]}; assert t[\"X-PC1\"][\"status\"]==\"merged\" and not t[\"X-PC1\"].get(\"hold\") and t[\"X-PC2\"][\"status\"]==\"review\"" &&
grep -q "X-PC1 먼저 병합하고 X-PC2는 기준 동기화하기로 결정" orchestration/state/issues.md &&
grep -q "api/shared.txt 3행 충돌을 정리한다" orchestration/specs/X-PC2.extra.md &&
grep -q "판단 세션 status 요청 거부(X-PC2" orchestration/state/drive/judge-1.md &&
! test -f orchestration/state/drive/requests.jsonl
' "$do_out"
check "drive _reconcile: 보고 없이 끝난 고아 워커(ctx_orp1) 감지 + 내장 주기 점검(rm 자동 거절)" bash -c '
grep -q "\[재조정\] X-ORP: 워커 ctx_orp1(new)가 보고 없이 끝남(failed)" <<<"$0" &&
grep -q "상태 재조정(고아 감지) X-ORP: 워커 ctx_orp1(new)가 worker_done 없이 종료(state=failed)" orchestration/state/drive/judge-1.md &&
grep -q "orchestration deny --dispatch ctx_rm1 --prompt apr_v16" "$1"
' "$do_out" "$W/v16.log"

# 7-3) validate_dag · render_spec: out_of_scope 누락 · 모호한 약속 · 판정/차단 반례 누락 경고 및 해소
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-CE
  title: 폴트 차단 판정기
  layer: L2
  module: api
  branch: req/X-CE
  base: int/api
  deps: []
  write_scope: [api/fault/]
  acceptance: "연속 결측 시 폴트로 차단한다"
  guarantees: ["오류를 적절히 처리한다", "연속 3회 결측 시 폴트 상태를 올린다"]
  status: todo
YAML
vo1=$(python3 $T/validate_dag.py 2>&1)
check "validate_dag: out_of_scope 없음 · 모호한 약속('적절히') · 판정 작업 반례 조건 없음 경고" bash -c '
grep -q "X-CE: out_of_scope(범위 밖) 없음" <<<"$0" &&
grep -q "X-CE: 모호한 약속 .오류를 적절히 처리한다." <<<"$0" &&
grep -q "X-CE: 반례(정상 유지·오탐 방지) 조건 없음" <<<"$0"
' "$vo1"
python3 - <<'PY'
import yaml
p = "orchestration/tasks.yaml"; d = yaml.safe_load(open(p))
for t in d["tasks"]:
    if t["id"] == "X-CE":
        t["guarantees"] = ["연속 3회 결측 시 `fault=true`와 오류 코드 503을 반환한다"]
        t["out_of_scope"] = ["하드웨어 전원 물리 차단"]
        t["counterexamples"] = ["결측 2회 이하 정상 신호는 폴트로 올리지 않고 200으로 통과시킨다"]
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
vo2=$(python3 $T/validate_dag.py 2>&1)
check "validate_dag: 구체 수치·out_of_scope·counterexamples를 채우면 X-CE 경고 0" bash -c '! grep -q "X-CE:" <<<"$0"' "$vo2"
python3 $T/render_spec.py --no-extra X-CE >/dev/null
python3 $T/render_spec.py --review X-CE >/dev/null
check "render_spec: 구현·검토 명세에 반례·경계 시험 절과 정상 오탐 안내 렌더링" bash -c '
grep -q "정상 입력에서 오탐하지 않는 반례 시험" orchestration/specs/X-CE.md &&
grep -q "### 반례·경계 시험 (반드시 시험으로 입증)" orchestration/specs/X-CE.md &&
grep -q "결측 2회 이하 정상 신호는 폴트로 올리지 않고 200으로 통과시킨다" orchestration/specs/X-CE.md &&
grep -q ".반례·경계 시험. 항목도 보장 목록과 똑같이 시험 존재와 실행 통과를 확인한다" orchestration/specs/X-CE.review.md &&
grep -q "### 반례·경계 시험 (반드시 시험으로 입증)" orchestration/specs/X-CE.review.md
'

# 7-4) v0.16.1: 사유 없는 hold는 해제하지 않는다 · --ready는 검토 통과 기록이 있는 것만 · 판단 세션 안건 복구·시간 제한 · 추적 중인 drive 런타임 상태 해제
ho=$(python3 - "$T" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import drive, kitlib, routing, task_status
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
tp = kitlib.tasks_path(repo, cfg)
tp.write_text(task_status.set_field(tp.read_text(encoding="utf-8"), "X-PC2", "hold", json.dumps("기준 동기화 대기", ensure_ascii=False)), encoding="utf-8")
rq = routing.state_dir(repo) / "drive" / "requests.jsonl"
rq.write_text('{"hold": {"task": "X-PC2"}}\n{"hold": {"task": "X-PC2", "reason": ""}}\n', encoding="utf-8")
st = {"pending": [], "n": 1}
drive._run_requests(repo, cfg, rq, st, False, print)
t = kitlib.all_tasks(repo, cfg)[1]["X-PC2"]
assert t.get("hold") == "기준 동기화 대기", t
assert sum("hold 요청 거부(X-PC2)" in x for x in st["pending"]) == 2, st["pending"]
rq.write_text('{"unhold": "X-PC2"}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
assert not kitlib.all_tasks(repo, cfg)[1]["X-PC2"].get("hold")
print("HOLD-OK")
PY
)
check "drive requests.jsonl: 사유 없는 hold는 거부하고 기존 보류를 지우지 않는다(해제는 unhold로만)" bash -c 'grep -q "HOLD-OK" <<<"$0" && grep -q "보류 요청 거부(사유 없음)" <<<"$0"' "$ho"

git checkout -q -b req/X-RD int/api && echo rd > api/rd.txt && git add api/rd.txt && git commit -qm "[X-RD] ready" && git checkout -q main
cat >> orchestration/tasks.yaml <<'YAML'
- {id: X-RD, title: 검토 통과 작업, layer: L2, module: api, branch: req/X-RD, base: int/api, deps: [], write_scope: [api/], acceptance: "r", guarantees: ["r"], out_of_scope: ["x"], status: review}
- {id: X-RW, title: 검토 진행 중 작업, layer: L2, module: api, branch: req/X-RD, base: int/api, deps: [], write_scope: [api/], acceptance: "r", guarantees: ["r"], out_of_scope: ["x"], status: review}
- {id: X-RB, title: 검토 차단 작업, layer: L2, module: api, branch: req/X-RD, base: int/api, deps: [], write_scope: [api/], acceptance: "r", guarantees: ["r"], out_of_scope: ["x"], status: review}
- {id: X-RR, title: 통과 뒤 보완 투입 작업, layer: L2, module: api, branch: req/X-RD, base: int/api, deps: [], write_scope: [api/], acceptance: "r", guarantees: ["r"], out_of_scope: ["x"], status: review}
YAML
{
printf 'X-RD-RV\ttask_rd\tctx_rd_rv\tx-rd-rv\t2026-11-29 11:00:00\tcodex\tgpt\thigh\t\t\t\n'
printf 'X-RW-RV\ttask_rw\tctx_rw_rv\tx-rw-rv\t2026-11-29 11:00:00\tcodex\tgpt\thigh\t\t\t\n'
printf 'X-RB-RV\ttask_rb\tctx_rb_rv\tx-rb-rv\t2026-11-29 11:00:00\tcodex\tgpt\thigh\t\t\t\n'
printf 'X-RR-RV\ttask_rr\tctx_rr_rv\tx-rr-rv\t2026-11-29 11:00:00\tcodex\tgpt\thigh\t\t\t\n'
printf 'X-RR retry-r1\ttask_rr2\tctx_rr_r1\tx-rr-r1\t2026-11-29 11:20:00\tclaude\tclaude-opus-5-5\thigh\t\t\t\n'
} >> orchestration/state/dispatch.tsv
cp orchestration/state/route_feedback.tsv "$W/v16-bak/route_feedback.tsv" 2>/dev/null || true
{
printf '2026-11-29 11:10:00\tX-RD\t1.0\t검토 통과\t\n'
printf '2026-11-29 10:00:00\tX-RW\t1.0\t이전 차수 통과(마지막 검토 투입보다 앞)\t\n'
printf '2026-11-29 11:10:00\tX-RB\t0.3\t검토 차단\t계약\n'
printf '2026-11-29 11:10:00\tX-RR\t1.0\t검토 통과\t\n'
} >> orchestration/state/route_feedback.tsv
ro=$(python3 $T/gate.py --ready --no-push 2>&1)
check "gate --ready: 검토 통과 기록이 있는 것만 병합(검토 중·차단·보완 뒤·투입 기록 없음은 이유와 함께 제외, status 그대로)" bash -c '
grep -q "제외 X-RW: 검토 판정 기록 없음" <<<"$0" && grep -q "제외 X-RB: 마지막 검토 판정이 차단" <<<"$0" &&
grep -q "제외 X-RR: 마지막 검토 뒤에 보완 투입이 있다" <<<"$0" && grep -q "제외 X-PC2: 검토 투입 기록 없음" <<<"$0" && ! grep -q "제외 X-RD" <<<"$0" &&
python3 -c "import yaml; t={x[\"id\"]:x for x in yaml.safe_load(open(\"orchestration/tasks.yaml\"))[\"tasks\"]}; assert t[\"X-RD\"][\"status\"]==\"merged\", t[\"X-RD\"]; assert all(t[k][\"status\"]==\"review\" for k in (\"X-RW\",\"X-RB\",\"X-RR\",\"X-PC2\"))" &&
git show int/api:api/rd.txt | grep -qx rd
' "$ro"

cat > "$W/fake-orca-v161.py" <<'PY'
import json, os, sys
a = " ".join(sys.argv[1:]); open(os.environ["FAKE_V16_LOG"], "a").write(a + "\n")
def out(o): print(json.dumps(o)); sys.exit(0)
if "worker-list" in a:
    out({"ok": True, "result": {"workers": json.load(open(os.environ["FAKE_WORKERS"]))}})
if "worker-start" in a and "--terminal" in a and os.environ.get("FAKE_START_PARTIAL"):
    print(json.dumps({"ok": False, "error": {"message": "agent_readiness", "failedStage": "agent_readiness", "dispatchId": "ctx_partial"}})); sys.exit(1)
if "worker-start" in a:
    out({"ok": True, "result": {"dispatchId": os.environ.get("FAKE_NEW_DID", "ctx_jn")}})
if "task-create" in a:
    import uuid
    out({"ok": True, "result": {"id": "task_" + uuid.uuid4().hex[:10]}})
if "worker-stop" in a and os.environ.get("FAKE_STOP_FAIL"):
    out({"ok": False, "error": {"message": "stop_unknown"}})
if "inbox" in a:
    f = os.environ.get("FAKE_INBOX", "")
    out({"ok": True, "result": {"messages": json.load(open(f)) if f and os.path.exists(f) else []}})
if "task-list" in a:
    out({"ok": True, "result": {"tasks": []}})
if a.startswith("worktree list"):
    out({"ok": True, "result": {"worktrees": []}})
out({"ok": True, "result": {}})
PY
printf '#!/bin/sh\nexec python3 %s "$@"\n' "$W/fake-orca-v161.py" > "$W/fake-orca-v161"; chmod +x "$W/fake-orca-v161"
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["drive"] = {"auto_launch": False, "reconcile": False, "watch_s": 0, "commit": False, "judge": {"max_s": 60}}
d["orca"]["master_run"] = "run_master"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
jstate() { python3 - "$@" <<'PY'
import json, sys, time
p = "orchestration/state/drive.json"; d = json.load(open(p))
d.update(json.loads(sys.argv[1]))
if d.get("active_since") == "now":
    d["active_since"] = time.time()
json.dump(d, open(p, "w"), ensure_ascii=False)
PY
}
V161="env ORCA_CLI_COMMAND=$W/fake-orca-v161 FAKE_V16_LOG=$W/v161.log FAKE_WORKERS=$W/v161-workers.json"
jstate '{"active": "ctx_j1", "judges": ["ctx_j1"], "handed": ["안건 A: X-ORP 고아 복구"], "pending": ["안건 B: 뒤에 쌓인 일"], "active_since": "now", "judge_retry": 0, "n": 5}'
echo '[{"dispatchId": "ctx_j1", "state": "failed"}]' > "$W/v161-workers.json"
jo1=$($V161 FAKE_NEW_DID=ctx_j2 python3 $T/drive.py --once 2>&1)
check "drive: 판단 세션이 보고 없이 실패로 끝나면 넘겼던 안건을 되돌려 다음 세션에 다시 넘긴다" bash -c '
grep -q "\[판단 세션 안건 복구\] ctx_j1(보고 없이 종료(failed)): 넘겼던 1건" <<<"$0" && grep -q "\[판단 세션\] 6번(ctx_j2)" <<<"$0" &&
grep -q "안건 A: X-ORP 고아 복구" orchestration/state/drive/judge-6.md && grep -q "안건 B: 뒤에 쌓인 일" orchestration/state/drive/judge-6.md &&
python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"active\"]==\"ctx_j2\" and d[\"judge_tries\"]=={\"안건 A: X-ORP 고아 복구\": 1} and any(\"안건 A\" in x for x in d[\"handed\"]) and d[\"active_since\"] > 0, d"
' "$jo1"
echo '[{"dispatchId": "ctx_j2", "state": "stopped"}]' > "$W/v161-workers.json"
jo2=$($V161 FAKE_NEW_DID=ctx_j3 python3 $T/drive.py --once 2>&1)
check "drive: 두 번 처리되지 못한 안건만 issues.md·마스터로 올리고(무한 재시도 없음), 한 번만 실패한 안건은 다시 넘긴다(횟수는 안건별)" bash -c '
grep -q "\[판단 세션 안건 포기\] ctx_j2.*: 1건" <<<"$0" && grep -q "판단 세션이 두 번 처리하지 못한 안건.*안건 A: X-ORP 고아 복구" orchestration/state/issues.md &&
! grep -q "처리하지 못한 안건.*안건 B" orchestration/state/issues.md && grep -q "drive: 판단 세션이 안건을 두 번 처리하지 못함" "$1" &&
python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert not any(\"안건 A\" in x for x in d[\"pending\"] + d[\"handed\"]) and d[\"active\"]==\"ctx_j3\" and d[\"handed\"]==[\"안건 B: 뒤에 쌓인 일\"] and d[\"judge_tries\"]=={\"안건 B: 뒤에 쌓인 일\": 1}, d"
' "$jo2" "$W/v161.log"
echo '[{"dispatchId": "ctx_j3", "state": "succeeded"}]' > "$W/v161-workers.json"
jstate '{"active": "ctx_j3", "judges": ["ctx_j1", "ctx_j2", "ctx_j3"], "handed": ["안건 S: 정상 종료"], "pending": [], "active_since": "now", "judge_retry": 0}'
jo3=$($V161 FAKE_NEW_DID=ctx_j4 python3 $T/drive.py --once 2>&1)
check "drive: 보고 메일 없이 succeeded로 끝난 판단 세션은 정상 종료로 닫는다(안건을 되돌리지 않음)" bash -c '
grep -q "\[판단 세션 종료 확인\] ctx_j3 (succeeded)" <<<"$0" && ! grep -q "안건 복구" <<<"$0" &&
python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert not any(\"안건 S\" in x for x in d[\"pending\"] + d[\"handed\"]), d"
' "$jo3"
echo '[{"dispatchId": "ctx_j8", "state": "running"}]' > "$W/v161-workers.json"
jstate '{"active": "ctx_j8", "judges": ["ctx_j8"], "handed": ["안건 T: 승인 창에 멈춘 세션의 일"], "pending": [], "active_since": 1000, "judge_retry": 0}'
: > "$W/v161.log"
jo4=$($V161 FAKE_NEW_DID=ctx_j9 python3 $T/drive.py --once 2>&1)
check "drive: 살아 있지만 끝나지 않는 판단 세션은 judge.max_s 뒤 멈추고(worker-stop) 안건을 다시 넘긴다" bash -c '
grep -q "\[판단 세션 시간 초과\] ctx_j8.*세션을 멈추고 진행" <<<"$0" && grep -q "\[판단 세션 안건 복구\] ctx_j8(시간 초과" <<<"$0" &&
grep -q "worker-stop --dispatch ctx_j8" "$1" && grep -l "안건 T: 승인 창에 멈춘 세션의 일" orchestration/state/drive/judge-*.md >/dev/null &&
python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"active\"]==\"ctx_j9\", d"
' "$jo4" "$W/v161.log"
jstate '{"active": "ctx_j9", "handed": ["안건 U"], "pending": [], "active_since": "now", "judge_retry": 0}'
echo '[{"dispatchId": "ctx_j9", "state": "running"}]' > "$W/v161-workers.json"
jo5=$($V161 python3 $T/drive.py --once 2>&1)
check "drive: 시간 제한 안의 판단 세션은 그대로 기다린다" bash -c '! grep -q "시간 초과\|안건 복구" <<<"$0" && python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"active\"]==\"ctx_j9\" and d[\"handed\"]==[\"안건 U\"], d"' "$jo5"
jstate '{"active": "ctx_j9", "handed": ["안건 U"], "pending": ["안건 V"], "active_since": 1000}'
: > "$W/v161.log"
jo5b=$($V161 FAKE_STOP_FAIL=1 FAKE_NEW_DID=ctx_jx python3 $T/drive.py --once 2>&1)
jo5c=$($V161 FAKE_STOP_FAIL=1 FAKE_NEW_DID=ctx_jx python3 $T/drive.py --once 2>&1)
check "drive: 시간 초과한 판단 세션을 멈추지 못하면 풀지 않는다(새 세션·전이 없음) · 마스터 보고는 한 번" bash -c '
grep -q "worker-stop 실패" <<<"$0" && ! grep -q "안건 복구\|\[판단 세션\] " <<<"$0$1" && ! grep -q "worker-start" "$2" &&
test "$(grep -c "send.*시간 초과" "$2")" = 1 &&
python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"active\"]==\"ctx_j9\" and d[\"handed\"]==[\"안건 U\"] and d[\"pending\"]==[\"안건 V\"], d"
' "$jo5b" "$jo5c" "$W/v161.log"
jo5g=$($V161 FAKE_NEW_DID=ctx_jy python3 $T/drive.py --once 2>&1)
check "drive: 못 멈췄던 판단 세션을 다음 바퀴에 멈추면 이벤트와 회복 알림을 남기고 진행한다" bash -c '
grep -q "세션을 멈추고 진행" <<<"$0" && grep -q "send.*직접 닫지 않아도 된다" "$1" && grep -q "\"kind\": \"judge:timeout\".*\"stopped\": true" orchestration/state/events.jsonl &&
python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"active\"]==\"ctx_jy\", d"
' "$jo5g" "$W/v161.log"
jstate '{"active": "ctx_j9", "judges": ["ctx_j9"], "handed": ["안건 F: 실패 보고한 세션의 일"], "pending": [], "active_since": "now", "judge_tries": {}}'
echo '[{"id": "msg_jfail", "type": "worker_done", "subject": "done", "body": "판단: 처리하지 못함", "payload": "{\"dispatchId\": \"ctx_j9\", \"outcome\": \"failed\"}"}]' > v163-inbox.json
jo5d=$($V161 FAKE_INBOX=v163-inbox.json FAKE_NEW_DID=ctx_j12 python3 $T/drive.py --once 2>&1)
check "drive: worker_done이라도 outcome failed면 안건을 되돌려 다시 넘긴다" bash -c '
grep -q "\[판단 세션 실패 보고\] ctx_j9" <<<"$0" && grep -q "\[판단 세션 안건 복구\] ctx_j9(실패 보고)" <<<"$0" &&
python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"active\"]==\"ctx_j12\" and d[\"handed\"]==[\"안건 F: 실패 보고한 세션의 일\"], d"
' "$jo5d"
rm -f v163-inbox.json
# 0.16.1 전 상태(handed 칸 없음)에서 돌던 판단 세션이 실패: 명세 파일에서 안건을 되살린다. 명세가 없으면 알리고 내려놓는다
python3 - <<'PY'
import json, os
os.makedirs("orchestration/state/drive", exist_ok=True)
open("orchestration/state/drive/judge-70.md", "w").write("# 판단 70\n\n## 먼저 볼 것\n1. 가\n2. 나\n3. 다\n\n## 처리할 일\n1. 옛 안건 가\n   둘째 줄\n2. 옛 안건 나\n\n## 규칙\n1. 규칙 줄\n")
json.dump({"seen": [], "pending": [], "judges": ["ctx_old"], "active": "ctx_old", "n": 70, "done_sent": False, "last_watch": 1}, open("orchestration/state/drive.json", "w"))
PY
echo '[{"dispatchId": "ctx_old", "state": "failed"}]' > "$W/v161-workers.json"
jo5e=$($V161 FAKE_NEW_DID=ctx_j71 python3 $T/drive.py --once 2>&1)
python3 - <<'PY'
import json
json.dump({"seen": [], "pending": [], "judges": ["ctx_old2"], "active": "ctx_old2", "n": 80, "done_sent": False, "last_watch": 1}, open("orchestration/state/drive.json", "w"))
PY
echo '[{"dispatchId": "ctx_old2", "state": "failed"}]' > "$W/v161-workers.json"
: > "$W/v161.log"
jo5f=$($V161 FAKE_NEW_DID=ctx_j81 python3 $T/drive.py --once 2>&1)
check "drive: handed 칸이 없던 예전 상태의 판단 세션이 실패하면 명세에서 안건을 되살리고, 못 되살리면 issues.md·마스터로 알린다" bash -c '
grep -q "\[판단 세션 안건 복구\] ctx_old(.*): 넘겼던 2건" <<<"$0" && grep -q "옛 안건 가" orchestration/state/drive/judge-71.md && grep -q "둘째 줄" orchestration/state/drive/judge-71.md && grep -q "옛 안건 나" orchestration/state/drive/judge-71.md &&
grep -q "판단 세션\] 71번(ctx_j71)에 2건" <<<"$0" &&
grep -q "\[판단 세션 안건 복구 불가\] ctx_old2" <<<"$1" && grep -q "ctx_old2.*넘긴 안건 기록이 없다.*judge-80.md" orchestration/state/issues.md &&
grep -q "send.*되살리지 못함" "$2"
' "$jo5e" "$jo5f" "$W/v161.log"

# 예전 판이 커밋해 둔 drive 런타임 상태: 추적만 풀고(파일은 그대로) 다른 스테이징은 건드리지 않으며, 그 뒤 drive 커밋에 다시 담기지 않는다
git add -f orchestration/state/drive.json orchestration/state/drive >/dev/null 2>&1 && git commit -qm "[L0] (old kit) tracked drive state" -- orchestration/state/drive.json orchestration/state/drive
echo probe > v161-user-staged.txt && git add v161-user-staged.txt
jstate '{"active": null, "handed": [], "pending": [], "active_since": 0}'
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["drive"]["commit"] = True
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
echo '[]' > "$W/v161-workers.json"
jo6=$($V161 FAKE_NEW_DID=ctx_j10 python3 $T/drive.py --once 2>&1)
jstate '{"n": 99}'
echo "- 추적 해제 뒤 변경" >> orchestration/state/issues.md
jo7=$($V161 FAKE_NEW_DID=ctx_j11 python3 $T/drive.py --once 2>&1)
check "drive: 추적 중이던 state/drive*를 한 번 추적 해제(파일 유지·사용자 스테이징 보존)하고 이후 커밋에 다시 담지 않는다" bash -c '
grep -q "런타임 상태(state/drive.json·state/drive/) 추적 해제 커밋" <<<"$0" && ! grep -q "추적 해제 커밋" <<<"$1" &&
test -z "$(git ls-files -- orchestration/state/drive.json orchestration/state/drive)" && test -f orchestration/state/drive.json &&
git log --format=%s -8 | grep -q "^\[L0\] drive: 런타임 상태(state/drive\*) 추적 해제" &&
git diff --cached --name-only | grep -qx v161-user-staged.txt &&
! git log -6 --name-only --format= | grep -q "v161-user-staged.txt" &&
git log -1 --format=%s | grep -q "^\[L0\] drive: 상태 갱신" && ! git show --name-only --format= HEAD | grep -q "orchestration/state/drive" &&
python3 -c "import json; assert json.load(open(\"orchestration/state/drive.json\"))[\"n\"] >= 99"
' "$jo6" "$jo7"
git reset -q -- v161-user-staged.txt; rm -f v161-user-staged.txt

# 7-5) v0.16.2: 이중 검토 나머지 지적 — 요청 검증 · 다중 검토 투입 · 고아 감지 · 옛 메일 재생 · 다중 관문 종료 코드 · 범위 glob · 계열 판정 · 블록 스칼라
uo=$(python3 - "$T" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import drive, gate, kitlib, routing, status, task_status, validate_dag, yaml
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
tp = kitlib.tasks_path(repo, cfg)
tasks = lambda: kitlib.all_tasks(repo, cfg)[1]
rq = routing.state_dir(repo) / "drive" / "requests.jsonl"

# (1) 범위 glob: *는 한 마디 안, **는 마디를 넘고, 평범한 경로는 경계가 맞아야 한다
for pat, f, want in [("src/**/*.py", "src/main.py", 1), ("src/**/*.py", "src/a/b/x.py", 1), ("src/*.py", "src/a/private.py", 0),
                     ("src/*.py", "src/a.py/secret.env", 0), ("src/*.py", "src/a.py", 1), ("api/", "api/x/y.txt", 1), ("api", "apix/y", 0),
                     ("docs/06_evidence/T-1/", "docs/06_evidence/T-10/r.md", 0), ("api/*", "api/x/y", 0), ("api/**", "api/x/y", 1)]:
    assert bool(gate.in_scope(f, [pat])) == bool(want), (pat, f)
print("GLOB-OK")

# (2) 블록 스칼라 hold 해제·교체가 본문을 남기지 않는다 · 따옴표 안 \" 와 # 뒤 찌꺼기 없음
blk = 'tasks:\n  - id: T-5\n    hold: |\n      multi\n\n      line\n    status: todo\n  - id: T-6\n    hold: "a \\"q\\" # r"   # note\n    status: todo\n'
assert yaml.safe_load(task_status.unset_field(blk, "T-5", "hold"))["tasks"][0] == {"id": "T-5", "status": "todo"}
d5 = yaml.safe_load(task_status.set_field(blk, "T-5", "hold", '"x"'))["tasks"][0]
assert d5 == {"id": "T-5", "hold": "x", "status": "todo"}, d5
assert '    hold: "second"   # note' in task_status.set_field(blk, "T-6", "hold", '"second"')
print("BLOCK-OK")

# (3) '비정상'은 정상 입력 반례 조건으로 치지 않는다
vt = "tasks:\n- {id: V-1, title: 폴트 차단, layer: L2, module: api, branch: req/V-1, base: int/api, deps: [], acceptance: a, guarantees: ['비정상 입력을 거부한다'], out_of_scope: [x], status: todo}\n"
assert any("V-1: 반례" in w for w in validate_dag.validate(vt, cfg)["warnings"])
assert not any("V-1: 반례" in w for w in validate_dag.validate(vt.replace("'비정상 입력을 거부한다'", "'비정상 입력을 거부한다', '정상 입력은 그대로 통과시킨다'"), cfg)["warnings"])
print("GUARD-OK")

# (4) 일괄 투입 실패 원인은 그 작업 구간의 마지막 줄
lo = "\n[T-1]\n  보류: 한도\n\n[T-2]\n  기준 브랜치 없음\n"
assert drive._launch_reason(lo, "T-1", ["T-1", "T-2"]) == "보류: 한도" and drive._launch_reason(lo, "T-2", ["T-1", "T-2"]) == "기준 브랜치 없음"
assert drive._launch_reason("그냥 실패", "T-1", ["T-1"]) == "그냥 실패"
assert drive._launch_reason("\n[T-1]\n  worker-start 실패", "T-2", ["T-1", "T-2"]) is None   # launch가 T-2까지 가지 못했다 → T-1의 오류를 붙이지 않는다
print("REASON-OK")

# (5) 계열 판정: 복수 계열 교집합 · 워커 실패 fail(계열 없음)이 끼어도 같은 계열 연속 차단을 잡는다
fb = routing.state_dir(repo) / "route_feedback.tsv"
with open(fb, "a", encoding="utf-8") as f:
    f.write("2026-11-29 12:00:00\tX-RW\t0.3\t검토 차단\t계약, 영역분리\n")
    f.write("2026-11-29 12:10:00\tX-RW\t0.0\tadvance: X-RW retry-r1 실패/거절\t\n")
    f.write("2026-11-29 12:20:00\tX-RW\t0.3\t검토 차단\t계약\n")
fl = [x for x in status.scope_flags(repo, cfg, tasks()) if x[0] == "X-RW"]
assert fl and fl[0][1] == "범위 결정 필요" and fl[0][3] == "계약" and fl[0][2] == 2, fl   # 연속 수는 검토 차단만 센다(워커 실패 제외)
print("SCOPE-OK")

# (6) 정형 요청 검증: gate에 옵션·없는 ID, status merged(통합 대상), quota_switch 옵션은 실행하지 않고 거부
calls = []
real_run = drive.run
drive.run = lambda args, cwd: (calls.append([str(x) for x in args]) or (0, "ok"))
st = {"pending": [], "n": 1}
rq.write_text('{"gate": ["--force", "X-PC2"]}\n{"status": {"task": "X-PC2", "value": "merged"}}\n{"quota_switch": ["--repo", "/tmp/x"]}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
assert not calls, calls
assert tasks()["X-PC2"]["status"] == "review"
assert any("gate 요청 거부" in x for x in st["pending"]) and any("X-PC2 → merged" in x for x in st["pending"]) and any("quota_switch 요청 거부" in x for x in st["pending"]), st["pending"]
print("VALID-OK")

# (7) 여러 ID 검토 투입: 투입된 작업마다 status review (실패로 끝나도 dispatch 줄이 생긴 작업은 반영)
for x in ("X-RW", "X-RB"):
    tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), x, "running"), encoding="utf-8")
st = {"pending": [], "n": 1}
rq.write_text('{"launch": ["--review", "X-RW", "X-RB"]}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
assert calls and calls[-1][-3:] == ["--review", "X-RW", "X-RB"], calls
assert tasks()["X-RW"]["status"] == "review" and tasks()["X-RB"]["status"] == "review", (tasks()["X-RW"], tasks()["X-RB"])
for x in ("X-RW", "X-RB"):
    tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), x, "running"), encoding="utf-8")
def half(args, cwd):
    with open(routing.state_dir(repo) / "dispatch.tsv", "a", encoding="utf-8") as f:
        f.write("X-RW-RV-r2\ttask_rw2\tctx_rw_rv2\tx-rw-rv2\t2026-11-29 13:00:00\tcodex\tgpt\thigh\t\t\t\n")
    return 1, "[X-RB]\n  worker-start 실패"
drive.run = half
rq.write_text('{"launch": ["--review", "X-RW", "X-RB"]}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
assert tasks()["X-RW"]["status"] == "review" and tasks()["X-RB"]["status"] == "running"
drive.run = real_run
print("MULTI-OK")

# (8) 고아 감지: 승인 창 escalation이 있었어도 · 예전 시도가 아직 살아 있어도, 최신 시도가 보고 없이 죽었으면 잡는다
cfg2 = json.loads(json.dumps(cfg)); cfg2["drive"] = {"reconcile": True, "watch_s": 0}
drive.orca = lambda args, timeout=60: {"ok": True, "result": {"messages": []}}
workers = [{"dispatchId": "ctx_orp1", "state": "failed"}]
status.all_workers = lambda run_id, pages=20: (workers, None)
perm = [{"id": "m1", "type": "escalation", "subject": "Worker is waiting on a permission prompt", "body": "rm x", "payload": json.dumps({"dispatchId": "ctx_orp1"})}]
items, _ = drive._reconcile(repo, cfg2, "run_v16", perm, {"seen": []}, set(), False, print)
assert any("X-ORP: 워커 ctx_orp1" in x for x in items), items
err = [{"id": "m2", "type": "escalation", "subject": "Worker stopped on an error", "body": "x", "payload": json.dumps({"dispatchId": "ctx_orp1"})}]
items, _ = drive._reconcile(repo, cfg2, "run_v16", err, {"seen": []}, set(), False, print)
assert not items, items
with open(routing.state_dir(repo) / "dispatch.tsv", "a", encoding="utf-8") as f:
    f.write("X-ORP retry-r1\ttask_orp2\tctx_orp2\tx-orp-r1\t2026-11-29 14:00:00\tclaude\tclaude-opus-5-5\thigh\tclaude-opus\t3.0\t\n")
workers[:] = [{"dispatchId": "ctx_orp1", "state": "running"}, {"dispatchId": "ctx_orp2", "state": "failed"}]
items, _ = drive._reconcile(repo, cfg2, "run_v16", [], {"seen": []}, set(), False, print)
assert any("X-ORP: 워커 ctx_orp2(retry)" in x for x in items), items
workers[:] = [{"dispatchId": "ctx_orp1", "state": "failed"}, {"dispatchId": "ctx_orp2", "state": "running"}]
items, _ = drive._reconcile(repo, cfg2, "run_v16", [], {"seen": []}, set(), False, print)
assert not items, items
print("ORPHAN-OK")
PY
)
check "v0.16.2 단위: 범위 glob · 블록 스칼라 · 비정상≠정상 · 일괄 투입 원인 · 계열 교집합(실패 기록 건너뜀)" bash -c 'for k in GLOB-OK BLOCK-OK GUARD-OK REASON-OK SCOPE-OK; do grep -q "$k" <<<"$0" || exit 1; done' "$uo"
check "drive requests.jsonl: gate 옵션·status merged·quota_switch 옵션 거부 · 여러 ID 검토 투입은 투입된 작업마다 status" bash -c 'grep -q VALID-OK <<<"$0" && grep -q MULTI-OK <<<"$0"' "$uo"
check "drive _reconcile: 승인 창 escalation 뒤·살아 있는 예전 시도가 있어도 최신 시도의 무응답 종료를 잡는다(오류 중단 메일·살아 있는 최신 시도는 제외)" bash -c 'grep -q ORPHAN-OK <<<"$0"' "$uo"
go=$(python3 $T/gate.py --no-push X-NOPE1 X-NOPE2 2>&1); grc=$?
check "gate 다중 실행: 처리하지 못한 지정 ID가 있으면 종료 코드 2 · 제외 이유 출력" bash -c 'test "$1" = 2 && grep -q "제외 X-NOPE1: tasks.yaml에 없음" <<<"$0"' "$go" "$grc"
ro2=$(python3 -c "
import sys; sys.path.insert(0,'$T'); import routing, kitlib
cfg=kitlib.load_config('.'); _,tasks=kitlib.all_tasks('.',cfg)
open('orchestration/state/dispatch.tsv','a').write('X-RD retry-r1\ttask_rd1\tctx_rd_ok\tx-rd\t2026-11-29 10:30:00\tcodex\tgpt-6.2-sol\thigh\tcodex-sol\t3.0\t\n')
d=routing.route('.',cfg,'X-RD',tasks,'retry',quota={})
assert not any('앞선 시도 실패' in r for r in d['reasons']), d
print('ROUTE-OK')" 2>&1)
check "routing: 결과가 있는(병합된) 직전 보완 시도는 실패로 어림하지 않는다" bash -c 'grep -q ROUTE-OK <<<"$0"' "$ro2"
# 0.16 전 상태 파일(last_watch 칸 없음)로 처음 돌 때: 그 전에 온 status 메일은 안건으로 재생하지 않고, 그 뒤에 온 것은 넘긴다
python3 - <<'PY'
import json, time
json.dump({"seen": ["old_seen"], "pending": [], "judges": [], "active": None, "n": 40, "done_sent": False}, open("orchestration/state/drive.json", "w"))
json.dump([{"id": "msg_old_status", "type": "status", "from": "run:m", "subject": "옛 지시: unhold X-PC2", "body": "이미 처리한 지시", "createdAt": (time.time() - 7200) * 1000, "handled": True}],
          open("v161-inbox.json", "w"))
PY
jo8=$($V161 FAKE_INBOX=v161-inbox.json FAKE_NEW_DID=ctx_j20 python3 $T/drive.py --once 2>&1)
python3 - <<'PY'
import json, time
m = json.load(open("v161-inbox.json"))
m.append({"id": "msg_new_status", "type": "status", "from": "run:m", "subject": "새 지시: X-PC2 범위 결정", "body": "축소로 간다", "createdAt": (time.time() + 2) * 1000})
json.dump(m, open("v161-inbox.json", "w"))
PY
jo9=$($V161 FAKE_INBOX=v161-inbox.json FAKE_NEW_DID=ctx_j21 python3 $T/drive.py --once 2>&1)
check "drive: 0.16 전 상태에서 올라온 뒤 옛 status 메일은 재생하지 않고 새 메일만 판단 안건으로" bash -c '
! grep -q "판단 세션\] 41번" <<<"$0" && grep -q "\[판단 세션\] 41번(ctx_j21)에 1건" <<<"$1" &&
grep -q "msg_new_status" orchestration/state/drive/judge-41.md && ! grep -q "msg_old_status" orchestration/state/drive/judge-41.md
' "$jo8" "$jo9"
rm -f v161-inbox.json
co=$(python3 - "$KITSRC" "$W" <<'PY'
import os, subprocess, sys
sys.path.insert(0, os.path.join(sys.argv[1], "benchmarks/ab_prove"))
import compare_ab
r = os.path.join(sys.argv[2], "cmp-repo"); os.makedirs(r)
def g(*a, t=None):
    env = dict(os.environ, **({"GIT_AUTHOR_DATE": f"{t} +0000", "GIT_COMMITTER_DATE": f"{t} +0000"} if t else {}))
    subprocess.run(["git", "-C", r, *a], check=True, capture_output=True, env=env)
g("init", "-q", "-b", "int/app")
for t, msg in ((1000000100, "[T-01] impl"), (1000000150, "[T-01] fix"), (1000000200, "[T-02] impl"), (1000000300, "Merge branch 'req/T-01'"), (1000000310, "[I-APP] req/T-01 병합 관문 기록"), (1000000320, "[L0] drive: 상태 갱신")):
    g("commit", "-q", "--allow-empty", "-m", msg, t=t)
c = dict((x[0], x[1]) for x in compare_ab._git_task_commits(__import__("pathlib").Path(r), "int/app"))
assert c == {"T-01": 1000000310.0, "T-02": 1000000200.0}, c
print("CMP-OK")
PY
)
check "benchmarks compare_ab: 작업 완료 시각은 그 작업의 마지막 커밋(병합·관문 기록 포함)" bash -c 'grep -q CMP-OK <<<"$0"' "$co"

# 7-6) v0.16.3: 두 번째 이중 검토 지적 — models route · 관문 대상 판정 · 같은 초 검토 · YAML 수정 · launch 인자 · 재조정 · 출력 순서 · glob 문자 클래스
mo=$($V161 python3 $T/models.py route X-RD 2>&1); mrc=$?
check "models.py route: 작업 Run이 설정된 프로젝트에서 돈다(진행 중 워커 조회 포함)" bash -c 'test "$1" = 0 && ! grep -q "NameError\|Traceback" <<<"$0" && grep -q "worker-list" "$2"' "$mo" "$mrc" "$W/v161.log"
cat >> orchestration/tasks.yaml <<'YAML'
- {id: X-L0, title: 공통 작업(관문 대상 아님), layer: L0, module: common, branch: int/common, base: main, deps: [], write_scope: [docs/], acceptance: "r", guarantees: ["r"], out_of_scope: ["x"], status: running}
- {id: X-MM, title: 상태와 최신 시도가 어긋난 작업, layer: L2, module: api, branch: req/X-RD, base: int/api, deps: [], write_scope: [api/], acceptance: "r", guarantees: ["r"], out_of_scope: ["x"], status: running}
YAML
vo=$(python3 - "$T" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import drive, gate, kitlib, routing, status, task_status, yaml
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
tp = kitlib.tasks_path(repo, cfg)
tasks = lambda: kitlib.all_tasks(repo, cfg)[1]
rq = routing.state_dir(repo) / "drive" / "requests.jsonl"
rq.parent.mkdir(parents=True, exist_ok=True)
dsp = routing.state_dir(repo) / "dispatch.tsv"
def row(title, did, ts="2026-11-30 10:00:00"):
    with open(dsp, "a", encoding="utf-8") as f:
        f.write(f"{title}\ttask_{did}\t{did}\tn-{did}\t{ts}\tcodex\tgpt\thigh\t\t\t\n")

# (1) 관문 대상이 아닌 작업(L0 공통)은 status merged 요청으로 닫는다 · 관문 대상은 여전히 거부 · gate.py와 같은 판정
assert not kitlib.is_gate_target(tasks()["X-L0"], cfg) and kitlib.is_gate_target(tasks()["X-RB"], cfg)
st = {"pending": [], "n": 1}
rq.write_text('{"status": {"task": "X-L0", "value": "merged"}}\n{"status": {"task": "X-RB", "value": "merged"}}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
assert tasks()["X-L0"]["status"] == "merged" and tasks()["X-RB"]["status"] != "merged", st
assert len(st["pending"]) == 1 and "X-RB → merged" in st["pending"][0], st
print("TARGET-OK")

# (2) 검토 통과 판정: 같은 초에 적힌 검토 → 보완은 줄 순서로 가린다 · 검토 투입과 같은 초의 판정은 이전 차수 것
fbp = routing.state_dir(repo) / "route_feedback.tsv"
row("X-MM-RV", "ctx_mm_rv1"); row("X-MM retry-r1", "ctx_mm_r1")
with open(fbp, "a", encoding="utf-8") as f:
    f.write("2026-11-30 10:00:00\tX-MM\t1.0\t검토 통과\t\n")
assert gate.review_passed(repo, cfg, tasks(), "X-MM") == (False, "마지막 검토 뒤에 보완 투입이 있다(다시 검토 전)")
row("X-MM-RV-r1", "ctx_mm_rv2")
ok, why = gate.review_passed(repo, cfg, tasks(), "X-MM")
assert not ok and "판정 기록 없음" in why, why
with open(fbp, "a", encoding="utf-8") as f:
    f.write("2026-11-30 10:05:00\tX-MM\t1.0\t검토 통과\t\n")
assert gate.review_passed(repo, cfg, tasks(), "X-MM") == (True, "")
print("SAMESEC-OK")

# (3) YAML 수정: 지시자 붙은 블록 스칼라 · 값 안의 'hold: …' 글자 · 블록 본문 안의 같은 이름 줄
T = lambda txt: yaml.safe_load(txt)["tasks"]
a = 'tasks:\n  - {id: T-1, title: "notice, hold: x, y", hold: "real", status: todo}\n  - {id: T-2, title: b}\n'
assert T(task_status.set_field(a, "T-1", "hold", '"new"'))[0] == {"id": "T-1", "title": "notice, hold: x, y", "hold": "new", "status": "todo"}
assert T(task_status.unset_field(a, "T-1", "hold"))[0] == {"id": "T-1", "title": "notice, hold: x, y", "status": "todo"}
assert T(task_status.unset_field(task_status.set_field(a, "T-2", "hold", '"h"'), "T-2", "hold"))[1] == {"id": "T-2", "title": "b"}
b = 'tasks:\n  - id: T-1\n    acceptance: |\n      hold: fake\n    hold: |2-\n        body1\n\n        body2\n    status: todo\n  - id: T-2\n    hold: >2+\n      zz\n'
assert T(task_status.set_field(b, "T-1", "hold", '"new"'))[0] == {"id": "T-1", "acceptance": "hold: fake\n", "hold": "new", "status": "todo"}
assert T(task_status.unset_field(b, "T-1", "hold"))[0] == {"id": "T-1", "acceptance": "hold: fake\n", "status": "todo"}
assert T(task_status.set_field(b, "T-2", "hold", '"q"'))[1] == {"id": "T-2", "hold": "q"}
try:
    task_status.checked("tasks:\n  - id: T-1\n    hold: \"x\"\n        left: over: here\n"); raise AssertionError("깨진 YAML을 통과시켰다")
except SystemExit:
    pass
print("YAML-OK")

# (4) launch 요청: ID 뒤에 옵션이 와도 · 없는 ID가 섞여 실패해도, 실제 투입된 작업의 status를 맞춘다
calls = []
real_run = drive.run
def fake_ok(args, cwd, merge=False):
    calls.append([str(x) for x in args]); return 0, "ok"
drive.run = fake_ok
for x in ("X-RW", "X-RB"):
    tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), x, "running"), encoding="utf-8")
st = {"pending": [], "n": 1}
rq.write_text('{"launch": ["--review", "X-RW", "X-RB", "--agent", "codex"]}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
assert tasks()["X-RW"]["status"] == "review" and tasks()["X-RB"]["status"] == "review", (tasks()["X-RW"], tasks()["X-RB"])
tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), "X-RW", "running"), encoding="utf-8")
def half(args, cwd, merge=False):
    row("X-RW-RV-r9", "ctx_rw_rv9"); return 1, "  알 수 없는 작업 MISSING"
drive.run = half
rq.write_text('{"launch": ["--review", "X-RW", "MISSING"]}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
assert tasks()["X-RW"]["status"] == "review", tasks()["X-RW"]
drive.run = real_run
print("ARGS-OK")

# (5) 재조정: status가 최신 시도와 어긋나면 최신 시도에 맞추고, 그 시도가 보고 없이 죽었으면 고아로 올린다(처리 끝난 시도는 건드리지 않는다)
tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), "X-MM", "running"), encoding="utf-8")
cfg2 = json.loads(json.dumps(cfg)); cfg2["drive"] = {"reconcile": True, "watch_s": 0}
real_orca, real_aw = drive.orca, status.all_workers
drive.orca = lambda args, timeout=60: {"ok": True, "result": {"messages": []}}
workers = [{"dispatchId": "ctx_mm_rv2", "state": "failed"}]
status.all_workers = lambda run_id, pages=20: (workers, None)
items, _ = drive._reconcile(repo, cfg2, "run_v16", [], {"seen": []}, set(), False, print)
assert tasks()["X-MM"]["status"] == "review", tasks()["X-MM"]
assert any("X-MM: 워커 ctx_mm_rv2(review)" in x for x in items), items
tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), "X-MM", "running"), encoding="utf-8")
kitlib.log_event(repo, "advance:review", "X-MM", did="ctx_mm_rv2")
items, _ = drive._reconcile(repo, cfg2, "run_v16", [], {"seen": []}, set(), False, print)
assert tasks()["X-MM"]["status"] == "running" and not any("X-MM" in x for x in items), (tasks()["X-MM"], items)
drive.orca, status.all_workers = real_orca, real_aw
print("MISMATCH-OK")

# (6) 일괄 투입 실패 원인: 머리 줄(stdout)과 사유(stderr)가 실제로 따로 나와도 작업별로 맞게 붙는다
code = "import sys\nfor t, w in (('T-1', '보류: 한도'), ('T-2', '기준 브랜치 없음')):\n    print(); print(f'[{t}]'); print('  ' + w, file=sys.stderr)\nsys.exit(1)\n"
rc, o = drive.run([sys.executable, "-c", code], repo, merge=True)
assert rc == 1 and drive._launch_reason(o, "T-1", ["T-1", "T-2"]) == "보류: 한도" and drive._launch_reason(o, "T-2", ["T-1", "T-2"]) == "기준 브랜치 없음", o
print("STREAM-OK")

# (7) glob 문자 클래스: `/`를 넘지 않는다 · `[]]`·`[!]]`·닫히지 않은 `[` · `^`는 글자
for pat, f, want in [("src/foo[!x]bar.py", "src/foo/bar.py", 0), ("src/foo[!x]bar.py", "src/fooybar.py", 1), ("src/[]].py", "src/].py", 1),
                     ("src/[!]]x", "src/]x", 0), ("src/[!]]x", "src/bx", 1), ("src/[^a].py", "src/^.py", 1), ("src/[^a].py", "src/b.py", 0),
                     ("a/[a-c]x", "a/bx", 1), ("a/[a-c]x", "a//x", 0), ("a[b/*", "a[b/c", 1)]:
    assert bool(gate.in_scope(f, [pat])) == bool(want), (pat, f)
print("CLASS-OK")
PY
)
check "v0.16.3 단위: 관문 대상 아닌 작업의 merged 요청 · 같은 초 검토/보완 순서 · YAML 수정(블록 지시자·값 안의 키 글자·저장 전 확인)" bash -c 'for k in TARGET-OK SAMESEC-OK YAML-OK; do grep -q "$k" <<<"$0" || exit 1; done' "$vo"
check "v0.16.3 단위: launch 요청 인자(뒤 옵션·없는 ID) · status↔최신 시도 재조정 · 투입 출력 순서 · glob 문자 클래스" bash -c 'for k in ARGS-OK MISMATCH-OK STREAM-OK CLASS-OK; do grep -q "$k" <<<"$0" || exit 1; done' "$vo"
go3=$(python3 $T/gate.py --no-push X-L0 2>&1); grc3=$?
check "gate: 관문 대상이 아닌 작업은 받지 않는다(drive의 merged 거부와 같은 판정)" bash -c 'test "$1" = 2 && grep -q "통합 브랜치 병합 작업이 아니다" <<<"$0"' "$go3" "$grc3"
# 0.16 전 상태로 처음 돌 때: 처리 표시가 된 옛 메일은 넘기지 않지만, 아직 처리 표시가 없는(handled false) 옛 답장은 안건으로 올린다
python3 - <<'PY'
import json, time
json.dump({"seen": [], "pending": [], "judges": [], "active": None, "n": 90, "done_sent": False}, open("orchestration/state/drive.json", "w"))
old = (time.time() - 60) * 1000
json.dump([{"id": "msg_old_done", "type": "status", "from": "run:m", "subject": "옛 지시", "body": "처리함", "createdAt": old, "handled": True},
           {"id": "msg_old_open", "type": "reply", "from": "run:m", "subject": "답: X-PC2 보류 해제", "body": "풀어라", "createdAt": old, "handled": False}],
          open("v163-inbox.json", "w"))
PY
echo '[]' > "$W/v161-workers.json"
jo10=$($V161 FAKE_INBOX=v163-inbox.json FAKE_NEW_DID=ctx_j91 python3 $T/drive.py --once 2>&1)
check "drive: 0.16 전 상태에서 올라올 때 처리 표시 없는 옛 답장은 버리지 않고 판단 안건으로 올린다" bash -c '
grep -q "\[판단 세션\] 91번(ctx_j91)에 1건" <<<"$0" && grep -q "msg_old_open" orchestration/state/drive/judge-91.md && ! grep -q "msg_old_done" orchestration/state/drive/judge-91.md' "$jo10"
rm -f v163-inbox.json
# v0.23.1: drive를 처음 돌리는 프로젝트(상태 없음) — 시작점을 지금으로 잡아 그 전 메일(질문·status·worker_done)을 첫 판단 안건으로 올리지 않는다.
# 메일은 Orca `inbox --full`의 실제 꼴(created_at ISO 문자열 · read 0/1 · handled 없음)로 만든다(예전 시험은 createdAt 숫자·handled만 썼다)
cp orchestration/state/drive.json "$W/drive.json.pre-seed"; rm -f orchestration/state/drive.json
python3 - <<'PY'
import json, time
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
old = iso(time.time() - 7200)
json.dump([{"id": "msg_seed_q", "type": "question", "from_handle": "term_w", "subject": "옛 질문", "body": "예전 워커의 질문", "created_at": old, "read": 0, "payload": json.dumps({"dispatchId": "ctx_gone"})},
           {"id": "msg_seed_s", "type": "status", "from_handle": "run:m", "subject": "옛 지시", "body": "이미 처리함", "created_at": old, "read": 1, "payload": None},
           {"id": "msg_seed_wd", "type": "worker_done", "from_handle": "term_w", "subject": "done", "body": "결과: 통과", "created_at": old, "read": 1, "payload": json.dumps({"dispatchId": "ctx_seed_gone"})},
           {"id": "msg_seed_wd2", "type": "worker_done", "from_handle": "term_w", "subject": "done", "body": "결과: 통과", "created_at": iso(time.time() - 2 * 86400), "read": 1, "payload": json.dumps({"dispatchId": "ctx_seed_2d"})}],
          open("seed-inbox.json", "w"))
PY
echo '[]' > "$W/v161-workers.json"
jd0=$($V161 FAKE_INBOX=seed-inbox.json python3 $T/drive.py --dry-run 2>&1)
check "drive 첫 실행 --dry-run: 시작점과 건너뛴 지난 메일 수(종류·읽지 않음)·--replay 안내 · 지난 메일은 안건·전이가 아니다" bash -c '
grep -q "\[시작점\] drive 첫 실행: .* 전에 온 메일 4건은 지난 일로 보고 건너뛴다(question 1, status 1, worker_done 2 · 읽지 않음 1) — 지난 메일까지 처리하려면 drive.py --replay" <<<"$0" &&
! grep -q "판단 세션\]" <<<"$0" && ! grep -q "dispatch.tsv에 없는 투입의 보고" <<<"$0" && test ! -f orchestration/state/drive.json' "$jd0"
python3 - <<'PY'
import json, time
m = json.load(open("seed-inbox.json"))
m.append({"id": "msg_seed_new", "type": "question", "from_handle": "term_w", "subject": "새 질문", "body": "지금 온 질문",
          "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 5)), "read": 0, "payload": json.dumps({"dispatchId": "ctx_live"})})
json.dump(m, open("seed-inbox.json", "w"))
PY
jd1=$($V161 FAKE_INBOX=seed-inbox.json FAKE_NEW_DID=ctx_seed_j1 python3 $T/drive.py --once 2>&1)
check "drive 첫 실행: 시작점 뒤의 새 메일만 판단 세션에 · 시작점은 상태에 남는다" bash -c '
grep -q "\[판단 세션\] 1번(ctx_seed_j1)에 1건" <<<"$0" && grep -q "msg_seed_new" orchestration/state/drive/judge-1.md &&
! grep -q "msg_seed_q\|msg_seed_s\|ctx_seed_gone" orchestration/state/drive/judge-1.md &&
python3 -c "import json,time; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"since_all\"] and time.time()-600 < d[\"msg_since\"] <= time.time(), d"' "$jd1"
jd2=$($V161 FAKE_INBOX=seed-inbox.json FAKE_NEW_DID=ctx_seed_j2 python3 $T/drive.py --once --replay 2>&1)
check "drive --replay: 시작점을 0으로 되돌려 지난 질문까지 안건으로(판단 세션이 도는 중이라 쌓아 둔다)" bash -c '
! grep -q "\[시작점\]" <<<"$0" && python3 -c "import json; d=json.load(open(\"orchestration/state/drive.json\")); assert d[\"msg_since\"]==0 and any(\"msg_seed_q\" in x for x in d[\"pending\"]), d"' "$jd2"
ao=$($V161 FAKE_INBOX=seed-inbox.json python3 $T/advance.py --since "$(python3 -c 'import time; print(time.time())')" 2>&1)
ao2=$($V161 FAKE_INBOX=seed-inbox.json python3 $T/advance.py --dry-run 2>&1)
check "advance --since: 시작점 전 worker_done은 건너뛰되 처리했다고 적지 않는다 · created_at(ISO)으로 나이를 재 하루 넘은 것은 건너뛴다" bash -c '
! grep -q "ctx_seed_gone" <<<"$0" && grep -q "^\[판단\] ctx_seed_gone: dispatch.tsv에 없는 투입의 보고" <<<"$1" && ! grep -q "ctx_seed_2d" <<<"$1"' "$ao" "$ao2"
cp "$W/drive.json.pre-seed" orchestration/state/drive.json; rm -f seed-inbox.json

# 7-7) v0.16.4: 세 번째 검토(제미나이) 지적 — 관문 대상 판정 · 여러 줄 값·ID 보존 · 실패한 재투입 status · 끝나지 못한 세션의 요청 · 작업별 투입 실패
wo=$(python3 - "$T" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
import drive, gate, kitlib, routing, task_status, yaml
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
tp = kitlib.tasks_path(repo, cfg)
tasks = lambda: kitlib.all_tasks(repo, cfg)[1]
rq = routing.state_dir(repo) / "drive" / "requests.jsonl"

# (1) 통합 브랜치에서 직접 하는 작업(branch == base, branch가 int/…)은 관문 대상이 아니다 · --ready 후보도 같은 판정
mk = lambda **k: dict({"id": "Z", "layer": "L2", "branch": "req/Z", "base": "int/api", "status": "review"}, **k)
assert kitlib.is_gate_target(mk(), cfg)
assert not kitlib.is_gate_target(mk(branch="int/api"), cfg) and not kitlib.is_gate_target(mk(branch="int/common", base="int/api"), cfg)
assert not kitlib.is_gate_target(mk(base="main"), cfg) and not kitlib.is_gate_target(mk(layer="L1"), cfg)
assert gate.candidate_ids(cfg, {"Z": mk(branch="int/api")}) == [] and gate.candidate_ids(cfg, {"Z": mk()}) == ["Z"]
print("TARGET2-OK")

# (2) 여러 줄에 걸친 흐름형 값은 고치지 않고 거부 · 결과의 ID 목록이 달라지면 거부 · 평문 값의 #은 주석이 아니다
ml = 'tasks:\n  - {id: A, hold: "first line\n       second line", status: todo}\n'
for fn in (lambda: task_status.unset_field(ml, "A", "hold"), lambda: task_status.set_field(ml, "A", "hold", '"x"')):
    try:
        fn(); raise AssertionError("여러 줄 값을 고쳤다")
    except SystemExit:
        pass
assert yaml.safe_load(task_status.set_status(ml, "A", "ready"))["tasks"][0] == {"id": "A", "hold": "first line second line", "status": "ready"}
try:
    task_status.checked("tasks:\n  - {id: A x, status: todo}\n", "tasks:\n  - {id: A, status: todo}\n"); raise AssertionError("ID 변조를 통과시켰다")
except SystemExit:
    pass
pb = 'tasks:\n  - id: T\n    hold: docs/spec.md#절-2 확인   # c\n    status: todo\n'
assert '    hold: "n"   # c\n' in task_status.set_field(pb, "T", "hold", '"n"')
print("GUARD2-OK")

# (3) 판단 세션의 새 투입 요청이 실패하면 status를 running으로 되돌린다(ready로 남으면 자동 투입이 기본 라우팅으로 가로챈다)
tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), "X-MM", "running"), encoding="utf-8")
real_run = drive.run
seen_status = []
def fail(args, cwd, merge=False):
    seen_status.append(tasks()["X-MM"]["status"]); return 1, "[X-MM]\n  worker-start 실패"
drive.run = fail
st = {"pending": [], "n": 1}
rq.write_text('{"launch": ["--agent", "codex", "X-MM"]}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
drive.run = real_run
assert seen_status == ["ready"] and tasks()["X-MM"]["status"] == "running", (seen_status, tasks()["X-MM"])
assert any("투입이 실패했다" in x for x in st["pending"]), st
print("RESTORE-OK")

# (4) 끝나지 못한 판단 세션이 남긴 요청은 실행하지 않고 옮겨 두며, 다음 세션 안건 맨 앞에 알린다. 정상 종료면 그대로 둔다(실행 대상)
rq.write_text('{"launch": ["--review", "X-RW"]}\n{"send": {"body": "x"}}\n', encoding="utf-8")
st = {"active": "ctx_jz", "handed": ["안건 Z"], "pending": [], "n": 77, "judge_tries": {}}
drive._judge_end(repo, cfg, st, False, "실패 보고", False, print)
kept = rq.with_name("requests.unrun-77.jsonl")
assert not rq.exists() and kept.read_text(encoding="utf-8").count("\n") == 2
assert "요청 2줄은 실행하지 않았다" in st["pending"][0] and st["pending"][1] == "안건 Z", st["pending"]
rq.write_text('{"issue": "ok"}\n', encoding="utf-8")
st = {"active": "ctx_jz2", "handed": ["안건 Y"], "pending": [], "n": 78, "judge_tries": {}}
drive._judge_end(repo, cfg, st, True, "", False, print)
assert rq.exists() and st["pending"] == []
rq.unlink(); kept.unlink()
print("UNRUN-OK")
PY
)
check "v0.16.4 단위: 관문 대상 판정(통합 브랜치 직접 작업 제외) · 여러 줄 값 거부·ID 보존·평문 #" bash -c 'grep -q TARGET2-OK <<<"$0" && grep -q GUARD2-OK <<<"$0"' "$wo"
check "v0.16.4 단위: 실패한 새 투입 요청의 status 복원 · 끝나지 못한 판단 세션의 요청 미실행(보관·안건 알림)" bash -c 'grep -q RESTORE-OK <<<"$0" && grep -q UNRUN-OK <<<"$0"' "$wo"
# launch.sh A B: 앞 작업의 worker-start가 실패해도 뒤 작업을 시도하고, 출력에 작업별 구간이 다 있다
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p)); d["orca"]["work_run"] = "run_v16"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
lo2=$($V161 FAKE_NEW_DID="" python3 $T/launch.py --force --no-route --agent claude X-RW X-RB 2>&1); lrc2=$?
check "launch: 한 작업의 투입 실패가 뒤 작업을 막지 않는다(작업별 구간·종료 코드 1)" bash -c 'test "$1" = 1 && grep -q "^\[X-RW\]" <<<"$0" && grep -q "^\[X-RB\]" <<<"$0" && test "$(grep -c "실패" <<<"$0")" -ge 2' "$lo2" "$lrc2"

# 7-8) v0.16.5: 남은 한계 — 미리 보기는 아무것도 쓰지 않는다 · 같은 요청 중복 · --dry-run의 진행 중 워커 조회 · 도는 검토·보완 워커 중복 · 옛 Git 충돌 판정
jstate '{"active": null, "handed": [], "pending": [], "active_since": 0}'
echo '[]' > "$W/v161-workers.json"
rm -f orchestration/state/.drive.lock orchestration/state/.advance.lock
obj0=$(git count-objects -v | grep -E "^(count|in-pack):" | tr '\n' ' ')
$V161 python3 $T/drive.py --dry-run >/dev/null 2>&1; $V161 python3 $T/advance.py --dry-run >/dev/null 2>&1
python3 $T/gate.py --plan X-RW X-RB >/dev/null 2>&1; python3 $T/gate.py --dry-run --no-push X-RB >/dev/null 2>&1
obj1=$(git count-objects -v | grep -E "^(count|in-pack):" | tr '\n' ' ')
check "미리 보기(drive·advance --dry-run, gate --plan·--dry-run)는 잠금 파일도 Git 객체도 남기지 않는다" bash -c 'test ! -e orchestration/state/.drive.lock && test ! -e orchestration/state/.advance.lock && test "$0" = "$1"' "$obj0" "$obj1"
xo=$(python3 - "$T" "$W" <<'PY'
import json, os, subprocess, sys
sys.path.insert(0, sys.argv[1])
import drive, gate, kitlib, routing, task_status
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
tp = kitlib.tasks_path(repo, cfg)
tasks = lambda: kitlib.all_tasks(repo, cfg)[1]
rq = routing.state_dir(repo) / "drive" / "requests.jsonl"

# (1) 같은 요청을 두 번 적으면 한 번만 실행한다(다른 요청은 그대로)
calls = []
real_run = drive.run
def fake(args, cwd, merge=False):
    calls.append([str(x) for x in args]); return 0, "ok"
drive.run = fake
st = {"pending": [], "n": 1}
rq.write_text('{"launch": ["--review", "X-RW"]}\n{"launch":   ["--review", "X-RW"]}\n{"launch": ["--review", "X-RB"]}\n', encoding="utf-8")
drive._run_requests(repo, cfg, rq, st, False, print)
drive.run = real_run
assert [c[-1] for c in calls] == ["X-RW", "X-RB"], calls
print("DEDUP-OK")

# (3) 옛 Git(merge-tree --write-tree 없음) 경로: 겹치는 파일이라도 실제 충돌만 '충돌'로 · 객체를 남기지 않는다
r = os.path.join(sys.argv[2], "mt-repo"); os.makedirs(r)
def g(*a):
    subprocess.run(["git", "-C", r, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
g("init", "-q", "-b", "main"); open(os.path.join(r, "f.txt"), "w").write("a\nb\nc\nd\ne\nf\ng\n"); g("add", "."); g("commit", "-qm", "base")
for br, old, new in (("A", "b", "B1"), ("B", "b", "B2"), ("C", "f", "F2")):
    g("checkout", "-q", "-b", br, "main")
    open(os.path.join(r, "f.txt"), "w").write("a\nb\nc\nd\ne\nf\ng\n".replace(old + "\n", new + "\n")); g("commit", "-qam", br)
g("checkout", "-q", "main")
sha = lambda b: gate.git(r, "rev-parse", b)
cnt = lambda: gate.git(r, "count-objects", "-v")
c0 = cnt()
new = (gate.merge_clean(r, sha("A"), sha("B")), gate.merge_clean(r, sha("A"), sha("C")))
os.environ["KIT_OLD_MERGE_TREE"] = "1"
old = (gate.merge_clean(r, sha("A"), sha("B")), gate.merge_clean(r, sha("A"), sha("C")))
del os.environ["KIT_OLD_MERGE_TREE"]
assert new == old == ((False, ["f.txt"]), (True, [])), (new, old)
assert cnt() == c0
print("OLDGIT-OK")

# (4) 숫자도 날짜도 아닌 createdAt은 0으로(나이 검사만 건너뛴다). v0.24.0부터 ISO 문자열은 읽는다
assert kitlib.msg_epoch({"createdAt": "어제"}) == 0.0 and kitlib.msg_epoch({"createdAt": "2026-11-30T10:00:00Z"}) == 1796032800.0 and kitlib.msg_epoch({"createdAt": 1764500000000}) == 1764500000.0 and kitlib.msg_epoch({}) == 0.0
# (4) 작성 시각: createdAt 숫자(밀리초·초) · inbox --full의 created_at ISO 문자열(v0.23.1 — 전에는 0이 나와 나이 검사가 꺼졌다) · 못 읽으면 0
assert kitlib.msg_epoch({"createdAt": 1764500000000}) == 1764500000.0 and kitlib.msg_epoch({}) == 0.0 and kitlib.msg_epoch({"createdAt": "어제"}) == 0.0
assert kitlib.msg_epoch({"created_at": "2025-11-30T10:53:20Z"}) == 1764500000.0 == kitlib.msg_epoch({"createdAt": "2025-11-30T10:53:20Z"})
assert abs(kitlib.msg_epoch({"created_at": "2025-11-30T19:53:20.123456789+09:00"}) - 1764500000.123) < 0.01 and kitlib.msg_epoch({"created_at": "2025-11-30 10:53:20"}) == 1764500000.0
# 처리 표시: 짧은 보기의 handled, --full의 read(0·1)
assert [kitlib.msg_handled(m) for m in ({"handled": True}, {"handled": False}, {"read": 1}, {"read": 0}, {})] == [True, False, True, False, None]
print("EPOCH-OK")
PY
)
check "v0.16.5 단위: 같은 요청 한 번만 · 옛 Git 충돌 판정(객체 미기록) · createdAt 방어" bash -c 'for k in DEDUP-OK OLDGIT-OK EPOCH-OK; do grep -q "$k" <<<"$0" || exit 1; done' "$xo"
printf 'X-RB-RV-r5\ttask_rb5\tctx_rb_rv5\tx-rb-rv5\t2026-11-30 11:00:00\tcodex\tgpt\thigh\t\t\t\n' >> orchestration/state/dispatch.tsv
echo '[{"dispatchId": "ctx_rb_rv5", "state": "running"}]' > "$W/v161-workers.json"
: > "$W/v161.log"
lo3=$($V161 python3 $T/launch.py --review --suffix r6 X-RB 2>&1); lrc3=$?
echo '[{"dispatchId": "ctx_rb_rv5", "state": "succeeded"}]' > "$W/v161-workers.json"
lo4=$($V161 python3 $T/launch.py --dry-run --review --suffix r6 X-RB 2>&1)
check "launch: 같은 작업의 검토 워커가 아직 돌고 있으면 검토를 또 내지 않는다(끝났으면 낸다)" bash -c 'test "$2" = 1 && grep -q "검토 워커(ctx_rb_rv5)가 아직 돌고 있다" <<<"$0" && ! grep -q "worker-start" "$3" && ! grep -q "아직 돌고 있다" <<<"$1" && grep -q "worker-start" <<<"$1"' "$lo3" "$lo4" "$lrc3" "$W/v161.log"
: > "$W/v161.log"; $V161 python3 $T/launch.py --dry-run --force X-RB >/dev/null 2>&1
check "launch --dry-run: 진행 중 워커를 조회한다(읽기만 — 도는 시도를 실패로 어림하지 않게)" bash -c 'grep -q "worker-list" "$0" && ! grep -q "worker-start\|task-create" "$0"' "$W/v161.log"

# 7-9) v0.17.0: 검토 전에 시험(gate.py --check) · 떨어지면 검토 없이 보완 · 보완은 앞 구현 세션에 이어 붙인다
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["build_cmd"] = "true"; d["project"]["test_cmd"] = "test ! -f api/pt/bad.txt"
d["flow"] = {"auto_review": True, "auto_retry": True, "auto_gate": False, "gate": {"evidence": False}}
d["orca"]["work_run"] = "run_v16"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
git worktree add -q "$W/wt-pt" -b req/X-PT int/api && (cd "$W/wt-pt" && mkdir -p api/pt && echo ok > api/pt/a.txt && echo bad > api/pt/bad.txt && git add api/pt && git commit -qm "[X-PT] impl(시험에 떨어지는 상태)")
cat >> orchestration/tasks.yaml <<'YAML'
- {id: X-PT, title: 사전 시험 대상, layer: L2, module: api, branch: req/X-PT, base: int/api, deps: [], write_scope: [api/pt/], acceptance: "p", guarantees: ["p"], out_of_scope: ["x"], agent: claude, model: claude-opus-5-5, effort: high, status: running}
YAML
printf 'X-PT\ttask_pt\tctx_pt1\tx-pt\t%s\tclaude\tclaude-opus-5-5\thigh\t\t\t\n' "$(ago 600)" >> orchestration/state/dispatch.tsv
pt_api=$(git rev-parse int/api)
co1=$(python3 $T/gate.py --check X-PT 2>&1); crc1=$?
check "gate --check: 합친 상태의 시험이 떨어지면 rc 1 · 통합 브랜치·status·기록은 그대로" bash -c 'test "$1" = 1 && grep -q "사전 시험 실패(X-PT): test 실패" <<<"$0" && test "$(git rev-parse int/api)" = "$2" && python3 -c "import yaml; t={x[\"id\"]:x for x in yaml.safe_load(open(\"orchestration/tasks.yaml\"))[\"tasks\"]}; assert t[\"X-PT\"][\"status\"]==\"running\"" && grep -q "\"kind\": \"pretest\".*\"result\": \"fail\"" orchestration/state/events.jsonl' "$co1" "$crc1" "$pt_api"
ptmsg() { python3 - "$@" <<'PY'
import json, sys, time
did, mid = sys.argv[1:3]
json.dump([{"id": mid, "type": "worker_done", "handled": True, "createdAt": int(time.time() * 1000), "subject": "done", "body": "결과: 통과\n증적 있음",
            "payload": json.dumps({"dispatchId": did, "outcome": "succeeded"})}], open("v17-inbox.json", "w"), ensure_ascii=False)
PY
}
ptmsg ctx_pt1 msg_pt1
echo '[{"dispatchId": "ctx_pt1", "state": "succeeded", "terminal": "term_pt1", "terminalState": "retained"}]' > "$W/v161-workers.json"
: > "$W/v161.log"
ao1=$($V161 FAKE_INBOX=v17-inbox.json FAKE_NEW_DID=ctx_ptr1 python3 $T/advance.py 2>&1)
check "advance: '결과: 통과' 보고라도 사전 시험이 떨어지면 검토를 내지 않고 실패 출력을 지적으로 보완 투입" bash -c '
grep -q "^\[자동\] X-PT: 구현 통과 보고 → 사전 시험 실패 → 검토 없이 보완 투입 --suffix r1" <<<"$0" && ! grep -q "^X-PT-RV" orchestration/state/dispatch.tsv &&
grep -q "^X-PT retry-r1	" orchestration/state/dispatch.tsv && grep -q "test 실패" orchestration/state/advance/X-PT.pretest-r1.md && grep -q "사전 시험 결과" orchestration/specs/X-PT.retry-r1.md &&
grep -q "	X-PT	0.0	.*실패/거절(사전 시험)" orchestration/state/route_feedback.tsv' "$ao1"
check "launch --retry: 직전 구현 워커가 같은 에이전트·모델로 정상 종료했고 터미널이 남아 있으면 그 세션에 이어 붙인다(--terminal)" bash -c 'grep -q "worker-start --run run_v16 --task task_[0-9a-f]* --terminal term_pt1 --json" "$0" && ! grep -q "worker-start.*--agent" "$0" && tail -1 orchestration/state/dispatch.tsv | grep -q "^X-PT retry-r1	.*	ctx_ptr1	.*	claude	claude-opus-5-5	high	"' "$W/v161.log"
(cd "$W/wt-pt" && git rm -q api/pt/bad.txt && git commit -qm "[X-PT] fix")
ptmsg ctx_ptr1 msg_pt2
echo '[{"dispatchId": "ctx_ptr1", "state": "succeeded", "terminal": "term_pt1", "terminalState": "retained"}]' > "$W/v161-workers.json"
ao2=$($V161 FAKE_INBOX=v17-inbox.json FAKE_NEW_DID=ctx_ptrv python3 $T/advance.py 2>&1)
check "advance: 보완 뒤 사전 시험이 통과하면 그때 검토를 낸다(status review)" bash -c 'grep -q "^\[자동\] X-PT: 구현 통과 → status review · 검토 투입" <<<"$0" && grep -q "^X-PT-RV	" orchestration/state/dispatch.tsv && grep -q "\"kind\": \"pretest\".*\"result\": \"pass\"" orchestration/state/events.jsonl && test "$(git rev-parse int/api)" = "$1"' "$ao2" "$pt_api"
ru=$(python3 - "$T" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import launch, status
rows = [{"kit_id": "T", "mode": "new", "did": "d1", "agent": "claude", "model": "m1", "effort": "high"},
        {"kit_id": "T", "mode": "review", "did": "d2", "agent": "codex", "model": "m2", "effort": "high"}]
W = {}
status.all_workers = lambda run_id, pages=20: ([dict({"dispatchId": "d1"}, **W)], None)
def r(agent="claude", model="m1"):
    return launch.reusable_terminal("run_x", rows, "T", agent, model)
W.update(state="succeeded", terminal="term_1", terminalState="retained"); assert r() == ("term_1", "high"), r()
assert r(model="m9") == (None, None) and r(agent="codex") == (None, None)      # 라우터가 다른 모델로 올렸다 → 새 세션
W.update(terminalState="released"); assert r() == (None, None)                  # 터미널이 이미 닫혔다
W.update(terminalState="retained", state="failed"); assert r() == (None, None)  # 오류로 끝난 세션은 잇지 않는다
status.all_workers = lambda run_id, pages=20: ([], "조회 실패"); assert r() == (None, None)
print("REUSE-OK")
PY
)
check "launch 세션 재사용 조건: 모델이 바뀌었거나 터미널이 닫혔거나 오류 종료·조회 실패면 새 워커" bash -c 'grep -q REUSE-OK <<<"$0"' "$ru"
eo=$(python3 - "$T" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import routing, metrics, usage
m = {"efforts": ["low", "medium", "high", "xhigh"], "model": "x"}
assert routing.pick_effort(m, 5, "balanced", 4, "medium", "high")[0] == "high"     # 첫 시도: 상한 high
assert routing.pick_effort(m, 5, "balanced", 4, "medium", None)[0] == "xhigh"      # 상한 없음(실패 뒤·quality)
assert routing.pick_effort(m, 5, "balanced", 4, "xhigh", "high")[0] == "xhigh"     # 하한이 더 높으면 하한
assert routing.pick_effort(m, 2, "balanced", 4, "medium", "high")[0] == "medium"
# Orca가 이름 충돌로 접미사를 붙인 워크트리(t-01-3)도 dispatch.tsv의 이름(t-01)으로 찾는다
usage.worktrees = lambda repo, cfg: [("?", "/w/t-01-3"), ("?", "/w/t-02")]
seen = []
usage.session_files = lambda p, since: (seen.append(p) or [])
metrics.token_rows(".", {}, [{"kit_id": "T-01", "name": "t-01", "mode": "new"}, {"kit_id": "T-02", "name": "t-02", "mode": "new"}], 0, set())
assert "/w/t-01-3" in seen and "/w/t-02" in seen, seen
print("CAP-OK")
PY
)
check "routing 첫 시도 effort 상한(high, 실패 뒤·하한이 높으면 풀림) · metrics: 접미사 붙은 워크트리 이름 매칭" bash -c 'grep -q CAP-OK <<<"$0"' "$eo"
# v0.18.1: 명시한 --effort는 세션 재사용보다 먼저 · 시험 명령을 못 돌린 것은 구현 실패가 아니다 · 받는 effort가 드물어도 상한을 넘지 않는다
echo "보완 지시" > orchestration/state/advance/X-PT.manual.md
: > "$W/v161.log"
$V161 FAKE_NEW_DID=ctx_pte python3 $T/launch.py --retry orchestration/state/advance/X-PT.manual.md --suffix r8 --effort xhigh --force X-PT >/dev/null 2>&1
check "launch --retry --effort: 명시한 effort가 있으면 앞 세션(다른 effort)에 이어 붙이지 않고 새 워커로 띄운다" bash -c '! grep -q -- "--terminal" "$0" && grep -q "worker-start.*--agent claude.*--effort xhigh" "$0" && tail -1 orchestration/state/dispatch.tsv | grep -q "	ctx_pte	.*	xhigh	"' "$W/v161.log"
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["test_cmd"] = "kit-no-such-command-xyz"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
ptmsg ctx_pte msg_pt3
echo '[{"dispatchId": "ctx_pte", "state": "succeeded", "terminal": "term_pt2", "terminalState": "retained"}]' > "$W/v161-workers.json"
fb0=$(wc -l < orchestration/state/route_feedback.tsv); dp0=$(wc -l < orchestration/state/dispatch.tsv)
ao3=$($V161 FAKE_INBOX=v17-inbox.json FAKE_NEW_DID=ctx_ptx python3 $T/advance.py 2>&1)
check "advance: 사전 시험 명령을 실행하지 못한 것(rc 127)은 환경 문제 — 실적에 실패로 적지 않고 보완도 내지 않고, 검토는 막지 않는다" bash -c 'grep -q "^\[참고\] X-PT: 사전 시험 명령을 실행하지 못했다.*사전 시험 없이 검토로" <<<"$0" && grep -q "^\[자동\] X-PT: 구현 통과 → status review · 검토 투입" <<<"$0" && test "$(wc -l < orchestration/state/route_feedback.tsv)" = "$1" && test "$(wc -l < orchestration/state/dispatch.tsv)" -eq "$(($2 + 1))" && tail -1 orchestration/state/dispatch.tsv | grep -q "ctx_ptx"' "$ao3" "$fb0" "$dp0"
# 뒤 시험은 '검토가 나가지 않은 상태'에서 이어진다 — 방금 나간 검토 투입을 되돌린다
sedi '$d' orchestration/state/dispatch.tsv; python3 $T/task_status.py X-PT running >/dev/null
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["test_cmd"] = "sleep 20"; d["flow"]["gate"]["timeout_s"] = 1
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
ptmsg ctx_pte msg_pt4
ao4=$($V161 FAKE_INBOX=v17-inbox.json FAKE_NEW_DID=ctx_pty python3 $T/advance.py 2>&1)
check "advance: 사전 시험이 시간 제한에 걸린 것(rc 124)은 실적에 실패로 적지 않고 보완 없이 판단으로 올린다" bash -c 'grep -q "^\[판단\] X-PT: 사전 시험이 시간 제한에 걸렸다" <<<"$0" && test "$(wc -l < orchestration/state/route_feedback.tsv)" = "$1" && test "$(wc -l < orchestration/state/dispatch.tsv)" = "$2"' "$ao4" "$fb0" "$dp0"
# v0.29.0(KF-45): 시험 요약은 '실패 0'인데 종료 코드가 0이 아니다 → 한 번 다시 돌리고, 또 그러면 실적·보완 없이 판단으로(rc 6)
python3 - "$W/kf5-flaky" <<'PY'
import sys, yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["test_cmd"] = f'echo ran >> "{sys.argv[1]}"; echo "===== 5 passed in 0.10s ====="; test "$(wc -l < "{sys.argv[1]}" | tr -d " ")" -ge 2'
d["flow"]["gate"]["timeout_s"] = 60
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
rm -f "$W/kf5-flaky"
fo1=$(python3 $T/gate.py --check X-PT 2>&1); frc1=$?
check "gate --check: 시험 요약이 실패 0인데 종료 코드가 0이 아니면 한 번 다시 돌린다 — 다시 통과하면 통과다(헛보완을 내지 않는다)" bash -c 'test "$1" = 0 && grep -q "^\[참고\] X-PT: 시험 요약은 실패 0인데 종료 코드 1 → 한 번 다시 돌린다" <<<"$0" && grep -q "^사전 시험 통과(X-PT)" <<<"$0" && test "$(wc -l < "$2" | tr -d " ")" = 2' "$fo1" "$frc1" "$W/kf5-flaky"
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["test_cmd"] = 'echo "===== 5 passed in 0.10s ====="; exit 2'
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
ptmsg ctx_pte msg_pt4b
ao4b=$($V161 FAKE_INBOX=v17-inbox.json FAKE_NEW_DID=ctx_ptz python3 $T/advance.py 2>&1)
check "advance: 두 번 돌려도 '요약은 실패 0 · 종료 코드는 0이 아님'이면 실적에 실패로 적지 않고 보완 없이 판단으로 올린다(rc 6)" bash -c 'grep -q "^\[판단\] X-PT: 사전 시험의 요약은 실패 0인데 종료 코드가 0이 아니다(두 번, 구현 실패로 적지 않음)" <<<"$0" && grep -q "종료 코드 2(두 번 돌려 같다" <<<"$0" && test "$(wc -l < orchestration/state/route_feedback.tsv)" = "$1" && test "$(wc -l < orchestration/state/dispatch.tsv)" = "$2"' "$ao4b" "$fb0" "$dp0"
# v0.20.0: 사전 시험이 떨어졌을 때 통합 브랜치 단독으로도 떨어지면 구현 탓이 아니다(rc 5) — 실적·보완 없이 판단으로, 같은 커밋은 다시 돌리지 않는다
setbl() { python3 - "$@" <<'PY'
import sys, yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["test_cmd"] = sys.argv[1]; d["flow"]["gate"]["timeout_s"] = int(sys.argv[2])
d["flow"]["gate"].pop("baseline_check", None)
if len(sys.argv) > 3: d["flow"]["gate"]["baseline_check"] = sys.argv[3] == "true"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
}
setbl 'echo ran >> "$KIT_BL_COUNT"; test -f api/pt/never.txt' 60
export KIT_BL_COUNT="$W/bl-count.txt"; : > "$KIT_BL_COUNT"
bo1=$(python3 $T/gate.py --check X-PT 2>&1); brc1=$?; bn1=$(wc -l < "$KIT_BL_COUNT" | tr -d ' ')
bo2=$(python3 $T/gate.py --check X-PT 2>&1); brc2=$?; bn2=$(wc -l < "$KIT_BL_COUNT" | tr -d ' ')   # BSD wc는 앞에 공백을 붙인다
check "gate --check: 통합 브랜치 단독으로도 같은 단계가 떨어지면 rc 5(구현 탓 아님) · 통합 브랜치는 그대로 · 같은 커밋의 기준 확인은 다시 돌리지 않는다" bash -c '
test "$1" = 5 && grep -q "사전 시험 중단(X-PT): 통합 브랜치 int/api(.*) 단독으로도 test 실패" <<<"$0" && test "$2" = 2 && test "$(git rev-parse int/api)" = "$6" &&
test "$3" = 5 && test "$4" = 3 && grep -q "앞서 확인한 결과" <<<"$5"' "$bo1" "$brc1" "$bn1" "$brc2" "$bn2" "$bo2" "$pt_api"
# v0.20.1(Astra 검토): 연결된 워크트리에서 불러도 같은 관문 잠금을 잡는다
check "gate: 연결된 워크트리에서 불러도 공용 git 폴더의 관문 잠금을 잡는다(저장소에 하나 또는 통합 브랜치별)" python3 - "$T" "$W/wt-pt" <<'PYLOCK'
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import gate, kitlib
repo = Path(sys.argv[2])
shared = kitlib.slots_dir(Path.cwd()).parent / "gate"
cfg = kitlib.load_config(Path.cwd())
_, tasks = kitlib.all_tasks(Path.cwd(), cfg)
seen = []
class Contended(Exception):
    pass

def probe(path, block=True):
    seen.append(Path(path))
    raise Contended

with patch.object(gate, "_flock", probe):
    try:
        gate.run_one(repo, cfg, tasks, "X-PT", SimpleNamespace(check=True, dry_run=False, force=False))
    except Contended:
        pass
    else:
        raise AssertionError("gate did not take a gate lock")
assert seen[0].parent == shared and seen[0].name in (".lock", "wt-int-api.lock"), seen
PYLOCK
gate_wt="$(python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import kitlib; print(kitlib.gate_root(".") / "int-api")' "$T")"
check "gate: 관문 워크트리는 저장소 .git 밖에 둔다(웹 빌드 도구가 .git 아래 모듈을 내주지 않는다)" bash -c 'case "$0" in "$(git rev-parse --absolute-git-dir)"/*) exit 1;; esac; test -e "$0/.git"' "$gate_wt"
check "gate: 저장된 기준 결과를 쓸 때도 관문 워크트리를 통합 브랜치 끝으로 되돌린다" test "$(git -C "$gate_wt" rev-parse HEAD)" = "$pt_api"
ptmsg ctx_pte msg_pt5
ao5=$($V161 FAKE_INBOX=v17-inbox.json FAKE_NEW_DID=ctx_ptb python3 $T/advance.py 2>&1)
check "advance: 통합 브랜치가 원래 깨져 있으면(rc 5) 실적에 실패로 적지 않고 보완·검토도 내지 않고 판단으로 올린다" bash -c 'grep -q "^\[판단\] X-PT: 통합 브랜치(int/api)가 원래 깨져 있다.*advance.py --message msg_pt5" <<<"$0" && test "$(wc -l < orchestration/state/route_feedback.tsv)" = "$1" && test "$(wc -l < orchestration/state/dispatch.tsv)" = "$2"' "$ao5" "$fb0" "$dp0"
python3 - <<'PYOLD'
import json
from pathlib import Path
p = Path("v17-inbox.json")
msgs = json.loads(p.read_text())
msgs[0]["createdAt"] -= 7 * 86400 * 1000
p.write_text(json.dumps(msgs))
PYOLD
old_replay=$($V161 FAKE_INBOX=v17-inbox.json python3 $T/advance.py --message msg_pt5 2>&1)
$V161 FAKE_INBOX=v17-inbox.json python3 $T/advance.py --message missing >/dev/null 2>&1; missing_rc=$?
check "advance --message: 오래된 메일도 지정하면 다시 처리하고, 없는 메일 ID는 rc 1로 알린다" bash -c 'grep -q "^\[판단\] X-PT: 통합 브랜치(int/api)가 원래 깨져 있다" <<<"$1" && test "$2" = 1' _ "$old_replay" "$missing_rc"
setbl 'test -f api/pt/never.txt' 60 false
bo3=$(python3 $T/gate.py --check X-PT 2>&1); brc3=$?
setbl 'test -f api/pt/a.txt' 60
bo4=$(python3 $T/gate.py --check X-PT 2>&1); brc4=$?
check "gate --check: baseline_check를 끄면 전처럼 rc 1 · 합친 상태가 통과하면 기준 확인 없이 rc 0" bash -c 'test "$1" = 1 && grep -q "사전 시험 실패(X-PT): test 실패" <<<"$0" && test "$2" = 0 && grep -q "사전 시험 통과(X-PT)" <<<"$3"' "$bo3" "$brc3" "$brc4" "$bo4"
setbl 'if test -f api/pt/a.txt; then touch poison.kit-new; fi; test ! -e poison.kit-new' 60
python3 $T/gate.py --check X-PT >/dev/null 2>&1; poison_rc=$?
check "gate: 합친 상태의 시험이 남긴 산출물이 기준 확인을 떨어뜨리지 않는다(기준은 따로 둔 워크트리에서) · 관문 워크트리의 산출물은 지우지 않는다" bash -c 'test "$1" = 1 && test -e "$0/poison.kit-new" && test ! -e "$0.base/poison.kit-new" && test "$(git -C "$0.base" rev-parse HEAD)" = "$2"' "$gate_wt" "$poison_rc" "$pt_api"
# 같은 명령 문자열이라도 build 자리와 test 자리는 따로 잰다
setbl 'false' 60
python3 - <<'PYSTAGES'
import yaml
from pathlib import Path
p = Path("orchestration/kit.yaml")
cfg = yaml.safe_load(p.read_text())
def write(build, test):
    cfg["project"].update(build_cmd=build, test_cmd=test)
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True))
write("false", "")
PYSTAGES
python3 $T/gate.py --check X-PT >/dev/null 2>&1; stage_build=$?
python3 - <<'PYSTAGES'
import yaml
from pathlib import Path
p = Path("orchestration/kit.yaml")
cfg = yaml.safe_load(p.read_text())
cfg["project"].update(build_cmd="", test_cmd="false")
p.write_text(yaml.safe_dump(cfg, allow_unicode=True))
PYSTAGES
python3 $T/gate.py --check X-PT >/dev/null 2>&1; stage_test=$?
check "gate: 같은 명령이라도 단계가 다르면 기준 결과를 따로 둔다" bash -c 'test "$1" = 5 && test "$2" = 5' _ "$stage_build" "$stage_test"
setbl 'echo FIRST; false' 60
python3 $T/gate.py --check X-PT >/dev/null 2>&1
setbl 'echo SECOND; false' 60
python3 $T/gate.py --check X-PT >/dev/null 2>&1
setbl 'echo FIRST; false' 60
cached=$(python3 $T/gate.py --check X-PT 2>&1); cached_rc=$?
cached_log=$(sed -n '1s/.* · 로그 \(.*\) (앞서 확인한 결과).*/\1/p' <<<"$cached")
check "gate: 저장된 기준 실패는 그때의 로그를 가리킨다(다음 실행이 덮어쓰지 않는다)" bash -c 'test "$1" = 5 && grep -qx FIRST "$2"' _ "$cached_rc" "$cached_log"
unset KIT_BL_COUNT; setbl 'sleep 20' 1
: > "$W/v161.log"
$V161 FAKE_START_PARTIAL=1 FAKE_NEW_DID=ctx_ptz python3 $T/launch.py --retry orchestration/state/advance/X-PT.manual.md --suffix r9 --force X-PT >/dev/null 2>&1; prc=$?
check "launch --retry: 이어 붙이다 dispatch가 만들어진 채 실패하면 새 워커를 또 띄우지 않고 실패로 둔다" bash -c 'test "$1" != 0 && test "$(grep -c "worker-start" "$0")" = 1 && grep -q "worker-start.*--terminal term_pt2" "$0" && test "$(wc -l < orchestration/state/dispatch.tsv)" = "$2"' "$W/v161.log" "$prc" "$dp0"
# v0.18.5: 작업 폴더 신뢰 — 신뢰가 없는 에이전트(grok)는 자동 라우팅에서 빼고, 설정(flow.auto_trust)이 있으면 등록한다. 확인 창에서 멈춘 워커는 기다리지 않는다
tr=$($V161 FAKE_NEW_DID=ctx_tr1 GROK_HOME="$W/grokhome" python3 - "$T" "$W" <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import kitlib, routing, launch, drive, store
W = Path(sys.argv[2]); gh = W / "grokhome"
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
root = kitlib.main_repo_root(repo)
assert kitlib.folder_trust("claude", repo) is None and kitlib.folder_trust("grok", repo) is None     # 모르는 에이전트 · Grok 미설치
gh.mkdir()
assert kitlib.folder_trust("grok", repo) is False and not (gh / "trusted_folders.toml").exists()     # 묻기만 하면 쓰지 않는다
# 1) 자동 라우팅이 grok을 골랐는데 신뢰가 없고 등록 설정도 없다 → 쿨다운에 넣고 다시 고른다
real_route = routing.route
def fake_route(repo_, cfg_, tid, tasks, mode="new", **kw):
    ag = "claude" if "grok" in routing.read_cooldowns(repo_) else "grok"
    return {"key": f"{ag}-x", "agent": ag, "model": "m-" + ag, "effort": None, "difficulty": 3.0, "score": 0, "why": [], "reasons": [], "alts": [], "tags": [], "critical": False}
routing.route = fake_route
routing.describe = lambda dec: dec["key"]
kp = Path("orchestration/kit.yaml"); import yaml
def setcfg(auto):
    d = yaml.safe_load(kp.read_text(encoding="utf-8")); d.setdefault("flow", {})["auto_trust"] = auto
    kp.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")
with open(kitlib.tasks_path(repo, cfg), "a", encoding="utf-8") as fh:
    fh.write('- {id: X-TR, title: 신뢰 시험, layer: L2, module: api, branch: req/X-TR, base: int/api, deps: [], write_scope: [api/tr/], acceptance: "t", guarantees: ["t"], out_of_scope: ["x"], status: ready}\n')
setcfg([])
rc = launch.main(["--force", "X-TR"])
row = store.dispatch_rows(repo)[-1]
cd = routing.read_cooldowns(repo)
assert rc == 0 and row["did"] == "ctx_tr1" and row["agent"] == "claude", row
assert "grok" in cd and cd["grok"]["reason"].startswith(kitlib.TRUST_REASON) and not (gh / "trusted_folders.toml").exists()
print("SKIP-OK")
# 2) flow.auto_trust에 grok이 있으면 등록하고(저장소 루트 기준) 쿨다운을 푼 뒤 grok으로 띄운다
setcfg(["grok"])
rc = launch.main(["--force", "X-TR"])
row = store.dispatch_rows(repo)[-1]
txt = (gh / "trusted_folders.toml").read_text(encoding="utf-8")
assert rc == 0 and row["agent"] == "grok" and "grok" not in routing.read_cooldowns(repo), (row, routing.read_cooldowns(repo))
assert f'[folders."{root}"]' in txt and txt.count("trusted = true") == 1 and kitlib.folder_trust("grok", repo) is True
kitlib.folder_trust("grok", repo, add=True); assert (gh / "trusted_folders.toml").read_text(encoding="utf-8") == txt   # 두 번 넣지 않는다
# 사용자가 거절로 적어 둔 폴더는 덮지 않는다
(gh / "trusted_folders.toml").write_text(f'[folders."{root}"]\ntrusted = false\n', encoding="utf-8")
assert kitlib.folder_trust("grok", repo, add=True) is False and "trusted = true" not in (gh / "trusted_folders.toml").read_text(encoding="utf-8")
print("ADD-OK")
routing.route = real_route
# 3) drive: Orca의 '신뢰 확인 창에서 시작 못 함' 메일 → 그 워커를 세우고 에이전트 쿨다운 · 다시 투입 요청(판단 세션에 넘기지 않는다)
setcfg([])
routing.write_cooldown(repo, "grok", 0)
did = store.dispatch_rows(repo)[-1]["did"]
mail = {"id": "msg_tr", "type": "escalation", "subject": "Worker needs a person before it can start",
        "body": f'Worker term_x needs a person before it can start task "X-TR": its agent is showing a workspace trust prompt. ... `orchestration worker-stop --dispatch {did}`.'}
assert drive._trust_stall(mail) == did
assert drive._trust_stall(dict(mail, body="its agent is showing a permission prompt")) is None and drive._trust_stall(dict(mail, type="status")) is None
calls = []
drive.orca = lambda args, timeout=60: (calls.append(args), {"ok": True})[1]
rq = routing.state_dir(repo) / "drive" / "requests.jsonl"; rq.unlink(missing_ok=True)
logs = []
assert drive._trust_reroute(repo, cfg, did, rq, "", logs.append) is True
reqs = [json.loads(x) for x in rq.read_text(encoding="utf-8").splitlines()]
assert ["orchestration", "worker-stop", "--dispatch", did] in calls and reqs[0] == {"launch": ["X-TR"]} and "issue" in reqs[1]
assert routing.read_cooldowns(repo)["grok"]["reason"].startswith(kitlib.TRUST_REASON) and did in drive._handled_dids(repo) and logs[0].startswith("[자동] X-TR: grok")
drive.orca = lambda args, timeout=60: {"ok": False}
assert drive._trust_reroute(repo, cfg, did, rq, "", logs.append) is False and drive._trust_reroute(repo, cfg, "ctx_none", rq, "", logs.append) is False
rq.unlink(); routing.write_cooldown(repo, "grok", 0)
print("STALL-OK")
PY
)
check "launch: 신뢰 폴더가 아닌 에이전트(grok)는 자동 라우팅에서 빼고 쿨다운 → 다른 구독으로(신뢰 목록은 건드리지 않는다)" grep -q SKIP-OK <<<"$tr"
check "launch: flow.auto_trust에 있으면 저장소 루트를 신뢰 목록에 등록하고 쿨다운을 푼다 · 거절로 적힌 폴더는 덮지 않는다" grep -q ADD-OK <<<"$tr"
check "drive: 신뢰 확인 창에서 멈춘 워커는 기다리지 않고 세운 뒤 에이전트 쿨다운 · 다시 투입 요청(판단 세션 없이)" grep -q STALL-OK <<<"$tr"
eo2=$(python3 - "$T" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import routing, advance
P = advance.pretest_tried
assert P(["new"]) == 0 and P(["new", "retry"]) == 1 and P(["new", "retry", "retry"]) == 2
assert P(["new", "review", "retry"]) == 0 and P(["new", "review", "retry", "retry"]) == 1   # 검토 바로 뒤의 보완은 검토 지적 때문
assert P(["new", "retry", "review", "retry", "review", "retry", "retry", "retry"]) == 2
m = {"efforts": ["medium", "xhigh"], "model": "x"}
assert routing.pick_effort(m, 5, "balanced", 4, "medium", "high")[0] == "medium"    # high를 못 받는 모델: 상한 위(xhigh)가 아니라 범위 안(medium)
assert routing.pick_effort(m, 5, "balanced", 4, "medium", None)[0] == "xhigh"
assert routing.pick_effort({"model_by_effort": {"medium": "a", "xhigh": "b"}}, 5, "balanced", 4, "medium", "high")[1:] == ("a", "medium")
assert routing.pick_effort({"efforts": ["low", "xhigh"], "model": "x"}, 3, "balanced", 4, "medium", "high")[0] == "xhigh"   # 범위 안에 받는 값이 없으면 하한 쪽
print("CAP2-OK")
PY
)
check "routing: 모델이 받는 effort가 드물어도 첫 시도 상한을 넘겨 고르지 않는다" bash -c 'grep -q CAP2-OK <<<"$0"' "$eo2"
rm -f v17-inbox.json; git worktree remove --force "$W/wt-pt" >/dev/null 2>&1; git branch -D req/X-PT >/dev/null 2>&1

# 7-10) v0.18.0: 상태 저장소(SQLite) — DB가 원본, 텍스트 파일은 내보내기(사람이 고치면 들여온다)
so=$(python3 $T/store.py status 2>&1)
check "store: kit.db가 생기고 Git에는 넣지 않으며 표마다 파일과 일치" bash -c 'test -f orchestration/state/kit.db && git check-ignore -q orchestration/state/kit.db && test "$(grep -c "파일과 일치" <<<"$0")" = 5' "$so"
cat >> orchestration/tasks.yaml <<'YAML'
# 사람이 단 주석: 이 줄은 status를 바꿔도 남아야 한다
- {id: X-DB1, title: "저장소 시험, hold: 글자", layer: L2, module: api, branch: req/X-DB1, base: int/api, deps: [], write_scope: [api/], acceptance: "d", guarantees: ["d"], out_of_scope: ["x"], status: todo}   # 줄 끝 주석
- {id: X-DB2, title: 여러 줄 값, layer: L2, module: api, branch: req/X-DB2, base: int/api, deps: [], write_scope: [api/], acceptance: "첫 줄
     둘째 줄", guarantees: ["d"], out_of_scope: ["x"], status: todo}
YAML
python3 $T/task_status.py X-DB1 ready --hold "범위 결정 대기" >/dev/null 2>&1; python3 $T/task_status.py X-DB1 --unhold >/dev/null 2>&1
check "store: 손으로 더한 작업을 들여오고, status·hold 변경은 그 줄만 고쳐 주석·서식을 지킨다" bash -c '
grep -q "^# 사람이 단 주석" orchestration/tasks.yaml && grep -q "^- {id: X-DB1, title: \"저장소 시험, hold: 글자\".*status: ready}   # 줄 끝 주석$" orchestration/tasks.yaml &&
python3 -c "
import sys, yaml; sys.path.insert(0, \"$0\"); import kitlib
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo); t = kitlib.all_tasks(repo, cfg)[1]
f = {x[\"id\"]: x for x in yaml.safe_load(open(\"orchestration/tasks.yaml\"))[\"tasks\"]}
assert t[\"X-DB1\"][\"status\"] == \"ready\" and \"hold\" not in t[\"X-DB1\"] and t[\"X-DB1\"] == f[\"X-DB1\"], t[\"X-DB1\"]"' "$T"
python3 $T/task_status.py X-DB2 ready >/dev/null 2>&1; db2rc=$?
check "store: 줄 단위로 못 고치는 항목(여러 줄 값)도 DB에서 바꾸고 파일을 통째 다시 쓴다(다른 작업·ID는 그대로)" bash -c '
test "$1" = 0 && python3 -c "
import sys, yaml; sys.path.insert(0, \"$0\"); import kitlib
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo); t = kitlib.all_tasks(repo, cfg)[1]
f = {x[\"id\"]: x for x in yaml.safe_load(open(\"orchestration/tasks.yaml\"))[\"tasks\"]}
assert t[\"X-DB2\"][\"status\"] == \"ready\" and t[\"X-DB2\"][\"acceptance\"] == \"첫 줄 둘째 줄\", t[\"X-DB2\"]
assert set(f) == {k for k, v in t.items()} - set(kitlib.load_archive(repo, cfg) and [x[\"id\"] for x in kitlib.load_archive(repo, cfg)] or []) or set(f) <= set(t)
assert f[\"X-DB1\"][\"status\"] == \"ready\" and f[\"X-DB2\"] == t[\"X-DB2\"]"' "$T" "$db2rc"
for i in 1 2 3 4 5 6; do printf -- '- {id: X-PAR%s, title: 동시 %s, layer: L2, module: api, branch: req/X-PAR%s, base: int/api, deps: [], write_scope: [api/], acceptance: "p", guarantees: ["p"], out_of_scope: ["x"], status: todo}\n' $i $i $i >> orchestration/tasks.yaml; done
for i in 1 2 3 4 5 6; do python3 $T/task_status.py X-PAR$i ready >/dev/null 2>&1 & done; wait
check "store: 여러 프로세스가 동시에 다른 작업의 status를 바꿔도 모두 반영되고 파일이 깨지지 않는다" python3 -c "
import sys, yaml; sys.path.insert(0, '$T'); import kitlib
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo); t = kitlib.all_tasks(repo, cfg)[1]
f = {x['id']: x for x in yaml.safe_load(open('orchestration/tasks.yaml'))['tasks']}
assert all(t[f'X-PAR{i}']['status'] == 'ready' and f[f'X-PAR{i}']['status'] == 'ready' for i in range(1, 7)), [t[f'X-PAR{i}']['status'] for i in range(1, 7)]"
do=$(python3 - "$T" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import gate, kitlib, routing, store
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
tasks = kitlib.all_tasks(repo, cfg)[1]
rows = routing.read_dispatch(repo, set(tasks))
assert rows and [r["n"] for r in rows] == sorted(r["n"] for r in rows) and len({r["n"] for r in rows}) == len(rows)
n0 = len(rows)
# 판정은 dispatch ID로 묶는다: 검토 투입과 같은 초에 적힌 판정이라도 그 투입의 것이면 통과, 다른 투입의 것이면 아니다
store.add_dispatch(repo, title="X-DB1-RV", otid="task_db1", did="ctx_db1_rv", name="x-db1-rv", ts="2026-11-30 12:00:00", agent="codex", model="gpt", effort="high")
assert len(routing.read_dispatch(repo, set(tasks))) == n0 + 1
store.add_feedback(repo, "2026-11-30 12:00:00", "X-DB1", 1.0, "다른 투입의 판정", "", did="ctx_other")
ok, why = gate.review_passed(repo, cfg, tasks, "X-DB1"); assert not ok and "판정 기록 없음" in why, (ok, why)
store.add_feedback(repo, "2026-11-30 12:00:00", "X-DB1", 1.0, "이 검토의 판정", "", did="ctx_db1_rv")
assert gate.review_passed(repo, cfg, tasks, "X-DB1") == (True, "")
fb = [f for f in routing.read_feedback(repo) if f["kit_id"] == "X-DB1"]
assert [f["did"] for f in fb] == ["ctx_other", "ctx_db1_rv"]
print("LINK-OK")
# DB를 지우고 텍스트 파일에서 다시 만든다(새로 clone한 저장소와 같다)
before = (len(kitlib.all_tasks(repo, cfg)[1]), len(store.dispatch_rows(repo)), len(store.feedback_rows(repo)), len(store.switch_rows(repo)))
store.rebuild(repo, cfg)
after = (len(kitlib.all_tasks(repo, cfg)[1]), len(store.dispatch_rows(repo)), len(store.feedback_rows(repo)), len(store.switch_rows(repo)))
assert before == after and before[0] > 5 and before[1] > 5, (before, after)
assert [f["did"] for f in routing.read_feedback(repo) if f["kit_id"] == "X-DB1"] == ["ctx_other", "ctx_db1_rv"]
print("REBUILD-OK")
PY
)
check "store: 투입 순서는 행 번호 · 검토 판정은 dispatch ID로 묶인다(같은 초라도) · DB를 지워도 텍스트 파일에서 그대로 다시 만든다" bash -c 'grep -q LINK-OK <<<"$0" && grep -q REBUILD-OK <<<"$0"' "$do"

# 7-11) v0.18.1: 상태 저장소 보강 — 파일 유실·쓰기 실패·스레드·경로·줄바꿈
sr=$(python3 - "$T" <<'PY'
import os, sys, threading, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import kitlib, store
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
tp = kitlib.tasks_path(repo, cfg)
n0 = len(kitlib.all_tasks(repo, cfg)[0]["tasks"]); keep = tp.read_text(encoding="utf-8")
# 1) tasks.yaml이 사라지면 DB를 비우지 않고 멈춘다. export가 DB에서 되살린다
tp.unlink()
try:
    kitlib.all_tasks(repo, cfg); raise AssertionError("멈추지 않았다")
except SystemExit as e:
    assert "store.py export" in str(e), e
assert store.conn(repo).execute("SELECT COUNT(*) FROM tasks WHERE archived=0").fetchone()[0] == n0
store.export(repo, cfg)
assert len(kitlib.all_tasks(repo, cfg)[0]["tasks"]) == n0 and tp.is_file()
tp.write_text(keep, encoding="utf-8"); kitlib.all_tasks(repo, cfg)
print("LOST-OK")
# 2) 파일을 못 쓰면 DB도 되돌린다(DB만 바뀌고 파일은 그대로인 채 '일치'로 남지 않는다)
real = store._write
def boom(p, text, expect=False): raise OSError("disk full")
store._write = boom
try:
    store.set_status(repo, cfg, "X-DB1", "merged"); raise AssertionError("오류가 나지 않았다")
except OSError:
    pass
finally:
    store._write = real
assert kitlib.all_tasks(repo, cfg)[1]["X-DB1"]["status"] == "ready" and tp.read_text(encoding="utf-8") == keep
assert not store._stale(store.conn(repo), tp)
print("ROLLBACK-OK")
# 3) 같은 프로세스의 스레드끼리도 잠금이 서로를 막는다(재진입은 같은 스레드만)
inside, over = [0], [0]
def work():
    for _ in range(30):
        with kitlib.locked(repo):
            with kitlib.locked(repo):
                inside[0] += 1
                over[0] += inside[0] > 1
                time.sleep(0.0005)
                inside[0] -= 1
ts = [threading.Thread(target=work) for _ in range(4)]
[t.start() for t in ts]; [t.join() for t in ts]
assert over[0] == 0, over
print("THREAD-OK")
# 4) 상대·절대 경로를 섞어 불러도 연결·해시 기록이 하나다
os.chdir(repo)
store.dispatch_rows(Path(".")); store.dispatch_rows(Path(repo).resolve())
keys = [k for (k,) in store.conn(repo).execute("SELECT key FROM meta WHERE key LIKE 'sha:%dispatch.tsv'")]
assert keys == ["sha:orchestration/state/dispatch.tsv"], keys
assert store.conn(Path(".")) is store.conn(Path(repo).resolve())
print("PATH-OK")
# 5) 줄바꿈·탭이 든 칸이 줄을 찢지 않는다(다시 들여와도 category·did가 남는다) · 접두 검색의 _는 글자 그대로
store.add_feedback(repo, "2026-11-30 13:00:00", "X-DB2", 0.0, "첫 줄\n둘째\t줄", "scope", did="ctx_nl1")
store.add_event(repo, {"ts": "t", "kind": "advXreview", "task": "X-DB2"})
store.rebuild(repo, cfg)
f = [x for x in store.feedback_rows(repo) if x["did"] == "ctx_nl1"]
assert len(f) == 1 and f[0]["category"] == "scope" and f[0]["note"] == "첫 줄 둘째 줄", f
assert not [e for e in store.events(repo, "adv_") if e.get("kind") == "advXreview"]
print("CELL-OK")
# 6) 여러 줄 값은 줄 단위로 못 고쳐 통째 다시 쓴다(실제로 그 길을 탄다) · 날짜·숫자 키가 DB를 거쳐도 그대로다
import datetime, yaml
with open(tp, "a", encoding="utf-8") as fh:
    fh.write('- {id: X-DB3, title: 값 보존, layer: L2, module: api, branch: req/X-DB3, base: int/api, deps: [], write_scope: [api/], acceptance: "d", guarantees: ["d"], out_of_scope: ["x"], status: todo, due: 2026-12-01, map: {1: a, "1": b}}\n')
calls = []
realw = store._write_tasks_file
store._write_tasks_file = lambda *a: (calls.append(1), realw(*a))[1]
ok, why = store.update_task(repo, cfg, "X-DB2", {"acceptance": "한 줄로 바꿈"})
store._write_tasks_file = realw
assert ok and calls == [1], (ok, why, calls)
t = kitlib.all_tasks(repo, cfg)[1]
f = {x["id"]: x for x in yaml.safe_load(open(tp, encoding="utf-8"))["tasks"]}
assert f == {k: v for k, v in t.items() if k in f} and len(f) == n0 + 1 and f["X-DB2"]["acceptance"] == "한 줄로 바꿈"
assert t["X-DB3"]["due"] == datetime.date(2026, 12, 1) and t["X-DB3"]["map"] == {1: "a", "1": "b"} and f["X-DB3"] == t["X-DB3"], t["X-DB3"]
print("REGEN-OK")
# 7) 같은 ID가 둘인 파일은 고치지 않는다(통째 다시 쓰면 한쪽 정의가 사라진다)
good = tp.read_text(encoding="utf-8")
with open(tp, "a", encoding="utf-8") as fh:
    fh.write('- {id: X-DB3, title: 겹친 ID, layer: L2, module: api, branch: req/X-DB3b, base: int/api, deps: [], write_scope: [api/], acceptance: "d", guarantees: ["d"], out_of_scope: ["x"], status: todo}\n')
dupt = tp.read_text(encoding="utf-8")
try:
    store.set_status(repo, cfg, "X-DB1", "merged"); raise AssertionError("겹친 ID인데 고쳤다")
except SystemExit as e:
    assert "X-DB3" in str(e), e
assert tp.read_text(encoding="utf-8") == dupt
tp.write_text(good, encoding="utf-8")
# 8) 들여오는 사이에 파일이 또 바뀌면 그 내용은 '맞춤'으로 적히지 않는다(다음 읽기 때 들여온다)
realp = store._parse_tasks
def edit_during(raw):
    out = realp(raw)
    if raw is not None and b"X-LATE" not in raw and Path(tp).read_bytes() == raw:
        with open(tp, "a", encoding="utf-8") as fh:
            fh.write('- {id: X-LATE, title: 늦게 더함, layer: L2, module: api, branch: req/X-LATE, base: int/api, deps: [], write_scope: [api/], acceptance: "d", guarantees: ["d"], out_of_scope: ["x"], status: todo}\n')
    return out
with open(tp, "a", encoding="utf-8") as fh:
    fh.write("# 한 줄 주석\n")
store._parse_tasks = edit_during
first = kitlib.all_tasks(repo, cfg)[1]
store._parse_tasks = realp
assert "X-LATE" not in first and "X-LATE" in kitlib.all_tasks(repo, cfg)[1]
# 9) 다른 작업 파일 설정으로 읽고 돌아와도 제 파일의 작업을 본다
other = Path(repo) / "orchestration" / "other-tasks.yaml"
other.write_text("tasks:\n- {id: OTHER-1, title: o, status: todo}\n", encoding="utf-8")
cfg2 = dict(cfg, paths=dict(cfg.get("paths") or {}, tasks="orchestration/other-tasks.yaml"))
assert list(store.all_tasks(repo, cfg2)[1]) [:1] == ["OTHER-1"] or "OTHER-1" in store.all_tasks(repo, cfg2)[1]
assert "X-DB1" in store.all_tasks(repo, cfg)[1] and "OTHER-1" not in store.all_tasks(repo, cfg)[1]
other.unlink()
print("GUARD-OK")
# 10) 옛 판 도구가 파일에 바로 덧붙인 줄도 빠지지 않고 제 순서로 들어온다 · 끝 줄바꿈 없는 파일에 줄이 붙지 않는다
dp = Path(repo) / "orchestration" / "state" / "dispatch.tsv"
n1 = len(store.dispatch_rows(repo))
with open(dp, "a", encoding="utf-8") as fh:
    fh.write("X-OLD\ttask_old\tctx_old\tx-old\t2026-11-30 14:00:00\tclaude\tm\thigh")   # 줄바꿈 없이 끝남
store.add_dispatch(repo, title="X-NEW", otid="task_new", did="ctx_new", name="x-new", ts="2026-11-30 14:00:01")
rows = store.dispatch_rows(repo)
assert [r["did"] for r in rows[-2:]] == ["ctx_old", "ctx_new"] and len(rows) == n1 + 2, [r["did"] for r in rows[-3:]]
assert dp.read_text(encoding="utf-8").splitlines()[-2].startswith("X-OLD\t") and not store._stale(store.conn(repo), dp)
# 11) 쓰기 직전에 사람이 저장했으면 덮지 않고, 그 내용을 들여와 다시 고친다
import task_status
reals = task_status._set_field
hit = []
def set_then_human(txt, *a):
    if not hit:
        hit.append(1)
        with open(tp, "a", encoding="utf-8") as fh:
            fh.write("# 사람이 그 사이에 단 주석\n")
    return reals(txt, *a)
task_status._set_field = set_then_human
ok, _ = store.set_status(repo, cfg, "X-DB1", "running")
task_status._set_field = reals
txt = tp.read_text(encoding="utf-8")
assert ok and "# 사람이 그 사이에 단 주석" in txt and kitlib.all_tasks(repo, cfg)[1]["X-DB1"]["status"] == "running" and not store._stale(store.conn(repo), tp)
# 12) 강제 종료: 파일을 쓰기 전에 죽으면 DB도 그대로, 파일을 쓴 뒤 COMMIT 전에 죽으면 파일 내용을 들여온다(어느 쪽이든 DB와 파일이 같다)
import subprocess
code = """
import os, signal, sys
sys.path.insert(0, sys.argv[1]); import kitlib, store
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
real = store._write
def die(p, text, expect=False):
    if sys.argv[2] == "after":
        real(p, text, expect)
    os.kill(os.getpid(), signal.SIGKILL)
store._write = die
store.set_status(repo, cfg, "X-DB1", sys.argv[3])
"""
for when, val, want in (("before", "merged", "running"), ("after", "review", "review")):
    r = subprocess.run([sys.executable, "-c", code, sys.argv[1], when, val], cwd=repo)
    assert r.returncode == -9, r.returncode
    got = kitlib.all_tasks(repo, cfg)[1]["X-DB1"]["status"]
    f = {x["id"]: x for x in yaml.safe_load(open(tp, encoding="utf-8"))["tasks"]}
    assert got == want == f["X-DB1"]["status"] and not store._stale(store.conn(repo), tp), (when, got, f["X-DB1"]["status"])
# 13) 미리 보기는 들여올 것이 있어도 잠금 파일을 만들지 않는다
with open(tp, "a", encoding="utf-8") as fh:
    fh.write("# 미리 보기 전에 고침\n")
lk = Path(repo) / "orchestration" / "state" / ".state.lock"
lk.unlink(missing_ok=True)
r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import kitlib; kitlib.set_dry(True); r = kitlib.repo_root(None); kitlib.all_tasks(r, kitlib.load_config(r))", sys.argv[1]], cwd=repo)
assert r.returncode == 0 and not lk.exists() and not store._stale(store.conn(repo), tp)
print("HARD-OK")
PY
)
check "store: 여러 줄 값은 통째 다시 쓰는 길을 실제로 타고, 날짜·숫자 키가 DB를 거쳐도 그대로다" grep -q REGEN-OK <<<"$sr"
check "store: 겹친 ID 파일은 고치지 않는다 · 들여오는 사이 바뀐 내용을 놓치지 않는다 · 작업 파일 설정이 바뀌면 다시 들여온다" grep -q GUARD-OK <<<"$sr"
check "store: 옛 판 도구가 덧붙인 줄을 놓치지 않는다 · 쓰기 직전 사람의 저장을 덮지 않는다 · 강제 종료 뒤에도 DB와 파일이 같다 · 미리 보기는 잠금 파일을 만들지 않는다" grep -q HARD-OK <<<"$sr"
check "store: tasks.yaml이 사라지면 DB를 비우지 않고 멈추고 export가 DB에서 되살린다" grep -q LOST-OK <<<"$sr"
check "store: 파일을 못 쓰면 DB 변경도 되돌린다(DB와 파일이 어긋난 채 '일치'로 남지 않는다)" grep -q ROLLBACK-OK <<<"$sr"
check "잠금: 같은 프로세스의 다른 스레드도 기다린다(재진입은 같은 스레드만)" grep -q THREAD-OK <<<"$sr"
check "store: 상대·절대 경로를 섞어 불러도 연결·해시 기록은 하나다" grep -q PATH-OK <<<"$sr"
check "store: 줄바꿈·탭이 든 칸이 TSV 줄을 찢지 않는다 · 이력 접두 검색의 _는 글자 그대로" grep -q CELL-OK <<<"$sr"
check "drive: 런타임 상태 목록에 kit.db·-wal·-shm이 있다(.gitignore가 옛 판이어도 DB를 커밋하지 않는다)" python3 -c "
import sys; sys.path.insert(0, '$T'); import drive
assert all(f'orchestration/state/kit.db{s}' in drive.RUNTIME_STATE for s in ('', '-wal', '-shm'))"

# v0.18.4: 여유 가점은 동점 근처에서만(기본 0.4, 페이스에 다가가면 줄어 0) · 한도 정보 없는 구독은 중간값 · 연속 실패는 가점으로 뒤집히지 않는다
r84=$(python3 - "$T" <<'PY'
import sys, time
sys.path.insert(0, sys.argv[1])
import routing
now = time.time()
def q(used, elapsed=0.4):
    quota = {"p": {"status": "ok", "windows": {"weekly": {"used": used, "minutes": 10080, "resets": now + (1 - elapsed) * 10080 * 60}}}}
    return routing.quota_effect({"agent": "p"}, {"p": {}}, quota, {}, now)[1]
assert routing.QUOTA_DEFAULT["headroom_bonus"] == 0.4
assert abs(q(0) - 0.4) < 1e-6 and 0.2 < q(40) < 0.3            # 페이스 이하는 남은 비율만큼
assert 0 < q(45) < q(40) and abs(q(50)) < 1e-6                  # 페이스를 앞설수록 줄어 pace_margin에서 0
assert q(51) < -0.4                                             # 그 뒤는 기존 벌점
ex, adj, why = routing.quota_effect({"agent": "x"}, {"x": {}}, {}, {}, now)
assert ex is None and abs(adj - 0.2) < 1e-6 and "한도 정보 없음" in why[0], (adj, why)
assert routing.quota_effect({"agent": "x"}, {"x": {}}, {}, {"routing": {"quota": {"enabled": False}}}, now)[1] == 0.0
m = {"agent": "a", "quality": 4, "speed": 3, "cost": 2, "strengths": []}
c = {"difficulty": 3.0, "tags": ["coding"], "critical": False, "reasons": []}
def sc(learned):
    ctx = {"objective": "balanced", "learned": learned, "running": {}, "usage": {}, "failed": set(), "avoid_agents": [], "avoid_keys": []}
    return routing.score("k", m, c, {}, ctx)[0]
b = routing.band(3.0)
base, bad, good = sc({}), sc({("k", b): (0, 4)}), sc({("k", b): (6, 6)})
assert base - bad > 1.2, (base, bad)       # 4번 연속 실패: 여유 가점 최대(0.4)·중간값(0.2)을 다 받아도 무이력 후보 아래
assert 0 < good - base <= 1.0, (base, good)
print("ROUTE84-OK")
PY
)
check "routing: 여유 가점 기본 0.4·페이스에 다가가면 0·한도 정보 없으면 중간값 · 연속 실패 벌점이 가점보다 크다" grep -q ROUTE84-OK <<<"$r84"

# v0.18.3: 적정 배치(right-sizing)·주간 여유 가점·저장소 경계 보강(kv_get 깨진 JSON 보호·export tasks_dup 초기화·dispatch 헤더 건너뜀·gate --plan 무잠금)
r83=$(python3 - "$T" <<'PY'
import json, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import kitlib, routing, store

repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
cat, _ = routing.load(repo)
cat = routing.apply_bench(cat)
pol = {"routing": {"enabled": True, "objective": "balanced", "agents": ["claude", "codex", "antigravity", "grok"],
                   "pool": {"work": ["claude-opus", "claude-sonnet", "codex-sol", "codex-terra", "agy-gemini-carbon", "agy-gemini-neon", "grok"]},
                   "quota": {"enabled": True, "headroom_bonus": 0.9}}}
# 1) 적정 배치 + 주간 여유 가점: 쉬운 작업(d=2)은 여유 있는 하위 모델(grok)로, 최상 작업(d=5)은 상위 모델(opus/sonnet)로
now = time.time()
q_today = {
    "claude": {"status": "ok", "windows": {"weekly": {"used": 3.0, "minutes": 10080, "resets": now + 5 * 86400},
                                           "fableWeekly": {"used": 5.0, "minutes": 10080, "resets": now + 5 * 86400}}},
    "codex": {"status": "ok", "windows": {"weekly": {"used": 37.0, "minutes": 10080, "resets": now + 4 * 86400}}},
    "antigravity": {"status": "ok", "windows": {}, "groups": {"Gemini Models": {"weekly": {"used": 85.0, "minutes": 10080, "resets": now + 3 * 86400}}}},
    "grok": {"status": "ok", "windows": {"weekly": {"used": 0.0, "minutes": 10080, "resets": now + 3 * 86400}}},
}
# 다중 주간 창(fableWeekly + weekly)은 여유 가점을 두 번 더하지 않는다
_, adj_fable, why_fable = routing.quota_effect(cat["models"]["claude-fable"], cat["agents"], q_today, pol, now=now)
assert 0.80 <= adj_fable <= 0.90 and any("주간 여유 95%" in w for w in why_fable), (adj_fable, why_fable)
disc = {a: {"bin": "/bin/true", "models": [m["model"] for m in cat["models"].values() if m["agent"] == a]} for a in ("claude", "codex", "antigravity", "grok")}
disc["codex"]["models"] = ["gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-luna"]   # 판을 묶는다: 최고점 모델이 바뀌면 상대 품질이 움직여 근소한 차(0.03)가 뒤집힌다
t_easy = {"T-E": {"id": "T-E", "title": "단순 유틸 구현", "layer": "L2", "write_scope": ["src/u.py"], "acceptance": "함수 구현과 단위 테스트", "deps": []}}
t_hard = {"T-H": {"id": "T-H", "title": "분산 트랜잭션 프로토콜 아키텍처 통합 구현", "layer": "L2", "write_scope": ["src/a.py", "src/b.py", "contracts/c.py"],
                  "acceptance": "동시성·경합·보안 계약 검증 및 성능 최적화 통합", "deps": ["D1", "D2", "D3"], "perf": True}}
with tempfile.TemporaryDirectory() as rtmp:   # 앞 시험의 쿨다운·실적 없이 순수 라우팅 점수만 본다
    d_easy = routing.route(Path(rtmp), cfg, "T-E", t_easy, "new", live_dids=set(), catalog=cat, pol=pol, disc=disc, quota=q_today, jev_net=False)
    d_hard = routing.route(Path(rtmp), cfg, "T-H", t_hard, "new", live_dids=set(), catalog=cat, pol=pol, disc=disc, quota=q_today, jev_net=False)
assert d_easy["key"] == "grok", d_easy
assert d_hard["key"] in ("claude-opus", "claude-sonnet"), d_hard
# coding 태그는 특화 가점에 들어가지 않는다
c_code = {"difficulty": 3.0, "tags": ["coding"], "critical": False, "reasons": []}
ctx0 = {"objective": "balanced", "learned": {}, "running": {}, "usage": {}, "failed": set(), "avoid_agents": [], "avoid_keys": []}
_, why_code = routing.score("codex-sol", cat["models"]["codex-sol"], c_code, pol, ctx0)
assert not any("강점" in w for w in why_code), why_code
print("ROUTE83-OK")

# 2) kv_get: 깨진 JSON 파일은 DB의 기존 상태를 지우지 않는다
store.kv_set(repo, "drive", {"active": "ctx_keep", "n": 7})
dp = Path(repo) / "orchestration" / "state" / "drive.json"
dp.write_text('{"active": "ctx_keep",}', encoding="utf-8")
got = store.kv_get(repo, "drive", {})
assert got.get("active") == "ctx_keep" and got.get("n") == 7, got
store.kv_set(repo, "drive", {"active": None, "n": 7})

# 3) _parse_dispatch: 헤더 줄은 행으로 세지 않는다 · export는 tasks_dup을 비운다
assert store._parse_dispatch("task_id\torca_task\tdispatch\tworktree\tstarted") is None
tp = kitlib.tasks_path(repo, cfg)
c = store.conn(repo)
store._set_meta(c, "tasks_dup", "X-DUP")
store.export(repo, cfg)
assert store._meta(c, "tasks_dup") == "", store._meta(c, "tasks_dup")
print("STORE83-OK")

# 4) gate.py --plan 은 들여올 것이 있어도 잠금 파일을 만들지 않는다
with open(tp, "a", encoding="utf-8") as fh:
    fh.write("# plan 무잠금 확인\n")
lk = Path(repo) / "orchestration" / "state" / ".state.lock"
lk.unlink(missing_ok=True)
r = subprocess.run([sys.executable, str(Path(sys.argv[1]) / "gate.py"), "--plan", "--repo", str(repo)], capture_output=True, text=True)
assert r.returncode == 0 and not lk.exists(), (r.returncode, lk.exists(), r.stderr)
print("PLANLOCK-OK")
PY
)
check "v0.18.3 라우팅: 쉬운 일은 여유 하위 모델(grok)·최상 난이도는 상위 모델(claude)·다중 창 여유 가점 단일 적용·coding 편향 제거" grep -q ROUTE83-OK <<<"$r83"
check "v0.18.3 저장소: 깨진 drive.json이 DB 상태를 지우지 않음 · export가 tasks_dup을 초기화 · dispatch 헤더 행 제외" grep -q STORE83-OK <<<"$r83"
check "v0.18.3 gate --plan: 들여올 것이 있어도 잠금 파일을 만들지 않는다" grep -q PLANLOCK-OK <<<"$r83"

# v0.19.0: 역할별 모델·effort 설정(setup.py) — 기본 auto · 주석 보존 · 되돌리기 · 라우팅이 역할별 고정·effort 범위를 따른다
check "setup: 날짜처럼 생긴 모델 키도 문자열로 적고, 따옴표가 든 옆 항목은 그대로 둔다" python3 - "$T" <<'PYQUOTE'
import sys, yaml
sys.path.insert(0, sys.argv[1])
import setup
path = ["routing", "pin", "work"]
for value in ("2026-12-01", "-2", "0x10", "-", "null"):
    new = setup._edit("routing:\n  pin:\n    review: abc", path, value)
    assert yaml.safe_load(new)["routing"]["pin"]["work"] == value
new = setup._edit("routing: {pin: {note: 'don''t: change'}}", path, "new")
assert yaml.safe_load(new)["routing"]["pin"] == {"note": "don't: change", "work": "new"}
PYQUOTE
check "setup: 따옴표 붙은 키·값 안의 #·null 부모·빈 맵에서도 그 항목만 고친다" python3 - "$T" <<'PYMAP'
import sys, yaml
sys.path.insert(0, sys.argv[1])
import setup
path = ["routing", "pin", "work"]
text = """  routing:
     pin:backup: untouched
     'pin': {work: old}
"""
new = setup._edit(text, path, "new")
assert new == text.replace("work: old", "work: new")
text = 'routing:\n  pin:\n    work: "a\\" # b"  # keep'
assert setup._edit(text, path, "new") == "routing:\n  pin:\n    work: new  # keep"
for text in ("{}", "routing: {}", "routing: {pin: null}", "routing:\n   pin: null"):
    assert yaml.safe_load(setup._edit(text, path, "new")) == {"routing": {"pin": {"work": "new"}}}
    assert setup._edit(text, path, None, True) == text
text = "routing:\n  pin:\n    work: old  # keep"
new = setup._edit(text, path, None, True)
assert yaml.safe_load(new) == {"routing": {"pin": {}}} and "# keep" in new
PYMAP
check "setup: CRLF 줄 끝과 파일 끝(개행 유무)을 그대로 둔다" python3 - "$T" "$W/setup-crlf.yaml" <<'PYEOL'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import setup
p = Path(sys.argv[2])
for end in (b"", b"\r\n"):
    old = b"routing:\r\n   pin:\r\n      work: old" + end
    p.write_bytes(old)
    setup.edit_file(p, [(["routing", "pin", "work"], "new"), (["routing", "pin", "review"], "m")], False)
    assert p.read_bytes() == old.replace(b"work: old", b"work: new\r\n      review: m")
    setup.edit_file(p, [(["routing", "pin", "review"], None)], False)
    assert p.read_bytes() == old.replace(b"old", b"new")
PYEOL
check "setup: 동시에 여러 번 고쳐도 서로의 값을 잃지 않고, 파일 권한과 옆의 .tmp 파일을 건드리지 않는다" python3 - "$T" "$W/setup-race" <<'PYRACE'
import subprocess, sys, yaml
from pathlib import Path
root = Path(sys.argv[2])
o = root / "orchestration"
o.mkdir(parents=True)
p = o / "models.yaml"
p.write_text("routing: {}")
p.chmod(0o600)
(o / "models.yaml.tmp").write_text("existing")
(o / "kit.yaml").write_text("drive: {}")
procs = [subprocess.Popen([sys.executable, sys.argv[1] + "/setup.py", "--repo", str(root), "--set", arg])
         for arg in ("work.model=claude-opus", "review.min_effort=high", "objective=speed")]
assert [p.wait() for p in procs] == [0, 0, 0]
assert yaml.safe_load(p.read_text())["routing"] == {"pin": {"work": "claude-opus"}, "min_effort": {"review": "high"}, "objective": "speed"}
assert p.stat().st_mode & 0o777 == 0o600 and (o / "models.yaml.tmp").read_text() == "existing"
PYRACE
check "setup: 두 번째 파일이 거절되면 첫 번째 파일도 고치지 않는다" python3 - "$T" "$W/setup-refusal" <<'PYBATCH'
import subprocess, sys
from pathlib import Path
root = Path(sys.argv[2])
o = root / "orchestration"
o.mkdir(parents=True)
(o / "kit.yaml").write_text("drive: {judge: \n  {}}")
p = o / "models.yaml"
p.write_text("routing: {}")
cmd = [sys.executable, sys.argv[1] + "/setup.py", "--repo", str(root), "--set", "objective=speed", "--set", "judge.effort=high"]
assert subprocess.run(cmd).returncode and p.read_text() == "routing: {}"
PYBATCH
cp orchestration/kit.yaml "$W/setup-original.yaml"
cp orchestration/kit.yaml "$W/setup-custom.yaml"
python3 $T/setup.py --config "$W/setup-custom.yaml" --set judge.effort=low >/dev/null
check "setup --config: 지정한 파일만 고친다" bash -c 'cmp -s orchestration/kit.yaml "$1" && python3 -c "import sys,yaml; assert yaml.safe_load(open(sys.argv[1]))[\"drive\"][\"judge\"][\"effort\"] == \"low\"" "$2"' _ "$W/setup-original.yaml" "$W/setup-custom.yaml"
mkdir -p "$W/setup-preview/orchestration"
cp orchestration/kit.yaml "$W/setup-preview/orchestration/kit.yaml"
check "setup --dry-run: 판단 모델을 풀어도 프로젝트에 상태 파일을 만들지 않는다" bash -c 'python3 "$0/setup.py" --repo "$1" --set judge.model=claude-opus --dry-run && test ! -e "$1/orchestration/state"' "$T" "$W/setup-preview"
missing_policy=$(python3 $T/setup.py --repo "$W/setup-preview" --set objective=speed 2>&1); missing_rc=$?
check "setup: models.yaml이 없는 프로젝트에서 objective를 정하면 안내하고 끝난다(Traceback 없음)" bash -c 'test "$1" != 0 && grep -q "models.yaml이 없다" <<<"$2" && ! grep -q Traceback <<<"$2"' _ "$missing_rc" "$missing_policy"
check "setup --json: 고칠 때도 미리 볼 때도 JSON 문서 하나만 낸다" python3 - "$T" "$W/setup-race" <<'PYJSON'
import json, subprocess, sys
from pathlib import Path
cmd = [sys.executable, sys.argv[1] + "/setup.py", "--repo", sys.argv[2], "--set", "objective=economy", "--json"]
policy = Path(sys.argv[2], "orchestration/models.yaml")
before = policy.read_bytes()
assert json.loads(subprocess.check_output(cmd + ["--dry-run"]))["objective"] == "economy"
assert policy.read_bytes() == before
assert json.loads(subprocess.check_output(cmd))["objective"] == "economy"
assert policy.read_bytes() != before
PYJSON
check "setup: 같은 명령 안에서는 마지막 judge 지정이 이긴다(옛 설정 파일)" python3 - "$T" <<'PYLAST'
import sys
sys.path.insert(0, sys.argv[1])
import setup
_, edits, _, _ = setup.plan_changes(".", {}, {}, {}, [("judge.effort", "high"), ("judge.effort", "auto")])
assert dict((tuple(k), v) for k, v in edits)["drive", "judge", "effort"] == ""
PYLAST
check "setup: effort가 모델 ID에 들어가는 모델은 고칠 때마다 그 effort의 모델 ID로 맞춘다" python3 - "$T" "$W/setup-race" <<'PYJUDGE'
import json, subprocess, sys
cmd = [sys.executable, sys.argv[1] + "/setup.py", "--repo", sys.argv[2], "--json"]
for args, effort in [(["--set", "judge.effort=low", "--set", "judge.model=agy-gemini-neon"], "low"),
                     (["--set", "judge.effort=high"], "high")]:
    judge = json.loads(subprocess.check_output(cmd + args))["judge"]
    assert judge == {"model": "antigravity gemini-4-neon-" + effort, "effort": effort}
PYJUDGE
check "routing: 영어 역할 낱말은 낱말 단위로만 본다(airplane·planet은 기획이 아니다)" python3 - "$T" <<'PYROLE'
import sys
sys.path.insert(0, sys.argv[1])
import routing
for title, kind in [("Fix airplane wheel", "work"), ("Fix planet rendering", "work"),
                    ("Planning API migration", "plan"), ("Redesign API", "plan"),
                    ("Design and implement API", "work")]:
    assert routing.task_kind({"title": title}, {}, "new") == kind
PYROLE
wrong_target=$($KIT setup --target "$R" --repo "$W/setup-race" --set objective=economy 2>&1); wrong_rc=$?
check "kit setup: --target과 --repo를 함께 주면 도구를 부르기 전에 rc 2" test "$wrong_rc" = 2
$KIT status --target "$R" --unknown-option >/dev/null 2>&1; typo_rc=$?
check "kit status: 모르는 인자는 전처럼 rc 2" test "$typo_rc" = 2
cp orchestration/models.yaml "$W/models.s19.orig"; cp orchestration/kit.yaml "$W/kit.s19.orig"
python3 $T/setup.py --reset >/dev/null 2>&1   # 앞 시험들이 지운 키(min_effort.work 등)를 키트 기본값으로 채운 상태에서 시작한다
cp orchestration/models.yaml "$W/models.s19.yaml"; cp orchestration/kit.yaml "$W/kit.s19.yaml"
o=$(python3 $T/setup.py 2>&1)
check "setup: 기본은 auto로 보이고 아무것도 바꾸지 않는다" bash -c 'grep -q "기획 plan *auto" <<<"$0" && grep -q "구현 work *auto" <<<"$0" && cmp -s orchestration/models.yaml "$1"' "$o" "$W/models.s19.yaml"
o=$(python3 $T/setup.py --set work.model=claude-opus --set review.min_effort=high --set plan.min_effort=xhigh --dry-run 2>&1)
check "setup --dry-run: 바뀔 값을 알리고 파일은 그대로" bash -c 'grep -q "구현 model = claude-opus" <<<"$0" && cmp -s orchestration/models.yaml "$1"' "$o" "$W/models.s19.yaml"
o=$(python3 $T/setup.py --set work.model=nope 2>&1); rc=$?
check "setup: 카탈로그에 없는 모델 키·틀린 effort는 거절한다" bash -c '[ "$1" -ne 0 ] && grep -q "카탈로그에 없는" <<<"$0" && ! python3 '"$T"'/setup.py --set work.min_effort=ultra >/dev/null 2>&1' "$o" "$rc"
python3 $T/setup.py --set work.model=claude-opus --set review.model=codex-sol --set review.min_effort=high --set plan.model=claude-sonnet --set plan.min_effort=xhigh --set judge.model=claude-sonnet --set judge.effort=medium --set objective=economy >/dev/null 2>&1
r19=$(python3 - "$T" "$W/models.s19.yaml" "$W/kit.s19.yaml" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import kitlib, routing, yaml
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
old = Path(sys.argv[2]).read_text(encoding="utf-8"); new = (Path(repo) / routing.POLICY_REL).read_text(encoding="utf-8")
pol = yaml.safe_load(new)["routing"]
assert pol["pin"]["work"] == "claude-opus" and pol["pin"]["review"] == "codex-sol" and pol["pin"]["plan"] == "claude-sonnet", pol["pin"]
assert pol["min_effort"]["review"] == "high" and pol["min_effort"]["plan"] == "xhigh" and pol["objective"] == "economy", pol
# 주석 보존: 주석 줄은 하나도 사라지지 않고, 바뀐 줄의 뒤 주석도 남는다
oc = [l for l in old.splitlines() if l.strip().startswith("#")]; nc = [l for l in new.splitlines() if l.strip().startswith("#")]
assert oc == nc, "주석 줄이 바뀜"
assert any(l.strip().startswith("objective: economy") and "#" in l for l in new.splitlines())
assert any(l.strip().startswith("pin: {") and "#" in l for l in new.splitlines())
jd = cfg["drive"]["judge"]
jd0 = (yaml.safe_load(Path(sys.argv[3]).read_text(encoding="utf-8")).get("drive") or {}).get("judge") or {}
assert jd["agent"] == "claude" and jd["model"] and jd["effort"] == "medium" and jd.get("max_s") == jd0.get("max_s"), jd
print("SETUP-WRITE-OK")
# 라우팅: 구현은 pin.work, 기획(phase: plan·제목)은 pin.plan과 그 effort 하한, 검토는 pin.review
tasks = {"S-W": {"id": "S-W", "title": "주문 API 구현", "layer": "L2", "write_scope": ["src/a/"], "acceptance": "동작한다"},
         "S-P": {"id": "S-P", "title": "기획 (요구 정리)", "layer": "L0", "write_scope": ["docs/"], "acceptance": "문서화한다"},
         "S-P2": {"id": "S-P2", "title": "주문 API", "layer": "L2", "phase": "plan", "write_scope": ["docs/"], "acceptance": "문서화한다"},
         "S-D": {"id": "S-D", "title": "인증 설계와 구현", "layer": "L2", "write_scope": ["src/b/"], "acceptance": "동작한다"}}
cat, p2 = routing.load(repo)
real_cd = routing.read_cooldowns
routing.read_cooldowns = lambda r: {}          # 앞 시험이 남긴 쿨다운과 무관하게 본다
def rt(tid, mode="new"):
    return routing.route(repo, cfg, tid, tasks, mode, catalog=cat, pol=p2, quota={}, jev_net=False)
w, pl, pl2, d, rv, rw = rt("S-W"), rt("S-P"), rt("S-P2"), rt("S-D"), rt("S-W", "review"), rt("S-W", "retry")
assert w["key"] == "claude-opus" and w["kind"] == "work" and "pin.work" in w["why"], (w["key"], w["why"])
assert rw["key"] == "claude-opus" and rw["kind"] == "work", rw["key"]                      # 보완도 구현 역할
assert pl["kind"] == "plan" and pl["key"] == "claude-sonnet" and "pin.plan" in pl["why"], (pl["kind"], pl["key"])
assert pl2["kind"] == "plan" and pl2["key"] == "claude-sonnet"                              # phase: plan 명시
assert routing.EFFORTS.index(pl["effort"]) >= routing.EFFORTS.index("xhigh") or pl["effort"] is None, pl["effort"]
assert d["kind"] == "work" and d["key"] == "claude-opus"                                    # 제목에 '구현'이 있으면 구현
assert rv["kind"] == "review" and rv["key"] == "codex-sol" and routing.EFFORTS.index(rv["effort"]) >= 2, (rv["key"], rv["effort"])
# 기획에 값이 없으면 구현 값을 따른다 · 고정한 모델은 pool 밖이어도 후보다
p3 = {**p2, "routing": {**p2["routing"], "pin": {"work": "claude-haiku"}, "min_effort": {"work": "high"}, "pool": {"work": ["claude-opus"]}}}
x = routing.route(repo, cfg, "S-P", tasks, "new", catalog=cat, pol=p3, quota={}, jev_net=False)
assert x["kind"] == "plan" and x["key"] == "claude-haiku" and "pin.work" in x["why"], (x["key"], x["why"])
y = routing.route(repo, cfg, "S-W", tasks, "new", catalog=cat, pol={**p3, "routing": {**p3["routing"], "pin": {}}}, quota={}, jev_net=False)
assert y["key"] == "claude-opus", y["key"]
# 고정한 모델을 쓸 수 없으면(쿨다운) 그 투입만 자동으로 고른다
import time
routing.read_cooldowns = lambda r: {"claude": {"until": time.time() + 600, "reason": "시험"}}
z = rt("S-W")
assert z["key"] and z["agent"] != "claude" and "쿨다운" in z["excluded"]["claude-opus"], (z["key"], z["excluded"].get("claude-opus"))
routing.read_cooldowns = real_cd
print("SETUP-ROUTE-OK")
PY
)
check "setup --set: models.yaml·kit.yaml의 그 값만 바뀌고 주석은 그대로" grep -q SETUP-WRITE-OK <<<"$r19"
check "라우팅: 역할별 고정(pin.work·plan·review)과 effort 하한 · 기획은 값이 없으면 구현 값 · 고정 모델은 pool 밖이어도 후보 · 쿨다운이면 자동" grep -q SETUP-ROUTE-OK <<<"$r19"
python3 $T/setup.py --reset >/dev/null 2>&1
check "setup --reset: 처음 값으로 돌아간다(models.yaml은 바이트까지 같음, 판단 세션은 빈 값)" bash -c 'cmp -s orchestration/models.yaml "$0" && python3 -c "
import yaml,sys
a=yaml.safe_load(open(\"orchestration/kit.yaml\")); b=yaml.safe_load(open(sys.argv[1]))
ja={k:v for k,v in a[\"drive\"].pop(\"judge\").items() if v != \"\"}; jb={k:v for k,v in (b[\"drive\"].pop(\"judge\", None) or {}).items() if v != \"\"}
assert a==b and ja==jb, (ja, jb)" "$1"' "$W/models.s19.yaml" "$W/kit.s19.yaml"
# 옛 설치본 꼴(min_effort·max_first_effort·pin·drive.judge 없음)에도 값을 넣는다
python3 - <<'PY'
import re
m = open("orchestration/models.yaml", encoding="utf-8").read()
m = re.sub(r"  min_effort:\n    work: \w+\n", "", m); m = re.sub(r"  max_first_effort:.*\n    work: \w+\n", "", m); m = re.sub(r"  pin: \{\}.*\n", "", m)
open("orchestration/models.yaml", "w", encoding="utf-8").write(m)
k = open("orchestration/kit.yaml", encoding="utf-8").read()
open("orchestration/kit.yaml", "w", encoding="utf-8").write(re.sub(r"  judge: .*\n", "", k))
PY
python3 $T/setup.py --set review.model=codex-sol --set work.min_effort=high --set judge.model=claude-opus --set judge.effort=low >/dev/null 2>&1
check "setup: 키가 없는 옛 설정 파일에도 블록을 더해 넣는다" python3 -c "
import yaml
r=yaml.safe_load(open('orchestration/models.yaml'))['routing']; j=yaml.safe_load(open('orchestration/kit.yaml'))['drive']['judge']
assert r['pin']=={'review':'codex-sol'} and r['min_effort']=={'work':'high'} and j['agent']=='claude' and j['effort']=='low' and j['model'], (r.get('pin'), j)"
o=$($KIT setup --target . --json 2>&1)
check "kit.py setup: 대상의 setup.py로 넘긴다(--json)" python3 -c "
import json,sys
d=json.loads(sys.argv[1]); assert d['review']['model']=='codex-sol' and d['work']['min_effort']=='high', d" "$o"
cp "$W/models.s19.orig" orchestration/models.yaml; cp "$W/kit.s19.orig" orchestration/kit.yaml

# v0.16 시험 뒤 원상 복구 (뒤 대시보드 시험이 이전 상태를 그대로 쓰게)
cp "$W/v16-bak/kit.yaml" orchestration/kit.yaml
cp "$W/v16-bak/tasks.yaml" orchestration/tasks.yaml
cp "$W/v16-bak/dispatch.tsv" orchestration/state/dispatch.tsv
cp "$W/v16-bak/issues.md" orchestration/state/issues.md
if [ -f "$W/v16-bak/route_feedback.tsv" ]; then cp "$W/v16-bak/route_feedback.tsv" orchestration/state/route_feedback.tsv; fi
if [ -f "$W/v16-bak/events.jsonl" ]; then cp "$W/v16-bak/events.jsonl" orchestration/state/events.jsonl; else rm -f orchestration/state/events.jsonl; fi
rm -rf orchestration/state/drive orchestration/state/drive.json orchestration/specs/X-PC2.extra.md orchestration/specs/X-CE.md orchestration/specs/X-CE.review.md
git branch -f int/api "$v16_api_base"
git branch -D req/X-PA req/X-PB1 req/X-PB2 req/X-PC1 req/X-PC2 req/X-RD 2>/dev/null || true
git add -A && git commit -qm "[L0] post-v16 restore" --allow-empty >/dev/null 2>&1 || true

# 대시보드 개요: 상태 열 보드 · 웨이브 × 모듈 격자 · 구독 칩(쿨다운) · 투입한 작업의 모델 칩
python3 $T/dashboard/build.py --out $W/dash2.html >/dev/null 2>&1
check "대시보드 개요: 보드·격자·구독 칩·모델 칩" bash -c 'f=$0; grep -q "id=\"ov-board\"" $f && grep -q "id=\"ov-dag\"" $f && grep -q "class=\"sub cool\"" $f && grep -q "class=\"kc\" data-id=\"X-DOC\"" $f && grep -q "class=\"km mono\"" $f' "$W/dash2.html"
mv orchestration/models.yaml "$W/models.yaml.bak"
python3 $T/dashboard/build.py --out $W/dash3.html >/dev/null 2>&1
check "대시보드: models.yaml 없어도 보드는 나오고 구독 칩은 없음" bash -c 'grep -q "id=\"ov-board\"" $0 && ! grep -q "class=\"subs\"" $0' "$W/dash3.html"
mv "$W/models.yaml.bak" orchestration/models.yaml

# ─── v0.21.0: 공고 모의 실행(2026-12)에서 자동화를 멈추게 한 결함 ───
k57=$(KIT_GATE_ROOT= python3 - "$T" "$W" <<'PY' 2>&1
import json, os, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1]); W = Path(sys.argv[2])
import advance, kitlib, quota_switch, routing, status
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)

# (1) 관문 워크트리 자리: 저장소 .git 밖 · 환경 변수 · 설정 · 저장소마다 다른 폴더
gd = kitlib.slots_dir(repo).parent.parent
root = kitlib.gate_root(repo, cfg)
assert gd not in root.parents and root != gd, root
assert str(root).startswith(os.environ["XDG_CACHE_HOME"]), root
os.environ["KIT_GATE_ROOT"] = str(W / "gate-env")
ge = kitlib.gate_root(repo, cfg)
assert ge.parent == (W / "gate-env").resolve() and ge.name == root.name, ge   # 같은 루트를 줘도 저장소마다 다른 폴더
del os.environ["KIT_GATE_ROOT"]
assert kitlib.gate_root(repo, {"flow": {"gate": {"worktree_root": str(W / "gate-cfg")}}}).parent == (W / "gate-cfg").resolve()
print("ROOT-OK")

# (2) 관문 대상: 체계 작업(L0, sys/<ID> → main)은 관문으로. 통합 브랜치·main에서 직접 하는 작업과 req → main은 아니다
mk = lambda **k: dict({"id": "Z", "layer": "L0", "branch": "sys/Z", "base": "main", "status": "review"}, **k)
assert kitlib.is_gate_target(mk(), cfg)
assert not kitlib.is_gate_target(mk(branch="main"), cfg) and not kitlib.is_gate_target(mk(branch="int/common"), cfg)
assert not kitlib.is_gate_target(mk(layer="L2", branch="req/Z"), cfg) and not kitlib.is_gate_target(mk(layer="L1"), cfg)
print("SYS-OK")

# (3) 투입 실패 원인: 마지막 줄('취소로 닫았다')이 아니라 Orca가 거절한 이유를 고르고 전체 출력을 남긴다
out = "  worker-start 실패(task_1). 다시 실행하지 말고 failedStage를 확인하라:\n" \
      '{"ok":false,"error":{"code":"invalid_argument","message":"Agent claude model haiku does not support effort high"}}\n' \
      "  Orca Task task_1: 취소로 닫았다(worker-start 실패)"
why = advance.launch_why(repo, "X-WHY", out)
assert "does not support effort high" in why and "launch-fail-X-WHY.log" in why, why
assert (routing.state_dir(repo) / "advance" / "launch-fail-X-WHY.log").read_text(encoding="utf-8") == out
assert advance.launch_why(repo, "X-WHY", "") == "?"
print("WHY-OK")

# (4) 화면 문구로만 잡힌 한도: 사용량 조회에 안 나와도 한도 정지로 넘긴다 · 조회로 이미 잡힌 것은 건너뛴다 · 끝난 작업의 옛 오류 중단은 알리지 않는다
esc = lambda did, body: {"id": "m_" + did, "subject": "Worker stopped on an error", "body": body, "payload": json.dumps({"dispatchId": did, "stopReason": "errored"})}
rows = {d: {"did": d, "kit_id": k, "ts": "2026-12-05 01:00:0%d" % i, "agent": "antigravity", "key": "agy-gemini-neon", "mode": "review", "model": "gemini-4-neon-high", "title": k}
        for i, (d, k) in enumerate([("ctx_q1", "A-1"), ("ctx_q2", "A-2"), ("ctx_q3", "A-3"), ("ctx_q4", "A-4")])}
o = {"workers": [], "by_dispatch": {}, "escalations": [
    esc("ctx_q1", "x\nLast output:\n⚠ Individual quota reached. Resets in 103h 5m"),
    esc("ctx_q2", "x\nLast output:\nYou've hit your usage limit"),
    esc("ctx_q3", "x\nLast output:\nTraceback: boom"),
    esc("ctx_q4", "x\nLast output:\nTraceback: boom"),
    esc("ctx_q5", "x\nLast output:\nAssertionError: rate limit must return 429")]}
rows["ctx_q5"] = dict(rows["ctx_q3"], did="ctx_q5", kit_id="A-5", title="A-5")
tasks = {"A-1": {"status": "review"}, "A-2": {"status": "review"}, "A-3": {"status": "running"}, "A-4": {"status": "merged"}, "A-5": {"status": "running"}}
found, errs = status.turn_stops(repo, o, rows, {"ctx_q2"}, tasks)
assert [(x["dispatch"], x["kind"]) for x in found] == [("ctx_q1", "quota_screen")], found
assert "Individual quota reached" in found[0]["evidence"]
assert [x["dispatch"] for x in errs] == ["ctx_q3", "ctx_q5"], errs   # 시험 출력 속 'rate limit'은 한도 정지가 아니다 → 오류 중단으로 사람이 본다
# 검토 독립성이 model 단위여도 한도가 찬 구독은 후보에서 빠진다
seen = {}
orig = routing.route
routing.route = lambda *a, **k: (seen.update(k), {"key": ""})[1]
try:
    pol2 = {"routing": {"cross_review": "model"}}
    quota_switch.decide(repo, cfg, {"A-1": {"id": "A-1"}}, {"models": {}, "agents": {}}, pol2,
                        {"kit_id": "A-1", "kind": "quota_screen", "agent": "antigravity", "key": "", "mode": "review", "resets": None, "windows": [], "evidence": "quota reached"}, {}, set())
finally:
    routing.route = orig
assert "antigravity" in (seen.get("exclude_agents") or set()), seen
assert quota_switch.screen_minutes("Resets in 2h22m") == 142 and quota_switch.screen_minutes("resets in 103 hours") == 6180
assert quota_switch.screen_minutes("Resets in 45 min") == 45 and quota_switch.screen_minutes("no time here") == 120
print("QUOTA-OK")
PY
)
check "v0.21.0 단위: 관문 워크트리는 .git 밖(환경 변수·설정으로 바꿈) · 체계 작업(sys/<ID> → main)은 관문 대상" bash -c 'grep -q ROOT-OK <<<"$0" && grep -q SYS-OK <<<"$0"' "$k57"
check "v0.21.0 단위: 투입 실패 원인은 Orca가 거절한 이유를 남긴다 · 화면 문구로만 잡힌 한도는 한도 정지로 · 끝난 작업의 옛 오류 중단은 알리지 않는다" bash -c 'grep -q WHY-OK <<<"$0" && grep -q QUOTA-OK <<<"$0"' "$k57"
cp orchestration/tasks.yaml "$W/k57-tasks.yaml"
python3 - <<'PY'
import yaml
p = "orchestration/tasks.yaml"; d = yaml.safe_load(open(p))
for x in d["tasks"]:
    if x["id"] == "X-DOC":
        x["status"] = "review"; x["hold"] = "범위 결정 필요: 마스터 결정 대기"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
mkdir -p orchestration/state/advance; echo "# 지적" > orchestration/state/advance/k57.md
ho=$(python3 $T/launch.py --dry-run --retry orchestration/state/advance/k57.md --suffix r1 X-DOC 2>&1); hrc=$?
hf=$(python3 $T/launch.py --dry-run --force --retry orchestration/state/advance/k57.md --suffix r1 X-DOC 2>&1); hfrc=$?
check "launch --retry: 보류(hold) 중인 작업에는 보완을 내지 않는다(--force로만)" bash -c 'test "$2" != 0 && grep -q "보류 중: 범위 결정 필요" <<<"$0" && ! grep -q "보류 중" <<<"$1"' "$ho" "$hf" "$hrc"
cp "$W/k57-tasks.yaml" orchestration/tasks.yaml; rm -f orchestration/state/advance/k57.md
eo=$(KIT_REVIEW_AGENT=claude KIT_REVIEW_MODEL=haiku KIT_REVIEW_EFFORT=high python3 $T/launch.py --dry-run --review --force X-DOC 2>&1)
check "launch: 고른 모델이 받지 않는 effort는 뺀다(review.effort가 라우팅·지정 모델과 안 맞는 경우)" bash -c 'grep -q "claude-haiku는 effort를 받지 않는다" <<<"$0" && grep -q "worker-start.*--model haiku" <<<"$0" && ! grep -q "worker-start.*--effort" <<<"$0"' "$eo"
# 체계 작업(L0, sys/<ID> → main) 관문: main 체크아웃에 도구가 쓴 상태 파일 변경이 남아 있어도 겹치지 않으면 반영한다
cp orchestration/tasks.yaml "$W/k57-tasks2.yaml"; cp orchestration/kit.yaml "$W/k57-kit2.yaml"; k57_main=$(git rev-parse main); k57_cur=$(git branch --show-current)
git branch -f sys/X-SYS main >/dev/null; git worktree add -q "$W/wt-x-sys" sys/X-SYS
mkdir -p "$W/wt-x-sys/system"; echo ok > "$W/wt-x-sys/system/e2e.txt"; git -C "$W/wt-x-sys" add -A; git -C "$W/wt-x-sys" commit -qm "[S] X-SYS 종단"
git worktree remove --force "$W/wt-x-sys"
python3 - <<'PY'
import yaml
p = "orchestration/tasks.yaml"; d = yaml.safe_load(open(p))
d["tasks"].append({"id": "X-SYS", "title": "체계 통합 시험", "layer": "L0", "module": "system", "branch": "sys/X-SYS", "base": "main",
                   "deps": [], "write_scope": ["system/"], "acceptance": "종단", "status": "review", "review": False})
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["project"]["build_cmd"] = "true"; d["project"]["test_cmd"] = "test -f system/e2e.txt"; d.setdefault("flow", {}).setdefault("gate", {})["smoke_cmd"] = ""
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
so=$(python3 $T/gate.py --no-push X-SYS 2>&1); src=$?
check "gate: 체계 작업(sys/<ID> → main)을 병합하고, main 체크아웃의 겹치지 않는 미커밋 변경(tasks.yaml)은 막지 않는다" bash -c 'test "$1" = 0 && test "$2" = main && git merge-base --is-ancestor sys/X-SYS main && test -f system/e2e.txt && grep -A12 "id: X-SYS" orchestration/tasks.yaml | grep -q "status: merged"' "$so" "$src" "$k57_cur"
git reset -q --hard "$k57_main" 2>/dev/null; cp "$W/k57-tasks2.yaml" orchestration/tasks.yaml; cp "$W/k57-kit2.yaml" orchestration/kit.yaml; git branch -D sys/X-SYS >/dev/null 2>&1
# kit.py bootstrap --step manager: Orca에 등록되지 않은 저장소면 등록하고 한 번 더 띄운다
cat > "$W/fake-orca-reg" <<'SH'
#!/bin/sh
echo "$*" >> "$FAKE_REG_LOG"
case "$*" in
  "repo add"*) touch "$FAKE_REG_LOG.added"; echo '{"ok":true}'; exit 0 ;;
  *worker-start*) if [ -f "$FAKE_REG_LOG.added" ]; then echo '{"ok":true,"result":{"dispatchId":"ctx_ab12cd34"}}'; exit 0; fi
     echo '{"ok":false,"error":{"code":"selector_not_found","message":"No workspace matches --worktree"}}' >&2; exit 1 ;;
esac
echo '{"ok":true}'
SH
chmod +x "$W/fake-orca-reg"; : > "$W/reg.log"; rm -f "$W/reg.log.added"
cp orchestration/kit.yaml "$W/k57-kit.yaml"
python3 - <<'PY'
import re
p = "orchestration/kit.yaml"; t = open(p).read()
t = re.sub(r"(?m)^(\s*)master_run:.*$", r'\1master_run: "run_aa11bb22"', t, 1)
open(p, "w").write(t)
PY
ro=$(ORCA_CLI_COMMAND="$W/fake-orca-reg" FAKE_REG_LOG="$W/reg.log" $KIT bootstrap --target . --step manager 2>&1); rrc=$?
check "kit.py bootstrap --step manager: 등록되지 않은 저장소면 orca repo add 뒤 다시 띄운다" bash -c 'test "$1" = 0 && grep -q "Orca에 등록돼 있지 않다" <<<"$0" && test "$(grep -c worker-start "$2")" = 2 && grep -q "^repo add --path" "$2" && grep -q "ctx_ab12cd34" orchestration/kit.yaml' "$ro" "$rrc" "$W/reg.log"
cp "$W/k57-kit.yaml" orchestration/kit.yaml

# ─── v0.22.0: 독립 채점(grade.py) ───
cp orchestration/kit.yaml "$W/k58-kit.yaml"; k58_head=$(git rev-parse HEAD)
mkdir -p docs/05_reports docs/01_requirements docs/06_evidence/X-G custom/reports/deep
printf '# 요구\n\n| 번호 | 내용 |\n|---|---|\n| R-1 | 가 |\n| R-2 | 나 |\n| R-3 | 다 |\n| R-4 | 라 |\n' > docs/05_reports/00_원요구.md
printf '# 충족표\n\n| 번호 | 명칭 | 근거 | 판정 |\n|---|---|---|---|\n| R-1 | 가 | 충족하는 근거 | ● |\n| R-2 | 나 | x | ● |\n| R-3 | 다 | x | ◎ |\n| R-4 | 라 | x | ◐ |\n' > docs/05_reports/01_요구사항충족표_20261205.md
echo secret > docs/06_evidence/X-G/report.md; echo a > custom/reports/a.md; echo b > custom/reports/deep/b.md; echo old > GRADE.md
python3 - <<'PY'
import yaml
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d["grade"] = {"source": "docs/05_reports/00_원요구.md", "table": "docs/05_reports/01_요구사항충족표_*.md", "ids": ["R-1", "R-2", "R-3", "R-4"],
              "report": "GRADE.md", "hide": ["custom/reports/*.md"]}
d.setdefault("orca", {})["work_run"] = "run_k58"
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
git add -A >/dev/null; git commit -qm "[L0] k58 fixture" >/dev/null
echo staged > k58-staged.txt; git add k58-staged.txt; k58_before="$(git rev-parse HEAD) $(git diff --cached --name-only | tr '\n' ' ')"
gp=$(python3 $T/grade.py prepare 2>&1); gb=$(sed -n 's/^가린 사본: \(grade\/[0-9-]*\) .*/\1/p' <<<"$gp")
k58_after="$(git rev-parse HEAD) $(git diff --cached --name-only | tr '\n' ' ')"
check "grade prepare: 자체 판정·증적·세션 지시문·지난 채점 보고서를 뺀 부모 없는 사본 브랜치(가린 폴더 안에 있어도 원 요구 문서는 남긴다, 무늬는 구간 단위)" bash -c 'b=$1; test -n "$b" && test "$(git rev-list --count "$b")" = 1 && for f in orchestration/kit.yaml AGENTS.md GRADE.md docs/05_reports/01_요구사항충족표_20261205.md docs/06_evidence/X-G/report.md custom/reports/a.md; do ! git cat-file -e "$b:$f" 2>/dev/null || exit 1; done; git cat-file -e "$b:docs/05_reports/00_원요구.md" && git cat-file -e "$b:custom/reports/deep/b.md"' _ "$gb"
check "grade prepare: 작업 트리·HEAD·준비해 둔 변경(staged)을 건드리지 않는다" bash -c 'test "$0" = "$1" && test -f k58-staged.txt && git diff --quiet HEAD -- docs custom' "$k58_before" "$k58_after"
git reset -q HEAD k58-staged.txt; rm -f k58-staged.txt
k58=$(python3 - "$T" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
import grade, kitlib, routing
repo = kitlib.repo_root(None); cfg = kitlib.load_config(repo)
_, tasks = kitlib.all_tasks(repo, cfg)
orig = grade.impl_agents
used = {"claude": 9, "codex": 7}
grade.impl_agents = lambda r, t: used
try:
    dec, indep, why = grade.pick_grader(repo, cfg, tasks)
    assert dec and indep and dec["agent"] not in used, (used, why)
    print("PICK-OK", dec["agent"])
    grade.impl_agents = lambda r, t: {a: 5 for a in ("claude", "codex", "antigravity", "grok")}
    dec2, indep2, why2 = grade.pick_grader(repo, cfg, tasks)
    assert dec2 and not indep2 and "독립성 약함" in why2 and "구현에 쓰지 않은 구독이 없다" in why2, why2
    print("WEAK-OK")
finally:
    grade.impl_agents = orig
# 경로 무늬: 구간 단위(* 는 '/'를 넘지 않는다) · 폴더 무늬는 그 아래 전부
hit = grade.path_hit
assert hit("custom/reports/*.md", "custom/reports/a.md") and not hit("custom/reports/*.md", "custom/reports/deep/b.md")
assert hit("custom/*/", "custom/reports/deep/b.md") and hit("docs/05_reports", "docs/05_reports/x/y.md") and not hit("docs/05", "docs/05_reports/x.md")
assert hit("문서/*표.md", "문서/충족표.md")
print("PATH-OK")
# 표 읽기: 판정 열은 머리글로 정한다(근거 칸의 '충족…' 문장을 판정으로 읽지 않는다) · 낱말·기호는 정확히 · 번호 꼴을 가리지 않는다
tb, bad = grade.parse_table("## 판정\n| 번호 | 근거 | 판정 |\n|---|---|---|\n| R-1 | 충족하지 못함 | 미충족 |\n| SFR 001 | 충족 | 부분 |\n| 1.2.3 | x | **모의 충족** |\n| 요구-001 | x | ● 충족 |\n")
assert tb == {"R-1": 0, "SFR 001": 1, "1.2.3": 2, "요구-001": 3} and not bad, (tb, bad)
tb, bad = grade.parse_table("| 번호 | 판정 |\n|---|---|\n| R-1 | 충족(조건부) |\n| R-2 | 충족 |\n| R-2 | 부분 |\n", ["R-1", "R-2"])
assert tb == {"R-2": 3} and len(bad) == 2 and "읽지 못했다" in bad[0] and "두 번" in bad[1], (tb, bad)
tb, bad = grade.parse_table("# r\n| 번호 | 판정 |\n|---|---|\n| R-1 | 부분 |\n\n## 판정\n| 번호 | 판정 |\n|---|---|\n| R-1 | 충족 |\n\n## 집계\n| 번호 | 판정 |\n|---|---|\n| R-1 | 미충족 |\n")
assert tb == {"R-1": 3}, tb
print("TABLE-OK")
PY
)
check "grade 단위: 구현에 쓰지 않은 구독 고르기 · 경로 무늬(구간 단위) · 판정 표 읽기(머리글로 판정 열, 근거 문장·'충족(조건부)'을 판정으로 읽지 않음, 번호 꼴 무관, 중복 번호)" bash -c 'for k in PICK-OK WEAK-OK PATH-OK TABLE-OK; do grep -q "$k" <<<"$0" || exit 1; done' "$k58"
# 이 시험 저장소는 네 구독을 모두 구현에 썼다 → 독립 구독이 없다
gd0=$(python3 $T/grade.py launch --dry-run 2>&1); gd0rc=$?
gda=$(python3 $T/grade.py launch --dry-run --agent codex 2>&1); gdarc=$?
gd=$(python3 $T/grade.py launch --dry-run --allow-used 2>&1); gdrc=$?
check "grade launch: 구현에 쓴 구독으로는 멈춘다(자동으로 고른 것도, --agent로 직접 고른 것도 --allow-used가 있어야), --dry-run은 명세와 명령만" bash -c 'test "$3" = 1 && grep -q "독립성 약함" <<<"$0" && ! grep -q "worker-start" <<<"$0" && test "$4" = 1 && grep -q -- "--allow-used" <<<"$1" && ! grep -q "worker-start" <<<"$1" && test "$5" = 0 && grep -q "worker-start.*--base-branch grade/.*--run run_k58" <<<"$2" && grep -q "이 세션의 구독은 이 저장소의 구현에도 쓰였다" <<<"$2" && test "$(git branch --list "grade/*" | wc -l | tr -d " ")" = 1' "$gd0" "$gda" "$gd" "$gd0rc" "$gdarc" "$gdrc"
# 실제 투입(Orca 대역): 명세는 표준 입력으로, 회차 기록·dispatch 기록이 남는다. dispatch가 만들어진 채 실패해도 기록은 남고 다시 띄우라고 하지 않는다
cat > "$W/fake-orca-grade" <<'SH'
#!/bin/sh
echo "$*" >> "$FAKE_G_LOG"
case "$*" in *worker-start*) cat > "$FAKE_G_LOG.spec"; echo "{\"ok\":${FAKE_G_OK:-true},\"result\":{\"dispatchId\":\"${FAKE_G_DID:-ctx_g1}\"}}"; test "${FAKE_G_OK:-true}" = true; exit $? ;; esac
echo '{"ok":true}'
SH
chmod +x "$W/fake-orca-grade"; : > "$W/g.log"
gl=$(ORCA_CLI_COMMAND="$W/fake-orca-grade" FAKE_G_LOG="$W/g.log" python3 $T/grade.py launch --allow-used 2>&1); glrc=$?
gl2=$(ORCA_CLI_COMMAND="$W/fake-orca-grade" FAKE_G_LOG="$W/g.log" FAKE_G_OK=false FAKE_G_DID=ctx_g2 python3 $T/grade.py launch --allow-used 2>&1); gl2rc=$?
check "grade launch: 명세를 표준 입력으로 넘기고 회차·dispatch를 기록한다 · dispatch가 만들어진 채 실패하면 기록을 남기고 다시 띄우라고 하지 않는다" bash -c 'test "$2" = 0 && grep -q "compare --dispatch ctx_g1" <<<"$0" && grep -q "원 요구 문서: .docs/05_reports/00_원요구.md" "$4.spec" && grep -q "R-1, R-2, R-3, R-4" "$4.spec" && grep -q "worker-start --spec-file - " "$4" && test "$3" = 1 && grep -q "ctx_g2는 만들어졌지만" <<<"$1" && grep -q "다시 내지 말고" <<<"$1" && python3 orchestration/tools/grade.py status | grep -c "dispatch ctx_g" | grep -qx 2 && grep -q "GRADE .*ctx_g1" orchestration/state/dispatch.tsv' "$gl" "$gl2" "$glrc" "$gl2rc" "$W/g.log"
# 보고서 찾기: 그 회차 워커의 워크트리 브랜치에서(가린 사본 뒤에 커밋된 것만). advance는 어느 회차의 보고든 채점 보고로 알아본다
g1_branch=$(python3 -c 'import sys,json; sys.path.insert(0,sys.argv[1]); import store,kitlib,grade; r=grade.find_run(store.kv_get(kitlib.repo_root(None),"grade",{}),"ctx_g1"); print(r["branch"], r["name"])' "$T")
git worktree add -q -b "wk/${g1_branch#* }" "$W/${g1_branch#* }" "${g1_branch% *}"
printf '# 독립 채점 보고서\n\n## 판정\n| 번호 | 판정 | 근거 | 빠진 것 |\n|---|---|---|---|\n| R-1 | 충족 | a | |\n| R-2 | 부분 | 충족된다고 적혀 있으나 연결 안 됨 | 연결 |\n| R-3 | 모의 충족 | c | |\n| R-4 | 충족 | d | |\n' > "$W/${g1_branch#* }/GRADE.md"
git -C "$W/${g1_branch#* }" add GRADE.md; git -C "$W/${g1_branch#* }" commit -qm "채점 보고서"
gc=$(python3 $T/grade.py compare --dispatch ctx_g1 2>&1); gcrc=$?
check "grade compare: 그 회차 워커 브랜치의 보고서를 찾아 대조하고, 자체 기호가 채점보다 높은 행이 있으면 종료코드 1(낮은 행은 알리기만)" bash -c 'test "$1" = 1 && grep -q "채점 보고서: wk/grade-.*:GRADE.md" <<<"$0" && grep -q "\[과대\] R-2: 자체 충족 > 채점 부분" <<<"$0" && grep -q "\[낮음\] R-4: 자체 부분 < 채점 충족" <<<"$0" && ! grep -q "\[과대\] R-[134]" <<<"$0"' "$gc" "$gcrc"
sedi 's/| R-2 | 나 | x | ● |/| R-2 | 나 | x | ◐ |/' docs/05_reports/01_요구사항충족표_20261205.md
gc2=$(python3 $T/grade.py compare --dispatch ctx_g1 2>&1); gc2rc=$?
sedi '/^| R-3 /d' "$W/${g1_branch#* }/GRADE.md"; git -C "$W/${g1_branch#* }" commit -qam "한 줄 빠짐"
gc3=$(python3 $T/grade.py compare --dispatch ctx_g1 2>&1); gc3rc=$?
check "grade compare: 과대 행을 내리면 통과하고, 채점 보고서가 대상 번호를 빠뜨리면 통과시키지 않는다" bash -c 'test "$2" = 0 && grep -q "높은 행 0건" <<<"$0" && test "$3" = 1 && grep -q "\[채점 없음\].*R-3" <<<"$1"' "$gc2" "$gc3" "$gc2rc" "$gc3rc"
ga=$(python3 - "$T" <<'PY' 2>&1
import sys
sys.path.insert(0, sys.argv[1])
import grade, kitlib, store
st = store.kv_get(kitlib.repo_root(None), "grade", {})
assert [r["dispatch"] for r in grade.runs_of(st)] == ["ctx_g1", "ctx_g2"] and grade.find_run(st)["dispatch"] == "ctx_g2"
assert grade.find_run(st, "ctx_g1")["started"] and not grade.find_run(st, "ctx_g2")["started"]
print("RUNS-OK")
PY
)
check "grade: 회차마다 기록을 따로 두어 앞 회차의 보고도 찾는다" grep -q RUNS-OK <<<"$ga"
git worktree remove --force "$W/${g1_branch#* }" 2>/dev/null; git branch -D "wk/${g1_branch#* }" >/dev/null 2>&1
for b in $(git branch --list "grade/*" --format='%(refname:short)'); do git branch -D "$b" >/dev/null 2>&1; done
git reset -q --hard "$k58_head"; cp "$W/k58-kit.yaml" orchestration/kit.yaml; rm -rf custom orchestration/state/grade.json

# ─── v0.23.0: 문맥 절감(보완 지시의 보고서 줄이기 · merged 작업 자동 보관 · 매니저 문맥 알림 · 깔린 문맥 보기) ───
# bash 3.2는 $( ) 안 heredoc의 백틱(``` 펜스)을 짝 맞추려다 문법 오류를 낸다 → 파일로 쓰고 따로 돌린다
cat > "$W/k59-unit.py" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import advance, status
rep = ("# X-1 검토 보고서\n\n## 판정\n차단 · H 1\n\n## 검토 범위\n" + "범위 설명\n" * 30 + "\n## 핵심 약속 점검표\n- [x] a\n- [x] b\n\n"
       "## 명세 대조\n| 항목 | 판정 | 근거 |\n|---|---|---|\n| 가 | 충족 | t1 |\n| 나 | 미충족 | 없음 |\n| 다 | 충족 | t3 |\n\n"
       "## 보장 항목 대조\n| 항목 | 판정 |\n|---|---|\n| 라 | 충족 |\n\n## 지적\n### H-01 재현\n```\ncurl x\n```\n\n### 실행한 시험\npytest 통과\n\n## 처음 보는 절\n남긴다\n")
out = advance.trim_report(rep, "git show req/X-1-RV:docs/06_evidence/X-1-RV/report.md")
assert "## 판정" in out and "## 지적" in out and "curl x" in out and "## 처음 보는 절" in out, out
assert "범위 설명" not in out and "## 핵심 약속 점검표" not in out, out
assert "| 나 | 미충족 | 없음 |" in out and "| 가 | 충족 | t1 |" not in out and "| 항목 | 판정 | 근거 |" in out, out
assert "## 보장 항목 대조" not in out and "보장 항목 대조(모두 충족)" in out and "명세 대조(충족 2줄)" in out, out
assert "전문: `git show req/X-1-RV:docs/06_evidence/X-1-RV/report.md`" in out and len(out) < len(rep) * 0.7, (len(out), len(rep))
assert advance.trim_report("# 짧은 보고서\n\n## 지적\nx\n") == "# 짧은 보고서\n\n## 지적\nx\n"
# 지우면 안 되는 것: 머리글에 낱말이 섞인 지적 절 · 코드 블록 안의 '## ' 줄 · 판정을 읽지 못한 줄 · 표 밖의 설명
keep = ("# r\n\n## H-01 쓰기 범위 위반 (차단)\n근거 A\n\n## 재현\n```bash\n## 실행한 시험\ncurl y\n```\n원인 B\n\n"
        "## 명세 대조\n| 항목 | 판정 |\n|---|---|\n| 가 | 충족 |\n| 나 | 일부 |\n| 다 | FAIL |\n| 라 | not met |\n\n표 아래 설명 C\n\n"
        "## 보장 항목 대조\n- 목록으로 적은 대조: 미충족 D\n\n## 실행한 시험\npytest\n")
o2 = advance.trim_report(keep, "W")
for s in ("근거 A", "curl y", "원인 B", "| 나 | 일부 |", "| 다 | FAIL |", "| 라 | not met |", "표 아래 설명 C", "미충족 D", "## H-01 쓰기 범위 위반 (차단)"):
    assert s in o2, (s, o2)
assert "| 가 | 충족 |" not in o2 and "pytest" not in o2 and o2.count("```") == 2, o2
print("TRIM-OK")
ln = status.root_context_lines({"root_context": {"last": 251000, "calls": 300, "total": 1, "over": True, "warn": 200000}})
assert len(ln) == 1 and ln[0].startswith("매니저 문맥 큼") and "251k" in ln[0] and "bootstrap --step swap" in ln[0], ln
assert status.root_context_lines({"root_context": {"last": 90000, "calls": 3, "total": 1, "over": False, "warn": 200000}}) == [] and status.root_context_lines({}) == []
print("ROOT-OK")
PY
k59=$(python3 "$W/k59-unit.py" "$T" 2>&1)
check "v0.23.0 단위: 보완 지시에는 보고서의 판정·지적·재현과 충족이 아닌 대조 줄만(모르는 절은 남긴다, 전문 위치를 적는다) · 매니저 문맥이 기준을 넘으면 알린다" bash -c 'grep -q TRIM-OK <<<"$0" && grep -q ROOT-OK <<<"$0"' "$k59"
# merged 작업 자동 보관: 기준만큼 쌓이면 launch가 보관 파일로 옮기고, 옮긴 작업은 여전히 merged 선행 작업으로 읽힌다
cp orchestration/tasks.yaml "$W/k59-tasks.yaml"; cp orchestration/kit.yaml "$W/k59-kit.yaml"; cp orchestration/tasks.archive.yaml "$W/k59-arch.yaml" 2>/dev/null
cat > "$W/fake-orca-k59" <<'SH'
#!/bin/sh
case "$*" in
  *task-create*) echo '{"ok":true,"result":{"id":"task_k59"}}' ;;
  *worker-start*) echo '{"ok":true,"result":{"dispatchId":"ctx_k59a"}}' ;;
  *) echo '{"ok":true,"result":{"workers":[]}}' ;;
esac
SH
chmod +x "$W/fake-orca-k59"
python3 - <<'PY'
import yaml
p = "orchestration/tasks.yaml"; d = yaml.safe_load(open(p))
for i in range(3):
    d["tasks"].append({"id": f"X-AR{i}", "title": f"보관 시험 {i}", "layer": "L2", "module": "api", "branch": f"req/X-AR{i}", "base": "int/api",
                       "deps": [], "write_scope": [f"api/ar{i}/"], "acceptance": "x", "status": "merged"})
d["tasks"].append({"id": "X-ARN", "title": "보관 뒤 투입", "layer": "L2", "module": "api", "branch": "req/X-ARN", "base": "int/api",
                   "deps": ["X-AR0"], "write_scope": ["api/arn/"], "acceptance": "x", "status": "todo"})
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
p = "orchestration/kit.yaml"; d = yaml.safe_load(open(p))
d.setdefault("cleanup", {})["auto_archive"] = 3; d["cleanup"]["auto_sweep"] = False
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
PY
k59_sum=$(sha256sum < orchestration/tasks.yaml)
KIT_RUN=run_k59 python3 $T/launch.py --dry-run X-ARN >/dev/null 2>&1; k59_d1=$(sha256sum < orchestration/tasks.yaml)
KIT_RUN=run_k59 KIT_NO_SWEEP=1 KIT_NO_CLI_UPDATE=1 ORCA_CLI_COMMAND="$W/fake-orca-k59" python3 $T/launch.py --dry-run X-ARN >/dev/null 2>&1; k59_d2=$(sha256sum < orchestration/tasks.yaml)
check "launch: --dry-run과 KIT_NO_SWEEP은 merged 작업을 보관하지 않는다" bash -c 'test "$0" = "$1" && test "$0" = "$2"' "$k59_sum" "$k59_d1" "$k59_d2"
# 투입 대상(X-AR1, --force)은 merged여도 남기고 나머지만 옮긴다 · 보관된 작업을 선행으로 둔 X-ARN은 투입돼 running이 된다
ar=$(KIT_RUN=run_k59 KIT_NO_CLI_UPDATE=1 ORCA_CLI_COMMAND="$W/fake-orca-k59" python3 $T/launch.py --agent claude --no-route X-ARN 2>&1); arrc=$?
check "launch: merged 작업이 기준만큼 쌓이면 보관 파일로 옮기고, 보관된 작업을 선행으로 둔 작업은 투입돼 status running이 된다" bash -c 'test "$1" = 0 && grep -q "merged 작업 보관" <<<"$0" && ! grep -q "id: X-AR0" orchestration/tasks.yaml && grep -q "id: X-AR0" orchestration/tasks.archive.yaml && grep -A12 "id: X-ARN" orchestration/tasks.yaml | grep -q "status: running" && grep -q "ctx_k59a" orchestration/state/dispatch.tsv' "$ar" "$arrc"
ka=$(python3 - "$T" <<'PY' 2>&1
import subprocess, sys, yaml
T = sys.argv[1]
p = "orchestration/tasks.yaml"; d = yaml.safe_load(open(p))
d["tasks"] = [{"id": "X-K1", "title": "남길 대상", "layer": "L2", "module": "api", "branch": "req/X-K1", "base": "int/api", "deps": [], "write_scope": ["api/k1/"], "acceptance": "x", "status": "merged"},
              {"id": "X-K2", "title": "옮길 것", "layer": "L2", "module": "api", "branch": "req/X-K2", "base": "int/api", "deps": [], "write_scope": ["api/k2/"], "acceptance": "x", "status": "merged"}]
yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
r = subprocess.run([sys.executable, f"{T}/archive_tasks.py", "--keep", "X-K1"], capture_output=True, text=True)
left = [t["id"] for t in yaml.safe_load(open(p))["tasks"]]
assert r.returncode == 0 and left == ["X-K1"], (r.stdout, r.stderr, left)
print("KEEP-OK")
r = subprocess.run([sys.executable, f"{T}/archive_tasks.py"], capture_output=True, text=True)
doc = yaml.safe_load(open(p))
assert r.returncode == 0 and doc["tasks"] == [] and "tasks: []" in open(p).read(), (r.stdout, r.stderr, doc)
v = subprocess.run([sys.executable, f"{T}/validate_dag.py"], capture_output=True, text=True)
assert "최상위" not in (v.stdout + v.stderr), v.stdout + v.stderr
print("EMPTY-OK")
PY
)
check "archive_tasks: --keep으로 준 작업은 merged여도 남기고, 전부 옮기면 빈 목록(tasks: [])으로 적어 다음 검증이 읽는다" bash -c 'grep -q KEEP-OK <<<"$0" && grep -q EMPTY-OK <<<"$0"' "$ka"
cp "$W/k59-tasks.yaml" orchestration/tasks.yaml; cp "$W/k59-kit.yaml" orchestration/kit.yaml
if [ -f "$W/k59-arch.yaml" ]; then cp "$W/k59-arch.yaml" orchestration/tasks.archive.yaml; else rm -f orchestration/tasks.archive.yaml; fi
git checkout -q -- orchestration/state 2>/dev/null || true; rm -f orchestration/specs/X-ARN.md
# usage.py --baseline: 세션 기록의 첫 호출 문맥(깔린 문맥)과 그것 × 호출 수가 합계에서 차지하는 몫
ub=$(python3 - "$T" "$W" <<'PY' 2>&1
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1]); W = Path(sys.argv[2])
import usage
f = W / "k59-session.jsonl"
rows = [{"type": "assistant", "timestamp": "2026-12-05T01:00:0%dZ" % i, "message": {"id": "m%d" % i, "model": "claude-sonnet-5-5",
         "usage": {"input_tokens": 10, "cache_read_input_tokens": 60000 + i * 5000, "cache_creation_input_tokens": 0}, "content": []}} for i in range(4)]
f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
s = usage.summarize("claude", f)
assert s["base"] == 60010 and s["calls"] == 4 and s["last"] == 75010 and s["total"] == 60010 + 65010 + 70010 + 75010, s
# 조회 기간으로 앞 호출이 잘려도 깔린 문맥은 세션의 첫 호출이다
import calendar, time
cut = calendar.timegm(time.strptime("2026-12-05T01:00:02", "%Y-%m-%dT%H:%M:%S"))
s2 = usage.summarize("claude", f, since=cut - 0.5)
assert s2["calls"] == 2 and s2["base"] == 60010, s2
print("BASE-OK")
PY
)
check "usage: 세션의 깔린 문맥(첫 호출)을 센다(조회 기간으로 앞이 잘려도 세션의 첫 호출)" grep -q BASE-OK <<<"$ub"

echo "[fb] v0.24 현장 피드백(3차 실사용 프로젝트)"
F="$W/fb"; rm -rf "${F:?}" "$W/fb.git" "$W/fb-old" "$W/c-fb1" "$W/c-fb2" "$W/fb-link"; mkdir -p "$F"
git -C "$F" init -q -b main; git -C "$F" commit -q --allow-empty -m root
$KIT init --target "$F" --answers "$K/examples/demo-project/answers.yaml" --git-remote origin >/dev/null 2>&1
cd "$F" && git add -A && git commit -qm "[L0] init"
git init -q --bare "$W/fb.git"; git remote add origin "$W/fb.git"; git push -q origin main
check "init: 잠정 중단 절차·결정 대기 목록·부하 민감 목록 설치(자리표시자 없음)" bash -c 'test -f orchestration/sessions/procedures/pause.md && ! grep -q "{{" orchestration/sessions/procedures/pause.md && test -f orchestration/state/decisions_pending.md && test -f orchestration/state/load_sensitive_tests.md'
check "init: AGENTS 환경에 인터프리터 설치 금지 · kit.yaml env.python·orca.model 키" bash -c 'grep -q "인터프리터·전역 도구를 설치하지 않는다" AGENTS.md && grep -q "^  python: \"\"" orchestration/kit.yaml && grep -q "^  model: \"\"" orchestration/kit.yaml && grep -q "mail_stale_hours: 2" orchestration/kit.yaml'
# 1. 원격에만 있는 기준 브랜치: worker-start 전에 로컬 브랜치를 만든다
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-FB
  title: 보완 차수
  layer: L2
  module: api
  branch: req/X-FB
  base: req/X-BASE
  deps: []
  write_scope: [api/x.py]
  acceptance: [동작한다]
  status: todo
YAML
git push -q origin main:refs/heads/req/X-BASE; git fetch -q origin
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --force X-FB 2>&1)
check "launch: 원격에만 있는 기준 브랜치면 로컬 브랜치를 만든다고 알린다(dry-run은 만들지 않음)" bash -c 'grep -q "git .*branch req/X-BASE origin/req/X-BASE" <<<"$0" && grep -q -- "--base-branch req/X-BASE" <<<"$0" && ! git rev-parse -q --verify refs/heads/req/X-BASE >/dev/null' "$o"
o=$(ORCA_CLI_COMMAND="$W/fake-orca" KIT_RUN=run_x KIT_NO_CLI_UPDATE=1 KIT_NO_SWEEP=1 $T/launch.sh --force X-FB 2>&1)
check "launch: 실제 투입 전에 로컬 기준 브랜치가 생기고 투입된다" bash -c 'git rev-parse -q --verify refs/heads/req/X-BASE >/dev/null && test "$(git rev-parse req/X-BASE)" = "$(git rev-parse origin/req/X-BASE)" && grep -q "ctx_def456" <<<"$0"' "$o"
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --force X-FB 2>&1)
check "launch: 로컬 기준 브랜치가 이미 있으면 다시 만들지 않는다" bash -c '! grep -q "원격(origin)에만 있다" <<<"$0"' "$o"
# 8. 모델 없이 띄우는 경로
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --force --no-route X-FB 2>&1)
check "launch: 모델 없이 띄우면 계정 기본값에 기댄다고 알린다" bash -c 'grep -q "모델을 지정하지 않고 띄운다" <<<"$0" && ! grep -q -- "--model" <<<"$0"' "$o"
cp orchestration/kit.yaml "$W/fb-kit.yaml"
sedi '/^orca:/,/^[a-z#]/{s/^  model: ""/  model: "claude-opus-5-5"/;s/^  effort: ""/  effort: "high"/}' orchestration/kit.yaml
o=$(KIT_RUN=run_x $T/launch.sh --dry-run --force --no-route X-FB 2>&1)
check "launch: kit.yaml orca.model·orca.effort가 있으면 그것으로 띄운다" bash -c 'grep -q -- "--model claude-opus-5-5 --effort high" <<<"$0" && ! grep -q "모델을 지정하지 않고" <<<"$0"' "$o"
cp "$W/fb-kit.yaml" orchestration/kit.yaml
# 2. 저장소 경로가 심볼릭 링크로 등록된 경우
ln -s "$F" "$W/fb-link"
cat > "$W/fake-orca-link" <<SH
#!/bin/sh
echo "\$*" >> "$W/fb-link.calls"
case "\$*" in
  *"repo list"*) echo '{"ok":true,"result":{"repos":[{"id":"rid-other","path":"/nowhere"},{"id":"rid-fb","path":"$W/fb-link"}]}}' ;;
  *"worktree list"*"--repo id:rid-fb"*) echo '{"ok":true,"result":{"worktrees":[]}}' ;;
  *"worktree list"*) echo '{"ok":false,"error":{"code":"repo_not_found","message":"repo_not_found"}}'; exit 1 ;;
  *worker-list*) echo '{"ok":true,"result":{"workers":[]}}' ;;
  *) echo '{"ok":false,"error":{"message":"x"}}'; exit 1 ;;
esac
SH
chmod +x "$W/fake-orca-link"; : > "$W/fb-link.calls"
o=$(ORCA_CLI_COMMAND="$W/fake-orca-link" python3 $T/worktree_sweep.py 2>&1); rc=$?
check "worktree_sweep: path:가 repo_not_found면 Orca 등록 목록에서 실경로가 같은 저장소를 찾는다" bash -c 'test "$1" = 0 && ! grep -q repo_not_found <<<"$0" && grep -q -- "--repo id:rid-fb" "$2"' "$o" "$rc" "$W/fb-link.calls"
sedi 's/^  repo: ""/  repo: "id:rid-fb"/' orchestration/kit.yaml; : > "$W/fb-link.calls"
ORCA_CLI_COMMAND="$W/fake-orca-link" python3 $T/worktree_sweep.py >/dev/null 2>&1
check "worktree_sweep: kit.yaml orca.repo가 있으면 그것을 먼저 쓴다(목록 조회 없음)" bash -c 'head -1 "$0" | grep -q -- "--repo id:rid-fb" && ! grep -q "repo list" "$0"' "$W/fb-link.calls"
cp "$W/fb-kit.yaml" orchestration/kit.yaml
# 3. pre-push: 키트를 깔기 전에 갈라진 브랜치의 워크트리
git worktree add -q "$W/fb-old" -b req/old "$(git rev-list --max-parents=0 HEAD)"
FHOOK="$F/$T/hooks/pre-push"; osha=$(git -C "$W/fb-old" rev-parse HEAD)
check "pre-push: 워크트리 커밋에 kit.yaml이 없으면 메인 체크아웃의 설정으로 검사해 통과" bash -c "cd '$W/fb-old' && test ! -f orchestration/kit.yaml && printf 'refs/heads/req/old $osha refs/heads/req/old 0000000000000000000000000000000000000000\n' | python3 '$FHOOK' origin '$W/fb.git'"
sedi 's/protected_branches: \[\]/protected_branches: [main]/' orchestration/kit.yaml
o=$(cd "$W/fb-old" && printf 'refs/heads/req/old %s refs/heads/main 0000000000000000000000000000000000000000\n' "$osha" | python3 "$FHOOK" origin "$W/fb.git" 2>&1; echo "rc=$?")
check "pre-push: 그때도 보호 검사는 켜져 있다(메인 설정의 보호 브랜치)" bash -c 'grep -q "보호 브랜치다" <<<"$0" && grep -q "rc=1" <<<"$0"' "$o"
cp "$W/fb-kit.yaml" orchestration/kit.yaml
printf 'project: [깨진\n' > "$W/fb-old/kit.broken"; mkdir -p "$W/fb-old/orchestration"; cp "$W/fb-old/kit.broken" "$W/fb-old/orchestration/kit.yaml"
o=$(cd "$W/fb-old" && printf 'refs/heads/req/old %s refs/heads/req/old 0000000000000000000000000000000000000000\n' "$osha" | python3 "$FHOOK" origin "$W/fb.git" 2>&1; echo "rc=$?")
check "pre-push: 그 워크트리에 깨진 kit.yaml이 있으면 메인으로 넘어가지 않고 막는다" bash -c 'grep -q "설정을 읽지 못해 push를 막았다" <<<"$0" && grep -q "rc=1" <<<"$0"' "$o"
git worktree remove --force "$W/fb-old"; git branch -q -D req/old
# 4. evidence_lint: 버전·지표 표기는 이메일이 아니다
mkdir -p docs/06_evidence/X-FB
printf 'plan@1.1.3 으로 고정 · mAP@0.5 0.71 · recall@10 · a@b.invalid · x@example.com\n' > docs/06_evidence/X-FB/ok.md
check "evidence_lint: id@1.1.3·mAP@0.5·recall@10은 이메일로 잡지 않는다(.invalid·example.com도 통과)" python3 $T/evidence_lint.py docs/06_evidence/X-FB/ok.md
printf 'someone@corp.co 에게 문의\n' > docs/06_evidence/X-FB/bad.md
check "evidence_lint: 실제 이메일은 그대로 잡는다" bash -c "! python3 $T/evidence_lint.py docs/06_evidence/X-FB/bad.md"
rm -rf docs/06_evidence/X-FB
# 5. cleanup_worker.sh: 호출한 루프의 표준 입력을 먹지 않는다
git branch int/api main; git push -q origin int/api
for n in 1 2; do git branch "req/C$n" int/api; git worktree add -q "$W/c-fb$n" "req/C$n"; git push -q origin "req/C$n"; done
printf '#!/bin/sh\ncat >/dev/null\ncase "$*" in *worker-list*) echo %s ;; *) echo %s ;; esac\n' \
  "'{\"ok\":true,\"result\":{\"workers\":[]}}'" "'{\"ok\":true,\"result\":{}}'" > "$W/fake-orca-eat"; chmod +x "$W/fake-orca-eat"
cnt=$(printf 'c-fb1 req/C1\nc-fb2 req/C2\n' | while read -r n b; do ORCA_CLI_COMMAND="$W/fake-orca-eat" KIT_RUN=run_x $T/cleanup_worker.sh --dry-run "$n" "$b" int/api 2>&1; done | grep -c "조건 충족")
check "cleanup: while read 루프에서 불러도 둘 다 처리한다(표준 입력을 읽는 orca 대역)" test "$cnt" = 2
# 6. 현황: 상태 미갱신 · 인터프리터 불일치 · 사용자 결정 대기 · 묵은 마스터 메일
o=$(python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import kitlib, status
tasks = {"A": {"status": "review"}, "A-b": {"status": "merged", "deps": ["A"]}, "B": {"status": "review"},
         "C": {"status": "running"}, "C-b": {"status": "merged", "deps": ["C"]}, "D": {"status": "blocked"},
         "D-b": {"status": "merged", "deps": "D"}, "D-c": {"status": "todo", "deps": ["D"]}, "E": {"status": "merged"}, "E-b": {"status": "merged", "deps": ["E"]}}
st = status.stale_states(tasks, list(tasks))
assert [x[0] for x in st] == ["A", "C"], st          # B: 뒤 작업 없음 · D: 뒤 작업 하나가 todo · E: 이미 merged
s = {"stale_states": [list(x) for x in st], "_cfg": {}}
no_orca = status.hygiene_lines(s)
assert len(no_orca) == 1 and "상태 미갱신 1건" in no_orca[0] and "A(review ← A-b merged)" in no_orca[0] and "C(" not in no_orca[0], no_orca
assert "task_status.py <ID> merged" in no_orca[0] and "후보: A." in no_orca[0], no_orca
assert status.hygiene_lines(s, {"C"})[0].count("(") >= 1 and "C(running" not in status.hygiene_lines(s, {"C"})[0]   # 워커가 도는 running은 둔다
assert "C(running ← C-b merged)" in status.hygiene_lines(s, set())[0]                                              # 워커가 없으면 올린다
assert kitlib.msg_epoch({"created_at": "2026-12-04T21:34:19Z"}) == 1796420059.0 and kitlib.msg_epoch({"createdAt": 1796609765886}) == 1796609765.886
assert kitlib.msg_epoch({}) == 0 and kitlib.msg_epoch({"created_at": "어제"}) == 0
assert kitlib.msg_handled({"read": 0}) is False and kitlib.msg_handled({"handled": True, "read": 0}) is True and kitlib.msg_handled({}) is None
print("HYG-OK")
PY
)
check "status: 뒤 작업이 모두 merged인데 review·running인 작업만 '상태 미갱신'(워커가 도는 running 제외) · 메일 시각·처리 표시 두 꼴" grep -q HYG-OK <<<"$o"
mkdir -p .venv "$W/c-fb1/.venv" "$W/c-fb2/.venv"
printf 'home = /usr/bin\nversion = 3.12.3\n' > .venv/pyvenv.cfg; cp .venv/pyvenv.cfg "$W/c-fb1/.venv/"
printf 'home = /tmp/kit-fb-py/bin\nversion = 3.12.11\n' > "$W/c-fb2/.venv/pyvenv.cfg"
python3 - <<'PY'
p = "orchestration/state/decisions_pending.md"; s = open(p, encoding="utf-8").read()
s = s.replace("## 열린 결정\n", "## 열린 결정\n- [ ] 2026-01-01 배포 대상 선택 — A/B, 권고 A\n- [x] 2026-01-02 닫힌 것\n")
open(p, "w", encoding="utf-8").write(s)
PY
o=$(python3 $T/status.py --no-orca 2>&1)
check "status: 사용자 결정 대기가 현황 맨 위에(닫힌 것·양식 줄 제외), 정지 점검에도" bash -c 'sed -n 3p <<<"$0" | grep -q "^## 사용자 결정 대기 1$" && grep -q "^- 2026-01-01 배포 대상 선택" <<<"$0" && ! grep -q "닫힌 것" <<<"$0" && grep -q "^- 사용자 결정 대기 1건(가장 오래된 것 [0-9]*일째)" <<<"$0"' "$o"
check "status: 워크트리끼리 인터프리터가 다르면 소수 쪽을 알린다" bash -c 'grep -q "인터프리터 불일치 1개: /tmp/kit-fb-py/bin(c-fb2) · 다수 /usr/bin(2개)" <<<"$0"' "$o"
sedi 's|^  python: ""|  python: "/tmp/kit-fb-py/bin/python3"|' orchestration/kit.yaml
o=$(python3 $T/status.py --no-orca --stall 2>&1)
check "status: kit.yaml env.python이 있으면 그 인터프리터가 기준" bash -c 'grep -q "인터프리터 불일치 2개: /usr/bin(.*) · 기준 /tmp/kit-fb-py/bin(kit.yaml env.python)" <<<"$0"' "$o"
cp "$W/fb-kit.yaml" orchestration/kit.yaml; rm -rf .venv "$W/c-fb1/.venv" "$W/c-fb2/.venv"
o=$(python3 $T/status.py --no-orca --stall 2>&1)
check "status: 가상 환경이 없으면 인터프리터 줄 없음" bash -c '! grep -q "인터프리터 불일치" <<<"$0"' "$o"
cat > "$W/fake-orca-mail" <<'SH'
#!/bin/sh
case "$*" in
  *inbox*--full*) echo '{"ok":true,"result":{"messages":[{"id":"m1","type":"question","subject":"색상","body":"b","read":0,"created_at":"2026-01-01T00:00:00Z"},{"id":"m2","type":"status","subject":"보고","body":"b","read":0,"created_at":"2026-01-01T00:00:00Z"}]}}' ;;
  *inbox*) echo '{"ok":true,"result":{"messages":[{"id":"m1","type":"question","handled":false},{"id":"m2","type":"status","handled":true}]}}' ;;
  *) echo '{"ok":false,"error":{"message":"x"}}'; exit 1 ;;
esac
SH
chmod +x "$W/fake-orca-mail"
sedi 's/^  master_run: ""/  master_run: "run_m"/' orchestration/kit.yaml
o=$(ORCA_CLI_COMMAND="$W/fake-orca-mail" python3 $T/status.py 2>&1)
check "status: --full 목록에 handled가 없어도 기본 목록에서 채워 미처리 메일을 센다(read가 아니라 handled)" bash -c 'grep -q "마스터 메일함 (run:run_m): 미처리 1$" <<<"$0" && grep -q "^- \[question\] m1 색상" <<<"$0" && ! grep -q "\] m2 " <<<"$0"' "$o"
check "status: 마스터 메일함에 오래 남은 미처리 메일을 정지 점검이 알린다" bash -c 'grep -q "마스터 메일 미처리 1건(가장 오래된 것 [0-9]*시간째): 알림이 빠졌을 수 있다" <<<"$0"' "$o"
sedi 's/mail_stale_hours: 2/mail_stale_hours: 0/' orchestration/kit.yaml
o=$(ORCA_CLI_COMMAND="$W/fake-orca-mail" python3 $T/status.py --stall 2>&1)
check "status: status.mail_stale_hours 0이면 끈다" bash -c '! grep -q "마스터 메일 미처리" <<<"$0"' "$o"
cp "$W/fb-kit.yaml" orchestration/kit.yaml
# 7. 부하 기록·부하 대기
echo "7.50 6.00 5.00 3/900 1" > "$W/fb-load"
o=$(KIT_LOADAVG_FILE="$W/fb-load" $T/run_logged.sh 20 "$W/fb-rl.log" -- sh -c 'echo done'; echo "rc=$?")
check "run_logged: 요약 줄과 로그 끝 줄에 실행 중 최대 load" bash -c 'grep -q "^run_logged: rc=0 · .* · 최대 load 7.50 (코어 " <<<"$0" && tail -1 "$1" | grep -q "^\[run_logged\] 실행 중 최대 load average(1분) 7.50 · 코어 " && grep -q "rc=0" <<<"$0"' "$o" "$W/fb-rl.log"
o=$(KIT_LOADAVG_FILE="$W/fb-load" KIT_SLOT_LOAD_WAIT=1 KIT_SLOT_POLL=1 $T/slot.sh --max-load 4 -n 2 fbt -- echo ran 2>&1)
check "slot --max-load: 부하가 높으면 미루고, 기다릴 만큼 기다린 뒤에는 알리고 시작한다" bash -c 'grep -q "load 7.50 > 4 — 내려갈 때까지 시작을 미룬다" <<<"$0" && grep -q "그대로 시작한다" <<<"$0" && grep -qx ran <<<"$0"' "$o"
o=$(KIT_LOADAVG_FILE="$W/fb-load" $T/slot.sh --max-load 8 fbt -- echo ran 2>&1)
check "slot --max-load: 부하가 낮으면 바로 시작" test "$o" = ran
check "slot --max-load: 숫자가 아니면 거부(2)" bash -c "$T/slot.sh --max-load x fbt -- true 2>/dev/null; test \$? -eq 2"
check "slot: 예전 꼴(-n 먼저)도 그대로" bash -c "test \"\$($T/slot.sh -n 2 fbt -- echo ok 2>/dev/null)\" = ok"
# ── 적대적 검토에서 찾은 것
# (a) advance: 메일 시각을 읽게 되면서 켜진 나이 기준이 중단 중에 온 보고를 조용히 버리지 않는다
cat > "$W/fake-orca-adv" <<'SH'
#!/bin/sh
case "$*" in
  *inbox*) cat "$FAKE_INBOX" ;;
  *worker-list*) echo '{"ok":true,"result":{"workers":[]}}' ;;
  *) echo '{"ok":false,"error":{"message":"x"}}'; exit 1 ;;
esac
SH
chmod +x "$W/fake-orca-adv"
python3 - "$W" <<'PY'
import datetime as dt, json, sys
old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
m = {"id": "msg_fb_old", "type": "worker_done", "read": 0, "sequence": 7, "created_at": old, "subject": "done",
     "body": "결과: 부분\n남은 것: 2건", "payload": json.dumps({"dispatchId": "ctx_def456"})}
json.dump({"ok": True, "result": {"messages": [m]}}, open(sys.argv[1] + "/fb-adv-inbox.json", "w"))
PY
sedi 's/^  work_run: ""/  work_run: "run_x"/' orchestration/kit.yaml
fb_last() { python3 -c "
import sys, time; sys.path.insert(0, 'orchestration/tools'); import store
from pathlib import Path
v = float(sys.argv[1]); store.kv_set(Path('.').resolve(), 'advance', ({'processed': [], 'last_run': time.time() - v} if v else {}), indent=1)" "$1"; }
fb_adv() { FAKE_INBOX="$W/fb-adv-inbox.json" ORCA_CLI_COMMAND="$W/fake-orca-adv" python3 $T/advance.py --dry-run 2>&1; }
fb_last 0; o=$(fb_adv)
check "advance: 처음 실행에서 하루 넘은 보고는 건너뛰되 조용히 버리지 않는다(메일 ID와 다시 처리하는 법)" bash -c 'grep -q "^\[참고\] 24시간 넘은 메일 1건은 건너뛰었다(처음 실행: msg_fb_old).*--message" <<<"$0" && ! grep -q "^\[판단\]" <<<"$0"' "$o"
fb_last 259200; o=$(fb_adv)
check "advance: 지난 실행 뒤에 온 보고는 하루가 넘었어도 처리한다(잠정 중단·결정 대기 뒤 재개)" bash -c 'grep -q "^\[판단\] X-FB: 부분 완료" <<<"$0" && ! grep -q "건너뛰었다" <<<"$0"' "$o"
fb_last 3600; o=$(fb_adv)
check "advance: 지난 실행 전에 온 하루 넘은 메일은 건너뛴다고 알린다" bash -c 'grep -q "건너뛰었다(지난 실행 전에 온 것: msg_fb_old)" <<<"$0" && ! grep -q "^\[판단\]" <<<"$0"' "$o"
fb_last 0; cp "$W/fb-kit.yaml" orchestration/kit.yaml
# (b) evidence_lint: 이메일 규칙을 좁히면서 계정@IP가 빠지지 않는다
mkdir -p docs/06_evidence/X-FB; printf 'ssh deploy@10.0.0.5 uptime\n' > docs/06_evidence/X-FB/ip.md
check "evidence_lint: 계정@IP(ssh 대상)는 따로 잡는다" bash -c "python3 $T/evidence_lint.py docs/06_evidence/X-FB/ip.md 2>&1 | grep -q '계정@IP'"
rm -rf docs/06_evidence/X-FB
# (c) run_logged: 시작할 때의 부하도 남긴다(명령 자신이 만든 부하와 가르는 근거)
o=$(KIT_LOADAVG_FILE="$W/fb-load" $T/run_logged.sh 20 "$W/fb-rl2.log" -- true)
check "run_logged: 요약·로그에 시작할 때의 load" bash -c 'grep -q " · 시작 load 7.50 · 최대 load 7.50 (코어 " <<<"$0" && tail -1 "$1" | grep -q "시작할 때 7.50$"' "$o" "$W/fb-rl2.log"
# (d) slot --max-load: 기다리는 동안 대기 표시를 남긴다(현황이 '슬롯 대기'로 본다)
sd="$(cd "$(git rev-parse --git-common-dir)" && pwd)/orca-kit/slots"
KIT_LOADAVG_FILE="$W/fb-load" KIT_SLOT_LOAD_WAIT=3 KIT_SLOT_POLL=1 $T/slot.sh --max-load 4 fbw -- true 2>/dev/null & sp=$!
sleep 1.2; mk=$(cat "$sd"/fbw.wait.* 2>/dev/null); wait "$sp"
check "slot --max-load: 부하 대기 중 대기 표시가 있고 끝나면 지운다" bash -c 'grep -q "(부하 대기: load > 4) true" <<<"$0" && ! ls "$1"/fbw.wait.* >/dev/null 2>&1' "$mk" "$sd"
check "slot: KIT_SLOT_LOAD_WAIT가 숫자가 아니어도 설정을 읽는 데서 멈추지 않는다(부하가 낮으면 바로 시작)" bash -c "test \"\$(KIT_LOADAVG_FILE='$W/fb-load' KIT_SLOT_LOAD_WAIT=x $T/slot.sh --max-load 8 fbw -- echo ok 2>/dev/null)\" = ok"
# (e) status: 인터프리터가 동수로 갈리면 한쪽을 다수로 지목하지 않는다 · 링크로 걸린 env.python
mkdir -p "$W/c-fb1/.venv" "$W/c-fb2/.venv" "$W/fb-pybin"
printf 'home = /usr/bin\n' > "$W/c-fb1/.venv/pyvenv.cfg"; printf 'home = /tmp/kit-fb-py/bin\n' > "$W/c-fb2/.venv/pyvenv.cfg"
o=$(python3 $T/status.py --no-orca --stall 2>&1)
check "status: 인터프리터가 동수로 갈리면 둘 다 보이고 기준을 적으라고 한다" bash -c 'grep -q "인터프리터 불일치 2개: .*동수" <<<"$0" && ! grep -q "다수 " <<<"$0"' "$o"
printf 'home = /usr/bin\n' > "$W/c-fb2/.venv/pyvenv.cfg"; ln -sf "$(command -v python3)" "$W/fb-pybin/python3"
pyhome=$(python3 -c "import os,sys; print(os.path.dirname(os.path.realpath(sys.argv[1])))" "$(command -v python3)")
printf 'home = %s\n' "$pyhome" > "$W/c-fb1/.venv/pyvenv.cfg"; cp "$W/c-fb1/.venv/pyvenv.cfg" "$W/c-fb2/.venv/pyvenv.cfg"
sedi "s|^  python: \"\"|  python: \"$W/fb-pybin/python3\"|" orchestration/kit.yaml
o=$(python3 $T/status.py --no-orca --stall 2>&1)
check "status: env.python이 다른 폴더의 링크여도 실제 인터프리터 폴더와 같으면 불일치가 아니다" bash -c '! grep -q "인터프리터 불일치" <<<"$0"' "$o"
cp "$W/fb-kit.yaml" orchestration/kit.yaml; rm -rf "$W/c-fb1/.venv" "$W/c-fb2/.venv"
# (f) 매니저 기동도 모델을 고정할 수 있다(안 주면 계정 기본값에 기댄다고 알린다)
o=$($KIT bootstrap --target "$F" --step manager --dry-run 2>&1)
check "bootstrap manager: 모델을 안 적었으면 계정 기본값으로 뜬다고 알린다" bash -c 'grep -q "매니저를 모델 지정 없이 띄운다" <<<"$0" && ! grep -q -- "--model" <<<"$0"' "$o"
sedi 's/^  manager_model: ""/  manager_model: "claude-opus-5-5"/; s/^  manager_effort: ""/  manager_effort: "high"/' orchestration/kit.yaml
o=$($KIT bootstrap --target "$F" --step manager --dry-run 2>&1)
check "bootstrap manager: kit.yaml orca.manager_model·manager_effort로 띄운다" bash -c 'grep -q -- "--model claude-opus-5-5 --effort high" <<<"$0" && ! grep -q "모델 지정 없이" <<<"$0"' "$o"
cp "$W/fb-kit.yaml" orchestration/kit.yaml
git worktree remove --force "$W/c-fb1"; git worktree remove --force "$W/c-fb2"

echo "[hosts] 호스트 대장·배치(있는 환경 먼저)"
cat > "$W/fake-orca-hosts.py" <<'PY'
import json, os, sys
a = sys.argv[1:]
env = a[a.index("--environment") + 1] if "--environment" in a else ""
cmd = " ".join(x for x in a if not x.startswith("--") and x != env)
mode = os.environ.get("FAKE_HOSTS", "")
def out(r): print(json.dumps({"ok": True, "result": r})); sys.exit(0)
if cmd == "host list":
    out({"hosts": [{"kind": "local", "name": "this machine", "id": "local", "machineName": "master"},
                   {"kind": "ssh", "name": "mac", "id": "ssh-1", "connected": False},
                   {"kind": "environment", "name": "ws", "id": "env-ws"}, {"kind": "environment", "name": "down", "id": "env-down"}]})
if env == "env-down":
    print(json.dumps({"ok": False, "error": {"message": "runtime unreachable"}})); sys.exit(1)
loc = env == "local"
if cmd == "host name": out({"machineName": "master" if loc else "WS-PC", "platform": "linux" if loc else "win32"})
if cmd == "diagnostics memory":
    avail = (1 if mode == "master-full" else 20) if loc else (2 if mode == "ws-full" else 16)
    out({"host": {"totalMemory": 32 * 2**30, "availableMemory": avail * 2**30, "memoryUsagePercent": 100 - avail * 3, "cpuCoreCount": 16, "loadAverage1m": 0.5 if loc else 0}})
if cmd == "agent installed": out({"agents": [{"id": "claude"}, {"id": "codex"}]})
if cmd == "agent list": out({"agents": [{"agent": "claude", "state": "working", "hostId": "local"}, {"agent": "codex", "state": "idle", "hostId": "local"},
                                        {"agent": "codex", "state": "working", "hostId": "runtime:other"}]})
if cmd == "project setups":
    rows = ([{"projectId": "github:o/shared", "hostId": "local", "path": "/src/shared", "displayName": "shared", "setupState": "ready"},
             {"projectId": "repo:aaa", "hostId": "local", "path": "/src/solo", "displayName": "solo", "setupState": "ready"}] if loc else
            [{"projectId": "github:o/shared", "hostId": "local", "path": "C:\\src\\Shared2", "displayName": "Shared2", "setupState": "ready"},
             {"projectId": "github:o/winonly", "hostId": "local", "path": "C:\\src\\winonly", "displayName": "winonly", "setupState": "ready"},
             {"projectId": "github:o/far", "hostId": "ssh:x", "path": "/far", "displayName": "far", "setupState": "ready"}])
    out({"setups": rows})
print(json.dumps({"ok": False})); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$W/fake-orca-hosts.py" > "$W/fake-orca-hosts"; chmod +x "$W/fake-orca-hosts"
printf 'hosts:\n  ws: {tools: [docker, unity], gpu: "RX 7900", max_agents: 6}\n' > "$W/hosts.yaml"
HO="env ORCA_CLI_COMMAND=$W/fake-orca-hosts KIT_HOSTS_CONFIG=$W/hosts.yaml python3 $K/tools/hosts.py"
o=$($HO list --refresh 2>&1)
check "hosts list: 로컬·페어링 서버 수집, SSH 대상·응답 없는 서버는 쓸 수 없음으로" bash -c 'grep -q "● master .*자리 있음" <<<"$0" && grep -q "● ws .*WS-PC · win32" <<<"$0" && grep -q "✗ mac .*orca serve" <<<"$0" && grep -q "✗ down .*runtime unreachable" <<<"$0"' "$o"
check "hosts list: 다른 호스트의 열린 에이전트·SSH 대상 프로젝트는 세지 않는다" bash -c 'grep -q "열림 2 (일하는 중 1)" <<<"$0" && ! grep -q "far" <<<"$0"' "$o"
check "hosts list: 다른 호스트의 환경은 설정에 적은 값" bash -c 'grep -q "GPU RX 7900 · 도구 docker, unity (설정에 적은 값)" <<<"$0"' "$o"
check "hosts list: 두 호스트에 올라간 프로젝트를 중복 후보로" bash -c 'grep -q "github:o/shared: master /src/shared · ws C:" <<<"$0"' "$o"
check "hosts: 캐시에 계정·이메일 없음" bash -c '! grep -qiE "email|account|@" "$XDG_CACHE_HOME/orca-kit/hosts.json"'
o=$($HO place --project shared 2>&1); rc=$?
check "place: 올라가 있고 자리 있는 호스트를 그대로(새로 만들 것 없음)" bash -c 'test "$1" = 0 && grep -q "판정: 기존 환경 재사용 → master" <<<"$0" && grep -q "다음 후보: ws" <<<"$0" && ! grep -q setup-clone <<<"$0"' "$o" "$rc"
o=$($HO place --project winonly --json 2>&1)
check "place: 한 곳에만 있으면 여유가 더 큰 다른 호스트가 있어도 그곳" bash -c 'python3 -c "import json,sys; r=json.loads(sys.argv[1]); assert r[\"choice\"]==\"ws\" and r[\"action\"]==\"reuse\" and r[\"on\"]==\"env-ws\", r" "$0"' "$o"
o=$(FAKE_HOSTS=ws-full $HO place --project winonly --refresh 2>&1)
check "place: 기존 호스트가 꽉 찼을 때만 새 환경(이유와 클론 명령을 보여 주기만)" bash -c 'grep -q "판정: 새 환경 필요 → master" <<<"$0" && grep -q "기존 호스트 ws: 남은 메모리 2.0GB < 4GB" <<<"$0" && grep -q "orca project setup-clone --project github:o/winonly --host local" <<<"$0"' "$o"
o=$(FAKE_HOSTS=ws-full $HO place --project winonly --needs os=win32 --refresh 2>&1); rc=$?
check "place: 요구를 갖춘 곳이 꽉 차면 보낼 곳 없음(종료코드 1)" bash -c 'test "$1" = 1 && grep -q "판정: 보낼 곳 없음" <<<"$0" && grep -q "master: 없음 os=win32" <<<"$0"' "$o" "$rc"
o=$($HO place --needs unity --refresh 2>&1)
check "place: 자원 작업은 요구를 이미 갖춘 호스트로(--on)" bash -c 'grep -q "판정: 실행할 곳 → ws  (--on env-ws)" <<<"$0"' "$o"
o=$($HO place --project brandnew --needs gz 2>&1); rc=$?
check "place: 어디에도 없는 도구면 구축 후보와 없는 것을 알린다" bash -c 'test "$1" = 1 && grep -q "환경을 새로 갖춘다면 .*없는 것 gz" <<<"$0"' "$o" "$rc"
o=$(env ORCA_CLI_COMMAND=$W/fake-orca-hosts KIT_HOSTS_CONFIG=$W/none.yaml python3 $K/tools/hosts.py place --needs unity --refresh --json 2>&1)
check "place: 적어 두지 않은 호스트의 도구는 '모름'(있다고 치지 않는다)" bash -c 'python3 -c "import json,sys; r=json.loads(sys.argv[1]); assert r[\"choice\"] is None and r[\"build\"][\"host\"]==\"ws\" and r[\"build\"][\"unknown\"]==[\"unity\"], r" "$0"' "$o"
o=$(env ORCA_CLI_COMMAND=$W/fake-orca-hosts KIT_HOSTS_CONFIG=$W/hosts.yaml $KIT hosts dupes --refresh 2>&1)
check "kit.py hosts: 키트의 hosts.py로 넘긴다" grep -q "github:o/shared" <<<"$o"

echo "[kf] v0.25 현장 피드백(운영 효율: 왕복·수동 단계·오탐·문맥)"
G="$W/kf"; rm -rf "${G:?}" "$W/kf.git" "$W/kf-wt" "$W/kf-int" "$W/kf-xdg" "$W/kf-tr"; mkdir -p "$G"
git -C "$G" init -q -b main; git -C "$G" commit -q --allow-empty -m root
$KIT init --target "$G" --answers "$K/examples/demo-project/answers.yaml" --git-remote origin >/dev/null 2>&1
cd "$G" && git add -A && git commit -qm "[L0] init"
git init -q --bare "$W/kf.git"; git remote add origin "$W/kf.git"; git push -q origin main
check "init: digest.py 설치 · kit.yaml에 전이 여유·터미널 해제·제한 예외 키" bash -c 'test -x orchestration/tools/digest.py && grep -q "^  transition_grace_min: 10" orchestration/kit.yaml && grep -q "^  release_on_merge: true" orchestration/kit.yaml && grep -q "^  restricted_allow: \[\]" orchestration/kit.yaml'
# KF-01 · KF-05 · KF-09: 매니저 명세
check "매니저 기동 절차(manager-start.md): 기동 보고는 question · 마스터가 남긴 변경은 묻지 않고 커밋 / 인계는 manager-ops.md" bash -c "grep -q -- \"--type question --subject '매니저 기동'\" orchestration/sessions/procedures/manager-start.md && grep -q '묻지 않고 같이 커밋한다' orchestration/sessions/procedures/manager-start.md && grep -q '^## 매니저 교체' orchestration/sessions/procedures/manager-ops.md && grep -q 'orchestration/state/handoff/manager.md' orchestration/sessions/procedures/manager-ops.md && grep -q '^## 6. 교체' orchestration/sessions/MANAGER.md"
check "MANAGER.md: kit.yaml·Orca 가이드·보고서를 통째로 읽지 않게 한다" bash -c "grep -q 'kitcfg.py --brief' orchestration/sessions/MANAGER.md && grep -q 'digest.py <ID>' orchestration/sessions/MANAGER.md && ! grep -q '가이드를 한 번 읽는다' orchestration/sessions/MANAGER.md"
check "MASTER.md: 매니저 교체(2.3) · 이미 정한 결정 거르기 · 상호 의존 · 제한 패턴 예외" bash -c "grep -q '^### 2.3 매니저 교체' orchestration/sessions/MASTER.md && grep -q '^### 2.2 장비 전체' orchestration/sessions/MASTER.md && grep -q '이미 정한 것은 다시 묻지 않는다' orchestration/sessions/MASTER.md && grep -q '상호 의존' orchestration/sessions/MASTER.md && grep -q 'restricted_allow' orchestration/sessions/MASTER.md"
# KF-10 · KF-11 · KF-12 · KF-17: W0 초안
check "tasks.yaml W0: F-00b가 확정 거르기·상호 의존·제한 패턴 충돌을 요구 · 골격 전 작업은 build: none" bash -c "python3 - <<'PY'
import yaml
t = {x['id']: x for x in yaml.safe_load(open('orchestration/tasks.yaml'))['tasks']}
a = t['F-00b']['acceptance']
assert '확정' in a and '상호 의존' in a and '배포 제한' in a, a
assert all(t[i].get('build') == 'none' for i in ('F-00a', 'F-00b', 'F-01', 'F-02')) and 'build' not in t['F-03'], [(i, t[i].get('build')) for i in t]
PY"
# KF-16 · KF-17: 명세 렌더링
python3 $T/render_spec.py --stdout F-01 > "$W/kf-f01.md" 2>/dev/null
check "명세: 계약 수정 금지에 '쓰기 범위 안은 예외' · 골격 전 작업은 전체 빌드·시험 로그를 요구하지 않는다" bash -c "grep -q \"위 '쓰기 범위'에 든 경로는 예외다\" '$W/kf-f01.md' && grep -q 'build: none' '$W/kf-f01.md' && grep -q '이 일로 .ask.하지 않는다' '$W/kf-f01.md' && ! grep -q '{build_note}' '$W/kf-f01.md'"
python3 $T/render_spec.py --stdout F-03 > "$W/kf-f03.md" 2>/dev/null
check "명세: 골격을 만드는 작업(F-03)부터는 그 문구가 없다 · 여유가 있으면 부분으로 끝내지 않는다" bash -c "! grep -q 'build: none' '$W/kf-f03.md' && ! grep -q '{build_note}' '$W/kf-f03.md' && grep -q '여유가 있으면 부분으로 끝내지 않는다' '$W/kf-f03.md'"
check "검토 명세: 골격 전 작업이면 전체 빌드·시험 로그가 없는 것을 지적하지 않게 한다" bash -c "python3 - <<'PY'
import sys; sys.path.insert(0, 'orchestration/tools')
import render_spec as r, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo); tasks = kitlib.all_tasks(repo, cfg)[1]
assert '지적하지 않고' in r.review_task(tasks['F-01'], cfg)['acceptance'] and '지적하지 않고' not in r.review_task(tasks['F-03'], cfg)['acceptance']
PY"
# KF-18: 구현이 있는 L0에도 닫힌 목록 경고 · 부분 완료에 워커 문맥
o=$(python3 $T/validate_dag.py 2>&1)
check "validate_dag: 구현이 있는 L0(F-01~F-03)에 guarantees 경고, 기획 작업(F-00a·F-00b)에는 없음" bash -c 'grep -q "F-01: guarantees(만들 것의 닫힌 목록) 없음" <<<"$0" && grep -q "F-03: guarantees(만들 것의 닫힌 목록)" <<<"$0" && ! grep -q "F-00a: guarantees" <<<"$0" && ! grep -q "F-00b: guarantees" <<<"$0"' "$o"

# KF-04: 워커가 보고한 직후의 틈은 '고아'가 아니다
check "status.transitions: 보고 1분 뒤는 전이 중, 20분 뒤는 전이 누락, 보고 없는 것은 고아" bash -c "python3 - <<'PY'
import sys, time; sys.path.insert(0, 'orchestration/tools')
import status
now = time.time()
s = {'running': ['A', 'B', 'C', 'D'], '_cfg': {},
     'orca': {'workers': [{'kit_id': 'D'}], 'by_dispatch': {'d1': {'dispatch': 'd1', 'kit_id': 'A'}, 'd2': {'dispatch': 'd2', 'kit_id': 'B'}},
              'done_at': {'d1': now - 60, 'd2': now - 1200}}}
mv, orph = status.transitions(s, now)
assert [i for i, _ in mv] == ['A'] and [(i, a is None) for i, a in orph] == [('B', False), ('C', True)], (mv, orph)
assert 'A(1분 전 보고)' in status.moving_note(s)
d = status.done_times([{'type': 'worker_done', 'payload': '{\"dispatchId\": \"ctx_1\"}', 'created_at': '2026-12-13T15:17:38Z'},
                       {'type': 'status', 'payload': None, 'created_at': '2026-12-13T15:18:00Z'}])
assert list(d) == ['ctx_1'] and d['ctx_1'] > 0, d
PY"
cat > "$W/fake-orca-kf.py" <<'PY'
import json, os, sys, time
a = sys.argv[1:]
open(os.environ.get("FAKE_KF_LOG", os.devnull), "a").write(" ".join(a) + "\n")
cmd = " ".join(a[:2])
def out(r): print(json.dumps({"ok": True, "result": r})); sys.exit(0)
ago = os.environ.get("FAKE_KF_DONE_AGO", "")
if cmd == "orchestration inbox":
    msgs = []
    if ago and "run:run_kf" in a:
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - float(ago)))
        msgs = [{"id": "msg_kf1", "type": "worker_done", "subject": "X-KF 완료", "body": os.environ.get("FAKE_KF_BODY", "결과: 통과"), "read": 0 if os.environ.get("FAKE_KF_BODY") else 1, "handled": not os.environ.get("FAKE_KF_BODY"), "created_at": ts,
                 "payload": json.dumps({"taskId": "task_kf", "dispatchId": "ctx_kfdone01", "outcome": "succeeded"})}]
    out({"messages": msgs, "count": len(msgs)})
if cmd == "orchestration worker-list":
    if "run_master" in a:
        out({"workers": [{"dispatchId": "ctx_01d01d01", "state": "abandoned", "terminal": "term_old", "terminalState": "retained"}]})
    st = os.environ.get("FAKE_KF_TERM", "retained")
    out({"workers": [{"dispatchId": "ctx_kfdone01", "taskId": "task_kf", "state": "succeeded", "liveness": "live", "terminal": "term_w1",
                      "terminalState": st, "workspace": "rid::" + os.environ.get("FAKE_KF_WT", "/nonexistent/x-kf")}]})
if cmd == "orchestration task-list":
    out({"tasks": [{"id": "task_kf", "title": "X-KF", "status": "completed"}]})
if cmd == "orchestration worker-start":
    out({"dispatchId": "ctx_aa11bb22", "taskId": "task_new"})
if cmd in ("orchestration worker-abandon", "orchestration worker-release", "terminal close", "orchestration send"):
    out({"id": "msg_fwd0001"})
if cmd == "worktree list":
    out({"worktrees": []})
print(json.dumps({"ok": False, "error": {"message": "fake: " + cmd}})); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$W/fake-orca-kf.py" > "$W/fake-orca-kf"; chmod +x "$W/fake-orca-kf"
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-KF
  title: 전이 틈 시험
  layer: L2
  module: api
  branch: req/X-KF
  base: int/api
  deps: []
  write_scope: [api/kf.py]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  status: running
YAML
sedi 's/^  work_run: ""/  work_run: "run_kf"/; s/^  master_run: ""/  master_run: "run_master"/' orchestration/kit.yaml
KFO="env ORCA_CLI_COMMAND=$W/fake-orca-kf KIT_NO_CLI_UPDATE=1"
o=$($KFO FAKE_KF_DONE_AGO=40 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: 워커가 40초 전에 보고했으면 '전이 중'으로만 적고 고아·대기할 것 없음을 내지 않는다" bash -c 'grep -q "전이 중 X-KF(0분 전 보고)" <<<"$0" && ! grep -q "running 고아" <<<"$0" && ! grep -q "대기할 것 없음" <<<"$0" && ! grep -q "전이 누락" <<<"$0"' "$o"
o=$($KFO FAKE_KF_DONE_AGO=1800 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: 보고 뒤 여유 시간을 넘기면 '전이 누락' → advance.py" bash -c 'grep -q "전이 누락 X-KF(30분 전 보고).*advance.py" <<<"$0" && ! grep -q "running 고아" <<<"$0" && ! grep -q "전이 중" <<<"$0"' "$o"
o=$($KFO python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: 보고 기록이 없으면 그대로 'running 고아'" bash -c 'grep -q "running 고아 X-KF" <<<"$0"' "$o"

# KF-14: merged가 되면 끝난 워커 터미널을 바로 해제한다
python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import store, kitlib
store.add_dispatch(kitlib.repo_root(), title="X-KF", otid="task_kf", did="ctx_kfdone01", name="x-kf", ts="2026-12-14 00:00:00", agent="codex", model="gpt", effort="high")
PY
# KF-18: 부분 완료 보고에는 그 워커의 마지막 문맥을 같이 보인다(여유가 크면 같은 세션에 잇는 길)
mkdir -p "$W/kf-wtu"; wslug=$(python3 -c "import re,sys; print(re.sub(r'[^A-Za-z0-9]', '-', sys.argv[1]))" "$(cd "$W/kf-wtu" && pwd -P)")
mkdir -p "$W/kf-tr/projects/$wslug"
kf_ctx() { python3 -c "
import json, sys
u = {'type': 'assistant', 'timestamp': __import__('time').strftime('%Y-%m-%dT%H:%M:%SZ', __import__('time').gmtime()), 'message': {'id': 'msg_w1', 'role': 'assistant', 'usage': {'input_tokens': 10, 'cache_read_input_tokens': int(sys.argv[2]), 'cache_creation_input_tokens': 0, 'output_tokens': 5}, 'content': []}}
open(sys.argv[1], 'w').write(json.dumps(u) + chr(10))" "$W/kf-tr/projects/$wslug/w1.jsonl" "$1"; }
kf_adv() { $KFO FAKE_KF_DONE_AGO=60 FAKE_KF_BODY="결과: 부분
남은 것: 4건" FAKE_KF_WT="$W/kf-wtu" KIT_TRANSCRIPT_DIRS="$W/kf-tr" KIT_CODEX_SESSIONS="$W/none" python3 $T/advance.py --dry-run 2>&1; }
kf_ctx 70000; o=$(kf_adv)
check "advance: 부분 완료인데 워커 문맥이 기준의 절반 아래면 같은 세션에 잇는 길을 알려 준다" bash -c 'grep -q "^\[판단\] X-KF: 부분 완료 .* 워커 문맥 70k(기준 300k의 23%) — 여유가 크다: .*launch.sh --retry <파일> --suffix p1 X-KF" <<<"$0"' "$o"
kf_ctx 240000; o=$(kf_adv)
check "advance: 문맥이 실제로 찼으면 문맥만 적고 새 차수 안내 그대로" bash -c 'grep -q "^\[판단\] X-KF: 부분 완료 → 보고의 남은 목록으로 다음 차수.* 워커 문맥 240k(기준 300k의 80%)$" <<<"$0" && ! grep -q "여유가 크다" <<<"$0"' "$o"
: > "$W/kf-rel.log"
o=$($KFO FAKE_KF_LOG="$W/kf-rel.log" python3 $T/task_status.py X-KF review 2>&1)
check "task_status: merged 전에는 터미널을 해제하지 않는다(보완이 같은 세션을 이어 쓴다)" bash -c '! grep -q worker-release "$1" && ! grep -q "터미널" <<<"$0"' "$o" "$W/kf-rel.log"
o=$($KFO FAKE_KF_LOG="$W/kf-rel.log" python3 $T/task_status.py X-KF merged 2>&1)
check "task_status merged: 그 작업의 끝난 워커 터미널을 해제한다" bash -c 'grep -q "끝난 워커 터미널 1개 해제" <<<"$0" && grep -q "orchestration worker-release --dispatch ctx_kfdone01" "$1"' "$o" "$W/kf-rel.log"
: > "$W/kf-rel.log"
o=$($KFO FAKE_KF_TERM=released FAKE_KF_LOG="$W/kf-rel.log" python3 $T/task_status.py X-KF merged 2>&1)
check "task_status merged: 이미 해제된 터미널은 다시 건드리지 않는다" bash -c '! grep -q worker-release "$0"' "$W/kf-rel.log"
sedi 's/^  release_on_merge: true/  release_on_merge: false/' orchestration/kit.yaml
o=$($KFO FAKE_KF_LOG="$W/kf-rel.log" python3 $T/task_status.py X-KF merged 2>&1)
check "cleanup.release_on_merge: false면 해제하지 않는다" bash -c '! grep -q worker-release "$0"' "$W/kf-rel.log"
sedi 's/^  release_on_merge: false/  release_on_merge: true/' orchestration/kit.yaml

# KF-13: 내용만 옮긴 병합(해시가 다르다)도 '들어 있음'으로 본다
git branch int/api main; git push -q origin int/api
git worktree add -q -b acct/x-kf "$W/kf-wt/x-kf" main
(cd "$W/kf-wt/x-kf" && mkdir -p api && echo one > api/kf.py && git add -A && git commit -qm "[X-KF] a" && echo two >> api/kf.py && git commit -qam "[X-KF] b")
git worktree add -q "$W/kf-int" int/api
(cd "$W/kf-int" && git merge -q --squash acct/x-kf >/dev/null 2>&1 && git commit -qm "[G] X-KF 내용 반영" && git push -q origin int/api)
git fetch -q origin
h=$(git -C "$W/kf-wt/x-kf" rev-parse HEAD)
check "worktree_sweep --merged: 스쿼시로 옮긴 내용은 content(0), 조상이면 ancestor(0)" bash -c "test \"\$(python3 $T/worktree_sweep.py --merged $h origin/int/api)\" = content && test \"\$(python3 $T/worktree_sweep.py --merged \$(git rev-parse main) origin/int/api)\" = ancestor"
o=$($KFO KIT_RUN=run_none $T/cleanup_worker.sh --dry-run x-kf req/X-KF int/api 2>&1); rc=$?
check "cleanup_worker: 원격에 올린 적 없는 워커 브랜치도 내용이 상위에 있으면 정리한다(미푸시로 막지 않는다)" bash -c 'test "$1" = 0 && grep -q "조건 충족: x-kf" <<<"$0" && grep -q "내용이 origin/int/api에 다 들어 있다" <<<"$0" && ! grep -q "미푸시" <<<"$0"' "$o" "$rc"
check "worktree_sweep.classify: merged 작업의 워크트리는 해시가 달라도 내용이 기준에 있으면 '정리'" bash -c "python3 - <<'PY'
import sys; sys.path.insert(0, 'orchestration/tools')
import worktree_sweep as w, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo); tasks = kitlib.all_tasks(repo, cfg)[1]
res = w.classify(repo, cfg, tasks, [], [{'path': '$W/kf-wt/x-kf', 'branch': 'acct/x-kf', 'lastActivityAt': 0}])
v, why, info = res[0]
assert v == w.SAFE and '내용이 기준에 다 들어 있다' in why and info.get('content') and info['kit_id'] == 'X-KF', res
PY"
(cd "$W/kf-wt/x-kf" && echo three >> api/kf.py && git commit -qam "[X-KF] c")
o=$($KFO KIT_RUN=run_none $T/cleanup_worker.sh --dry-run x-kf req/X-KF int/api 2>&1); rc=$?
check "cleanup_worker: 상위에 없는 커밋이 생기면 보류(지우지 않는다)" bash -c 'test "$1" = 1 && grep -q "보류 x-kf: origin/int/api에 들어 있지 않다" <<<"$0"' "$o" "$rc"
git worktree remove --force "$W/kf-wt/x-kf"; git worktree remove --force "$W/kf-int"; git branch -q -D acct/x-kf

# KF-12: 제한 패턴의 예외 경로(공개 출처 파일)
git checkout -q -b req/kf-pdf; mkdir -p third_party/pub docs/x; echo p > third_party/pub/spec.pdf; git add -A; git commit -qm "[x] 공개 사양"
hk() { printf 'refs/heads/req/kf-pdf %s refs/heads/req/kf-pdf 0000000000000000000000000000000000000000\n' "$(git rev-parse HEAD)" | python3 $T/hooks/pre-push origin "$W/kf.git" 2>&1; }
o=$(hk); rc=$?
check "pre-push: 제한 패턴에 걸리는 파일은 막는다(예외 없음)" bash -c 'test "$1" = 1 && grep -q "배포 제한 파일 third_party/pub/spec.pdf" <<<"$0"' "$o" "$rc"
sedi 's|^  restricted_allow: \[\]|  restricted_allow: ["third_party/pub/"]|' orchestration/kit.yaml
o=$(hk); rc=$?
check "pre-push: project.restricted_allow 경로 안은 통과" test "$rc" = 0
echo q > docs/x/own.pdf; git add -A; git commit -qm "[x] 우리 문서"
o=$(hk); rc=$?
check "pre-push: 예외 경로 밖의 제한 파일은 여전히 막는다" bash -c 'test "$1" = 1 && grep -q "docs/x/own.pdf" <<<"$0" && ! grep -q "spec.pdf" <<<"$0"' "$o" "$rc"
git checkout -q -f main; git branch -q -D req/kf-pdf; git checkout -q -- orchestration/kit.yaml 2>/dev/null
sedi 's/^  work_run: ""/  work_run: "run_kf"/; s/^  master_run: ""/  master_run: "run_master"/' orchestration/kit.yaml

# KF-08: 매니저 문맥 — 설정 요약 · 보고서 요약 · 문맥을 키운 것
o=$(python3 $T/kitcfg.py --brief 2>&1)
check "kitcfg --brief: 주석·빈 값 없이 원본의 절반 이하" bash -c 'test "$(wc -c <<<"$0")" -lt $(( $(wc -c < orchestration/kit.yaml) / 2 )) && grep -q "^orca: {.*work_run: run_kf" <<<"$0" && test "$(grep -c "#" <<<"$0")" = 1' "$o"
check "kitcfg --brief <절>: 그 절만 · 한 값 읽기는 그대로" bash -c "test \"\$(python3 $T/kitcfg.py --brief orca | grep -c '^[a-z]')\" = 1 && test \"\$(python3 $T/kitcfg.py orca.work_run)\" = run_kf"
mkdir -p docs/06_evidence/X-KF
cat > docs/06_evidence/X-KF/report.md <<'MD'
# 증적 보고서: X-KF 전이 틈 시험

| 항목 | 내용 |
|---|---|
| 요구사항 | R-API-009 |
| 결과 | 부분 |

## 1. 구현 요약
- 긴 설명 줄 하나 SECRET-BODY-LINE
- 긴 설명 줄 둘

## 2. 시험
### 완료 판정 대조
| 완료 판정 항목 | 입증 시험·로그 | 판정 |
|---|---|---|
| 판정 항목 가 (불일치 0건) | T-01 | 충족 |
| 판정 항목 나 | T-02 | 미충족 |
| 판정 항목 다 | T-03 | 부분(모의) |
- 실행 명령: 아주 긴 명령 줄

## 4. 의존성·라이선스
| 의존성 | 버전 | 라이선스 | 용도 |
|---|---|---|---|
| libx | 1 | MIT | 판정 보조 |

## 5. 남은 이슈 / 인터페이스 변경 요청
- 매니저 조치 필요: docs/README.md 목록 갱신

## 사용자 결정 제안
- 1번: A안/B안, 권고 A. 상호 의존: 1B+2A이면 포크를 토대로
MD
o=$(python3 $T/digest.py X-KF 2>&1); rc=$?
check "digest: 결과·충족이 아닌 줄·남은 이슈만, 충족 줄과 설명은 뺀다" bash -c 'test "$1" = 0 && grep -q "| 결과 | 부분 |" <<<"$0" && grep -q "판정 항목 나" <<<"$0" && grep -q "판정 항목 다" <<<"$0" && ! grep -q "판정 항목 가" <<<"$0" && ! grep -q "SECRET-BODY-LINE" <<<"$0" && ! grep -q "아주 긴 명령 줄" <<<"$0" && grep -q "매니저 조치 필요" <<<"$0" && grep -q "충족 1줄 · 설명 1줄 생략" <<<"$0"' "$o" "$rc"
check "digest: 판정 칸이 없는 표는 판정 표로 보지 않고 절 이름만 남긴다" bash -c 'grep -q "생략한 절: .*1. 구현 요약(2줄).*4. 의존성·라이선스" <<<"$0" && ! grep -q "libx" <<<"$0"' "$o"
o=$(python3 $T/digest.py X-KF --section '결정' 2>&1)
check "digest --section: 그 절만" bash -c 'grep -q "^## 사용자 결정 제안" <<<"$0" && grep -q "1B+2A" <<<"$0" && ! grep -q "남은 이슈" <<<"$0"' "$o"
o=$(python3 $T/digest.py X-KF --section '없는절' 2>&1); rc=$?
check "digest --section: 없는 절이면 있는 절 이름을 알려 준다(1)" bash -c 'test "$1" = 1 && grep -q "있는 절: .*사용자 결정 제안" <<<"$0"' "$o" "$rc"
: > "$W/kf-fwd.log"
o=$($KFO FAKE_KF_LOG="$W/kf-fwd.log" python3 $T/digest.py X-KF --forward --section '결정' --type question --subject 'X-KF 결정 제안' 2>&1); rc=$?
check "digest --forward: 절을 화면에 찍지 않고 마스터 Run에 question으로 보낸다" bash -c 'test "$1" = 0 && ! grep -q "1B+2A" <<<"$0" && grep -q "보냈다: run:run_master · question" <<<"$0" && grep -q "orchestration send --to run:run_master --type question --subject X-KF 결정 제안 --body-file " "$2"' "$o" "$rc" "$W/kf-fwd.log"
o=$(python3 $T/digest.py NOPE-1 2>&1); rc=$?
check "digest: 보고서가 없으면 찾아본 곳을 알린다(1)" bash -c 'test "$1" = 1 && grep -q "보고서를 찾지 못했다" <<<"$0"' "$o" "$rc"
rm -rf docs/06_evidence/X-KF
slug=$(python3 -c "import re,sys; print(re.sub(r'[^A-Za-z0-9]', '-', sys.argv[1]))" "$(pwd -P)")
mkdir -p "$W/kf-tr/projects/$slug"
python3 - "$W/kf-tr/projects/$slug/sess0001.jsonl" <<'PY'
import json, sys
def a(ctx, tid, cmd): return {"message": {"role": "assistant", "usage": {"input_tokens": 10, "cache_read_input_tokens": ctx, "cache_creation_input_tokens": 0},
                                          "content": [{"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd}}]}}
def r(tid, n): return {"message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": "x" * n}]}}
rows = [{"message": {"role": "user", "content": "명세 " + "y" * 3000}},
        a(60000, "t1", "cat orchestration/kit.yaml"), r("t1", 12000), r("t1", 12000),
        a(70000, "t2", "cd x && git show origin/int/common:docs/06_evidence/F-00a/report.md"), r("t2", 8000),
        a(90000, "t3", "python3 orchestration/tools/status.py --stall"), r("t3", 500)]
open(sys.argv[1], "w").write("\n".join(json.dumps(x) for x in rows) + "\n")
PY
o=$(KIT_TRANSCRIPT_DIRS="$W/kf-tr" KIT_CODEX_SESSIONS="$W/none" python3 $T/usage.py --growth 2>&1)
check "usage --growth: 매니저 세션의 첫 호출·지금 문맥과 명령별 크기(같은 결과가 두 번 적힌 것은 한 번)" bash -c 'grep -q "호출 3 · 첫 호출 60k → 지금 90k (+30k)" <<<"$0" && grep -q "| 셸: cat orchestration/kit.yaml | 1 | 12.0천 |" <<<"$0" && grep -q "| 셸: git show origin/int/common:docs/06_evidence/F-00a/report.m.* | 1 | 8.0천 |" <<<"$0" && grep -q "kitcfg.py --brief" <<<"$0"' "$o"
o=$(KIT_TRANSCRIPT_DIRS="$W/none2" KIT_CODEX_SESSIONS="$W/none" python3 $T/usage.py --growth 2>&1); rc=$?
check "usage --growth: 기록이 없으면 그렇게 알리고 끝난다(0)" bash -c 'test "$1" = 0 && grep -q "세션 기록 없음" <<<"$0"' "$o" "$rc"

# KF-09 · KF-15: 매니저 교체
sedi 's/^  work_run: "run_kf"/  work_run: ""/' orchestration/kit.yaml
o=$($KFO $KIT bootstrap --target "$G" --step manager --handover 2>&1); rc=$?
check "bootstrap manager --handover: 인수할 작업 Run이 없으면 멈춘다" bash -c 'test "$1" != 0 && grep -q "인수할 작업 Run이 없다" <<<"$0"' "$o" "$rc"
sedi 's/^  work_run: ""/  work_run: "run_kf"/; s/^  manager_dispatch: ""/  manager_dispatch: "ctx_01d01d01"/' orchestration/kit.yaml
o=$($KFO $KIT bootstrap --target "$G" --step manager --handover 2>&1); rc=$?
check "bootstrap manager --handover: 인계 메모가 없으면 멈추고 --memo·--force를 알려 준다" bash -c 'test "$1" != 0 && grep -q "인계 메모가 없다" <<<"$0" && grep -q -- "--memo" <<<"$0" && grep -q -- "--force" <<<"$0"' "$o" "$rc"
mkdir -p orchestration/state/handoff; echo "- 다음: F-01 계약 검토" > orchestration/state/handoff/manager-20261214.md
: > "$W/kf-ho.log"
o=$($KFO FAKE_KF_LOG="$W/kf-ho.log" $KIT bootstrap --target "$G" --step manager --handover 2>&1); rc=$?
L="$(cd "$(git rev-parse --git-common-dir)" && pwd)/orca-kit/MANAGER.launch.md"
check "bootstrap manager --handover: 날짜가 붙은 메모 이름도 받는다(manager*.md 가운데 최근 것)" bash -c 'test "$1" = 0 && grep -q "인계 메모: orchestration/state/handoff/manager-20261214.md" <<<"$0"' "$o" "$rc"
check "bootstrap manager --handover: 명세 앞에 인수 절차(Run 그대로·메모·기동 보고 question)가 붙는다" bash -c "head -1 '$L' | grep -q '^# 인수 기동' && grep -q 'run-use --id run_kf' '$L' && grep -q 'manager-20261214.md' '$L' && grep -q -- \"--type question --subject '매니저 기동(교체)'\" '$L' && grep -q '^## 1. 한 바퀴' '$L' && grep -q 'manager-start.md.는 읽지 않는다' '$L'"
check "bootstrap manager --handover: 새 매니저를 띄운 뒤에 앞 터미널을 닫고 dispatch를 바꿔 적는다" bash -c 'a=$(grep -n "worker-start" "$0" | head -1 | cut -d: -f1); b=$(grep -n "^terminal close --terminal term_old" "$0" | cut -d: -f1); test -n "$a" && test -n "$b" && test "$a" -lt "$b" && grep -q "manager_dispatch: \"ctx_aa11bb22\"" orchestration/kit.yaml' "$W/kf-ho.log"
echo "- 다른 이름" > "$W/kf-memo.md"
o=$($KFO $KIT bootstrap --target "$G" --step manager --handover --memo "$W/kf-memo.md" --dry-run 2>&1)
check "bootstrap manager --handover --memo: 준 경로를 쓴다" bash -c 'grep -q "인계 메모: .*kf-memo.md" <<<"$0"' "$o"
: > "$W/kf-ho.log"
o=$($KFO FAKE_KF_LOG="$W/kf-ho.log" $KIT bootstrap --target "$G" --step abandon 2>&1); rc=$?
check "bootstrap abandon: 교체 뒤에는 --work-run 없이(작업 Run 그대로)" bash -c 'test "$1" = 0 && grep -q "orca.work_run 그대로: run_kf" <<<"$0" && grep -q "worker-abandon --dispatch ctx_aa11bb22" "$2" && grep -q "work_run: \"run_kf\"" orchestration/kit.yaml' "$o" "$rc" "$W/kf-ho.log"
check "정지 점검의 매니저 문맥 알림이 잰 세션 ID와 인계 도구(handoff.py)·한 번에 하는 교체(--step swap)를 알려 준다" bash -c "python3 - <<'PY'
import sys; sys.path.insert(0, 'orchestration/tools')
import status
ln = status.root_context_lines({'root_context': {'last': 251000, 'calls': 9, 'total': 1, 'over': True, 'warn': 200000, 'session': 'abcd1234', 'exact': True}})
assert len(ln) == 1 and 'handoff.py' in ln[0] and '--step swap' in ln[0] and '세션 abcd1234' in ln[0] and 'dispatch ID로는' not in ln[0], ln
ln = status.root_context_lines({'root_context': {'last': 251000, 'calls': 9, 'total': 1, 'over': True, 'warn': 200000, 'session': 'aaaa1111', 'exact': False}})
assert 'dispatch ID로는 못 찾아' in ln[0], ln
PY"

# KF-02 · KF-03 · KF-07: 대시보드 기동
P=$(python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1])")
mkdir -p "$W/kf-other"; echo other > "$W/kf-other/index.html"
python3 -m http.server "$P" --bind 127.0.0.1 --directory "$W/kf-other" >/dev/null 2>&1 & op=$!
for i in 1 2 3 4 5 6 7 8 9 10; do python3 -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',$P))==0 else 1)" && break; sleep 0.3; done
sedi "/^dashboard:/,\$ s/^  port: 8765/  port: $P/" orchestration/kit.yaml
o=$(orchestration/tools/dashboard/serve.sh -p "$P" -i 0 2>&1); rc=$?
check "serve.sh: 포트를 다른 프로세스가 쓰고 있으면 빌드 전에 끝낸다(3)" bash -c 'test "$1" = 3 && grep -q "다른 프로세스가 쓰고 있다" <<<"$0"' "$o" "$rc"
DB="env KIT_DASH_WAIT=40 KIT_SYSTEMCTL=$W/fake-systemctl KIT_LOGINCTL=$W/fake-loginctl KIT_TAILSCALE=$W/fake-tailscale XDG_CONFIG_HOME=$W/kf-xdg KIT_DASH_TAILNET_WAIT=0"
cat > "$W/fake-systemctl" <<SH
#!/bin/sh
echo "\$*" >> "$W/kf-sys.log"
case "\$*" in
  *is-active*) if [ -f "$W/kf-unit-on" ]; then echo active; else echo inactive; exit 3; fi ;;
  *restart*) : > "$W/kf-unit-on"; cd "$G" && setsid nohup orchestration/tools/dashboard/serve.sh -i 0 > "$W/kf-unit.log" 2>&1 & ;;
  *disable*) rm -f "$W/kf-unit-on" ;;
esac
exit 0
SH
cat > "$W/fake-loginctl" <<SH
#!/bin/sh
echo "\$*" >> "$W/kf-login.log"
case "\$1" in show-user) echo "Linger=no" ;; esac
exit 0
SH
cat > "$W/fake-tailscale.py" <<'PY'
import json, os, sys
a = sys.argv[1:]; st = os.environ["FAKE_TS_STATE"]
d = json.load(open(st))
open(st + ".log", "a").write(" ".join(a) + "\n")
if a[:3] == ["serve", "status", "--json"]:
    print(json.dumps(d)); sys.exit(0)
port = next((x.split("=", 1)[1] for x in a if x.startswith("--https=")), "")
if a[0] == "serve" and "off" in a:
    d["TCP"].pop(port, None); d["Web"].pop("localhost:" + port, None)
elif a[0] == "serve" and "--bg" in a:
    d["TCP"][port] = {"HTTPS": True}; d["Web"]["localhost:" + port] = {"Handlers": {"/": {"Proxy": a[-1]}}}
json.dump(d, open(st, "w"))
PY
printf '#!/bin/sh\nFAKE_TS_STATE="%s" exec python3 "%s" "$@"\n' "$W/kf-ts.json" "$W/fake-tailscale.py" > "$W/fake-tailscale"
chmod +x "$W/fake-systemctl" "$W/fake-loginctl" "$W/fake-tailscale"
echo '{"TCP": {"443": {"HTTPS": true}, "8443": {"HTTPS": true}, "8444": {"HTTPS": true}}, "Web": {"localhost:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3001"}}}}, "AllowFunnel": {"localhost:8443": true}}' > "$W/kf-ts.json"
rm -f "$W/kf-unit-on" "$W/kf-sys.log" "$W/kf-login.log"
o=$($DB $KIT bootstrap --target "$G" --step dashboard 2>&1); rc=$?
NP=$(python3 orchestration/tools/kitcfg.py dashboard.port)
PF="$(cd "$(git rev-parse --git-common-dir)" && pwd)/orca-kit/dashboard.pid"
check "bootstrap dashboard: 포트가 남의 것이면 빈 포트로 옮기고 kit.yaml을 고친 뒤 응답을 확인한다" bash -c 'test "$1" = 0 && test "$2" != "$3" && grep -q "포트 $3은 다른 프로세스가 쓰고 있다" <<<"$0" && grep -q "대시보드: http://127.0.0.1:$2/ .*응답 확인" <<<"$0" && test -s "$4"' "$o" "$rc" "$NP" "$P" "$PF"
o=$($DB $KIT bootstrap --target "$G" --step dashboard 2>&1)
check "bootstrap dashboard: 이미 떠 있으면 다시 띄우지 않는다" bash -c 'grep -q "이미 떠 있다: http://127.0.0.1:" <<<"$0" && ! grep -q "setsid nohup" <<<"$0"' "$o"
o=$($DB $KIT bootstrap --target "$G" --step dashboard --tailnet 2>&1); rc=$?
check "bootstrap dashboard --tailnet: 쓰는 포트·Funnel 포트를 피해 빈 HTTPS 포트에 올리고 내리는 명령을 알려 준다" bash -c 'test "$1" = 0 && grep -q "serve --bg --https=8445 http://127.0.0.1:$2" "$3" && grep -q "tailnet 주소: https://localhost:8445/" <<<"$0" && grep -q "내리기: tailscale serve --https=8445 off" <<<"$0"' "$o" "$rc" "$NP" "$W/kf-ts.json.log"
check "bootstrap dashboard --tailnet: 주소·포트는 git 밖에만 남는다" bash -c 'grep -q "\"tailnet_port\": \"8445\"" "$(cd "$(git rev-parse --git-common-dir)" && pwd)/orca-kit/dashboard.json" && ! git grep -q "8445" -- orchestration && ! grep -rq "8445" orchestration/kit.yaml'
o=$($DB $KIT bootstrap --target "$G" --step dashboard --tailnet 2>&1)
check "bootstrap dashboard --tailnet: 이미 올라가 있으면 다시 올리지 않는다" bash -c 'grep -q "tailnet 공개: 이미 있다 (HTTPS 8445" <<<"$0" && test "$(grep -c -- "--bg" "$1")" = 1' "$o" "$W/kf-ts.json.log"
python3 - "$W/kf-ts.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["AllowFunnel"]["localhost:8445"] = True; json.dump(d, open(sys.argv[1], "w"))
PY
o=$($DB $KIT bootstrap --target "$G" --step dashboard --tailnet 2>&1); rc=$?
check "bootstrap dashboard --tailnet: Funnel(인터넷 공개)로 열려 있으면 오류로 끝낸다" bash -c 'test "$1" = 1 && grep -q "Funnel(인터넷 공개)" <<<"$0"' "$o" "$rc"
python3 - "$W/kf-ts.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1])); d["AllowFunnel"].pop("localhost:8445"); json.dump(d, open(sys.argv[1], "w"))
PY
sp=$(cat "$PF")
o=$($DB $KIT bootstrap --target "$G" --step dashboard --stop --tailnet 2>&1)
check "bootstrap dashboard --stop --tailnet: PID 파일의 서버와 공개를 내린다" bash -c 'grep -q "serve --https=8445 off" "$1" && ! kill -0 "$2" 2>/dev/null && ! test -f "$3" && grep -q "이전 서버를 내린다: pid $2" <<<"$0"' "$o" "$W/kf-ts.json.log" "$sp" "$PF"
o=$($DB $KIT bootstrap --target "$G" --step dashboard --persist 2>&1); rc=$?
U="$W/kf-xdg/systemd/user/$(python3 orchestration/tools/kitcfg.py project.slug)-dashboard.service"
check "bootstrap dashboard --persist: 유닛을 깔고 켠 뒤 응답을 확인한다(linger가 꺼져 있으면 켠다)" bash -c 'test "$1" = 0 && grep -q "ExecStart=$2/orchestration/tools/dashboard/serve.sh" "$3" && ! grep -q "@REPO@\|@ORCA@" "$3" && grep -q -- "--user daemon-reload" "$4" && grep -q -- "--user enable " "$4" && grep -q "^enable-linger" "$5" && grep -q "linger: 켰다" <<<"$0" && grep -q "(systemd user .*-dashboard.service).*응답 확인" <<<"$0"' "$o" "$rc" "$G" "$U" "$W/kf-sys.log" "$W/kf-login.log"
o=$($DB $KIT bootstrap --target "$G" --step dashboard --force 2>&1); rc=$?
check "bootstrap dashboard --force: systemd 유닛이 관리하는 서버는 PID로 끄지 않는다" bash -c 'test "$1" = 1 && grep -q "systemd 유닛 .* 떠 있다" <<<"$0" && kill -0 "$(cat "$2")"' "$o" "$rc" "$PF"
o=$($DB $KIT bootstrap --target "$G" --step dashboard --stop 2>&1)
check "bootstrap dashboard --stop: 유닛을 끄고 서버를 내린다" bash -c 'grep -q -- "--user disable --now" "$0" && ! test -f "$1"' "$W/kf-sys.log" "$PF"
chmod -x orchestration/tools/dashboard/serve.sh
o=$(env KIT_DASH_WAIT=2 KIT_SYSTEMCTL=$W/fake-systemctl $KIT bootstrap --target "$G" --step dashboard 2>&1); rc=$?
check "bootstrap dashboard: 뜨지 않으면 주소를 내지 않고 오류로 끝낸다(1)" bash -c 'test "$1" = 1 && grep -q "오류: 대시보드가 답하지 않는다" <<<"$0" && ! grep -q "^  대시보드: http" <<<"$0"' "$o" "$rc"
chmod +x orchestration/tools/dashboard/serve.sh
kill "$op" 2>/dev/null; wait "$op" 2>/dev/null

# KF-06: 호스트 역할 · Orca 밖(ssh 전용) 호스트 · probe
printf 'hosts:\n  ws: {tools: [docker, unity], gpu: "RX 7900", max_agents: 6}\n  gpu-box: {ssh: "box.internal", ssh_user: "trainer", roles: [train], gpu: "RTX 4090", tools: [docker]}\n' > "$W/hosts-kf.yaml"
HK="env ORCA_CLI_COMMAND=$W/fake-orca-hosts KIT_HOSTS_CONFIG=$W/hosts-kf.yaml KIT_SSH=$W/fake-ssh python3 $K/tools/hosts.py"
o=$($HK list --refresh 2>&1)
check "hosts list: 설정에만 있는 호스트는 ssh 전용으로 보이고 역할을 적는다" bash -c 'grep -q "● gpu-box .*ssh 전용(Orca 밖" <<<"$0" && grep -q "역할      train" <<<"$0"' "$o"
check "hosts: 캐시에 접속 계정·ssh 대상이 없다" bash -c '! grep -q "trainer\|box.internal" "$XDG_CACHE_HOME/orca-kit/hosts.json"'
o=$($HK place --needs role=train,gpu 2>&1); rc=$?
check "place --needs role=train: 그 역할로 적은 호스트만 고른다(ssh 전용이라고 알린다)" bash -c 'test "$1" = 0 && grep -q "판정: 실행할 곳 → gpu-box  (ssh 전용" <<<"$0"' "$o" "$rc"
o=$($HK place --project shared --needs role=train 2>&1); rc=$?
check "place --project: ssh 전용 호스트에는 프로젝트를 두지 않는다" bash -c 'test "$1" = 1 && grep -q "제외: gpu-box — Orca 밖(ssh 전용): 프로젝트를 둘 수 없다" <<<"$0"' "$o" "$rc"
cat > "$W/fake-ssh" <<SH
#!/bin/sh
echo "\$*" >> "$W/kf-ssh.log"
case "\$*" in *bad@*|*" nobox sh"*) echo "Permission denied (tailnet policy)" >&2; exit 255 ;; esac
cat >/dev/null
printf 'host=box\nuser=u\nos=Linux\ncores=32\nmem_kb=134217728\ndisk_kb=524288000\ngpu=RTX 4090, 24564, 1024\ntool=docker\ntool=python3\npython=Python 3.12.3\ndocker_runtimes=io.containerd.runc.v2 nvidia runc \n'
SH
chmod +x "$W/fake-ssh"; : > "$W/kf-ssh.log"
o=$($HK probe gpu-box 2>&1); rc=$?
check "hosts probe: 설정의 ssh 대상·계정으로 들어가 GPU·Docker GPU 런타임·Python을 한 번에 본다" bash -c 'test "$1" = 0 && grep -q "BatchMode=yes .* trainer@box.internal sh -s" "$2" && grep -q "접속 trainer: 접속됨" <<<"$0" && grep -q "GPU RTX 4090 24.0GB(사용 1.0) · Docker GPU 런타임 있음 · Python 3.12.3" <<<"$0" && grep -q "32코어 · 메모리 128.0GB" <<<"$0"' "$o" "$rc" "$W/kf-ssh.log"
check "hosts probe: 옮겨 적을 꼴에 접속 계정이 없다" bash -c '! grep "옮겨 적을 꼴" -A1 <<<"$0" | grep -q "trainer"' "$o"
o=$($HK probe other-box --user bad,good 2>&1); rc=$?
check "hosts probe --user: 계정 후보를 차례로 써 보고 막힌 계정은 이유를 보여 준다" bash -c 'test "$1" = 0 && grep -q "접속 bad: Permission denied (tailnet policy)" <<<"$0" && grep -q "접속 good: 접속됨" <<<"$0"' "$o" "$rc"
o=$($HK probe nobox --user bad 2>&1 </dev/null); rc=$?
check "hosts probe: 어느 계정으로도 못 들어가면 계정을 어디에 적는지 알려 준다(1)" bash -c 'test "$1" = 1 && grep -q "ssh_user를 적는다" <<<"$0"' "$o" "$rc"
echo "[kf2] v0.26 현장 피드백(매니저 수명·정지 점검 오탐·보완/검토 기계 결함)"
G="$W/kf2"; rm -rf "${G:?}" "$W/kf2.git" "$W/kf2-tr"; mkdir -p "$G"
git -C "$G" init -q -b main; git -C "$G" commit -q --allow-empty -m root
$KIT init --target "$G" --answers "$K/examples/demo-project/answers.yaml" --git-remote origin --protected main >/dev/null 2>&1
cd "$G" && git add -A && git commit -qm "[L0] init"
git init -q --bare "$W/kf2.git"; git remote add origin "$W/kf2.git"; git push -q origin main
T=orchestration/tools
check "init: handoff.py·kitfeedback.py 설치 · kit.yaml에 gate_push·l1_launch·tick·auto_gate 기본값" bash -c 'test -x orchestration/tools/handoff.py && test -x orchestration/tools/kitfeedback.py && grep -q "^  gate_push: ask" orchestration/kit.yaml && grep -q "^  l1_launch: gate" orchestration/kit.yaml && grep -q "^  auto_gate: true" orchestration/kit.yaml && grep -q "^    max_running: 6" orchestration/kit.yaml'
# KF-32: 보호 브랜치 push 정책
check "MANAGER.md(gate_push: ask): push 승인을 기다리며 다음 웨이브를 세워 두지 않게 한다" bash -c "grep -q '승인을 기다리는 동안 다음 웨이브를 세워 두지 않는다' orchestration/sessions/MANAGER.md && grep -q 'push 승인을 기다리는 것은 관문의 일부가 아니다' orchestration/sessions/procedures/merge-gate.md"
rm -rf "$W/kf2-auto"; mkdir -p "$W/kf2-auto"; git -C "$W/kf2-auto" init -q -b main
$KIT init --target "$W/kf2-auto" --answers "$K/examples/demo-project/answers.yaml" --git-remote origin --protected main --gate-push auto >/dev/null 2>&1
check "init --gate-push auto: kit.yaml에 적히고 매니저 문서가 '미리 승인'으로 바뀐다(승인 대기 문구는 없다)" bash -c 'grep -q "^  gate_push: auto" "$0/orchestration/kit.yaml" && grep -q "미리 승인돼 있다" "$0/orchestration/sessions/MANAGER.md" && ! grep -q "승인 뒤에만 한다" "$0/orchestration/sessions/MANAGER.md"' "$W/kf2-auto"
check "MASTER.md: 한 번에 하는 교체(swap) · 자리 비우기 전 사전 승인 · 매니저 문맥은 매니저 세션을 잰 값" bash -c "grep -q -- '--step swap' orchestration/sessions/MASTER.md && grep -q '^### 2.4 자리를 비우기 전에' orchestration/sessions/MASTER.md && grep -q 'usage.py --roles' orchestration/sessions/MASTER.md"
check "MANAGER.md: 깨어나면 advance.py --tick 한 번 · handoff.py 한 번으로 인계 · L1은 모듈 게이트 때" bash -c "grep -q 'advance.py --tick' orchestration/sessions/MANAGER.md && grep -q 'handoff.py --note' orchestration/sessions/MANAGER.md && grep -q '통합 세션은 미리 띄워 두지 않는다' orchestration/sessions/procedures/manager-start.md && grep -q 'kitfeedback.py add' orchestration/sessions/procedures/manager-ops.md"

# KF-19 · KF-26: 매니저 세션을 마스터와 가려서 잰다
rslug=$(python3 -c "import re,sys; print(re.sub(r'[^A-Za-z0-9]', '-', sys.argv[1]))" "$(pwd -P)")
TR="$W/kf2-tr"; mkdir -p "$TR/projects/$rslug"
kf2_sess() {   # kf2_sess <파일 이름> <첫 사용자 글> <문맥 토큰> [도구 결과 글]
python3 - "$TR/projects/$rslug/$1.jsonl" "$2" "$3" "${4:-}" <<'PY'
import json, sys, time
p, first, ctx, tool = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
ts = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
rows = [{"type": "user", "timestamp": ts, "message": {"role": "user", "content": first}},
        {"type": "assistant", "timestamp": ts, "message": {"id": "m1", "role": "assistant", "usage": {"input_tokens": 5, "cache_read_input_tokens": 60000, "cache_creation_input_tokens": 0}, "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "cat orchestration/sessions/MANAGER.md"}}]}}]
if tool:
    rows.append({"type": "user", "timestamp": ts, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": tool}]}})
rows.append({"type": "assistant", "timestamp": ts, "message": {"id": "m2", "role": "assistant", "usage": {"input_tokens": 5, "cache_read_input_tokens": ctx, "cache_creation_input_tokens": 0}, "content": []}})
open(p, "w").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
PY
}
MSPEC='Please carry out this task. You are working inside Orca. You are a dispatched worker. Dispatch: DID
# 작업관리 세션(매니저) 운영 명세 — 할 일 관리 웹앱'
kf2_sess aaaa0000-old "${MSPEC/DID/ctx_0ld0ld0ld}" 265000
kf2_sess bbbb1111-cur "${MSPEC/DID/ctx_cur00001}" 90000
sleep 1
kf2_sess cccc2222-master '/orca-orchestration-kit 새 프로젝트를 시작한다. 매니저 문서를 읽고 상황을 정리해 줘. 필요한 것을 차례로 묻는다.' 250000 '# 작업관리 세션(매니저) 운영 명세 — 할 일 관리 웹앱 (마스터가 읽은 것)'
sedi 's/^  manager_dispatch: ""/  manager_dispatch: "ctx_cur00001"/' orchestration/kit.yaml
KU="env KIT_TRANSCRIPT_DIRS=$TR KIT_CODEX_SESSIONS=$W/none"
check "usage.root_session: 가장 최근 세션(마스터)이 아니라 dispatch ID가 맞는 매니저 세션을 고른다(옛 매니저·MANAGER.md를 읽은 마스터와 가린다)" $KU python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import usage, kitlib
from pathlib import Path
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
m = usage.root_session(repo, cfg, "manager")
assert Path(m["file"]).stem == "bbbb1111-cur" and m["current"], m
ma = usage.root_session(repo, cfg, "master")
assert Path(ma["file"]).stem == "cccc2222-master", ma
roles = {Path(r["file"]).stem[:4]: (r["role"], r["current"]) for r in usage.root_sessions(repo, cfg)}
assert roles == {"aaaa": ("manager", False), "bbbb": ("manager", True), "cccc": ("master", False)}, roles
cfg["orca"]["manager_dispatch"] = "ctx_unknown"
m2 = usage.root_session(repo, cfg, "manager")
assert Path(m2["file"]).stem in ("aaaa0000-old", "bbbb1111-cur") and not m2["current"], m2
PY
cat > "$W/fake-orca-kf2.py" <<'PY'
import json, os, sys, time
a = sys.argv[1:]
open(os.environ.get("FAKE2_LOG", os.devnull), "a").write(" ".join(a) + "\n")
cmd = " ".join(a[:2])
def out(r): print(json.dumps({"ok": True, "result": r})); sys.exit(0)
def load(env, default):
    p = os.environ.get(env)
    try:
        return json.load(open(p)) if p else default
    except (OSError, ValueError):
        return default
def arg(name):
    return a[a.index(name) + 1] if name in a else ""
if cmd == "orchestration inbox":
    box = load("FAKE2_INBOX", {})
    run = next((x[4:] for x in a if x.startswith("run:")), "")
    msgs = box.get(run, [])
    for m in msgs:
        if m.get("created_at") == "NOW":
            m["created_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out({"messages": msgs, "count": len(msgs)})
if cmd == "orchestration worker-list":
    out({"workers": load("FAKE2_WORKERS", [])})
if cmd == "orchestration task-list":
    out({"tasks": load("FAKE2_TASKS", [])})
if cmd == "orchestration task-create":
    out({"task": {"id": "task_" + "".join(c for c in arg("--task-title") if c.isalnum())}})
if cmd == "orchestration worker-start":
    n = sum(1 for ln in open(os.environ.get("FAKE2_LOG", os.devnull)) if ln.startswith("orchestration worker-start"))
    out({"dispatchId": "ctx_ab%05d" % n, "taskId": arg("--task") or "task_mgr"})
if cmd in ("orchestration worker-abandon", "orchestration worker-release", "terminal close", "orchestration send", "orchestration reply", "repo add"):
    out({"id": "msg_out0001"})
if cmd == "worktree list":
    out({"worktrees": []})
if cmd == "repo list":
    out({"repos": []})
print(json.dumps({"ok": False, "error": {"message": "fake: " + cmd}})); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$W/fake-orca-kf2.py" > "$W/fake-orca-kf2"; chmod +x "$W/fake-orca-kf2"
sedi 's/^  work_run: ""/  work_run: "run_w2"/; s/^  master_run: ""/  master_run: "run_m2"/' orchestration/kit.yaml
K2="env ORCA_CLI_COMMAND=$W/fake-orca-kf2 KIT_NO_CLI_UPDATE=1 KIT_NO_SWEEP=1 KIT_NO_FETCH=1 KIT_TRANSCRIPT_DIRS=$TR KIT_CODEX_SESSIONS=$W/none"
o=$($K2 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: 마스터 문맥이 250k여도 매니저(90k)는 알리지 않는다(전에는 마스터를 매니저로 쟀다)" bash -c '! grep -q "매니저 문맥 큼" <<<"$0"' "$o"
kf2_sess bbbb1111-cur "${MSPEC/DID/ctx_cur00001}" 231000; sleep 1; kf2_sess cccc2222-master '/orca-orchestration-kit 새 프로젝트를 시작한다. 매니저 문서를 읽고 상황을 정리해 줘. 필요한 것을 차례로 묻는다.' 120000
o=$($K2 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: 매니저가 기준을 넘으면 마스터가 더 최근에 움직였어도 알리고, 잰 세션 ID를 찍는다" bash -c 'grep -q "매니저 문맥 큼(세션 bbbb1111): 지금 231k" <<<"$0" && grep -q "handoff.py" <<<"$0"' "$o"
o=$($K2 python3 $T/usage.py --growth 2>&1); o2=$($K2 python3 $T/usage.py --growth --role master 2>&1); o3=$($K2 python3 $T/usage.py --growth --session aaaa 2>&1); o4=$($K2 python3 $T/usage.py --roles 2>&1)
check "usage --growth: 기본은 매니저 세션 · --role master · --session <ID> · --roles 표" bash -c 'grep -q "^세션 bbbb1111 (매니저)" <<<"$0" && grep -q "^세션 cccc2222 (마스터)" <<<"$1" && grep -q "^세션 aaaa0000" <<<"$2" && grep -q "bbbb1111 | 매니저 (지금)" <<<"$3" && grep -q "cccc2222 | 마스터" <<<"$3"' "$o" "$o2" "$o3" "$o4"

# KF-23 · KF-30: 계열 파싱 · dry-run 판정 · 결정 뒤에는 '범위 결정 필요'를 내린다
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-SC
  title: 범위 결정 시험
  layer: L2
  module: api
  branch: req/X-SC
  base: int/api
  deps: []
  write_scope: [api/sc.py]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: review
- id: X-T1
  title: 한 바퀴 투입 시험
  layer: L2
  module: api
  branch: req/X-T1
  base: int/api
  deps: []
  write_scope: [api/t1.py]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: todo
YAML
git branch int/api main; git branch int/common main; git push -q origin int/api int/common
check "advance.parse: 계열 이름 안의 가운뎃점은 자르지 않고 쉼표로만 나눈다 · next_suffix는 멈춘 투입을 회차로 세지 않는다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import advance, status
from pathlib import Path
p = advance.parse({"body": "판정: 차단 · H 2 · M 1 · 계열: 버전·시각 형식 검사, 배열 직렬화\n본문", "payload": "{}"})
assert p["categories"] == ["버전·시각 형식 검사", "배열 직렬화"] and p["h"] == 2 and p["m"] == 1, p
p = advance.parse({"body": "판정: 차단 · 계열: 정답 격리 · H 1 · M 0", "payload": "{}"})
assert p["categories"] == ["정답 격리"] and p["h"] == 1, p
assert status.split_cats("배열 직렬화, 정답 격리 검사/버전") == {"배열 직렬화", "정답 격리 검사", "버전"}
rows = [{"kit_id": "A", "mode": "review", "did": "d1"}, {"kit_id": "A", "mode": "review", "did": "d2"}, {"kit_id": "A", "mode": "review", "did": "d3"}]
assert advance.next_suffix(rows, "A", "review", Path("."), "review") == "r4"
assert advance.next_suffix(rows, "A", "review", Path("."), "review", dead={"d2"}) == "r3"
PY
check "scope_flags: 같은 계열 2회면 알리고, 그 뒤 보완이 나가면 내리고(결정 반영됨), 그 보완의 검토가 또 막으면 다시 알린다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import store, kitlib, status
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo); _, tasks = kitlib.all_tasks(repo, cfg)
D = lambda title, did, ts: store.add_dispatch(repo, title=title, otid="task_x", did=did, name=did, ts=ts, agent="claude", model="m", effort="")
D("X-SC", "ctx_sc_new", "2026-12-14 01:00:00"); D("X-SC-RV", "ctx_sc_rv1", "2026-12-14 01:10:00")
store.add_feedback(repo, "2026-12-14 01:20:00", "X-SC", 0.3, "차단", "배열 직렬화,정답 격리 검사,버전", did="ctx_sc_rv1")
D("X-SC retry-r1", "ctx_sc_r1", "2026-12-14 01:21:00"); D("X-SC-RV-r2", "ctx_sc_rv2", "2026-12-14 01:30:00")
assert status.scope_flags(repo, cfg, tasks) == []
pend = [{"ts": "2026-12-14 01:40:00", "kit_id": "X-SC", "score": 0.3, "note": "", "category": "배열 직렬화,정답 격리 검사", "did": "ctx_sc_rv2"}]
f = status.scope_flags(repo, cfg, tasks, extra=pend)      # dry-run: 이 판정을 적었다고 치고 본다
assert f == [("X-SC", "범위 결정 필요", 2, "배열 직렬화")], f
store.add_feedback(repo, "2026-12-14 01:40:00", "X-SC", 0.3, "차단", "배열 직렬화,정답 격리 검사", did="ctx_sc_rv2")
assert status.scope_flags(repo, cfg, tasks) == [("X-SC", "범위 결정 필요", 2, "배열 직렬화")]
D("X-SC retry-r2", "ctx_sc_r2", "2026-12-14 01:50:00")     # 결정이 나 보류를 풀고 보완을 냈다
res = []
assert status.scope_flags(repo, cfg, tasks, resolved=res) == [] and res == [("X-SC", "배열 직렬화", "ctx_sc_r2")], res
D("X-SC-RV-r3", "ctx_sc_rv3", "2026-12-14 02:00:00")
store.add_feedback(repo, "2026-12-14 02:10:00", "X-SC", 0.3, "차단", "배열 직렬화", did="ctx_sc_rv3")
assert status.scope_flags(repo, cfg, tasks) == [("X-SC", "범위 결정 필요", 3, "배열 직렬화")]
PY
D2() { python3 - "$@" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import store, kitlib
store.add_dispatch(kitlib.repo_root(), title=sys.argv[1], otid="task_x", did=sys.argv[2], name=sys.argv[2], ts=sys.argv[3], agent="claude", model="m", effort="")
PY
}
D2 "X-SC retry-r3" ctx_sc_r3 "$(ago 600)"; D2 "X-SC-RV-r4" ctx_sc_rv4 "$(ago 300)"
o=$($K2 python3 $T/status.py --no-read 2>&1)
check "현황: 보완이 나간 뒤에는 정지 점검에서 내리고 '결정 반영됨'으로 남긴다" bash -c 'grep -q "결정 반영됨 X-SC: .배열 직렬화. 차단 뒤 보완 투입(ctx_sc_r3)" <<<"$0" && ! grep -q "범위 결정 필요 X-SC" <<<"$0"' "$o"
cat > "$W/kf2-inbox.json" <<'JSON'
{"run_w2": [{"id": "msg_sc4", "type": "worker_done", "subject": "X-SC-RV-r4", "body": "판정: 차단 · H 1 · M 0 · 계열: 배열 직렬화", "read": 0, "handled": false, "created_at": "NOW", "payload": "{\"dispatchId\": \"ctx_sc_rv4\", \"outcome\": \"succeeded\"}"}]}
JSON
python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import store, kitlib
store.add_feedback(kitlib.repo_root(), "2026-12-14 02:10:01", "X-SC", 0.7, "minor로 한 번 끊는다", "")
store.add_feedback(kitlib.repo_root(), "2026-12-14 02:10:02", "X-SC", 0.3, "차단", "배열 직렬화", did="ctx_sc_rv3")
PY
o=$($K2 FAKE2_INBOX="$W/kf2-inbox.json" python3 $T/advance.py --dry-run 2>&1)
check "advance --dry-run: 같은 계열 2회째 차단이면 보완 투입이 아니라 범위 결정으로 보인다(전에는 dry-run이 보완 투입을 냈다)" bash -c 'grep -q "^\[판단\] X-SC: 범위 결정 필요: 계열 배열 직렬화 2회 연속" <<<"$0" && ! grep -q "보완 투입 --suffix" <<<"$0"' "$o"

# KF-33: L1은 모듈 게이트 때 뜬다 · 대기 중인 상시 통합 세션은 구독 동시 상한에 세지 않는다
check "open_deps: gate(기본)는 L2 선행을 기다리고 req 없는 L1은 투입 가능이 아니다 · standing은 예전대로 · 대기 통합 세션은 상한에서 뺀다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import kitlib, routing
tasks = {"G-0": {"id": "G-0", "layer": "L0", "status": "merged"}, "R-1": {"id": "R-1", "layer": "L2", "status": "running"},
         "I-A": {"id": "I-A", "layer": "L1", "status": "todo", "deps": ["G-0", "R-1"]}, "I-B": {"id": "I-B", "layer": "L1", "status": "todo", "deps": ["G-0"]}}
gate, standing = {"flow": {"l1_launch": "gate"}}, {"flow": {"l1_launch": "standing"}}
assert kitlib.open_deps(tasks["I-A"], tasks, gate) == ["R-1"] and kitlib.open_deps(tasks["I-A"], tasks, {}) == ["R-1"]
assert kitlib.open_deps(tasks["I-B"], tasks, gate) == [kitlib.NO_REQ_DEP] and not kitlib.is_ready(tasks["I-B"], tasks, gate)
assert kitlib.open_deps(tasks["I-A"], tasks, standing) == [] and kitlib.is_ready(tasks["I-B"], tasks, standing)
tasks["R-1"]["status"] = "merged"
assert kitlib.is_ready(tasks["I-A"], tasks, gate)
tasks["R-1"]["status"] = "running"
rows = [{"did": "d1", "agent": "claude", "kit_id": "I-A", "mode": "new"}, {"did": "d2", "agent": "claude", "kit_id": "R-1", "mode": "new"}]
assert routing.running_by_agent(rows, tasks, {"d1", "d2"}) == {"claude": 1}
tasks["R-1"]["status"] = "merged"
assert routing.running_by_agent(rows, tasks, {"d1", "d2"}) == {"claude": 2}
PY
check "integration-spec: 기본 운영에서는 지시를 기다리지 않고 모듈 게이트를 하고 끝낸다" bash -c "grep -q '매니저의 지시를 기다리지 않는다' orchestration/templates/integration-spec.md"

# KF-34: 쿨다운은 이유와 줄어든 슬롯을 같이 알린다
check "cooldown_lines: 투입 가능한 작업이 기다릴 때만, 이유·슬롯 수·푸는 법" python3 - <<'PY'
import sys, time; sys.path.insert(0, "orchestration/tools")
import status
md = {"caps": {"claude": 4, "grok": 2}, "cooldowns": {"grok": {"until": time.time() + 86340, "reason": "Orca에서 꺼진 에이전트(Orca 설정에서 켠 뒤 models.py cooldown --clear)"}}}
ln = status.cooldown_lines({"models": md, "ready": ["A", "B"]})
assert len(ln) == 1 and "grok 1438분(슬롯 2 · Orca에서 꺼진 에이전트" in ln[0].replace("1439", "1438") and "동시 상한이 2 줄어 있다" in ln[0] and "cooldown --clear" in ln[0], ln
assert status.cooldown_lines({"models": md, "ready": []}) == [] and status.cooldown_lines({"models": {"cooldowns": {}}, "ready": ["A"]}) == []
assert "이유 기록 없음" in status.cooldown_note("grok", {"until": time.time() + 60}, {})
PY

# KF-21: 보완의 기준 브랜치가 원격보다 뒤처졌으면 당긴다
git branch req/X-SC int/api
git worktree add -q "$W/kf2-wk" -b wk-sc req/X-SC; (cd "$W/kf2-wk" && mkdir -p api && echo impl > api/sc.py && git add -A && git commit -qm "[X-SC] 구현" && git push -q origin HEAD:req/X-SC)
git worktree remove --force "$W/kf2-wk"; git fetch -q origin
check "launch.catch_up_base: 워커가 원격에만 올려 뒤처진 로컬 작업 브랜치를 당긴다 · 갈라졌으면 멈춘다" python3 - <<'PY'
import subprocess, sys; sys.path.insert(0, "orchestration/tools")
import launch, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
g = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()
assert g("rev-parse", "req/X-SC") != g("rev-parse", "origin/req/X-SC")
ok, note = launch.catch_up_base(repo, cfg, "req/X-SC", True)
assert ok and "1커밋 뒤처졌다" in note and g("rev-parse", "req/X-SC") != g("rev-parse", "origin/req/X-SC"), note   # dry-run은 옮기지 않는다
ok, note = launch.catch_up_base(repo, cfg, "req/X-SC", False)
assert ok and "당겼다" in note and g("rev-parse", "req/X-SC") == g("rev-parse", "origin/req/X-SC"), note
assert launch.catch_up_base(repo, cfg, "req/X-SC", False) == (True, "")
subprocess.run(["git", "branch", "-f", "req/X-DV", "int/api"]); subprocess.run(["git", "update-ref", "refs/remotes/origin/req/X-DV", g("rev-parse", "origin/req/X-SC")])
c = g("commit-tree", g("rev-parse", "int/api^{tree}"), "-p", g("rev-parse", "int/api"), "-m", "local only")
subprocess.run(["git", "update-ref", "refs/heads/req/X-DV", c])
ok, note = launch.catch_up_base(repo, cfg, "req/X-DV", False)
assert not ok and "갈라졌다" in note, note
PY

# KF-25: push하지 않은 로컬 메인에 들어 있는 것도 '들어 있음'
git commit -q --allow-empty -m "[L0] 로컬에만 있는 메인 커밋"
check "worktree_sweep: 원격 메인에는 없고 로컬 메인에만 들어 있는 커밋도 들어 있음으로 본다" python3 - <<'PY'
import subprocess, sys; sys.path.insert(0, "orchestration/tools")
import worktree_sweep as ws, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
head = subprocess.run(["git", "rev-parse", "main"], capture_output=True, text=True).stdout.strip()
refs = ws.refs_of(repo, cfg, "main")
assert refs == ["refs/remotes/origin/main", "refs/heads/main"], refs
assert ws.merged_into(repo, head, "refs/remotes/origin/main")[1] != "ancestor"
assert ws.merged_any(repo, head, refs) == (True, "ancestor")
assert ws.refs_of(repo, cfg, "int/api") == ["refs/remotes/origin/int/api"]      # 같은 커밋이면 하나만
PY
git worktree add -q "$W/kf2-cw" -b req/X-CW main
o=$($K2 $T/cleanup_worker.sh --dry-run kf2-cw req/X-CW main 2>&1); rc=$?
check "cleanup_worker: HEAD가 원격 메인에는 없어도 로컬 메인에 들어 있으면 정리 조건 충족" bash -c 'test "$1" = 0 && grep -q "조건 충족: kf2-cw" <<<"$0"' "$o" "$rc"
git worktree remove --force "$W/kf2-cw"; git branch -q -D req/X-CW

# KF-22 · KF-24 · KF-29 · KF-31: 검토 명세
echo "- 매니저가 정한 것: 재현은 입력 파일 셋으로만" > orchestration/specs/X-SC.review.extra.md
python3 $T/render_spec.py --review X-SC >/dev/null; python3 $T/render_spec.py --review --suffix r2 X-SC >/dev/null
cp orchestration/specs/X-SC.review.md "$W/kf2-rv1.md"; git commit -q --allow-empty -m "[L0] 메인이 움직였다"; python3 $T/render_spec.py --review X-SC >/dev/null
check "검토 명세: 범위 확인 기준은 원격 이름이 아니라 워크트리가 갈라진 자리(로컬 메인과의 공통 조상) · 메인이 움직여도 다시 만든 명세가 같다(해시를 넣지 않는다)" bash -c 'grep -q "git merge-base HEAD main 2>/dev/null || git merge-base HEAD origin/main" orchestration/specs/X-SC.review.md && ! grep -q "diff --name-only origin/main...HEAD" orchestration/specs/X-SC.review.md && cmp -s orchestration/specs/X-SC.review.md "$0"' "$W/kf2-rv1.md"
check "검토 명세: 반례 파일은 repro_*(시험 수집 이름 금지) · 금지 목록형 보장이면 허용 목록 전환을 권고" bash -c "grep -q 'repro_\*' orchestration/specs/X-SC.review.md && grep -q '허용 목록 전환' orchestration/specs/X-SC.review.md"
check "검토 2회차 명세: <ID>.review.extra.md가 붙고, 앞 회차 보고서 위치와 좁은 확인 안내가 들어간다(1회차에는 없다)" bash -c "grep -q '매니저가 정한 것: 재현은 입력 파일 셋으로만' orchestration/specs/X-SC.review-r2.md && grep -q '^## 앞 회차' orchestration/specs/X-SC.review-r2.md && grep -q 'X-SC-RV: ' orchestration/specs/X-SC.review-r2.md && ! grep -q '^## 앞 회차' orchestration/specs/X-SC.review.md"
python3 $T/render_spec.py X-SC >/dev/null
check "구현 명세: 막는 보장은 허용 목록으로(보장 절·점검표 기본 항목) · W0 F-03은 증적 폴더를 시험 수집에서 뺀다" bash -c "grep -q '허용 목록으로 구현한다' orchestration/specs/X-SC.md && grep -q '막는 보장은 허용 목록' orchestration/specs/X-SC.md && grep -q '전체 시험은 증적 폴더(docs/)를 수집하지 않게 설정한다' orchestration/tasks.yaml"
python3 - <<'PY'
import re
p = "orchestration/tasks.yaml"; s = open(p, encoding="utf-8").read()
s = s.replace("  guarantees: [한 가지]\n  out_of_scope: [나머지]\n  agent: claude\n  model: claude-test\n  status: todo", "  guarantees: [모든 유한 값에서 지수 백오프가 넘치지 않는다]\n  out_of_scope: [나머지]\n  agent: claude\n  model: claude-test\n  status: todo")
open(p, "w", encoding="utf-8").write(s)
PY
check "validate_dag: '모든 유한 값' 같은 열린 범위 약속을 경고한다" bash -c "python3 $T/validate_dag.py 2>&1 | grep -q \"X-T1: 열린 약속 '모든 유한 값\""

# KF-28: 매니저의 한 바퀴(advance --tick) — 전이·투입·커밋·정지 점검을 한 번의 호출로
git add -A; git commit -qm "[L0] 시험 준비"
: > "$W/kf2.log"
o=$($K2 FAKE2_LOG="$W/kf2.log" python3 $T/advance.py --tick --dry-run 2>&1)
check "advance --tick --dry-run: 무엇을 낼지만 보이고 아무것도 바꾸지 않는다" bash -c 'grep -q "^\[자동\] X-T1: 투입(dry-run)" <<<"$0" && ! grep -q "worker-start" "$1" && test -z "$(git status --porcelain)"' "$o" "$W/kf2.log"
o=$($K2 FAKE2_LOG="$W/kf2.log" python3 $T/advance.py --tick 2>&1); rc=$?
check "advance --tick: 투입 가능한 작업을 내고(running), 상태를 경로 지정으로 커밋하고, 정지 점검을 붙여 낸다" bash -c 'test "$1" = 0 && grep -q "^\[자동\] X-T1: 투입" <<<"$0" && grep -q "^\[자동\] 상태 커밋 " <<<"$0" && grep -q "^정지 점검: " <<<"$0" && grep -q "orchestration worker-start" "$2" && grep -A16 "id: X-T1" orchestration/tasks.yaml | grep -q "status: running" && git log -1 --format=%s | grep -q "^\[L0\] advance: X-T1: 투입" && test -z "$(git status --porcelain -- orchestration/tasks.yaml orchestration/state/dispatch.tsv)"' "$o" "$rc" "$W/kf2.log"
echo "# 손댄 도구" >> orchestration/tools/kitcfg.py; echo x > orchestration/state/tick-note.md
o=$($K2 python3 $T/advance.py --tick 2>&1)
check "advance --tick: 커밋에 도구·템플릿 변경은 담지 않는다(키트 적용 중인 변경과 섞이지 않게)" bash -c 'git status --porcelain -- orchestration/tools/kitcfg.py | grep -q "^ M" && ! git show --stat --format= HEAD | grep -q "tools/kitcfg.py"'
git checkout -q -- orchestration/tools/kitcfg.py
sedi 's/^    max_running: 6/    max_running: 1/' orchestration/kit.yaml
python3 - <<'PY'
p = "orchestration/tasks.yaml"; s = open(p, encoding="utf-8").read()
s += "- id: X-T2\n  title: 상한 시험\n  layer: L2\n  module: api\n  branch: req/X-T2\n  base: int/api\n  deps: []\n  write_scope: [api/t2.py]\n  acceptance: [동작한다]\n  guarantees: [한 가지]\n  out_of_scope: [나머지]\n  agent: claude\n  model: claude-test\n  status: todo\n"
open(p, "w", encoding="utf-8").write(s)
PY
o=$($K2 python3 $T/advance.py --tick 2>&1)
check "advance --tick: 동시 상한(flow.tick.max_running)에 걸리면 내지 않고 그렇게 알린다" bash -c 'grep -q "^\[참고\] 투입 가능 1건(X-T2)은 동시 상한 1" <<<"$0" && ! grep -q "X-T2: 투입$" <<<"$0"' "$o"

# KF-28: 인계 메모 한 번에 · 교체 한 번에
python3 $T/task_status.py X-SC review >/dev/null 2>&1
python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import store, kitlib
store.update_task(kitlib.repo_root(), kitlib.load_config(kitlib.repo_root()), "X-SC", {"hold": "범위 결정 필요: 계열 배열 직렬화 2회 연속"})
kitlib.log_event(kitlib.repo_root(), "advance:판단", "X-SC", text="범위 결정 필요: 계열 배열 직렬화 2회 연속 → hold로 묶었다")
PY
o=$($K2 python3 $T/handoff.py --note '마스터에 D-30 답을 약속했다' 2>&1)
check "handoff.py(초안): 화면에만 보이고 파일을 쓰지 않는다" bash -c 'grep -q "마스터에 D-30 답을 약속했다" <<<"$0" && grep -q "초안이다" <<<"$0" && ! test -f orchestration/state/handoff/manager.md' "$o"
: > "$W/kf2.log"
o=$($K2 FAKE2_LOG="$W/kf2.log" python3 $T/handoff.py --note '마스터에 D-30 답을 약속했다' --note 'F-05 워커에 준 답(설정 범위 닫기)은 명세에 아직 없다' --commit --send 2>&1); rc=$?
check "handoff.py --commit --send: 보류·최근 [판단]은 도구가 채우고, 직접 적은 줄을 넣어 커밋하고, 마스터에 '인계 준비 완료'를 보낸다" bash -c 'test "$1" = 0 && f=orchestration/state/handoff/manager.md && grep -q "^- 마스터에 D-30 답을 약속했다" $f && grep -q "^- X-SC: 범위 결정 필요" $f && grep -q "X-SC: 범위 결정 필요: 계열 배열 직렬화 2회 연속 → hold" $f && git log -1 --format=%s | grep -q "^\[L0\] 매니저 인계 메모" && grep -q "orchestration send --to run:run_m2 --type question --subject 인계 준비 완료" "$2"' "$o" "$rc" "$W/kf2.log"
o=$($K2 python3 $T/handoff.py --note x --send 2>&1); rc=$?
check "handoff.py: 커밋 없이 보내지 않는다(2)" bash -c 'test "$1" = 2' "$o" "$rc"
cat > "$W/kf2-inbox.json" <<'JSON'
{"run_m2": [{"id": "msg_up1", "type": "question", "subject": "매니저 기동(교체)", "body": "작업 Run run_w2 인수. 진행 중 1 · 다음 할 일 X-SC 범위 결정", "read": 0, "handled": false, "created_at": "NOW", "payload": "{}"}]}
JSON
cat > "$W/kf2-workers.json" <<'JSON'
[{"dispatchId": "ctx_cur00001", "state": "abandoned", "terminal": "term_oldmgr", "terminalState": "retained"}]
JSON
: > "$W/kf2.log"
o=$($K2 FAKE2_LOG="$W/kf2.log" FAKE2_INBOX="$W/kf2-inbox.json" FAKE2_WORKERS="$W/kf2-workers.json" $KIT bootstrap --target "$G" --step swap --wait 5 2>&1); rc=$?
check "bootstrap --step swap: 새 매니저 띄우기 → 앞 터미널 닫기 → 기동 보고 확인 → dispatch 해제·답장을 한 번에(마스터 왕복 1회)" bash -c 'test "$1" = 0 && grep -q "교체 끝" <<<"$0" && grep -q "^orchestration worker-start --spec-file .* --run run_m2 --json" "$2" && grep -q "^terminal close --terminal term_oldmgr" "$2" && grep -q "^orchestration worker-abandon --dispatch ctx_ab00001" "$2" && grep -q "^orchestration reply --id msg_up1" "$2" && grep -q "manager_dispatch: \"ctx_ab00001\"" orchestration/kit.yaml' "$o" "$rc" "$W/kf2.log"
check "swap이 띄운 명세: 인계 메모를 읽게 하고, 바뀐 kit.yaml은 새 매니저가 스스로 커밋한다" bash -c 'f="$(git rev-parse --git-common-dir)/orca-kit/MANAGER.launch.md" && grep -q "orchestration/state/handoff/manager.md" "$f" && grep -q "git add -- orchestration/kit.yaml" "$f"'
echo '{}' > "$W/kf2-inbox.json"; : > "$W/kf2.log"
o=$($K2 FAKE2_LOG="$W/kf2.log" FAKE2_INBOX="$W/kf2-inbox.json" FAKE2_WORKERS="$W/kf2-workers.json" $KIT bootstrap --target "$G" --step swap --wait 1 2>&1); rc=$?
check "bootstrap --step swap: 기동 보고가 안 오면 해제하지 않고 rc 3으로 다음 할 일을 알린다" bash -c 'test "$1" = 3 && grep -q -- "--step abandon" <<<"$0" && ! grep -q "worker-abandon" "$2"' "$o" "$rc" "$W/kf2.log"
o=$($K2 $KIT bootstrap --target "$G" --step swap --dry-run 2>&1)
check "bootstrap --step swap --dry-run: 명령만 보인다" bash -c 'grep -q "기동 보고를 240초까지 기다린 뒤" <<<"$0"' "$o"

# KF-35: 피드백 번호는 도구가 매긴다
FB="env KIT_FEEDBACK_FILE=$W/kf2-feedback.md"
printf '# 키트 피드백\n\n### KF-34 손으로 적은 것\n- 관찰: x\n\n### KF-35 또 하나\n- 관찰: y\n' > "$W/kf2-feedback.md"
o=$($FB python3 $T/kitfeedback.py add --title '첫 도구 기록' --seen '관찰' --cost '왕복 1회' --idea '제안' --by 매니저 2>&1)
for i in 1 2 3 4 5 6; do $FB python3 $T/kitfeedback.py add --title "동시 $i" --seen 관찰 >/dev/null 2>&1 & done; wait
check "kitfeedback add: 있는 번호 다음부터 매기고, 여섯 세션이 동시에 적어도 번호가 겹치지 않는다" bash -c 'grep -q "^KF-36 기록" <<<"$0" && test "$(grep -c "^### KF-" "$1")" = 9 && test "$(grep "^### KF-" "$1" | cut -d" " -f2 | sort -u | wc -l | tr -d " ")" = 9 && grep -q "^### KF-42 동시" "$1" && grep -q "^- 비용: 왕복 1회" "$1"' "$o" "$W/kf2-feedback.md"
o=$($FB python3 $T/kitfeedback.py list 2>&1)
check "kitfeedback list · path: 번호와 제목 · 기본 위치는 git 공용 폴더(커밋되지 않는다)" bash -c 'grep -q "^KF-36 첫 도구 기록" <<<"$0" && python3 orchestration/tools/kitfeedback.py path | grep -q "/.git/orca-kit/kit-feedback.md$"' "$o"
echo "[kf3] v0.27 현장 피드백(검토 회차·범위 결정 위임·워크트리 정리·상한 초과·장비 자원)"
G="$W/kf3"; rm -rf "${G:?}" "$W/kf3.git" "$W"/kf3-wt*; mkdir -p "$G"
git -C "$G" init -q -b main; git -C "$G" commit -q --allow-empty -m root
o=$(KIT_INOTIFY=120/128 $KIT init --target "$G" --answers "$K/examples/demo-project/answers.yaml" --git-remote '' 2>&1)
cd "$G" && git add -A && git commit -qm "[L0] init"
T=orchestration/tools
check "init: 장비 점검이 찬 inotify 한도를 알리고 올리는 명령을 보인다" bash -c 'grep -q "장비 점검: inotify 인스턴스 120/128(93%)" <<<"$0" && grep -q "sysctl fs.inotify.max_user_instances=512" <<<"$0"' "$o"
o1=$(KIT_INOTIFY=30/128 $KIT init --target "$W/kf3-dry" --answers "$K/examples/demo-project/answers.yaml" --git-remote '' --dry-run 2>&1 || true)
mkdir -p "$W/kf3-dry"; git -C "$W/kf3-dry" init -q -b main 2>/dev/null
o1=$(KIT_INOTIFY=30/128 $KIT init --target "$W/kf3-dry" --answers "$K/examples/demo-project/answers.yaml" --git-remote '' --dry-run 2>&1)
o2=$(KIT_INOTIFY=30/1024 $KIT init --target "$W/kf3-dry" --answers "$K/examples/demo-project/answers.yaml" --git-remote '' --dry-run 2>&1)
check "init --dry-run: 하네스 설정을 쓰지 않는다" bash -c 'test ! -e "$0/.claude/settings.local.json" && ! grep -q "하네스:" <<<"$1"' "$W/kf3-dry" "$o2"
check "init: 한도가 낮으면(128) 여유가 있어도 미리 알리고, 넉넉하면(1024) 조용하다" bash -c 'grep -q "장비 점검: inotify 인스턴스 한도 128(지금 30)" <<<"$0" && ! grep -q "장비 점검" <<<"$1"' "$o1" "$o2"
check "init: kit.yaml·models.yaml에 새 키(tick_sweep·merged_idle_min·scope_decide·inotify_warn_pct·overcommit)" bash -c 'grep -q "^  tick_sweep: 4" orchestration/kit.yaml && grep -q "^  merged_idle_min: 10" orchestration/kit.yaml && grep -q "^  scope_decide: manager" orchestration/kit.yaml && grep -q "^  inotify_warn_pct: 80" orchestration/kit.yaml && grep -q "^  overcommit: 0" orchestration/models.yaml'
check "MANAGER.md·MASTER.md·review.md: 범위 결정을 둘로 가른다(조이기는 매니저가 --decide로) · 자리 대기 · inotify · 검토 회차" bash -c "grep -q '범위 결정은 둘로 가른다' orchestration/sessions/procedures/manager-ops.md && grep -q 'advance.py --decide <ID> --note' orchestration/sessions/MANAGER.md && grep -q '자리 대기' orchestration/sessions/procedures/stall.md && grep -q 'inotify 인스턴스' orchestration/sessions/procedures/stall.md && grep -q '조이는 범위 결정은 매니저가 내리고 보고만 한다' orchestration/sessions/MASTER.md && grep -q '검토 회차를 본다' orchestration/sessions/procedures/review.md && grep -q '결정은 둘로 가른다' orchestration/sessions/procedures/review.md"
sedi 's/^  work_run: ""/  work_run: "run_w3"/; s/^  master_run: ""/  master_run: "run_m3"/; s/^  test_before_review: true/  test_before_review: false/' orchestration/kit.yaml
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-W1
  title: 자리 대기 시험
  layer: L2
  module: api
  branch: req/X-W1
  base: int/api
  deps: []
  write_scope: [api/w1.py]
  acceptance: [동작한다]
  guarantees: [허용한 키만 받는다]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: running
- id: X-D1
  title: 범위 결정 시험
  layer: L2
  module: api
  branch: req/X-D1
  base: int/api
  deps: []
  write_scope: [api/d1.py]
  acceptance: [동작한다]
  guarantees: [허용한 경로만 읽는다]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: review
  hold: "범위 결정 필요: 계열 경로 검사 2회 연속(advance)"
- id: X-M1
  title: 끝난 작업
  layer: L2
  module: api
  branch: req/X-M1
  base: int/api
  deps: []
  write_scope: [api/m1.py]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  status: merged
YAML
git branch int/api main; git branch int/common main; git branch req/X-W1 main; git branch req/X-D1 main
D3() { python3 - "$@" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import store, kitlib
store.add_dispatch(kitlib.repo_root(), title=sys.argv[1], otid="task_x", did=sys.argv[2], name=sys.argv[2], ts=sys.argv[3], agent=sys.argv[4] if len(sys.argv) > 4 else "claude", model="m", effort="")
PY
}
# KF-40: 명세 문구
python3 $T/render_spec.py X-W1 >/dev/null; python3 $T/render_spec.py --review X-W1 >/dev/null
printf '# 지적\n- H-01 키 검사 우회\n' > "$W/kf3-notes.md"; python3 $T/render_spec.py --retry "$W/kf3-notes.md" --suffix r1 X-W1 >/dev/null
check "구현 명세: 구현 전에 보장 항목마다 반례 목록을 쓰고 '반례 점검' 절로 남긴다" bash -c "grep -q '구현하기 전에 반례 목록부터 쓴다' orchestration/specs/X-W1.md && grep -q '반례 점검' orchestration/specs/X-W1.md"
check "검토 명세: 차단 H를 찾아도 멈추지 않고 보장 항목을 끝까지 대조한다(전수 대조) · 계열 수 제한 없음 · 이웃 경로" bash -c "grep -q '이번 회차에 낼 수 있는 지적은 모두 낸다(전수 대조)' orchestration/specs/X-W1.review.md && grep -q '수에 제한 없이' orchestration/specs/X-W1.review.md && grep -q '이웃 경로' orchestration/specs/X-W1.review.md"
check "보완 명세: 지적 줄만 고치지 않고 같은 꼴의 이웃 경로를 찾아 함께 고친다(보고서 '이웃 경로' 절)" bash -c "f=\$(ls orchestration/specs/X-W1.retry-r1.md) && grep -q '같은 꼴의 이웃 경로를 스스로 찾아 함께 고친다' \$f && grep -q \"증적 보고서 '이웃 경로' 절\" \$f"
python3 $T/render_spec.py --review --suffix r2 X-W1 >/dev/null
check "검토 2회차 명세: 해소 판정은 이웃 경로까지 · 건드리지 않은 코드의 새 계열은 '앞 회차 누락'으로 표시" bash -c "grep -q '앞 회차 누락' orchestration/specs/X-W1.review-r2.md && grep -q '그 지적의 이웃 경로' orchestration/specs/X-W1.review-r2.md"

# KF-40: 검토 회차 지표
D3 "X-M1" ctx_m1_new "2026-12-14 01:00:00"; D3 "X-M1-RV" ctx_m1_rv1 "2026-12-14 01:10:00"; D3 "X-M1 retry-r1" ctx_m1_r1 "2026-12-14 01:20:00"; D3 "X-M1-RV-r2" ctx_m1_rv2 "2026-12-14 01:30:00"; D3 "X-M1-RV-r3" ctx_m1_rv3 "2026-12-14 01:40:00"
D3 "X-D1" ctx_d1_new "2026-12-14 02:00:00"; D3 "X-D1-RV" ctx_d1_rv1 "2026-12-14 02:10:00"; D3 "X-D1 retry-r1" ctx_d1_r1 "2026-12-14 02:20:00"; D3 "X-D1-RV-r2" ctx_d1_rv2 "2026-12-14 02:30:00"
D3 "X-W1" ctx_w1_new "$(ago 900)"
check "status.review_rounds: 끝난 작업의 평균 회차·분포·한 번에 통과 수, 진행 중 최다 · 멈춘 투입은 세지 않는다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import status, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo); _, tasks = kitlib.all_tasks(repo, cfg)
rr = status.review_rounds(repo, tasks)
assert rr["done"] == {"n": 1, "avg": 3.0, "dist": {3: 1}, "first_pass": 0}, rr
assert rr["open"]["n"] == 1 and rr["open"]["worst"] == [("X-D1", 2)], rr
ln = status.review_rounds_line(rr)
assert ln == "검토 회차: 끝난 작업 1건 평균 3회(3회 1 · 한 번에 통과 0) · 진행 중 1건 평균 2회(최다 X-D1 2회)", ln
assert status.review_rounds(repo, tasks, dead={"ctx_m1_rv3"})["done"]["avg"] == 2.0
assert status.review_rounds_line({}) == ""
PY

# 가짜 Orca(워크트리 목록·삭제를 파일로) · 가짜 launch.sh(자리 없음·실패·성공을 파일로)
sed -e 's|    out({"worktrees": \[\]})|    out({"worktrees": load("FAKE3_WTS", [])})|' "$W/fake-orca-kf2.py" > "$W/fake-orca-kf3.py"
python3 - "$W/fake-orca-kf3.py" <<'PY'
import sys
p = sys.argv[1]; s = open(p, encoding="utf-8").read()
hook = '''if cmd == "worktree rm":
    sel = arg("--worktree").replace("path:", "", 1)
    p_ = os.environ.get("FAKE3_WTS")
    if p_:
        json.dump([w for w in load("FAKE3_WTS", []) if w.get("path") != sel], open(p_, "w"))
    out({"removed": sel})
'''
mark = 'if cmd == "repo list":'
assert mark in s and 'load("FAKE3_WTS"' in s
open(p, "w", encoding="utf-8").write(s.replace(mark, hook + mark))
PY
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$W/fake-orca-kf3.py" > "$W/fake-orca-kf3"; chmod +x "$W/fake-orca-kf3"
cp orchestration/tools/launch.sh "$W/kf3-launch.real"
cat > orchestration/tools/launch.sh <<'SH'
#!/usr/bin/env bash
# 시험용 대역: 투입 요청을 적고, 표식 파일에 따라 '자리 없음'·실패·성공으로 답한다
for last; do :; done
echo "$*" >> "${KF3_LAUNCH_LOG:-/dev/null}"
echo "[$last]"
if [ -f "${KF3_FLAG:-/nonexistent}.full" ]; then
  echo "  보류[자리 대기] $last: 후보 없음 (claude-opus: claude 동시 상한 4) — 쓸 수 있는 구독이 모두 동시 상한이다. 자리가 나면 다시 낸다" >&2; exit 1
fi
if [ -f "${KF3_FLAG:-/nonexistent}.fail" ]; then echo '  {"error": {"message": "fake failedStage"}}' >&2; exit 1; fi
echo "  투입됨"
SH
chmod +x orchestration/tools/launch.sh
K3="env ORCA_CLI_COMMAND=$W/fake-orca-kf3 KIT_NO_CLI_UPDATE=1 KIT_NO_FETCH=1 KIT_TRANSCRIPT_DIRS=$W/none KIT_CODEX_SESSIONS=$W/none KIT_INOTIFY=10/1024 KF3_LAUNCH_LOG=$W/kf3-launch.log KF3_FLAG=$W/kf3-flag FAKE2_INBOX=$W/kf3-inbox.json FAKE2_WORKERS=$W/kf3-workers.json FAKE3_WTS=$W/kf3-wts.json FAKE2_LOG=$W/kf3.log"
echo '[]' > "$W/kf3-wts.json"; echo '[]' > "$W/kf3-workers.json"; : > "$W/kf3.log"; : > "$W/kf3-launch.log"

# KF-39: 구독이 모두 상한이면 넘겨 내지 않고 기다린다 → 대기 목록 → 자리가 나면 다음 실행이 낸다
cat > "$W/kf3-inbox.json" <<'JSON'
{"run_w3": [{"id": "msg_w1", "type": "worker_done", "subject": "X-W1", "body": "결과: 통과", "read": 0, "handled": false, "created_at": "NOW", "payload": "{\"dispatchId\": \"ctx_w1_new\", \"outcome\": \"succeeded\"}"}]}
JSON
touch "$W/kf3-flag.full"
o=$($K3 python3 $T/advance.py 2>&1)
check "advance: 검토 투입이 '구독이 모두 상한'으로 미뤄지면 [판단]이 아니라 대기 목록에 두고 [참고]로 알린다(status는 그대로)" bash -c 'grep -q "^\[참고\] X-W1: 검토 투입 대기: 쓸 수 있는 구독이 모두 동시 상한" <<<"$0" && ! grep -q "^\[판단\] X-W1" <<<"$0" && grep -A14 "id: X-W1" orchestration/tasks.yaml | grep -q "status: running" && python3 orchestration/tools/kitcfg.py orca.work_run >/dev/null && python3 -c "
import sys; sys.path.insert(0, \"orchestration/tools\"); import store, kitlib
w = (store.kv_get(kitlib.repo_root(), \"advance\", {}) or {}).get(\"waiting\")
assert len(w) == 1 and w[0][\"tid\"] == \"X-W1\" and w[0][\"kind\"] == \"review\" and w[0][\"args\"] == [\"--review\", \"X-W1\"] and w[0][\"after\"] == \"review\", w"' "$o"
o=$($K3 python3 $T/status.py --no-read 2>&1)
check "현황: 자리 대기 작업을 그렇게 보이고 '전이 누락'·'running 고아'로 올리지 않는다" bash -c 'grep -q "자리 대기 X-W1(검토)" <<<"$0" && ! grep -q "전이 누락 X-W1" <<<"$0" && ! grep -q "running 고아 X-W1" <<<"$0"' "$o"
o=$($K3 python3 $T/advance.py 2>&1)
check "advance: 아직 자리가 없으면 대기 목록에 그대로 두고 한 줄로만 알린다" bash -c 'grep -q "^\[참고\] 자리 대기 1건(X-W1)" <<<"$0" && ! grep -q "^\[판단\]" <<<"$0"' "$o"
rm -f "$W/kf3-flag.full"; : > "$W/kf3-launch.log"
o=$($K3 python3 $T/advance.py --dry-run 2>&1); o2=$($K3 python3 $T/advance.py 2>&1)
check "advance: 자리가 나면 대기하던 검토를 내고 status review로 바꾼다(dry-run은 보이기만)" bash -c 'grep -q "^\[자동\] X-W1: 대기하던 검토 투입(dry-run)" <<<"$0" && grep -q "^\[자동\] X-W1: 대기하던 검토 투입(자리가 났다)" <<<"$1" && grep -qx -- "--review X-W1" "$2" && grep -A14 "id: X-W1" orchestration/tasks.yaml | grep -q "status: review" && python3 -c "
import sys; sys.path.insert(0, \"orchestration/tools\"); import store, kitlib
assert not (store.kv_get(kitlib.repo_root(), \"advance\", {}) or {}).get(\"waiting\")"' "$o" "$o2" "$W/kf3-launch.log"
check "routing: 모두 상한이면 후보 없음(cap_blocked) · overcommit: 1이면 상한+1까지 넘겨 내고 그렇게 적는다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import routing
src = open("orchestration/tools/routing.py", encoding="utf-8").read()
assert '"cap_blocked": True' in src and 'rcfg(pol, "overcommit", 0)' in src
d = routing.describe({"key": "grok", "agent": "grok", "model": "g", "effort": None, "difficulty": 2.0, "tags": [], "overcommit": True})
assert d.endswith("상한 초과 투입(routing.overcommit)"), d
assert "상한 초과" not in routing.describe({"key": "grok", "agent": "grok", "model": "g", "effort": None, "difficulty": 2.0, "tags": [], "overcommit": False})
PY

# KF-38: 조이는 범위 결정은 매니저가 한 번의 호출로
mkdir -p orchestration/state/advance; printf '## 판정\n차단 · H 1\n\n## 지적\n- H-01 경로 검사 우회: ../ 뒤의 심볼릭 링크\n' > orchestration/state/advance/X-D1-RV-r2.report.md
: > "$W/kf3-launch.log"; : > "$W/kf3.log"
o=$($K3 python3 $T/advance.py --decide X-D1 2>&1); rc=$?
check "advance --decide: 결정 한 줄(--note) 없이는 받지 않는다(2)" bash -c 'test "$1" = 2 && grep -q -- "--note" <<<"$0"' "$o" "$rc"
o=$($K3 python3 $T/advance.py --decide X-D1 --note '허용 목록으로: data/ 아래 정규화된 경로만 읽고 나머지는 거부' --dry-run 2>&1)
check "advance --decide --dry-run: 할 일만 보이고 보류·투입은 그대로" bash -c 'grep -q "^\[자동\] X-D1: 범위 결정(매니저) → 보류 해제(범위 결정 필요.*보완 투입 --suffix r2 · 마스터에 status(dry-run)" <<<"$0" && grep -A16 "id: X-D1" orchestration/tasks.yaml | grep -q "hold:" && ! test -s "$1"' "$o" "$W/kf3-launch.log"
touch "$W/kf3-flag.fail"
o=$($K3 python3 $T/advance.py --decide X-D1 --note '허용 목록으로: data/ 아래 정규화된 경로만 읽고 나머지는 거부' 2>&1); rc=$?
check "advance --decide: 보완 투입이 실패하면 보류를 되돌리고 [판단]으로 알린다(1)" bash -c 'test "$1" = 1 && grep -q "^\[판단\] X-D1: 범위 결정은 적었지만 보완 투입 실패(보류는 그대로)" <<<"$0" && grep -A16 "id: X-D1" orchestration/tasks.yaml | grep -q "hold: .*범위 결정 필요"' "$o" "$rc"
rm -f "$W/kf3-flag.fail"; : > "$W/kf3-launch.log"; : > "$W/kf3.log"
o=$($K3 python3 $T/advance.py --decide X-D1 --note '허용 목록으로: data/ 아래 정규화된 경로만 읽고 나머지는 거부' 2>&1); rc=$?
check "advance --decide: 보류 해제 → 결정문을 앞에 붙인 보완 투입 → status running → 마스터에 status(질문이 아니다)를 한 번에" bash -c 'test "$1" = 0 && grep -q "^\[자동\] X-D1: 범위 결정(매니저) → 보류 해제 · 보완 투입 --suffix r2 · 마스터에 status" <<<"$0" && grep -q "^\[자동\] X-D1: 의사결정기록 D-[0-9]* 기록: .* · 커밋" <<<"$0" && grep -q "| \[X-D1\] 허용 목록으로: data/ 아래 정규화된 경로만 읽고 나머지는 거부 | " docs/07_process/02_의사결정기록_*.md && ! grep -q "매니저: D-" orchestration/state/cards/X-D1.yaml && ! grep -A16 "id: X-D1" orchestration/tasks.yaml | grep -q "hold:" && grep -A16 "id: X-D1" orchestration/tasks.yaml | grep -q "status: running" && grep -qx -- "--retry orchestration/state/advance/X-D1.decision-r2.md --suffix r2 X-D1" "$2" && f=orchestration/state/advance/X-D1.decision-r2.md && grep -q "^# 범위 결정 (매니저" $f && grep -q "data/ 아래 정규화된 경로만" $f && grep -q "H-01 경로 검사 우회" $f && grep -q "^orchestration send --to run:run_m3 --type status --subject scope decided (manager): X-D1" "$3" && grep -q "manager: 허용 목록으로" orchestration/state/cards/X-D1.yaml && grep -q "^next: .*scope decided by manager" orchestration/state/cards/X-D1.yaml' "$o" "$rc" "$W/kf3-launch.log" "$W/kf3.log"
sedi 's/^  scope_decide: manager/  scope_decide: master/' orchestration/kit.yaml
o=$($K3 python3 $T/advance.py --decide X-D1 --note x 2>&1); rc=$?
check "review.scope_decide: master면 --decide를 받지 않는다(모두 마스터에 올리는 프로젝트)" bash -c 'test "$1" = 2 && grep -q "scope_decide: master" <<<"$0"' "$o" "$rc"
sedi 's/^  scope_decide: master/  scope_decide: manager/' orchestration/kit.yaml
check "advance: '범위 결정 필요' 판단 줄이 조이기·줄이기 기준과 --decide 명령을 알려 준다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import advance
s = advance.SCOPE_RULE.format(tid="X-1")
assert "advance.py --decide X-1 --note" in s and "기능 제거·보장 축소·요구 문구 변경이면 선택지를 마스터에" in s, s
PY

# KF-37: 끝난 워크트리를 조금씩 치운다
for i in 1 2 3; do git worktree add -q "$W/kf3-wt$i" -b "wt-m1-$i" main; done
git worktree add -q "$W/kf3-wt9" -b "wt-other" main
python3 - "$W" <<'PY'
import json, sys, time
W = sys.argv[1]; now = time.time()
wts = [{"path": f"{W}/kf3-wt{i}", "branch": f"wt-m1-{i}", "lastActivityAt": int((now - 20 * 60) * 1000)} for i in (1, 2, 3)]
wts.append({"path": f"{W}/kf3-wt9", "branch": "wt-other", "lastActivityAt": int((now - 20 * 60) * 1000)})
json.dump(wts, open(f"{W}/kf3-wts.json", "w"))
ws = [{"dispatchId": d, "taskId": "task_x", "state": "succeeded", "liveness": "exited", "terminal": f"term_{d}", "terminalState": "released",
       "workspace": f"rid::{W}/kf3-wt{i}"} for i, d in ((1, "ctx_m1_new"), (2, "ctx_m1_rv1"), (3, "ctx_m1_r1"))]
ws.append({"dispatchId": "ctx_follow1", "taskId": "task_mail", "state": "succeeded", "liveness": "exited", "terminal": "term_follow", "terminalState": "retained",
           "workspace": f"rid::{W}/kf3-wt3"})
json.dump(ws, open(f"{W}/kf3-workers.json", "w"))
PY
check "worktree_sweep.classify: merged 작업의 워크트리는 10분만 쉬어도 정리(전에는 60분) · 주인 모르는 것은 그대로 · 같은 워크트리의 후속 디스패치 터미널도 해제 대상" $K3 python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import worktree_sweep as ws, kitlib, status
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo); _, tasks = kitlib.all_tasks(repo, cfg)
wts, _ = ws.orca_worktrees(repo, cfg); workers, _ = status.all_workers("run_w3")
res = {i["name"]: (v, why) for v, why, i in ws.classify(repo, cfg, tasks, workers, wts)}
assert all(res[f"kf3-wt{i}"][0] == ws.SAFE for i in (1, 2, 3)), res
assert res["kf3-wt9"][0] != ws.SAFE, res
old = {i["name"]: v for v, _, i in ws.classify(repo, cfg, tasks, workers, wts, merged_idle_min=60)}
assert all(old[f"kf3-wt{i}"] == ws.KEEP for i in (1, 2, 3)), old
rel = ws.release_terminals(repo, cfg, tasks, workers, dry=True)
assert rel == [("ctx_follow1", "X-M1")], rel
PY
: > "$W/kf3.log"
o=$($K3 python3 $T/worktree_sweep.py --apply --limit 2 --brief 2>&1)
check "worktree_sweep --apply --limit 2 --brief: 둘만 지우고 남은 수를 알린다 · '남겨 둠'은 수만" bash -c 'grep -q "^정리함 2 · 남은 1개" <<<"$0" && test "$(grep -c "^worktree rm " "$1")" = 2 && grep -q "^# 남겨 둠 1$" <<<"$0" && ! grep -q "^- kf3-wt9" <<<"$0" && python3 -c "
import json; d = json.load(open(\"orchestration/state/sweep.json\")); assert d[\"left\"] == 1, d"' "$o" "$W/kf3.log"
echo '{}' > "$W/kf3-inbox.json"; : > "$W/kf3.log"
o=$($K3 python3 $T/advance.py --tick 2>&1)
check "advance --tick: 남은 정리 대상을 이어서 치우고 한 줄로 알린다(5분을 기다리지 않는다)" bash -c 'grep -q "^\[자동\] 워크트리 정리 1개(kf3-wt" <<<"$0" && test "$(grep -c "^worktree rm " "$1")" = 1 && grep -q "^정지 점검: " <<<"$0"' "$o" "$W/kf3.log"
: > "$W/kf3.log"; cp orchestration/state/sweep.json "$W/kf3-sweep.before"
o=$($K3 python3 $T/advance.py --tick 2>&1)
check "advance --tick: 방금 돌았고 남은 것이 없으면 정리를 다시 돌리지 않는다" bash -c '! grep -q "워크트리 정리" <<<"$0" && ! grep -q "^worktree rm" "$1" && cmp -s orchestration/state/sweep.json "$2"' "$o" "$W/kf3.log" "$W/kf3-sweep.before"
sedi 's/^  tick_sweep: 4/  tick_sweep: 0/' orchestration/kit.yaml; rm -f orchestration/state/sweep.json
o=$($K3 python3 $T/advance.py --tick 2>&1)
check "cleanup.tick_sweep: 0이면 --tick이 정리를 돌리지 않는다" bash -c '! test -f orchestration/state/sweep.json'

# 장비 자원 · 상한 초과 표시
o=$($K3 KIT_INOTIFY=110/128 python3 $T/status.py --stall --no-read 2>&1); o2=$($K3 KIT_INOTIFY=60/128 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: inotify 인스턴스가 한도의 80%를 넘으면 알리고 올리는 명령을 보인다(아래면 조용)" bash -c 'grep -q "inotify 인스턴스 110/128(85%)" <<<"$0" && grep -q "sysctl fs.inotify.max_user_instances=512" <<<"$0" && grep -q "사용자에게 올린다" <<<"$0" && ! grep -q "inotify" <<<"$1"' "$o" "$o2"
check "kitlib.inotify_usage: 이 장비의 값을 읽거나(Linux) None(그 밖) · 한도가 512 이상이면 두 배를 권한다" python3 - <<'PY'
import os, sys; sys.path.insert(0, "orchestration/tools")
import kitlib
os.environ.pop("KIT_INOTIFY", None)
u = kitlib.inotify_usage()
assert u is None or (isinstance(u[0], int) and u[1] > 0), u
assert "max_user_instances=1024" in kitlib.inotify_note(500, 512) and kitlib.inotify_note(10, 512) == ""
PY
for i in 1 2 3; do D3 "X-W1 retry-g$i" "ctx_g$i" "$(ago 60)" grok; done
python3 - "$W" <<'PY'
import json, sys
W = sys.argv[1]
json.dump([{"dispatchId": f"ctx_g{i}", "taskId": "task_x", "state": "running", "liveness": "live", "terminal": f"term_g{i}", "terminalState": "active",
            "workspace": f"rid::{W}/none{i}"} for i in (1, 2, 3)], open(f"{W}/kf3-workers.json", "w"))
PY
o0=$($K3 python3 $T/status.py --no-read 2>&1)   # 상한을 적지 않은 구독(기본): 진행 수만
python3 $T/setup.py --set concurrency.grok=2 >/dev/null 2>&1
o=$($K3 python3 $T/status.py --no-read 2>&1)
python3 $T/setup.py --set concurrency.grok=unlimited >/dev/null 2>&1
check "현황: 상한 없는 구독은 진행 수만 · 상한을 넘겨 도는 구독은 '(초과 투입)'으로 적고, 검토 회차 줄을 보인다" bash -c 'grep -q "^## 모델: 진행 .*grok 3\( \|$\)" <<<"$1" && ! grep -q "초과 투입" <<<"$1" && grep -q "grok 3/2(초과 투입)" <<<"$0" && grep -q "^## 검토 회차: 끝난 작업 1건 평균 3회" <<<"$0"' "$o" "$o0"
cp "$W/kf3-launch.real" orchestration/tools/launch.sh
cd "$W"

echo "[kf4] v0.28 세션 문맥 비용(가벼운 하네스·명세 다이어트·머리 칸과 카드·읽기 상한·기본선 기준 교체) · KF-41 · KF-42"
G="$W/kf3"; cd "$G"; T=orchestration/tools
# ── 하네스
check "init: 하네스를 알아서 켜지 않는다 — 설정은 그대로고, 상태 화면이 끌 후보와 정하는 명령을 보인다" bash -c 'test ! -e .claude/settings.local.json && test ! -e .git/orca-kit/harness.json && grep -q "하네스: 결정 전 — 아직 아무것도 끄지 않았다. 끌 후보 1개" <<<"$0" && grep -q "harness.py --keep " <<<"$0"' "$(python3 $T/harness.py 2>&1)"
python3 $T/harness.py --keep none >/dev/null 2>&1
check "harness --keep none: 정하면 lean을 적용한다 — settings.local.json은 커밋되지 않는다(.git/info/exclude)" bash -c 'python3 -c "import json;d=json.load(open(\".claude/settings.local.json\"));assert d.get(\"disableClaudeAiConnectors\") is True, d" && grep -qx ".claude/settings.local.json" .git/info/exclude && test -z "$(git status --porcelain -- .claude)"'
HH="$W/hh"; rm -rf "$HH"; mkdir -p "$HH/skills/orchestration" "$HH/skills/foo" "$HH/skills/.trash" "$HH/skills/synced/b1/docs" "$HH/skills/synced/.bucket-b1"
echo '{"enabledPlugins": {"a@m": true, "b@m": true, "c@m": true, "off@m": false}}' > "$HH/settings.json"
echo '{"mcpServers": {"mem": {}, "keepme": {}}}' > "$HH/.claude.json"
cp orchestration/kit.yaml "$W/kf4-kit.pre"
sedi 's/^    plugins: \[\] .*/    plugins: [b, "c@m"]/; s/^    mcp: \[\] .*/    mcp: [keepme]/' orchestration/kit.yaml
python3 - <<'PY'
import json
json.dump({"permissions": {"allow": ["Bash(ls:*)"]}, "enabledPlugins": {"mine@m": True}, "disableClaudeAiConnectors": True}, open(".claude/settings.local.json", "w"))
PY
rm -f .git/orca-kit/harness.json
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --keep none --measure 2>&1); rc=$?
check "harness --apply: 플러그인·사용자 스킬·동기화 스킬·MCP를 끄고 keep(이름·이름@마켓)과 사용자가 적은 항목은 그대로 둔다" bash -c 'test "$1" = 0 && python3 -c "
import json
d = json.load(open(\".claude/settings.local.json\"))
assert d[\"enabledPlugins\"] == {\"mine@m\": True, \"a@m\": False}, d[\"enabledPlugins\"]
assert d[\"skillOverrides\"] == {\"foo\": \"off\", \"docs\": \"off\", \"anthropic-skills:docs\": \"off\"}, d[\"skillOverrides\"]
assert d[\"deniedMcpServers\"] == [{\"serverName\": \"mem\"}], d
assert d[\"permissions\"] == {\"allow\": [\"Bash(ls:*)\"]} and d[\"disableClaudeAiConnectors\"] is True
" && grep -q "하네스: lean — 플러그인 1 · 스킬 3 · MCP 서버 1개를 끄고" <<<"$0" && grep -q "모든 Claude 세션에 적용된다" <<<"$0"' "$o" "$rc"
check "harness --measure: 적용 전후 첫 호출 문맥을 재서 남긴다" bash -c 'grep -q "첫 호출 문맥(적용 전): 30.1k" <<<"$0" && grep -q "첫 호출 문맥(lean): 30.1k" <<<"$0" && python3 -c "
import json; m = json.load(open(\".git/orca-kit/harness.json\"))[\"measured\"][\"log\"]; assert len(m) == 2 and m[-1][\"tokens\"] == 30100, m"' "$o"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py 2>&1)
check "harness(상태): 끌 것·남길 것을 보인다(바꾸지 않는다)" bash -c 'grep -q "하네스 설정: lean · 지금 적용된 것: lean" <<<"$0" && grep -q "끌 플러그인 1: a@m" <<<"$0" && grep -q "끌 MCP 서버 1: mem" <<<"$0" && grep -q "첫 호출 문맥 실측: " <<<"$0"' "$o"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --off 2>&1)
check "harness --off: 이 도구가 넣은 것만 걷고 사용자가 적은 것(권한·직접 켠 플러그인·직접 끈 커넥터)은 남긴다" python3 -c "
import json
d = json.load(open('.claude/settings.local.json'))
assert d == {'permissions': {'allow': ['Bash(ls:*)']}, 'enabledPlugins': {'mine@m': True}, 'disableClaudeAiConnectors': True}, d"
git worktree add -q "$W/kf4-lwt" -b kf4-lwt main 2>/dev/null
o=$(cd "$W/kf4-lwt" && KIT_HARNESS_HOMES="$HH" python3 "$G/$T/harness.py" --apply 2>&1)
check "harness: 연결된 워크트리에서 불러도 메인 체크아웃의 설정에 쓴다(워크트리 세션도 그 파일을 읽는다)" bash -c 'test ! -e "$0/.claude/settings.local.json" && python3 -c "import json;d=json.load(open(\".claude/settings.local.json\"));assert d[\"enabledPlugins\"].get(\"a@m\") is False"' "$W/kf4-lwt"
git worktree remove --force "$W/kf4-lwt"; git branch -q -D kf4-lwt
sedi 's/^  mode: lean .*/  mode: full/' orchestration/kit.yaml
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --apply 2>&1)
check "harness.mode: full이면 넣은 것을 걷는다" bash -c 'grep -q "하네스: full" <<<"$0" && python3 -c "import json;d=json.load(open(\".claude/settings.local.json\"));assert \"skillOverrides\" not in d and d[\"enabledPlugins\"] == {\"mine@m\": True}, d"' "$o"
cp "$W/kf4-kit.pre" orchestration/kit.yaml
echo '{broken' > .claude/settings.local.json
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --apply 2>&1); rc=$?
check "harness: 설정 파일이 깨져 있으면 바꾸지 않고 알린다(1)" bash -c 'test "$1" = 1 && grep -q "JSON 오류" <<<"$0" && grep -qx "{broken" .claude/settings.local.json' "$o" "$rc"
rm -f .claude/settings.local.json .git/orca-kit/harness.json
# ── 켜기 전의 결정(v0.33.0): 마스터가 남길 것을 정한 뒤에만 끈다
printf -- '---\nname: foo\ndescription: "foo does things"\n---\n' > "$HH/skills/foo/SKILL.md"; mkdir -p "$HH/skills/b"
hp="$HH/projects/$(python3 -c 'import os,re; print(re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(".")))')"; mkdir -p "$hp"
python3 - "$hp/s1.jsonl" <<'PY'
import json, sys
use = lambda name, inp: {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": name, "input": inp}]}}
rows = [use("Skill", {"skill": "foo"}), use("Skill", {"skill": "a:go"}), use("Agent", {"description": "x", "subagent_type": "a:helper"}), use("mcp__mem__get", {"q": "1"}), use("mcp__mem__get", {}),
        {"type": "user", "message": {"content": "말로만 적은 \"name\": \"mcp__keepme__x\""}}]
open(sys.argv[1], "w").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
PY
cp orchestration/kit.yaml "$W/kf4-kit.dec"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --apply 2>&1); rc=$?
check "harness --apply: 한 번도 정하지 않았으면 아무것도 끄지 않고(rc 3) 끌 후보를 설명·최근에 쓴 횟수와 함께 보인다" bash -c 'test "$1" = 3 && test ! -e .claude/settings.local.json && test ! -e .git/orca-kit/harness.json && grep -q "하네스: 결정 전" <<<"$0" && grep -q -- "- plugin:a@m · 2회" <<<"$0" && grep -q -- "- skill:foo · 1회 — foo does things" <<<"$0" && grep -q -- "- mcp:mem · 2회" <<<"$0" && grep -q -- "- mcp:keepme$" <<<"$0" && grep -q -- "- connectors — " <<<"$0" && ! grep -q "skill:orchestration" <<<"$0"' "$o" "$rc"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/status.py --no-read 2>&1)
check "현황: 하네스의 결정을 기다리는 후보 수와 명령을 보인다" bash -c 'grep -q "하네스 미적용 → 끌 후보 [0-9]*개가 결정을 기다린다(마스터가 남길 것을 정한다: python3 orchestration/tools/harness.py)" <<<"$0"' "$o"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --keep 'foo,nope,b' 2>&1); rc=$?
check "harness --keep: 깔려 있지 않거나 여럿과 맞는 이름이 하나라도 있으면 아무것도 바꾸지 않는다(2)" bash -c 'test "$1" = 2 && grep -q "nope: 깔려 있지 않다" <<<"$0" && grep -q "b: 여럿과 맞는다(plugin:b@m, skill:b)" <<<"$0" && cmp -s orchestration/kit.yaml "$2" && test ! -e .git/orca-kit/harness.json && test ! -e .claude/settings.local.json' "$o" "$rc" "$W/kf4-kit.dec"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --keep 'plugin:a,foo,mem,connectors' 2>&1); rc=$?
check "harness --keep: 남길 것을 kit.yaml harness.keep에 더하고(기본으로 남기는 것·주석은 그대로) 나머지만 끈다" bash -c 'test "$1" = 0 && grep -q "하네스 결정: 남김 plugin:a@m, skill:foo, mcp:mem, connectors" <<<"$0" && grep -q "^    plugins: \[.*a@m.*\] .*# 남길 플러그인" orchestration/kit.yaml && python3 -c "
import json, yaml
k = yaml.safe_load(open(\"orchestration/kit.yaml\"))[\"harness\"][\"keep\"]
assert k[\"skills\"] == [\"orchestration\", \"orca-cli\", \"orca-orchestration-kit\", \"foo\"] and k[\"plugins\"] == [\"a@m\"] and k[\"mcp\"] == [\"mem\"] and k[\"connectors\"] is True, k
d = json.load(open(\".claude/settings.local.json\"))
assert d[\"enabledPlugins\"] == {\"b@m\": False, \"c@m\": False} and \"foo\" not in d[\"skillOverrides\"] and d[\"skillOverrides\"][\"b\"] == \"off\", d
assert d[\"deniedMcpServers\"] == [{\"serverName\": \"keepme\"}] and \"disableClaudeAiConnectors\" not in d, d"' "$o" "$rc"
echo '{"enabledPlugins": {"a@m": true, "b@m": true, "c@m": true, "new@m": true}}' > "$HH/settings.json"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --apply 2>&1); rc=$?
check "harness --apply: 나중에 깔린 것은 정하기 전에는 끄지 않고 알린다 — 정해 둔 것은 그대로 적용" bash -c 'test "$1" = 0 && grep -q "하네스: lean" <<<"$0" && grep -q "새로 생긴 끌 후보 1개" <<<"$0" && grep -q -- "- plugin:new@m" <<<"$0" && python3 -c "
import json; d = json.load(open(\".claude/settings.local.json\")); assert d[\"enabledPlugins\"] == {\"b@m\": False, \"c@m\": False}, d"' "$o" "$rc"
KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --keep none >/dev/null 2>&1
python3 - <<'PY'
import json
p = ".git/orca-kit/harness.json"; d = json.load(open(p)); d.pop("decided"); json.dump(d, open(p, "w"))   # 결정 기록이 생기기 전 판이 남긴 상태
PY
cp .claude/settings.local.json "$W/kf4-set.pre"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --apply 2>&1); rc=$?
check "harness: 이미 lean으로 쓰던 설치본은 꺼 둔 것을 정한 것으로 본다(다시 켜지도, 다시 묻지도 않는다)" bash -c 'test "$1" = 0 && ! grep -q "끌 후보" <<<"$0" && cmp -s .claude/settings.local.json "$2" && grep -q "\"plugin:new@m\"" .git/orca-kit/harness.json' "$o" "$rc" "$W/kf4-set.pre"
cp "$W/kf4-kit.dec" orchestration/kit.yaml
rm -f .claude/settings.local.json .git/orca-kit/harness.json; python3 $T/harness.py --keep none >/dev/null 2>&1

# ── 명세 다이어트 · 절차 문서 조회
check "MANAGER.md는 핵심만(8천 자 이하) — 도구 표·운영 규칙·정지 점검 풀이·기동 절차는 절차 문서로" bash -c 'n=$(python3 -c "print(len(open(\"orchestration/sessions/MANAGER.md\", encoding=\"utf-8\").read()))"); test "$n" -le 8000 && for f in manager-start manager-ops stall; do test -s orchestration/sessions/procedures/$f.md || exit 1; done; grep -q "howto.py" orchestration/sessions/MANAGER.md && grep -q "mail.py <msg_id>" orchestration/sessions/MANAGER.md && grep -q "look.py" orchestration/sessions/MANAGER.md && ! grep -q "{{[A-Z_]*}}" orchestration/sessions/procedures/manager-ops.md orchestration/sessions/procedures/stall.md orchestration/sessions/procedures/manager-start.md'
o=$(python3 $T/howto.py '한도 정지' 2>&1)
check "howto: 정지 점검 줄의 머리말로 그 항목 하나만 꺼낸다(상한 안)" bash -c 'grep -q "^\[stall.md\] " <<<"$0" && grep -q "quota_switch.py" <<<"$0" && ! grep -q "inotify 인스턴스" <<<"$0" && test "${#0}" -lt 2600' "$o"
o=$(python3 $T/howto.py --list stall 2>&1); o2=$(python3 $T/howto.py '없는말zz' 2>&1); rc2=$?
check "howto --list: 문서의 항목 목록 · 없는 말이면 1" bash -c 'grep -q "^stall.md: " <<<"$0" && grep -q "한도 정지" <<<"$0" && test "$2" = 1 && grep -q "howto.py --list" <<<"$1"' "$o" "$o2" "$rc2"
o=$($K3 $KIT bootstrap --target "$G" --step manager --dry-run 2>&1)
check "매니저 명세(MANAGER.md + local): 처음 기동은 manager-start.md를 가리킨다" bash -c "grep -q 'procedures/manager-start.md' orchestration/sessions/MANAGER.md && grep -q '^## 1. 한 바퀴' orchestration/sessions/MANAGER.md"

# ── 보고서 머리 칸 · 앵커 · 상한
mkdir -p docs/06_evidence/X-C1-RV docs/06_evidence/X-OLD
cat > docs/06_evidence/X-C1-RV/report.md <<'MD'
---
kit_report: 1
id: X-C1-RV
kind: review
verdict: block
target: 1a2b3c4d5e
findings:
  - {id: H1, sev: H, family: allowlist, at: "api/c1.py:10", one: "unknown keys accepted on the update path"}
  - {id: M1, sev: M, at: "api/c1.py:40", one: "error text leaks the path"}
guarantees:
  - {id: G1, met: yes, by: test_keys}
  - {id: G2, met: partial, by: "mock only"}
remaining: ["rerun on real device"]
evidence: {repro: [repro_h1.py]}
---
# 검토 X-C1-RV

## 지적
| ID | 심각도 | 계열 | 위치 |
|---|---|---|---|
| H1 | H | allowlist | api/c1.py:10 |

### H1 갱신 경로가 모르는 키를 받는다
재현: `pytest repro_h1.py` · 입력 {"zz": 1} · 기대 거부 · 실제 저장됨
긴설명 긴설명 긴설명

### M1 오류 문구
경로가 그대로 나온다

## 그 밖
본문 본문
MD
o=$(python3 $T/digest.py X-C1-RV 2>&1)
check "digest: 머리 칸만 읽는다 — 판정·지적 한 줄씩·충족이 아닌 보장·남은 일(충족한 보장은 수만)" bash -c 'grep -q "^X-C1-RV \[review\] verdict: block · H 1 M 1 L 0 · target 1a2b3c4d5e" <<<"$0" && grep -q "^  H1 H \[allowlist\] api/c1.py:10: unknown keys accepted" <<<"$0" && grep -q "guarantees: 1/2 met · not met: G2 partial (mock only)" <<<"$0" && grep -q "remaining: rerun on real device" <<<"$0" && ! grep -q "긴설명" <<<"$0" && grep -q "detail: digest.py .X-C1-RV#<id>. (H1 M1)" <<<"$0"' "$o"
o=$(python3 $T/digest.py 'X-C1-RV#H1' 2>&1); o2=$(python3 $T/digest.py 'X-C1-RV#H9' 2>&1); rc2=$?
check "digest '<ID>#H1': 그 지적의 절만 꺼낸다(다른 절은 없다) · 없는 앵커면 있는 것을 알리고 1" bash -c 'grep -q "^### H1 갱신 경로" <<<"$0" && grep -q "재현: .pytest repro_h1.py." <<<"$0" && ! grep -q "오류 문구" <<<"$0" && ! grep -q "본문 본문" <<<"$0" && test "$2" = 1 && grep -q "no anchor .H9. in X-C1-RV — available: H1 · M1" <<<"$1"' "$o" "$o2" "$rc2"
o=$(python3 $T/digest.py 'X-C1-RV#G2' 2>&1)
check "digest '<ID>#G2': 본문에 절이 없으면 머리 칸의 그 항목을 보인다" bash -c 'grep -q "met: partial" <<<"$0" && grep -q "header entry only" <<<"$0"' "$o"
python3 - <<'PY'
rows = "\n".join(f"| 항목 {i} 아주 긴 설명이 붙은 완료 판정 항목이다 여기에 글자가 많다 | test_{i} | {'충족' if i % 3 else '미충족'} |" for i in range(120))
open("docs/06_evidence/X-OLD/report.md", "w", encoding="utf-8").write(f"# 증적 보고서: X-OLD\n\n| 항목 | 내용 |\n|---|---|\n| 결과 | 부분 |\n\n## 2. 시험\n### 완료 판정 대조\n| 완료 판정 항목 | 입증 | 판정 |\n|---|---|---|\n{rows}\n\n## 5. 남은 이슈\n" + "\n".join(f"- 남은 이슈 {i} " + "가" * 80 for i in range(120)) + "\n")
PY
o=$(python3 $T/digest.py X-OLD 2>&1); o2=$(python3 $T/digest.py X-OLD --full 2>&1)
check "digest: 머리 칸이 없는 옛 보고서는 그 사실을 한 줄로 알리고 예전 요약으로 — 기본 출력은 1.5천 자 상한, --full은 그대로" bash -c 'head -1 <<<"$0" | grep -q "^no header block — fallback" && grep -q "chars cut: --section" <<<"$0" && test "${#0}" -lt 1900 && test "${#1}" -gt 3000' "$o" "$o2"
o=$(python3 $T/digest.py X-OLD --section '남은 이슈' 2>&1)
check "digest --section: 절도 상한(기본의 3배)을 넘으면 자른다" bash -c 'test "${#0}" -lt 4900 && grep -q "chars cut: --full" <<<"$0"' "$o"
rm -rf docs/06_evidence/X-OLD

# ── 명세: 보고 형식(영문) · 보장 번호
python3 $T/render_spec.py X-D1 >/dev/null 2>&1; python3 $T/render_spec.py --review X-D1 >/dev/null 2>&1
check "구현·검토 명세: 보고 형식 절(머리 칸 YAML · 앵커 · worker_done 첫 줄은 영문 꼴) · 보장 항목에 G 번호" bash -c 'f=orchestration/specs/X-D1.md; r=orchestration/specs/X-D1.review.md; grep -q "^## Report format" $f && grep -q "kit_report: 1" $f && grep -q "kind: impl" $f && grep -q "first line .result: pass., .result: partial. or .result: fail." $f && grep -q "본문 첫 줄은 정해진 꼴로 쓴다:\*\* .result: pass." $f && grep -q "^- G1: 허용한 경로만 읽는다" $f && grep -q "kind: review" $r && grep -q "id: X-D1-RV" $r && grep -q "verdict: block · H <n> · M <n> · family: <name>" $r && grep -q "X-D1-RV#H1" $r && ! grep -q "{first_line}" $f $r'
sedi 's/^  agent_lang: en .*/  agent_lang: ko/' orchestration/kit.yaml
python3 $T/render_spec.py X-D1 >/dev/null 2>&1
check "project.agent_lang: ko면 보고 형식 절과 첫 줄 꼴이 프로젝트 언어다(머리 칸 키는 그대로)" bash -c 'f=orchestration/specs/X-D1.md; grep -q "^## 보고 형식" $f && grep -q "첫 줄 .결과: 통과., .결과: 부분., .결과: 실패. 중 하나" $f && grep -q "kit_report: 1" $f && ! grep -q "^## Report format" $f'
cp "$W/kf4-kit.pre" orchestration/kit.yaml; python3 $T/render_spec.py X-D1 >/dev/null 2>&1

# ── 전이: 영문 판정 줄 · 머리 칸으로 채우기 · 작업 카드
cp orchestration/tools/launch.sh "$W/kf4-launch.real"
cat > orchestration/tools/launch.sh <<'SH'
#!/usr/bin/env bash
for last; do :; done
echo "$*" >> "${KF3_LAUNCH_LOG:-/dev/null}"; echo "[$last]"; echo "  투입됨"
SH
chmod +x orchestration/tools/launch.sh
sed -e 's|^if cmd == "orchestration worker-list":|if cmd == "orchestration check":\n    box = load("FAKE4_CHECK", [])\n    p_ = os.environ.get("FAKE4_CHECK")\n    if p_ and "--peek" not in a:\n        json.dump([], open(p_, "w"))\n    out({"messages": box})\nif cmd == "orchestration worker-list":|' "$W/fake-orca-kf3.py" > "$W/fake-orca-kf4.py"
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$W/fake-orca-kf4.py" > "$W/fake-orca-kf4"; chmod +x "$W/fake-orca-kf4"
K4="$K3 ORCA_CLI_COMMAND=$W/fake-orca-kf4 FAKE4_CHECK=$W/kf4-check.json KIT_NO_SWEEP=1"
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-C1
  title: 카드 시험
  layer: L2
  module: api
  branch: req/X-C1
  base: int/api
  deps: []
  write_scope: [api/c1.py]
  acceptance: [동작한다]
  guarantees: [허용한 키만 받는다, 오류는 사유만 알린다]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: review
YAML
git branch req/X-C1 main 2>/dev/null
D3 "X-C1" ctx_c1_new "$(ago 3000)"; D3 "X-C1-RV" ctx_c1_rv1 "$(ago 600)"
mkdir -p "$W/kf4-rv/docs/06_evidence"; cp -r docs/06_evidence/X-C1-RV "$W/kf4-rv/docs/06_evidence/"
python3 - "$W" <<'PY'
import json, sys
W = sys.argv[1]
json.dump([{"dispatchId": "ctx_c1_rv1", "state": "succeeded", "terminalState": "retained", "workspace": f"{W}/kf4-rv", "taskTitle": "X-C1-RV"}], open(f"{W}/kf3-workers.json", "w"))
json.dump({"run_w3": [{"id": "msg_c1", "type": "worker_done", "subject": "X-C1-RV", "body": "verdict: block · H 1 · M 1 · family: allowlist\nreport docs/06_evidence/X-C1-RV/report.md", "read": 0, "created_at": "NOW",
                       "payload": json.dumps({"dispatchId": "ctx_c1_rv1", "outcome": "succeeded"})}]}, open(f"{W}/kf3-inbox.json", "w"))
PY
: > "$W/kf3-launch.log"
o=$($K4 python3 $T/advance.py 2>&1)
check "advance: 영문 판정 줄(verdict: block · family: …)로 실적·보완 투입을 한다" bash -c 'grep -q "^\[자동\] X-C1: 검토 차단(계열 allowlist, H 1) → 실적 major 기록 · 보완 투입 --suffix r1" <<<"$0" && grep -q -- "--retry orchestration/state/advance/X-C1-RV.report.md --suffix r1 X-C1" "$1"' "$o" "$W/kf3-launch.log"
check "작업 카드: 회차·열린 지적(머리 칸에서)·충족이 아닌 보장·다음 행동을 한 파일에 덮어쓴다" python3 -c "
import yaml
c = yaml.safe_load(open('orchestration/state/cards/X-C1.yaml', encoding='utf-8'))
assert c['id'] == 'X-C1' and c['status'] == 'running', c
assert c['rounds'] == {'impl': 1, 'review': 1}, c['rounds']
assert c['last']['id'] == 'X-C1-RV' and c['last']['verdict'] == 'block' and c['last']['families'] == ['allowlist'], c['last']
assert [f['id'] for f in c['open']] == ['H1', 'M1'] and c['open'][0]['at'] == 'api/c1.py:10', c['open']
assert c['not_met'] == ['G2 partial'] and c['review_report'] == 'X-C1-RV', c
assert c['next'].startswith('auto: retry launched'), c['next']"
o=$(python3 $T/digest.py X-C1 2>&1)
check "digest <작업 ID>: 카드를 보인다(보고서를 따라 읽지 않는다) — 상태는 지금 tasks.yaml 값" bash -c 'grep -q "^X-C1 status: running · rounds impl 1 retry 0 review 1" <<<"$0" && grep -q "^  next: auto: retry launched" <<<"$0" && grep -q "^  open H1 H \[allowlist\] api/c1.py:10: unknown keys" <<<"$0" && grep -q "not met: G2 partial" <<<"$0" && grep -q "one finding: digest.py .X-C1-RV#<id>." <<<"$0" && test "${#0}" -lt 1700' "$o"
o=$(python3 $T/digest.py 'X-C1#H1' 2>&1)
check "digest '<작업 ID>#H1': 카드가 가리키는 마지막 검토 보고서에서 그 절을 꺼낸다" bash -c 'grep -q "^### H1 갱신 경로" <<<"$0" && grep -q "X-C1-RV/report.md" <<<"$0" && ! grep -q "오류 문구" <<<"$0"' "$o"
# 본문 첫 줄에 형식이 없어도 머리 칸으로 판정을 채운다(보완 보고: 구현 통과 → 검토 투입)
mkdir -p "$W/kf4-rt/docs/06_evidence/X-C1"
printf -- '---\nkit_report: 1\nid: X-C1\nkind: retry\nverdict: pass\ncommit: abcdef1\nfindings: []\nguarantees:\n  - {id: G1, met: yes, by: t1}\n  - {id: G2, met: yes, by: t2}\nprior:\n  - {id: H1, state: fixed}\nremaining: []\n---\n# 보고\n' > "$W/kf4-rt/docs/06_evidence/X-C1/report.md"
D3 "X-C1 retry-r1" ctx_c1_r1 "$(ago 300)"
python3 - "$W" <<'PY'
import json, sys
W = sys.argv[1]
ws = json.load(open(f"{W}/kf3-workers.json")) + [{"dispatchId": "ctx_c1_r1", "state": "succeeded", "terminalState": "retained", "workspace": f"{W}/kf4-rt", "taskTitle": "X-C1 retry-r1"}]
json.dump(ws, open(f"{W}/kf3-workers.json", "w"))
json.dump({"run_w3": [{"id": "msg_c2", "type": "worker_done", "subject": "X-C1", "body": "done, see report", "read": 0, "created_at": "NOW",
                       "payload": json.dumps({"dispatchId": "ctx_c1_r1", "outcome": "succeeded"})}]}, open(f"{W}/kf3-inbox.json", "w"))
PY
: > "$W/kf3-launch.log"
o=$($K4 python3 $T/advance.py 2>&1)
check "advance: 본문 첫 줄에 형식이 없으면 보고서 머리 칸의 판정으로 전이한다([판단]으로 올리지 않는다)" bash -c 'grep -q "^\[자동\] X-C1: 구현 통과 → status review · 검토 투입 2회차" <<<"$0" && ! grep -q "형식 없음" <<<"$0" && grep -q -- "--review --suffix r2 X-C1" "$1"' "$o" "$W/kf3-launch.log"
check "작업 카드: 보완 보고가 고쳤다고 한 지적에 표시가 붙고 다음 행동이 바뀐다" python3 -c "
import yaml
c = yaml.safe_load(open('orchestration/state/cards/X-C1.yaml', encoding='utf-8'))
assert c['status'] == 'review' and c['rounds'] == {'impl': 1, 'retry': 1, 'review': 1}, c
assert c['open'][0].get('claimed') == 'fixed' and c['last']['kind'] == 'retry' and c['last']['verdict'] == 'pass', c
assert c['next'].startswith('auto: review launched') and 'not_met' not in c, c"

# ── 메일 요약 · --tick
python3 - "$W" <<'PY'
import json, sys
W = sys.argv[1]
json.dump([{"id": "msg_q1", "type": "question", "from": "term_aaaaaaaa-master01", "subject": "방침 변경", "body": "첫 줄이다.\n" + "아주 긴 본문 " * 600},
           {"id": "msg_d9", "type": "worker_done", "subject": "X-C1", "body": "result: pass\n나머지", "payload": json.dumps({"dispatchId": "ctx_c1_r1"})}], open(f"{W}/kf4-check.json", "w"))
json.dump({"run_w3": [{"id": "msg_q1", "type": "question", "subject": "방침 변경", "body": "첫 줄이다.\n" + "아주 긴 본문 " * 600, "read": 1, "created_at": "NOW"}]}, open(f"{W}/kf3-inbox.json", "w"))
PY
o=$($K4 python3 $T/advance.py --tick 2>&1)
check "advance --tick: 끝에 새 메일을 한 건에 한 줄로(본문은 상한까지, worker_done은 뺀다) — check를 따로 부르지 않게" bash -c 'grep -q "^메일 1건(본문 전체: mail.py <msg_id>):" <<<"$0" && grep -q "^- msg_q1 \[question\] master01: 방침 변경 — 첫 줄이다. 아주 긴 본문" <<<"$0" && grep -q "…(+[0-9]*)" <<<"$0" && ! grep -q "msg_d9" <<<"$0" && test "${#0}" -lt 2500 && grep -q "^orchestration check --run run_w3" "$1"' "$o" "$W/kf3.log"
o=$($K4 python3 $T/mail.py msg_q1 2>&1); o2=$($K4 python3 $T/mail.py 2>&1)
check "mail.py <msg_id>: 한 건의 본문(3천 자 상한) · 새 메일이 없으면 그렇게 말한다" bash -c 'grep -q "^msg_q1 \[question\] 방침 변경" <<<"$0" && grep -q "chars: --full" <<<"$0" && test "${#0}" -lt 3300 && grep -q "^새 메일 없음" <<<"$1"' "$o" "$o2"

# ── 한 줄 조회
mkdir -p docs/07_process; rm -f docs/07_process/02_의사결정기록_*.md   # init이 만든 오늘 날짜 문서를 치운다(날짜가 다르면 문서가 둘이 된다)
printf '# 의사결정기록\n| 번호 | 결정 | 결정자 |\n|---|---|---|\n| D-07 | X-C1 허용 목록으로 전환 | 매니저 |\n| D-08 | 다른 결정 | 사용자 |\n' > docs/07_process/02_의사결정기록_20261214.md
o=$(python3 $T/look.py X-C1 2>&1); o2=$(python3 $T/look.py D-08 2>&1); o3=$(python3 $T/look.py 없는것zz 2>&1); rc3=$?
check "look: ID로 작업 한 줄 · 카드의 다음 행동 · 결정 기록의 그 줄만 본다(없으면 1)" bash -c 'grep -q "^task X-C1: review · 카드 시험" <<<"$0" && grep -q "^  next: auto: review launched" <<<"$0" && grep -q "02_의사결정기록_20261214.md:4: | D-07 | X-C1 허용 목록으로 전환" <<<"$0" && ! grep -q "D-08" <<<"$0" && grep -q "D-08 | 다른 결정" <<<"$1" && ! grep -q "D-07" <<<"$1" && test "$3" = 1' "$o" "$o2" "$o3" "$rc3"

# ── 기본선 기준 교체 · 교체 기록 · 현황의 문맥 줄
KU4="$W/kf4-tr"; rm -rf "$KU4"; mkdir -p "$KU4/projects/$(python3 -c "import re,sys;print(re.sub(r'[^A-Za-z0-9]', '-', sys.argv[1]))" "$G")"
python3 - "$KU4/projects/$(python3 -c "import re,sys;print(re.sub(r'[^A-Za-z0-9]', '-', sys.argv[1]))" "$G")" <<'PY'
import json, sys, time
d = sys.argv[1]
ts = lambda off: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - off))
def sess(name, spec, ctxs, tools=()):
    rows = [{"type": "user", "timestamp": ts(1500), "message": {"role": "user", "content": spec}}]
    for i, c in enumerate(ctxs):
        content = []
        if i < len(tools):
            content = [{"type": "tool_use", "id": f"tu{i}", "name": "Bash", "input": {"command": tools[i][0]}}]
        rows.append({"type": "assistant", "timestamp": ts(1400 - i * 60), "message": {"id": f"m{i}", "role": "assistant", "content": content, "usage": {"input_tokens": 10, "cache_read_input_tokens": c - 10}}})
        if i < len(tools):
            rows.append({"type": "user", "timestamp": ts(1390 - i * 60), "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"tu{i}", "content": "x" * tools[i][1]}]}})
    open(f"{d}/{name}.jsonl", "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
sess("aaaa1111-mgr", "# 작업관리 세션(매니저) 운영 명세 — 데모\n" + "명세 " * 100 + "\nctx_mgr4", [40000, 90000, 175000],
     [("python3 orchestration/tools/digest.py X-1", 6000), ("orca orchestration check --run r", 3000), ("grep -n D-07 docs/07_process/x.md", 1000)])
PY
cp orchestration/kit.yaml "$W/kf4-kit.pre2"; sedi 's/^  manager_dispatch: .*/  manager_dispatch: "ctx_mgr4"/' orchestration/kit.yaml
grep -q '^  manager_dispatch: "ctx_mgr4"' orchestration/kit.yaml || sedi 's/^  work_run: "run_w3"/  work_run: "run_w3"\n  manager_dispatch: "ctx_mgr4"/' orchestration/kit.yaml
K5="$K4 KIT_TRANSCRIPT_DIRS=$KU4"
o=$($K5 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: 매니저 교체 기준은 기본선 기준이다(첫 호출 40k + 130k = 170k를 넘으면 — 절대 상한 200k 전이라도)" bash -c 'grep -q "매니저 문맥 큼(세션 aaaa1111): 지금 175k(기본 40k + 증가 135k) · 호출 3 (기준 170k = 기본 40k + 증가 허용)" <<<"$0" && grep -q "handoff.py --note" <<<"$0"' "$o"
sedi 's/^  manager_context_grow_k: 130 .*/  manager_context_grow_k: 0/' orchestration/kit.yaml
o=$($K5 python3 $T/status.py --stall --no-read 2>&1)
check "status.manager_context_grow_k: 0이면 절대 상한만 본다(175k < 200k → 알리지 않는다)" bash -c '! grep -q "매니저 문맥 큼" <<<"$0"' "$o"
sedi 's/^  manager_context_grow_k: 0/  manager_context_grow_k: 130/' orchestration/kit.yaml
o=$($K5 python3 $T/handoff.py --note '시험' --commit --no-orca 2>&1)
check "handoff --commit: 넘기는 매니저의 기본 문맥·증가분 구성을 한 줄 남긴다(manager_ctx.tsv)" bash -c 'grep -q "이 매니저의 문맥: 기본 40k → 175k (+135k) · 호출 3 .* 보고서 60% · 메일 30% · 문서 10%" <<<"$0" && grep -q "	aaaa1111	40000	175000	3	" orchestration/state/manager_ctx.tsv' "$o"
o=$($K5 python3 $T/status.py --no-read 2>&1)
check "현황: 기본 문맥(역할별 첫 호출)과 최근 교체의 문맥 구성, 하네스 상태를 보인다" bash -c 'grep -q "^## 기본 문맥(첫 호출 중앙값, 최근 6시간): 매니저 40k(1) · 하네스 lean" <<<"$0" && grep -q "^## 매니저 문맥(최근 교체): .* 기본 40k → 175k · 3호출 .* 보고서 60%" <<<"$0"' "$o"
o=$($K5 python3 $T/usage.py --growth 2>&1)
check "usage --growth: 갈래별 몫(보고서·메일·문서)을 한 줄로" bash -c 'grep -q "^갈래별(받은 명세 제외): 보고서 60% · 메일 30% · 문서 10%" <<<"$0"' "$o"
cp "$W/kf4-kit.pre2" orchestration/kit.yaml

# ── KF-41: 시험 임시 폴더
mkdir -p "$W/kf4-pt"; (cd "$W/kf4-pt" && git init -q . && printf 'echo "root=$PYTEST_DEBUG_TEMPROOT"\n' > t.sh)
o=$(cd "$W/kf4-pt" && TMPDIR="$W/kf4-tmp" bash "$G/$T/run_logged.sh" 20 "$W/kf4-pt/x.log" -- bash t.sh >/dev/null 2>&1; cat "$W/kf4-pt/x.log")
o2=$(cd "$W/kf4-pt" && PYTEST_DEBUG_TEMPROOT=/keep/mine bash "$G/$T/run_logged.sh" 20 "$W/kf4-pt/y.log" -- bash t.sh >/dev/null 2>&1; cat "$W/kf4-pt/y.log")
check "run_logged: 시험 임시 폴더를 워크트리마다 따로 준다(PYTEST_DEBUG_TEMPROOT) — 이미 정해져 있으면 그대로" bash -c 'r=$(grep -o "root=.*" <<<"$0" | head -1); d=${r#root=}; case "$d" in "$2"/kf4-tmp/kit-pt-*/[0-9]*|"$2"/cache/orca-kit/pt/[0-9]*) test -d "$d" ;; *) exit 1 ;; esac && grep -q "^root=/keep/mine" <<<"$1"' "$o" "$o2" "$W"
check "gate.tmp_vanished: 실패 0·오류만·임시 폴더 FileNotFoundError일 때만 참(진짜 실패가 섞이면 거짓)" python3 - <<'PY'
import sys, tempfile, os
sys.path.insert(0, "orchestration/tools")
import gate
def w(t):
    f = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False); f.write(t); f.close(); return f.name
a = w("E   FileNotFoundError: [Errno 2] No such file or directory: '/tmp/pytest-of-u/pytest-3/test_a0'\n" * 3 + "=========== 812 passed, 190 errors in 300.1s ===========\n")
b = w("FAILED tests/test_x.py::test_a - assert 1 == 2\nE   FileNotFoundError: [Errno 2] No such file or directory: '/tmp/pytest-of-u/pytest-3/x'\n=========== 1 failed, 5 errors in 3s ===========\n")
c = w("E   FileNotFoundError: [Errno 2] No such file or directory: 'config/app.yaml'\n=========== 3 errors in 3s ===========\n")
d = w("=========== 10 passed in 3s ===========\n")
r = [gate.tmp_vanished(x) for x in (a, b, c, d)]
for x in (a, b, c, d): os.unlink(x)
sys.exit(0 if r == [True, False, False, False] else 1)
PY
check "검토·구현 명세: 공용 시험 임시 폴더를 통째로 지우지 않게 한다" bash -c 'grep -q "시험 임시 폴더.*통째로 지우지 않는다" orchestration/templates/review-spec.md && grep -q "시험 임시 폴더.*통째로 지우지 않는다" orchestration/templates/worker-spec.md'

# ── KF-42: 워크트리 정리 속도
check "tick_sweep: 밀린 것이 한 바퀴 상한보다 많으면 수로 자르지 않고 시간으로만 자른다 · gate는 merged 직후 그 작업 것만 치운다" python3 - <<'PY'
import sys, json, os
sys.path.insert(0, "orchestration/tools")
import advance, worktree_sweep, kitlib, routing
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
calls = []
def fake(repo_, cfg_, **kw):
    calls.append(kw); return ([], []), None
worktree_sweep.sweep, worktree_sweep.sweep_due = fake, (lambda *a, **k: True)
cfg.setdefault("cleanup", {})["tick_sweep"] = 4
os.environ.pop("KIT_NO_SWEEP", None)
p = routing.state_dir(repo) / "sweep.json"
p.write_text(json.dumps({"ts": 0, "left": 25})); advance.tick_sweep(repo, cfg, False)
p.write_text(json.dumps({"ts": 0, "left": 3})); advance.tick_sweep(repo, cfg, False)
src = open("orchestration/tools/gate.py", encoding="utf-8").read()
ok = calls[0]["limit"] == 0 and calls[0]["budget_s"] == 20 and calls[1]["limit"] == 4 and "only=tid, budget_s=15, merged_idle_min=2" in src
p.unlink()
sys.exit(0 if ok else 1)
PY
python3 - "$W" "$G" <<'PY'
import json, os, subprocess, sys, time
W, G = sys.argv[1], sys.argv[2]
wts = []
for name, br in (("kf4-m1a", "req/X-M1-keep"), ("kf4-w1a", "req/X-W1-keep")):
    p = f"{W}/{name}"
    subprocess.run(["git", "-C", G, "worktree", "add", "-q", p, "-b", br, "main"], capture_output=True)
    old = time.time() - 300
    for root, _, files in os.walk(p):
        for f in files + ["."]:
            try: os.utime(os.path.join(root, f), (old, old))
            except OSError: pass
    wts.append({"path": p, "branch": br, "isMainWorktree": False})
json.dump(wts, open(f"{W}/kf3-wts.json", "w"))
json.dump([{"dispatchId": "ctx_m1_new", "state": "succeeded", "terminalState": "released", "workspace": f"{W}/kf4-m1a", "taskTitle": "X-M1"},
           {"dispatchId": "ctx_w1_new", "state": "succeeded", "terminalState": "released", "workspace": f"{W}/kf4-w1a", "taskTitle": "X-W1"}], open(f"{W}/kf3-workers.json", "w"))
PY
o=$($K3 ORCA_CLI_COMMAND=$W/fake-orca-kf4 python3 - <<'PY'
import sys
sys.path.insert(0, "orchestration/tools")
import worktree_sweep, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
r, err = worktree_sweep.sweep(repo, cfg, apply=True, only="X-M1", budget_s=15, merged_idle_min=2, quiet=True)
print(err or "", [(i["name"], ok) for i, ok, _ in r[1]])
PY
)
check "sweep(only=<ID>): 방금 merged가 된 작업의 워크트리만 지운다(다른 작업 것은 그대로)" bash -c 'grep -q "kf4-m1a., True" <<<"$0" && ! grep -q "kf4-w1a" <<<"$0" && grep -q "worktree rm --worktree path:$1/kf4-m1a" "$1/kf3.log" && ! grep -q "worktree rm --worktree path:$1/kf4-w1a" "$1/kf3.log"' "$o" "$W"
git worktree remove --force "$W/kf4-m1a" 2>/dev/null; git worktree remove --force "$W/kf4-w1a" 2>/dev/null; git branch -q -D req/X-M1-keep req/X-W1-keep 2>/dev/null
echo '[]' > "$W/kf3-wts.json"; echo '[]' > "$W/kf3-workers.json"
cp "$W/kf4-launch.real" orchestration/tools/launch.sh
cd "$W"

echo "[kf5] v0.29 매니저 역할 경계(조사 워커·지킴이·회귀 신호) · 업그레이드 잠금 · 훅 주입 끄기 (KF-44 ~ 47)"
G="$W/kf3"; cd "$G"; T=orchestration/tools
K5="$K3 ORCA_CLI_COMMAND=$W/fake-orca-kf4 FAKE4_CHECK=$W/kf4-check.json KIT_NO_SWEEP=1"
cp orchestration/tools/launch.sh "$W/kf5-launch.real"
# ── KF-47: 매니저 명세의 역할 경계
check "MANAGER.md: 역할 경계(소스·시험 로그·보고서 전문을 읽지 않는다 · 회차별 기준 파일을 쓰지 않는다 · 조사 워커) — 8천 자 안" bash -c 'f=orchestration/sessions/MANAGER.md; grep -q "구현하지 않고, 조사하지도 않는다" $f && grep -q "소스 코드·시험 로그·보고서 전문·렌더된 명세를 읽지 않는다" $f && grep -q "회차마다 보완·검토 기준 파일을 손으로 쓰지 않는다" $f && grep -q "advance.py --investigate <ID>" $f && test "$(python3 -c "print(len(open(\"$f\", encoding=\"utf-8\").read()))")" -le 8000 && grep -q "매니저 직접 조사" orchestration/sessions/procedures/stall.md && grep -q "조사는 조사 워커가 한다" orchestration/sessions/procedures/manager-ops.md'
check "init: kit.yaml에 새 키(harness.guard · keep.hooks · flow.ask · manager_raw_warn_k) · guard.py·ask.py 설치" bash -c 'grep -q "^  guard: warn" orchestration/kit.yaml && grep -q "^    hooks: \[\]" orchestration/kit.yaml && grep -q "^    max_open: 2" orchestration/kit.yaml && grep -q "^  manager_raw_warn_k: 20" orchestration/kit.yaml && test -x orchestration/tools/guard.py && test -x orchestration/tools/ask.py'

# ── 조사 워커
echo '{}' > "$W/kf3-inbox.json"; : > "$W/kf3.log"; rm -f orchestration/state/ask.json
o=$($K5 python3 $T/advance.py --investigate X-C1 'load()가 data/ 밖 경로를 받는가? 받으면 어느 줄에서' --files api/c1.py --dry-run 2>&1)
check "advance --investigate --dry-run: 무엇을 어디서 띄울지만 보인다(Orca를 부르지 않는다)" bash -c 'grep -q "^(dry-run) 조사 투입: ASK X-C1 q1 · 브랜치 req/X-C1 · " <<<"$0" && grep -q "상한 10분" <<<"$0" && ! grep -q "worker-start" "$1" && test ! -e orchestration/state/ask.json' "$o" "$W/kf3.log"
o=$($K5 python3 $T/advance.py --investigate X-C1 'load()가 data/ 밖 경로를 받는가? 받으면 어느 줄에서' --files api/c1.py 2>&1); rc=$?
check "advance --investigate: 읽기 전용 조사 워커를 그 작업의 브랜치에서 띄우고 기록한다(작업 status는 그대로)" bash -c 'test "$1" = 0 && grep -q "^조사 투입: ASK X-C1 q1 ctx_ab" <<<"$0" && grep -q "^orchestration worker-start --spec-file - --task-title ASK X-C1 q1 .* --base-branch req/X-C1 --name ask-x-c1-q1 .* --run run_w3" "$2" && grep -q "^ASK X-C1 q1	" orchestration/state/dispatch.tsv && grep -A14 "id: X-C1" orchestration/tasks.yaml | grep -q "status: review" && python3 -c "
import json; r = json.load(open(\"orchestration/state/ask.json\"))[\"runs\"]; assert len(r) == 1 and r[0][\"tid\"] == \"X-C1\" and r[0][\"files\"] == [\"api/c1.py\"] and r[0][\"answer\"] == \"\", r"' "$o" "$rc" "$W/kf3.log"
check "조사 명세: 질문·볼 곳·읽기 전용·시간 상한·답 꼴(answer: 한 줄 + 근거 12줄) — 보장 항목을 같이 준다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import ask, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo); _, tasks = kitlib.all_tasks(repo, cfg)
s = ask.spec_text(cfg, "X-C1", tasks["X-C1"], 1, "does load() accept paths outside data/?", ["api/c1.py"], 10, "req/X-C1")
ok = all(x in s for x in ("# Investigation X-C1 q1", "## Question\ndoes load() accept", "- `api/c1.py`", "Read-only: do not edit, commit", "Time cap: 10 minutes",
                          "Line 1: `answer: <one line, at most 300 characters", "at most 12 lines of evidence", "- G1: 허용한 키만 받는다")) and len(s) < 1600
cfg["project"]["agent_lang"] = "ko"
k = ask.spec_text(cfg, "X-C1", tasks["X-C1"], 1, "q", [], 10, "req/X-C1")
sys.exit(0 if ok and "첫 줄: `답: <한 줄" in k and "# 조사 X-C1 q1" in k else 1)
PY
did=$(python3 -c "import json; print(json.load(open('orchestration/state/ask.json'))['runs'][0]['dispatch'])")
python3 - "$W" "$did" <<'PY'
import json, sys
W, did = sys.argv[1], sys.argv[2]
json.dump({"run_w3": [{"id": "msg_a1", "type": "worker_done", "subject": "ASK X-C1 q1", "read": 0, "created_at": "NOW",
                       "body": "answer: yes — load() joins the raw path without normalizing, so ../ escapes data/\napi/c1.py:10 — os.path.join(base, name)\napi/c1.py:14 — no realpath check",
                       "payload": json.dumps({"dispatchId": did, "outcome": "succeeded"})}]}, open(f"{W}/kf3-inbox.json", "w"))
PY
: > "$W/kf3-launch.log"
o=$($K5 python3 $T/advance.py 2>&1)
check "advance: 조사 워커의 답 한 줄을 [판단]으로 보이고 카드에 적는다 — 작업 전이·투입은 없다 · 근거는 파일로" bash -c 'grep -q "^\[판단\] X-C1: 조사 답(q1): yes — load() joins the raw path" <<<"$0" && grep -q "근거 orchestration/state/advance/X-C1.ask-q1.md" <<<"$0" && grep -q "코드를 직접 확인하지 않는다" <<<"$0" && ! grep -q "^\[자동\]" <<<"$0" && ! grep -q "dispatch.tsv에 없는" <<<"$0" && grep -A14 "id: X-C1" orchestration/tasks.yaml | grep -q "status: review" && grep -q "api/c1.py:14 — no realpath check" orchestration/state/advance/X-C1.ask-q1.md && python3 -c "
import yaml; c = yaml.safe_load(open(\"orchestration/state/cards/X-C1.yaml\", encoding=\"utf-8\"))
assert c[\"answers\"][-1][\"a\"].startswith(\"yes — load()\") and c[\"answers\"][-1][\"q\"].startswith(\"q1: load()\"), c.get(\"answers\")"' "$o"
o=$(python3 $T/digest.py X-C1 2>&1); o2=$(python3 $T/ask.py --list X-C1 2>&1)
check "digest <ID>: 카드에 조사 답이 한 줄로 보인다 · ask --list" bash -c 'grep -q "^  answer q1: load()가 data/ 밖 경로를 받는가.* → yes — load() joins" <<<"$0" && grep -q "^X-C1 q1 \[" <<<"$1" && grep -q "→ yes — load()" <<<"$1"' "$o" "$o2"
$K5 python3 $T/ask.py X-C1 '둘째 질문은 이것이다: 무엇이 저장되는가' --agent claude --model claude-test >/dev/null 2>&1
$K5 python3 $T/ask.py X-C1 '셋째 질문은 이것이다: 어디서 거부하는가' --agent claude --model claude-test >/dev/null 2>&1
o=$($K5 python3 $T/ask.py X-C1 '넷째 질문은 이것이다: 언제 닫는가' --agent claude --model claude-test 2>&1); rc=$?
o2=$($K5 python3 $T/ask.py X-NONE '없는 작업에 대한 질문이다' 2>&1); rc2=$?; o3=$($K5 python3 $T/ask.py X-C1 '짧다' 2>&1); rc3=$?
check "ask: 한 작업에 답을 기다리는 질문은 둘까지 · 없는 작업·빈 질문은 거절" bash -c 'test "$1" = 1 && grep -q "답을 기다리는 조사가 이미 2건이다(q2, q3)" <<<"$0" && test "$3" = 2 && grep -q "알 수 없는 작업 X-NONE" <<<"$2" && test "$5" = 2 && grep -q "질문이 비었다" <<<"$4"' "$o" "$rc" "$o2" "$rc2" "$o3" "$rc3"
python3 - "$W" <<'PY'
import json, sys, time
W = sys.argv[1]
did = next(r["dispatch"] for r in json.load(open("orchestration/state/ask.json"))["runs"] if r["n"] == 2)
old = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 3 * 3600))
p = "orchestration/state/dispatch.tsv"
rows = [ln.split("\t") for ln in open(p, encoding="utf-8").read().splitlines()]
for c in rows:
    if len(c) > 4 and c[2] == did:
        c[4] = old
open(p, "w", encoding="utf-8").write("\n".join("\t".join(c) for c in rows) + "\n")
json.dump([{"dispatchId": did, "state": "running", "liveness": "live", "terminal": "term_ask2", "terminalState": "active"}], open(f"{W}/kf3-workers.json", "w"))
PY
o=$($K5 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: 조사 워커는 '커밋 없음'으로 보지 않고, 시간 상한의 두 배를 넘겼을 때 '조사 시간 넘김'으로 알린다" bash -c 'grep -q "조사 시간 넘김 ASK X-C1 q2 (ctx_.*): 투입 .* (상한 10분) → worker-read" <<<"$0" && ! grep -q "커밋 없음 ASK" <<<"$0"' "$o"
echo '[]' > "$W/kf3-workers.json"
python3 - "$W" "$G" <<'PY'
import json, os, subprocess, sys, time
W, G = sys.argv[1], sys.argv[2]
p = f"{W}/kf5-ask1"
subprocess.run(["git", "-C", G, "worktree", "add", "-q", p, "-b", "ask-x-c1-q1", "req/X-C1"], capture_output=True)
did = json.load(open(f"{G}/orchestration/state/ask.json"))["runs"][0]["dispatch"]
json.dump([{"path": p, "branch": "ask-x-c1-q1", "isMainWorktree": False, "lastActivityAt": int((time.time() - 7200) * 1000)}], open(f"{W}/kf3-wts.json", "w"))
json.dump([{"dispatchId": did, "state": "succeeded", "terminalState": "released", "workspace": p, "taskTitle": "ASK X-C1 q1"}], open(f"{W}/kf3-workers.json", "w"))
PY
check "worktree_sweep: 끝난 조사 워커의 워크트리는 남길 것이 없다(지워도 됨) — '어느 작업 것인지 모른다'로 쌓이지 않는다" $K5 python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import worktree_sweep as ws, kitlib, status
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo); _, tasks = kitlib.all_tasks(repo, cfg)
wts, _ = ws.orca_worktrees(repo, cfg); workers, _ = status.all_workers("run_w3")
res = [(v, why, i["name"]) for v, why, i in ws.classify(repo, cfg, tasks, workers, wts)]
sys.exit(0 if res == [(ws.SAFE, "조사 워커(끝남 · 남길 것 없음)", "kf5-ask1")] else 1)
PY
git worktree remove --force "$W/kf5-ask1" 2>/dev/null; git branch -q -D ask-x-c1-q1 2>/dev/null; echo '[]' > "$W/kf3-wts.json"; echo '[]' > "$W/kf3-workers.json"; echo '{}' > "$W/kf3-inbox.json"

# ── 지킴이(PreToolUse 훅)
GD="$W/kf5-guard"; rm -rf "$GD"; mkdir -p "$GD"
gd() { TMPDIR="$GD" KIT_GUARD_ROLE="$1" python3 $T/guard.py --mode "${3:-warn}" <<<"$2"; }
o1=$(gd manager '{"session_id":"s1","tool_name":"Bash","tool_input":{"command":"git show origin/req/X-C1:api/c1.py | head -80"}}')
o2=$(gd manager '{"session_id":"s1","tool_name":"Bash","tool_input":{"command":"python3 orchestration/tools/digest.py X-C1 && git status --short && git diff --stat"}}')
o3=$(gd manager '{"session_id":"s1","tool_name":"Read","tool_input":{"file_path":"/r/docs/06_evidence/X-C1-RV/report.md"}}')
o4=$(gd manager '{"session_id":"s1","tool_name":"Bash","tool_input":{"command":"cat > orchestration/specs/X-C1.retry-r2.extra.md <<EOF\n기준\nEOF"}}')
o5=$(gd worker '{"session_id":"s2","tool_name":"Bash","tool_input":{"command":"git show origin/req/X-C1:api/c1.py"}}')
o6=$(gd manager '{"session_id":"s3","tool_name":"Bash","tool_input":{"command":"sed -n 1,52p .git/orca-kit/gate/logs/X-C1/test.log"}}' block)
check "guard: 매니저가 소스·보고서·시험 로그를 직접 읽거나 명세를 손으로 쓰려 하면 대신 쓸 명령을 알린다 — 요약 도구·git status는 조용히, 워커 세션은 조용히" bash -c 'python3 -c "
import json, sys
a, c, d, f = (json.loads(x)[\"hookSpecificOutput\"] for x in sys.argv[1:5])
assert a[\"hookEventName\"] == \"PreToolUse\" and \"does not read a file via git show\" in a[\"additionalContext\"] and \"advance.py --investigate\" in a[\"additionalContext\"], a
assert \"does not read that file directly\" in c[\"additionalContext\"], c
assert \"does not hand-write per-round spec\" in d[\"additionalContext\"] and \"--decide\" in d[\"additionalContext\"], d
assert f[\"permissionDecision\"] == \"deny\" and \"a report or test log\" in f[\"permissionDecisionReason\"], f
" "$0" "$2" "$3" "$5" && test -z "$1" && test -z "$4"' "$o1" "$o2" "$o3" "$o4" "$o5" "$o6"
gd manager '{"session_id":"s1","tool_name":"Bash","tool_input":{"command":"git grep -n load origin/req/X-C1"}}' >/dev/null
o=$(gd manager '{"session_id":"s1","tool_name":"Bash","tool_input":{"command":"git ls-tree -r origin/req/X-C1"}}')
check "guard: 같은 세션에서 네 번째부터는 짧게 알린다(알림도 문맥이다)" bash -c 'grep -q "kit guard: raw read #[0-9]* this session" <<<"$0" && test "${#0}" -lt 260' "$o"
python3 - "$GD" <<'PY'
import json, sys
d = sys.argv[1]
spec = "# 작업관리 세션(매니저) 운영 명세 — 데모\n" + "명세 본문 " * 80
open(f"{d}/mgr.jsonl", "w").write(json.dumps({"type": "attachment", "attachment": {"type": "x"}}) + "\n" + json.dumps({"type": "user", "message": {"role": "user", "content": spec}}) + "\n")
open(f"{d}/wrk.jsonl", "w").write(json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "You are a dispatched worker. " * 30}]}}) + "\n")
PY
o1=$(TMPDIR="$GD" python3 $T/guard.py <<<"{\"session_id\":\"t-mgr\",\"transcript_path\":\"$GD/mgr.jsonl\",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"cat src/app.py\"}}")
o2=$(TMPDIR="$GD" python3 $T/guard.py <<<"{\"session_id\":\"t-wrk\",\"transcript_path\":\"$GD/wrk.jsonl\",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"cat src/app.py\"}}")
o3=$(TMPDIR="$GD" python3 $T/guard.py <<<"{\"session_id\":\"t-none\",\"transcript_path\":\"$GD/none.jsonl\",\"tool_name\":\"Bash\",\"tool_input\":{\"command\":\"cat src/app.py\"}}")
check "guard: 세션 기록의 첫 글이 매니저 명세일 때만 건다(워커·기록 없음은 조용히) — 세션마다 한 번 보고 적어 둔다" bash -c 'grep -q "does not read source code" <<<"$0" && test -z "$1" && test -z "$2" && d=$(ls -d "$3"/kit-guard-*) && test "$(cat "$d/t-mgr")" = 1 && test "$(cat "$d/t-wrk")" = 0 && test ! -e "$d/t-none"' "$o1" "$o2" "$o3" "$GD"

# ── 하네스: 지킴이 훅 · 훅 주입 끄기 표식 · 측정
HH="$W/hh5"; rm -rf "$HH" "$W/kf5-wts" "$W/kf5-mixed"; mkdir -p "$HH/projects/p1" "$W/kf5-wts" "$W/kf5-mixed"
echo '{"enabledPlugins": {"a@m": true}, "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "/usr/bin/ai-memory hook session-start"}]}], "Stop": [{"hooks": [{"type": "command", "command": "orca agent-hook stop"}]}]}}' > "$HH/settings.json"
git worktree add -q "$W/kf5-wts/w1" -b kf5-w1 main 2>/dev/null; git worktree add -q "$W/kf5-mixed/w2" -b kf5-w2 main 2>/dev/null
git init -q "$W/kf5-mixed/other"   # 다른 저장소와 함께 쓰는 부모 폴더
cp orchestration/kit.yaml "$W/kf5-kit.pre"; rm -f .claude/settings.local.json .git/orca-kit/harness.json .ai-memory.toml
python3 - <<'PY'
import json, os
os.makedirs(".claude", exist_ok=True)
json.dump({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}], "Stop": [{"hooks": [{"type": "command", "command": "echo stop"}]}]}}, open(".claude/settings.local.json", "w"))
PY
python3 - "$HH" <<'PY'
import json, sys
h = sys.argv[1]
rows = [{"type": "attachment", "attachment": {"type": "hook_success", "hookEvent": "SessionStart", "hookName": "SessionStart:startup", "command": "/usr/bin/ai-memory hook session-start", "stdout": "x" * 1200}},
        {"type": "attachment", "attachment": {"type": "hook_additional_context", "hookEvent": "SessionStart", "hookName": "SessionStart", "content": ["y" * 800]}},
        {"type": "user", "message": {"role": "user", "content": "reply ok"}}]
open(f"{h}/projects/p1/sess-kf5-0001.jsonl", "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
PY
o=$(KIT_HARNESS_HOMES="$HH" KIT_HARNESS_MEASURE_CMD="echo '{\"session_id\": \"sess-kf5-0001\", \"usage\": {\"input_tokens\": 100, \"cache_creation_input_tokens\": 21000}}'" python3 $T/harness.py --keep none --measure 2>&1); rc=$?
check "harness --apply: 매니저 지킴이 훅을 건다(절대 경로 · --mode warn) — 사용자가 적은 훅은 그대로" bash -c 'test "$1" = 0 && grep -q "매니저 지킴이: warn" <<<"$0" && python3 -c "
import json, os
h = json.load(open(\".claude/settings.local.json\"))[\"hooks\"]
assert h[\"Stop\"] == [{\"hooks\": [{\"type\": \"command\", \"command\": \"echo stop\"}]}], h
pre = h[\"PreToolUse\"]; assert len(pre) == 2 and pre[0][\"hooks\"][0][\"command\"] == \"echo mine\", pre
g = pre[1]; assert g[\"matcher\"] == \"Bash|Read|Write|Edit\" and g[\"hooks\"][0][\"command\"].endswith(\"orchestration/tools/guard.py\\\" --mode warn\") and os.path.abspath(\"orchestration/tools/guard.py\") in g[\"hooks\"][0][\"command\"], g"' "$o" "$rc"
check "harness --apply: 세션 시작 때 글을 넣는 훅(ai-memory)의 끄기 표식을 메인 체크아웃과 이 저장소만의 워크트리 부모 폴더에 쓴다(다른 저장소와 함께 쓰는 폴더는 건드리지 않는다 · 커밋되지 않는다)" bash -c 'grep -q "훅 주입 끔(ai-memory): 표식 .ai-memory.toml 2곳에 새로 씀" <<<"$0" && grep -q "inject_on_session_start = false" .ai-memory.toml && grep -q "^consume = false" "$1/kf5-wts/.ai-memory.toml" && test ! -e "$1/kf5-mixed/.ai-memory.toml" && grep -qx ".ai-memory.toml" .git/info/exclude && test -z "$(git status --porcelain -- .ai-memory.toml)" && ! grep -q "capture" <(grep -v "^#" .ai-memory.toml)' "$o" "$W"
check "harness --measure: 세션 시작 때 훅이 넣은 글의 크기를 같이 보인다" bash -c 'grep -q "첫 호출 문맥(lean): 21.1k · 세션 시작 때 훅이 넣은 글 2000자(ai-memory 1200, additional_context 800)" <<<"$0"' "$o"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py 2>&1)
check "harness(상태): 깔린 훅 주인·표식 수·지킴이를 보인다" bash -c 'grep -q "훅 주입(세션 시작 때 글을 넣는 훅): 깔린 것 ai-memory · 끄기 표식 2곳" <<<"$0" && grep -q "매니저 지킴이(harness.guard): warn · 지금 적용 warn" <<<"$0"' "$o"
sedi 's/^    hooks: \[\] .*/    hooks: [ai-memory]/; s/^  guard: warn .*/  guard: "off"/' orchestration/kit.yaml
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --apply 2>&1)
check "harness.keep.hooks · guard: off — 이 도구가 쓴 표식과 지킴이 훅만 걷는다(사용자 훅은 그대로)" bash -c 'test ! -e .ai-memory.toml && test ! -e "$0/kf5-wts/.ai-memory.toml" && python3 -c "
import json; h = json.load(open(\".claude/settings.local.json\"))[\"hooks\"]
assert h[\"PreToolUse\"] == [{\"matcher\": \"Bash\", \"hooks\": [{\"type\": \"command\", \"command\": \"echo mine\"}]}] and \"Stop\" in h, h"' "$W"
cp "$W/kf5-kit.pre" orchestration/kit.yaml
printf '[project]\nname = "mine"\n' > .ai-memory.toml
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --apply 2>&1)
check "harness: 이미 있는 표식(사용자 것)은 덮어쓰지 않고, 끄기 설정이 없다고 알린다" bash -c 'grep -q "이미 있는 표식에 끄기 설정이 없다" <<<"$0" && grep -q "^name = \"mine\"" .ai-memory.toml && ! grep -q "inject_on_session_start" .ai-memory.toml' "$o"
o=$(KIT_HARNESS_HOMES="$HH" python3 $T/harness.py --off 2>&1)
check "harness --off: 표식·지킴이를 걷는다(사용자 표식·사용자 훅은 남는다)" bash -c 'grep -q "^name = \"mine\"" .ai-memory.toml && test ! -e "$0/kf5-wts/.ai-memory.toml" && python3 -c "
import json; d = json.load(open(\".claude/settings.local.json\")); assert list(d) == [\"hooks\"] and len(d[\"hooks\"][\"PreToolUse\"]) == 1, d"' "$W"
rm -f .ai-memory.toml .claude/settings.local.json .git/orca-kit/harness.json
git worktree remove --force "$W/kf5-wts/w1" 2>/dev/null; git worktree remove --force "$W/kf5-mixed/w2" 2>/dev/null; git branch -q -D kf5-w1 kf5-w2 2>/dev/null
python3 $T/harness.py --keep none >/dev/null 2>&1

# ── 회귀 신호: 직접 읽은 양 · 손으로 쓴 명세
KU5="$W/kf5-tr"; rm -rf "$KU5"; PD="$KU5/projects/$(python3 -c "import re,sys;print(re.sub(r'[^A-Za-z0-9]', '-', sys.argv[1]))" "$G")"; mkdir -p "$PD"
python3 - "$PD" <<'PY'
import json, sys, time
d = sys.argv[1]
ts = lambda off: time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - off))
rows = [{"type": "attachment", "attachment": {"type": "hook_success", "hookEvent": "SessionStart", "command": "ai-memory hook", "stdout": "z" * 3000}},
        {"type": "user", "timestamp": ts(1500), "message": {"role": "user", "content": "# 작업관리 세션(매니저) 운영 명세 — 데모\n" + "명세 " * 100 + "\nctx_mgr5"}}]
tools = [("Bash", {"command": "git show origin/req/X-C1:api/c1.py"}, 9000), ("Bash", {"command": "sed -n 1,80p .git/orca-kit/gate/logs/X-C1/test.log"}, 7000),
         ("Bash", {"command": "git show origin/req/X-C1-RV:docs/06_evidence/X-C1-RV/report.md"}, 8000), ("Bash", {"command": "python3 orchestration/tools/digest.py X-C1"}, 1200),
         ("Bash", {"command": "cat orchestration/state/handoff/manager.md"}, 2000), ("Bash", {"command": "git diff --stat main"}, 300),
         ("Write", {"file_path": "/r/orchestration/specs/X-C1.retry-r2.extra.md", "content": "c"}, 50),
         ("Bash", {"command": "cat > orchestration/specs/X-D1.retry-r3.extra.md <<EOF\nc\nEOF"}, 0), ("Edit", {"file_path": "/r/orchestration/specs/X-W1.extra.md"}, 50)]
ctx = 40000
for i, (name, inp, n) in enumerate(tools):
    ctx += 6000
    rows.append({"type": "assistant", "timestamp": ts(1400 - i * 60), "message": {"id": f"m{i}", "role": "assistant", "content": [{"type": "tool_use", "id": f"tu{i}", "name": name, "input": inp}],
                                                                              "usage": {"input_tokens": 10, "cache_read_input_tokens": ctx - 10}}})
    rows.append({"type": "user", "timestamp": ts(1390 - i * 60), "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"tu{i}", "content": "x" * n}]}})
open(f"{d}/bbbb2222-mgr.jsonl", "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
PY
cp orchestration/kit.yaml "$W/kf5-kit.pre2"
grep -q '^  manager_dispatch:' orchestration/kit.yaml && sedi 's/^  manager_dispatch: .*/  manager_dispatch: "ctx_mgr5"/' orchestration/kit.yaml || sedi 's/^  work_run: "run_w3"/  work_run: "run_w3"\n  manager_dispatch: "ctx_mgr5"/' orchestration/kit.yaml
K6="$K5 KIT_TRANSCRIPT_DIRS=$KU5"
check "usage.growth: 요약 도구 밖에서 읽은 글(소스·시험 로그·보고서 전문)과 손으로 쓴 명세 파일을 센다 — digest·인계 메모·--stat은 세지 않는다" python3 - "$PD/bbbb2222-mgr.jsonl" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import usage
g = usage.growth(sys.argv[1])
sys.exit(0 if (g["raw"], g["raw_n"], g["wrote"]) == (24000, 3, 3) and 300 < g["sent"] < 800 and usage.hook_injection(sys.argv[1]) == (3000, {"ai-memory": 3000}) else 1)
PY
o=$($K6 python3 $T/status.py --stall --no-read 2>&1)
check "정지 점검: '매니저 직접 조사' — 읽은 양·손으로 쓴 명세 수와 대신 쓸 명령(조사 워커)을 알린다" bash -c 'grep -q "매니저 직접 조사(세션 bbbb2222): 요약 도구 밖에서 읽은 글 24천 자(3회) · 손으로 쓴 명세 3개 → 매니저는 소스·시험 로그·보고서 전문을 읽지 않는다" <<<"$0" && grep -q "advance.py --investigate <ID>" <<<"$0"' "$o"
sedi 's/^  manager_raw_warn_k: 20 .*/  manager_raw_warn_k: 0/' orchestration/kit.yaml
o=$($K6 python3 $T/status.py --stall --no-read 2>&1)
check "status.manager_raw_warn_k: 0이면 알리지 않는다" bash -c '! grep -q "매니저 직접 조사" <<<"$0"' "$o"
sedi 's/^  manager_raw_warn_k: 0/  manager_raw_warn_k: 20/' orchestration/kit.yaml
o=$($K6 python3 $T/handoff.py --note '시험' --commit --no-orca 2>&1); o2=$($K6 python3 $T/status.py --no-read 2>&1)
check "handoff·현황: 교체 기록에 직접 읽은 양·손으로 쓴 명세 수·시작 훅 크기를 남기고 보인다(판마다 견주는 회귀 신호)" bash -c 'grep -q "이 매니저의 문맥: .* · 직접 읽기 24천 자(3회) · 손으로 쓴 명세 3개" <<<"$0" && tail -1 orchestration/state/manager_ctx.tsv | grep -Eq "	24000	3	3000	[0-9]+	\[.*\]$" && grep -q "^## 매니저 문맥(최근 교체): .*직접 읽기 24천 자 · 손으로 쓴 명세 3 · 시작 훅 3.0천 자" <<<"$1"' "$o" "$o2"
cp "$W/kf5-kit.pre2" orchestration/kit.yaml

# ── KF-44·45: 업그레이드와 도는 도구의 잠금
LD="$(cd "$(git rev-parse --git-common-dir)" && pwd)/orca-kit/locks"; mkdir -p "$LD"; rm -f "$LD"/upgrade.pending "$LD"/run.[0-9]*
sleep 300 & SP=$!
printf '{"pid": %s, "ts": %s}' "$SP" "$(date +%s)" > "$LD/upgrade.pending"
echo '{}' > "$W/kf3-inbox.json"
o=$($K5 KIT_RUN_WAIT=0 python3 $T/advance.py --tick 2>&1); rc=$?
o2=$($K5 KIT_RUN_WAIT=0 python3 $T/gate.py --check X-C1 2>&1); rc2=$?
o3=$($K5 KIT_RUN_WAIT=0 KIT_RUN_LOCKED=1 python3 $T/advance.py 2>&1); rc3=$?
o4=$($K5 KIT_RUN_WAIT=0 python3 $T/advance.py --dry-run 2>&1); rc4=$?
check "업그레이드가 돌거나 기다리는 중이면 advance --tick은 그 바퀴를 건너뛰고(0), gate는 돌지 않는다(2) — 부모의 잠금 아래 자식과 미리 보기는 그대로 돈다" bash -c 'test "$1" = 0 && grep -q "^\[참고\] 키트 업그레이드가 돌고 있다(pid $8) — advance는 끝난 뒤에 돈다. 판이 섞이지 않게 이번에는 돌리지 않는다" <<<"$0" && ! grep -q "정지 점검" <<<"$0" && test "$3" = 2 && grep -q "키트 업그레이드가 돌고 있다" <<<"$2" && test "$5" = 0 && ! grep -q "업그레이드" <<<"$4" && test "$7" = 0 && ! grep -q "업그레이드" <<<"$6"' "$o" "$rc" "$o2" "$rc2" "$o3" "$rc3" "$o4" "$rc4" "$SP"
kill "$SP" 2>/dev/null; wait "$SP" 2>/dev/null
o=$($K5 KIT_RUN_WAIT=0 python3 $T/advance.py 2>&1); rc=$?
check "죽은 업그레이드가 남긴 표식은 무시하고 치운다" bash -c 'test "$1" = 0 && ! grep -q "업그레이드" <<<"$0" && test ! -e "$2/upgrade.pending"' "$o" "$rc" "$LD"
python3 - <<'PY' &
import sys, time; sys.path.insert(0, "orchestration/tools")
import kitlib
with kitlib.run_guard(".", "holdtest"):
    time.sleep(4)
PY
HP=$!; for i in 1 2 3 4 5 6 7 8 9 10; do ls "$LD"/run.[0-9]* >/dev/null 2>&1 && break; python3 -c "import time; time.sleep(0.2)"; done
cp orchestration/tools/status.py "$W/kf5-status.keep"; echo '# 사용자 변경 없음: 키트 판과 다르게 만들어 upgrade가 바꿀 것을 만든다' >/dev/null
h0=$(git hash-object orchestration/tools/howto.py); printf '\n# kf5 drift\n' >> "$K/tools/howto.py"; git -C "$K" commit -qam "kf5 drift" 2>/dev/null
o=$($KIT upgrade --target "$G" --apply --summary --wait 0 2>&1); rc=$?
check "upgrade --apply: 키트 도구가 돌고 있으면 기다린 뒤에도 못 쥐면 적용하지 않고 무엇이 도는지 알린다(아무것도 바꾸지 않는다)" bash -c 'test "$1" != 0 && grep -q "키트 도구가 돌고 있어 적용하지 않았다: holdtest(pid " <<<"$0" && grep -q "아무것도 바꾸지 않았다" <<<"$0" && test "$(git hash-object orchestration/tools/howto.py)" = "$2" && test ! -e "$3/upgrade.pending"' "$o" "$rc" "$h0" "$LD"
o=$($KIT upgrade --target "$G" --apply --summary --wait 30 2>&1); rc=$?
wait "$HP" 2>/dev/null
check "upgrade --apply --wait: 도는 도구가 끝나기를 기다렸다가 적용한다 · 끝나면 표식을 치운다" bash -c 'test "$1" = 0 && grep -q "도는 키트 도구를 기다린다(holdtest(pid " <<<"$0" && grep -q "적용 완료" <<<"$0" && grep -q "^# kf5 drift" orchestration/tools/howto.py && test ! -e "$2/upgrade.pending" && ! ls "$2"/run.[0-9]* >/dev/null 2>&1' "$o" "$rc" "$LD"
check "write_atomic: 제자리에 덮어쓰지 않고 바꿔 끼운다 — 열어 둔 옛 파일은 옛 내용 그대로(bash가 읽던 스크립트가 바뀌지 않는다), 실행 권한 유지" python3 - "$K" "$W" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("kitpy", sys.argv[1] + "/skills/orca-orchestration-kit/scripts/kit.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
p = sys.argv[2] + "/kf5-atomic.sh"
open(p, "w").write("echo old\n"); os.chmod(p, 0o755)
fh = open(p); ino = os.stat(p).st_ino
m.write_atomic(p, "echo new\n")
ok = fh.read() == "echo old\n" and open(p).read() == "echo new\n" and os.stat(p).st_ino != ino and os.stat(p).st_mode & 0o777 == 0o755 and not os.path.exists(p + ".kit-tmp")
m.write_atomic(p, "echo x\n", "644")
sys.exit(0 if ok and os.stat(p).st_mode & 0o777 == 0o644 else 1)
PY
check "gate.clean_tail: 시험 요약이 '통과만'으로 끝났을 때만 참(뒤에 다른 단계 출력이 이어지거나 실패·오류가 있으면 거짓)" python3 - <<'PY'
import sys, tempfile, os
sys.path.insert(0, "orchestration/tools")
import gate
def w(t):
    f = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False); f.write(t); f.close(); return f.name
a = w("tests/test_a.py ....\n=========== 585 passed in 301.2s (0:05:01) ===========\n\n[run_logged] 실행 중 최대 load average(1분) 3.1 · 코어 8 · 시작할 때 1.0\n")
b = w("=========== 585 passed in 301.2s ===========\nrunning mypy\nsrc/a.py:3: error: bad type\nFound 1 error in 1 file\nmore\nlines\nhere\n")
c = w("=========== 1 failed, 584 passed in 301.2s ===========\n")
d = w("=========== 584 passed, 2 errors in 301.2s ===========\n")
r = [gate.clean_tail(x) for x in (a, b, c, d)]
for x in (a, b, c, d): os.unlink(x)
sys.exit(0 if r == [True, False, False, False] else 1)
PY
# ── KF-48: 기록은 도구가 쓴다(의사결정기록 · 추적표 · 작업의 목록 칸) · 도구 입력 크기
git add -A docs orchestration >/dev/null 2>&1; git commit -qm "kf5 base" >/dev/null 2>&1
o=$(python3 $T/rec.py decide '입력은 허용한 키만 받고 나머지는 거부한다' --task X-C1 --dry-run 2>&1); n0=$(grep -c "^| D-" docs/07_process/02_의사결정기록_*.md)
o2=$(python3 $T/rec.py decide '입력은 허용한 키만 받고 | 나머지는 거부한다' --task X-C1 --commit 2>&1); rc2=$?
check "rec decide: 번호를 매겨 의사결정기록에 행을 더한다(문서를 열지 않는다) — dry-run은 쓰지 않는다 · 카드에도 한 줄 · --commit은 그 문서만" bash -c 'grep -q "^(dry-run) .*| D-09 | \[X-C1\] 입력은 허용한 키만" <<<"$0" && test "$1" = 2 && test "$3" = 0 && grep -q "^D-09 기록: 02_의사결정기록_.* · 커밋 — 문서를 열어 확인하지 않는다(look.py D-09)" <<<"$2" && grep -q "^| D-09 | \[X-C1\] 입력은 허용한 키만 받고 \\\\| 나머지는 거부한다 | 매니저 |$" docs/07_process/02_의사결정기록_*.md && grep -q "D-09 입력은 허용한 키만" orchestration/state/cards/X-C1.yaml && git log -1 --format=%s | grep -q "^\[X-C1\] 의사결정기록 D-09$" && test "$(git show --stat --format= HEAD | grep -c "|")" = 1' "$o" "$n0" "$o2" "$rc2"
check "rec decide: 표준 양식(개정이력 · 상태 열)에서는 판을 올리고 뒤집힌 결정을 '대체됨'으로 바꾼다 — 같은 날의 결정은 개정이력 한 줄에 잇는다" python3 - "$K" "$W" <<'PY'
import os, re, sys, time
sys.path.insert(0, "orchestration/tools")
import rec
d = sys.argv[2] + "/kf5-rec"; os.makedirs(d + "/docs/07_process", exist_ok=True); os.makedirs(d + "/orchestration/state", exist_ok=True)
src = open(sys.argv[1] + "/templates/docs/process/02_의사결정기록_YYYYMMDD.md", encoding="utf-8").read().replace("{{TODAY}}", "2026-01-01")
f = d + "/docs/07_process/02_의사결정기록_20260101.md"; open(f, "w", encoding="utf-8").write(src)
r1 = rec.decide(d, {}, "API 오류는 사유 코드만 돌려준다", area="인터페이스", by="사용자", why="정보 노출", supersede="D-01")
r2 = rec.decide(d, {}, "둘째 결정은 이것이다")
t = open(f, encoding="utf-8").read(); today = time.strftime("%Y-%m-%d")
ok = (r1[0] == 0 and r2[0] == 0 and f"| D-02 | {today} | 인터페이스 | API 오류는 사유 코드만 돌려준다 | - | 사용자 | 정보 노출 | - | 유효 |" in t
      and re.search(r"^\| D-01 \|.*\| 대체됨\(D-02\) \|$", t, re.M) and f"| v1.1 | {today} | D-02, D-03 추가 | 사용자 |" in t and "v1.2" not in t
      and t.index("| D-03 |") < t.index("영역 예:") and rec.decide(d, {}, "짧다")[0] == 2)
sys.exit(0 if ok else 1)
PY
o=$(python3 $T/rec.py rtm R-API-001 --mark partial --limit '모의 입력으로만 확인' 2>&1); o2=$(python3 $T/rec.py rtm R-NONE-1 --mark pass 2>&1); rc2=$?; o3=$(python3 $T/rec.py rtm R-API-001 --mark pass --stage 없는열 2>&1); rc3=$?
check "rec rtm: 추적표의 그 요구 행에서 검증 단계 칸만 바꾼다(열은 머리 줄 이름으로 찾는다) — 없는 식별자·없는 열은 바꾸지 않고 알린다" bash -c 'grep -q "^R-API-001: ① - → ◐ · 한계는 개정이력 줄에 적었다" <<<"$0" && grep -q "^| R-API-001 | (요구 요약) | 시험 | api/ |  | ◐ | - | - | - |$" docs/01_requirements/01_요구사항추적표_*.md && grep -q "^| v1.1 | .* | R-API-001 ① ◐ — 모의 입력으로만 확인 | 매니저 |$" docs/01_requirements/01_요구사항추적표_*.md && test "$1" = 1 && grep -q "그 식별자의 행이 없다" <<<"$2" && test "$3" = 1 && grep -q "추적표에 .없는열. 열이 없다(열: 식별자 · " <<<"$4" && grep -q "^| R-WEB-001 | (요구 요약) | 시험 | web/ | | - | - | - | - |$" docs/01_requirements/01_요구사항추적표_*.md' "$o" "$rc2" "$o2" "$rc3" "$o3"
check "병합 관문의 추적표 갱신: 그 요구의 작업이 모두 merged이고 남은 한계가 없으면 ●, 아니면 ◐ — 이미 ●·✕인 칸은 그대로 · off면 하지 않는다 · 그 문서만 커밋" python3 - <<'PY'
import glob, subprocess, sys
sys.path.insert(0, "orchestration/tools")
import rec, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
f = glob.glob("docs/01_requirements/01_요구사항추적표_*.md")[0]
row = lambda r: next(ln for ln in open(f, encoding="utf-8") if ln.startswith(f"| {r} |"))
T = lambda st2: {"X-C1": {"id": "X-C1", "reqs": ["R-API-001"], "status": "merged"}, "X-D1": {"id": "X-D1", "reqs": ["R-API-001", "R-WEB-001"], "status": st2}}
a = rec.rtm_on_merge(repo, cfg, "X-D1", T("merged"))          # X-C1의 카드와 무관: X-D1 카드에 남은 것이 없고 모두 merged → ●
ok = a[0].startswith("[자동] 추적표 R-API-001: ① ◐ → ●") and a[1].startswith("[자동] 추적표 R-WEB-001: ① - → ●") and "| ● | - | - | - |" in row("R-API-001")
ok = ok and subprocess.run(["git", "status", "--porcelain", "--", "docs"], capture_output=True, text=True).stdout.strip() == ""
b = rec.rtm_on_merge(repo, cfg, "X-C1", T("running"))        # 이미 ● → 그대로
ok = ok and "그대로(이미 판정된 칸은 자동으로 바꾸지 않는다)" in b[0]
rec.rtm(repo, cfg, "R-WEB-001", "none")
c = rec.rtm_on_merge(repo, cfg, "X-D1", {**T("merged"), "X-E1": {"id": "X-E1", "reqs": ["R-WEB-001"], "status": "running"}})
ok = ok and any("R-WEB-001: ① - → ◐" in x for x in c) and "남은 작업 X-E1" in open(f, encoding="utf-8").read()
cfg.setdefault("flow", {})["rtm_on_merge"] = False
ok = ok and rec.rtm_on_merge(repo, cfg, "X-D1", T("merged")) == [] and rec.rtm_on_merge(repo, {}, "X-NOREQ", {"X-NOREQ": {"id": "X-NOREQ"}}) == []
sys.exit(0 if ok else 1)
PY
git add -A docs >/dev/null 2>&1; git commit -qm "kf5 docs" >/dev/null 2>&1
o1=$(python3 $T/task_status.py X-C1 --add guarantees X-D1 2>&1); r1=$?; o2=$(python3 $T/task_status.py X-C1 --add deps X-NOPE 2>&1); r2=$?
o3=$(python3 $T/task_status.py X-C1 --add deps X-D1 --add guarantees 'G9: 경로는 data/ 아래만 받는다' 2>&1); r3=$?
o4=$(python3 $T/task_status.py X-D1 --add deps X-C1 2>&1); r4=$?; o5=$(python3 $T/task_status.py X-C1 --rm guarantees 'G9:' --rm deps X-D1 2>&1); r5=$?
o6=$(python3 $T/task_status.py X-C1 --rm guarantees '없는 문구' 2>&1); r6=$?
check "task_status --add/--rm: 작업의 선행·보장을 검증한 뒤에 쓴다 — 문구 칸에 작업 ID · 없는 선행 · 순환 · 맞는 항목 없음은 거절(파일 그대로)" bash -c 'test "$1" = 1 && grep -q "X-D1.은(는) 작업 ID다 — 선행 작업이면 --add deps X-D1" <<<"$0" && test "$3" = 1 && grep -q "없는 작업 ID다" <<<"$2" && test "$5" = 0 && grep -q "^X-C1: deps +1 · guarantees +1 → deps 1개 · guarantees 3개" <<<"$4" && test "$7" = 1 && grep -q "순환 의존: " <<<"$6" && test "$9" = 0 && grep -q "^X-C1: guarantees -1 · deps -1" <<<"$8" && test "${11}" = 1 && grep -q "맞는 항목이 0개다 — 바꾸지 않았다" <<<"${10}" && python3 -c "
import sys; sys.path.insert(0, \"orchestration/tools\"); import kitlib
t = kitlib.all_tasks(kitlib.repo_root(), kitlib.load_config(kitlib.repo_root()))[1][\"X-C1\"]
assert kitlib.as_list(t.get(\"guarantees\")) == [\"허용한 키만 받는다\", \"오류는 사유만 알린다\"] and not kitlib.as_list(t.get(\"deps\")), t" && python3 orchestration/tools/validate_dag.py 2>&1 | grep -q "오류 0"' "$o1" "$r1" "$o2" "$r2" "$o3" "$r3" "$o4" "$r4" "$o5" "$r5" "$o6" "$r6"
o=$(TMPDIR="$GD" KIT_GUARD_ROLE=manager python3 $T/guard.py <<<'{"session_id":"s9","tool_name":"Edit","tool_input":{"file_path":"/r/orchestration/tasks.yaml"}}')
o2=$(TMPDIR="$GD" KIT_GUARD_ROLE=manager python3 $T/guard.py <<<'{"session_id":"s9","tool_name":"Edit","tool_input":{"file_path":"/r/docs/07_process/02_의사결정기록_20260101.md"}}')
check "guard: 매니저가 tasks.yaml·추적표·의사결정기록을 손으로 고치려 하면 쓰기 도구를 알린다" bash -c 'grep -q "does not open tasks.yaml" <<<"$0" && grep -q -- "--add|--rm <field>" <<<"$0" && grep -q "does not hand-edit" <<<"$1" && grep -q "rec.py decide" <<<"$1"' "$o" "$o2"
echo "[kf6] v0.30 배경 관문·사전 시험(KF-52) · 일시 용량 오류(KF-49) · 회차 상한(KF-50) · 추적표 한계만 바꾸기"
G="$W/kf3"; cd "$G"; T=orchestration/tools
K6="$K5 KIT_RUN_WAIT=5 KIT_GATE_SYNC= KIT_GATE_ROOT=$W/kf6-gate KIT_GATE_PARALLEL=1"   # 동시 실행은 [kf7]에서 본다
# 투입은 대역으로(무엇을 투입하려 했는지만 적는다. 끝에서 진짜로 되돌린다)
cat > orchestration/tools/launch.sh <<'SH'
#!/usr/bin/env bash
for last; do :; done
echo "$*" >> "${KF3_LAUNCH_LOG:-/dev/null}"; echo "[$last]"; echo "  투입됨"
SH
chmod +x orchestration/tools/launch.sh
check "init: kit.yaml에 새 키(gate_background · jobs · max_rounds · transient · tick.max_minutes · tick_warn_min) · jobs.py 설치 · transient.json은 커밋하지 않는다" bash -c 'f=orchestration/kit.yaml; grep -q "^  gate_background: true" $f && grep -q "^    unclaimed_minutes: 15" $f && grep -q "^    followup: 3" $f && grep -q "^    backoff_s: 60" $f && grep -q "^    max_minutes: 5" $f && grep -q "^  tick_warn_min: 10" $f && test -x orchestration/tools/jobs.py && git check-ignore -q orchestration/state/transient.json'
check "MANAGER.md·절차: 배경 관문(기다리지 않는다) · 회차 상한(--accept | --decide --narrow) · 일시 오류 — 명세는 8천 자 안" bash -c 'f=orchestration/sessions/MANAGER.md; grep -q "병합 관문·사전 시험은 배경에서 돈다" $f && grep -q "advance.py --accept <ID> --limits" $f && grep -q "advance.py --decide <ID> --narrow" $f && grep -q "일시 오류" $f && test "$(python3 -c "print(len(open(\"$f\", encoding=\"utf-8\").read()))")" -le 8000 && grep -q "배경 결과 미수령" orchestration/sessions/procedures/stall.md && grep -q "용량 오류 반복" orchestration/sessions/procedures/stall.md && grep -q "jobs.py --drop" orchestration/sessions/procedures/manager-ops.md && grep -q "회차 상한. 질문이 오면" orchestration/sessions/MASTER.md'

# ── KF-52: 병합 관문·사전 시험을 배경 줄에서
printf '#!/bin/sh\n# 시험 대역: 브랜치에 FAIL_ME가 있으면 떨어진다\nif [ -f FAIL_ME ]; then echo "1 failed, 2 passed in 0.10s"; exit 1; fi\necho "3 passed in 0.10s"\n' > "$W/kf6-test.sh"
python3 - "$W" <<'PY'
import re, sys
p = "orchestration/kit.yaml"; s = open(p, encoding="utf-8").read()
s = re.sub(r"(?m)^  build_cmd:.*$", '  build_cmd: ""', s)
s = re.sub(r"(?m)^  test_cmd:.*$", f'  test_cmd: "sh {sys.argv[1]}/kf6-test.sh"', s)
s = re.sub(r"(?m)^  test_before_review:.*$", "  test_before_review: true", s)
open(p, "w", encoding="utf-8").write(s)
PY
cat >> orchestration/tasks.yaml <<'YAML'
- id: X-B1
  title: 배경 사전 시험(통과)
  layer: L2
  module: api
  branch: req/X-B1
  base: int/api
  deps: []
  write_scope: [api/b1.py]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: running
- id: X-B2
  title: 배경 사전 시험(실패)
  layer: L2
  module: api
  branch: req/X-B2
  base: int/api
  deps: []
  write_scope: [api/b2.py, FAIL_ME]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: running
- id: X-B3
  title: 배경 병합 관문
  layer: L2
  module: api
  branch: req/X-B3
  base: int/api
  deps: []
  write_scope: [api/b3.py]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: review
- id: X-R1b
  title: 회차 상한 시험(후속 작업)
  layer: L2
  module: api
  branch: req/X-R1b
  base: int/api
  deps: []
  reqs: [R-WEB-001]
  write_scope: [api/r1.py]
  acceptance: [동작한다]
  guarantees: [문자열 입력만 받는다, 그 밖은 거부한다]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: review
- id: X-R2b
  title: 보장 축소 시험
  layer: L2
  module: api
  branch: req/X-R2b
  base: int/api
  deps: []
  write_scope: [api/r2.py]
  acceptance: [동작한다]
  guarantees: [문자열 입력만 받는다]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: review
  hold: "회차 상한: 검토 3회(상한 3)"
- id: X-T1
  title: 일시 오류 시험
  layer: L2
  module: api
  branch: req/X-T1
  base: int/api
  deps: []
  write_scope: [api/t1.py]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: grok
  model: grok-test
  status: running
YAML
git worktree add -q "$W/kf6-wt" -b req/X-B1 int/api 2>/dev/null
for b in B1 B2 B3 R1b R2b T1; do
  low=$(printf '%s' "$b" | tr 'A-Z' 'a-z')
  (cd "$W/kf6-wt" && { [ "$b" = B1 ] || git checkout -q -b "req/X-$b" int/api; } && mkdir -p api && echo "x = 1" > "api/$low.py" && { [ "$b" != B2 ] || : > FAIL_ME; } && git add -A && git commit -qm "[X-$b] impl")
done
git worktree remove --force "$W/kf6-wt" 2>/dev/null
git add -A orchestration >/dev/null 2>&1; git commit -qm "kf6 setup" >/dev/null 2>&1
D3 "X-B1" ctx_b1_new "$(ago 900)"; D3 "X-B2" ctx_b2_new "$(ago 890)"; D3 "X-B3" ctx_b3_new "$(ago 1800)"; D3 "X-B3-RV" ctx_b3_rv1 "$(ago 600)"
python3 - "$W" <<'PY'
import json, sys
W = sys.argv[1]
done = lambda mid, subj, body, did: {"id": mid, "type": "worker_done", "subject": subj, "body": body, "read": 0, "created_at": "NOW", "payload": json.dumps({"dispatchId": did, "outcome": "succeeded"})}
json.dump({"run_w3": [done("msg_b1", "X-B1", "result: pass\nreport docs/06_evidence/X-B1/report.md", "ctx_b1_new"),
                      done("msg_b2", "X-B2", "result: pass\nreport docs/06_evidence/X-B2/report.md", "ctx_b2_new"),
                      done("msg_b3", "X-B3-RV", "verdict: pass · H 0 · M 0", "ctx_b3_rv1")]}, open(f"{W}/kf3-inbox.json", "w"))
json.dump([], open(f"{W}/kf3-workers.json", "w"))
PY
: > "$W/kf3-launch.log"; : > "$W/kf3.log"
o=$($K6 python3 $T/advance.py --dry-run 2>&1)
check "advance --dry-run: 배경 줄에 넣지 않는다(할 일만 보인다)" bash -c 'grep -q "^\[자동\] X-B1: 구현 통과 → 검토 전에 사전 시험(gate.py --check)" <<<"$0" && python3 orchestration/tools/jobs.py | grep -q "^배경 작업 없음"' "$o"
# v0.32.2(다른 현장 KF-07): 보류된 작업은 검토를 통과해도 병합 관문에 세우지 않는다
cp orchestration/tasks.yaml "$W/kf9-tasks.pre-hold"
python3 $T/task_status.py X-B3 --hold 'merge after X-G1' >/dev/null 2>&1
o=$($K6 python3 $T/advance.py --dry-run 2>&1)
python3 $T/task_status.py X-B3 --unhold >/dev/null 2>&1
check "advance: 보류(hold)된 작업은 검토 통과여도 병합 관문에 세우지 않고 [판단]으로 알린다 — 다른 작업은 그대로" bash -c 'grep -q "^\[판단\] X-B3: 검토 통과(실적 pass) → 보류 중(hold: merge after X-G1)이라 병합 관문을 내지 않았다. 보류를 풀고 python3 orchestration/tools/jobs.py --requeue X-B3 gate" <<<"$0" && ! grep -q "X-B3: .*병합 관문(gate.py\|X-B3: .*관문을 배경" <<<"$0" && grep -q "^\[자동\] X-B1: 구현 통과" <<<"$0" && ! grep -q "hold" <(grep -A14 "id: X-B3" orchestration/tasks.yaml)' "$o"
t0=$(date +%s); o=$($K6 python3 $T/advance.py 2>&1); rc=$?; t1=$(date +%s)
check "advance: 사전 시험·병합 관문을 배경 줄에 맡기고 기다리지 않는다 — 검토는 아직 내지 않고, 그 보고는 처리했다고 적지 않는다(다음 실행이 다시 본다)" bash -c 'test "$1" = 0 && grep -q "^\[자동\] X-B1: 구현 통과 → 사전 시험을 배경에 맡겼다" <<<"$0" && grep -q "^\[자동\] X-B2: 구현 통과 → 사전 시험을 배경에 맡겼다" <<<"$0" && grep -q "^\[자동\] X-B3: 검토 통과(실적 pass) → 병합 관문을 배경에 맡겼다" <<<"$0" && grep -q "^\[참고\] 배경 작업: " <<<"$0" && ! grep -q -- "--review" "$2" && python3 -c "
import json; p = json.load(open(\"orchestration/state/advance.json\"))[\"processed\"]
assert \"msg_b3\" in p and \"msg_b1\" not in p and \"msg_b2\" not in p, p"' "$o" "$rc" "$W/kf3-launch.log"
python3 - <<'PY'
import json, subprocess, sys, time
for _ in range(240):      # 실행기가 셋을 끝낼 때까지(최대 60초)
    it = json.loads(subprocess.run([sys.executable, "orchestration/tools/jobs.py", "--json"], capture_output=True, text=True).stdout or "{}").get("items") or []
    if len(it) == 3 and all(j.get("state") == "done" for j in it):
        break
    time.sleep(0.25)
PY
check "배경 실행기(동시 실행 1): 하나씩, 관문을 사전 시험보다 먼저 돌리고 결과(rc)를 줄에 남긴다 — 끝나면 작업 Run에 깨우는 메일" python3 - "$W/kf3.log" <<'PY'
import json, subprocess, sys
snap = json.loads(subprocess.run([sys.executable, "orchestration/tools/jobs.py", "--json"], capture_output=True, text=True).stdout)
it = {j["tid"]: j for j in snap["items"]}
assert set(it) == {"X-B1", "X-B2", "X-B3"} and all(j["state"] == "done" for j in it.values()), snap
assert (it["X-B3"]["rc"], it["X-B1"]["rc"], it["X-B2"]["rc"]) == (0, 0, 1), [(k, v.get("rc")) for k, v in it.items()]
assert it["X-B3"]["started"] <= it["X-B1"]["started"] <= it["X-B2"]["started"], it
assert it["X-B3"]["ended"] <= it["X-B1"]["started"] + 0.5, "겹쳐 돌았다"
log = open(sys.argv[1], encoding="utf-8").read()
assert "orchestration send --to run:run_w3 --type status --subject background job done: " in log, log[-600:]
assert not snap["runner"], snap
PY
o=$(python3 $T/jobs.py 2>&1); o2=$($K6 python3 $T/status.py --no-orca 2>&1)
check "jobs.py · status: 받지 않은 결과를 보인다(다음 advance가 받는다)" bash -c 'grep -q "^관문 X-B3: 끝남 rc 0 · .*다음 advance가 받는다" <<<"$0" && grep -q "^사전 시험 X-B2: 끝남 rc 1" <<<"$0" && grep -q "^- 배경 작업 받지 않은 결과 3(" <<<"$1"' "$o" "$o2"
: > "$W/kf3-launch.log"
o=$($K6 python3 $T/advance.py 2>&1); rc=$?
check "다음 advance: 배경 결과를 받아 잇는다 — 관문 통과 → merged, 사전 시험 통과 → 검토 투입, 실패 → 검토 없이 보완 투입 · 줄은 빈다" bash -c 'test "$1" = 0 && grep -q "^\[자동\] X-B3: 검토 통과(실적 pass) → 병합 관문 통과 · status merged: " <<<"$0" && grep -q "^\[자동\] X-B1: 구현 통과 → status review · 검토 투입" <<<"$0" && grep -q "^\[자동\] X-B2: 구현 통과 보고 → 사전 시험 실패 → 검토 없이 보완 투입 --suffix r1" <<<"$0" && grep -qx -- "--review X-B1" "$2" && grep -qx -- "--retry orchestration/state/advance/X-B2.pretest-r1.md --suffix r1 X-B2" "$2" && grep -A14 "id: X-B3" orchestration/tasks.yaml | grep -q "status: merged" && grep -A14 "id: X-B1" orchestration/tasks.yaml | grep -q "status: review" && python3 orchestration/tools/jobs.py | grep -q "^배경 작업 없음" && ! grep -q "배경 작업:" <<<"$0" && python3 -c "
import json; p = json.load(open(\"orchestration/state/advance.json\"))[\"processed\"]
assert \"msg_b1\" in p and \"msg_b2\" in p, p"' "$o" "$rc" "$W/kf3-launch.log"
check "배경 관문도 통합 브랜치에 실제로 합친다(req/X-B3 → int/api)" bash -c 'git merge-base --is-ancestor req/X-B3 int/api && ! git merge-base --is-ancestor req/X-B1 int/api'
# 한 실행의 시간 상한: 넘기면 남은 보고는 다음 실행으로(처리했다고 적지 않는다)
python3 - "$W" <<'PY'
import json, sys
W = sys.argv[1]
done = lambda mid, did: {"id": mid, "type": "worker_done", "subject": "?", "body": "result: pass", "read": 0, "created_at": "NOW", "payload": json.dumps({"dispatchId": did, "outcome": "succeeded"})}
json.dump({"run_w3": [done("msg_u1", "ctx_unknown1"), done("msg_u2", "ctx_unknown2")]}, open(f"{W}/kf3-inbox.json", "w"))
PY
sedi 's/^    max_minutes: 5 /    max_minutes: 0.00001 /' orchestration/kit.yaml
o=$($K6 python3 $T/advance.py 2>&1)
sedi 's/^    max_minutes: 0.00001 /    max_minutes: 5 /' orchestration/kit.yaml
o2=$($K6 python3 $T/advance.py 2>&1)
check "advance: 한 실행이 flow.tick.max_minutes를 넘기면 남은 보고를 다음 실행으로 넘긴다(잃지 않는다)" bash -c 'grep -q "^\[참고\] 이번 실행이 .*분을 넘겨 남은 보고 2건은 다음 실행이 처리한다(flow.tick.max_minutes)" <<<"$0" && ! grep -q "dispatch.tsv에 없는" <<<"$0" && test "$(grep -c "dispatch.tsv에 없는 투입의 보고" <<<"$1")" = 2' "$o" "$o2"
check "배경 줄: 실행기가 죽은 채 '도는 중'으로 남은 것은 한 번 다시 세우고, 두 번째는 결과 없음(rc 97)으로 끝낸다 · 안 쓰는 대기 사전 시험은 뺀다 · 요약·정지 점검 줄" python3 - <<'PY'
import sys, time
sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
d = jobs.jobs_dir(repo)
r, new = jobs.enqueue(repo, "check", "X-Z1", did="ctx_z1", mid="msg_z1")
r2, new2 = jobs.enqueue(repo, "check", "X-Z1", did="ctx_z1")
assert new and not new2 and r2["key"] == "check:X-Z1:ctx_z1", (r, r2)
def set_running():
    with jobs._open(repo) as o:
        o.q[0].update(state="running", started=time.time() - 30); o.dirty = True
set_running()
assert jobs.take(repo, r["key"]) is None and jobs._load(d)[0]["state"] == "queued" and jobs._load(d)[0]["tries"] == 1, jobs._load(d)
set_running()
j = jobs.take(repo, r["key"])
assert j and j["rc"] == jobs.LOST_RC and "결과를 남기지 못하고 두 번 끝났다" in j["out"] and jobs._load(d) == [], j
jobs.enqueue(repo, "check", "X-Z2", did="ctx_z2"); jobs.enqueue(repo, "gate", "X-Z3", lead="l", ev={})
assert jobs.prune(repo, keep={"check:X-Z9:x"}) == 1 and [j["tid"] for j in jobs._load(d)] == ["X-Z3"], jobs._load(d)
now = time.time()
snap = {"runner": False, "items": [{"kind": "gate", "tid": "X-G", "state": "running", "started": now - 4000},
                                   {"kind": "check", "tid": "X-C", "state": "queued", "queued": now - 500},
                                   {"kind": "check", "tid": "X-D", "state": "done", "rc": 0, "ended": now - 1200}]}
assert jobs.brief(snap, now) == "관문 X-G 66분째 · 대기 1(사전 시험 X-C) · 받지 않은 결과 1(사전 시험 X-D)", jobs.brief(snap, now)
ls = jobs.stall_lines(snap, cfg, now)
assert len(ls) == 3 and ls[0].startswith("배경 작업 지연 관문 X-G: 66분째 돈다") and ls[1].startswith("배경 작업 실행기 없음: 대기 1건(X-C)") \
    and ls[2].startswith("배경 결과 미수령 사전 시험 X-D(20분 전 끝남)"), ls
assert jobs.stall_lines({"runner": True, "items": snap["items"][1:2]}, cfg, now) == []
import subprocess
subprocess.run([sys.executable, "orchestration/tools/jobs.py", "--drop", "X-Z3"], capture_output=True)
assert jobs._load(d) == [], jobs._load(d)
import os
os.environ.pop("KIT_GATE_SYNC", None)
assert jobs.enabled({}) and not jobs.enabled({"flow": {"gate_background": False}})
os.environ["KIT_GATE_SYNC"] = "1"
assert not jobs.enabled({})
PY
check "정지 점검: 사전 시험을 기다리는 작업은 고아·전이 누락이 아니다 · 오래 도는 바퀴는 '바퀴 지연'(무엇을 하는 중인지 함께)" python3 - <<'PY'
import os, sys, time
sys.path.insert(0, "orchestration/tools")
import status, kitlib
now = time.time()
s = {"orca": {"workers": [], "by_dispatch": {"d1": {"kit_id": "X-J1", "dispatch": "d1"}, "d2": {"kit_id": "X-J2", "dispatch": "d2"}}, "done_at": {"d1": now - 3000, "d2": now - 3000}},
     "running": ["X-J1", "X-J2"], "jobs": {"items": [{"tid": "X-J1", "kind": "check", "state": "queued"}], "runner": True}}
mv, orphan = status.transitions(s, now)
assert [i for i, _ in orphan] == ["X-J2"], orphan
s = {"_cfg": {}, "tools_running": [["advance", 4242, now - 23 * 60, "관문 X-G"], ["gate", 4243, now - 23 * 60, ""], ["advance", os.getpid(), now - 3000, ""]], "jobs": {"items": []}}
ls = status.tick_lines(s, now)
assert len(ls) == 1 and ls[0].startswith("바퀴 지연: advance가 23분째 돈다(pid 4242 · 관문 X-G 중)"), ls
repo = kitlib.repo_root()
os.environ.pop("KIT_RUN_LOCKED", None)
with kitlib.run_guard(repo, "advance"):
    kitlib.run_phase(repo, "사전 시험 X-1")
    h = [x for x in kitlib.run_holders(repo, phase=True) if x[1] == os.getpid()]
    assert h and h[0][0] == "advance" and h[0][3] == "사전 시험 X-1", h
    kitlib.run_phase(repo, "")
    assert [x for x in kitlib.run_holders(repo, phase=True) if x[1] == os.getpid()][0][3] == ""
    assert len(kitlib.run_holders(repo)[0]) == 3
PY

# ── KF-49: 일시 용량 오류
check "status: 일시 용량 오류 문구를 따로 가른다(한도 문구가 먼저) — 재개 기록 뒤의 같은 멈춤은 지나가고, 그 뒤에 또 멈추면 '용량 오류 반복'" python3 - <<'PY'
import json, sys, time
sys.path.insert(0, "orchestration/tools")
import status, kitlib, store
repo = kitlib.repo_root()
store.kv_set(repo, "transient", {})
assert status.transient_match("doing things\n⚠ Error: resource-exhausted: the model is at capacity, try again later") .startswith("Error: resource-exhausted")
assert status.transient_match("API Error: 529 overloaded_error") and status.transient_match("all good\n3 passed") is None
assert status.transient_match("resource-exhausted\n" + "\n".join(f"line {i}" for i in range(20))) is None      # 끝 12줄만 본다
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
now = time.time()
esc = lambda mid, did, lo, t: {"id": mid, "type": "escalation", "subject": "Worker stopped on an error", "created_at": iso(t), "read": 0,
                               "body": "The worker ended its turn on an error.\nLast output:\n" + lo, "payload": json.dumps({"dispatchId": did, "stopReason": "errored"})}
rows = {d: {"did": d, "kit_id": k, "ts": "2026-01-01 00:00:00", "agent": "grok", "key": "grok", "mode": "new", "model": "g", "title": k} for d, k in (("dt", "X-T1"), ("dq", "X-Q1"), ("dx", "X-X1"), ("dd", "X-D9"))}
o = {"workers": [{"dispatch": "dt"}, {"dispatch": "dq"}, {"dispatch": "dx"}], "by_dispatch": {},
     "escalations": [esc("m1", "dt", "Error: resource-exhausted: capacity", now - 300), esc("m2", "dq", "⚠ Individual quota reached. Resets in 2h22m, try again later", now - 300),
                     esc("m3", "dx", "Traceback: ValueError", now - 300), esc("m4", "dd", "Error: resource-exhausted", now - 300)]}
real = status.turn_stop; status.turn_stop = lambda did, **k: None
try:
    found, errs = status.turn_stops(repo, o, rows, set(), {})
    e = {x["dispatch"]: x for x in errs}; f = {x["dispatch"]: x for x in found}
    assert e["dt"]["kind"] == "transient" and e["dt"]["evidence"].startswith("Error: resource-exhausted") and abs(e["dt"]["at"] - (now - 300)) < 5, e
    assert f["dq"]["kind"] == "quota_screen" and "kind" not in e["dx"] and "kind" not in e["dd"], (f, e)     # 끝난 워커(dd)는 재개할 수 없다 → 그냥 오류 중단
    ls = status.stall_lines({"orca": {"workers": [], "mail": {}}, "error_stops": [e["dt"]], "turn_stops": [], "running": [], "ready": [], "gates_ready": []}, 60)
    assert any(x.startswith('일시 오류 X-T1 (dt): "Error: resource-exhausted') and "한 번 재개시킨다" in x for x in ls), ls
    store.kv_set(repo, "transient", {"dt": {"ts": now - 100}})                 # 재개시킨 뒤: 그 멈춤은 더 알리지 않는다
    found, errs = status.turn_stops(repo, o, rows, set(), {})
    assert "dt" not in {x["dispatch"] for x in errs + found}, (found, errs)
    o["escalations"].append(esc("m5", "dt", "Error: resource-exhausted: capacity", now - 20))   # 재개 뒤에 다시 멈췄다
    found, errs = status.turn_stops(repo, o, rows, set(), {})
    f = {x["dispatch"]: x for x in found}
    assert f["dt"]["kind"] == "capacity" and "dt" not in {x["dispatch"] for x in errs}, (found, errs)
    ls = status.stall_lines({"orca": {"workers": [], "mail": {}}, "error_stops": [], "turn_stops": [f["dt"]], "running": [], "ready": [], "gates_ready": []}, 60)
    assert any(x.startswith("용량 오류 반복 X-T1 (dt)") and "quota_switch.py" in x for x in ls), ls
finally:
    status.turn_stop = real
    store.kv_set(repo, "transient", {})
PY
: > "$W/kf3.log"
check "quota_switch.transient: 같은 워커에 한 번 '이어서 하라'(쿨다운 없음) — 방금 멈춘 것은 기다리고, 이미 커밋이 이어진 것은 보내지 않는다 · 처리한 것은 정지 점검에서 뺀다" $K6 python3 - "$W/kf3.log" <<'PY'
import sys, time
sys.path.insert(0, "orchestration/tools")
import quota_switch, kitlib, store, routing
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
now = time.time()
stop = lambda did, tid, at: {"dispatch": did, "kit_id": tid, "agent": "grok", "kind": "transient", "evidence": "Error: resource-exhausted: capacity", "at": at}
s = {"orca": {"workers": [{"dispatch": "ctx_t1", "last_commit": None}, {"dispatch": "ctx_t2", "last_commit": None}, {"dispatch": "ctx_t3", "last_commit": now - 10}]},
     "error_stops": [stop("ctx_t1", "X-T1", now - 300), stop("ctx_t2", "X-T2", now - 5), stop("ctx_t3", "X-T3", now - 300), {"dispatch": "ctx_o", "kit_id": "X-O"}]}
dry = quota_switch.transient(repo, cfg, dict(s, error_stops=list(s["error_stops"])), dry=True, now=now)
assert any("(dry-run)" in x for x in dry) and not open(sys.argv[1]).read().strip(), dry
out = quota_switch.transient(repo, cfg, s, now=now)
assert len(out) == 2 and out[0].startswith('[자동] X-T1 (ctx_t1): 일시 용량 오류("Error: resource-exhausted') and "쿨다운 없음" in out[0], out
assert out[1].startswith("[참고] X-T2 (ctx_t2): 일시 용량 오류") and "초 뒤 다음 바퀴가" in out[1], out
assert [x["dispatch"] for x in s["error_stops"]] == ["ctx_o"], s["error_stops"]
log = open(sys.argv[1], encoding="utf-8").read()
assert log.count("orchestration send --to dispatch:ctx_t1 --type status --subject transient error: continue") == 1 and "dispatch:ctx_t2" not in log and "dispatch:ctx_t3" not in log, log
rec = store.kv_get(repo, "transient", {})
assert set(rec) == {"ctx_t1", "ctx_t3"} and rec["ctx_t3"].get("by") == "self", rec
assert "grok" not in routing.read_cooldowns(repo), routing.read_cooldowns(repo)
cfg["flow"]["transient"] = {"auto_resume": False}
assert quota_switch.transient(repo, cfg, {"orca": {"workers": []}, "error_stops": [stop("a", "b", 1)]}) == []
store.kv_set(repo, "transient", {})
PY
D3 "X-T1" ctx_t1_new "$(ago 1200)" grok
python3 - "$W" <<'PY'
import json, sys, time
W = sys.argv[1]
old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 300))
json.dump({"run_w3": [{"id": "msg_e1", "type": "escalation", "subject": "Worker stopped on an error", "read": 0, "created_at": old,
                       "body": "The worker ended its turn on an error.\nLast output:\n⚠ Error: resource-exhausted: the model is at capacity",
                       "payload": json.dumps({"dispatchId": "ctx_t1_new", "stopReason": "errored"})}]}, open(f"{W}/kf3-inbox.json", "w"))
json.dump([{"dispatchId": "ctx_t1_new", "state": "running", "taskId": "task_t1", "workspace": ""}], open(f"{W}/kf3-workers.json", "w"))
json.dump([{"id": "task_t1", "title": "X-T1"}], open(f"{W}/kf6-tasks.json", "w"))
PY
: > "$W/kf3.log"
o=$($K6 FAKE2_TASKS="$W/kf6-tasks.json" python3 $T/advance.py --tick 2>&1); o2=$($K6 FAKE2_TASKS="$W/kf6-tasks.json" python3 $T/advance.py --tick 2>&1)
check "advance --tick: 일시 용량 오류로 멈춘 워커를 스스로 재개시키고 '오류 중단'으로 남기지 않는다 — 다음 바퀴에 다시 보내지 않는다" bash -c 'grep -q "^\[자동\] X-T1 (ctx_t1_new): 일시 용량 오류(\"Error: resource-exhausted" <<<"$0" && ! grep -q "오류 중단 X-T1" <<<"$0" && ! grep -q "일시 오류 X-T1" <<<"$0" && ! grep -q "X-T1 (ctx_t1_new)" <<<"$1" && test "$(grep -c "^orchestration send --to dispatch:ctx_t1_new " "$2")" = 1' "$o" "$o2" "$W/kf3.log"
echo '[]' > "$W/kf3-workers.json"; echo '{}' > "$W/kf3-inbox.json"; python3 -c "
import sys; sys.path.insert(0, 'orchestration/tools'); import store, kitlib; store.kv_set(kitlib.repo_root(), 'transient', {})"

# ── KF-50: 검토 회차 상한
check "round_cap: 기본 5회 · 후속 작업(ID 끝이 숫자+소문자) 3회 · 설정(숫자 하나·default/followup/followup_rx)·작업의 max_rounds · 0이면 끔" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import advance as a
assert (a.round_cap({}, {}, "R-API-001"), a.round_cap({}, {}, "R-API-001b"), a.round_cap({}, {}, "X-C1")) == (5, 3, 5)
assert a.round_cap({"flow": {"max_rounds": 4}}, {}, "R-1b") == 4 and a.round_cap({"flow": {"max_rounds": 0}}, {}, "R-1") == 0
c = {"flow": {"max_rounds": {"default": 6, "followup": 2}}}
assert (a.round_cap(c, {}, "R-1"), a.round_cap(c, {}, "R-1c"), a.round_cap(c, {"max_rounds": 7}, "R-1c")) == (6, 2, 7)
assert a.round_cap({"flow": {"max_rounds": {"followup_rx": "-fix$", "followup": 2}}}, {}, "R-1-fix") == 2
assert a.round_cap({"flow": {"max_rounds": {"followup_rx": "(", "default": 9}}}, {}, "R-1") == 9 and a.round_cap({}, {"max_rounds": "x"}, "R-1") == 0
PY
D3 "X-R1b" ctx_r1_new "$(ago 5000)"; D3 "X-R1b-RV" ctx_r1_rv1 "$(ago 4500)"; D3 "X-R1b retry-r1" ctx_r1_r1 "$(ago 4000)"; D3 "X-R1b-RV-r2" ctx_r1_rv2 "$(ago 3500)"; D3 "X-R1b retry-r2" ctx_r1_r2 "$(ago 3000)"; D3 "X-R1b-RV-r3" ctx_r1_rv3 "$(ago 600)"
D3 "X-R2b" ctx_r2_new "$(ago 5000)"; D3 "X-R2b-RV" ctx_r2_rv1 "$(ago 4500)"
python3 - "$W" <<'PY'
import json, sys
W = sys.argv[1]
json.dump({"run_w3": [{"id": "msg_r1", "type": "worker_done", "subject": "X-R1b-RV-r3", "body": "verdict: block · H 1 · M 0 · family: input-shape", "read": 0, "created_at": "NOW",
                       "payload": json.dumps({"dispatchId": "ctx_r1_rv3", "outcome": "succeeded"})}]}, open(f"{W}/kf3-inbox.json", "w"))
PY
# 모의 Orca는 기록의 worker-start 줄 수로 dispatch 번호를 매긴다: 앞에서 쓴 번호(조사 워커 q1 ~)와 겹치지 않게 채워 둔다
: > "$W/kf3-launch.log"; python3 -c "print('orchestration worker-start (filler)\n' * 60, end='')" > "$W/kf3.log"
o=$($K6 python3 $T/advance.py --dry-run 2>&1); o=$($K6 python3 $T/advance.py 2>&1); rc=$?
check "advance: 검토 차단이 상한(후속 작업 3회)에 닿으면 보완을 더 내지 않는다 — hold로 묶고 조사 워커에게 묻는다(같은 계열인가·실제 호출자에서 닿는가)" bash -c 'test "$1" = 0 && grep -q "^\[판단\] X-R1b: 회차 상한: 검토 3회(상한 3) → 보완을 더 내지 않고 hold로 묶었다. 조사 워커(q1)에게 물었다" <<<"$0" && ! grep -q -- "--retry" "$2" && grep -A16 "id: X-R1b" orchestration/tasks.yaml | grep -q "hold: .*회차 상한: 검토 3회(상한 3)" && grep -q "^orchestration worker-start --spec-file - --task-title ASK X-R1b q1 " "$3" && ! grep -q "type question" "$3" && python3 -c "
import json
st = json.load(open(\"orchestration/state/advance.json\")); r = [x for x in json.load(open(\"orchestration/state/ask.json\"))[\"runs\"] if x[\"tid\"] == \"X-R1b\"]
assert st[\"caps\"][\"X-R1b\"][\"q\"] == 1 and not st[\"caps\"][\"X-R1b\"][\"asked\"], st[\"caps\"]
assert len(r) == 1 and \"Review blocked 3 times (families: input-shape)\" in r[0][\"q\"] and \"reachable|not reachable\" in r[0][\"q\"], r"' "$o" "$rc" "$W/kf3-launch.log" "$W/kf3.log"
did=$(python3 -c "import json; print([x for x in json.load(open('orchestration/state/ask.json'))['runs'] if x['tid'] == 'X-R1b'][-1]['dispatch'])")
python3 - "$W" "$did" <<'PY'
import json, sys
W, did = sys.argv[1], sys.argv[2]
json.dump({"run_w3": [{"id": "msg_r1a", "type": "worker_done", "subject": "ASK X-R1b q1", "read": 0, "created_at": "NOW",
                       "body": "answer: same family; not reachable — only the test harness passes a dict\napi/r1b.py:1 — callers pass str",
                       "payload": json.dumps({"dispatchId": did, "outcome": "succeeded"})}]}, open(f"{W}/kf3-inbox.json", "w"))
PY
: > "$W/kf3.log"
o=$($K6 python3 $T/advance.py 2>&1); o2=$($K6 python3 $T/advance.py 2>&1)
check "회차 상한: 조사 답이 오면 마스터에 선택지 셋(한계를 적고 병합 | 보장 축소 | 지정한 지적만 한 회차 더)을 질문으로 올린다 — 한 번만" bash -c 'grep -q "^\[판단\] X-R1b: 회차 상한 조사 답(q1): same family; not reachable .* → 마스터에 질문을 올렸다(한계를 적고 병합 | 보장 축소 | 지정한 지적만 한 회차 더)" <<<"$0" && test "$(grep -c "^orchestration send --to run:run_m3 --type question --subject round cap: X-R1b review 3/3" "$2")" = 1 && grep -q "advance.py --accept X-R1b --limits" "$2" && grep -q "advance.py --decide X-R1b --narrow" "$2" && grep -q "Investigation: same family; not reachable" "$2" && ! grep -q "X-R1b" <<<"$1"' "$o" "$o2" "$W/kf3.log"
o1=$($K6 python3 $T/advance.py --decide X-R1b --note '한 번 더 조인다' 2>&1); r1=$?; o2=$($K6 python3 $T/advance.py --accept X-R1b 2>&1); r2=$?
o3=$($K6 python3 $T/advance.py --accept X-R1b --limits 'dict 입력은 시험 하네스에서만 온다 — 형 검사는 다음 작업으로' --dry-run 2>&1)
check "회차 상한에 걸린 작업: 조이는 결정(--decide)으로 보완을 또 내지 못한다 · --accept는 한계 한 줄이 있어야 한다 · --dry-run은 그대로" bash -c 'test "$1" = 2 && grep -q "검토 회차 상한에 걸린 작업이다" <<<"$0" && test "$3" = 2 && grep -q -- "--limits" <<<"$2" && grep -q "^\[자동\] X-R1b: 한계를 적고 병합 → 보류 해제 · 한계 기록 · 병합 관문(배경)(dry-run)" <<<"$4" && grep -A16 "id: X-R1b" orchestration/tasks.yaml | grep -q "hold:"' "$o1" "$r1" "$o2" "$r2" "$o3"
o=$($K6 KIT_GATE_SYNC=1 python3 $T/advance.py --accept X-R1b --limits 'dict 입력은 시험 하네스에서만 온다 — 형 검사는 다음 작업으로' 2>&1); rc=$?
check "advance --accept: 보류 해제 → 한계를 카드·의사결정기록에 → 병합 관문 → merged · 추적표는 ◐에 그 한계(표시가 그대로여도 한계는 적힌다)" bash -c 'test "$1" = 0 && grep -q "^\[자동\] X-R1b: 의사결정기록 D-[0-9]* 기록: " <<<"$0" && grep -q "^\[자동\] X-R1b: 한계를 적고 병합(마스터 결정) → 병합 관문 통과 · status merged" <<<"$0" && grep -A16 "id: X-R1b" orchestration/tasks.yaml | grep -q "status: merged" && ! grep -A16 "id: X-R1b" orchestration/tasks.yaml | grep -q "hold:" && grep -q "한계: dict 입력은 시험 하네스에서만 온다" docs/07_process/02_의사결정기록_*.md && grep -q "dict 입력은 시험 하네스에서만 온다" orchestration/state/cards/X-R1b.yaml && grep -q "R-WEB-001 ① ◐ — dict 입력은 시험 하네스에서만 온다" docs/01_requirements/01_요구사항추적표_*.md && python3 -c "
import json; assert \"X-R1b\" not in (json.load(open(\"orchestration/state/advance.json\")).get(\"caps\") or {})"' "$o" "$rc"
: > "$W/kf3-launch.log"; : > "$W/kf3.log"
o=$($K6 python3 $T/advance.py --decide X-R2b --narrow --note 'dict 입력은 보장에서 뺀다: 호출자는 문자열만 준다' 2>&1); rc=$?
check "advance --decide --narrow: 마스터가 승인한 보장 축소 → 지금 보장 문구를 앞에 붙여 한 회차 더(조이는 결정과 가른다)" bash -c 'test "$1" = 0 && grep -q "^\[자동\] X-R2b: 보장 축소(마스터 승인) → 보류 해제 · 보완 투입 --suffix r1 · 마스터에 status" <<<"$0" && f=orchestration/state/advance/X-R2b.decision-r1.md && grep -q "^# 보장 축소 (마스터 승인" $f && grep -q "^- G1: 문자열 입력만 받는다" $f && grep -q "보장 밖(축소)" $f && grep -qx -- "--retry $f --suffix r1 X-R2b" "$2" && grep -q "^orchestration send --to run:run_m3 --type status --subject guarantee narrowed (as approved): X-R2b" "$3" && ! grep -A16 "id: X-R2b" orchestration/tasks.yaml | grep -q "hold:" && ! grep -q "허용 목록 꼴로 바꾼다" <<<"$0"' "$o" "$rc" "$W/kf3-launch.log" "$W/kf3.log"

# ── 추적표: 표시는 그대로이고 한계만 바뀔 때 · 쓰기 범위 고치기(KF-51 일부)
o=$(python3 $T/rec.py rtm R-WEB-001 --mark partial --limit '실제 장비에서는 아직 돌리지 않았다' 2>&1); o2=$(python3 $T/rec.py rtm R-WEB-001 --mark partial --limit '실제 장비에서는 아직 돌리지 않았다' 2>&1); o3=$(python3 $T/rec.py rtm R-WEB-001 --mark partial 2>&1)
check "rec rtm: 표시가 그대로여도 --limit은 적는다(조용히 넘기지 않는다) — 같은 한계를 또 주면 그대로라고 알린다" bash -c 'grep -q "^R-WEB-001: ① ◐ 그대로 · 한계만 바꿨다 · 한계는 개정이력 줄에 적었다" <<<"$0" && grep -q "R-WEB-001 ① ◐ — 실제 장비에서는 아직 돌리지 않았다" docs/01_requirements/01_요구사항추적표_*.md && grep -q "같은 한계가 이미 개정이력에 있다" <<<"$1" && grep -q "^R-WEB-001: ① ◐ 그대로$" <<<"$2"' "$o" "$o2" "$o3"
o=$(python3 $T/task_status.py X-B1 --add write_scope tests/test_b1.py 2>&1); rc=$?
check "task_status --add write_scope: 쓰기 범위에 경로 하나를 더한다(tasks.yaml을 손으로 고치지 않는다)" bash -c 'test "$1" = 0 && grep -q "^X-B1: write_scope +1 → write_scope 2개" <<<"$0" && python3 orchestration/tools/validate_dag.py 2>&1 | grep -q "오류 0"' "$o" "$rc"
git add -A docs orchestration >/dev/null 2>&1; git commit -qm "kf6 docs" >/dev/null 2>&1
echo "[kf7] v0.31 관문 처리량(KF-55: 사전 시험 범위 · 통합 브랜치별 병합 · 동시 실행 · 부하) · 시험 임시 폴더(KF-56) · 주간 한도 문구(KF-54)"
G="$W/kf3"; cd "$G"; T=orchestration/tools
K7="$K5 KIT_RUN_WAIT=5 KIT_GATE_SYNC= KIT_GATE_ROOT=$W/kf7-gate KIT_JOBS_POLL=0.2 KIT_GATE_POLL=0.2"
cp orchestration/tools/launch.sh "$W/kf7-launch.real"; cp orchestration/kit.yaml "$W/kf7-kit.yaml"; cp orchestration/tasks.yaml "$W/kf7-tasks.yaml"
cat > orchestration/tools/launch.sh <<'SH'
#!/usr/bin/env bash
for last; do :; done
echo "$*" >> "${KF3_LAUNCH_LOG:-/dev/null}"; echo "[$last]"; echo "  투입됨"
SH
chmod +x orchestration/tools/launch.sh
check "init: kit.yaml에 새 키(flow.pretest · gate.parallel · gate.load · jobs.wait_warn_minutes · test_tmp_idle_h · tmp_free_warn_pct) · 절차 문서" python3 - <<'PY'
import sys, yaml; sys.path.insert(0, "orchestration/tools")
c = yaml.safe_load(open("orchestration/kit.yaml", encoding="utf-8"))
f = c["flow"]
assert f["pretest"] == {"scope": "affected", "cmd": "", "always": "auto", "map": {}, "full_on": [], "ignore": []}, f["pretest"]
assert f["gate"]["parallel"] == "auto" and f["gate"]["load"] == {"soft": 1.0, "hard": 1.5} and f["jobs"]["wait_warn_minutes"] == 30, f["gate"]
assert c["cleanup"]["test_tmp_idle_h"] == 24 and c["status"]["tmp_free_warn_pct"] == 20
st = open("orchestration/sessions/procedures/stall.md", encoding="utf-8").read()
assert "'배경 작업 대기'" in st and "'임시 폴더 여유 적음'" in st and "worktree_sweep.py --test-tmp --apply" in st
ms = open("orchestration/sessions/MASTER.md", encoding="utf-8").read()
assert "관문은 여럿이 함께 돈다" in ms and "한 번에 하나다" not in ms
assert "gate.py --check --dry-run <ID>" in open("orchestration/sessions/procedures/manager-ops.md", encoding="utf-8").read()
PY

# ── 동시 실행 수와 부하
printf '10.0 9 9 1/1 1\n' > "$W/kf7-load"
check "kitlib.gate_parallel · gate_cap: 기본은 시험 자리 수(slots.test) · 숫자·1(끔) · load가 코어 × 1.0을 넘으면 절반(올림), × 1.5를 넘으면 하나 · soft 0이면 보지 않는다" env KIT_LOADAVG_FILE="$W/kf7-load" KIT_CORES=8 python3 - <<'PY'
import os, sys; sys.path.insert(0, "orchestration/tools")
import kitlib
c = {"slots": {"test": 3}}
g = lambda **k: dict(c, flow={"gate": k})
assert kitlib.gate_parallel({}) == 1 and kitlib.gate_parallel(c) == 3
assert [kitlib.gate_parallel(g(parallel=v)) for v in (1, 2, "auto", False, "x", 99)] == [1, 2, 3, 1, 1, 16]
os.environ["KIT_GATE_PARALLEL"] = "4"; assert kitlib.gate_parallel(c) == 4; del os.environ["KIT_GATE_PARALLEL"]
p = os.environ["KIT_LOADAVG_FILE"]
def at(load, cfg=c):
    open(p, "w").write(f"{load} 1 1 1/1 1\n"); return kitlib.gate_cap(cfg)
assert at(7.9) == (3, "") and at(8.0) == (3, "")
n, why = at(9); assert n == 2 and "load 9 > 코어 8 × 1" in why, (n, why)
n, why = at(12.5); assert n == 1 and "× 1.5" in why, (n, why)
assert at(99, g(load={"soft": 0})) == (3, "")
assert at(99, g(parallel=1)) == (1, "")
n, _ = at(20, g(load={"soft": 2, "hard": 4})); assert n == 2
PY

# ── 사전 시험 범위
mkdir -p "$W/kf7-tree"/{api,web,common,contracts,docs,scripts,tests/api,tests/web,tests/contract,pay,configs}
( cd "$W/kf7-tree" && : > api/a.py && : > tests/api/test_a.py && : > tests/web/test_w.py && : > tests/contract/test_c.py && : > tests/test_root.py && : > tests/helper.py \
  && printf '#!/bin/sh\nset -eu\nuv run pytest -q "$@"\n' > scripts/test.sh && printf '#!/bin/sh\nmake check\n' > scripts/other.sh && : > pay/p.py )
check "gate.auto_pretest_cmd: pytest를 직접 부르는 명령·인자를 pytest에 넘기는 스크립트만 알아본다 — 이미 경로를 준 명령·셸 연산자·다른 도구는 짐작하지 않는다" python3 - "$W/kf7-tree" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import gate
t = gate.FsTree(sys.argv[1])
ok = ["pytest -q", "uv run --locked pytest -q -n 4", "python -m pytest -x", "FOO=1 python3 -m pytest", "scripts/test.sh", "sh scripts/test.sh -x"]
no = ["pytest tests", "pytest -q tests/api", "npm test", "make test", "pytest -q && echo ok", "scripts/other.sh", "scripts/missing.sh", "pytest $(ls)", "", "scripts/test.sh tests/api"]
for c in ok:
    assert gate.auto_pretest_cmd(c, t) == c + " {tests}", c
for c in no:
    assert gate.auto_pretest_cmd(c, t) == "", c
PY
check "gate.pretest_scope: 바뀐 모듈의 시험 + 늘 도는 시험(계약·tests/ 바로 아래) — 문서·증적은 무관 · 어느 모듈에도 들지 않는 변경·시험 경로 없는 모듈·모르는 명령은 전체" python3 - "$W/kf7-tree" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import gate
t = gate.FsTree(sys.argv[1])
cfg = {"modules": [{"key": "api"}, {"key": "web"}, {"key": "pay"}]}
S = lambda ch, cfg=cfg, task=None, cmd="scripts/test.sh": gate.pretest_scope(cfg, task or {}, t, ch, cmd, "docs/06_evidence/")
r = S(["api/a.py", "docs/x.md", "docs/06_evidence/X-1/report.md", "README.md", "orchestration/tasks.yaml"])
assert not r["full"] and r["tests"] == ["tests/api", "tests/contract", "tests/test_root.py"], r
assert r["cmd"] == "scripts/test.sh tests/api tests/contract tests/test_root.py" and "모듈 api" in r["why"] and "변경 5개" in r["why"], r
r = S(["api/a.py", "tests/web/test_w.py"]); assert r["tests"][:2] == ["tests/api", "tests/web"], r
for ch, word in ((["api/a.py", "common/util.py"], "common/util.py는 어느 모듈에도 들지 않는다"), (["contracts/c.py"], "어느 모듈에도"), (["pyproject.toml"], "어느 모듈에도"),
                 (["configs/api.yaml"], "어느 모듈에도"), (["tests/helper.py"], "어느 모듈에도"), (["pay/p.py"], "모듈 pay의 시험 경로를 못 찾았다")):
    r = S(ch); assert r["full"] and r["cmd"] == "scripts/test.sh" and word in r["why"], (ch, r)
assert "flow.pretest.map: {pay: [" in S(["pay/p.py"])["hint"]
r = S(["docs/a.md"]); assert not r["full"] and r["tests"] == ["tests/contract", "tests/test_root.py"] and "코드 변경 없음" in r["why"], r
r = S(["api/a.py"], cmd="npm test"); assert r["full"] and "flow.pretest.cmd" in r["hint"], r
P = lambda **k: dict(cfg, flow={"pretest": k})
r = S(["api/a.py"], P(cmd="npm test -- {tests}", always=[])); assert r["cmd"] == "npm test -- tests/api" and r["tests"] == ["tests/api"], r
r = S(["pay/p.py"], P(map={"pay": ["tests/api", "tests/none"]}, always=["tests/contract"])); assert r["tests"] == ["tests/api", "tests/contract"], r
r = S(["docs/a.md"], P(always=[])); assert not r["full"] and r["cmd"] == "" and r["tests"] == [], r
assert S(["api/a.py"], P(scope="full"))["full"] and S(["api/a.py"], task={"pretest": "full"})["full"]
r = S(["api/a.py", "api/schema.sql"], P(full_on=["**/*.sql"])); assert r["full"] and "full_on" in r["why"], r
r = S(["api/a.py", "scripts/x.sh"], P(ignore=["scripts/"])); assert not r["full"] and r["tests"][0] == "tests/api", r
assert S(["api/a.py"], {"modules": []})["full"]
assert "영향 범위 3곳(모듈 api" in gate.scope_text(S(["api/a.py"])) and gate.scope_text(S(["common/u.py"])).startswith("전체(") and "돌릴 시험 없음" in gate.scope_text(S(["docs/a.md"], P(always=[])))
PY

# ── 사전 시험을 실제로: 고른 경로만 돈다 · 워크트리 · 기준 확인
cat > "$W/kf7-test.sh" <<'SH'
#!/bin/sh
# 시험 대역: 받은 인자(시험 경로)를 적는다. web/FAIL_ME가 있으면 떨어지고, api/NO_TESTS가 있고 경로를 받았으면 '모은 시험 0건'(rc 5)
echo "$(basename "$PWD") args=[$*]" >> "$KF7_LOG"
[ -n "${KF7_SLEEP:-}" ] && { echo "start $(basename "$PWD") $(date +%s.%N)" >> "$KF7_LOG"; sleep "$KF7_SLEEP"; echo "end $(basename "$PWD") $(date +%s.%N)" >> "$KF7_LOG"; }
if [ -f api/NO_TESTS ] && [ $# -gt 0 ]; then echo "collected 0 items"; echo "no tests ran in 0.01s"; exit 5; fi
if [ -f web/FAIL_ME ]; then echo "1 failed, 2 passed in 0.10s"; exit 1; fi
echo "3 passed in 0.10s"
SH
python3 - "$W" <<'PY'
import re, sys
p = "orchestration/kit.yaml"; s = open(p, encoding="utf-8").read()
s = re.sub(r"(?m)^  build_cmd:.*$", '  build_cmd: ""', s)
s = re.sub(r"(?m)^  test_cmd:.*$", f'  test_cmd: "sh {sys.argv[1]}/kf7-test.sh"', s)
s = re.sub(r"(?m)^  test_before_review:.*$", "  test_before_review: true", s)
s = re.sub(r"(?m)^    cmd: \"\"(\s+# 시험 경로를 받는 명령.*)$", f'    cmd: "sh {sys.argv[1]}/kf7-test.sh {{tests}}"', s)
s = re.sub(r"(?m)^  test: \d+(.*)$", "  test: 3", s)
assert "kf7-test.sh {tests}" in s and "\n  test: 3" in s, "kit.yaml 꼴이 바뀌었다"
open(p, "w", encoding="utf-8").write(s)
PY

task7() {   # ID 모듈 통합브랜치 상태
  cat >> orchestration/tasks.yaml <<YAML
- id: $1
  title: 관문 처리량 시험 $1
  layer: L2
  module: $2
  branch: req/$1
  base: $3
  deps: []
  write_scope: [$2/, tests/$2/, shared/]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: $4
YAML
}
git rev-parse -q --verify refs/heads/int/web >/dev/null || git branch int/web main
task7 Y-A1 api int/api review; task7 Y-A2 api int/api review; task7 Y-W1 web int/web review
task7 Y-C1 api int/api running; task7 Y-N1 api int/api running; task7 Y-F1 web int/web running
rm -rf "$W/kf7-wt"; git worktree add -q "$W/kf7-wt" --detach int/api 2>/dev/null
mk7() {   # ID 기준브랜치 명령…
  local id=$1 base=$2; shift 2
  (cd "$W/kf7-wt" && git checkout -q -B "req/$id" "$base" && eval "$*" && git add -A && git commit -qm "[$id] impl")
}
mk7 Y-A1 int/api 'mkdir -p api tests/api && echo "x = 1" > api/ya1.py && echo "def test_a(): pass" > tests/api/test_ya1.py'
mk7 Y-A2 int/api 'mkdir -p api tests/api && echo "x = 2" > api/ya2.py && echo "def test_b(): pass" > tests/api/test_ya2.py'
mk7 Y-W1 int/web 'mkdir -p web tests/web && echo "x = 1" > web/yw1.js && echo "t" > tests/web/yw1.test.js'
mk7 Y-C1 int/api 'mkdir -p api shared && echo "x = 3" > api/yc1.py && echo "u = 1" > shared/util.py'
mk7 Y-N1 int/api 'mkdir -p api tests/api && echo "x = 4" > api/yn1.py && : > api/NO_TESTS && : > tests/api/.keep'
mk7 Y-F1 int/web 'mkdir -p web tests/web && echo "x = 5" > web/yf1.js && : > web/FAIL_ME && echo "t" > tests/web/yf1.test.js'
git worktree remove --force "$W/kf7-wt" 2>/dev/null
git add -A orchestration >/dev/null 2>&1; git commit -qm "kf7 setup" >/dev/null 2>&1
export KF7_LOG="$W/kf7.log"; : > "$KF7_LOG"; rm -rf "$W/kf7-gate"
o=$($K7 python3 $T/gate.py --check --dry-run Y-A1 2>&1); rc=$?
oc=$($K7 python3 $T/gate.py --check --dry-run Y-C1 2>&1)
check "gate --check --dry-run: 무엇을 돌릴지 보인다(영향 범위와 실제 명령 · 전체면 그 까닭) — 아무것도 돌리지 않는다" bash -c 'test "$2" = 0 && grep -q "사전 시험 범위: 영향 범위 1곳(모듈 api · 변경 2개): tests/api" <<<"$0" && grep -q "실제 명령: sh .*kf7-test.sh tests/api$" <<<"$0" && grep -q "사전 시험 범위: 전체(shared/util.py는 어느 모듈에도 들지 않는다" <<<"$1" && test ! -s "$3" && test ! -d "$4"' "$o" "$oc" "$rc" "$KF7_LOG" "$W/kf7-gate"
o=$($K7 python3 $T/gate.py --check Y-A1 2>&1); rc=$?
oc=$($K7 python3 $T/gate.py --check Y-C1 2>&1); rcc=$?
check "gate --check: 바뀐 모듈의 시험만 돌린다(tests/api) — 공용 코드를 건드린 작업은 전체를 돌린다 · 결과 줄에 시험 범위" bash -c 'test "$2$3" = 00 && grep -q "^\[참고\] Y-A1: 사전 시험 범위 — 영향 범위 1곳(모듈 api" <<<"$0" && grep -q "^사전 시험 통과(Y-A1): .*시험 범위 1곳(모듈 api · 변경 2개) · 반영하지 않음" <<<"$0" && grep -q "^\[참고\] Y-C1: 사전 시험 범위 — 전체(shared/util.py" <<<"$1" && grep -q "^사전 시험 통과(Y-C1): .*시험 범위 전체" <<<"$1" && test "$(sed -n 1p "$4")" = "int-api args=[tests/api]" && test "$(sed -n 2p "$4")" = "int-api args=[]" && ! git merge-base --is-ancestor req/Y-A1 int/api' "$o" "$oc" "$rc" "$rcc" "$KF7_LOG"
: > "$KF7_LOG"
o=$($K7 python3 $T/gate.py --check Y-N1 2>&1); rc=$?
check "gate --check: 고른 경로에 시험이 하나도 없으면(모은 시험 0건) 실패로 적지 않고 전체로 다시 돌린다" bash -c 'test "$1" = 0 && grep -q "^\[참고\] Y-N1: 고른 경로에 시험이 없다(모은 시험 0건) → 전체 시험으로 다시 돌린다" <<<"$0" && grep -q "^사전 시험 통과(Y-N1): .*시험 범위 전체" <<<"$0" && test "$(sed -n 1p "$2")" = "int-api args=[tests/api]" && test "$(sed -n 2p "$2")" = "int-api args=[]"' "$o" "$rc" "$KF7_LOG"
: > "$KF7_LOG"
o=$($K7 python3 $T/gate.py --check Y-F1 2>&1); rc=$?
check "gate --check: 고른 시험이 떨어지면 실패(rc 1) — 그 시험 경로가 통합 브랜치 단독에는 없으면 기준 확인을 돌리지 않는다('기준도 깨졌다'로 잘못 읽지 않는다)" bash -c 'test "$1" = 1 && grep -q "^사전 시험 실패(Y-F1): test 실패(rc 1" <<<"$0" && ! grep -q "단독으로도" <<<"$0" && test "$(cat "$2")" = "int-web args=[tests/web]" && test ! -d "$3/"*/int-web.base' "$o" "$rc" "$KF7_LOG" "$W/kf7-gate"

# ── 워크트리 잠금: 병합은 통합 브랜치마다, 사전 시험은 비어 있는 것
check "gate.gate_slot: 사전 시험은 <브랜치> → .c1 → .c2 가운데 비어 있는 워크트리를 쥔다 · 병합은 그 통합 브랜치의 워크트리만 기다린다(다른 통합 브랜치는 따로) · 동시 실행 1이면 잠금 하나" python3 - "$W/kf7-slot" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
from pathlib import Path
import gate
c, r = Path(sys.argv[1]) / "common", Path(sys.argv[1]) / "root"
with gate.gate_slot(c, r, "int-api", True, 3) as w1, gate.gate_slot(c, r, "int-api", True, 3) as w2, gate.gate_slot(c, r, "int-api", True, 3) as w3:
    assert [w.name for w in (w1, w2, w3)] == ["int-api", "int-api.c1", "int-api.c2"], (w1, w2, w3)
    assert gate._flock(c / "gate" / "wt-int-api.lock", block=False) is None        # 병합은 기다려야 한다
    with gate.gate_slot(c, r, "int-web", False, 3) as w4:                          # 다른 통합 브랜치의 병합은 바로
        assert w4.name == "int-web"
with gate.gate_slot(c, r, "int-api", False, 3) as m:                               # 풀렸다
    assert m.name == "int-api"
    with gate.gate_slot(c, r, "int-api", True, 3) as w5:
        assert w5.name == "int-api.c1"                                             # 병합이 도는 동안 사전 시험은 옆 워크트리
with gate.gate_slot(c, r, "int-api", True, 1) as w6:
    assert w6.name == "int-api" and gate._flock(c / "gate" / ".lock", block=False) is None
    assert gate._flock(c / "gate" / "wt-int-api.lock", block=False) is None
f = gate._flock(c / "gate" / ".lock", block=False); assert f is not None; f.close()
PY

# ── 실행기: 통합 브랜치가 다르면 함께, 같으면 차례로 · 부하가 높으면 하나씩
runs7() {   # 로그에서 (워크트리 이름, 시작, 끝) 구간을 읽어 겹침을 본다
  python3 - "$KF7_LOG" "$@" <<'PY'
import sys
st, iv = {}, []
for ln in open(sys.argv[1], encoding="utf-8"):
    p = ln.split()
    if p[:1] == ["start"]:
        st[p[1]] = float(p[2])
    elif p[:1] == ["end"]:
        iv.append((p[1], st.pop(p[1]), float(p[2])))
ov = lambda a, b: a[1] < b[2] and b[1] < a[2]
names = sorted({n for n, _, _ in iv})
pairs = sorted({tuple(sorted((a[0], b[0]))) for i, a in enumerate(iv) for b in iv[i + 1:] if ov(a, b)})
print("names=" + ",".join(names), "n=%d" % len(iv), "overlap=" + ";".join("+".join(p) for p in pairs))
PY
}
: > "$KF7_LOG"; : > "$W/kf3.log"
python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
r = kitlib.repo_root(None)
(jobs.jobs_dir(r) / "history.jsonl").unlink(missing_ok=True)      # 앞 시험([kf6])의 기록은 빼고 센다
for tid in ("Y-A1", "Y-W1", "Y-A2"):
    jobs.enqueue(r, "gate", tid, lead="시험")
PY
KF7_SLEEP=1.2 $K7 python3 $T/jobs.py --run >/dev/null 2>&1
o=$(runs7)
check "배경 실행기: 서로 다른 통합 브랜치의 병합은 함께 돌고(int/api + int/web), 같은 통합 브랜치의 병합은 차례로 돈다 — 셋 다 합쳐진다" bash -c 'grep -q "names=int-api,int-web n=3 overlap=int-api+int-web$" <<<"$0" && git merge-base --is-ancestor req/Y-A1 int/api && git merge-base --is-ancestor req/Y-A2 int/api && git merge-base --is-ancestor req/Y-W1 int/web && python3 - <<PY
import sys; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
it = jobs.snapshot(kitlib.repo_root(None))["items"]
assert sorted((j["tid"], j["state"], j["rc"]) for j in it) == [("Y-A1", "done", 0), ("Y-A2", "done", 0), ("Y-W1", "done", 0)], it
PY' "$o"
check "깨우는 메일: 남은 일이 있으면 묶어서, 끝나면 바로 — 세 건에 두 통을 넘지 않는다(쏟아지지 않는다)" python3 - "$W/kf3.log" <<'PY'
import sys
m = [ln for ln in open(sys.argv[1], encoding="utf-8") if "--subject background job done: " in ln]
assert 1 <= len(m) <= 2 and all("--to run:run_w3 --type status" in x for x in m), m
assert sum(x.count("merge gate Y-") for x in m) == 3, m
PY
python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
r = kitlib.repo_root(None)
jobs.take_done(r, "gate")
for tid in ("Y-C1", "Y-N1"):
    jobs.enqueue(r, "check", tid, did="d1")
PY
: > "$KF7_LOG"; printf '99.0 9 9 1/1 1\n' > "$W/kf7-load"
KF7_SLEEP=1.2 KIT_LOADAVG_FILE="$W/kf7-load" KIT_CORES=4 $K7 python3 $T/jobs.py --run >/dev/null 2>&1
o1=$(runs7)
python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
r = kitlib.repo_root(None)
assert all(jobs.take(r, jobs.key_of("check", t, "d1")) for t in ("Y-C1", "Y-N1"))
for tid in ("Y-C1", "Y-N1"):
    jobs.enqueue(r, "check", tid, did="d2")
PY
: > "$KF7_LOG"; printf '1.0 1 1 1/1 1\n' > "$W/kf7-load"
KF7_SLEEP=1.2 KIT_LOADAVG_FILE="$W/kf7-load" KIT_CORES=4 $K7 python3 $T/jobs.py --run >/dev/null 2>&1
o2=$(runs7)
check "배경 실행기: 장비 부하가 높으면 하나씩(겹치지 않는다), 낮으면 사전 시험을 함께 돌린다(워크트리 둘: <브랜치> · <브랜치>.c1)" bash -c 'grep -q "names=int-api n=3 overlap=$" <<<"$0" && grep -q "names=int-api,int-api.c1 n=3 overlap=int-api+int-api.c1$" <<<"$1"' "$o1" "$o2"
o=$($K7 python3 $T/status.py --no-orca 2>&1)
check "현황: 관문 처리(최근 1시간) — 사전 시험·관문의 건수와 대기·실행 시간, 검토 투입 수 · jobs.stats" bash -c 'grep -q "^- 관문 처리(최근 1시간): 사전 시험 4건(대기 평균 .*실행 평균 .*) · 관문 3건(대기 평균 .*) · 검토 투입 [0-9]*건$" <<<"$0" && python3 - <<PY
import sys; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
st = jobs.stats(kitlib.repo_root(None))
assert st["gate"]["n"] == 3 and st["check"]["n"] == 4 and st["gate"]["wait_max"] >= 1.0 and st["check"]["run_avg"] >= 1.0 and st["check"]["fail"] == 0, st
assert jobs.stats(kitlib.repo_root(None), window_s=0) == {}
PY' "$o"
check "정지 점검 '배경 작업 대기': 줄에서 오래 기다리면 동시 실행 수와 줄인 까닭(부하)을 함께 보인다 · 요약 줄" python3 - <<'PY'
import sys, time; sys.path.insert(0, "orchestration/tools")
import jobs
now = time.time()
snap = {"items": [{"key": "check:X:d", "kind": "check", "tid": "X", "state": "queued", "queued": now - 2400},
                  {"key": "gate:Y", "kind": "gate", "tid": "Y", "state": "running", "started": now - 300}], "runner": True, "cap": 3, "eff": 1, "why": "load 40 > 코어 24 × 1.5"}
ln = [x for x in jobs.stall_lines(snap, {}, now) if x.startswith("배경 작업 대기")]
assert len(ln) == 1 and "사전 시험 X(40분): 동시 실행 상한 1/3(load 40 > 코어 24 × 1.5)" in ln[0], ln
assert not [x for x in jobs.stall_lines(snap, {"flow": {"jobs": {"wait_warn_minutes": 0}}}, now) if x.startswith("배경 작업 대기")]
assert jobs.brief(snap, now).endswith("동시 실행 상한 1/3(load 40 > 코어 24 × 1.5)"), jobs.brief(snap, now)
PY

# ── KF-54: 한도 문구
check "status: 'hit your weekly limit'처럼 한도의 종류가 낀 문구도 한도 정지로 본다(usage만 받아 놓치던 것) — 시험 출력의 낱말은 그대로 받지 않는다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import status
for s in ("You hit your weekly limit.", "You've hit your usage limit", "you hit your limit", "You hit your 5-hour limit", "hit your session limit — resets 3pm", "Weekly limit reached · resets in 2d"):
    assert status.QUOTA_SCREEN_RX.search(s) and status.QUOTA_STOP_RX.search(s), s
for s in ("the request hit your endpoint", "assert rate_limit == 3"):
    assert not status.QUOTA_STOP_RX.search(s), s
PY

# ── KF-56: 시험 임시 폴더
mkdir -p "$W/kf7-bin" "$W/kf7-home" "$W/kf7-tmp" "$W/kf7-ptw"; (cd "$W/kf7-ptw" && git init -q . 2>/dev/null; printf 'echo "root=$PYTEST_DEBUG_TEMPROOT"\n' > t.sh)
printf '#!/bin/sh\necho "Filesystem 1024-blocks Used Available Capacity Mounted on"\necho "${KF7_FS:-tmpfs} 100 10 90 10%% /tmp"\n' > "$W/kf7-bin/df"; chmod +x "$W/kf7-bin/df"
r7() { (cd "$W/kf7-ptw" && env -u XDG_CACHE_HOME -u KIT_PT_ROOT PATH="$W/kf7-bin:$PATH" HOME="$W/kf7-home" TMPDIR="$W/kf7-tmp" "$@" bash "$G/$T/run_logged.sh" 20 "$W/kf7-ptw/x.log" -- bash t.sh >/dev/null 2>&1; grep -o 'root=.*' "$W/kf7-ptw/x.log" | head -1); }
o1=$(r7 KF7_FS=tmpfs); o2=$(r7 KF7_FS=/dev/sda1); o3=$(r7 KF7_FS=tmpfs KIT_PT_ROOT="$W/kf7-mine")
check "run_logged: 임시 폴더가 메모리(tmpfs)면 시험 임시 폴더를 디스크의 캐시 폴더에 둔다 · 아니면 종전 자리 · KIT_PT_ROOT가 앞선다 — 폴더에 워크트리 경로를 적어 둔다(.kit-top)" bash -c 'd1=${0#root=}; d2=${1#root=}; d3=${2#root=}; case "$d1" in "$3"/kf7-home/.cache/orca-kit/pt/[0-9]*) ;; *) exit 1 ;; esac; case "$d2" in "$3"/kf7-tmp/kit-pt-*/[0-9]*) ;; *) exit 1 ;; esac; case "$d3" in "$3"/kf7-mine/[0-9]*) ;; *) exit 1 ;; esac; test "$(cat "$d1/.kit-top")" = "$(cd "$3/kf7-ptw" && pwd -P)" && test -f "$d2/.kit-top" && test -f "$d3/.kit-top"' "$o1" "$o2" "$o3" "$W"
check "worktree_sweep.sweep_test_tmp: 워크트리가 없어진 폴더는 30분, 살아 있는 워크트리의 폴더는 24시간, 표식 없는 옛 폴더는 6시간 쉬었으면 지운다 — 쓰는 중인 것은 둔다 · --test-tmp" env KIT_PT_ROOT="$W/kf7-pt" TMPDIR="$W/kf7-tmp2" HOME="$W/kf7-home2" XDG_CACHE_HOME="$W/kf7-cache2" python3 - "$W" "$G/$T" <<'PY'
import os, subprocess, sys, time; sys.path.insert(0, "orchestration/tools")
from pathlib import Path
import worktree_sweep as ws
W = Path(sys.argv[1]); root = W / "kf7-pt"; now = time.time()
def mk(name, top, idle_s):
    d = root / name; (d / "pytest-of-u" / "pytest-0").mkdir(parents=True)
    if top is not None:
        (d / ".kit-top").write_text(top + "\n", encoding="utf-8")
    for p in [d / "pytest-of-u" / "pytest-0", d / "pytest-of-u", d] + ([d / ".kit-top"] if top is not None else []):
        os.utime(p, (now - idle_s, now - idle_s))
    return d
live = str(W)
a = mk("101", str(W / "gone-wt"), 31 * 60); b = mk("102", str(W / "gone-wt"), 5 * 60)
c = mk("103", live, 25 * 3600); d = mk("104", live, 3600)
e = mk("105", None, 7 * 3600); f = mk("106", None, 3600)
g = mk("107", live, 25 * 3600); os.utime(g / "pytest-of-u" / "pytest-0", None)      # 안쪽이 방금 바뀌었다: 쓰는 중
(root / "notes").mkdir()                                                             # 숫자 이름이 아니다: 건드리지 않는다
assert ws.test_tmp_parents()[0] == root and len(ws.test_tmp_parents()) == 3
dry = ws.sweep_test_tmp({}, apply=False, now=now)
assert sorted(Path(p).name for p, _ in dry) == ["101", "103", "105"] and all(x.exists() for x in (a, c, e)), dry
assert dict((Path(p).name, w) for p, w in dry) == {"101": "워크트리 없음", "103": "24시간 쉼", "105": "표식 없는 옛 폴더"}
assert sorted(Path(p).name for p, _ in ws.sweep_test_tmp({"cleanup": {"test_tmp_idle_h": 0}}, apply=False, now=now)) == ["101", "105"]
o = subprocess.run([sys.executable, sys.argv[2] + "/worktree_sweep.py", "--test-tmp"], capture_output=True, text=True).stdout
assert "지울 것: " in o and "시험 임시 폴더 3개 — 지우려면 --apply" in o and a.exists(), o
got = ws.sweep_test_tmp({}, apply=True, now=now)
assert len(got) == 3 and not a.exists() and not c.exists() and not e.exists() and all(x.exists() for x in (b, d, f, g, root / "notes"))
PY
check "정지 점검 '임시 폴더 여유 적음': 임시 폴더의 여유가 기준(20%) 아래면 알리고 지우는 명령을 보인다 — 0이면 끔" python3 - <<'PY'
import os, sys; sys.path.insert(0, "orchestration/tools")
import status, worktree_sweep as ws
os.environ["KIT_TMP_WARN_PCT"] = "100"
st = ws.tmp_state({}); assert st and 0 <= st["free_pct"] < 100 and st["path"], st
ln = [x for x in status.tick_lines({"_cfg": {}}) if x.startswith("임시 폴더 여유 적음")]
assert len(ln) == 1 and "worktree_sweep.py --test-tmp --apply" in ln[0] and "여유 " in ln[0], ln
os.environ["KIT_TMP_WARN_PCT"] = "0"
assert ws.tmp_state({}) is None and not [x for x in status.tick_lines({"_cfg": {}}) if x.startswith("임시 폴더")]
del os.environ["KIT_TMP_WARN_PCT"]
assert ws.tmp_state({"status": {"tmp_free_warn_pct": 0}}) is None
PY
unset KF7_LOG
cp "$W/kf7-kit.yaml" orchestration/kit.yaml; cp "$W/kf7-tasks.yaml" orchestration/tasks.yaml; git add -A orchestration >/dev/null 2>&1; git commit -qm "kf7 restore" >/dev/null 2>&1

echo "[kf8] v0.32 결정 → 작업 변경(KF-61) · 지정한 지적만 한 회차 더(KF-58) · 흔들린 시험·다시 줄 세우기(KF-60) · 닫힌 결정의 정지 점검 줄(KF-59) · 손 투입의 자리 대기(KF-51)"
G="$W/kf3"; cd "$G"; T=orchestration/tools
K8="$K5 KIT_RUN_WAIT=5 KIT_GATE_SYNC= KIT_GATE_ROOT=$W/kf8-gate KIT_JOBS_POLL=0.2 KIT_GATE_POLL=0.2 KIT_GATE_PARALLEL=1"
cp orchestration/kit.yaml "$W/kf8-kit.yaml"; cp orchestration/tasks.yaml "$W/kf8-tasks.yaml"
cat > orchestration/tools/launch.sh <<'SH'
#!/usr/bin/env bash
for last; do :; done
echo "$*" >> "${KF3_LAUNCH_LOG:-/dev/null}"; echo "[$last]"; echo "  투입됨"
SH
chmod +x orchestration/tools/launch.sh
check "init: kit.yaml에 새 키(flow.gate.flaky_rerun · flaky_max · flaky_cmd) · 명세·절차 문서(--new · --extend · --requeue · --flaky) — MANAGER.md는 8천 자 안 · launch_wait.json은 커밋하지 않는다" python3 - <<'PY'
import subprocess, yaml
assert subprocess.run(["git", "check-ignore", "-q", "orchestration/state/launch_wait.json"]).returncode == 0, "launch_wait.json이 .gitignore에 없다"
g = yaml.safe_load(open("orchestration/kit.yaml", encoding="utf-8"))["flow"]["gate"]
assert (g["flaky_rerun"], g["flaky_max"], g["flaky_cmd"]) == (1, 5, ""), g
R = lambda p: open("orchestration/sessions/" + p, encoding="utf-8").read()
m = R("MANAGER.md")
assert len(m) <= 8000, len(m)
assert "task_status.py --new <새ID> --from <부모ID>" in m and "task_status.py <ID> --show" in m and "advance.py --extend <ID> --only" in m and "선택지 셋" in m
ms = R("MASTER.md"); assert "셋 중 하나로 답한다" in ms and "다) 지정한 지적만 한 회차 더" in ms and "--extend --only" in ms
ops = R("procedures/manager-ops.md")
assert "jobs.py --requeue <ID>" in ops and "gate.py --flaky" in ops and "--set-guarantee <n>" in ops and "--note '<한 줄>'" in ops and "advance.py --extend <ID> --only H1,M1" in ops
st = R("procedures/stall.md"); assert "실패 n(<ID>)" in st and "지정한 지적만 한 회차 더" in st
PY

# ── KF-61: 결정 → 작업 변경을 도구 한 번으로
check "task_status.insert_task: 부모 항목 바로 뒤에 끼운다(주석·빈 줄·다음 절의 머리 주석 그대로) · 흐름형 부모 · 부모가 없으면 마지막 항목 뒤 · 항목이 없으면 거부 — 여러 줄 목록 칸을 고쳐도 그 줄만" python3 - <<'PY'
import sys, yaml; sys.path.insert(0, "orchestration/tools")
import task_status as ts
src = """# 머리 주석
tasks:
  # ── W1 ──
  - id: R-1
    title: 하나   # 주석
    acceptance: >
      여러 줄
      본문
    status: review

  - id: R-2
    title: 둘
    status: todo

  # ── W2 ──
  - {id: I-1, title: 통합, deps: [R-1, R-2], status: todo}
"""
new = {"id": "R-1b", "title": "후속: 입력 '검증'", "layer": "L2", "deps": ["R-1"], "guarantees": ["a: b만 받는다", "그 밖은 거부"], "status": "todo"}
out = ts.insert_task(src, new, "R-1")
d = yaml.safe_load(out)["tasks"]
assert [t["id"] for t in d] == ["R-1", "R-1b", "R-2", "I-1"] and d[1] == new, d
L = out.split("\n")
i = L.index("  - id: R-1b")
assert L[i - 1] == "" and L[i - 2] == "    status: review" and L[i + 1] == '    title: "후속: 입력 \'검증\'"' and L[i + 6] == "" and L[i + 7] == "  - id: R-2", L[i - 2:i + 8]
assert "    title: 하나   # 주석" in L and "  # ── W2 ──" in L and out.count("#") == src.count("#")
o2 = ts.insert_task(src, dict(new, id="R-9"), "I-1")          # 흐름형 부모 뒤
d2 = yaml.safe_load(o2)["tasks"]; assert [t["id"] for t in d2] == ["R-1", "R-2", "I-1", "R-9"], d2
o3 = ts.insert_task(src, dict(new, id="R-8"), "NOPE")          # 부모가 이 파일에 없다(보관됨): 마지막 항목 뒤
assert [t["id"] for t in yaml.safe_load(o3)["tasks"]][-1] == "R-8"
try:
    ts.insert_task("tasks: []\n", new, ""); raise AssertionError("빈 목록에 끼웠다")
except SystemExit:
    pass
# 여러 줄로 적힌 목록 칸(deps 아래 '- G-0')을 고쳐도 그 줄만 바뀐다(남은 항목 줄 때문에 파일을 통째 다시 쓰지 않는다)
blk = "tasks:\n- id: A\n  deps:\n  - G-0\n  - G-1\n\n  write_scope:\n  - a/\n  status: todo   # 주석\n- id: B\n  deps: []\n"
o4 = ts._set_field(blk, "A", "deps", '["G-0", "X"]'); d4 = yaml.safe_load(o4)["tasks"]
assert d4[0]["deps"] == ["G-0", "X"] and d4[0]["write_scope"] == ["a/"] and d4[1]["deps"] == [] and "# 주석" in o4 and "- G-1" not in o4, o4
o5 = ts._unset_field(blk, "A", "write_scope"); d5 = yaml.safe_load(o5)["tasks"]; assert "write_scope" not in d5[0] and d5[0]["deps"] == ["G-0", "G-1"] and d5[0]["status"] == "todo", o5
assert ts._yval("req/R-1b") == "req/R-1b" and ts._yval("true") == '"true"' and ts._yval("a: b") == '"a: b"' and ts._yval(["x", "y"]) == '["x", "y"]' and ts._yval(3) == "3"
PY
nc=$(grep -c '^ *#' orchestration/tasks.yaml)
od=$(python3 $T/task_status.py --new X-B1b --from X-B1 --title '입력 검증 후속' --guarantee '문자열·정수만 받고 그 밖은 거부한다' --dry-run 2>&1); rd=$?; cmp -s orchestration/tasks.yaml "$W/kf8-tasks.yaml"; same=$?
o=$(python3 $T/task_status.py --new X-B1b --from X-B1 --title '입력 검증 후속' --guarantee '문자열·정수만 받고 그 밖은 거부한다' --guarantee '거부할 때 오류 코드 E-INPUT을 돌려준다' \
     --scope api/b1.py --scope tests/api/test_b1b.py --dep-of I-API --note 'D-107: 검증은 b1.py의 parse() 한 곳에서만' --decision 'D-107 입력 검증을 따로 낸다' 2>&1); rc=$?
check "task_status --new: 후속 작업 하나를 부모 바로 뒤에 쓴다 — 계층·모듈·기준 브랜치·요구는 물려받고 브랜치는 새 ID로 · 통합 작업의 deps에 더한다 · 카드 · 주석은 그대로 · --dry-run은 쓰지 않는다" bash -c 'test "$1" = 0 && test "$3$4" = 00 && grep -q "^(dry-run) X-B1b: 새 작업(부모 X-B1)" <<<"$2" && grep -q "^X-B1b: 새 작업(부모 X-B1) · req/X-B1b ← int/api · deps X-B1 · 보장 2 · 쓰기 범위 2 · I-API.deps +1$" <<<"$0" && ! grep -q "통째 다시 썼다" <<<"$0" && test "$(grep -c "^ *#" orchestration/tasks.yaml)" = "$5" && python3 - <<PY
import sys, yaml; sys.path.insert(0, "orchestration/tools")
import kitlib, validate_dag
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
data, tasks = kitlib.all_tasks(repo, cfg)
ids = [str(t["id"]) for t in data["tasks"]]
assert ids[ids.index("X-B1") + 1] == "X-B1b", ids
t, p = tasks["X-B1b"], tasks["X-B1"]
assert (t["layer"], t["module"], t["base"], t["branch"], t["status"]) == (p["layer"], p["module"], p["base"], "req/X-B1b", "todo"), t
assert t["deps"] == ["X-B1"] and t["write_scope"] == ["api/b1.py", "tests/api/test_b1b.py"] and len(t["guarantees"]) == 2 and t["out_of_scope"] == p["out_of_scope"], t
assert t["notes"] == ["D-107: 검증은 b1.py의 parse() 한 곳에서만"] and "G1 ~ G2" in t["acceptance"] and "agent" not in t and "hold" not in t, t
assert "X-B1b" in tasks["I-API"]["deps"]
c = yaml.safe_load(open("orchestration/state/cards/X-B1b.yaml", encoding="utf-8"))
assert c["status"] == "todo" and "created from X-B1" in c["next"] and "D-107" in c["decisions"][0], c
res = validate_dag.validate(open("orchestration/tasks.yaml", encoding="utf-8").read(), cfg, kitlib.load_archive(repo, cfg))
assert not res["errors"], res["errors"]
assert yaml.safe_load(open("orchestration/tasks.yaml", encoding="utf-8"))["tasks"][ids.index("X-B1b")] == t
PY' "$o" "$rc" "$od" "$rd" "$same" "$nc"
cp orchestration/tasks.yaml "$W/kf8-tasks.after"
e1=$(python3 $T/task_status.py --new X-B1b --from X-B1 --title t --guarantee g 2>&1); r1=$?
e2=$(python3 $T/task_status.py --new X-B1c --title t --guarantee g 2>&1); r2=$?
e3=$(python3 $T/task_status.py --new X-B1c --from X-B1 --title t 2>&1); r3=$?
e4=$(python3 $T/task_status.py --new X-B1c --from X-B1 --title t --guarantee g --dep-of X-B1 2>&1); r4=$?
e5=$(python3 $T/task_status.py --new X-B1c --from X-B1 --title t --guarantee g --dep NOPE-1 2>&1); r5=$?
e6=$(python3 $T/task_status.py --new 'X B1c' --from X-B1 --title t --guarantee g 2>&1); r6=$?
e7=$(python3 $T/task_status.py --new X-B1c --from X-B1 --title t --guarantee X-B2 2>&1); r7=$?
check "task_status --new: 쓰기 전에 모두 확인한다 — 있는 ID · 부모 없음 · 보장 없음 · 순환(--dep-of 부모) · 없는 선행 · ID 꼴 · 문구 칸의 작업 ID는 거부하고 아무것도 바꾸지 않는다" bash -c 'test "$1$2$3$4$5$6$7" = 1111111 && grep -q "이미 있는 작업 ID" <<<"$0" && grep -q -- "--from <부모 작업 ID>가 필요하다" <<<"$8" && grep -q -- "--guarantee" <<<"$9" && grep -q "순환 의존이 생긴다" <<<"${10}" && grep -q "없는 작업 ID다" <<<"${11}" && grep -q "작업 ID 꼴이 아니다" <<<"${12}" && grep -q "작업 ID다 — 문구 칸에 넣지 않는다" <<<"${13}" && cmp -s orchestration/tasks.yaml "${14}"' "$e1" "$r1" "$r2" "$r3" "$r4" "$r5" "$r6" "$r7" "$e2" "$e3" "$e4" "$e5" "$e6" "$e7" "$W/kf8-tasks.after"
o1=$(python3 $T/task_status.py X-B1b --set-guarantee 2 '거부할 때 오류 코드 E-INPUT과 받은 타입을 돌려준다' 2>&1); r1=$?
o2=$(python3 $T/task_status.py X-B1b --set-guarantee 5 'x' 2>&1); r2=$?
o3=$(python3 $T/task_status.py X-B1b --note '시험은 tests/api/test_b1b.py에만 둔다' 2>&1); r3=$?
o4=$(python3 $T/task_status.py X-B1b --show 2>&1); r4=$?
sp=$(python3 $T/render_spec.py X-B1b --stdout 2>&1)
o5=$(python3 $T/task_status.py X-B1b --rm notes 'D-107' 2>&1); r5=$?
check "task_status --set-guarantee · --note · --show: 보장 n번 문구를 바꾸고, 인계 한 줄은 명세의 '인계 사항'에 들어간다(*.extra.md 없이) · 작업 하나만 짧게 본다" bash -c 'test "$1$3$5$7$9" = 01000 && grep -q "^X-B1b: G2 바꿈(보장 2개)" <<<"$0" && grep -q "보장 5번이 없다(지금 2개)" <<<"$2" && grep -q "^X-B1b: notes +1 → notes 2개" <<<"$4" && grep -q "^X-B1b 입력 검증 후속 · status todo" <<<"$6" && grep -q "^  G2: 거부할 때 오류 코드 E-INPUT과 받은 타입을 돌려준다" <<<"$6" && grep -q "^  note: 시험은 tests/api/test_b1b.py에만 둔다" <<<"$6" && grep -q "^  deps: X-B1" <<<"$6" && test "$(wc -l <<<"$6")" -le 12 && grep -q "^## 인계 사항 (매니저)" <<<"${10}" && grep -q "^- D-107: 검증은 b1.py의 parse() 한 곳에서만" <<<"${10}" && grep -q "^- G2: 거부할 때 오류 코드 E-INPUT과 받은 타입을 돌려준다" <<<"${10}" && grep -q "^X-B1b: notes -1 → notes 1개" <<<"$8" && test ! -e orchestration/specs/X-B1b.extra.md' "$o1" "$r1" "$o2" "$r2" "$o3" "$r3" "$o4" "$r4" "$o5" "$r5" "$sp"
check "guard: 매니저가 tasks.yaml·*.extra.md를 열거나 고치면 알린다(읽기·고치기·cat·grep·덧쓰기) — 도구 호출(task_status.py --show)과 렌더된 명세 경고는 그대로" env KIT_GUARD_ROLE=manager TMPDIR="$W/kf8-guard" python3 - <<'PY'
import json, os, subprocess, sys; sys.path.insert(0, "orchestration/tools")
import guard
os.makedirs(os.environ["TMPDIR"], exist_ok=True)
J = guard.judge
for tool, inp in (("Read", {"file_path": "/r/orchestration/tasks.yaml"}), ("Edit", {"file_path": "orchestration/tasks.yaml"}), ("Read", {"file_path": "/r/orchestration/specs/I-API.extra.md"}),
                  ("Write", {"file_path": "orchestration/specs/S-01.extra.md"}), ("Bash", {"command": "grep -n 'R-API-003' orchestration/tasks.yaml"}),
                  ("Bash", {"command": "cd /r && sed -n '120,160p' orchestration/tasks.yaml"}), ("Bash", {"command": "cat orchestration/specs/I-WEB.extra.md"}),
                  ("Bash", {"command": "echo '- 한 줄' >> orchestration/specs/I-WEB.extra.md"})):
    assert J(tool, inp) is guard.HINT_TASKS, (tool, inp, J(tool, inp))
assert "task_status.py <ID> --show" in guard.HINT_TASKS and "--new <ID> --from <parent>" in guard.HINT_TASKS and "--note" in guard.HINT_TASKS
for tool, inp in (("Bash", {"command": "python3 orchestration/tools/task_status.py R-1 --show"}), ("Bash", {"command": "python3 orchestration/tools/task_status.py --new R-1b --from R-1 --title t --guarantee g"}),
                  ("Bash", {"command": "python3 orchestration/tools/validate_dag.py"}), ("Read", {"file_path": "orchestration/kit.yaml"}), ("Bash", {"command": "git status --short"})):
    assert J(tool, inp) is None, (tool, inp, J(tool, inp))
assert J("Read", {"file_path": "orchestration/specs/R-1.md"}) and J("Read", {"file_path": "orchestration/specs/R-1.md"}) is not guard.HINT_TASKS
assert J("Edit", {"file_path": "docs/07_process/02_의사결정기록_v1.md"}) is guard.HINT_BOOK
assert J("Write", {"file_path": "orchestration/specs/R-1.retry-r2.extra.md"}) is guard.HINT_WRITE and J("Bash", {"command": "cat > orchestration/specs/R-1.retry-r2.extra.md <<EOF\nc\nEOF"}) is guard.HINT_WRITE
run = lambda: subprocess.run([sys.executable, "orchestration/tools/guard.py"], input=json.dumps({"session_id": "kf8s", "transcript_path": "", "tool_name": "Read",
                             "tool_input": {"file_path": "orchestration/tasks.yaml"}}), capture_output=True, text=True).stdout
o = json.loads(run())["hookSpecificOutput"]
assert o["hookEventName"] == "PreToolUse" and "does not open tasks.yaml" in o["additionalContext"], o
for _ in range(3):
    last = run()
assert "tasks.yaml/extra.md touch #4" in last and "--show" in last, last
PY
check "usage.growth: 문맥을 키운 것을 파일별로도 센다(읽은 결과 + 실어 보낸 입력) — 교체 기록(manager_ctx.tsv)의 파일 칸 · 예전 줄도 읽힌다" python3 - "$W/kf8-growth.jsonl" <<'PY'
import json, sys; sys.path.insert(0, "orchestration/tools")
import handoff, usage
rows, n = [], 0
def call(name, inp, result):
    global n
    n += 1
    rows.append({"message": {"role": "assistant", "usage": {"input_tokens": 1000 * n}, "content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": inp}]}})
    rows.append({"message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": result}]}})
call("Read", {"file_path": "/r/orchestration/tasks.yaml"}, "x" * 9000)
call("Edit", {"file_path": "/r/orchestration/tasks.yaml", "old_string": "a" * 500, "new_string": "b" * 500}, "ok")
call("Edit", {"file_path": "/r/orchestration/specs/I-API.extra.md", "old_string": "a" * 2000, "new_string": "b" * 2500}, "ok")
call("Bash", {"command": "sed -n '1,80p' docs/07_process/02_의사결정기록_v1.md"}, "y" * 4000)
call("Bash", {"command": "python3 orchestration/tools/status.py --stall"}, "z" * 3000)
call("Bash", {"command": "python3 orchestration/tools/task_status.py R-1 --show | head -3"}, "w" * 300)
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
g = usage.growth(sys.argv[1])
f = {p: (c, k) for p, c, k in g["files"]}
assert list(f)[0] == "orchestration/tasks.yaml" and f["orchestration/tasks.yaml"][1] == 2 and 10000 < f["orchestration/tasks.yaml"][0] < 10200, g["files"]
assert f["orchestration/specs/I-API.extra.md"][1] == 1 and 4500 <= f["orchestration/specs/I-API.extra.md"][0] < 4700, g["files"]
assert any(p.startswith("docs/07_process/") for p in f) and len(f) == 3, g["files"]
t = usage.files_text(g["files"]); assert t.startswith("tasks.yaml 10천 자(2회) · I-API.extra.md 5천 자(1회)"), t
assert usage.files_text([("a.md", 100, 1)]) == ""
assert handoff._files(json.dumps([list(x) for x in g["files"]]))[0][0] == "orchestration/tasks.yaml" and handoff._files("") == [] and handoff._files("{bad") == []
PY

# ── KF-58: 회차 상한 질문의 세 번째 답 — 지정한 지적만 한 회차 더
taske() {   # ID 보장…
  cat >> orchestration/tasks.yaml <<YAML
- id: $1
  title: 한 회차 더 시험 $1
  layer: L2
  module: api
  branch: req/$1
  base: int/api
  deps: []
  reqs: [R-WEB-001]
  write_scope: [api/]
  acceptance: [동작한다]
  guarantees: [정상 종료는 DONE으로 끝난다]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: review
  hold: "회차 상한: 검토 3회(상한 3)"
YAML
}
taske X-E1c; taske X-E2c
for b in X-E1c X-E2c; do git branch -f "req/$b" int/api >/dev/null 2>&1; done
for b in X-E1c X-E2c; do
  low=$(printf '%s' "$b" | tr 'A-Z-' 'a-z_')
  D3 "$b" "ctx_${low}_new" "$(ago 5000)"; D3 "$b-RV" "ctx_${low}_rv1" "$(ago 4500)"; D3 "$b retry-r1" "ctx_${low}_r1" "$(ago 4000)"; D3 "$b-RV-r2" "ctx_${low}_rv2" "$(ago 3500)"
  D3 "$b retry-r2" "ctx_${low}_r2" "$(ago 3000)"; D3 "$b-RV-r3" "ctx_${low}_rv3" "$(ago 600)"
done
python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import kitlib, report
repo = kitlib.repo_root()
for tid in ("X-E1c", "X-E2c"):
    report.write_card(repo, tid, {"id": tid, "status": "review", "review_report": f"{tid}-RV-r3", "open": [
        {"id": "H1", "sev": "H", "family": "state", "one": "normal finish ends LOST instead of DONE"},
        {"id": "M1", "sev": "M", "family": "state", "one": "finally path skips the close hook"},
        {"id": "M3", "sev": "M", "family": "log", "one": "log line lacks the run id"},
        {"id": "L1", "sev": "L", "family": "doc", "one": "docstring is stale"}]})
    p = repo / "orchestration/state/advance" / f"{tid}-RV-r3.report.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("## Findings\n- H1 normal finish ends LOST\n- M1 finally path\n- M3 log line\n- L1 docstring\n", encoding="utf-8")
PY
git add -A orchestration >/dev/null 2>&1; git commit -qm "kf8 extend setup" >/dev/null 2>&1
: > "$W/kf3-launch.log"; : > "$W/kf3.log"
e1=$($K8 python3 $T/advance.py --extend X-E1c 2>&1); r1=$?
e2=$($K8 python3 $T/advance.py --extend X-E1c --only H1,M1 2>&1); r2=$?
e3=$($K8 python3 $T/advance.py --extend X-E1c --only H1,M9 --limits x 2>&1); r3=$?
e4=$($K8 python3 $T/advance.py --extend X-B1 --only H1 --limits x 2>&1); r4=$?
e5=$($K8 python3 $T/advance.py --decide X-E1c --note '한 번 더' 2>&1); r5=$?
od=$($K8 python3 $T/advance.py --extend X-E1c --only H1,M1 --limits 'M3·L1: 로그·문서는 다음 작업으로' --dry-run 2>&1)
check "advance --extend: 고칠 지적(--only)이 있어야 하고, 고치지 않는 지적이 남으면 --limits가 있어야 한다 · 카드에 없는 지적 ID·상한에 걸리지 않은 작업은 거부 · 아무것도 내지 않는다" bash -c 'test "$1$2$3$4$5" = 22222 && grep -q -- "--only <지적 ID,…>가 필요하다" <<<"$0" && grep -q "이번에 고치지 않는 지적이 있다(M3, L1)" <<<"$6" && grep -q "카드의 남은 지적에 없는 ID다(M9) — 있는 것: H1, M1, M3, L1" <<<"$7" && grep -q "검토 회차 상한에 걸린 작업이 아니다" <<<"$8" && grep -q "advance.py --extend X-E1c --only <지적 ID,…>" <<<"$9" && grep -q "^\[자동\] X-E1c: 한 회차 더(마스터 결정) → 보류 해제(회차 상한: 검토 3회(상한 3)) · 회차 상한 4 · 고칠 지적 H1, M1 · 한계 2건 기록 · 보완 투입 --suffix r3 · 마스터에 status(dry-run)" <<<"${10}" && test ! -s "${11}" && grep -A17 "id: X-E1c" orchestration/tasks.yaml | grep -q "hold:" && ! grep -q "^  max_rounds" orchestration/tasks.yaml' "$e1" "$r1" "$r2" "$r3" "$r4" "$r5" "$e2" "$e3" "$e4" "$e5" "$od" "$W/kf3-launch.log"
o=$($K8 python3 $T/advance.py --extend X-E1c --only h1,M1 --limits 'M3·L1: 로그·문서는 다음 작업으로' 2>&1); rc=$?
rv=$(python3 $T/render_spec.py X-E1c --review --suffix r4 --stdout 2>&1)
check "advance --extend: 그 작업의 회차 상한 +1 · 한계를 작업(limits)·의사결정기록에 · 지정한 지적만 고치는 보완 투입 · 마스터에 status — 다음 검토 명세에 '알려진 한계'로 들어간다" bash -c 'test "$1" = 0 && grep -q "^\[자동\] X-E1c: 한 회차 더(마스터 결정) → 보류 해제 · 회차 상한 4 · 보완 투입 --suffix r3 · 마스터에 status" <<<"$0" && grep -q "^\[자동\] X-E1c: 의사결정기록 D-[0-9]* 기록: " <<<"$0" && f=orchestration/state/advance/X-E1c.decision-r3.md && grep -q "^# 한 회차 더 (마스터 결정" $f && grep -q "^- H1: normal finish ends LOST instead of DONE" $f && grep -q "^- M1: finally path" $f && grep -q "알려진 한계로 남긴다 — 고치지 않는다" $f && grep -q "^- M3: log line lacks the run id" $f && grep -q "^- 결정문: M3·L1: 로그·문서는 다음 작업으로" $f && grep -q "^## 앞 검토(X-E1c-RV-r3)의 지적" $f && grep -qx -- "--retry $f --suffix r3 X-E1c" "$2" && grep -q "^orchestration send --to run:run_m3 --type status --subject one more round (as approved): X-E1c" "$3" && grep -q "한 회차 더: H1, M1만 고친다. 한계: M3·L1" docs/07_process/02_의사결정기록_*.md && grep -q "^### 알려진 한계 (결정으로 남긴 것)" <<<"$4" && grep -q "^- M3·L1: 로그·문서는 다음 작업으로" <<<"$4" && grep -q "차단 사유(H)로 삼지 않고" <<<"$4" && python3 - <<PY
import json, sys; sys.path.insert(0, "orchestration/tools")
import advance, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
t = kitlib.all_tasks(repo, cfg)[1]["X-E1c"]
assert t.get("hold") in (None, "") and t["max_rounds"] == 4 and t["limits"] == ["M3·L1: 로그·문서는 다음 작업으로"] and t["status"] == "running", t
assert advance.round_cap(cfg, t, "X-E1c") == 4
ev = [json.loads(x) for x in open("orchestration/state/events.jsonl", encoding="utf-8") if "X-E1c" in x]
assert any(e["kind"] == "advance:결정" and e.get("extend") and e.get("by") == "master" for e in ev), ev[-3:]
PY' "$o" "$rc" "$W/kf3-launch.log" "$W/kf3.log" "$rv"
: > "$W/kf3.log"
check "회차 상한 질문: 선택지 셋(한계를 적고 병합 | 보장 축소 | 지정한 지적만 한 회차 더) — 조사 답이 지적을 분류했고 과제 목적에 닿는 지적이 열려 있으면 '한 회차 더'를 권고하고 명령을 채운다" $K8 python3 - "$W/kf3.log" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import advance, kitlib
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
C = advance.classify_findings
assert C("same family; reachable. class: H1=purpose, M1=new, M3 = carried, L1:carried") == {"H1": "purpose", "M1": "new", "M3": "carried", "L1": "carried"}
assert C("같은 계열 · 닿음. 분류: H1=목적, M1=새 경우, M3=이월") == {"H1": "purpose", "M1": "new", "M3": "carried"} and C("no classes here") == {}
r1 = advance.cap_question(repo, cfg, "X-E2c", {"n": 3, "cap": 3}, "new cases; reachable — smoke path. class: H1=purpose, M1=new, M3=carried, L1=carried", "orchestration/state/advance/X-E2c.ask-q1.md")
r2 = advance.cap_question(repo, cfg, "X-E2c", {"n": 3, "cap": 3}, "same family; not reachable")
log = open(sys.argv[1], encoding="utf-8").read()
q = [b for b in log.split("orchestration send ")[1:] if "--type question" in b]
assert len(q) == 2 and "round cap: X-E2c review 3/3" in q[0], log[-600:]
assert "advance.py --accept X-E2c --limits" in q[0] and "advance.py --decide X-E2c --narrow" in q[0]
assert "C) One more round limited to named findings" in q[0] and "advance.py --extend X-E2c --only H1,M1 --limits 'M3, L1: <one line>'" in q[0] and "Suggested: C — a task-purpose finding is still open (H1)" in q[0], q[0]
assert "advance.py --extend X-E2c --only <finding IDs> --limits '<the rest, one line>'" in q[1] and "Suggested" not in q[1], q[1]
assert "권고: 한 회차 더" in r1 and "권고" not in r2 and "--extend --only" in r2, (r1, r2)
PY

# ── KF-60: 부하에서만 떨어지는 시험 — 떨어진 시험만 따로 다시 돌린다 · 배경 줄에 다시 세우기
cat > "$W/kf8-test.sh" <<'SH'
#!/bin/sh
# 시험 대역: 받은 인자를 적는다. FLAKY가 있으면 전체(시험 ID 없이)로 돌 때 한 건이 떨어지고, 그 시험만(::) 다시 돌리면 통과한다 — REAL_FAIL이 있으면 다시 돌려도 떨어진다. MANY면 여섯 건이 떨어진다
echo "$(basename "$PWD") args=[$*]" >> "$KF8_LOG"
case "$*" in
  *::*) if ls */REAL_FAIL >/dev/null 2>&1; then echo "FAILED tests/api/test_f.py::test_timing - AssertionError: 0.31 > 0.25"; echo "1 failed in 0.02s"; exit 1; fi
        echo "1 passed in 0.02s"; exit 0 ;;
esac
if ls */MANY >/dev/null 2>&1; then for i in 1 2 3 4 5 6; do echo "FAILED tests/api/test_m.py::test_$i - AssertionError"; done; echo "6 failed, 1 passed in 0.10s"; exit 1; fi
if ls */FLAKY >/dev/null 2>&1; then
  echo "=========================== short test summary info ============================"
  echo "FAILED tests/api/test_f.py::test_timing[fast path] - AssertionError: 0.31 > 0.25"; echo "1 failed, 2 passed in 0.10s"; exit 1
fi
echo "3 passed in 0.10s"
SH
python3 - "$W" <<'PY'
import re, sys
p = "orchestration/kit.yaml"; s = open(p, encoding="utf-8").read()
s = re.sub(r"(?m)^  build_cmd:.*$", '  build_cmd: ""', s)
s = re.sub(r"(?m)^  test_cmd:.*$", f'  test_cmd: "sh {sys.argv[1]}/kf8-test.sh"', s)
s = re.sub(r"(?m)^  test_before_review:.*$", "  test_before_review: true", s)
s = re.sub(r"(?m)^    cmd: \"\"(\s+# 시험 경로를 받는 명령.*)$", f'    cmd: "sh {sys.argv[1]}/kf8-test.sh {{tests}}"', s)
assert "kf8-test.sh {tests}" in s, "kit.yaml 꼴이 바뀌었다"
open(p, "w", encoding="utf-8").write(s)
PY
task8() {   # ID 모듈 통합브랜치 상태
  cat >> orchestration/tasks.yaml <<YAML
- id: $1
  title: 흔들린 시험 $1
  layer: L2
  module: $2
  branch: req/$1
  base: $3
  deps: []
  write_scope: [$2/, tests/$2/]
  acceptance: [동작한다]
  guarantees: [한 가지]
  out_of_scope: [나머지]
  agent: claude
  model: claude-test
  status: $4
YAML
}
task8 Z-F1 web int/web review; task8 Z-F2 api int/api running; task8 Z-F3 api int/api running; task8 Z-G1 api int/api review; task8 Z-C1 api int/api running; task8 Z-S1 api int/api review; task8 Z-S2 api int/api review; task8 Z-W1 api int/api review
rm -rf "$W/kf8-wt"; git worktree add -q "$W/kf8-wt" --detach int/api 2>/dev/null
mk8() { local id=$1 base=$2; shift 2; (cd "$W/kf8-wt" && git checkout -q -B "req/$id" "$base" && eval "$*" && git add -A && git commit -qm "[$id] impl"); }
mk8 Z-F1 int/web 'mkdir -p web tests/web && echo "x = 1" > web/zf1.js && : > web/FLAKY && echo t > tests/web/zf1.test.js'
mk8 Z-F2 int/api 'mkdir -p api tests/api && echo "x = 2" > api/zf2.py && : > api/FLAKY && : > api/REAL_FAIL && echo "def test_a(): pass" > tests/api/test_zf2.py'
mk8 Z-F3 int/api 'mkdir -p api tests/api && echo "x = 3" > api/zf3.py && : > api/MANY && echo "def test_a(): pass" > tests/api/test_zf3.py'
mk8 Z-G1 int/api 'mkdir -p api tests/api && echo "x = 4" > api/zg1.py && echo "def test_a(): pass" > tests/api/test_zg1.py'
mk8 Z-C1 int/api 'mkdir -p api tests/api && echo "x = 5" > api/zc1.py && echo "def test_a(): pass" > tests/api/test_zc1.py'
git worktree remove --force "$W/kf8-wt" 2>/dev/null
git add -A orchestration >/dev/null 2>&1; git commit -qm "kf8 gate setup" >/dev/null 2>&1
export KF8_LOG="$W/kf8.log"; : > "$KF8_LOG"; rm -rf "$W/kf8-gate"
check "gate.failed_tests: 시험 요약에서 실패·오류 시험의 ID를 읽는다(매개변수의 빈칸 · 모으기 오류 파일) — 시험 ID가 아닌 줄은 건너뛴다" python3 - "$W/kf8-ft.log" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import gate
open(sys.argv[1], "w", encoding="utf-8").write("""collected 5 items
tests/a.py F.
=== short test summary info ===
FAILED tests/a.py::test_x[a b] - AssertionError: 1 != 2
FAILED tests/a.py::TestK::test_y
ERROR tests/b.py - ImportError: no module
FAILED (failures=1)
ERROR: usage: pytest
FAILED tests/a.py::test_x[a b] - again
2 failed, 1 passed, 1 error in 0.30s
""")
assert gate.failed_tests(sys.argv[1]) == ["tests/a.py::test_x[a b]", "tests/a.py::TestK::test_y", "tests/b.py"], gate.failed_tests(sys.argv[1])
assert gate.failed_tests("/nonexistent/x.log") == []
PY
o=$($K8 KIT_NO_FETCH=1 python3 $T/gate.py --no-push Z-F1 2>&1); rc=$?
fl=$($K8 python3 $T/gate.py --flaky 2>&1)
check "gate: 시험이 떨어지면 떨어진 시험만 한 번 따로 다시 돌린다 — 통과하면 관문은 통과 · 요약과 관문 기록에 '흔들림' · 흔들린 시험 목록(gate.py --flaky)에 쌓인다" bash -c 'test "$1" = 0 && grep -q "^\[참고\] Z-F1: 흔들림 — 떨어진 시험 1개만 따로 다시 돌려 통과했다(tests/api/test_f.py::test_timing\[fast path\])" <<<"$0" && grep -q "^관문 통과(Z-F1): .*흔들림 1(tests/api/test_f.py::test_timing\[fast path\]: 따로 다시 돌려 통과)" <<<"$0" && test "$(wc -l < "$2")" = 2 && test "$(sed -n 1p "$2")" = "int-web args=[]" && test "$(sed -n 2p "$2")" = "int-web args=[tests/api/test_f.py::test_timing[fast path]]" && git merge-base --is-ancestor req/Z-F1 int/web && git show int/web:docs/06_evidence/I-WEB/merge_Z-F1.md | grep -q "^- \`tests/api/test_f.py::test_timing\[fast path\]\`" && grep -q "^흔들린 시험 1개(최근 7일" <<<"$3" && grep -q "^- tests/api/test_f.py::test_timing\[fast path\]: 1회 · .* · Z-F1" <<<"$3" && python3 orchestration/tools/status.py 2>/dev/null | grep -q "^- 흔들린 시험(최근 7일): 1개 — tests/api/test_f.py::test_timing\[fast path\] 1회 → python3 orchestration/tools/gate.py --flaky"' "$o" "$rc" "$KF8_LOG" "$fl"
: > "$KF8_LOG"
o=$($K8 python3 $T/gate.py --check Z-F2 2>&1); rc=$?; n2=$(wc -l < "$KF8_LOG"); : > "$KF8_LOG"
o3=$($K8 python3 $T/gate.py --check Z-F3 2>&1); r3=$?; n3=$(grep -c "args=\[.*::" "$KF8_LOG"); : > "$KF8_LOG"
python3 - <<'PY'
import re
p = "orchestration/kit.yaml"; s = open(p, encoding="utf-8").read()
s2 = re.sub(r"(?m)^    flaky_rerun: 1", "    flaky_rerun: 0", s); assert s2 != s
open(p, "w", encoding="utf-8").write(s2)
PY
o4=$($K8 python3 $T/gate.py --check Z-F2 2>&1); r4=$?; n4=$(grep -c "args=\[.*::" "$KF8_LOG"); : > "$KF8_LOG"
python3 - <<'PY'
p = "orchestration/kit.yaml"; s = open(p, encoding="utf-8").read()
open(p, "w", encoding="utf-8").write(s.replace("    flaky_rerun: 0", "    flaky_rerun: 1"))
PY
check "gate: 다시 돌려도 떨어지면 실패 그대로(rc 1, 무엇을 다시 돌렸는지 함께) · 떨어진 시험이 flaky_max를 넘으면 다시 돌리지 않는다 · flaky_rerun: 0이면 끔 — 목록에 쌓지 않는다" bash -c 'test "$1" = 1 && grep -q "^사전 시험 실패(Z-F2): test 실패(rc 1, .*떨어진 시험 1개를 따로 다시 돌려도 실패(rc 1, 로그 .*test-rerun.log)" <<<"$0" && test "$2" -ge 2 && test "$4" = 1 && ! grep -q "따로 다시" <<<"$3" && test "$5" = 0 && test "$7" = 1 && ! grep -q "따로 다시" <<<"$6" && test "$8" = 0 && test "$(python3 orchestration/tools/gate.py --flaky | grep -c "^- ")" = 1' "$o" "$rc" "$n2" "$o3" "$r3" "$n3" "$o4" "$r4" "$n4"
check "jobs.stats_text: 실패(rc 1 — 시험·빌드)와 멈춤(그 밖 — 충돌·통합 브랜치 움직임)을 가르고 작업 ID를 함께 보인다 · 깨우는 메일 제목도 같다" python3 - <<'PY'
import json, sys, time; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
repo = kitlib.repo_root()
d = jobs.jobs_dir(repo); d.mkdir(parents=True, exist_ok=True)
h = d / "history.jsonl"; keep = h.read_text(encoding="utf-8") if h.is_file() else None
now = time.time()
row = lambda tid, rc, kind="gate": {"key": f"{kind}:{tid}", "kind": kind, "tid": tid, "queued": now - 300, "started": now - 200, "ended": now - 100, "rc": rc, "base": "int/api"}
h.write_text("\n".join(json.dumps(r) for r in (row("Z-A", 0), row("R-API-004e", 1), row("Z-B", 3), row("Z-D", 4), row("Z-P", 1, "check"))) + "\n", encoding="utf-8")
try:
    st = jobs.stats(repo, now)
    assert st["gate"]["failed"] == ["R-API-004e"] and st["gate"]["stopped"] == ["Z-B", "Z-D"] and st["gate"]["fail"] == 3, st
    t = jobs.stats_text(st)
    assert "관문 4건(" in t and "· 실패 1(R-API-004e) · 멈춤 2(Z-B, Z-D))" in t and "사전 시험 1건(" in t and "· 실패 1(Z-P))" in t and t.index("사전 시험") < t.index("관문"), t
    assert "멈춤 2)" in jobs.stats_text({"gate": {"n": 2, "wait_avg": 1, "wait_max": 1, "run_avg": 1, "fail": 2}})      # 예전 꼴(ID 없음)도 읽힌다
finally:
    h.write_text(keep, encoding="utf-8") if keep is not None else h.unlink()
PY
D3 "Z-G1" ctx_zg1_new "$(ago 3000)"; D3 "Z-G1-RV" ctx_zg1_rv1 "$(ago 2000)"; D3 "Z-C1" ctx_zc1_new "$(ago 900)"
python3 - "$W" <<'PY'
import json, sys; sys.path.insert(0, "orchestration/tools")
import kitlib, store
W = sys.argv[1]
json.dump({"run_w3": [{"id": "msg_zc1", "type": "worker_done", "subject": "Z-C1", "body": "result: partial\nreport docs/06_evidence/Z-C1/report.md", "read": 0, "created_at": "NOW",
                       "payload": json.dumps({"dispatchId": "ctx_zc1_new", "outcome": "succeeded"})}]}, open(f"{W}/kf3-inbox.json", "w"))
json.dump([], open(f"{W}/kf3-workers.json", "w"))
repo = kitlib.repo_root()
st = store.kv_get(repo, "advance", {}) or {}
st["processed"] = list(st.get("processed") or []) + ["msg_zc1"]       # 그 보고는 앞 바퀴가 이미 처리했다(사전 시험이 떨어져 [판단]으로 남았다)
store.kv_set(repo, "advance", st, indent=1)
PY
wait8() { python3 - <<'PY'
import sys, time; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
repo = kitlib.repo_root()
for _ in range(300):
    if not any(j.get("state") in ("queued", "running") for j in jobs.snapshot(repo)["items"]):
        break
    time.sleep(0.2)
PY
}
: > "$W/kf3-launch.log"; : > "$W/kf3.log"; : > "$KF8_LOG"
python3 -c "
import sys; sys.path.insert(0, 'orchestration/tools')
import jobs, kitlib
d = jobs.jobs_dir(kitlib.repo_root()); d.mkdir(parents=True, exist_ok=True)
for n in ('queue.json', 'history.jsonl'):
    (d / n).unlink(missing_ok=True)"
o1=$($K8 python3 $T/jobs.py --requeue Z-G1 2>&1); r1=$?
o2=$($K8 python3 $T/jobs.py --requeue Z-C1 check 2>&1); r2=$?
pr=$(python3 -c "import json; print('msg_zc1' in json.load(open('orchestration/state/advance.json')).get('processed', []))")
e1=$($K8 python3 $T/jobs.py --requeue X-B3 2>&1); x1=$?; e2=$($K8 python3 $T/jobs.py --requeue X-E2c 2>&1); x2=$?; e3=$($K8 python3 $T/jobs.py --requeue Z-G1 check 2>&1); x3=$?; e4=$($K8 python3 $T/jobs.py --requeue Z-G1 nope 2>&1); x4=$?
wait8
oa=$($K8 python3 $T/advance.py 2>&1); ra=$?
check "jobs --requeue: 병합 관문·사전 시험을 배경 줄에 다시 세운다(매니저가 gate.py를 붙잡고 돌리지 않는다) — 다음 바퀴가 결과를 받아 잇는다(관문 통과 → merged · 사전 시험 통과 → 검토 투입. '부분' 보고여도 같은 [판단]을 되풀이하지 않는다)" bash -c 'test "$1$3" = 00 && grep -q "^\[자동\] Z-G1: 관문을 배경 줄에 다시 세웠다" <<<"$0" && grep -q "^\[자동\] Z-C1: 사전 시험을 배경 줄에 다시 세웠다" <<<"$2" && test "$4" = False && test "$6" = 0 && grep -q "^\[자동\] Z-G1: 다시 돌림(--requeue) → 병합 관문 통과 · status merged" <<<"$5" && ! grep -q "Z-C1: 부분 완료" <<<"$5" && grep -q "^\[자동\] Z-C1: 부분 보고 · 손으로 세운 사전 시험 통과 → status review · 검토 투입" <<<"$5" && git merge-base --is-ancestor req/Z-G1 int/api && grep -qx -- "--review Z-C1" "$7" && grep -q "jobs:requeue" orchestration/state/events.jsonl && python3 orchestration/tools/jobs.py | grep -q "^배경 작업 없음"' "$o1" "$r1" "$o2" "$r2" "$pr" "$oa" "$ra" "$W/kf3-launch.log"
check "jobs --requeue: 끝난 작업 · 보류 중인 작업 · 마지막 투입이 검토인 작업의 사전 시험 · 모르는 종류는 거부한다" bash -c 'test "$1$3$5" = 222 && test "$7" != 0 && grep -q "이미 merged다" <<<"$0" && grep -q "보류 중이다(hold: 회차 상한" <<<"$2" && grep -q "마지막 투입이 구현 쪽이 아니다(review)" <<<"$4" && grep -q -- "--requeue <ID> \[gate|check\]" <<<"$6"' "$e1" "$x1" "$e2" "$x2" "$e3" "$x3" "$e4" "$x4"

# ── KF-59: 결정이 난 작업은 '검토 반복'·'범위 결정 필요'에서 뺀다
D3 "Z-S1" ctx_zs1_new "$(ago 9000)"; D3 "Z-S1-RV" ctx_zs1_rv1 "$(ago 8000)"; D3 "Z-S2" ctx_zs2_new "$(ago 9000)"; D3 "Z-S2-RV" ctx_zs2_rv1 "$(ago 8000)"
check "status.scope_flags: 마지막 차단 뒤에 결정(한계를 적고 병합 · 범위 결정 · 한 회차 더)이 났거나 병합 관문 줄에 선 작업은 '범위 결정 필요'·'검토 반복'에서 뺀다 — 차단보다 앞선 결정은 풀지 않는다" python3 - <<'PY'
import sys, time; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib, status, store
repo = kitlib.repo_root(); cfg = kitlib.load_config(repo)
tasks = kitlib.all_tasks(repo, cfg)[1]
ago = lambda s, f="%Y-%m-%d %H:%M:%S": time.strftime(f, time.localtime(time.time() - s))
kitlib.log_event(repo, "advance:결정", "Z-S2", text="옛 결정", by="manager")          # 차단보다 앞선 결정으로 만들려고 아래 판정은 '지금'보다 뒤 시각으로 적는다
later = lambda s: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() + s))
for tid in ("Z-S1", "Z-S2"):
    for k in (3, 2, 1):
        store.add_feedback(repo, later(10 - k), tid, 0.3, note="advance: 검토 차단 H 1", category="input-shape", did="")
F = lambda: {f[0]: f for f in status.scope_flags(repo, cfg, tasks, resolved=res)}
res = []; f = F()
assert f["Z-S1"][1] == "범위 결정 필요" and f["Z-S1"][2] == 3 and "Z-S2" in f and not [r for r in res if r[0] in ("Z-S1", "Z-S2")], (f, res)
# 한계를 적고 병합(--accept): 보완이 나가지 않는 결정이다
store.add_event(repo, {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + 60)), "kind": "advance:상한", "task": "Z-S1", "stage": "accept", "text": "한계", "by": "master"})
res = []; f = F()
assert "Z-S1" not in f and "Z-S2" in f and ("Z-S1", "input-shape", "한계를 적고 병합") in res, (f, res)
# 병합 관문 줄에 서 있다
rec, new = jobs.enqueue(repo, "gate", "Z-S2", lead="시험")
res = []; f = F()
assert new and "Z-S2" not in f and ("Z-S2", "input-shape", "관문 줄") in res, (f, res)
with jobs._open(repo) as o:
    o.q[:] = [j for j in o.q if j["tid"] != "Z-S2"]; o.dirty = True
res = []; assert "Z-S2" in F()
store.add_event(repo, {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + 60)), "kind": "advance:결정", "task": "Z-S2", "text": "한 회차 더: H1만", "by": "master", "extend": True})
res = []; f = F()
assert "Z-S2" not in f and ("Z-S2", "input-shape", "한 회차 더") in res, (f, res)
lines = status.scope_lines({"scope_flags": status.scope_flags(repo, cfg, tasks)})
assert not [x for x in lines if "Z-S1" in x or "Z-S2" in x], lines
PY

# ── KF-51(뒤 절반): 손으로 낸 보완·검토 투입이 자리 대기로 미뤄지면 다음 바퀴가 낸다
D3 "Z-W1" ctx_zw1_new "$(ago 5000)"; D3 "Z-W1-RV" ctx_zw1_rv1 "$(ago 4000)"
mkdir -p orchestration/state/advance; echo "- H1 고칠 것" > orchestration/state/advance/Z-W1.manual.md
python3 - "$W" <<'PY'
import json, sys
json.dump({"run_w3": []}, open(f"{sys.argv[1]}/kf3-inbox.json", "w"))
PY
: > "$W/kf3-launch.log"
check "launch.seat_wait_note: 손으로 낸 --retry·--review가 자리 대기로 미뤄지면 적어 둔다(advance가 부른 투입·새 작업 투입·dry-run은 적지 않는다)" python3 - <<'PY'
import argparse, json, os, sys; sys.path.insert(0, "orchestration/tools")
import kitlib, launch, store
repo = kitlib.repo_root()
A = lambda **k: argparse.Namespace(**dict({"retry": None, "review": False, "suffix": "", "dry_run": False}, **k))
os.environ["KIT_ADVANCE"] = "1"
assert launch.seat_wait_note(repo, A(retry="orchestration/state/advance/Z-W1.manual.md", suffix="r1"), "Z-W1", "retry") == ""
del os.environ["KIT_ADVANCE"]
assert launch.seat_wait_note(repo, A(), "Z-W1", "new") == "" and launch.seat_wait_note(repo, A(review=True, dry_run=True), "Z-W1", "review") == ""
assert not (store.kv_get(repo, "launch_wait", {}) or {}).get("items")
msg = launch.seat_wait_note(repo, A(retry=str(repo / "orchestration/state/advance/Z-W1.manual.md"), suffix="r1"), "Z-W1", "retry")
assert "대기 목록에 넣었다" in msg and "다음 advance.py --tick이 낸다" in msg, msg
launch.seat_wait_note(repo, A(retry="orchestration/state/advance/Z-W1.manual.md", suffix="r1"), "Z-W1", "retry")      # 같은 것을 또 내도 하나다
it = store.kv_get(repo, "launch_wait", {})["items"]
assert len(it) == 1 and it[0]["args"] == ["--retry", "orchestration/state/advance/Z-W1.manual.md", "--suffix", "r1", "Z-W1"] and it[0]["after"] == "running", it
PY
sw=$(python3 $T/status.py 2>/dev/null | grep "^- 자리 대기")
o=$($K8 python3 $T/advance.py 2>&1); rc=$?
check "advance: 손 투입의 자리 대기를 대기 목록에 합쳐 자리가 나면 낸다 — 현황에는 그동안 '자리 대기'로 보이고, 낸 뒤에는 목록이 빈다" bash -c 'test "$1" = 0 && grep -q "Z-W1(보완)" <<<"$3" && grep -q "^\[자동\] Z-W1: 대기하던 보완 투입(자리가 났다)" <<<"$0" && grep -qx -- "--retry orchestration/state/advance/Z-W1.manual.md --suffix r1 Z-W1" "$2" && python3 -c "
import json
assert json.load(open(\"orchestration/state/launch_wait.json\"))[\"items\"] == []
assert not json.load(open(\"orchestration/state/advance.json\")).get(\"waiting\")" && grep -A14 "id: Z-W1" orchestration/tasks.yaml | grep -q "status: running"' "$o" "$rc" "$W/kf3-launch.log" "$sw"
unset KF8_LOG
cp "$W/kf8-kit.yaml" orchestration/kit.yaml; cp "$W/kf8-tasks.yaml" orchestration/tasks.yaml; git add -A orchestration docs >/dev/null 2>&1; git commit -qm "kf8 restore" >/dev/null 2>&1

echo "[kf9] v0.32.2 다른 현장(Windows) 피드백: 자식 출력의 글자 꼴 · .sh 실행 · 파일 잠금 없는 장비 · 지킴이 훅 중복 · 원격 탐침 줄 끝 · 매니저 메일 방치 · 교체의 Run"
check "kitlib: 글자 꼴을 정하지 않은 text 호출은 UTF-8로 읽고 못 읽는 바이트에 죽지 않는다 · Windows에서는 .sh 앞에 Git Bash(System32의 WSL bash는 피한다)" python3 - <<'PY'
import subprocess, sys; sys.path.insert(0, "orchestration/tools")
import kitlib
code = "import sys;sys.stdout.buffer.write(bytes([0xec,0x9e,0x90,0x20,0xff,0x20,0x6f,0x6b]))"
assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout == "자 \ufffd ok"
assert subprocess.check_output([sys.executable, "-c", code], universal_newlines=True) == "자 \ufffd ok"
assert subprocess.check_output([sys.executable, "-c", "print(1)"], text=True, encoding="ascii") == "1\n"      # 정한 글자 꼴은 그대로
assert subprocess.run([sys.executable, "-c", code], capture_output=True).stdout[:3] == b"\xec\x9e\x90"          # 바이트 호출은 그대로
A = kitlib.sh_argv
assert A(["C:\\r\\orchestration\\tools\\launch.sh", "--review", "X"], nt=True, bash="B") == ["B", "C:/r/orchestration/tools/launch.sh", "--review", "X"]
assert A(["x/launch.sh", "X"], nt=False) == ["x/launch.sh", "X"] and A(["python3", "a.sh"], nt=True, bash="B") == ["python3", "a.sh"] and A("a.sh b", nt=True) == "a.sh b"
git = lambda n: {"git": "C:/PF/Git/cmd/git.exe", "bash": "C:/Windows/System32/bash.exe"}.get(n)
assert kitlib.bash_exe(nt=True, env={}, which=git, isfile=lambda p: p.replace("\\", "/") == "C:/PF/Git/bin/bash.exe").replace("\\", "/") == "C:/PF/Git/bin/bash.exe"
assert kitlib.bash_exe(nt=True, env={}, which=lambda n: "C:/Windows/System32/bash.exe" if n == "bash" else None, isfile=lambda p: False) == "bash"
assert kitlib.bash_exe(nt=True, env={"KIT_BASH": "D:/b.exe"}) == "D:/b.exe" and kitlib.bash_exe(nt=False, env={}) == "bash"
PY
check "advance.run_tool · gate.stage: 도구를 띄우지 못해도(OSError) 예외로 끊기지 않는다 — 투입은 실패 한 줄, 관문은 구현 실패(1)가 아닌 중단" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
from pathlib import Path
import advance, gate, tempfile
rc, o = advance.run_tool(["/nonexistent/launch.sh", "X"], False)
assert rc == 127 and o.startswith("도구를 띄우지 못했다(launch.sh)"), (rc, o)
d = Path(tempfile.mkdtemp()); real = gate.T; gate.T = Path("/nonexistent")
try:
    rc, _sec, _log, out = gate.stage(".", d, "test", "true", 5, d, False)
finally:
    gate.T = real
assert rc == 127 and out.startswith(gate.NO_RUNNER), (rc, out)
src = Path("orchestration/tools/gate.py").read_text(encoding="utf-8")
assert "if rc == 127 and out.startswith(NO_RUNNER)" in src and src.index("out.startswith(NO_RUNNER)") < src.index('return stop(1, f"{name} 실패(rc {rc}{')
PY
check "jobs: 파일 잠금(fcntl)이 없는 장비에서는 배경 줄을 쓰지 않는다 — 꺼진 것으로 보고 한 줄로 알리며, 실행기를 띄웠다고 하지 않는다" python3 - <<'PY'
import contextlib, io, os, sys; sys.path.insert(0, "orchestration/tools")
import kitlib, jobs
os.environ.pop("KIT_GATE_SYNC", None)   # 이 시험 묶음은 배경 줄을 꺼 두고 돈다
cfg = kitlib.load_config(kitlib.repo_root(None))
assert jobs.unsupported_note(cfg) == "" and kitlib.have_flock()
sys.modules["fcntl"] = None      # import fcntl → ImportError (Windows와 같다)
try:
    assert not kitlib.have_flock() and jobs.enabled({"flow": {"gate_background": True}}) is False
    assert "파일 잠금(fcntl)이 없다" in jobs.unsupported_note({"flow": {"gate_background": True}}) and jobs.unsupported_note({"flow": {"gate_background": False}}) == ""
    assert jobs.ensure_runner(kitlib.repo_root(None)) is False
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert jobs.run(kitlib.repo_root(None), cfg) == 1
    assert "배경 실행기를 띄울 수 없다" in err.getvalue(), err.getvalue()
finally:
    del sys.modules["fcntl"]
assert "unsupported_note(cfg)" in open("orchestration/tools/advance.py", encoding="utf-8").read()
PY
check "harness: 지킴이 훅은 경로를 '/'로 적고, 역슬래시로 적힌 옛 항목도 자기 것으로 알아봐 다시 깔아도 하나다 · hosts: 탐침 스크립트는 LF 바이트로 보낸다" python3 - "$K" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools"); sys.path.append(sys.argv[1] + "/tools")   # hosts.py는 키트에서 바로 돈다(프로젝트에 깔리지 않는다)
import harness, hosts
old = {"hooks": {"PreToolUse": [{"matcher": "x", "hooks": [{"type": "command", "command": 'python3 "C:\\\\Users\\\\u\\\\p\\\\orchestration\\\\tools\\\\guard.py" --mode hint'}]},
                                {"matcher": "x", "hooks": [{"type": "command", "command": 'python3 "C:\\Users\\u\\p\\orchestration\\tools\\guard.py" --mode hint'}]},
                                {"matcher": "o", "hooks": [{"type": "command", "command": "other"}]}]}}
e = harness._guard_entry("/r", "hint")
new = harness._merge_guard(old, e)
cmds = [h["command"] for x in new["hooks"]["PreToolUse"] for h in x["hooks"]]
assert cmds == ["other", 'python3 "/r/orchestration/tools/guard.py" --mode hint'], cmds
assert harness._merge_guard(new, e) == new and "\\" not in e["hooks"][0]["command"]
b = hosts.probe_bytes()
assert isinstance(b, bytes) and b"\r" not in b and b.count(b"\n") > 5
assert "input=probe_bytes()" in open(sys.argv[1] + "/tools/hosts.py", encoding="utf-8").read()
PY
check "정지 점검: 작업 Run 메일함에 오래 남은 미처리 메일(매니저 방치)과 메일함 조회 실패를 줄로 올린다 — 마스터 메일함 줄은 그대로 · mail_stale_hours 0이면 끈다" python3 - <<'PY'
import sys, time; sys.path.insert(0, "orchestration/tools")
import status
iso = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))
m = lambda ago: {"id": "m", "type": "worker_done", "created_at": iso(ago), "handled": False}
class D(dict):
    def __missing__(self, k):
        return []
S = lambda mail, h=2: D({"orca": D({"mail": mail, "workers": [], "settled": {}, "error": None}), "_cfg": {"status": {"mail_stale_hours": h}}, "tasks": {}})
def L(mail, h=2):
    return [x for x in status.stall_lines(S(mail, h), 60) if "메일" in x]
w = {"매니저(작업 Run)": {"run": "run_w", "error": None, "unhandled": [m(8 * 3600), m(3 * 3600), m(600)]}}
ln = L(w)
assert len(ln) == 1 and ln[0].startswith("매니저 메일 미처리 2건(가장 오래된 것 8시간째)") and "advance.py --tick" in ln[0], ln
assert L(w, 0) == [] and L({"매니저(작업 Run)": {"run": "run_w", "error": None, "unhandled": [m(600)]}}) == []
ln = L({"마스터": {"run": "run_m", "error": None, "unhandled": [m(5 * 3600)]}})
assert len(ln) == 1 and ln[0].startswith("마스터 메일 미처리 1건") and "run:run_m" in ln[0], ln
ln = L({"매니저(작업 Run)": {"run": "run_w", "error": "'cp949' codec can't decode byte 0xe2", "unhandled": []}})
assert len(ln) == 1 and ln[0].startswith("매니저(작업 Run) 메일함 조회 실패: 'cp949' codec") and "run:run_w" in ln[0], ln
PY

echo "[kf10] v0.33.0 시험 자리의 차례 · 떠 있는 실행기의 설정 · 일하는 작업만 세기 · 떨어진 시험만 기준과 견주기"
K10="$W/kf10"; rm -rf "${K10:?}"; mkdir -p "$K10/r/orchestration"
(cd "$K10/r" && git init -q . && cp -R "$K/tools" orchestration/tools && printf 'slots:\n  test: 1\n' > orchestration/kit.yaml && git add -A && git commit -qm i && git worktree add -q "$K10/wt" -b old)
ST="$K10/r/orchestration/tools/slot.sh"; SD="$K10/r/.git/orca-kit/slots"
waits10() { for _ in $(seq 1 60); do [ "$(ls "$SD" 2>/dev/null | grep -c '\.wait\.')" -ge "$1" ] && return 0; sleep 0.1; done; return 1; }
if command -v flock >/dev/null; then
(cd "$K10/r"; export KIT_SLOT_POLL=0.3; L="$K10/order"; : > "$L"
 "$ST" test -- sleep 4 2>/dev/null & sleep 0.6
 "$ST" test -- sh -c "echo worker >> $L" 2>/dev/null & waits10 1
 KIT_SLOT_CLASS=check "$ST" test -- sh -c "echo check >> $L" 2>/dev/null & waits10 2
 KIT_SLOT_CLASS=gate KIT_SLOT_TAG=gate:Q-1 "$ST" test -- sh -c "echo gate\${KIT_SLOT_CLASS:-} >> $L" 2>/dev/null & waits10 3
 python3 - "$K10/r" > "$K10/state" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
from pathlib import Path
import kitlib, status, jobs
r = Path(sys.argv[1]); g = status.slot_state(r, kitlib.load_config(r))["test"]
print(len(g["holders"]), len(g["waiters"]), status.slot_waits(g), [w.get("who") for w in g["waiters"] if w["tag"]], jobs.slot_waiting(r))
PY
 wait)
check "slot.sh: 빈자리는 병합 관문 → 사전 시험 → 워커 순으로 받는다(늦게 온 관문이 먼저) · 현황은 부류별 대기 수와 무엇의 관문인지 보인다 · 감싼 명령에는 부류를 물려주지 않는다" bash -c 'test "$(tr "\n" " " < "$0/order")" = "gate check worker " && grep -qF "1 3 (관문 1 · 사전 시험 1 · 워커 1) ['"'관문 Q-1'"'] {'"'gate:Q-1'"'}" "$0/state"' "$K10"
(cd "$K10/r"; export KIT_SLOT_POLL=0.3
 "$ST" test -- sleep 6 2>/dev/null & sleep 0.6
 (cd "$K10/wt" && exec "$ST" test -- sh -c "date +%s > $K10/up" 2>/dev/null) & p=$!; waits10 1
 printf 'slots:\n  test: 2\n' > orchestration/kit.yaml
 for _ in $(seq 1 30); do [ -s "$K10/up" ] && break; sleep 0.1; done
 ls "$SD" | grep -c 'test.1.holder' > "$K10/up.held"; wait $p
 "$ST" test -- sleep 3 2>/dev/null & sleep 0.5      # 자리 2개에 둘이 돈다 → 1로 줄이면 새로 오는 쪽은 둘 다 끝나야 한다
 printf 'slots:\n  test: 1\n' > orchestration/kit.yaml
 "$ST" test -- sh -c "ls $SD | grep -c holder > $K10/down" 2>/dev/null; wait)
check "slot.sh: 자리 수를 기다리는 동안 다시 읽는다 — 올리면 이미 선 줄이 앞 실행이 끝나기 전에 받고(다른 워크트리에서도 메인 체크아웃의 값), 내리면 새로 잡는 쪽부터 지킨다(번호가 아니라 지금 잡힌 수)" bash -c 'test -s "$0/up" && test "$(cat "$0/up.held")" = 1 && test "$(cat "$0/down")" = 1' "$K10"
sleep 60 & alien=$!
(cd "$K10/r"
 printf '%s\t%s\t%s\t%s\n' 1000 "$alien" "$K10/r" "옛 판의 찌꺼기(다른 프로세스가 된 pid)" > "$SD/test.wait.$alien"
 printf '%s\t%s\t%s\t%s\n#\tgate\t%s\t%s\t-\n' 1000 "$$" "$K10/r" "시작 표식이 다르다" "$(( $(date +%s) - 900 ))" 12345 > "$SD/test.wait.$$"
 python3 -c 'import sys; sys.path.insert(0, "orchestration/tools"); import kitlib; print(len(kitlib.slot_entries(".")))' > "$K10/stale"
 KIT_SLOT_POLL=0.3 "$ST" test -- true 2>/dev/null; ls "$SD" | grep -c '\.wait\.' >> "$K10/stale")
kill $alien 2>/dev/null; wait $alien 2>/dev/null
check "slot.sh: 주인이 죽고 pid가 다른 프로세스에 쓰인 대기는 세지 않고(옛 판 · 시작 표식이 다른 것), 남의 차례를 막지 않으며 치운다" bash -c 'test "$(tr "\n" " " < "$0/stale")" = "0 0 "' "$K10"
(cd "$K10/r"; export KIT_SLOT_POLL=0.3; L="$K10/age"; : > "$L"; printf 'slots:\n  test: 1\nflow:\n  slot_age_min: 1\n' > orchestration/kit.yaml
 cat > "$K10/rank.sh" <<'SH'
eval "$(sed -n '/^rank() {/,/^}/p' "$1")"
age=1; printf '%s%s%s' "$(rank worker 0 61)" "$(rank worker 0 59)" "$(rank check 0 59)"; age=0; printf '%s%s' "$(rank worker 0 99999)" "$(rank gate 5 5)"
SH
 /bin/bash "$K10/rank.sh" "$ST" > "$L")
check "slot.sh: slot_age_min을 넘겨 기다린 워커는 관문과 같은 순위가 된다 · 0이면 올리지 않는다" test "$(cat "$K10/age")" = 02120
else echo "  skip slot.sh 차례·자리 수: flock 없음"; fi

# 떠 있는 실행기: 설정 다시 읽기 · 자리만 기다리는 사전 시험은 관문을 막지 않는다
check "배경 실행기: 떠 있는 동안 kit.yaml이 바뀌면 다음 바퀴부터 그 값으로 돈다(고치는 중이라 못 읽으면 앞의 값) · 사전 시험이 시험 자리만 기다리고 있으면 병합 관문을 더 띄운다" python3 - "$K10" <<'PY'
import json, os, sys, threading, time; sys.path.insert(0, "orchestration/tools")
from pathlib import Path
from unittest.mock import patch
import jobs, kitlib
os.environ.update(KIT_JOBS_POLL="0.05"); os.environ.pop("KIT_GATE_PARALLEL", None)
r = Path(sys.argv[1]) / "r"; cy = r / "orchestration/kit.yaml"
cy.write_text("slots: {test: 1}\nflow: {gate: {load: {soft: 0}}}\n", encoding="utf-8")
live, seen, sw = {}, [], set()
class P:
    def __init__(self, cmd, **k):
        self.k = ("check:" if "--check" in cmd else "gate:") + cmd[-1]; live[self.k] = None; seen.append(self.k)
    def poll(self):
        return live[self.k]
def until(f):
    for _ in range(200):
        if f(): return
        time.sleep(0.05)
    raise AssertionError((seen, live, jobs._load(jobs.jobs_dir(r))))
tasks = {i: {"id": i, "base": b} for i, b in (("C1", "a"), ("C2", "a"), ("C3", "a"), ("G1", "a"), ("G2", "a"))}
with patch.object(jobs.subprocess, "Popen", P), patch.object(jobs, "_notify", lambda *a: True), patch.object(kitlib, "all_tasks", lambda *a: ({}, tasks)), \
        patch.object(jobs, "slot_waiting", lambda repo: sw), patch.object(jobs.kitlib, "slots_dir", lambda repo: r / ".git/orca-kit/slots"):
    for i in ("C1", "C2", "C3"):
        jobs.enqueue(r, "check", i, did="d")
    th = threading.Thread(target=jobs.run, args=(r, kitlib.load_config(r)), daemon=True); th.start()
    until(lambda: len(seen) == 1); time.sleep(0.3); assert seen == ["check:C1"], seen
    cy.write_text("slots: {test: [\n", encoding="utf-8"); time.sleep(0.3); assert seen == ["check:C1"] and th.is_alive(), seen
    cy.write_text("slots: {test: 2}\nflow: {gate: {load: {soft: 0}}}\n", encoding="utf-8")
    until(lambda: len(seen) == 2)
    jobs.enqueue(r, "gate", "G1"); jobs.enqueue(r, "gate", "G2"); time.sleep(0.3); assert seen == ["check:C1", "check:C2"], seen
    sw.update({"check:C1", "check:C2"})          # 둘 다 시험 자리를 기다린다
    until(lambda: "gate:G1" in seen); time.sleep(0.3)
    assert seen == ["check:C1", "check:C2", "gate:G1"], seen      # 사전 시험은 더 띄우지 않고, 같은 통합 브랜치의 관문은 차례로
    assert json.loads((jobs.jobs_dir(r) / "runner.json").read_text())["cap"] == 2
    for _ in range(60):
        for k in list(live): live[k] = 0
        if not th.is_alive(): break
        time.sleep(0.1)
    assert not th.is_alive() and len(seen) == 5, seen
PY
check "투입 상한은 일하는 작업만 센다: 관문·사전 시험만 기다리는 작업과 보류는 빼고, 줄을 못 읽으면 모두 센다" python3 - <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
from unittest.mock import patch
import jobs, kitlib
ts = [{"id": "A", "status": "running"}, {"id": "B", "status": "review"}, {"id": "C", "status": "running"}, {"id": "D", "status": "running", "hold": "x"}, {"id": "E", "status": "todo"}]
with patch.object(jobs, "snapshot", lambda r: {"items": [{"tid": "B", "state": "queued"}, {"tid": "E", "state": "queued"}]}):
    assert kitlib.seats_used(".", ts) == (2, 1)
with patch.object(jobs, "snapshot", side_effect=ValueError):
    assert kitlib.seats_used(".", ts) == (3, 0)
assert "kitlib.seats_used(repo, live)" in open("orchestration/tools/advance.py").read() and "kitlib.seats_used(repo, live)" in open("orchestration/tools/drive.py").read()
PY
check "배경 줄: 손으로 세운 사전 시험(--requeue check)은 이번 바퀴가 찾지 않아도 대기 중이면 지우지 않는다 · 끝난 지 오래면 뺀다" python3 - <<'PY'
import sys, time; sys.path.insert(0, "orchestration/tools")
import jobs, kitlib
r = kitlib.repo_root(None); d = jobs.jobs_dir(r); keep = jobs._load(d)
try:
    d.mkdir(parents=True, exist_ok=True); jobs._save(d, [])
    jobs.enqueue(r, "check", "H-1", did="d1", mid="m", hand=True); jobs.enqueue(r, "check", "H-2", did="d2", mid="m")
    assert jobs.prune(r) == 1 and [j["tid"] for j in jobs._load(d)] == ["H-1"]
    assert jobs.by_hand(r, "H-1", "d1") and not jobs.by_hand(r, "H-1", "d9") and jobs.pending(r, "check", "H-1") and not jobs.pending(r, "gate", "H-1")
    with jobs._open(r) as o:
        o.q[0].update(state="done", rc=0, ended=time.time() - 3600); o.dirty = True
    assert jobs.prune(r) == 1 and jobs._load(d) == []
finally:
    jobs._save(d, keep)
PY

# 떨어진 시험만 기준과 견준다: 가짜 pytest(파일에 적힌 시험 이름을 '통과/실패'로 낸다)
cat > "$K10/fakepytest.py" <<'PY'
import os, re, sys
args, log = sys.argv[1:], os.environ["KF10_LOG"]
open(log, "a").write(os.path.basename(os.getcwd()) + " " + " ".join(args) + "\n")
ids = [a for a in args if "::" in a]
files = sorted({a.split("::")[0] for a in ids} or {"tests/" + f for f in os.listdir("tests") if f.endswith(".py")})
have = {f"{f}::{n}": v for f in files for n, v in re.findall(r"def (\w+)\(\): (\w+)", open(f).read())}
miss = [i for i in ids if i not in have]
if miss:
    print("\n".join(f"ERROR: not found: {os.getcwd()}/{i}" for i in miss)); sys.exit(4)
if os.path.exists("KILL"):
    os.kill(os.getpid(), 15)
bad = [i for i in (ids or have) if have[i] == "bad"]
print("\n".join(f"FAILED {i} - assert 0" for i in bad)); print(f"{len(bad)} failed, {len(ids or have) - len(bad)} passed in 0.1s"); sys.exit(1 if bad else 0)
PY
(cd "$K10" && rm -rf g && mkdir -p g/orchestration/state g/tests && cd g && git init -q -b main . && cp -R "$K/tools" orchestration/tools
 cat > orchestration/kit.yaml <<YAML
project: {name: k, test_cmd: "python3 $K10/fakepytest.py", main_branch: main, push_remote: ""}
modules: [{key: api}]
slots: {test: 1}
flow: {pretest: {scope: full, cmd: "python3 $K10/fakepytest.py {tests}"}, gate: {timeout_s: 60, flaky_rerun: 0}}
YAML
 { echo "tasks:"; for i in B-1 B-2 B-3 B-4; do printf -- '- {id: %s, title: t, layer: L2, module: api, branch: req/%s, base: int/api, status: running, deps: [], write_scope: ["**"]}\n' $i $i; done; } > orchestration/tasks.yaml
 printf 'def a(): ok\ndef b(): bad\n' > tests/test_x.py; git add -A; git commit -qm i; git branch int/api
 br() { git checkout -q -B "req/$1" int/api; eval "$2"; git add -A; git commit -qm "[$1] x"; git checkout -q main; }
 br B-1 'echo 1 > n1'; br B-2 'printf "def a(): bad\ndef b(): bad\n" > tests/test_x.py'; br B-3 'printf "def a(): ok\ndef b(): bad\ndef c(): bad\n" > tests/test_x.py'; br B-4 'echo 1 > KILL')
export KF10_LOG="$K10/pt.log"
g10() { : > "$KF10_LOG"; (cd "$K10/g" && KIT_GATE_ROOT="$K10/gr" python3 orchestration/tools/gate.py --check "$1" 2>&1; echo "rc=$?"); }
o1=$(g10 B-1); l1=$(cat "$KF10_LOG"); o2=$(g10 B-1); l2=$(cat "$KF10_LOG"); o3=$(g10 B-2); l3=$(cat "$KF10_LOG"); o4=$(g10 B-3); o5=$(g10 B-4); l5=$(cat "$KF10_LOG")
check "gate --check: 떨어진 시험만 통합 브랜치 단독으로 돌려 가른다 — 기준에서도 떨어지면 rc 5, 전체를 다시 돌리지 않고 같은 커밋의 결과는 다시 쓴다" bash -c 'grep -q "^rc=5$" <<<"$0" && grep -q "떨어진 시험 1개가 기준에서도 모두 떨어진다(tests/test_x.py::b)" <<<"$0" && test "$(sed -n 2p <<<"$1")" = "int-api.base tests/test_x.py::b" && test "$(wc -l <<<"$1" | tr -d " ")" = 2 && grep -q "^rc=5$" <<<"$2" && test "$(wc -l <<<"$3" | tr -d " ")" = 1' "$o1" "$l1" "$o2" "$l2"
check "gate --check: 새로 떨어진 시험이 섞이면 구현 실패(rc 1)이고 원래 떨어지던 것을 따로 적는다 · 기준에 없는 새 시험이 떨어져도 구현 실패" bash -c 'grep -q "^rc=1$" <<<"$0" && grep -q "그 가운데 1개는 통합 브랜치 단독으로도 실패(구현 탓 아님): tests/test_x.py::b" <<<"$0" && test "$(sed -n 2p <<<"$1")" = "int-api.base tests/test_x.py::a" && grep -q "^rc=1$" <<<"$2" && ! grep -q "^rc=5" <<<"$2"' "$o3" "$l3" "$o4"
check "gate --check: 신호로 끝난 시험(손으로 멈춤·메모리 부족)은 시험 결과로 보지 않는다 — 다시 돌리거나 기준과 견주지 않고, 기준 결과로 남기지 않는다" bash -c 'grep -q "신호로 끝남" <<<"$0" && test "$(wc -l <<<"$1" | tr -d " ")" = 1 && ! test -e "$2/g/.git/orca-kit/gate/baseline.json" && grep -q "not 0 <= int(crc.group(1)) <= 128" orchestration/tools/advance.py' "$o5" "$l5" "$K10"
unset KF10_LOG

cp "$W/kf5-launch.real" orchestration/tools/launch.sh
cd "$W"

echo "[kf11] v0.34.0 키트 자동 업데이트(kit_update.py): 방식 · 조용할 때만 · 점검과 되돌리기 · 알림"
K11="$W/kf11"; rm -rf "$K11"; mkdir -p "$K11"
git clone -q "$K" "$K11/kit" 2>/dev/null; git -C "$K11/kit" checkout -q -B main; git -C "$K11/kit" remote remove origin   # 키트 저장소(원격 없음: 이 폴더의 main이 새 판의 출처다)
OK11="$K11/fake-orca"; cat > "$OK11" <<SH
#!/bin/sh
to=""; sub=""; body=""
while [ \$# -gt 0 ]; do case "\$1" in --to) to="\$2"; shift;; --subject) sub="\$2"; shift;; --body) body="\$2"; shift;; esac; shift; done
[ -n "\$to" ] && printf '%s | %s | %s\n' "\$to" "\$sub" "\$body" >> "$K11/mail.log"
echo '{"ok":true}'
SH
chmod +x "$OK11"; : > "$K11/mail.log"
U11="env -u KIT_NO_UPDATE ORCA_CLI_COMMAND=$OK11 KIT_UPDATE_SOURCE=$K11/kit XDG_CACHE_HOME=$K11/cache KIT_UPDATE_POLL=0.2 KIT_UPDATE_BUSY_S=0"
# 새 판 내기: rel <판> <며칠 전> [고치는 명령] — 키트 main에 커밋한다
rel() { (cd "$K11/kit" && echo "$1" > VERSION && sedi "s/^version: .*/version: $1/" kit-manifest.yaml && echo "- (v$1) 시험용 줄 $1" >> docs/UPGRADE-NOTES.md && eval "${3:-true}" && git add -A \
  && GIT_COMMITTER_DATE="$(ago $(($2 * 86400)))" git commit -qm "v$1"); }
inst11() { (P="$K11/$1"; mkdir -p "$P"; cd "$P" && git init -q -b main . && git commit -q --allow-empty -m r && python3 "$K11/kit/skills/orca-orchestration-kit/scripts/kit.py" init --target . --answers "$K/examples/demo-project/answers.yaml" --git-remote '' ${2:-} >/dev/null 2>&1 \
  && sedi 's/^  master_run: .*/  master_run: run_m11/; s/^  work_run: .*/  work_run: run_w11/' orchestration/kit.yaml && git add -A && git commit -qm i); }
up11() { (cd "$K11/p" && $U11 python3 orchestration/tools/kit_update.py "$@" 2>&1; echo "rc=$?"); }
run11() { (cd "$K11/p" && $U11 python3 orchestration/tools/kit_update.py --check >/dev/null 2>&1); up11 --run; }   # 확인 간격(6시간)을 기다리지 않고 새로 본다
ver11() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]+"/.orca-kit/installed.json"))["kit_version"])' "$K11/${1:-p}"; }
inst11 p; inst11 n "--update-mode notify"
check "init: kit.yaml update.mode는 기본 auto · --update-mode notify면 알리기만" bash -c 'grep -q "^  mode: auto  *# auto = " "$0/p/orchestration/kit.yaml" && grep -q "^  mode: notify " "$0/n/orchestration/kit.yaml"' "$K11"
o=$(run11); check "kit_update: 새 판이 없으면 아무것도 하지 않는다 · 알리지 않는다" bash -c 'grep -q "최신이다" <<<"$0" && grep -q "^rc=0$" <<<"$0" && test ! -s "$1/mail.log" && test -z "$(git -C "$1/p" status --porcelain)"' "$o" "$K11"

rel 0.90.0 3 'echo "# v90" >> tools/look.py; echo "새 줄" >> templates/sessions/MANAGER.md'; echo "# 개발 중" >> "$K11/kit/tools/look.py"   # 커밋하지 않은 변경은 새 판이 아니다
sedi '/^update:/,/^  source:/d' "$K11/n/orchestration/kit.yaml"; git -C "$K11/n" commit -qam "옛 설치본처럼 update 칸이 없다"
h0=$(git -C "$K11/n" rev-parse HEAD)
o2=$(cd "$K11/n" && $U11 python3 orchestration/tools/kit_update.py --check 2>&1; test -s "$K11/mail.log" && echo "확인만으로 알렸다"); o=$(cd "$K11/n" && $U11 python3 orchestration/tools/kit_update.py --run 2>&1; $U11 python3 orchestration/tools/kit_update.py --run 2>&1); o3=$(cd "$K11/n" && $U11 python3 orchestration/tools/status.py --no-orca --no-read 2>&1)
check "kit_update notify(칸이 없는 설치본도): 바꾸지 않고 마스터에게 한 번만 알린다 · 현황에 줄이 뜬다" bash -c 'test "$(git -C "$3/n" rev-parse HEAD)" = "$4" && test -z "$(git -C "$3/n" status --porcelain)" && grep -q "알림만" <<<"$0" && grep -q "방식 notify" <<<"$1" && ! grep -q "확인만으로" <<<"$1" && test "$(grep -c "키트 새 판 v0.90.0" "$3/mail.log")" = 1 && grep -q "^run:run_m11 | " "$3/mail.log" && grep -q "^## 키트 업데이트: v.* → v0.90.0 나옴 · 알림만 → 조용한 때에 .*kit_update.py --apply" <<<"$2"' "$o" "$o2" "$o3" "$K11" "$h0"
o=$(cd "$K11/n" && $U11 python3 orchestration/tools/kit_update.py --mode off 2>&1; python3 orchestration/tools/kitcfg.py update.mode; $U11 python3 -c 'import sys; sys.path.insert(0,"orchestration/tools"); import kitlib, kit_update as k; c=kitlib.load_config("."); print(k.mode(c), k.due(__import__("pathlib").Path("."), c), repr(k.line(".", c)))')
check "kit_update --mode: kit.yaml에 칸이 없으면 더한다 · off면 확인하지도 보이지도 않는다" bash -c "grep -q \"^off False ''\$\" <<<\"\$0\" && grep -q '^  mode: \"off\"' \"\$1/n/orchestration/kit.yaml\" && grep -q '키트 새 판\|^harness:' \"\$1/n/orchestration/kit.yaml\"" "$o" "$K11"

: > "$K11/mail.log"; h0=$(git -C "$K11/p" rev-parse HEAD)
same() { test "$(git -C "$K11/p" rev-parse HEAD)" = "$h0" && ! grep -q "# v90" "$K11/p/orchestration/tools/look.py"; }
(cd "$K11/p" && python3 orchestration/tools/task_status.py F-00a running >/dev/null 2>&1; git commit -qam "작업 시작"); h0=$(git -C "$K11/p" rev-parse HEAD)
o=$(run11); check "kit_update auto: 도는 작업이 있으면 바꾸지 않고 기다린다(알리지 않는다 · 현황에 까닭)" bash -c 'grep -q "기다린다: 도는 작업 1개(F-00a)" <<<"$0" && test ! -s "$1"' "$o" "$K11/mail.log"
r1=$(same && echo same); (cd "$K11/p" && python3 orchestration/tools/task_status.py F-00a todo >/dev/null 2>&1; git commit -qam "작업 되돌림"; git checkout -q -b other); o=$(run11)
(cd "$K11/p" && git checkout -q main && echo "# 내 변경" >> orchestration/tools/look.py); o2=$(run11); (cd "$K11/p" && git checkout -q -- orchestration/tools/look.py); h0=$(git -C "$K11/p" rev-parse HEAD)
check "kit_update auto: 메인 체크아웃이 기본 브랜치가 아니거나 바꿀 파일에 커밋 안 한 변경이 있으면 기다린다" bash -c 'test "$2" = same && grep -q "메인 체크아웃의 브랜치가 main이(가) 아니다(지금 other)" <<<"$0" && ! grep -q "update.branch" <<<"$0" && grep -q "커밋하지 않은 변경이 있다(orchestration/tools/look.py)" <<<"$1"' "$o" "$o2" "$r1"
sedi 's/^  delay_h: 24 /  delay_h: 99 /' "$K11/p/orchestration/kit.yaml"; o=$(run11); r1=$(same && echo same); git -C "$K11/p" checkout -q -- orchestration/kit.yaml
check "kit_update auto: 나온 지 update.delay_h가 안 된 판은 적용하지 않는다" bash -c 'grep -q "나온 지 얼마 안 됐다" <<<"$0" && test "$1" = same' "$o" "$r1"
python3 - "$K11/p" "$K11/hold" <<'PY' &
import os, sys, time; sys.path.insert(0, sys.argv[1] + "/orchestration/tools")
import kitlib
with kitlib.run_guard(sys.argv[1], "gate"):
    open(sys.argv[2], "w").close()
    for _ in range(1200):
        if not os.path.exists(sys.argv[2]):
            break
        time.sleep(0.05)
PY
hp11=$!; for _ in $(seq 200); do [ -e "$K11/hold" ] && break; sleep 0.05; done
o=$(run11); r1=$(same && echo same); rm -f "$K11/hold"; wait $hp11
check "kit_update auto: 도는 키트 도구(관문 등)가 있으면 잠금을 쥐지 않고 물러난다" bash -c 'grep -q "기다린다: 키트 도구가 돌고 있어" <<<"$0" && test "$1" = same' "$o" "$r1"

(cd "$K11/p" && printf '\n# 프로젝트 줄\n' >> orchestration/sessions/procedures/stall.md && git commit -qam "프로젝트 수정"; echo "메모" > memo.txt; echo "x" >> docs/README.md; git add memo.txt); h0=$(git -C "$K11/p" rev-parse HEAD)
o=$(run11)
check "kit_update auto: 조용하면 적용하고 키트 경로만 커밋한다 — 다른 변경(올려 둔 것 포함)은 담지 않고, 개발 중인 코드는 쓰지 않고, 프로젝트가 고친 파일은 지킨다" bash -c 'P="$1/p"; grep -q "→ v0.90.0 적용 · 커밋" <<<"$0" && test "$(git -C "$P" rev-parse HEAD~1)" = "$2" && git -C "$P" log -1 --format=%s | grep -q "^\[L0\] orchestration kit v0.90.0 upgrade (자동)$" && f=$(git -C "$P" show --name-only --format= HEAD) && grep -qx "orchestration/tools/look.py" <<<"$f" && grep -qx ".orca-kit/installed.json" <<<"$f" && ! grep -q "memo.txt\|docs/README.md" <<<"$f" && test "$(git -C "$P" status --porcelain | LC_ALL=C sort | tr -d "\n")" = " M docs/README.mdA  memo.txt" && grep -q "# v90" "$P/orchestration/tools/look.py" && ! grep -q "개발 중" "$P/orchestration/tools/look.py" && grep -q "프로젝트 줄" "$P/orchestration/sessions/procedures/stall.md"' "$o" "$K11" "$h0"
check "kit_update auto: 적용을 마스터와 매니저에게 한 번씩 알린다(커밋 · 다시 읽을 세션 문서 · 적용 뒤 볼 것)" bash -c 'm="$0/mail.log"; test "$(wc -l < "$m" | tr -d " ")" = 2 && grep -q "^run:run_m11 | 키트 v.* → v0.90.0 자동 적용 | " "$m" && grep -q "^run:run_w11 | .*MANAGER.md을 다시 읽는다" "$m" && grep -q "^- (v0.90.0) 시험용 줄" "$0/p/.git/orca-kit/update-notes.md"' "$K11"
o=$(run11); check "kit_update auto: 적용한 뒤에는 최신" bash -c 'grep -q "키트 v0.90.0: 최신이다" <<<"$0"' "$o"

# 결함이 있는 판: 점검이 떨어지면 되돌리고 다시 시도하지 않는다
git -C "$K11/kit" checkout -q -- .; rel 0.91.0 3 'sedi "1s/^/raise SystemExit(7)\n/" tools/store.py; echo "# v91" >> tools/look.py; echo "새 도구" > tools/new91.sh; sedi "s#^  - {src: tools/kitfeedback.py,#  - {src: tools/new91.sh, dst: orchestration/tools/new91.sh, kind: managed, module: core}\n&#" kit-manifest.yaml'
: > "$K11/mail.log"; h0=$(git -C "$K11/p" rev-parse HEAD); s0=$(git -C "$K11/p" status --porcelain); t0=$(cd "$K11/p" && cat orchestration/tools/*.py .orca-kit/installed.json | cksum)
o=$(run11); t1=$(cd "$K11/p" && cat orchestration/tools/*.py .orca-kit/installed.json | cksum); o2=$(run11)
check "kit_update auto: 적용 뒤 점검이 떨어지면 모두 되돌리고(새 파일도 지운다) 커밋하지 않는다 · 한 번 알리고 그 판은 다시 시도하지 않는다" bash -c 'P="$2/p"; grep -q "점검 실패" <<<"$0" && grep -q "^rc=1$" <<<"$0" && test "$(git -C "$P" rev-parse HEAD)" = "$3" && test "$(git -C "$P" status --porcelain)" = "$4" && test "$5" = "$6" && test ! -e "$P/orchestration/tools/new91.sh" && grep -q "앞서 실패한 판" <<<"$1" && test "$(wc -l < "$2/mail.log" | tr -d " ")" = 1 && test ! -e "$P/.git/orca-kit/locks/upgrade.pending"' "$o" "$o2" "$K11" "$h0" "$s0" "$t0" "$t1"
rel 0.92.0 3 'sedi "/^raise SystemExit(7)/d" tools/store.py; echo "# v92" >> tools/look.py; sedi "s/^auto_update: true/auto_update: false/" kit-manifest.yaml'
o=$(run11); r1=$(ver11); rel 0.93.0 3 'sedi "s/^auto_update: false/auto_update: true/" kit-manifest.yaml; echo "# v93" >> tools/look.py'
check "kit_update auto: 키트가 auto_update: false로 멈춘 판은 스스로 적용하지 않는다" bash -c 'grep -q "자동 적용을 멈췄다" <<<"$0" && test "$1" = 0.90.0' "$o" "$r1"

# 커밋 중에 멈춤 신호: 반쯤 바뀐 채로 두지 않는다
printf '#!/bin/sh\ntouch "%s/in-hook"; sleep 20\n' "$K11" > "$K11/p/.git/hooks/pre-commit"; chmod +x "$K11/p/.git/hooks/pre-commit"
(cd "$K11/p" && exec python3 "$K11/kit/skills/orca-orchestration-kit/scripts/kit.py" upgrade --target . --auto > "$K11/term.out" 2>&1) & hp11=$!
for _ in $(seq 400); do [ -e "$K11/in-hook" ] && break; sleep 0.05; done
mid=$(grep -c "# v93" "$K11/p/orchestration/tools/look.py"); kill -TERM $hp11; wait $hp11; rm "$K11/p/.git/hooks/pre-commit"
t1=$(cd "$K11/p" && cat orchestration/tools/*.py .orca-kit/installed.json | cksum)
check "upgrade --auto: 커밋 도중 멈춤 신호를 받아도 되돌리고 끝난다(git 잠금·업그레이드 잠금이 남지 않는다)" bash -c 'P="$0/p"; test "$1" = 1 && grep -q "AUTO {\"state\": \"wait\", \"why\": \"멈춤 신호로 끊겼다" "$0/term.out" && test "$2" = "$3" && test "$(git -C "$P" rev-parse HEAD)" = "$4" && test "$(git -C "$P" status --porcelain)" = "$5" && test ! -e "$P/.git/index.lock" && test ! -e "$P/.git/orca-kit/locks/upgrade.pending"' "$K11" "$mid" "$t0" "$t1" "$h0" "$s0"

# 손으로 합칠 파일 · 사람이 부르는 --apply · 바퀴가 띄우는 배경 확인
(cd "$K11/p" && python3 orchestration/tools/task_status.py F-00a running >/dev/null 2>&1; git commit -qam "작업 시작 2")
o=$(up11 --apply); check "kit_update --apply: 사람이 부르면 도는 작업이 있어도 적용한다(방식·기다림과 상관없이)" bash -c 'grep -q "v0.90.0 → v0.93.0 적용" <<<"$0" && test "$1" = 0.93.0' "$o" "$(ver11)"
rel 0.94.0 3 'sedi "1s/.*/# 키트 새 머리 94/" templates/sessions/worker-spec.md'
(cd "$K11/p" && python3 orchestration/tools/task_status.py F-00a todo >/dev/null 2>&1; sedi '1s/.*/# 프로젝트 머리/' orchestration/templates/worker-spec.md; git commit -qam "프로젝트 머리"); : > "$K11/mail.log"; h0=$(git -C "$K11/p" rev-parse HEAD)
o=$(run11); run11 >/dev/null
check "kit_update auto: 손으로 합칠 파일이 있으면 바꾸지 않고 한 번 알린다(.kit-new도 만들지 않는다)" bash -c 'grep -q "합쳐야 할 파일 1개(orchestration/templates/worker-spec.md)" <<<"$0" && grep -q "^rc=4$" <<<"$0" && test "$(git -C "$1/p" rev-parse HEAD)" = "$2" && test ! -e "$1/p/orchestration/templates/worker-spec.md.kit-new" && test "$(grep -c "자동으로 적용하지 않았다" "$1/mail.log")" = 1' "$o" "$K11" "$h0"
(cd "$K11/p" && git checkout -q HEAD~1 -- orchestration/templates/worker-spec.md && git commit -qm "프로젝트 머리 되돌림" -- orchestration/templates/worker-spec.md)
o=$(cd "$K11/p" && $U11 python3 - <<'PY'
import json, sys, time; sys.path.insert(0, "orchestration/tools")
from pathlib import Path
import kit_update as k
st = k.load("."); st["checked"] = time.time(); st["tried"] = st["kicked"] = time.time(); k.save(".", st)
a = k.kick(".")                                  # 방금 시도했다
st = k.load("."); st["tried"] = st["kicked"] = time.time() - 2000; k.save(".", st)
t0 = time.time(); b = k.kick("."); took = time.time() - t0   # 기다리던 판: 다시 시도할 때
c = k.kick(".")
print(a, b, c, took < 2)
for _ in range(400):
    if json.load(open(".orca-kit/installed.json"))["kit_version"] == "0.94.0" and "적용" in (Path(".git/orca-kit/update.log").read_text() or ""):
        print("applied"); break
    time.sleep(0.05)
PY
); check "kit_update.kick: 바퀴는 배경 프로세스만 띄우고 바로 돌아온다 · 방금 시도했으면 띄우지 않는다 · 띄운 것이 적용까지 마친다" bash -c 'test "$(head -1 <<<"$0")" = "False True False True" && grep -qx applied <<<"$0"' "$o"
inst11 b "--update-mode auto"; rel 0.95.0 3 'echo "# v95" >> tools/look.py'
(cd "$K11/b" && git branch -m main ops && git checkout -q --orphan main && git rm -rqf . && echo x > x && git add x && git commit -qm "키트 없는 기본 브랜치" && git checkout -q ops)
b11() { (cd "$K11/b" && $U11 python3 orchestration/tools/kit_update.py --check >/dev/null 2>&1; $U11 python3 orchestration/tools/kit_update.py --run 2>&1); }
o=$(b11); sedi 's/^  branch: "" /  branch: ops /' "$K11/b/orchestration/kit.yaml"; git -C "$K11/b" commit -qam "운영 브랜치를 적는다"; o2=$(b11)
check "kit_update auto: 기본 브랜치에 키트가 없는 저장소는 update.branch에 적은 브랜치에서 적용한다(적기 전에는 기다리며 그 칸을 알려 준다)" bash -c 'grep -q "main에는 키트가 없다.*update.branch에 적는다" <<<"$0" && grep -q "v0.95.0 적용 · 커밋" <<<"$1" && git -C "$2/b" log -1 --format=%s ops | grep -q "v0.95.0 upgrade"' "$o" "$o2" "$K11"
check "자동 업데이트를 부르는 곳: advance --tick · drive · 예약 점검(미리 보기는 부르지 않는다)" bash -c 'cd "$0/tools" && grep -A2 "if not a.dry_run:      # 키트 새 판" advance.py | grep -q "kit_update.kick(repo)" && grep -q "kit_update.kick(repo)" drive.py && grep -q "kit_update.kick(repo)" quota_watch.py' "$K"
echo "[kf12] v0.34.1 배경 실행기가 바뀌어도 도는 일을 잃지 않는다: 이어받기 · 옛 코드의 실행기 바꾸기"
if command -v flock >/dev/null 2>&1 || python3 -c 'import fcntl' 2>/dev/null; then
K12="$W/kf12"; mkdir -p "$K12"
cat > "$K12/t.py" <<'PY'
import json, os, shutil, signal, subprocess, sys, time
from pathlib import Path
case, src, root = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]) / sys.argv[1]
t = root / "orchestration/tools"
shutil.copytree(src, t)
(t / "gate.py").write_text("""import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import jobs
tid = sys.argv[-1]
def main():
    with open("runs", "a") as f: f.write(tid + "\\n")
    time.sleep(float(Path("len").read_text())); print("끝 " + tid); return 1 if tid.endswith("F") else 0
sys.exit(main() if tid.startswith("OLD") else jobs.recorded(main))
""", encoding="utf-8")
(root / "orchestration/kit.yaml").write_text("project: {name: t, main_branch: main}\nslots: {test: 2}\nflow: {gate: {load: {soft: 0}}}\n", encoding="utf-8")
(root / "orchestration/tasks.yaml").write_text("tasks: []\n", encoding="utf-8")
(root / "len").write_text("2")
subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
os.chdir(root); sys.path.insert(0, str(t))
os.environ.update(KIT_JOBS_POLL="0.05"); [os.environ.pop(k, None) for k in ("KIT_GATE_SYNC", "KIT_RUN_LOCKED", "KIT_GATE_PARALLEL", "KIT_DRY")]
import jobs, kitlib
r = kitlib.repo_root(None); d = jobs.jobs_dir(r)
q = lambda: {j["tid"]: j for j in jobs._load(d)}
st = lambda: {k: v["state"] for k, v in q().items()}
pid = lambda: json.loads((d / "runner.json").read_text())["pid"]
runs = lambda: sorted(Path("runs").read_text().split()) if Path("runs").exists() else []
def until(f, what, s=20):
    end = time.time() + s
    while time.time() < end:
        try:
            if f(): return
        except (OSError, ValueError, KeyError): pass
        time.sleep(0.03)
    raise AssertionError((what, q(), runs(), (d / "runner.out").read_text()))
def add(*ids):
    for i in ids: jobs.enqueue(r, "check", i, did="d")
def upgrade():
    with open(t / "jobs.py", "a", encoding="utf-8") as f: f.write("# 새 판\n")
    jobs.code_sig.__globals__["T"] = t
def rec(*ids): return lambda: all(jobs._rec(d, jobs.key_of("check", i, "d")).is_file() for i in ids)
end = lambda: all(s == "done" for s in st().values()) and not jobs.runner_alive(d)
if case == "upgrade":            # 키트를 올렸다: 줄이 비기를 기다리지 않고 실행기만 바뀐다
    add("A", "BF", "C"); assert jobs.ensure_runner(r); until(rec("A", "BF"), "기록")
    p = pid(); assert jobs.ensure_runner(r) is False and pid() == p and not jobs.snapshot(r)["old"]        # 같은 코드면 그대로
    upgrade(); assert jobs.snapshot(r)["old"]
    other = root / "other/tools"; shutil.copytree(t, other)        # 다른 폴더의 판이 부르면 건드리지 않는다
    assert subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import jobs; print(jobs.ensure_runner(sys.argv[2]))", str(other), str(r)], capture_output=True, text=True).stdout.strip() == "False"
    assert pid() == p and jobs.runner_alive(d)
    assert jobs.ensure_runner(r) is True; until(lambda: pid() != p, "새 실행기")
    assert runs() == ["A", "BF"], runs()
    until(end, "끝"); assert runs() == ["A", "BF", "C"], runs()
    assert {k: (v["rc"], v["tries"]) for k, v in q().items()} == {"A": (0, 0), "BF": (1, 0), "C": (0, 0)}, q()
    h = {x["tid"]: x["ended"] - x["started"] for x in jobs.history(r)}; assert len(h) == 3 and all(1.8 < x < 8 for x in h.values()), h
    got = jobs.take(r, jobs.key_of("check", "BF", "d")); assert got["rc"] == 1 and got["out"] == "끝 BF", got
    assert not list(d.glob("check-BF*")), list(d.iterdir())
elif case == "kill":             # 실행기가 갑자기 죽었다: 산 일은 이어받고, 같이 죽은 일만 다시 세운다
    add("A", "B"); assert jobs.ensure_runner(r); until(rec("A", "B"), "기록"); p = pid()
    b = q()["B"]["child"]["pid"]; os.kill(p, signal.SIGKILL); os.kill(b, signal.SIGKILL); until(lambda: not jobs.runner_alive(d), "죽음")
    assert jobs.take(r, jobs.key_of("check", "A", "d")) is None and st() == {"A": "running", "B": "queued"}, q()
    assert jobs.ensure_runner(r); until(end, "끝")
    assert runs() == ["A", "B", "B"] and {k: (v["rc"], v["tries"]) for k, v in q().items()} == {"A": (0, 0), "B": (0, 1)}, (runs(), q())
elif case == "done":             # 실행기가 없는 사이에 끝난 일: 남긴 종료 코드를 받는다
    add("AF"); assert jobs.ensure_runner(r); until(rec("AF"), "기록"); os.kill(pid(), signal.SIGKILL)
    until(lambda: "rc" in json.loads(jobs._rec(d, jobs.key_of("check", "AF", "d")).read_text()), "종료 코드")
    assert jobs.take(r, jobs.key_of("check", "AF", "d")) is None and st() == {"AF": "running"}
    assert jobs.ensure_runner(r); until(end, "끝"); assert runs() == ["AF"] and q()["AF"]["rc"] == 1 and q()["AF"]["tries"] == 0, q()
elif case == "oldgate":          # 종료 코드를 남기지 않는 옛 gate.py가 돌면 실행기를 두고, 끝난 뒤에 바꾼다
    add("OLD1", "N"); assert jobs.ensure_runner(r); until(rec("N"), "기록"); p = pid(); upgrade()
    info = json.loads((d / "runner.json").read_text()); info.pop("code"); (d / "runner.json").write_text(json.dumps(info))        # 표식을 남기지 않는 옛 실행기
    assert jobs.ensure_runner(r) is False and jobs.runner_alive(d)
    o = subprocess.run([sys.executable, str(t / "jobs.py")], capture_output=True, text=True).stdout
    assert "실행기가 키트를 올리기 전 코드로 돈다" in o and "옛 gate.py로 도는 1건" in o, o
    Path("len").write_text("3"); add("M"); until(lambda: rec("M")() and st()["OLD1"] == "done", "옛 일 끝")
    info = json.loads((d / "runner.json").read_text()); assert info["pid"] == p
    assert jobs.ensure_runner(r) is True; until(end, "끝"); assert runs() == ["M", "N", "OLD1"] and all(v["rc"] == 0 and v["tries"] == 0 for v in q().values()), q()
elif case == "lane":             # 이어받은 병합 관문도 그 통합 브랜치의 자리를 쥔다
    (root / "orchestration/tasks.yaml").write_text("tasks:\n  - {id: G1, base: int/a, branch: req/G1}\n  - {id: G2, base: int/a, branch: req/G2}\n  - {id: G3, base: int/b, branch: req/G3}\n", encoding="utf-8")
    jobs.enqueue(r, "gate", "G1"); assert jobs.ensure_runner(r); until(lambda: jobs._rec(d, "gate:G1").is_file(), "기록"); os.kill(pid(), signal.SIGKILL)
    until(lambda: not jobs.runner_alive(d), "죽음"); jobs.enqueue(r, "gate", "G2"); jobs.enqueue(r, "gate", "G3"); assert jobs.ensure_runner(r); until(end, "끝")
    x = q(); assert runs() == ["G1", "G2", "G3"] and x["G2"]["started"] >= x["G1"]["ended"] - 0.2 and x["G3"]["started"] < x["G1"]["ended"], x
elif case == "gate":             # 진짜 gate.py: 출력이 배경 줄의 로그일 때만 기록을 남긴다
    shutil.copy(src / "gate.py", t / "gate.py"); d.mkdir(parents=True, exist_ok=True)
    for f in (d / "check-Z.log", root / "z.log"):
        with open(f, "w") as lf: rc = subprocess.run([sys.executable, str(t / "gate.py"), "--check", "NOPE"], stdout=lf, stderr=subprocess.STDOUT).returncode
        assert rc == 2, (rc, f.read_text())
    x = json.loads((d / "check-Z.log.rc").read_text()); assert x["rc"] == 2 and x["pid"] and x["ended"] >= x["at"], x
    assert not (root / "z.log.rc").exists()
PY
for c in upgrade kill done lane oldgate gate; do python3 "$K12/t.py" $c "$K/tools" "$K12" > "$K12/$c.out" 2>&1 & eval "p12_$c=$!"; done
w12() { eval "wait \$p12_$1" || { tail -3 "$K12/$1.out"; return 1; }; }
check "배경 실행기: 키트를 올려 코드가 바뀌면 다음 바퀴가 실행기만 새로 띄운다 — 도는 일은 이어받아 한 번씩만 돌고 종료 코드·로그·걸린 시간이 남는다(같은 코드 · 다른 폴더의 판이면 그대로)" w12 upgrade
check "배경 실행기가 갑자기 죽어도 산 일은 이어받는다 · 같이 죽은 일만 한 번 다시 세운다" w12 kill
check "배경 실행기가 없는 사이에 끝난 일은 남긴 종료 코드를 받는다(다시 돌리지 않는다)" w12 done
check "이어받은 병합 관문이 도는 동안 같은 통합 브랜치의 병합은 기다리고, 다른 통합 브랜치의 병합은 함께 돈다" w12 lane
check "종료 코드를 남기지 않는 옛 gate.py가 도는 동안은 옛 실행기를 두고(jobs.py가 까닭을 보인다), 그 일이 끝나면 바꾼다" w12 oldgate
check "gate.py: 출력이 배경 줄의 로그일 때만 pid와 종료 코드를 남긴다" w12 gate
else echo "  skip 배경 실행기 이어받기: 파일 잠금 없음"; fi
cd "$W"

echo
echo "결과: 통과 $pass · 실패 $fail  (작업 폴더 $W)"
[ $fail -eq 0 ]
