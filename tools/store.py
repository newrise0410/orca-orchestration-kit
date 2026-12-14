#!/usr/bin/env python3
"""상태 저장소(SQLite): 작업·투입·검토 판정·한도 전환·이력·루프 상태를 orchestration/state/kit.db 하나에 둔다.

왜: 상태가 YAML 줄 단위 수정과 tsv 덧붙이기에 흩어져 있어서 (1) 줄 수정이 파일을 깨거나 다른 칸을 건드리고,
(2) 초 단위 시각으로 순서를 가려야 했고, (3) 검토 판정이 어느 투입의 것인지 묶여 있지 않았다(v0.16.x 검토 지적).
DB에서는 한 트랜잭션으로 바꾸고, 순서는 행 번호(n)로, 판정은 dispatch ID로 묶는다.

DB와 텍스트 파일의 관계
- DB(kit.db)는 Git에 넣지 않는다(바이너리·병합 불가). 도구는 DB를 읽고 쓴다.
- 텍스트 파일(tasks.yaml · state/dispatch.tsv · route_feedback.tsv · quota_switch.tsv)은 **내보내기**다. DB를 바꿀 때마다 같이
  고쳐 쓰고, 이 파일들이 Git에 커밋된다(이력·다른 PC로 옮기기·사람이 읽기).
- 사람이 텍스트 파일을 직접 고쳤으면(작업을 더하거나 명세를 고침) 다음 도구 실행 때 그 파일을 DB로 들여온다(파일 해시가
  마지막 내보내기와 다르면 들여오기). 새로 clone한 저장소는 DB가 없으므로 첫 실행 때 파일에서 DB를 만든다.
- events.jsonl · drive.json · advance.json은 Git에 넣지 않는 실행 기록이다. 같은 방식으로 DB와 맞춘다.

  python3 orchestration/tools/store.py status     # 표별 행 수, 파일과의 일치 여부
  python3 orchestration/tools/store.py rebuild    # DB를 지우고 텍스트 파일에서 다시 만든다
  python3 orchestration/tools/store.py export     # DB 내용으로 텍스트 파일을 다시 쓴다
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

DB_REL = "orchestration/state/kit.db"
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, ord INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dispatch(n INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, otid TEXT, did TEXT, name TEXT, ts TEXT,
  agent TEXT, model TEXT, effort TEXT, key TEXT, difficulty TEXT, jev TEXT);
CREATE INDEX IF NOT EXISTS dispatch_did ON dispatch(did);
CREATE TABLE IF NOT EXISTS feedback(n INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kit_id TEXT, score REAL, note TEXT, category TEXT, did TEXT);
CREATE TABLE IF NOT EXISTS switches(n INTEGER PRIMARY KEY AUTOINCREMENT, line TEXT);
CREATE TABLE IF NOT EXISTS events(n INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, task TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS kv(name TEXT PRIMARY KEY, value TEXT);
"""
DISPATCH_COLS = ("title", "otid", "did", "name", "ts", "agent", "model", "effort", "key", "difficulty", "jev")
EXPORT_NOTE = "# 이 파일은 상태 저장소(orchestration/state/kit.db)의 내보내기다. 직접 고치면 다음 도구 실행 때 DB로 들여온다.\n"
_conns = {}


def db_path(repo):
    return Path(repo).resolve() / DB_REL


def conn(repo):
    """저장소의 DB 연결(프로세스·스레드마다 하나). 없으면 만든다. 저장소 경로는 절대 경로로 맞춰 같은 저장소에 연결이 둘 생기지 않게 한다."""
    p = db_path(repo)
    k = (os.getpid(), threading.get_ident(), str(p))
    c = _conns.get(k)
    if c is None or not p.exists():   # 파일이 지워졌으면(시험) 다시 연다
        p.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(p), timeout=60, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.executescript(SCHEMA)
        _conns[k] = c
    return c


