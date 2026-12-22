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
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approval  # noqa: E402
import kitlib  # noqa: E402
import report  # noqa: E402
import routing  # noqa: E402
import store  # noqa: E402
import task_status  # noqa: E402

T = Path(__file__).resolve().parent
# 형식 줄은 한국어·영문 둘 다 받는다(kit.yaml project.agent_lang). 안쪽 값은 한국어로 맞춘다(통과·부분·실패·차단)
RES_RX = re.compile(r"(?:결과|result)\s*[:：]\s*(통과|부분|실패|pass(?:ed)?|partial|fail(?:ed)?)", re.I)
VER_RX = re.compile(r"(?:판정|verdict)\s*[:：]\s*(통과|차단|pass(?:ed)?|block(?:ed)?)", re.I)
_KO = {"pass": "통과", "passed": "통과", "partial": "부분", "fail": "실패", "failed": "실패", "block": "차단", "blocked": "차단"}
# 계열 이름 안의 가운뎃점은 이름의 일부다('버전·시각 형식 검사'). 칸 구분은 앞뒤에 빈칸이 있는 ' · '뿐이다(전에는 '버전'으로 잘렸다)
CAT_RX = re.compile(r"(?:계열|famil(?:y|ies))\s*[:：]\s*((?:(?!\s+·\s)[^\n;|])+)", re.I)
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
    res, ver = (_KO.get(str(v).lower(), v) if v else v for v in (res, ver))
    cats = kit.get("categories") or kit.get("category") or (CAT_RX.search(head).group(1) if CAT_RX.search(head) else "")
    if isinstance(cats, str):
        cats = [c.strip() for c in re.split(r"[,/]", cats) if c.strip() and c.strip().lower() not in ("-", "없음", "none", "n/a")]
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


def report_text(repo, cfg, rid, rep_path, workspace, branch=""):
    """보고서 내용: 그 워커의 워크트리 → 보고서 브랜치(git show: req/<rid>, 주면 branch도) 순. 없으면 None."""
    ev = rep_path or str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", rid)
    for base in [workspace] if workspace else []:
        f = Path(base) / ev
        if f.is_file():
            return f.read_text(encoding="utf-8", errors="replace")
    rem = kitlib.git_remote(cfg)
    names = [f"req/{rid}"] + ([branch] if branch and branch != f"req/{rid}" else [])
    for ref in [x for n_ in names for x in [n_] + ([f"{rem}/{n_}"] if rem else [])]:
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
    try:
        p = subprocess.run(args, capture_output=True, text=True)
    except OSError as e:   # 도구를 띄우지 못했다(Windows에서 bash를 못 찾음 등): 이 일만 실패로 적고 바퀴의 나머지(커밋·정지 점검·요약)는 이어 간다
        return 127, (f"도구를 띄우지 못했다({Path(str(args[0])).name}): {e}"
                     + (" — Git Bash가 필요하다(경로를 KIT_BASH에 적을 수 있다)" if os.name == "nt" else ""))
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


WAIT_MARK = "[자리 대기]"      # launch.py가 '쓸 구독이 모두 동시 상한·한도'로 미룬 투입에 찍는 표식
WAIT_KIND = {"review": "검토", "retry": "보완", "new": "작업"}

TICK_PATHS = ("orchestration/tasks.yaml", "orchestration/tasks.archive.yaml", "orchestration/specs", "orchestration/state")
TICK_SKIP = ("orchestration/state/drive.json", "orchestration/state/drive", "orchestration/state/handoff")


GATE_QUEUED = (-1, "")     # pretest_run: 병합 관문이 이미 줄에 있어 사전 시험을 세우지 않았다
RC_AFTER = 9               # gate.py: 아직 병합되지 않은 다른 작업의 커밋을 품고 있다(앞 작업 대기, gate.RC_AFTER)


def tick_launch(repo, cfg, dry):
    """투입 가능한 작업(선행 충족·hold 없음, 게이트·L1 제외)을 상한까지 낸다 → 출력 줄들."""
    cap = kitlib.cfg_get(cfg, "flow.tick.max_running", None)
    cap = int(cap if cap not in (None, "") else (kitlib.cfg_get(cfg, "drive.max_running", 4) or 4))
    _, tasks = kitlib.all_tasks(repo, cfg)
    live = [t for t in tasks.values() if not kitlib.is_gate(t, cfg) and str(t.get("layer")) != "L1"]
    busy, parked = kitlib.seats_used(repo, live)
    # 모듈 통합(L1)은 gate 방식(기본)일 때만 스스로 낸다: 모듈의 req가 모두 merged가 된 뒤의 모듈 게이트다
    cands = live + ([] if kitlib.l1_standing(cfg) else [t for t in tasks.values() if str(t.get("layer")) == "L1" and not kitlib.is_gate(t, cfg)])
    ready = [str(t["id"]) for t in cands if kitlib.is_ready(t, tasks, cfg)]
    batch = ready[:max(0, cap - busy)]
    out = []
    if ready and not batch:
        out.append(f"[참고] 투입 가능 {len(ready)}건({', '.join(ready[:6])}{' …' if len(ready) > 6 else ''})은 동시 상한 {cap}(일하는 작업 {busy}{f' · 관문·사전 시험만 기다리는 {parked}건은 세지 않음' if parked else ''})에 걸려 기다린다 — flow.tick.max_running")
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
            if f"{WAIT_MARK} {tid}:" in (o or ""):   # 구독이 모두 동시 상한·한도: 실패가 아니다. todo로 남아 다음 바퀴에 다시 고른다
                out.append(f"[참고] {tid}: 투입 대기 — 쓸 수 있는 구독이 모두 동시 상한·한도다(다음 바퀴에 다시 낸다)")
            else:
                out.append(f"[판단] {tid}: 투입 실패(launch.sh rc {rc}) → 원인을 보고 다시 투입하거나 hold: {why}")
    if len(ready) > len(batch):
        out.append(f"[참고] 남은 투입 가능 {len(ready) - len(batch)}건은 동시 상한 {cap}에 걸려 다음 바퀴에 낸다")
    return out


SCOPE_RULE = ("권고가 '조이기'(받을 것을 정하고 나머지는 기본 거부·허용 목록)이고 인터페이스·요구 문구·보장 항목이 그대로면 매니저가 결정한다: "
              "advance.py --decide {tid} --note '<결정 한 줄>'(보류 해제·보완 투입·마스터에 status를 한 번에). "
              "기능 제거·보장 축소·요구 문구 변경이면 선택지를 마스터에 올린다(procedures/review.md 3)")


