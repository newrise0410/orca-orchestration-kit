#!/usr/bin/env python3
"""배경 작업 줄: 병합 관문(gate.py)·사전 시험(gate.py --check)을 advance 바퀴 밖에서 돌린다 (교훈 L-63).

  python3 orchestration/tools/jobs.py               # 줄 보기(도는 것 · 기다리는 것 · 아직 받지 않은 결과)
  python3 orchestration/tools/jobs.py --drop <ID>   # 그 작업의 대기 중인 것·끝난 결과를 뺀다(도는 것은 그대로 끝난다)
  python3 orchestration/tools/jobs.py --requeue <ID> [gate|check]   # 병합 관문(기본)·사전 시험을 배경 줄에 다시 세운다(손으로 gate.py를 돌리지 않는다)

advance.py가 넣고 실행기(--run)를 띄운다. 사람이 --run을 부를 일은 없다.
실행기는 하나만 돌고, 그 실행기가 여러 일을 함께 돌린다(v0.31, 교훈 L-66): 병합 관문은 통합 브랜치마다 하나씩(서로 다른 통합 브랜치는 함께),
사전 시험은 남는 자리만큼. 한 번에 도는 수는 flow.gate.parallel(기본 = slots.test)까지이고, 장비 부하가 높으면 줄인다(kitlib.gate_cap).
관문을 사전 시험보다 먼저, 넣은 순서대로 고른다.
하나가 끝나면 결과를 줄에 적고 작업 Run에 status 메일 한 통을 보낸다(매니저가 다음 바퀴를 돌게). 결과는 다음 advance가 받아
전이를 잇는다: 관문 통과 → merged 알림, 사전 시험 통과 → 검토 투입, 실패 → 보완 투입 또는 [판단].
한 바퀴가 관문·전체 시험이 끝날 때까지 20분 넘게 붙잡혀, 그동안 투입도 메일도 기다리던 것을 푼다(현장: 검토 7건이 기다리는데 워커 2개).
실행기가 바뀌어도 도는 일은 잃지 않는다(v0.34.1, 교훈 L-84): gate.py가 pid와 종료 코드를 로그 옆(<로그>.rc)에 남기고, 새 실행기는 살아 있는 일을
이어받는다. 키트를 올려 실행기의 코드가 바뀌면 다음 바퀴가 옛 실행기를 물러나게 하고 새로 띄운다(줄이 비기를 기다리지 않는다).
자리: <git 공용 폴더>/orca-kit/jobs (커밋되지 않는다. 워크트리가 함께 본다). 끄기: kit.yaml flow.gate_background: false.
"""
import argparse
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

T = Path(__file__).resolve().parent
KIND = {"gate": "관문", "check": "사전 시험", "full": "통합 시험"}     # full: 통합 브랜치 끝의 전체 시험(v0.38, inttest.py) — tid 자리에 브랜치
MAIL_SUBJECTS = ("배경 작업 끝", "background job done")   # 이 제목의 status 메일은 '깨우기'일 뿐이다(drive는 안건으로 올리지 않는다)
LOST_RC = 97          # 실행기가 결과를 남기지 못하고 두 번 끝났다
BUSY_TEXT = "키트 업그레이드가 돌고 있다"


def enabled(cfg):
    """관문·사전 시험을 배경에서 돌리는가(기본 켬). KIT_GATE_SYNC=1이면 끈다(예전처럼 바퀴 안에서 기다린다)."""
    if os.environ.get("KIT_GATE_SYNC") == "1" or not kitlib.have_flock():
        return False   # 파일 잠금이 없으면(Windows) 실행기를 지킬 수 없다 → 예전처럼 바퀴 안에서 돌린다(unsupported_note)
    v = kitlib.cfg_get(cfg, "flow.gate_background", True)
    return str(True if v in (None, "") else v).lower() not in ("false", "0", "no", "off")


def unsupported_note(cfg):
    """설정은 배경 줄을 켜 뒀는데 이 장비가 받치지 못하면 한 줄(아니면 빈 문자열)."""
    v = kitlib.cfg_get(cfg, "flow.gate_background", True)
    want = str(True if v in (None, "") else v).lower() not in ("false", "0", "no", "off") and os.environ.get("KIT_GATE_SYNC") != "1"
    if want and not kitlib.have_flock():
        return "배경 줄(flow.gate_background)을 쓰지 못한다: 이 장비에는 파일 잠금(fcntl)이 없다(Windows) → 관문·사전 시험을 이 바퀴 안에서 돌린다(끝날 때까지 기다린다)"
    return ""


def jobs_dir(repo):
    sd = kitlib.slots_dir(repo)
    return sd.parent / "jobs" if sd else None


def key_of(kind, tid, did=""):
    return f"check:{tid}:{did or '-'}" if kind == "check" else f"full:{tid}" if kind == "full" else f"gate:{tid}"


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


def _rec(d, key):
    """그 일이 스스로 남기는 기록: {pid, start, at, rc?} — 종료 코드는 부모만 받을 수 있어, 실행기가 바뀌면 잃던 것을 파일로 남긴다."""
    return _log(d, key).with_suffix(".log.rc")


def _write_json(f, obj):
    tmp = f.with_name(f.name + ".kit-tmp")
    try:
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)
        return True
    except OSError:
        return False


