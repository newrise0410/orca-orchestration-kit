#!/usr/bin/env bash
# 회귀 시험 묶음: field1 (준비와 쓰는 법: lib.sh · 모두 돌리기: tests/smoke.sh)
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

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
sedi '/^orca:/,/^[a-z#]/{s/^  model: ""/  model: "claude-opus-5-5"/;s/^  effort: ""/  effort: "high"/;}' orchestration/kit.yaml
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
python3 -c 'import runpy, socket; socket.getfqdn = lambda n="": n; runpy.run_module("http.server", run_name="__main__")' "$P" --bind 127.0.0.1 --directory "$W/kf-other" >/dev/null 2>&1 & op=$!
for i in 1 2 3 4 5 6 7 8 9 10; do python3 -c "import socket,sys; s=socket.socket(); sys.exit(0 if s.connect_ex(('127.0.0.1',$P))==0 else 1)" && break; sleep 0.3; done
sedi "/^dashboard:/,\$ s/^  port: 8765/  port: $P/" orchestration/kit.yaml
o=$(orchestration/tools/dashboard/serve.sh -p "$P" -i 0 2>&1); rc=$?
check "serve.sh: 포트를 다른 프로세스가 쓰고 있으면 빌드 전에 끝낸다(3)" bash -c 'test "$1" = 3 && grep -q "다른 프로세스가 쓰고 있다" <<<"$0"' "$o" "$rc"
mkdir -p "$W/slowdns"; printf 'import socket, time\n_f = socket.getfqdn\ndef _slow(n=""):\n    time.sleep(60); return _f(n)\nsocket.getfqdn = _slow\n' > "$W/slowdns/sitecustomize.py"      # 자기 주소의 이름 찾기가 느린 장비(macOS에서 자주): 그래도 바로 응답해야 한다
DB="env PYTHONPATH=$W/slowdns KIT_DASH_WAIT=40 KIT_SYSTEMCTL=$W/fake-systemctl KIT_LOGINCTL=$W/fake-loginctl KIT_TAILSCALE=$W/fake-tailscale XDG_CONFIG_HOME=$W/kf-xdg KIT_DASH_TAILNET_WAIT=0"
cat > "$W/fake-systemctl" <<SH
#!/bin/sh
echo "\$*" >> "$W/kf-sys.log"
case "\$*" in
  *is-active*) if [ -f "$W/kf-unit-on" ]; then echo active; else echo inactive; exit 3; fi ;;
  *restart*) : > "$W/kf-unit-on"; cd "$G" && python3 -c 'import subprocess, sys; subprocess.Popen(sys.argv[2:], stdout=open(sys.argv[1], "w"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)' "$W/kf-unit.log" orchestration/tools/dashboard/serve.sh -i 0 ;;   # nohup은 macOS CI에서 떼어 내지 못하고 끝난다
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
check "bootstrap dashboard: 이미 떠 있으면 다시 띄우지 않는다" bash -c 'grep -q "이미 떠 있다: http://127.0.0.1:" <<<"$0" && ! grep -q "nohup " <<<"$0"' "$o"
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
check "bootstrap dashboard --persist: 유닛을 깔고 켠 뒤 응답을 확인한다(linger가 꺼져 있으면 켠다)" bash -c 'test "$1" = 0 && grep -q "ExecStart=$2/orchestration/tools/dashboard/serve.sh" "$3" && ! grep -q "@REPO@\|@ORCA@" "$3" && grep -q -- "--user daemon-reload" "$4" && grep -q -- "--user enable " "$4" && grep -q "^enable-linger" "$5" && grep -q "linger: 켰다" <<<"$0" && grep -q "(systemd user .*-dashboard.service).*응답 확인" <<<"$0" || { { echo "rc $1"; tail -12 <<<"$0"; echo "-- 유닛 로그"; tail -8 "$6" 2>&1; } > "$7"; exit 1; }' "$o" "$rc" "$G" "$U" "$W/kf-sys.log" "$W/kf-login.log" "$W/kf-unit.log" "$W/kf-diag"
[ -s "$W/kf-diag" ] && sed 's/^/      /' "$W/kf-diag"; rm -f "$W/kf-diag"      # check는 출력을 버린다: 떨어진 까닭을 로그에 남긴다(macOS CI)
o=$($DB $KIT bootstrap --target "$G" --step dashboard --force 2>&1); rc=$?
check "bootstrap dashboard --force: systemd 유닛이 관리하는 서버는 PID로 끄지 않는다" bash -c 'test "$1" = 1 && grep -q "systemd 유닛 .* 떠 있다" <<<"$0" && kill -0 "$(cat "$2")" || { { echo "rc $1 · pid 파일: $(cat "$2" 2>&1)"; tail -6 <<<"$0"; } > "$3"; exit 1; }' "$o" "$rc" "$PF" "$W/kf-diag"
[ -s "$W/kf-diag" ] && sed 's/^/      /' "$W/kf-diag"; rm -f "$W/kf-diag"
o=$($DB $KIT bootstrap --target "$G" --step dashboard --stop 2>&1)
check "bootstrap dashboard --stop: 유닛을 끄고 서버를 내린다" bash -c 'grep -q -- "--user disable --now" "$0" && ! test -f "$1"' "$W/kf-sys.log" "$PF"
chmod -x orchestration/tools/dashboard/serve.sh
o=$(env KIT_DASH_WAIT=2 KIT_SYSTEMCTL=$W/fake-systemctl $KIT bootstrap --target "$G" --step dashboard 2>&1); rc=$?
check "bootstrap dashboard: 뜨지 않으면 주소를 내지 않고 오류로 끝낸다(1)" bash -c 'test "$1" = 1 && grep -q "오류: 대시보드가 답하지 않는다" <<<"$0" && ! grep -q "^  대시보드: http" <<<"$0"' "$o" "$rc"
chmod +x orchestration/tools/dashboard/serve.sh
kill "$op" 2>/dev/null; wait "$op" 2>/dev/null
# /proc가 없는 장비(macOS): 대시보드를 내릴 때 서버의 명령 줄을 ps로 읽는다(v0.36.0까지 --stop이 서버를 찾지 못했다)
o=$(python3 - "$K/skills/orca-orchestration-kit/scripts/kit.py" <<'PY2'
import importlib.util, os, pathlib, sys
spec = importlib.util.spec_from_file_location("kitpy", sys.argv[1]); k = importlib.util.module_from_spec(spec); spec.loader.exec_module(k)
real = pathlib.Path
k.Path = lambda p, *a: real("/nonexistent" + str(p)) if str(p).startswith("/proc/") else real(p, *a)
print("ps:", "python" in k._cmdline(os.getpid()).lower(), "dead:", k._cmdline(4206649) == "")
PY2
)
check "kit.py: /proc가 없는 장비(macOS)에서는 ps로 서버의 명령 줄을 읽는다 — 대시보드 --stop이 서버를 찾아 내린다" bash -c 'grep -q "ps: True dead: True" <<<"$0"' "$o"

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
# 현장 B2: 앞 매니저가 재기동해 dispatch의 터미널 칸이 낡았다 → 작업 Run을 쥔 터미널을 닫는다 · 마스터가 먼저 읽은 기동 보고도 찾는다(보낸 쪽으로 가린다)
old=$(sed -n 's/^  manager_dispatch: "\(.*\)"/\1/p' orchestration/kit.yaml)
cat > "$W/kf2-workers.json" <<JSON
[{"dispatchId": "$old", "terminal": "term_stale"}, {"dispatchId": "ctx_ab00001", "terminal": "term_newmgr"}]
JSON
echo '{"run_w2": "term_curmgr"}' > "$W/kf2-runs.json"; echo '["term_curmgr", "term_newmgr", "term_master"]' > "$W/kf2-terms.json"
cat > "$W/kf2-inbox.json" <<'JSON'
{"run_m2": [{"id": "msg_old1", "type": "question", "subject": "매니저 기동(교체)", "body": "앞 매니저의 것", "from_handle": "term_curmgr", "read": 1, "created_at": "NOW"},
            {"id": "msg_new1", "type": "question", "subject": "매니저 기동(교체)", "body": "작업 Run run_w2 인수", "from_handle": "term_newmgr", "read": 1, "handled": true, "created_at": "NOW"}]}
