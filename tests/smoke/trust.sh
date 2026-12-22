#!/usr/bin/env bash
# 회귀 시험 묶음: trust (준비와 쓰는 법: lib.sh · 모두 돌리기: tests/smoke.sh)
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

echo "[kf13] v0.35.0 병합 승인을 커밋에 묶는다 · 반영 직전의 경쟁 · 흔들림으로 넘기지 않는 시험 · 긴 관문 중의 키트 적용 · 시험 묶음과 CI"
K13="$W/k13"; mkdir -p "$K13"
cat > "$K13/t.py" <<'PY'
import ast, contextlib, importlib.util, io, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
import yaml
W, SRC, KIT, NAME = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
R = W / NAME
shutil.rmtree(R, ignore_errors=True); shutil.copytree(SRC, R, symlinks=True)
os.chdir(R)
ENV = dict(os.environ, KIT_GATE_ROOT=str(W / (NAME + "-gr")), KIT_NO_SWEEP="1", KIT_NO_FETCH="1", KIT_NO_CLI_UPDATE="1", ORCA_CLI_COMMAND=str(W.parent / "fake-orca-kf2"),
           FAKE2_INBOX=str(W / (NAME + "-inbox.json")), FAKE2_LOG=str(W / (NAME + "-orca.log")))
T = "orchestration/tools/"
if NAME in ("light", "after", "batch", "runner", "reland", "once", "inttest"):    # v0.36: 가벼운 작업 경로·묶음 관문을 켜고 본다(lib.sh가 끈다)
    for k in ("KIT_LIGHT", "KIT_GATE_BATCH"):
        ENV.pop(k, None); os.environ.pop(k, None)
if NAME == "inttest":       # v0.38: 통합 브랜치로 가는 관문의 시험 좁히기를 켜고 본다(lib.sh가 끈다)
    ENV["KIT_GATE_TEST_SCOPE"] = os.environ["KIT_GATE_TEST_SCOPE"] = "affected"


def g(*a, ok=True):
    p = subprocess.run(["git", *a], capture_output=True, text=True)
    assert p.returncode == 0 or not ok, (a, p.stderr)
    return p.stdout.strip()


def tool(name, *a, **env):
    p = subprocess.run([sys.executable, T + name, *a], capture_output=True, text=True, env=dict(ENV, **env))
    return p.returncode, p.stdout + p.stderr


def conf(**gate):
    d = yaml.safe_load(open("orchestration/kit.yaml"))
    d["project"].update(git_remote="", build_cmd="", test_cmd=gate.pop("test", "true")); d["orca"]["work_run"] = "run_t"
    f = d.setdefault("flow", {}); f.update(auto_review=True, auto_gate=True, auto_retry=False); f.setdefault("gate", {}).update(gate)
    f.setdefault("pretest", {})["cmd"] = ""
    yaml.safe_dump(d, open("orchestration/kit.yaml", "w"), allow_unicode=True, sort_keys=False)


def commit(branch, path, text, msg):
    """브랜치에 커밋 하나(체크아웃하지 않는다)."""
    wt = W / f"{NAME}-wt"
    g("worktree", "add", "-q", "--force", str(wt), branch)
    (wt / path).parent.mkdir(parents=True, exist_ok=True); (wt / path).write_text(text)
    subprocess.run(["git", "-C", str(wt), "add", "-A"], check=True); subprocess.run(["git", "-C", str(wt), "commit", "-qm", msg], check=True)
    g("worktree", "remove", "--force", str(wt))
    return g("rev-parse", branch)


def task(tid, **kw):
    p = "orchestration/tasks.yaml"; d = yaml.safe_load(open(p))
    d["tasks"].append({**{"id": tid, "title": tid, "layer": "L2", "module": "api", "branch": f"req/{tid}", "base": "int/api", "deps": [], "write_scope": ["api/"],
                          "acceptance": "x", "guarantees": ["x"], "out_of_scope": ["y"], "status": "review"}, **kw})
    yaml.safe_dump(d, open(p, "w"), allow_unicode=True, sort_keys=False)
    g("branch", "-f", f"req/{tid}", "int/api")
    return commit(f"req/{tid}", f"api/{tid}.txt", "1\n", f"[{tid}] 구현")


def status(tid):
    return next(t["status"] for t in yaml.safe_load(open("orchestration/tasks.yaml"))["tasks"] if t["id"] == tid)


def dispatch(title, did):
    with open("orchestration/state/dispatch.tsv", "a") as f:
        f.write(f"{title}\ttask_{did}\t{did}\t{title.lower().replace(' ', '-')}\t{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - 60))}\tclaude\tclaude-opus-5-5\thigh\t\t3.0\t\n")


BOX = []


def mail(did, body, rep=""):
    BOX.append({"id": f"msg_{len(BOX)}_{did}", "type": "worker_done", "handled": True, "createdAt": int(time.time() * 1000), "subject": "done", "body": body,
                "payload": json.dumps({"taskId": "t", "dispatchId": did, "outcome": "succeeded", **({"reportPath": rep} if rep else {})})})
    json.dump({"messages": BOX, "run_t": BOX}, open(ENV["FAKE2_INBOX"], "w"))
    json.dump(BOX, open(str(W / (NAME + "-box.json")), "w"))


def review(tid, did, verdict, target="", n=""):
    """검토 투입 · 보고서(머리 칸의 target) · 보고 메일."""
    rid = f"{tid}-RV{n}"; dispatch(rid, did)
    g("branch", "-f", f"req/{rid}", "main")
    head = f"---\nkit_report: 1\nid: {rid}\nkind: review\nverdict: {verdict}\n" + (f"target: {target}\n" if target else "") \
        + ("findings:\n- {id: H1, sev: H, family: f, at: 'a:1', one: x}\n" if verdict == "block" else "findings: []\n") + "---\n"
    rep = f"docs/06_evidence/{rid}/report.md"
    commit(f"req/{rid}", rep, head, f"[{rid}] 보고")
    mail(did, "verdict: pass · H 0 · M 0" if verdict == "pass" else "verdict: block · H 1 · M 0 · family: f", rep)


def approvals():
    p = Path("orchestration/state/approvals.json")
    return json.loads(p.read_text()) if p.is_file() else {}


def tip(b):
    return g("rev-parse", b)


sys.path.insert(0, str(R / "orchestration/tools"))
g("branch", "-f", "int/api", "main"); conf()


# ───────────────────────── 승인
def t_review():
    s = task("T-1"); review("T-1", "ctx_r1", "pass", s)
    late = commit("req/T-1", "api/T-1.txt", "2\n", "[T-1] 검토 뒤의 수정")
    base = tip("int/api")
    rc, o = tool("advance.py")
    assert "[판단] T-1: 검토 통과(실적 pass) → 병합 관문을 내지 않았다: 승인한 커밋 " + s[:9] in o and "검토하지 않은 커밋 1개: " + late[:9] + " [T-1] 검토 뒤의 수정" in o, o
    e = approvals()["T-1"]; assert e["sha"] == s and e["by"] == "review" and e["did"] == "ctx_r1", e
    rc, o = tool("gate.py", "T-1"); assert rc == 7 and "launch.sh --review" in o and "--accept T-1" in o and tip("int/api") == base and status("T-1") == "review", (rc, o)
    rc, o = tool("gate.py", "--ready"); assert rc == 7 and tip("int/api") == base, (rc, o)
    rc, o = tool("jobs.py", "--requeue", "T-1", KIT_GATE_SYNC=""); assert rc == 7 and "줄에 세우지 않았다" in o and "배경 작업 없음" in tool("jobs.py")[1], (rc, o)
    rc, o = tool("approval.py", "T-1"); assert rc == 7 and "검토하지 않은 커밋 1개" in o, (rc, o)
    # 새 커밋까지 다시 검토하면 병합된다. 관문 기록에 승인이 남는다
    review("T-1", "ctx_r2", "pass", late, "-r2"); rc, o = tool("advance.py")
    assert "[자동] T-1: 검토 통과(실적 pass) → 병합 관문 통과" in o and status("T-1") == "merged", o
    rec = g("show", "int/api:docs/06_evidence/I-API/merge_T-1.md"); assert f"- 승인: 검토 통과 ctx_r2 · 커밋 {late[:9]}" in rec, rec
    ev = [json.loads(x) for x in open("orchestration/state/events.jsonl")]; assert [x for x in ev if x["kind"] == "gate" and x.get("result") == "pass"][-1]["approved"] == late


