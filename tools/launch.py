#!/usr/bin/env python3
"""작업 투입: 명세 렌더링 → Orca task-create → worker-start → tasks.yaml running · state/dispatch.tsv 기록.

사용:
  orchestration/tools/launch.sh [옵션] <작업ID> [작업ID ...]
  orchestration/tools/launch.sh --review <작업ID>                 # 구현 검토 워커 (보고서 브랜치 req/<ID>-RV, 메인 기준)
  orchestration/tools/launch.sh --retry 지적.md --suffix r1 <작업ID> # req/<ID>에서 남은 지적 수정
  (한도 전환 이어받기 --handoff 메모 --suffix h1 --worktree path:<멈춘 워커 워크트리> 는 quota_switch.py가 부른다)
옵션:
  --dry-run            Orca 명령을 실행하지 않고 출력만
  --force              선행 작업·status 확인을 건너뛴다(사유를 issues.md에 남겨라)
  --agent/--model/--effort  이번 투입만 덮어쓴다
                       (기본: 작업 항목 agent/model/effort 또는 route: <카탈로그 키> → 검토는 kit.yaml review.*
                        → 모델 자동 라우팅(orchestration/models.yaml) → kit.yaml orca.agent)
  --no-route           자동 라우팅을 끈다 · --explain  라우팅 근거와 다음 후보를 출력
  --worktree SEL       기본 new-top-level. 기존 워크트리(path:<경로>, id:<id>)를 재사용하면 생성 플래그를 넣지 않는다
  --keep-open          끝난 뒤에도 워커를 연다 (flow.l1_launch: standing이면 L1 통합 작업은 항상)
설정(orchestration/kit.yaml): orca.work_run, orca.repo, orca.agent, review.{agent,model,effort}
환경변수: KIT_RUN, KIT_REPO, KIT_AGENT, KIT_WORKTREE, KIT_REVIEW_AGENT/MODEL/EFFORT
투입 조건(--force로 끔): status todo/ready, hold 없음(hold는 보완 투입 --retry도 막는다), 게이트(G-*) 아님, 선행 작업 merged(flow.l1_launch: standing이면 L1은 L2 선행을 기다리지 않는다), 기준 브랜치가 있음.
worker-start가 실패하면 다시 실행하지 말고 출력의 failedStage를 본다(Orca 오케스트레이션 가이드 recovery-and-cleanup).
"""
import argparse
import contextlib
import datetime as dt
import io
import json
import os
import re
import shlex
import subprocess
import time
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approval  # noqa: E402
import kitlib  # noqa: E402
import render_spec  # noqa: E402
import routing  # noqa: E402
import status  # noqa: E402
import store  # noqa: E402
import task_status  # noqa: E402
import validate_dag  # noqa: E402
import worktree_sweep  # noqa: E402

NEW_WT = ("new-top-level", "new-child")


def orca():
    return kitlib.orca_cli()


def ref_exists(repo, name):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", name],
                          capture_output=True).returncode == 0


def branch_exists(repo, cfg, b):
    rem = kitlib.git_remote(cfg)
    return ref_exists(repo, f"refs/heads/{b}") or (bool(rem) and ref_exists(repo, f"refs/remotes/{rem}/{b}"))


def ensure_local_base(repo, cfg, b, dry):
    """기준 브랜치가 원격 추적 ref에만 있으면 worker-start 전에 로컬 브랜치를 만든다.
    로컬 브랜치가 없으면 Orca가 새 작업 브랜치를 만들지 않고 기준 브랜치를 그대로 체크아웃한 워크트리를 만든 뒤
    'Worktree created but not found in listing'으로 실패했다(현장: req/* 기준 첫 투입 19회. 로컬 브랜치를 만들어 두면 0회)."""
    if ref_exists(repo, f"refs/heads/{b}"):
        return
    rem = kitlib.git_remote(cfg)
    if not rem or not ref_exists(repo, f"refs/remotes/{rem}/{b}"):
        return
    cmd = ["git", "-C", str(repo), "branch", b, f"{rem}/{b}"]
    print(f"  기준 브랜치 {b}가 원격({rem})에만 있다 → 로컬 브랜치를 만든다")
    print("  $ " + " ".join(shlex.quote(c) for c in cmd))
    if dry:
        return
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:   # 만들지 못해도 투입은 해 본다(예전 동작). 실패하면 아래 worker-start 실패 처리로 간다
        print(f"  참고: 로컬 브랜치를 만들지 못했다: {(p.stderr or p.stdout).strip()[:200]}", file=sys.stderr)


