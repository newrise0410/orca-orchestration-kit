#!/usr/bin/env python3
"""통합 시험(v0.38): 통합 브랜치의 끝에서 전체 시험을 주기적으로 돈다.

병합 관문은 통합 브랜치로 갈 때 바뀐 모듈의 시험만 돈다(kit.yaml flow.gate.test_scope: affected). 전체 시험을 작업마다 차례로
돌리면 통합 브랜치마다 한 줄로 서서 작업 하나에 한 시간 넘게 기다렸다(현장: 관문 시험 중앙 84~87분, 대기 평균 82분).
작업끼리 만나야 깨지는 것은 여기서 잡는다. 통합 브랜치는 잠깐 깨질 수 있고, main은 늘 깨끗해야 한다:
  · main으로 가는 관문은 늘 전체 시험이다.
  · 모듈 게이트(L1)는 main에 올리기 전에 `gate.py --full <통합 브랜치>`가 통과해야 한다(그 끝에서 이미 통과했으면 바로 0).
  · 묶음 관문의 반영이 중간에 멈추면(앞 작업만 들어감) 그 통합 브랜치의 통합 시험을 바로 세운다.

세우기: advance.py --tick이 바퀴마다 본다(배경 줄이 켜진 곳만 — 꺼진 곳은 모듈 게이트의 --full이 맡는다).
  관문이 좁혀 도는 브랜치(flow.gate.test_scope: affected)에서, 끝이 마지막 통합 시험 뒤로 움직였고, 마지막 시작에서 flow.gate.full_every_min(기본 60, 0이면 끔)분이 지났으면 배경 줄에 세운다.
  움직인 커밋이 코드를 바꾸지 않았으면 돌리지 않고 통과로 적는다.
상태: kit.db kv 'inttest' = {브랜치: {sha, rc, at, log, ok_sha, ok_at, due, runs}}"""
import subprocess
import time

import kitlib
import store

KEY = "inttest"


def every_min(cfg):
    try:
        return max(0, int(kitlib.cfg_get(cfg or {}, "flow.gate.full_every_min", 60) or 0))
    except (TypeError, ValueError):
        return 60


def state(repo):
    try:
        v = store.kv_get(repo, KEY, {}) or {}
    except Exception:  # noqa: BLE001
        v = {}
    return v if isinstance(v, dict) else {}


def update(repo, branch, **kw):
    """한 브랜치의 기록을 고친다(다른 브랜치는 그대로)."""
    with kitlib.locked(repo, "inttest"):
        st = state(repo)
        cur = dict(st.get(branch) or {})
        cur.update(kw)
        st[branch] = cur
        store.kv_set(repo, KEY, st, indent=1)
    return cur


def mark_due(repo, branch, why):
    """다음 바퀴에 간격을 기다리지 않고 세운다(묶음 반영이 중간에 멈춤 등)."""
    return update(repo, branch, due=str(why)[:200])


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def branches(repo, cfg, tasks):
    """통합 시험을 볼 통합 브랜치: 관문 대상 작업이 들어가는 base 가운데 통합 브랜치 접두(int/)인 것."""
    ip = str((cfg or {}).get("integration_prefix") or "int/")
    out = []
    for t in (tasks or {}).values():
        b = str((t or {}).get("base") or "")
        if b.startswith(ip) and b not in out:
            out.append(b)
    return sorted(out)


def due(repo, cfg, branch, tip, now=None):
    """지금 세울 까닭 → 문자열 | ''(세우지 않는다). 코드가 아닌 변경만 들어왔으면 통과로 적고 ''."""
    now = now or time.time()
    st = state(repo).get(branch) or {}
    if not tip or st.get("ok_sha") == tip:
        return ""
    if st.get("due"):
        return str(st["due"])
    if not kitlib.gate_test_scoped(cfg, branch):      # 관문이 작업마다 전체 시험을 돈다(test_scope: full): 주기적으로 돌 까닭이 없다
        return ""
    if st.get("sha") == tip:          # 이 끝은 이미 돌렸다(떨어졌다): 끝이 움직일 때까지 다시 돌리지 않는다
        return ""
    ev = every_min(cfg)
    if ev <= 0 or now - float(st.get("at") or 0) < ev * 60:
        return ""
    ok = str(st.get("ok_sha") or "")
    if ok and _git(repo, "merge-base", "--is-ancestor", ok, tip).returncode == 0:
        moved = _git(repo, "diff", "--name-only", ok, tip).stdout.splitlines()
        try:
            import light
            docs = light.is_docs(cfg, moved)
        except Exception:  # noqa: BLE001
            docs = False
        if docs:
            update(repo, branch, ok_sha=tip, ok_at=now, sha=tip, rc=0, note=f"코드가 아닌 변경만 들어왔다(파일 {len(moved)}개)")
            return ""
    return f"{ok[:9] or '처음'} → {tip[:9]}"


def landed(repo, ok_sha, bad_sha, n=12):
    """마지막 통과와 이번 끝 사이에 들어온 커밋(첫 부모만 = 관문이 반영한 단위) → ['<해시> <제목>']."""
    if not ok_sha:
        return []
    r = _git(repo, "log", "--first-parent", "--format=%h %s", f"{ok_sha}..{bad_sha}")
    return [x for x in r.stdout.splitlines() if x][:n]


def lines(repo, cfg, tasks=None):
    """status용 한 줄씩 → ['int/x: 통과 abc123 (12분 전)', …]."""
    st = state(repo)
    out = []
    now = time.time()
    for b in sorted(st):
        v = st[b] or {}
        ago = lambda ts: f"{int((now - float(ts)) // 60)}분 전" if ts else "?"  # noqa: E731
        if v.get("rc") not in (None, 0) and v.get("sha") != v.get("ok_sha"):
            out.append(f"{b}: 실패 {str(v.get('sha'))[:9]} ({ago(v.get('at'))}) · 마지막 통과 {str(v.get('ok_sha') or '없음')[:9]} · 로그 {v.get('log') or '?'}")
        elif v.get("ok_sha"):
            out.append(f"{b}: 통과 {str(v.get('ok_sha'))[:9]} ({ago(v.get('ok_at'))})" + (f" · 다시 돌 예정({v['due']})" if v.get("due") else ""))
    return out