class _tx:
    """파일 잠금 + DB 트랜잭션 한 묶음(안쪽에서 다시 들어와도 된다). 블록이 예외로 끝나면 DB를 되돌린다.
    순서는 늘 'DB 수정 → 파일 쓰기 → 해시 기록 → COMMIT'이다. 어디서 끊겨도 (1) 파일을 못 썼으면 DB도 되돌아가고,
    (2) 파일은 썼는데 COMMIT을 못 했으면 해시가 안 맞아 다음 읽기 때 파일을 들여온다 — DB와 파일이 조용히 어긋난 채 남지 않는다."""

    def __init__(self, repo, c):
        self.c, self.lk, self.own = c, kitlib.locked(repo), False

    def __enter__(self):
        self.lk.__enter__()
        try:
            if not self.c.in_transaction:
                self.c.execute("BEGIN IMMEDIATE")
                self.own = True
        except BaseException:
            self.lk.__exit__(None, None, None)
            raise
        return self.c

    def __exit__(self, et, ev, tb):
        try:
            if self.own:
                self.c.execute("ROLLBACK" if et else "COMMIT")
        finally:
            self.lk.__exit__(et, ev, tb)
        return False


def _read(p):
    """파일 내용(bytes). 없으면 None."""
    try:
        return Path(p).read_bytes()
    except OSError:
        return None


def _sha(p):
    return _sha_of(_read(p))


def _sha_of(raw):
    return hashlib.sha1(raw).hexdigest() if raw is not None else ""


def _meta(c, key, default=""):
    r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def _set_meta(c, key, value):
    c.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def _key(c, p):
    """해시 기록의 키: 저장소 기준 상대 경로(상대·절대·심볼릭 경로를 섞어 불러도 같은 키)."""
    root = Path(c.execute("PRAGMA database_list").fetchone()[2]).parents[2]
    p = Path(p).resolve()
    try:
        return "sha:" + p.relative_to(root).as_posix()
    except ValueError:
        return "sha:" + str(p)


def _stale(c, p):
    """파일이 마지막으로 DB와 맞춘 뒤 바뀌었는가(사람이 고쳤거나, 새 clone이라 기록이 없다)."""
    return _meta(c, _key(c, p)) != _sha(p)


def _mark(c, p, raw=False):
    """이 파일을 DB와 맞췄다고 적는다. raw(들여온·쓴 바로 그 내용)를 주면 그 해시를 적는다 — 파일을 다시 읽어 해시하면 그 사이에
    사람이 고친 내용이 들여오지도 않은 채 '맞춤'으로 적힌다."""
    _set_meta(c, _key(c, p), _sha(p) if raw is False else _sha_of(raw))


def _write(p, text, expect=False):
    """파일을 통째 바꿔 쓴다(임시 파일 → 바꿔치기: 쓰다 끊겨도 반쪽 파일이 남지 않는다). 쓴 내용(bytes).
    expect(고치기 전에 읽은 내용)를 주면 바꿔치기 직전에 파일이 아직 그 내용인지 본다 — 그 사이 사람이 저장했으면 덮지 않고 예외."""
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    raw = text.encode("utf-8")
    try:
        tmp.write_bytes(raw)
        if expect is not False and _read(p) != expect:
            raise Changed(f"{p}가 고치는 사이에 바뀌었다")
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)
    return raw


class Changed(Exception):
    """도구가 읽은 뒤 쓰기 전에 파일이 바뀌었다(사람이 저장함)."""


def _cell(v):
    """TSV 한 칸: 탭·줄바꿈이 들어가면 줄이 찢어져 다시 들여올 때 뒤 칸을 잃는다."""
    return re.sub(r"[\t\r\n]+", " ", "" if v is None else str(v))


def _dump(o):
    return json.dumps(o, ensure_ascii=False, default=str)


def _enc(o):
    """작업 값을 JSON에 잃지 않고 담는다: YAML의 날짜·시각과 문자열이 아닌 키(1: …)는 JSON에 없어서 표시를 붙여 둔다."""
    if isinstance(o, dict):
        if all(isinstance(k, str) and not k.startswith("__kit_") for k in o):
            return {k: _enc(v) for k, v in o.items()}
        return {"__kit_map__": [[_enc(k), _enc(v)] for k, v in o.items()]}
    if isinstance(o, (list, tuple)):
        return [_enc(v) for v in o]
    if isinstance(o, dt.datetime):
        return {"__kit_dt__": o.isoformat()}
    if isinstance(o, dt.date):
        return {"__kit_date__": o.isoformat()}
    return o


