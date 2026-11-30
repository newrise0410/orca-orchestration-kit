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
import hashlib
import json
import os
import sqlite3
import sys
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
_conns = {}


def db_path(repo):
    return Path(repo) / DB_REL


def conn(repo):
    """저장소의 DB 연결(프로세스마다 하나). 없으면 만든다."""
    p = db_path(repo)
    k = (os.getpid(), str(p))
    c = _conns.get(k)
    if c is None or not p.exists():   # 파일이 지워졌으면(시험·rebuild) 다시 연다
        p.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(p), timeout=60, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.executescript(SCHEMA)
        _conns[k] = c
    return c


def _sha(p):
    try:
        return hashlib.sha1(Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""


def _meta(c, key, default=""):
    r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def _set_meta(c, key, value):
    c.execute("INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def _stale(c, p):
    """파일이 마지막으로 DB와 맞춘 뒤 바뀌었는가(사람이 고쳤거나, 새 clone이라 기록이 없다)."""
    return _meta(c, f"sha:{p}") != _sha(p)


def _mark(c, p):
    _set_meta(c, f"sha:{p}", _sha(p))


def _dump(o):
    return json.dumps(o, ensure_ascii=False, default=str)


# ───────────────────────── 작업(tasks)

def _load_task_file(p):
    """(머리 dict(tasks 빼고), 작업 목록). 파일이 없으면 ({}, [])."""
    if not p.is_file():
        return {}, []
    data, _ = kitlib.load_tasks_text(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}, []
    return {k: v for k, v in data.items() if k != "tasks"}, [t for t in (data.get("tasks") or []) if isinstance(t, dict) and t.get("id") is not None]


def sync_tasks(repo, cfg):
    """tasks.yaml·보관 파일이 바뀌었으면 DB로 들여온다. 깨진 YAML이면 예외(예전과 같다)."""
    c = conn(repo)
    tp, ap = kitlib.tasks_path(repo, cfg), kitlib.archive_path(repo, cfg)
    if not (_stale(c, tp) or _stale(c, ap)):
        return c
    with kitlib.locked(repo):
        head, live = _load_task_file(tp)
        _, arch = _load_task_file(ap)
        c.execute("BEGIN IMMEDIATE")
        try:
            c.execute("DELETE FROM tasks")
            seen = {str(t["id"]) for t in live}
            n = 0
            for t in live:
                c.execute("INSERT OR REPLACE INTO tasks(id, ord, archived, data) VALUES(?, ?, 0, ?)", (str(t["id"]), n, _dump(t)))
                n += 1
            for t in arch:   # 같은 ID면 tasks.yaml이 이긴다
                if str(t["id"]) not in seen:
                    c.execute("INSERT OR REPLACE INTO tasks(id, ord, archived, data) VALUES(?, ?, 1, ?)", (str(t["id"]), n, _dump(t)))
                    n += 1
            _set_meta(c, "tasks_head", _dump(head))
            _mark(c, tp)
            _mark(c, ap)
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
    return c


def all_tasks(repo, cfg):
    """(tasks.yaml 꼴의 data, {id: 작업}) — 보관된 작업 포함. kitlib.all_tasks가 부른다."""
    c = sync_tasks(repo, cfg)
    rows = c.execute("SELECT archived, data FROM tasks ORDER BY ord").fetchall()
    live = [json.loads(d) for a, d in rows if not a]
    arch = [json.loads(d) for a, d in rows if a]
    data = dict(json.loads(_meta(c, "tasks_head", "{}") or "{}"))
    data["tasks"] = live
    return data, {str(t["id"]): t for t in arch + live}


def _write_tasks_file(repo, cfg, c):
    """tasks.yaml을 DB 내용으로 통째 다시 쓴다(주석·서식은 남지 않는다 — 줄 단위 반영이 안 될 때만)."""
    import yaml
    rows = c.execute("SELECT data FROM tasks WHERE archived=0 ORDER BY ord").fetchall()
    data = dict(json.loads(_meta(c, "tasks_head", "{}") or "{}"))
    data["tasks"] = [json.loads(d) for (d,) in rows]
    tp = kitlib.tasks_path(repo, cfg)
    tp.write_text("# 이 파일은 상태 저장소(orchestration/state/kit.db)의 내보내기다. 직접 고치면 다음 도구 실행 때 DB로 들여온다.\n"
                  + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")


def update_task(repo, cfg, tid, changes, validate=None):
    """작업 한 칸(또는 여러 칸)을 바꾼다. changes: {칸: 값} — 값이 None이면 그 칸을 지운다.
    DB를 한 트랜잭션으로 바꾸고 tasks.yaml에 반영한다(가능하면 그 줄만 고쳐 주석·서식을 지키고, 안 되면 통째 다시 쓴다).
    validate(새 작업 목록) → 오류 문자열 목록: 비어 있지 않으면 아무것도 바꾸지 않고 (False, 오류)를 돌려준다. 반환 (True, "")."""
    import task_status
    tid = str(tid)
    with kitlib.locked(repo):
        c = sync_tasks(repo, cfg)
        r = c.execute("SELECT archived, data FROM tasks WHERE id=?", (tid,)).fetchone()
        if not r:
            raise SystemExit(f"작업 ID {tid}를 찾지 못했다")
        t = json.loads(r[1])
        for k, v in changes.items():
            if v is None:
                t.pop(k, None)
            else:
                t[k] = v
        if validate:
            rows = c.execute("SELECT id, archived, data FROM tasks ORDER BY ord").fetchall()
            errs = validate([t if i == tid else json.loads(d) for i, a, d in rows if not a])
            if errs:
                return False, "; ".join(errs[:3])
        c.execute("UPDATE tasks SET data=? WHERE id=?", (_dump(t), tid))
        tp = kitlib.tasks_path(repo, cfg)
        if not r[0]:   # 보관된 작업은 보관 파일을 건드리지 않는다(DB에만. 다음 들여오기 때 보관 파일 값으로 돌아간다)
            done = False
            try:   # 그 줄만 고친다
                txt = tp.read_text(encoding="utf-8")
                for k, v in changes.items():
                    txt = task_status._unset_field(txt, tid, k) if v is None else \
                        task_status._set_field(txt, tid, k, v if k == "status" else json.dumps(v, ensure_ascii=False))
                _, after = _load_task_file_text(txt)
                want = [json.loads(d) for (d,) in c.execute("SELECT data FROM tasks WHERE archived=0 ORDER BY ord")]
                if json.loads(_dump(after)) == want:
                    tp.write_text(txt, encoding="utf-8")
                    done = True
            except (SystemExit, Exception):   # noqa: BLE001
                done = False
            if not done:
                _write_tasks_file(repo, cfg, c)
            _mark(c, tp)
    return True, ""


def _load_task_file_text(text):
    data, _ = kitlib.load_tasks_text(text)
    data = data if isinstance(data, dict) else {}
    return {k: v for k, v in data.items() if k != "tasks"}, [t for t in (data.get("tasks") or []) if isinstance(t, dict) and t.get("id") is not None]


def set_status(repo, cfg, tid, status):
    return update_task(repo, cfg, tid, {"status": status})


# ───────────────────────── 줄 단위 장부(dispatch · feedback · switches)

def _sync_lines(repo, c, p, table, parse):
    if not _stale(c, p):
        return
    with kitlib.locked(repo):
        lines = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
        c.execute("BEGIN IMMEDIATE")
        try:
            c.execute(f"DELETE FROM {table}")
            for ln in lines:
                row = parse(ln)
                if row:
                    cols = ", ".join(row)
                    c.execute(f"INSERT INTO {table}({cols}) VALUES({', '.join('?' * len(row))})", list(row.values()))
            _mark(c, p)
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise


def _append(repo, c, p, table, row, line):
    with kitlib.locked(repo):
        p.parent.mkdir(parents=True, exist_ok=True)
        c.execute(f"INSERT INTO {table}({', '.join(row)}) VALUES({', '.join('?' * len(row))})", list(row.values()))
        with open(p, "a", encoding="utf-8") as f:
            f.write(line.rstrip("\n") + "\n")
        _mark(c, p)


def _state(repo, name):
    return Path(repo) / "orchestration" / "state" / name


def _parse_dispatch(ln):
    if not ln.strip() or ln.startswith("#"):
        return None
    cells = ln.split("\t")
    if len(cells) < 5:
        return None
    return {k: (cells[i] if len(cells) > i else "") for i, k in enumerate(DISPATCH_COLS)}


def dispatch_rows(repo):
    """투입 기록(오래된 것부터). 각 행: DISPATCH_COLS + n(행 번호 — 순서는 이것으로 본다)."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "dispatch.tsv"), "dispatch", _parse_dispatch)
    cur = c.execute("SELECT n, " + ", ".join(DISPATCH_COLS) + " FROM dispatch ORDER BY n")
    return [dict(zip(("n",) + DISPATCH_COLS, r)) for r in cur.fetchall()]


def add_dispatch(repo, **row):
    c = conn(repo)
    p = _state(repo, "dispatch.tsv")
    _sync_lines(repo, c, p, "dispatch", _parse_dispatch)
    row = {k: str(row.get(k) or "") for k in DISPATCH_COLS}
    _append(repo, c, p, "dispatch", row, "\t".join(row[k] for k in DISPATCH_COLS))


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


def feedback_rows(repo):
    """검토 판정·실적 기록(오래된 것부터): ts, kit_id, score, note, category, did(어느 투입의 판정인지. 예전 기록은 빈 값), n."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "route_feedback.tsv"), "feedback", _parse_feedback)
    cur = c.execute("SELECT n, ts, kit_id, score, note, category, did FROM feedback ORDER BY n")
    return [dict(zip(("n", "ts", "kit_id", "score", "note", "category", "did"), r)) for r in cur.fetchall()]


def add_feedback(repo, ts, kit_id, score, note="", category="", did=""):
    c = conn(repo)
    p = _state(repo, "route_feedback.tsv")
    _sync_lines(repo, c, p, "feedback", _parse_feedback)
    row = {"ts": ts, "kit_id": kit_id, "score": float(score), "note": note, "category": category, "did": did}
    cells = [ts, kit_id, str(score), note, category] + ([did] if did else [])
    _append(repo, c, p, "feedback", row, "\t".join(cells))


def _parse_switch(ln):
    return {"line": ln} if ln.strip() and not ln.startswith("#") and len(ln.split("\t")) >= 3 else None


def switch_rows(repo):
    """한도 전환 기록의 칸 목록들(quota_switch.tsv 한 줄 = 한 목록)."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "quota_switch.tsv"), "switches", _parse_switch)
    return [ln.split("\t") for (ln,) in c.execute("SELECT line FROM switches ORDER BY n").fetchall()]


def add_switch(repo, cells):
    c = conn(repo)
    p = _state(repo, "quota_switch.tsv")
    _sync_lines(repo, c, p, "switches", _parse_switch)
    line = "\t".join(str(x) for x in cells)
    _append(repo, c, p, "switches", {"line": line}, line)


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
    c = conn(repo)
    p = _state(repo, "events.jsonl")
    _sync_lines(repo, c, p, "events", _parse_event)
    _append(repo, c, p, "events", {"ts": rec.get("ts", ""), "kind": rec.get("kind", ""), "task": rec.get("task", ""), "data": _dump(rec)}, _dump(rec))


def events(repo, kind_prefix=None):
    """이력(오래된 것부터). kind_prefix가 있으면 그 접두로 시작하는 종류만."""
    c = conn(repo)
    _sync_lines(repo, c, _state(repo, "events.jsonl"), "events", _parse_event)
    if kind_prefix:
        cur = c.execute("SELECT data FROM events WHERE kind LIKE ? ORDER BY n", (kind_prefix.replace("%", "") + "%",))
    else:
        cur = c.execute("SELECT data FROM events ORDER BY n")
    return [json.loads(d) for (d,) in cur.fetchall()]


# ───────────────────────── 문서 한 건(drive.json · advance.json)

def kv_get(repo, name, default=None):
    """state/<name>.json 한 건. 파일이 바뀌었으면(사람이 고침·예전 판이 씀) 파일을 들여온다. 없으면 default."""
    c = conn(repo)
    p = _state(repo, f"{name}.json")
    if _stale(c, p):
        with kitlib.locked(repo):
            try:
                val = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
            except (OSError, ValueError):
                val = None
            if val is None:
                c.execute("DELETE FROM kv WHERE name=?", (name,))
            else:
                c.execute("INSERT INTO kv(name, value) VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value", (name, _dump(val)))
            _mark(c, p)
    r = c.execute("SELECT value FROM kv WHERE name=?", (name,)).fetchone()
    return json.loads(r[0]) if r else default


def kv_set(repo, name, value, indent=None):
    c = conn(repo)
    p = _state(repo, f"{name}.json")
    with kitlib.locked(repo):
        p.parent.mkdir(parents=True, exist_ok=True)
        c.execute("INSERT INTO kv(name, value) VALUES(?, ?) ON CONFLICT(name) DO UPDATE SET value=excluded.value", (name, _dump(value)))
        p.write_text(json.dumps(value, ensure_ascii=False, indent=indent), encoding="utf-8")
        _mark(c, p)


# ───────────────────────── CLI

def rebuild(repo, cfg):
    p = db_path(repo)
    for k in [k for k in _conns if k[1] == str(p)]:
        _conns.pop(k).close()
    for suf in ("", "-wal", "-shm"):
        Path(str(p) + suf).unlink(missing_ok=True)
    all_tasks(repo, cfg), dispatch_rows(repo), feedback_rows(repo), switch_rows(repo), events(repo)
    for name in ("drive", "advance"):
        kv_get(repo, name)


def main(argv=None):
    ap = argparse.ArgumentParser(description="상태 저장소(SQLite) 점검·재구성")
    ap.add_argument("cmd", choices=["status", "rebuild", "export"])
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    if a.cmd == "rebuild":
        rebuild(repo, cfg)
        print(f"다시 만들었다: {DB_REL}")
    if a.cmd == "export":
        c = sync_tasks(repo, cfg)
        with kitlib.locked(repo):
            _write_tasks_file(repo, cfg, c)
            _mark(c, kitlib.tasks_path(repo, cfg))
        print(f"다시 썼다: {kitlib.tasks_path(repo, cfg).relative_to(repo)}")
    c = conn(repo)
    files = {"tasks": kitlib.tasks_path(repo, cfg), "dispatch": _state(repo, "dispatch.tsv"), "feedback": _state(repo, "route_feedback.tsv"),
             "switches": _state(repo, "quota_switch.tsv"), "events": _state(repo, "events.jsonl")}
    for table, p in files.items():
        n = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"{table:9} {n:6}행  {'파일과 일치' if not _stale(c, p) else '파일이 바뀜(다음 읽기 때 들여온다)'}  {p.relative_to(repo) if p.is_absolute() else p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