def decide(repo, cfg, a):
    """매니저가 내린 범위 결정(조이는 쪽)을 한 번에 반영한다: 보류 풀기 → 결정문을 앞에 붙인 보완 투입 → 마스터에 status.

    같은 계열 2회 차단의 범위 결정이 매번 마스터 왕복이 됐는데 답은 늘 매니저 권고(기본 거부로 바꾸기) 그대로였다(현장: 6건 가운데 6건).
    보장을 조이는 결정은 요구를 줄이지 않으므로 매니저가 내리고 알리기만 한다. 줄이는 결정(기능 제거·보장 축소·요구 문구 변경)은 이 길로 가지 않는다."""
    tid, note_ = a.decide, " ".join(str(a.note or "").split())
    narrow = bool(getattr(a, "narrow", False))
    extend = bool(getattr(a, "extend", None))
    label = "한 회차 더(마스터 결정)" if extend else "보장 축소(마스터 승인)" if narrow else "범위 결정(매니저)"
    if not narrow and not extend and str(kitlib.cfg_get(cfg, "review.scope_decide", "manager") or "manager").lower() == "master":
        print("kit.yaml review.scope_decide: master — 이 프로젝트는 범위 결정을 모두 마스터에 올린다(procedures/review.md 3)", file=sys.stderr)
        return 2
    only = [x for x in re.split(r"[,\s]+", str(getattr(a, "only", "") or "").strip()) if x]
    lim = " ".join(str(getattr(a, "limits", "") or "").split())
    if extend and not only:
        print("--only <지적 ID,…>가 필요하다(이번 회차에 고칠 지적: H1,M1 …). 나머지는 --limits '<한계 한 줄>'로 남긴다", file=sys.stderr)
        return 2
    if not note_ and not extend:
        print("--note '<결정 한 줄>'이 필요하다(무엇을 받고 무엇을 거부하기로 했는지. 의사결정기록에 남길 문장)", file=sys.stderr)
        return 2
    _, tasks = kitlib.all_tasks(repo, cfg)
    t = tasks.get(tid)
    if not t or str(t.get("status", "")).lower() == "merged":
        print(f"{tid}: 없는 작업이거나 이미 merged다", file=sys.stderr)
        return 2
    ext_set, ext_undo, picked, rest = {}, {}, [], []
    if extend:
        held0 = str(t.get("hold") or "").strip()
        if not held0.startswith(CAP_HOLD):
            print(f"{tid}: 검토 회차 상한에 걸린 작업이 아니다(hold: {held0[:60] or '없음'}) — 한 회차 더는 상한 질문의 답으로만 쓴다. "
                  f"보류가 없으면 보완은 저절로 나가고, 범위 결정이면 advance.py --decide {tid} --note '<결정>'", file=sys.stderr)
            return 2
        try:
            fs = [f for f in ((report.read_card(repo, tid) or {}).get("open") or []) if isinstance(f, dict) and f.get("id")]
        except Exception:  # noqa: BLE001
            fs = []
        known = {str(f["id"]).upper(): f for f in fs}
        only = list(dict.fromkeys(x.upper() for x in only))
        miss = [x for x in only if known and x not in known]
        if miss:
            print(f"{tid}: 카드의 남은 지적에 없는 ID다({', '.join(miss)}) — 있는 것: {', '.join(known) or '없음'} (digest.py {tid})", file=sys.stderr)
            return 2
        picked = [f"{x}: {str(known[x].get('one') or '')[:160]}" if x in known else x for x in only]
        rest = [f"{k}: {str(f.get('one') or '')[:160]}" for k, f in known.items() if k not in only]
        if rest and not lim:
            print(f"{tid}: 이번에 고치지 않는 지적이 있다({', '.join(k for k in known if k not in only)}) — --limits '<한계 한 줄>'로 남길 말을 적는다"
                  "(추적표·의사결정기록·다음 검토 명세의 '알려진 한계'에 들어간다)", file=sys.stderr)
            return 2
        m_ = re.search(r"검토 (\d+)회", held0)
        new_cap = max(round_cap(cfg, t, tid), int(m_.group(1)) if m_ else 0) + 1
        ext_set = {"max_rounds": new_cap}
        ext_undo = {"max_rounds": t.get("max_rounds") if t.get("max_rounds") not in (None, "") else None}
        if lim:
            old_l = [str(x) for x in kitlib.as_list(t.get("limits"))]
            ext_set["limits"] = list(dict.fromkeys(old_l + [lim[:300]]))
            ext_undo["limits"] = old_l or None
        note_ = f"한 회차 더: {', '.join(only)}만 고친다" + (f". 한계: {lim}" if lim else "")
    rows = routing.read_dispatch(repo, set(tasks))
    rv = [r for r in rows if r["kit_id"] == tid and r["mode"] == "review"]
    if not rv:
        print(f"{tid}: 검토 기록이 없다 — 범위 결정은 검토 차단 뒤의 일이다", file=sys.stderr)
        return 2
    rid = rv[-1]["title"].split()[0]
    nf = routing.state_dir(repo) / "advance" / f"{rid}.report.md"
    if nf.is_file():
        findings = nf.read_text(encoding="utf-8")
    else:
        ev_ = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", rid)
        txt = report_text(repo, cfg, rid, None, None)
        findings = trim_report(txt, f"git show req/{rid}:{ev_}") if txt else f"(검토 보고서를 찾지 못했다 — `git show req/{rid}:{ev_}`로 직접 읽는다)"
    sfx = next_suffix(rows, tid, "retry", repo, "retry")
    df = routing.state_dir(repo) / "advance" / f"{tid}.decision-{sfx}.md"
    if extend:
        body = (f"# 한 회차 더 (마스터 결정, {time.strftime('%Y-%m-%d %H:%M')})\n\n"
                "검토 회차가 상한에 닿아 마스터가 **한 회차를 더** 주기로 했다. 이번 회차는 **아래 지적만** 고친다:\n"
                + "\n".join(f"- {x}" for x in picked) + "\n\n"
                + ("아래는 **알려진 한계로 남긴다 — 고치지 않는다**(보고의 남은 것에 '한계로 남김'이라고 적는다):\n"
                   + "\n".join(f"- {x}" for x in rest) + (f"\n- 결정문: {lim}" if lim else "") + "\n\n" if (rest or lim) else "")
                + "고르지 않은 지적을 고치느라 변경을 넓히지 않는다 — 다음 검토는 위 지적이 닫혔는지와 그 수정이 만든 것만 차단 사유로 본다.\n\n"
                f"## 앞 검토({rid})의 지적\n{findings.rstrip()}\n")
    elif narrow:
        gs = "\n".join(f"- G{i}: {g}" for i, g in enumerate(kitlib.as_list(t.get("guarantees")), 1)) or "- (tasks.yaml에 보장 항목이 없다)"
        body = (f"# 보장 축소 (마스터 승인, {time.strftime('%Y-%m-%d %H:%M')})\n\n{note_}\n\n"
                "검토 회차가 상한에 닿아 마스터가 **보장을 좁히기로** 했다. 지금 보장은 아래와 같다(앞 회차의 문구가 아니라 이것을 따른다):\n"
                f"{gs}\n\n아래 지적 가운데 좁힌 보장 안에 드는 것만 고친다. 보장 밖이 된 지적은 고치지 않고 보고에 '보장 밖(축소)'이라고 적는다.\n\n"
                f"## 앞 검토({rid})의 지적\n{findings.rstrip()}\n")
    else:
        body = (f"# 범위 결정 (매니저, {time.strftime('%Y-%m-%d %H:%M')})\n\n{note_}\n\n"
                "이 결정은 보장을 **조이는** 쪽이다: 받아들일 것을 정하고 나머지는 기본으로 거부한다. 인터페이스·요구 문구·보장 항목은 그대로다. "
                "아래 지적은 이 결정대로 해소한다 — 반례를 하나씩 막는 식으로 고치지 않는다. 결정으로 더는 해당하지 않게 된 지적은 보고에 그렇게 적는다.\n\n"
                f"## 앞 검토({rid})의 지적\n{findings.rstrip()}\n")
    held = str(t.get("hold") or "").strip()
    if held.startswith(CAP_HOLD) and not narrow and not extend:
        print(f"{tid}: 검토 회차 상한에 걸린 작업이다(hold: {held}) — 보완을 또 내는 결정은 마스터의 답을 받은 뒤에 한다: "
              f"advance.py --accept {tid} --limits '<한계>'(한계를 적고 병합) · advance.py --extend {tid} --only <지적 ID,…> --limits '<나머지>'(지정한 지적만 한 회차 더) "
              f"· advance.py --decide {tid} --narrow --note '<결정>'(보장 축소)", file=sys.stderr)
        return 2
    if a.dry_run:
        print(f"[자동] {tid}: {label} → " + (f"보류 해제({held[:60]}) · " if held else "")
              + (f"회차 상한 {ext_set['max_rounds']} · 고칠 지적 {', '.join(only)} · " + (f"한계 {len(rest) or 1}건 기록 · " if lim else "") if extend else "")
              + f"보완 투입 --suffix {sfx} · 마스터에 status(dry-run)")
        return 0
    df.parent.mkdir(parents=True, exist_ok=True)
    df.write_text(body, encoding="utf-8")
    with kitlib.locked(repo, "advance"):
        if held or ext_set:
            with kitlib.locked(repo):
                store.update_task(repo, cfg, tid, dict(ext_set, hold=None))
        args = ["--retry", str(df.relative_to(repo)), "--suffix", sfx, tid]
        rc, o = run_tool([str(T / "launch.sh"), *args], False)
        waited = rc != 0 and WAIT_MARK in (o or "")
        if rc == 0:
            with kitlib.locked(repo):
                store.set_status(repo, cfg, tid, "running")
        elif waited:   # 자리가 없다: 대기 목록에 두면 다음 실행이 낸다(보류는 풀린 채로)
            st = read_state(repo)
            st["waiting"] = [w for w in (st.get("waiting") or []) if not (w.get("tid") == tid and w.get("kind") == "retry")] \
                + [{"tid": tid, "kind": "retry", "args": args, "after": "running", "ts": time.time()}]
            store.kv_set(repo, "advance", st, indent=1)
        else:
            if held or ext_undo:   # 투입이 안 됐으면 보류를 되돌린다(풀린 채로 두면 정지 점검이 다시 '범위 결정 필요'를 낸다)
                with kitlib.locked(repo):
                    store.update_task(repo, cfg, tid, dict(ext_undo, hold=held or None))
            print(f"[판단] {tid}: 범위 결정은 적었지만 보완 투입 실패(보류는 그대로) → failedStage 확인 뒤 tools/launch.sh {' '.join(args)}: {launch_why(repo, tid, o)}")
            return 1
    by_master = narrow or extend
    kitlib.log_event(repo, "advance:결정", tid, text=note_, suffix=sfx, by="master" if by_master else "manager", narrow=narrow or None, extend=extend or None)
    try:
        report.card_decision(repo, tid, note_, who="master" if by_master else "manager")
        report.card_event(repo, tid, "자동", f"{label} → " + ("투입 대기" if waited else "보완 투입 --suffix " + sfx))
        report.card_sync(repo, tid, kitlib.all_tasks(repo, cfg)[1].get(tid) or {})
    except Exception:  # noqa: BLE001
        pass
    mr = kitlib.cfg_get(cfg, "orca.master_run", "")
    sent = ""
    if mr:
        en = kitlib.agent_lang(cfg) == "en"
        d = orca(["orchestration", "send", "--to", f"run:{mr}", "--type", "status",
                  "--subject", (f"one more round (as approved): {tid}" if extend else f"guarantee narrowed (as approved): {tid}" if narrow
                                else f"scope decided (manager): {tid}") if en else f"{label}: {tid}",
                  "--body", (f"{note_}\n(one more round as you decided; round cap is now {ext_set.get('max_rounds')}. retry {sfx} {'queued' if waited else 'launched'})" if en
                             else f"{note_}\n(결정대로 한 회차 더: 회차 상한 {ext_set.get('max_rounds')} · 보완 --suffix {sfx} {'대기' if waited else '투입'})") if extend else
                            (f"{note_}\n(guarantee narrowed as you approved; one more round. retry {sfx} {'queued' if waited else 'launched'})" if en
                             else f"{note_}\n(승인한 대로 보장을 좁혔다. 한 회차 더: 보완 --suffix {sfx} {'대기' if waited else '투입'})") if narrow else
                            (f"{note_}\n(tightening only: interface, requirement text and guarantees unchanged. retry {sfx} {'queued' if waited else 'launched'}. reply only to revert)"
                             if en else f"{note_}\n(조이는 결정: 인터페이스·요구 문구·보장 그대로. 보완 --suffix {sfx} {'대기' if waited else '투입'}. 되돌리려면 답한다)")])
        sent = " · 마스터에 status" if d.get("ok") else f" · 마스터 전송 실패({(d.get('error') or {}).get('message', '?')[:80]})"
    print(f"[자동] {tid}: {label} → " + ("보류 해제 · " if held else "") + (f"회차 상한 {ext_set.get('max_rounds')} · " if extend else "")
          + f"보완 {'투입 대기(구독 상한)' if waited else '투입'} --suffix {sfx}{sent}")
    try:
        import rec
        rrc, rline = rec.decide(repo, cfg, note_, task=tid, area="요구", by="마스터" if by_master else "매니저",
                                why="검토 회차 상한 → 과제 목적에 닿는 지적만 한 회차 더 고치고 나머지는 한계로 남긴다(마스터 결정)" if extend else
                                "검토 회차 상한 → 보장을 실제 호출자가 닿는 범위로 좁힌다(마스터 승인)" if narrow
                                else "같은 계열 차단 반복 → 받을 것을 정하고 나머지는 기본 거부(조이는 결정)", do_commit=True, card=False)
    except Exception as e:   # noqa: BLE001 — 기록 실패가 결정을 막지 않는다
        rrc, rline = 1, str(e)[:120]
    print(f"[자동] {tid}: 의사결정기록 {rline}" if rrc == 0 else f"[참고] {tid}: 의사결정기록에 행을 쓰지 못했다({rline}) → rec.py decide '<결정>' --task {tid}")
    if not by_master:
        print(f"[참고] {tid}: 보장 문구가 금지 목록 꼴이면 허용 목록 꼴로 바꾼다 — task_status.py {tid} --rm guarantees '<옛 문구>' --add guarantees '<새 문구>'")
    with kitlib.locked(repo, "advance"):
        st = read_state(repo)
        if tid in (st.get("caps") or {}):      # 회차 상한 기록: 결정이 났으니 내린다(다음 검토가 또 막으면 다시 걸린다)
            st["caps"] = {k: v for k, v in st["caps"].items() if k != tid}
            store.kv_set(repo, "advance", st, indent=1)
    return 0


FOLLOW_RX = r"\d[a-z]$"      # 후속 작업: ID가 숫자 + 소문자 한 글자로 끝난다(R-API-001b)
CAP_HOLD = "회차 상한"