def t_base():
    """통합 브랜치를 합친 커밋(손으로 푼 충돌 포함)과 증적 커밋은 받는다. 합치면서 들어온 남의 커밋은 세지 않는다."""
    s = task("T-2"); import approval
    commit("int/api", "api/T-2.txt", "base\n", "[I-API] 같은 파일"); commit("int/api", "api/o.txt", "o\n", "[I-API] 남의 구현")
    approval.record(R, "T-2", s, "review", did="ctx_x")
    wt = W / f"{NAME}-m"; g("worktree", "add", "-q", str(wt), "req/T-2")
    subprocess.run(["git", "-C", str(wt), "merge", "-q", "int/api"], capture_output=True)
    (wt / "api/T-2.txt").write_text("both\n"); subprocess.run(["git", "-C", str(wt), "add", "-A"]); subprocess.run(["git", "-C", str(wt), "commit", "-qm", "충돌 해결"], check=True)
    g("worktree", "remove", "--force", str(wt))
    commit("req/T-2", "docs/06_evidence/T-2/run.log", "ok\n", "[T-2] 증적")
    rc, o = tool("gate.py", "T-2"); assert rc == 0 and status("T-2") == "merged", (rc, o)
    rec = g("show", "int/api:docs/06_evidence/I-API/merge_T-2.md")
    assert "그 뒤: 통합 브랜치 병합 1개(손으로 푼 파일: api/T-2.txt) · 증적 커밋 1개" in rec, rec
    # 다른 작업 브랜치를 합쳤는데 그것이 아직 통합 브랜치에 없으면, 그 커밋은 검토하지 않은 것이다
    s3 = task("T-3"); approval.record(R, "T-3", s3, "review"); task("T-4")
    g("worktree", "add", "-q", str(wt), "req/T-3"); subprocess.run(["git", "-C", str(wt), "merge", "-q", "--no-edit", "req/T-4"], check=True, capture_output=True); g("worktree", "remove", "--force", str(wt))
    rc, o = tool("gate.py", "T-3"); assert rc == 7 and "[T-4] 구현" in o, (rc, o)


def t_accept():
    """한계를 적고 병합하기로 한 결정은 그때의 커밋에 묶인다."""
    s = task("T-5", hold="회차 상한: 검토 3회(상한 3)"); review("T-5", "ctx_b", "block", s)
    conf(test="false"); rc, o = tool("advance.py", "--accept", "T-5", "--limits", "H1은 다음 작업에서")       # 관문의 시험이 떨어진다
    assert approvals()["T-5"]["by"] == "accept" and approvals()["T-5"]["sha"] == s and status("T-5") == "review", o
    late = commit("req/T-5", "api/T-5.txt", "2\n", "[T-5] 관문 실패 수정"); conf(test="true")
    rc, o = tool("gate.py", "T-5"); assert rc == 7 and "마스터가 한계를 적고 병합하기로 함: H1은 다음 작업에서" in o, (rc, o)
    rc, o = tool("advance.py", "--accept", "T-5", "--limits", "H1은 다음 작업에서 · 수정 확인"); assert rc == 0 and status("T-5") == "merged" and approvals()["T-5"]["sha"] == late, (rc, o)


def t_revoke():
    """검토가 차단하면 앞의 승인은 사라진다 · 검토 없는 작업의 관문은 승인을 보지 않는다 · warn·off · --approve."""
    import approval
    s = task("T-6"); approval.record(R, "T-6", s, "hand", why="봤다"); review("T-6", "ctx_b6", "block", s); tool("advance.py")
    assert not approvals()["T-6"].get("by"), approvals()
    rc, o = tool("gate.py", "T-6"); assert rc == 7 and "병합 승인이 없다(마지막 검토 판정이 차단)" in o, (rc, o)
    rc, o = tool("gate.py", "--approve", " ", "T-6"); assert rc == 2 and "까닭과 함께" in o, (rc, o)
    rc, o = tool("gate.py", "--dry-run", "--approve", "x", "T-6"); assert rc == 0 and "승인: (멈춘다)" in o and not approvals()["T-6"].get("by"), (rc, o)
    rc, o = tool("gate.py", "--approve", "D-12 마스터가 직접 확인", "T-6"); assert rc == 0 and status("T-6") == "merged", (rc, o)
    assert "직접 확인: D-12 마스터가 직접 확인" in g("show", "int/api:docs/06_evidence/I-API/merge_T-6.md")
    task("T-7", review=False); assert tool("gate.py", "T-7")[0] == 0 and status("T-7") == "merged"
    task("T-8"); rc, o = tool("gate.py", "T-8"); assert rc == 7 and "검토 투입 기록 없음" in o, (rc, o)
    conf(approval="warn"); rc, o = tool("gate.py", "T-8"); assert rc == 0 and "[참고] T-8: 병합 승인이 없다" in o, (rc, o)
    task("T-9"); conf(approval=False); rc, o = tool("gate.py", "T-9"); assert rc == 0 and "승인이 없다" not in o, (rc, o)


def t_before():
    """승인 기록을 남기지 않던 판에서 통과한 검토: 보고서의 target으로 견주고, 그것도 없으면 '견주지 못했다'고 적고 진행한다."""
    s = task("T-10"); review("T-10", "ctx_o", "pass", s); assert tool("models.py", "feedback", "T-10", "pass", "--dispatch", "ctx_o")[0] == 0
    commit("req/T-10", "api/T-10.txt", "2\n", "[T-10] 늦은 수정"); assert "T-10" not in approvals()
    rc, o = tool("gate.py", "T-10"); assert rc == 7 and s[:9] in o, (rc, o)
    task("T-11"); review("T-11", "ctx_o2", "pass"); tool("models.py", "feedback", "T-11", "pass", "--dispatch", "ctx_o2")
    rc, o = tool("gate.py", "T-11"); assert rc == 0 and "승인한 커밋을 몰라 견주지 못했다" in g("show", "int/api:docs/06_evidence/I-API/merge_T-11.md"), (rc, o)
    # 검토를 낼 때의 브랜치 끝: 보고서에 target이 없으면 그것으로 본다. 작업 브랜치 위에 없는 target은 믿지 않는다
    import approval
    s = task("T-12"); approval.seen(R, "T-12", "ctx_o3", s); review("T-12", "ctx_o3", "pass", tip("main")); commit("req/T-12", "api/T-12.txt", "2\n", "[T-12] 늦은 수정")
    rc, o = tool("advance.py"); assert approvals()["T-12"]["sha"] == s and "검토하지 않은 커밋 1개" in o, o


# ───────────────────────── 반영
def t_race():
    """마지막 확인과 반영 사이에 들어온 남의 커밋을 덮어쓰지 않는다 · 관문이 도는 동안 작업 브랜치에 붙은 커밋을 알린다."""
    task("T-13"); conf(test=f"touch {W}/tested"); real = shutil.which("git"); b = W / "race-bin"; b.mkdir(exist_ok=True)
    (b / "git").write_text(f'''#!/bin/sh
case "$*" in
  *"worktree list --porcelain"*)      # 마지막 확인 뒤, 반영 전에 부르는 첫 git
    if [ -e "{W}/tested" ] && [ ! -e "{W}/raced" ]; then touch "{W}/raced"; c=$("{real}" -C "{R}" commit-tree -p int/api -m "남의 커밋" "int/api^{{tree}}"); "{real}" -C "{R}" update-ref refs/heads/int/api "$c"; fi ;;
esac
exec "{real}" "$@"
'''); (b / "git").chmod(0o755)
    rc, o = tool("gate.py", "--approve", "시험", "T-13", PATH=f"{b}:{os.environ['PATH']}")
    assert rc == 4 and "반영 직전에 움직였다" in o and g("log", "-1", "--format=%s", "int/api") == "남의 커밋" and status("T-13") == "review", (rc, o)
    rc, o = tool("gate.py", "T-13"); assert rc == 0 and "남의 커밋" in g("log", "--format=%s", "int/api"), (rc, o)
    s = task("T-14"); conf(test=f"cd {R} && c=$(git commit-tree -p req/T-14 -m late 'req/T-14^{{tree}}') && git update-ref refs/heads/req/T-14 $c")
    rc, o = tool("gate.py", "--approve", "시험", "T-14"); assert rc == 0 and "[주의] 관문이 도는 동안 req/T-14에 붙은 커밋 1개는 들어가지 않았다" in o, (rc, o)
    assert g("rev-list", "--count", "int/api..req/T-14") == "1"


