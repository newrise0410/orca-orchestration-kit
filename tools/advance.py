#!/usr/bin/env python3
"""결정적 전이: worker_done 보고 → 정해진 다음 단계는 도구가 하고, 판단이 필요한 것만 매니저에게 남긴다 (교훈 L-24).

  python3 orchestration/tools/advance.py              # 작업 Run 메일함의 새 worker_done을 처리한다
  python3 orchestration/tools/advance.py --dry-run    # 할 일만 보인다(아무것도 바꾸지 않는다)
  python3 orchestration/tools/advance.py --message <메일 ID>
  python3 orchestration/tools/advance.py --since <epoch 초>   # 이 시각 전의 메일은 지난 일로 본다(drive.py가 시작점을 넘긴다)
  python3 orchestration/tools/advance.py --tick       # 매니저의 한 바퀴: 전이 → 투입 가능한 작업 투입 → 상태 커밋 → 정지 점검을 한 번의 호출로

매니저는 worker_done이 오면 먼저 이것을 돌리고 '[판단]' 줄만 처리한다(전이마다 상태 확인·명령을 손으로 부르지 않는다).
`--tick`은 메일마다 따로 부르던 것(advance → status --stall → launch → git commit)을 하나로 묶는다. 매니저의 비용은
호출 수 × 그때의 문맥이라, 깨어날 때마다 부르는 명령 수가 곧 매니저의 수명이다(현장: 병렬 10개에서 매니저가 15분마다 교체됐다).
투입 수는 kit.yaml flow.tick.max_running(없으면 drive.max_running), 커밋은 flow.tick.commit(기본 true)·경로 지정(tasks·specs·state만).

전이 (kit.yaml flow.*, 없으면 기본값):
  구현 '결과: 통과'           → tasks.yaml review → 검토 투입(launch --review, 2회차부터 --suffix rN)      [flow.auto_review]
  검토 '판정: 통과'           → 실적 pass(M 있으면 minor) 기록 → flow.auto_gate면 병합 관문(gate.py)까지 [자동], 아니면 [판단]
  검토 '판정: 차단 · 계열: X'  → 실적 major + 계열 기록 → 같은 계열이 review.scope_escalate_after회 연속이면
                                tasks.yaml hold + [판단] 범위 결정, 아니면 보고서를 지적으로 보완 투입(launch --retry)  [flow.auto_retry]
  그 밖(부분·실패·형식 없음·L1·게이트·review: false) → [판단]
안전장치: 작업이 기대한 상태가 아니거나(구현 통과인데 running이 아님 등), 그 보고 뒤에 같은 작업의 투입이 또 있거나,
flow.max_age_hours(기본 24)보다 오래된 메일은 건너뛴다(처음 돌릴 때 예전 메일로 다시 투입하지 않게). 지난 실행 뒤에 온 메일은 오래됐어도 처리한다.
보고 형식: 구현은 본문 첫 줄 `결과: 통과|부분|실패`, 검토는 `판정: 통과|차단 · H <n> · M <n> · 계열: <이름>[, <이름>]`
(명세 '종료' 절). payload의 kit.{result, verdict, categories}가 있으면 그것을 먼저 본다.
처리한 메일 ID는 state/advance.json, 전이는 state/events.jsonl에 남는다.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import routing  # noqa: E402
import store  # noqa: E402
import task_status  # noqa: E402

T = Path(__file__).resolve().parent
RES_RX = re.compile(r"결과\s*[:：]\s*(통과|부분|실패)")
VER_RX = re.compile(r"판정\s*[:：]\s*(통과|차단)")
# 계열 이름 안의 가운뎃점은 이름의 일부다('버전·시각 형식 검사'). 칸 구분은 앞뒤에 빈칸이 있는 ' · '뿐이다(전에는 '버전'으로 잘렸다)
CAT_RX = re.compile(r"계열\s*[:：]\s*((?:(?!\s+·\s)[^\n;|])+)")
H_RX = re.compile(r"(?<![A-Za-z])H\s*[:：]?\s*(\d+)")
M_RX = re.compile(r"(?<![A-Za-z])M\s*[:：]?\s*(\d+)")


def orca(args, timeout=60):
    cli = kitlib.orca_cli()
    try:
        p = subprocess.run([cli, *args, "--json"], capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        try:
            return json.loads(out or "{}")
        except json.JSONDecodeError:
            return json.loads(out.splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError) as e:
        return {"ok": False, "error": {"message": str(e)[:200]}}


def parse(m):
    """worker_done 메일 → {result, verdict, categories[], h, m, outcome, report}."""
    pl = kitlib.msg_payload(m)
    kit = pl.get("kit") if isinstance(pl.get("kit"), dict) else {}
    body = str(m.get("body") or "")
    head = "\n".join(body.splitlines()[:6])   # 형식 줄은 첫머리에 둔다(본문 속 인용에 걸리지 않게)
    res = kit.get("result") or (RES_RX.search(head).group(1) if RES_RX.search(head) else None)
    ver = kit.get("verdict") or (VER_RX.search(head).group(1) if VER_RX.search(head) else None)
    cats = kit.get("categories") or kit.get("category") or (CAT_RX.search(head).group(1) if CAT_RX.search(head) else "")
    if isinstance(cats, str):
        cats = [c.strip() for c in re.split(r"[,/]", cats) if c.strip() and c.strip() not in ("-", "없음")]
    num = lambda rx: int(rx.search(head).group(1)) if rx.search(head) else None  # noqa: E731
    return {"result": res, "verdict": ver, "categories": cats, "h": num(H_RX), "m": num(M_RX),
            "outcome": pl.get("outcome") or kit.get("outcome"), "report": pl.get("reportPath") or pl.get("report_path") or kit.get("report")}


def state_path(repo):
    return routing.state_dir(repo) / "advance.json"


def read_state(repo):
    st = store.kv_get(repo, "advance", {})
    return dict(st) if isinstance(st, dict) else {}


def next_suffix(rows, tid, mode, repo, kind, dead=()):
    """같은 작업의 그 모드 투입 수 + 1 → rN (명세 파일이 이미 있으면 그다음).
    dead: 일을 하지 못하고 끝난 투입(stopped·cancelled·abandoned) — 회차로 세지 않는다(세웠다 다시 낸 투입 때문에 2회차가 '3회차'로 나온 사례)."""
    n = sum(1 for r in rows if r["kit_id"] == tid and r["mode"] == mode and r["did"] not in dead)
    k = n + 1
    while (repo / "orchestration/specs" / (f"{tid}.review-r{k}.md" if kind == "review" else f"{tid}.retry-r{k}.md")).exists():
        k += 1
    return f"r{k}"


def report_text(repo, cfg, rid, rep_path, workspace):
    """검토 보고서 내용: 검토 워커의 워크트리 → 보고서 브랜치(git show) 순. 없으면 None."""
    ev = rep_path or str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", rid)
    for base in [workspace] if workspace else []:
        f = Path(base) / ev
        if f.is_file():
            return f.read_text(encoding="utf-8", errors="replace")
    rem = kitlib.git_remote(cfg)
    for ref in [f"req/{rid}"] + ([f"{rem}/req/{rid}"] if rem else []):
        p = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{ev}"], capture_output=True, text=True)
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout
    return None


TRIM_DROP = re.compile(r"(?:\d+[.)]\s*)?(?:검토 범위(?:와 방법)?|검토 방법|핵심 약속 점검표?|실행한 시험|실행 환경|대상과 브랜치|개정이력)(?:\s*\(.*\))?")
TRIM_ROWS = re.compile(r"명세 대조|보장 항목 대조|완료 판정 대조")
TRIM_PASS = {"충족", "통과", "해당 없음", "해소", "✓", "✔", "o", "ok", "pass", "passed", "met"}


def _sections(text):
    """'## ' 머리글로 나눈다. 코드 펜스(``` · ~~~) 안의 '## ' 줄은 머리글이 아니다."""
    parts, cur, fence = [], [], None
    for ln in text.split("\n"):
        s = ln.lstrip()
        m = re.match(r"(`{3,}|~{3,})", s)
        if m:
            if fence is None:
                fence = m.group(1)[0]
            elif m.group(1)[0] == fence:
                fence = None
        if fence is None and ln.startswith("## ") and not m:
            parts.append("\n".join(cur))
            cur = []
        cur.append(ln)
    parts.append("\n".join(cur))
    return parts


