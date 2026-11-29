#!/usr/bin/env python3
"""병합 관문을 한 번의 호출로: req/<ID> → 통합 브랜치(작업의 base) 병합 → build → 전체 시험 → (스모크) → 기록 → 반영 → status merged.

  orchestration/tools/gate.py <작업ID>            # 관문 전체
  orchestration/tools/gate.py --dry-run <작업ID>  # 무엇을 할지만
  orchestration/tools/gate.py --no-push <작업ID>  # 원격에는 올리지 않는다

매니저·L1 세션이 손으로 하던 순서(관문 하나에 열 호출 안팎, DESIGN-NOTES 13.2)를 그대로 옮긴 것이다. 판단은 하지 않는다:
충돌·빌드 실패·시험 실패·범위 밖 변경은 고치지 않고 멈춘다(통합 브랜치는 그대로). 그때부터가 사람·세션의 일이다.

- 관문 전용 워크트리(<공용 git>/orca-kit/gate/<브랜치>)에서 돈다. 메인 체크아웃의 브랜치·파일을 건드리지 않는다(교훈 L-04).
  워크트리는 남겨 둔다(다음 관문의 증분 빌드, 원격 실행의 폴더 이름이 그대로).
- 명령은 kit.yaml project.build_cmd · test_cmd · flow.gate.smoke_cmd. 각각 run_logged.sh(시간 제한 flow.gate.timeout_s, 기본 1500초),
  시험·스모크는 slot.sh test 안에서 돈다. 빈 명령은 건너뛴다.
- 통과하면 관문 기록(<증적 폴더>/<L1 ID>/merge_<ID>.md)을 같이 커밋하고, 통합 브랜치가 그 사이 움직이지 않았을 때만 반영한다.
- 종료 코드: 0 통과 · 1 관문 실패(build·test·smoke·범위) · 2 전제 불충족 · 3 충돌 · 4 통합 브랜치가 그 사이 움직임
"""
import argparse
import os
import re
import subprocess
import sys
import time
from pathlib import Path

T = Path(__file__).resolve().parent
sys.path.insert(0, str(T))
import kitlib  # noqa: E402
import task_status  # noqa: E402


def git(repo, *args, check=True):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(p.stderr or p.stdout).strip()}")
    return p.stdout.strip() if check else p


def tip(repo, rem, b):
    """브랜치 최신 커밋: 로컬과 원격 중 앞선 것. 갈라졌으면 예외."""
    loc = git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{b}", check=False).stdout.strip()
    r = git(repo, "rev-parse", "-q", "--verify", f"refs/remotes/{rem}/{b}", check=False).stdout.strip() if rem else ""
    if not loc or not r or loc == r:
        return loc or r
    anc = lambda a, d: git(repo, "merge-base", "--is-ancestor", a, d, check=False).returncode == 0  # noqa: E731
    if anc(r, loc):
        return loc
    if anc(loc, r):
        return r
    raise RuntimeError(f"로컬 {b}와 {rem}/{b}가 갈라졌다. 먼저 맞춘다")


def wt_of(repo, b):
    cur = None
    for ln in git(repo, "worktree", "list", "--porcelain").splitlines():
        if ln.startswith("worktree "):
            cur = ln[9:]
        elif ln == f"branch refs/heads/{b}":
            return cur
    return None