def t_flaky():
    """흔들림으로 넘기지 않는 시험: 따로 다시 돌려 통과해도 멈춘다(rc 6). 목록을 비우면 전처럼 넘긴다."""
    fake = W / "flaky-pytest"
    fake.write_text(f'''#!/bin/sh
case "$*" in *::*) echo "1 passed in 0.1s"; exit 0;; esac
echo "FAILED tests/api/test_q.py::$(cat {W}/which) - boom"; echo "1 failed, 3 passed in 0.2s"; exit 1
'''); fake.chmod(0o755)
    test = dict(test=f"{fake} tests", flaky_cmd=f"{fake} {{tests}}")
    (W / "which").write_text("test_Concurrent_writes"); task("T-15"); conf(**test)
    rc, o = tool("gate.py", "--approve", "시험", "T-15"); assert rc == 6 and "흔들림으로 넘기지 않는 시험이다(tests/api/test_q.py::test_Concurrent_writes" in o and status("T-15") == "review", (rc, o)
    assert "test_Concurrent_writes" in tool("gate.py", "--flaky")[1]
    (W / "which").write_text("test_plain"); rc, o = tool("gate.py", "T-15"); assert rc == 0 and "흔들림 1" in o, (rc, o)
    (W / "which").write_text("test_Concurrent_writes"); task("T-16"); conf(flaky_never=[], **test); rc, o = tool("gate.py", "--approve", "시험", "T-16"); assert rc == 0, (rc, o)
    import gate
    c = lambda *p: {"flow": {"gate": {"flaky_never": list(p)}}}
    assert gate.flaky_never({}, "tests/test_thread_safety_safe.py::t") and not gate.flaky_never({}, "tests/test_trace.py::test_block") and gate.flaky_never(c("*::test_mine*"), "a.py::test_MINE_1")


# ───────────────────────── 업그레이드 잠금
def t_lock():
    """시험이 도는 동안에는 키트를 올릴 수 있다: 관문은 시작할 때 읽은 판으로 끝까지 간다. 차례를 기다리는 관문도 막지 않는다."""
    spec = importlib.util.spec_from_file_location("kitpy", KIT); kitpy = importlib.util.module_from_spec(spec); spec.loader.exec_module(kitpy)
    go, at = W / "go", W / "at"
    task("T-17"); task("T-18"); conf(test=f"touch {at}; while [ ! -e {go} ]; do sleep 0.1; done")
    run = lambda t: subprocess.Popen([sys.executable, T + "gate.py", "--approve", "시험", t], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV)
    p = run("T-17"); end = time.time() + 60
    while not at.exists() and time.time() < end:
        time.sleep(0.05)
    assert at.exists() and p.poll() is None, p.communicate()[0] if p.poll() is not None else "시험이 시작되지 않았다"
    q = run("T-18")      # 같은 통합 브랜치: 앞 관문을 기다린다
    def waiting(pid):    # 관문 워크트리 잠금(wt-*.lock)을 열었다 = 모듈을 다 읽고(preload) 차례를 기다린다. 시간으로 재면 느린 장비에서 아직 읽는 중이었다(macOS CI)
        fd = Path(f"/proc/{pid}/fd")
        if fd.is_dir():
            names = []
            for x in fd.iterdir():
                try:
                    names.append(os.readlink(x))
                except OSError:
                    pass
        else:
            names = subprocess.run(["lsof", "-p", str(pid), "-Fn"], capture_output=True, text=True).stdout.splitlines()
        return any(re.search(r"/gate/(?:\.lock|wt-[^/]*\.lock)$", n) for n in names)     # 동시 실행 1(CI slots.test 1)이면 gate/.lock을 먼저 기다린다
    end = time.time() + 60
    while not waiting(q.pid) and q.poll() is None and time.time() < end:
        time.sleep(0.1)
    assert q.poll() is None and waiting(q.pid), q.communicate()[0] if q.poll() is not None else "T-18이 차례를 기다리지 않는다"
    t0 = time.time(); lk = kitpy.upgrade_lock(R, 10); waited = time.time() - t0      # 전에는 두 관문이 끝날 때까지 쥘 수 없었다
    assert lk and waited < 9, waited
    keep = {f: f.read_bytes() for f in (R / "orchestration/tools").glob("*.py")}
    for f in keep:      # 도구가 통째로 바뀌었다. 도는 관문이 디스크에서 다시 읽으면 여기서 터진다
        kitpy.write_atomic_bytes(f, b"raise SystemExit('mixed versions')\n", 0o755)
    go.touch(); time.sleep(1.5); assert p.poll() is None, p.communicate()[0]      # 적용이 끝날 때까지 병합·반영으로 넘어가지 않는다
    kitpy.upgrade_unlock(lk)
    out = p.communicate(timeout=60)[0]; assert p.returncode == 0 and "mixed versions" not in out, (p.returncode, out)
    out = q.communicate(timeout=60)[0]; assert q.returncode == 0 and "mixed versions" not in out, (q.returncode, out)
    for f, b in keep.items():
        f.write_bytes(b)
    assert status("T-17") == status("T-18") == "merged"
    assert not list((Path(g("rev-parse", "--git-common-dir")) / "orca-kit/locks").glob("run.[0-9]*"))
    # 다른 도구(advance 등)는 전처럼 끝날 때까지 쥔다 · 부모의 잠금 아래에서 돌면 놓지 않는다
    import kitlib
    with kitlib.run_guard(R, "advance"):
        with contextlib.redirect_stdout(io.StringIO()):
            try:
                kitpy.upgrade_lock(R, 0); raise AssertionError("advance가 도는데 쥐었다")
            except SystemExit as e:
                assert "advance" in str(e), e
        with kitlib.run_paused():
            assert os.environ.get("KIT_RUN_LOCKED") == "1"