def catch_up_base(repo, cfg, b, dry):
    """보완·이어받기의 기준인 작업 브랜치: 로컬이 원격보다 뒤처졌으면(워커는 `git push <원격> HEAD:<브랜치>`로 올리므로 로컬 브랜치는
    옛 커밋에 머문다) 원격 커밋으로 당긴다. 그대로 두면 보완 워크트리가 옛 커밋에서 갈라져, 명세는 '이미 구현돼 있다'인데 구현이 없다(현장).
    반환: (진행해도 되나, 알림 문구). 로컬과 원격이 갈라졌으면 멈춘다 — 어느 쪽이 검토받은 코드인지 도구가 정할 수 없다."""
    rem = kitlib.git_remote(cfg)
    if not rem or not b:
        return True, ""
    if not dry and not os.environ.get("KIT_NO_FETCH"):
        subprocess.run(["git", "-C", str(repo), "fetch", "-q", rem, f"+refs/heads/{b}:refs/remotes/{rem}/{b}"], capture_output=True, text=True)
    lref, rref = f"refs/heads/{b}", f"refs/remotes/{rem}/{b}"
    if not ref_exists(repo, lref) or not ref_exists(repo, rref):
        return True, ""
    rev = lambda r: subprocess.run(["git", "-C", str(repo), "rev-parse", r], capture_output=True, text=True).stdout.strip()  # noqa: E731
    anc = lambda a_, b_: subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", a_, b_], capture_output=True).returncode == 0  # noqa: E731
    lo, ro = rev(lref), rev(rref)
    if lo == ro or anc(ro, lo):
        return True, ""          # 같거나 로컬이 앞선다
    if not anc(lo, ro):
        return False, (f"로컬 {b}({lo[:9]})와 {rem}/{b}({ro[:9]})가 갈라졌다 — 어느 쪽에서 보완할지 정해 맞춘 뒤 다시 낸다"
                       f"(예: git branch -f {b} {rem}/{b} — 그 브랜치가 체크아웃된 워크트리가 있으면 거기서 git merge --ff-only)")
    n = subprocess.run(["git", "-C", str(repo), "rev-list", "--count", f"{lo}..{ro}"], capture_output=True, text=True).stdout.strip()
    if dry:
        return True, f"(dry-run) 로컬 {b}가 {rem}/{b}보다 {n}커밋 뒤처졌다 → 원격 커밋으로 당긴다"
    wt = ""
    for ln in subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True).stdout.splitlines():
        if ln.startswith("worktree "):
            cur = ln[9:]
        elif ln == f"branch {lref}":
            wt = cur
    if wt:   # 체크아웃된 브랜치는 ref만 옮기면 그 워크트리가 어긋난다 → 그 자리에서 fast-forward
        p = subprocess.run(["git", "-C", wt, "merge", "-q", "--ff-only", ro], capture_output=True, text=True)
    else:
        p = subprocess.run(["git", "-C", str(repo), "update-ref", lref, ro, lo], capture_output=True, text=True)
    if p.returncode != 0:
        return False, f"로컬 {b}를 {rem}/{b}로 당기지 못했다({(p.stderr or p.stdout).strip()[:160]}) — 손으로 맞춘 뒤 다시 낸다"
    return True, f"로컬 {b}가 {rem}/{b}보다 {n}커밋 뒤처져 있어 당겼다({lo[:9]} → {ro[:9]})"


def branch_hint(b, cfg):
    main = kitlib.cfg_get(cfg, "project.main_branch", "main")
    rem = kitlib.git_remote(cfg)
    push = f" && git push {rem} {b}" if rem else ""
    if b == "int/common":
        return f"W0 시작 전에 만든다: git branch int/common {main}{push}"
    if b.startswith("int/"):
        return f"G-0에서 만든다: git branch {b} {main}{push}"
    return f"git branch {b} <기준>{push}"


def run(cmd, dry):
    print("  $ " + " ".join(shlex.quote(c) for c in cmd))
    if dry:
        return 0, ""
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, (p.stdout or "") + (("\n" + p.stderr) if p.stderr else "")


def live_dispatches(run_id, dry):
    """Orca가 진행 중이라고 보는 dispatch ID 집합. 조회할 수 없으면 None(라우터가 tasks.yaml로 어림한다)."""
    if not run_id or run_id.startswith("<") or os.environ.get("KIT_NO_ORCA"):   # 조회는 읽기만 한다 → --dry-run에서도 본다
        return None
    ws, err = status.all_workers(run_id)
    if err:
        return None
    return {w.get("dispatchId") for w in ws if str(w.get("state")) not in kitlib.SETTLED_WORKER_STATES}


def reusable_terminal(run_id, rows, tid, agent, model):
    """보완(--retry)을 이어 붙일 터미널: 이 작업의 직전 구현 시도(new·retry·handoff)가 같은 에이전트·모델이고, 그 워커가 정상 종료(succeeded)했으며
    터미널이 아직 남아 있을 때 (핸들, 그 시도의 effort). 아니면 (None, None) — 새 워커로 띄운다. 조회는 읽기만 한다."""
    prev = [r for r in rows if r["kit_id"] == tid and r["mode"] in ("new", "retry", "handoff")]
    if not prev or not run_id or run_id.startswith("<") or os.environ.get("KIT_NO_ORCA"):
        return None, None
    p = prev[-1]
    if p["agent"] != agent or str(p.get("model") or "") != str(model or ""):
        return None, None   # 라우터가 다른 모델로 올렸다(실패 뒤 승급 등) → 새 세션
    ws, err = status.all_workers(run_id)
    w = None if err else next((x for x in ws if x.get("dispatchId") == p["did"]), None)
    if not w or str(w.get("state")) != "succeeded" or not w.get("terminal") or str(w.get("terminalState")) in ("released", "closed", "None", ""):
        return None, None
    return str(w["terminal"]), str(p.get("effort") or "")


def first(pattern, text):
    m = re.search(pattern, text or "")
    return m.group(0) if m else ""


def orca_id(out, keys, pattern):
    """Orca --json 출력에서 ID를 JSON으로 읽는다(result.<키>, result.task.id 등). JSON이 아니면 정규식으로 찾는다."""
    txt = (out or "").strip()
    for cand in (txt, txt.split("\n\n")[0], txt.splitlines()[0] if txt else ""):
        try:
            d = json.loads(cand)
        except (ValueError, TypeError):
            continue
        r = d.get("result") if isinstance(d, dict) else None
        if isinstance(r, dict):
            for k in keys:
                v = r.get(k)
                if isinstance(v, dict):
                    v = v.get("id")
                if isinstance(v, str) and re.fullmatch(pattern, v):
                    return v
        break
    return first(pattern, txt)


