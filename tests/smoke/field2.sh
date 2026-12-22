#!/usr/bin/env bash
# 회귀 시험 묶음: field2 (준비와 쓰는 법: lib.sh · 모두 돌리기: tests/smoke.sh)
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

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
o=$($K5 python3 $T/advance.py --investigate X-C1 'load()가 data/ 밖 경로를 받는가? 받으면 어느 줄에서' --agent claude-sonnet --dry-run 2>&1)
check "advance --investigate --agent: 에이전트나 라우트 이름으로 조사 워커를 고른다(라우트 이름은 그 에이전트·모델로 푼다)" bash -c 'grep -q "직접 고름: 라우트 claude-sonnet → claude " <<<"$0" && grep -q -- "--agent claude --model " <<<"$0" && ! grep -q -- "--agent claude-sonnet" <<<"$0"' "$o"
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
assert status.transient_match("Error: HTTP 429 Too Many Requests") and status.transient_match("ResourceExhausted: try later") and status.transient_match("ran 429 tests") is None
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
o1=$($K6 python3 $T/advance.py --accept X-B2 --limits '한계' --dry-run 2>&1); r1=$?
o2=$($K6 python3 $T/advance.py --accept X-B2 --limits '한계' --force --by manager --dry-run 2>&1); r2=$?
check "advance --accept: 검토를 한 번도 받지 않은 작업은 닫지 않는다(검토를 먼저) · --force면 닫는다(KF: 1회차 부분 완료가 검토 없이 관문에)" bash -c 'test "$1" = 2 && grep -q "X-B2: 검토를 한 번도 받지 않았다 .*launch.sh --review X-B2" <<<"$0" && test "$3" = 0 && grep -q "^\[자동\] X-B2: 한계를 적고 병합 →" <<<"$2"' "$o1" "$r1" "$o2" "$r2"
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
  && printf '#!/bin/sh\nset -eu\nuv run pytest -q "$@"\n' > scripts/test.sh && printf '#!/bin/sh\nmake check\n' > scripts/other.sh && : > pay/p.py \
  && printf '#!/bin/sh\n# pytest "$@"\ndev_enter test.sh "$@"\nwhich=${1:-all}\npython -m pytest -q common/tests\n' > scripts/wrap.sh )
