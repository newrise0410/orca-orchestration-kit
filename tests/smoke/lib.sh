# shellcheck shell=bash
# 회귀 시험의 공통 준비: 대역(가짜 Orca·구독 CLI) · 확인 함수 · 키트 사본 · 시험 프로젝트 설치. 묶음(tests/smoke/<이름>.sh)마다 맨 앞에서 읽는다.
#   bash tests/smoke/<이름>.sh [작업 폴더]   # 묶음 하나만(모두 돌리기: tests/smoke.sh)
PART="$(basename "$0" .sh)"
set -uo pipefail
KITSRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
W="${1:-$(mktemp -d)}"; mkdir -p "$W"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=dev@t.invalid GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=dev@t.invalid
# 하네스 설정(tools/harness.py)이 이 장비의 실제 Claude 설정을 읽지 않게 한다(빈 설정 폴더). 측정도 대역으로
mkdir -p "$W/hhome"; export KIT_HARNESS_HOMES="$W/hhome"; export KIT_CLAUDE_HOMES=""; export KIT_HARNESS_MEASURE_CMD="echo '{\"usage\": {\"input_tokens\": 100, \"cache_creation_input_tokens\": 30000}}'"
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
# 가벼운 작업 경로·묶음 관문(v0.36)도 끈다: 앞의 시험들은 작은 변경도 사전 시험 → 검토 → 관문을, 같은 통합 브랜치의 관문은 하나씩 도는 것을 본다.
# 켜고 보는 시험은 [kf13] light·after·batch·runner·reland
export KIT_LIGHT=off KIT_GATE_BATCH=0
# 통합 브랜치로 가는 관문의 시험 좁히기(v0.38)도 끈다: 앞의 시험들은 관문이 전체 시험을 도는 것을 본다. 켜고 보는 시험은 [kf13] inttest
export KIT_GATE_TEST_SCOPE=full
# 이 장비의 진짜 임시 폴더는 건드리지 않는다(쉬는 시험 임시 폴더 정리 · 임시 폴더 여유 경고는 [kf7]에서 만든 자리로 본다)
export KIT_NO_TMP_SWEEP=1 KIT_TMP_WARN_PCT=0
# 장비의 실제 부하도 보지 않는다: 부하가 높으면 관문의 동시 실행이 하나로 줄어, 함께 도는 것을 보는 시험이 떨어진다(부하 시험은 제 파일을 따로 준다)
export KIT_LOADAVG_FILE="$W/loadavg"; echo "0.10 0.10 0.10" > "$KIT_LOADAVG_FILE"
pass=0; fail=0
ok()  { pass=$((pass+1)); echo "  ok   $1"; }
bad() { fail=$((fail+1)); echo "  FAIL $1"; }
check() { local name=$1; shift; if "$@" >/dev/null 2>&1; then ok "$name"; else bad "$name"; fi; }
has() { grep -q -- "$2" <<<"$1"; }
# GNU·BSD(macOS) 공용: GNU sed만 -i를 인자 없이 받고, GNU date만 -d를 안다. 시험은 이 둘로만 고치고 시각을 만든다
sedi() { if sed --version >/dev/null 2>&1; then sed -i "$@"; else sed -i '' "$@"; fi; }
# approve <ID …>: 작업 브랜치의 지금 커밋을 직접 확인했다고 적는다(검토 없이 관문만 보는 시험)
approve() { python3 -c 'import sys; sys.path.insert(0, "orchestration/tools"); import approval, kitlib
r = kitlib.repo_root(None); c = kitlib.load_config(r); t = kitlib.all_tasks(r, c)[1]
for i in sys.argv[1:]: approval.record(r, i, approval.tip(r, kitlib.git_remote(c), t[i]["branch"]), "hand", why="시험")' "$@"; }
ago() { python3 -c 'import sys,time;print(time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(time.time()-int(sys.argv[1]))))' "$1"; }   # ago <초> → 그만큼 전 '%F %T'

# 키트 사본(git 이력 1개)으로 시험한다 — upgrade 3방향 병합 시험에 이력이 필요하다
K="$W/kit"; rm -rf "${K:?}"; mkdir -p "$K"
(cd "$KITSRC" && git ls-files -co --exclude-standard -z | tar -cf - --null -T - 2>/dev/null) | tar -xf - -C "$K"   # cp --parents는 GNU 전용
git -C "$K" init -q -b main && git -C "$K" add -A && git -C "$K" commit -qm base
KIT="python3 $K/skills/orca-orchestration-kit/scripts/kit.py"

# 여러 묶음이 함께 쓰는 가짜 Orca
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
if cmd == "orchestration worker-show":
    w = next((x for x in load("FAKE2_WORKERS", []) if x.get("dispatchId") == arg("--dispatch")), None)
    if w:
        out(w)
if cmd == "orchestration run-show":
    out({"run": {"id": arg("--id"), "coordinator_handle": load("FAKE2_RUNS", {}).get(arg("--id"))}})
if cmd == "orchestration run-current":
    out({"runId": os.environ.get("FAKE2_BOUND") or None})
if cmd == "orchestration run-use":
    out({"runId": arg("--id")})
if cmd == "terminal list" and os.environ.get("FAKE2_TERMS"):
    out({"terminals": [{"handle": h} for h in load("FAKE2_TERMS", [])]})
if cmd == "terminal close" and os.environ.get("FAKE2_TERMS"):
    if arg("--terminal") in load("FAKE2_STUCK", []):
        print(json.dumps({"ok": False, "error": {"message": "terminal_handle_stale"}})); sys.exit(1)
    json.dump([h for h in load("FAKE2_TERMS", []) if h != arg("--terminal")], open(os.environ["FAKE2_TERMS"], "w"))
if cmd in ("orchestration worker-abandon", "orchestration worker-release", "terminal close", "orchestration send", "orchestration reply", "repo add"):
    out({"id": "msg_out0001"})
if cmd == "worktree list":
    out({"worktrees": []})
if cmd == "repo list":
    out({"repos": []})
print(json.dumps({"ok": False, "error": {"message": "fake: " + cmd}})); sys.exit(1)
PY
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$W/fake-orca-kf2.py" > "$W/fake-orca-kf2"; chmod +x "$W/fake-orca-kf2"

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

# 설치 확인은 한 번만 센다(core). 다른 묶음은 준비가 깨졌으면 거기서 멈춘다
if [ "$PART" != core ]; then
  if [ $fail -ne 0 ]; then echo; echo "결과: 통과 0 · 실패 $fail  (준비에서 멈췄다 · 작업 폴더 $W)"; exit 1; fi
  pass=0
fi
finish() {
  echo
  echo "결과: 통과 $pass · 실패 $fail  (작업 폴더 $W)"
  [ $fail -eq 0 ]
}
