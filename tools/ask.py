#!/usr/bin/env python3
"""조사 워커 — 매니저가 코드를 직접 읽지 않고, 질문 하나를 짧은 워커에게 맡겨 한 줄 답을 받는다.

  python3 orchestration/tools/advance.py --investigate <ID> '<질문>' [--files a.py,b.py] [--minutes 10]   # 매니저가 쓰는 길
  python3 orchestration/tools/ask.py <ID> '<질문>' [--files …] [--minutes 10] [--ref <브랜치>] [--agent …] [--dry-run]
  python3 orchestration/tools/ask.py --list [<ID>]          # 낸 질문과 답

매니저가 보완·검토 기준을 손으로 쓰려고 소스·시험 로그·보고서 전문을 읽으면 그 글이 세션이 끝날 때까지 호출마다 다시 읽힌다
(현장: 20분에 144k가 늘었고 95천 자가 직접 읽기였다). 조사는 자기 문맥에서 끝나는 워커가 하고, 매니저에게는 답 한 줄만 온다.

- 워커는 읽기만 한다(고치지 않고 커밋하지 않는다). 그 작업의 브랜치에서 뜬다(없으면 기준 브랜치).
- 답은 worker_done 본문 첫 줄 `answer: …`. advance.py가 받아 작업 카드의 answers에 적고 `[판단] <ID>: 조사 답(qN): …`으로 보인다.
  근거 줄(최대 12줄)은 orchestration/state/advance/<ID>.ask-qN.md에 남는다 — 보완의 기준으로 쓰려면 그 파일을 `launch.sh --retry`에 넘긴다.
- 한 작업에 답을 기다리는 질문은 둘까지(flow.ask.max_open). 시간 상한은 명세에 적힌다(기본 10분, flow.ask.minutes).
"""
import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import routing  # noqa: E402
import store  # noqa: E402

ANS_RX = re.compile(r"^\s*(?:answer|답)\s*:\s*(.+)$", re.I)
MAX_Q, MAX_A, MAX_EV = 600, 300, 12


def state(repo):
    return store.kv_get(repo, "ask", {}) or {}


def runs_of(st):
    return [r for r in (st.get("runs") or []) if isinstance(r, dict)]


def spec_text(cfg, tid, t, n, q, files, minutes, base):
    en = kitlib.agent_lang(cfg) == "en"
    g = [f"G{i}: {x}" for i, x in enumerate(kitlib.as_list(t.get("guarantees")), 1)][:8]
    ws = ", ".join(str(x) for x in kitlib.as_list(t.get("write_scope"))[:8]) or "-"
    where = "\n".join(f"- `{f}`" for f in files) if files else ("(not given — start from the write scope below)" if en else "(주지 않음 — 아래 쓰기 범위에서 시작한다)")
    if en:
        return f"""# Investigation {tid} q{n} — read-only, one-line answer

You are an **investigation worker**. A manager session needs one fact to decide and must not read the code itself.
Answer the question from this worktree (branch `{base}`), report, and stop.

## Question
{q}

## Where to look
{where}

Task {tid}: {str(t.get('title') or '')[:120]} · write scope: {ws}
{chr(10).join('- ' + x for x in g)}

## Rules
- Read-only: do not edit, commit, push or create files. No full test suite; one targeted command (a single test, a grep) is fine.
- Time cap: {minutes} minutes. If you cannot answer in that time, answer `unknown` and say what is missing.
- Do not `ask` back. Answer with what the repository shows; mark a guess as a guess.

## Deliverable — the worker_done body, nothing else
Line 1: `answer: <one line, at most {MAX_A} characters — yes/no/value first, then the reason>`
Then at most {MAX_EV} lines of evidence, each `path:line — what it shows`. No report file, no header block.
"""
    return f"""# 조사 {tid} q{n} — 읽기 전용, 한 줄 답

당신은 **조사 워커**다. 매니저 세션이 결정에 필요한 사실 하나를 묻는다(매니저는 코드를 직접 읽지 않는다).
이 워크트리(브랜치 `{base}`)에서 답을 찾아 보고하고 끝낸다.

## 질문
{q}

## 볼 곳
{where}

작업 {tid}: {str(t.get('title') or '')[:120]} · 쓰기 범위: {ws}
{chr(10).join('- ' + x for x in g)}

## 규칙
- 읽기만 한다: 고치지 않고 커밋·push하지 않고 파일을 만들지 않는다. 전체 시험은 돌리지 않는다(시험 하나·grep 하나는 된다).
- 시간 상한 {minutes}분. 그 안에 답하지 못하면 `unknown`이라 답하고 무엇이 없는지 적는다.
- 되묻지 않는다(`ask` 금지). 저장소가 보여 주는 것으로 답하고 추측은 추측이라고 적는다.

## 낼 것 — worker_done 본문만
첫 줄: `답: <한 줄, {MAX_A}자 안쪽 — 예/아니오/값을 먼저, 이유를 뒤에>`
그 아래 근거 최대 {MAX_EV}줄(`경로:줄 — 무엇을 보여 주는가`). 보고서 파일·머리 칸은 쓰지 않는다.
"""