check "gate.auto_pretest_cmd: pytest를 직접 부르는 명령·인자를 pytest에 넘기는 스크립트만 알아본다 — 이미 경로를 준 명령·셸 연산자·다른 도구는 짐작하지 않는다" python3 - "$W/kf7-tree" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
import gate
t = gate.FsTree(sys.argv[1])
ok = ["pytest -q", "uv run --locked pytest -q -n 4", "python -m pytest -x", "FOO=1 python3 -m pytest", "scripts/test.sh", "sh scripts/test.sh -x",
      "scripts/wrap.sh"]   # 파일 안에 pytest와 "$@"가 있으면 받는다고 본다(v0.37.1: 같은 줄만 보던 v0.37.0 규칙은 인자를 변수로 넘기는 스크립트를 놓쳤다). 틀리면 no_test_output으로 전체를 다시 돈다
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
if [ -f api/USAGE_ONLY ] && [ $# -gt 0 ]; then echo "사용: test.sh [all|unit]" >&2; exit 2; fi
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
task7 Y-C1 api int/api running; task7 Y-N1 api int/api running; task7 Y-U1 api int/api running; task7 Y-F1 web int/web running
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
mk7 Y-U1 int/api 'mkdir -p api tests/api && echo "x = 6" > api/yu1.py && : > api/USAGE_ONLY && : > tests/api/.keep'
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
o=$($K7 python3 $T/gate.py --check Y-U1 2>&1); rc=$?
check "gate --check: 좁힌 명령이 시험 결과 없이 떨어지면(경로를 받지 않는 명령 · rc 2 사용법) 통합 브랜치 탓으로 보지 않고 전체로 다시 돌린다(KF)" bash -c 'test "$1" = 0 && grep -q "^\[참고\] Y-U1: 범위를 좁힌 시험 명령이 시험 결과 없이 rc 2로 끝났다 .*flow.pretest.cmd" <<<"$0" && grep -q "^사전 시험 통과(Y-U1): .*시험 범위 전체" <<<"$0" && ! grep -q "단독으로도" <<<"$0" && test "$(sed -n 1p "$2")" = "int-api args=[tests/api]" && test "$(sed -n 2p "$2")" = "int-api args=[]"' "$o" "$rc" "$KF7_LOG"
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
approve Y-A1 Y-W1 Y-A2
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
o=$($K8 KIT_NO_FETCH=1 python3 $T/gate.py --no-push --approve 시험 Z-F1 2>&1); rc=$?
fl=$($K8 python3 $T/gate.py --flaky 2>&1)
check "gate: 시험이 떨어지면 떨어진 시험만 한 번 따로 다시 돌린다 — 통과하면 관문은 통과 · 요약과 관문 기록에 '흔들림' · 흔들린 시험 목록(gate.py --flaky)에 쌓인다" bash -c 'test "$1" = 0 && grep -q "^\[참고\] Z-F1: 흔들림 — 떨어진 시험 1개만 따로 다시 돌려 통과했다(tests/api/test_f.py::test_timing\[fast path\])" <<<"$0" && grep -q "^관문 통과(Z-F1): .*흔들림 1(tests/api/test_f.py::test_timing\[fast path\]: 따로 다시 돌려 통과)" <<<"$0" && test "$(wc -l < "$2")" -eq 2 && test "$(sed -n 1p "$2")" = "int-web args=[]" && test "$(sed -n 2p "$2")" = "int-web args=[tests/api/test_f.py::test_timing[fast path]]" && git merge-base --is-ancestor req/Z-F1 int/web && git show int/web:docs/06_evidence/I-WEB/merge_Z-F1.md | grep -q "^- \`tests/api/test_f.py::test_timing\[fast path\]\`" && grep -q "^흔들린 시험 1개(최근 7일" <<<"$3" && grep -q "^- tests/api/test_f.py::test_timing\[fast path\]: 1회 · .* · Z-F1" <<<"$3" && python3 orchestration/tools/status.py 2>/dev/null | grep -q "^- 흔들린 시험(최근 7일): 1개 — tests/api/test_f.py::test_timing\[fast path\] 1회 → python3 orchestration/tools/gate.py --flaky"' "$o" "$rc" "$KF8_LOG" "$fl"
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
o1=$($K8 python3 $T/jobs.py --requeue Z-G1 --approve 시험 2>&1); r1=$?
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
# 지정 순서(slot.sh --order): 같은 부류 안에서는 적힌 작업이 적힌 순서로 먼저 받는다 — 늦게 온 R-2가 먼저 온 R-9보다, R-1이 R-2보다 앞
for b in R-9 R-2 R-1; do git -C "$K10/r" worktree add -q "$K10/w-$b" -b "req/$b" 2>/dev/null; done
(cd "$K10/r"; export KIT_SLOT_POLL=0.3; L="$K10/order2"; : > "$L"
 "$ST" --order test R-1 R-2 > "$K10/order-set" 2>&1
 "$ST" test -- sleep 4 2>/dev/null & sleep 0.6
 (cd "$K10/w-R-9" && exec "$ST" test -- sh -c "echo R-9 >> $L") 2>/dev/null & waits10 1
 (cd "$K10/w-R-2" && exec "$ST" test -- sh -c "echo R-2 >> $L") 2>"$K10/r2.err" & waits10 2
 (cd "$K10/w-R-1" && exec "$ST" test -- sh -c "echo R-1 >> $L") 2>/dev/null & waits10 3
 sleep 0.8
 "$ST" --order test > "$K10/order-show" 2>&1
 python3 - "$K10/r" > "$K10/state2" <<'PY'
import sys; sys.path.insert(0, "orchestration/tools")
from pathlib import Path
import kitlib, status
r = Path(sys.argv[1]); g = status.slot_state(r, kitlib.load_config(r))["test"]
print([w["id"] for w in g["waiters"]], g["order"])
PY
 wait
 "$ST" --order test - > /dev/null; test -e "$SD/test.order" && echo left >> "$K10/order-set")
check "slot.sh --order: 같은 부류 안에서는 지정한 작업이 그 순서로 먼저 받는다(적히지 않은 것은 뒤에 온 순서) · 대기는 몇 번째·바로 앞을 적는다 · 현황도 같은 차례 · --order <이름>은 순서와 줄을 보이고 -는 지운다(KF: heavy 순서)" bash -c 'test "$(tr "\n" " " < "$0/order2")" = "R-1 R-2 R-9 " && grep -q "지정 순서: R-1 R-2" "$0/order-set" && ! grep -q left "$0/order-set" && grep -q "차례 [0-9]번째.* · 지정 순서 2번" "$0/r2.err" && grep -q "대기: R-9 (worker" "$0/order-show" && grep -qF "['"'"'R-1'"'"', '"'"'R-2'"'"', '"'"'R-9'"'"'] ['"'"'R-1'"'"', '"'"'R-2'"'"']" "$0/state2"' "$K10"
# KF-21: 관문이 읽는 변경 목록의 한글 파일 이름이 따옴표·8진 이스케이프로 오지 않는다(core.quotePath를 관문 git 호출 전부에서 끈다)
K21="$W/kf21"; rm -rf "${K21:?}"; git init -q "$K21" && git -C "$K21" -c user.name=t -c user.email=t@t commit -q --allow-empty -m init
mkdir -p "$K21/문서" "$K21/api"; echo a > "$K21/문서/설명.md"; echo b > "$K21/api/한글 파일.py"
git -C "$K21" add -A && git -C "$K21" -c user.name=t -c user.email=t@t commit -q -m two
o=$(python3 - "$T" "$K21" <<'PY' 2>&1
import sys; sys.path.insert(0, sys.argv[1])
import gate
names = gate.git(sys.argv[2], "diff", "--name-only", "HEAD~1", "HEAD").splitlines()
assert sorted(names) == ["api/한글 파일.py", "문서/설명.md"], names
cfg = {"flow": {"pretest": {"scope": "affected"}}, "modules": []}
sc = gate.pretest_scope(cfg, {}, gate.FsTree(sys.argv[2]), ["문서/설명.md"], "pytest", "")
assert not sc["full"], sc
print("ok")
PY
)
check "관문 git(KF-21): 한글·공백 파일 이름을 따옴표 없이 읽어 문서 변경은 pretest ignore(**/*.md)에 맞는다" test "$o" = ok
# KF-19: Orca 워커 브랜치는 <사용자>/<id 소문자>(검토 -rv, 보완 -retry-N) — 그래도 지정 순서의 작업 ID로 읽는다
for b in u/r-9 u/r-2-rv u/r-1-retry-2; do git -C "$K10/r" worktree add -q "$K10/w-${b//\//_}" -b "$b" 2>/dev/null; done
(cd "$K10/r"; export KIT_SLOT_POLL=0.3; L="$K10/order3"; : > "$L"
 "$ST" --order test R-1 R-2 > /dev/null 2>&1
 "$ST" test -- sleep 4 2>/dev/null & sleep 0.6
 (cd "$K10/w-u_r-9" && exec "$ST" test -- sh -c "echo R-9 >> $L") 2>/dev/null & waits10 1
 (cd "$K10/w-u_r-2-rv" && exec "$ST" test -- sh -c "echo R-2 >> $L") 2>/dev/null & waits10 2
 (cd "$K10/w-u_r-1-retry-2" && exec "$ST" test -- sh -c "echo R-1 >> $L") 2>/dev/null & waits10 3
 sleep 0.8
 "$ST" --order test > "$K10/order-show3" 2>&1
 wait
 "$ST" --order test - > /dev/null)
check "slot.sh --order(KF-19): Orca 워커 브랜치(<사용자>/r-1-retry-2 · r-2-rv)에서도 작업 ID를 읽어 지정 순서대로 받는다(대소문자 무시)" bash -c 'test "$(tr "\n" " " < "$0/order3")" = "R-1 R-2 R-9 " && grep -q "대기: R-9 (worker" "$0/order-show3"' "$K10"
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


finish