def _dec(o):
    if isinstance(o, list):
        return [_dec(v) for v in o]
    if isinstance(o, dict):
        if len(o) == 1:
            (k, v), = o.items()
            if k == "__kit_map__":
                return {_dec(a): _dec(b) for a, b in v}
            if k == "__kit_dt__":
                return dt.datetime.fromisoformat(v)
            if k == "__kit_date__":
                return dt.date.fromisoformat(v)
        return {k: _dec(v) for k, v in o.items()}
    return o


def _tdump(t):
    return json.dumps(_enc(t), ensure_ascii=False, default=str)


def _tload(d):
    return _dec(json.loads(d))


# ───────────────────────── 작업(tasks)

def _tasks_of(data):
    data = data if isinstance(data, dict) else {}
    return {k: v for k, v in data.items() if k != "tasks"}, [t for t in (data.get("tasks") or []) if isinstance(t, dict) and t.get("id") is not None]


def _parse_tasks(raw):
    """(머리 dict(tasks 빼고), 작업 목록). 내용이 없으면 ({}, [])."""
    if raw is None:
        return {}, []
    return _tasks_of(kitlib.load_tasks_text(raw.decode("utf-8"))[0])


def _tasks_stale(c, tp, ap):
    # 해시는 파일 이름마다 따로 적지만 tasks 표는 하나다: 다른 설정(paths.tasks)으로 읽은 뒤에는 지금 표가 그 파일의 것이라 다시 들여온다
    return _meta(c, "tasks_src") != f"{_key(c, tp)}|{_key(c, ap)}" or _stale(c, tp) or _stale(c, ap)


def sync_tasks(repo, cfg):
    """tasks.yaml·보관 파일이 바뀌었으면 DB로 들여온다. 깨진 YAML이면 예외(예전과 같다)."""
    c = conn(repo)
    tp, ap = kitlib.tasks_path(repo, cfg), kitlib.archive_path(repo, cfg)
    if not _tasks_stale(c, tp, ap):
        return c
    with _tx(repo, c):
        if not _tasks_stale(c, tp, ap):   # 잠금을 기다리는 사이 다른 프로세스가 이미 들여왔다
            return c
        traw, araw = _read(tp), _read(ap)   # 한 번 읽은 그 내용으로 들여오고 그 내용의 해시를 적는다
        had = c.execute("SELECT COUNT(*) FROM tasks WHERE archived=0").fetchone()[0]
        if had and _meta(c, _key(c, tp)) and _meta(c, "tasks_src").startswith(_key(c, tp) + "|") and not (traw or b"").strip():
            # 파일이 사라졌거나 비었다: 들여오면 DB의 작업 정의까지 지워진다. 실수(삭제·덮어쓰기)일 가능성이 커서 멈춘다
            raise SystemExit(f"{tp}가 없거나 비어 있는데 상태 저장소에는 작업 {had}건이 있다. 파일을 되살리려면 "
                             "`python3 orchestration/tools/store.py export`, 정말 비우려면 `store.py rebuild`.")
        head, live = _parse_tasks(traw)
        _, arch = _parse_tasks(araw)
        ids = [str(t["id"]) for t in live]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        c.execute("DELETE FROM tasks")
        seen = set(ids)
        n = 0
        for t in live:   # 같은 ID가 둘이면 뒤의 것이 남는다(예전과 같다). 그런 파일은 update_task가 고치지 않는다(아래 tasks_dup)
            c.execute("INSERT OR REPLACE INTO tasks(id, ord, archived, data) VALUES(?, ?, 0, ?)", (str(t["id"]), n, _tdump(t)))
            n += 1
        for t in arch:   # 같은 ID면 tasks.yaml이 이긴다
            if str(t["id"]) not in seen:
                c.execute("INSERT OR REPLACE INTO tasks(id, ord, archived, data) VALUES(?, ?, 1, ?)", (str(t["id"]), n, _tdump(t)))
                n += 1
        _set_meta(c, "tasks_head", _tdump(head))
        _set_meta(c, "tasks_dup", ", ".join(dup))
        _set_meta(c, "tasks_src", f"{_key(c, tp)}|{_key(c, ap)}")
        _mark(c, tp, traw)
        _mark(c, ap, araw)
    return c


