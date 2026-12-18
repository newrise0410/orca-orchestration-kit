#!/usr/bin/env python3
"""병합 승인을 커밋에 묶는다(교훈 L-85): 검토한(또는 마스터가 받기로 한) 바로 그 커밋이 병합되는가.

왜: 관문은 병합하는 순간의 작업 브랜치 끝을 합친다. 승인이 작업 ID에만 묶여 있으면, 승인 뒤에 들어온 구현 커밋이 검토 없이 같이 들어간다
(현장: 한계를 적고 병합하기로 한 뒤 시험을 고친 커밋 셋과 손으로 푼 충돌이 더 붙었고, 관문을 다시 세우자 그대로 병합됐다).

승인은 넷 중 하나다. 모두 state/approvals.json과 이력(events.jsonl, kind approve)에 커밋과 함께 남는다.
  review  검토 판정 '통과'(advance.py가 적는다). 커밋은 검토 보고서 머리 칸의 target, 없으면 검토를 낼 때의 브랜치 끝
  accept  마스터가 한계를 적고 병합하기로 함(advance.py --accept)
  hand    사람·매니저가 직접 확인함(gate.py <ID> --approve '<까닭>' · jobs.py --requeue <ID> gate --approve '<까닭>')
  light   가벼운 작업이라 검토 없이 간다(advance.py가 light.py로 판정한 그 커밋, v0.36). 판정 기록이 없으면(매니저가 보고를
          손으로 처리하고 관문을 바로 불렀다) 관문이 같은 규칙으로 지금 브랜치 끝을 판정한다 — 기록하지 않고 그 자리에서만(v0.36.2)

승인한 커밋 뒤에 붙은 것은 이렇게 본다(통합 브랜치에 이미 있는 커밋은 세지 않는다).
  통합 브랜치를 합친 병합 커밋   받는다. 손으로 푼 파일이 있으면 관문 기록에 적는다
  증적 폴더만 바꾼 커밋          받는다
  그 밖의 커밋                   멈춘다: 다시 검토하거나 다시 승인한다

kit.yaml flow.gate.approval: block(기본, 멈춘다) | warn(알리고 진행) | off. 검토 없이 가는 작업(review: false · flow.auto_review 꺼짐)은 보지 않는다.

  python3 orchestration/tools/approval.py <작업ID>     # 승인한 커밋과 그 뒤에 붙은 것(아무것도 바꾸지 않는다)
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import store  # noqa: E402

KV, KEEP = "approvals", 300
BY = {"review": "검토 통과", "accept": "마스터가 한계를 적고 병합하기로 함", "hand": "직접 확인", "light": "가벼운 작업(검토 없이)"}
RC = 7        # 관문의 종료 코드: 승인이 없거나 승인 뒤에 새 커밋이 있다


def _git(repo, *a):
    p = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *a], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def _is_anc(repo, a, b):
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", a, b], capture_output=True).returncode == 0


def commit_of(repo, ref):
    return _git(repo, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}") if ref else ""


def tip(repo, rem, b):
    """브랜치 최신 커밋: 로컬과 원격 중 앞선 것. 갈라졌으면 예외."""
    loc = _git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{b}")
    r = _git(repo, "rev-parse", "-q", "--verify", f"refs/remotes/{rem}/{b}") if rem else ""
    if not loc or not r or loc == r:
        return loc or r
    if _is_anc(repo, r, loc):
        return loc
    if _is_anc(repo, loc, r):
        return r
    raise RuntimeError(f"로컬 {b}와 {rem}/{b}가 갈라졌다. 먼저 맞춘다")


# ───────────────────────── 기록
def _edit(repo, fn):
    with kitlib.locked(repo):
        d = store.kv_get(repo, KV, {}) or {}
        fn(d)
        if len(d) > KEEP:
            d = dict(sorted(d.items(), key=lambda x: str((x[1] or {}).get("ts") or ""))[-KEEP:])
        store.kv_set(repo, KV, d, indent=1)


def seen(repo, tid, did, sha):
    """검토를 낸 순간의 브랜치 끝. 검토 보고서에 대상 커밋이 없을 때 쓴다."""
    if sha:
        _edit(repo, lambda d: d.setdefault(str(tid), {}).update(seen={"did": did, "sha": sha}, ts=time.strftime("%Y-%m-%d %H:%M:%S")))


def record(repo, tid, sha, by, did="", why=""):
    """이 커밋의 병합을 승인한다."""
    e = {"sha": sha, "by": by, "did": did, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "why": " ".join(str(why).split())[:200]}

    def put(d):
        old = d.get(str(tid)) or {}
        d[str(tid)] = {**({"seen": old["seen"]} if old.get("seen") else {}), **{k: v for k, v in e.items() if v}}
    _edit(repo, put)
    kitlib.log_event(repo, "approve", tid, commit=sha, by=by, did=did, text=e["why"])


def revoke(repo, tid):
    """앞의 승인을 거둔다(검토가 차단했다)."""
    def cut(d):
        d[str(tid)] = {k: v for k, v in (d.get(str(tid)) or {}).items() if k == "seen"}
    if ((store.kv_get(repo, KV, {}) or {}).get(str(tid)) or {}).get("by"):
        _edit(repo, cut)


def reviewed_commit(repo, tid, did, target, branch_tip, base_tip=""):
    """검토가 본 커밋: 보고서 머리 칸의 target(작업 브랜치의 커밋일 때만 — 통합 브랜치에 이미 있는 커밋이면 잘못 적은 것이다)
    → 검토를 낼 때의 브랜치 끝 → ''(모른다)."""
    t = commit_of(repo, str(target or "").strip())
    if t and (not branch_tip or _is_anc(repo, t, branch_tip)) and not (base_tip and _is_anc(repo, t, base_tip)):
        return t
    s = ((store.kv_get(repo, KV, {}) or {}).get(str(tid)) or {}).get("seen") or {}
    return str(s.get("sha") or "") if s.get("did") == did else ""


# ───────────────────────── 판정
def review_state(repo, cfg, tasks, tid):
    """검토가 끝나 통과했는가 → (bool, 아니면 이유, 마지막 검토 투입 | None). status review는 검토 워커를 띄운 직후부터라 그것만으로는 통과가 아니다.
    마지막 검토 투입 뒤에 구현 투입(보완)이 없고, 그 검토 뒤의 마지막 실적(route_feedback.tsv)이 pass·minor여야 한다."""
    import routing
    rows = [r for r in routing.read_dispatch(repo, set(tasks)) if r["kit_id"] == tid]
    rv = [r for r in rows if r["mode"] == "review"]
    if not rv:
        return False, "검토 투입 기록 없음", None
    last = rv[-1]
    # 순서는 dispatch.tsv 줄 순서로 본다(시각은 초 단위라 같은 초의 검토·보완을 가르지 못한다)
    li = max(i for i, r in enumerate(rows) if r is last)
    if any(r["mode"] != "review" for r in rows[li + 1:]):
        return False, "마지막 검토 뒤에 보완 투입이 있다(다시 검토 전)", last
    # 판정은 그 검토 투입의 것이어야 한다: dispatch ID가 적힌 판정은 ID로 묶는다. ID 없는 기록(손으로 남긴 판정·예전 기록)은
    # 시각으로 본다 — 검토는 투입한 그 초에 끝나지 않으므로 같은 초의 판정은 이전 차수 것이다
    fb = [f for f in routing.read_feedback(repo) if f["kit_id"] == tid
          and (f["did"] == last["did"] if f.get("did") else f["ts"] > last["ts"])]
    if not fb:
        return False, (f"검토 판정 기록 없음(검토 진행 중이거나 보고 미처리 — 검토 보고를 손으로 처리했으면 판정을 적는다: "
                       f"models.py feedback {tid} pass|minor --dispatch {last['did']})"), last
    if fb[-1]["score"] < 0.7:
        return False, "마지막 검토 판정이 차단", last
    return True, "", last


def needed(t, cfg):
    """이 작업의 병합에 승인이 필요한가."""
    return t.get("review") is not False and bool(kitlib.cfg_get(cfg, "flow.auto_review", True)) and policy(cfg) != "off"


def policy(cfg):
    v = kitlib.cfg_get(cfg, "flow.gate.approval", "block")
    v = "off" if v is False else str(v).strip().lower()
    return v if v in ("block", "warn", "off") else "block"


def _report_target(repo, cfg, title):
    """검토 보고서의 머리 칸에서 대상 커밋(승인 기록이 없던 판에서 통과한 검토)."""
    import report
    rid = str(title).split()[0]
    path = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", rid)
    rem = kitlib.git_remote(cfg)
    for ref in [f"refs/heads/req/{rid}"] + ([f"refs/remotes/{rem}/req/{rid}"] if rem else []) + ["HEAD"]:
        h, _ = report.parse_header(_git(repo, "show", f"{ref}:{path}"))
        if h and h.get("target"):
            return str(h["target"])
    return ""


def light_now(repo, cfg, tasks, tid, s, d, last):
    """advance를 거치지 않고 관문에 온 가벼운 작업(매니저가 보고를 손으로 처리했다) → 지금 브랜치 끝(s)을 승인으로 보면 그 승인, 아니면 None.
    advance와 같은 규칙(light.py): 검토를 건너뛰는 등급(코드 변경 없음 · 작은 코드 변경 · review: skip인 배포되지 않는 경로)이거나,
    review: once인 배포되지 않는 경로가 좁은 검토의 판정을 받았고 그 뒤에 보완이 나갔을 때(보완 뒤에는 다시 검토하지 않는다).
    판정이 아직 없는 검토 · 차단된 그 커밋 그대로는 승인이 아니다. 현장: once 작업의 보완을 손으로 처리하자 관문이 다시 검토를 요구했다."""
    if not s or not d:
        return None
    try:
        import light
        import routing
        rows = [r for r in routing.read_dispatch(repo, set(tasks)) if r["kit_id"] == tid]
        r = light.classify(repo, cfg, tasks.get(tid) or {}, d, s, reviewed=last is not None)
        k = r.get("kind")
        if not k:
            return None
        name = light.NAMES[k]
        if not light.skips_review(cfg, k):
            if k != "tool" or last is None:
                return None
            li = max(i for i, x in enumerate(rows) if x is last or x["did"] == last["did"])
            judged = any(f.get("did") == last["did"] for f in routing.read_feedback(repo) if f["kit_id"] == tid)
            if not judged or not any(x["mode"] in ("retry", "handoff", "new") for x in rows[li + 1:]):
                return None
            name += " · 좁은 검토 뒤 보완"
    except Exception:  # noqa: BLE001 — 판정을 못 하면 승인이 아니다(지금처럼 멈춘다)
        return None
    return {"sha": s, "by": "light", "did": "", "why": f"{name}: {r['why']} (관문이 판정 — advance의 기록 없음)", "ts": time.strftime("%Y-%m-%d %H:%M:%S")}


def lookup(repo, cfg, tasks, tid, branch_tip, base_tip=""):
    """이 작업의 승인 → ({sha('' = 모른다), by, did, why, ts} | None, 없으면 그 까닭)."""
    e = (store.kv_get(repo, KV, {}) or {}).get(str(tid)) or {}
    if e.get("by"):
        return e, ""
    ok, why, last = review_state(repo, cfg, tasks, tid)
    if ok:      # 승인 기록을 남기지 않던 판에서 통과한 검토
        return {"sha": reviewed_commit(repo, tid, last["did"], _report_target(repo, cfg, last["title"]), branch_tip, base_tip), "by": "review", "did": last["did"], "ts": last["ts"]}, ""
    lt = light_now(repo, cfg, tasks, tid, branch_tip, base_tip, last)
    if lt:
        return lt, ""
    acc = [x for x in store.events(repo, "advance:상한") if str(x.get("task")) == str(tid) and x.get("stage") == "accept"]
    if acc:
        import routing
        at = str(acc[-1].get("ts") or "").replace("T", " ")
        if not any(r["kit_id"] == tid and r["ts"] > at for r in routing.read_dispatch(repo, set(tasks))):
            return {"sha": "", "by": "accept", "why": str(acc[-1].get("text") or "")[:200], "ts": at}, ""
    return None, why


def _files(repo, c):
    return [x for x in _git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "--root", c).splitlines() if x]


def _by_hand(repo, c):
    """병합 커밋에서 사람이 고친 파일(자동 병합 결과와 다른 것). git 2.35 전이면 양쪽 부모와 모두 다른 파일."""
    p = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", "show", "--remerge-diff", "--name-only", "--format=", c], capture_output=True, text=True)
    out = p.stdout if p.returncode == 0 else _git(repo, "diff-tree", "-c", "--no-commit-id", "--name-only", "-r", c)
    return [x for x in out.splitlines() if x]


def since(repo, sha, s, d, evidence=""):
    """승인한 커밋(sha) 뒤에 작업 브랜치(s)에 붙은 것. 통합 브랜치(d)에 이미 있는 커밋은 뺀다 → {new: [(커밋, 제목)], evidence: 수, merges: 수, resolved: [파일]}."""
    out = {"new": [], "evidence": 0, "merges": 0, "resolved": []}
    if sha == s:
        return out
    rng = [s, f"^{sha}"] + ([f"^{d}"] if d else [])
    for c in _git(repo, "rev-list", "--no-merges", "--reverse", *rng).splitlines():
        fs = _files(repo, c)
        if evidence and all(f.startswith(evidence) for f in fs):
            out["evidence"] += 1
        else:
            out["new"].append((c, _git(repo, "log", "-1", "--format=%s", c)))
    for c in _git(repo, "rev-list", "--merges", "--reverse", *rng).splitlines():
        out["merges"] += 1
        out["resolved"] += [f for f in _by_hand(repo, c) if f not in out["resolved"] and not (evidence and f.startswith(evidence))]
    return out


def ways(tid):
    return (f"다시 검토: tools/launch.sh --review --suffix <r번호> {tid} · 마스터가 이대로 받기로 했으면: advance.py --accept {tid} --limits '<남기는 한계>' · "
            f"직접 확인했으면: jobs.py --requeue {tid} gate --approve '<누가·왜>'")


def check(repo, cfg, tasks, tid, s=None, d=None):
    """이 작업을 지금 병합해도 되는가 → {ok, stop(멈출 일인가), why(아닌 까닭), line(관문 기록에 적을 한 줄), sha, by}."""
    t = tasks.get(tid) or {}
    res = {"ok": True, "stop": False, "why": "", "line": "", "sha": "", "by": ""}
    if not needed(t, cfg):
        return res
    rem = kitlib.git_remote(cfg)
    s = s or tip(repo, rem, str(t.get("branch") or ""))
    d = d or tip(repo, rem, str(t.get("base") or ""))
    if not s or (d and _is_anc(repo, s, d)):      # 브랜치가 없거나 이미 합쳐졌다: 관문이 제 이유로 알린다
        return res
    a, why = lookup(repo, cfg, tasks, tid, s, d)
    block = policy(cfg) == "block"
    if a is None:
        return dict(res, ok=False, stop=block, why=f"병합 승인이 없다({why})")
    res.update(sha=str(a.get("sha") or ""), by=str(a.get("by") or ""))
    who = BY.get(res["by"], res["by"]) + (f" {a['did']}" if a.get("did") else "") + (f": {a['why']}" if a.get("why") else "")
    if not res["sha"]:
        return dict(res, line=f"{who} · 승인한 커밋을 몰라 견주지 못했다")
    ev = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).split("{id}")[0]
    if not commit_of(repo, res["sha"]):
        return dict(res, line=f"{who} · 승인한 커밋 {res['sha'][:9]}이 이 저장소에 없어 견주지 못했다")
    x = since(repo, res["sha"], s, d, ev)
    if x["new"]:
        n = len(x["new"])
        return dict(res, ok=False, stop=block, why=f"승인한 커밋 {res['sha'][:9]}({who}) 뒤에 검토하지 않은 커밋 {n}개: "
                    + " · ".join(f"{c[:9]} {m[:60]}" for c, m in x["new"][:3]) + (" …" if n > 3 else ""))
    more = ([f"통합 브랜치 병합 {x['merges']}개" + (f"(손으로 푼 파일: {', '.join(x['resolved'][:6])}{' …' if len(x['resolved']) > 6 else ''})" if x["resolved"] else "")]
            if x["merges"] else []) + ([f"증적 커밋 {x['evidence']}개"] if x["evidence"] else [])
    return dict(res, line=f"{who} · 커밋 {res['sha'][:9]}" + (f" · 그 뒤: {' · '.join(more)}" if more else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description="병합 승인: 승인한 커밋과 그 뒤에 붙은 것")
    ap.add_argument("tasks", nargs="+"), ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    _, tasks = kitlib.all_tasks(repo, cfg)
    rc = 0
    for tid in a.tasks:
        if tid not in tasks:
            print(f"{tid}: tasks.yaml에 없다", file=sys.stderr)
            rc = 2
            continue
        try:
            r = check(repo, cfg, tasks, tid)
        except RuntimeError as e:
            print(f"{tid}: {e}", file=sys.stderr)
            rc = 2
            continue
        print(f"{tid}: " + ("병합할 수 있다" + (f" — {r['line']}" if r["line"] else " — 승인을 보지 않는 작업이거나 이미 합쳐졌다") if r["ok"] else f"{r['why']} → {ways(tid)}"))
        rc = rc or (0 if r["ok"] else RC)
    return rc


if __name__ == "__main__":
    sys.exit(main())