def t_preload():
    """관문이 늦게 읽는 모듈이 남아 있지 않다: 시험이 도는 사이 키트가 바뀌면 거기서 두 판이 섞인다."""
    import gate
    gate.preload(); tools = R / "orchestration/tools"; names = {p.stem for p in tools.glob("*.py")}
    left, seen, todo = set(), set(), [n for n in names if n in sys.modules]
    for m in todo:
        for n in ast.walk(ast.parse((tools / f"{m}.py").read_text(encoding="utf-8"))):
            for x in ([a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and n.module else []):
                if x in names and x not in sys.modules:
                    left.add(f"{m} → {x}")
    assert len(todo) >= 8 and not left, left


# ───────────────────────── 가벼운 작업 · 앞 작업 대기 · 묶음 관문 · 다시 반영(v0.36)
def lconf(**lt):
    d = yaml.safe_load(open("orchestration/kit.yaml"))
    d["flow"]["light"] = {"enabled": True, **lt}
    yaml.safe_dump(d, open("orchestration/kit.yaml", "w"), allow_unicode=True, sort_keys=False)


def bare(tid, path, text="x\n", **kw):
    """구현 커밋이 path 하나뿐인 작업(task()의 api/<ID>.txt 대신)."""
    task(tid, **kw); g("branch", "-f", f"req/{tid}", "int/api")
    return commit(f"req/{tid}", path, text, f"[{tid}] 구현")


def impl_pass(tid, did):
    dispatch(tid, did); mail(did, "결과: 통과")


def merged_rec(tid):
    return g("show", f"int/api:docs/06_evidence/I-API/merge_{tid}.md")


def t_light():
    """가벼운 작업: 코드 변경 없음·작은 코드 변경·배포되지 않는 경로는 검토·사전 시험 없이 관문으로, 승인은 그 커밋에 묶는다."""
    import light, kitlib, gate
    ran = W / "light-full"; conf(test=f"touch {ran}"); lconf(max_lines=20, paths=["tools/demo*/**"], test_cmd=f"touch {W}/light-tool")
    # 코드 변경 없음: 영상·증적만 → 관문은 build·test·smoke를 건너뛴다
    s = bare("L-1", "docs/06_evidence/L-1/demo.mp4", "v\n", status="running"); commit("req/L-1", "api/README.md", "# a\n", "[L-1] 설명")
    impl_pass("L-1", "ctx_l1"); rc, o = tool("advance.py")
    assert "[자동] L-1: 구현 통과(가벼운 작업 — 코드 변경 없음" in o and status("L-1") == "merged" and not ran.exists(), o
    e = approvals()["L-1"]; assert e["by"] == "light" and e["sha"] == tip("req/L-1") != s, e
    rec = merged_rec("L-1"); assert "가벼운 작업(검토 없이)" in rec and "| (없음) | 건너뜀 |" in rec, rec
    # 작은 코드 변경: 한 모듈 안 20줄 이하 → 검토 없이, 관문의 시험은 그대로
    bare("L-2", "api/L-2.py", "a = 1\n", status="running"); impl_pass("L-2", "ctx_l2"); rc, o = tool("advance.py")
    assert "가벼운 작업 — 작은 코드 변경" in o and status("L-2") == "merged" and ran.exists() and approvals()["L-2"]["by"] == "light", o
    # 배포되지 않는 경로 + review: skip → 관문의 시험은 light.test_cmd
    lconf(max_lines=20, paths=["tools/demo*/**"], test_cmd=f"touch {W}/light-tool", review="skip"); ran.unlink()
    bare("L-3", "tools/demo1/rec.sh", "echo rec\n", status="running", write_scope=["tools/demo1/"]); impl_pass("L-3", "ctx_l3"); rc, o = tool("advance.py")
    assert "배포되지 않는 경로" in o and status("L-3") == "merged" and (W / "light-tool").exists() and not ran.exists(), o
    assert "touch " + str(W / "light-tool") in merged_rec("L-3")
    # review: once → 좁은 검토 한 번(검토 명세에 좁은 범위). 그 검토 뒤의 보완은 다시 검토하지 않는다
    lconf(max_lines=20, paths=["tools/demo*/**"]); bare("L-4", "tools/demo2/x.sh", "echo x\n", status="running", write_scope=["tools/demo2/"])
    rc, o = tool("render_spec.py", "--review", "--stdout", "L-4"); assert rc == 0 and "가벼운 작업 검토(좁게, 한 번)" in o and "남의 자원" in o, (rc, o[-600:])
    rc, o = tool("render_spec.py", "--review", "--stdout", "L-1"); assert "가벼운 작업 검토" not in o
    dispatch("L-4-RV", "ctx_l4r"); impl_pass("L-4", "ctx_l4"); rc, o = tool("advance.py")
    assert "좁은 검토 뒤 보완" in o and status("L-4") == "merged", o
    # 빠지는 것: never 경로 · 줄 수 초과 · 두 모듈 · 이미 검토받은 작은 변경 · light: false · 끔
    cfg = lambda: kitlib.load_config(R)
    t5 = lambda **kw: dict(id="L-5", **kw)
    def kind(path_text, reviewed=False, t=None, **lt):
        lconf(**{"max_lines": 20, **lt}); g("branch", "-f", "req/L-5", "int/api")
        for p, x in path_text:
            commit("req/L-5", p, x, "[L-5] 구현")
        return light.classify(R, cfg(), t or t5(), tip("int/api"), tip("req/L-5"), reviewed=reviewed)
    task("L-5")
    r = kind([("api/a.py", "1\n")], never=["api/a*"]); assert r["kind"] is None and "never" in r["why"], r
    r = kind([("api/a.py", "1\n" * 30)]); assert r["kind"] is None and "max_lines" in r["why"], r
    r = kind([("api/a.py", "1\n"), ("web/b.py", "1\n")]); assert r["kind"] is None and "모듈 2개" in r["why"], r
    r = kind([("api/a.py", "1\n")], reviewed=True); assert r["kind"] is None and "이미 검토" in r["why"], r
    r = kind([("docs/x.md", "1\n")], t=t5(light=False)); assert r["kind"] is None, r
    r = kind([("docs/x.md", "1\n")], enabled=False); assert r["kind"] is None, r
    r = kind([("scripts/a.sh", "1\n")]); assert r["kind"] is None and "모듈에도 들지 않는" in r["why"], r
    r = kind([("api/a.py", "1\n")], t=t5(light=True)); assert r["kind"] == "tool", r
    d = yaml.safe_load(open("orchestration/kit.yaml")); d["flow"]["light"].pop("max_lines")
    yaml.safe_dump(d, open("orchestration/kit.yaml", "w"), allow_unicode=True, sort_keys=False)
    assert light.conf(cfg())["max_lines"] == 0      # 적지 않은 옛 설치본: 작은 코드 변경은 꺼져 있다
    rc, o = tool("light.py", "L-5"); assert rc == 0 and "L-5:" in o, (rc, o)
    # 판정 뒤에 붙은 코드 커밋은 관문이 멈춘다(승인은 판정한 커밋에 묶인다)
    import approval
    s6 = bare("L-6", "docs/06_evidence/L-6/a.mp4", "v\n"); approval.record(R, "L-6", s6, "light"); commit("req/L-6", "api/L-6.py", "x\n", "[L-6] 늦은 코드")
    rc, o = tool("gate.py", "L-6"); assert rc == 7 and "[L-6] 늦은 코드" in o, (rc, o)
    # Windows에서 적은 경로(KF-10)
    assert gate.in_scope("docs/06_evidence/X/a.md", ["docs\\06_evidence\\X\\"]) and gate.in_scope("tools/demo/a.py", ["tools\\demo*\\**"])


def t_after():
    """앞 작업 대기(rc 9): 아직 병합되지 않은 작업의 커밋을 품은 작업은 관문이 멈추고, 앞 작업이 병합되면 advance가 다시 세운다."""
    task("A-1", review=False); task("A-2", review=False, status="running")
    wt = W / f"{NAME}-m"; g("worktree", "add", "-q", str(wt), "req/A-2")
    subprocess.run(["git", "-C", str(wt), "merge", "-q", "--no-edit", "req/A-1"], check=True, capture_output=True); g("worktree", "remove", "--force", str(wt))
    commit("req/A-1", "api/A-1.txt", "2\n", "[A-1] 합쳐진 뒤의 수정")      # 앞 작업은 그 뒤에도 움직인다: 그래도 A-1은 A-2를 기다리지 않는다
    base = tip("int/api")
    rc, o = tool("gate.py", "--dry-run", "A-2"); assert rc == 0 and "(멈춘다) 아직 병합되지 않은 작업의 커밋을 품고 있다(A-1 1개)" in o, (rc, o)
    rc, o = tool("gate.py", "A-2"); assert rc == 9 and "앞 작업: A-1" in o and tip("int/api") == base and status("A-2") == "running", (rc, o)
    impl_pass("A-2", "ctx_a2"); rc, o = tool("advance.py")
    assert "앞 작업 대기: A-1" in o and status("A-2") != "merged", o
    import store
    assert store.kv_get(R, "gate_after", {})["A-2"]["after"] == ["A-1"]
    rc, o = tool("status.py"); assert "앞 작업 대기 A-2 → A-1" in o and not re.search(r"running 고아[^\n]*A-2", o), o[-1500:]
    rc, o = tool("advance.py"); assert status("A-2") != "merged" and "A-2" in store.kv_get(R, "gate_after", {}), o      # 앞 작업이 그대로면 다시 세우지 않는다
    assert tool("gate.py", "A-1")[0] == 0 and status("A-1") == "merged"
    rc, o = tool("advance.py"); assert "앞 작업(A-1) 병합 뒤" in o and status("A-2") == "merged", o
    assert "A-2" not in (store.kv_get(R, "gate_after", {}) or {})


FAKE_T = '''#!/bin/sh
echo "$*" >> {runs}
if grep -rqs BAD api/; then echo "FAILED tests/api/test_q.py::test_x - boom"; echo "1 failed, 3 passed in 0.2s"; exit 1; fi
echo "4 passed in 0.1s"
'''


def bconf(templ=True, **kw):
    fake = W / f"{NAME}-pytest"; fake.write_text(FAKE_T.format(runs=W / f"{NAME}-runs")); fake.chmod(0o755)
    conf(test=f"{fake} tests", flaky_cmd=f"{fake} {{tests}}" if templ else "", **kw)
    if subprocess.run(["git", "cat-file", "-e", "int/api:tests/api/test_q.py"], capture_output=True).returncode:
        commit("int/api", "tests/api/test_q.py", "def test_x(): pass\n", "[I-API] 시험")


def runs():
    p = W / f"{NAME}-runs"
    return p.read_text().splitlines() if p.exists() else []


def t_batch():
    """묶음 관문: 같은 통합 브랜치의 관문 여럿을 한 후보에 합쳐 전체 시험을 한 번만 · 떨어지면 원인 작업만 빼고 다시 묶는다 · 가려내지 못하면 하나씩."""
    bconf()
    for x in ("B-1", "B-2", "B-3"):
        task(x, review=False)
    rc, o = tool("gate.py", "--batch", "B-1", "B-2", "B-3")
    assert rc == 0 and "[묶음] 후보" in o and all(status(x) == "merged" for x in ("B-1", "B-2", "B-3")) and len(runs()) == 1, (rc, o, runs())
    assert "| (묶음) | 통과 |" in merged_rec("B-2")
    # 원인 작업 가려내기: B-4만 시험을 떨어뜨린다
    (W / f"{NAME}-runs").unlink(); task("B-4", review=False); commit("req/B-4", "api/B-4.txt", "BAD\n", "[B-4] 깨뜨림"); task("B-5", review=False); task("B-6", review=False)
    rc, o = tool("gate.py", "--batch", "B-4", "B-5", "B-6")
    assert rc == 1 and "원인 작업 B-4" in o and status("B-4") == "review" and status("B-5") == status("B-6") == "merged", (rc, o)
    assert sum(1 for x in runs() if x == "tests") == 2, runs()        # 전체 시험: 처음 후보 + 빼고 다시 묶은 후보
    # 시험 경로를 줄 명령 꼴을 모르면 하나씩 차례로
    bconf(templ=False); task("B-7", review=False); commit("req/B-7", "api/B-7.txt", "BAD\n", "[B-7] 깨뜨림"); task("B-8", review=False)
    rc, o = tool("gate.py", "--batch", "B-7", "B-8"); assert rc == 1 and "원인 작업을 가려내지 못한다" in o and "하나씩" not in o.split("원인 작업을")[0], (rc, o)
    assert status("B-7") == "review" and status("B-8") == "merged", o
    # 바퀴 안의 묶음(배경 줄이 없을 때): 작업마다 결과 파일 → 매니저 알림에 '묶음(...와 함께)'
    bconf(); task("B-9", review=False, status="running"); task("B-10", review=False, status="running")
    impl_pass("B-9", "ctx_b9"); impl_pass("B-10", "ctx_b10"); (W / f"{NAME}-runs").unlink(); rc, o = tool("advance.py")
    assert "묶음(B-10와 함께)" in o and "묶음(B-9와 함께)" in o and status("B-9") == status("B-10") == "merged" and len(runs()) == 1, (o, runs())
    assert not list((Path(g("rev-parse", "--git-common-dir")) / "orca-kit/gate").glob("emit-*"))
    task("B-13", review=False); task("B-14", review=False); em = W / f"{NAME}-em"
    rc, o = tool("gate.py", "--batch", "--emit-dir", str(em), "B-13", "B-14")
    assert rc == 0 and (em / "B-14.rc").read_text() == "0" and "관문 통과(B-14)" in (em / "B-14.out").read_text() and status("B-13") == "merged", (rc, o)
    # flow.gate.batch: 0이면 묶지 않는다(차례로)
    conf(batch=0); task("B-11", review=False, status="running"); task("B-12", review=False, status="running")
    impl_pass("B-11", "ctx_b11"); impl_pass("B-12", "ctx_b12"); rc, o = tool("advance.py"); assert "묶음(" not in o and status("B-11") == status("B-12") == "merged", o


def t_runner():
    """배경 줄의 실행기가 같은 통합 브랜치에서 기다리는 관문을 묶어 한 번에 띄운다: 작업마다 결과가 남는다."""
    import jobs
    bconf()
    for x in ("J-1", "J-2", "J-3"):
        task(x, review=False); jobs.enqueue(R, "gate", x, lead="시험")
    rc, o = tool("jobs.py", "--run", KIT_GATE_SYNC=""); assert rc == 0, (rc, o)
    got = {x: jobs.take(R, jobs.key_of("gate", x)) for x in ("J-1", "J-2", "J-3")}
    assert all(v and v["rc"] == 0 for v in got.values()) and all(status(x) == "merged" for x in got) and len(runs()) == 1, (got, runs())
    assert "관문 통과" in got["J-2"]["out"] and "[묶음] 후보" in got["J-1"]["out"], got


def t_reland():
    """관문 도중 통합 브랜치가 움직였어도 들어온 커밋이 코드를 바꾸지 않았으면 다시 시험하지 않고 합쳐 반영한다."""
    mk = W / "moved"
    move = (f'[ -e {mk} ] || {{ touch {mk}; cd {R} && export GIT_INDEX_FILE={W}/reland.idx && git read-tree int/api && '
            f'b=$(echo n | git hash-object -w --stdin) && git update-index --add --cacheinfo 100644,$b,docs/notes.md && '
            f'c=$(git commit-tree -p int/api -m "[I-API] 상태 문서" $(git write-tree)) && git update-ref refs/heads/int/api $c; }}')
    task("R-1", review=False); conf(test=move)
    rc, o = tool("gate.py", "R-1"); assert rc == 0 and "관문 도중 움직였다" in o and "다시 시험하지 않고 합쳐 반영한다" in o and status("R-1") == "merged", (rc, o)
    assert "[I-API] 상태 문서" in g("log", "--format=%s", "int/api") and g("show", "int/api:docs/notes.md") == "n"


def t_scope():
    """사전 시험 범위 flow.pretest.scope: imports — 바뀐 파이썬 파일을 import로 거꾸로 따라가 닿는 시험 파일만, 대지 못한 파일은 모듈의 시험 폴더로."""
    import gate
    p = W / f"{NAME}-tree"; shutil.rmtree(p, ignore_errors=True)
    for f, x in {"api/__init__.py": "", "api/x.py": "A = 1\n", "api/y.py": "B = 2\n", "api/data.json": "{}\n",
                 "tests/api/test_x.py": "from api.x import A\n", "tests/api/test_y.py": "from api import y\n", "scripts/run.sh": "true\n"}.items():
        (p / f).parent.mkdir(parents=True, exist_ok=True); (p / f).write_text(x)
    subprocess.run(["git", "init", "-q", str(p)], check=True); subprocess.run(["git", "-C", str(p), "add", "-A"], check=True)
    cfg = {"modules": [{"key": "api"}], "flow": {"pretest": {"scope": "imports", "cmd": "pytest {tests}", "always": []}}}
    sc = lambda ch: gate.pretest_scope(cfg, {}, gate.FsTree(p), ch, "pytest")
    r = sc(["api/x.py"]); assert r["tests"] == ["tests/api/test_x.py"] and "import 1곳" in r["why"] and not r["full"], r
    r = sc(["api/x.py", "api/data.json"]); assert r["tests"] == ["tests/api/test_x.py", "tests/api"] and "모듈 api" in r["why"], r
    r = sc(["scripts/run.sh"]); assert r["full"], r
    r = sc(["docs/a.md"]); assert r["tests"] == [] and not r["full"], r
    cfg["flow"]["pretest"]["scope"] = "affected"; r = sc(["api/x.py"]); assert r["tests"] == ["tests/api"], r      # 전처럼 모듈 단위


def t_replay():
    """처리한 메일 기록은 처리한 순서로 남긴다(ID 글자 순으로 자르지 않는다) · 이미 판정한 검토 보고는 다시 판정하지 않는다."""
    import store
    st = store.kv_get(R, "advance", {}) or {}
    st["processed"] = [f"msg_zz{i:05d}" for i in range(2500)]      # 글자 순으로 새 메일보다 뒤인 기록이 많다(옛 판은 새 메일을 잘라 버렸다)
    store.kv_set(R, "advance", st, indent=1)
    s = task("P-1"); review("P-1", "ctx_p1", "block", s); mid = BOX[-1]["id"]
    rc, o = tool("advance.py"); assert "P-1" in o, o
    assert mid in (store.kv_get(R, "advance", {}) or {})["processed"]
    rc, o = tool("advance.py"); assert "P-1" not in o, o
    st = store.kv_get(R, "advance", {}); st["processed"] = [x for x in st["processed"] if x != mid]; store.kv_set(R, "advance", st, indent=1)
    rc, o = tool("advance.py"); assert "이미 판정했다" in o, o      # 기록이 빠져도 같은 판정을 두 번 적지 않는다
    assert sum(1 for r in store.feedback_rows(R) if r["did"] == "ctx_p1") == 1
    import kitlib, status as st_
    store.add_feedback(R, time.strftime("%F %T"), "P-1", 0.3, "advance: 검토 다시 처리", "f", did="ctx_p1")   # 옛 판이 쌓은 같은 판정
    cfg = kitlib.load_config(R)
    assert not [f for f in st_.scope_flags(R, cfg, kitlib.all_tasks(R, cfg)[1]) if f[0] == "P-1"]      # 차단 한 번은 '같은 계열 2회'가 아니다


def t_once():
    """light.review: once — 좁은 검토가 막은 뒤의 보완은 다시 검토하지 않는다: advance가 보완 보고를 처리해도, 매니저가 손으로 처리하고 관문을 바로 불러도."""
    conf(); lconf(paths=["tools/demo*/**"])
    bare("O-1", "tools/demo2/a.sh", "echo a\n", write_scope=["tools/demo2/"])
    review("O-1", "ctx_o1r", "block"); rc, o = tool("advance.py"); assert status("O-1") == "review", o
    commit("req/O-1", "tools/demo2/a.sh", "echo b\n", "[O-1] 보완")
    dispatch("O-1 retry-r1", "ctx_o1f"); mail("ctx_o1f", "결과: 통과"); rc, o = tool("advance.py")
    assert "좁은 검토 뒤 보완" in o and status("O-1") == "merged", o
    bare("O-2", "tools/demo2/b.sh", "echo a\n", write_scope=["tools/demo2/"])
    review("O-2", "ctx_o2r", "block"); tool("advance.py")
    commit("req/O-2", "tools/demo2/b.sh", "echo b\n", "[O-2] 보완"); dispatch("O-2 retry-r1", "ctx_o2f")
    rc, o = tool("gate.py", "O-2"); assert rc == 0 and status("O-2") == "merged", (rc, o)
    assert "좁은 검토 뒤 보완" in merged_rec("O-2") and "관문이 판정" in merged_rec("O-2")
    # 막힌 그 커밋 그대로(보완 전) · 판정 전의 검토 · 보완이 배포되는 경로를 건드림 → 승인이 아니다
    bare("O-3", "tools/demo2/c.sh", "echo a\n", write_scope=["tools/demo2/"]); review("O-3", "ctx_o3r", "block"); tool("advance.py")
    rc, o = tool("gate.py", "O-3"); assert rc == 7 and "다시 검토" in o, (rc, o)
    bare("O-4", "tools/demo2/d.sh", "echo a\n", write_scope=["tools/demo2/"]); dispatch("O-4-RV", "ctx_o4r")
    rc, o = tool("gate.py", "O-4"); assert rc == 7, (rc, o)
    commit("req/O-3", "api/O-3.py", "x = 1\n", "[O-3] 보완(배포되는 코드)"); dispatch("O-3 retry-r1", "ctx_o3f")
    rc, o = tool("gate.py", "O-3"); assert rc == 7 and status("O-3") != "merged", (rc, o)
    # 코드 변경 없음은 advance를 거치지 않아도 검토 없이(같은 규칙)
    bare("O-5", "docs/06_evidence/O-5/demo.mp4", "v\n"); rc, o = tool("gate.py", "O-5"); assert rc == 0 and status("O-5") == "merged", (rc, o)


def t_inttest():
    """v0.38: 통합 브랜치로 가는 관문은 바뀐 모듈의 시험만 · main으로 가는 관문과 통합 시험(gate.py --full)은 전체 · 묶음 반영 전에 멈출 작업을 뺀다 · 줄이 길면 묶음을 키운다."""
    import gate, inttest, kitlib, light
    bconf()
    d = yaml.safe_load(open("orchestration/kit.yaml")); d["flow"]["pretest"]["cmd"] = str(W / f"{NAME}-pytest") + " {tests}"
    yaml.safe_dump(d, open("orchestration/kit.yaml", "w"), allow_unicode=True, sort_keys=False)
    cfg = kitlib.load_config(R)
    assert gate.gate_scoped(cfg, "int/api") and not gate.gate_scoped(cfg, "main") and light.is_docs(cfg, [".orca-kit/installed.json"])
    c = {"flow": {"gate": {"batch": 4}}}
    assert kitlib.gate_batch(c, 3) == 4 and kitlib.gate_batch(c, 9) == 8 and kitlib.gate_batch({"flow": {"gate": {"batch": 4, "batch_max": 6}}}, 9) == 6 \
        and kitlib.gate_batch({"flow": {"gate": {"batch": 1}}}, 9) == 1
    # 관문: 바뀐 모듈의 시험만 · test_scope full이면 전처럼 전체
    task("S-1", review=False)
    rc, o = tool("gate.py", "S-1"); assert rc == 0 and "관문 시험 범위" in o and "gate.py --full int/api" in o and status("S-1") == "merged" and runs()[-1] == "tests/api", (rc, o, runs())
    task("S-2", review=False)
    rc, o = tool("gate.py", "S-2", KIT_GATE_TEST_SCOPE="full"); assert rc == 0 and runs()[-1] == "tests" and "관문 시험 범위" not in o, (o, runs())
    # 묶음: 반영 단계에서 멈출 작업(보류)은 후보에 넣지 않는다 · 후보 시험도 좁힌다
    task("P-1", review=False); task("P-2", review=False, hold="손으로 멈춤"); task("P-3", review=False)
    rc, o = tool("gate.py", "--batch", "P-1", "P-2", "P-3")
    assert "P-2: hold" in o and "묶음에서 빼고 따로 돈다" in o and "[묶음] 관문 시험 범위" in o and status("P-1") == status("P-3") == "merged" and status("P-2") == "review", (rc, o)
    # 통합 시험: 끝에서 전체 · 같은 끝은 다시 돌지 않는다
    rc, o = tool("gate.py", "--full", "int/api"); assert rc == 0 and "통합 시험 통과" in o and runs()[-1] == "tests", (rc, o, runs())
    rc, o = tool("gate.py", "--full", "int/api"); assert rc == 0 and "이미" in o, o
    assert inttest.state(R)["int/api"]["ok_sha"] == tip("int/api") and inttest.due(R, cfg, "int/api", tip("int/api"), now=time.time() + 7200) == ""
    later = time.time() + 7200
    commit("int/api", ".orca-kit/installed.json", "{}\n", "[L0] 키트 업그레이드")       # 코드가 아닌 변경만: 돌리지 않고 통과로 적는다
    assert inttest.due(R, cfg, "int/api", tip("int/api"), now=later) == "" and inttest.state(R)["int/api"]["ok_sha"] == tip("int/api")
    commit("int/api", "api/X-9.txt", "BAD\n", "[X-9] 깨뜨림")      # 따로는 통과했지만 만나서 깨진 상태
    assert inttest.due(R, cfg, "int/api", tip("int/api")) == "" and inttest.due(R, cfg, "int/api", tip("int/api"), now=later), "간격(60분)"
    rc, o = tool("gate.py", "--full", "int/api"); assert rc == 1 and "통합 시험 실패" in o and "[X-9] 깨뜨림" in o, (rc, o)
    assert inttest.due(R, cfg, "int/api", tip("int/api"), now=later) == ""      # 떨어진 끝은 움직일 때까지 다시 돌지 않는다
    rc, o = tool("status.py"); assert "통합 시험" in o and "int/api: 실패" in o, o[-1500:]
    # 바퀴가 세우고(배경 줄) 결과를 [판단]으로 올린다 — 묶음 반영이 중간에 멈춘 표시(mark_due)는 간격을 기다리지 않는다
    if importlib.util.find_spec("fcntl"):
        import jobs
        inttest.mark_due(R, "int/api", "묶음 반영이 중간에 멈췄다(시험)")
        rc, o = tool("advance.py", KIT_GATE_SYNC=""); assert "int/api: 통합 시험을 배경 줄에 세웠다(묶음 반영이 중간에 멈췄다(시험))" in o, o
        end = time.time() + 90
        while time.time() < end and not any(j["kind"] == "full" and j.get("state") == "done" for j in jobs._load(jobs.jobs_dir(R))):
            time.sleep(1)
        rc, o = tool("advance.py", KIT_GATE_SYNC=""); assert "[판단] int/api: 통합 시험 실패" in o and "[X-9] 깨뜨림" in o, o
    commit("int/api", "api/X-9.txt", "ok\n", "[X-9] 고침")
    rc, o = tool("gate.py", "--full", "int/api"); assert rc == 0 and inttest.state(R)["int/api"]["ok_sha"] == tip("int/api"), (rc, o)


def t_envreset():
    """관문 단계가 rc 127인데 명령 파일은 관문 워크트리에 있다(컨테이너가 옛 경로를 마운트): 구현 탓이 아니다 — 재기동 명령이 없으면 [판단], 있으면 한 번 돌리고 다시."""
    flag = W / f"{NAME}-up"
    commit("int/api", "scripts/t.sh", '#!/bin/sh\n[ -f "$ENV_UP" ] || { echo "scripts/t.sh: No such file or directory" >&2; exit 127; }\necho "1 passed"\n', "[L0] 시험 스크립트")
    conf(test="sh scripts/t.sh")
    s = task("E-1"); review("E-1", "ctx_e1", "pass", s)
    rc, o = tool("advance.py", ENV_UP=str(flag))
    assert "rc 127(명령을 찾지 못함)인데 scripts/t.sh는 관문 워크트리" in o and "flow.gate.env_reset_cmd" in o and status("E-1") != "merged", o
    assert "test 실패" not in o, o
    conf(test="sh scripts/t.sh", env_reset_cmd=f"touch {flag}")
    rc, o = tool("gate.py", "E-1", ENV_UP=str(flag))
    assert rc == 0 and "flow.gate.env_reset_cmd를 한 번 돌린 뒤 다시 돌린다" in o and status("E-1") == "merged" and flag.exists(), (rc, o)
    # KF-26: 통합 시험(gate.py --full)도 같다 — 재기동 명령이 없으면 실패(1)가 아니라 중단(2)·'실행 환경 불일치', 있으면 한 번 돌리고 다시
    flag.unlink()
    commit("int/api", "api/E-2.txt", "x\n", "[E-2] 다른 변경")
    conf(test="sh scripts/t.sh", env_reset_cmd="")
    rc, o = tool("gate.py", "--full", "int/api", ENV_UP=str(flag))
    assert rc == 2 and "실행 환경 불일치" in o and "env_reset_cmd" in o and "그 사이 들어온 반영" not in o, (rc, o)
    conf(test="sh scripts/t.sh", env_reset_cmd=f"touch {flag}")
    rc, o = tool("gate.py", "--full", "int/api", ENV_UP=str(flag))
    assert rc == 0 and "flow.gate.env_reset_cmd를 한 번 돌린 뒤 다시 돌린다" in o and "통합 시험 통과" in o, (rc, o)


globals()["t_" + NAME]()
PY
t13="review base accept revoke before race flaky lock preload light after batch runner reland scope replay once envreset inttest"
for n in $t13; do python3 "$K13/t.py" "$K13" "$R" "$K/skills/orca-orchestration-kit/scripts/kit.py" "$n" > "$K13/$n.out" 2>&1 & eval "p13_$n=$!"; done
w13() { eval "wait \$p13_$1" || { tail -c 2500 "$K13/$1.out" >&2; return 1; }; }
c13() { if w13 "$1" 2> "$K13/$1.err"; then ok "$2"; else bad "$2"; sed 's/^/      /' "$K13/$1.err"; fi; }
c13 review "승인은 커밋에 묶인다: 검토 통과 뒤에 새 구현 커밋이 붙으면 advance는 관문을 세우지 않고 [판단], gate.py·--ready·--requeue는 rc 7 — 다시 검토하면 병합되고 관문 기록에 승인한 커밋이 남는다"
c13 base "승인 뒤에 통합 브랜치를 합친 커밋(손으로 푼 파일은 기록에)과 증적 커밋은 받는다 · 아직 통합 브랜치에 없는 다른 작업의 커밋이 딸려 오면 멈춘다"
c13 accept "advance --accept(한계를 적고 병합)도 그때의 커밋에 묶인다: 뒤에 수정 커밋이 붙으면 멈추고, 다시 승인하면 병합된다"
c13 revoke "검토가 차단하면 앞의 승인은 사라진다 · gate.py --approve '<까닭>'(까닭 없으면 거부, 미리 보기는 적지 않음) · review: false는 보지 않는다 · flow.gate.approval: warn·off"
c13 before "승인 기록이 없던 판에서 통과한 검토: 보고서의 target으로 견준다 · 없으면 검토를 낼 때의 커밋 · 그것도 없으면 '견주지 못했다'고 적고 진행한다"
c13 race "gate: 마지막 확인과 반영 사이에 들어온 남의 커밋을 덮어쓰지 않는다(rc 4) · 관문이 도는 동안 작업 브랜치에 붙은 커밋이 빠졌음을 알린다"
c13 flaky "gate: flow.gate.flaky_never에 맞는 시험은 따로 다시 돌려 통과해도 넘기지 않고 멈춘다(rc 6, 목록에는 쌓인다) · 빈 목록이면 전처럼 넘긴다"
c13 preload "gate: 시험이 끝난 뒤에 쓸 모듈을 먼저 읽어 둔다(늦게 읽는 것이 남아 있지 않다)"
c13 light "가벼운 작업(flow.light): 코드 변경 없음은 관문의 시험까지 건너뛰고, 한 모듈 안의 작은 코드 변경은 검토 없이 전체 시험, 배포되지 않는 경로는 좁은 검토 한 번(또는 없음)과 light.test_cmd — 승인은 판정한 커밋에 묶인다 · never·줄 수·두 모듈·이미 검토·light: false는 빠진다 · Windows 경로(KF-10)"
c13 after "앞 작업 대기(rc 9): 아직 병합되지 않은 작업의 커밋을 품은 작업은 관문이 멈추고, 앞 작업이 병합되면 advance가 관문을 다시 세운다(손으로 보류를 걸지 않는다)"
c13 batch "묶음 관문(flow.gate.batch): 같은 통합 브랜치의 관문을 한 후보에 합쳐 전체 시험 한 번 · 떨어지면 원인 작업만 빼고 다시 묶는다 · 가려내지 못하면 하나씩 · 배경 줄이 없을 때 바퀴 안에서도 묶는다 · 0이면 묶지 않는다"
if python3 -c 'import fcntl' 2>/dev/null; then
c13 runner "배경 줄의 실행기가 같은 통합 브랜치에서 기다리는 관문을 묶어 띄우고, 작업마다 결과를 남긴다"
else echo "  skip 배경 줄 묶음: 파일 잠금 없음"; fi
c13 scope "사전 시험 범위 flow.pretest.scope: imports — import를 거꾸로 따라가 닿는 시험 파일만, 대지 못한 파일은 모듈의 시험 폴더로, 어느 모듈에도 들지 않으면 전체(KF-113)"
c13 once "light.review: once — 좁은 검토가 막은 뒤의 보완은 다시 검토하지 않는다(advance가 처리해도 · 매니저가 손으로 처리하고 관문을 바로 불러도) · 보완이 배포되는 경로를 건드렸으면 다시 검토"
c13 envreset "관문 단계가 rc 127인데 명령 파일은 관문 워크트리에 있으면 구현 실패가 아니라 실행 환경 불일치로 본다 — flow.gate.env_reset_cmd가 없으면 [판단], 있으면 한 번 돌리고 다시 돌려 병합(KF: 컨테이너가 옛 워크트리 경로를 마운트)"
c13 inttest "통합 브랜치로 가는 관문은 바뀐 모듈의 시험만 돈다(flow.gate.test_scope) — 통합 시험(gate.py --full)이 끝에서 전체를 돌리고, 코드가 아닌 변경만 들어오면 건너뛰고, 떨어지면 그 사이 반영을 보여 [판단] · main으로 가는 관문은 전체 · 묶음은 반영 단계에서 멈출 작업을 미리 뺀다 · 줄이 길면 묶음을 키운다(v0.38)"
c13 replay "advance: 처리한 메일 기록을 처리한 순서로 남긴다 — ID 글자 순으로 잘라 새 메일이 빠지고 바퀴마다 다시 처리되던 것(현장: 회차 상한 보류·조사·마스터 질문이 2분마다) · 이미 판정한 검토 보고는 다시 판정하지 않는다"
c13 reland "관문 도중 통합 브랜치가 움직였어도 들어온 커밋이 코드를 바꾸지 않았으면 다시 시험하지 않고 합쳐 반영한다(KF-108)"
if python3 -c 'import fcntl' 2>/dev/null; then
c13 lock "긴 시험이 도는 관문·차례를 기다리는 관문은 키트 적용을 막지 않는다 — 도는 동안 도구가 통째로 바뀌어도 시작한 판으로 병합을 마치고, 적용이 끝나기 전에는 반영하지 않는다 · advance는 전처럼 막는다"
else echo "  skip 업그레이드 잠금: 파일 잠금 없음"; fi

echo "[kf27] v0.38.1 계정 전환 뒤 계정 확인 창(KF-27)"
K27="$W/k27"; mkdir -p "$K27/h1" "$K27/h2" "$K27/h3"
printf '{"model": "opus", "env": {"FOO": "1"}}\n' > "$K27/h1/settings.json"
printf '{"env": {"CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG": "1"}}\n' > "$K27/h2/settings.json"
check "account_check: 설정 폴더마다 계정 확인 창 설정을 본다 · --enable은 없는 곳에만 넣고 다른 키는 그대로 · 도는 세션을 프로젝트별로 묶는다 · 현황·설치 안내 줄" python3 - "$R" "$K27" <<'PY'
import json, os, subprocess, sys
from pathlib import Path
R, D = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(R / "orchestration/tools"))
os.environ["KIT_CLAUDE_HOMES"] = os.pathsep.join(str(D / h) for h in ("h1", "h2", "h3", "nope"))
os.environ.pop("CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG", None)
import account_check as ac
st = ac.dialog_state()
assert list(st.values()) == [False, True, False] and ac.dialog_off() is False and "2/3" in ac.note() and "--enable" in ac.note(), (st, ac.note())
assert ac.sessions([{"pid": 1, "cwd": "/x/orca/workspaces/alpha/r-1"}, {"pid": 2, "cwd": "/x/orca/projects/alpha"},
                    {"pid": 3, "cwd": "/x/orca/projects/beta"}, {"pid": 4, "cwd": ""}]) == {"alpha": [1, 2], "beta": [3], "?": [4]}
