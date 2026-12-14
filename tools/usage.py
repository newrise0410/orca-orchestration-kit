#!/usr/bin/env python3
"""세션 기록에서 작업별 API 호출 수·호출당 문맥·합계·시험 관련 비중을 뽑는다.

  python3 orchestration/tools/usage.py                 # 지난 6시간, 이 저장소의 워커·매니저 세션
  python3 orchestration/tools/usage.py --since 24h     # 기간(분 m · 시간 h · 일 d)
  python3 orchestration/tools/usage.py --task F-07 --json
  python3 orchestration/tools/usage.py --growth        # 매니저 세션의 문맥을 키운 것(명령별 도구 결과 크기). --task <ID>면 그 작업의 세션
  python3 orchestration/tools/usage.py --growth --role master    # 마스터 세션(저장소 루트에서 도는, 명세로 시작하지 않은 세션)
  python3 orchestration/tools/usage.py --growth --session 3f2a   # 세션 ID 앞머리로 하나를 고른다
  python3 orchestration/tools/usage.py --roles         # 저장소 루트 세션들의 역할(매니저·마스터·판단)과 지금 문맥

매니저와 마스터는 같은 폴더(저장소 루트)에서 돈다. 매니저 세션은 받은 명세로 가린다: 첫 글에 kit.yaml orca.manager_dispatch가
들어 있는 세션이 지금 매니저다(Orca가 워커에게 주는 머리말에 dispatch ID가 있다). 없으면 매니저 명세 제목으로 시작한 가장 최근 세션.

비용은 '호출 수 × 그때의 문맥 크기'다(시험 실행 자체는 토큰을 쓰지 않는다). 문맥 = 캐시 읽기 + 캐시 쓰기 + 입력.
'시험 관련'은 그 호출의 셸 명령이 pytest·test.sh·smoke·build.sh·vitest·slot.sh·run_logged·kill -0·wait "$pid"·.log를
담은 것이다(로그를 읽는 명령도 들어가 위쪽으로 치우친 어림).

읽는 곳
- Claude Code: <설정 폴더>/projects/<워크트리 경로의 영숫자 아닌 글자를 '-'로>/*.jsonl
  설정 폴더 = ~/.claude, $CLAUDE_CONFIG_DIR, Orca 계정 폴더(~/.config/orca/claude-profiles/*/home)
- Codex: ~/.codex/sessions, $CODEX_HOME/sessions, Orca codex 계정 폴더(~/.config/orca/codex-accounts/*/home/sessions)의 rollout-*.jsonl
  (첫 줄 session_meta의 cwd로 워크트리를 맞춘다)
- KIT_TRANSCRIPT_DIRS(콜론 구분)를 주면 Claude 설정 폴더 목록을 그것으로 바꾼다(시험용).
"""
import argparse
import calendar
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

TEST_RX = re.compile(r'pytest|test\.sh|smoke|build\.sh|vitest|slot\.sh|run_logged|kill -0|wait "?\$|\.log\b')
SHELL_TOOLS = {"Bash", "shell", "exec_command", "local_shell", "container.exec"}


def claude_homes():
    env = os.environ.get("KIT_TRANSCRIPT_DIRS")
    if env is not None:
        return [Path(x) for x in env.split(":") if x]
    homes = [Path.home() / ".claude"]
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        homes.append(Path(os.environ["CLAUDE_CONFIG_DIR"]))
    homes += [Path(p) for p in glob.glob(str(Path.home() / ".config/orca/claude-profiles/*/home"))]
    out = []
    for h in homes:
        if h.is_dir() and h.resolve() not in [o.resolve() for o in out]:
            out.append(h)
    return out


def codex_roots():
    """codex 세션 기록 폴더들. Orca 안의 세션은 CODEX_HOME이 계정 폴더(codex-accounts/<id>/home)를 가리키지만
    Orca가 띄운 codex 워커의 기록은 ~/.codex/sessions에 남을 수 있다 → 있는 곳을 모두 본다(같은 파일은 한 번)."""
    env = os.environ.get("KIT_CODEX_SESSIONS")
    if env:
        return [Path(x) for x in env.split(":") if x]
    cand = [Path.home() / ".codex" / "sessions"]
    if os.environ.get("CODEX_HOME"):
        cand.append(Path(os.environ["CODEX_HOME"]) / "sessions")
    cand += [Path(p) for p in sorted(glob.glob(str(Path.home() / ".config/orca/codex-accounts/*/home/sessions")))]
    out, seen = [], set()
    for c in cand:
        r = os.path.realpath(c)
        if r not in seen and c.is_dir():
            seen.add(r)
            out.append(c)
    return out


def codex_files():
    return [f for r in codex_roots() for f in glob.glob(str(r / "*/*/*/rollout-*.jsonl"))]


