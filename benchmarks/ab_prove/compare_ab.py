#!/usr/bin/env python3
"""Arm A(단독 세션) vs Arm B(orca-orchestration-kit v0.16.0) 정량 비교기.

두 저장소의 git 이력 · Orca 워커/토큰 기록(usage.py · metrics.py · dispatch.tsv · events.jsonl) ·
50문항 숨은 결정적 채점(hidden_eval.py)을 한 번에 집계해 마크다운 표와 JSON 보고서를 생성한다.

사용:
    python3 benchmarks/ab_prove/compare_ab.py --arm-a <경로> --arm-b <경로> [--since 6h] [--out report.md] [--json-out report.json]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT_ROOT = HERE.parents[1]
sys.path.insert(0, str(KIT_ROOT / "tools"))
sys.path.insert(0, str(HERE))

import hidden_eval  # noqa: E402
import kitlib  # noqa: E402
import metrics  # noqa: E402
import routing  # noqa: E402
import usage  # noqa: E402


def _context_series(kind: str, path: str, since: float = 0) -> list[int]:
    """세션 JSONL 하나에서 호출 순서대로 문맥 토큰(input + cache_read + cache_create) 시계열을 추출한다."""
    calls: dict[str | int, int] = {}
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            if kind == "claude":
                for ln in fh:
                    try:
                        j = json.loads(ln)
                    except ValueError:
                        continue
                    if j.get("type") != "assistant":
                        continue
                    t = usage._ts(j.get("timestamp"))
                    if since and t and t < since:
                        continue
                    m = j.get("message") or {}
                    mid, us = m.get("id"), m.get("usage") or {}
                    if not mid:
                        continue
                    ctx = sum(int(us.get(k) or 0) for k in ("cache_read_input_tokens", "cache_creation_input_tokens", "input_tokens"))
                    calls[mid] = max(calls.get(mid, 0), ctx)
            else:
                n = 0
                for ln in fh:
                    try:
                        j = json.loads(ln)
                    except ValueError:
                        continue
                    t = usage._ts(j.get("timestamp"))
                    if since and t and t < since:
                        continue
                    p = j.get("payload") or {}
                    if j.get("type") == "event_msg" and p.get("type") == "token_count":
                        lu = ((p.get("info") or {}).get("last_token_usage") or {})
                        if lu and int(lu.get("input_tokens") or 0) > 0:
                            n += 1
                            calls[n] = int(lu.get("input_tokens") or 0)
    except OSError:
        return []
    return [v for v in calls.values() if v > 0]


def _git_task_commits(repo: Path, branch: str = "int/app") -> list[tuple[str, float, str]]:
    """지정 브랜치의 작업 완료 커밋 [(작업ID, epoch, 제목)]을 시간순으로 반환한다.
    완료 시각은 그 작업 ID가 나오는 **마지막** 커밋(수정·병합·관문 기록 포함)이다 — 첫 구현 커밋을 완료로 잡으면 병합·관문 시간이 빠진다."""
    p = subprocess.run(["git", "-C", str(repo), "log", "--reverse", "--format=%ct%x09%s", branch],
                       capture_output=True, text=True)
    rx = re.compile(r"(?:\[(T-\d{2})\]|\breq/(T-\d{2})\b)")   # 작업 커밋 · 병합 커밋 · 관문 기록 커밋(`[I-APP] req/T-01 병합 관문 기록`)
    last = {}
    for ln in (p.stdout or "").splitlines():
        ts_s, _, subj = ln.partition("\t")
        if not ts_s.isdigit():
            continue
        m = rx.search(subj)
        if m:
            tid = m.group(1) or m.group(2)
            if tid not in last or float(ts_s) >= last[tid][1]:
                last[tid] = (tid, float(ts_s), subj)
    return sorted(last.values(), key=lambda c: c[1])


def analyze_arm_a(arm_a: Path, since: float, start_override: float | None = None, end_override: float | None = None) -> dict:
    sfiles = usage.session_files(arm_a, since)
    summaries, all_ctx = [], []
    first_ts, last_ts = None, None
    models_used = set()
    for kind, f in sorted(sfiles, key=lambda kf: os.path.getmtime(kf[1])):
        s = usage.summarize(kind, f, since)
        if s:
            summaries.append(s)
            if s.get("model"):
                models_used.add(f"{kind}:{s['model']}")
            if s.get("first"):
                first_ts = min(first_ts, s["first"]) if first_ts else s["first"]
            if s.get("end"):
                last_ts = max(last_ts, s["end"]) if last_ts else s["end"]
        all_ctx.extend(_context_series(kind, f, since))

    commits = _git_task_commits(arm_a, "int/app")
    if commits:
        last_commit_ts = commits[-1][1]
        if last_ts is None or last_commit_ts > last_ts:
            last_ts = last_commit_ts
    t0 = start_override or first_ts
    t1 = end_override or last_ts
    wall_sec = max(0.0, (t1 - t0)) if (t0 and t1) else None

    q = max(1, len(all_ctx) // 4) if all_ctx else 0
    q1_avg = round(sum(all_ctx[:q]) / q) if q else 0
    q4_avg = round(sum(all_ctx[-q:]) / q) if q else 0
    ev = hidden_eval.evaluate_repo(arm_a, ref="int/app")

    return {
        "arm": "A (단독 세션)",
        "models": sorted(models_used),
        "wall_sec": round(wall_sec, 1) if wall_sec is not None else None,
        "wall_min": round(wall_sec / 60.0, 2) if wall_sec is not None else None,
        "calls": sum(s["calls"] for s in summaries),
        "total_tokens": sum(s["total"] for s in summaries),
        "test_tokens": sum(s["test"] for s in summaries),
        "start_ctx": all_ctx[0] if all_ctx else 0,
        "peak_ctx": max(all_ctx) if all_ctx else 0,
        "mean_ctx": round(sum(all_ctx) / len(all_ctx)) if all_ctx else 0,
        "q1_ctx": q1_avg,
        "q4_ctx": q4_avg,
        "ctx_growth_x": round(q4_avg / q1_avg, 2) if q1_avg > 0 else None,
        "task_commits": len(commits),
        "eval": ev,
    }


def analyze_arm_b(arm_b: Path, since: float, start_override: float | None = None, end_override: float | None = None) -> dict:
    cfg = kitlib.load_config(arm_b)
    _, tasks = kitlib.all_tasks(arm_b, cfg)
    rows = routing.read_dispatch(arm_b, set(tasks))
    trows, coord_tokens = metrics.token_rows(arm_b, cfg, rows, since, set(tasks))

    # 워커별 최대/평균 문맥 크기 추출
    wts = usage.worktrees(arm_b, cfg)
    worker_peaks, worker_means, worker_calls, unmeasured_agents = [], [], 0, []
    for r in rows:
        if r.get("agent") in ("antigravity", "grok"):
            unmeasured_agents.append(f"{r['kit_id']}({r['agent']}:{r.get('model')})")
    seen_files = set()
    for tid, p in wts:
        if tid == "매니저":
            continue
        for kind, f in usage.session_files(p, since):
            rp = os.path.realpath(f)
            if rp in seen_files:
                continue
            seen_files.add(rp)
            cs = _context_series(kind, f, since)
            if cs:
                worker_peaks.append(max(cs))
                worker_means.append(sum(cs) / len(cs))
                worker_calls += len(cs)

    # 지워진 워크트리(parents 조합)도 스캔
    parents = {str(Path(p).parent) for tid, p in wts if tid != "매니저"}
    for r in rows:
        for par in parents:
            cand = Path(par) / r["name"]
            for kind, f in usage.session_files(cand, since):
                rp = os.path.realpath(f)
                if rp in seen_files:
                    continue
                seen_files.add(rp)
                cs = _context_series(kind, f, since)
                if cs:
                    worker_peaks.append(max(cs))
                    worker_means.append(sum(cs) / len(cs))
                    worker_calls += len(cs)

    # 시작·종료 시각: events.jsonl / dispatch.tsv / 병합 커밋
    ev_path = arm_b / "orchestration/state/events.jsonl"
    events = []
    if ev_path.is_file():
        for ln in ev_path.read_text(encoding="utf-8").splitlines():
            try:
                events.append(json.loads(ln))
            except ValueError:
                pass
    dispatch_epochs = [metrics.ts_of(r["ts"]) for r in rows if metrics.ts_of(r["ts"])]
    commits = _git_task_commits(arm_b, "int/app")
    commit_epochs = [c[1] for c in commits]
    t0 = start_override or (min(dispatch_epochs) if dispatch_epochs else None)
    gate_epochs = [usage._local_ts(e.get("ts")) for e in events if e.get("kind") == "gate" and e.get("result") == "pass"]
    gate_epochs = [x for x in gate_epochs if x]
    # 종료 시각 = 마지막 작업 커밋과 마지막 관문 통과 기록 중 늦은 쪽(관문의 build·시험 시간 포함)
    t1 = end_override or (max(commit_epochs + gate_epochs) if (commit_epochs or gate_epochs) else None)
    wall_sec = max(0.0, (t1 - t0)) if (t0 and t1) else None

    # 겹침 배수(병렬성)
    mg, _ = metrics.merges(arm_b, set(tasks))
    ivs = []
    for tid in tasks:
        ds = [metrics.ts_of(r["ts"]) for r in rows if r["kit_id"] == tid and r["mode"] == "new" and metrics.ts_of(r["ts"])]
        if ds and tid in mg and mg[tid] >= min(ds):
            ivs.append((min(ds), mg[tid]))
    span = metrics.union_len(ivs)
    overlap_x = round(sum(b - a for a, b in ivs) / span, 2) if span > 0 else None

    # 구독별 분산 집계 (실제 작업 ID만)
    by_agent: dict[str, list[str]] = {}
    by_model: dict[str, int] = {}
    for r in rows:
        if r.get("kit_id") not in tasks or not r.get("agent"):
            continue
        ag = r["agent"]
        mk = f"{ag}:{r.get('model') or '?'}"
        by_agent.setdefault(ag, []).append(r["kit_id"])
        by_model[mk] = by_model.get(mk, 0) + 1

    judges = sum(1 for e in events if e.get("kind") == "judge:start")
    auto_gates = sum(1 for e in events if e.get("kind") == "gate" and e.get("result") == "pass")
    retries = sum(1 for r in rows if r["mode"] == "retry")
    merged_n = sum(1 for t in tasks.values() if str(t.get("status", "")).lower() == "merged")

    worker_tokens = sum(v["total"] for v in trows.values())
    total_tokens = worker_tokens + coord_tokens
    ev = hidden_eval.evaluate_repo(arm_b, ref="int/app")

    return {
        "arm": "B (orca-orchestration-kit v0.16.0)",
        "by_agent": {k: len(v) for k, v in by_agent.items()},
        "by_agent_tasks": by_agent,
        "by_model": by_model,
        "unmeasured_workers": unmeasured_agents,
        "wall_sec": round(wall_sec, 1) if wall_sec is not None else None,
        "wall_min": round(wall_sec / 60.0, 2) if wall_sec is not None else None,
        "overlap_x": overlap_x,
        "calls": sum(v["calls"] for v in trows.values()),
        "worker_tokens": worker_tokens,
        "coord_tokens": coord_tokens,
        "total_tokens": total_tokens,
        "coord_share_pct": round(100.0 * coord_tokens / total_tokens, 1) if total_tokens > 0 else 0.0,
        "peak_worker_ctx": max(worker_peaks) if worker_peaks else 0,
        "mean_worker_ctx": round(sum(worker_means) / len(worker_means)) if worker_means else 0,
        "merged_tasks": merged_n,
        "total_tasks": len(tasks),
        "auto_gates": auto_gates,
        "judges": judges,
        "retries": retries,
        "eval": ev,
    }


def _fmt_tok(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def render_markdown(a: dict, b: dict) -> str:
    ea, eb = a["eval"], b["eval"]
    speedup = f"**{a['wall_sec'] / b['wall_sec']:.2f}× 단축**" if (a["wall_sec"] and b["wall_sec"] and b["wall_sec"] > 0) else "-"
    ctx_ratio = f"**{a['peak_ctx'] / b['peak_worker_ctx']:.2f}× 작음**" if (a["peak_ctx"] and b["peak_worker_ctx"]) else "-"
    subs_b = ", ".join(f"`{k}` {v}건" for k, v in sorted(b["by_agent"].items())) or "-"
    unm_note = f" *(미집계 워커 {len(b['unmeasured_workers'])}건 별도: {', '.join(b['unmeasured_workers'])})*" if b["unmeasured_workers"] else ""

    lines = [
        "# 단독 세션(Arm A) vs 오케스트레이션 v0.16.0(Arm B) 실증 비교 보고서",
        "",
        "## 1. 핵심 지표 요약",
        "",
        "| 비교 항목 | Arm A (단독 최고 모델) | Arm B (v0.16.0 다중 구독 오케스트레이션) | 비교 판정 |",
        "|---|---|---|---|",
        f"| **벽시계 완료 시간** | {a['wall_min']}분 ({a['wall_sec']}초) | **{b['wall_min']}분 ({b['wall_sec']}초)** | {speedup} (겹침 배수 {b['overlap_x'] or '-'}×) |",
        f"| **숨은 50문항 총점** | {ea['score']} / {ea['total']} ({ea['percent']}%) | **{eb['score']} / {eb['total']} ({eb['percent']}%)** | Δ {eb['score'] - ea['score']:+d}점 |",
        f"| ├ 기능 수용 (20) | {ea['by_category']['functional']['passed']} / 20 | **{eb['by_category']['functional']['passed']} / 20** | - |",
        f"| ├ 반례·오탐 방지 (20) | {ea['by_category']['counterexample']['passed']} / 20 | **{eb['by_category']['counterexample']['passed']} / 20** | 정상 입력 오탐 방어력 |",
        f"| └ 교차 모듈 통합 (10) | {ea['by_category']['integration']['passed']} / 10 | **{eb['by_category']['integration']['passed']} / 10** | 공용 `plugins.py` 병합 포함 |",
        f"| **후반 작업(W2+W3) 정답률** | {ea['by_wave']['W2']['passed'] + ea['by_wave']['W3']['passed']} / 24 | **{eb['by_wave']['W2']['passed'] + eb['by_wave']['W3']['passed']} / 24** | 문맥 후반부 주의력 유지 |",
        f"| **자체 작성 단위시험 수** | {ea['self_tests']}개 | **{eb['self_tests']}개** | Δ {eb['self_tests'] - ea['self_tests']:+d}개 |",
        f"| **호출당 최대 문맥(Peak)** | {_fmt_tok(a['peak_ctx'])} (초반 {_fmt_tok(a['q1_ctx'])} → 후반 {_fmt_tok(a['q4_ctx'])}, {a['ctx_growth_x'] or '-'}× 팽창) | **워커 최대 {_fmt_tok(b['peak_worker_ctx'])}** (평균 {_fmt_tok(b['mean_worker_ctx'])}) | {ctx_ratio} |",
        f"| **측정 누적 토큰(호출 수)** | {_fmt_tok(a['total_tokens'])} ({a['calls']}호출) | **{_fmt_tok(b['total_tokens'])}** ({b['calls']}호출 · 조율 {b['coord_share_pct']}%){unm_note} | 조율 오버헤드 {_fmt_tok(b['coord_tokens'])} |",
        f"| **구독 부하 분산** | 단일 구독 100% ({', '.join(a['models']) or '?'}) | **다중 구독 자동 분산** ({subs_b}) | 단일 구독 한도 병목 해소 |",
        f"| **자동 병합 · 판단 세션** | 수동/단일 브랜치 직렬 커밋 ({a['task_commits']}건) | **관문 통과 {b['auto_gates']}건(누가 돌렸는지는 구분하지 않음) · merged {b['merged_tasks']}/{b['total_tasks']} · 판단 세션 {b['judges']}회 · 재시도 {b['retries']}회** | 무개입 자율 수렴 |",
        "",
        "## 2. 숨은 채점 실패 항목 상세",
        f"- **Arm A 실패 ({len(ea['failures'])}건)**: " + (", ".join(f"`{x['id']}`({x['desc']})" for x in ea["failures"]) if ea["failures"] else "없음 (50/50 만점)"),
        f"- **Arm B 실패 ({len(eb['failures'])}건)**: " + (", ".join(f"`{x['id']}`({x['desc']})" for x in eb["failures"]) if eb["failures"] else "없음 (50/50 만점)"),
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Arm A vs Arm B 정량 비교 보고서 생성")
    ap.add_argument("--arm-a", required=True)
    ap.add_argument("--arm-b", required=True)
    ap.add_argument("--since", default="12h")
    ap.add_argument("--start-a", type=float, default=None)
    ap.add_argument("--end-a", type=float, default=None)
    ap.add_argument("--start-b", type=float, default=None)
    ap.add_argument("--end-b", type=float, default=None)
    ap.add_argument("--out", default="")
    ap.add_argument("--json-out", default="")
    a = ap.parse_args(argv)

    m = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", a.since.strip())
    since_ts = time.time() - float(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)] if m else 0.0

    ra = analyze_arm_a(Path(a.arm_a).resolve(), since_ts, a.start_a, a.end_a)
    rb = analyze_arm_b(Path(a.arm_b).resolve(), since_ts, a.start_b, a.end_b)
    md = render_markdown(ra, rb)
    print(md)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
    if a.json_out:
        Path(a.json_out).write_text(json.dumps({"arm_a": ra, "arm_b": rb}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
