#!/usr/bin/env python3
"""메일함 대기 루프: 상주 매니저 세션 없이 정해진 전이를 돌리고, 판단이 필요한 것만 짧은 새 세션에 넘긴다.

  orchestration/tools/drive.py [--create-run]   # Orca 터미널(일반 셸)에서 띄워 둔다. 모든 작업이 merged면 끝난다
                                                # (Run은 만든 터미널에 묶인다 — 다른 터미널에서 대신 만들 수 없다)
  orchestration/tools/drive.py --once     # 한 바퀴만(기다리지 않는다)
  orchestration/tools/drive.py --dry-run  # 한 바퀴, 무엇을 할지만
  orchestration/tools/drive.py --replay   # 시작점 전의 지난 메일까지 처리한다(아래)

처음 돌 때(drive 상태가 없을 때) 시작점을 지금으로 잡는다: 그 전에 온 메일(질문·escalation·status·reply, advance의 worker_done)은
지난 일로 보고 안건으로 올리지 않는다 — 매니저가 손으로 돌리던 프로젝트에서 수백 건의 지난 보고가 첫 판단 세션 안건이 되지 않게.
`--dry-run`이 시작점과 건너뛴 메일 수를 보인다. 지난 메일까지 처리하려면 `--replay`(시작점을 0으로 되돌린다. worker_done은 그래도
advance의 flow.max_age_hours 안의 것만, 하나씩은 `advance.py --message <ID>`).

한 바퀴: 메일함 읽기 → advance.py(구현 통과→검토, 검토 차단→보완, 검토 통과→병합 관문) → 투입 가능한 작업 투입(drive.auto_launch)
→ '[판단]' 줄과 워커 질문·escalation을 모아 판단 세션 하나를 띄움(templates/judge-spec.md, 한 번에 하나) → 상태 변경 커밋
→ `orca orchestration check --wait`로 다음 메일까지 잔다(토큰을 쓰지 않는다).

왜: 상주 매니저는 메일마다 큰 문맥으로 깨어난다(벤치에서 토큰의 52%, 현장에서 상주 세션이 81% — DESIGN-NOTES 13.2).
판단 세션은 매번 새 문맥이라 상태는 전부 파일에 있어야 한다: tasks.yaml · state/events.jsonl · state/issues.md · state/drive.json.
"""
import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

T = Path(__file__).resolve().parent
sys.path.insert(0, str(T))
import kitlib  # noqa: E402
import routing  # noqa: E402
import status  # noqa: E402
import store  # noqa: E402
import task_status  # noqa: E402
import validate_dag  # noqa: E402


def orca(args, timeout=60):
    cli = kitlib.orca_cli()
    try:
        p = subprocess.run([cli, *args, "--json"], capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        try:
            return json.loads(out or "{}")          # 여러 줄로 찍히는 JSON
        except json.JSONDecodeError:
            return json.loads(out.splitlines()[-1])  # 앞에 다른 줄이 섞인 경우 마지막 줄
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError) as e:
        return {"ok": False, "error": {"message": str(e)[:200]}}


def ensure_bound(wr, term, log):
    """이 터미널이 작업 Run에 묶여 있게 한다 → '' 또는 멈출 까닭.
    drive.py는 그 일만 하는 전용 터미널에서 돈다. 묶이지 않았으면 스스로 run-use를 한다 — 상주 매니저를 내리고 새 터미널에서
    띄웠더니 판단 세션 투입이 매번 'worker-start needs the coordinator bound to the Run'으로 실패했다(현장).
    다른 살아 있는 터미널이 그 Run을 쥐고 있으면 가져오지 않는다(매니저를 내리지 않고 띄웠다: 메일을 둘이 나눠 받는다)."""
    if not term:
        return ""          # Orca 터미널 밖(시험·예약 실행): 묶을 대상이 없다
    cur = orca(["orchestration", "run-current"])
    if (cur.get("result") or {}).get("runId") == wr:
        return ""
    holder = str((((orca(["orchestration", "run-show", "--id", wr, "--full"]).get("result") or {}).get("run")) or {}).get("coordinator_handle") or "")
    if holder and holder != term:
        tl = orca(["terminal", "list", "--limit", "1000"])
        live = {str(t.get("handle")) for t in (tl.get("result") or {}).get("terminals") or []} if tl.get("ok") else None
        if live is None or holder in live:
            return (f"작업 Run {wr}을 다른 터미널 {holder}가 쥐고 있다(상주 매니저가 살아 있나?) → 그 세션을 내린 뒤"
                    f"(인계 메모 → 터미널 닫기) 다시 띄운다. 그 터미널이 매니저가 아니면: orca orchestration run-use --id {wr} 뒤 drive.py")
    r = orca(["orchestration", "run-use", "--id", wr])
    if not r.get("ok"):
        log(f"작업 Run {wr}에 이 터미널을 묶지 못했다({(r.get('error') or {}).get('message') or '?'}) — 판단 세션 투입이 실패한다. "
            f"orca orchestration run-use --id {wr} 를 손으로 한 뒤 다시 띄운다")
        return ""
    log(f"이 터미널({term})을 작업 Run {wr}에 묶었다(run-use)")
    return ""


def run(args, cwd, merge=False):
    """merge=True: stdout·stderr를 나온 순서대로 한 줄기로 받는다(작업별 머리 줄과 실패 사유의 순서가 필요할 때)."""
    if merge:
        p = subprocess.run(args, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                           env=dict(os.environ, PYTHONUNBUFFERED="1"))
        return p.returncode, (p.stdout or "").strip()
    p = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def state_path(repo):
    return routing.state_dir(repo) / "drive.json"


def read_state(repo):
    st = store.kv_get(repo, "drive", None)
    st = dict(st) if isinstance(st, dict) else {}
    for k, v in (("seen", []), ("pending", []), ("judges", []), ("active", None), ("n", 0), ("done_sent", False), ("last_watch", 0),
                 ("active_since", 0), ("judge_tries", {})):
        st.setdefault(k, v)
    if "handed" not in st:   # 0.16.1 전 상태: 넘긴 안건을 적어 두지 않았다 → 도는 판단 세션이 있으면 그 명세 파일에서 되살린다
        st["handed"] = _handed_from_spec(repo, st["n"]) if st["active"] else []
        st["handed_lost"] = bool(st["active"] and not st["handed"])
    if st.pop("judge_retry", 0):   # 0.16.1~0.16.2: 묶음 단위 횟수 → 안건별 횟수
        st["judge_tries"].update({x: 1 for x in st["handed"]})
    return st


def _handed_from_spec(repo, n):
    """판단 명세(state/drive/judge-N.md)의 '## 처리할 일' 절에서 번호 붙은 안건을 되읽는다(1.부터 이어지는 번호, 여러 줄 안건은 이어 붙인다).
    그 절이 없거나(명세 틀을 바꾼 프로젝트) 못 읽으면 [] — 엉뚱한 번호 목록을 안건으로 되살리지 않는다."""
    try:
        lines = (routing.state_dir(repo) / "drive" / f"judge-{n}.md").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    try:
        i = next(k for k, ln in enumerate(lines) if ln.startswith("## ") and "처리할 일" in ln)
    except StopIteration:
        return []
    out = []
    for ln in lines[i + 1:]:
        if ln.startswith("## "):
            break
        if ln.startswith(f"{len(out) + 1}. "):
            out.append(ln.split(". ", 1)[1])
        elif out and ln.strip():
            out[-1] += "\n" + ln
    return out


