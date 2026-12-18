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
from pathlib import Path, PurePosixPath

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import kitlib  # noqa: E402
import routing  # noqa: E402
import store  # noqa: E402

LEVELS = {"충족": 3, "모의 충족": 2, "부분": 1, "미충족": 0}
SYMBOLS = {"●": 3, "◎": 2, "◐": 1, "○": 0}
NAMES = {v: k for k, v in LEVELS.items()}


def git(repo, *args, env=None, check=True):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout.strip() if check else p


def gcfg(cfg, key, default=None):
    return kitlib.cfg_get(cfg, f"grade.{key}", default)


def path_hit(pat, f):
    """경로 무늬가 파일 f를 가리나. 구간('/')마다 맞춘다(* 는 '/'를 넘지 않는다). 무늬가 f의 앞 구간들과 맞으면 그 아래 전부가 대상이다
    (폴더 무늬 'a/*/' · 'docs/x'는 그 아래 파일까지, 파일 무늬 'a/*.md'는 a 바로 아래 .md만)."""
    import fnmatch
    ps, fs = [s for s in pat.strip("/").split("/") if s], f.split("/")
    return bool(ps) and len(ps) <= len(fs) and all(fnmatch.fnmatchcase(fs[i], ps[i]) for i in range(len(ps)))


def hidden_paths(repo, cfg, commit):
    """가릴 것 → (파일 목록, 보여 줄 요약). 자체 판정과 그 근거, 세션 지시문, 지난 채점 보고서. 원 요구 문서(grade.source)는 어떤 무늬에 걸려도 남긴다."""
    docs = str(kitlib.cfg_get(cfg, "paths.docs", "docs")).strip("/")
    ev = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    ev_root = PurePosixPath(ev.replace("{id}", "\0")).parent.as_posix().split("\0")[0].rstrip("/")
    pats = ["orchestration", "AGENTS.md", "CLAUDE.md", "GEMINI.md", ev_root, f"{docs}/05_reports", f"{docs}/07_process",
            str(gcfg(cfg, "report", "GRADE.md") or "GRADE.md"), str(kitlib.cfg_get(cfg, "paths.rtm", "") or ""), str(gcfg(cfg, "table", "") or "")]
    pats += [str(x) for x in kitlib.as_list(gcfg(cfg, "hide", []))]
    pats = [p.strip() for p in pats if p and p.strip()]
    keep = str(gcfg(cfg, "source", "") or "").strip().strip("/")
    files = git(repo, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", commit).splitlines()
    gone, shown = [], []
    for f in files:
        if f == keep:
            continue
        hit = next((p for p in pats if path_hit(p, f)), None)
        if hit:
            gone.append(f)
            if hit.strip("/") not in shown:
                shown.append(hit.strip("/"))
    return gone, sorted(shown)


def prepare(repo, cfg, commit, stamp, dry):
    """기준 커밋에서 가릴 파일을 뺀 트리를 부모 없는 커밋으로 → (브랜치, 커밋, 가린 것 요약). 작업 트리와 실제 인덱스는 건드리지 않는다."""
    full = git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}")
    gone, shown = hidden_paths(repo, cfg, full)
    src = str(gcfg(cfg, "source", "") or "").strip().strip("/")
    if src and git(repo, "cat-file", "-e", f"{full}:{src}", check=False).returncode != 0:
        raise RuntimeError(f"요구 문서 {src}가 {commit}에 없다(kit.yaml grade.source)")
    branch = f"grade/{stamp}"
    if dry:
        return branch, "(dry-run)", shown
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(td) / "index"))
        git(repo, "read-tree", full, env=env)
        if gone:
            rm = subprocess.run(["git", "-C", str(repo), "update-index", "--force-remove", "-z", "--stdin"], input="\0".join(gone) + "\0",
                                capture_output=True, text=True, env=env)
            if rm.returncode != 0:
                raise RuntimeError(f"가릴 파일을 빼지 못했다: {(rm.stderr or rm.stdout).strip()[:300]}")
        tree = git(repo, "write-tree", env=env)
    left = set(git(repo, "-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", tree).splitlines())
    if src and src not in left:
        raise RuntimeError(f"요구 문서 {src}가 가린 사본에 남지 않았다")
    leak = [f for f in gone if f in left]
    if leak:
        raise RuntimeError(f"가려야 할 파일이 사본에 남았다: {', '.join(leak[:5])}")
    msg = f"독립 채점용 사본: {full[:12]}에서 자체 판정·증적·세션 지시문을 뺀 것\n\n기준 커밋: {full}\n가린 것: {', '.join(shown) or '(없음)'} (파일 {len(gone)}개)"
    env2 = dict(os.environ)
    for k, v in (("GIT_AUTHOR_NAME", "orchestration-kit"), ("GIT_AUTHOR_EMAIL", "kit@grade.invalid"),
                 ("GIT_COMMITTER_NAME", "orchestration-kit"), ("GIT_COMMITTER_EMAIL", "kit@grade.invalid")):
        env2.setdefault(k, git(repo, "config", "user.name" if k.endswith("NAME") else "user.email", check=False).stdout.strip() or v)
    blind = git(repo, "commit-tree", tree, "-m", msg, env=env2)
    git(repo, "branch", "-f", branch, blind)
    return branch, blind, shown


