#!/usr/bin/env python3
"""메일함 대기 루프: 상주 매니저 세션 없이 정해진 전이를 돌리고, 판단이 필요한 것만 짧은 새 세션에 넘긴다.

  orchestration/tools/drive.py [--create-run]   # Orca 터미널(일반 셸)에서 띄워 둔다. 모든 작업이 merged면 끝난다
                                                # (Run은 만든 터미널에 묶인다 — 다른 터미널에서 대신 만들 수 없다)
  orchestration/tools/drive.py --once     # 한 바퀴만(기다리지 않는다)
  orchestration/tools/drive.py --dry-run  # 한 바퀴, 무엇을 할지만

한 바퀴: 메일함 읽기 → advance.py(구현 통과→검토, 검토 차단→보완, 검토 통과→병합 관문) → 투입 가능한 작업 투입(drive.auto_launch)
→ '[판단]' 줄과 워커 질문·escalation을 모아 판단 세션 하나를 띄움(templates/judge-spec.md, 한 번에 하나) → 상태 변경 커밋
→ `orca orchestration check --wait`로 다음 메일까지 잔다(토큰을 쓰지 않는다).

왜: 상주 매니저는 메일마다 큰 문맥으로 깨어난다(벤치에서 토큰의 52%, 현장에서 상주 세션이 81% — DESIGN-NOTES 13.2).
판단 세션은 매번 새 문맥이라 상태는 전부 파일에 있어야 한다: tasks.yaml · state/events.jsonl · state/issues.md · state/drive.json.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

T = Path(__file__).resolve().parent
sys.path.insert(0, str(T))
import kitlib  # noqa: E402
import routing  # noqa: E402


def orca(args, timeout=60):
    cli = os.environ.get("ORCA_CLI_COMMAND") or "orca"
    try:
        p = subprocess.run([cli, *args, "--json"], capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        try:
            return json.loads(out or "{}")          # 여러 줄로 찍히는 JSON
        except json.JSONDecodeError:
            return json.loads(out.splitlines()[-1])  # 앞에 다른 줄이 섞인 경우 마지막 줄
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError) as e:
        return {"ok": False, "error": {"message": str(e)[:200]}}


def run(args, cwd):
    p = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def state_path(repo):
    return routing.state_dir(repo) / "drive.json"


def read_state(repo):
    try:
        st = json.loads(state_path(repo).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    for k, v in (("seen", []), ("pending", []), ("judges", []), ("active", None), ("n", 0), ("done_sent", False)):
        st.setdefault(k, v)
    return st


def write_state(repo, st):
    st["seen"], st["judges"] = st["seen"][-2000:], st["judges"][-500:]
    p = state_path(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def tick(repo, cfg, dry=False, log=print):
    """한 바퀴. 반환: 'done'(모든 작업 merged, 남은 일 없음) | 'idle' | 'busy'."""
    dc = lambda k, d: kitlib.cfg_get(cfg, f"drive.{k}", d)  # noqa: E731
    wr = kitlib.cfg_get(cfg, "orca.work_run", "")
    mr = kitlib.cfg_get(cfg, "orca.master_run", "")
    st = read_state(repo)
    seen, acted = set(st["seen"]), False
    mb = orca(["orchestration", "inbox", "--terminal", f"run:{wr}", "--limit", "100", "--full"])
    msgs = (mb.get("result") or {}).get("messages") or [] if mb.get("ok") else []
    if not mb.get("ok"):
        log(f"메일함 조회 실패: {(mb.get('error') or {}).get('message')}")
    # 1) 판단 세션의 보고·질문
    for m in msgs:
        mid, did = m.get("id"), kitlib.msg_payload(m).get("dispatchId")
        if mid in seen or did not in st["judges"]:
            continue
        seen.add(mid)
        first = str(m.get("body") or "").strip().splitlines()[0:1]
        if m.get("type") == "worker_done":
            log(f"[판단 세션 끝] {did}: {first[0][:200] if first else ''}")
            if st["active"] == did:
                st["active"] = None
            if not dry:
                kitlib.log_event(repo, "judge:done", "", did=did, text=first[0][:300] if first else "")
        elif m.get("type") in ("question", "escalation") and mr and not dry:   # 판단 세션은 묻지 않는다 — 온 것은 마스터로 넘긴다
            orca(["orchestration", "send", "--to", f"run:{mr}", "--type", "escalation", "--subject", f"판단 세션 {did}: {m.get('subject', '')}"[:120],
                  "--body", str(m.get("body") or "")[:1500]])
            if st["active"] == did and "ended its turn" in str(m.get("body") or ""):
                st["active"] = None
    # 1-1) 판단 세션이 남긴 투입 요청(워커는 Run에 워커를 띄울 수 없다 — 요청 파일에 적으면 여기서 낸다)
    rq = routing.state_dir(repo) / "drive" / "requests.jsonl"
    if rq.is_file() and not st["active"] and not dry:
        reqs = [ln for ln in rq.read_text(encoding="utf-8").splitlines() if ln.strip()]
        rq.unlink()
        for ln in reqs:
            try:
                args = [str(x) for x in json.loads(ln)["launch"]]
            except (ValueError, KeyError, TypeError):
                log(f"투입 요청을 읽지 못했다: {ln[:120]}")
                continue
            rc, o = run([str(T / "launch.sh"), *args], repo)
            last = (o.splitlines() or ["?"])[-1][:200]
            log(f"[자동] 판단 세션 요청 투입: launch.sh {' '.join(args)} → {'됨' if rc == 0 else '실패: ' + last}")
            kitlib.log_event(repo, "drive:request", args[-1] if args else "", args=args, rc=rc)
            acted = True
            if rc != 0:
                st["pending"].append(f"판단 세션이 요청한 투입이 실패했다: launch.sh {' '.join(args)} → {last}")
    # 2) 정해진 전이
    rc, out = (0, "") if not wr else run([sys.executable, str(T / "advance.py")] + (["--dry-run"] if dry else []), repo)
    lines = [ln for ln in out.splitlines() if ln.startswith("[")]
    for ln in lines:
        log(ln)
    autos = [ln for ln in lines if ln.startswith("[자동]")]
    acted = acted or bool(autos)
    new_items = [ln[len("[판단] "):] for ln in lines if ln.startswith("[판단]")]
    # 3) 워커 질문·escalation(판단 세션 것이 아닌)
    for m in msgs:
        mid = m.get("id")
        if mid in seen or m.get("type") not in ("question", "escalation"):
            continue
        seen.add(mid)
        if kitlib.msg_payload(m).get("dispatchId") in st["judges"]:
            continue
        new_items.append(f"메시지 {mid}({m.get('type')}, 보낸 곳 {m.get('from', '?')}) — {m.get('subject', '')}: " + " ".join(str(m.get("body") or "").split())[:800])
    # 4) 투입 가능한 작업
    _, tasks = kitlib.all_tasks(repo, cfg)
    live = [t for t in tasks.values() if not kitlib.is_gate(t, cfg) and str(t.get("layer")) != "L1"]
    if dc("auto_launch", True) and wr:
        cap = int(dc("max_running", 4) or 4)
        busy = sum(1 for t in live if str(t.get("status", "")).lower() in ("running", "review"))
        for t in live:
            if busy >= cap:
                break
            if not kitlib.is_ready(t, tasks, cfg):
                continue
            tid = str(t["id"])
            if dry:
                log(f"[자동] {tid}: 투입(dry-run)")
                busy += 1
                continue
            rc, o = run([str(T / "launch.sh"), tid], repo)
            now = str((kitlib.all_tasks(repo, cfg)[1].get(tid) or {}).get("status", "")).lower()
            if rc == 0 or now == "running":
                log(f"[자동] {tid}: 투입")
                kitlib.log_event(repo, "drive:launch", tid)
                busy, acted = busy + 1, True
            else:
                why = (o.splitlines() or ["?"])[-1][:300]
                key = f"launch:{tid}:{why}"
                if key not in seen:          # 같은 이유로 막힌 투입은 한 번만 판단에 올린다
                    seen.add(key)
                    new_items.append(f"{tid}: 투입 실패(launch.sh rc {rc}) → 원인을 보고 다시 투입하거나 hold: {why}")
    st["pending"] += [x for x in new_items if x not in st["pending"]]
    # 5) 판단 세션(한 번에 하나)
    if st["pending"] and not st["active"]:
        st["n"] += 1
        n, items = st["n"], st["pending"]
        if dry:
            log(f"[판단 세션] {len(items)}건을 넘긴다(dry-run): " + " / ".join(x[:80] for x in items))
        else:
            tpl = Path(repo) / kitlib.cfg_get(cfg, "paths.templates", "orchestration/templates") / "judge-spec.md"
            spec = tpl.read_text(encoding="utf-8").replace("{items}", "\n".join(f"{i}. {x}" for i, x in enumerate(items, 1))) \
                .replace("{n}", str(n)).replace("{master_run}", str(mr)).replace("{work_run}", str(wr))
            sp = routing.state_dir(repo) / "drive" / f"judge-{n}.md"
            sp.parent.mkdir(parents=True, exist_ok=True)
            sp.write_text(spec, encoding="utf-8")
            args = ["orchestration", "worker-start", "--run", wr, "--spec-file", str(sp), "--task-title", f"판단 {n}",
                    "--worktree", f"path:{repo}", "--agent", str(dc("judge.agent", "") or kitlib.cfg_get(cfg, "orca.agent", "claude"))]
            for k in ("model", "effort"):
                if dc(f"judge.{k}", ""):
                    args += [f"--{k}", str(dc(f"judge.{k}", ""))]
            r = orca(args, timeout=180)
            did = (r.get("result") or {}).get("dispatchId")
            if r.get("ok") and did:
                st["active"], st["pending"] = did, []
                st["judges"].append(did)
                kitlib.log_event(repo, "judge:start", "", did=did, n=n, items=len(items))
                log(f"[판단 세션] {n}번({did})에 {len(items)}건을 넘겼다")
                acted = True
            else:
                st["n"] -= 1
                why = (r.get("error") or {}).get("message") or "?"
                log(f"판단 세션 투입 실패(다음 바퀴에 다시): {why}")
                if mr and "judge_fail" not in seen:
                    seen.add("judge_fail")
                    orca(["orchestration", "send", "--to", f"run:{mr}", "--type", "escalation", "--subject", "drive: 판단 세션을 띄우지 못함",
                          "--body", f"{why}\n밀린 일 {len(items)}건: " + " / ".join(x[:120] for x in items)])
    # 6) 상태 커밋(판단 세션이 도는 동안은 그 세션이 같이 커밋한다)
    if not dry and not st["active"] and dc("commit", True):
        run(["git", "add", "--", "orchestration"], repo)
        if run(["git", "diff", "--cached", "--quiet", "--", "orchestration"], repo)[0] != 0:
            head = "; ".join(ln.split("] ", 1)[1][:70] for ln in autos[:3]) or "상태 갱신"
            trailer = os.environ.get("KIT_TRAILER", "").strip()
            run(["git", "commit", "-q", "-m", f"[L0] drive: {head}" + (f"\n\n{trailer}" if trailer else ""), "--", "orchestration"], repo)
    # 7) 끝났나
    _, tasks = kitlib.all_tasks(repo, cfg)
    live = [t for t in tasks.values() if not kitlib.is_gate(t, cfg) and str(t.get("layer")) != "L1"]
    left = [str(t["id"]) for t in live if str(t.get("status", "")).lower() != "merged"]
    result = "busy" if acted else "idle"
    if live and not left and not st["pending"] and not st["active"]:
        result = "done"
        if not st["done_sent"] and not dry:
            st["done_sent"] = True
            if mr:
                orca(["orchestration", "send", "--to", f"run:{mr}", "--type", "status", "--subject", "drive: 모든 작업 merged",
                      "--body", f"작업 {len(live)}개 merged. 지표: python3 orchestration/tools/metrics.py --since 1d"])
            log(f"모든 작업 merged({len(live)}개)")
    elif left:
        st["done_sent"] = False
    st["seen"] = sorted(seen)
    if not dry:
        write_state(repo, st)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="메일함 대기 루프(정해진 전이는 스크립트, 판단만 짧은 새 세션)")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--create-run", dest="create_run", action="store_true", help="orca.work_run이 비어 있으면 이 터미널에 묶인 Run을 만든다")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    os.chdir(repo)
    stamp = lambda s: print(f"{time.strftime('%H:%M:%S')} {s}", flush=True)  # noqa: E731
    while True:
        cfg = kitlib.load_config(repo, a.config)
        wr = kitlib.cfg_get(cfg, "orca.work_run", "")
        if not wr and a.create_run and not a.dry_run:   # 이 터미널에 묶인 작업 Run을 만들고 kit.yaml에 적는다
            import re
            r = orca(["orchestration", "run-create", "--objective", f"{kitlib.cfg_get(cfg, 'project.name', '')} 작업 Run(drive)"])
            m = re.search(r"run_[0-9a-f]+", json.dumps(r))
            kp = Path(a.config) if a.config else repo / kitlib.CONFIG_REL
            txt = kp.read_text(encoding="utf-8")
            if not (r.get("ok") and m and re.search(r'(?m)^  work_run: ""', txt)):
                print(f"작업 Run을 만들지 못했다: {(r.get('error') or {}).get('message') or 'kit.yaml에 work_run: \"\" 줄이 없다'}", file=sys.stderr)
                return 1
            kp.write_text(re.sub(r'(?m)^  work_run: ""', f'  work_run: "{m.group(0)}"', txt, count=1), encoding="utf-8")
            stamp(f"작업 Run {m.group(0)}을 만들어 kit.yaml에 적었다")
            continue
        if not wr:
            print("kit.yaml orca.work_run이 비어 있다(--create-run을 주거나 orca orchestration run-create 뒤 적는다)", file=sys.stderr)
            return 1
        with kitlib.locked(repo, "drive"):
            r = tick(repo, cfg, dry=a.dry_run, log=stamp)
        if a.once or a.dry_run:
            return 0
        if r == "done" and kitlib.cfg_get(cfg, "drive.exit_when_done", True):
            return 0
        term = os.environ.get("ORCA_TERMINAL_HANDLE", "")
        wait = int(kitlib.cfg_get(cfg, "drive.tick_s", 300) or 300)
        if not term:
            time.sleep(min(wait, 30))        # Orca 터미널 밖: 짧게 쉬고 다시 본다
            continue
        t0 = time.time()
        subprocess.run([os.environ.get("ORCA_CLI_COMMAND") or "orca", "orchestration", "check", "--run", wr, "--terminal", term,
                        "--wait", "--timeout-ms", str(wait * 1000), "--json"], capture_output=True, text=True)
        if time.time() - t0 < 2:             # 바로 돌아왔으면(오류·밀린 메일) 헛돌지 않게
            time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