def build_parser():
    ap = argparse.ArgumentParser(description="작업 투입 (렌더링 → task-create → worker-start)")
    ap.add_argument("ids", nargs="+")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--review", action="store_true")
    g.add_argument("--retry", metavar="NOTES")
    ap.add_argument("--handoff", metavar="NOTES", help="한도 전환 이어받기(quota_switch.py가 부른다): 멈춘 워커의 워크트리(--worktree path:..)에서 이어서")
    ap.add_argument("--suffix", default="")
    ap.add_argument("--agent"), ap.add_argument("--model"), ap.add_argument("--effort")
    ap.add_argument("--worktree", default=os.environ.get("KIT_WORKTREE") or "new-top-level")
    ap.add_argument("--keep-open", action="store_true")
    ap.add_argument("--no-route", dest="no_route", action="store_true", help="자동 라우팅을 쓰지 않는다")
    ap.add_argument("--explain", action="store_true", help="라우팅 근거와 다음 후보를 출력")
    return ap


def seat_wait_note(repo, a, tid, mode):
    """손으로 낸 보완·검토 투입이 자리 대기로 미뤄졌으면 적어 둔다 → 다음 advance가 대기 목록에 합쳐 자리가 날 때 낸다 → 화면에 붙일 말.
    advance가 부른 투입(KIT_ADVANCE=1)은 advance가 스스로 대기 목록에 둔다. 전에는 손으로 낸 --retry가 rc 1로 끝나고 아무도 이어받지 않아 매니저가 기억했다가 다시 냈다(현장)."""
    if os.environ.get("KIT_ADVANCE") == "1" or mode not in ("retry", "review") or a.dry_run:
        return ""
    try:
        import store
        notes = ""
        if mode == "retry":
            np_ = Path(a.retry).resolve()
            try:
                notes = str(np_.relative_to(Path(repo).resolve()))
            except ValueError:
                notes = str(np_)
        args = (["--review"] if mode == "review" else ["--retry", notes]) + (["--suffix", a.suffix] if a.suffix else []) + [str(tid)]
        with kitlib.locked(repo):
            cur = [w for w in ((store.kv_get(repo, "launch_wait", {}) or {}).get("items") or [])
                   if isinstance(w, dict) and not (w.get("tid") == tid and w.get("kind") == mode)]
            cur.append({"tid": str(tid), "kind": mode, "args": args, "after": "running" if mode == "retry" else "review", "ts": time.time()})
            store.kv_set(repo, "launch_wait", {"items": cur[-50:]}, indent=1)
        return " 대기 목록에 넣었다: 자리가 나면 다음 advance.py --tick이 낸다(손으로 다시 내지 않는다)."
    except Exception:  # noqa: BLE001 — 적지 못해도 투입 보류 안내는 그대로 나간다
        return ""