def all_tasks(repo, cfg):
    """(tasks.yaml 꼴의 data, {id: 작업}) — 보관된 작업 포함. kitlib.all_tasks가 부른다."""
    c = sync_tasks(repo, cfg)
    rows = c.execute("SELECT archived, data FROM tasks ORDER BY ord").fetchall()
    live = [_tload(d) for a, d in rows if not a]
    arch = [_tload(d) for a, d in rows if a]
    data = dict(_tload(_meta(c, "tasks_head", "{}") or "{}"))
    data["tasks"] = live
    return data, {str(t["id"]): t for t in arch + live}


def _tasks_text(c):
    import yaml
    rows = c.execute("SELECT data FROM tasks WHERE archived=0 ORDER BY ord").fetchall()
    data = dict(_tload(_meta(c, "tasks_head", "{}") or "{}"))
    data["tasks"] = [_tload(d) for (d,) in rows]
    return EXPORT_NOTE + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=200)


def _write_tasks_file(repo, cfg, c, expect=False):
    """tasks.yaml을 DB 내용으로 통째 다시 쓴다(주석·서식은 남지 않는다 — 줄 단위 반영이 안 될 때만). 쓴 내용(bytes)."""
    return _write(kitlib.tasks_path(repo, cfg), _tasks_text(c), expect)


def _update_task(repo, cfg, tid, changes, validate=None):
    import task_status
    tid = str(tid)
    c = conn(repo)
    tp = kitlib.tasks_path(repo, cfg)
    with _tx(repo, c):
        for _ in range(5):   # 들여온 내용과 지금 파일이 같을 때만 고친다(그 사이 사람이 고쳤으면 다시 들여와서)
            sync_tasks(repo, cfg)
            raw = _read(tp)
            if _sha_of(raw) == _meta(c, _key(c, tp)):
                break
        else:
            raise SystemExit(f"{tp}가 계속 바뀌고 있어 고치지 못했다. 잠시 뒤 다시 한다")
        if _meta(c, "tasks_dup"):
            raise SystemExit(f"{tp}에 같은 ID가 둘 이상 있다({_meta(c, 'tasks_dup')}). 고치면 한쪽 정의가 사라지므로 먼저 파일을 바로잡는다")
        r = c.execute("SELECT archived, data FROM tasks WHERE id=?", (tid,)).fetchone()
        if not r:
            raise SystemExit(f"작업 ID {tid}를 찾지 못했다")
        t = _tload(r[1])
        for k, v in changes.items():
            if v is None:
                t.pop(k, None)
            else:
                t[k] = v
        if validate:
            rows = c.execute("SELECT id, archived, data FROM tasks ORDER BY ord").fetchall()
            errs = validate([t if i == tid else _tload(d) for i, a, d in rows if not a])
            if errs:
                return False, "; ".join(errs[:3])
        c.execute("UPDATE tasks SET data=? WHERE id=?", (_tdump(t), tid))
        if not r[0]:   # 보관된 작업은 보관 파일을 건드리지 않는다(DB에만. 다음 들여오기 때 보관 파일 값으로 돌아간다)
            txt = None
            try:   # 그 줄만 고친다
                txt = (raw or b"").decode("utf-8")
                for k, v in changes.items():
                    txt = task_status._unset_field(txt, tid, k) if v is None else \
                        task_status._set_field(txt, tid, k, v if k == "status" else json.dumps(v, ensure_ascii=False))
                _, after = _load_task_file_text(txt)
                if after != [_tload(d) for (d,) in c.execute("SELECT data FROM tasks WHERE archived=0 ORDER BY ord")]:
                    txt = None
            except (SystemExit, Exception):   # noqa: BLE001
                txt = None
            _mark(c, tp, _write_tasks_file(repo, cfg, c, raw) if txt is None else _write(tp, txt, raw))
    return True, ""


