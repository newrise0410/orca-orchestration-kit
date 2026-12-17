#!/usr/bin/env bash
# 회귀 시험 묶음: update (준비와 쓰는 법: lib.sh · 모두 돌리기: tests/smoke.sh)
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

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

finish