def _send_orca(to, mtype, subject, body):
    """Orca 메시지 전송. 코디네이터 일반 셸은 활성 Dispatch가 없어 escalation이 거부되므로 status로 자동 강등한다."""
    r = orca(["orchestration", "send", "--to", to, "--type", mtype, "--subject", subject[:120], "--body", body[:1500]])
    if not r.get("ok") and mtype == "escalation" and "No active Dispatch" in str((r.get("error") or {}).get("message", "")):
        subj = subject if subject.startswith("[") else f"[에스컬레이션] {subject}"
        r = orca(["orchestration", "send", "--to", to, "--type", "status", "--subject", subj[:120], "--body", body[:1500]])
    return r


def write_state(repo, st):
    st["seen"], st["judges"] = st["seen"][-2000:], st["judges"][-500:]
    store.kv_set(repo, "drive", st, indent=1)


REQ_KEYS = ("launch", "reply", "send", "quota_switch", "status", "hold", "unhold", "issue", "extra", "gate")


def _change_task(repo, cfg, tid, changes):
    """커널 정책 검사: 작업 칸을 바꾼 결과가 validate_dag 오류 0일 때만 반영한다(상태 저장소 한 트랜잭션). (성공 여부, 오류 문자열)"""
    import yaml

    def check(new_tasks):
        return validate_dag.validate(yaml.safe_dump({"tasks": new_tasks}, allow_unicode=True, sort_keys=False), cfg, kitlib.load_archive(repo, cfg))["errors"]
    try:
        return store.update_task(repo, cfg, tid, changes, validate=check)
    except SystemExit as e:
        return False, str(e)