def update_task(repo, cfg, tid, changes, validate=None):
    """작업 한 칸(또는 여러 칸)을 바꾼다. changes: {칸: 값} — 값이 None이면 그 칸을 지운다.
    DB와 tasks.yaml을 한 묶음으로 바꾼다(가능하면 그 줄만 고쳐 주석·서식을 지키고, 안 되면 통째 다시 쓴다. 파일을 못 쓰면 DB도 되돌린다).
    validate(새 작업 목록) → 오류 문자열 목록: 비어 있지 않으면 아무것도 바꾸지 않고 (False, 오류)를 돌려준다. 반환 (True, "")."""
    for _ in range(4):
        try:
            return _update_task(repo, cfg, tid, changes, validate)
        except Changed:   # 쓰기 직전에 사람이 저장했다 → DB는 되돌아갔다. 새 내용을 들여와 다시 한다
            continue
    raise SystemExit(f"{kitlib.tasks_path(repo, cfg)}가 계속 바뀌고 있어 고치지 못했다. 잠시 뒤 다시 한다")


def _add_task(repo, cfg, task, after=""):
    import task_status
    tid = str(task["id"])
    c = conn(repo)
    tp = kitlib.tasks_path(repo, cfg)
    with _tx(repo, c):
        for _ in range(5):
            sync_tasks(repo, cfg)
            raw = _read(tp)
            if _sha_of(raw) == _meta(c, _key(c, tp)):
                break
        else:
            raise SystemExit(f"{tp}가 계속 바뀌고 있어 고치지 못했다. 잠시 뒤 다시 한다")
        if _meta(c, "tasks_dup"):
            raise SystemExit(f"{tp}에 같은 ID가 둘 이상 있다({_meta(c, 'tasks_dup')}). 먼저 파일을 바로잡는다")
        if c.execute("SELECT 1 FROM tasks WHERE id=?", (tid,)).fetchone():
            raise SystemExit(f"작업 ID {tid}는 이미 있다(보관된 작업 포함)")
        rows = c.execute("SELECT id, ord, archived FROM tasks ORDER BY ord").fetchall()
        live = [(i, o) for i, o, a in rows if not a]
        pos = next((o for i, o in live if i == str(after)), None)
        if pos is None:
            pos = max((o for _, o in live), default=-1)
        for i, o, _ in sorted(rows, key=lambda r: -r[1]):     # 뒤 순번을 한 칸씩 민다(뒤에서부터)
            if o > pos:
                c.execute("UPDATE tasks SET ord=? WHERE id=?", (o + 1, i))
        c.execute("INSERT INTO tasks(id, ord, archived, data) VALUES(?, ?, 0, ?)", (tid, pos + 1, _tdump(task)))
        txt = None
        try:   # 그 자리에 항목 하나만 끼운다(주석·서식 보존). 결과가 DB와 다르게 읽히면 통째 다시 쓴다
            txt = task_status.insert_task((raw or b"").decode("utf-8"), task, str(after or ""))
            _, got = _load_task_file_text(txt)
            if got != [_tload(d) for (d,) in c.execute("SELECT data FROM tasks WHERE archived=0 ORDER BY ord")]:
                txt = None
        except (SystemExit, Exception):   # noqa: BLE001
            txt = None
        _mark(c, tp, _write_tasks_file(repo, cfg, c, raw) if txt is None else _write(tp, txt, raw))
    return txt is not None


def add_task(repo, cfg, task, after=""):
    """작업 하나를 더한다(after 작업 바로 뒤, 없으면 맨 끝). DB와 tasks.yaml을 한 묶음으로 바꾼다 → 그 자리에 끼웠는가(False면 파일을 통째 다시 썼다).
    확인(ID 꼴·선행·순환)은 부르는 쪽이 먼저 한다(task_status.new_task)."""
    for _ in range(4):
        try:
            return _add_task(repo, cfg, task, after)
        except Changed:
            continue
    raise SystemExit(f"{kitlib.tasks_path(repo, cfg)}가 계속 바뀌고 있어 고치지 못했다. 잠시 뒤 다시 한다")


