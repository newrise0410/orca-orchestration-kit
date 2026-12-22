#!/usr/bin/env python3
"""현황과 정지 점검 (마스터·매니저 공용, 교훈 L-07·L-13).

  python3 orchestration/tools/status.py            # 요약: DAG · 투입 가능 · 메일함 미처리 · 진행 중 워커 · 정지 점검
  python3 orchestration/tools/status.py --stall    # 정지 점검만 (깨어날 때·대기 전에)
옵션: --warnings(DAG 경고 목록) --limit N(메시지 수, 기본 10) --stale-min M(커밋 없음 기준 분, 기본 60) --no-orca --json

정지 점검 판정 (한 줄씩, 이상이 없으면 '정상'):
  한도 정지   워커가 도는 구독(그 모델의 창)이 사용량 한도 100% → quota_switch.py (자동 전환, 곧 풀리면 대기)
  한도 풀림   대기로 둔 워커의 한도가 풀렸다 → quota_switch.py가 '이어서 하라'를 보낸다
  필터 중단   워커가 안전 필터·이용 정책 차단으로 끊겼다(살아 있어 보여도 일하지 않는다). 응답 블록·터미널 화면 끝·
              Orca escalation 메일(stopReason=errored)의 Last output에서 찾는다
              → quota_switch.py (진행분 보존 → 다른 구독으로 이어받기, 그 모델은 이 작업 후보에서 뺀다)
  오류 중단   errored escalation인데 한도도 차단 문구도 아님 → 메일의 Last output·worker-read로 직접 확인
  attention   Orca가 워커에 주의 표시(입력 대기 프롬프트 등) → worker-show / worker-read로 원인 확인
  슬롯 제한 꺼짐 이 기계에 flock이 없어 slot.sh가 제한 없이 돈다(병합 관문·전체 시험이 한꺼번에 돈다)
              → macOS `brew install flock`, Linux util-linux(대개 기본 설치)
  슬롯 대기   워커가 slot.sh 줄에서 기다린다(전체 시험 동시 수 제한). 일하지 않는 것이 아니라 차례를 기다리는 중이라 '커밋 없음' 대신
              이것을 보인다. 줄이 길면(대기 ≥ 슬롯 수 또는 10분 넘게) '슬롯 줄' 한 줄과 이 기계 기준 제안 슬롯 수를 같이 보인다
  긴 명령     진행 중 워커의 워크트리에서 시험·빌드 명령(watch.long_cmd_pattern)이 시간 제한 없이 watch.long_cmd_min(기본 30)분 넘게
              돈다(Linux /proc) → 화면 확인, 멈췄으면 `kill -ABRT <pytest pid>`로 스택을 남기고 끝낸다. run_logged.sh로 띄운 것은
              제한이 있어 줄에 '제한 N분'만 붙이고, 제한을 넘겨도 돌면 '긴 명령 제한 넘김'
  계정 확인 창 계정 전환(orca account select) 뒤 Claude 세션이 'This session belongs to another account' 창에 서 있다(화면 끝).
              한도 정지·확인 창 대기보다 먼저 본다(그 무렵 한도 조회는 옛 계정 값일 수 있다) → 사람이 'Copy to … and continue'를 고른다.
              Enter를 보내지 않는다(기본 선택이 Exit). 다음부터는 account_check.py(KF-27)
  확인 창 대기 워커가 사람만 답할 수 있는 확인 창에 서 있다(Orca worker-show waitingOnHuman·observation.agentWait).
              빈 변수 의심 rm이면 고쳐 쓸 꼴과 deny 명령을 같이 보인다(quota_watch 예약 점검이 승인 ID를 알면 스스로 거절한다)
  문맥 큼     진행 중 워커의 지금 문맥(세션 기록의 마지막 호출)이 status.context_warn_k(기본 300)천 토큰을 넘음 → 남은 일을 다음 차수로 자른다
  커밋 없음    진행 중인데 마지막 커밋과 이 투입의 시작 중 늦은 쪽이 stale-min보다 오래됨 → worker-read로 화면 끝 확인
              (보완 워커가 앞 차수와 같은 브랜치를 쓰면 앞 차수 커밋이 마지막 커밋이라, 투입 시각이 더 늦으면 그것을 기준으로 잰다)
  running 고아 tasks.yaml은 running인데 진행 중 워커가 없음 → 끝났으면 review/merged, 멈췄으면 재투입
              (워커가 worker_done을 보낸 지 status.transition_grace_min(기본 10)분 안이면 '전이 중'으로 머리 줄에만 적는다.
               그 시간을 넘기면 '전이 누락' → advance.py)
  할당 누락    진행 중 워커 0이고 투입 가능 작업이 있음 → launch.sh (일부러 미룬 작업은 tasks.yaml에 hold: <사유>)
  대기할 것 없음 진행 중 0 · 투입 가능 0 · 미답 질문 0 → 다음 작업을 DAG에 넣거나 종료
  워크트리 정리 끝난 워커 워크트리(작업 merged·변경 없음·진행 중 디스패치 없음)가 남아 있다 → worktree_sweep.py --apply
              (launch.sh가 한 시간에 한 번 저절로 한다. '확인 필요'는 커밋하지 않은 변경·머지 안 된 커밋·주인 없음)
  범위 결정 필요 같은 작업에서 같은 차단 계열(models.py feedback --category)이 review.scope_escalate_after(기본 2)회 연속
              → 한 번 더 고치기 대신 보장/범위 밖을 바꾸는 선택지(축소·기본 차단·범위 밖)를 마스터에 올린다(교훈 L-22)
  검토 반복   계열이 없거나 달라도 차단이 그보다 한 번 더 연속 → 같은 원인인지 보고 범위 선택지를 검토
메시지 ID를 같이 출력한다: 질문은 `orca orchestration reply --id <ID> --body ...`로 답한다.
"""
import argparse
import datetime as dt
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
import validate_dag  # noqa: E402


