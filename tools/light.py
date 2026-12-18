#!/usr/bin/env python3
"""가벼운 작업(v0.36): 구현이 통과한 작업의 바뀐 파일을 보고 검토·사전 시험을 건너뛸지 정한다. 판단하지 않는다 — 경로와 줄 수만 본다.

왜: 현장 두 곳에서 간단한 작업이 제품 코드와 같은 절차(사전 시험 → 검토 → 보완 → 재검토 → 전체 시험 관문)를 밟아 몇 시간씩 걸렸다.
검토를 한 번에 통과한 작업도 투입부터 병합까지 중간값 4.9시간이었고, 영상·문서만 바꾼 작업과 배포되지 않는 데모 도구도 전체 시험(30~90분)을 돌았다.

등급(kit.yaml flow.light)
  docs   코드가 바뀌지 않았다: 바뀐 파일이 모두 시험과 무관한 경로(flow.pretest.ignore · 증적 폴더 · light.docs_paths)
         → 검토·사전 시험 없이 병합 관문. 관문도 build·test·smoke를 건너뛰고 범위 검사·병합·기록만 한다
  tool   배포되지 않는 경로만 바꿨다(light.paths, 예: tools/demo*/**) 또는 작업에 light: true
         → 검토는 light.review(once: 좁은 검토 한 번 — 막는 것은 거짓 성공·남의 자원 침범·보장을 깨는 실행 반례뿐, 보완 뒤 재검토 없음 | skip: 없음).
           관문의 시험은 light.test_cmd(비우면 전체 시험)
  small  한 모듈 안의 코드 변경이 light.max_lines줄(더한 줄 + 뺀 줄) 이하 → 검토·사전 시험 없이 병합 관문(관문의 전체 시험은 그대로).
         kit.yaml에 적어야 켜진다(새 설치의 견본은 300, 적지 않은 옛 설치본은 끔 — 안전 경로 light.never를 먼저 정한다)
  없음   그 밖: 지금처럼(사전 시험 → 검토 → 관문)

끄기: flow.light.enabled: false(환경 변수 KIT_LIGHT=off가 앞선다)
빠지는 것: 작업에 light: false · light.never 경로(안전·계약·설정 등)를 건드림 · small은 이미 검토를 받은 작업(보완은 다시 검토한다)
검토 없이 가는 작업의 병합 승인은 판정한 그 커밋에 묶는다(approval: light) — 판정 뒤에 붙은 코드 커밋은 관문이 멈춘다.

  python3 orchestration/tools/light.py <작업ID> [--json]     # 지금 브랜치를 어느 등급으로 보는지만(아무것도 바꾸지 않는다)
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

KIT_STATE = ".orca-kit/"       # 키트 설치·업그레이드 기록(시험이 읽지 않는다): 업그레이드 커밋에 관문이 다시 돌지 않게(v0.37.1)
DOCS_PATHS = ["**/*.mp4", "**/*.webm", "**/*.mov", "**/*.mkv"]     # 영상 결과물(시험이 읽지 않는다)
NAMES = {"docs": "코드 변경 없음", "tool": "배포되지 않는 경로", "small": "작은 코드 변경"}


def conf(cfg):
    """flow.light → 기본값을 채운 dict."""
    c = kitlib.cfg_get(cfg, "flow.light", None)
    c = c if isinstance(c, dict) else {}

    def lst(k, d=()):
        v = c.get(k)
        return [str(x) for x in kitlib.as_list(v)] if v not in (None, "") else list(d)
    try:      # 적지 않았으면 0(끔): 자동 업데이트로 올라간 설치본에서 안전 경로(never)를 정하기 전에 켜지지 않게. 새 설치의 견본은 300
        ml = int(c.get("max_lines") or 0)
    except (TypeError, ValueError):
        ml = 0
    rv = str(c.get("review") or "once").strip().lower()
    return {"on": c.get("enabled", True) not in (False, "false", "off", "no", 0) and os.environ.get("KIT_LIGHT", "").strip().lower() != "off",
            "docs": c.get("docs", True) not in (False, "false", "off", "no", 0),
            "max_lines": max(0, ml), "paths": lst("paths"), "never": lst("never"), "docs_paths": lst("docs_paths", DOCS_PATHS),
            "review": rv if rv in ("once", "skip") else "once", "test_cmd": str(c.get("test_cmd") or "").strip()}


def ev_root(cfg):
    ev = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    return PurePosixPath(ev.replace("{id}", "\0")).parent.as_posix().split("\0")[0]


def docs_set(cfg):
    """시험과 무관한 경로(코드가 아니다): 사전 시험의 ignore와 같은 기준 + 증적 폴더 + 영상."""
    import gate
    pc = kitlib.cfg_get(cfg, "flow.pretest", None)
    pc = pc if isinstance(pc, dict) else {}
    ign = [str(x) for x in kitlib.as_list(pc.get("ignore"))] or list(gate.PRETEST_IGNORE)
    return ign + [ev_root(cfg), KIT_STATE] + conf(cfg)["docs_paths"]


def is_docs(cfg, files):
    """바뀐 파일이 모두 코드가 아닌가(빈 목록이면 False)."""
    import gate
    ds = docs_set(cfg)
    return bool(files) and all(gate.in_scope(f, ds) for f in files)


def numstat(repo, a, b):
    """a...b(갈라진 뒤 b 쪽)에서 바뀐 파일 → [(경로, 더한 줄 | None, 뺀 줄 | None)]. 이진 파일은 None."""
    p = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", "diff", "--numstat", "--no-renames", f"{a}...{b}"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = []
    for ln in p.stdout.splitlines():
        x = ln.split("\t", 2)
        if len(x) == 3:
            out.append((x[2], None if x[0] == "-" else int(x[0]), None if x[1] == "-" else int(x[1])))
    return out


def modules(cfg):
    ms = cfg.get("modules") if isinstance(cfg.get("modules"), list) else []
    return [str(m.get("key")) for m in ms if isinstance(m, dict) and m.get("key")]


def classify(repo, cfg, t, base, head, reviewed=False):
    """→ {kind: docs|tool|small|None, why, files, lines}. base·head는 커밋(통합 브랜치 끝·작업 브랜치 끝)."""
    import gate
    c = conf(cfg)
    res = {"kind": None, "why": "", "files": 0, "lines": 0}
    if not c["on"]:
        return dict(res, why="flow.light.enabled: false")
    if (t or {}).get("light") is False:
        return dict(res, why="작업에 light: false")
    ch = numstat(repo, base, head)
    files = [f for f, _, _ in ch]
    res["files"] = len(files)
    if not files:
        return dict(res, why="바뀐 파일이 없다")
    hit = [f for f in files if c["never"] and gate.in_scope(f, c["never"])]
    if hit:
        return dict(res, why=f"flow.light.never 경로를 건드렸다: {', '.join(hit[:3])}")
    ds = docs_set(cfg)
    code = [(f, a, d) for f, a, d in ch if not gate.in_scope(f, ds)]
    res["lines"] = sum((a or 0) + (d or 0) for _, a, d in code)
    if not code:
        return dict(res, kind="docs", why=f"코드 변경 없음(바뀐 파일 {len(files)}개가 모두 문서·증적·영상)") if c["docs"] \
            else dict(res, why="코드 변경 없음이지만 flow.light.docs: false")
    if (t or {}).get("light") is True:
        return dict(res, kind="tool", why="작업에 light: true")
    if c["paths"] and all(gate.in_scope(f, c["paths"]) for f, _, _ in code):
        return dict(res, kind="tool", why=f"코드 {len(code)}개가 모두 배포되지 않는 경로(flow.light.paths)")
    if reviewed:
        return dict(res, why="이미 검토를 받은 작업(보완은 다시 검토한다)")
    if not c["max_lines"]:
        return dict(res, why="flow.light.max_lines: 0")
    if any(a is None for _, a, _ in code):
        return dict(res, why="이진 파일이 바뀌었다: " + ", ".join(f for f, a, _ in code if a is None)[:120])
    names = modules(cfg)
    mods = {next((p for p in f.split("/")[:-1] if p in names), None) for f, _, _ in code}
    if None in mods:
        return dict(res, why="어느 모듈에도 들지 않는 코드(공용·계약·설정·스크립트)를 바꿨다")
    if len(mods) > 1:
        return dict(res, why=f"모듈 {len(mods)}개를 바꿨다({', '.join(sorted(mods))})")
    if res["lines"] > c["max_lines"]:
        return dict(res, why=f"코드 {res['lines']}줄 > flow.light.max_lines {c['max_lines']}")
    return dict(res, kind="small", why=f"모듈 {mods.pop()} 안의 코드 {res['lines']}줄(≤ {c['max_lines']})")


def skips_review(cfg, kind):
    """이 등급이 검토를 건너뛰는가(tool은 light.review: skip일 때만)."""
    return kind in ("docs", "small") or (kind == "tool" and conf(cfg)["review"] == "skip")


def test_cmd(cfg, kind, default):
    """관문에서 돌릴 시험 명령: docs면 없음, tool이면 light.test_cmd(없으면 전체), 그 밖은 전체."""
    if kind == "docs":
        return ""
    if kind == "tool":
        return conf(cfg)["test_cmd"] or default
    return default


def main(argv=None):
    ap = argparse.ArgumentParser(description="가벼운 작업: 지금 작업 브랜치를 어느 등급으로 보는지(아무것도 바꾸지 않는다)")
    ap.add_argument("task"), ap.add_argument("--json", action="store_true"), ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    t = kitlib.all_tasks(repo, cfg)[1].get(a.task)
    if not t:
        print(f"{a.task}: tasks.yaml에 없다", file=sys.stderr)
        return 2
    import approval
    rem = kitlib.git_remote(cfg)
    s, d = approval.tip(repo, rem, str(t.get("branch") or "")), approval.tip(repo, rem, str(t.get("base") or ""))
    if not s or not d:
        print(f"{a.task}: 브랜치가 없다({t.get('branch')} → {t.get('base')})", file=sys.stderr)
        return 2
    r = classify(repo, cfg, t, d, s)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print(f"{a.task}: " + (f"가벼운 작업 — {NAMES[r['kind']]}" if r["kind"] else "가벼운 작업 아님") + f" · {r['why']}"
              + (f" · 검토 {'없음' if skips_review(cfg, r['kind']) else '좁게 한 번'}" if r["kind"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
