#!/usr/bin/env python3
"""배경 작업 줄: 병합 관문(gate.py)·사전 시험(gate.py --check)을 advance 바퀴 밖에서 돌린다 (교훈 L-63).

  python3 orchestration/tools/jobs.py               # 줄 보기(도는 것 · 기다리는 것 · 아직 받지 않은 결과)
  python3 orchestration/tools/jobs.py --drop <ID>   # 그 작업의 대기 중인 것·끝난 결과를 뺀다(도는 것은 그대로 끝난다)

advance.py가 넣고 실행기(--run)를 띄운다. 사람이 --run을 부를 일은 없다.
실행기는 하나만 돈다 — 관문은 어차피 한 번에 하나다(통합 브랜치 워크트리 잠금). 관문을 사전 시험보다 먼저, 넣은 순서대로 돌린다.
하나가 끝나면 결과를 줄에 적고 작업 Run에 status 메일 한 통을 보낸다(매니저가 다음 바퀴를 돌게). 결과는 다음 advance가 받아
전이를 잇는다: 관문 통과 → merged 알림, 사전 시험 통과 → 검토 투입, 실패 → 보완 투입 또는 [판단].
한 바퀴가 관문·전체 시험이 끝날 때까지 20분 넘게 붙잡혀, 그동안 투입도 메일도 기다리던 것을 푼다(현장: 검토 7건이 기다리는데 워커 2개).
자리: <git 공용 폴더>/orca-kit/jobs (커밋되지 않는다. 워크트리가 함께 본다). 끄기: kit.yaml flow.gate_background: false.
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

T = Path(__file__).resolve().parent
KIND = {"gate": "관문", "check": "사전 시험"}
MAIL_SUBJECTS = ("배경 작업 끝", "background job done")   # 이 제목의 status 메일은 '깨우기'일 뿐이다(drive는 안건으로 올리지 않는다)
LOST_RC = 97          # 실행기가 결과를 남기지 못하고 두 번 끝났다
BUSY_TEXT = "키트 업그레이드가 돌고 있다"


def enabled(cfg):
    """관문·사전 시험을 배경에서 돌리는가(기본 켬). KIT_GATE_SYNC=1이면 끈다(예전처럼 바퀴 안에서 기다린다)."""
    if os.environ.get("KIT_GATE_SYNC") == "1":
        return False
    v = kitlib.cfg_get(cfg, "flow.gate_background", True)
    return str(True if v in (None, "") else v).lower() not in ("false", "0", "no", "off")


def jobs_dir(repo):
    sd = kitlib.slots_dir(repo)
    return sd.parent / "jobs" if sd else None


def key_of(kind, tid, did=""):
    return f"check:{tid}:{did or '-'}" if kind == "check" else f"gate:{tid}"


def _log(d, key):
    return d / (re.sub(r"[^A-Za-z0-9._-]+", "-", key) + ".log")


def _load(d):
    try:
        q = json.loads((d / "queue.json").read_text(encoding="utf-8"))
        return [j for j in q if isinstance(j, dict) and j.get("key")] if isinstance(q, list) else []
    except (OSError, ValueError):
        return []


def _save(d, q):
    tmp = d / "queue.json.kit-tmp"
    tmp.write_text(json.dumps(q, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, d / "queue.json")


class _open:
    """줄을 잠그고 읽는다. 나올 때 바뀌었으면 쓴다."""

    def __init__(self, repo):
        self.d = jobs_dir(repo)
        self.q, self.lk, self.dirty = [], None, False

    def __enter__(self):
        if self.d is None:
            return self
        self.d.mkdir(parents=True, exist_ok=True)
        self.lk = kitlib.locked(None, path=self.d / ".lock")
        self.lk.dry = False      # 줄은 저장소 밖(공용 git 폴더)이다: 미리 보기 표시와 상관없이 잠근다(쓰는 쪽은 부르는 쪽이 미리 보기에서 부르지 않는다)
        self.lk.__enter__()
        self.q = _load(self.d)
        return self

    def __exit__(self, *exc):
        try:
            if self.d is not None and self.dirty and exc[0] is None:
                _save(self.d, self.q)
        finally:
            if self.lk is not None:
                self.lk.__exit__(None, None, None)
        return False


def runner_alive(d):
    """실행기가 살아 있는가: 실행기는 도는 동안 runner.lock을 쥔다(죽으면 풀린다)."""
    try:
        import fcntl
    except ImportError:
        return False
    try:
        fh = open(d / "runner.lock", "a+")
    except OSError:
        return False
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return True
    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    fh.close()
    return False


def _revive(d, q):
    """'도는 중'으로 적혔는데 실행기가 없는 것(실행기가 죽었다·재부팅): 한 번은 다시 줄에 세우고, 두 번째는 결과 없음으로 끝낸다 → 바뀌었는가."""
    if not any(j.get("state") == "running" for j in q) or runner_alive(d):
        return False
    for j in q:
        if j.get("state") != "running":
            continue
        j["tries"] = int(j.get("tries") or 0) + 1
        if j["tries"] >= 2:
            j.update(state="done", rc=LOST_RC, ended=time.time(), lost=True)
        else:
            j.update(state="queued", started=None)
    return True


def enqueue(repo, kind, tid, did="", **meta):
    """줄에 넣는다 → (기록, 새로 넣었는가). 같은 것이 이미 있으면(대기·도는 중·받지 않은 결과) 그것을 돌려준다."""
    key = key_of(kind, tid, did)
    with _open(repo) as o:
        if o.d is None:
            return None, False
        cur = next((j for j in o.q if j["key"] == key), None)
        if cur:
            return cur, False
        rec = {"key": key, "kind": kind, "tid": str(tid), "did": str(did or ""), "meta": meta, "state": "queued", "queued": time.time(), "tries": 0}
        o.q.append(rec)
        o.dirty = True
        return rec, True


def _with_out(d, j):
    j = dict(j)
    try:
        j["out"] = _log(d, j["key"]).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        j["out"] = ""
    if j.get("lost"):
        j["out"] = (j["out"] + "\n" if j["out"] else "") + f"{KIND.get(j['kind'], j['kind'])} 중단({j['tid']}): 배경 실행기가 결과를 남기지 못하고 두 번 끝났다(재부팅·강제 종료) — 직접 돌려 본다"
    return j


def take(repo, key):
    """끝난 결과를 받아 줄에서 뺀다 → 기록(rc·out 포함) | None(없음·아직)."""
    with _open(repo) as o:
        if o.d is None:
            return None
        if _revive(o.d, o.q):
            o.dirty = True
        j = next((x for x in o.q if x["key"] == key and x.get("state") == "done"), None)
        if not j:
            return None
        o.q.remove(j)
        o.dirty = True
        got = _with_out(o.d, j)
    try:
        _log(o.d, key).unlink()
    except OSError:
        pass
    return got


def take_done(repo, kind="gate", pop=True):
    """끝난 것을 모두 받는다(끝난 순서대로)."""
    with _open(repo) as o:
        if o.d is None:
            return []
        if _revive(o.d, o.q) and pop:
            o.dirty = True
        done = sorted((j for j in o.q if j.get("state") == "done" and j["kind"] == kind), key=lambda j: j.get("ended") or 0)
        got = [_with_out(o.d, j) for j in done]
        if pop and done:
            o.q[:] = [j for j in o.q if j not in done]
            o.dirty = True
    if pop:
        for j in got:
            try:
                _log(o.d, j["key"]).unlink()
            except OSError:
                pass
    return got


def snapshot(repo):
    """지금 줄(읽기만) → {'items': [...], 'runner': bool} — status·정지 점검이 본다."""
    d = jobs_dir(repo)
    if d is None or not (d / "queue.json").is_file():
        return {"items": [], "runner": False}
    q = _load(d)
    return {"items": q, "runner": runner_alive(d) if any(j.get("state") in ("queued", "running") for j in q) else False}


def prune(repo, keep=()):
    """이번 실행이 찾지 않은 사전 시험을 뺀다: 대기 중이면 돌릴 까닭이 없어졌고(그 보고가 다른 길로 처리됐다), 끝난 지 10분 넘은 결과는 받을 곳이 없다.
    메일함 전체를 끝까지 본 실행만 부른다."""
    with _open(repo) as o:
        if o.d is None:
            return 0
        now = time.time()
        drop = [j for j in o.q if j["kind"] == "check" and j["key"] not in keep
                and (j.get("state") == "queued" or (j.get("state") == "done" and now - float(j.get("ended") or 0) > 600))]
        if drop:
            o.q[:] = [j for j in o.q if j not in drop]
            o.dirty = True
    for j in drop:
        try:
            _log(o.d, j["key"]).unlink()
        except OSError:
            pass
    return len(drop)


def ensure_runner(repo):
    """기다리는 것이 있는데 실행기가 없으면 띄운다 → 띄웠는가. 실행기는 이 바퀴와 따로 돈다(자기 공유 잠금을 스스로 쥔다)."""
    d = jobs_dir(repo)
    if d is None:
        return False
    q = _load(d)
    if not any(j.get("state") in ("queued", "running") for j in q) or runner_alive(d):
        return False
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_RUN_LOCKED", "KIT_DRY")}
    try:
        with open(d / "runner.out", "a") as lf:
            subprocess.Popen([sys.executable, str(T / "jobs.py"), "--run", "--repo", str(repo)], cwd=str(repo), env=env,
                             stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    except OSError:
        return False
    return True


def brief(snap, now=None):
    """한 줄 요약(없으면 빈 문자열): '관문 X 12분째 · 대기 2(사전 시험 A, 관문 B) · 받지 않은 결과 1'."""
    now = now or time.time()
    it = snap.get("items") or []
    name = lambda j: f"{KIND.get(j['kind'], j['kind'])} {j['tid']}"  # noqa: E731
    parts = [f"{name(j)} {int(max(0, now - float(j.get('started') or now)) // 60)}분째" for j in it if j.get("state") == "running"]
    wait = [j for j in it if j.get("state") == "queued"]
    if wait:
        parts.append(f"대기 {len(wait)}(" + ", ".join(name(j) for j in wait[:4]) + (" …" if len(wait) > 4 else "") + ")")
    done = [j for j in it if j.get("state") == "done"]
    if done:
        parts.append(f"받지 않은 결과 {len(done)}(" + ", ".join(name(j) for j in done[:4]) + (" …" if len(done) > 4 else "") + ")")
    return " · ".join(parts)


def stall_lines(snap, cfg, now=None):
    """정지 점검 줄: 너무 오래 도는 것 · 실행기가 없는데 기다리는 것 · 받지 않은 결과."""
    now = now or time.time()
    it = snap.get("items") or []
    num = lambda k, dflt: float(dflt if kitlib.cfg_get(cfg, k, dflt) in (None, "") else kitlib.cfg_get(cfg, k, dflt))  # noqa: E731
    warn, late = num("flow.jobs.warn_minutes", 60) * 60, num("flow.jobs.unclaimed_minutes", 15) * 60
    out = []
    for j in it:
        if j.get("state") == "running" and j.get("started") and now - float(j["started"]) > warn:
            out.append(f"배경 작업 지연 {KIND.get(j['kind'], j['kind'])} {j['tid']}: {int((now - float(j['started'])) // 60)}분째 돈다 → "
                       f"python3 orchestration/tools/jobs.py 로 로그 자리를 보고, 멈췄으면 그 시험 프로세스를 끝낸다(결과는 다음 바퀴가 받는다)")
    wait = [j for j in it if j.get("state") == "queued"]
    if wait and not snap.get("runner") and now - min(float(j.get("queued") or now) for j in wait) > 120:
        out.append(f"배경 작업 실행기 없음: 대기 {len(wait)}건({', '.join(j['tid'] for j in wait[:4])}) → python3 orchestration/tools/advance.py --tick (다시 띄운다)")
    old = [j for j in it if j.get("state") == "done" and now - float(j.get("ended") or now) > late]
    if old:
        out.append("배경 결과 미수령 " + ", ".join(f"{KIND.get(j['kind'], j['kind'])} {j['tid']}({int((now - float(j['ended'])) // 60)}분 전 끝남)" for j in old[:5])
                   + ": 다음 단계(검토 투입·병합 알림)가 이 결과를 기다린다 → python3 orchestration/tools/advance.py --tick")
    return out


def _notify(repo, cfg, d, j, left):
    """끝났다고 작업 Run에 알린다(매니저가 다음 바퀴를 돈다). 줄이 남아 있고 방금(2분 안) 알렸으면 건너뛴다 — 금방 끝나는 것이 이어질 때 메일이 쏟아지지 않게."""
    wr = kitlib.cfg_get(cfg, "orca.work_run", "")
    v = kitlib.cfg_get(cfg, "flow.jobs.notify", True)
    if not wr or str(True if v in (None, "") else v).lower() in ("false", "0", "no", "off"):
        return
    stamp = d / "notified"
    try:
        last = stamp.stat().st_mtime
    except OSError:
        last = 0
    if left and time.time() - last < 120:
        return
    en = kitlib.agent_lang(cfg) == "en"
    res = ("pass" if j.get("rc") == 0 else f"rc {j.get('rc')}") if en else ("통과" if j.get("rc") == 0 else f"멈춤(rc {j.get('rc')})")
    kind = {"gate": "merge gate", "check": "pre-test"}.get(j["kind"], j["kind"]) if en else KIND.get(j["kind"], j["kind"])
    subj = f"{MAIL_SUBJECTS[1] if en else MAIL_SUBJECTS[0]}: {kind} {j['tid']} {res}" + ((f" (+{left} queued)" if en else f" (대기 {left})") if left else "")
    body = ("Run `python3 orchestration/tools/advance.py --tick`: it picks up the result and does the next step. Do not rerun the gate by hand."
            if en else "`python3 orchestration/tools/advance.py --tick`을 돌린다: 결과를 받아 다음 단계를 낸다. 관문을 손으로 다시 돌리지 않는다.")
    try:
        subprocess.run([kitlib.orca_cli(), "orchestration", "send", "--to", f"run:{wr}", "--type", "status", "--subject", subj[:120], "--body", body],
                       capture_output=True, text=True, timeout=60)
        stamp.write_text(str(time.time()), encoding="utf-8")
    except (OSError, subprocess.TimeoutExpired):
        pass


def run(repo, cfg):
    """실행기: 줄이 빌 때까지 하나씩 돌린다. 다른 실행기가 돌고 있으면 바로 끝난다."""
    d = jobs_dir(repo)
    if d is None:
        return 1
    try:
        import fcntl
    except ImportError:
        return 1
    d.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_RUN_LOCKED", "KIT_DRY")}
    while True:
        fh = open(d / "runner.lock", "a+")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return 0
        try:
            busy = 0
            while True:
                with _open(repo) as o:
                    for j in o.q:          # 앞 실행기가 남긴 '도는 중': 지금 실행기는 나뿐이다
                        if j.get("state") == "running":
                            j["tries"] = int(j.get("tries") or 0) + 1
                            j.update(state="done", rc=LOST_RC, ended=time.time(), lost=True) if j["tries"] >= 2 else j.update(state="queued", started=None)
                            o.dirty = True
                    nxt = next((j for k in ("gate", "check") for j in o.q if j.get("state") == "queued" and j["kind"] == k), None)
                    if nxt:
                        nxt.update(state="running", started=time.time(), pid=os.getpid())
                        o.dirty = True
                        nxt = dict(nxt)
                if not nxt:
                    break
                log = _log(d, nxt["key"])
                cmd = [sys.executable, str(T / "gate.py")] + (["--check"] if nxt["kind"] == "check" else []) + [nxt["tid"]]
                try:
                    with open(log, "w", encoding="utf-8") as lf:
                        rc = subprocess.run(cmd, cwd=str(repo), env=env, stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT).returncode
                except OSError as e:
                    rc = 2
                    log.write_text(f"{KIND.get(nxt['kind'])} 중단({nxt['tid']}): 실행하지 못했다({str(e)[:160]})", encoding="utf-8")
                try:
                    text = log.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    text = ""
                again = rc != 0 and BUSY_TEXT in text and busy < 6    # 키트 업그레이드 중이라 돌지 못했다: 결과가 아니다 → 다시 줄에 세운다
                with _open(repo) as o:
                    j = next((x for x in o.q if x["key"] == nxt["key"]), None)
                    if j:
                        j.update(state="queued", started=None) if again else j.update(state="done", rc=rc, ended=time.time())
                        o.dirty = True
                    left = sum(1 for x in o.q if x.get("state") == "queued")
                if again:
                    busy += 1
                    time.sleep(float(os.environ.get("KIT_JOBS_BUSY_SLEEP", 20)))
                    continue
                busy = 0
                if j:
                    _notify(repo, cfg, d, dict(j), left)
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
        if not any(j.get("state") == "queued" for j in _load(d)):   # 잠금을 놓는 사이에 들어온 것이 있으면 다시 돈다
            return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="배경 작업 줄(병합 관문·사전 시험)")
    ap.add_argument("--run", action="store_true", help="실행기(advance.py가 띄운다)")
    ap.add_argument("--drop", metavar="ID", help="그 작업의 대기 중인 것·끝난 결과를 뺀다")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    if a.run:
        return run(repo, cfg)
    d = jobs_dir(repo)
    if a.drop:
        with _open(repo) as o:
            gone = [j for j in o.q if j["tid"] == a.drop and j.get("state") != "running"]
            o.q[:] = [j for j in o.q if j not in gone]
            o.dirty = bool(gone)
        print(f"{a.drop}: {len(gone)}건 뺐다" + (" (도는 것은 그대로 끝난다)" if any(j["tid"] == a.drop for j in o.q) else ""))
        return 0
    snap = snapshot(repo)
    if a.json:
        print(json.dumps(snap, ensure_ascii=False, indent=1))
        return 0
    if not snap["items"]:
        print("배경 작업 없음")
        return 0
    now = time.time()
    for j in snap["items"]:
        st = j.get("state")
        when = (f"{int((now - float(j.get('started') or now)) // 60)}분째 도는 중" if st == "running"
                else f"대기 {int((now - float(j.get('queued') or now)) // 60)}분" if st == "queued"
                else f"끝남 rc {j.get('rc')} · {int((now - float(j.get('ended') or now)) // 60)}분 전(다음 advance가 받는다)")
        print(f"{KIND.get(j['kind'], j['kind'])} {j['tid']}: {when}" + (f" · 로그 {_log(d, j['key'])}" if st != "queued" else ""))
    if not snap["runner"] and any(j.get("state") == "queued" for j in snap["items"]):
        print("실행기가 없다 → python3 orchestration/tools/advance.py --tick (다시 띄운다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