def _run_requests(repo, cfg, rq, st, dry, log):
    """판단 세션이 남긴 정형 액션(requests.jsonl: status·hold·unhold·issue·extra·gate·launch·reply·send·quota_switch)을 커널이 검증해 반영한다."""
    reqs = [ln for ln in rq.read_text(encoding="utf-8").splitlines() if ln.strip()]
    acted = False
    done_reqs = []
    for ln in reqs:
        try:
            req = json.loads(ln)
            if req in done_reqs:   # 같은 요청을 두 번 적었다(같은 검토·보완 워커, 같은 메일이 두 번 나간다) → 한 번만
                log(f"같은 요청이 또 있어 건너뛴다: {ln[:120]}")
                continue
            done_reqs.append(req)
            if not isinstance(req, dict) or not any(k in req for k in REQ_KEYS):
                raise ValueError("지원 키 없음")
        except ValueError:
            log(f"투입 요청을 읽지 못했다: {ln[:120]}")
            if not dry:
                st["pending"].append(f"판단 세션 요청 형식이 잘못됐다(JSON 객체로 다시 적는다): {ln[:160]}")
            continue
        if "status" in req:
            sreq = req["status"] if isinstance(req["status"], dict) else {}
            tid = str(sreq.get("task") or "").strip()
            val = str(sreq.get("value") or sreq.get("to") or sreq.get("status") or "").strip().lower()
            stask = kitlib.all_tasks(repo, cfg)[1].get(tid) if tid else None
            if not tid or val not in kitlib.STATUSES:
                log(f"상태 변경 거부(허용되지 않은 값): {ln[:120]}")
                if not dry:
                    st["pending"].append(f"판단 세션 status 요청 거부({tid} → {val!r}, 허용: {', '.join(kitlib.STATUSES)})")
            elif val == "merged" and stask and kitlib.is_gate_target(stask, cfg):
                # 병합은 관문을 거친다: 관문 대상(req → 통합 브랜치) 작업을 status 요청만으로 merged로 올리면 시험 없이 후속 작업이 풀린다.
                # 관문 대상이 아닌 작업(L0 공통 등)은 gate.py가 받지 않으므로 status로 닫는다
                log(f"상태 변경 거부(merged는 관문으로): {ln[:120]}")
                if not dry:
                    st["pending"].append(f"판단 세션 status 요청 거부({tid} → merged): 병합은 {{\"gate\": \"{tid}\"}} 요청으로 관문을 거친다")
            elif dry:
                log(f"[자동] 판단 세션 상태 변경(dry-run): {tid} → {val}")
            else:
                ok, err = _change_task(repo, cfg, tid, {"status": val})
                if ok:
                    log(f"[자동] 판단 세션 상태 변경: {tid} → {val}")
                    kitlib.log_event(repo, "status", tid, status=val, source="judge")
                    acted = True
                else:
                    st["pending"].append(f"판단 세션 status 반영 실패({tid}): {err}")
        if "hold" in req or "unhold" in req:
            if "unhold" in req:
                tid = str(req["unhold"].get("task") if isinstance(req["unhold"], dict) else req["unhold"]).strip()
                reason = ""
            else:
                hreq = req["hold"] if isinstance(req["hold"], dict) else {}
                tid, reason = str(hreq.get("task") or "").strip(), str(hreq.get("reason") or "").strip()
            if not tid:
                if not dry:
                    st["pending"].append(f"판단 세션 hold 요청에 task가 없다: {ln[:120]}")
            elif "unhold" not in req and not reason:   # 사유 없는 hold는 해제로 처리하지 않는다(해제는 unhold로만)
                log(f"보류 요청 거부(사유 없음): {ln[:120]}")
                if not dry:
                    st["pending"].append(f"판단 세션 hold 요청 거부({tid}): reason이 비었다 — 보류는 사유와 함께, 해제는 unhold로 적는다")
            elif dry:
                log(f"[자동] 판단 세션 {'보류 설정' if reason else '보류 해제'}(dry-run): {tid}")
            else:
                ok, err = _change_task(repo, cfg, tid, {"hold": reason or None})
                if ok:
                    log(f"[자동] 판단 세션 {'보류 설정' if reason else '보류 해제'}: {tid}" + (f" ({reason[:60]})" if reason else ""))
                    kitlib.log_event(repo, "hold" if reason else "unhold", tid, hold=reason, source="judge")
                    acted = True
                else:
                    st["pending"].append(f"판단 세션 hold 반영 실패({tid}): {err}")
        if "issue" in req and str(req["issue"] or "").strip():
            note_txt = " ".join(str(req["issue"]).splitlines()).strip()
            if dry:
                log(f"[자동] 판단 세션 이슈 기록(dry-run): {note_txt[:80]}")
            else:
                ip = routing.state_dir(repo) / "issues.md"
                ip.parent.mkdir(parents=True, exist_ok=True)
                with kitlib.locked(repo), open(ip, "a", encoding="utf-8") as f:
                    f.write(f"- [{time.strftime('%Y-%m-%d %H:%M')} · 판단 {st['n']}] {note_txt}\n")
                log(f"[자동] 판단 세션 이슈 기록: {note_txt[:80]}")
                acted = True
        if "extra" in req and isinstance(req["extra"], dict):
            tid, etxt = str(req["extra"].get("task") or "").strip(), str(req["extra"].get("text") or "").strip()
            if tid and etxt:
                if dry:
                    log(f"[자동] 판단 세션 인계 메모(dry-run): {tid}")
                else:
                    ep = Path(repo) / kitlib.cfg_get(cfg, "paths.specs", "orchestration/specs") / f"{tid}.extra.md"
                    ep.parent.mkdir(parents=True, exist_ok=True)
                    with open(ep, "a", encoding="utf-8") as f:
                        f.write(("\n" if ep.is_file() and ep.stat().st_size else "") + etxt + "\n")
                    log(f"[자동] 판단 세션 인계 메모: {ep.relative_to(repo)}")
                    acted = True
        if "gate" in req:
            gids = [str(x) for x in req["gate"]] if isinstance(req["gate"], list) else ([str(req["gate"])] if req["gate"] else [])
            known = kitlib.all_tasks(repo, cfg)[1]
            badg = [x for x in gids if x not in known]
            if badg:   # 옵션(--force 등)·없는 ID는 넘기지 않는다
                log(f"관문 요청 거부(작업 ID가 아님: {', '.join(badg)[:80]})")
                if not dry:
                    st["pending"].append(f"판단 세션 gate 요청 거부: 작업 ID만 적는다(옵션·없는 ID 불가) — {', '.join(badg)[:120]}")
                gids = []
            if gids:
                rc, o = run([sys.executable, str(T / "gate.py")] + (["--dry-run"] if dry else []) + gids, repo)
                last = (o.splitlines() or ["?"])[-1][:200]
                log(f"[자동] 판단 세션 요청 관문: gate.py {' '.join(gids)} → {'통과' if rc == 0 else '실패: ' + last}")
                acted = acted or not dry
                if rc != 0 and not dry:
                    st["pending"].append(f"판단 세션이 요청한 병합 관문이 멈췄다(gate.py {' '.join(gids)}, rc {rc}): {last}")
        if "launch" in req:
            raw = req["launch"]
            if not isinstance(raw, list) or not raw:
                log(f"투입 요청을 읽지 못했다(launch는 인자 배열이어야 한다): {ln[:120]}")
                if not dry:
                    st["pending"].append(f"판단 세션 launch 요청은 문자열 배열이어야 한다: {ln[:160]}")
                continue
            args = [str(x) for x in raw]
            if dry:
                log(f"[자동] 판단 세션 요청 투입(dry-run): launch.sh {' '.join(args)}")
                continue
            rmode = "review" if "--review" in args else ("retry" if "--retry" in args else ("handoff" if "--handoff" in args else "new"))
            tpath = kitlib.tasks_path(repo, cfg)
            _, cur_tasks = kitlib.all_tasks(repo, cfg)
            try:                           # launch.py와 같은 파서로 작업 ID를 가린다(ID 뒤에 옵션이 와도, 없는 ID가 섞여도)
                import launch
                with open(os.devnull, "w") as dn, contextlib.redirect_stderr(dn):
                    ids = list(launch.build_parser().parse_args(args).ids)
            except SystemExit:
                ids = []
            tids = [x for x in ids if x in cur_tasks]
            tid = tids[-1] if tids else args[-1]
            # 실패·거절된 워커 뒤 새 투입(mode=new)을 요청할 때 status가 running이면 launch.py가 보류한다 → ready로 맞춰 내보낸다
            readied = []
            for x in tids:
                ct = cur_tasks[x]
                if rmode == "new" and "--force" not in args and "--dry-run" not in args \
                        and str(ct.get("status", "")).lower() == "running" and not ct.get("hold") and not kitlib.open_deps(ct, cur_tasks, cfg):
                    with kitlib.locked(repo):
                        store.set_status(repo, cfg, x, "ready")
                    readied.append(x)
            before = {r["did"] for r in routing.read_dispatch(repo, set(cur_tasks))}
            rc, o = run([str(T / "launch.sh"), *args], repo)
            fresh = {r["kit_id"] for r in routing.read_dispatch(repo, set(cur_tasks)) if r["did"] not in before and r["mode"] == rmode}
            for x in readied:
                # 투입이 안 됐으면 running으로 되돌린다: ready로 두면 같은 바퀴의 자동 투입이 판단 세션이 고른 에이전트·모델을 무시하고 기본 라우팅으로 낸다
                if x not in fresh and str((kitlib.all_tasks(repo, cfg)[1].get(x) or {}).get("status", "")).lower() == "ready":
                    with kitlib.locked(repo):
                        store.set_status(repo, cfg, x, "running")
            if "--dry-run" not in args and rmode in ("retry", "review"):
                want = "running" if rmode == "retry" else "review"
                for x in sorted(set(tids) | (fresh & set(cur_tasks))):   # 투입이 실제로 된 작업마다 status를 맞춘다(일부만 된 요청도)
                    if rc == 0 or x in fresh:
                        with kitlib.locked(repo):
                            store.set_status(repo, cfg, x, want)
            last = (o.splitlines() or ["?"])[-1][:200]
            log(f"[자동] 판단 세션 요청 투입: launch.sh {' '.join(args)} → {'됨' if rc == 0 else '실패: ' + last}")
            kitlib.log_event(repo, "drive:request", tid, args=args, rc=rc)
            acted = True
            if rc != 0:
                st["pending"].append(f"판단 세션이 요청한 투입이 실패했다: launch.sh {' '.join(args)} → {last}")
        if "reply" in req and isinstance(req["reply"], dict):
            rp = req["reply"]
            if dry:
                log(f"[자동] 판단 세션 요청 답장(dry-run): {rp.get('id', '?')}")
                continue
            r = orca(["orchestration", "reply", "--id", str(rp.get("id", "")), "--body", str(rp.get("body", ""))])
            acted = True
            if not r.get("ok"):
                st["pending"].append(f"판단 세션 답장 실패({rp.get('id', '?')}): {(r.get('error') or {}).get('message', '?')}")
        if "send" in req and isinstance(req["send"], dict):
            sd = req["send"]
            to = str(sd.get("to") or (f"run:{kitlib.cfg_get(cfg, 'orca.master_run', '')}" if kitlib.cfg_get(cfg, "orca.master_run", "") else ""))
            if dry or not to:
                log(f"[자동] 판단 세션 요청 전송({'dry-run' if dry else '수신처 없음'}): {to or '?'}")
                continue
            r = _send_orca(to, str(sd.get("type") or "escalation"), str(sd.get("subject") or "판단 세션 보고"), str(sd.get("body") or ""))
            acted = True
            if not r.get("ok"):
                st["pending"].append(f"판단 세션 메시지 전송 실패({to}): {(r.get('error') or {}).get('message', '?')}")
        if "quota_switch" in req:
            qargs = [str(x) for x in (req["quota_switch"] if isinstance(req["quota_switch"], list) else [])]
            qknown = kitlib.all_tasks(repo, cfg)[1]
            qbad = [x for x in qargs if x not in qknown]
            if qbad:   # 작업 ID만(--repo·--config 같은 옵션은 넘기지 않는다)
                log(f"한도 전환 요청 거부(작업 ID가 아님: {', '.join(qbad)[:80]})")
                if not dry:
                    st["pending"].append(f"판단 세션 quota_switch 요청 거부: 작업 ID만 적는다 — {', '.join(qbad)[:120]}")
                continue
            rc, o = run([sys.executable, str(T / "quota_switch.py")] + (["--dry-run"] if dry else []) + qargs, repo)
            last = (o.splitlines() or ["?"])[-1][:200]
            log(f"[자동] 판단 세션 요청 한도 전환: {last}")
            acted = acted or not dry
            if rc != 0 and not dry:
                st["pending"].append(f"판단 세션이 요청한 quota_switch 실패: {last}")
    if not dry:
        rq.unlink(missing_ok=True)
    return acted


def _reported_dids(msgs):
    """최종 보고가 온 dispatch: worker_done, 그리고 오류 중단 escalation(이미 판단 안건으로 올라간다).
    승인 창 대기 같은 중간 escalation은 최종 보고가 아니다 — 그 뒤에 보고 없이 죽으면 고아로 잡아야 한다."""
    out = set()
    for m in msgs:
        mt = m.get("type")
        if mt == "worker_done" or (mt == "escalation" and (status.errored(m) or "ended its turn" in str(m.get("body") or ""))):
            out.add(kitlib.msg_payload(m).get("dispatchId"))
    return out


_msg_epoch = kitlib.msg_epoch


