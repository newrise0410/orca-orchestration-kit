#!/usr/bin/env python3
"""독립 채점: 원 요구 문서와 저장소만 주고, 구현에 쓰지 않은 구독의 세션이 직접 켜 보고 요구사항별로 판정하게 한다.

  orchestration/tools/grade.py launch [--commit <ref>] [--dry-run]   # 가린 사본 브랜치를 만들고 채점 워커를 띄운다
  orchestration/tools/grade.py prepare [--commit <ref>]              # 가린 사본 브랜치만 만든다(grade/<시각>)
  orchestration/tools/grade.py compare [--report <파일>] [--table <파일>]   # 채점 결과와 자체 충족표 대조. 자체가 더 높은 행이 있으면 종료코드 1
  orchestration/tools/grade.py status                                # 마지막 채점 기록

왜 있나(공고 모의 실행 2026-12, 그 프로젝트 운영이슈 I-21): 작업 단위 검토 121회를 거친 자체 충족표가 '충족 21 · 모의 3'이었는데,
충족표·증적 없이 공고와 저장소만 받은 다른 구독의 채점은 '충족 5 · 모의 충족 11 · 부분 8'이었다. 검토가 본 것은 우리가 좁혀 쓴
보장 문구였고, 원 요구 문장에서 출발해 결과물을 밖에서 켜 보는 단계가 없었다. 이 도구가 그 단계다.

- 가린 사본: 기준 커밋의 트리에서 자체 판정과 그 근거(충족표·추적표·증적·검토 기록·orchestration/·AGENTS.md 등, kit.yaml grade.hide)를
  뺀 것을 부모 없는 커밋 하나로 만든다(브랜치 grade/<시각>). 채점 워커의 워크트리는 그 브랜치에서 뜬다.
  같은 저장소라 git으로 다른 브랜치를 읽을 수는 있다 — 명세로 금하고(버전·태그 확인만 허용) 보고서의 실행 명령으로 확인한다.
- 채점 구독: 이 저장소에서 구현(new·retry·handoff)을 맡은 적 없는 구독 가운데 라우팅이 한도 여유를 보고 고른다.
  그런 구독이 없으면 구현 투입이 가장 적은 구독으로 띄우고 '독립성 약함'을 기록한다(--agent로 직접 고를 수도 있다).
- 판정 넷: 충족 · 모의 충족(합성 데이터·자체 규격·대역으로만 보임) · 부분 · 미충족. 채점자는 보고서 파일(grade.report, 기본 GRADE.md)을
  자기 브랜치에 커밋하고 worker_done으로 알린다.
- compare: 자체 충족표의 기호(● ◎ ◐ ○ 또는 낱말)와 채점 판정을 번호로 맞춰, 자체가 더 높은 행을 낸다. 그 행이 0이어야 충족표를 밖에 낼 수 있다.
  스스로 올리지 않는다: 근거가 해소돼도 다음 채점이 올릴 때까지 자체 기호는 채점보다 높이지 않는다.
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import kitlib  # noqa: E402
import routing  # noqa: E402
import store  # noqa: E402

LEVELS = {"충족": 3, "모의 충족": 2, "부분": 1, "미충족": 0}
SYMBOLS = {"●": 3, "◎": 2, "◐": 1, "○": 0}
NAMES = {v: k for k, v in LEVELS.items()}
ID_RX = re.compile(r"^[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+$")


def git(repo, *args, env=None, check=True):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout.strip() if check else p


def gcfg(cfg, key, default=None):
    return kitlib.cfg_get(cfg, f"grade.{key}", default)


def hidden_paths(repo, cfg, commit):
    """가릴 경로(기준 커밋에 있는 것만). 자체 판정과 그 근거, 세션 지시문."""
    docs = str(kitlib.cfg_get(cfg, "paths.docs", "docs")).strip("/")
    ev = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    ev_root = str(Path(ev.replace("{id}", "\0")).parent).split("\0")[0].rstrip("/")
    want = ["orchestration", "AGENTS.md", "CLAUDE.md", "GEMINI.md", ev_root, f"{docs}/05_reports", f"{docs}/07_process"]
    table = str(gcfg(cfg, "table", "") or "").strip()
    pats = [str(kitlib.cfg_get(cfg, "paths.rtm", "") or ""), table] + [str(x) for x in kitlib.as_list(gcfg(cfg, "hide", []))]
    files = git(repo, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", commit).splitlines()
    out = []
    for w in want:
        if w and any(f == w or f.startswith(w + "/") for f in files):
            out.append(w)
    import fnmatch
    for p in pats:
        p = p.strip()
        if not p:
            continue
        hit = [f for f in files if fnmatch.fnmatch(f, p) or f == p.rstrip("/") or f.startswith(p.rstrip("/") + "/")]
        out += [p.rstrip("/")] if any(f.startswith(p.rstrip("/") + "/") for f in hit) else hit
    keep = str(gcfg(cfg, "source", "") or "").strip()
    uniq = sorted({o for o in out if o and o != keep})
    return [o for o in uniq if not any(o.startswith(p + "/") for p in uniq)]   # 폴더를 가리면 그 안의 파일은 따로 적지 않는다


def prepare(repo, cfg, commit, stamp, dry):
    """기준 커밋에서 가릴 경로를 뺀 트리를 부모 없는 커밋으로 → (브랜치, 커밋, 가린 경로)."""
    full = git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}")
    hide = hidden_paths(repo, cfg, full)
    src = str(gcfg(cfg, "source", "") or "").strip()
    if src and git(repo, "cat-file", "-e", f"{full}:{src}", check=False).returncode != 0:
        raise RuntimeError(f"요구 문서 {src}가 {commit}에 없다(kit.yaml grade.source)")
    branch = f"grade/{stamp}"
    if dry:
        return branch, "(dry-run)", hide
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(td) / "index"))
        git(repo, "read-tree", full, env=env)
        if hide:
            git(repo, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *hide, env=env)
        tree = git(repo, "write-tree", env=env)
    msg = f"독립 채점용 사본: {full[:12]}에서 자체 판정·증적·세션 지시문을 뺀 것\n\n기준 커밋: {full}\n가린 경로: {', '.join(hide) or '(없음)'}"
    blind = git(repo, "commit-tree", tree, "-m", msg)
    git(repo, "branch", "-f", branch, blind)
    return branch, blind, hide


def impl_agents(repo, tasks):
    """구독별 구현 투입 수(new·retry·handoff). 채점 독립성 판정에 쓴다."""
    n = {}
    for r in routing.read_dispatch(repo, set(tasks)):
        if r.get("kit_id") and r["mode"] in ("new", "retry", "handoff") and r.get("agent"):
            n[r["agent"]] = n.get(r["agent"], 0) + 1
    return n


def pick_grader(repo, cfg, tasks, live=None):
    """→ (결정 dict|None, 독립 여부, 설명). 구현에 쓰지 않은 구독 중 라우팅이 고른 것. 없으면 구현 투입이 가장 적은 구독."""
    catalog, pol = routing.load(repo)
    used = impl_agents(repo, tasks)
    probe = {"__GRADE__": {"id": "__GRADE__", "title": "독립 채점", "layer": "L0", "kind": "review", "critical": True,
                           "acceptance": "원 요구 문서와 저장소만으로 요구사항별 충족 판정", "write_scope": []}}
    def ask(exclude):
        return routing.route(repo, cfg, "__GRADE__", dict(tasks, **probe), "review", live_dids=live, catalog=catalog, pol=pol,
                             exclude_agents=set(exclude) or None)
    dec = ask(used)
    if dec.get("key"):
        return dec, True, f"구현에 쓰지 않은 구독: {routing.describe(dec)}"
    # 독립 구독이 없다(전부 구현에 썼거나 한도·쿨다운): 구현 투입이 적은 구독부터
    agents = sorted({m.get("agent") for m in routing.resolve_catalog(catalog, routing.discover(repo, catalog))["models"].values() if m.get("agent")},
                    key=lambda a: (used.get(a, 0), a))
    for i, a in enumerate(agents):
        dec = ask([x for x in agents if x != a])
        if dec.get("key"):
            return dec, False, (f"독립성 약함 — 구현에 쓰지 않은 구독이 없다(구현 투입 {used.get(a, 0)}회인 {a}로): {routing.describe(dec)}")
    return None, False, "채점에 쓸 구독이 없다(한도·쿨다운). --agent로 직접 고르거나 한도가 풀린 뒤 다시 낸다"


def spec_text(repo, cfg, commit, branch, hide, independent, ids):
    tpl = Path(repo) / str(kitlib.cfg_get(cfg, "paths.templates", "orchestration/templates")) / "grade-spec.md"
    text = tpl.read_text(encoding="utf-8") if tpl.is_file() else (TOOLS.parent.parent / "templates/sessions/grade-spec.md").read_text(encoding="utf-8")
    src = str(gcfg(cfg, "source", "") or "").strip()
    v = {"project": str(kitlib.cfg_get(cfg, "project.name", "") or ""), "source": src or "(kit.yaml grade.source가 비어 있다 — 저장소의 요구 문서를 찾아 쓴다)",
         "ids": ", ".join(ids) if ids else "요구 문서에 번호가 붙은 요구사항 전부(제품으로 답할 수 없는 인력·일정 항목은 빼고 그 목록을 적는다)",
         "commit": commit, "branch": branch, "report": str(gcfg(cfg, "report", "GRADE.md") or "GRADE.md"),
         "hidden": ", ".join(f"`{h}`" for h in hide) or "(없음)",
         "run_hint": str(gcfg(cfg, "run_hint", "") or "").strip() or "저장소의 README·시연 문서에 적힌 절차",
         "independence": "" if independent else "\n> 이 세션의 구독은 이 저장소의 구현에도 쓰였다(독립 구독이 없었다). 판정은 같은 기준으로 하되 보고서 머리에 이 사실을 적는다.\n"}
    return re.sub(r"\{(\w+)\}", lambda m: v.get(m.group(1), m.group(0)), text)


def read_state(repo):
    return store.kv_get(repo, "grade", {}) or {}


def cmd_launch(repo, cfg, a):
    _, tasks = kitlib.all_tasks(repo, cfg)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    main_b = str(kitlib.cfg_get(cfg, "project.main_branch", "main") or "main")
    commit = a.commit or main_b
    try:
        branch, blind, hide = prepare(repo, cfg, commit, stamp, a.dry_run)
        full = git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}")
    except RuntimeError as e:
        print(f"채점 준비 실패: {e}", file=sys.stderr)
        return 2
    print(f"가린 사본: {branch} ({blind[:12]}) ← {commit} ({full[:12]}) · 가린 경로 {len(hide)}개: {', '.join(hide) or '(없음)'}")
    if a.prepare_only:
        return 0
    ids = [str(x) for x in kitlib.as_list(gcfg(cfg, "ids", []))]
    if a.agent:
        used = impl_agents(repo, tasks)
        independent = a.agent not in used
        dec = {"agent": a.agent, "model": a.model, "effort": a.effort, "key": ""}
        why = f"직접 고름: {a.agent} {a.model or ''}" + ("" if independent else f" (독립성 약함 — 구현 투입 {used[a.agent]}회)")
    else:
        dec, independent, why = pick_grader(repo, cfg, tasks)
    print(f"채점 구독: {why}")
    if not dec:
        return 1
    if not independent and not (a.allow_used or a.agent):
        print("  구현에 쓴 구독으로 채점하려면 --allow-used (결과에 '독립성 약함'이 남는다)", file=sys.stderr)
        return 1
    spec = spec_text(repo, cfg, full, branch, hide, independent, ids)
    run_id = str(kitlib.cfg_get(cfg, "orca.work_run", "") or "")
    title = f"GRADE {stamp}"
    cmd = [kitlib.orca_cli(), "orchestration", "worker-start", "--spec-file", "-", "--task-title", title, "--agent", str(dec["agent"])]
    if dec.get("model"):
        cmd += ["--model", str(dec["model"])] + (["--effort", str(dec["effort"])] if dec.get("effort") else [])
    cmd += ["--worktree", "new-child", "--base-branch", branch, "--name", f"grade-{stamp}", "--display-name", title]
    cmd += (["--run", run_id] if run_id else []) + ["--json"]
    if a.dry_run:
        print("  (dry-run) " + " ".join(cmd))
        print("  (dry-run) 명세:\n" + "\n".join("    " + ln for ln in spec.splitlines()[:12]) + "\n    …")
        return 0
    p = subprocess.run(cmd, input=spec, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    m = re.search(r"ctx_[0-9A-Za-z]+", out)
    if p.returncode != 0 or not m:
        print(f"채점 워커를 띄우지 못했다(가린 사본 {branch}는 남아 있다 — 원인을 고친 뒤 grade.py launch --commit {commit}):\n{out[:1200]}", file=sys.stderr)
        return 1
    did = m.group(0)
    rec = {"stamp": stamp, "commit": full, "ref": commit, "branch": branch, "blind": blind, "hidden": hide, "dispatch": did,
           "agent": dec["agent"], "model": str(dec.get("model") or ""), "key": dec.get("key") or "", "independent": independent,
           "report": str(gcfg(cfg, "report", "GRADE.md") or "GRADE.md")}
    with kitlib.locked(repo):
        st = read_state(repo)
        st["last"] = rec
        st.setdefault("history", []).append({k: rec[k] for k in ("stamp", "commit", "dispatch", "agent", "independent")})
        store.kv_set(repo, "grade", st, indent=1)
        store.add_dispatch(repo, title=title, otid="", did=did, name=f"grade-{stamp}", ts=dt.datetime.now().strftime("%F %T"),
                           agent=str(dec["agent"]), model=str(dec.get("model") or ""), effort=str(dec.get("effort") or ""),
                           key=dec.get("key") or "", difficulty="", jev="")
        kitlib.log_event(repo, "grade", "", stage="launch", did=did, commit=full, agent=str(dec["agent"]), independent=independent)
    print(f"채점 투입: {title} {did} — 보고가 오면 python3 orchestration/tools/grade.py compare")
    return 0


def parse_table(text):
    """마크다운 표에서 {번호: (수준, 원문)} — 번호처럼 생긴 첫 칸과, 판정 낱말·기호가 있는 가장 앞 칸.
    '## 판정' 절이 있으면 그 절만 읽는다(보고서의 다른 표 — 지난 회차 비교 등 — 가 섞이지 않게)."""
    m = re.search(r"(?m)^##\s*판정\s*$(.*?)(?=^##\s|\Z)", text, re.S)
    if m:
        text = m.group(1)
    out = {}
    for ln in text.splitlines():
        if not ln.lstrip().startswith("|"):
            continue
        cells = [c.strip().strip("*`") for c in ln.strip().strip("|").split("|")]
        if not cells or not ID_RX.match(cells[0]):
            continue
        for c in cells[1:]:
            lv = level_of(c)
            if lv is not None:
                out.setdefault(cells[0], (lv, c))
                break
    return out


def level_of(cell):
    c = cell.strip().strip("*` ")
    if c in SYMBOLS:
        return SYMBOLS[c]
    if c and c[0] in SYMBOLS and len(c) <= 8:
        return SYMBOLS[c[0]]
    for name in ("모의 충족", "미충족", "충족", "부분"):   # 긴 낱말부터(미충족·모의 충족 안에 '충족'이 들어 있다)
        if c == name or (c.startswith(name) and len(c) <= len(name) + 6):
            return LEVELS[name]
    return None


def find_report(repo, st, given):
    if given:
        p = Path(given)
        return (p.read_text(encoding="utf-8"), str(p)) if p.is_file() else (None, f"{given}: 파일이 없다")
    last = st.get("last") or {}
    name = last.get("report") or "GRADE.md"
    refs = git(repo, "for-each-ref", "--format=%(refname:short)", "--contains", last.get("blind", ""), "refs/heads", check=False)
    for ref in (refs.stdout.split() if hasattr(refs, "stdout") else []):
        if ref == last.get("branch"):
            continue
        show = git(repo, "show", f"{ref}:{name}", check=False)
        if show.returncode == 0 and show.stdout.strip():
            return show.stdout, f"{ref}:{name}"
    return None, f"채점 보고서({name})를 찾지 못했다 — 채점 워커가 커밋한 브랜치를 확인하거나 --report <파일>"


def cmd_compare(repo, cfg, a):
    st = read_state(repo)
    rep, where = find_report(repo, st, a.report)
    if rep is None:
        print(where, file=sys.stderr)
        return 2
    tpat = a.table or str(gcfg(cfg, "table", "") or "")
    tfiles = sorted(glob.glob(str(Path(repo) / tpat))) if tpat else []
    if not tfiles:
        print(f"자체 충족표를 찾지 못했다({tpat or 'kit.yaml grade.table이 비어 있다'}) — --table <파일>", file=sys.stderr)
        return 2
    own = parse_table(Path(tfiles[-1]).read_text(encoding="utf-8"))
    ext = parse_table(rep)
    if not ext:
        print(f"채점 보고서({where})에서 판정 표를 읽지 못했다(| 번호 | 판정 | … 꼴이어야 한다)", file=sys.stderr)
        return 2
    cnt = lambda d: " · ".join(f"{NAMES[k]} {sum(1 for v in d.values() if v[0] == k)}" for k in (3, 2, 1, 0))  # noqa: E731
    print(f"채점 보고서: {where}\n자체 충족표: {Path(tfiles[-1]).relative_to(repo)}")
    print(f"  채점: {cnt(ext)} (계 {len(ext)})\n  자체: {cnt({k: v for k, v in own.items() if k in ext})} (채점 대상 {len(ext)}건 기준)")
    higher = [(k, own[k], ext[k]) for k in ext if k in own and own[k][0] > ext[k][0]]
    lower = [(k, own[k], ext[k]) for k in ext if k in own and own[k][0] < ext[k][0]]
    missing = [k for k in ext if k not in own]
    for k, o, e in higher:
        print(f"  [과대] {k}: 자체 {NAMES[o[0]]} > 채점 {NAMES[e[0]]}")
    for k, o, e in lower:
        print(f"  [낮음] {k}: 자체 {NAMES[o[0]]} < 채점 {NAMES[e[0]]} (올릴지는 근거를 보고 정한다)")
    if missing:
        print(f"  [없음] 자체 충족표에 없는 번호 {len(missing)}건: {', '.join(missing[:12])}")
    last = st.get("last") or {}
    if last and not last.get("independent", True):
        print("  참고: 이 채점은 구현에도 쓴 구독이 했다(독립성 약함)")
    if not a.dry_run:
        kitlib.log_event(repo, "grade", "", stage="compare", higher=len(higher), lower=len(lower), missing=len(missing), total=len(ext))
    if higher or missing:
        print(f"결과: 자체 충족표를 그대로 낼 수 없다 — 과대 {len(higher)}건" + (f" · 빠진 번호 {len(missing)}건" if missing else "")
              + ". 과대 행은 고치거나 채점 판정으로 내린다(스스로 올리지 않는다)")
        return 1
    print("결과: 자체 기호가 채점보다 높은 행 0건")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="독립 채점(원 요구 문서와 저장소만으로, 구현에 쓰지 않은 구독이)")
    ap.add_argument("cmd", choices=["launch", "prepare", "compare", "status"])
    ap.add_argument("--commit", help="채점할 커밋(기본: main 브랜치 끝)")
    ap.add_argument("--agent"), ap.add_argument("--model"), ap.add_argument("--effort")
    ap.add_argument("--allow-used", dest="allow_used", action="store_true", help="독립 구독이 없으면 구현에 쓴 구독으로라도 띄운다")
    ap.add_argument("--report"), ap.add_argument("--table")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    kitlib.set_dry(a.dry_run)
    repo = kitlib.repo_root(a.repo)
    os.chdir(repo)
    cfg = kitlib.load_config(repo, a.config)
    a.prepare_only = a.cmd == "prepare"
    if a.cmd in ("launch", "prepare"):
        return cmd_launch(repo, cfg, a)
    if a.cmd == "compare":
        return cmd_compare(repo, cfg, a)
    last = read_state(repo).get("last")
    if not last:
        print("채점 기록 없음 — grade.py launch")
        return 0
    print(f"마지막 채점 {last['stamp']}: {last['agent']} {last.get('model', '')} · dispatch {last['dispatch']} · 기준 {last['commit'][:12]}"
          f" · 가린 사본 {last['branch']}" + ("" if last.get("independent", True) else " · 독립성 약함"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
