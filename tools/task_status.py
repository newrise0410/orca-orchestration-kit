#!/usr/bin/env python3
"""tasks.yaml에서 작업 하나의 status·hold 등을 바꾼다. 주석·서식을 그대로 둔다(줄 단위 수정).

사용:
  python3 orchestration/tools/task_status.py <작업ID> <todo|ready|running|review|merged> [--tasks PATH]
  python3 orchestration/tools/task_status.py <작업ID> [status] --hold <사유> | --unhold
블록형(- id: X ... status: todo)과 흐름형({id: X, ..., status: todo}) 둘 다 지원한다.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402


def set_status(text, tid, status):
    return set_field(text, tid, "status", status)


def _drop_block(lines, j, key_indent):
    """lines[j]부터 key_indent보다 깊게 들여쓴 줄(블록 스칼라 `|`·`>` 본문, 중첩 값)을 지운다. 본문 사이 빈 줄도 같이."""
    while j < len(lines):
        k = j
        while k < len(lines) and not lines[k].strip():
            k += 1
        if k < len(lines) and len(lines[k]) - len(lines[k].lstrip()) > key_indent:
            del lines[j:k + 1]
        else:
            break


BLOCK_HEAD = re.compile(r"^[|>][+\-0-9]*$")   # 블록 스칼라 머리: |  >  |-  >+  |2-  >-2 …


def _flow_scan(lines, i, key):
    """흐름형 항목({id: X, …})을 따옴표·중첩을 따라가며 훑어 맨 바깥 key를 찾는다(값·제목 안의 'key: …' 글자는 건너뛴다).
    반환: ("found", 줄, 키 시작, 값 끝) | ("end", 줄, 닫는 } 위치) | None(닫는 }가 없다)"""
    key_rx = re.compile(re.escape(key) + r":(?=[\s,}]|$)")
    j, col, depth, q, at_start, found = i, lines[i].index("{") + 1, 1, None, True, None

    def done(ve):
        ln = lines[found[0]]
        while ve > found[2] and ln[ve - 1].isspace():
            ve -= 1
        return ("found", found[0], found[1], ve)

    while j < len(lines):
        ln = lines[j]
        while col < len(ln):
            ch = ln[col]
            if q == '"':
                if ch == "\\":
                    col += 2
                    continue
                if ch == '"':
                    q = None
            elif q == "'":
                if ch == "'":
                    if ln[col + 1:col + 2] == "'":
                        col += 2
                        continue
                    q = None
            elif ch in "\"'":
                q, at_start = ch, False
            elif ch == "#" and (col == 0 or ln[col - 1].isspace()):
                break
            elif ch in "[{":
                depth, at_start = depth + 1, False
            elif ch in "]}":
                depth -= 1
                if depth == 0:
                    return done(col) if found else ("end", j, col)
            elif ch == "," and depth == 1:
                if found:
                    return done(col)
                at_start = True
            elif depth == 1 and at_start and not ch.isspace():
                m = key_rx.match(ln, col)
                if m:
                    found = (j, col, m.end())
                at_start = False
            col += 1
        if found:   # 값은 한 줄 안에 있어야 한다: 따옴표·괄호가 열린 채 줄이 끝나면 어디까지가 값인지 줄 단위로는 못 가린다
            if q or depth > 1:
                raise SystemExit(f"{key}: 값이 여러 줄에 걸쳐 있어 줄 단위로 고칠 수 없다(tasks.yaml에서 한 줄로 고친 뒤 다시)")
            return done(min(col, len(ln)))
        j, col = j + 1, 0
    return None


def _key_indent(ln, m):
    """블록형 항목(`- id: X`)에서 그 항목 키들의 들여쓰기."""
    return len(m.group(1)) + len(ln[len(m.group(1)):]) - len(ln[len(m.group(1)) + 1:].lstrip())


def _set_field(text, tid, key, value):
    """작업 tid의 key 값을 바꾸거나 넣는다(주석·서식 보존). status 말고 hold 같은 칸에도 쓴다(값은 YAML 그대로 들어간다)."""
    lines = text.split("\n")
    id_re = re.compile(r"^(\s*)-\s*(\{\s*)?id:\s*['\"]?" + re.escape(tid) + r"['\"]?\s*(,|$|\})")
    for i, ln in enumerate(lines):
        m = id_re.match(ln)
        if not m:
            continue
        if m.group(2):  # 흐름형: 같은 줄(또는 닫는 } 까지)
            r = _flow_scan(lines, i, key)
            if not r:
                raise SystemExit(f"{tid}: 흐름형 항목의 끝(}})을 찾지 못했다")
            if r[0] == "found":
                _, j, ks, ve = r
                lines[j] = lines[j][:ks] + f"{key}: {value}" + lines[j][ve:]
            else:
                _, j, k = r
                lines[j] = lines[j][:k].rstrip() + f", {key}: {value}" + lines[j][k:]
            return "\n".join(lines)
        indent, kind = len(m.group(1)), _key_indent(ln, m)
        j = i + 1
        while j < len(lines):
            l2 = lines[j]
            if (re.match(r"^\s*-\s", l2) and len(l2) - len(l2.lstrip()) <= indent) or (l2.strip() and len(l2) - len(l2.lstrip()) <= indent):
                break
            sm = re.match(r"^(\s*)" + re.escape(key) + r":\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|(?:[^#\n]|(?<=\S)#)*?)(\s+#.*)?$", l2)
            if sm and len(sm.group(1)) == kind:   # 그 항목의 키 줄만(블록 스칼라 본문 안의 'key: …' 줄은 아니다)
                t = sm.group(3)
                tail = (" " + t.lstrip() if not t.startswith(" ") else t) if t else ""
                if BLOCK_HEAD.match(sm.group(2).strip()):   # 블록 스칼라였으면 본문도 걷어 낸다
                    _drop_block(lines, j + 1, len(sm.group(1)))
                lines[j] = f"{sm.group(1)}{key}: {value}{tail}"
                return "\n".join(lines)
            j += 1
        # 그 칸이 없으면 항목 끝에 추가(뒤 빈 줄 앞)
        while j > i + 1 and not lines[j - 1].strip():
            j -= 1
        lines.insert(j, " " * kind + f"{key}: {value}")
        return "\n".join(lines)
    raise SystemExit(f"작업 ID {tid}를 찾지 못했다")


def _unset_field(text, tid, key):
    """작업 tid에서 key 칸을 지운다(없으면 그대로). hold 해제 등에 쓴다."""
    lines = text.split("\n")
    id_re = re.compile(r"^(\s*)-\s*(\{\s*)?id:\s*['\"]?" + re.escape(tid) + r"['\"]?\s*(,|$|\})")
    for i, ln in enumerate(lines):
        m = id_re.match(ln)
        if not m:
            continue
        if m.group(2):
            r = _flow_scan(lines, i, key)
            if r and r[0] == "found":
                _, j, ks, ve = r
                l2 = lines[j]
                rest = l2[ve:].lstrip()
                if rest.startswith(","):                 # 뒤 쉼표와 함께 지운다
                    lines[j] = l2[:ks] + rest[1:].lstrip()
                else:                                    # 마지막 칸: 앞 쉼표와 함께 지운다
                    head = l2[:ks].rstrip()
                    lines[j] = (head[:-1].rstrip() if head.endswith(",") else l2[:ks]) + l2[ve:].lstrip(" ")
            return "\n".join(lines)
        indent, kind = len(m.group(1)), _key_indent(ln, m)
        j = i + 1
        while j < len(lines):
            l2 = lines[j]
            if (re.match(r"^\s*-\s", l2) and len(l2) - len(l2.lstrip()) <= indent) or (l2.strip() and len(l2) - len(l2.lstrip()) <= indent):
                break
            if re.match(r"^\s*" + re.escape(key) + r":(\s|$|#)", l2) and len(l2) - len(l2.lstrip()) == kind:
                del lines[j]
                _drop_block(lines, j, kind)
                return "\n".join(lines)
            j += 1
        return "\n".join(lines)
    raise SystemExit(f"작업 ID {tid}를 찾지 못했다")


def _ids(doc):
    """문서 안의 모든 항목 id(순서대로)."""
    out = []
    if isinstance(doc, dict):
        if "id" in doc:
            out.append(str(doc["id"]))
        for v in doc.values():
            out += _ids(v)
    elif isinstance(doc, list):
        for v in doc:
            out += _ids(v)
    return out


def checked(text, before=None):
    """수정 결과를 쓰기 전에 확인한다: YAML로 읽히고, (before를 주면) 작업 ID 목록이 그대로여야 한다.
    줄 단위 수정이 파일을 깨거나 다른 항목(ID)을 건드렸으면 SystemExit — 호출한 쪽은 파일을 쓰지 않는다."""
    try:
        new = kitlib.yaml.safe_load(text)
    except Exception as e:   # noqa: BLE001
        raise SystemExit(f"수정 결과가 YAML로 읽히지 않아 저장하지 않았다: {str(e)[:200]}")
    if before is not None:
        try:
            old = kitlib.yaml.safe_load(before)
        except Exception:   # noqa: BLE001  (원래부터 깨진 파일이면 ID 비교는 못 한다)
            return text
        if _ids(old) != _ids(new):
            raise SystemExit("수정 결과에서 작업 ID 목록이 달라져 저장하지 않았다(줄 단위 수정이 다른 칸을 건드렸다 — tasks.yaml의 그 항목을 직접 본다)")
    return text


def set_field(text, tid, key, value):
    """작업 tid의 key 값을 바꾸거나 넣는다(주석·서식 보존). 결과가 YAML로 읽히고 ID 목록이 그대로일 때만 돌려준다(아니면 SystemExit)."""
    return checked(_set_field(text, tid, key, value), text)


def unset_field(text, tid, key):
    """작업 tid에서 key 칸을 지운다(없으면 그대로). 결과 확인은 set_field와 같다."""
    return checked(_unset_field(text, tid, key), text)


LIST_KEYS = ("deps", "guarantees", "out_of_scope", "counterexamples", "reqs", "write_scope")


def edit_lists(repo, cfg, tid, adds, rms):
    """작업의 목록 칸(deps·guarantees·out_of_scope·counterexamples·reqs·write_scope)에 항목을 더하거나 뺀다 — 쓰기 전에 확인한다.
    현장: tasks.yaml을 손으로 고치다 선행 작업 ID가 guarantees에 들어갔고, 나중의 정정 메일로야 드러났다. 편집문도 문맥에 남는다.
    확인: 칸 이름 · deps는 있는 작업 ID(자기 자신·순환 금지) · 문구 칸에 작업 ID만 덩그러니 넣지 않는다 · 뺄 항목은 하나만 맞아야 한다."""
    import store
    import validate_dag
    _, tasks = kitlib.all_tasks(repo, cfg)
    t = tasks.get(tid)
    if t is None:
        raise SystemExit(f"작업 ID {tid}를 찾지 못했다")
    cur = {k: [str(x) for x in kitlib.as_list(t.get(k))] for k in LIST_KEYS}
    done = []
    for key, val in rms:
        val = " ".join(str(val).split())
        if key not in LIST_KEYS:
            raise SystemExit(f"--rm: 모르는 칸 '{key}' ({' · '.join(LIST_KEYS)})")
        hit = [x for x in cur[key] if x == val] or [x for x in cur[key] if " ".join(x.split()).startswith(val)]
        if len(hit) != 1:
            raise SystemExit(f"{tid}.{key}: '{val[:60]}'에 맞는 항목이 {len(hit)}개다 — 바꾸지 않았다(지금 {len(cur[key])}개: " + " / ".join(x[:40] for x in cur[key][:6]) + ")")
        cur[key].remove(hit[0])
        done.append(f"{key} -1")
    for key, val in adds:
        val = " ".join(str(val).split())
        if key not in LIST_KEYS:
            raise SystemExit(f"--add: 모르는 칸 '{key}' ({' · '.join(LIST_KEYS)})")
        if not val:
            raise SystemExit(f"{tid}.{key}: 빈 항목은 넣지 않는다")
        if key == "deps":
            if val == tid or val not in tasks:
                raise SystemExit(f"{tid}.deps: '{val}'은(는) " + ("자기 자신이다" if val == tid else "없는 작업 ID다") + " — 바꾸지 않았다")
        elif key != "reqs" and val in tasks:
            raise SystemExit(f"{tid}.{key}: '{val}'은(는) 작업 ID다 — 선행 작업이면 --add deps {val} (문구 칸에는 넣지 않는다). 바꾸지 않았다")
        if val in cur[key]:
            continue
        cur[key].append(val)
        done.append(f"{key} +1")
    if not done:
        print(f"{tid}: 바꿀 것이 없다(이미 그대로다)")
        return 0
    changes = {k: (v or None) for k, v in cur.items() if v != [str(x) for x in kitlib.as_list(t.get(k))]}

    def check(new_tasks):
        ids = [str(x.get("id")) for x in new_tasks]
        deps = {str(x.get("id")): [str(d) for d in kitlib.as_list(x.get("deps")) if str(d) in ids] for x in new_tasks}
        cyc = validate_dag.find_cycles(ids, deps)
        return [f"순환 의존: {' → '.join(c)}" for c in cyc[:2]]
    ok, why = store.update_task(repo, cfg, tid, changes, validate=check)
    if not ok:
        raise SystemExit(f"{tid}: 바꾸지 않았다 — {why}")
    kitlib.log_event(repo, "task:edit", tid, change=", ".join(done))
    after = kitlib.all_tasks(repo, cfg)[1].get(tid) or {}
    print(f"{tid}: " + " · ".join(done) + " → " + " · ".join(f"{k} {len(kitlib.as_list(after.get(k)))}개" for k in changes))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("status", nargs="?", choices=kitlib.STATUSES)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--hold", help="보류 사유 설정")
    g.add_argument("--unhold", action="store_true", help="보류(hold) 해제")
    ap.add_argument("--add", nargs=2, action="append", metavar=("KEY", "VALUE"), default=[],
                    help="목록 칸에 항목 하나 더하기: deps <작업 ID> · guarantees|out_of_scope|counterexamples|reqs '<문구>' · write_scope <경로> (여러 번 줄 수 있다)")
    ap.add_argument("--rm", nargs=2, action="append", metavar=("KEY", "VALUE"), default=[],
                    help="목록 칸에서 항목 하나 빼기(문구 전체 또는 앞부분 — 하나만 맞아야 한다)")
    ap.add_argument("--tasks"), ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    if not a.status and a.hold is None and not a.unhold and not a.add and not a.rm:
        ap.error("status, --hold/--unhold, --add/--rm 중 하나는 지정해야 한다")
    repo = kitlib.repo_root(a.repo)
    if a.add or a.rm:
        if a.tasks or a.status or a.hold is not None or a.unhold:
            ap.error("--add/--rm은 따로 부른다(status·hold와 같이, 또는 --tasks와 같이 쓰지 않는다)")
        return edit_lists(repo, kitlib.load_config(repo, a.config), a.id, a.add, a.rm)
    p = kitlib.tasks_path(repo, kitlib.load_config(repo, a.config), a.tasks)
    cfg = kitlib.load_config(repo, a.config)
    if a.tasks:   # 다른 파일을 지정하면 그 파일만 줄 단위로 고친다(저장소 밖)
        with kitlib.locked(repo):
            txt = p.read_text(encoding="utf-8")
            if a.status:
                txt = set_status(txt, a.id, a.status)
            if a.hold:
                txt = set_field(txt, a.id, "hold", json.dumps(a.hold, ensure_ascii=False))
            elif a.unhold or a.hold == "":
                txt = unset_field(txt, a.id, "hold")
            p.write_text(txt, encoding="utf-8")
    else:
        import store
        ch = {}
        if a.status:
            ch["status"] = a.status
        if a.hold:
            ch["hold"] = a.hold
        elif a.unhold or a.hold == "":
            ch["hold"] = None
        store.update_task(repo, cfg, a.id, ch)
    if a.status:
        kitlib.log_event(repo, "status", a.id, status=a.status)
    if a.hold is not None or a.unhold:
        kitlib.log_event(repo, "hold" if a.hold else "unhold", a.id, hold=a.hold or "")
    parts = ([f"status {a.status}"] if a.status else []) + ([f"hold {a.hold!r}"] if a.hold else (["unhold"] if (a.unhold or a.hold == "") else []))
    rel = kitlib.release_merged_terminals(repo, cfg, a.id) if a.status == "merged" and not a.tasks else 0
    print(f"{a.id}: {' · '.join(parts)}" + (f" · 끝난 워커 터미널 {rel}개 해제" if rel else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