def round_cap(cfg, t, tid):
    """이 작업의 검토 회차 상한(0 = 없음). 작업의 max_rounds → kit.yaml flow.max_rounds(숫자 하나, 또는 {default, followup, followup_rx}).
    기본은 5회, 후속 작업(ID 끝이 숫자 + 소문자: R-1b)은 3회 — 작은 후속 작업이 5 ~ 6회차까지 가면 원래 작업보다 비싸다(현장)."""
    v = (t or {}).get("max_rounds")
    if v in (None, ""):
        mr = kitlib.cfg_get(cfg, "flow.max_rounds", None)
        rx = (mr.get("followup_rx") if isinstance(mr, dict) else "") or FOLLOW_RX
        try:
            small = bool(re.search(str(rx), str(tid)))
        except re.error:
            small = bool(re.search(FOLLOW_RX, str(tid)))
        if isinstance(mr, dict):
            v = mr.get("followup") if small and mr.get("followup") not in (None, "") else mr.get("default")
        else:
            v = mr
        if v in (None, ""):
            v = 3 if small else 5
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


CLASS_RX = re.compile(r"\b([HML]\d+)\s*[=:]\s*(목적|새 ?경우|이월|purpose|new|carried)", re.I)


def classify_findings(answer):
    """조사 답의 분류 줄('분류: H1=목적, M1=새 경우, M3=이월') → {지적 ID: purpose|new|carried}."""
    out = {}
    for fid, kind in CLASS_RX.findall(str(answer or "")):
        k = kind.replace(" ", "").lower()
        out[fid.upper()] = "purpose" if k in ("목적", "purpose") else "new" if k in ("새경우", "new") else "carried"
    return out


def cap_question(repo, cfg, tid, info, answer="", rel=""):
    """회차 상한에 걸린 작업을 마스터에 묻는다(선택지 셋: 한계를 적고 병합 | 보장 축소 | 지정한 지적만 한 회차 더) → 출력에 붙일 말.
    조사 답이 지적을 분류했고(목적·새 경우·이월) 과제 목적에 닿는 지적이 열려 있으면 '한 회차 더'를 권고로 적는다."""
    mr = kitlib.cfg_get(cfg, "orca.master_run", "")
    if not mr:
        return "마스터 Run이 없다(kit.yaml orca.master_run) → 사용자에게 직접 묻는다: 한계를 적고 병합할지, 보장을 좁힐지, 지정한 지적만 한 회차 더 낼지"
    try:
        card = report.read_card(repo, tid) or {}
    except Exception:  # noqa: BLE001
        card = {}
    fs = [f"{f.get('id')}: {str(f.get('one') or '')[:140]}" for f in (card.get("open") or []) if isinstance(f, dict)][:6]
    title = str((kitlib.all_tasks(repo, cfg)[1].get(tid) or {}).get("title") or "")[:80]
    en = kitlib.agent_lang(cfg) == "en"
    cls = classify_findings(answer)
    fix = [k for k, v in cls.items() if v in ("purpose", "new")]
    keep = [k for k, v in cls.items() if v == "carried"]
    rec_c = any(v == "purpose" for v in cls.values())
    c_only = ",".join(fix) if rec_c else ("<finding IDs>" if en else "<지적 ID,…>")
    c_lim = (", ".join(keep) + (": <one line>" if en else ": <한 줄>")) if (rec_c and keep) else ("<the rest, one line>" if en else "<나머지 한 줄>")
    if en:
        opt_c = (f"\nC) One more round limited to named findings (those that are the task purpose or newly reachable); the rest stay as limits. "
                 f"Manager runs: advance.py --extend {tid} --only {c_only} --limits '{c_lim}'"
                 + (f"\nSuggested: C — a task-purpose finding is still open ({', '.join(k for k, v in cls.items() if v == 'purpose')})." if rec_c else ""))
    else:
        opt_c = (f"\n다) 지정한 지적만 한 회차 더: 과제 목적에 닿거나 새로 닿는 지적만 고치고 나머지는 한계로 남긴다. "
                 f"매니저가 돌린다: advance.py --extend {tid} --only {c_only} --limits '{c_lim}'"
                 + (f"\n권고: 다 — 과제 목적에 닿는 지적이 열려 있다({', '.join(k for k, v in cls.items() if v == 'purpose')})." if rec_c else ""))
    if en:
        body = (f"{tid} {title}: review blocked {info.get('n')} times (cap {info.get('cap')}). No more retries; the task is on hold.\n"
                + (("Open findings:\n" + "\n".join("- " + x for x in fs) + "\n") if fs else "")
                + (f"Investigation: {answer}" + (f" (evidence {rel})" if rel else "") + "\n" if answer else "Investigation: no answer yet.\n")
                + "Choose one:\n"
                f"A) Merge with listed limits: the open findings stay as known limits (tracker shows partial). Manager runs: advance.py --accept {tid} --limits '<limits>'\n"
                f"B) Narrow the guarantee to what real callers reach, then one more round. Manager runs: task_status.py {tid} --rm/--add guarantees ... then "
                f"advance.py --decide {tid} --narrow --note '<decision>'" + opt_c)
        subj = f"round cap: {tid} review {info.get('n')}/{info.get('cap')} — merge with limits, narrow the guarantee, or one more scoped round?"
    else:
        body = (f"{tid} {title}: 검토가 {info.get('n')}회 차단했다(상한 {info.get('cap')}). 보완을 더 내지 않고 hold로 묶었다.\n"
                + (("남은 지적:\n" + "\n".join("- " + x for x in fs) + "\n") if fs else "")
                + (f"조사 답: {answer}" + (f" (근거 {rel})" if rel else "") + "\n" if answer else "조사 답: 아직 없다.\n")
                + "하나를 고른다:\n"
                f"가) 한계를 적고 병합: 남은 지적을 알려진 한계로 남긴다(추적표는 ◐). 매니저가 돌린다: advance.py --accept {tid} --limits '<한계>'\n"
                f"나) 보장 축소: 보장 문구를 실제 호출자가 닿는 범위로 좁히고 한 회차 더. 매니저가 돌린다: task_status.py {tid} --rm/--add guarantees … 뒤 "
                f"advance.py --decide {tid} --narrow --note '<결정>'" + opt_c)
        subj = f"회차 상한: {tid} 검토 {info.get('n')}/{info.get('cap')} — 한계를 적고 병합 | 보장 축소 | 지정한 지적만 한 회차 더"
    d = orca(["orchestration", "send", "--to", f"run:{mr}", "--type", "question", "--subject", subj[:120], "--body", body[:2400]])
    if d.get("ok"):
        kitlib.log_event(repo, "advance:상한", tid, stage="question", n=info.get("n"), cap=info.get("cap"), suggest="extend" if rec_c else None)
        return ("마스터에 질문을 올렸다(한계를 적고 병합 | 보장 축소 | 지정한 지적만 한 회차 더" + (" — 권고: 한 회차 더" if rec_c else "")
                + "). 답이 오면 그대로 한다: --accept · --decide --narrow · --extend --only")
    return f"마스터 질문 전송 실패({(d.get('error') or {}).get('message', '?')[:80]}) → 직접 올린다: 한계를 적고 병합할지, 보장을 좁힐지, 지정한 지적만 한 회차 더 낼지"


def accept(repo, cfg, a):
    """회차 상한에 걸린 작업을 '한계를 적고 병합'으로 닫는다(마스터가 그렇게 답했을 때만): 보류 해제 → 한계를 카드·의사결정기록에 → 병합 관문.
    카드에 한계가 남으므로 관문이 추적표의 그 요구를 ◐(한계 한 줄)로 적는다."""
    tid, lim = a.accept, " ".join(str(a.limits or "").split())
    if not lim:
        print("--limits '<남기는 한계 한 줄>'이 필요하다(무엇이 아직 막히지 않았는가. 추적표·의사결정기록에 남는다)", file=sys.stderr)
        return 2
    _, tasks = kitlib.all_tasks(repo, cfg)
    t = tasks.get(tid)
    if not t or str(t.get("status", "")).lower() == "merged":
        print(f"{tid}: 없는 작업이거나 이미 merged다", file=sys.stderr)
        return 2
    if not kitlib.is_gate_target(t, cfg):
        print(f"{tid}: 병합 관문 대상이 아니다(branch {t.get('branch') or '?'} → base {t.get('base') or '?'})", file=sys.stderr)
        return 2
    who = "manager" if str(getattr(a, "by", "") or "master") == "manager" else "master"
    nrv = sum(1 for r in routing.read_dispatch(repo, {tid}) if r.get("kit_id") == tid and r.get("mode") == "review")
    if not nrv and not a.force:   # 한계를 적고 병합은 검토가 남긴 지적을 받는 결정이다. 검토가 한 번도 없으면 받을 지적도 없다(현장: 1회차 부분 완료를 바로 관문에)
        print(f"{tid}: 검토를 한 번도 받지 않았다 — --accept는 검토 회차 상한에 걸린 작업을 닫는 결정이다. 먼저 검토를 낸다: "
              f"tools/launch.sh --review {tid} (그래도 검토 없이 병합하려면 --force, 그 까닭을 --limits에)", file=sys.stderr)
        return 2
    held = str(t.get("hold") or "").strip()
    if held and not held.startswith(CAP_HOLD) and not a.force:
        print(f"{tid}: 다른 사유로 보류 중이다(hold: {held[:80]}) — 그 보류를 먼저 푼다. 그래도 닫으려면 --force", file=sys.stderr)
        return 2
    import jobs as jobs_mod
    bg = jobs_mod.enabled(cfg) and jobs_mod.jobs_dir(repo) is not None
    if a.dry_run:
        print(f"[자동] {tid}: 한계를 적고 병합 → " + ("보류 해제 · " if held else "") + f"한계 기록 · 병합 관문{'(배경)' if bg else ''}(dry-run)")
        return 0
    with kitlib.locked(repo, "advance"):
        with kitlib.locked(repo):
            # 받아들인 지적을 작업의 limits에도 적는다(--extend와 같은 곳). 검토 명세의 '알려진 한계'는 limits만 읽는다(render_spec) —
            # 카드에만 적으면 accept 뒤 좁은 보완 회차의 검토가 같은 지적으로 다시 막아 회차 상한을 넘겼다(KF-130).
            # 카드와 같은 길이로 자른다: 추적표(rec.py)가 글자가 같을 때만 겹친 것으로 본다
            old_l = [str(x) for x in kitlib.as_list(t.get("limits"))]
            store.update_task(repo, cfg, tid, {"hold": None, "limits": list(dict.fromkeys(old_l + [lim[:200]]))})
            if str(t.get("status", "")).lower() not in ("review", "running"):
                store.set_status(repo, cfg, tid, "review")
        try:
            c = report.read_card(repo, tid) or {"id": tid}
            c["remaining"] = ([str(x) for x in (c.get("remaining") or [])] + [lim[:200]])[-8:]
            report.write_card(repo, tid, c)
            report.card_decision(repo, tid, f"한계를 적고 병합: {lim}" + ("" if nrv else " (검토 없이 — --force)"), who=who)
            report.card_sync(repo, tid, kitlib.all_tasks(repo, cfg)[1].get(tid) or {})
        except Exception:  # noqa: BLE001 — 카드를 못 써도 결정은 기록·병합한다
            pass
        kitlib.log_event(repo, "advance:상한", tid, stage="accept", text=lim, by=who)
        try:      # 이 결정은 지금 이 커밋에 대한 것이다. 뒤에 구현 커밋이 더 붙으면 관문이 멈추고 다시 묻는다
            sha = approval.tip(repo, kitlib.git_remote(cfg), str(t.get("branch") or ""))
        except RuntimeError:
            sha = ""
        if sha:
            approval.record(repo, tid, sha, "accept", why=lim)
        try:
            import rec
            rrc, rline = rec.decide(repo, cfg, f"{tid}: 검토 회차 상한 → 남은 지적을 한계로 적고 병합한다. 한계: {lim}", task=tid, area="요구", by="마스터" if who == "master" else "매니저",
                                    why="같은 작업의 보완이 상한까지 이어졌다 — 회차를 더 쓰는 것보다 한계를 드러내고 닫는 쪽을 골랐다", do_commit=True, card=False)
        except Exception as e:   # noqa: BLE001
            rrc, rline = 1, str(e)[:120]
        print(f"[자동] {tid}: 의사결정기록 {rline}" if rrc == 0 else f"[참고] {tid}: 의사결정기록에 행을 쓰지 못했다({rline}) → rec.py decide '<결정>' --task {tid}")
        st = read_state(repo)
        if tid in (st.get("caps") or {}):
            st["caps"] = {k: v for k, v in st["caps"].items() if k != tid}
            store.kv_set(repo, "advance", st, indent=1)
        lead = f"한계를 적고 병합({'마스터' if who == 'master' else '매니저'} 결정)"
        if bg:
            jobs_mod.enqueue(repo, "gate", tid, lead=lead, ev={})
            jobs_mod.ensure_runner(repo)
            print(f"[자동] {tid}: {lead} → 보류 해제 · 한계 기록 · 병합 관문을 배경에 맡겼다(끝나면 다음 바퀴가 결과를 받는다)")
            return 0
        rc, o = run_tool([sys.executable, str(T / "gate.py"), tid], False)
    last = o.splitlines()[-1] if o else "?"
    if rc == 0:
        print(f"[자동] {tid}: {lead} → 병합 관문 통과 · status merged: {last.split(': ', 1)[-1]}")
        return 0
    first = next((ln for ln in o.splitlines() if ln.startswith("관문 ")), last)
    print(f"[판단] {tid}: {lead} → 병합 관문에서 멈춤(rc {rc}) → 원인을 보고 tools/gate.py {tid}: {first}")
    return 1