def main(argv=None):
    a = build_parser().parse_args(argv)
    kitlib.set_dry(a.dry_run)
    if a.retry and not a.suffix:
        sys.exit("--retry에는 --suffix(예: r1)가 필요하다")
    if a.handoff and (a.retry or not a.suffix):
        sys.exit("--handoff에는 --suffix(예: h1)가 필요하고 --retry와 함께 쓰지 않는다")
    repo = kitlib.repo_root()
    os.chdir(repo)
    cfg = kitlib.load_config(repo)
    run_id = os.environ.get("KIT_RUN") or kitlib.cfg_get(cfg, "orca.work_run", "")
    repo_sel = os.environ.get("KIT_REPO") or kitlib.cfg_get(cfg, "orca.repo", "")
    if not run_id and not a.dry_run:
        sys.exit("orca.work_run이 비어 있다 (kit.yaml 또는 KIT_RUN)")
    run_id = run_id or "<work_run>"
    tpath = kitlib.tasks_path(repo, cfg)
    res = validate_dag.validate(tpath.read_text(encoding="utf-8"), cfg, kitlib.load_archive(repo, cfg))
    if res["errors"]:
        print("validate_dag 오류: tasks.yaml을 먼저 고쳐라", file=sys.stderr)
        for e in res["errors"]:
            print("  " + e, file=sys.stderr)
        return 1
    data, tasks = kitlib.all_tasks(repo, cfg)
    active = {str(t["id"]) for t in data.get("tasks") or [] if isinstance(t, dict)}
    rv = cfg.get("review") or {}
    rc = 0
    live, launched = None, {}
    # ── 구독 CLI 자동 업데이트 (routing.auto_update: daily 기본 · weekly · off). 하루 한 번, 워커를 띄우기 전에만
    catalog0, pol0 = routing.load(repo)
    if routing.enabled(pol0) and not a.dry_run and not os.environ.get("KIT_NO_CLI_UPDATE") and routing.update_due(repo, pol0):
        print("구독 CLI 업데이트 (하루 한 번 · 끄려면 models.yaml routing.auto_update: off)")
        res = routing.update_clis(repo, catalog0, pol0, log=lambda m: print(m, flush=True))
        for ag, r in res.items():
            if r.get("status") in ("갱신", "실패"):
                print(f"  {ag}: {r['status']} {r.get('before', '')}" + (f" → {r['after']}" if r.get("status") == "갱신" else f" ({r.get('detail')})"))
        routing.discover(repo, catalog0, refresh=True)
    # ── 끝난 워커 워크트리 정리 (kit.yaml cleanup.auto_sweep, 기본 true): 한 시간에 한 번, 잃을 것이 없는 것만
    if not a.dry_run and not os.environ.get("KIT_NO_SWEEP") and worktree_sweep.sweep_due(repo, cfg):
        r_, e_ = worktree_sweep.sweep(repo, cfg, apply=True, budget_s=30)   # 투입을 오래 붙잡지 않는다. 남은 것은 advance.py --tick이 잇는다
        if r_ and r_[1]:
            ok_ = [i["name"] for i, k, _ in r_[1] if k]
            print(f"워크트리 정리: {len(ok_)}개 ({', '.join(ok_[:6])}{' …' if len(ok_) > 6 else ''}) — 끄려면 kit.yaml cleanup.auto_sweep: false")
        if r_ and any(v == worktree_sweep.CHECK for v, _, _ in r_[0]):
            print(f"워크트리 확인 필요 {sum(1 for v, _, _ in r_[0] if v == worktree_sweep.CHECK)}개 → python3 orchestration/tools/worktree_sweep.py")
    # ── merged 작업 보관 (kit.yaml cleanup.auto_archive, 기본 15): tasks.yaml에 merged가 이만큼 쌓이면 보관 파일로 옮긴다.
    # tasks.yaml은 매니저가 읽을 때마다 문맥에 들어간다(모의 실행: 69건 90KB, 대부분 merged). 0이면 끈다
    try:
        arch_n = int(kitlib.cfg_get(cfg, "cleanup.auto_archive", 15) or 0)
    except (TypeError, ValueError):
        arch_n = 0
    if arch_n > 0 and not a.dry_run and not os.environ.get("KIT_NO_SWEEP"):
        merged_n = sum(1 for i in active if str(tasks[i].get("status", "")).lower() == "merged")
        if merged_n >= arch_n:
            # 이번에 투입하려는 작업은 merged여도 남긴다(--force·--retry·--review 대상이 보관되면 status 갱신이 tasks.yaml에 닿지 않는다)
            pa = subprocess.run([sys.executable, str(Path(__file__).resolve().parent / "archive_tasks.py"), "--keep", *[str(x) for x in a.ids]],
                                capture_output=True, text=True)
            last_ = (pa.stdout + pa.stderr).strip().splitlines()[-1:] or [""]
            print(f"merged 작업 보관({merged_n}건 ≥ {arch_n}): {last_[0][:160]} — 끄려면 kit.yaml cleanup.auto_archive: 0")
            # 옮긴 뒤의(또는 옮기지 못한 뒤의) 파일로 다시 검증하고 읽는다. 어긋난 채로는 투입하지 않는다
            res = validate_dag.validate(tpath.read_text(encoding="utf-8"), cfg, kitlib.load_archive(repo, cfg))
            if res["errors"]:
                print("merged 작업 보관 뒤 tasks.yaml·보관 파일이 어긋났다 — 투입하지 않는다. 고친 뒤 다시:", file=sys.stderr)
                for e in res["errors"][:8]:
                    print("  " + e, file=sys.stderr)
                return 1
            data, tasks = kitlib.all_tasks(repo, cfg)
            active = {str(t["id"]) for t in data.get("tasks") or [] if isinstance(t, dict)}
    dup_live = False   # 아직 조회 안 함
    auto_trust = [str(x) for x in (kitlib.cfg_get(cfg, "flow.auto_trust", []) or [])]

    def trust_ok(ag, routed):
        """이 에이전트가 저장소를 신뢰하는가(모르면 통과). 신뢰가 없으면 flow.auto_trust에 있을 때만 등록한다.
        등록하지 않는 설정이고 자동 라우팅이었으면 그 에이전트를 쿨다운에 넣고 False(다시 고른다) — 워커가 확인 창에서 10분 서 있지 않게."""
        tr = kitlib.folder_trust(ag, repo)
        if tr is not False:
            return True
        if ag in auto_trust:
            if a.dry_run:
                print(f"  (dry-run) {ag}: 작업 폴더 신뢰 등록(flow.auto_trust)")
                return True
            if kitlib.folder_trust(ag, repo, add=True):
                print(f"  {ag}: 작업 폴더를 신뢰 목록에 등록했다(kit.yaml flow.auto_trust) — {kitlib.main_repo_root(repo)}")
                return True
        how = f"그 에이전트로 이 저장소를 한 번 열어 승인하거나 kit.yaml flow.auto_trust에 {ag}를 넣는다"
        if not routed:
            print(f"  경고: {ag}가 이 저장소를 신뢰 폴더로 알지 못한다 — 워커가 {kitlib.TRUST_REASON}에서 멈출 수 있다({how})", file=sys.stderr)
            return True
        if not a.dry_run:
            routing.write_cooldown(repo, ag, 24 * 60, f"{kitlib.TRUST_REASON}: {how}")
        print(f"  {ag}: 이 저장소를 신뢰 폴더로 알지 못한다 → 이번에는 빼고 다시 고른다({how})", file=sys.stderr)
        return False

    for ag, cd in list(routing.read_cooldowns(repo).items()):   # 신뢰 확인 때문에 뺐던 에이전트: 그 사이 신뢰가 등록됐으면 다시 쓴다
        if str(cd.get("reason") or "").startswith(kitlib.TRUST_REASON) and not a.dry_run \
                and kitlib.folder_trust(ag, repo, add=ag in auto_trust) is True:
            routing.write_cooldown(repo, ag, 0)
            print(f"{ag}: 작업 폴더 신뢰가 등록돼 쿨다운을 풀었다")

    for tid in a.ids:
        t = tasks.get(tid)
        print(f"\n[{tid}]")
        if t is None:
            print(f"  알 수 없는 작업 {tid}", file=sys.stderr)
            rc = 1
            continue
        mode = "review" if a.review else ("retry" if a.retry else ("handoff" if a.handoff else "new"))
        # ── 투입 조건
        if mode == "new" and not a.force:
            why = []
            if tid not in active:
                why.append("보관 파일에 있는 작업(이미 merged)")
            st = str(t.get("status", "todo")).strip().lower()
            if st not in ("todo", "ready"):
                why.append(f"status {st} (todo/ready만 투입. 후속 일은 새 ID나 --retry)")
            if t.get("hold"):
                why.append(f"보류 중: {t['hold']}")
            if kitlib.is_gate(t, cfg):
                why.append("게이트 작업은 매니저가 직접 한다")
            od = kitlib.open_deps(t, tasks, cfg)
            if od:
                why.append("선행 미완료: " + ", ".join(d if d == kitlib.NO_REQ_DEP else f"{d}({tasks.get(d, {}).get('status', '없음')})" for d in od))
            if why:
                print("  보류: " + " / ".join(why) + "  (무시하려면 --force)", file=sys.stderr)
                rc = 1
                continue
        if mode == "retry" and not a.force and t.get("hold"):
            # 보류를 건 작업에는 보완을 더 내지 않는다(보류를 건 뒤 advance가 보완을 자동으로 낸 일이 있었다).
            # 검토·이어받기는 막지 않는다: 이미 나온 결과를 보는 것, 멈춘 워커를 잇는 것이라 새 시도가 아니다
            print(f"  보류: 보류 중: {t['hold']} — 결정 뒤 보류를 풀고(hold 지움) 다시 낸다  (무시하려면 --force)", file=sys.stderr)
            rc = 1
            continue
        if mode in ("review", "retry") and not a.force and not a.handoff:   # (이어받기는 멈춘 워커를 잇는 것이라 제외) 같은 작업에 같은 종류의 워커가 아직 돌고 있으면 또 내지 않는다(요청이 두 번 온 경우)
            prev = [r for r in routing.read_dispatch(repo, set(tasks)) if r["kit_id"] == tid]
            if prev and prev[-1]["mode"] == mode:
                if dup_live is False:
                    dup_live = live_dispatches(run_id, a.dry_run)
                if dup_live and prev[-1]["did"] in dup_live:
                    print(f"  보류: 이 작업의 {'검토' if mode == 'review' else '보완'} 워커({prev[-1]['did']})가 아직 돌고 있다  (무시하려면 --force)", file=sys.stderr)
                    rc = 1
                    continue
        # ── 기준 브랜치와 명세
        main_b = kitlib.cfg_get(cfg, "project.main_branch", "main")
        b = str(t.get("branch") or "")
        ip = str(cfg.get("integration_prefix") or "int/")
        if mode == "review":
            base, title = main_b, f"{tid}-RV" + (f"-{a.suffix}" if a.suffix else "")
        elif mode == "retry":
            base, title = b, f"{tid} retry-{a.suffix}"
        elif mode == "handoff":
            base, title = b, f"{tid} handoff-{a.suffix}"
        else:
            base, title = (b if b.startswith(ip) else (t.get("base") or main_b)), tid
        new_wt = a.worktree in NEW_WT
        if new_wt and not branch_exists(repo, cfg, base):
            print(f"  보류: 기준 브랜치 {base}가 없다. {branch_hint(base, cfg)}", file=sys.stderr)
            rc = 1
            continue
        if new_wt:
            ensure_local_base(repo, cfg, base, a.dry_run)
        if mode in ("retry", "handoff") and new_wt and not a.force:
            ok_, note_ = catch_up_base(repo, cfg, base, a.dry_run)
            if note_:
                print(f"  {'기준 브랜치' if ok_ else '보류'}: {note_}", file=sys.stderr if not ok_ else sys.stdout)
            if not ok_:
                rc = 1
                continue
        rargs = [tid] + (["--review"] if mode == "review" else []) + (["--retry", a.retry] if a.retry else []) \
            + (["--handoff", a.handoff] if a.handoff else []) + (["--suffix", a.suffix] if a.suffix else [])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rendered = render_spec.main(rargs) == 0
        if not rendered:
            print("  명세 렌더링 실패", file=sys.stderr)
            rc = 1
            continue
        spec = buf.getvalue().strip().splitlines()[-1]
        print(f"  명세: {spec}")
        # ── 에이전트·모델: 명시 > 작업 항목 > review.* > 자동 라우팅 > orca.agent
        if mode == "review":
            agent = a.agent or os.environ.get("KIT_REVIEW_AGENT") or rv.get("agent")
            model = a.model or os.environ.get("KIT_REVIEW_MODEL") or rv.get("model")
            effort = a.effort or os.environ.get("KIT_REVIEW_EFFORT") or rv.get("effort")
        elif mode == "handoff":   # 한도로 멈춘 구독을 다시 고르지 않게 작업 항목의 고정(agent/model/route)은 쓰지 않는다
            agent, model, effort = a.agent, a.model, a.effort
        else:
            agent = a.agent or os.environ.get("KIT_AGENT") or t.get("agent")
            model = a.model or t.get("model")
            effort = a.effort or t.get("effort")
        rkey, rdiff, rjev = "", "", ""
        catalog, pol = routing.load(repo)
        catalog = routing.resolve_catalog(catalog, routing.discover(repo, catalog))
        pinned = t.get("route") if mode not in ("review", "handoff") else None
        by_arg = bool(agent) and str(agent) not in catalog["agents"] and str(agent) in catalog["models"]
        if by_arg:   # 라우트 이름(models.yaml의 키)을 Orca 에이전트로 그대로 넘기면 agent_unconfigured로 실패한다(현장) → 그 라우트로 푼다
            print(f"  참고: --agent {agent}는 에이전트가 아니라 라우트 이름이다 → 그 라우트로 띄운다")
            pinned, agent = str(agent), None
        if pinned and (by_arg or not (agent or model)):
            m = catalog["models"].get(str(pinned))
            if m is None:
                print(f"  보류: route: {pinned}는 카탈로그에 없다 (models.py discover)", file=sys.stderr)
                rc = 1
                continue
            c = routing.classify(t, tasks, pol, mode)
            e2, m2, _ = routing.pick_effort(m, c["difficulty"], routing.rcfg(pol, "objective", "balanced"), float(m.get("quality", 3)))
            model = model or m2
            agent, effort, rkey, rdiff = m.get("agent"), effort or e2, str(pinned), f"{c['difficulty']:.1f}"
            print(f"  라우팅: route: {pinned} ({'--agent' if by_arg else '작업 항목'}) → {agent} {model}" + (f" · {effort}" if effort else ""))
        elif not (agent or model) and not a.no_route and routing.enabled(pol):
            if live is None:
                live = live_dispatches(run_id, a.dry_run)
            dec = routing.route(repo, cfg, tid, tasks, mode, live_dids=live, catalog=catalog, pol=pol,
                                extra_running=launched)
            for _ in range(3):   # 신뢰 폴더가 아닌 에이전트는 빼고 다시 고른다(dry-run은 쿨다운을 쓰지 않으므로 한 번만 알린다)
                if not dec.get("key") or trust_ok(dec["agent"], True) or a.dry_run:
                    break
                dec = routing.route(repo, cfg, tid, tasks, mode, live_dids=live, catalog=catalog, pol=pol, extra_running=launched)
            if dec.get("key"):
                agent, model, effort = dec["agent"], dec["model"], effort or dec["effort"]
                rkey, rdiff = dec["key"], f"{dec['difficulty']:.1f}"
                rjev = f"{dec['jev']['difficulty']:.1f}" if (dec.get("jev") or {}).get("difficulty") is not None else ""
                print(f"  라우팅: {routing.describe(dec)}")
                if a.explain:
                    print("    난이도 근거: " + (" · ".join(dec["reasons"]) or "기본"))
                    print(f"    선택 근거: 점수 {dec['score']} · " + " · ".join(dec["why"]))
                    if dec["alts"]:
                        print("    다음 후보: " + ", ".join(f"{k}({s})" for k, s in dec["alts"]))
            elif dec.get("quota_blocked"):
                print(f"  보류[자리 대기] {tid}: {routing.describe(dec)} — 쓸 수 있는 구독의 한도가 모두 찼다. 초기화 뒤 다시 띄운다 (--agent로 강제)"
                      + seat_wait_note(repo, a, tid, mode), file=sys.stderr)
                rc = 1
                continue
            elif dec.get("cap_blocked"):
                # 모두 동시 상한: 넘겨 내지 않고 기다린다(advance.py가 대기 목록에 두고 다음 바퀴에 다시 낸다)
                print(f"  보류[자리 대기] {tid}: {routing.describe(dec)} — 쓸 수 있는 구독이 모두 동시 상한이다. 자리가 나면 다시 낸다 "
                      f"(넘겨 내려면 models.yaml routing.overcommit, 이번만이면 --agent)" + seat_wait_note(repo, a, tid, mode), file=sys.stderr)
                rc = 1
                continue
            else:
                print(f"  라우팅: {routing.describe(dec)} → orca.agent 기본값으로 띄운다", file=sys.stderr)
        default_agent = kitlib.cfg_get(cfg, "orca.agent", "claude") or "claude"
        agent = agent or default_agent
        if not model and agent == default_agent and kitlib.cfg_get(cfg, "orca.model", ""):
            model = kitlib.cfg_get(cfg, "orca.model", "")           # 라우팅을 안 쓰는 프로젝트의 고정 모델
            effort = effort or kitlib.cfg_get(cfg, "orca.effort", "") or None
        if not model:
            # 모델을 주지 않으면 그 계정(프로필)의 기본 모델로 뜬다. 누가 세션에 /model을 보냈으면 그 값이 새 세션의 기본이 된다(현장)
            print(f"  참고: 모델을 지정하지 않고 띄운다 → {agent}는 그 계정의 기본 모델로 뜬다(세션에 보낸 /model이 기본값을 바꾼다). "
                  "고정하려면 models.yaml, 작업 항목 model·route, 또는 kit.yaml orca.model", file=sys.stderr)
        if not rkey or pinned:   # 사람이 고른 에이전트(--agent·작업 항목·route:): 신뢰 등록은 설정대로, 없으면 경고만
            trust_ok(agent, False)
        # 검토 2회차부터는 지난 지적의 해소와 지정된 확인만 보는 좁은 검토라 effort를 한 단계 낮춘다(명시한 --effort는 그대로)
        step = int(kitlib.cfg_get(cfg, "review.recheck_effort_step", 1) or 0)
        if mode == "review" and effort in routing.EFFORTS and step > 0 and not (a.effort or os.environ.get("KIT_REVIEW_EFFORT")):
            prior = sum(1 for r in routing.read_dispatch(repo, set(tasks)) if r["kit_id"] == tid and r["mode"] == "review")
            if prior:
                rm_ = catalog["models"].get(rkey) or {}
                allowed = [e for e in ((rm_.get("efforts") or []) if "efforts" in rm_ else routing.EFFORTS) if e in routing.EFFORTS]
                lower = [e for e in allowed if routing.EFFORTS.index(e) <= routing.EFFORTS.index(effort) - step]
                if lower:
                    print(f"  검토 {prior + 1}회차: 좁은 확인이라 effort {effort} → {lower[-1]} (kit.yaml review.recheck_effort_step)")
                    effort = lower[-1]
        # 고른 모델이 받는 effort에 맞춘다: review.effort·작업 항목 effort가 라우팅이 고른 모델과 안 맞을 수 있다(예: effort를 받지 않는 모델에 high)
        fkey = rkey or routing.key_of_row({"agent": agent, "model": model or ""}, catalog["models"]) or ""
        fm = catalog["models"].get(fkey) if fkey else None
        if effort and fm is not None and "efforts" in fm and not fm.get("model_by_effort"):
            okv = [e for e in (fm.get("efforts") or []) if e in routing.EFFORTS]
            if str(effort) not in okv:
                if okv and str(effort) in routing.EFFORTS:
                    near = min(okv, key=lambda e: abs(routing.EFFORTS.index(e) - routing.EFFORTS.index(str(effort))))
                    print(f"  참고: {fkey}는 effort {effort}를 받지 않는다 → {near}", file=sys.stderr)
                    effort = near
                else:
                    print(f"  참고: {fkey}는 effort를 받지 않는다 → effort {effort}를 뺀다", file=sys.stderr)
                    effort = None
        if effort and not model:
            print("  참고: model 없이 effort는 쓸 수 없어 effort를 뺀다", file=sys.stderr)
            effort = None
        name = re.sub(r"[^a-z0-9._-]", "-", title.lower())
        # 미리 띄워 두는 통합 세션(flow.l1_launch: standing)만 열어 둔다. 기본(gate)에서는 모듈 게이트를 하고 보고하면 끝난다
        keep = a.keep_open or (str(t.get("layer")) == "L1" and mode in ("new", "handoff") and kitlib.l1_standing(cfg))
        # ── Orca
        code, out = run([orca(), "orchestration", "task-create", "--run", run_id, "--spec-file", spec,
                         "--task-title", title, "--display-name", title, "--json"], a.dry_run)
        otid = orca_id(out, ("id", "taskId", "task"), r"task_[0-9A-Za-z]+") or ("<task_id>" if a.dry_run else "")
        if code != 0 or not otid:
            print(f"  task-create 실패: {out.strip()[:400]}", file=sys.stderr)
            rc = 1          # 이 작업만 실패로 두고 다음 작업으로(뒤 작업이 앞 작업의 오류를 뒤집어쓰지 않게)
            continue
        did, code, out = "", 1, ""
        default_wt = a.worktree == (os.environ.get("KIT_WORKTREE") or "new-top-level")
        if mode == "retry" and not a.agent and not a.model and not a.effort and default_wt and kitlib.cfg_get(cfg, "flow.retry_reuse_session", True):
            # 보완은 앞 구현 세션에 이어 붙인다: 코드와 명세를 이미 읽은 세션이라 처음부터 다시 읽히지 않는다(안 되면 아래에서 새 워커).
            # --agent·--model·--effort·--worktree를 명시했거나 라우터가 앞 세션보다 높은 effort를 골랐으면 그 선택대로 새 워커를 띄운다
            term, prev_effort = reusable_terminal(run_id, routing.read_dispatch(repo, set(tasks)), tid, agent, model)
            E = routing.EFFORTS
            if term and effort in E and (prev_effort not in E or E.index(prev_effort) < E.index(effort)):
                term = None
            if term:
                code, out = run([orca(), "orchestration", "worker-start", "--run", run_id, "--task", otid, "--terminal", term, "--json"], a.dry_run)
                did = orca_id(out, ("dispatchId", "dispatch", "id"), r"ctx_[0-9A-Za-z]+") or ("<dispatch>" if a.dry_run else "")
                if code == 0 and did:
                    effort = prev_effort or effort
                    print(f"  앞 구현 세션에 이어 붙였다(터미널 {term})")
                elif did:   # dispatch는 만들어졌는데 실패했다: 새 워커를 또 띄우면 같은 일이 두 번 돈다 → 아래 실패 처리로
                    print(f"  앞 구현 세션에 이어 붙이다 실패했다(dispatch {did}는 만들어짐) — 새 워커를 띄우지 않는다", file=sys.stderr)
                    code = code or 1
                else:
                    print("  앞 구현 세션에 이어 붙이지 못해 새 워커로 띄운다", file=sys.stderr)
        for attempt in (1, 2):
            if did:
                break
            ws = [orca(), "orchestration", "worker-start", "--run", run_id, "--task", otid, "--agent", agent]
            if model:
                ws += ["--model", str(model)] + (["--effort", str(effort)] if effort else [])
            ws += ["--worktree", a.worktree]
            if new_wt:   # 생성 플래그는 새 워크트리에만 (기존 워크트리에 주면 Orca가 거부한다)
                ws += (["--repo", repo_sel] if repo_sel else []) + ["--base-branch", base, "--name", name, "--display-name", title]
            ws += (["--keep-open"] if keep else []) + ["--json"]
            code, out = run(ws, a.dry_run)
            did = orca_id(out, ("dispatchId", "dispatch", "id"), r"ctx_[0-9A-Za-z]+") or ("<dispatch>" if a.dry_run else "")
            # Orca가 그 모델에 effort를 받지 않는다(카탈로그가 실제와 어긋난 경우): 워커를 만들기 전에 거부된다 → effort를 빼고 한 번 더
            if code != 0 and not did and effort and attempt == 1 and re.search(r"does not support effort", out or ""):
                print(f"  {agent} {model}: Orca가 effort {effort}를 받지 않는다 → effort 없이 다시 띄운다 "
                      f"(model_catalog.yaml의 efforts를 고친다)", file=sys.stderr)
                effort = None
                continue
            # Orca에서 꺼진 에이전트: 워커를 만들기 전에 거부된다. 자동 라우팅이었으면 그 구독을 빼고 한 번 더 고른다.
            if code != 0 and not did and "agent_unconfigured" in out:
                routing.write_cooldown(repo, agent, 24 * 60, "Orca에서 꺼진 에이전트(Orca 설정에서 켠 뒤 models.py cooldown --clear)")
                print(f"  {agent}: Orca에서 꺼져 있다 → 24시간 쿨다운", file=sys.stderr)
                if attempt == 1 and rkey and not pinned:
                    dec = routing.route(repo, cfg, tid, tasks, mode, live_dids=live, catalog=catalog, pol=pol,
                                        extra_running=launched)
                    if dec.get("key"):
                        agent, model, effort = dec["agent"], dec["model"], dec["effort"]
                        rkey, rdiff = dec["key"], f"{dec['difficulty']:.1f}"
                        rjev = f"{dec['jev']['difficulty']:.1f}" if (dec.get("jev") or {}).get("difficulty") is not None else ""
                        print(f"  다시 라우팅: {routing.describe(dec)}")
                        continue
            break
        if code != 0 or not did:
            print(f"  worker-start 실패({otid}). 다시 실행하지 말고 failedStage를 확인하라:\n{out.strip()[:1200]}", file=sys.stderr)
            if not a.dry_run and otid:   # task-create만 되고 워커가 없으면 Orca에 고아 Task가 남는다 → 취소로 닫는다
                c2, o2 = run([orca(), "orchestration", "task-update", "--run", run_id, "--id", otid, "--status", "failed",
                              "--result", "cancelled", "--json"], False)
                print(f"  Orca Task {otid}: " + ("취소로 닫았다(worker-start 실패)" if c2 == 0 else f"닫지 못했다 — 손으로 task-update ({o2.strip()[:160]})"),
                      file=sys.stderr)
            rc = 1          # 이 작업만 실패로 두고 다음 작업으로
            continue
        wm = re.search(r'"workspace"\s*:\s*"[^"]*::([^"]+)"', out or "")
        if wm and new_wt and Path(wm.group(1)).name:
            name = Path(wm.group(1)).name   # 토큰·지표 집계가 워크트리 폴더 이름으로 워커를 찾는다
        if a.dry_run:
            print(f"  (dry-run) dispatch.tsv 기록" + (", tasks.yaml status running" if mode == "new" else ""))
            launched[agent] = launched.get(agent, 0) + 1
            continue
        with kitlib.locked(repo):   # 매니저·quota_switch·다른 launch가 같은 파일을 동시에 고치지 않게
            store.add_dispatch(repo, title=title, otid=otid, did=did, name=name, ts=dt.datetime.now().strftime("%F %T"),
                               agent=agent, model=str(model or ""), effort=str(effort or ""), key=rkey, difficulty=rdiff, jev=rjev)
            if mode == "new" and tid in active:
                store.set_status(repo, cfg, tid, "running")
            if mode == "review":      # 검토가 무엇을 보러 갔는가(보고서에 대상 커밋이 빠졌을 때 쓴다)
                try:
                    approval.seen(repo, tid, did, approval.tip(repo, kitlib.git_remote(cfg), str(tasks[tid].get("branch") or "")))
                except Exception:  # noqa: BLE001 — 기록 때문에 투입이 실패로 끝나지 않게
                    pass
            kitlib.log_event(repo, "dispatch", tid, mode=mode, did=did, title=title, agent=agent, model=str(model or ""),
                             effort=str(effort or ""), route=rkey)
            acct = (routing.read_accounts(repo).get(agent) or {}).get("active")   # 이 워커가 뜬 계정(Orca에서 고른 계정)
            if acct:
                with open(repo / "orchestration/state/dispatch_accounts.tsv", "a", encoding="utf-8") as f:
                    f.write(f"{did}\t{agent}\t{acct}\t{int(time.time())}\n")
        launched[agent] = launched.get(agent, 0) + 1
        print(f"  {title} {otid} {did}")
    if launched and not a.dry_run:
        try:   # 새 워크트리 부모 폴더가 생겼을 수 있다: 훅 주입 끄기 표식을 맞춘다(하네스가 lean일 때만. 조용히)
            import harness
            harness.ensure_markers(repo, cfg)
        except Exception:  # noqa: BLE001
            pass
    return rc


if __name__ == "__main__":
    sys.exit(kitlib.guarded_main(main, "launch", wait=60, busy_rc=1))