def orca_json(args):
    cli = kitlib.orca_cli()
    try:
        p = subprocess.run([cli, *args, "--json"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "error": {"message": str(e)}}
    out = (p.stdout or "").strip()
    try:
        return json.loads(out or "{}")
    except json.JSONDecodeError:
        try:
            return json.loads(out.splitlines()[-1]) if out else {"ok": False, "error": {"message": (p.stderr or "").strip()[:200]}}
        except (json.JSONDecodeError, IndexError):
            return {"ok": False, "error": {"message": (p.stderr or out).strip()[:200]}}


def inbox(rid, limit=100):
    """Run 메일함 → (메시지 목록, 오류). 본문은 --full로 읽는다(없으면 221자에서 잘려 escalation의 Last output이 빠진다).
    Orca 1.4.28x의 --full 목록에는 handled 칸이 없다(read·created_at만 온다) → 기본 목록을 한 번 더 읽어 ID로 handled를 채운다.
    전에는 이 칸이 없어 미처리 메일이 언제나 0으로 보였다."""
    sel = ["orchestration", "inbox", "--terminal", f"run:{rid}", "--limit", str(limit)]
    mb = orca_json(sel + ["--full"])
    msgs = (mb.get("result") or {}).get("messages") or []
    err = None if mb.get("ok", False) else (mb.get("error") or {}).get("message")
    if any("handled" not in m for m in msgs):
        plain = orca_json(sel)
        flags = {m.get("id"): m["handled"] for m in (plain.get("result") or {}).get("messages") or [] if "handled" in m}
        for m in msgs:
            if "handled" not in m:
                h = flags.get(m.get("id"), kitlib.msg_handled(m))
                if h is not None:
                    m["handled"] = h
    return msgs, err


STALE_STATES = ("review", "blocked", "running")


def stale_states(tasks, active_ids):
    """뒤 작업(이 작업을 deps로 둔 작업)이 모두 merged인데 자신은 review·blocked·running으로 남은 작업 → [(ID, 상태, [뒤 작업])].
    보완·재검증 사슬(A → A-b → A-c)에서 뒤 작업만 merged로 바꾸고 앞 작업을 그대로 두면 남은 작업을 뽑을 때 실제 잔여와 섞인다."""
    rev = {}
    for tid, t in tasks.items():
        for d in kitlib.as_list(t.get("deps")):
            rev.setdefault(str(d), []).append(str(tid))
    out = []
    for i in active_ids:
        st = str(tasks[i].get("status", "")).strip().lower()
        kids = rev.get(i) or []
        if st in STALE_STATES and kids and all(str(tasks[k].get("status", "")).strip().lower() in ("merged", "done") for k in kids):
            out.append((i, st, kids))
    return out


def venv_homes(repo, cfg):
    """워크트리마다 가상 환경(<env.venv>/pyvenv.cfg)을 지은 인터프리터 폴더(home) → {home: [워크트리 이름]}.
    워커가 인터프리터를 따로 받아 깔면 그 뒤에 지은 가상 환경이 전부 그것으로 지어진다(현장: 빌드 옵션이 다른 판이라 시험 181건 실패)."""
    venv = str(kitlib.cfg_get(cfg, "env.venv", ".venv") or ".venv")
    p = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True)
    homes = {}
    for ln in p.stdout.splitlines():
        if not ln.startswith("worktree "):
            continue
        wt = Path(ln[9:])
        try:
            text = (wt / venv / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = re.search(r"^home\s*=\s*(.+)$", text, re.M)
        if m:
            homes.setdefault(m.group(1).strip(), []).append(wt.name)
    return homes


def _tilde(p):
    h = str(Path.home())
    return "~" + p[len(h):] if p == h or p.startswith(h + "/") else p


def venv_lines(s):
    homes = s.get("venv_homes") or {}
    if not homes:
        return []
    want = str(kitlib.cfg_get(s.get("_cfg") or {}, "env.python", "") or "").strip()
    if want:
        want_p = os.path.expanduser(want)   # 링크로 걸린 인터프리터(/usr/local/bin/python3 → /usr/bin/python3.12)는 두 폴더 다 맞는 것으로 본다
        ok = {os.path.realpath(os.path.dirname(want_p)), os.path.dirname(os.path.realpath(want_p))}
        bad = {h: w for h, w in homes.items() if os.path.realpath(h) not in ok}
        ref = f"기준 {_tilde(os.path.dirname(want))}(kit.yaml env.python)"
    elif len(homes) > 1:
        top = max(len(w) for w in homes.values())
        tops = [h for h in homes if len(homes[h]) == top]
        if len(tops) > 1:   # 동수: 어느 쪽이 맞는지 알 수 없다 → 다 보인다
            bad = dict(homes)
            ref = "어느 쪽이 기준인지 알 수 없다(동수) — kit.yaml env.python에 시스템 인터프리터 경로를 적는다"
        else:
            main = tops[0]
            bad = {h: w for h, w in homes.items() if h != main}
            ref = f"다수 {_tilde(main)}({len(homes[main])}개) — 기준을 고정하려면 kit.yaml env.python"
    else:
        return []
    if not bad:
        return []
    parts = [f"{_tilde(h)}({', '.join(w[:4])}{' …' if len(w) > 4 else ''})" for h, w in sorted(bad.items())]
    return [f"인터프리터 불일치 {sum(len(w) for w in bad.values())}개: {' · '.join(parts)} · {ref} → 그 워크트리의 가상 환경을 "
            "시스템 인터프리터로 다시 짓고, 그 인터프리터로 돌린 시험 결과는 다시 본다(AGENTS.md 환경: 인터프리터를 설치하지 않는다)"]


DECISION_RX = re.compile(r"^\s*[-*]\s*\[ \]\s*(.+)$")


def pending_decisions(repo, cfg):
    """사용자 결정 대기 목록(기본 orchestration/state/decisions_pending.md의 '- [ ] <날짜> <요지>' 줄) → [{text, days}]."""
    rel = str(kitlib.cfg_get(cfg, "paths.decisions_pending", "orchestration/state/decisions_pending.md"))
    try:
        lines = (Path(repo) / rel).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out, fence = [], False
    for ln in lines:
        if ln.lstrip().startswith("```"):
            fence = not fence
            continue
        m = None if fence else DECISION_RX.match(ln)
        if not m:
            continue
        text, days = m.group(1).strip(), None
        d = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
        if d:
            try:
                days = (dt.date.today() - dt.date(int(d.group(1)), int(d.group(2)), int(d.group(3)))).days
            except ValueError:
                pass
        out.append({"text": text, "days": days})
    return out


def hygiene_lines(s, live_ids=None):
    """Orca 없이도 알 수 있는 것: 사용자 결정 대기, 갱신되지 않은 작업 상태, 인터프리터 불일치. live_ids: 진행 중 워커의 작업 ID(모르면 None)."""
    out = []
    dec = s.get("decisions") or []
    if dec:
        old = max((d["days"] for d in dec if d["days"] is not None), default=None)
        out.append(f"사용자 결정 대기 {len(dec)}건" + (f"(가장 오래된 것 {old}일째)" if old else "") + ": "
                   + " / ".join(d["text"][:60] for d in dec[:3]) + (" …" if len(dec) > 3 else "")
                   + " → 답이 없어도 되는 일은 계속하고, 마스터가 사용자에게 다시 올린다")
    st = [x for x in (s.get("stale_states") or [])
          if not (x[1] == "running" and (live_ids is None or x[0] in live_ids))]   # 워커가 도는 running은 그대로 둔다(Orca를 못 보면 running은 판정하지 않는다)
    if st:
        out.append(f"상태 미갱신 {len(st)}건: " + ", ".join(f"{i}({state} ← {'·'.join(kids[:3])} merged)" for i, state, kids in st[:6])
                   + (" …" if len(st) > 6 else "") + " → 실제로 끝났으면 python3 orchestration/tools/task_status.py <ID> merged "
                   f"(후보: {' '.join(i for i, _, _ in st)}. 자동으로 바꾸지 않는다)")
    return out + venv_lines(s)


def all_workers(run_id, pages=20):
    """Run의 워커 전부(100개씩 페이지를 넘긴다). run_id가 비면 이 코디네이터의 기본 Run."""
    out, cursor = [], None
    for _ in range(pages):
        args = ["orchestration", "worker-list"] + (["--run", run_id] if run_id else []) + ["--limit", "100"] + (["--cursor", cursor] if cursor else [])
        d = orca_json(args)
        if not d.get("ok", False):
            return out, (d.get("error") or {}).get("message", "조회 실패")
        r = d.get("result") or {}
        out += r.get("workers") or []
        cursor = r.get("nextCursor")
        if not cursor:
            break
    return out, None


def ago(ts):
    if not ts:
        return "?"
    m = int((time.time() - ts) // 60)
    return f"{m}분 전" if m < 120 else f"{m // 60}시간 {m % 60}분 전"


def last_commit(path):
    p = subprocess.run(["git", "-C", str(path), "log", "-1", "--format=%ct"], capture_output=True, text=True)
    return int(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip().isdigit() else None


def kit_id_of(title, ids):
    """Orca 작업 제목 → 키트 작업 ID. 'X-01', 'X-01-RV', 'X-01 retry-r1' 꼴."""
    head = (title or "").split()[0] if title else ""
    if head in ids:
        return head
    m = re.match(r"(.+?)-RV(?:-.+)?$", head)
    return m.group(1) if m and m.group(1) in ids else None


def done_times(msgs):
    """작업 Run 메일함의 worker_done → {dispatch: 보고 시각}. 워커가 끝난 뒤 다음 전이(검토 투입·상태 갱신)까지의 틈을 재는 데 쓴다."""
    out = {}
    for m in msgs:
        if m.get("type") != "worker_done":
            continue
        pl = m.get("payload")
        if isinstance(pl, str):
            try:
                pl = json.loads(pl)
            except ValueError:
                pl = None
        did = (pl or {}).get("dispatchId") if isinstance(pl, dict) else None
        ts = kitlib.msg_epoch(m)
        if did and ts:
            out[did] = max(ts, out.get(did, 0))
    return out


def transitions(s, now=None):
    """running인데 진행 중 워커가 없는 작업을 둘로 나눈다 → (전이 중 [(id, 끝난 지 초)], 고아 [(id, 끝난 지 초 | None)]).

    워커가 worker_done을 보낸 직후에는 매니저가 advance.py로 검토를 내거나 상태를 바꾸는 중이다. 그 틈(status.transition_grace_min,
    기본 10분)에 현황을 보면 '진행 0 · running 고아'로 보여 마스터가 worker-show로 다시 확인해야 했다(현장: 보고 44초 뒤에 본 현황)."""
    o = s.get("orca") or {}
    now = now or time.time()
    grace = kitlib.cfg_get(s.get("_cfg") or {}, "status.transition_grace_min", 10)
    grace = float(10 if grace in (None, "") else grace) * 60
    live = {w["kit_id"] for w in o.get("workers") or []}
    done_at = o.get("done_at") or {}
    last = {}
    for w in (o.get("by_dispatch") or {}).values():
        if w.get("kit_id") and w["dispatch"] in done_at:
            last[w["kit_id"]] = max(done_at[w["dispatch"]], last.get(w["kit_id"], 0))
    moving, orphan = [], []
    seat = s.get("seat_wait") or {}
    jobbed = {str(j.get("tid")) for j in ((s.get("jobs") or {}).get("items") or [])}   # 배경 사전 시험·관문을 기다린다(결과는 다음 advance가 받는다)
    jobbed |= set(s.get("gate_after") or {})      # 앞 작업 대기: 앞 작업이 병합되면 advance가 관문을 다시 세운다
    for i in s.get("running") or []:
        if i in live or i in seat or i in jobbed:   # 자리 대기: 검토·보완 투입이 구독 상한 때문에 미뤄져 있다(다음 advance가 낸다)
            continue
        age = now - last[i] if i in last else None
        (moving if age is not None and 0 <= age <= grace else orphan).append((i, age))
    return moving, orphan


def moving_note(s):
    mv = transitions(s)[0] if s.get("orca") else []
    return (" · 전이 중 " + ", ".join(f"{i}({max(0, int(age // 60))}분 전 보고)" for i, age in mv)
            + " — 매니저가 다음 단계(검토 투입·상태 갱신)를 처리하는 중") if mv else ""


SLOT_LONG_MIN = 10   # 이보다 오래 기다리면 '슬롯 줄'을 정지 점검에 올린다


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except (ValueError, ProcessLookupError):
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


SLOT_CLASS = {"gate": "관문", "check": "사전 시험", "worker": "워커", "load": "부하 대기"}


def slot_waits(g):
    """대기의 부류별 수: '(관문 1 · 사전 시험 2 · 워커 3)' — 모두 워커면 빈 문자열."""
    n = {}
    for w in g["waiters"]:
        n[w.get("cls") or "worker"] = n.get(w.get("cls") or "worker", 0) + 1
    return "" if set(n) <= {"worker"} else "(" + " · ".join(f"{SLOT_CLASS[k]} {n[k]}" for k in SLOT_CLASS if k in n) + ")"


def slot_state(repo, cfg):
    """slot.sh 줄 → {이름: {n, conf, note, holders[], waiters[]}}. 각 항목 {since, pid, worktree, cmd, slot, n, nsrc}. 죽은 프로세스의 표시는 뺀다.
    n = 실제로 쓰는 슬롯 수: 표시에 적힌 수(잡은 것·기다리는 것 중 가장 큰 것), 적힌 것이 없으면(옛 판) 설정 conf(KIT_SLOTS_<이름> → kit.yaml slots.<이름> → 1).
    둘이 다르면 note에 출처를 적는다(현장: 워커가 -n 3을 주고 kit.yaml에는 없어 '사용 3/1'로 보였다)."""
    out = {}
    for ent in kitlib.slot_entries(repo):
        g = out.setdefault(ent.pop("name"), {"n": 1, "holders": [], "waiters": []})
        if ent["tag"]:      # 배경 줄의 일(관문·사전 시험): 워크트리 이름 대신 무엇의 관문인지 보인다
            k, _, t = ent["tag"].partition(":")
            ent["who"] = f"{SLOT_CLASS.get(k, k)} {t}"
        (g["holders"] if ent["slot"] else g["waiters"]).append(ent)
    for name, g in out.items():
        var = "KIT_SLOTS_" + re.sub(r"[^A-Za-z0-9_]", "_", name)
        env = os.environ.get(var)
        raw = kitlib.cfg_get(cfg, f"slots.{name}", None)
        try:
            conf = max(1, int(env or (1 if raw in (None, "") else raw) or 1))
        except (TypeError, ValueError):
            conf = 1
        top = max((e for e in g["holders"] + g["waiters"] if e.get("n")), key=lambda e: e["n"], default=None)
        g["conf"], g["n"], g["note"] = conf, (top["n"] if top else conf), ""
        if top and top["n"] != conf:
            used = {"-n": f"명령의 -n {top['n']}", "env": f"명령 쪽 {var} {top['n']}"}.get(top.get("nsrc"), f"명령이 잡을 때 {top['n']}")
            cfgd = f"{var} {conf}" if env else f"kit.yaml slots.{name} " + (f"{conf}" if raw not in (None, "") else f"없음(기본 {conf})")
            g["note"] = f"({used} · {cfgd})"
        order = slot_order(repo, name)
        g["order"] = order
        age = kitlib.cfg_get(cfg, "flow.slot_age_min", 90)
        try:
            age = float(90 if age in (None, "") else age)
        except (TypeError, ValueError):
            age = 90.0
        now = time.time()
        crank = lambda e: 0 if (age > 0 and now - e["since"] >= age * 60) else {"gate": 0, "check": 1}.get(e.get("cls"), 2)
        # slot.sh와 같은 차례: 부류(오래 기다린 것은 관문과 같게) → 지정 순서 → 온 시각
        up = [x.upper() for x in order]     # slot.sh처럼 대소문자를 보지 않는다(작업 ID는 Orca 브랜치에서 소문자로 온다, KF-19)
        g["waiters"].sort(key=lambda e: (crank(e), up.index(str(e.get("id") or "").upper()) if str(e.get("id") or "").upper() in up else len(order) + 1, e["since"]))
    return out


def slot_order(repo, name):
    """slot.sh --order로 적은 지정 순서(작업 ID 목록). 없으면 []."""
    d = kitlib.slots_dir(repo)
    try:
        return [x.split()[0] for x in (d / f"{name}.order").read_text(encoding="utf-8").splitlines() if x.strip()] if d else []
    except OSError:
        return []


def _same_tree(a, b):
    try:
        return bool(a and b) and Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def flock_missing():
    """slot.sh가 쓰는 flock(1)이 PATH에 없는가. 없으면 slot.sh는 경고 한 줄만 남기고 제한 없이 실행한다(macOS에는 기본으로 없다)."""
    import shutil
    return shutil.which("flock") is None


def slot_lines(s):
    """정지 점검의 '슬롯 줄' — 대기가 슬롯 수 이상이거나 오래 기다리는 이름마다 한 줄. flock이 없으면 '슬롯 제한 꺼짐'을 먼저."""
    lines, now = [], time.time()
    if s.get("flock_missing"):
        lines.append("슬롯 제한 꺼짐: flock이 없어 slot.sh가 제한 없이 돈다(병합 관문·전체 시험이 동시에 돌 수 있다) → "
                     "macOS `brew install flock`, Linux util-linux. 워커·drive가 도는 셸의 PATH에서도 보여야 한다")
    for name, g in sorted((s.get("slots") or {}).items()):
        ws = g["waiters"]
        if not ws:
            continue
        longest = (now - min(w["since"] for w in ws)) / 60
        if len(ws) < g["n"] and longest < SLOT_LONG_MIN:
            continue
        held = ", ".join(f"{h.get('who') or Path(h['worktree']).name} {int((now - h['since']) // 60)}분" for h in g["holders"]) or "?"
        ln = f"슬롯 줄 '{name}': 사용 {len(g['holders'])}/{g['n']}{g.get('note', '')} ({held}) · 대기 {len(ws)}{slot_waits(g)} · 최장 {int(longest)}분"
        if g.get("order"):
            ln += f" · 지정 순서 {' → '.join(g['order'][:6])}{' …' if len(g['order']) > 6 else ''} · 다음 {ws[0].get('id') or Path(ws[0]['worktree']).name}"
        sp = s.get("machine") or {}
        if name == "test" and sp.get("suggest", 0) > g["n"]:
            ln += (f" → 이 기계(코어 {sp.get('cores')}·메모리 {sp.get('mem_gib')} GiB) 기준 제안 {sp['suggest']}: "
                   f"kit.yaml slots.test: {sp['suggest']} (시험 하나의 메모리를 재 보고 정한다)")
        else:
            ln += " → 앞 실행이 멈췄는지 worker-read로 본다(슬롯을 늘릴 여유가 없으면 그대로 둔다)"
        lines.append(ln)
    return lines


def collect(repo, cfg, a):
    data, tasks = kitlib.all_tasks(repo, cfg)
    active_ids = [str(t["id"]) for t in data.get("tasks") or [] if isinstance(t, dict) and t.get("id") is not None]
    res = validate_dag.validate(kitlib.tasks_path(repo, cfg).read_text(encoding="utf-8"), cfg, kitlib.load_archive(repo, cfg))
    st = {}
    for k in active_ids:
        s = str(tasks[k].get("status", "todo")).lower()
        st[s] = st.get(s, 0) + 1
    out = {"_cfg": cfg, "project": kitlib.cfg_get(cfg, "project.name", ""), "dag": {"errors": res["errors"], "warnings": res["warnings"],
           "tasks": len(active_ids), "archived": res["stats"].get("archived", 0), "status": st},
           "ready": [i for i in active_ids if kitlib.is_ready(tasks[i], tasks, cfg)],
           "gates_ready": [i for i in active_ids if kitlib.is_gate(tasks[i], cfg)
                           and str(tasks[i].get("status", "todo")).lower() in ("todo", "ready") and not kitlib.open_deps(tasks[i], tasks, cfg)],
           "held": [(i, str(tasks[i]["hold"])) for i in active_ids if tasks[i].get("hold")
                    and str(tasks[i].get("status", "todo")).lower() != "merged"],
           "running": [i for i in active_ids if str(tasks[i].get("status", "")).lower() == "running"],
           "orca": None}
    out["stale_states"] = [list(x) for x in stale_states(tasks, active_ids)]
    out["decisions"] = pending_decisions(repo, cfg)
    try:
        out["venv_homes"] = venv_homes(repo, cfg)
    except Exception:  # noqa: BLE001 — 현황은 이 점검이 깨져도 나와야 한다
        out["venv_homes"] = {}
    ip = repo / ".orca-kit/installed.json"
    if ip.is_file():
        try:
            out["installed_kit"] = json.loads(ip.read_text(encoding="utf-8")).get("kit_version")
        except json.JSONDecodeError:
            pass
    try:
        out["scope_resolved"] = []
        out["scope_flags"] = scope_flags(repo, cfg, tasks, resolved=out["scope_resolved"])
    except Exception:  # noqa: BLE001 — 현황은 기록이 깨져도 나와야 한다
        out["scope_flags"] = []
    try:   # advance.py가 '구독이 모두 동시 상한·한도'라 미뤄 둔 투입(다음 실행이 낸다) — 고아·전이 누락으로 보지 않는다
        import store
        wl = list((store.kv_get(repo, "advance", {}) or {}).get("waiting") or []) + list((store.kv_get(repo, "launch_wait", {}) or {}).get("items") or [])
        out["seat_wait"] = {str(w["tid"]): {"kind": w.get("kind"), "since": w.get("ts")} for w in wl if isinstance(w, dict) and w.get("tid")}
    except Exception:  # noqa: BLE001
        out["seat_wait"] = {}
    try:   # 앞 작업 대기(gate.py rc 9): 아직 병합되지 않은 작업의 커밋을 품어 관문이 멈췄다 → 앞 작업이 병합되면 advance가 다시 세운다
        out["gate_after"] = {str(k): v for k, v in (store.kv_get(repo, "gate_after", {}) or {}).items() if isinstance(v, dict)}
    except Exception:  # noqa: BLE001
        out["gate_after"] = {}
    try:   # 통합 시험(v0.38): 통합 브랜치 끝의 전체 시험 결과
        import inttest
        out["inttest"] = inttest.lines(repo, cfg)
    except Exception:  # noqa: BLE001
        out["inttest"] = []
    try:   # 배경 작업 줄(병합 관문·사전 시험: jobs.py)과 지금 도는 키트 도구 — 사전 시험을 기다리는 작업을 고아·전이 누락으로 보지 않는다
        import jobs
        out["jobs"] = jobs.snapshot(repo)
        try:   # 관문 줄의 대기·실행 시간과 시간당 검토 투입 수(병목이 어디인지 본다)
            now_ = time.time()
            rv = sum(1 for r in routing.read_dispatch(repo, set(tasks)) if r.get("mode") == "review" and now_ - (started_ts(r.get("ts")) or 0) <= 3600)
            out["throughput"] = {"text": jobs.stats_text(jobs.stats(repo, now_)), "reviews": rv}
            try:      # 흔들린 시험(떨어졌다가 그 시험만 따로 다시 돌려 통과): 되풀이되는 것은 시험을 고칠 일이다
                import gate as gate_mod
                out["throughput"]["flaky"] = gate_mod.flaky_text(gate_mod.flaky_stats(kitlib.slots_dir(repo).parent, now_ - 7 * 86400))
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            out["throughput"] = {}
    except Exception:  # noqa: BLE001
        out["jobs"] = {"items": [], "runner": False}
    try:
        out["tools_running"] = [list(x) for x in kitlib.run_holders(repo, phase=True)]
    except Exception:  # noqa: BLE001
        out["tools_running"] = []
    try:
        out["review_rounds"] = review_rounds(repo, tasks)
    except Exception:  # noqa: BLE001
        out["review_rounds"] = {}
    try:
        iu = kitlib.inotify_usage()
        out["inotify"] = {"used": iu[0], "max": iu[1]} if iu else None
    except Exception:  # noqa: BLE001
        out["inotify"] = None
    out["flock_missing"] = flock_missing()
    try:
        out["slots"] = slot_state(repo, cfg)
        if out["slots"]:
            c, mg = kitlib.machine_spec()
            out["machine"] = {"cores": c, "mem_gib": round(mg) if mg else None, "suggest": kitlib.suggest_slots(c, mg)}
    except Exception:  # noqa: BLE001
        out["slots"] = {}
    if a.no_orca:
        return out
    o = {"mail": {}, "workers": [], "settled": {}, "error": None}
    for label, rid in (("마스터", kitlib.cfg_get(cfg, "orca.master_run", "")), ("매니저(작업 Run)", kitlib.cfg_get(cfg, "orca.work_run", ""))):
        if not rid:
            continue
        msgs, merr = inbox(rid)
        o["mail"][label] = {"run": rid, "error": merr, "unhandled": [m for m in msgs if kitlib.msg_handled(m) is False]}
        if rid == kitlib.cfg_get(cfg, "orca.work_run", ""):
            o["escalations"] = [m for m in msgs if m.get("type") == "escalation"]
            o["done_at"] = done_times(msgs)
    wr = kitlib.cfg_get(cfg, "orca.work_run", "")
    if wr:
        ws, err = all_workers(wr)
        o["error"] = err
        tl = orca_json(["orchestration", "task-list", "--run", wr])
        titles = {t.get("id"): t.get("title") for t in (tl.get("result") or {}).get("tasks") or []}
        idset = set(tasks)
        o["by_dispatch"] = {}
        for w in ws:
            state = str(w.get("state"))
            t_ = titles.get(w.get("taskId")) or ""
            o["by_dispatch"][w.get("dispatchId")] = {"dispatch": w.get("dispatchId"), "title": t_, "kit_id": kit_id_of(t_, idset),
                                                     "state": state, "liveness": w.get("liveness"), "terminalState": w.get("terminalState"),
                                                     "workspace": kitlib.workspace_path(w.get("workspace"))}
            if state in kitlib.SETTLED_WORKER_STATES:
                o["settled"][state] = o["settled"].get(state, 0) + 1
                continue
            title = titles.get(w.get("taskId")) or ""
            wsp = kitlib.workspace_path(w.get("workspace"))
            o["workers"].append({"dispatch": w.get("dispatchId"), "title": title, "kit_id": kit_id_of(title, idset),
                                 "state": state, "liveness": w.get("liveness"), "attention": w.get("attention") or [],
                                 "workspace": wsp, "last_commit": last_commit(wsp) if wsp and Path(wsp).is_dir() else None})
    for w in o["workers"]:
        for name, g in (out.get("slots") or {}).items():
            for e in g["holders"] + g["waiters"]:
                if _same_tree(e["worktree"], w["workspace"]):
                    e["who"] = w["kit_id"] or w["title"] or w["dispatch"]
                    w["slot_hold" if e["slot"] else "slot_wait"] = dict(e, name=name, n=g["n"], used=len(g["holders"]),
                                                                         pos=None if e["slot"] else g["waiters"].index(e) + 1)
    out["orca"] = o
    # 모델 라우팅: 진행 중 워커의 구독·모델, 구독별 동시 상한, 쿨다운
    try:
        catalog, pol = routing.load(repo)
        rows = {r["did"]: r for r in routing.read_dispatch(repo, set(tasks))}
        by = {}
        for w in o["workers"]:
            r = rows.get(w["dispatch"]) or {}
            w["model"] = (r.get("key") or r.get("model") or "") if r else ""
            w["agent"], w["key"], w["mode"] = r.get("agent", ""), r.get("key", ""), r.get("mode", "")
            w["model_id"] = r.get("model", "")
            w["started"] = started_ts(r.get("ts"))
            w["title"] = w.get("title") or str(r.get("title") or "")   # Orca가 제목을 주지 않은 투입(조사 워커 등)은 투입 기록의 제목으로
            if r.get("agent"):
                t_ = tasks.get(r.get("kit_id")) or {}
                waiting_l1 = str(t_.get("layer")) == "L1" and any(
                    str((tasks.get(d) or {}).get("layer")) == "L2" and str((tasks.get(d) or {}).get("status", "")).lower() != "merged"
                    for d in kitlib.as_list(t_.get("deps")))
                if waiting_l1:   # 머지 지시를 기다리는 통합 세션: 구독 동시 상한에 세지 않는다(routing.running_by_agent와 같은 규칙)
                    w["standby"] = True
                    continue
                by[r["agent"]] = by.get(r["agent"], 0) + 1
        out["quota_stalls"] = quota_stalls(repo, catalog, pol, o["workers"])
        try:
            import worktree_sweep
            wts, werr = worktree_sweep.orca_worktrees(repo, cfg)
            if not werr:
                allw = [dict(w, dispatchId=w["dispatch"]) for w in (o.get("by_dispatch") or {}).values()]
                res = worktree_sweep.classify(repo, cfg, tasks, allw, wts)
                out["sweep"] = {"safe": [i["name"] for v, _, i in res if v == worktree_sweep.SAFE],
                                "check": [i["name"] for v, _, i in res if v == worktree_sweep.CHECK]}
        except Exception:  # noqa: BLE001 — 현황은 정리 판정이 깨져도 나와야 한다
            pass
        out["turn_stops"], out["error_stops"] = ([], []) if getattr(a, "no_read", False) else \
            turn_stops(repo, o, rows, {q["dispatch"] for q in out["quota_stalls"]}, tasks)
        acct = {x["dispatch"] for x in out["turn_stops"] if x.get("kind") == "account"}
        out["quota_stalls"] = [q for q in out["quota_stalls"] if q["dispatch"] not in acct]
        out["runs"] = run_marks(repo)
        out["long_cmds"] = long_cmds(cfg, o["workers"], out["runs"], out.get("slots"))
        ctx_warn = float(kitlib.cfg_get(cfg, "status.context_warn_k", 300) or 300) * 1000
        for w in o["workers"]:
            for m_ in out["runs"]:
                if _same_tree(m_["worktree"], w["workspace"]) or _under(m_["worktree"], w["workspace"]):
                    w["run"] = m_
            if not getattr(a, "no_read", False):
                hw = human_wait(w["dispatch"])
                if hw:
                    aid, atext = approval_id(o, w["dispatch"])
                    hw.update(approval=aid, rm_unsafe=bool(RM_UNSAFE_RX.search(hw["text"] + " " + atext)))
                    w["human_wait"] = hw
            try:
                import usage
                u = usage.latest(w["workspace"], since=(w["started"] - 60) if w.get("started") else time.time() - 2 * 86400) \
                    if w["workspace"] else None
            except Exception:  # noqa: BLE001
                u = None
            if u:
                w["context"] = {"last": u["last"], "calls": u["calls"], "total": u["total"], "over": u["last"] > ctx_warn}
        # 매니저 세션의 지금 문맥: 오래 살수록 불어나고, 호출마다 그만큼 다시 읽는다.
        # 마스터도 저장소 루트에서 돈다 → '루트의 가장 최근 세션'이 아니라 매니저 명세(dispatch ID)로 시작한 세션을 잰다.
        # 매니저로 가려지는 세션이 없으면 재지 않는다(틀린 세션을 재서 알리느니 알리지 않는다)
        try:
            import usage
            ms = usage.root_session(repo, cfg, "manager", since=time.time() - 3600)   # 한 시간 안에 움직인 세션만(끝난 옛 세션은 알리지 않는다)
            ru = usage.summarize(ms["kind"], ms["file"]) if ms else None
            mwarn = float(kitlib.cfg_get(cfg, "status.manager_context_warn_k", 200) or 200) * 1000
            # 교체 기준은 기본선 기준이다: 첫 호출 문맥(하네스 + 명세) + status.manager_context_grow_k(기본 130k). 절대 상한(manager_context_warn_k)도 그대로 본다.
            # 기본 문맥을 줄였는데 고정 200k로만 보면 줄인 만큼 더 불어난 뒤에야 넘긴다(호출마다 다시 읽는 양은 그대로다)
            gk = kitlib.cfg_get(cfg, "status.manager_context_grow_k", 130)
            grow = float(130 if gk in (None, "") else gk) * 1000
            if ru:
                base = ru.get("base", 0) or 0
                lim = min(mwarn, base + grow) if grow > 0 and base else mwarn
                out["root_context"] = {"last": ru["last"], "calls": ru["calls"], "total": ru["total"], "over": ru["last"] > lim, "warn": lim,
                                       "session": Path(ms["file"]).stem[:8], "exact": bool(ms["current"]), "base": base,
                                       "by": "base" if lim < mwarn else "cap"}
                # 역할 경계: 매니저가 요약 도구를 거치지 않고 직접 읽은 양(소스·시험 로그·보고서 전문)과 손으로 쓴 명세 파일 수
                if ms["kind"] == "claude":
                    gr_ = usage.growth(ms["file"]) or {}
                    rk = kitlib.cfg_get(cfg, "status.manager_raw_warn_k", 20)
                    rlim = float(20 if rk in (None, "") else rk) * 1000
                    out["root_context"].update(raw=gr_.get("raw", 0), raw_n=gr_.get("raw_n", 0), wrote=gr_.get("wrote", 0),
                                               raw_over=bool(rlim > 0 and (gr_.get("raw", 0) > rlim or gr_.get("wrote", 0) >= 3)))
        except Exception:  # noqa: BLE001
            pass
        try:
            out["quota_waits"] = json.loads((routing.state_dir(repo) / "quota_wait.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            out["quota_waits"] = {}
        out["models"] = {"enabled": routing.enabled(pol), "running": by,
                         "caps": routing.concurrent_caps(pol), "cooldowns": routing.read_cooldowns(repo)}
    except Exception as e:  # noqa: BLE001 — 현황은 라우팅 설정이 깨져도 나와야 한다
        out["models"] = {"error": str(e)[:160]}
    return out


# 안전 필터·이용 정책 차단 문구(CLI마다 다르다).
# transcript(응답 블록): 마지막 assistant 응답 두 개의 글·오류 블록에서 부분 일치. 도구 결과(읽은 파일·시험 출력)는 보지 않는다.
FILTER_PATTERNS = [
    r"usage polic(?:y|ies)",
    r"content (?:polic(?:y|ies)|filter(?:ing)?)",
    r"(?:prompt|request|content|response|input|output|message)s? (?:was|were|has been|is|are) (?:flagged|blocked|filtered)",
    r"flagged as (?:potentially )?(?:violating|unsafe|harmful)",
    r"blocked (?:due to|by|for) (?:safety|the safety|content|polic)",
    r"finish_?reason\W{0,4}(?:safety|content_filter|recitation|prohibited_content)",
    r"(?:cyber ?security|safety) polic(?:y|ies)",
    r"invalid_prompt",
    r"this content can['’]t be shown",
    r"extra care with some [\w-]+ requests",
]
FILTER_RX = re.compile("|".join(FILTER_PATTERNS), re.I)
# 화면(터미널 끝 · escalation 메일의 Last output): 검토 대상 문서 글이 섞이므로 안내 블록의 고정 줄과 **줄 전체가** 맞을 때만.
# codex는 이 안내를 응답 블록으로 남기지 않고 화면에만 찍는다(현장 확인).
SCREEN_LINES = [
    r"This content can['’]t be shown\.?",                         # codex 안전 필터 안내 첫 줄
    r"We take extra care with some [\w-]+ requests\b.*",           # 그다음 줄
    r"API Error:.*\bUsage Policy\b.*",                             # Claude Code 이용 정책 차단
]
SCREEN_RX = [re.compile(x, re.I) for x in SCREEN_LINES]


def screen_match(text):
    """화면 글에서 차단 안내 줄 → 그 줄 | None. 줄 앞의 아이콘·글머리(ⓘ • * - >)와 공백은 떼고 줄 전체로 맞춘다."""
    for ln in str(text or "").splitlines():
        t = re.sub(r"^[\sⓘℹ•*>\-│|]+", "", ln).strip()
        if t and any(rx.fullmatch(t) for rx in SCREEN_RX):
            return " ".join(t.split())[:160]
    return None


def _strings(o):
    """worker-read --source terminal 결과에서 글을 모두 모은다(꼴이 정해져 있지 않다). 메타데이터 칸만 뺀다 —
    판정은 고정 안내 줄과 줄 전체가 맞아야 하므로 글을 넉넉히 모아도 오탐하지 않는다."""
    skip = {"cursor", "dispatchId", "taskId", "runId", "source", "provider", "status", "sourceIdentity", "fallbackReason",
            "id", "warnings", "clipping", "projection", "model", "host"}
    if isinstance(o, str):
        return [o]
    if isinstance(o, list):
        return [x for v in o for x in _strings(v)]
    if isinstance(o, dict):
        return [x for k, v in o.items() if k not in skip for x in _strings(v)]
    return []


def turn_stop(did, tail=2, screen=True):
    """워커 중단 사유 → {'kind': 'filter', 'evidence', 'source'} | None.
    transcript의 마지막 응답 → (없으면) 터미널 화면 끝. 끝난 워커는 화면이 해제돼 읽을 수 없다(메일 쪽은 turn_stops가 본다)."""
    d = orca_json(["orchestration", "worker-read", "--dispatch", did, "--limit", "8"])
    msgs = (((d.get("result") or {}).get("transcript") or {}).get("messages") or []) if d.get("ok") else []
    texts = []
    for m in [x for x in msgs if x.get("role") != "tool"][-tail:]:
        for b in m.get("blocks") or []:
            if b.get("type") in ("text", "error", "notice", "status") or "error" in str(b.get("type", "")):
                texts.append(str(b.get("text") or b.get("message") or b.get("error") or ""))
        if m.get("error"):
            texts.append(str(m.get("error")))
    for t in texts:
        for ln in t.splitlines():
            if FILTER_RX.search(ln):
                return {"kind": "filter", "evidence": " ".join(ln.split())[:160], "source": "응답"}
    if screen:
        txt = screen_text(did)
        ev = account_match(txt)
        if ev:
            return {"kind": "account", "evidence": ev, "source": "화면"}
        ev = screen_match(txt)
        if ev:
            return {"kind": "filter", "evidence": ev, "source": "화면"}
    return None


def account_fix():
    try:
        import account_check
        return account_check.FIX
    except Exception:  # noqa: BLE001
        return "사람이 그 터미널에서 'Copy to … and continue'를 고른다(Enter를 보내지 않는다)"


def screen_text(did):
    """워커 터미널 화면 끝(글) — 못 읽으면 빈 글."""
    d = orca_json(["orchestration", "worker-read", "--dispatch", did, "--source", "terminal", "--limit", "80"])
    if not d.get("ok"):
        return ""
    r = d.get("result") or {}
    tail = (r.get("terminal") or {}).get("tail") if isinstance(r.get("terminal"), dict) else None   # 실제 꼴: terminal.tail = 화면 줄 목록
    return "\n".join(map(str, tail)) if isinstance(tail, list) else "\n".join(_strings(r))


# 계정 전환 뒤 Claude Code가 띄우는 확인 창(KF-27). 화면 끝 30줄에서만 본다(대화 속 인용과 섞이지 않게)
ACCOUNT_RX = re.compile(r"This session belongs to another account", re.I)


def account_match(text):
    lines = [ln for ln in str(text or "").splitlines() if ln.strip()][-30:]
    for ln in lines:
        if ACCOUNT_RX.search(ln) and len(ln) < 200:
            return " ".join(re.sub(r"^[\sⓘℹ•*>\-│|]+", "", ln).split())[:160]
    return None


def last_output(body):
    """escalation 메일 본문의 'Last output:' 칸(Orca가 붙이는 화면 끝 캡처)."""
    m = re.search(r"Last output:\s*(.*)", str(body or ""), re.S | re.I)
    return m.group(1) if m else ""


# 한도로 멈춘 워커도 errored escalation을 보낸다(예: agy "⚠ Individual quota reached … Resets in 2h22m"). 한도는 '한도 정지'가 맡는다.
# 'hit your weekly limit'(Grok)처럼 한도의 종류가 사이에 낀 꼴도 받는다(현장: 'usage'만 받아 주간 한도 정지를 놓쳤다)
QUOTA_KIND = r"(?:usage |weekly |daily |monthly |session |hourly |\d+[- ]?(?:hour|h|day|d) |rate )?"
# 크레딧 소진('Your workspace is out of credits', KF-29)도 한도다: 계정을 바꾸거나 충전할 때까지 같은 워커는 이어지지 않는다
CREDIT_RX = r"out of credits|credit balance is too low|(?:insufficient|no (?:remaining )?) credits"
QUOTA_SCREEN_RX = re.compile(r"quota (?:reached|exceeded)|usage limit|rate limit|hit your " + QUOTA_KIND + r"limit|resets in \d|limit will reset|" + CREDIT_RX, re.I)


# 화면 문구만으로 '한도 정지'로 넘길 때 쓰는 좁은 꼴: 구독 CLI의 한도 안내 문장. 시험 출력·오류 문장 속의 'rate limit' 같은 낱말은 받지 않는다
QUOTA_STOP_RX = re.compile(r"quota (?:reached|exceeded)|hit your " + QUOTA_KIND + r"limit|(?:usage|weekly|daily|monthly|session) limit (?:reached|exceeded)|"
                           r"limit (?:reached|exceeded)[^\n]{0,60}resets? (?:in|at)|resets in \d+ ?[hmd]|limit will reset|" + CREDIT_RX, re.I)
QUOTA_NOISE_RX = re.compile(r"Error:|Exception|Traceback|assert|FAILED|must |should ", re.I)


# 일시 용량 오류(공급자 쪽이 잠깐 받지 못한다: xAI 'resource-exhausted' · overloaded · at capacity). 사용량 한도가 아니다 —
# 같은 워커를 잠깐 뒤에 다시 돌리면 이어진다. 한도 문구(QUOTA_SCREEN_RX)를 먼저 보고, 그다음에 이것을 본다.
TRANSIENT_RX = re.compile(r"resource[-_ ]?exhausted|\boverloaded(?:_error)?\b|at capacity|capacity (?:error|exceeded|reached|limit|constraints?)|"
                          r"insufficient capacity|(?:temporarily|currently) unavailable|service unavailable|server (?:is )?busy|"
                          r"try again (?:later|shortly|in a (?:few )?(?:moment|second|minute)s?)|(?:http|status|error|code)[ :]*429\b|too many requests", re.I)


def transient_match(lo):
    """escalation 메일 Last output의 끝 12줄에서 일시 용량 오류 문구 → 그 줄 | None(검토 대상 문서의 글이 섞이지 않게 끝만 본다)."""
    lines = [ln.strip() for ln in str(lo or "").splitlines() if ln.strip()][-12:]
    for ln in reversed(lines):
        if len(ln) < 400 and TRANSIENT_RX.search(ln):
            return " ".join(re.sub(r"^[\sⓘℹ•*>\-│|⚠✗✖×]+", "", ln).split())[:160]
    return None


def errored(m):
    """errored escalation인가: payload stopReason(--full일 때만 온다) · 제목('Worker stopped on an error') · 본문('ended its turn on an error')."""
    pl = kitlib.msg_payload(m)
    text = f"{m.get('subject') or ''}\n{m.get('body') or ''}"
    return str(pl.get("stopReason") or "").lower() == "errored" or bool(
        re.search(r"stopReason\W{0,3}errored|stopped on an error|ended (?:its|the) turn on an error", text, re.I))


def turn_stops(repo, o, rows, skip, tasks=None):
    """(필터 중단[], 오류 중단[]) — 진행 중 워커의 응답·화면, 그리고 errored escalation 메일의 Last output.
    이미 넘긴 dispatch(quota_switch.tsv)와 같은 작업에 더 새 투입이 있는 옛 dispatch는 뺀다."""
    done = routing.read_switches(repo) | set(skip)
    latest = {}
    for r in rows.values():
        if r["kit_id"] and (r["kit_id"] not in latest or r["ts"] >= latest[r["kit_id"]]["ts"]):
            latest[r["kit_id"]] = r
    def info(did):
        w = dict((o.get("by_dispatch") or {}).get(did) or {"dispatch": did})
        r = rows.get(did) or {}
        w.update(agent=r.get("agent", ""), key=r.get("key", ""), mode=r.get("mode", "") or "new", model_id=r.get("model", ""),
                 model=r.get("key") or r.get("model") or "")
        w.setdefault("kit_id", r.get("kit_id")); w.setdefault("title", r.get("title"))
        return w
    def stale(did):
        r = rows.get(did)
        return bool(r and r["kit_id"] and latest.get(r["kit_id"], r)["did"] != did)
    def closed(did):
        """그 작업이 이미 merged면 옛 오류 중단은 끝난 일이다(같은 세션이 이어서 끝낸 경우 escalation만 남아 계속 알린다)."""
        r = rows.get(did) or {}
        return bool(r.get("kit_id")) and str((tasks or {}).get(r["kit_id"], {}).get("status", "")).lower() == "merged"
    found, errs = {}, {}
    live = {w["dispatch"] for w in o.get("workers") or []}
    switched = routing.read_switches(repo)
    try:   # 일시 용량 오류로 한 번 재개시킨 기록(quota_switch.transient) {dispatch: {ts, ...}}
        import store
        resumed = store.kv_get(repo, "transient", {}) or {}
    except Exception:  # noqa: BLE001
        resumed = {}
    for m in o.get("escalations") or []:
        did = kitlib.msg_payload(m).get("dispatchId")
        if not did or did in switched or did in found or stale(did) or not errored(m) or closed(did):
            continue
        if did in done and not (did in live and account_match(last_output(m.get("body")))):
            continue   # 한도 정지로 잡힌 워커도 계정 확인 창이면 그것이 먼저다(아래 화면 확인과 같은 까닭)
        lo = last_output(m.get("body"))
        ac = account_match(lo) if did in live else None
        if ac:
            # 메일은 남는다: 지금 화면을 읽을 수 있으면 화면으로 확인하고(창이 이미 넘어갔으면 끝난 일), 못 읽으면 처리 안 된 메일만 믿는다
            scr = screen_text(did)
            if (account_match(scr) if scr.strip() else not kitlib.msg_handled(m)):
                found[did] = dict(info(did), kind="account", evidence=ac, source="메일 Last output", message=m.get("id"))
            continue
        ev = screen_match(lo)
        qm = None if ev else QUOTA_SCREEN_RX.search(lo)
        if qm:
            # 한도 문구로 멈췄는데 사용량 조회(quota_stalls)에는 안 잡힌 워커: 개인 한도처럼 조회에 안 나오는 한도가 있다.
            # 여기서 버리면 '한도 정지'에도 '오류 중단'에도 안 나와 아무도 넘기지 않는다 → 화면 문구를 근거로 한도 정지로 넘긴다.
            if did in skip:
                continue   # 사용량 조회로 이미 잡혔다 — 한도 정지·quota_switch가 맡는다
            line = next((ln.strip() for ln in lo.splitlines() if QUOTA_STOP_RX.search(ln) and not QUOTA_NOISE_RX.search(ln)), "")
            if line:
                found[did] = dict(info(did), kind="quota_screen", evidence=line[:160], source="메일 Last output", message=m.get("id"))
            else:   # 한도 낱말은 있지만 CLI의 한도 안내 문장은 아니다(시험 출력 등) → 사람이 본다
                errs[did] = dict(info(did), message=m.get("id"), handled=kitlib.msg_handled(m))
            continue
        if ev:
            found[did] = dict(info(did), kind="filter", evidence=ev, source="메일 Last output", message=m.get("id"))
            continue
        tm = transient_match(lo) if did in live else None
        rs = resumed.get(did) if tm else None
        at = kitlib.msg_epoch(m)
        if tm and rs and at <= float(rs.get("ts") or 0):
            continue      # 이미 한 번 재개시킨 그 멈춤이다: 워커는 이어서 하고 있다(다시 멈추면 새 escalation이 온다)
        if tm and rs:     # 재개 뒤에 다시 멈췄다: 잠깐이 아니다 → 이 구독을 쉬게 하고 다른 구독으로 넘긴다(한도 정지와 같은 길)
            found[did] = dict(info(did), kind="capacity", evidence=tm, source="메일 Last output · 재개 뒤 반복", message=m.get("id"))
        elif tm:
            errs[did] = dict(info(did), message=m.get("id"), handled=kitlib.msg_handled(m), kind="transient", evidence=tm, at=at)
        else:
            errs[did] = dict(info(did), message=m.get("id"), handled=kitlib.msg_handled(m))
    for did in live:
        if did in switched or did in found:
            continue
        if did in done:
            # 사용량 조회가 '한도 정지'로 잡은 워커: 계정을 바꾼 직후면 조회 값이 옛 계정 것이고, 워커는 사실 계정 확인 창에 서 있다(KF-27)
            ac = account_match(screen_text(did))
            if ac:
                found[did] = dict(info(did), kind="account", evidence=ac, source="화면")
                errs.pop(did, None)
            continue
        ts = turn_stop(did, screen=True)
        if ts:
            found[did] = dict(info(did), **ts)
            errs.pop(did, None)
    return list(found.values()), [e for d, e in errs.items() if d not in found]


# ─── 긴 명령 · 확인 창 · 문맥 ───
LONG_CMD_PATTERN = r"pytest|test\.sh|build\.sh|smoke|vitest|jest|cargo test|go test|npm (?:run )?test|ctest|colcon test|\bmake\b"
AGENT_COMMS = {"claude", "codex", "node", "agy", "antigravity", "grok", "opencode", "devin", "cursor-agent"}
# 빈 변수 의심 rm: rm 뒤에 ${VAR:?}가 아닌 $VAR가 온다
RM_UNSAFE_RX = re.compile(r"\brm\b[^\n|;&]*?\$(?!\{[A-Za-z_][A-Za-z0-9_]*:\?)\{?[A-Za-z_]")
RM_REWRITE = ('빈 변수 의심 rm: `rm -f "${EV:?}/${f:?}.raw.log"`처럼 ${VAR:?}로 쓰거나 리터럴 경로로, '
              "삭제는 다른 명령과 한 줄에 묶지 않고 따로 부른다(AGENTS.md 셸 명령)")


def run_marks(repo):
    """run_logged.sh 표시 → [{since, pid, limit, worktree, log, cmd}] (살아 있는 것만)."""
    d = kitlib.slots_dir(repo)
    d = d.parent / "runs" if d else None
    out = []
    if not d or not d.is_dir():
        return out
    for f in d.glob("*.run"):
        try:
            ts, pid, lim, wt, log, cmd = (f.read_text(encoding="utf-8").rstrip("\n").split("\t", 5) + [""] * 6)[:6]
            e = {"since": float(ts), "pid": int(pid), "limit": int(lim), "worktree": wt, "log": log, "cmd": cmd}
        except (OSError, ValueError):
            continue
        if _alive(e["pid"]):
            out.append(e)
    return out


def proc_table():
    """Linux /proc → {pid: {ppid, cwd, cmd, comm, age}}. 다른 OS나 읽기 실패면 {}."""
    base = Path("/proc")
    if not (base / "stat").is_file():
        return {}
    try:
        btime = next(int(ln.split()[1]) for ln in (base / "stat").read_text().splitlines() if ln.startswith("btime"))
        hz = os.sysconf("SC_CLK_TCK")
    except (OSError, StopIteration, ValueError):
        return {}
    now, out = time.time(), {}
    for d in base.iterdir():
        if not d.name.isdigit():
            continue
        try:
            st = (d / "stat").read_text()
            rest = st[st.rindex(")") + 2:].split()
            cwd = os.readlink(d / "cwd")
            cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            comm = (d / "comm").read_text().strip()
        except (OSError, ValueError):
            continue
        out[int(d.name)] = {"ppid": int(rest[1]), "cwd": cwd, "cmd": cmd, "comm": comm,
                            "age": now - (btime + int(rest[19]) / hz)}
    return out


def _under(path, root):
    try:
        return bool(path and root) and (Path(path).resolve() == Path(root).resolve() or Path(root).resolve() in Path(path).resolve().parents)
    except OSError:
        return False


def long_cmds(cfg, workers, marks, slots, procs=None):
    """진행 중 워커별 시간 제한 없는 긴 시험·빌드 명령 → {dispatch: {pid, cmd, age, abrt}}."""
    procs = proc_table() if procs is None else procs
    if not procs:
        return {}
    rx = re.compile(str(kitlib.cfg_get(cfg, "watch.long_cmd_pattern", LONG_CMD_PATTERN) or LONG_CMD_PATTERN))
    fenced = {m["pid"] for m in marks} | {e["pid"] for g in (slots or {}).values() for e in g["waiters"]}
    me = os.getpid()
    anc = set()   # 제한 있는 실행·슬롯 대기를 감싼 셸(도구의 bash -c 등)도 뺀다
    for f in fenced:
        q, n_ = (procs.get(f) or {}).get("ppid", 0), 0
        while q and q > 1 and n_ < 64:
            anc.add(q)
            q, n_ = (procs.get(q) or {}).get("ppid", 0), n_ + 1

    def fenced_by(pid):   # run_logged 아래(제한 있음)이거나 슬롯 대기 중
        seen = 0
        while pid and pid > 1 and seen < 64:
            if pid in fenced:
                return True
            pid, seen = (procs.get(pid) or {}).get("ppid", 0), seen + 1
        return False
    out = {}
    for w in workers:
        wsp = w.get("workspace")
        if not wsp:
            continue
        cands = [(pid, p) for pid, p in procs.items() if pid != me and p["comm"] not in AGENT_COMMS
                 and _under(p["cwd"], wsp) and rx.search(p["cmd"]) and pid not in anc and not fenced_by(pid)
                 and "run_logged" not in p["cmd"] and "status.py" not in p["cmd"]]
        if not cands:
            continue
        pid, p = max(cands, key=lambda c: c[1]["age"])
        py = [c for c in cands if "pytest" in c[1]["cmd"] and c[1]["comm"].startswith(("python", "pytest"))]
        out[w["dispatch"]] = {"pid": pid, "cmd": p["cmd"], "age": p["age"],
                              "abrt": min(py, key=lambda c: c[1]["age"])[0] if py else None}
    return out


def human_wait(did):
    """Orca worker-show → 확인 창 대기면 {evidence, text}, 아니면 None. 모르면(필드 없음) None."""
    d = orca_json(["orchestration", "worker-show", "--dispatch", did, "--full"])
    r = d.get("result") or {} if d.get("ok") else {}
    aw = (r.get("observation") or {}).get("agentWait")
    woh = r.get("waitingOnHuman")
    if not aw and woh not in (True, "yes", "true", "waiting"):
        return None
    text = " ".join(_strings(aw)) if aw else ""
    ev = (aw or {}).get("evidence") if isinstance(aw, dict) else None
    return {"evidence": str(ev or "waitingOnHuman"), "text": text[:400]}


def approval_id(o, did):
    """확인 창을 알린 escalation의 승인 ID(키 이름에 approval이 든 값). 없으면 None. 메일 꼴은 현장에서 확인할 것."""
    def walk(x):
        if isinstance(x, dict):
            for k_, v in x.items():
                if re.search(r"approval", str(k_), re.I) and isinstance(v, str) and v:
                    return v
                if isinstance(v, (dict, list)):
                    r_ = walk(v)
                    if r_:
                        return r_
        elif isinstance(x, list):
            for v in x:
                r_ = walk(v)
                if r_:
                    return r_
        return None
    for m in reversed(o.get("escalations") or []):
        pl = kitlib.msg_payload(m)
        if pl.get("dispatchId") == did and kitlib.msg_handled(m) is not True:
            aid = walk(pl)
            if aid:
                return aid, " ".join(_strings(pl)) + " " + str(m.get("body") or "")
    return None, ""


def split_cats(text):
    """'배열 직렬화, 정답 격리 검사' → {'배열 직렬화', '정답 격리 검사'}. 쉼표·빗금으로만 나눈다(가운뎃점은 이름의 일부일 수 있다)."""
    return {x.strip() for x in re.split(r"[,/]", str(text or "")) if x.strip() and x.strip() not in ("-", "없음")}


def review_rounds(repo, tasks, dead=()):
    """작업마다 검토를 몇 번 받았는가 → {done: {n, avg, dist{회차: 수}, first_pass}, open: {n, avg, worst[(id, 회차)]}}.
    검토 회차는 워커 2개(검토 + 보완)와 수십 분이다. 요구당 평균 회차가 3 ~ 4면 처리량의 대부분이 재작업이다 —
    검토 1회차의 전수 대조, 보완의 이웃 경로 수정, 구현 전 반례 목록이 듣는지 이 수로 본다. dead: 일을 못 하고 끝난 투입(세지 않는다)."""
    cnt = {}
    for r in routing.read_dispatch(repo, set(tasks)):
        if r.get("kit_id") and r.get("mode") == "review" and r.get("did") not in dead:
            cnt[r["kit_id"]] = cnt.get(r["kit_id"], 0) + 1
    done = {i: n for i, n in cnt.items() if str((tasks.get(i) or {}).get("status", "")).lower() == "merged"}
    opn = {i: n for i, n in cnt.items() if i not in done and i in tasks}
    dist = {}
    for n in done.values():
        dist[n] = dist.get(n, 0) + 1
    avg = lambda d: round(sum(d.values()) / len(d), 2) if d else 0  # noqa: E731
    return {"done": {"n": len(done), "avg": avg(done), "dist": dist, "first_pass": dist.get(1, 0)},
            "open": {"n": len(opn), "avg": avg(opn), "worst": sorted(opn.items(), key=lambda x: (-x[1], x[0]))[:3]}}


def review_rounds_line(rr):
    d, o = (rr or {}).get("done") or {}, (rr or {}).get("open") or {}
    if not d.get("n") and not o.get("n"):
        return ""
    parts = []
    if d.get("n"):
        dist = d.get("dist") or {}
        parts.append(f"끝난 작업 {d['n']}건 평균 {d['avg']:g}회(" + " · ".join(
            f"{k}회 {dist[k]}" for k in sorted(dist, key=int)) + f" · 한 번에 통과 {d.get('first_pass', 0)})")
    if o.get("n"):
        parts.append(f"진행 중 {o['n']}건 평균 {o['avg']:g}회" + ("(최다 " + ", ".join(f"{i} {n}회" for i, n in o.get("worst") or []) + ")" if o.get("worst") else ""))
    return "검토 회차: " + " · ".join(parts)


def scope_flags(repo, cfg, tasks, n=None, extra=None, resolved=None):
    """같은 작업의 검토 차단(major·fail)이 이어질 때 → [(작업 ID, 종류, 연속 수, 계열)]. 끝없는 약속을 고치기로 돌지 않게.
    extra: 아직 적지 않은 판정 행(advance --dry-run이 '이 판정을 적으면 어떻게 되나'를 본다).
    resolved: 넘기면 '결정이 반영돼 내린 것'을 여기에 담는다 → [(작업 ID, 계열, 마지막 차단 뒤의 투입 dispatch)].
    마지막 차단 뒤에 그 작업의 보완·재투입이 나갔으면 결정이 난 것이다(보류 중에는 보완이 막히므로, 나갔다는 것은 누가 보류를 풀었다는 뜻) —
    그 보완의 다음 검토가 다시 막기 전까지 알리지 않는다. 결정 뒤에도 같은 줄이 남아 정지 점검 세 줄 가운데 두 줄이 오탐이던 사례."""
    n = int(n or kitlib.cfg_get(cfg, "review.scope_escalate_after", 2) or 2)
    by = {}
    fb = list(routing.read_feedback(repo)) + list(extra or [])
    # 한 투입(did)의 판정은 마지막 줄 하나로 센다: 같은 검토 보고를 다시 처리해 같은 판정이 여러 줄 쌓여도(v0.36.0까지의 처리 기록 결함)
    # 차단 한 번이 '같은 계열 연속'으로 세지지 않는다. 손으로 고친 판정(같은 did로 다시 적은 것)은 고친 쪽이 남는다
    last = {(f["kit_id"], f.get("did")): i for i, f in enumerate(fb) if f.get("did")}
    for i, f in enumerate(fb):
        if not f.get("did") or last[(f["kit_id"], f["did"])] == i:
            by.setdefault(f["kit_id"], []).append(f)
    rows = routing.read_dispatch(repo, set(tasks))
    closed = _closed_decisions(repo)
    try:      # 병합 관문 줄에 서 있는 작업(대기·도는 중·받지 않은 결과): 결정이 나서 닫히는 중이다
        import jobs
        gated = {str(j.get("tid")) for j in (jobs.snapshot(repo).get("items") or []) if j.get("kind") == "gate"}
    except Exception:  # noqa: BLE001
        gated = set()
    out = []
    for tid, fs in by.items():
        t = tasks.get(tid) or {}
        if str(t.get("status", "")).lower() == "merged" or t.get("hold"):
            continue   # 끝났거나 이미 결정을 기다린다
        fs.sort(key=lambda f: f["ts"])
        tail = []
        for f in reversed(fs):
            if f["score"] >= 0.7:   # pass·minor에서 끊긴다
                break
            tail.append(f)
        # 워커 실패·거절로 advance가 남긴 계열 없는 fail은 검토 판정이 아니다 — 같은 계열 연속 차단 판정에서 건너뛴다
        blocks = [f for f in tail if not (f["score"] <= 0.0 and not f["category"] and "실패/거절" in f["note"])]
        csets = [split_cats(f["category"]) for f in blocks[:n]]
        common = set.intersection(*csets) if len(blocks) >= n and all(csets) else set()
        kind = "범위 결정 필요" if common else ("검토 반복" if len(blocks) >= n + 1 else "")
        if not kind:
            continue
        cat = sorted(common)[0] if common else ", ".join(sorted({x for f in blocks for x in split_cats(f["category"])}))
        after = _acted_after(rows, tid, blocks[0])
        if not after:
            # 마지막 차단 뒤에 결정이 났다(한계를 적고 병합 --accept · 범위 결정 --decide · 한 회차 더 --extend): 보완이 나가지 않는 결정도 있다(--accept는 바로 관문이다).
            # 그런 작업을 계속 '검토 반복'·'범위 결정 필요'로 보이면 닫힌 물음에 두 번째 결정을 부른다(현장: 결정 뒤 병합 관문이 도는 동안 계속 떴다)
            ts_ = str(blocks[0].get("ts") or "").replace("T", " ")
            hit = next((k for at, k in reversed(closed.get(tid, [])) if at >= ts_), "")
            after = hit or ("관문 줄" if tid in gated else "")
        if after:
            if resolved is not None:
                resolved.append((tid, cat, after))
            continue
        out.append((tid, kind, len(blocks), cat))
    return out


def _closed_decisions(repo):
    """작업별로 '결정이 난 시각' → {작업 ID: [(시각 'YYYY-MM-DD HH:MM:SS', 무슨 결정)]} — advance.py가 남긴 이력(--accept · --decide · --extend)에서."""
    out = {}
    try:
        import store
        for e in store.events(repo, "advance:"):
            kind = str(e.get("kind") or "")
            if kind == "advance:결정":
                what = "한 회차 더" if e.get("extend") else "보장 축소" if e.get("narrow") else "범위 결정"
            elif kind == "advance:상한" and str(e.get("stage") or "") == "accept":
                what = "한계를 적고 병합"
            else:
                continue
            out.setdefault(str(e.get("task") or ""), []).append((str(e.get("ts") or "").replace("T", " "), what))
    except Exception:  # noqa: BLE001 — 이력을 못 읽으면 예전처럼 본다
        return {}
    return out


def _acted_after(rows, tid, block):
    """마지막 차단 판정(block) 뒤에 나간 그 작업의 구현 쪽 투입(보완·재투입·이어받기)의 dispatch ID, 없으면 ''.
    판정을 낸 검토 투입(did)을 알면 dispatch.tsv 줄 순서로, 모르면 시각으로 견준다."""
    mine = [r for r in rows if r.get("kit_id") == tid]
    did = str(block.get("did") or "")
    if did and any(r["did"] == did for r in mine):
        i = next(k for k, r in enumerate(mine) if r["did"] == did)
        later = mine[i + 1:]
    else:
        later = [r for r in mine if str(r.get("ts") or "") > str(block.get("ts") or "")]
    hit = [r for r in later if r.get("mode") in ("retry", "new", "handoff")]
    return hit[-1]["did"] if hit else ""


def started_ts(ts):
    """dispatch.tsv의 투입 시각('YYYY-MM-DD HH:MM:SS', 로컬) → epoch | None."""
    try:
        return dt.datetime.strptime(str(ts), "%Y-%m-%d %H:%M:%S").timestamp()
    except (TypeError, ValueError):
        return None


def quota_stalls(repo, catalog, pol, workers, quota=None):
    """한도가 찬 구독에서 도는 워커 → [{dispatch, kit_id, mode, agent, key, windows[(이름표, 사용률, 초기화)], resets}].
    모델 키가 없으면(직접 고른 agent/model) 공급자 공통 창만 본다. 한도를 못 읽으면 빈 목록."""
    if not routing.quota_cfg(pol)["enabled"]:
        return []
    cached = quota is None
    quota = routing.read_quota(repo) if quota is None else quota
    if not quota:
        return []
    rcat = routing.resolve_catalog(catalog, routing.discover(repo, catalog))
    out = _stalled(rcat, workers, quota)
    if out and cached and routing.quota_age(repo) > 60:
        # 캐시(5분)로 찾은 한도 정지는 새로 읽어 확인한다: 계정을 바꾼 직후의 캐시는 옛 계정의 값이다
        # (현장 KF-27: 새 계정 주간 82%인데 '주간 100%'로 적고 quota_switch를 권했다)
        fresh = routing.read_quota(repo, refresh=True)
        if fresh:
            out = _stalled(rcat, workers, fresh)
    return out


def _stalled(rcat, workers, quota):
    out = []
    for w in workers:
        if not w.get("agent"):
            continue
        key = w.get("key") or routing.key_of_row({"agent": w["agent"], "model": w.get("model_id", "")}, rcat["models"])
        m = rcat["models"].get(key) if key else None
        ex = routing.exhausted(m or {"agent": w["agent"]}, rcat["agents"], quota)
        if ex:
            resets = [r for _, _, r in ex if r]
            out.append({"dispatch": w["dispatch"], "kit_id": w.get("kit_id"), "title": w.get("title"), "mode": w.get("mode") or "new",
                        "agent": w["agent"], "key": key or "", "workspace": w.get("workspace"), "windows": ex,
                        "resets": max(resets) if resets else None})
    return out


def scope_lines(s):
    out = []
    for tid, kind, k, cat in s.get("scope_flags") or []:
        if kind == "범위 결정 필요":
            out.append(f"범위 결정 필요 {tid}: '{cat}' 차단 {k}회 연속 → 한 번 더 고치지 말고 보장/범위 밖을 바꾸는 선택지(축소·기본 차단·범위 밖)를 "
                       "마스터에 올린다. 결정 전까지 tasks.yaml에 hold")
        else:
            out.append(f"검토 반복 {tid}: 차단 {k}회 연속" + (f"(계열 {cat})" if cat else "(계열 기록 없음: feedback --category)")
                       + " → 같은 원인인지 보고 범위 선택지를 검토")
    return out


def tick_lines(s, now=None):
    """한 바퀴가 길게 붙잡혀 있는가 · 배경 작업 줄이 밀렸는가. 바퀴가 도는 동안에는 투입도 메일도 기다린다(현장: 23분짜리 바퀴가 두 번 이어졌다)."""
    now = now or time.time()
    cfg = s.get("_cfg") or {}
    warn = kitlib.cfg_get(cfg, "status.tick_warn_min", 10)
    warn = float(10 if warn in (None, "") else warn) * 60
    out = []
    for name, pid, ts, ph in s.get("tools_running") or []:
        if name == "advance" and pid != os.getpid() and warn and ts and now - float(ts) > warn:
            out.append(f"바퀴 지연: advance가 {int((now - float(ts)) // 60)}분째 돈다(pid {pid}" + (f" · {ph} 중" if ph else "") + ") → 그동안 투입·메일 처리가 기다린다. "
                       "끝나기를 기다린다(끊지 않는다). 되풀이되면 kit.yaml flow.gate_background를 켠다(관문·사전 시험을 배경으로)")
    try:
        import jobs
        out += jobs.stall_lines(s.get("jobs") or {}, cfg, now)
    except Exception:  # noqa: BLE001
        pass
    try:   # 임시 폴더가 차면 모든 세션의 쓰기가 실패한다(현장: 메모리에 둔 /tmp 16G의 80%, 워커 정지)
        import worktree_sweep
        ts_ = worktree_sweep.tmp_state(cfg)
        if ts_:
            out.append(f"임시 폴더 여유 적음: {ts_['path']} 여유 {ts_['free_pct']:.0f}%({ts_['free_gb']:.1f}G)"
                       + ("".join(f" · 키트 시험 임시 폴더 {n}개({p})" for p, n in ts_["roots"][:2]))
                       + " → python3 orchestration/tools/worktree_sweep.py --test-tmp --apply (쉬는 것을 지운다). 그래도 차면 무엇이 큰지 본다(du)")
    except Exception:  # noqa: BLE001
        pass
    return out


def cooldown_note(name, cd, caps):
    """'grok 1439분(슬롯 2 · 이유)' — 쿨다운은 이유를 같이 적는다: 한도인지, 꺼진 에이전트·신뢰 폴더 때문인지에 따라 푸는 법이 다르다."""
    why = " ".join(str(cd.get("reason") or "").split())[:60]
    n = (caps or {}).get(name)
    inside = " · ".join(x for x in ([f"슬롯 {n}"] if n else []) + ([why] if why else ["이유 기록 없음"]))
    return f"{name} {max(0, int((cd.get('until', 0) - time.time()) // 60))}분({inside})"


def cooldown_lines(s):
    """투입 가능한 작업이 기다리는데 구독이 쿨다운으로 빠져 있으면 한 줄(동시 상한이 그만큼 줄어 있다)."""
    md = s.get("models") or {}
    cds = md.get("cooldowns") or {}
    if not cds or not s.get("ready"):
        return []
    lost = sum(int((md.get("caps") or {}).get(k) or 0) for k in cds)
    return ["구독 쿨다운 " + ", ".join(cooldown_note(k, v, md.get("caps")) for k, v in cds.items())
            + (f": 동시 상한이 {lost} 줄어 있다" if lost else "") + f" · 투입 가능 {len(s['ready'])}건 대기 → 이유가 풀렸으면 "
            "python3 orchestration/tools/models.py cooldown --clear <구독>. 한도 탓이면 models.py quota"
            "(구독은 계정 단위라 이 장비의 다른 프로젝트가 쓴 것도 같이 준다)"]


def root_context_lines(s):
    rc_ = s.get("root_context") or {}
    edge = []
    if rc_.get("raw_over"):
        edge = [f"매니저 직접 조사(세션 {rc_.get('session') or '?'}): 요약 도구 밖에서 읽은 글 {rc_.get('raw', 0) / 1000:.0f}천 자({rc_.get('raw_n', 0)}회)"
                + (f" · 손으로 쓴 명세 {rc_['wrote']}개" if rc_.get("wrote") else "") + " → 매니저는 소스·시험 로그·보고서 전문을 읽지 않는다. "
                "digest.py <ID>·'<ID>#H1'로 보고, 더 알아야 하면 python3 orchestration/tools/advance.py --investigate <ID> '<질문>' (조사 워커가 한 줄로 답한다)"]
    if not rc_.get("over"):
        return edge
    sid = rc_.get("session") or "?"
    how = "" if rc_.get("exact", True) else " · dispatch ID로는 못 찾아 매니저 명세로 시작한 가장 최근 세션을 쟀다"
    base = rc_.get("base") or 0
    crit = (f"기준 {int(rc_['warn'] // 1000)}k = 기본 {base // 1000}k + 증가 허용" if rc_.get("by") == "base" else f"기준 {int(rc_['warn'] // 1000)}k")
    return [f"매니저 문맥 큼(세션 {sid}{how}): 지금 {rc_['last'] // 1000}k(기본 {base // 1000}k + 증가 {max(0, rc_['last'] - base) // 1000}k) · 호출 {rc_['calls']} ({crit}) → "
            "호출마다 이만큼 다시 읽는다. 일의 경계에서 python3 orchestration/tools/handoff.py --note '<도구가 모르는 것>' --commit --send "
            "(마스터: kit.py bootstrap --step swap — 띄우기·기동 확인·해제를 한 번에)"] + edge


def stall_lines(s, stale_min):
    o = s.get("orca")
    if o is None:
        return scope_lines(s) + hygiene_lines(s) + slot_lines(s) + ["(Orca 조회 안 함: --no-orca)"]
    lines = scope_lines(s)
    now = time.time()
    # 마스터 메일함에 오래 남은 미처리 메일: Orca 알림이 빠지면 마스터가 따로 확인할 때까지 아무도 읽지 않는다(현장)
    stale_h = float(kitlib.cfg_get(s.get("_cfg") or {}, "status.mail_stale_hours", 2) or 0)
    for label, m in o["mail"].items():
        if m.get("error"):   # 조회가 실패하면 그 바퀴는 메일을 못 읽는다 — 자동 전이가 말없이 멈춘다(현장: 글자 꼴 오류로 '조회 실패: None')
            lines.append(f"{label} 메일함 조회 실패: {' '.join(str(m['error']).split())[:120]} → 이 동안 메일·워커 보고를 읽지 못한다. "
                         f"orca orchestration inbox --terminal run:{m['run']} --limit 5 로 직접 확인한다")
            continue
        if not stale_h:
            continue
        old = sorted(now - kitlib.msg_epoch(x) for x in m["unhandled"] if 0 < kitlib.msg_epoch(x) < now - stale_h * 3600)
        if not old:
            continue
        if label.startswith("마스터"):
            lines.append(f"마스터 메일 미처리 {len(old)}건(가장 오래된 것 {old[-1] / 3600:.0f}시간째): 알림이 빠졌을 수 있다 → "
                         f"orca orchestration inbox --terminal run:{m['run']} --limit 50 으로 직접 읽고 답한다")
        else:   # 작업 Run: 매니저가 받을 메일(워커 보고·마스터의 답)이 쌓여 있다 — 매니저가 깨어나지 않았다(현장: 밤새 8시간, 관문 셋이 서 있었다)
            lines.append(f"매니저 메일 미처리 {len(old)}건(가장 오래된 것 {old[-1] / 3600:.0f}시간째): 매니저가 알림을 받지 못했거나 멈췄다 → "
                         "매니저 터미널에 한 줄 보내 깨운다(orca terminal send … 'python3 orchestration/tools/advance.py --tick'). "
                         "터미널이 없으면 kit.py bootstrap --step swap")
    qs = {q["dispatch"]: q for q in s.get("quota_stalls") or []}
    tsd = {x["dispatch"]: x for x in s.get("turn_stops") or []}
    for x in tsd.values():
        who_ = f"{x.get('kit_id') or x.get('title') or '?'} ({x['dispatch']})"
        if x.get("kind") == "quota_screen":
            lines.append(f"한도 정지 {who_}: \"{x['evidence']}\" ({x.get('source', '?')}, 사용량 조회에는 안 잡힘) · {x.get('model') or x.get('agent') or '?'} → "
                         "python3 orchestration/tools/quota_switch.py (다른 구독으로 이어받기, 이 구독은 쿨다운)")
            continue
        if x.get("kind") == "account":
            lines.append(f"계정 확인 창 {who_}: \"{x['evidence']}\" ({x.get('source', '?')}) — 계정 전환 뒤 이 세션이 멈춰 있다(한도 정지 아님) → "
                         + account_fix())
            continue
        if x.get("kind") == "capacity":
            lines.append(f"용량 오류 반복 {who_}: \"{x['evidence']}\" (한 번 재개시켰는데 다시 멈췄다) · {x.get('model') or x.get('agent') or '?'} → "
                         "python3 orchestration/tools/quota_switch.py (다른 구독으로 이어받기, 이 구독은 잠깐 쿨다운)")
            continue
        lines.append(f"필터 중단 {who_}: \"{x['evidence']}\" ({x.get('source', '?')}) · {x.get('model') or x.get('agent') or '?'} → "
                     "python3 orchestration/tools/quota_switch.py (다른 구독으로 이어받기, 이 모델은 이 작업 후보에서 뺀다)")
    for x in s.get("error_stops") or []:
        if x.get("kind") == "transient":
            lines.append(f"일시 오류 {x.get('kit_id') or x.get('title') or '?'} ({x['dispatch']}): \"{x.get('evidence', '')}\" — 공급자 용량 오류다(한도·필터 아님) → "
                         "다음 advance.py --tick이 같은 워커를 한 번 재개시킨다(손으로 넘기지 않는다). 다시 멈추면 '용량 오류 반복'으로 올라온다")
            continue
        lines.append(f"오류 중단 {x.get('kit_id') or x.get('title') or '?'} ({x['dispatch']}): Orca escalation stopReason=errored, "
                     f"차단 문구는 못 찾음 → 메일 {x.get('message')}의 Last output·worker-read로 확인(한도면 '한도 정지', 필터면 문구를 키트에 알린다)")
    for w in o["workers"]:
        who = f"{w['kit_id'] or w['title'] or '?'} ({w['dispatch']})"
        if w["dispatch"] in tsd:
            continue   # 아래에서 한 번에
        elif w["dispatch"] in qs:
            q = qs[w["dispatch"]]
            win = ", ".join(f"{lab} {u:.0f}%" + (f"({routing._hm(r)} 초기화)" if r else "") for lab, u, r in q["windows"])
            wt = (s.get("quota_waits") or {}).get(w["dispatch"])
            lines.append(f"한도 정지 {who}: {win} · {q['key'] or q['agent']} → "
                         + (f"대기 중({routing._hm(wt['resets'])}에 풀리면 재개 메시지)" if wt and wt.get("resets")
                            else "python3 orchestration/tools/quota_switch.py (자동 전환, 곧 풀리면 대기)"))
        elif w.get("human_wait"):
            hw = w["human_wait"]
            lines.append(f"확인 창 대기 {who}: {hw['evidence']}" + (f" \"{hw['text'][:80]}\"" if hw["text"] else "") + " → "
                         + (RM_REWRITE + (f" · orca orchestration deny --dispatch {w['dispatch']} --prompt {hw['approval']} --reason '<고쳐 쓸 꼴>'"
                                          if hw.get("approval") else " · 메일함 escalation의 승인 ID로 deny") if hw.get("rm_unsafe")
                            else "메일함 escalation(승인 ID)으로 approve/deny하거나 사용자에게"))
        elif w["dispatch"] in (s.get("long_cmds") or {}):
            lc = s["long_cmds"][w["dispatch"]]
            lim = kitlib.cfg_get(s.get("_cfg") or {}, "watch.long_cmd_min", 30)
            lim = float(30 if lim in (None, "") else lim)
            if lc["age"] >= lim * 60:
                lines.append(f"긴 명령 {who}: `{lc['cmd'][:70]}` {int(lc['age'] // 60)}분째, 시간 제한 없음 (pid {lc['pid']}) → "
                             "worker-read로 화면 확인. 멈췄으면 " + (f"`kill -ABRT {lc['abrt']}`(pytest 스택을 남기고 끝난다)" if lc.get("abrt")
                                                                   else f"`kill -ABRT {lc['pid']}`") + " · 다음부터 run_logged.sh <초>")
            elif w["last_commit"] and now - max(w["last_commit"], w.get("started") or 0) > stale_min * 60:
                lines.append(f"커밋 없음 {who}: 마지막 커밋 {ago(w['last_commit'])} · 시험·빌드 {int(lc['age'] // 60)}분째 도는 중 → worker-read로 화면 끝 확인")
        elif w.get("run") and now - w["run"]["since"] > w["run"]["limit"] + 120:
            r_ = w["run"]
            lines.append(f"긴 명령 제한 넘김 {who}: run_logged 제한 {r_['limit'] // 60}분인데 {int((now - r_['since']) // 60)}분째 (pid {r_['pid']}) → "
                         f"프로세스 확인, 로그 {r_['log']}")
        elif w.get("run"):
            pass   # 제한 안에서 도는 시험: 정상
        elif w["attention"]:
            lines.append(f"attention {who}: {', '.join(map(str, w['attention']))} → worker-show/worker-read")
        elif w.get("slot_wait"):
            sw_ = w["slot_wait"]
            lines.append(f"슬롯 대기 {who}: '{sw_['name']}' {int((now - sw_['since']) // 60)}분째 · {sw_['pos']}번째 · "
                         f"사용 중 {sw_['used']}/{sw_['n']} → 차례를 기다리는 중(멈춘 것 아님)")
        elif str(w.get("title") or "").startswith("ASK "):
            # 조사 워커는 커밋하지 않는다: '커밋 없음' 대신 시간 상한의 두 배를 넘겼을 때만 알린다
            am = kitlib.cfg_get(s.get("_cfg") or {}, "flow.ask.minutes", 10)
            am = float(10 if am in (None, "") else am)
            if w.get("started") and now - w["started"] > (am * 2 + 5) * 60:
                lines.append(f"조사 시간 넘김 {who}: 투입 {ago(w['started'])} (상한 {am:g}분) → worker-read로 화면 끝 확인. 멈췄으면 닫고 질문을 좁혀 다시 낸다")
        elif w["last_commit"] and now - max(w["last_commit"], w.get("started") or 0) > stale_min * 60:
            lines.append(f"커밋 없음 {who}: 마지막 커밋 {ago(w['last_commit'])}"
                         + (f" · 투입 {ago(w['started'])}" if w.get("started") else "") + " → worker-read로 화면 끝 확인")
    for w in o["workers"]:
        c_ = w.get("context") or {}
        if c_.get("over"):
            lines.append(f"문맥 큼 {w['kit_id'] or w['title'] or '?'} ({w['dispatch']}): 지금 {c_['last'] // 1000}k · 호출 {c_['calls']} "
                         f"(기준 {int(float(kitlib.cfg_get(s.get('_cfg') or {}, 'status.context_warn_k', 300) or 300))}k) → "
                         "호출마다 이만큼 다시 읽는다. 끝난 묶음까지 커밋하고 부분 완료로 넘기게 하거나 다음 작업은 더 작게 자른다")
    lines += hygiene_lines(s, {w["kit_id"] for w in o["workers"]} if not o.get("error") else None)
    lines += tick_lines(s, now)
    lines += root_context_lines(s)
    lines += cooldown_lines(s)
    lines += slot_lines(s)
    iu = s.get("inotify") or {}
    if iu.get("max"):
        wp = kitlib.cfg_get(s.get("_cfg") or {}, "status.inotify_warn_pct", 80)
        ln_ = kitlib.inotify_note(int(iu.get("used") or 0), int(iu["max"]), float(80 if wp in (None, "") else wp)) if wp != 0 else ""
        if ln_:
            lines.append(ln_)
    sw = s.get("sweep") or {}
    ts_ = kitlib.cfg_get(s.get("_cfg") or {}, "cleanup.tick_sweep", 4)
    tick_on = (4 if ts_ in (None, "") else ts_) != 0
    # advance.py --tick이 한 바퀴에 몇 개씩 치우므로 몇 개 남아 있는 것은 알리지 않는다. 쌓였을 때만(치우는 속도를 넘었다) 알린다
    if sw.get("safe") and (not tick_on or len(sw["safe"]) >= 12):
        lines.append(f"워크트리 정리 {len(sw['safe'])}개 ({', '.join(sw['safe'][:5])}{' …' if len(sw['safe']) > 5 else ''}) → "
                     "python3 orchestration/tools/worktree_sweep.py --apply --brief"
                     + (" (한 번에 90초까지 지우고 남은 수를 알린다. 평소에는 advance.py --tick이 조금씩 치운다)" if tick_on else ""))
    if sw.get("check"):
        lines.append(f"워크트리 확인 필요 {len(sw['check'])}개 → python3 orchestration/tools/worktree_sweep.py --brief (이유별 목록)")
    live_d = {w["dispatch"] for w in o["workers"]}
    for did, wt in (s.get("quota_waits") or {}).items():
        if wt.get("resets") and wt["resets"] <= now and did in live_d and did not in qs:
            lines.append(f"한도 풀림 {wt.get('kit_id') or wt.get('title') or '?'} ({did}): {routing._hm(wt['resets'])}에 풀렸다 → "
                         "python3 orchestration/tools/quota_switch.py (이어서 하라고 보낸다)")
    moving, orphan = transitions(s, now)
    if orphan and not o.get("error"):
        dead = [i for i, age in orphan if age is None]
        late = [(i, age) for i, age in orphan if age is not None]
        if dead:
            lines.append(f"running 고아 {', '.join(dead)}: 진행 중 워커 없음 → 끝났으면 review/merged, 멈췄으면 재투입")
        if late:   # 워커는 보고하고 끝났는데 다음 단계가 없다: 고아가 아니라 매니저가 전이를 놓친 것
            lines.append("전이 누락 " + ", ".join(f"{i}({int(age // 60)}분 전 보고)" for i, age in late)
                         + ": 워커는 끝났는데 작업이 running 그대로다 → python3 orchestration/tools/advance.py (검토 투입·상태 갱신)")
    pending_q = sum(1 for m in o["mail"].values() for x in m["unhandled"] if x.get("type") == "question")
    if not o["workers"]:
        if s["ready"]:
            lines.append(f"할당 누락: 진행 중 0, 투입 가능 {len(s['ready'])} ({', '.join(s['ready'][:8])}) → launch.sh")
        elif s["gates_ready"]:
            lines.append(f"게이트 대기: {', '.join(s['gates_ready'])} (매니저 직접)")
        elif moving:
            pass   # 방금 끝난 워커의 다음 단계를 매니저가 처리하는 중이다
        elif not pending_q:
            lines.append("대기할 것 없음: 진행 중 0 · 투입 가능 0 · 미답 질문 0 → 다음 작업을 DAG에 넣거나 종료")
    return lines or ["정상"]


def print_report(s, a):
    d = s["dag"]
    print(f"# {s['project']} 현황 ({dt.datetime.now():%Y-%m-%d %H:%M})")
    dec = s.get("decisions") or []
    if dec:   # 맨 위에 계속 보인다: 질문 창으로 세션을 세워 두지 않아도 잊히지 않게
        print(f"\n## 사용자 결정 대기 {len(dec)}")
        for x in dec[:a.limit]:
            print(f"- {x['text']}" + (f"  ({x['days']}일째)" if x["days"] else ""))
    stt = ", ".join(f"{k} {v}" for k, v in d["status"].items())
    print(f"\n## DAG: 작업 {d['tasks']}" + (f" (+보관 {d['archived']})" if d["archived"] else "")
          + f" · {stt} · 오류 {len(d['errors'])} · 경고 {len(d['warnings'])}" + ("" if a.warnings or not d["warnings"] else " (--warnings로 보기)"))
    for e in d["errors"]:
        print(f"- 오류: {e}")
    if a.warnings:
        for w in d["warnings"]:
            print(f"- 경고: {w}")
    print(f"## 투입 가능: {', '.join(s['ready']) or '없음'}" + (f" · 게이트: {', '.join(s['gates_ready'])}" if s["gates_ready"] else ""))
    for i, why in s["held"]:
        print(f"- 보류 {i}: {why}")
    for tid, cat, did in s.get("scope_resolved") or []:   # 정지 점검에서는 내렸다(결정이 반영돼 보완이 나갔다) — 무슨 일인지는 여기 남긴다
        if not re.search(r"[가-힣]", str(did)):      # 투입 dispatch ID
            print(f"- 결정 반영됨 {tid}: '{cat}' 차단 뒤 보완 투입({did}) → 그 보완의 검토가 다시 막기 전까지 '범위 결정 필요'를 내린다")
        else:
            print(f"- 결정 반영됨 {tid}: '{cat}' 차단 뒤 {did} → 다음 검토가 다시 막기 전까지 '범위 결정 필요'·'검토 반복'을 내린다")
    o = s.get("orca")
    if o is not None:
        for label, m in o["mail"].items():
            if m["error"]:
                print(f"## {label} 메일함: 조회 실패 ({m['error']})")
                continue
            un = m["unhandled"]
            print(f"## {label} 메일함 (run:{m['run']}): 미처리 {len(un)}")
            for x in un[:a.limit]:
                print(f"- [{x.get('type')}] {x.get('id')} {x.get('subject', '')} — {' '.join(str(x.get('body', '')).split())[:140]}")
        settled = " · ".join(f"{k} {v}" for k, v in sorted(o["settled"].items()))
        print(f"## 워커: 진행 {len(o['workers'])}" + (f" (끝남: {settled})" if settled else "") + moving_note(s)
              + (f" — 조회 실패: {o['error']}" if o["error"] else ""))
        for w in o["workers"]:
            att = f" · attention {', '.join(map(str, w['attention']))}" if w["attention"] else ""
            mdl = f" · {w['model']}" if w.get("model") else ""
            sl = (f" · 슬롯 대기 '{w['slot_wait']['name']}' {int((time.time() - w['slot_wait']['since']) // 60)}분째" if w.get("slot_wait")
                  else f" · 슬롯 '{w['slot_hold']['name']}' 사용 중 {int((time.time() - w['slot_hold']['since']) // 60)}분" if w.get("slot_hold") else "")
            if w.get("run"):
                sl += f" · 긴 명령 {int((time.time() - w['run']['since']) // 60)}분째(제한 {w['run']['limit'] // 60}분)"
            elif w["dispatch"] in (s.get("long_cmds") or {}):
                sl += f" · 긴 명령 {int(s['long_cmds'][w['dispatch']]['age'] // 60)}분째(제한 없음)"
            if w.get("human_wait"):
                sl += " · 확인 창 대기"
            c_ = w.get("context") or {}
            ctx = f" · 문맥 {c_['last'] // 1000}k·호출 {c_['calls']}" + (" (기준 넘음)" if c_.get("over") else "") if c_ else ""
            print(f"- {w['kit_id'] or w['title'] or '?'} {w['dispatch']} {w['state']}/{w['liveness']}{mdl} · 마지막 커밋 {ago(w['last_commit'])}{sl}{ctx}{att}")
        md = s.get("models") or {}
        if md.get("error"):
            print(f"## 모델: 라우팅 설정 오류 ({md['error']})")
        elif md.get("enabled") or md.get("running") or md.get("cooldowns"):
            # 상한을 넘겨 돈다면 그렇게 적는다(routing.overcommit이나 --agent 지정으로 낸 것 — 고장이 아니다. 확인하느라 묻지 않게)
            parts = [f"{ag} {md['running'].get(ag, 0)}/{cap}" + ("(초과 투입)" if cap is not None and md['running'].get(ag, 0) > int(cap) else "")
                     for ag, cap in md["caps"].items()]
            parts += [f"{ag} {n}" for ag, n in md["running"].items() if ag not in md["caps"]]
            cd = [cooldown_note(k, v, md["caps"]) for k, v in md["cooldowns"].items()]
            print("## 모델: 진행 " + (" · ".join(parts) or "0") + (f" · 쿨다운 {', '.join(cd)}" if cd else "")
                  + ("" if md.get("enabled") else " (자동 라우팅 꺼짐)"))
    sw_ = s.get("seat_wait") or {}
    if sw_:
        kn = {"review": "검토", "retry": "보완", "new": "작업"}
        print("- 자리 대기 " + ", ".join(f"{i}({kn.get(v.get('kind'), v.get('kind') or '?')})" for i, v in sorted(sw_.items()))
              + ": 구독이 모두 동시 상한·한도라 투입을 미뤘다 → 자리가 나면 advance.py가 낸다(손으로 내지 않는다)")
    ga_ = s.get("gate_after") or {}
    if ga_:
        print("- 앞 작업 대기 " + ", ".join(f"{i} → {', '.join(v.get('after') or ['?'])}" for i, v in sorted(ga_.items()))
              + ": 앞 작업의 병합되지 않은 커밋을 품고 있다 → 앞 작업이 병합되면 advance.py가 관문을 다시 세운다(손으로 보류를 걸지 않는다)")
    try:
        import jobs
        jb = jobs.brief(s.get("jobs") or {})
    except Exception:  # noqa: BLE001
        jb = ""
    if jb:
        print(f"- 배경 작업 {jb}: 병합 관문·사전 시험은 바퀴 밖에서 돈다 → 결과는 다음 advance.py가 받는다(손으로 다시 돌리지 않는다)")
    il = s.get("inttest") or []
    if il:
        print("- 통합 시험(통합 브랜치 끝의 전체 시험, gate.py --full): " + " · ".join(il))
    th = s.get("throughput") or {}
    if th.get("text") or th.get("reviews"):
        print(f"- 관문 처리(최근 1시간): {th.get('text') or '끝난 배경 작업 없음'} · 검토 투입 {th.get('reviews', 0)}건")
        if th.get("flaky"):
            print(f"- 흔들린 시험(최근 7일): {th['flaky']} → python3 orchestration/tools/gate.py --flaky")
    for name, pid, ts, ph in s.get("tools_running") or []:
        if name == "advance" and pid != os.getpid() and ts and time.time() - float(ts) > 120:
            print(f"- 바퀴 도는 중: advance {int((time.time() - float(ts)) // 60)}분째(pid {pid}" + (f" · {ph} 중" if ph else "") + ")")
    rl = review_rounds_line(s.get("review_rounds"))
    if rl:
        print(f"## {rl}")
    for ln in context_lines(s.get("context")):
        print(f"## {ln}")
    if s.get("kit_update"):
        print(f"## {s['kit_update']}")
    if s.get("account_note"):
        print(f"## {s['account_note']} · 켜지 않기로 정했으면 kit.yaml status.account_dialog_check: false")
    for name, g in sorted((s.get("slots") or {}).items()):
        ws = g["waiters"]
        print(f"## 슬롯 '{name}': 사용 {len(g['holders'])}/{g['n']}{g.get('note', '')} · 대기 {len(ws)}"
              + (f" (최장 {int((time.time() - ws[0]['since']) // 60)}분)" if ws else ""))
    print("## 정지 점검")
    for ln in stall_lines(s, a.stale_min):
        print(f"- {ln}")


def context_info(repo, cfg, hours=6):
    """{baselines: {역할: {n, median, max}}, swaps: [최근 교체 기록], harness: 'lean'|'full'|''} — 세션이 일을 시작하기 전에 깔린 문맥과 그 추이."""
    import statistics
    out = {"baselines": {}, "swaps": [], "harness": ""}
    try:
        import usage
        for role, vals in usage.role_baselines(repo, cfg, since=time.time() - hours * 3600).items():
            out["baselines"][role] = {"n": len(vals), "median": int(statistics.median(vals)), "max": max(vals)}
    except Exception:  # noqa: BLE001
        pass
    try:
        import handoff
        out["swaps"] = handoff.ctx_rows(repo, 3)
    except Exception:  # noqa: BLE001
        pass
    try:
        import harness
        rec = harness.record_path(kitlib.main_repo_root(repo) or repo)
        st = harness._json(rec) if rec else {}
        out["harness"] = str(st.get("mode") or "")
        out["harness_want"] = str(kitlib.cfg_get(cfg, "harness.mode", "lean") or "lean").lower()
        out["harness_pending"] = len(harness.pending(kitlib.main_repo_root(repo) or repo, cfg, st))
    except Exception:  # noqa: BLE001
        pass
    return out


def context_lines(ci):
    """현황에 찍는 문맥 줄들."""
    ci = ci or {}
    out = []
    bl = ci.get("baselines") or {}
    hz = ci.get("harness") or "미적용"
    want = ci.get("harness_want") or ""
    if bl or want:
        parts = [f"{r} {v['median'] // 1000}k({v['n']})" for r, v in sorted(bl.items(), key=lambda x: -x[1]["median"])]
        out.append("기본 문맥(첫 호출 중앙값, 최근 6시간): " + (" · ".join(parts) or "세션 기록 없음") + f" · 하네스 {hz}"
                   + (f" → 끌 후보 {ci['harness_pending']}개가 결정을 기다린다(마스터가 남길 것을 정한다: python3 orchestration/tools/harness.py)" if ci.get("harness_pending")
                      else f" → python3 orchestration/tools/harness.py --apply (설정은 {want})" if want and want != ci.get("harness") else ""))
    sw = ci.get("swaps") or []
    if sw:
        import usage
        out.append("매니저 문맥(최근 교체): " + " | ".join(
            f"{r['ts'][5:]} 기본 {r['base'] // 1000}k → {r['last'] // 1000}k · {r['calls']}호출" + (f" {r['minutes']}분" if r.get("minutes") else "")
            + (f" · {usage.mix_text(r.get('mix') or {})}" if r.get("mix") else "")
            + (f" · 직접 읽기 {r['raw'] / 1000:.0f}천 자" if r.get("raw") else "") + (f" · 손으로 쓴 명세 {r['wrote']}" if r.get("wrote") else "")
            + (f" · 도구 입력 {r['sent'] / 1000:.0f}천 자" if (r.get("sent") or 0) >= 5000 else "")
            + (f" · 시작 훅 {r['hook'] / 1000:.1f}천 자" if (r.get("hook") or 0) >= 2000 else "")
            + (f" · 파일 {usage.files_text(r.get('files'), 2)}" if usage.files_text(r.get("files"), 2) else "") for r in sw))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="현황·정지 점검")
    ap.add_argument("--repo"), ap.add_argument("--config")
    ap.add_argument("--stall", action="store_true", help="정지 점검 결과만")
    ap.add_argument("--warnings", action="store_true")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--stale-min", dest="stale_min", type=int, default=60)
    ap.add_argument("--no-orca", dest="no_orca", action="store_true")
    ap.add_argument("--no-read", dest="no_read", action="store_true", help="워커 마지막 응답을 읽지 않는다(필터 중단 판정 생략)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    s = collect(repo, cfg, a)
    if not a.stall:      # 기본 문맥(역할별 첫 호출)·매니저 교체 기록·하네스 상태: 정지 점검만 볼 때는 읽지 않는다
        s["context"] = context_info(repo, cfg)
        try:
            import kit_update
            s["kit_update"] = kit_update.line(repo, cfg)
        except Exception:  # noqa: BLE001 — 현황은 나와야 한다
            s["kit_update"] = ""
        s["account_note"] = ""
        if kitlib.cfg_get(cfg, "status.account_dialog_check", True) not in (False, 0, "off", "false"):
            try:   # 계정 확인 창 설정(KF-27): 없으면 사용자에게 켤지 묻게 한 줄. 꺼 두기로 정했으면 status.account_dialog_check: false
                import account_check
                s["account_note"] = account_check.note()
            except Exception:  # noqa: BLE001
                pass
    if a.json:
        s["stall"] = stall_lines(s, a.stale_min)
        s.pop("_cfg", None)
        print(json.dumps(s, ensure_ascii=False, indent=2, default=str))
    elif a.stall:
        o = s.get("orca") or {"workers": []}
        print(f"정지 점검 ({dt.datetime.now():%H:%M}): 진행 중 {len(o['workers'])} · 투입 가능 {len(s['ready'])}" + moving_note(s))
        for ln in stall_lines(s, a.stale_min):
            print(f"- {ln}")
    else:
        print_report(s, a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