def pick(repo, cfg, tasks):
    """조사에 쓸 구독: 검토 라우팅으로 고른다(쉬운 일로 본다) → 결정 dict | None, 설명."""
    catalog, pol = routing.load(repo)
    import launch as launch_mod
    # 동시 상한은 Orca가 진행 중이라고 보는 워커로 센다(launch.sh·status.py와 같게). 빼면 tasks.yaml running으로 어림해 현황과 달랐다(현장: 2/4인데 상한 4로 거부)
    live = launch_mod.live_dispatches(str(kitlib.cfg_get(cfg, "orca.work_run", "") or ""), True)
    probe = {"__ASK__": {"id": "__ASK__", "title": "조사(한 줄 답)", "layer": "L2", "kind": "review", "acceptance": "질문 하나에 한 줄로 답한다", "write_scope": []}}
    dec = routing.route(repo, cfg, "__ASK__", dict(tasks, **probe), "review", live_dids=live, catalog=catalog, pol=pol)
    if dec.get("key"):
        return dec, routing.describe(dec)
    return None, routing.describe(dec)


def launch(repo, cfg, tid, q, files=(), minutes=None, ref="", agent="", model="", effort="", dry=False):
    """→ (rc, 줄들)."""
    _, tasks = kitlib.all_tasks(repo, cfg)
    t = tasks.get(tid)
    q = " ".join(str(q or "").split())
    if t is None:
        return 2, [f"알 수 없는 작업 {tid}"]
    if len(q) < 8:
        return 2, ["질문이 비었다 — 예: advance.py --investigate <ID> 'load()가 data/ 밖 경로를 받는가? 받으면 어디서'"]
    if len(q) > MAX_Q:
        return 2, [f"질문이 길다({len(q)}자 > {MAX_Q}). 사실 하나만 묻는다 — 여러 개면 나눠 낸다"]
    run_id = str(kitlib.cfg_get(cfg, "orca.work_run", "") or "")
    if not run_id and not dry:
        return 2, ["kit.yaml orca.work_run이 비어 있다 — 조사 워커의 답을 받을 작업 Run이 있어야 한다"]
    st = state(repo)
    mine = [r for r in runs_of(st) if r.get("tid") == tid]
    max_open = int(kitlib.cfg_get(cfg, "flow.ask.max_open", 2) or 2)
    try:
        minutes = int(minutes or kitlib.cfg_get(cfg, "flow.ask.minutes", 10) or 10)
    except (TypeError, ValueError):
        minutes = 10
    fresh = (dt.datetime.now() - dt.timedelta(minutes=max(30, minutes * 3))).strftime("%F %T")   # 그보다 오래 답이 없으면 죽은 것으로 본다
    waiting = [r for r in mine if not r.get("answer") and str(r.get("ts") or "") > fresh]
    if len(waiting) >= max_open:
        return 1, [f"{tid}: 답을 기다리는 조사가 이미 {len(waiting)}건이다(q{', q'.join(str(r.get('n')) for r in waiting)}) — 답이 온 뒤에 더 낸다(flow.ask.max_open)"]
    n = max([int(r.get("n") or 0) for r in mine] or [0]) + 1
    import launch as launch_mod
    main_b = str(kitlib.cfg_get(cfg, "project.main_branch", "main") or "main")
    base = next((b for b in (ref, str(t.get("branch") or ""), str(t.get("base") or ""), main_b) if b and launch_mod.branch_exists(repo, cfg, b)), "")
    if not base:
        return 1, [f"{tid}: 조사할 브랜치가 없다({t.get('branch') or '?'}·{t.get('base') or '?'}·{main_b}) → --ref <브랜치>"]
    files = [f for f in (str(x).strip() for x in files) if f][:12]
    if agent:
        m = routing.route_entry(repo, agent)
        if m:      # 라우트 이름(models.yaml의 키)을 주면 그 에이전트·모델로 푼다
            dec, why = {"agent": m.get("agent"), "model": model or m.get("model"), "effort": effort, "key": agent}, f"직접 고름: 라우트 {agent} → {m.get('agent')} {model or m.get('model') or ''}"
        else:
            dec, why = {"agent": agent, "model": model, "effort": effort, "key": ""}, f"직접 고름: {agent} {model or ''}"
    else:
        dec, why = pick(repo, cfg, tasks)
        if not dec:
            return 1, [f"{tid}: 조사에 쓸 구독이 없다 — {why}. 자리가 난 뒤 다시 내거나 advance.py --investigate {tid} '<질문>' --agent <에이전트|라우트 이름>로 고른다"]
        dec = dict(dec, model=model or dec.get("model"), effort=effort or dec.get("effort"))
    spec = spec_text(cfg, tid, t, n, q, files, minutes, base)
    title, name = f"ASK {tid} q{n}", re.sub(r"[^a-z0-9._-]", "-", f"ask-{tid}-q{n}".lower())
    wt = "new-top-level"
    cmd = [kitlib.orca_cli(), "orchestration", "worker-start", "--spec-file", "-", "--task-title", title, "--agent", str(dec["agent"])]
    if dec.get("model"):
        cmd += ["--model", str(dec["model"])] + (["--effort", str(dec["effort"])] if dec.get("effort") else [])
    repo_sel = str(kitlib.cfg_get(cfg, "orca.repo", "") or "")
    cmd += ["--worktree", wt] + (["--repo", repo_sel] if repo_sel else []) + ["--base-branch", base, "--name", name, "--display-name", title]
    cmd += (["--run", run_id] if run_id else []) + ["--json"]
    if dry:
        return 0, [f"(dry-run) 조사 투입: {title} · 브랜치 {base} · {why} · 상한 {minutes}분 · 명세 {len(spec)}자", "(dry-run) " + " ".join(cmd)]
    launch_mod.ensure_local_base(repo, cfg, base, False)
    p = subprocess.run(cmd, input=spec, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    m = re.search(r"ctx_[0-9A-Za-z]+", out)
    did = m.group(0) if m else ""
    if not did:
        return 1, [f"조사 워커를 띄우지 못했다(다시 내기 전에 failedStage를 본다): {out[:600]}"]
    rec = {"n": n, "tid": tid, "q": q, "dispatch": did, "ts": dt.datetime.now().strftime("%F %T"), "base": base, "files": files, "minutes": minutes,
           "agent": str(dec["agent"]), "model": str(dec.get("model") or ""), "answer": ""}
    with kitlib.locked(repo):
        st = state(repo)
        st["runs"] = (runs_of(st) + [rec])[-60:]
        store.kv_set(repo, "ask", st, indent=1)
        store.add_dispatch(repo, title=title, otid="", did=did, name=name, ts=rec["ts"], agent=rec["agent"], model=rec["model"],
                           effort=str(dec.get("effort") or ""), key=dec.get("key") or "", difficulty="", jev="")
        kitlib.log_event(repo, "ask", tid, stage="launch", did=did, n=n, q=q[:200], agent=rec["agent"])
    if p.returncode != 0:
        return 1, [f"조사 워커 {did}는 만들어졌지만 worker-start가 실패로 끝났다 — 다시 내지 말고 워커 상태를 본다: {out[:400]}"]
    return 0, [f"조사 투입: {title} {did} ({rec['agent']} {rec['model']}".rstrip() + f") · 브랜치 {base} · 상한 {minutes}분 — "
               f"답은 다음 advance.py --tick 출력에 '[판단] {tid}: 조사 답(q{n})'으로, 카드(digest.py {tid})에 한 줄로 온다. 기다리는 동안 코드를 직접 읽지 않는다"]


def find(repo, did):
    return next((r for r in runs_of(state(repo)) if r.get("dispatch") == did), None)


def dispatches(repo):
    try:
        return {r.get("dispatch") for r in runs_of(state(repo))} - {None, ""}
    except Exception:  # noqa: BLE001
        return set()


def answer(repo, did, body, failed=False):
    """조사 워커의 보고를 받아 적는다 → (rec, 답 한 줄, 근거 파일 경로|'') | None. 형식이 없으면 본문 첫 줄을 답으로 쓴다."""
    lines = [ln.rstrip() for ln in str(body or "").strip().splitlines() if ln.strip()]
    ans, rest = "", lines
    for i, ln in enumerate(lines[:6]):
        m = ANS_RX.match(ln)
        if m:
            ans, rest = m.group(1).strip(), lines[i + 1:]
            break
    if not ans:
        ans, rest = ((lines[0] if lines else "") or ("(no answer — worker failed)" if failed else "(empty report)")), lines[1:]
    ans = " ".join(ans.split())[:MAX_A]
    with kitlib.locked(repo):
        st = state(repo)
        rec = next((r for r in runs_of(st) if r.get("dispatch") == did), None)
        if rec is None:
            return None
        rec.update(answer=ans, answered=dt.datetime.now().strftime("%F %T"), failed=bool(failed))
        rel = ""
        if rest:
            rel = f"orchestration/state/advance/{rec['tid']}.ask-q{rec['n']}.md"
            f = Path(repo) / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(f"# {rec['tid']} q{rec['n']}\n\nQ: {rec['q']}\nA: {ans}\n\n" + "\n".join(rest[:MAX_EV + 4]) + "\n", encoding="utf-8")
            rec["detail"] = rel
        store.kv_set(repo, "ask", st, indent=1)
        kitlib.log_event(repo, "ask", rec["tid"], stage="answer", did=did, n=rec["n"], answer=ans[:200])
    try:
        import report
        c = report.read_card(repo, rec["tid"])
        c["answers"] = (c.get("answers") or [])[-2:] + [{"q": f"q{rec['n']}: {rec['q'][:120]}", "a": ans, "at": rec["answered"][5:16]}]
        report.write_card(repo, rec["tid"], c)
    except Exception:  # noqa: BLE001 — 카드를 못 써도 답은 적혔다
        pass
    return rec, ans, rel


def main(argv=None):
    ap = argparse.ArgumentParser(description="조사 워커: 질문 하나 → 한 줄 답")
    ap.add_argument("id", nargs="?"), ap.add_argument("question", nargs="?")
    ap.add_argument("--files", default="", help="볼 파일(쉼표로)"), ap.add_argument("--minutes", type=int)
    ap.add_argument("--ref", default="", help="조사할 브랜치(기본: 그 작업의 브랜치)")
    ap.add_argument("--agent", default=""), ap.add_argument("--model", default=""), ap.add_argument("--effort", default="")
    ap.add_argument("--list", action="store_true"), ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    if a.list:
        rs = [r for r in runs_of(state(repo)) if not a.id or r.get("tid") == a.id][-12:]
        for r in rs:
            print(f"{r.get('tid')} q{r.get('n')} [{r.get('ts', '')[5:16]}] {str(r.get('q'))[:100]}\n  → {r.get('answer') or '(답을 기다리는 중: ' + str(r.get('dispatch')) + ')'}"
                  + (f"  ({r['detail']})" if r.get("detail") else ""))
        if not rs:
            print("낸 조사가 없다")
        return 0
    if not a.id or not a.question:
        ap.print_usage()
        return 2
    rc, lines = launch(repo, cfg, a.id, a.question, [x for x in a.files.split(",") if x.strip()], a.minutes, a.ref, a.agent, a.model, a.effort, a.dry_run)
    print("\n".join(lines), file=sys.stderr if rc else sys.stdout)
    return rc


if __name__ == "__main__":
    sys.exit(main())