def _handled_dids(repo):
    """advance가 이미 처리한(이력에 남긴) dispatch ID. 신뢰 확인 창에서 세우고 다시 투입한 것(trust:)도 처리한 것이다."""
    return {str(j["did"]) for j in store.events(repo, "advance:") + store.events(repo, "trust:") if j.get("did")}


def _reconcile(repo, cfg, wr, msgs, st, seen, dry, log):
    """상태 재조정(Symphony식 수렴 루프): 메일을 놓쳐도 Orca 실제 워커 상태 × tasks.yaml을 대조해 고아·한도·멈춤을 복구한다."""
    dc = lambda k, d: kitlib.cfg_get(cfg, f"drive.{k}", d)  # noqa: E731
    if not wr or not dc("reconcile", True):
        return [], False
    ws, werr = status.all_workers(wr)
    if werr:
        return [], False
    by_did = {w.get("dispatchId"): w for w in ws if w.get("dispatchId")}
    live_dids = {d for d, w in by_did.items() if str(w.get("state")) not in kitlib.SETTLED_WORKER_STATES}
    done_dids = _reported_dids(msgs) | _handled_dids(repo)
    switched = routing.read_switches(repo)
    _, tasks = kitlib.all_tasks(repo, cfg)
    rows = routing.read_dispatch(repo, set(tasks))
    items, acted = [], False
    # 1) 무응답 종료 고아(running·review인데 최신 워커가 보고·처리 기록 없이 끝난 상태)
    rechecked_inbox = False
    cands = st.setdefault("orphan_cand", {})
    for tid, t in tasks.items():
        tst = str(t.get("status", "")).lower()
        if tst not in ("running", "review") or t.get("hold") or str(t.get("layer")) == "L1" or kitlib.is_gate(t, cfg):
            continue
        trows = [r for r in rows if r["kit_id"] == tid]
        if not trows:
            continue
        last_r = trows[-1]                 # 작업 전체의 최신 시도만 본다: 예전 시도가 아직 살아 있어도 최신 시도가 보고 없이 죽었으면 고아다
        did = last_r["did"]
        want = "review" if last_r["mode"] == "review" else "running"
        if tst == "running" and want == "review" and did not in done_dids and (did in live_dids or did in by_did):
            # 검토를 투입했는데 status가 running에 남았다(예전 판의 다중 검토 투입 등) → review로 맞춘다. 안 맞추면 그 검토 보고를 전이가 건너뛴다.
            # 반대 방향(status review인데 최신 시도가 구현)은 사람이 직접 옮겼을 수 있어 status는 두고, 고아 판정만 최신 시도로 한다
            log(f"[재조정] {tid}: status {tst} ↔ 최신 시도 {did}({last_r['mode']}) 불일치 → {want}")
            if not dry:
                ok, err = _change_task(repo, cfg, tid, {"status": want})
                if ok:
                    kitlib.log_event(repo, "status", tid, status=want, source="reconcile")
                    acted = True
                else:
                    items.append(f"상태 재조정 {tid}: status {tst}를 최신 시도({last_r['mode']})에 맞춰 {want}로 고치지 못했다: {err}")
        if did in live_dids:
            continue
        w = by_did.get(did)
        if not w or str(w.get("state")) not in kitlib.SETTLED_WORKER_STATES or did in done_dids or did in switched:
            cands.pop(did, None)
            continue
        if not rechecked_inbox:   # tick 시작과 worker-list 조회 사이에 도착한 worker_done 경합 제거
            rechecked_inbox = True
            mb2 = orca(["orchestration", "inbox", "--terminal", f"run:{wr}", "--limit", "100", "--full"])
            if mb2.get("ok"):
                done_dids |= _reported_dids((mb2.get("result") or {}).get("messages") or []) | _handled_dids(repo)
            if did in done_dids:
                cands.pop(did, None)
                continue
        wstate = str(w.get("state"))
        if wstate == "succeeded" and cands.get(did, 0) < 1:   # 정상 종료(succeeded) 직후 메일 지연은 1바퀴 유예
            cands[did] = cands.get(did, 0) + 1
            continue
        cands.pop(did, None)
        okey = f"orphan:{did}"
        if okey not in seen:
            seen.add(okey)
            log(f"[재조정] {tid}: 워커 {did}({last_r['mode']})가 보고 없이 끝남({wstate})")
            items.append(f"상태 재조정(고아 감지) {tid}: 워커 {did}({last_r['mode']})가 worker_done 없이 종료(state={wstate}) "
                         "→ 브랜치 커밋·화면(worker-read) 확인 뒤 재투입·관문·보류 결정")
    # 2) 내장 주기 감시(orca automations 예약 실행 없이도 watch_s초마다 한도·필터·빈 변수 rm·긴 명령 점검)
    watch_s = int(dc("watch_s", 180) or 0)
    now = time.time()
    if not dry and watch_s > 0 and live_dids:
        if not st.get("last_watch"):
            st["last_watch"] = now
        elif now - float(st["last_watch"]) >= watch_s:
            st["last_watch"] = now
            import quota_watch
            stalls, due, wake, snap = quota_watch.pending(repo, cfg)
            denied = quota_watch.auto_deny(repo, cfg, snap, st) if snap else []
            for dmsg in denied:
                log(f"[자동] 내장 점검: {dmsg}")
                acted = True
            if stalls or due:
                qrc, qo = run([sys.executable, str(T / "quota_switch.py")], repo)
                qlast = (qo.splitlines() or ["?"])[-1][:200]
                log(f"[자동] 내장 점검 → quota_switch.py: {qlast}")
                acted = True
                if qrc != 0:
                    items.append(f"내장 점검 한도·필터 전환 실패(rc {qrc}): {qlast}")
            for sig, wln in wake:
                wkey = f"watch:{sig}"
                if wkey not in seen:
                    seen.add(wkey)
                    items.append(f"내장 점검 멈춤 감지 — {wln}")
    return items, acted


def _launch_reason(out, tid, batch):
    """launch.sh 출력에서 그 작업 구간(`[ID]` 머리 줄부터 다음 머리 줄 전)의 마지막 줄.
    머리 줄이 하나도 없으면(투입 전 전체 실패: validate 오류 등) 전체의 마지막 줄. 다른 작업의 머리 줄은 있는데 이 작업 것만 없으면 None —
    launch가 거기까지 가지 못한 작업이다(앞 작업의 오류를 이 작업의 실패 원인으로 붙이지 않는다)."""
    lines, sec, cur, heads = out.splitlines(), [], None, set()
    for ln in lines:
        s_ = ln.strip()
        if s_.startswith("[") and s_.endswith("]") and s_[1:-1] in batch:
            cur = s_[1:-1]
            heads.add(cur)
            continue
        if cur == tid and s_:
            sec.append(s_)
    if tid not in heads and heads:
        return None
    return ((sec or [x for x in lines if x.strip()] or ["?"])[-1])[:300]


RUNTIME_STATE = ("orchestration/state/drive.json", "orchestration/state/drive",
                 "orchestration/state/kit.db", "orchestration/state/kit.db-wal", "orchestration/state/kit.db-shm")   # .gitignore가 옛 판이어도 DB는 커밋하지 않는다


def _trust_stall(m):
    """Orca가 '워커가 작업 폴더 신뢰 확인 창에서 시작하지 못하고 있다'고 알린 메일이면 그 dispatch ID."""
    body = str(m.get("subject") or "") + " " + str(m.get("body") or "")
    if m.get("type") != "escalation" or "trust prompt" not in body or "before it can start" not in body:
        return None
    did = kitlib.msg_payload(m).get("dispatchId")
    hit = re.search(r"worker-stop --dispatch (ctx_[0-9A-Za-z]+)", body)
    return str(did or (hit.group(1) if hit else "")) or None


