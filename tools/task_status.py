#!/usr/bin/env python3
"""tasks.yaml에서 작업 하나의 status·hold 등을 바꾼다. 주석·서식을 그대로 둔다(줄 단위 수정).

사용:
  python3 orchestration/tools/task_status.py <작업ID> <todo|ready|running|review|merged> [--tasks PATH]
  python3 orchestration/tools/task_status.py <작업ID> [status] --hold <사유> | --unhold
  python3 orchestration/tools/task_status.py <작업ID> --add|--rm <칸> '<항목>'          # deps·guarantees·out_of_scope·counterexamples·reqs·write_scope·notes·limits
  python3 orchestration/tools/task_status.py <작업ID> --show                             # 그 작업 항목만 본다(tasks.yaml을 열지 않는다)
결정 → 작업 변경(교훈 L-70: 결정이 몰리면 매니저가 tasks.yaml과 *.extra.md를 손으로 고치느라 문맥이 두 배로 분다):
  python3 orchestration/tools/task_status.py --new <새ID> --from <부모ID> --title '<제목>' --guarantee '<보장>' [--guarantee …]
        [--scope <경로> …] [--out '<범위 밖>' …] [--counterexample '<반례>' …] [--acceptance '<완료 조건>'] [--dep <ID> …] [--dep-of <ID> …] [--note '<인계 한 줄>' …]
        # 후속 작업 하나: 부모의 계층·모듈·브랜치 규칙·요구를 물려받고, tasks.yaml 항목과 카드를 쓴다. --dep-of는 그 작업(통합·체계)의 deps에 새 ID를 더한다
  python3 orchestration/tools/task_status.py <작업ID> --set-guarantee <n> '<새 문구>'    # 보장 n번(G<n>) 문구 바꾸기
  python3 orchestration/tools/task_status.py <작업ID> --note '<인계 한 줄>'              # 명세의 '인계 사항'에 들어간다(*.extra.md를 손으로 쓰지 않는다)
블록형(- id: X ... status: todo)과 흐름형({id: X, ..., status: todo}) 둘 다 지원한다.
"""
import argparse
import json
import re
import sys
import time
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


def _drop_value(lines, j, kind):
    """키 줄 다음(lines[j]부터)의 여러 줄 값(중첩 목록·사전)을 지운다: 키보다 깊게 들여쓴 줄과, 키와 같은 깊이의 `- ` 항목(블록 목록). 사이의 빈 줄도 같이.
    `deps:` 아래에 `- G-0`을 줄로 늘어놓은 칸을 한 줄 값으로 바꿀 때 쓴다 — 남겨 두면 결과가 달리 읽혀 파일을 통째 다시 쓰게 되고 주석이 모두 사라진다."""
    while j < len(lines):
        k = j
        while k < len(lines) and not lines[k].strip():
            k += 1
        if k >= len(lines):
            break
        body = lines[k].lstrip()
        ind = len(lines[k]) - len(body)
        if ind > kind or (ind == kind and (body.startswith("- ") or body.rstrip() == "-")):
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
                elif not sm.group(2).strip():                # 값이 아래 줄들에 있다(블록 목록·중첩 사전): 그 줄들을 걷어 낸다
                    _drop_value(lines, j + 1, kind)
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
                _drop_value(lines, j, kind)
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


LIST_KEYS = ("deps", "guarantees", "out_of_scope", "counterexamples", "reqs", "write_scope", "notes", "limits")