def tick_sweep(repo, cfg, dry):
    """끝난 작업의 워크트리를 조금씩 치운다(kit.yaml cleanup.tick_sweep: 한 바퀴에 지울 최대 수, 기본 4, 0이면 끔) → 출력 줄들.
    정리를 한 시간에 한 번·마스터 점검 때만 하면 처리량이 늘수록 한 번에 몰린다(현장: 30분에 48개, 한 번에 2분 넘게).
    안전 판정은 worktree_sweep.classify 그대로다(작업 merged·변경 없음·진행 중 디스패치 없음·기준에 들어 있음). 5분에 한 번, 남긴 것이 있으면 바로 잇는다."""
    n = kitlib.cfg_get(cfg, "cleanup.tick_sweep", 4)
    try:
        n = int(4 if n in (None, "") else n)
    except (TypeError, ValueError):
        n = 4
    if n <= 0 or dry or os.environ.get("KIT_NO_SWEEP"):
        return []
    import worktree_sweep
    if not worktree_sweep.sweep_due(repo, cfg, minutes=5, backlog=True):
        return []
    pre = []
    try:   # 쉬는 시험 임시 폴더(워크트리가 없어진 것·오래 쉰 것): 메모리에 둔 /tmp를 채워 다른 세션의 쓰기를 막은 일이 있다
        gone = [] if os.environ.get("KIT_NO_TMP_SWEEP") else worktree_sweep.sweep_test_tmp(cfg, apply=True, budget_s=10)
        if gone:
            pre.append(f"[자동] 시험 임시 폴더 정리 {len(gone)}개(워크트리 없음 {sum(1 for _, w in gone if w == '워크트리 없음')})")
    except Exception:  # noqa: BLE001 — 정리가 깨져도 바퀴는 돈다
        pass
    # 밀린 것이 한 바퀴 상한보다 많으면 수로 자르지 않고 시간으로만 자른다(20초에 지울 수 있는 만큼). 보완·검토 회차마다 워크트리가 생겨
    # 25분에 30개가 끝나는데 바퀴당 4개로는 못 따라갔다(현장: 점검 때 25개가 쌓여 손으로 지웠다)
    left0 = worktree_sweep.backlog(repo)
    r, err = worktree_sweep.sweep(repo, cfg, apply=True, limit=0 if left0 > n else n, budget_s=20)
    if err or not r:
        return pre
    res, done = r
    ok = [i["name"] for i, k, _ in done if k]
    left = sum(1 for v, _, _ in res if v == worktree_sweep.SAFE) - len(ok)
    chk = sum(1 for v, _, _ in res if v == worktree_sweep.CHECK)
    out = pre
    if ok:
        out.append(f"[자동] 워크트리 정리 {len(ok)}개({', '.join(ok[:4])}{' …' if len(ok) > 4 else ''})" + (f" · 남은 {left}개는 다음 바퀴에" if left > 0 else ""))
    bad = [(i["name"], e) for i, k, e in done if not k]
    if bad:
        out.append(f"[참고] 워크트리 정리 실패 {len(bad)}개({bad[0][0]}: {str(bad[0][1])[:120]}) → python3 orchestration/tools/worktree_sweep.py")
    if chk and ok:
        out.append(f"[참고] 워크트리 확인 필요 {chk}개 → python3 orchestration/tools/worktree_sweep.py --brief")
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
    with kitlib.main_git(repo):      # 배경 병합 관문의 커밋과 겹치지 않게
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


def tick_stall(repo, cfg, dry=False):
    """(자동 처리 줄, 정지 점검 줄('정상'이면 빈 목록))."""
    import status
    ns = argparse.Namespace(no_orca=False, no_read=False, limit=10, stale_min=60, warnings=False)
    s_ = status.collect(repo, cfg, ns)
    auto = []
    try:   # 일시 용량 오류로 멈춘 워커는 같은 세션에서 한 번 재개시킨다(넘기지 않는다)
        import quota_switch
        auto = quota_switch.transient(repo, cfg, s_, dry)
    except Exception as e:  # noqa: BLE001
        auto = [f"[참고] 일시 오류 재개를 돌리지 못했다({str(e)[:100]}) → python3 orchestration/tools/quota_switch.py"]
    return auto, [ln for ln in status.stall_lines(s_, 60) if ln != "정상"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="worker_done → 정해진 다음 단계(판단이 필요한 것만 남긴다)")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--tick", action="store_true", help="매니저의 한 바퀴: 전이 뒤에 투입 가능한 작업 투입·상태 커밋·정지 점검까지 한 번에")
    ap.add_argument("--message", help="이 메일 하나만")
    ap.add_argument("--decide", metavar="ID", help="매니저가 내린 범위 결정(조이는 쪽)을 반영: 보류 해제 → 결정문을 앞에 붙인 보완 투입 → 마스터에 status (--note 필요)")
    ap.add_argument("--note", help="--decide: 결정 한 줄(무엇을 받고 무엇을 거부하는가)")
    ap.add_argument("--accept", metavar="ID", help="회차 상한에 걸린 작업을 '한계를 적고 병합'으로 닫는다(마스터가 그렇게 답했을 때): 보류 해제 → 한계를 카드·의사결정기록에 → 병합 관문 (--limits 필요)")
    ap.add_argument("--limits", help="--accept · --extend: 남기는 한계 한 줄(무엇이 아직 막히지 않았는가)")
    ap.add_argument("--extend", metavar="ID", help="회차 상한에 걸린 작업에 '지정한 지적만 한 회차 더'(마스터가 그렇게 답했을 때): 그 작업의 회차 상한 +1 → "
                                                    "한계 기록 → 지정한 지적만 고치는 보완 투입 (--only 필요, 고치지 않는 지적이 있으면 --limits 필요)")
    ap.add_argument("--only", help="--extend: 이번 회차에 고칠 지적 ID(쉼표로: H1,M1)")
    ap.add_argument("--narrow", action="store_true", help="--decide: 마스터가 승인한 보장 축소(보장 문구를 task_status.py로 먼저 바꾼 뒤). 회차 상한 뒤 한 회차를 더 낸다")
    ap.add_argument("--force", action="store_true", help="--accept: 다른 사유의 보류도 풀고 닫는다 · 검토를 한 번도 받지 않은 작업도 닫는다")
    ap.add_argument("--by", choices=["master", "manager"], default="master", help="--accept: 결정한 주체(기록에 남는다. 기본 master)")
    ap.add_argument("--investigate", nargs=2, metavar=("ID", "QUESTION"),
                    help="조사 워커에게 질문 하나를 맡긴다(매니저는 코드를 직접 읽지 않는다). 답 한 줄이 다음 --tick 출력과 카드에 온다")
    ap.add_argument("--files", default="", help="--investigate: 볼 파일(쉼표로)")
    ap.add_argument("--agent", default="", help="--investigate: 조사 워커의 에이전트 또는 라우트 이름(models.yaml의 키). 주지 않으면 라우팅이 고른다")
    ap.add_argument("--model", default="", help="--investigate: 모델(--agent와 함께)")
    ap.add_argument("--minutes", type=int, help="--investigate: 시간 상한(기본 flow.ask.minutes 10)")
    ap.add_argument("--since", type=float, default=0, help="이 시각(epoch 초) 전에 온 메일은 건너뛴다(처리했다고 적지 않는다)")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    a.t0 = time.time()
    os.environ["KIT_ADVANCE"] = "1"      # 이 실행이 부른 launch.sh는 자리 대기를 스스로 적지 않는다(여기서 대기 목록에 둔다)
    kitlib.set_dry(a.dry_run)
    repo = kitlib.repo_root(a.repo)
    os.chdir(repo)
    cfg = kitlib.load_config(repo, a.config)
    if a.extend:
        if a.decide or a.accept or a.narrow:
            print("--extend는 --decide·--accept·--narrow와 같이 쓰지 않는다", file=sys.stderr)
            return 2
        a.decide = a.extend
    if a.decide:
        return decide(repo, cfg, a)
    if a.accept:
        return accept(repo, cfg, a)
    if a.investigate:
        import ask
        rc_, lines_ = ask.launch(repo, cfg, a.investigate[0], a.investigate[1], [x for x in a.files.split(",") if x.strip()], a.minutes,
                               agent=a.agent, model=a.model, dry=a.dry_run)
        print("\n".join(lines_), file=sys.stderr if rc_ else sys.stdout)
        return rc_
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
    try:   # 잠금 밖에서: 워크트리 하나에 2~3초가 든다. 상태 커밋 뒤라 커밋에 섞이지 않는다
        extra += tick_sweep(repo, cfg, a.dry_run)
    except Exception as e:  # noqa: BLE001 — 정리가 깨져도 전이 결과는 이미 나왔다
        extra.append(f"[참고] 워크트리 정리를 돌리지 못했다({str(e)[:120]})")
    if not a.dry_run:      # 키트 새 판 확인·적용은 떨어져 나간 프로세스가 한다(때가 안 됐으면 파일 둘만 읽고 끝난다)
        import kit_update
        kit_update.kick(repo)
    try:
        extra += tick_binding(wr, a.dry_run)
    except Exception:  # noqa: BLE001 — 확인이 깨져도 전이 결과는 이미 나왔다
        pass
    for ln in extra:
        print(ln)
    try:
        auto, stall = tick_stall(repo, cfg, a.dry_run)
        for ln in auto:
            print(ln)
    except Exception as e:  # noqa: BLE001 — 점검이 깨져도 전이 결과는 이미 나왔다
        stall = [f"정지 점검을 돌리지 못했다({str(e)[:120]}) → python3 orchestration/tools/status.py --stall"]
    print("정지 점검: " + ("정상" if not stall else f"{len(stall)}줄"))
    for ln in stall:
        print(f"- {ln}")
    if flow("tick.mail", True):    # 새 메일을 한 건에 한 줄로(worker_done은 위에서 처리했다). orca orchestration check를 따로 부르지 않는다
        try:
            import mail
            ml, nd = mail.summary(repo, cfg, wr, peek=a.dry_run, skip_done=True)
            if ml:
                print(f"메일 {len(ml)}건(본문 전체: mail.py <msg_id>):")
                for ln in ml:
                    print(f"- {ln}")
        except Exception as e:  # noqa: BLE001
            print(f"메일 요약을 내지 못했다({str(e)[:100]}) → python3 orchestration/tools/mail.py")
    return 0