def stage(repo, wt, name, cmd, limit, logdir, slot):
    """명령 하나를 run_logged로. (rc, 초, 로그 경로, 출력 끝)"""
    log = logdir / f"{name}.log"
    args = [str(T / "run_logged.sh"), str(limit), str(log), "--", "bash", "-c", cmd]
    if slot:
        args = [str(T / "slot.sh"), "test", "--"] + args
    t0 = time.time()
    p = subprocess.run(args, cwd=str(wt), capture_output=True, text=True)
    return p.returncode, time.time() - t0, log, (p.stdout + p.stderr).strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description="병합 관문: req → 통합 브랜치 병합·build·전체 시험·기록·반영")
    ap.add_argument("task")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--no-push", dest="no_push", action="store_true")
    ap.add_argument("--force", action="store_true", help="status가 review·running이 아니어도 돈다")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    _, tasks = kitlib.all_tasks(repo, cfg)
    tid = a.task
    t = tasks.get(tid)

    def stop(code, msg):
        print(f"관문 {'실패' if code == 1 else '중단'}({tid}): {msg}", file=sys.stderr if code else sys.stdout)
        if not a.dry_run and code:
            kitlib.log_event(repo, "gate", tid, result="fail", code=code, text=msg[:300])
        return code

    if not t:
        return stop(2, "tasks.yaml에 없는 작업")
    src, dst = str(t.get("branch") or ""), str(t.get("base") or "")
    ip = str(cfg.get("integration_prefix") or "int/")
    if str(t.get("layer")) == "L1" or kitlib.is_gate(t, cfg) or not src or not dst.startswith(ip):
        return stop(2, f"req → 통합 브랜치 병합 작업이 아니다(layer {t.get('layer')}, branch {src or '?'}, base {dst or '?'})")
    stat = str(t.get("status", "")).lower()
    if stat not in ("review", "running") and not a.force:
        return stop(2, f"status가 {stat or '?'}다(review·running일 때만. 무시하려면 --force)")
    if t.get("hold"):
        return stop(2, f"hold: {t.get('hold')}")
    rem = kitlib.git_remote(cfg)
    if rem and not a.dry_run:
        git(repo, "fetch", "-q", rem, check=False)
    try:
        s, d = tip(repo, rem, src), tip(repo, rem, dst)
    except RuntimeError as e:
        return stop(2, str(e))
    if not s or not d:
        return stop(2, f"브랜치가 없다({src if not s else dst})")
    build = str(kitlib.cfg_get(cfg, "project.build_cmd", "") or "").strip()
    test = str(kitlib.cfg_get(cfg, "project.test_cmd", "") or "").strip()
    smoke = str(kitlib.cfg_get(cfg, "flow.gate.smoke_cmd", "") or "").strip()
    limit = int(kitlib.cfg_get(cfg, "flow.gate.timeout_s", 1500) or 1500)
    scope_block = str(kitlib.cfg_get(cfg, "flow.gate.scope", "warn")) == "block"
    merged_already = git(repo, "merge-base", "--is-ancestor", s, d, check=False).returncode == 0
    # 범위 밖 변경(교훈 L-08): 쓰기 범위·자기 증적 폴더 밖 파일
    ev_pat = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    ev_root = str(Path(ev_pat.replace("{id}", "\0")).parent).split("\0")[0]      # docs/06_evidence/
    allow = [str(x) for x in kitlib.as_list(t.get("write_scope"))] + [f"{ev_root}{tid}"]
    base = git(repo, "merge-base", d, s, check=False).stdout.strip()
    changed = git(repo, "-c", "core.quotePath=false", "diff", "--name-only", f"{base}..{s}").splitlines() if base and not merged_already else []
    outside = [f for f in changed if not any(f == p.rstrip("/") or f.startswith(p.rstrip("/") + "/") or f.startswith(p) for p in allow)]
    l1 = next((str(x["id"]) for x in tasks.values() if str(x.get("layer")) == "L1" and kitlib.task_module(x) == kitlib.task_module(t)), None) \
        or "I-" + kitlib.task_module(t).upper()
    rec = Path(ev_pat.replace("{id}", l1)).parent / f"merge_{tid}.md"
    if a.dry_run:
        print(f"(dry-run) {src}({s[:9]}) → {dst}({d[:9]})" + (" · 이미 포함됨 → status merged만" if merged_already else ""))
        print(f"  build: {build or '(없음)'}\n  test: {test or '(없음)'}\n  smoke: {smoke or '(없음)'}\n  기록: {rec}\n  반영: 로컬 {dst}" +
              (f" + {rem}" if rem and not a.no_push else ""))
        if outside:
            print(f"  범위 밖 변경 {len(outside)}개({'차단' if scope_block else '경고'}): " + ", ".join(outside[:5]))
        return 0

    def finish(commit, text):
        with kitlib.locked(repo):
            tp = kitlib.tasks_path(repo, cfg)
            tp.write_text(task_status.set_status(tp.read_text(encoding="utf-8"), tid, "merged"), encoding="utf-8")
        kitlib.log_event(repo, "gate", tid, result="pass", commit=commit, text=text)
        kitlib.log_event(repo, "status", tid, status="merged")
        print(f"관문 통과({tid}): {text}")
        return 0

    if merged_already:
        return finish(d, f"{dst}가 이미 {src}를 포함 → status merged")
    if outside and scope_block:
        return stop(1, f"범위 밖 변경 {len(outside)}개: " + ", ".join(outside[:8]))
    common = kitlib.slots_dir(repo).parent                     # <공용 git>/orca-kit
    wt = common / "gate" / re.sub(r"[^A-Za-z0-9._-]+", "-", dst)
    logdir = common / "gate" / "logs" / tid
    logdir.mkdir(parents=True, exist_ok=True)
    trailer = os.environ.get("KIT_TRAILER", "").strip()
    co = ("\n\n" + trailer) if trailer else ""
    with kitlib.locked(repo, "gate"):
        # 잠금을 기다리는 동안 앞 관문이 통합 브랜치를 옮겼을 수 있다 — 잠금 안에서 다시 읽는다(벤치 C1: 두 관문이 겹쳐 rc 4)
        if rem:
            git(repo, "fetch", "-q", rem, check=False)
        try:
            s, d = tip(repo, rem, src), tip(repo, rem, dst)
        except RuntimeError as e:
            return stop(2, str(e))
        if git(repo, "merge-base", "--is-ancestor", s, d, check=False).returncode == 0:
            return finish(d, f"{dst}가 이미 {src}를 포함 → status merged")
        if not (wt / ".git").exists():
            git(repo, "worktree", "prune")
            git(repo, "worktree", "add", "-q", "--detach", str(wt), d)
        else:
            git(wt, "merge", "--abort", check=False)
            git(wt, "checkout", "-q", "-f", "--detach", d)
            git(wt, "clean", "-fdq")                           # 추적 안 된 것만(무시되는 빌드 산출물은 남긴다)
        m = git(wt, "merge", "-q", "--no-ff", s, "-m", f"[G] Merge {src} → {dst}{co}", check=False)
        if m.returncode != 0:
            files = git(wt, "diff", "--name-only", "--diff-filter=U", check=False).stdout.split()
            git(wt, "merge", "--abort", check=False)
            return stop(3, f"충돌 {src} → {dst}: " + (", ".join(files[:8]) or (m.stderr or m.stdout).strip()[:200]))
        head = git(wt, "rev-parse", "HEAD")
        res = []
        for name, cmd, slot in (("build", build, False), ("test", test, True), ("smoke", smoke, True)):
            if not cmd:
                continue
            rc, sec, log, out = stage(repo, wt, name, cmd, limit, logdir, slot)
            res.append((name, rc, sec))
            if rc != 0:
                tail = "\n".join(out.splitlines()[-12:])
                return stop(1, f"{name} 실패(rc {rc}{', 시간 제한' if rc == 124 else ''}, {sec:.0f}초) · HEAD {head[:9]} · 로그 {log}\n{tail}")
        if git(wt, "rev-parse", "HEAD") != head or git(wt, "status", "--porcelain", "--untracked-files=no"):
            return stop(1, f"관문이 도는 동안 워크트리가 바뀌었다(HEAD {head[:9]}) — 이 회차는 버린다")
        summary = " · ".join(f"{n} 통과({sec:.0f}초)" for n, _, sec in res) or "돌린 명령 없음"
        if kitlib.cfg_get(cfg, "flow.gate.evidence", True):
            p = wt / rec
            p.parent.mkdir(parents=True, exist_ok=True)
            rows = "".join(f"| {n} | 통과 | {sec:.0f}초 | `{c}` |\n" for (n, _, sec), c in zip(res, [c for c in (build, test, smoke) if c]))
            p.write_text(f"# 병합 관문 기록: {src} → {dst}\n\n- 작업: {tid} {t.get('title', '')}\n- 시각: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                         f"- 병합 커밋(시험 대상 HEAD): `{head}`\n- 원천: `{src}` `{s[:9]}` · 대상: `{dst}` `{d[:9]}`\n"
                         f"- 도구: orchestration/tools/gate.py(판단 없이 순서만)\n\n| 단계 | 결과 | 걸린 시간 | 명령 |\n|---|---|---|---|\n{rows}"
                         + (f"\n범위 밖 변경(경고): {', '.join(outside)}\n" if outside else ""), encoding="utf-8")
            git(wt, "add", "--", str(rec))
            git(wt, "commit", "-q", "-m", f"[{l1}] {src} 병합 관문 기록{co}")
        new = git(wt, "rev-parse", "HEAD")
        try:
            now_tip = tip(repo, rem if not a.no_push else "", dst)
        except RuntimeError as e:
            return stop(4, str(e))
        if rem and not a.no_push:
            git(repo, "fetch", "-q", rem, check=False)
            now_tip = tip(repo, rem, dst)
        if now_tip != d:
            return stop(4, f"{dst}가 관문 도중 움직였다({d[:9]} → {now_tip[:9]}). 다시 돌린다")
        w = wt_of(repo, dst)
        if w:
            if git(w, "status", "--porcelain", "--untracked-files=no"):
                return stop(4, f"{dst}가 체크아웃된 {w}에 커밋 안 된 변경이 있다(관문 커밋 {new[:9]}은 반영하지 않았다)")
            git(w, "merge", "-q", "--ff-only", new)
        else:
            git(repo, "update-ref", f"refs/heads/{dst}", new, git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{dst}", check=False).stdout.strip() or "")
        pushed = ""
        if rem and not a.no_push:
            p = git(repo, "push", "-q", rem, f"{new}:refs/heads/{dst}", check=False)
            if p.returncode != 0:
                return stop(4, f"로컬 {dst}는 {new[:9]}로 옮겼지만 {rem} push 실패: {(p.stderr or p.stdout).strip()[:200]}")
            pushed = f" · {rem} 반영"
        git(wt, "checkout", "-q", "--detach", new)
    return finish(new, f"{src} → {dst} {new[:9]} · {summary}{pushed}" + (f" · 범위 밖 변경 {len(outside)}개(경고)" if outside else ""))


if __name__ == "__main__":
    sys.exit(main())