def impl_agents(repo, tasks):
    """구독별 구현 투입 수(new·retry·handoff). 채점 독립성 판정에 쓴다."""
    n = {}
    for r in routing.read_dispatch(repo, set(tasks)):
        if r.get("kit_id") and r["mode"] in ("new", "retry", "handoff") and r.get("agent"):
            n[r["agent"]] = n.get(r["agent"], 0) + 1
    return n


def pick_grader(repo, cfg, tasks, live=None):
    """→ (결정 dict|None, 독립 여부, 설명). 구현에 쓰지 않은 구독 중 라우팅이 고른 것.
    그런 구독이 지금 못 쓰는 상태(한도·쿨다운)인지, 아예 없는지를 설명에서 가른다. 독립이 아닌 결정은 호출자가 --allow-used일 때만 쓴다."""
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
    agents = sorted({m.get("agent") for m in routing.resolve_catalog(catalog, routing.discover(repo, catalog))["models"].values() if m.get("agent")},
                    key=lambda a: (used.get(a, 0), a))
    free = [a for a in agents if a not in used]
    lead = (f"구현에 쓰지 않은 구독({', '.join(free)})이 지금은 쓸 수 없다(한도·쿨다운·후보 묶음 밖) — 풀린 뒤 다시 내는 것이 낫다"
            if free else "구현에 쓰지 않은 구독이 없다")
    for a in agents:
        if a in free:
            continue
        dec = ask([x for x in agents if x != a])
        if dec.get("key"):
            return dec, False, f"독립성 약함 — {lead}. 구현 투입 {used.get(a, 0)}회인 {a}: {routing.describe(dec)}"
    return None, False, f"채점에 쓸 구독이 없다 — {lead}. --agent로 직접 고르거나 한도가 풀린 뒤 다시 낸다"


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


def runs_of(st):
    """채점 회차 기록(오래된 것부터). 옛 양식(last 하나)도 읽는다."""
    runs = [r for r in (st.get("runs") or []) if isinstance(r, dict)]
    if not runs and isinstance(st.get("last"), dict):
        runs = [st["last"]]
    return runs


def find_run(st, dispatch="", stamp=""):
    runs = runs_of(st)
    if dispatch or stamp:
        return next((r for r in reversed(runs) if (dispatch and r.get("dispatch") == dispatch) or (stamp and r.get("stamp") == stamp)), None)
    return runs[-1] if runs else None