def _load_task_file_text(text):
    return _tasks_of(kitlib.load_tasks_text(text)[0])


def set_status(repo, cfg, tid, status):
    return update_task(repo, cfg, tid, {"status": status})


# ───────────────────────── 줄 단위 장부(dispatch · feedback · switches)

def _sync_lines(repo, c, p, table, parse):
    if not _stale(c, p):
        return
    with _tx(repo, c):
        if not _stale(c, p):   # 잠금을 기다리는 사이 다른 프로세스가 이미 들여왔다
            return
        raw = _read(p)
        c.execute(f"DELETE FROM {table}")
        for ln in (raw or b"").decode("utf-8").splitlines():
            row = parse(ln)
            if row:
                c.execute(f"INSERT INTO {table}({', '.join(row)}) VALUES({', '.join('?' * len(row))})", list(row.values()))
        _mark(c, p, raw)


def _append(repo, c, p, table, parse, row, line):
    """들여오기 확인과 덧붙이기를 한 잠금·한 트랜잭션으로(사이에 다른 프로세스가 끼어들지 못한다)."""
    with _tx(repo, c):
        for _ in range(5):   # 들여온 내용과 지금 파일이 같을 때 덧붙인다
            _sync_lines(repo, c, p, table, parse)
            raw = _read(p)
            if _sha_of(raw) == _meta(c, _key(c, p)):
                break
        else:
            raise SystemExit(f"{p}가 계속 바뀌고 있어 덧붙이지 못했다. 잠시 뒤 다시 한다")
        p.parent.mkdir(parents=True, exist_ok=True)
        c.execute(f"INSERT INTO {table}({', '.join(row)}) VALUES({', '.join('?' * len(row))})", list(row.values()))
        add = (("\n" if raw and not raw.endswith(b"\n") else "") + line.rstrip("\n") + "\n").encode("utf-8")   # 끝 줄바꿈이 없던 파일에 줄이 붙지 않게
        with open(p, "ab") as f:
            f.write(add)
        # 해시는 '읽은 내용 + 덧붙인 줄'로 적는다(파일을 다시 읽지 않는다): 그 사이 누가 고쳤으면 해시가 안 맞아 다음 읽기 때 들여온다
        _mark(c, p, (raw or b"") + add)


def _state(repo, name):
    return Path(repo) / "orchestration" / "state" / name


def _parse_dispatch(ln):
    if not ln.strip() or ln.startswith("#"):
        return None
    cells = ln.split("\t")
    if len(cells) < 5 or (cells[0] == "task_id" and cells[1] == "orca_task"):
        return None
    return {k: (cells[i] if len(cells) > i else "") for i, k in enumerate(DISPATCH_COLS)}


def dispatch_rows(repo):
    """투입 기록(오래된 것부터). 각 행: DISPATCH_COLS + n(행 번호 — 순서는 이것으로 본다)."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "dispatch.tsv"), "dispatch", _parse_dispatch)
    cur = c.execute("SELECT n, " + ", ".join(DISPATCH_COLS) + " FROM dispatch ORDER BY n")
    return [dict(zip(("n",) + DISPATCH_COLS, r)) for r in cur.fetchall()]


def add_dispatch(repo, **row):
    row = {k: _cell(row.get(k) or "") for k in DISPATCH_COLS}
    _append(repo, conn(repo), _state(repo, "dispatch.tsv"), "dispatch", _parse_dispatch, row, "\t".join(row[k] for k in DISPATCH_COLS))


def _parse_feedback(ln):
    cells = ln.split("\t")
    if len(cells) < 3 or ln.startswith("#"):
        return None
    try:
        score = float(cells[2])
    except ValueError:
        return None
    return {"ts": cells[0], "kit_id": cells[1], "score": score, "note": cells[3] if len(cells) > 3 else "",
            "category": cells[4].strip() if len(cells) > 4 else "", "did": cells[5].strip() if len(cells) > 5 else ""}


def _feedback_line(row, score=None):
    cells = [row["ts"], row["kit_id"], str(row["score"] if score is None else score), row["note"], row["category"]]
    return "\t".join(cells + ([row["did"]] if row["did"] else []))


def feedback_rows(repo):
    """검토 판정·실적 기록(오래된 것부터): ts, kit_id, score, note, category, did(어느 투입의 판정인지. 예전 기록은 빈 값), n."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "route_feedback.tsv"), "feedback", _parse_feedback)
    cur = c.execute("SELECT n, ts, kit_id, score, note, category, did FROM feedback ORDER BY n")
    return [dict(zip(("n", "ts", "kit_id", "score", "note", "category", "did"), r)) for r in cur.fetchall()]