def _drop_passed_rows(sec):
    """대조 절의 표에서 판정이 명시적으로 '충족'인 줄만 뺀다 → (본문, 뺀 줄 수, 남은 내용이 있나).
    표가 아닌 줄(설명·목록)과 판정을 읽지 못한 줄은 남긴다. 표마다 머리글·구분선은 그대로 둔다."""
    out, cut, i, lines = [], 0, 0, sec.split("\n")
    body_left = False
    while i < len(lines):
        if lines[i].lstrip().startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", lines[i + 1]) and "-" in lines[i + 1]:
            head, sep = lines[i], lines[i + 1]
            j = i + 2
            rows = []
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                cells = [c.strip().strip("*` ").lower() for c in lines[j].strip().strip("|").split("|")]
                if any(c in TRIM_PASS for c in cells[1:]) and not any(re.search(r"미충족|부분|불일치|미해소|확인 불가", c) for c in cells[1:]):
                    cut += 1
                else:
                    rows.append(lines[j])
                j += 1
            if rows:
                out += [head, sep] + rows
                body_left = True
            i = j
            continue
        if i and lines[i].strip() and not lines[i].startswith("## "):
            body_left = True
        out.append(lines[i])
        i += 1
    return "\n".join(out), cut, body_left


def trim_report(text, where=""):
    """검토 보고서에서 보완 워커가 고칠 때 필요한 것만 남긴다: 판정·지적·재현·해소 판정은 그대로,
    검토 범위·점검표·실행한 시험 목록 절(머리글이 그 이름 그대로인 것만)은 빼고, 대조 표는 판정이 명시적으로 충족인 줄만 뺀다.
    모르는 절·읽지 못한 줄은 남긴다(빼는 쪽이 아니라 남기는 쪽으로 틀린다).
    보완 지시에 보고서 전문을 붙이면 작업마다 수 KB씩, 보완 횟수만큼 되풀이해 문맥에 들어간다(모의 실행: 보완 지시 중앙값 23.6KB)."""
    parts = _sections(text)
    kept, dropped = [], []
    for n, sec in enumerate(parts):
        if n == 0 and not sec.startswith("## "):
            kept.append(sec)
            continue
        title = sec.split("\n", 1)[0][3:].strip()
        if TRIM_DROP.fullmatch(title):
            dropped.append(title)
            continue
        if TRIM_ROWS.search(title):
            body, cut, left = _drop_passed_rows(sec)
            if cut and not left:
                dropped.append(f"{title}(모두 충족)")
                continue
            if cut:
                dropped.append(f"{title}(충족 {cut}줄)")
                sec = body
        kept.append(sec)
    if not dropped:
        return text
    out = "\n".join(kept).rstrip() + "\n"
    return out + f"\n> 보고서에서 뺀 것: {', '.join(dropped)}." + (f" 전문: `{where}`" if where else "") + "\n"


