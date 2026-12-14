#!/usr/bin/env python3
"""메일을 통째로 읽지 않고 한 건에 한두 줄로 본다(매니저 문맥 절감).

  python3 orchestration/tools/mail.py                # 새 메일(읽음으로 표시한다): 종류·보낸 쪽·제목·본문 첫머리
  python3 orchestration/tools/mail.py --peek         # 읽음 표시 없이
  python3 orchestration/tools/mail.py <msg_id>       # 그 한 건의 본문(상한 3000자, --full로 전부)

`advance.py --tick`이 끝에 이것을 불러 준다(worker_done은 전이가 처리했으므로 뺀다). `orca orchestration check`를 따로 부르지 않는다:
check는 본문을 통째로 찍고(현장: 11회에 14.5천 자), 그 글은 세션이 끝날 때까지 호출마다 다시 읽힌다.
상한: kit.yaml mail.body_chars(기본 280자).
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import advance  # noqa: E402
import routing  # noqa: E402


def _check(wr, extra=()):
    args = ["orchestration", "check", "--run", wr, *extra]
    term = os.environ.get("ORCA_TERMINAL_HANDLE")
    if term:
        args += ["--terminal", term]
    d = advance.orca(args)
    if not d.get("ok"):
        return None, str((d.get("error") or {}).get("message") or "?")[:160]
    return (d.get("result") or {}).get("messages") or [], ""


def fetch_new(wr, peek=False, batches=6):
    """새 메일 → (메일들, 오류). 읽음 표시는 Orca가 묶음 단위로 하므로 빌 때까지 몇 번 부른다."""
    if peek:
        return _check(wr, ["--peek"])
    out, seen = [], set()
    for _ in range(batches):
        ms, err = _check(wr)
        if ms is None:
            return (out, "") if out else (None, err)
        fresh = [m for m in ms if m.get("id") not in seen]
        if not fresh:
            break
        seen |= {m.get("id") for m in fresh}
        out += fresh
    return out, ""


def who(m, rows):
    pl = kitlib.msg_payload(m)
    r = rows.get(pl.get("dispatchId"))
    if r:
        return f"{r['kit_id'] or r['title'].split()[0]}({r['mode']})"
    return str(m.get("from") or "?")[-8:]


def one_line(m, rows, n=280):
    body = " ".join(str(m.get("body") or "").split())
    typ = str(m.get("type") or "?")
    if typ == "worker_done":      # 판정 줄만: 나머지는 advance.py와 카드가 본다
        body, n = (str(m.get("body") or "").strip().splitlines() or [""])[0], 160
    cut = f" …(+{len(body) - n})" if len(body) > n else ""
    return f"{m.get('id')} [{typ}] {who(m, rows)}: {str(m.get('subject') or '')[:90]}" + (f" — {body[:n]}{cut}" if body else "")


def summary(repo, cfg, wr, peek=False, skip_done=False):
    """(줄들, 뺀 worker_done 수) — 오류면 (['…'], 0)."""
    ms, err = fetch_new(wr, peek)
    if ms is None:
        return [f"메일 확인 실패: {err}"], 0
    _, tasks = kitlib.all_tasks(repo, cfg)
    rows = {r["did"]: r for r in routing.read_dispatch(repo, set(tasks))}
    try:
        n = int(kitlib.cfg_get(cfg, "mail.body_chars", 280) or 280)
    except (TypeError, ValueError):
        n = 280
    done = [m for m in ms if m.get("type") == "worker_done"]
    return [one_line(m, rows, n) for m in ms if not (skip_done and m in done)], len(done) if skip_done else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="메일 요약 보기")
    ap.add_argument("id", nargs="?"), ap.add_argument("--peek", action="store_true"), ap.add_argument("--full", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    wr = kitlib.cfg_get(cfg, "orca.work_run", "")
    if not wr:
        print("kit.yaml orca.work_run이 없다", file=sys.stderr)
        return 1
    if a.id:
        d = advance.orca(["orchestration", "inbox", "--terminal", f"run:{wr}", "--limit", "200", "--full"])
        m = next((x for x in (d.get("result") or {}).get("messages") or [] if x.get("id") == a.id), None)
        if not m:
            print(f"최근 메일 200개에 {a.id}가 없다", file=sys.stderr)
            return 1
        body = str(m.get("body") or "")
        lim = 0 if a.full else 3000
        print(f"{m.get('id')} [{m.get('type')}] {str(m.get('subject') or '')}\n{body[:lim] if lim else body}"
              + (f"\n… (+{len(body) - lim} chars: --full)" if lim and len(body) > lim else ""))
        return 0
    lines, _ = summary(repo, cfg, wr, a.peek)
    print("\n".join(lines) if lines else "새 메일 없음")
    if lines:
        print("(본문 전체: mail.py <msg_id>)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