p = subprocess.run([sys.executable, str(R / "orchestration/tools/account_check.py"), "--enable", "--dry-run"], capture_output=True, text=True)
assert p.returncode == 0 and "넣음" in p.stdout and not json.loads((D / "h1/settings.json").read_text()).get("env", {}).get(ac.ENV), p.stdout
p = subprocess.run([sys.executable, str(R / "orchestration/tools/account_check.py"), "--enable"], capture_output=True, text=True)
h1, h3 = json.loads((D / "h1/settings.json").read_text()), json.loads((D / "h3/settings.json").read_text())
assert p.returncode == 0 and h1 == {"model": "opus", "env": {"FOO": "1", ac.ENV: "1"}} and h3 == {"env": {ac.ENV: "1"}} and "이미" in p.stdout, (p.stdout, h1, h3)
assert ac.dialog_off() is True and ac.note() == ""
os.environ["KIT_CLAUDE_HOMES"] = ""
assert ac.note() == "" and ac.dialog_off() is None
PY
check "정지 점검: 계정 확인 창(화면·메일 Last output)은 한도 정지·확인 창 대기보다 먼저 · quota_switch로 넘기지 않는다 · 캐시로 찾은 한도 정지는 새로 읽어 확인한다" python3 - "$R" <<'PY'
import sys, time
from pathlib import Path
R = Path(sys.argv[1])
sys.path.insert(0, str(R / "orchestration/tools"))
import status, routing
DLG = ["", "  This session belongs to another account", "  ❯ 1. Exit Claude Code", "    2. Copy to this account and continue", ""]
def fake(args):
    if "--source" in args:
        did = args[args.index("--dispatch") + 1]
        return {"ok": True, "result": {"terminal": {"tail": DLG if did in ("d1", "d2") else ["$ pytest", "3 passed"]}}}
    return {"ok": True, "result": {"transcript": {"messages": []}}}