def tick_binding(wr, dry=False):
    """이 터미널이 어느 Run에도 묶이지 않았고 작업 Run을 쥔 살아 있는 터미널도 없으면 [판단] 한 줄. 스스로 묶지는 않는다:
    재기동은 마스터 쪽 묶음도 푼다 — 묶이지 않은 마스터가 tick을 돌려 작업 Run을 가져가면 매니저가 영영 메일을 받지 못한다.
    (매니저 터미널이 바뀐 뒤 작업 Run 알림이 닿지 않아 약 20시간 멈췄다, 현장)"""
    term = os.environ.get("ORCA_TERMINAL_HANDLE", "")
    if dry or not term:
        return []
    cur = orca(["orchestration", "run-current"])
    if not cur.get("ok") or (cur.get("result") or {}).get("runId"):
        return []      # 확인하지 못했거나, 작업 Run(또는 마스터 Run 같은 다른 Run)에 묶여 있다
    holder = str((((orca(["orchestration", "run-show", "--id", wr, "--full"]).get("result") or {}).get("run")) or {}).get("coordinator_handle") or "")
    if holder and holder != term:
        tl = orca(["terminal", "list", "--limit", "1000"])
        if not tl.get("ok") or holder in {str(t.get("handle")) for t in (tl.get("result") or {}).get("terminals") or []}:
            return []  # 다른 살아 있는 터미널(매니저)이 쥐고 있다
    return [f"[판단] 이 터미널({term})이 어느 Run에도 묶여 있지 않고, 작업 Run {wr}을 쥔 살아 있는 터미널도 없다 → "
            f"이 세션이 매니저라면: orca orchestration run-use --id {wr} (안 하면 워커 보고·배경 결과 알림이 오지 않아 매니저가 깨어나지 못한다). "
            f"마스터라면 마스터 Run에 다시 붙는다: kit.py bootstrap --step attach"]