def slug(path):
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def session_files(worktree, since=0):
    """[(종류, 파일)] — 이 워크트리에서 돈 세션 기록(since 뒤에 고친 것)."""
    out = []
    try:
        wt = str(Path(worktree).resolve())
    except OSError:
        wt = str(worktree)
    for h in claude_homes():
        for f in glob.glob(str(h / "projects" / slug(wt) / "*.jsonl")):
            if os.path.getmtime(f) >= since and os.path.realpath(f) not in {os.path.realpath(x) for _, x in out}:
                out.append(("claude", f))
    if True:
        for f in codex_files():
            try:
                if os.path.getmtime(f) < since:
                    continue
                with open(f, encoding="utf-8", errors="ignore") as fh:
                    meta = json.loads(fh.readline() or "{}")
            except (OSError, ValueError):
                continue
            if (meta.get("payload") or {}).get("cwd") == wt:
                out.append(("codex", f))
    return out


def _local_ts(s):
    """'2026-11-26T01:02:03'(events.jsonl의 로컬 시각) → epoch. 모르면 0."""
    try:
        return time.mktime(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return 0


def _ts(s):
    """'2026-11-26T01:02:03.456Z' → epoch(UTC). 모르면 0."""
    try:
        return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return 0


def summarize(kind, path, since=0):
    """세션 기록 하나 → {calls, total, last, test, model, first, end}. 문맥 단위는 토큰."""
    calls, model, first, end = {}, "", 0, 0
    base_id, base = None, 0
    try:
        fh = open(path, encoding="utf-8", errors="ignore")
    except OSError:
        return None
    with fh:
        if kind == "claude":
            for ln in fh:
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                if j.get("type") != "assistant":
                    continue
                t = _ts(j.get("timestamp"))
                m = j.get("message") or {}
                mid, us = m.get("id"), m.get("usage") or {}
                if not mid:
                    continue
                if base_id in (None, mid):   # 세션의 첫 호출(조회 기간과 무관): 일을 시작하기 전에 깔린 문맥
                    base_id = mid
                    base = max(base, sum(int(us.get(k) or 0) for k in ("cache_read_input_tokens", "cache_creation_input_tokens", "input_tokens")))
                if since and t and t < since:
                    continue
                e = calls.setdefault(mid, {"ctx": 0, "test": False})   # 한 API 호출이 여러 줄로 기록된다 — id로 묶는다
                e["ctx"] = max(e["ctx"], sum(int(us.get(k) or 0) for k in
                                             ("cache_read_input_tokens", "cache_creation_input_tokens", "input_tokens")))
                for c in m.get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") in SHELL_TOOLS \
                            and TEST_RX.search(str((c.get("input") or {}).get("command", ""))):
                        e["test"] = True
                model = m.get("model") or model
                first, end = first or t, t or end
        else:   # codex: token_count 이벤트 하나 = API 호출 하나, 그 앞의 셸 호출이 시험이면 시험 관련
            pending_test, n = False, 0
            for ln in fh:
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                t = _ts(j.get("timestamp"))
                p = j.get("payload") or {}
                if since and t and t < since and not (j.get("type") == "event_msg" and p.get("type") == "token_count"):
                    continue
                if j.get("type") == "turn_context":
                    model = p.get("model") or model
                if j.get("type") == "response_item" and p.get("type") in ("function_call", "local_shell_call", "custom_tool_call"):
                    if TEST_RX.search(json.dumps(p.get("arguments") or p.get("action") or p.get("input") or "")):
                        pending_test = True
                if j.get("type") == "event_msg" and p.get("type") == "token_count":
                    lu = ((p.get("info") or {}).get("last_token_usage") or {})
                    if not lu:
                        continue
                    if base_id is None:
                        base_id, base = "codex", int(lu.get("input_tokens") or 0)
                    if since and t and t < since:
                        continue
                    n += 1
                    calls[n] = {"ctx": int(lu.get("input_tokens") or 0),   # codex input_tokens는 캐시 읽기를 포함한다
                                "test": pending_test}
                    pending_test = False
                    first, end = first or t, t or end
    if not calls:
        return None
    vals = list(calls.values())
    return {"kind": kind, "file": str(path), "calls": len(vals), "total": sum(v["ctx"] for v in vals),
            "last": vals[-1]["ctx"], "test": sum(v["ctx"] for v in vals if v["test"]), "model": model,
            "first": first, "end": end, "base": base or vals[0]["ctx"]}   # base: 첫 호출의 문맥(일을 시작하기 전에 깔린 것: 도구·지시문·명세)


def latest(worktree, since=0):
    """이 워크트리의 가장 최근 세션 요약(진행 중 워커의 지금 문맥). 없으면 None."""
    fs = sorted(session_files(worktree, since), key=lambda kf: os.path.getmtime(kf[1]))
    for kind, f in reversed(fs):
        s = summarize(kind, f)
        if s:
            return s
    return None


MANAGER_RX = re.compile(r"작업관리 세션\(매니저\) 운영 명세|인수 기동 \(매니저 교체\)")
JUDGE_RX = re.compile(r"오케스트레이션의 \*\*판단 세션\*\*")
WORKER_RX = re.compile(r"You are a dispatched worker|dispatched worker")
_HEAD_CACHE = {}


def session_head(path, max_lines=80, max_msgs=3):
    """세션이 처음 받은 글(명세가 여기 있다): 앞 max_lines줄 안의 사용자 글 max_msgs개. 도구 결과는 보지 않는다
    (마스터가 MANAGER.md를 읽은 것을 매니저 명세로 잘못 보지 않게)."""
    key = str(path)
    if key in _HEAD_CACHE:
        return _HEAD_CACHE[key]
    buf = []
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for i, ln in enumerate(fh):
                if i >= max_lines or len(buf) >= max_msgs:
                    break
                try:
                    j = json.loads(ln)
                except ValueError:
                    continue
                m = j.get("message") if j.get("type") == "user" else None            # Claude Code
                if m is None and (j.get("payload") or {}).get("role") == "user":     # codex rollout
                    m = j["payload"]
                if not isinstance(m, dict):
                    continue
                c = m.get("content")
                if isinstance(c, list):
                    c = "\n".join(str(x.get("text") or "") for x in c
                                  if isinstance(x, dict) and x.get("type") in ("text", "input_text"))
                if isinstance(c, str) and len(c.strip()) > 50:
                    buf.append(c)
    except OSError:
        pass
    _HEAD_CACHE[key] = "\n".join(buf)
    return _HEAD_CACHE[key]


def session_role(path, manager_dispatch=""):
    """세션 기록 하나의 역할 → (역할, 지금 매니저인가). 역할: manager | judge | worker | master.
    master는 '명세로 시작하지 않은 세션'이다(사람이 연 세션). 지금 매니저 = 첫 글에 kit.yaml orca.manager_dispatch가 든 세션."""
    head = session_head(path)
    if MANAGER_RX.search(head):
        return "manager", bool(manager_dispatch) and manager_dispatch in head
    if JUDGE_RX.search(head):
        return "judge", False
    if WORKER_RX.search(head):
        return "worker", False
    return "master", False


def root_sessions(repo, cfg, since=0):
    """저장소 루트에서 돈 세션들 → [{kind, file, role, current, mtime}] (최근 것부터)."""
    md = str(kitlib.cfg_get(cfg, "orca.manager_dispatch", "") or "")
    out = []
    for kind, f in session_files(str(repo), since):
        role, cur = session_role(f, md)
        out.append({"kind": kind, "file": f, "role": role, "current": cur, "mtime": os.path.getmtime(f)})
    return sorted(out, key=lambda x: -x["mtime"])


def root_session(repo, cfg, role="manager", since=0):
    """저장소 루트 세션 가운데 그 역할의 것 하나 → {kind, file, role, current, mtime} | None.
    매니저: dispatch ID가 맞는 세션이 먼저고, 없으면 매니저 명세로 시작한 가장 최근 세션. 다른 역할: 가장 최근 세션.
    '저장소 루트의 가장 최근 세션'을 매니저로 보면 마스터를 재게 된다(현장: 멀쩡한 매니저를 바꿀 뻔했고, 진짜 초과는 놓쳤다)."""
    rs = [r for r in root_sessions(repo, cfg, since) if r["role"] == role]
    if role == "manager":
        cur = [r for r in rs if r["current"]]
        if cur:
            return cur[0]
    return rs[0] if rs else None


def find_session(repo, cfg, prefix, since=0):
    """세션 ID 앞머리로 이 저장소(루트와 워크트리)의 세션 하나 → (이름표, 종류, 파일) | None."""
    for tid, wt in worktrees(repo, cfg):
        for kind, f in session_files(wt, since):
            if Path(f).stem.startswith(prefix) or Path(f).stem.split("-", 1)[-1].startswith(prefix):
                return tid, kind, f
    return None


GROW_RX = re.compile(r"((?:status|advance|launch|digest|mail|look|howto|kitcfg|handoff|harness|usage|models|gate|quota_\w+|worktree_sweep|validate_dag|task_status|render_spec)\.(?:py|sh)[^|;&\n]{0,40}"
                     r"|orca(?:\S*)? orchestration \S+|orca(?:\S*)? skills get \S+|git (?:show|diff|log|status|fetch|grep|ls-tree)\b[^|;&\n]{0,50}"
                     r"|(?:cat|sed|grep|head|tail|awk|rg)\s[^|;&\n]{0,60})")


def _grow_key(name, inp):
    if name in SHELL_TOOLS:
        cmd = str((inp or {}).get("command") or (inp or {}).get("cmd") or "")
        m = GROW_RX.search(cmd)
        return "셸: " + re.sub(r"\s+", " ", (m.group(1) if m else cmd[:50])).strip()[:70]
    if name == "Read":
        return "읽기: " + str((inp or {}).get("file_path", ""))[-60:]
    return str(name)


FILE_RX = re.compile(r"[\w./@+-]*[\w@+-]\.(?:md|ya?ml|tsv|jsonl?|py|log|txt|toml)\b")


def _file_of(name, inp):
    """이 도구 호출이 만진 파일(저장소 기준으로 줄인 경로) | ''. 읽기·쓰기·고치기와, 파일을 그대로 읽거나 쓰는 셸 명령만 본다(키트 도구 호출은 아니다)."""
    inp = inp if isinstance(inp, dict) else {}
    if name in ("Read", "Write", "Edit"):
        f = str(inp.get("file_path") or "")
    elif name in SHELL_TOOLS:
        cmd = str(inp.get("command") or inp.get("cmd") or "")
        if not re.search(r"(?:^|[;&|]\s*)(?:cat|sed|grep|head|tail|awk|rg|less|more)\s|>>?\s*\S|\btee\b", cmd) or "orchestration/tools/" in cmd.split("|")[0]:
            return ""
        m = FILE_RX.search(cmd)
        f = m.group(0) if m else ""
    else:
        return ""
    if not f:
        return ""
    for root in ("orchestration/", "docs/"):
        if root in f:
            return root + f.rsplit(root, 1)[-1]
    return f.rsplit("/", 1)[-1]


# 직접 읽기: 요약 도구(digest·look·mail·howto)를 거치지 않고 저장소 글을 그대로 읽은 것. 매니저에게는 역할 밖이다(소스·시험 로그·보고서 전문)
RAW_RX = re.compile(r"^셸: (?:git (?:show|grep|diff|ls-tree)\b|(?:cat|sed|grep|head|tail|awk|rg)\s)|^읽기: ")
RAW_OK_RX = re.compile(r"orchestration/(?:state|sessions|kit\.yaml|models\.yaml|tools)|MANAGER|--stat\b|--name-only\b|/dev/null")
# 손으로 쓴 명세·기준 파일: orchestration/specs/ 아래에 세션이 직접 쓴 것(도구가 렌더한 것은 도구가 쓴다)
SPEC_WRITE_RX = re.compile(r"(?:>>?|\btee(?:\s+-a)?)\s*[\"']?[^\s\"'|;&]*orchestration/specs/[^\s\"'|;&]+")


def hook_injection(path, max_lines=60):
    """세션이 시작할 때 훅이 문맥에 넣은 글자 수 → (합, {훅 명령의 첫 낱말: 글자}). Claude 세션 기록의 맨 앞만 읽는다."""
    tot, by = 0, {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for n, line in enumerate(fh):
                if n > max_lines:
                    break
                if '"SessionStart' not in line:
                    continue
                try:
                    a = (json.loads(line).get("attachment") or {})
                except ValueError:
                    continue
                if a.get("type") == "hook_success":
                    c = len(str(a.get("stdout") or ""))
                    who = os.path.basename((str(a.get("command") or "?").split() or ["?"])[0])[:30]
                elif a.get("type") == "hook_additional_context":
                    t = a.get("content")
                    c = len(t) if isinstance(t, str) else sum(len(str(x)) for x in t or [])
                    who = "additional_context"
                else:
                    continue
                if c:
                    tot += c
                    by[who] = by.get(who, 0) + c
    except OSError:
        pass
    return tot, by


def growth(path):
    """Claude 세션 기록 하나에서 문맥을 키운 것을 모은다 → {calls, first, last, groups[(이름, 글자, 횟수)], singles[(글자, 이름)], brief,
    raw(직접 읽은 글자), raw_n(그 횟수), wrote(손으로 쓴 명세 파일 수), sent(도구 호출에 실어 보낸 글자),
    files[(경로, 글자, 횟수)] — 파일별로 읽은 결과 + 실어 보낸 입력(어느 문서·명세가 문맥을 키웠는가. 큰 것 8개)}.
    도구 결과와 받은 글(명세·메일 알림)의 글자 수로 센다(토큰은 호출 기록의 first·last). 같은 결과가 기록에 두 번 적힌 것은 한 번만 센다."""
    uses, groups, counts, singles, seen = {}, {}, {}, [], set()
    calls, first, last, brief = 0, 0, 0, 0
    wrote = set()
    sent, sent_by = 0, {}     # 도구 호출에 실어 보낸 글자(손으로 쓴 편집문·파일 본문·긴 명령): 이것도 문맥에 남는다
    files, file_of = {}, {}   # 파일별 글자·횟수 / 도구 호출 ID → 파일
    try:
        fh = open(path, encoding="utf-8", errors="ignore")
    except OSError:
        return None
    with fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            m = r.get("message") or {}
            u = m.get("usage")
            if u and m.get("role") == "assistant":
                ctx = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                if ctx:
                    calls += 1
                    first = first or ctx
                    last = ctx
            c = m.get("content")
            if isinstance(c, str):
                if m.get("role") == "user" and not brief:
                    brief = len(c)
                continue
            for b in c if isinstance(c, list) else []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use":
                    uses[b.get("id")] = _grow_key(b.get("name"), b.get("input"))
                    inp = b.get("input") or {}
                    if b.get("id") not in sent_by:
                        n_in = sum(len(v) if isinstance(v, str) else len(json.dumps(v, ensure_ascii=False)) for v in inp.values()) if isinstance(inp, dict) else 0
                        sent_by[b.get("id")] = n_in
                        sent += n_in
                        fk = _file_of(b.get("name"), inp)
                        if fk:
                            file_of[b.get("id")] = fk
                            fe = files.setdefault(fk, [0, 0])
                            fe[0] += n_in
                            fe[1] += 1
                    if b.get("name") in ("Write", "Edit") and "orchestration/specs/" in str(inp.get("file_path") or ""):
                        wrote.add(str(inp.get("file_path")).rsplit("orchestration/specs/", 1)[-1])
                    elif b.get("name") in SHELL_TOOLS:
                        for m_ in SPEC_WRITE_RX.finditer(str(inp.get("command") or inp.get("cmd") or "")):
                            wrote.add(m_.group(0).rsplit("orchestration/specs/", 1)[-1])
                elif b.get("type") == "tool_result":
                    if b.get("tool_use_id") in seen:
                        continue
                    seen.add(b.get("tool_use_id"))
                    t = b.get("content")
                    n = len(t) if isinstance(t, str) else sum(len(x.get("text", "")) for x in t or [] if isinstance(x, dict))
                    key = uses.get(b.get("tool_use_id"), "?")
                    if b.get("tool_use_id") in file_of:
                        files[file_of[b.get("tool_use_id")]][0] += n
                    groups[key] = groups.get(key, 0) + n
                    counts[key] = counts.get(key, 0) + 1
                    singles.append((n, key))
                elif b.get("type") == "text" and m.get("role") == "user":
                    n = len(b.get("text", ""))
                    if not brief and n > 2000 and "<system-reminder>" not in b.get("text", "")[:40]:
                        brief = n
                    key = "받은 글(명세·알림)"
                    groups[key] = groups.get(key, 0) + n
                    counts[key] = counts.get(key, 0) + 1
    raw = [(v, counts[k_]) for k_, v in groups.items() if v and RAW_RX.search(k_) and not RAW_OK_RX.search(k_)]
    return {"calls": calls, "first": first, "last": last, "brief": brief,
            "groups": sorted(((k_, v, counts[k_]) for k_, v in groups.items()), key=lambda x: -x[1]),
            "singles": sorted(singles, reverse=True)[:5],
            "raw": sum(v for v, _ in raw), "raw_n": sum(n for _, n in raw), "wrote": len(wrote), "sent": sent,
            "files": sorted(((k_, v[0], v[1]) for k_, v in files.items()), key=lambda x: -x[1])[:8]}


def files_text(files, n=3, floor=3000):
    """'tasks.yaml 31천 자(26회) · I-API.extra.md 14천 자(13회)' — 문맥을 키운 파일(큰 것부터, floor 글자 미만은 뺀다)."""
    return " · ".join(f"{str(p_).rsplit('/', 1)[-1]} {c / 1000:.0f}천 자({k}회)" for p_, c, k in (files or [])[:n] if c >= floor)


MIX = [   # 문맥을 키운 것의 갈래(위에서부터 처음 맞는 것). 교체 때 이 구성을 남겨 판마다 견준다
    ("명세", re.compile(r"^받은 글")),
    ("메일", re.compile(r"orchestration (?:check|inbox)|mail\.py")),
    ("보고서", re.compile(r"digest\.py|git (?:show|fetch)|worker-read|evidence|report\.md")),
    ("문서", re.compile(r"look\.py|howto\.py|kitcfg\.py|skills get|^읽기: |셸: (?:cat|sed|grep|head|tail|awk|rg)\s|git grep")),
    ("도구", re.compile(r"(?:advance|status|launch|gate|models|usage|validate_dag|task_status|worktree_sweep|quota_\w+|handoff|harness|render_spec)\.(?:py|sh)")),
]


def growth_mix(g):
    """growth() 결과 → {갈래: 글자 수} (명세·메일·보고서·문서·도구·기타)."""
    out = {}
    for key, n, _ in (g or {}).get("groups") or []:
        kind = next((name for name, rx in MIX if rx.search(key)), "기타")
        out[kind] = out.get(kind, 0) + n
    return out


def mix_text(mix, skip=("명세",)):
    """갈래별 몫 한 줄(받은 명세는 빼고 센다: 그것은 기본 문맥이다)."""
    tot = sum(v for k_, v in mix.items() if k_ not in skip)
    if not tot:
        return ""
    return " · ".join(f"{k_} {v / tot * 100:.0f}%" for k_, v in sorted(mix.items(), key=lambda x: -x[1]) if k_ not in skip and v / tot >= 0.03)


def first_ctx(kind, path):
    """세션 기록의 첫 호출 문맥(토큰)만 빨리 읽는다 → 값 | 0. summarize()는 기록을 끝까지 읽는다."""
    if kind != "claude":
        s_ = summarize(kind, path)
        return (s_ or {}).get("base", 0)
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for n, line in enumerate(fh):
                if n > 400:
                    break
                if '"usage"' not in line:
                    continue
                try:
                    m = json.loads(line).get("message") or {}
                except ValueError:
                    continue
                u = m.get("usage")
                if u and m.get("role") == "assistant":
                    c = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
                    if c:
                        return c
    except OSError:
        pass
    return 0


def role_baselines(repo, cfg, since=0):
    """역할별 첫 호출 문맥(일을 시작하기 전에 깔린 것: 하네스 + AGENTS.md + 명세) → {역할: [토큰…]}. 역할: 매니저·구현·검토."""
    out = {}
    for r in root_sessions(repo, cfg, since):
        if r["role"] == "manager":
            c = first_ctx(r["kind"], r["file"])
            if c:
                out.setdefault("매니저", []).append(c)
    for tid, wt in worktrees(repo, cfg):
        if tid == "매니저":
            continue
        for kind, f in session_files(wt, since):
            if kind != "claude":
                continue
            head = session_head(f)     # 받은 명세의 첫머리로 가른다(워크트리·브랜치 이름은 Orca가 바꿀 수 있다)
            role = "검토" if re.search(r"^# 검토 |\*\*검토 세션\*\*", head, re.M) else ("보완" if "## 재투입 (남은 지적 수정)" in head else "구현")
            c = first_ctx(kind, f)
            if c:
                out.setdefault(role, []).append(c)
    return out


def show_growth(repo, cfg, task, since, top=15, role="manager", session=""):
    """매니저(기본)·마스터 세션, 한 작업의 가장 최근 세션, 또는 ID로 고른 세션에서 문맥을 키운 것. 호출마다 그때의 문맥을 다시 읽으므로,
    한 번 읽은 큰 결과는 세션이 끝날 때까지 호출 수만큼 값을 치른다."""
    if session:
        hit = find_session(repo, cfg, session, 0)
        if not hit or hit[1] != "claude":
            print(f"세션 {session}: 이 저장소의 Claude 세션 기록에서 찾지 못했다(usage.py --roles로 ID를 본다)")
            return 0
        files = [(os.path.getmtime(hit[2]), hit[0], hit[2])]
    elif task:
        wts = [(tid, wt) for tid, wt in worktrees(repo, cfg) if str(tid).startswith(task)]
        files = [(os.path.getmtime(f), tid, f) for tid, wt in wts for kind, f in session_files(wt, since) if kind == "claude"]
    else:
        r = root_session(repo, cfg, role, since)
        label = {"manager": "매니저", "master": "마스터", "judge": "판단"}.get(role, role)
        if r:
            label += "" if role != "manager" or r["current"] else "(dispatch 불일치: 명세 제목으로 고름)"
        elif role == "manager":   # 매니저 명세로 시작한 세션이 없다(손으로 연 세션을 매니저로 쓰는 경우): 가장 최근 루트 세션을 보되 그렇게 적는다
            rs = root_sessions(repo, cfg, since)
            r = rs[0] if rs else None
            label = "저장소 루트의 가장 최근 세션(매니저 명세로 시작한 세션 없음)"
        files = [(r["mtime"], label, r["file"])] if r and r["kind"] == "claude" else []
    if not files:
        what = f" (작업 {task})" if task else f" (저장소 루트의 {'매니저' if role == 'manager' else role} 세션)"
        print("Claude 세션 기록 없음" + what + " — codex 기록은 이 표를 지원하지 않는다. 세션 목록: usage.py --roles")
        return 0
    _, tid, f = max(files)
    g = growth(f)
    if not g or not g["calls"]:
        print(f"세션 {Path(f).stem[:8]}: 호출 기록 없음")
        return 0
    tot = sum(v for _, v, _ in g["groups"]) or 1
    print(f"세션 {Path(f).stem[:8]} ({tid}) · 호출 {g['calls']} · 첫 호출 {k(g['first'])} → 지금 {k(g['last'])} (+{k(max(0, g['last'] - g['first']))})"
          + (f" · 받은 명세 {g['brief'] / 1000:.1f}천 자" if g["brief"] else ""))
    print("\n| 문맥을 키운 것 | 횟수 | 글자 | 몫 |\n|---|---|---|---|")
    for name, v, n in g["groups"][:top]:
        print(f"| {name.replace('|', '¦')} | {n} | {v / 1000:.1f}천 | {v / tot * 100:.0f}% |")
    rest = g["groups"][top:]
    if rest:
        print(f"| (그 밖 {len(rest)}가지) | {sum(n for _, _, n in rest)} | {sum(v for _, v, _ in rest) / 1000:.1f}천 | {sum(v for _, v, _ in rest) / tot * 100:.0f}% |")
    print("\n한 번에 큰 것: " + " · ".join(f"{n / 1000:.1f}천 자({name[:40]})" for n, name in g["singles"]))
    mt = mix_text(growth_mix(g))
    if mt:
        print(f"갈래별(받은 명세 제외): {mt}")
    print("첫 호출의 문맥은 일을 시작하기 전에 깔린 것이다(에이전트 지시문·도구 정의·플러그인·스킬·MCP 안내 + 받은 명세). "
          "줄이려면 harness.py(kit.yaml harness.mode: lean).\n"
          "큰 줄이 보고서면 digest.py(카드·머리 칸·앵커), 메일이면 mail.py, 기록 문서면 look.py, 절차 문서면 howto.py, 설정이면 kitcfg.py --brief로 바꾼다.")
    return 0


def show_roles(repo, cfg, since):
    """저장소 루트 세션들의 역할과 지금 문맥(어느 세션이 매니저로 재지는지 확인하는 표)."""
    rs = root_sessions(repo, cfg, since)
    if not rs:
        print("저장소 루트의 세션 기록 없음")
        return 0
    name = {"manager": "매니저", "master": "마스터", "judge": "판단", "worker": "워커"}
    print("| 세션 | 역할 | 호출 | 첫 호출 → 지금 | 마지막 활동 |\n|---|---|---|---|---|")
    for r in rs:
        s_ = summarize(r["kind"], r["file"]) or {}
        age = int((time.time() - r["mtime"]) // 60)
        print(f"| {r['kind']} {Path(r['file']).stem[:8]} | {name.get(r['role'], r['role'])}{' (지금)' if r['current'] else ''} | {s_.get('calls', 0)} | "
              f"{k(s_.get('base', 0))} → {k(s_.get('last', 0))} | {age}분 전 |")
    return 0


def codex_limits(provider_id, max_files=300):
    """codex 세션 기록(token_count 이벤트의 rate_limits)에서 그 계정의 마지막 한도 → {windows, seen} | None.
    Orca는 고른 계정의 한도만 주므로, 고르지 않은 codex 계정은 이것으로 채운다(session_meta.creator_account_id로 계정을 맞춘다)."""
    if not provider_id:
        return None
    fs = sorted(codex_files(), key=os.path.getmtime, reverse=True)[:max_files]
    for f in fs:
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                meta = json.loads(fh.readline() or "{}")
                if (meta.get("payload") or {}).get("creator_account_id") != provider_id:
                    continue
                last = None
                for ln in fh:
                    if '"rate_limits"' in ln:
                        last = ln
        except (OSError, ValueError):
            continue
        if not last:
            continue
        try:
            j = json.loads(last)
        except ValueError:
            continue
        rl = (j.get("payload") or {}).get("rate_limits") or {}
        ws = {}
        for key, name in (("primary", "session"), ("secondary", "weekly")):
            w = rl.get(key) or {}
            if w.get("used_percent") is not None:
                ws[name] = {"used": float(w["used_percent"]), "minutes": int(w.get("window_minutes") or 0),
                            "resets": float(w.get("resets_at") or 0)}
        if ws:
            return {"windows": ws, "seen": _ts(j.get("timestamp")) or os.path.getmtime(f), "plan": rl.get("plan_type")}
    return None


def worktrees(repo, cfg):
    """[(작업 ID 또는 '매니저', 경로)] — git 워크트리 목록(브랜치 req/<ID>·<ID>-RV로 작업을 맞춘다)과 저장소 자신."""
    import subprocess
    out = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"], capture_output=True, text=True)
    res, cur = [], {}
    for ln in (out.stdout or "").splitlines() + [""]:
        if ln.startswith("worktree "):
            cur = {"path": ln[9:]}
        elif ln.startswith("branch "):
            cur["branch"] = ln[7:].replace("refs/heads/", "")
        elif not ln and cur:
            res.append(cur)
            cur = {}
    try:
        _, tasks = kitlib.all_tasks(repo, cfg)
    except (OSError, ValueError):
        tasks = {}
    by_branch = {str(t.get("branch")): str(i) for i, t in tasks.items() if t.get("branch")}
    rows = []
    for w in res:
        p, br = w["path"], w.get("branch", "")
        if Path(p).resolve() == Path(repo).resolve():
            rows.append(("매니저", p))
            continue
        tid = by_branch.get(br)
        if not tid:
            m = re.match(r"(?:req/)?(.+?)(?:-RV(?:-.+)?)?$", br.split("/")[-1] if br else "")
            tid = m.group(1) if m and m.group(1) in tasks else None
            if tid and "-RV" in br:
                tid += " 검토"
        rows.append((tid or Path(p).name, p))
    return rows


def parse_since(s):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd]?)", str(s).strip())
    if not m:
        raise SystemExit(f"--since 형식: 30m · 6h · 2d ({s})")
    return float(m.group(1)) * {"m": 60, "h": 3600, "d": 86400, "": 3600}[m.group(2)]


def k(n):
    return f"{n / 1e3:.0f}k" if n < 1e6 else f"{n / 1e6:.1f}M"


def main(argv=None):
    ap = argparse.ArgumentParser(description="세션 기록의 작업별 토큰(호출 수 × 문맥)")
    ap.add_argument("--since", default="6h")
    ap.add_argument("--task")
    ap.add_argument("--min-calls", dest="min_calls", type=int, default=1)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--baseline", action="store_true", help="세션이 일을 시작하기 전에 깔리는 문맥(첫 호출)과 그것이 합계에서 차지하는 몫")
    ap.add_argument("--growth", action="store_true", help="문맥을 키운 것: 매니저 세션(기본), --role master, --session <ID 앞머리>, 또는 --task의 가장 최근 세션에서 도구 결과를 명령별로 모은다")
    ap.add_argument("--role", choices=["manager", "master", "judge"], default="manager", help="--growth: 저장소 루트 세션 가운데 어느 역할을 볼지")
    ap.add_argument("--session", default="", help="--growth: 세션 ID 앞머리로 하나를 고른다")
    ap.add_argument("--roles", action="store_true", help="저장소 루트 세션들의 역할과 지금 문맥")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    since = time.time() - parse_since(a.since)
    if a.roles:
        return show_roles(repo, cfg, since)
    if a.growth:
        return show_growth(repo, cfg, a.task, since, role=a.role, session=a.session)
    rows = []
    for tid, wt in worktrees(repo, cfg):
        if a.task and not str(tid).startswith(a.task):
            continue
        for kind, f in session_files(wt, since):
            s = summarize(kind, f, since)
            if s and s["calls"] >= a.min_calls:
                rows.append(dict(s, task=tid, worktree=wt))
    rows.sort(key=lambda r: -r["total"])
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    if not rows:
        print(f"세션 기록 없음 (지난 {a.since}, 워크트리 {len(worktrees(repo, cfg))}개)")
        return 0
    if a.baseline:
        # 비용은 호출 수 × 그때의 문맥이다. 깔린 문맥은 모든 호출에 다시 들어가므로 (깔린 문맥 × 호출 수)가 그 세션 합계의 바닥이다.
        import statistics
        by = {}
        for r in rows:
            by.setdefault(r["kind"], []).append(r)
        print("| 에이전트 | 세션 | 깔린 문맥(첫 호출) 중앙·최대 | 호출 수 | 깔린 문맥 × 호출 | 합계 | 몫 |")
        print("|---|---|---|---|---|---|---|")
        for kind, rs in sorted(by.items()):
            base = [r["base"] for r in rs]
            floor = sum(r["base"] * r["calls"] for r in rs)
            tot_ = sum(r["total"] for r in rs)
            print(f"| {kind} | {len(rs)} | {k(statistics.median(base))} · {k(max(base))} | {sum(r['calls'] for r in rs)} | {k(floor)} | {k(tot_)} | "
                  + (f"{min(floor / tot_, 1) * 100:.0f}% |" if tot_ else "- |"))
        print("\n깔린 문맥은 에이전트 자체의 지시문·도구 정의에 그 프로필의 플러그인·스킬 목록·MCP 서버 안내문, 저장소의 AGENTS.md, 받은 명세를 더한 것이다.\n"
              "명세는 보통 그중 1할 안팎이다(구현 명세 4~5천 토큰). 줄이려면 작업 세션이 쓰는 프로필에서 안 쓰는 플러그인·MCP 서버를 끈다 — "
              "끈 뒤 이 표를 다시 보면 줄어든 만큼이 보인다.")
        return 0
    print(f"| 작업 | 세션 | 모델 | API 호출 | 호출당 문맥 | 마지막 문맥 | 합계 | 시험 관련 비중 |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['task']} | {r['kind']} {Path(r['file']).stem[:8]} | {r['model'] or '?'} | {r['calls']} | "
              f"{k(r['total'] / r['calls'])} | {k(r['last'])} | {k(r['total'])} | {r['test'] / r['total'] * 100:.0f}% |")
    tot = sum(r["total"] for r in rows)
    print(f"\n합계 {k(tot)} · 호출 {sum(r['calls'] for r in rows)} · 시험 관련 {sum(r['test'] for r in rows) / tot * 100:.0f}% (지난 {a.since})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