status.orca_json = fake
w = lambda did: {"dispatch": did, "kit_id": "T-" + did, "title": "T-" + did, "state": "running", "liveness": "alive", "attention": [], "last_commit": None, "workspace": ""}
o = {"workers": [w("d1"), w("d2"), w("d3")], "escalations": [], "by_dispatch": {d: w(d) for d in ("d1", "d2", "d3")}, "mail": {}}
found, errs = status.turn_stops(R, o, {}, {"d2"}, {})
k = {x["dispatch"]: x["kind"] for x in found}
assert k == {"d1": "account", "d2": "account"}, k        # d2는 사용량 조회가 '한도 정지'로 잡은 워커
assert status.account_match("\n".join(DLG)) and not status.account_match("검토 대상 글: This session belongs to another account 라는 창이 …" + "x" * 200)
s = {"orca": dict(o, workers=[dict(w("d2"), human_wait={"evidence": "waitingOnHuman", "text": ""})]), "turn_stops": found, "quota_stalls": [],
     "ready": [], "gates_ready": [], "_cfg": {}}
lines = status.stall_lines(s, 60)
assert any(ln.startswith("계정 확인 창 T-d1 (d1)") and "Copy to" in ln and "Enter" in ln for ln in lines), lines
assert not any(ln.startswith(("한도 정지", "확인 창 대기")) for ln in lines), lines
# 메일(errored escalation)의 Last output에 창이 찍혀 있어도 계정 확인 창
m = {"id": "m1", "subject": "Worker stopped on an error", "body": "ended its turn on an error\nLast output:\n" + "\n".join(DLG), "payload": {"dispatchId": "d3"}}
status.orca_json = lambda a: {"ok": False} if "--source" in a else {"ok": True, "result": {"transcript": {"messages": []}}}   # 화면을 못 읽으면 처리 안 된 메일을 믿는다
found2, _ = status.turn_stops(R, dict(o, escalations=[m]), {}, set(), {})
assert {x["dispatch"]: x["kind"] for x in found2}.get("d3") == "account", found2
status.orca_json = lambda a: {"ok": True, "result": {"transcript": {"messages": []}, "terminal": {"tail": ["$ pytest", "3 passed"]}}}
found3, errs3 = status.turn_stops(R, dict(o, escalations=[m]), {}, set(), {})
assert not found3 and not errs3, (found3, errs3)     # 화면에 창이 없다: 이미 넘어갔다(남은 메일로 다시 알리지 않는다)
# 캐시로 찾은 한도 정지는 새로 읽어 확인한다(계정을 바꾼 직후의 캐시는 옛 계정 값)
calls = []
full = {"claude": {"status": "ok", "windows": {"weekly": {"used": 100.0, "resets": time.time() + 86400, "minutes": 10080}}}}
fresh = {"claude": {"status": "ok", "windows": {"weekly": {"used": 82.0, "resets": time.time() + 86400, "minutes": 10080}}}}
routing.read_quota = lambda repo, refresh=False, **kw: (calls.append(refresh), fresh if refresh else full)[1]
routing.quota_age = lambda repo: 120
cat, pol = routing.load(R)
pol.setdefault("routing", {}).setdefault("quota", {})["enabled"] = True
ws = [{"dispatch": "d9", "agent": "claude", "kit_id": "T-9"}]
assert status.quota_stalls(R, cat, pol, ws) == [] and calls == [False, True], calls
calls.clear(); routing.quota_age = lambda repo: 10
assert status.quota_stalls(R, cat, pol, ws) and calls == [False], calls     # 방금 읽은 캐시면 그대로 믿는다
PY