JSON
: > "$W/kf2.log"
SW="FAKE2_LOG=$W/kf2.log FAKE2_INBOX=$W/kf2-inbox.json FAKE2_WORKERS=$W/kf2-workers.json FAKE2_RUNS=$W/kf2-runs.json FAKE2_TERMS=$W/kf2-terms.json"
o=$($K2 $SW $KIT bootstrap --target "$G" --step swap --wait 5 2>&1); rc=$?
check "swap(B2): 작업 Run을 쥔 터미널을 닫고(낡은 dispatch 터미널은 건너뜀) · 읽힌 기동 보고도 새 매니저가 보낸 것이면 받는다" bash -c 'test "$1" = 0 && grep -q "교체 끝" <<<"$0" && grep -q "^terminal close --terminal term_curmgr" "$2" && ! grep -q "^terminal close --terminal term_stale" "$2" && ! grep -q "^terminal close --terminal term_newmgr" "$2" && grep -q "^orchestration reply --id msg_new1" "$2" && ! grep -q "reply --id msg_old1" "$2" && grep -q "run-show --id run_w2" "$2"' "$o" "$rc" "$W/kf2.log"
cat > "$W/kf2-workers.json" <<'JSON'
[{"dispatchId": "ctx_ab00001", "terminal": "term_curmgr"}, {"dispatchId": "ctx_ab00002", "terminal": "term_newmgr2"}]
JSON
echo '["term_curmgr", "term_newmgr2"]' > "$W/kf2-terms.json"; echo '["term_curmgr"]' > "$W/kf2-stuck.json"
sedi 's/"from_handle": "term_newmgr"/"from_handle": "term_newmgr2"/' "$W/kf2-inbox.json"
o=$($K2 $SW FAKE2_STUCK=$W/kf2-stuck.json $KIT bootstrap --target "$G" --step swap --wait 5 2>&1); rc=$?
check "swap(B2): 앞 터미널을 못 닫으면 '교체 끝'이라 하지 않고 rc 5와 닫을 명령을 보인다" bash -c 'test "$1" = 5 && grep -q "\[판단\] 앞 매니저 터미널이 아직 살아 있다: term_curmgr" <<<"$0" && grep -q "orca terminal close --terminal term_curmgr" <<<"$0" && ! grep -q "교체 끝" <<<"$0"' "$o" "$rc"
# 현장: drive.py를 새 터미널에서 띄우면 작업 Run에 묶이지 않아 판단 세션 투입이 실패했다 → 시작할 때 스스로 묶는다(다른 살아 있는 터미널이 쥐었으면 가져오지 않는다)
echo '{"run_w2": "term_dead"}' > "$W/kf2-runs.json"; echo '["term_drv"]' > "$W/kf2-terms.json"; : > "$W/kf2.log"
o=$($K2 $SW python3 - "$T" <<'PY' 2>&1
import sys; sys.path.insert(0, sys.argv[1])
import drive, json, os
logs = []
assert drive.ensure_bound("run_w2", "term_drv", logs.append) == ""
assert any("묶었다" in x for x in logs), logs
open(os.environ["FAKE2_RUNS"], "w").write(json.dumps({"run_w2": "term_mgr"})); open(os.environ["FAKE2_TERMS"], "w").write(json.dumps(["term_mgr", "term_drv"]))
why = drive.ensure_bound("run_w2", "term_drv", logs.append)
assert "다른 터미널 term_mgr" in why, why
assert drive.ensure_bound("run_w2", "", logs.append) == ""
print("ok")
PY
)
check "drive.py: 작업 Run에 안 묶였으면 run-use로 묶고, 다른 살아 있는 터미널이 쥐었으면 가져오지 않고 멈출 까닭을 낸다" bash -c 'test "$0" = ok && test "$(grep -c "^orchestration run-use --id run_w2" "$1")" = 1' "$o" "$W/kf2.log"
: > "$W/kf2.log"
o=$($K2 $SW FAKE2_BOUND=run_w2 python3 -c "import sys; sys.path.insert(0, '$T'); import drive; print(drive.ensure_bound('run_w2', 'term_drv', print) or 'EMPTY')" 2>&1)
check "drive.py: 이미 작업 Run에 묶였으면 아무것도 하지 않는다" bash -c 'test "$0" = EMPTY && ! grep -q "run-use" "$1"' "$o" "$W/kf2.log"
# 현장 B1: tick은 이 터미널이 묶이지 않았고 작업 Run을 쥔 살아 있는 터미널도 없을 때만 [판단]을 낸다(스스로 묶지 않는다: 마스터가 가져갈 수 있다)
echo '{"run_w2": "term_dead"}' > "$W/kf2-runs.json"; echo '["term_me"]' > "$W/kf2-terms.json"; : > "$W/kf2.log"
o=$($K2 $SW ORCA_TERMINAL_HANDLE=term_me python3 - "$T" <<'PY' 2>&1
import sys, os, json; sys.path.insert(0, sys.argv[1])
import advance
ln = advance.tick_binding("run_w2")
assert len(ln) == 1 and ln[0].startswith("[판단] 이 터미널(term_me)") and "run-use --id run_w2" in ln[0], ln
os.environ["FAKE2_BOUND"] = "run_m2"
assert advance.tick_binding("run_w2") == []          # 다른 Run(마스터)에 묶였다
del os.environ["FAKE2_BOUND"]
open(os.environ["FAKE2_RUNS"], "w").write(json.dumps({"run_w2": "term_mgr"})); open(os.environ["FAKE2_TERMS"], "w").write(json.dumps(["term_mgr", "term_me"]))
assert advance.tick_binding("run_w2") == []          # 살아 있는 매니저가 쥐고 있다
assert advance.tick_binding("run_w2", dry=True) == []
print("ok")
PY
)
check "advance --tick: 묶이지 않은 터미널 + 작업 Run을 쥔 살아 있는 터미널 없음 → [판단] run-use 안내(스스로 묶지 않는다)" bash -c 'test "$0" = ok && ! grep -q "run-use" "$1"' "$o" "$W/kf2.log"

