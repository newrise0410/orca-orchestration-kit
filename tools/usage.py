#!/usr/bin/env python3
"""세션 기록에서 작업별 API 호출 수·호출당 문맥·합계·시험 관련 비중을 뽑는다.

  python3 orchestration/tools/usage.py                 # 지난 6시간, 이 저장소의 워커·매니저 세션
  python3 orchestration/tools/usage.py --since 24h     # 기간(분 m · 시간 h · 일 d)
  python3 orchestration/tools/usage.py --task F-07 --json
  python3 orchestration/tools/usage.py --growth        # 매니저 세션의 문맥을 키운 것(명령별 도구 결과 크기). --task <ID>면 그 작업의 세션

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


GROW_RX = re.compile(r"((?:status|advance|launch|digest|usage|models|gate|quota_\w+|worktree_sweep|validate_dag|task_status|render_spec)\.(?:py|sh)[^|;&\n]{0,40}"
                     r"|orca(?:\S*)? orchestration \S+|orca(?:\S*)? skills get \S+|git (?:show|diff|log|status|fetch|grep)\b[^|;&\n]{0,50}"
                     r"|(?:cat|sed|grep|head|tail|awk|rg)\s[^|;&\n]{0,60})")


def _grow_key(name, inp):
    if name in SHELL_TOOLS:
        cmd = str((inp or {}).get("command") or (inp or {}).get("cmd") or "")
        m = GROW_RX.search(cmd)
        return "셸: " + re.sub(r"\s+", " ", (m.group(1) if m else cmd[:50])).strip()[:70]
    if name == "Read":
        return "읽기: " + str((inp or {}).get("file_path", ""))[-60:]
    return str(name)


def growth(path):
    """Claude 세션 기록 하나에서 문맥을 키운 것을 모은다 → {calls, first, last, groups[(이름, 글자, 횟수)], singles[(글자, 이름)], brief}.
    도구 결과와 받은 글(명세·메일 알림)의 글자 수로 센다(토큰은 호출 기록의 first·last). 같은 결과가 기록에 두 번 적힌 것은 한 번만 센다."""
    uses, groups, counts, singles, seen = {}, {}, {}, [], set()
    calls, first, last, brief = 0, 0, 0, 0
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
                elif b.get("type") == "tool_result":
                    if b.get("tool_use_id") in seen:
                        continue
                    seen.add(b.get("tool_use_id"))
                    t = b.get("content")
                    n = len(t) if isinstance(t, str) else sum(len(x.get("text", "")) for x in t or [] if isinstance(x, dict))
                    key = uses.get(b.get("tool_use_id"), "?")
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
    return {"calls": calls, "first": first, "last": last, "brief": brief,
            "groups": sorted(((k_, v, counts[k_]) for k_, v in groups.items()), key=lambda x: -x[1]),
            "singles": sorted(singles, reverse=True)[:5]}


def show_growth(repo, cfg, task, since, top=15):
    """매니저(저장소 루트) 또는 한 작업의 가장 최근 세션에서 문맥을 키운 것. 호출마다 그때의 문맥을 다시 읽으므로,
    한 번 읽은 큰 결과는 세션이 끝날 때까지 호출 수만큼 값을 치른다."""
    wts = [(tid, wt) for tid, wt in worktrees(repo, cfg) if (str(tid).startswith(task) if task else Path(wt).resolve() == Path(repo).resolve())]
    if not task and not wts:
        wts = [("매니저", str(repo))]
    files = [(os.path.getmtime(f), tid, f) for tid, wt in wts for kind, f in session_files(wt, since) if kind == "claude"]
    if not files:
        print("Claude 세션 기록 없음" + (f" (작업 {task})" if task else " (저장소 루트의 매니저 세션)") + " — codex 기록은 이 표를 지원하지 않는다")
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
    print("첫 호출의 문맥은 일을 시작하기 전에 깔린 것이다(에이전트 지시문·도구 정의·프로필의 플러그인·MCP 안내 + 받은 명세). "
          "줄이려면 그 세션이 쓰는 프로필에서 안 쓰는 플러그인·MCP를 끈다.\n"
          "큰 줄이 보고서·문서 통째 읽기면 digest.py로, kit.yaml 통째 읽기면 kitcfg.py --brief로, 도구 소스 읽기면 그 도구의 --help로 바꾼다.")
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
    ap.add_argument("--growth", action="store_true", help="문맥을 키운 것: 매니저(저장소 루트) 세션, 또는 --task의 가장 최근 세션에서 도구 결과를 명령별로 모은다")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    since = time.time() - parse_since(a.since)
    if a.growth:
        return show_growth(repo, cfg, a.task, since)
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