def run_tool(args, dry):
    if dry:
        return 0, "(dry-run) " + " ".join(args)
    p = subprocess.run(args, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def launch_why(repo, tid, out):
    """투입 실패 출력에서 원인 한 줄을 고르고(failedStage·오류 메시지가 있는 줄, 없으면 마지막 줄), 전체 출력은 파일로 남긴다.
    마지막 줄만 옮기면 'Orca Task를 취소로 닫았다'만 남아 원인(Orca가 거절한 이유)이 사라진다."""
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    if not lines:
        return "?"
    # Orca가 낸 JSON 오류 줄을 먼저 본다. launch가 붙이는 안내 줄('…failedStage를 확인하라')은 원인이 아니다
    key = next((ln for ln in lines if re.search(r"\"failedStage\"|does not support|invalid_argument|\"message\"|\"error\"", ln)), None)
    why = (key or lines[-1])[:300]
    try:
        d = routing.state_dir(repo) / "advance"
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"launch-fail-{re.sub(r'[^A-Za-z0-9._-]+', '-', str(tid))}.log"
        f.write_text(out, encoding="utf-8")
        why += f" (전체 출력: {f.relative_to(repo)})"
    except (OSError, ValueError):
        pass
    return why


def pretest_tried(modes):
    """이 작업의 투입 종류 목록(오래된 것부터, 지금 보고한 투입까지)에서 사전 시험 때문에 낸 보완 수: 마지막 검토 뒤(없으면 처음부터)의 보완.
    검토 바로 뒤의 보완 하나는 그 검토의 지적 때문에 낸 것이라 세지 않는다."""
    last_rv = max((i for i, m in enumerate(modes) if m == "review"), default=-1)
    return max(0, sum(1 for m in modes[last_rv + 1:] if m == "retry") - (1 if last_rv >= 0 else 0))


TICK_PATHS = ("orchestration/tasks.yaml", "orchestration/tasks.archive.yaml", "orchestration/specs", "orchestration/state")
TICK_SKIP = ("orchestration/state/drive.json", "orchestration/state/drive", "orchestration/state/handoff")


def tick_launch(repo, cfg, dry):
    """투입 가능한 작업(선행 충족·hold 없음, 게이트·L1 제외)을 상한까지 낸다 → 출력 줄들."""
    cap = kitlib.cfg_get(cfg, "flow.tick.max_running", None)
    cap = int(cap if cap not in (None, "") else (kitlib.cfg_get(cfg, "drive.max_running", 4) or 4))
    _, tasks = kitlib.all_tasks(repo, cfg)
    live = [t for t in tasks.values() if not kitlib.is_gate(t, cfg) and str(t.get("layer")) != "L1"]
    busy = sum(1 for t in live if str(t.get("status", "")).lower() in ("running", "review") and not t.get("hold"))
    # 모듈 통합(L1)은 gate 방식(기본)일 때만 스스로 낸다: 모듈의 req가 모두 merged가 된 뒤의 모듈 게이트다
    cands = live + ([] if kitlib.l1_standing(cfg) else [t for t in tasks.values() if str(t.get("layer")) == "L1" and not kitlib.is_gate(t, cfg)])
    ready = [str(t["id"]) for t in cands if kitlib.is_ready(t, tasks, cfg)]
    batch = ready[:max(0, cap - busy)]
    out = []
    if ready and not batch:
        out.append(f"[참고] 투입 가능 {len(ready)}건({', '.join(ready[:6])}{' …' if len(ready) > 6 else ''})은 동시 상한 {cap}(진행 {busy})에 걸려 기다린다 — flow.tick.max_running")
    if not batch:
        return out
    if dry:
        return out + [f"[자동] {tid}: 투입(dry-run)" for tid in batch]
    rc, o = run_tool([str(T / "launch.sh"), *batch], False)
    after = kitlib.all_tasks(repo, cfg)[1]
    for tid in batch:
        if str((after.get(tid) or {}).get("status", "")).lower() == "running":
            out.append(f"[자동] {tid}: 투입")
            kitlib.log_event(repo, "advance:launch", tid)
        else:
            sec = re.search(rf"(?ms)^\[{re.escape(tid)}\]\n(.*?)(?=^\[[^\]\n]+\]\n|\Z)", o or "")
            why = " ".join((sec.group(1) if sec else (o or "?")).split())[:300]
            out.append(f"[판단] {tid}: 투입 실패(launch.sh rc {rc}) → 원인을 보고 다시 투입하거나 hold: {why}")
    if len(ready) > len(batch):
        out.append(f"[참고] 남은 투입 가능 {len(ready) - len(batch)}건은 동시 상한 {cap}에 걸려 다음 바퀴에 낸다")
    return out


def tick_commit(repo, heads, dry):
    """상태 변경(tasks·specs·state)을 경로를 지정해 [L0]로 커밋한다. 도구·템플릿·세션 문서는 담지 않는다(키트 적용 중인 변경과 섞이지 않게)."""
    def g(*args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    paths = [x for x in TICK_PATHS if (repo / x).exists()]
    if not paths or g("status", "--porcelain", "--", *paths).stdout.strip() == "":
        return []
    if dry:
        return ["[자동] 상태 커밋(dry-run)"]
    g("add", "--", *paths)
    g("reset", "-q", "--", *TICK_SKIP)
    if g("diff", "--cached", "--quiet", "--", *paths).returncode == 0:
        return []
    head = "; ".join(heads[:3]) or "상태 갱신"
    trailer = os.environ.get("KIT_TRAILER", "").strip()
    p = g("commit", "-q", "-m", f"[L0] advance: {head}"[:200] + (f"\n\n{trailer}" if trailer else ""), "--", *paths, *[f":(exclude){x}" for x in TICK_SKIP])
    if p.returncode != 0:
        return [f"[판단] 상태 커밋 실패 → 직접 본다: {' '.join((p.stderr or p.stdout).split())[:200]}"]
    return ["[자동] 상태 커밋 " + g("rev-parse", "--short", "HEAD").stdout.strip()]


def tick_stall(repo, cfg):
    """정지 점검 줄('정상'이면 빈 목록)."""
    import status
    ns = argparse.Namespace(no_orca=False, no_read=False, limit=10, stale_min=60, warnings=False)
    s_ = status.collect(repo, cfg, ns)
    return [ln for ln in status.stall_lines(s_, 60) if ln != "정상"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="worker_done → 정해진 다음 단계(판단이 필요한 것만 남긴다)")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--tick", action="store_true", help="매니저의 한 바퀴: 전이 뒤에 투입 가능한 작업 투입·상태 커밋·정지 점검까지 한 번에")
    ap.add_argument("--message", help="이 메일 하나만")
    ap.add_argument("--since", type=float, default=0, help="이 시각(epoch 초) 전에 온 메일은 건너뛴다(처리했다고 적지 않는다)")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    kitlib.set_dry(a.dry_run)
    repo = kitlib.repo_root(a.repo)
    os.chdir(repo)
    cfg = kitlib.load_config(repo, a.config)
    wr = kitlib.cfg_get(cfg, "orca.work_run", "")
    if not wr:
        print("kit.yaml orca.work_run이 비어 있다", file=sys.stderr)
        return 1
    flow = lambda k, d: kitlib.cfg_get(cfg, f"flow.{k}", d)  # noqa: E731
    max_age = float(flow("max_age_hours", 24) or 24) * 3600
    lim = str(int(flow("inbox_limit", 500) or 500))
    lock_ctx = kitlib.locked(repo, "advance", dry=a.dry_run)
    lock_ctx.__enter__()
    heads = []
    try:
        rc = _run_advance(repo, cfg, wr, flow, max_age, lim, a, heads)
        if rc != 0 or not a.tick:
            return rc
        extra = []
        if flow("tick.launch", True):
            extra += tick_launch(repo, cfg, a.dry_run)
        heads += [ln.split("] ", 1)[1][:70] for ln in extra if ln.startswith("[자동]")]
        if flow("tick.commit", True):
            extra += tick_commit(repo, heads, a.dry_run)
    finally:
        lock_ctx.__exit__(None, None, None)
    for ln in extra:
        print(ln)
    try:
        stall = tick_stall(repo, cfg)
    except Exception as e:  # noqa: BLE001 — 점검이 깨져도 전이 결과는 이미 나왔다
        stall = [f"정지 점검을 돌리지 못했다({str(e)[:120]}) → python3 orchestration/tools/status.py --stall"]
    print("정지 점검: " + ("정상" if not stall else f"{len(stall)}줄"))
    for ln in stall:
        print(f"- {ln}")
    return 0


def _run_advance(repo, cfg, wr, flow, max_age, lim, a, heads=None):
    mb = orca(["orchestration", "inbox", "--terminal", f"run:{wr}", "--limit", lim, "--full"])
    if not mb.get("ok"):
        print(f"메일함 조회 실패: {(mb.get('error') or {}).get('message')}", file=sys.stderr)
        return 1
    st = read_state(repo)
    done = set(st.get("processed") or [])
    try:
        last_run = float(st.get("last_run") or 0)
    except (TypeError, ValueError):
        last_run = 0.0
    aged = []
    _, tasks = kitlib.all_tasks(repo, cfg)
    rows = routing.read_dispatch(repo, set(tasks))
    by_did = {r["did"]: r for r in rows}
    try:   # 독립 채점 워커(grade.py)의 보고는 키트 작업이 아니다
        import grade as grade_mod
        grade_dids = {r.get("dispatch") for r in grade_mod.runs_of(store.kv_get(repo, "grade", {}) or {})} - {None, ""}
    except Exception:  # noqa: BLE001 — 채점 기록을 못 읽어도 다른 보고는 처리한다
        grade_dids = set()
    try:   # drive.py가 띄운 판단 세션의 보고는 drive가 받는다
        judges = set((store.kv_get(repo, "drive", {}) or {}).get("judges") or [])
    except (OSError, ValueError, AttributeError):
        judges = set()
    ws, dead = {}, set()
    try:
        import status
        for w in status.all_workers(wr)[0]:
            ws[w.get("dispatchId")] = kitlib.workspace_path(w.get("workspace"))
            if str(w.get("state")) in ("stopped", "cancelled", "abandoned"):
                dead.add(w.get("dispatchId"))
    except Exception:  # noqa: BLE001
        pass
    msgs = [m for m in (mb.get("result") or {}).get("messages") or [] if m.get("type") == "worker_done"]
    if a.message:
        msgs = [m for m in msgs if m.get("id") == a.message]
        if not msgs:
            print(f"최근 메일 {lim}개에 worker_done {a.message}가 없다. ID와 flow.inbox_limit를 확인한다", file=sys.stderr)
            return 1
    out, now = [], time.time()
    tpath = kitlib.tasks_path(repo, cfg)

    def note(tag, tid, text, **ev):
        out.append(f"[{tag}] {tid}: {text}")
        if not a.dry_run and tag != "건너뜀":
            kitlib.log_event(repo, "advance:" + tag, tid, text=text, **ev)

    pending_gates = []

    def run_gate(tid, lead, **ev):
        rc, o = run_tool([sys.executable, str(T / "gate.py"), tid], a.dry_run)
        last = o.splitlines()[-1] if o else "?"
        first = next((ln for ln in o.splitlines() if ln.startswith("관문 ")), last)
        if rc == 0:
            note("자동", tid, f"{lead} → 병합 관문 통과 · status merged: {last.split(': ', 1)[-1]}" if not a.dry_run else f"{lead} → 병합 관문(gate.py)", **ev)
        else:
            note("판단", tid, f"{lead} → 병합 관문에서 멈춤(통합 브랜치는 그대로, rc {rc}) → 원인을 보고 보완·재실행(tools/gate.py {tid}): {first}", **ev)

    def gate(tid, lead, **ev):
        """flow.auto_gate면 병합 관문(gate.py) 대상에 넣는다(여러 개면 루프 끝에 비겹침 순으로 실행).
        관문 대상이 아닌 작업(L0 공통 등: gate.py가 받지 않는다)은 관문으로 보내지 않고 닫는 길을 안내한다."""
        gt = tasks.get(tid) or {}
        if not kitlib.is_gate_target(gt, cfg):
            note("판단", tid, f"{lead} → 병합 관문 대상이 아니다(branch {gt.get('branch') or '?'} → base {gt.get('base') or '?'}): "
                 f"이 작업은 그 브랜치에 바로 커밋한다 — 커밋이 {gt.get('base') or '기준 브랜치'}에 들어가 있는지 확인한 뒤 status merged로 닫는다(요청 파일: {{\"status\": {{\"task\": \"{tid}\", \"value\": \"merged\"}}}})", **ev)
            return True
        if not flow("auto_gate", False):
            return False
        pending_gates.append((tid, lead, ev))
        return True

    def held_reason(tid):
        """지금 tasks.yaml에 적힌 보류 사유(없으면 빈 문자열). 이 실행을 시작한 뒤에 걸린 보류도 본다."""
        try:
            cur = kitlib.all_tasks(repo, cfg)[1].get(tid) or {}
        except Exception:  # noqa: BLE001
            cur = tasks.get(tid) or {}
        return str(cur.get("hold") or "").strip()

    def pretest_blocks(tid, r, mid, did):
        """검토 전에 시험부터(flow.test_before_review): 통합 브랜치에 합친 상태로 build·test를 돌려, 떨어지면 검토 세션을 쓰지 않고
        실패 출력을 지적으로 보완을 낸다. 반환 True = 검토를 내지 않는다. 돌릴 수 없으면(명령 없음·관문 대상 아님·중단) False로 검토로 간다."""
        t_ = tasks.get(tid) or {}
        cmds = [str(kitlib.cfg_get(cfg, f"project.{k}", "") or "").strip() for k in ("build_cmd", "test_cmd")]
        if not flow("test_before_review", True) or not any(cmds) or not kitlib.is_gate_target(t_, cfg):
            return False
        if a.dry_run:
            note("자동", tid, "구현 통과 → 검토 전에 사전 시험(gate.py --check)", message=mid, did=did)
            return False
        rc, o = run_tool([sys.executable, str(T / "gate.py"), "--check", tid], False)
        if rc == 0:
            return False
        first = next((ln for ln in o.splitlines() if ln.startswith("사전 시험 ")), o.splitlines()[-1] if o else "?")
        if rc == 5:
            # 통합 브랜치 단독으로도 같은 단계가 떨어진다: 구현 탓이 아니다 → 실적에 적지 않고 보완도 내지 않는다. 깨진 기준 위에서는 검토도 내지 않는다
            note("판단", tid, f"통합 브랜치({t_.get('base')})가 원래 깨져 있다(구현 실패로 적지 않음) → 통합 브랜치를 먼저 고친 뒤 "
                 f"tools/advance.py --message {mid}로 다시 처리한다. 그동안 검토는 내지 않는다: {first}", message=mid, did=did)
            return True
        if rc not in (1, 3):   # 시험을 돌리지 못했다(브랜치 없음·hold 등) → 막지 않고 검토로
            note("참고", tid, f"사전 시험을 돌리지 못해 건너뛴다(rc {rc}): {first}")
            return False
        kind = "통합 브랜치와 충돌" if rc == 3 else "사전 시험 실패"
        crc = re.search(r"실패\(rc (\d+)", first)
        if rc == 1 and crc and crc.group(1) in ("126", "127"):
            # 시험 명령 자체를 실행하지 못했다(명령 없음·실행 권한): 구현 탓이 아니라 환경 문제 → 실적에 실패로 적지 않고 보완도 내지 않는다.
            # 검토는 막지 않는다: 빌드 스크립트가 아직 없는 초기 단계(문서·기반 작업)에서 여기에 걸려 검토가 멈춘 일이 있었다.
            note("참고", tid, f"사전 시험 명령을 실행하지 못했다(환경 문제, 구현 실패로 적지 않음) → 사전 시험 없이 검토로 간다. "
                 f"kit.yaml project.build_cmd·test_cmd와 실행 환경을 확인한다: {first}", message=mid, did=did)
            return False
        if rc == 1 and crc and crc.group(1) == "124":
            # 시간 제한: 구현이 멈춘 것인지(무한 대기) 기계가 느린 것인지 여기서는 모른다 → 실적에 적지 않고 보완도 내지 않고 판단으로 올린다
            note("판단", tid, f"사전 시험이 시간 제한에 걸렸다(구현 실패로 적지 않음) → 로그를 보고 구현이 멈춘 것이면 보완, 느린 것이면 시간 제한을 늘린다. "
                 f"그동안 검토는 내지 않는다: {first}", message=mid, did=did)
            return True
        if rc == 1:   # 충돌(rc 3)은 다른 작업이 먼저 합쳐져 생긴 것이라 모델 실적에 실패로 적지 않는다
            run_tool([sys.executable, str(T / "models.py"), "feedback", tid, "fail", "--dispatch", did, "--note", f"advance: {r['title']} 실패/거절(사전 시험)"], False)
        ri = next(i for i, x in enumerate(rows) if x is r)
        since = [x for x in rows[:ri + 1] if x["kit_id"] == tid]
        tried = pretest_tried([x["mode"] for x in since])
        cap = int(flow("pretest_max_retries", 2) or 0)
        if not flow("auto_retry", True) or tried >= cap:
            note("판단", tid, f"구현 통과 보고인데 {kind}(보완 {tried}회 뒤에도) → 원인을 보고 보완·범위 조정·hold: {first}", message=mid, did=did)
            return True
        held = held_reason(tid)
        if held:
            note("판단", tid, f"구현 통과 보고인데 {kind} → 보류 중(hold: {held})이라 보완을 내지 않았다. 보류를 풀 때 원인을 보고 보완한다: {first}", message=mid, did=did)
            return True
        sfx = next_suffix(rows, tid, "retry", repo, "retry", dead)
        nf = routing.state_dir(repo) / "advance" / f"{tid}.pretest-{sfx}.md"
        nf.parent.mkdir(parents=True, exist_ok=True)
        body = "\n".join(o.splitlines()[-80:])
        nf.write_text(f"# 사전 시험 결과: {kind}\n\n'결과: 통과'로 보고했지만, 이 브랜치를 통합 브랜치({t_.get('base')})에 합친 상태에서 매니저 도구가 돌린 "
                      f"build·전체 시험이 통과하지 못했다. 검토는 아직 하지 않았다. 아래 출력의 원인을 고치고"
                      + (" (통합 브랜치를 작업 브랜치에 병합해 충돌을 풀고)" if rc == 3 else "") + " 같은 명령으로 다시 확인한 뒤 보고한다.\n\n"
                      f"- build: `{cmds[0] or '(없음)'}`\n- test: `{cmds[1] or '(없음)'}`\n\n```\n{body}\n```\n", encoding="utf-8")
        rc2, o2 = run_tool([str(T / "launch.sh"), "--retry", str(nf.relative_to(repo)), "--suffix", sfx, tid], False)
        if rc2 == 0:
            if str(t_.get("status", "")).lower() != "running":   # 보완이 도는 동안은 running
                with kitlib.locked(repo):
                    store.set_status(repo, cfg, tid, "running")
            note("자동", tid, f"구현 통과 보고 → {kind} → 검토 없이 보완 투입 --suffix {sfx}: {first}", message=mid, did=did, suffix=sfx, pretest="fail")
        else:
            note("판단", tid, f"{kind}인데 보완 투입도 실패 → failedStage 확인 뒤 tools/launch.sh --retry {nf.relative_to(repo)} --suffix {sfx} {tid}: "
                 f"{launch_why(repo, tid, o2)}", message=mid, did=did)
        return True

    # 보낸 순서대로: --full 목록에는 createdAt이 없어(created_at·sequence) 전에는 메일 ID 순(무작위)으로 처리됐다
    for m in sorted(msgs, key=lambda x: (kitlib.msg_epoch(x), x.get("sequence") or 0, str(x.get("id")))):
        mid = m.get("id")
        if mid in done and not a.message:
            continue
        pl = kitlib.msg_payload(m)
        did = pl.get("dispatchId")
        r = by_did.get(did)
        ts = kitlib.msg_epoch(m)   # created_at(ISO)·createdAt(숫자). 못 읽으면 0 → 나이 검사만 건너뛴다
        mark = lambda: done.add(mid)  # noqa: E731
        # 오래된 메일은 건너뛴다(처음 돌릴 때 예전 메일로 다시 투입하지 않게). 단, 지난 실행 뒤에 온 메일은 오래됐어도 처리한다:
        # 잠정 중단·사용자 결정 대기로 하루 넘게 advance를 돌리지 않은 사이의 보고를 조용히 버리면 그 작업이 끝내 진행되지 않는다
        if not a.message and ts and now - ts > max_age and not (last_run and ts > last_run - 300):
            mark()
            aged.append(mid)
            continue
        if not a.message and ts and ts < (a.since or 0):   # 시작점 전(drive 첫 실행): 처리했다고 적지 않는다 — drive --replay로 되살린다
            continue
        if did in judges:
            mark()
            continue
        if did and did in grade_dids:
            note("판단", did, f"독립 채점 보고 → python3 orchestration/tools/grade.py compare --dispatch {did} (자체 충족표와 대조. 과대 행은 고치거나 내린다: "
                 "procedures/grade.md)", message=mid)
            mark()
            continue
        if not r or not r["kit_id"]:
            note("판단", did or mid, "dispatch.tsv에 없는 투입의 보고 → 직접 본다", message=mid)
            mark()
            continue
        tid, mode = r["kit_id"], r["mode"]
        t = tasks.get(tid) or {}
        ri = next(i for i, x in enumerate(rows) if x is r)   # 순서는 dispatch.tsv 줄 순서(시각은 초 단위라 같은 초의 투입을 못 가른다)
        later = [x for x in rows[ri + 1:] if x["kit_id"] == tid]
        if later:
            note("건너뜀", tid, f"이 보고({did}) 뒤에 같은 작업 투입이 또 있다({later[-1]['did']})")
            mark()
            continue
        p = parse(m)
        stat = str(t.get("status", "")).lower()
        if mode == "review":
            if stat != "review":
                note("건너뜀", tid, f"검토 보고인데 작업 status가 {stat or '?'}(review 아님)")
                mark()
                continue
            if p["verdict"] == "통과":
                verdict = "minor" if (p["m"] or 0) > 0 else "pass"
                rc, o = run_tool([sys.executable, str(T / "models.py"), "feedback", tid, verdict, "--dispatch", did, "--note", f"advance: 검토 {r['title']} 통과"], a.dry_run)
                if not gate(tid, f"검토 통과(실적 {verdict})", message=mid, did=did, verdict=verdict):
                    note("판단", tid, f"검토 통과(실적 {verdict}) → 병합 관문(tools/gate.py {tid} — build → 전체 시험 → 반영을 한 번에. flow.auto_gate를 켜면 자동)",
                         message=mid, did=did, verdict=verdict)
            elif p["verdict"] == "차단":
                cats = p["categories"]
                verdict = "major"
                args = [sys.executable, str(T / "models.py"), "feedback", tid, verdict, "--dispatch", did, "--note", f"advance: 검토 {r['title']} 차단 H {p['h'] if p['h'] is not None else '?'}"]
                if cats:
                    args += ["--category", ",".join(cats)]
                rc, o = run_tool(args, a.dry_run)
                import status
                # dry-run은 판정을 적지 않는다 → 이 판정을 적었다고 치고 본다(전에는 dry-run이 '같은 계열 2회'를 보지 못해 보완 투입으로 보였다)
                pend = [{"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "kit_id": tid, "score": 0.3, "note": "", "category": ",".join(cats), "did": did}] \
                    if a.dry_run else []
                flag = next((f for f in status.scope_flags(repo, cfg, kitlib.all_tasks(repo, cfg)[1], extra=pend) if f[0] == tid), None)
                if flag and flag[1] == "범위 결정 필요":
                    reason = f"범위 결정 필요: 계열 {flag[3]} {flag[2]}회 연속(advance)"
                    if not a.dry_run:
                        with kitlib.locked(repo):
                            store.update_task(repo, cfg, tid, {"hold": reason})
                    note("판단", tid, f"{reason} → hold로 묶었다. 보완을 또 내지 말고 범위 선택지(축소·기본 차단·범위 밖)를 마스터에 올린다(procedures/review.md 3)",
                         message=mid, did=did, category=flag[3])
                elif held_reason(tid):
                    note("판단", tid, f"검토 차단(계열 {', '.join(cats) or '?'}) → 보류 중(hold: {held_reason(tid)})이라 보완을 내지 않았다. "
                         f"결정이 나면 보류를 풀고 launch --retry로 낸다", message=mid, did=did)
                elif not cats:
                    note("판단", tid, "검토 차단인데 '계열:'이 없다 → 계열을 정해 models.py feedback --category로 고치고 보완을 낸다", message=mid, did=did)
                elif not flow("auto_retry", True):
                    note("판단", tid, f"검토 차단(계열 {', '.join(cats)}) → 보완 투입(flow.auto_retry 꺼짐)", message=mid, did=did)
                else:
                    rid = r["title"].split()[0]
                    txt = report_text(repo, cfg, rid, p["report"], ws.get(did))
                    if not txt:
                        note("판단", tid, f"검토 차단인데 보고서({rid})를 찾지 못했다 → 지적을 정리해 launch --retry", message=mid, did=did)
                    else:
                        nf = routing.state_dir(repo) / "advance" / f"{rid}.report.md"
                        sfx = next_suffix(rows, tid, "retry", repo, "retry", dead)
                        if str(flow("retry_report", "findings")).lower() != "full":
                            ev_ = p["report"] or str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", rid)
                            txt = trim_report(txt, f"git show req/{rid}:{ev_}")
                        if not a.dry_run:
                            nf.parent.mkdir(parents=True, exist_ok=True)
                            nf.write_text(txt, encoding="utf-8")
                        rc, o = run_tool([str(T / "launch.sh"), "--retry", str(nf.relative_to(repo)), "--suffix", sfx, tid], a.dry_run)
                        if rc == 0 and not a.dry_run:   # 보완이 도는 동안은 running(그 보고가 오면 다시 review로)
                            with kitlib.locked(repo):
                                store.set_status(repo, cfg, tid, "running")
                        if rc == 0:
                            note("자동", tid, f"검토 차단(계열 {', '.join(cats)}, H {p['h'] if p['h'] is not None else '?'}) → 실적 major 기록 · 보완 투입 --suffix {sfx}",
                                 message=mid, did=did, category=cats[0], suffix=sfx)
                        else:
                            note("판단", tid, f"보완 투입 실패(실적 major는 기록됨, status review 그대로) → failedStage 확인 뒤 "
                                 f"tools/launch.sh --retry {nf.relative_to(repo)} --suffix {sfx} {tid}: {launch_why(repo, tid, o)}", message=mid, did=did)
            else:
                note("판단", tid, "검토 보고에 '판정: 통과|차단'이 없다 → 보고서를 직접 본다", message=mid, did=did)
            mark()
            continue
        # 구현(new·retry·handoff)
        if str(t.get("layer")) == "L1" or kitlib.is_gate(t, cfg):
            note("판단", tid, f"L1·게이트 보고(결과 {p['result'] or '?'}) → 직접 처리", message=mid, did=did)
        elif stat != "running" and not (mode in ("retry", "handoff") and stat == "review"):
            note("건너뜀", tid, f"구현 보고인데 작업 status가 {stat or '?'}(running 아님)")
        elif p["result"] == "통과" and str(p["outcome"] or "succeeded") != "failed":
            if t.get("review") is False or not flow("auto_review", True):
                if not gate(tid, "구현 통과(검토 없는 작업)", message=mid, did=did):
                    note("판단", tid, f"구현 통과 → 검토 없이 가는 작업(review: false 또는 flow.auto_review 꺼짐): 병합 관문(tools/gate.py {tid})", message=mid, did=did)
            elif held_reason(tid):
                note("판단", tid, f"구현 통과 → 보류 중(hold: {held_reason(tid)})이라 검토를 내지 않았다. 보류를 풀고 tools/launch.sh --review {tid}", message=mid, did=did)
            elif pretest_blocks(tid, r, mid, did):
                pass   # 사전 시험이 떨어졌다: 검토를 내지 않는다(보완 투입 또는 [판단]은 pretest_blocks가 했다)
            elif held_reason(tid):   # 사전 시험이 도는 동안 걸린 보류
                note("판단", tid, f"구현 통과·사전 시험 뒤 보류가 걸렸다(hold: {held_reason(tid)}) → 검토를 내지 않았다. 보류를 풀고 tools/launch.sh --review {tid}", message=mid, did=did)
            else:
                prior = sum(1 for x in rows if x["kit_id"] == tid and x["mode"] == "review" and x["did"] not in dead)
                args = [str(T / "launch.sh"), "--review"] + (["--suffix", next_suffix(rows, tid, "review", repo, "review", dead)] if prior else []) + [tid]
                rc, o = run_tool(args, a.dry_run)
                # status는 투입이 된 뒤에 바꾼다. launch가 실패로 끝나도 dispatch.tsv에 줄이 생겼으면 검토 워커는 떴다.
                # 실패면 status는 그대로(running) — 메일은 처리한 것으로 두고 다시 자동 투입하지 않는다(launch: 다시 실행 전에 failedStage 확인).
                dids = {x["did"] for x in rows}
                fresh = [x for x in routing.read_dispatch(repo, set(tasks)) if x["kit_id"] == tid and x["mode"] == "review" and x["did"] not in dids]
                if not a.dry_run and (rc == 0 or fresh):
                    with kitlib.locked(repo):
                        store.set_status(repo, cfg, tid, "review")
                why = (o.splitlines()[-1] if o else "?") if rc == 0 else launch_why(repo, tid, o)
                if rc == 0:
                    note("자동", tid, f"구현 통과 → status review · 검토 투입" + (f" {prior + 1}회차" if prior else ""), message=mid, did=did)
                elif fresh:
                    note("판단", tid, f"구현 통과 → 검토 워커({fresh[-1]['did']})는 떴지만 launch가 실패로 끝났다(status review) → 워커 상태 확인: {why}",
                         message=mid, did=did)
                else:
                    note("판단", tid, f"구현 통과 → 검토 투입 실패, status는 {stat} 그대로 → failedStage 확인 뒤 {' '.join(['tools/launch.sh'] + args[1:])}: {why}",
                         message=mid, did=did)
        elif p["result"] == "부분":
            # 그 워커의 마지막 문맥을 같이 보인다: 여유가 큰데 부분으로 끝냈으면 새 작업·새 워커(문맥을 처음부터 다시 읽는다)보다 같은 세션에 잇는 편이 싸다
            room = ""
            try:
                import usage
                u_ = usage.latest(ws.get(did), since=time.time() - 2 * 86400) if ws.get(did) else None
                warn_k = float(kitlib.cfg_get(cfg, "status.context_warn_k", 300) or 300)
                if u_ and u_.get("last"):
                    pct = u_["last"] / (warn_k * 1000) * 100
                    room = f" · 워커 문맥 {u_['last'] // 1000}k(기준 {int(warn_k)}k의 {pct:.0f}%)"
                    if pct < 50:
                        room += (" — 여유가 크다: 남은 목록을 파일로 적어 tools/launch.sh --retry <파일> --suffix p1 " + tid
                                 + " (같은 세션에 이어 붙는다, flow.retry_reuse_session). 새 차수는 문맥이 실제로 모자랐을 때만")
            except Exception:  # noqa: BLE001 — 문맥을 못 읽어도 판단 줄은 나온다
                room = ""
            note("판단", tid, "부분 완료 → 보고의 남은 목록으로 다음 차수(<ID>a/b)를 낸다" + room, message=mid, did=did)
        else:
            if p["result"] == "실패" or str(p["outcome"] or "").lower() == "failed":
                run_tool([sys.executable, str(T / "models.py"), "feedback", tid, "fail", "--dispatch", did, "--note", f"advance: {r['title']} 실패/거절"], a.dry_run)
            note("판단", tid, f"구현 결과 {p['result'] or '형식 없음'}(outcome {p['outcome'] or '?'}) → 원인을 보고 보완·재투입·질문", message=mid, did=did)
        mark()
    if pending_gates:
        if len(pending_gates) > 1:
            import gate as gate_mod
            order = gate_mod.plan_order(repo, cfg, kitlib.all_tasks(repo, cfg)[1], [x[0] for x in pending_gates])["order"]
            rank = {tid: idx for idx, tid in enumerate(order)}
            pending_gates.sort(key=lambda x: rank.get(x[0], 999))
        for tid_, lead_, ev_ in pending_gates:
            run_gate(tid_, lead_, **ev_)
    if aged:   # 조용히 버리지 않는다(한 번만 나온다: 처리한 것으로 적어 둔다)
        out.append(f"[참고] {max_age / 3600:.0f}시간 넘은 메일 {len(aged)}건은 건너뛰었다({'처음 실행' if not last_run else '지난 실행 전에 온 것'}"
                   f": {', '.join(map(str, aged[:5]))}{' …' if len(aged) > 5 else ''}) — 처리하려면 advance.py --message <메일 ID>")
    if not a.dry_run:
        st["processed"] = sorted(done)[-1000:]
        st["last_run"] = now
        store.kv_set(repo, "advance", st, indent=1)
    if heads is not None:
        heads += [ln.split("] ", 1)[1][:70] for ln in out if ln.startswith("[자동]")]
    if not out:
        print("새 worker_done 없음")
        return 0
    for ln in out:
        print(ln)
    n = sum(1 for ln in out if ln.startswith("[판단]"))
    print(f"\n자동 {sum(1 for ln in out if ln.startswith('[자동]'))} · 판단 {n} · 건너뜀 {sum(1 for ln in out if ln.startswith('[건너뜀]'))}"
          + (" — '[판단]' 줄만 처리한다" if n else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