# 시험 묶음 실행기: 떨어진 것·도중에 끝난 묶음을 통과로 세지 않는다 · CI가 모든 묶음을 돌린다
mkdir -p "$K13/run/smoke"; cp "$KITSRC/tests/smoke.sh" "$K13/run/"
printf 'echo "  ok   a"; echo; echo "결과: 통과 3 · 실패 0  (x)"\n' > "$K13/run/smoke/a.sh"
printf 'echo "  FAIL b1"; echo "결과: 통과 1 · 실패 1  (x)"; exit 1\n' > "$K13/run/smoke/b.sh"
printf 'echo "  ok   c"; exit 0\n' > "$K13/run/smoke/c.sh"; : > "$K13/run/smoke/lib.sh"
ra=$(bash "$K13/run/smoke.sh" a 2>&1); ca=$?; rb=$(bash "$K13/run/smoke.sh" a b 2>&1); cb=$?; rc_=$(bash "$K13/run/smoke.sh" -j 2 a c 2>&1); cc_=$?; bash "$K13/run/smoke.sh" lib >/dev/null 2>&1; cl=$?
check "tests/smoke.sh: 묶음을 함께 돌려 더한다 · 떨어진 묶음은 rc 1과 FAIL 줄 · 결과 없이 끝난 묶음은 실패로 · 모르는 묶음은 rc 2" bash -c '
test "$1$3$5$6" = 0112 && grep -q "^결과: 통과 3 · 실패 0 " <<<"$0" && grep -q "^  FAIL b1" <<<"$2" && grep -q "^결과: 통과 4 · 실패 1 " <<<"$2" && grep -q "^c: 도중에 끝났다" <<<"$4" && grep -q "끝까지 못 간 묶음 1" <<<"$4"' "$ra" "$ca" "$rb" "$cb" "$rc_" "$cc_" "$cl"
check "CI(.github/workflows/test.yml): 모든 묶음과 이식성 점검을 돌린다 · 쓰기 권한이 없다" python3 - "$KITSRC" <<'PY'
import sys, yaml
from pathlib import Path
k = Path(sys.argv[1]); d = yaml.safe_load((k / ".github/workflows/test.yml").read_text(encoding="utf-8"))
parts = {p.stem for p in (k / "tests/smoke").glob("*.sh")} - {"lib"}
assert set(d["jobs"]["smoke"]["strategy"]["matrix"]["part"]) == parts, parts
assert d["permissions"] == {"contents": "read"} and "compat" in d["jobs"], d["jobs"].keys()
PY

finish