# KF-35: 피드백 번호는 도구가 매긴다
FB="env KIT_FEEDBACK_FILE=$W/kf2-feedback.md"
printf '# 키트 피드백\n\n### KF-34 손으로 적은 것\n- 관찰: x\n\n### KF-35 또 하나\n- 관찰: y\n' > "$W/kf2-feedback.md"
o=$($FB python3 $T/kitfeedback.py add --title '첫 도구 기록' --seen '관찰' --cost '왕복 1회' --idea '제안' --by 매니저 2>&1)
for i in 1 2 3 4 5 6; do $FB python3 $T/kitfeedback.py add --title "동시 $i" --seen 관찰 >/dev/null 2>&1 & done; wait
check "kitfeedback add: 있는 번호 다음부터 매기고, 여섯 세션이 동시에 적어도 번호가 겹치지 않는다" bash -c 'grep -q "^KF-36 기록" <<<"$0" && test "$(grep -c "^### KF-" "$1")" = 9 && test "$(grep "^### KF-" "$1" | cut -d" " -f2 | sort -u | wc -l | tr -d " ")" = 9 && grep -q "^### KF-42 동시" "$1" && grep -q "^- 비용: 왕복 1회" "$1"' "$o" "$W/kf2-feedback.md"
o=$($FB python3 $T/kitfeedback.py list 2>&1)
check "kitfeedback list · path: 번호와 제목 · 기본 위치는 git 공용 폴더(커밋되지 않는다)" bash -c 'grep -q "^KF-36 첫 도구 기록" <<<"$0" && python3 orchestration/tools/kitfeedback.py path | grep -q "/.git/orca-kit/kit-feedback.md$"' "$o"

finish