def add_feedback(repo, ts, kit_id, score, note="", category="", did=""):
    row = {"ts": _cell(ts), "kit_id": _cell(kit_id), "score": float(score), "note": _cell(note), "category": _cell(category).strip(), "did": _cell(did).strip()}
    _append(repo, conn(repo), _state(repo, "route_feedback.tsv"), "feedback", _parse_feedback, row, _feedback_line(row, score))


def _parse_switch(ln):
    return {"line": ln} if ln.strip() and not ln.startswith("#") and len(ln.split("\t")) >= 3 else None


def switch_rows(repo):
    """한도 전환 기록의 칸 목록들(quota_switch.tsv 한 줄 = 한 목록)."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "quota_switch.tsv"), "switches", _parse_switch)
    return [ln.split("\t") for (ln,) in c.execute("SELECT line FROM switches ORDER BY n").fetchall()]


def add_switch(repo, cells):
    line = "\t".join(_cell(x) for x in cells)
    _append(repo, conn(repo), _state(repo, "quota_switch.tsv"), "switches", _parse_switch, {"line": line}, line)


# ───────────────────────── 이력(events)

def _parse_event(ln):
    try:
        j = json.loads(ln)
    except ValueError:
        return None
    if not isinstance(j, dict):
        return None
    return {"ts": str(j.get("ts") or ""), "kind": str(j.get("kind") or ""), "task": str(j.get("task") or ""), "data": _dump(j)}


def add_event(repo, rec):
    """이력 한 줄. DB와 events.jsonl(사람·기존 도구가 읽는 꼴)에 같이 남긴다."""
    row = {"ts": str(rec.get("ts") or ""), "kind": str(rec.get("kind") or ""), "task": str(rec.get("task") or ""), "data": _dump(rec)}
    _append(repo, conn(repo), _state(repo, "events.jsonl"), "events", _parse_event, row, _dump(rec))


def events(repo, kind_prefix=None):
    """이력(오래된 것부터). kind_prefix가 있으면 그 접두로 시작하는 종류만."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "events.jsonl"), "events", _parse_event)
    if kind_prefix:
        cur = c.execute("SELECT data FROM events WHERE substr(kind, 1, ?) = ? ORDER BY n", (len(kind_prefix), kind_prefix))
    else:
        cur = c.execute("SELECT data FROM events ORDER BY n")
    return [json.loads(d) for (d,) in cur.fetchall()]


# ───────────────────────── 문서 한 건(drive.json · advance.json)

def kv_get(repo, name, default=None):
    """state/<name>.json 한 건. 파일이 바뀌었으면(사람이 고침·예전 판이 씀) 파일을 들여온다. 없으면 default."""
    c = conn(repo)
    p = _state(repo, f"{name}.json")
    if _stale(c, p):
        with _tx(repo, c):
            if _stale(c, p):
                raw = _read(p)
                if raw is None:
                    c.execute("DELETE FROM kv WHERE name=?", (name,))
                    _mark(c, p, raw)
                else:
                    try:
                        val = json.loads(raw.decode("utf-8"))
                    except ValueError:   # 파일이 깨졌으면 DB 상태를 지우지 않고 기존 값을 유지한다
                        val = None
                    if val is not None:
                        c.execute("INSERT INTO kv(name, value) VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value", (name, _dump(val)))
                        _mark(c, p, raw)
    r = c.execute("SELECT value FROM kv WHERE name=?", (name,)).fetchone()
    return json.loads(r[0]) if r else default


def kv_set(repo, name, value, indent=None):
    c = conn(repo)
    p = _state(repo, f"{name}.json")
    with _tx(repo, c):
        c.execute("INSERT INTO kv(name, value) VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value", (name, _dump(value)))
        _mark(c, p, _write(p, json.dumps(value, ensure_ascii=False, indent=indent)))