def edit_lists(repo, cfg, tid, adds, rms):
    """작업의 목록 칸(deps·guarantees·out_of_scope·counterexamples·reqs·write_scope·notes·limits)에 항목을 더하거나 뺀다 — 쓰기 전에 확인한다.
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


PLAIN_RX = re.compile(r"[A-Za-z][A-Za-z0-9_./-]*$")
PLAIN_NO = ("true", "false", "null", "yes", "no", "on", "off", "y", "n")
NEW_ID_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
INHERIT = ("layer", "module", "wave", "reqs", "base", "perf", "env", "spec_template", "tags", "objective", "phase", "review")


def _yval(v):
    """YAML 한 줄 값: 단순한 낱말은 그대로, 나머지는 JSON 꼴(큰따옴표 문자열·[a, b] 목록 — YAML로 그대로 읽힌다)."""
    if isinstance(v, str) and PLAIN_RX.match(v) and v.lower() not in PLAIN_NO:
        return v
    return json.dumps(v, ensure_ascii=False)


def task_block(task, indent, kind):
    """작업 dict → 블록형 항목의 줄들(`- id: …` 한 줄 + 칸마다 한 줄)."""
    out = []
    for k, v in task.items():
        out.append((" " * indent + "-" + " " * max(1, kind - indent - 1) if not out else " " * kind) + f"{k}: {_yval(v)}")
    return out


def insert_task(text, task, after=""):
    """tasks.yaml 글에 작업 항목 하나를 끼운다: after 항목 바로 뒤(없으면 마지막 항목 뒤). 주석·서식은 그대로다.
    항목이 하나도 없으면 SystemExit(부르는 쪽이 통째 다시 쓴다)."""
    lines = text.split("\n")
    any_re = re.compile(r"^(\s*)-\s*(\{\s*)?id:\s*\S")
    at = None
    if after:
        id_re = re.compile(r"^(\s*)-\s*(\{\s*)?id:\s*['\"]?" + re.escape(after) + r"['\"]?\s*(,|$|\})")
        at = next((i for i, ln in enumerate(lines) if id_re.match(ln)), None)
    if at is None:
        hits = [i for i, ln in enumerate(lines) if any_re.match(ln)]
        if not hits:
            raise SystemExit("tasks.yaml에 작업 항목이 없어 끼울 자리를 찾지 못했다")
        ind0 = len(any_re.match(lines[hits[0]]).group(1))
        at = [i for i in hits if len(any_re.match(lines[i]).group(1)) == ind0][-1]
    m = any_re.match(lines[at])
    indent = len(m.group(1))
    if m.group(2):   # 흐름형 항목: 닫는 } 줄 다음
        r = _flow_scan(lines, at, "\0")
        if not r:
            raise SystemExit("흐름형 항목의 끝(})을 찾지 못했다")
        j, kind = r[1] + 1, indent + 2
    else:
        kind = _key_indent(lines[at], m)
        j = at + 1
        while j < len(lines):
            l2 = lines[j]
            if l2.strip() and len(l2) - len(l2.lstrip()) <= indent:
                break
            j += 1
        while j > at + 1 and not lines[j - 1].strip():
            j -= 1
    gap = (j < len(lines) and not lines[j].strip() and j < len(lines) - 1) or (at > 0 and not lines[at - 1].strip())
    lines[j:j] = ([""] if gap else []) + task_block(task, indent, kind)
    return "\n".join(lines)


def _one(s):
    return " ".join(str(s or "").split())


def new_task(repo, cfg, a):
    """결정 하나를 후속 작업 하나로: 부모의 계층·모듈·기준 브랜치·요구를 물려받은 항목을 tasks.yaml에 쓰고 카드를 만든다. 쓰기 전에 모두 확인한다.
    작은 후속 작업은 *.extra.md 없이 이 항목의 보장·인계 사항(notes)만으로 명세가 나온다."""
    import report
    import store
    import validate_dag
    tid, parent = str(a.new), str(a.parent or "")
    _, tasks = kitlib.all_tasks(repo, cfg)
    if not NEW_ID_RX.match(tid):
        raise SystemExit(f"--new: 작업 ID 꼴이 아니다('{tid[:40]}')")
    if tid in tasks:
        raise SystemExit(f"{tid}: 이미 있는 작업 ID다(보관 포함) — 바꾸려면 --add/--rm/--set-guarantee")
    if not parent or parent not in tasks:
        raise SystemExit(f"--from <부모 작업 ID>가 필요하다" + (f"('{parent}'은(는) 없는 작업이다)" if parent else "") + " — 계층·모듈·브랜치 규칙을 물려받는다")
    title = _one(a.title)
    if not title:
        raise SystemExit("--title '<한 줄 제목>'이 필요하다")
    pt = tasks[parent]
    if kitlib.is_gate(pt, cfg):
        raise SystemExit(f"{parent}는 게이트 작업이다 — 후속 작업의 부모로 쓰지 않는다")
    g = [_one(x) for x in a.guarantee or [] if _one(x)]
    if not g:
        raise SystemExit("--guarantee '<보장 한 줄>'이 하나는 있어야 한다(닫힌 목록. 검토는 이 항목 안에서만 차단한다)")
    deps = list(dict.fromkeys([parent] + [str(x) for x in a.dep or []]))
    for d in deps:
        if d not in tasks:
            raise SystemExit(f"--dep: '{d}'은(는) 없는 작업 ID다 — 아무것도 바꾸지 않았다")
    dep_of = list(dict.fromkeys(str(x) for x in a.dep_of or []))
    for d in dep_of:
        if d not in tasks or str(tasks[d].get("status", "")).lower() == "merged":
            raise SystemExit(f"--dep-of: '{d}'은(는) " + ("없는 작업 ID다" if d not in tasks else "이미 merged다") + " — 아무것도 바꾸지 않았다")
    for txt in g + [_one(x) for x in a.out or []]:
        if txt in tasks:
            raise SystemExit(f"'{txt}'은(는) 작업 ID다 — 문구 칸에 넣지 않는다(선행이면 --dep). 아무것도 바꾸지 않았다")
    pb = str(pt.get("branch") or "")
    branch = pb.replace(parent, tid) if parent in pb else pb
    if branch == pb and kitlib.is_gate_target(pt, cfg):
        branch = pb.rsplit("/", 1)[0] + "/" + tid if "/" in pb else tid
    oos = [_one(x) for x in a.out or [] if _one(x)] or [str(x) for x in kitlib.as_list(pt.get("out_of_scope"))] \
        or [f"{parent}의 동작 가운데 위 보장 항목에 없는 것(바꾸지 않는다)"]
    t = {"id": tid, "title": title}
    for k in INHERIT[:3]:
        if pt.get(k) not in (None, ""):
            t[k] = pt[k]
    t["reqs"] = [str(x) for x in (a.req or kitlib.as_list(pt.get("reqs")))]
    t["branch"] = branch
    if pt.get("base") not in (None, ""):
        t["base"] = pt["base"]
    t["deps"] = deps
    t["write_scope"] = [_one(x) for x in (a.scope or kitlib.as_list(pt.get("write_scope"))) if _one(x)]
    t["acceptance"] = _one(a.acceptance) or f"{title} — 보장 항목(G1 ~ G{len(g)})마다 시험으로 입증한다"
    t["guarantees"] = g
    t["out_of_scope"] = oos
    ce = [_one(x) for x in getattr(a, "counterexample", None) or [] if _one(x)]
    if ce:
        t["counterexamples"] = ce
    notes = [_one(x) for x in a.note or [] if _one(x)]
    if notes:
        t["notes"] = notes
    for k in INHERIT[5:]:
        if pt.get(k) not in (None, "", [], {}):
            t[k] = pt[k]
    t["status"] = "todo"
    # 순환: 새 작업과 --dep-of를 반영한 뒤의 그래프로 본다
    ids = list(tasks) + [tid]
    graph = {i: [str(d) for d in kitlib.as_list(x.get("deps")) if str(d) in ids] for i, x in tasks.items()}
    graph[tid] = deps
    for d in dep_of:
        graph[d] = list(dict.fromkeys(graph.get(d, []) + [tid]))
    cyc = validate_dag.find_cycles(ids, graph)
    if cyc:
        raise SystemExit(f"순환 의존이 생긴다: {' → '.join(cyc[0])} — 아무것도 바꾸지 않았다")
    if a.dry_run:
        print(f"(dry-run) {tid}: 새 작업(부모 {parent}) · {branch} ← {t.get('base') or '?'} · deps {', '.join(deps)} · 보장 {len(g)} · 쓰기 범위 {len(t['write_scope'])}"
              + (f" · {', '.join(dep_of)}.deps +1" if dep_of else ""))
        print("\n".join(task_block(t, 2, 4)))
        return 0
    live_ids = [str(x.get("id")) for x in kitlib.all_tasks(repo, cfg)[0].get("tasks") or [] if isinstance(x, dict)]
    inplace = store.add_task(repo, cfg, t, after=parent if parent in live_ids else "")
    for d in dep_of:
        cur = [str(x) for x in kitlib.as_list((kitlib.all_tasks(repo, cfg)[1].get(d) or {}).get("deps"))]
        store.update_task(repo, cfg, d, {"deps": list(dict.fromkeys(cur + [tid]))})
    kitlib.log_event(repo, "task:new", tid, parent=parent, dep_of=",".join(dep_of))
    try:   # 카드: 매니저는 이 작업을 카드로 본다(digest.py <ID>)
        report.write_card(repo, tid, {"id": tid, "status": "todo", "next": f"created from {parent}",
                                      "decisions": ([f"{time.strftime('%Y-%m-%d')} {_one(a.decision)[:240]}"] if _one(getattr(a, 'decision', '')) else []),
                                      "log": [f"{time.strftime('%m-%d %H:%M')} created from {parent}"]})
        pc = report.read_card(repo, parent)
        if pc:
            pc["log"] = (pc.get("log") or [])[-5:] + [f"{time.strftime('%m-%d %H:%M')} follow-up {tid}"]
            report.write_card(repo, parent, pc)
    except Exception:   # noqa: BLE001 — 카드는 덧붙이는 기록이다
        pass
    print(f"{tid}: 새 작업(부모 {parent}) · {branch} ← {t.get('base') or '?'} · deps {', '.join(deps)} · 보장 {len(g)} · 쓰기 범위 {len(t['write_scope'])}"
          + (f" · {', '.join(dep_of)}.deps +1" if dep_of else "") + ("" if inplace else " · tasks.yaml을 통째 다시 썼다(주석·서식이 바뀌었다)"))
    try:
        res = validate_dag.validate(kitlib.tasks_path(repo, cfg).read_text(encoding="utf-8"), cfg, kitlib.load_archive(repo, cfg))
        for w in [x for x in res["errors"] + res["warnings"] if str(x).startswith(f"{tid}:")][:4]:
            print(f"[참고] {w}")
    except Exception:   # noqa: BLE001
        pass
    print(f"[참고] 선행이 merged면 다음 --tick이 낸다. 고칠 것: --set-guarantee <n> '<문구>' · --add/--rm <칸> · --note '<인계>' (tasks.yaml·*.extra.md를 열지 않는다)")
    return 0


def set_guarantee(repo, cfg, tid, n, text):
    """보장 n번(G<n>)의 문구를 바꾼다."""
    import store
    t = kitlib.all_tasks(repo, cfg)[1].get(tid)
    if t is None:
        raise SystemExit(f"작업 ID {tid}를 찾지 못했다")
    g = [str(x) for x in kitlib.as_list(t.get("guarantees"))]
    text = _one(text)
    try:
        k = int(str(n).lstrip("Gg"))
    except ValueError:
        raise SystemExit(f"--set-guarantee <n> '<문구>': n은 보장 번호다(1 ~ {len(g)})")
    if not 1 <= k <= len(g):
        raise SystemExit(f"{tid}: 보장 {k}번이 없다(지금 {len(g)}개) — 더하려면 --add guarantees '<문구>'")
    if not text:
        raise SystemExit("새 문구가 비었다 — 빼려면 --rm guarantees '<문구 앞부분>'")
    if g[k - 1] == text:
        print(f"{tid}: G{k} 그대로다")
        return 0
    g[k - 1] = text
    store.update_task(repo, cfg, tid, {"guarantees": g})
    kitlib.log_event(repo, "task:edit", tid, change=f"G{k}")
    print(f"{tid}: G{k} 바꿈(보장 {len(g)}개) — 다음 투입 명세부터 이 문구다")
    return 0


def show(repo, cfg, tid, full=False):
    """작업 항목 하나를 짧게 보인다(매니저가 tasks.yaml을 열지 않게)."""
    t = kitlib.all_tasks(repo, cfg)[1].get(tid)
    if t is None:
        raise SystemExit(f"작업 ID {tid}를 찾지 못했다")
    cut = (lambda x: str(x)) if full else (lambda x: str(x) if len(str(x)) <= 220 else str(x)[:217] + "…")
    print(f"{tid} {cut(t.get('title') or '')} · status {t.get('status') or '?'}" + (f" · HOLD: {cut(t['hold'])}" if t.get("hold") else ""))
    print(f"  {t.get('layer') or '?'} · {t.get('module') or '?'} · {t.get('branch') or '?'} ← {t.get('base') or '?'}"
          + (f" · reqs {', '.join(map(str, kitlib.as_list(t.get('reqs'))))}" if t.get("reqs") else "")
          + (f" · max_rounds {t['max_rounds']}" if t.get("max_rounds") not in (None, "") else ""))
    for key, label in (("deps", "deps"), ("write_scope", "write_scope")):
        if t.get(key):
            print(f"  {label}: " + ", ".join(map(str, kitlib.as_list(t.get(key)))))
    if t.get("acceptance"):
        print(f"  acceptance: {cut(_one(t['acceptance']))}")
    for n, x in enumerate(kitlib.as_list(t.get("guarantees")), 1):
        print(f"  G{n}: {cut(x)}")
    for key, label in (("out_of_scope", "out"), ("counterexamples", "counterexample"), ("limits", "limit"), ("notes", "note")):
        for x in kitlib.as_list(t.get(key)):
            print(f"  {label}: {cut(x)}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("id", nargs="?")
    ap.add_argument("status", nargs="?", choices=kitlib.STATUSES)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--hold", help="보류 사유 설정")
    g.add_argument("--unhold", action="store_true", help="보류(hold) 해제")
    ap.add_argument("--add", nargs=2, action="append", metavar=("KEY", "VALUE"), default=[],
                    help="목록 칸에 항목 하나 더하기: deps <작업 ID> · guarantees|out_of_scope|counterexamples|reqs|notes|limits '<문구>' · write_scope <경로> (여러 번 줄 수 있다)")
    ap.add_argument("--rm", nargs=2, action="append", metavar=("KEY", "VALUE"), default=[],
                    help="목록 칸에서 항목 하나 빼기(문구 전체 또는 앞부분 — 하나만 맞아야 한다)")
    ap.add_argument("--new", nargs="?", const=True, metavar="ID", help="새 후속 작업을 만든다(--from <부모> --title … --guarantee … 필요)")
    ap.add_argument("--from", dest="parent", metavar="ID", help="--new: 부모 작업(계층·모듈·기준 브랜치·요구·쓰기 범위를 물려받는다)")
    ap.add_argument("--title", help="--new: 한 줄 제목")
    ap.add_argument("--guarantee", action="append", metavar="TEXT", help="--new: 보장 한 줄(여러 번)")
    ap.add_argument("--scope", action="append", metavar="PATH", help="--new: 쓰기 범위(여러 번. 없으면 부모의 것)")
    ap.add_argument("--out", action="append", metavar="TEXT", help="--new: 범위 밖 한 줄(여러 번. 없으면 부모의 것)")
    ap.add_argument("--counterexample", action="append", metavar="TEXT", help="--new: 반례·경계 시험 한 줄(여러 번. 판정·차단 작업에서 정상 입력이 오탐되지 않는 조건)")
    ap.add_argument("--acceptance", help="--new: 완료 조건(없으면 제목 + 보장 항목 입증)")
    ap.add_argument("--dep", action="append", metavar="ID", help="--new: 부모 말고 더 있는 선행 작업")
    ap.add_argument("--dep-of", dest="dep_of", action="append", metavar="ID", help="--new: 이 작업(모듈 통합·체계 통합 등)의 deps에 새 작업을 더한다")
    ap.add_argument("--req", action="append", metavar="ID", help="--new: 요구사항 ID(없으면 부모의 것)")
    ap.add_argument("--decision", help="--new: 이 작업을 낳은 결정(예: 'D-107 입력 검증을 따로 낸다') — 카드에 남긴다")
    ap.add_argument("--set-guarantee", dest="set_guarantee", nargs=2, metavar=("N", "TEXT"), help="보장 n번(G<n>) 문구 바꾸기")
    ap.add_argument("--note", action="append", metavar="TEXT", help="인계 한 줄(명세의 '인계 사항'에 들어간다. --new와 함께 또는 있는 작업에)")
    ap.add_argument("--show", action="store_true", help="그 작업 항목만 짧게 본다")
    ap.add_argument("--full", action="store_true", help="--show: 줄을 자르지 않는다")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true", help="--new: 쓰지 않고 만들 항목만 보인다")
    ap.add_argument("--tasks"), ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    if a.new:
        if a.new is True:
            a.new = a.id
        elif a.id and not a.status and a.id in kitlib.STATUSES:
            ap.error("--new는 status와 같이 쓰지 않는다(새 작업은 todo다)")
        if not a.new or a.new is True:
            ap.error("--new <새 작업 ID>")
        if a.tasks or a.status or a.hold is not None or a.unhold or a.add or a.rm or a.set_guarantee or a.show:
            ap.error("--new는 따로 부른다(status·hold·--add/--rm과 같이 쓰지 않는다)")
        repo = kitlib.repo_root(a.repo)
        return new_task(repo, kitlib.load_config(repo, a.config), a)
    if not a.id:
        ap.error("작업 ID가 필요하다")
    if not a.status and a.hold is None and not a.unhold and not a.add and not a.rm and not a.set_guarantee and not a.note and not a.show:
        ap.error("status, --hold/--unhold, --add/--rm, --set-guarantee, --note, --show, --new 중 하나는 지정해야 한다")
    repo = kitlib.repo_root(a.repo)
    if a.show or a.set_guarantee or a.note:
        if a.tasks or a.status or a.hold is not None or a.unhold or a.add or a.rm or sum(map(bool, (a.show, a.set_guarantee, a.note))) > 1:
            ap.error("--show · --set-guarantee · --note는 하나씩 따로 부른다")
        cfg = kitlib.load_config(repo, a.config)
        if a.show:
            return show(repo, cfg, a.id, a.full)
        if a.set_guarantee:
            return set_guarantee(repo, cfg, a.id, a.set_guarantee[0], a.set_guarantee[1])
        return edit_lists(repo, cfg, a.id, [("notes", x) for x in a.note], [])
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