def _run_advance(repo, cfg, wr, flow, max_age, lim, a, heads=None):
    mb = orca(["orchestration", "inbox", "--terminal", f"run:{wr}", "--limit", lim, "--full"])
    if not mb.get("ok"):
        print(f"메일함 조회 실패: {(mb.get('error') or {}).get('message')}", file=sys.stderr)
        return 1
    st = read_state(repo)
    done = set(st.get("processed") or [])
    order = []      # 이번에 처리한 메일(시각 순). 처리 기록은 이 순서로 잘라 남긴다
    try:   # 이미 판정한 검토 투입(실적 기록에 그 투입 ID가 있다): 같은 보고를 다시 판정하지 않는다
        judged = {r["did"] for r in store.feedback_rows(repo) if r.get("did")}
    except Exception:  # noqa: BLE001
        judged = set()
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
    try:
        import ask as ask_mod
        ask_dids = ask_mod.dispatches(repo)
    except Exception:  # noqa: BLE001
        ask_mod, ask_dids = None, set()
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

    carded = set()

    def note(tag, tid, text, **ev):
        out.append(f"[{tag}] {tid}: {text}")
        if not a.dry_run and tag != "건너뜀":
            kitlib.log_event(repo, "advance:" + tag, tid, text=text, **ev)
            if tid in tasks:      # 작업 상태 카드(orchestration/state/cards/<ID>.yaml): 매니저는 회차별 보고서를 따라 읽지 않고 이것만 본다
                try:
                    report.card_event(repo, tid, tag, text)
                    carded.add(tid)
                except Exception:  # noqa: BLE001 — 카드를 못 써도 전이는 계속한다
                    pass

    def card_of(tid, mode, r, p, did):
        """이 보고의 머리 칸을 읽어 카드에 반영하고, 본문 첫 줄에 형식이 없으면 머리 칸의 판정으로 채운다 → 머리 칸 | None."""
        rid = r["title"].split()[0] if mode == "review" else tid
        try:
            txt = report_text(repo, cfg, rid, p["report"], ws.get(did), branch="" if mode == "review" else str((tasks.get(tid) or {}).get("branch") or ""))
            h, why = report.parse_header(txt) if txt else (None, "unread")
        except Exception:  # noqa: BLE001
            h, why = None, "unread"
        if h:
            v = report.KO.get(h["verdict"])
            if mode == "review":
                if not p["verdict"] and v in ("통과", "차단"):
                    p["verdict"] = v
                fs = [f for f in h["findings"] if isinstance(f, dict)]
                if p["h"] is None:
                    p["h"] = sum(1 for f in fs if str(f.get("sev") or "").upper() == "H")
                if p["m"] is None:
                    p["m"] = sum(1 for f in fs if str(f.get("sev") or "").upper() == "M")
                if not p["categories"]:
                    p["categories"] = list(dict.fromkeys(str(f["family"]).strip() for f in fs if str(f.get("sev") or "").upper() == "H" and f.get("family")))
            elif not p["result"] and v in ("통과", "부분", "실패"):
                p["result"] = v
        if not a.dry_run:
            try:
                ev_ = p["report"] or str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", rid)
                report.card_report(repo, tid, {"new": "impl", "handoff": "impl"}.get(mode, mode), rid, p, h, why,
                                   ref=f"req/{rid}" if mode == "review" else str((tasks.get(tid) or {}).get("branch") or ""), path=ev_)
                carded.add(tid)
            except Exception:  # noqa: BLE001
                pass
        return h

    pending_gates = []
    waiting = [w for w in (st.get("waiting") or []) if isinstance(w, dict) and w.get("tid") and w.get("args")]
    try:   # 손으로 낸 보완·검토 투입이 자리 대기로 미뤄진 것(launch.py가 적어 둔다): 대기 목록에 합쳐 자리가 나면 낸다
        lw = [w for w in ((store.kv_get(repo, "launch_wait", {}) or {}).get("items") or []) if isinstance(w, dict) and w.get("tid") and w.get("args")]
        for w in lw:
            waiting[:] = [x for x in waiting if not (x["tid"] == w["tid"] and x["kind"] == w.get("kind"))] + [w]
        if lw and not a.dry_run:
            store.kv_set(repo, "launch_wait", {"items": []}, indent=1)
    except Exception:  # noqa: BLE001
        pass
    # 관문·사전 시험은 배경 줄(jobs.py)에 맡긴다: 이 실행은 기다리지 않고, 결과는 다음 실행이 받아 잇는다(flow.gate_background, 기본 켬)
    try:
        import jobs as jobs_mod
        bg = jobs_mod.enabled(cfg) and jobs_mod.jobs_dir(repo) is not None
    except Exception:  # noqa: BLE001 — 줄을 못 쓰면 예전처럼 이 실행 안에서 돌린다
        jobs_mod, bg = None, False
    try:
        un_ = jobs_mod.unsupported_note(cfg) if jobs_mod else ""
        if un_:
            out.append(f"[참고] {un_}")
    except Exception:  # noqa: BLE001
        pass
    deferred, job_keys = set(), set()
    caps = dict(st.get("caps") or {})

    def wait_for_seat(tid, kind, args, after, o, **ev):
        """투입이 '쓸 구독이 모두 동시 상한·한도'로 미뤄졌으면 대기 목록에 두고 True — 다음 실행이 다시 낸다.
        전에는 이 경우 상한을 넘겨 냈다(routing.overcommit). 기다리게 바꾸면서, 메일은 처리한 것으로 적히므로 다시 낼 자리를 여기에 남긴다."""
        if WAIT_MARK not in (o or ""):
            return False
        waiting[:] = [w for w in waiting if not (w["tid"] == tid and w["kind"] == kind)]
        waiting.append({"tid": tid, "kind": kind, "args": [str(x) for x in args], "after": after, "ts": now})
        note("참고", tid, f"{WAIT_KIND.get(kind, kind)} 투입 대기: 쓸 수 있는 구독이 모두 동시 상한·한도다 → 자리가 나면 다음 실행이 낸다(손으로 내지 않는다)", **ev)
        return True

    def flush_waiting():
        """대기 목록을 다시 낸다. 그사이 끝났거나 보류됐거나 누가 손으로 낸 것은 버린다."""
        keep, still = [], []
        cur = kitlib.all_tasks(repo, cfg)[1]
        for w in waiting:
            tid, kind = w["tid"], w["kind"]
            ct = cur.get(tid) or {}
            since = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(w.get("ts") or 0)))
            if not ct or str(ct.get("status", "")).lower() == "merged" or ct.get("hold") \
                    or any(x["kit_id"] == tid and x["mode"] == kind and str(x.get("ts") or "") > since for x in rows):
                continue
            if a.dry_run:
                out.append(f"[자동] {tid}: 대기하던 {WAIT_KIND.get(kind, kind)} 투입(dry-run)")
                keep.append(w)
                continue
            rc_, o_ = run_tool([str(T / "launch.sh"), *w["args"]], False)
            if rc_ == 0:
                if w.get("after"):
                    with kitlib.locked(repo):
                        store.set_status(repo, cfg, tid, w["after"])
                note("자동", tid, f"대기하던 {WAIT_KIND.get(kind, kind)} 투입(자리가 났다)")
            elif WAIT_MARK in (o_ or ""):
                keep.append(w)
                still.append(tid)
            else:
                note("판단", tid, f"대기하던 {WAIT_KIND.get(kind, kind)} 투입 실패 → failedStage 확인 뒤 tools/launch.sh {' '.join(w['args'])}: {launch_why(repo, tid, o_)}")
        waiting[:] = keep
        if still:
            out.append(f"[참고] 자리 대기 {len(still)}건({', '.join(still[:6])}{' …' if len(still) > 6 else ''}): 구독이 모두 동시 상한·한도 — 다음 실행에 다시 낸다")

    def gate_result(tid, lead, rc, o, **ev):
        last = o.splitlines()[-1] if o else "?"
        first = next((ln for ln in o.splitlines() if ln.startswith("관문 ")), last)
        if rc == 0:
            note("자동", tid, f"{lead} → 병합 관문 통과 · status merged: {last.split(': ', 1)[-1]}" if not a.dry_run else f"{lead} → 병합 관문(gate.py)", **ev)
        elif rc == RC_AFTER:
            m_ = re.search(r"(?m)^앞 작업: (\S+)\s*$", o or "")
            ids = [x for x in (m_.group(1).split(",") if m_ else []) if x]
            if ids and not a.dry_run:
                with kitlib.locked(repo):
                    ga = store.kv_get(repo, "gate_after", {}) or {}
                    ga[tid] = {"after": ids, "lead": lead, "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
                    store.kv_set(repo, "gate_after", ga, indent=1)
            if ids:
                note("자동", tid, f"{lead} → 앞 작업 대기: {', '.join(ids)}의 병합되지 않은 커밋을 품고 있다 → 그 작업이 병합되면 관문을 다시 세운다(손으로 보류를 걸지 않는다)", **ev)
            else:
                note("판단", tid, f"{lead} → 병합 관문에서 멈춤(rc {rc}, 앞 작업을 읽지 못했다): {first}", **ev)
        else:
            note("판단", tid, f"{lead} → 병합 관문에서 멈춤(통합 브랜치는 그대로, rc {rc}) → 원인을 보고 보완·재실행(tools/gate.py {tid}): {first}", **ev)

    def run_gate(tid, lead, **ev):
        if bg and not a.dry_run:
            _, new = jobs_mod.enqueue(repo, "gate", tid, lead=lead, ev=ev)
            if new:
                note("자동", tid, f"{lead} → 병합 관문을 배경에 맡겼다(끝나면 다음 바퀴가 결과를 받는다. 손으로 다시 돌리지 않는다)", **ev)
            return
        kitlib.run_phase(repo, f"관문 {tid}")
        try:
            rc, o = run_tool([sys.executable, str(T / "gate.py"), tid], a.dry_run)
        finally:
            kitlib.run_phase(repo, "")
        gate_result(tid, lead, rc, o, **ev)

    def pretest_run(tid, mid, did):
        """사전 시험의 (rc, 출력) | None(배경에서 도는 중·방금 맡겼다: 이 메일은 처리한 것으로 적지 않고 다음 실행이 다시 본다)."""
        if not bg:
            kitlib.run_phase(repo, f"사전 시험 {tid}")
            try:
                return run_tool([sys.executable, str(T / "gate.py"), "--check", tid], False)
            finally:
                kitlib.run_phase(repo, "")
        key = jobs_mod.key_of("check", tid, did)
        if jobs_mod.pending(repo, "gate", tid):      # 병합 관문이 이미 줄에 있다(--accept 등): 전체 시험은 그 관문이 돌린다 → 사전 시험을 또 세우지 않는다
            note("참고", tid, "병합 관문이 이미 배경 줄에 있다 → 사전 시험·검토를 내지 않는다(관문 결과가 잇는다)", message=mid, did=did)
            return GATE_QUEUED
        job_keys.add(key)
        j = jobs_mod.take(repo, key)
        if j:
            return int(j.get("rc") or 0), j.get("out") or ""
        _, new = jobs_mod.enqueue(repo, "check", tid, did=did, mid=mid)
        if new:
            note("자동", tid, "구현 통과 → 사전 시험을 배경에 맡겼다(끝나면 다음 바퀴가 결과를 받아 검토를 낸다)", message=mid, did=did)
        return None

    def approval_of(tid):
        try:
            return approval.check(repo, cfg, kitlib.all_tasks(repo, cfg)[1], tid)
        except RuntimeError:      # 로컬과 원격이 갈라졌다: 관문이 제 이유로 멈춘다
            return {}

    def approve(tid, t_, did, hd):
        """검토 통과를 그 검토가 본 커밋에 묶는다(approval.py). 커밋을 알 수 없으면 적지 않는다(관문이 '견주지 못했다'고 적고 진행한다)."""
        if a.dry_run:
            return
        try:
            s_, d_ = (approval.tip(repo, kitlib.git_remote(cfg), str(t_.get(k) or "")) for k in ("branch", "base"))
        except RuntimeError:
            s_ = d_ = ""
        approval.revoke(repo, tid)      # 앞 회차의 승인은 끝났다
        sha = approval.reviewed_commit(repo, tid, did, (hd or {}).get("target"), s_, d_)
        if sha:
            approval.record(repo, tid, sha, "review", did=did)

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
        hr = held_reason(tid)
        if hr:   # 보류된 작업은 관문에 세우지 않는다(검토·보완 투입과 같은 규칙). 현장: '선행 관문 뒤에 병합'으로 묶어 둔 작업이 다음 바퀴에 같이 병합될 뻔했다
            note("판단", tid, f"{lead} → 보류 중(hold: {hr})이라 병합 관문을 내지 않았다. 보류를 풀고 "
                 f"python3 orchestration/tools/jobs.py --requeue {tid} gate (또는 orchestration/tools/gate.py {tid})", **ev)
            return True
        ap_ = {} if a.dry_run else approval_of(tid)
        if ap_.get("stop"):      # 줄에 세우기 전에 본다: 한 시간을 기다린 관문이 이 까닭으로 멈추지 않게
            note("판단", tid, f"{lead} → 병합 관문을 내지 않았다: {ap_['why']} → {approval.ways(tid)}", **ev)
            return True
        pending_gates.append((tid, lead, ev))
        return True

    def round_capped(tid, p, mid, did, n_rv, cap_n):
        """검토 회차 상한: 보완을 더 내지 않는다. hold로 묶고 조사 워커에게 묻고(같은 계열인가·실제 호출자에서 닿는가), 답이 오면 마스터에 선택지를 올린다."""
        reason = f"{CAP_HOLD}: 검토 {n_rv}회(상한 {cap_n})"
        if a.dry_run:
            note("판단", tid, f"{reason} → 보완을 내지 않고 hold · 조사 워커 · 마스터 질문(한계를 적고 병합 | 보장 축소 | 지정한 지적만 한 회차 더)(dry-run)", message=mid, did=did)
            return
        with kitlib.locked(repo):
            store.update_task(repo, cfg, tid, {"hold": reason})
        info = {"n": n_rv, "cap": cap_n, "ts": now, "q": 0, "asked": 0}
        cats = ", ".join(p["categories"]) or "?"
        try:
            fs = [f"{f.get('id')} {str(f.get('one') or '')[:45]}" for f in ((report.read_card(repo, tid) or {}).get("open") or []) if isinstance(f, dict)][:5]
        except Exception:  # noqa: BLE001
            fs = []
        if kitlib.agent_lang(cfg) == "en":
            q = (f"Review blocked {n_rv} times (families: {cats})." + (" Open findings: " + "; ".join(fs) + "." if fs else "")
                 + " (1) Same family as earlier rounds or new cases? (2) Can real callers reach the flagged inputs/paths? "
                 "(3) Classify each open finding: purpose (the task's own purpose) | new (newly reachable defect) | carried (existed before this task). "
                 "Start with 'same family|new cases' and 'reachable|not reachable'; end with 'class: H1=purpose, M1=new, M3=carried'.")
        else:
            q = (f"검토가 {n_rv}회 차단했다(계열 {cats})." + (" 남은 지적: " + "; ".join(fs) + "." if fs else "")
                 + " (1) 앞 회차와 같은 계열의 또 다른 경우인가, 새 결함인가 (2) 지적된 입력·경로가 실제 호출자에서 닿는가 "
                 "(3) 남은 지적마다 분류한다: 목적(이 작업의 목적 자체) | 새 경우(실제로 닿는 새 결함) | 이월(이 작업 전부터 있던 것). "
                 "답 첫머리에 '같은 계열|새 경우' · '닿음|안 닿음', 답 끝에 '분류: H1=목적, M1=새 경우, M3=이월'을 적는다.")
        tail = ""
        try:
            import ask
            if len(q) > ask.MAX_Q:      # 길면 지적은 ID만 싣는다(분류를 묻는 끝 문장이 잘리지 않게)
                q = q.replace("; ".join(fs), ", ".join(x.split()[0] for x in fs))
            rc_, lines_ = ask.launch(repo, cfg, tid, q[:ask.MAX_Q])
            if rc_ == 0:
                mine = [x for x in ask.runs_of(ask.state(repo)) if x.get("tid") == tid]
                info["q"] = max([int(x.get("n") or 0) for x in mine] or [0])
                tail = f"조사 워커(q{info['q']})에게 물었다: 같은 계열인가 · 실제 호출자에서 닿는가. 답이 오면 마스터에 선택지를 올린다(자동)"
            else:
                tail = f"조사 워커를 내지 못했다({' '.join(lines_)[:120]}) · "
        except Exception as e:  # noqa: BLE001
            tail = f"조사 워커를 내지 못했다({str(e)[:100]}) · "
        if not info["q"]:
            tail += cap_question(repo, cfg, tid, info)
            info["asked"] = now
        caps[tid] = info
        note("판단", tid, f"{reason} → 보완을 더 내지 않고 hold로 묶었다. {tail}", message=mid, did=did, cap=cap_n)

    def cap_followup():
        """회차 상한 기록 정리: 끝났거나 보류가 풀린 것은 내린다. 조사 답이 끝내 오지 않으면(상한의 세 배·30분) 답 없이 마스터에 올린다."""
        cur = kitlib.all_tasks(repo, cfg)[1]
        for tid_, info in list(caps.items()):
            ct = cur.get(tid_) or {}
            if not ct or str(ct.get("status", "")).lower() == "merged" or not str(ct.get("hold") or "").startswith(CAP_HOLD):
                caps.pop(tid_, None)
                continue
            am = kitlib.cfg_get(cfg, "flow.ask.minutes", 10)
            late = max(30.0, float(10 if am in (None, "") else am) * 3) * 60
            if not info.get("asked") and now - float(info.get("ts") or now) > late and not a.dry_run:
                info["asked"] = now
                note("판단", tid_, f"{CAP_HOLD}: 조사 답이 오지 않았다 → " + cap_question(repo, cfg, tid_, info))

    def held_reason(tid):
        """지금 tasks.yaml에 적힌 보류 사유(없으면 빈 문자열). 이 실행을 시작한 뒤에 걸린 보류도 본다."""
        try:
            cur = kitlib.all_tasks(repo, cfg)[1].get(tid) or {}
        except Exception:  # noqa: BLE001
            cur = tasks.get(tid) or {}
        return str(cur.get("hold") or "").strip()

    def light_of(tid):
        """가벼운 작업 판정(tools/light.py) → {kind, why, sha, reviewed}. 못 보면 kind None."""
        t_ = tasks.get(tid) or {}
        out = {"kind": None, "why": "", "sha": "", "reviewed": False}
        if not kitlib.is_gate_target(t_, cfg):
            return out
        try:
            import light
            rem = kitlib.git_remote(cfg)
            s_, d_ = approval.tip(repo, rem, str(t_.get("branch") or "")), approval.tip(repo, rem, str(t_.get("base") or ""))
            if not s_ or not d_:
                return out
            rv = any(x["kit_id"] == tid and x["mode"] == "review" and x["did"] not in dead for x in rows)
            r = light.classify(repo, cfg, t_, d_, s_, reviewed=rv)
            return dict(out, kind=r["kind"], why=r["why"], sha=s_, reviewed=rv)
        except Exception as e:  # noqa: BLE001 — 판정을 못 하면 지금 절차대로(검토)
            return dict(out, why=f"가벼운 작업 판정 실패: {str(e)[:120]}")

    def light_go(tid, lt, mid, did):
        """가벼운 작업이 검토 없이 관문으로 가는가 → True면 처리했다. 승인은 판정한 그 커밋에 묶는다(그 뒤의 코드 커밋은 관문이 멈춘다)."""
        import light
        if not lt["kind"] or not (light.skips_review(cfg, lt["kind"]) or (lt["kind"] == "tool" and lt["reviewed"])):
            return False
        name = light.NAMES[lt["kind"]] + (" · 좁은 검토 뒤 보완" if lt["kind"] == "tool" and lt["reviewed"] else "")
        if a.dry_run:
            note("자동", tid, f"구현 통과 → 가벼운 작업({name}: {lt['why']}) → 검토·사전 시험 없이 병합 관문", message=mid, did=did)
            return True
        approval.record(repo, tid, lt["sha"], "light", did=did or "", why=f"{name}: {lt['why']}")
        if not gate(tid, f"구현 통과(가벼운 작업 — {name}: {lt['why']})", message=mid, did=did):
            note("판단", tid, f"구현 통과 → 가벼운 작업({name}: {lt['why']})이라 검토 없이 간다: 병합 관문(tools/gate.py {tid})", message=mid, did=did)
        return True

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
        got = pretest_run(tid, mid, did)
        if got is None:
            deferred.add(mid)
            return True
        rc, o = got
        if rc == GATE_QUEUED[0]:
            return True
        if rc == 0:
            return False
        first = next((ln for ln in o.splitlines() if ln.startswith("사전 시험 ")), o.splitlines()[-1] if o else "?")
        if rc == 5:
            # 통합 브랜치 단독으로도 같은 단계가 떨어진다: 구현 탓이 아니다 → 실적에 적지 않고 보완도 내지 않는다. 깨진 기준 위에서는 검토도 내지 않는다
            note("판단", tid, f"통합 브랜치({t_.get('base')})가 원래 깨져 있다(구현 실패로 적지 않음) → 통합 브랜치를 먼저 고친 뒤 "
                 f"tools/advance.py --message {mid}로 다시 처리한다. 그동안 검토는 내지 않는다: {first}", message=mid, did=did)
            return True
        if rc == 6:
            # 시험은 모두 통과했다고 요약했는데 종료 코드가 0이 아니다(두 번): 시험 명령·감싼 도구·환경 문제다 → 실적에 적지 않고 보완도 내지 않는다
            note("판단", tid, f"사전 시험의 요약은 실패 0인데 종료 코드가 0이 아니다(두 번, 구현 실패로 적지 않음) → 시험 명령·감싼 스크립트를 고친 뒤 "
                 f"tools/advance.py --message {mid}로 다시 처리한다(원인은 --investigate로 묻는다). 그동안 검토는 내지 않는다: {first}", message=mid, did=did)
            return True
        if rc not in (1, 3):   # 시험을 돌리지 못했다(브랜치 없음·hold 등) → 막지 않고 검토로
            note("참고", tid, f"사전 시험을 돌리지 못해 건너뛴다(rc {rc}): {first}")
            return False
        kind = "통합 브랜치와 충돌" if rc == 3 else "사전 시험 실패"
        crc = re.search(r"실패\(rc (-?\d+)", first)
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
        if rc == 1 and crc and not 0 <= int(crc.group(1)) <= 128:
            # 신호로 끝났다(손으로 멈춤·메모리 부족): 시험 결과가 아니다 → 실적에 적지 않고 보완도 내지 않는다
            note("판단", tid, f"사전 시험이 도중에 멈췄다(구현 실패로 적지 않음) → python3 orchestration/tools/jobs.py --requeue {tid} check 로 다시 세운다. "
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
        elif not wait_for_seat(tid, "retry", ["--retry", nf.relative_to(repo), "--suffix", sfx, tid], "running", o2, message=mid, did=did):
            note("판단", tid, f"{kind}인데 보완 투입도 실패 → failedStage 확인 뒤 tools/launch.sh --retry {nf.relative_to(repo)} --suffix {sfx} {tid}: "
                 f"{launch_why(repo, tid, o2)}", message=mid, did=did)
        return True

    if jobs_mod is not None:      # 배경에서 끝난 병합 관문의 결과(통과 → merged 알림, 멈춤 → [판단])
        try:
            for j in jobs_mod.take_done(repo, "gate", pop=not a.dry_run):
                meta = j.get("meta") or {}
                if a.dry_run:
                    out.append(f"[자동] {j['tid']}: 배경 병합 관문 결과가 와 있다(rc {j.get('rc')}, dry-run: 받지 않음)")
                else:
                    gate_result(j["tid"], str(meta.get("lead") or "배경 병합 관문"), int(j.get("rc") or 0), j.get("out") or "", **(meta.get("ev") or {}))
        except Exception as e:  # noqa: BLE001
            out.append(f"[참고] 배경 작업 줄을 읽지 못했다({str(e)[:120]}) → python3 orchestration/tools/jobs.py")
        try:      # 통합 시험(v0.38, inttest.py)의 결과: 떨어지면 [판단] — 원인 반영을 되돌리거나 보완 작업을 낸다
            for j in jobs_mod.take_done(repo, "full", pop=not a.dry_run):
                b_, rc_, o_ = j["tid"], int(j.get("rc") or 0), (j.get("out") or "").strip()
                if rc_ == 0:
                    out.append(f"[자동] {b_}: 통합 시험 통과 — " + (o_.splitlines()[-1] if o_ else ""))
                elif "실행 환경 불일치" in o_:   # 구현 탓이 아니다: 반영을 의심하게 하지 않는다(KF-26)
                    note("판단", b_, "통합 시험 중단 — 실행 환경 불일치(구현 탓 아님). 환경을 다시 띄운 뒤 통합 시험을 다시 세운다\n"
                         + "\n".join(o_.splitlines()[-6:]))
                else:
                    note("판단", b_, f"통합 시험 실패(rc {rc_}) — 통합 브랜치에 작업끼리 만나 깨진 것이 들어왔다. 아래 '그 사이 들어온 반영'에서 원인을 찾아 "
                                    f"되돌리거나 보완 작업을 낸다(main에는 올라가지 않는다: 모듈 게이트가 gate.py --full로 막는다)\n"
                         + "\n".join(o_.splitlines()[-18:]))
        except Exception as e:  # noqa: BLE001
            out.append(f"[참고] 통합 시험 결과를 읽지 못했다({str(e)[:120]})")
    if not a.message:      # 앞 작업 대기(rc 9): 앞 작업이 모두 병합됐으면 관문을 다시 세운다
        try:
            ga = store.kv_get(repo, "gate_after", {}) or {}
        except Exception:  # noqa: BLE001
            ga = {}
        if ga:
            cur_ = kitlib.all_tasks(repo, cfg)[1]
            done_, go_ = [], []
            for x, v in ga.items():
                st_ = str((cur_.get(x) or {}).get("status", "")).lower()
                if x not in cur_ or st_ in ("merged", "done", "closed", "dropped", "cancelled"):
                    done_.append(x)
                elif all(str((cur_.get(y) or {}).get("status", "merged")).lower() in ("merged", "done", "closed", "dropped", "cancelled") for y in v.get("after") or []):
                    go_.append(x)
            if (done_ or go_) and not a.dry_run:
                with kitlib.locked(repo):
                    g2 = store.kv_get(repo, "gate_after", {}) or {}
                    for x in done_ + go_:
                        g2.pop(x, None)
                    store.kv_set(repo, "gate_after", g2, indent=1)
            for x in go_:
                gate(x, f"앞 작업({', '.join(ga[x].get('after') or [])}) 병합 뒤")
    if waiting and not a.message:
        flush_waiting()
    if caps:
        cap_followup()
    cap_s = flow("tick.max_minutes", 5)
    cap_s = float(5 if cap_s in (None, "") else cap_s) * 60
    cut = 0
    # 보낸 순서대로: --full 목록에는 createdAt이 없어(created_at·sequence) 전에는 메일 ID 순(무작위)으로 처리됐다
    for m in sorted(msgs, key=lambda x: (kitlib.msg_epoch(x), x.get("sequence") or 0, str(x.get("id")))):
        mid = m.get("id")
        if mid in done and not a.message:
            continue
        if cut or (cap_s and not a.message and time.time() - getattr(a, "t0", now) > cap_s):
            cut += 1      # 한 실행이 너무 길어졌다: 남은 보고는 처리했다고 적지 않고 다음 실행에 넘긴다(투입·커밋·정지 점검이 뒤에 밀리지 않게)
            continue
        pl = kitlib.msg_payload(m)
        did = pl.get("dispatchId")
        r = by_did.get(did)
        ts = kitlib.msg_epoch(m)   # created_at(ISO)·createdAt(숫자). 못 읽으면 0 → 나이 검사만 건너뛴다
        mark = lambda: (done.add(mid), order.append(mid))  # noqa: E731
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
        if did and did in ask_dids:
            # 조사 워커의 답: 작업 전이가 아니다. 답 한 줄을 카드에 적고 매니저에게 보인다(근거는 파일로)
            if a.dry_run:
                out.append(f"[판단] {did}: 조사 답이 왔다(dry-run: 적지 않음)")
                continue
            got = ask_mod.answer(repo, did, m.get("body"), failed=str(pl.get("outcome") or "").lower() == "failed")
            if got:
                rec_, ans_, rel_ = got
                ci = caps.get(rec_["tid"]) or {}
                if ci and int(ci.get("q") or 0) == int(rec_["n"]) and not ci.get("asked"):
                    ci["asked"] = now
                    out.append(f"[판단] {rec_['tid']}: {CAP_HOLD} 조사 답(q{rec_['n']}): {ans_}" + (f" · 근거 {rel_}" if rel_ else "")
                               + " → " + cap_question(repo, cfg, rec_["tid"], ci, ans_, rel_))
                else:
                    out.append(f"[판단] {rec_['tid']}: 조사 답(q{rec_['n']}): {ans_}" + (f" · 근거 {rel_}" if rel_ else "")
                               + " → 이 답으로 정한다(--decide · 보완 · 마스터 질문). 코드를 직접 확인하지 않는다")
                carded.add(rec_["tid"])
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
        hd = card_of(tid, mode, r, p, did)
        stat = str(t.get("status", "")).lower()
        if mode == "review" and did in judged and not a.message:
            note("건너뜀", tid, f"이 검토 보고({did})는 이미 판정했다(실적 기록에 있다) — 다시 처리하려면 advance.py --message {mid}")
            mark()
            continue
        if mode == "review":
            if stat != "review":
                note("건너뜀", tid, f"검토 보고인데 작업 status가 {stat or '?'}(review 아님)")
                mark()
                continue
            if p["verdict"] == "통과":
                verdict = "minor" if (p["m"] or 0) > 0 else "pass"
                rc, o = run_tool([sys.executable, str(T / "models.py"), "feedback", tid, verdict, "--dispatch", did, "--note", f"advance: 검토 {r['title']} 통과"], a.dry_run)
                approve(tid, t, did, hd)
                if not gate(tid, f"검토 통과(실적 {verdict})", message=mid, did=did, verdict=verdict):
                    note("판단", tid, f"검토 통과(실적 {verdict}) → 병합 관문(tools/gate.py {tid} — build → 전체 시험 → 반영을 한 번에. flow.auto_gate를 켜면 자동)",
                         message=mid, did=did, verdict=verdict)
            elif p["verdict"] == "차단":
                if not a.dry_run:
                    approval.revoke(repo, tid)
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
                n_rv = sum(1 for x in rows if x["kit_id"] == tid and x["mode"] == "review" and x["did"] not in dead)
                cap_n = round_cap(cfg, t, tid)
                if cap_n and n_rv >= cap_n:
                    round_capped(tid, p, mid, did, n_rv, cap_n)
                elif flag and flag[1] == "범위 결정 필요":
                    reason = f"범위 결정 필요: 계열 {flag[3]} {flag[2]}회 연속(advance)"
                    if not a.dry_run:
                        with kitlib.locked(repo):
                            store.update_task(repo, cfg, tid, {"hold": reason})
                    if str(kitlib.cfg_get(cfg, "review.scope_decide", "manager") or "manager").lower() == "master":
                        how = "보완을 또 내지 말고 범위 선택지(축소·기본 차단·범위 밖)를 마스터에 올린다(procedures/review.md 3)"
                    else:
                        how = "보완을 또 내지 않는다. " + SCOPE_RULE.format(tid=tid)
                    note("판단", tid, f"{reason} → hold로 묶었다. {how}", message=mid, did=did, category=flag[3])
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
                        elif not wait_for_seat(tid, "retry", ["--retry", nf.relative_to(repo), "--suffix", sfx, tid], "running", o, message=mid, did=did):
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
        elif (p["result"] == "통과" and str(p["outcome"] or "succeeded") != "failed") or (jobs_mod is not None and bg and jobs_mod.by_hand(repo, tid, did)):
            # 뒤쪽: '부분' 보고인데 매니저가 jobs.py --requeue <ID> check로 전체 시험을 맡겼다 → 그 결과로 잇는다(같은 [판단]을 되풀이하지 않는다)
            if t.get("review") is False or not flow("auto_review", True):
                if not gate(tid, "구현 통과(검토 없는 작업)", message=mid, did=did):
                    note("판단", tid, f"구현 통과 → 검토 없이 가는 작업(review: false 또는 flow.auto_review 꺼짐): 병합 관문(tools/gate.py {tid})", message=mid, did=did)
            elif held_reason(tid):
                note("판단", tid, f"구현 통과 → 보류 중(hold: {held_reason(tid)})이라 검토를 내지 않았다. 보류를 풀고 tools/launch.sh --review {tid}", message=mid, did=did)
            elif light_go(tid, lt := light_of(tid), mid, did):
                pass   # 가벼운 작업: 검토·사전 시험 없이 병합 관문(light.py)
            elif not lt["kind"] and pretest_blocks(tid, r, mid, did):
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
                    note("자동", tid, ("구현 통과" if p["result"] == "통과" else "부분 보고 · 손으로 세운 사전 시험 통과") + " → status review · 검토 투입" + (f" {prior + 1}회차" if prior else ""), message=mid, did=did)
                elif fresh:
                    note("판단", tid, f"구현 통과 → 검토 워커({fresh[-1]['did']})는 떴지만 launch가 실패로 끝났다(status review) → 워커 상태 확인: {why}",
                         message=mid, did=did)
                elif not wait_for_seat(tid, "review", args[1:], "review", o, message=mid, did=did):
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
        if mid not in deferred:
            mark()
    if cut:
        out.append(f"[참고] 이번 실행이 {cap_s / 60:g}분을 넘겨 남은 보고 {cut}건은 다음 실행이 처리한다(flow.tick.max_minutes)")
    if pending_gates:
        if len(pending_gates) > 1:
            import gate as gate_mod
            order = gate_mod.plan_order(repo, cfg, kitlib.all_tasks(repo, cfg)[1], [x[0] for x in pending_gates])["order"]
            rank = {tid: idx for idx, tid in enumerate(order)}
            pending_gates.sort(key=lambda x: rank.get(x[0], 999))
        cap_ = kitlib.gate_batch(cfg)
        lanes_ = {}
        for item in pending_gates:      # 같은 통합 브랜치로 가는 관문은 묶어서 한 번에(KF-100). 배경 줄이 있으면 줄이 묶는다
            lanes_.setdefault(str((kitlib.all_tasks(repo, cfg)[1].get(item[0]) or {}).get("base") or "?"), []).append(item)
        for base_, items in lanes_.items():
            groups = [items[i:i + cap_] for i in range(0, len(items), cap_)] if cap_ >= 2 and not bg and not a.dry_run and base_ != "?" else [[x] for x in items]
            for grp in groups:
                if len(grp) < 2:
                    run_gate(*grp[0][:2], **grp[0][2])
                    continue
                ids_ = [x[0] for x in grp]
                od = kitlib.slots_dir(repo).parent / "gate" / f"emit-{os.getpid()}-{int(time.time())}"
                kitlib.run_phase(repo, f"묶음 관문 {'+'.join(ids_)}")
                try:
                    rc_, o_ = run_tool([sys.executable, str(T / "gate.py"), "--batch", "--emit-dir", str(od)] + ids_, False)
                finally:
                    kitlib.run_phase(repo, "")
                for tid_, lead_, ev_ in grp:
                    try:
                        r_ = int((od / f"{tid_}.rc").read_text(encoding="utf-8").strip())
                        t_ = (od / f"{tid_}.out").read_text(encoding="utf-8")
                    except (OSError, ValueError):
                        r_, t_ = 2, f"관문 중단({tid_}): 묶음 관문이 이 작업의 결과를 남기지 못했다(rc {rc_}): " + " / ".join((o_ or "").splitlines()[-3:])
                    gate_result(tid_, lead_ + f" · 묶음({', '.join(x for x in ids_ if x != tid_)}와 함께)", r_, t_, **ev_)
                shutil.rmtree(od, ignore_errors=True)
    if aged:   # 조용히 버리지 않는다(한 번만 나온다: 처리한 것으로 적어 둔다)
        out.append(f"[참고] {max_age / 3600:.0f}시간 넘은 메일 {len(aged)}건은 건너뛰었다({'처음 실행' if not last_run else '지난 실행 전에 온 것'}"
                   f": {', '.join(map(str, aged[:5]))}{' …' if len(aged) > 5 else ''}) — 처리하려면 advance.py --message <메일 ID>")
    if carded and not a.dry_run:   # 카드의 status·hold·회차 수를 전이가 끝난 지금 값으로 맞춘다
        try:
            cur_, rows_ = kitlib.all_tasks(repo, cfg)[1], routing.read_dispatch(repo, set(tasks))
            for tid_ in sorted(carded):
                n_ = lambda md: sum(1 for x in rows_ if x["kit_id"] == tid_ and x["mode"] in md and x["did"] not in dead)  # noqa: E731
                report.card_sync(repo, tid_, cur_.get(tid_) or {}, {"impl": n_(("new", "handoff")), "retry": n_(("retry",)), "review": n_(("review",))})
        except Exception:  # noqa: BLE001
            pass
    if jobs_mod is not None:
        try:
            if not a.dry_run:
                if bg and not a.message and not cut and not a.since:
                    jobs_mod.prune(repo, job_keys)
                    try:      # 통합 시험 세우기(v0.38): 관문이 바뀐 모듈의 시험만 도는 통합 브랜치의 끝을 주기적으로 전체 시험한다
                        import inttest
                        from approval import tip as tip_of
                        for b_ in inttest.branches(repo, cfg, kitlib.all_tasks(repo, cfg)[1]):
                            if jobs_mod.pending(repo, "full", b_):
                                continue
                            try:
                                tip_ = tip_of(repo, kitlib.git_remote(cfg), b_)
                            except Exception:  # noqa: BLE001 — 브랜치가 없다
                                continue
                            why_ = inttest.due(repo, cfg, b_, tip_)
                            if why_:
                                _, new_ = jobs_mod.enqueue(repo, "full", b_, why=why_)
                                if new_:
                                    out.append(f"[자동] {b_}: 통합 시험을 배경 줄에 세웠다({why_})")
                    except Exception as e:  # noqa: BLE001
                        out.append(f"[참고] 통합 시험을 세우지 못했다({str(e)[:120]})")
                jobs_mod.ensure_runner(repo)
            jb = jobs_mod.brief(jobs_mod.snapshot(repo))
            if jb:
                out.append(f"[참고] 배경 작업: {jb} — 끝나면 메일이 온다. 그때 --tick이 결과를 받는다(기다리며 손으로 돌리지 않는다)")
        except Exception as e:  # noqa: BLE001
            out.append(f"[참고] 배경 작업 줄을 다루지 못했다({str(e)[:120]}) → python3 orchestration/tools/jobs.py")
    if not a.dry_run:
        done -= deferred
        # 처리한 순서대로 남기고 오래된 것부터 버린다. 전에는 ID를 글자 순으로 정렬해 뒤 1000개만 남겨, 글자 순으로 앞인 메일(ID는 무작위다)이
        # 처리 기록에서 빠지고 바퀴마다 다시 처리됐다(현장: 같은 검토 차단으로 회차 상한 보류·조사 워커·마스터 질문이 2분마다 되풀이)
        prev = [x for x in (st.get("processed") or []) if isinstance(x, str) and x in done]
        seen_ = set(prev)
        new_ = [x for x in dict.fromkeys(order) if x in done and x not in seen_]
        rest_ = sorted(done - seen_ - set(new_))
        st["processed"] = (prev + rest_ + new_)[-max(2000, 4 * int(lim)):]
        st["last_run"] = now
        st["waiting"] = waiting
        st["caps"] = caps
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
    sys.exit(kitlib.guarded_main(main, "advance", wait=20, busy_rc=0))
