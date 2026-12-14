#!/usr/bin/env python3
"""매니저 세션의 역할 경계 지킴이 — Claude Code PreToolUse 훅(harness.py가 메인 체크아웃의 .claude/settings.local.json에 건다).

매니저는 한 줄 결과로 보내고 정한다. 소스·시험 로그·보고서 전문을 직접 읽거나 회차마다 기준 파일을 손으로 쓰면 문맥이 그만큼 불고,
호출마다 다시 읽힌다(현장: 가벼운 하네스로 시작 문맥을 25k 줄였는데 증가분 144k는 그대로였다 — 95천 자가 직접 읽기였다).
명세의 규칙만으로는 요약 도구의 상한을 git show·cat으로 돌아갔다. 그래서 그 호출이 나가는 자리에서 알린다.

  표준 입력: 훅 JSON(session_id · transcript_path · tool_name · tool_input)
  --mode warn(기본): 도구는 그대로 돌고, 대신 쓸 명령을 문맥에 한 줄 넣는다   --mode block: 그 호출을 막는다

매니저 세션에만 건다(세션 기록의 첫 글이 매니저 명세). 워커·검토·마스터·사람이 연 세션은 아무것도 하지 않고 바로 끝난다.
이 파일은 호출마다 뜨므로 표준 라이브러리만 쓴다(yaml·kitlib을 읽지 않는다).
"""
import json
import os
import re
import sys
import tempfile