def _trust_reroute(repo, cfg, did, rq, mr, log):
    """신뢰 확인 창에서 멈춘 워커를 기다리지 않는다(Orca는 10분 뒤에야 시작 실패로 처리하고, 그동안 이 작업에 기대는 작업이 못 나간다):
    그 워커를 멈추고, 그 에이전트를 이 저장소에서 쿨다운에 넣고, 같은 작업을 다시 투입 요청한다(라우터가 다른 구독을 고른다). 마스터에는 알리기만 한다.
    신뢰를 등록하는 설정(flow.auto_trust)이면 launch.py가 등록하고 쿨다운을 푼다. 처리했으면 True — 못 했으면 False(판단 안건으로)."""
    _, tasks = kitlib.all_tasks(repo, cfg)
    row = next((r for r in reversed(routing.read_dispatch(repo, set(tasks))) if r["did"] == did), None)
    if not row or not row.get("kit_id") or row["mode"] not in ("new", "retry", "handoff") or not row.get("agent"):
        return False
    if not orca(["orchestration", "worker-stop", "--dispatch", did]).get("ok"):
        return False
    tid, ag = row["kit_id"], row["agent"]
    how = f"그 에이전트로 이 저장소를 한 번 열어 승인하거나 kit.yaml flow.auto_trust에 {ag}를 넣는다"
    routing.write_cooldown(repo, ag, 24 * 60, f"{kitlib.TRUST_REASON}: {how}")
    rq.parent.mkdir(parents=True, exist_ok=True)
    with open(rq, "a", encoding="utf-8") as f:   # 다음 바퀴에 커널이 status를 맞춰 투입한다(판단 세션의 요청과 같은 길)
        f.write(json.dumps({"launch": [tid]}, ensure_ascii=False) + "\n")
        f.write(json.dumps({"issue": f"{tid}: {ag} 워커({did})가 {kitlib.TRUST_REASON}에서 멈춰 세우고 다른 구독으로 다시 투입. {ag}는 이 저장소에서 24시간 쿨다운({how})"}, ensure_ascii=False) + "\n")
    kitlib.log_event(repo, "trust:reroute", tid, did=did, agent=ag)
    log(f"[자동] {tid}: {ag} 워커({did})가 {kitlib.TRUST_REASON}에서 멈춤 → 세우고 {ag} 쿨다운 · 다른 구독으로 다시 투입 요청")
    if mr:
        _send_orca(f"run:{mr}", "status", f"drive: {ag} 작업 폴더 신뢰 필요({tid})",
                   f"{tid}의 {ag} 워커가 {kitlib.TRUST_REASON}에서 멈춰 세우고 다른 구독으로 다시 투입했다. {ag}를 이 저장소에서 쓰려면 {how}. "
                   "신뢰가 등록되면 다음 투입 때 쿨다운이 풀린다.")
    return True


def _judge_end(repo, cfg, st, ok, why, dry, log):
    """판단 세션을 닫는다. 비정상 종료(오류 중단·실패 보고·보고 없는 종료·시간 초과)면 넘겼던 안건을 안건마다 한 번 되돌려 다음 세션에
    다시 넘기고, 이미 한 번 되돌렸던 안건은 마스터에 올리고 issues.md에 남긴 뒤 내려놓는다(같은 안건으로 무한 재시도하지 않는다)."""
    did = st["active"]
    handed = list(st.get("handed") or [])
    lost = bool(st.pop("handed_lost", False))
    tries = st.setdefault("judge_tries", {})
    st["active"], st["active_since"], st["handed"] = None, 0, []
    if ok:
        for x in handed:
            tries.pop(x, None)
        return
    # 끝나지 못한 세션이 남긴 요청은 실행하지 않는다: 안건을 되돌려 다시 넘기므로, 실행하면 다음 세션이 같은 조치를 한 번 더 낸다(검토·보완 워커 중복, 메일 중복)
    rq = routing.state_dir(repo) / "drive" / "requests.jsonl"
    unrun = []
    if rq.is_file() and rq.read_text(encoding="utf-8").strip():
        nreq = sum(1 for ln in rq.read_text(encoding="utf-8").splitlines() if ln.strip())
        kept = rq.with_name(f"requests.unrun-{st['n']}.jsonl")
        log(f"[판단 세션 요청 보류] {did}({why}): 남긴 요청 {nreq}줄은 실행하지 않고 {kept.name}로 옮긴다")
        if not dry:
            rq.replace(kept)
            unrun = [f"앞 판단 세션 {did}가 끝나지 못해({why}) 그 세션이 적어 둔 요청 {nreq}줄은 실행하지 않았다"
                     f"(orchestration/state/drive/{kept.name}). 아래 안건을 다시 처리하면서 필요한 요청만 새로 적는다(그 파일을 그대로 옮기지 말고 지금 상태를 보고)"]
            st["pending"] = unrun + st["pending"]
    mr = kitlib.cfg_get(cfg, "orca.master_run", "")
    if lost:   # 예전 판 상태라 무엇을 넘겼는지 모른다 → 조용히 버리지 않고 알린다
        spec = f"orchestration/state/drive/judge-{st['n']}.md"
        log(f"[판단 세션 안건 복구 불가] {did}({why}): 넘긴 안건 기록이 없다(예전 판 상태) → 마스터 보고·issues.md 기록({spec})")
        if not dry:
            ip = routing.state_dir(repo) / "issues.md"
            ip.parent.mkdir(parents=True, exist_ok=True)
            with kitlib.locked(repo), open(ip, "a", encoding="utf-8") as f:
                f.write(f"- [{time.strftime('%Y-%m-%d %H:%M')} · drive] 판단 세션 {did}가 끝나지 못했는데({why}) 넘긴 안건 기록이 없다 — {spec}의 안건을 직접 확인한다\n")
            if mr:
                _send_orca(f"run:{mr}", "escalation", "drive: 끝나지 못한 판단 세션의 안건을 되살리지 못함",
                           f"{why}\n판단 세션 {did}에 넘긴 안건 기록이 없다(예전 판 상태). {spec}의 안건을 확인해 필요한 것을 다시 지시한다.")
        return
    again = [x for x in handed if int(tries.get(x) or 0) < 1]
    drop = [x for x in handed if x not in again]
    for x in again:
        tries[x] = int(tries.get(x) or 0) + 1
    for x in drop:
        tries.pop(x, None)
    if again:
        st["pending"] = unrun + again + [x for x in st["pending"] if x not in again and x not in unrun]
        log(f"[판단 세션 안건 복구] {did}({why}): 넘겼던 {len(again)}건을 다음 판단 세션에 다시 넘긴다")
    if not drop:
        return
    log(f"[판단 세션 안건 포기] {did}({why}): {len(drop)}건을 두 번 처리하지 못했다 → 마스터 보고·issues.md 기록")
    if dry:
        return
    ip = routing.state_dir(repo) / "issues.md"
    ip.parent.mkdir(parents=True, exist_ok=True)
    with kitlib.locked(repo), open(ip, "a", encoding="utf-8") as f:
        for x in drop:
            f.write(f"- [{time.strftime('%Y-%m-%d %H:%M')} · drive] 판단 세션이 두 번 처리하지 못한 안건({why}): {' '.join(x.split())[:400]}\n")
    if mr:
        _send_orca(f"run:{mr}", "escalation", "drive: 판단 세션이 안건을 두 번 처리하지 못함",
                   f"{why}\n처리하지 못한 {len(drop)}건: " + " / ".join(x[:200] for x in drop))