def _rm_log(d, key):
    for f in (_log(d, key), _rec(d, key)):
        try:
            f.unlink()
        except OSError:
            pass


def member_start(repo, tids):
    """묶음 관문(gate.py --batch --emit-jobs)이 맡은 다른 작업들: 내 pid를 그 일의 기록으로 남긴다(실행기가 바뀌어도 살아 있는지 본다)."""
    d = jobs_dir(repo)
    if d is None:
        return
    me = {"pid": os.getpid(), "start": kitlib.pid_start(os.getpid()), "at": time.time()}
    for tid in tids:
        _write_json(_rec(d, key_of("gate", tid)), me)


def member_done(repo, tid, rc, text):
    """묶음 관문이 맡은 작업 하나의 결과: 그 일의 로그와 종료 코드를 남긴다(실행기는 앞 실행기가 남긴 일처럼 읽는다)."""
    d = jobs_dir(repo)
    if d is None:
        return
    key = key_of("gate", tid)
    try:
        _log(d, key).write_text(text, encoding="utf-8")
    except OSError:
        pass
    _write_json(_rec(d, key), {"pid": os.getpid(), "start": kitlib.pid_start(os.getpid()), "at": time.time(), "rc": int(rc), "ended": time.time()})


def recorded(main, repo="."):
    """gate.py의 진입점: 내 출력이 배경 줄의 로그로 가고 있으면 pid와 종료 코드를 그 옆에 남긴다(아니면 그냥 돈다).
    환경 변수로 알리지 않고 출력 파일을 대조한다 — 옛 실행기가 띄운 것도 남기고, 관문이 돌리는 시험의 자식에게 새지 않는다."""
    f = None
    try:
        me = os.fstat(1)
        d = jobs_dir(repo) if stat.S_ISREG(me.st_mode) else None
        f = next((x for x in d.glob("*.log") if os.path.samestat(x.stat(), me)), None) if d and d.is_dir() else None
    except (OSError, ValueError):
        pass
    if f is None:
        return main()
    f, me = f.with_suffix(".log.rc"), {"pid": os.getpid(), "start": kitlib.pid_start(os.getpid()), "at": time.time()}
    _write_json(f, me)
    try:
        rc = main()
        rc = rc if isinstance(rc, int) else 0 if rc is None else 1
    except SystemExit as e:
        if e.code is not None and not isinstance(e.code, int):
            print(e.code, file=sys.stderr)
        rc = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
    except Exception:  # noqa: BLE001 — 종전처럼 자취를 남기고 rc 1
        traceback.print_exc()
        rc = 1
    sys.stdout.flush(), sys.stderr.flush()      # 기록을 본 쪽이 바로 로그를 읽는다: 남은 출력을 먼저 내보낸다
    _write_json(f, dict(me, rc=rc, ended=time.time()))
    return rc


class _Kept:
    """앞 실행기가 띄운 일. 내 자식이 아니라 종료 코드를 기다릴 수 없다 → 그 일이 남긴 기록을 본다(Popen처럼 poll만 쓴다)."""

    def __init__(self, d, j):
        self.f, self.since, self.child = _rec(d, j["key"]), float(j.get("started") or 0), j.get("child") or {}

    def _read(self):
        try:
            r = json.loads(self.f.read_text(encoding="utf-8"))
            return r if isinstance(r, dict) and float(r.get("at") or 0) >= self.since else {}     # 같은 일을 앞서 돌렸을 때의 기록은 아니다
        except (OSError, ValueError, TypeError):
            return {}

    def known(self, rec=False):
        """이어받을 수 있는가: 종료 코드를 남겼거나 살아 있다. rec=True면 그 일이 스스로 기록을 남긴 것까지 본다(남기지 않는 옛 gate.py가 아니다)."""
        return self.poll() != LOST_RC and (not rec or bool(self._read()))

    def poll(self):
        r = self._read()
        if r.get("rc") is None and not any(kitlib.pid_live(x["pid"], x.get("start")) for x in (r, self.child) if x.get("pid")):
            r = self._read()           # 기록을 남기고 끝나는 사이였을 수 있다
            return LOST_RC if r.get("rc") is None else r["rc"]
        return r.get("rc")


def _lose(j, now):
    """결과 없이 사라진 일: 한 번은 다시 줄에 세우고, 두 번째는 결과 없음으로 끝낸다."""
    j["tries"] = int(j.get("tries") or 0) + 1
    j.pop("child", None)
    j.pop("batch", None)
    if j["tries"] >= 2:
        j.update(state="done", rc=LOST_RC, ended=now, lost=True)
    else:
        j.update(state="queued", started=None)


def _revive(d, q):
    """'도는 중'으로 적혔는데 실행기도 그 일도 없는 것(재부팅·강제 종료)을 다시 세운다 → 바뀌었는가. 살아 있거나 결과를 남긴 것은 다음 실행기가 이어받는다."""
    if not any(j.get("state") == "running" for j in q) or runner_alive(d):
        return False
    gone = [j for j in q if j.get("state") == "running" and not _Kept(d, j).known()]
    for j in gone:
        _lose(j, time.time())
    return bool(gone)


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
    _rm_log(o.d, key)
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
            _rm_log(o.d, j["key"])
    return got


