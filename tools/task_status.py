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


def set_field(text, tid, key, value):
    """작업 tid의 key 값을 바꾸거나 넣는다(주석·서식 보존). status 말고 hold 같은 칸에도 쓴다(값은 YAML 그대로 들어간다)."""
    lines = text.split("\n")
    id_re = re.compile(r"^(\s*)-\s*(\{\s*)?id:\s*['\"]?" + re.escape(tid) + r"['\"]?\s*(,|$|\})")
    kv = re.compile(r"(?<![\w-])" + re.escape(key) + r":\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^,}#\s][^,}#]*?)?(?=\s*(,|\}|#|$))")
    for i, ln in enumerate(lines):
        m = id_re.match(ln)
        if not m:
            continue
        if m.group(2):  # 흐름형: 같은 줄(또는 닫는 } 까지)
            j = i
            while j < len(lines):
                if kv.search(lines[j]):
                    lines[j] = kv.sub(lambda _m: f"{key}: {value}", lines[j], count=1)
                    return "\n".join(lines)
                if "}" in lines[j]:
                    k = lines[j].rindex("}")
                    lines[j] = lines[j][:k].rstrip() + f", {key}: {value}" + lines[j][k:]
                    return "\n".join(lines)
                j += 1
            raise SystemExit(f"{tid}: 흐름형 항목의 끝(}})을 찾지 못했다")
        indent = len(m.group(1))
        j = i + 1
        while j < len(lines):
            l2 = lines[j]
            if (re.match(r"^\s*-\s", l2) and len(l2) - len(l2.lstrip()) <= indent) or (l2.strip() and len(l2) - len(l2.lstrip()) <= indent):
                break
            sm = re.match(r"^(\s*)" + re.escape(key) + r":\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^#\n]*?)(\s*#.*)?$", l2)
            if sm:
                t = sm.group(3)
                tail = (" " + t.lstrip() if not t.startswith(" ") else t) if t else ""
                if re.match(r"^[|>][+-]?\d*$", sm.group(2).strip()):   # 블록 스칼라였으면 본문도 걷어 낸다
                    _drop_block(lines, j + 1, len(sm.group(1)))
                lines[j] = f"{sm.group(1)}{key}: {value}{tail}"
                return "\n".join(lines)
            j += 1
        # 그 칸이 없으면 항목 끝에 추가(뒤 빈 줄 앞)
        while j > i + 1 and not lines[j - 1].strip():
            j -= 1
        lines.insert(j, " " * (indent + 2) + f"{key}: {value}")
        return "\n".join(lines)
    raise SystemExit(f"작업 ID {tid}를 찾지 못했다")


def unset_field(text, tid, key):
    """작업 tid에서 key 칸을 지운다(없으면 그대로). hold 해제 등에 쓴다."""
    lines = text.split("\n")
    id_re = re.compile(r"^(\s*)-\s*(\{\s*)?id:\s*['\"]?" + re.escape(tid) + r"['\"]?\s*(,|$|\})")
    rm_after = re.compile(r",\s*" + re.escape(key) + r":\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^,}#]*?)(?=\s*(,|\}|#|$))")
    rm_head = re.compile(r"(?<![\w-])" + re.escape(key) + r":\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^,}#]*?)\s*,\s*")
    for i, ln in enumerate(lines):
        m = id_re.match(ln)
        if not m:
            continue
        if m.group(2):
            j = i
            while j < len(lines):
                if rm_after.search(lines[j]):
                    lines[j] = rm_after.sub("", lines[j], count=1)
                    return "\n".join(lines)
                if rm_head.search(lines[j]):
                    lines[j] = rm_head.sub("", lines[j], count=1)
                    return "\n".join(lines)
                if "}" in lines[j]:
                    return "\n".join(lines)
                j += 1
            return "\n".join(lines)
        indent = len(m.group(1))
        j = i + 1
        while j < len(lines):
            l2 = lines[j]
            if (re.match(r"^\s*-\s", l2) and len(l2) - len(l2.lstrip()) <= indent) or (l2.strip() and len(l2) - len(l2.lstrip()) <= indent):
                break
            if re.match(r"^\s*" + re.escape(key) + r":(\s|$|#)", l2):
                key_indent = len(l2) - len(l2.lstrip())
                del lines[j]
                _drop_block(lines, j, key_indent)
                return "\n".join(lines)
            j += 1
        return "\n".join(lines)
    raise SystemExit(f"작업 ID {tid}를 찾지 못했다")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("status", nargs="?", choices=kitlib.STATUSES)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--hold", help="보류 사유 설정")
    g.add_argument("--unhold", action="store_true", help="보류(hold) 해제")
    ap.add_argument("--tasks"), ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    if not a.status and a.hold is None and not a.unhold:
        ap.error("status 또는 --hold/--unhold 중 하나는 지정해야 한다")
    repo = kitlib.repo_root(a.repo)
    p = kitlib.tasks_path(repo, kitlib.load_config(repo, a.config), a.tasks)
    with kitlib.locked(repo):
        txt = p.read_text(encoding="utf-8")
        if a.status:
            txt = set_status(txt, a.id, a.status)
        if a.hold is not None:
            txt = set_field(txt, a.id, "hold", json.dumps(a.hold, ensure_ascii=False)) if a.hold else unset_field(txt, a.id, "hold")
        elif a.unhold:
            txt = unset_field(txt, a.id, "hold")
        p.write_text(txt, encoding="utf-8")
    if a.status:
        kitlib.log_event(repo, "status", a.id, status=a.status)
    if a.hold is not None or a.unhold:
        kitlib.log_event(repo, "hold" if a.hold else "unhold", a.id, hold=a.hold or "")
    parts = ([f"status {a.status}"] if a.status else []) + ([f"hold {a.hold!r}"] if a.hold else (["unhold"] if (a.unhold or a.hold == "") else []))
    print(f"{a.id}: {' · '.join(parts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