MANAGER_RX = re.compile(r"작업관리 세션\(매니저\) 운영 명세|인수 기동 \(매니저 교체\)")
SRC_EXT = r"\.(?:py|pyi|ts|tsx|js|jsx|mjs|go|rs|java|kt|c|cc|cpp|h|hpp|cs|rb|swift|scala|sql|proto)\b"
# 직접 읽기: (정규식, 무엇)
RAW = [
    (re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?show\s+(?!--stat|--name-only)[^|;&]*\S+:\S+"), "a file via git show"),
    (re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?(?:grep|ls-tree)\b"), "the tree via git grep/ls-tree"),
    (re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?diff\b(?![^|;&]*(?:--stat|--name-only|--quiet))"), "a full diff"),
    (re.compile(r"\b(?:cat|head|tail|less|more|sed|awk|grep|rg)\b[^|;&]*(?:docs/06_evidence/|/gate/logs/|\.log\b)"), "a report or test log"),
    (re.compile(r"\b(?:cat|head|tail|less|more|sed|awk)\b[^|;&]*orchestration/specs/"), "a rendered spec"),
    (re.compile(r"\b(?:cat|head|tail|less|more|sed|awk|grep|rg)\b[^|;&]*" + SRC_EXT), "source code"),
]
RAW_OK = re.compile(r"orchestration/tools/|orchestration/state/|orchestration/sessions/")
WRITE_SPEC = re.compile(r"(?:>>?|\btee(?:\s+-a)?)\s*[\"']?[^\s\"'|;&]*orchestration/specs/")
READ_PATH = re.compile(r"docs/06_evidence/|/gate/logs/|\.log$|orchestration/specs/|" + SRC_EXT + r"$")
HINT = ("kit guard: the manager routes and decides from one-line results; it does not read {what}. "
        "Use digest.py <ID> (card) / digest.py '<ID>#H1' (one finding) / look.py <ID>, or have a short worker answer it: "
        "python3 orchestration/tools/advance.py --investigate <ID> '<question>'.")
HINT_WRITE = ("kit guard: the manager does not hand-write per-round spec/criteria files. Findings flow to the retry automatically; "
              "a narrowing decision is advance.py --decide <ID> --note '<one line>'; anything else: advance.py --investigate <ID> '<question>'.")


def cache_dir():
    d = os.path.join(os.environ.get("TMPDIR") or tempfile.gettempdir(), f"kit-guard-{os.getuid() if hasattr(os, 'getuid') else 0}")
    os.makedirs(d, exist_ok=True)
    return d


def is_manager(sid, transcript):
    """세션 기록의 첫 사용자 글이 매니저 명세인가(세션마다 한 번 보고 적어 둔다). 못 읽으면 False."""
    if os.environ.get("KIT_GUARD_ROLE"):
        return os.environ["KIT_GUARD_ROLE"] == "manager"
    mark = os.path.join(cache_dir(), re.sub(r"[^A-Za-z0-9_-]", "", str(sid))[:64] or "x")
    try:
        with open(mark, encoding="utf-8") as fh:
            return fh.read(1) == "1"
    except OSError:
        pass
    found = None
    try:
        with open(transcript, encoding="utf-8", errors="ignore") as fh:
            for n, line in enumerate(fh):
                if n > 200:
                    break
                if '"type":"user"' not in line and '"type": "user"' not in line:
                    continue
                try:
                    m = (json.loads(line).get("message") or {})
                except ValueError:
                    continue
                c = m.get("content")
                text = c if isinstance(c, str) else " ".join(str(x.get("text", "")) for x in c or [] if isinstance(x, dict))
                if len(text) < 200:          # 짧은 첫 글(알림 등)은 건너뛴다. 명세는 길다
                    continue
                found = bool(MANAGER_RX.search(text[:6000]))
                break
    except OSError:
        return False
    if found is None:
        return False
    try:
        with open(mark, "w", encoding="utf-8") as fh:
            fh.write("1" if found else "0")
    except OSError:
        pass
    return found


BOOK_PATH = re.compile(r"orchestration/tasks\.yaml$|요구사항추적표|의사결정기록")
# 결정이 몰린 30분에 매니저가 tasks.yaml을 26번, 손으로 쓴 *.extra.md를 27번 만졌다(증가분의 70%) — 열어 보는 것도 알린다
TASKS_PATH = re.compile(r"orchestration/tasks\.yaml$|orchestration/specs/[^/\s]+\.extra\.md$")
TASKS_SHELL = re.compile(r"\b(?:cat|head|tail|less|more|sed|awk|grep|rg|vi|vim|nano)\b[^|;&]*(?:orchestration/tasks\.yaml|orchestration/specs/[^\s\"'|;&]*\.extra\.md)"
                         r"|(?:>>?|\btee(?:\s+-a)?)\s*[\"']?[^\s\"'|;&]*(?:orchestration/tasks\.yaml|\.extra\.md)")
ROUND_SPEC = re.compile(r"orchestration/specs/[^/\s\"']*\.(?:retry|review)-[^/\s\"']*\.md")   # 회차별 기준 파일: 종전 알림(HINT_WRITE)이 맞다
HINT_TASKS = ("kit guard: the manager does not open tasks.yaml or hand-write *.extra.md (26 + 27 touches in one 30-minute swap). "
              "One task: task_status.py <ID> --show. A decision that becomes a task: task_status.py --new <ID> --from <parent> --title '..' --guarantee '..' "
              "[--scope <path>] [--dep-of <ID>]. Edits: --set-guarantee <n> '<text>' · --add|--rm <field> '<item>' · --note '<handoff line>' (rendered into the spec).")
HINT_BOOK = ("kit guard: the manager does not hand-edit tasks.yaml, the requirement tracker or the decision log (the edit text stays in context and "
             "unchecked edits break fields). Use task_status.py <ID> --add|--rm deps|guarantees|out_of_scope '<item>' · rec.py decide '<one line>' --task <ID> · "
             "rec.py rtm <REQ> --mark pass|partial|fail [--limit '<one line>'].")


def judge(tool, inp):
    """→ 알릴 글 | None."""
    fp = str(inp.get("file_path") or "")
    if tool in ("Read", "Write", "Edit") and TASKS_PATH.search(fp) and not ROUND_SPEC.search(fp):
        return HINT_TASKS
    if tool in ("Write", "Edit") and BOOK_PATH.search(fp):
        return HINT_BOOK
    if tool == "Bash":
        cmd = str(inp.get("command") or "")
        if any(TASKS_SHELL.search(part) and not RAW_OK.search(part) and not ROUND_SPEC.search(part) for part in re.split(r"&&|\|\||;|\n", cmd)):
            return HINT_TASKS
        if WRITE_SPEC.search(cmd):
            return HINT_WRITE
        for part in re.split(r"&&|\|\||;|\n", cmd):
            if RAW_OK.search(part):
                continue
            for rx, what in RAW:
                if rx.search(part):
                    return HINT.format(what=what)
    elif tool == "Read":
        p = str(inp.get("file_path") or "")
        if READ_PATH.search(p) and not RAW_OK.search(p):
            return HINT.format(what="that file directly")
    elif tool in ("Write", "Edit"):
        if "orchestration/specs/" in str(inp.get("file_path") or ""):
            return HINT_WRITE
    return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    mode = argv[argv.index("--mode") + 1] if "--mode" in argv and len(argv) > argv.index("--mode") + 1 else "warn"
    try:
        d = json.load(sys.stdin)
    except ValueError:
        return 0
    tool = str(d.get("tool_name") or "")
    if tool not in ("Bash", "Read", "Write", "Edit"):
        return 0
    msg = judge(tool, d.get("tool_input") or {})
    if not msg or not is_manager(d.get("session_id"), d.get("transcript_path") or ""):
        return 0
    # 같은 세션에서 여러 번이면 짧게(알림도 문맥이다)
    cnt = os.path.join(cache_dir(), (re.sub(r"[^A-Za-z0-9_-]", "", str(d.get("session_id")))[:64] or "x") + ".n")
    try:
        n = int(open(cnt, encoding="utf-8").read().strip() or 0) + 1
    except (OSError, ValueError):
        n = 1
    try:
        with open(cnt, "w", encoding="utf-8") as fh:
            fh.write(str(n))
    except OSError:
        pass
    if n > 3 and mode != "block":
        msg = (f"kit guard: tasks.yaml/extra.md touch #{n} this session — task_status.py <ID> --show / --new / --set-guarantee / --note instead." if msg is HINT_TASKS
               else f"kit guard: raw read #{n} this session — digest.py / look.py / advance.py --investigate instead.")
    out = {"hookEventName": "PreToolUse"}
    if mode == "block":
        out.update(permissionDecision="deny", permissionDecisionReason=msg)
    else:
        out["additionalContext"] = msg
    print(json.dumps({"hookSpecificOutput": out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