def _untrack_runtime(repo, log):
    """예전 판(≤0.15)이 커밋해 둔 drive 런타임 상태(state/drive.json·state/drive/)를 한 번 추적 해제한다(작업 트리 파일은 그대로).
    경로 지정 커밋(git commit -- <경로>)은 작업 트리에 있는 파일을 다시 담으므로, 임시 인덱스로 HEAD에서 그 경로만 뺀 커밋을 만든다."""
    def g(*args, env=None):
        return subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, env=env)
    if not g("ls-files", "--", *RUNTIME_STATE).stdout.strip():
        return False
    head, gdir = g("rev-parse", "-q", "--verify", "HEAD").stdout.strip(), g("rev-parse", "--absolute-git-dir").stdout.strip()
    if not head or not gdir:
        return False
    tmp = Path(gdir) / "orca-kit-untrack.index"
    env = dict(os.environ, GIT_INDEX_FILE=str(tmp))
    try:
        if g("read-tree", head, env=env).returncode != 0 or g("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *RUNTIME_STATE, env=env).returncode != 0:
            return False
        tree = g("write-tree", env=env).stdout.strip()
        trailer = os.environ.get("KIT_TRAILER", "").strip()
        new = g("commit-tree", tree, "-p", head, "-m", "[L0] drive: 런타임 상태(state/drive*) 추적 해제" + (f"\n\n{trailer}" if trailer else "")).stdout.strip() if tree else ""
        if not new or g("update-ref", "-m", "drive: untrack runtime state", "HEAD", new, head).returncode != 0:
            return False
    finally:
        tmp.unlink(missing_ok=True)
    g("rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *RUNTIME_STATE)
    log("[자동] drive 런타임 상태(state/drive.json·state/drive/) 추적 해제 커밋")
    return True


def tick(repo, cfg, dry=False, log=print, replay=False):
    """한 바퀴. 반환: 'done'(모든 작업 merged, 남은 일 없음) | 'idle' | 'busy'.
    replay: 시작점(msg_since)을 0으로 — 지난 메일까지 안건·전이 대상으로 본다."""
    dc = lambda k, d: kitlib.cfg_get(cfg, f"drive.{k}", d)  # noqa: E731
    wr = kitlib.cfg_get(cfg, "orca.work_run", "")
    mr = kitlib.cfg_get(cfg, "orca.master_run", "")
    try:   # 0.16 전(last_watch 칸이 없던) 상태 파일인가
        pre16 = "last_watch" not in json.loads(state_path(repo).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pre16 = False
    first = store.kv_get(repo, "drive", None) is None   # 이 프로젝트에서 drive가 처음 돈다(상태 없음)
    st = read_state(repo)
    seen, acted = set(st["seen"]), False
    if replay:
        st["msg_since"], st["since_all"] = 0, False
    elif first:   # 처음: 시작점을 지금으로. 그 전 메일은 종류·처리 표시와 상관없이 지난 일(--replay로 되돌린다)
        st["msg_since"], st["since_all"] = time.time(), True
    elif "msg_since" not in st:   # 0.16부터 status·reply 등도 안건이 된다. 그 전부터 돌던 상태면 이전 메일은 지난 일로 본다(업그레이드 직후 재생 방지)
        st["msg_since"] = time.time() if pre16 else 0
    since = float(st.get("msg_since") or 0)
    lim = str(int(dc("inbox_limit", 500) or 500))
    mb = orca(["orchestration", "inbox", "--terminal", f"run:{wr}", "--limit", lim, "--full"])
    msgs = (mb.get("result") or {}).get("messages") or [] if mb.get("ok") else []
    if not mb.get("ok"):
        log(f"메일함 조회 실패: {(mb.get('error') or {}).get('message')}")
    if first and not replay:
        old = [m for m in msgs if 0 < _msg_epoch(m) < since and kitlib.msg_payload(m).get("dispatchId") not in st["judges"]]
        kinds = {}
        for m in old:
            kinds[str(m.get("type") or "?")] = kinds.get(str(m.get("type") or "?"), 0) + 1
        unread = sum(1 for m in old if kitlib.msg_handled(m) is False)
        log(f"[시작점] drive 첫 실행: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(since))} 전에 온 메일 {len(old)}건은 지난 일로 보고 건너뛴다"
            + (f"({', '.join(f'{k} {v}' for k, v in sorted(kinds.items()))}{f' · 읽지 않음 {unread}' if unread else ''})" if old else "")
            + " — 지난 메일까지 처리하려면 drive.py --replay")
        if not dry:
            kitlib.log_event(repo, "drive:seed", "", since=int(since), skipped=len(old))
    # 1) 판단 세션의 보고·질문·비정상 종료
    for m in msgs:
        mid, did = m.get("id"), kitlib.msg_payload(m).get("dispatchId")
        if mid in seen or did not in st["judges"]:
            continue
        seen.add(mid)
        first = str(m.get("body") or "").strip().splitlines()[0:1]
        if m.get("type") == "worker_done":
            jfail = str(kitlib.msg_payload(m).get("outcome") or "").lower() == "failed"
            log(f"[판단 세션 {'실패 보고' if jfail else '끝'}] {did}: {first[0][:200] if first else ''}")
            if st["active"] == did:   # 실패로 보고한 세션은 안건을 처리하지 못한 것이다 → 되돌린다
                _judge_end(repo, cfg, st, not jfail, "실패 보고" if jfail else "", dry, log)
            if not dry:
                kitlib.log_event(repo, "judge:done", "", did=did, text=first[0][:300] if first else "")
        elif m.get("type") in ("question", "escalation"):   # 판단 세션은 묻지 않는다 — 온 것은 마스터로 넘기고, 멈췄으면 active를 푼다
            if mr and not dry:
                _send_orca(f"run:{mr}", "escalation", f"판단 세션 {did}: {m.get('subject', '')}", str(m.get("body") or ""))
            if st["active"] == did and (status.errored(m) or "ended its turn" in str(m.get("body") or "")):
                log(f"[판단 세션 중단] {did}: {m.get('subject', '')}")
                _judge_end(repo, cfg, st, False, "오류 중단", dry, log)
    if st["active"] and wr and not dry:   # 메일 없이 stopped·abandoned·cancelled로 끝난 판단 세션도 풀어 교착을 막는다
        ws, werr = status.all_workers(wr)
        if not werr:
            jw = next((w for w in ws if w.get("dispatchId") == st["active"]), None)
            if jw and str(jw.get("state")) in kitlib.SETTLED_WORKER_STATES:
                log(f"[판단 세션 종료 확인] {st['active']} ({jw.get('state')})")
                # succeeded는 보고 메일만 늦은 정상 종료로 본다. 그 밖(failed·stopped·abandoned·cancelled)은 안건을 되돌린다
                _judge_end(repo, cfg, st, str(jw.get("state")) == "succeeded", f"보고 없이 종료({jw.get('state')})", dry, log)
    if st["active"]:   # 살아 있지만 멈춘 판단 세션(승인 창 대기 등)이 전이·투입·감시를 끝없이 막지 않게 시간 제한을 둔다
        max_s = int(dc("judge.max_s", 1800) or 0)
        if not st.get("active_since"):
            st["active_since"] = time.time()
        elif max_s > 0 and time.time() - float(st["active_since"]) > max_s:
            jd, mins = st["active"], int((time.time() - float(st["active_since"])) / 60)
            # 살아 있는 세션을 둔 채 풀면 그 세션과 다음 세션·전이가 같은 체크아웃(tasks.yaml·인덱스·requests.jsonl)을 함께 고친다.
            # 그래서 먼저 멈추고(worker-stop), 멈춘 것이 확인됐을 때만 푼다. 못 멈추면 그대로 막아 두고 마스터에 한 번 알린다.
            stopped = True if dry else bool(orca(["orchestration", "worker-stop", "--dispatch", jd]).get("ok"))
            fkey = f"judge_timeout_fail:{jd}"
            if stopped:
                log(f"[판단 세션 시간 초과] {jd}: {mins}분째 끝나지 않음(drive.judge.max_s {max_s}초) → 세션을 멈추고 진행한다")
                if not dry:
                    kitlib.log_event(repo, "judge:timeout", "", did=jd, minutes=mins, stopped=True)
                    if mr:
                        _send_orca(f"run:{mr}", "escalation", f"drive: 판단 세션 {jd} 시간 초과",
                                   f"{mins}분째 끝나지 않아 세션을 멈추고 진행한다."
                                   + (" 앞서 멈추지 못했다고 알린 세션이다 — 이제 멈췄으니 직접 닫지 않아도 된다." if fkey in seen else ""))
            else:
                log(f"[판단 세션 시간 초과] {jd}: {mins}분째 끝나지 않음 — worker-stop 실패, 세션이 끝날 때까지 전이·투입을 멈춰 둔다")
                if not dry and fkey not in seen:   # 못 멈춘 경보는 한 번만
                    seen.add(fkey)
                    kitlib.log_event(repo, "judge:timeout", "", did=jd, minutes=mins, stopped=False)
                    if mr:
                        _send_orca(f"run:{mr}", "escalation", f"drive: 판단 세션 {jd} 시간 초과",
                                   f"{mins}분째 끝나지 않는데 멈추지 못했다(worker-stop 실패). 세션 창을 직접 닫아야 전이·투입이 다시 돈다"
                                   f"(메인 체크아웃에서 돌고 있다): orca orchestration worker-stop --dispatch {jd}")
            if stopped:
                _judge_end(repo, cfg, st, False, f"시간 초과 {mins}분", dry, log)
    # 1-1) 판단 세션이 남긴 투입·전송 요청(워커는 Run에 워커를 띄울 수 없다 — 요청 파일에 적으면 여기서 낸다)
    rq = routing.state_dir(repo) / "drive" / "requests.jsonl"
    if rq.is_file() and not st["active"]:
        acted = _run_requests(repo, cfg, rq, st, dry, log) or acted
    # 2) 정해진 전이 (판단 세션이 메인 체크아웃에서 도는 동안은 파일·인덱스 경합을 피하려고 끝난 뒤에 돈다)
    rc, out = (0, "") if (not wr or st["active"]) else run([sys.executable, str(T / "advance.py")] + (["--dry-run"] if dry else [])
                                                           + (["--since", str(since)] if since > 0 and st.get("since_all") else []), repo)
    lines = [ln for ln in out.splitlines() if ln.startswith("[")]
    for ln in lines:
        log(ln)
    autos = [ln for ln in lines if ln.startswith("[자동]")]
    acted = acted or bool(autos)
    new_items = [ln[len("[판단] "):] for ln in lines if ln.startswith("[판단]")]
    # 3) 워커 질문·escalation·마스터 지시/답변(status·reply)·예약 점검(quota_watch)
    for m in msgs:
        mid, mtype = m.get("id"), m.get("type")
        if mid in seen or mtype not in ("question", "escalation", "status", "reply", "decision_gate", "handoff"):
            continue
        if kitlib.msg_payload(m).get("dispatchId") in st["judges"]:
            seen.add(mid)
            continue
        subj = str(m.get("subject") or "")
        if mtype == "status" and subj.startswith(("배경 작업 끝", "background job done")):
            seen.add(mid)   # jobs.py가 매니저를 깨우려고 보낸 메일: 결과는 위의 advance가 이미 받는다(안건이 아니다)
            continue
        if 0 < _msg_epoch(m) < since:
            if st.get("since_all"):   # 첫 실행 시작점 전의 메일: 종류·처리 표시와 상관없이 지난 일(seen에 넣지 않는다 — --replay로 되살린다)
                continue
            if mtype in ("status", "reply", "decision_gate", "handoff") and kitlib.msg_handled(m) is not False:
                seen.add(mid)   # 업그레이드 전의 지난 메일. 아직 처리 표시가 없는 것은 지난 일이 아니다 → 안건으로 올린다
                continue
        if mtype == "status" and subj.startswith("예약 점검:"):
            if st["active"]:
                continue   # 판단 세션이 끝난 뒤 quota_switch 실행
            seen.add(mid)
            if any(k in subj for k in ("한도 정지", "필터 중단", "한도 풀림")):
                qrc, qo = run([sys.executable, str(T / "quota_switch.py")] + (["--dry-run"] if dry else []), repo)
                qlast = (qo.splitlines() or ["?"])[-1][:200]
                log(f"[자동] 예약 점검 → quota_switch.py: {qlast}")
                acted = acted or not dry
                if qrc != 0:
                    new_items.append(f"예약 점검 한도 전환 실패(rc {qrc}): {qlast} — {subj}")
            if "멈춤" in subj or "자동 거절" in subj:
                new_items.append(f"메시지 {mid}(예약 점검) — {subj}: " + " ".join(str(m.get("body") or "").split())[:800])
            continue
        seen.add(mid)
        tdid = _trust_stall(m)
        if tdid and not dry and _trust_reroute(repo, cfg, tdid, rq, mr, log):
            acted = True
            continue
        new_items.append(f"메시지 {mid}({mtype}, 보낸 곳 {m.get('from', '?')}) — {subj}: " + " ".join(str(m.get("body") or "").split())[:800])
    # 3-1) 상태 재조정(고아 워커 수렴·내장 주기 감시)
    if not st["active"]:
        ritems, racted = _reconcile(repo, cfg, wr, msgs, st, seen, dry, log)
        new_items.extend(ritems)
        acted = acted or racted
    # 4) 투입 가능한 작업 + 게이트·통합 경계 알림
    _, tasks = kitlib.all_tasks(repo, cfg)
    live = [t for t in tasks.values() if not kitlib.is_gate(t, cfg) and str(t.get("layer")) != "L1"]
    if not st["active"]:
        for t in tasks.values():
            tid, tst = str(t["id"]), str(t.get("status", "todo")).lower()
            if tst == "merged" or t.get("hold"):
                continue
            if kitlib.is_gate(t, cfg) and tst in ("todo", "ready") and not kitlib.open_deps(t, tasks, cfg):
                if any(tid in kitlib.as_list(x.get("deps")) and str(x.get("status", "")).lower() != "merged" for x in tasks.values()):
                    gkey = f"gate_ready:{tid}"
                    if gkey not in seen:
                        seen.add(gkey)
                        new_items.append(f"게이트 {tid}({t.get('title', '')}) 선행 완료 → 관문 절차(procedures/merge-gate.md) 진행 또는 마스터 보고")
            elif str(t.get("layer")) == "L1" and (kitlib.l1_standing(cfg) or tst not in ("todo", "ready") or not dc("auto_launch", True)):
                # gate 방식에서 아직 안 띄운 L1은 아래 자동 투입이 낸다(모듈 게이트). 여기는 떠 있는 통합 세션에 게이트를 지시할 때다
                deps = kitlib.as_list(t.get("deps"))
                has_l2 = any(str((tasks.get(d) or {}).get("layer")) == "L2" for d in deps)
                if has_l2 and all(str((tasks.get(d) or {}).get("status", "")).lower() == "merged" for d in deps):
                    lkey = f"l1_ready:{tid}"
                    if lkey not in seen:
                        seen.add(lkey)
                        new_items.append(f"통합 작업 {tid}({t.get('title', '')}) 하위 L2 전부 merged → 모듈 통합 확인·머지")
    if dc("auto_launch", True) and wr and not st["active"]:
        cap = int(dc("max_running", 4) or 4)
        busy, _parked = kitlib.seats_used(repo, live)
        cands = live + ([] if kitlib.l1_standing(cfg) else [t for t in tasks.values() if str(t.get("layer")) == "L1" and not kitlib.is_gate(t, cfg)])
        ready_batch = [str(t["id"]) for t in cands if kitlib.is_ready(t, tasks, cfg)][:max(0, cap - busy)]
        if dry:
            for tid in ready_batch:
                log(f"[자동] {tid}: 투입(dry-run)")
                busy += 1
        elif ready_batch:
            rc, o = run([str(T / "launch.sh"), *ready_batch], repo, merge=True)
            after_tasks = kitlib.all_tasks(repo, cfg)[1]
            for tid in ready_batch:
                now = str((after_tasks.get(tid) or {}).get("status", "")).lower()
                if now == "running" or (rc == 0 and len(ready_batch) == 1):
                    log(f"[자동] {tid}: 투입")
                    kitlib.log_event(repo, "drive:launch", tid)
                    busy, acted = busy + 1, True
                else:
                    if f"[자리 대기] {tid}:" in (o or ""):   # 구독이 모두 동시 상한·한도: 실패가 아니다(판단 세션에 올리지 않는다. 다음 바퀴에 다시 고른다)
                        log(f"[참고] {tid}: 투입 대기 — 쓸 수 있는 구독이 모두 동시 상한·한도다")
                        continue
                    why = _launch_reason(o, tid, ready_batch)
                    if why is None:              # launch가 이 작업까지 가지 못했다 → 실패가 아니다(다음 바퀴에 다시 투입 대상)
                        continue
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
            agent = str(dc("judge.agent", "") or kitlib.cfg_get(cfg, "orca.agent", "claude"))
            args = ["orchestration", "worker-start", "--run", wr, "--spec-file", str(sp), "--task-title", f"판단 {n}",
                    "--worktree", f"path:{repo}", "--agent", agent]
            jm, je = str(dc("judge.model", "") or ""), str(dc("judge.effort", "") or "")
            if jm:
                args += ["--model", jm]
                if je:
                    entry = routing.effort_model(routing.load(repo)[0], agent, jm)
                    variant = routing.family_regex(entry["family"]).fullmatch(jm) if entry and entry.get("family") else None
                    encoded = entry and (entry["model_by_effort"].get(je) == jm or (variant and variant.groupdict().get("e") == je))
                    if not encoded:
                        args += ["--effort", je]
            r = orca(args, timeout=180)
            did = (r.get("result") or {}).get("dispatchId")
            if r.get("ok") and did:
                st["active"], st["pending"] = did, []
                st["handed"], st["active_since"] = list(items), time.time()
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
                    _send_orca(f"run:{mr}", "escalation", "drive: 판단 세션을 띄우지 못함",
                               f"{why}\n밀린 일 {len(items)}건: " + " / ".join(x[:120] for x in items))
    st["seen"] = sorted(seen)
    if not dry:
        write_state(repo, st)
    # 6) 상태 커밋(판단 세션이 도는 동안은 그 세션이 같이 커밋한다. drive 런타임 상태 파일은 절대 담지 않는다)
    if not dry and not st["active"] and dc("commit", True):
        _untrack_runtime(repo, log)
        with kitlib.main_git(repo):      # 배경 병합 관문의 커밋과 겹치지 않게
            run(["git", "add", "--", "orchestration"], repo)
            run(["git", "reset", "-q", "--", *RUNTIME_STATE], repo)
            if run(["git", "diff", "--cached", "--quiet", "--", "orchestration"], repo)[0] != 0:
                head = "; ".join(ln.split("] ", 1)[1][:70] for ln in autos[:3]) or "상태 갱신"
                trailer = os.environ.get("KIT_TRAILER", "").strip()
                run(["git", "commit", "-q", "-m", f"[L0] drive: {head}" + (f"\n\n{trailer}" if trailer else ""),
                     "--", "orchestration", *[f":(exclude){x}" for x in RUNTIME_STATE]], repo)
    # 7) 끝났나
    _, tasks = kitlib.all_tasks(repo, cfg)
    live = [t for t in tasks.values() if not kitlib.is_gate(t, cfg) and str(t.get("layer")) != "L1"]
    left = [str(t["id"]) for t in live if str(t.get("status", "")).lower() != "merged"]
    result = "busy" if acted else "idle"
    if live and not left and not st["pending"] and not st["active"]:
        result = "done"
        if not st["done_sent"] and not dry:
            st["done_sent"] = True
            write_state(repo, st)
            if mr:
                orca(["orchestration", "send", "--to", f"run:{mr}", "--type", "status", "--subject", "drive: 모든 작업 merged",
                      "--body", f"작업 {len(live)}개 merged. 지표: python3 orchestration/tools/metrics.py --since 1d"])
            log(f"모든 작업 merged({len(live)}개)")
    elif left and st["done_sent"]:
        st["done_sent"] = False
        if not dry:
            write_state(repo, st)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="메일함 대기 루프(정해진 전이는 스크립트, 판단만 짧은 새 세션)")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--create-run", dest="create_run", action="store_true", help="orca.work_run이 비어 있으면 이 터미널에 묶인 Run을 만든다")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--replay", action="store_true", help="시작점(첫 실행 시각) 전의 지난 메일까지 처리한다")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    kitlib.set_dry(a.dry_run)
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
                why = (r.get("error") or {}).get("message") or 'kit.yaml에 work_run: "" 줄이 없다'   # f-string 식 안에 역슬래시를 두지 않는다(3.12 전 SyntaxError)
                print(f"작업 Run을 만들지 못했다: {why}", file=sys.stderr)
                return 1
            kp.write_text(re.sub(r'(?m)^  work_run: ""', f'  work_run: "{m.group(0)}"', txt, count=1), encoding="utf-8")
            stamp(f"작업 Run {m.group(0)}을 만들어 kit.yaml에 적었다")
            continue
        if not wr:
            print("kit.yaml orca.work_run이 비어 있다(--create-run을 주거나 orca orchestration run-create 뒤 적는다)", file=sys.stderr)
            return 1
        term = os.environ.get("ORCA_TERMINAL_HANDLE", "")
        if not a.dry_run:
            why = ensure_bound(wr, term, stamp)
            if why:
                print(why, file=sys.stderr)
                return 3
        with kitlib.locked(repo, "drive", dry=a.dry_run):
            r = tick(repo, cfg, dry=a.dry_run, log=stamp, replay=a.replay)
        a.replay = False   # 한 번만(시작점은 상태에 남는다)
        if not a.dry_run:
            import kit_update
            kit_update.kick(repo)
        if a.once or a.dry_run:
            return 0
        if r == "done" and kitlib.cfg_get(cfg, "drive.exit_when_done", True):
            return 0
        wait = int(kitlib.cfg_get(cfg, "drive.tick_s", 300) or 300)
        if not term:
            time.sleep(min(wait, 30))        # Orca 터미널 밖: 짧게 쉬고 다시 본다
            continue
        t0 = time.time()
        subprocess.run([kitlib.orca_cli(), "orchestration", "check", "--run", wr, "--terminal", term,
                        "--wait", "--timeout-ms", str(wait * 1000), "--json"], capture_output=True, text=True)
        if time.time() - t0 < 2:             # 바로 돌아왔으면(오류·밀린 메일) 헛돌지 않게
            time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