# ───────────────────────── CLI

def rebuild(repo, cfg):
    """DB 내용을 비우고 텍스트 파일에서 다시 들여온다. DB 파일은 지우지 않는다(돌고 있는 drive 등이 연 연결이 끊기지 않게)."""
    c = conn(repo)
    with _tx(repo, c):
        for table in ("tasks", "dispatch", "feedback", "switches", "events", "kv", "meta"):
            c.execute(f"DELETE FROM {table}")
        all_tasks(repo, cfg), dispatch_rows(repo), feedback_rows(repo), switch_rows(repo), events(repo)
        for name in ("drive", "advance"):
            kv_get(repo, name)


def export(repo, cfg):
    """DB 내용으로 텍스트 파일을 다시 쓴다(파일을 먼저 들여오지 않는다 — 지워졌거나 망가진 파일을 DB에서 되살리는 길). 쓴 파일 목록."""
    c = conn(repo)
    with _tx(repo, c):
        if not c.execute("SELECT 1 FROM meta WHERE key='tasks_head'").fetchone():
            raise SystemExit("상태 저장소가 아직 비어 있다(파일을 들여온 적이 없다). 내보내면 텍스트 파일이 빈 내용으로 덮인다 — 먼저 `store.py rebuild`.")
        tp, ap = kitlib.tasks_path(repo, cfg), kitlib.archive_path(repo, cfg)
        written = [(tp, _write_tasks_file(repo, cfg, c))]
        lines = {
            "dispatch.tsv": ["\t".join(_cell(x) for x in r) for r in c.execute("SELECT " + ", ".join(DISPATCH_COLS) + " FROM dispatch ORDER BY n")],
            "route_feedback.tsv": [_feedback_line(dict(zip(("ts", "kit_id", "score", "note", "category", "did"), map(lambda x: "" if x is None else x, r))))
                                   for r in c.execute("SELECT ts, kit_id, score, note, category, did FROM feedback ORDER BY n")],
            "quota_switch.tsv": [ln for (ln,) in c.execute("SELECT line FROM switches ORDER BY n")],
            "events.jsonl": [d for (d,) in c.execute("SELECT data FROM events ORDER BY n")],
        }
        for name, ls in lines.items():
            p = _state(repo, name)
            if ls or p.is_file():
                written.append((p, _write(p, "".join(ln + "\n" for ln in ls))))
        for (name, val) in c.execute("SELECT name, value FROM kv").fetchall():
            p = _state(repo, f"{name}.json")
            written.append((p, _write(p, json.dumps(json.loads(val), ensure_ascii=False, indent=1))))
        _set_meta(c, "tasks_dup", "")
        _set_meta(c, "tasks_src", f"{_key(c, tp)}|{_key(c, ap)}")
        for p, raw in written:
            _mark(c, p, raw)
    return [p for p, _ in written]


def main(argv=None):
    ap = argparse.ArgumentParser(description="상태 저장소(SQLite) 점검·재구성")
    ap.add_argument("cmd", choices=["status", "rebuild", "export"])
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = Path(kitlib.repo_root(a.repo)).resolve()
    cfg = kitlib.load_config(repo, a.config)
    if a.cmd == "rebuild":
        rebuild(repo, cfg)
        print(f"다시 만들었다: {DB_REL}")
    if a.cmd == "export":
        for p in export(repo, cfg):
            print(f"다시 썼다: {Path(p).resolve().relative_to(repo)}")
    c = conn(repo)
    files = {"tasks": kitlib.tasks_path(repo, cfg), "dispatch": _state(repo, "dispatch.tsv"), "feedback": _state(repo, "route_feedback.tsv"),
             "switches": _state(repo, "quota_switch.tsv"), "events": _state(repo, "events.jsonl")}
    for table, p in files.items():
        n = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table:9} {n:6}행  {'파일과 일치' if not _stale(c, p) else '파일이 바뀜(다음 읽기 때 들여온다)'}  {_key(c, p)[4:]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