def snapshot(repo):
    """지금 줄(읽기만) → {'items': [...], 'runner': bool} — status·정지 점검이 본다."""
    d = jobs_dir(repo)
    if d is None or not (d / "queue.json").is_file():
        return {"items": [], "runner": False}
    q = _load(d)
    alive = runner_alive(d) if any(j.get("state") in ("queued", "running") for j in q) else False
    info = {}
    if alive:
        try:
            info = json.loads((d / "runner.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            info = {}
    return {"items": q, "runner": alive, "cap": info.get("cap"), "eff": info.get("eff"), "why": info.get("why") or "",
            "old": bool(info) and info.get("code") != code_sig()}


def history(repo, since=0):
    """끝난 일의 기록(오래된 것부터): [{key, kind, tid, base, queued, started, ended, rc}] — 대기·실행 시간을 재는 데 쓴다."""
    d = jobs_dir(repo)
    out = []
    try:
        for ln in (d / "history.jsonl").read_text(encoding="utf-8").splitlines() if d else []:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if isinstance(r, dict) and float(r.get("ended") or 0) >= since:
                out.append(r)
    except OSError:
        pass
    return out


def stats(repo, now=None, window_s=3600):
    """최근 window_s초 동안 끝난 일의 대기·실행 시간 → {kind: {n, wait_avg, wait_max, run_avg, fail}} (초)."""
    now = now or time.time()
    out = {}
    for r in history(repo, now - window_s):
        try:
            w, t = float(r["started"]) - float(r["queued"]), float(r["ended"]) - float(r["started"])
        except (KeyError, TypeError, ValueError):
            continue
        g = out.setdefault(str(r.get("kind")), {"n": 0, "wait": [], "run": [], "fail": 0, "failed": [], "stopped": []})
        g["n"] += 1
        g["wait"].append(max(0.0, w))
        g["run"].append(max(0.0, t))
        g["fail"] += 1 if r.get("rc") else 0
        if r.get("rc"):     # rc 1 = 시험·빌드 실패, 그 밖(충돌 3 · 통합 브랜치 움직임 4 · 전제 2 …)은 돌지 못하고 멈춘 것
            g["failed" if r.get("rc") == 1 else "stopped"].append(str(r.get("tid") or "?"))
    return {k: {"n": g["n"], "wait_avg": sum(g["wait"]) / g["n"], "wait_max": max(g["wait"]), "run_avg": sum(g["run"]) / g["n"], "fail": g["fail"],
                "failed": g["failed"], "stopped": g["stopped"]} for k, g in out.items()}


def stats_text(st):
    """'사전 시험 6건(대기 평균 2분·최대 7분 · 실행 평균 3분) · 관문 2건(…)' — 없으면 빈 문자열."""
    m = lambda x: f"{x / 60:.0f}분" if x >= 90 else f"{x:.0f}초"  # noqa: E731
    ids = lambda xs: ", ".join(list(dict.fromkeys(xs))[:3]) + (" …" if len(set(xs)) > 3 else "")  # noqa: E731

    def bad(g):
        f, st_ = g.get("failed") or [], g.get("stopped") or []
        if not f and not st_:
            return f" · 멈춤 {g['fail']}" if g.get("fail") else ""
        return (f" · 실패 {len(f)}({ids(f)})" if f else "") + (f" · 멈춤 {len(st_)}({ids(st_)})" if st_ else "")
    return " · ".join(f"{KIND.get(k, k)} {g['n']}건(대기 평균 {m(g['wait_avg'])}·최대 {m(g['wait_max'])} · 실행 평균 {m(g['run_avg'])}"
                      + bad(g) + ")" for k, g in sorted(st.items(), key=lambda kv: kv[0] != "check"))


def pending(repo, kind, tid):
    """그 작업의 그 일이 줄에 있는가(대기·도는 중)."""
    d = jobs_dir(repo)
    return d is not None and any(j["kind"] == kind and j["tid"] == str(tid) and j.get("state") in ("queued", "running") for j in _load(d))


def by_hand(repo, tid, did):
    """그 보고의 사전 시험을 사람이 세웠는가(--requeue <ID> check. 대기·도는 중·받지 않은 결과)."""
    d, key = jobs_dir(repo), key_of("check", tid, did)
    return d is not None and any(j["key"] == key and (j.get("meta") or {}).get("hand") for j in _load(d))


def prune(repo, keep=()):
    """이번 실행이 찾지 않은 사전 시험을 뺀다(손으로 세운 것은 두고, 끝난 뒤 10분이 지나야 뺀다): 대기 중이면 돌릴 까닭이 없어졌고(그 보고가 다른 길로 처리됐다), 끝난 지 10분 넘은 결과는 받을 곳이 없다.
    메일함 전체를 끝까지 본 실행만 부른다."""
    with _open(repo) as o:
        if o.d is None:
            return 0
        now = time.time()
        drop = [j for j in o.q if j["kind"] == "check" and j["key"] not in keep
                and ((j.get("state") == "queued" and not (j.get("meta") or {}).get("hand")) or (j.get("state") == "done" and now - float(j.get("ended") or 0) > 600))]
        if drop:
            o.q[:] = [j for j in o.q if j not in drop]
            o.dirty = True
    for j in drop:
        _rm_log(o.d, j["key"])
    return len(drop)


def code_sig():
    """실행기가 메모리에 쥐고 도는 코드의 표식(gate.py는 일마다 새로 읽으므로 빼고)."""
    h = hashlib.sha256()
    for n in ("jobs.py", "kitlib.py"):
        try:
            h.update((T / n).read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:12]


def _step_down(repo, d):
    """떠 있는 실행기가 키트를 올리기 전 코드로 돌면 물러나게 한다 → 물러났는가(도는 일은 남아 새 실행기가 이어받는다).
    이어받을 수 없는 일(종료 코드를 남기지 않는 옛 gate.py)이 하나라도 돌면 두고 다음 바퀴에 다시 본다.
    줄을 잠근 채 보고 끝낸다: 보는 사이에 실행기가 새 일을 띄우지 못한다."""
    try:
        info = json.loads((d / "runner.json").read_text(encoding="utf-8"))
        pid = int(info["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if info.get("code") == code_sig():
        return False
    try:         # 이 폴더의 실행기가 맞는가(다른 워크트리의 다른 판이 띄운 것은 건드리지 않는다 · pid는 재사용된다)
        args = subprocess.run(["ps", "-ww", "-o", "args=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    if str(T / "jobs.py") not in args or "--run" not in args:
        return False
    with _open(repo) as o:
        if not all(_Kept(d, j).known(rec=True) for j in o.q if j.get("state") == "running"):
            return False
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            return False
    for _ in range(50):
        if not runner_alive(d):
            return True
        time.sleep(0.1)
    return False          # 메일을 보내는 중일 수 있다: 다음 바퀴가 새로 띄운다


def ensure_runner(repo):
    """기다리는 것이 있는데 실행기가 없거나 옛 코드로 돌면 띄운다 → 띄웠는가. 실행기는 이 바퀴와 따로 돈다(자기 공유 잠금을 스스로 쥔다)."""
    d = jobs_dir(repo)
    if d is None:
        return False
    q = _load(d)
    if not any(j.get("state") in ("queued", "running") for j in q) or not kitlib.have_flock() or (runner_alive(d) and not _step_down(repo, d)):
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
    parts = [f"{name(j)} {int(max(0, now - float(j.get('started') or now)) // 60)}분째" + (f"(묶음: {j['batch']}와 함께)" if j.get("batch") and j["batch"] != j["tid"] else "")
             for j in it if j.get("state") == "running"]
    wait = [j for j in it if j.get("state") == "queued"]
    if wait:
        parts.append(f"대기 {len(wait)}(" + ", ".join(name(j) for j in wait[:4]) + (" …" if len(wait) > 4 else "") + ")")
    done = [j for j in it if j.get("state") == "done"]
    if done:
        parts.append(f"받지 않은 결과 {len(done)}(" + ", ".join(name(j) for j in done[:4]) + (" …" if len(done) > 4 else "") + ")")
    if parts and snap.get("cap") and int(snap["cap"]) > 1 and (wait or snap.get("why")):
        parts.append(f"동시 실행 상한 {snap.get('eff') or snap['cap']}/{snap['cap']}" + (f"({snap['why']})" if snap.get("why") else ""))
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
    ww = num("flow.jobs.wait_warn_minutes", 30) * 60
    slow = [j for j in wait if ww and snap.get("runner") and now - float(j.get("queued") or now) > ww]
    if slow:
        out.append("배경 작업 대기 " + ", ".join(f"{KIND.get(j['kind'], j['kind'])} {j['tid']}({int((now - float(j['queued'])) // 60)}분)" for j in slow[:5])
                   + (f": 동시 실행 상한 {snap.get('eff') or snap.get('cap') or 1}/{snap.get('cap') or 1}" + (f"({snap['why']})" if snap.get("why") else ""))
                   + " → 줄이 줄지 않으면 kit.yaml slots.test(시험 자리)·flow.gate.parallel을 본다. 손으로 돌리지 않는다")
    old = [j for j in it if j.get("state") == "done" and now - float(j.get("ended") or now) > late]
    if old:
        out.append("배경 결과 미수령 " + ", ".join(f"{KIND.get(j['kind'], j['kind'])} {j['tid']}({int((now - float(j['ended'])) // 60)}분 전 끝남)" for j in old[:5])
                   + ": 다음 단계(검토 투입·병합 알림)가 이 결과를 기다린다 → python3 orchestration/tools/advance.py --tick")
    return out


def _notify(repo, cfg, d, done, left):
    """끝났다고 작업 Run에 알린다(매니저가 다음 바퀴를 돈다) → 보냈는가. done: 알릴 일의 목록(하나면 종전의 제목 그대로)."""
    wr = kitlib.cfg_get(cfg, "orca.work_run", "")
    v = kitlib.cfg_get(cfg, "flow.jobs.notify", True)
    if not done or not wr or str(True if v in (None, "") else v).lower() in ("false", "0", "no", "off"):
        return True
    en = kitlib.agent_lang(cfg) == "en"

    def one(j):
        res = ("pass" if j.get("rc") == 0 else "failed" if j.get("rc") == 1 else f"stopped (rc {j.get('rc')})") if en \
            else ("통과" if j.get("rc") == 0 else "실패" if j.get("rc") == 1 else f"멈춤(rc {j.get('rc')})")
        kind = {"gate": "merge gate", "check": "pre-test", "full": "integration test"}.get(j["kind"], j["kind"]) if en else KIND.get(j["kind"], j["kind"])
        return f"{kind} {j['tid']} {res}"
    head = one(done[0]) if len(done) == 1 else (f"{len(done)} jobs — " if en else f"{len(done)}건 — ") + ", ".join(one(j) for j in done[:4]) + (" …" if len(done) > 4 else "")
    subj = f"{MAIL_SUBJECTS[1] if en else MAIL_SUBJECTS[0]}: {head}" + ((f" (+{left} queued)" if en else f" (대기 {left})") if left else "")
    body = ("Run `python3 orchestration/tools/advance.py --tick`: it picks up the result and does the next step. Do not rerun the gate by hand."
            if en else "`python3 orchestration/tools/advance.py --tick`을 돌린다: 결과를 받아 다음 단계를 낸다. 관문을 손으로 다시 돌리지 않는다.")
    try:
        subprocess.run([kitlib.orca_cli(), "orchestration", "send", "--to", f"run:{wr}", "--type", "status", "--subject", subj[:160], "--body", body],
                       capture_output=True, text=True, timeout=60)
        (d / "notified").write_text(str(time.time()), encoding="utf-8")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return True


def _history_add(d, j, base):
    """끝난 일을 기록에 더한다(대기·실행 시간을 재는 데 쓴다). 커지면 뒤쪽만 남긴다."""
    h = d / "history.jsonl"
    try:
        with open(h, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({k: j.get(k) for k in ("key", "kind", "tid", "queued", "started", "ended", "rc")} | {"base": base}, ensure_ascii=False) + "\n")
        if h.stat().st_size > 300000:
            keep = h.read_text(encoding="utf-8").splitlines()[-600:]
            tmp = h.with_name("history.jsonl.kit-tmp")
            tmp.write_text("\n".join(keep) + "\n", encoding="utf-8")
            os.replace(tmp, h)
    except OSError:
        pass


def slot_waiting(repo):
    """시험 자리(slots.test)를 기다리는 배경 일의 키 {'check:<ID>', 'gate:<ID>'} — 떠 있지만 아직 시험을 돌리지 않는다."""
    try:
        return {e["tag"] for e in kitlib.slot_entries(repo) if e["slot"] is None and e["tag"]}
    except Exception:  # noqa: BLE001
        return set()


def _cfg_sig(repo, path=None):
    try:
        st = (Path(path) if path else Path(repo) / kitlib.CONFIG_REL).stat()
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def run(repo, cfg, path=None):
    """실행기: 줄이 빌 때까지 돌린다. 다른 실행기가 돌고 있으면 바로 끝난다.
    kit.yaml이 바뀌면 다시 읽는다(현장: 아홉 시간 떠 있던 실행기가 밤새 올린 시험 자리를 모르고 옛 수로 돌렸다).
    사전 시험이 자리를 모두 쥔 채 시험 자리만 기다리고 있으면 병합 관문은 그것을 세지 않고 더 띄운다(모두 합쳐 상한의 두 배까지).
    한 번에 kitlib.gate_cap(cfg)개까지: 병합 관문은 통합 브랜치마다 하나, 같은 작업의 일은 하나, 관문이 사전 시험보다 먼저."""
    d = jobs_dir(repo)
    if d is None:
        return 1
    try:
        import fcntl
    except ImportError:
        print("배경 실행기를 띄울 수 없다: 이 장비에는 파일 잠금(fcntl)이 없다(Windows). 관문·사전 시험은 바퀴 안에서 돈다(advance.py --tick · gate.py <ID>)", file=sys.stderr)
        return 1
    d.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k not in ("KIT_RUN_LOCKED", "KIT_DRY")}
    poll = float(os.environ.get("KIT_JOBS_POLL", 1))
    code, stop = code_sig(), []
    try:
        signal.signal(signal.SIGTERM, lambda *_: stop.append(1))     # 물러나라: 새 일을 띄우지 않고 이 바퀴를 마친 뒤 끝난다(도는 일은 남는다)
    except ValueError:      # 주 스레드가 아니다(시험)
        pass
    while True:
        fh = open(d / "runner.lock", "a+")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return 0
        sig = _cfg_sig(repo, path)
        procs, lanes, lanes_at, info_last = {}, {}, 0.0, None    # procs: {key: {"p", "lf", "log", "job", "base"}}
        pend, last_mail = [], 0.0                                    # 아직 알리지 않은 끝난 일(메일이 쏟아지지 않게 2분에 한 통으로 묶는다)
        try:
            while not stop:
                now = time.time()
                s2 = _cfg_sig(repo, path)
                if s2 != sig:
                    try:
                        new = kitlib.load_config(repo, path)
                        if isinstance(new, dict) and new:
                            cfg, sig = new, s2
                    except Exception:  # noqa: BLE001 — 고치는 중인 파일이면 앞의 설정으로 두고 다음에 다시 읽는다
                        pass
                cap, why = kitlib.gate_cap(cfg)
                full = kitlib.gate_parallel(cfg)
                info = {"pid": os.getpid(), "cap": full, "eff": cap, "why": why, "code": code}
                if info != info_last:
                    _write_json(d / "runner.json", info)
                    info_last = info
                started = []
                with _open(repo) as o:
                    left_by = [j for j in o.q if j.get("state") == "running" and j["key"] not in procs]
                    for j in left_by:      # '도는 중'인데 내가 띄운 것이 아니다: 앞 실행기가 남겼다(지금 실행기는 나뿐이다) → 살아 있으면 이어받는다
                        k = _Kept(d, j)
                        if k.known():
                            procs[j["key"]] = {"p": k, "lf": None, "log": _log(d, j["key"]), "job": dict(j), "base": None}
                        else:
                            _lose(j, now)
                            o.dirty = True
                    waiting = [j for j in o.q if j.get("state") == "queued" and not stop]
                    idle = 0
                    if full > 1 and cap <= len(procs) < 2 * full and any(j["kind"] == "gate" for j in waiting):
                        sw = slot_waiting(repo)
                        idle = sum(1 for x in procs.values() if x["job"]["kind"] == "check" and f"check:{x['job']['tid']}" in sw)
                    if waiting and len(procs) - idle < cap:
                        if now - lanes_at > 30 or any(j["tid"] not in lanes for j in waiting) or any(x["base"] is None for x in procs.values()):
                            try:
                                lanes = {str(i): str((t or {}).get("base") or "") for i, t in kitlib.all_tasks(repo, cfg)[1].items()}
                            except Exception:  # noqa: BLE001 — 작업 목록을 못 읽으면 모두 한 줄로 본다(차례로 돈다)
                                lanes = {}
                            lanes_at = now
                            for x in procs.values():       # 이어받은 일의 통합 브랜치
                                if x["base"] is None:
                                    x["base"] = lanes.get(x["job"]["tid"]) or "?"
                        tids = {x["job"]["tid"] for x in procs.values()}
                        bases = {x["base"] for x in procs.values() if x["job"]["kind"] == "gate"}
                        for kind in ("gate", "check", "full"):
                            for j in waiting:
                                if len(procs) + len(started) - (idle if kind == "gate" else 0) >= cap or len(procs) + len(started) >= 2 * full:
                                    break
                                if j["kind"] != kind or j["tid"] in tids or float(j.get("not_before") or 0) > now:
                                    continue
                                base = lanes.get(j["tid"]) or "?"
                                if kind == "gate" and base in bases:      # 같은 통합 브랜치의 병합은 차례로
                                    continue
                                mates = []
                                lim = kitlib.gate_batch(cfg, sum(1 for m in waiting if m["kind"] == "gate" and m.get("state") == "queued"
                                                                 and (lanes.get(m["tid"]) or "?") == base))
                                if kind == "gate" and base != "?" and lim >= 2 and not (j.get("meta") or {}).get("solo"):
                                    # 묶음 관문(KF-100): 같은 통합 브랜치에서 기다리는 관문을 함께 띄운다(전체 시험 한 번)
                                    for m in waiting:
                                        if len(mates) + 1 >= lim:
                                            break
                                        if (m is j or m["kind"] != "gate" or m.get("state") != "queued" or m["tid"] in tids
                                                or float(m.get("not_before") or 0) > now or (m.get("meta") or {}).get("solo")
                                                or (lanes.get(m["tid"]) or "?") != base):
                                            continue
                                        mates.append(m)
                                j.update(state="running", started=now, pid=os.getpid())
                                o.dirty = True
                                tids.add(j["tid"])
                                for m in mates:
                                    m.update(state="running", started=now, pid=os.getpid(), batch=j["tid"])
                                    tids.add(m["tid"])
                                if mates:
                                    j["batch"] = j["tid"]
                                if kind == "gate":
                                    bases.add(base)
                                started.append((dict(j), base, [dict(m) for m in mates]))
                    left = sum(1 for j in o.q if j.get("state") == "queued")
                kids = {}
                for j, base, mates in started:
                    log = _log(d, j["key"])
                    cmd = [sys.executable, str(T / "gate.py")] + (["--full", j["tid"]] if j["kind"] == "full" else (["--check"] if j["kind"] == "check" else [])
                        + (["--batch", "--emit-jobs"] if mates else []) + [j["tid"]] + [m["tid"] for m in mates])
                    try:
                        lf = open(log, "w", encoding="utf-8")
                        p = subprocess.Popen(cmd, cwd=str(repo), env=env, stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT)
                    except OSError as e:
                        try:
                            log.write_text(f"{KIND.get(j['kind'])} 중단({j['tid']}): 실행하지 못했다({str(e)[:160]})", encoding="utf-8")
                        except OSError:
                            pass
                        p, lf = None, None
                    procs[j["key"]] = {"p": p, "lf": lf, "log": log, "job": j, "base": base}
                    pid = getattr(p, "pid", None)
                    if pid:
                        kids[j["key"]] = {"pid": pid, "start": kitlib.pid_start(pid)}
                    for m in mates:    # 묶음의 다른 작업: 같은 프로세스가 맡는다 → 그 일이 남기는 기록(member_done)으로 읽는다
                        if pid:
                            m["child"] = kids[m["key"]] = kids[j["key"]]
                        procs[m["key"]] = {"p": _Kept(d, m) if pid else None, "lf": None, "log": _log(d, m["key"]), "job": m, "base": base}
                if started:       # 실행기가 바뀌면 다음 실행기가 이 pid로 이어받는다(gate.py가 자기 기록을 남기기 전이라도)
                    with _open(repo) as o:
                        for j in o.q:
                            if j["key"] in kids:
                                j["child"] = kids[j["key"]]
                                o.dirty = True
                ended = []
                for key, x in list(procs.items()):
                    rc = 2 if x["p"] is None else x["p"].poll()
                    if rc is None:
                        continue
                    if x["lf"] is not None:
                        x["lf"].close()
                    del procs[key]
                    try:
                        text = x["log"].read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        text = ""
                    ended.append((key, rc, x, rc != 0 and BUSY_TEXT in text))
                if ended:
                    with _open(repo) as o:
                        for key, rc, x, busy in ended:
                            j = next((y for y in o.q if y["key"] == key), None)
                            if not j:
                                continue
                            n = int(j.get("busy") or 0)
                            if rc == LOST_RC and isinstance(x["p"], _Kept):
                                _lose(j, time.time())
                            elif busy and n < 6:   # 키트 업그레이드 중이라 돌지 못했다: 결과가 아니다 → 잠깐 뒤 다시 줄에 세운다
                                j.pop("batch", None)
                                j.update(state="queued", started=None, busy=n + 1, not_before=time.time() + float(os.environ.get("KIT_JOBS_BUSY_SLEEP", 20)))
                            else:
                                j.update(state="done", rc=rc, ended=time.time())
                            if j["state"] == "done":
                                _history_add(d, j, x["base"] or "")
                                pend.append(dict(j))
                            o.dirty = True
                        left = sum(1 for j in o.q if j.get("state") == "queued")
                busy_now = bool(procs) or left > 0
                # 알림: 남은 일이 없으면 바로, 있으면 2분에 한 통(끝난 것을 묶어서)
                if pend and (not busy_now or time.time() - last_mail >= 120):
                    _notify(repo, cfg, d, pend, left)
                    pend, last_mail = [], time.time()
                if not procs and left == 0:
                    break
                time.sleep(poll)
        finally:
            for x in procs.values():       # 실행기가 도중에 끝난다(물러나라는 신호·예외): 자식은 그대로 끝까지 돌고, 다음 실행기가 이어받는다
                if x.get("lf") is not None:
                    try:
                        x["lf"].close()
                    except OSError:
                        pass
            if pend:
                _notify(repo, cfg, d, pend, 0)
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
        if stop or not any(j.get("state") == "queued" for j in _load(d)):   # 잠금을 놓는 사이에 들어온 것이 있으면 다시 돈다
            return 0


def requeue(repo, cfg, tid, kind="gate", approve=""):
    """병합 관문·사전 시험을 배경 줄에 다시 세운다 → (rc, 줄). 매니저가 gate.py를 자기 세션의 자식으로 돌리면 끝날 때까지 붙잡히고 교체도 밀린다(현장).
    관문: 줄에 넣고 실행기를 띄운다 — 결과는 다음 --tick이 받는다(통과 → merged, 실패 → [판단]).
    사전 시험: 그 작업의 마지막 구현 보고를 '아직 처리하지 않음'으로 되돌리고 줄에 넣는다 — 다음 --tick이 결과를 받아 검토를 내거나 보완을 낸다."""
    import routing
    import store
    _, tasks = kitlib.all_tasks(repo, cfg)
    t = tasks.get(tid)
    name = KIND.get(kind, kind)
    if not t or str(t.get("status", "")).lower() == "merged":
        return 2, f"{tid}: 없는 작업이거나 이미 merged다"
    if not kitlib.is_gate_target(t, cfg):
        return 2, f"{tid}: 병합 관문 대상이 아니다(branch {t.get('branch') or '?'} → base {t.get('base') or '?'})"
    if t.get("hold"):
        return 2, f"{tid}: 보류 중이다(hold: {str(t['hold'])[:80]}) — 보류를 먼저 푼다"
    if jobs_dir(repo) is None:
        return 2, "배경 줄을 둘 자리(git 공용 폴더)를 찾지 못했다"
    if not enabled(cfg):
        return 2, f"배경 줄이 꺼져 있다(flow.gate_background: false) — orchestration/tools/gate.py {'--check ' if kind == 'check' else ''}{tid}"
    did = mid = ""
    if kind == "gate":
        import approval
        try:
            if approve:
                approval.record(repo, tid, approval.tip(repo, kitlib.git_remote(cfg), str(t.get("branch") or "")), "hand", why=approve)
            ap = approval.check(repo, cfg, tasks, tid)
        except RuntimeError as e:
            return 2, f"{tid}: {e}"
        if ap["stop"]:
            return approval.RC, f"{tid}: 줄에 세우지 않았다 — {ap['why']} → {approval.ways(tid)}"
    if kind == "check":
        rows = [r for r in routing.read_dispatch(repo, set(tasks)) if r["kit_id"] == tid]
        if not rows or rows[-1]["mode"] == "review":
            return 2, f"{tid}: 마지막 투입이 구현 쪽이 아니다({rows[-1]['mode'] if rows else '투입 기록 없음'}) — 사전 시험은 구현 보고 뒤, 검토 투입 전에 돈다. 병합 관문이면 --requeue {tid} gate"
        did = rows[-1]["did"]
        wr = kitlib.cfg_get(cfg, "orca.work_run", "")
        try:
            p = subprocess.run([kitlib.orca_cli(), "orchestration", "inbox", "--terminal", f"run:{wr}", "--limit", str(int(kitlib.cfg_get(cfg, "flow.inbox_limit", 500) or 500)), "--full", "--json"],
                               capture_output=True, text=True, timeout=60)
            out_ = (p.stdout or "").strip()
            try:
                d_ = json.loads(out_ or "{}")
            except ValueError:
                d_ = json.loads(out_.splitlines()[-1])
            msgs = ((d_.get("result") or {}).get("messages") or []) if isinstance(d_, dict) and d_.get("ok") else []
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            msgs = []
        mid = next((str(m.get("id")) for m in reversed(msgs) if m.get("type") == "worker_done" and kitlib.msg_payload(m).get("dispatchId") == did), "")
        if not mid:
            return 2, f"{tid}: 그 투입({did})의 worker_done 메일을 메일함에서 찾지 못했다 — 보고가 아직 오지 않았거나 flow.inbox_limit 밖이다"
    key = key_of(kind, tid, did)
    with kitlib.locked(repo, "advance"):          # 한 바퀴(advance)와 겹치지 않게: 그 바퀴가 줄을 다듬는 중이면 기다린다
        with _open(repo) as o:
            cur = next((j for j in o.q if j["key"] == key), None)
            if cur and cur.get("state") in ("queued", "running"):
                return 0, f"{name} {tid}: 이미 줄에 있다({'도는 중' if cur['state'] == 'running' else '대기'}) — 끝나면 메일이 오고 --tick이 결과를 받는다"
            if cur:      # 받지 않은 옛 결과: 다시 돌리기로 했으니 버린다
                o.q.remove(cur)
            o.q.append({"key": key, "kind": kind, "tid": str(tid), "did": did, "meta": {"lead": "다시 돌림(--requeue)", "ev": {}} if kind == "gate" else {"mid": mid, "hand": True},
                        "state": "queued", "queued": time.time(), "tries": 0})
            o.dirty = True
        if kind == "check":      # 그 보고를 다시 처리하게 한다(다음 --tick이 사전 시험 결과를 받아 잇는다)
            st = store.kv_get(repo, "advance", {}) or {}
            st["processed"] = [x for x in (st.get("processed") or []) if x != mid]
            store.kv_set(repo, "advance", st, indent=1)
    kitlib.log_event(repo, "jobs:requeue", tid, job=kind)
    ensure_runner(repo)
    return 0, (f"[자동] {tid}: {name}을 배경 줄에 다시 세웠다 — 끝나면 메일이 오고 다음 --tick이 결과를 받는다(기다리며 gate.py를 손으로 돌리지 않는다)")


def main(argv=None):
    ap = argparse.ArgumentParser(description="배경 작업 줄(병합 관문·사전 시험)")
    ap.add_argument("--run", action="store_true", help="실행기(advance.py가 띄운다)")
    ap.add_argument("--drop", metavar="ID", help="그 작업의 대기 중인 것·끝난 결과를 뺀다")
    ap.add_argument("--requeue", nargs="+", metavar=("ID", "KIND"), help="<ID> [gate|check]: 병합 관문(기본)·사전 시험을 배경 줄에 다시 세운다")
    ap.add_argument("--approve", metavar="까닭", help="--requeue <ID> gate: 작업 브랜치의 지금 커밋을 직접 확인했다고 적고 세운다(누가·왜)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    if a.run:
        return run(repo, cfg, a.config)
    d = jobs_dir(repo)
    if a.requeue:
        kind = a.requeue[1] if len(a.requeue) > 1 else "gate"
        if len(a.requeue) > 2 or kind not in KIND or (a.approve is not None and (kind != "gate" or not a.approve.strip())):
            ap.error("--requeue <ID> [gate|check] (--approve '<까닭>'은 gate에만)")
        rc, line = requeue(repo, cfg, a.requeue[0], kind, a.approve or "")
        print(line, file=sys.stderr if rc else sys.stdout)
        return rc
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
        mate = j.get("batch")
        lead_log = _log(d, key_of("gate", mate)) if mate else None
        print(f"{KIND.get(j['kind'], j['kind'])} {j['tid']}: {when}"
              + (f" · 묶음 관문({mate}와 함께, 로그 {lead_log})" if mate and mate != j["tid"] and st == "running"
                 else f" · 묶음 관문 · 로그 {_log(d, j['key'])}" if mate and st == "running"
                 else f" · 로그 {_log(d, j['key'])}" if st != "queued" else ""))
    if snap.get("old"):
        n = sum(1 for j in snap["items"] if j.get("state") == "running" and not _Kept(d, j).known(rec=True))
        print("실행기가 키트를 올리기 전 코드로 돈다 → 다음 --tick이 새로 띄운다(도는 일은 이어받는다)"
              + (f". 옛 gate.py로 도는 {n}건은 이어받을 수 없어 끝나기를 기다린다 — 실행기를 손으로 끝내지 않는다" if n else ""))
    if not snap["runner"] and any(j.get("state") == "queued" for j in snap["items"]):
        print("실행기가 없다 → python3 orchestration/tools/advance.py --tick (다시 띄운다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