def cmd_launch(repo, cfg, a):
    _, tasks = kitlib.all_tasks(repo, cfg)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    main_b = str(kitlib.cfg_get(cfg, "project.main_branch", "main") or "main")
    commit = a.commit or main_b
    run_id = str(kitlib.cfg_get(cfg, "orca.work_run", "") or "")
    if not a.prepare_only and not run_id and not a.dry_run:
        # 작업 Run 없이 띄우면 보고가 어느 Run으로 가는지 기록되지 않아 advance가 못 받는다
        print("kit.yaml orca.work_run이 비어 있다 — 채점 워커의 보고를 받을 작업 Run이 있어야 한다", file=sys.stderr)
        return 2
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
    if not independent and not a.allow_used:   # 직접 고른 구독이어도 구현에 썼으면 같은 허락이 필요하다
        print("  구현에 쓴 구독으로 채점하려면 --allow-used (결과에 '독립성 약함'이 남는다)", file=sys.stderr)
        return 1
    spec = spec_text(repo, cfg, full, branch, hide, independent, ids)
    title, name = f"GRADE {stamp}", f"grade-{stamp}"
    cmd = [kitlib.orca_cli(), "orchestration", "worker-start", "--spec-file", "-", "--task-title", title, "--agent", str(dec["agent"])]
    if dec.get("model"):
        cmd += ["--model", str(dec["model"])] + (["--effort", str(dec["effort"])] if dec.get("effort") else [])
    cmd += ["--worktree", "new-child", "--base-branch", branch, "--name", name, "--display-name", title]
    cmd += (["--run", run_id] if run_id else []) + ["--json"]
    if a.dry_run:
        print("  (dry-run) " + " ".join(cmd))
        print("  (dry-run) 명세:\n" + "\n".join("    " + ln for ln in spec.splitlines()[:12]) + "\n    …")
        return 0
    p = subprocess.run(cmd, input=spec, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    m = re.search(r"ctx_[0-9A-Za-z]+", out)
    did = m.group(0) if m else ""
    if not did:
        print(f"채점 워커를 띄우지 못했다. 다시 내기 전에 아래 출력의 failedStage와 남은 자원을 확인한다(가린 사본 {branch}는 남아 있다):\n{out[:1500]}", file=sys.stderr)
        return 1
    rec = {"stamp": stamp, "commit": full, "ref": commit, "branch": branch, "blind": blind, "hidden": hide, "dispatch": did, "name": name,
           "agent": str(dec["agent"]), "model": str(dec.get("model") or ""), "key": dec.get("key") or "", "independent": independent,
           "report": str(gcfg(cfg, "report", "GRADE.md") or "GRADE.md"), "ids": ids, "started": p.returncode == 0}
    with kitlib.locked(repo):
        st = read_state(repo)
        st["runs"] = (runs_of(st) + [rec])[-20:]
        st.pop("last", None), st.pop("history", None)
        store.kv_set(repo, "grade", st, indent=1)
        store.add_dispatch(repo, title=title, otid="", did=did, name=name, ts=dt.datetime.now().strftime("%F %T"),
                           agent=str(dec["agent"]), model=str(dec.get("model") or ""), effort=str(dec.get("effort") or ""),
                           key=dec.get("key") or "", difficulty="", jev="")
        kitlib.log_event(repo, "grade", "", stage="launch", did=did, commit=full, agent=str(dec["agent"]), independent=independent)
    if p.returncode != 0:
        # dispatch는 만들어졌는데 실패로 끝났다: 워커가 떠 있을 수 있다 → 기록은 남기고, 또 띄우지 않는다
        print(f"채점 워커 {did}는 만들어졌지만 worker-start가 실패로 끝났다 — 다시 내지 말고 워커 상태와 failedStage를 확인한다:\n{out[:1500]}", file=sys.stderr)
        return 1
    print(f"채점 투입: {title} {did} — 보고가 오면 python3 orchestration/tools/grade.py compare --dispatch {did}")
    return 0


def norm_id(s):
    return re.sub(r"\s+", " ", str(s).strip().strip("*`")).strip()


def level_of(cell):
    """판정 칸 하나 → 수준. 네 낱말·네 기호 가운데 하나와 정확히 같을 때만(기호 뒤에 같은 뜻의 낱말이 붙은 '● 충족'은 받는다).
    '충족(조건부)'·'충족하지 못함' 같은 꼴은 읽지 않는다 — 모호한 것은 사람이 고친다."""
    c = re.sub(r"\s+", " ", cell.strip().strip("*` ")).strip()
    if c in LEVELS:
        return LEVELS[c]
    if c in SYMBOLS:
        return SYMBOLS[c]
    if c[:1] in SYMBOLS and c[1:].strip() == NAMES[SYMBOLS[c[0]]]:
        return SYMBOLS[c[0]]
    return None


VERDICT_HEAD = re.compile(r"판정|충족\s*여부|자체|기호|결과")


def parse_table(text, want=None, col_hint=None):
    """마크다운 표들에서 요구사항별 판정을 읽는다 → (판정 {번호: 수준}, 문제 [문장]).
    · '## 판정' 절이 있으면 그 절만 본다(보고서의 다른 표가 섞이지 않게).
    · 판정 열은 머리글로 정한다(col_hint 또는 '판정'이 든 칸). 머리글로 못 정하면 그 표에서 판정으로 읽히는 칸이 가장 많은 열.
      근거 칸의 문장을 판정으로 읽지 않는다.
    · 번호는 첫 칸이다. want(판정 대상 번호)가 있으면 그 번호의 줄만 본다. 없으면 판정 칸이 읽히는 줄의 첫 칸.
    · 같은 번호가 다른 판정으로 두 번 나오거나, 대상 번호의 판정 칸을 읽지 못하면 문제로 낸다(조용히 넘기지 않는다)."""
    m = re.search(r"(?m)^##\s*판정\s*$(.*?)(?=^##\s|\Z)", text, re.S)
    if m:
        text = m.group(1)
    want_n = {norm_id(x) for x in want} if want else None
    tables, cur = [], []
    for ln in text.splitlines() + [""]:
        if ln.lstrip().startswith("|"):
            cur.append([c.strip() for c in ln.strip().strip("|").split("|")])
        elif cur:
            tables.append(cur)
            cur = []
    out, bad = {}, []
    for rows in tables:
        head = rows[0]
        body = [r for r in rows[1:] if not all(re.fullmatch(r":?-{2,}:?", c or "--") for c in r)]
        col = None
        if col_hint:
            col = next((i for i, h in enumerate(head) if i and col_hint in h), None)
        if col is None:
            col = next((i for i, h in enumerate(head) if i and re.search(r"판정", h)), None)
        if col is None:
            col = next((i for i, h in enumerate(head) if i and VERDICT_HEAD.search(h)), None)
        if col is None:
            score = {i: sum(1 for r in body if i < len(r) and level_of(r[i]) is not None) for i in range(1, max((len(r) for r in body), default=1))}
            col = max(score, key=score.get) if score and max(score.values()) > 0 else None
        if col is None:
            continue
        for r in body:
            rid = norm_id(r[0]) if r else ""
            if not rid or (want_n is not None and rid not in want_n):
                continue
            cell = r[col] if col < len(r) else ""
            lv = level_of(cell)
            if lv is None:
                if want_n is not None:
                    bad.append(f"{rid}: 판정 칸을 읽지 못했다(\"{cell[:30]}\") — 충족·모의 충족·부분·미충족 또는 ● ◎ ◐ ○ 가운데 하나여야 한다")
                continue
            if rid in out and out[rid] != lv:
                bad.append(f"{rid}: 같은 번호가 다른 판정으로 두 번 나온다({NAMES[out[rid]]} / {NAMES[lv]})")
                continue
            out[rid] = lv
    return out, bad


def find_report(repo, run, given):
    """채점 보고서 본문 → (본문|None, 어디서). 그 회차 워커의 워크트리 브랜치(이름 grade-<시각>)에서, 가린 사본 뒤에 커밋된 것만."""
    if given:
        p = Path(given)
        return (p.read_text(encoding="utf-8"), str(p)) if p.is_file() else (None, f"{given}: 파일이 없다")
    if not run:
        return None, "채점 기록이 없다 — grade.py launch, 또는 --report <파일>"
    name, blind = run.get("report") or "GRADE.md", run.get("blind") or ""
    refs, cur = [], None
    for ln in git(repo, "worktree", "list", "--porcelain").splitlines():
        if ln.startswith("worktree "):
            cur = ln[9:]
        elif ln.startswith("branch ") and cur and Path(cur).name == run.get("name"):
            refs.append(ln[7:].replace("refs/heads/", "", 1))
    if not refs:   # 워크트리가 이미 정리됐다: 그 사본에서 갈라진 브랜치가 하나뿐일 때만 그것을 쓴다
        cand = [r for r in git(repo, "for-each-ref", "--format=%(refname:short)", "--contains", blind, "refs/heads").split() if r != run.get("branch")] if blind else []
        if len(cand) > 1:
            return None, f"가린 사본에서 갈라진 브랜치가 여럿이다({', '.join(cand[:4])}) — --report <파일>로 지정한다"
        refs = cand
    for ref in refs:
        show = git(repo, "show", f"{ref}:{name}", check=False)
        if show.returncode == 0 and show.stdout.strip() and git(repo, "rev-parse", ref) != blind:
            return show.stdout, f"{ref}:{name}"
    return None, f"채점 보고서({name})를 찾지 못했다(회차 {run.get('stamp')}, 워커 {run.get('dispatch')}) — 워커가 커밋했는지 확인하거나 --report <파일>"


def cmd_compare(repo, cfg, a):
    st = read_state(repo)
    run = find_run(st, a.dispatch or "", a.stamp or "")
    if (a.dispatch or a.stamp) and not run:
        print(f"그 회차의 채점 기록이 없다({a.dispatch or a.stamp})", file=sys.stderr)
        return 2
    rep, where = find_report(repo, run, a.report)
    if rep is None:
        print(where, file=sys.stderr)
        return 2
    tpat = a.table or str(gcfg(cfg, "table", "") or "")
    tfiles = sorted(glob.glob(str(Path(repo) / tpat))) if tpat else []
    if not tfiles:
        print(f"자체 충족표를 찾지 못했다({tpat or 'kit.yaml grade.table이 비어 있다'}) — --table <파일>", file=sys.stderr)
        return 2
    ids = [norm_id(x) for x in kitlib.as_list(gcfg(cfg, "ids", []))] or [norm_id(x) for x in ((run or {}).get("ids") or [])]
    ext, ebad = parse_table(rep, ids or None)
    if not ext and not ebad:
        print(f"채점 보고서({where})에서 판정 표를 읽지 못했다('## 판정' 절에 | 번호 | 판정 | … 꼴이어야 한다)", file=sys.stderr)
        return 2
    targets = ids or sorted(ext)          # 판정 대상: 설정한 번호. 없으면 채점 보고서에 나온 번호
    own, obad = parse_table(Path(tfiles[-1]).read_text(encoding="utf-8"), targets, a.own_column or str(gcfg(cfg, "table_column", "") or "") or None)
    cnt = lambda d: " · ".join(f"{NAMES[k]} {sum(1 for t_ in targets if d.get(t_) == k)}" for k in (3, 2, 1, 0))  # noqa: E731
    print(f"채점 보고서: {where}\n자체 충족표: {Path(tfiles[-1]).relative_to(repo)}\n판정 대상 {len(targets)}건"
          + ("" if ids else " (kit.yaml grade.ids가 비어 채점 보고서의 번호를 대상으로 삼았다 — 채점이 빠뜨린 번호는 알 수 없다)"))
    print(f"  채점: {cnt(ext)}\n  자체: {cnt(own)}")
    higher = [k for k in targets if k in own and k in ext and own[k] > ext[k]]
    lower = [k for k in targets if k in own and k in ext and own[k] < ext[k]]
    no_ext = [k for k in targets if k not in ext]
    no_own = [k for k in targets if k not in own]
    for k in higher:
        print(f"  [과대] {k}: 자체 {NAMES[own[k]]} > 채점 {NAMES[ext[k]]}")
    for k in lower:
        print(f"  [낮음] {k}: 자체 {NAMES[own[k]]} < 채점 {NAMES[ext[k]]} (올릴지는 근거를 보고 정한다)")
    if no_ext:
        print(f"  [채점 없음] 채점 보고서에 판정이 없는 대상 {len(no_ext)}건: {', '.join(no_ext[:12])}")
    if no_own:
        print(f"  [자체 없음] 자체 충족표에 판정이 없는 대상 {len(no_own)}건: {', '.join(no_own[:12])}")
    for b in ebad:
        print(f"  [채점 표 문제] {b}")
    for b in obad:
        print(f"  [자체 표 문제] {b}")
    if run and not run.get("independent", True):
        print("  참고: 이 채점은 구현에도 쓴 구독이 했다(독립성 약함)")
    if not a.dry_run:
        kitlib.log_event(repo, "grade", "", stage="compare", higher=len(higher), lower=len(lower), no_ext=len(no_ext), no_own=len(no_own),
                         total=len(targets), did=(run or {}).get("dispatch", ""))
    if higher or no_ext or no_own or ebad or obad:
        parts = [f"과대 {len(higher)}건"] + ([f"채점 없음 {len(no_ext)}건"] if no_ext else []) + ([f"자체 없음 {len(no_own)}건"] if no_own else []) \
            + ([f"표 문제 {len(ebad) + len(obad)}건"] if ebad or obad else [])
        print("결과: 자체 충족표를 그대로 낼 수 없다 — " + " · ".join(parts) + ". 과대 행은 고치거나 채점 판정으로 내린다(스스로 올리지 않는다)")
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
    ap.add_argument("--dispatch", help="compare: 그 채점 워커의 회차(기본: 마지막 회차)"), ap.add_argument("--stamp")
    ap.add_argument("--own-column", dest="own_column", help="compare: 자체 충족표에서 판정으로 읽을 열의 머리글(기본: '판정'이 든 열. kit.yaml grade.table_column)")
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
    runs = runs_of(read_state(repo))
    if not runs:
        print("채점 기록 없음 — grade.py launch")
        return 0
    for r in runs[-5:]:
        print(f"채점 {r['stamp']}: {r['agent']} {r.get('model', '')} · dispatch {r['dispatch']} · 기준 {r['commit'][:12]} · 가린 사본 {r['branch']}"
              + ("" if r.get("independent", True) else " · 독립성 약함") + ("" if r.get("started", True) else " · worker-start 실패로 끝남"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
