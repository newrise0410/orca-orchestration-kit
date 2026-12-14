#!/usr/bin/env python3
"""에이전트 세션이 일을 시작하기 전에 깔리는 문맥(하네스)을 줄인다 — Claude Code 설정으로.

  python3 orchestration/tools/harness.py              # 지금 상태와 끌 것·남길 것(바꾸지 않는다)
  python3 orchestration/tools/harness.py --apply      # 메인 체크아웃의 .claude/settings.local.json에 반영(kit.yaml harness.mode: lean일 때)
  python3 orchestration/tools/harness.py --off        # 이 도구가 넣은 항목만 걷어 낸다(mode: full과 같다)
  python3 orchestration/tools/harness.py --measure    # 첫 호출 문맥을 한 번 잰다(작은 모델로 한 번 호출. 구독 사용량이 조금 든다)

무엇을 끄나(kit.yaml harness.keep에 적은 것은 남긴다):
  플러그인(enabledPlugins: false) · 사용자 스킬과 claude.ai 동기화 스킬(skillOverrides: off) · 사용자 MCP 서버(deniedMcpServers)
  · claude.ai 커넥터(disableClaudeAiConnectors)
끄지 않는 것: 내장 스킬(끄면 시스템 도구의 지연 로딩이 풀려 문맥이 오히려 는다 — 실측), 훅(Orca가 세션 상태를 훅으로 받는다).

범위: 설정 파일은 세션을 가리지 못한다. 이 저장소(와 그 워크트리)에서 이 장비로 여는 **모든** Claude 세션에 적용된다 —
매니저·워커·검토 세션뿐 아니라 마스터와 사람이 직접 여는 세션도. 그 세션에서 쓰는 것은 harness.keep에 적는다.
파일은 커밋되지 않는다(.git/info/exclude). 장비마다 깔린 플러그인이 달라 장비마다 --apply 한다. 다른 에이전트(codex 등)는 다루지 않는다.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

KEEP_SKILLS = ("orchestration", "orca-cli", "orca-orchestration-kit")   # 워커의 ask·worker_done, 마스터의 키트 조작
SETTINGS = ".claude/settings.local.json"


def homes():
    """Claude 설정 폴더들(사용자 단위). 시험: KIT_HARNESS_HOMES(':'로 나눔)."""
    env = os.environ.get("KIT_HARNESS_HOMES")
    if env is not None:
        return [Path(x) for x in env.split(":") if x]
    import usage
    return usage.claude_homes()


def _json(path):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def scan(hs=None):
    """깔려 있는 것 → {plugins, skills, synced, mcp} (이름의 정렬된 목록)."""
    found = {"plugins": set(), "skills": set(), "synced": set(), "mcp": set()}
    for h in hs if hs is not None else homes():
        for k, v in (_json(h / "settings.json").get("enabledPlugins") or {}).items():
            if v:
                found["plugins"].add(str(k))
        sk = h / "skills"
        if sk.is_dir():
            for d in sk.iterdir():
                if d.name.startswith(".") or not d.is_dir():
                    continue
                if d.name == "synced":
                    for b in d.iterdir():
                        if b.is_dir() and not b.name.startswith("."):
                            found["synced"] |= {s.name for s in b.iterdir() if s.is_dir() and not s.name.startswith(".")}
                else:
                    found["skills"].add(d.name)
        for f in (h / ".claude.json", h.parent / ".claude.json" if h.name == ".claude" else None):
            if f:
                found["mcp"] |= {str(k) for k in (_json(f).get("mcpServers") or {})}
    return {k: sorted(v) for k, v in found.items()}


def keep_of(cfg):
    g = lambda k, d=(): [str(x) for x in kitlib.as_list(kitlib.cfg_get(cfg, "harness.keep." + k, list(d)))]
    return {"plugins": g("plugins"), "skills": g("skills", KEEP_SKILLS), "mcp": g("mcp"),
            "connectors": bool(kitlib.cfg_get(cfg, "harness.keep.connectors", False))}


def plan(cfg, found):
    """끌 것 → settings 조각. 플러그인은 '이름' 또는 '이름@마켓' 어느 쪽으로 적어도 남긴다."""
    keep = keep_of(cfg)
    kp = set(keep["plugins"])
    frag = {"enabledPlugins": {p: False for p in found["plugins"] if p not in kp and p.split("@")[0] not in kp},
            "skillOverrides": {}, "deniedMcpServers": [{"serverName": m} for m in found["mcp"] if m not in keep["mcp"]]}
    for s in found["skills"]:
        if s not in keep["skills"]:
            frag["skillOverrides"][s] = "off"
    for s in found["synced"]:          # 동기화 스킬은 이름이 겹치면 'anthropic-skills:<이름>'으로 올라온다 — 둘 다 적는다
        if s not in keep["skills"]:
            frag["skillOverrides"][s] = "off"
            frag["skillOverrides"]["anthropic-skills:" + s] = "off"
    if not keep["connectors"]:
        frag["disableClaudeAiConnectors"] = True
    return {k: v for k, v in frag.items() if v not in ({}, [])}


def record_path(repo):
    gd = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True).stdout.strip()
    if not gd:
        return None
    gd = Path(gd)
    return (gd if gd.is_absolute() else Path(repo) / gd).resolve() / "orca-kit" / "harness.json"


def _merge(cur, mine, prev):
    """cur(지금 파일)에서 prev(지난번에 이 도구가 넣은 것)를 걷고 mine(이번에 넣을 것)을 넣는다.
    사용자가 직접 적은 항목(prev에 없는 키)은 건드리지 않는다 → (새 내용, 실제로 넣은 것)."""
    out, put = dict(cur), {}
    for key in ("enabledPlugins", "skillOverrides"):
        d = dict(out.get(key) or {})
        for k, v in (prev.get(key) or {}).items():
            if d.get(k) == v:
                d.pop(k)
        for k, v in (mine.get(key) or {}).items():
            if k not in d:
                d[k] = v
                put.setdefault(key, {})[k] = v
        if d:
            out[key] = d
        else:
            out.pop(key, None)
    name = lambda x: x.get("serverName") if isinstance(x, dict) else None
    was = {name(x) for x in prev.get("deniedMcpServers") or []}
    lst = [x for x in out.get("deniedMcpServers") or [] if name(x) not in was]
    for x in mine.get("deniedMcpServers") or []:
        if name(x) not in {name(y) for y in lst}:
            lst.append(x)
            put.setdefault("deniedMcpServers", []).append(x)
    if lst:
        out["deniedMcpServers"] = lst
    else:
        out.pop("deniedMcpServers", None)
    key = "disableClaudeAiConnectors"
    if prev.get(key) is not None and out.get(key) == prev.get(key):
        out.pop(key)
    if mine.get(key) is not None and key not in out:
        out[key] = put[key] = mine[key]
    return out, put


def apply(repo, cfg, off=False, hs=None):
    """메인 체크아웃의 settings.local.json에 반영 → (rc, 줄들). mode: full이거나 off면 넣은 것만 걷는다."""
    root = kitlib.main_repo_root(repo) or repo
    rec = record_path(root)
    if rec is None:
        return 1, ["git 저장소가 아니다"]
    f = Path(root) / SETTINGS
    cur = {}
    if f.is_file():
        try:
            cur = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            return 1, [f"{SETTINGS}을 읽지 못했다(JSON 오류: {e}) → 고친 뒤 다시. 바꾸지 않았다"]
        if not isinstance(cur, dict):
            return 1, [f"{SETTINGS}의 맨 위가 객체가 아니다. 바꾸지 않았다"]
    state = _json(rec)
    prev = state.get("put") or {}
    mode = str(kitlib.cfg_get(cfg, "harness.mode", "lean") or "lean").lower()
    lean = mode == "lean" and not off
    found = scan(hs) if lean else {}
    new, put = _merge(cur, plan(cfg, found) if lean else {}, prev)
    if new != cur:
        if new:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif f.is_file():
            f.unlink()
    rec.parent.mkdir(parents=True, exist_ok=True)
    state.update({"put": put, "mode": "lean" if lean else "full", "ts": int(time.time())})
    rec.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    _exclude(root)
    if not lean:
        return 0, [f"하네스: full — 이 도구가 넣은 항목을 걷었다({SETTINGS})" if prev else "하네스: full — 넣은 것이 없다"]
    n = lambda k: len(put.get(k) or {})
    lines = [f"하네스: lean — 플러그인 {n('enabledPlugins')} · 스킬 {n('skillOverrides')} · MCP 서버 {n('deniedMcpServers')}개를 끄고"
             + (" claude.ai 커넥터도 껐다" if put.get("disableClaudeAiConnectors") else "") + f" ({SETTINGS}, 커밋되지 않는다)",
             "  이 저장소와 워크트리에서 이 장비로 여는 모든 Claude 세션에 적용된다(마스터·직접 여는 세션 포함). 새로 뜨는 세션부터다. "
             "남길 것은 kit.yaml harness.keep, 끄려면 harness.mode: full 뒤 다시 --apply"]
    return 0, lines


def _exclude(root):
    """settings.local.json이 커밋되지 않게 한다(추적 파일을 바꾸지 않고 .git/info/exclude에)."""
    gd = record_path(root)
    if gd is None:
        return
    ex = gd.parent.parent / "info" / "exclude"
    try:
        text = ex.read_text(encoding="utf-8") if ex.is_file() else ""
        if SETTINGS not in text.split("\n"):
            ex.parent.mkdir(parents=True, exist_ok=True)
            ex.write_text(text + ("" if text.endswith("\n") or not text else "\n") + SETTINGS + "\n", encoding="utf-8")
    except OSError:
        pass


def measure(repo):
    """첫 호출 문맥(토큰)을 한 번 잰다 → (값 | None, 설명). 시험: KIT_HARNESS_MEASURE_CMD(JSON을 찍는 명령)."""
    cmd = os.environ.get("KIT_HARNESS_MEASURE_CMD")
    argv = ["bash", "-c", cmd] if cmd else ["claude", "-p", "reply ok", "--model", "haiku", "--output-format", "json"]
    try:
        p = subprocess.run(argv, cwd=str(repo), capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        u = (json.loads(p.stdout) or {}).get("usage") or {}
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return None, f"재지 못했다({type(e).__name__}): claude 명령이 없거나 로그인이 필요하다"
    n = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return (n, "") if n else (None, "재지 못했다: 응답에 usage가 없다")


def show(repo, cfg):
    root = kitlib.main_repo_root(repo) or repo
    found, keep = scan(), keep_of(cfg)
    frag = plan(cfg, found)
    state = _json(record_path(root)) if record_path(root) else {}
    mode = str(kitlib.cfg_get(cfg, "harness.mode", "lean") or "lean").lower()
    clip = lambda xs, n=8: ", ".join(xs[:n]) + (f" … 외 {len(xs) - n}" if len(xs) > n else "") if xs else "-"
    out = [f"하네스 설정: {mode} · 지금 적용된 것: {state.get('mode') or '없음'}"
           + (f" ({time.strftime('%m-%d %H:%M', time.localtime(state['ts']))})" if state.get("ts") else ""),
           f"- 끌 플러그인 {len(frag.get('enabledPlugins') or {})}: {clip(sorted(frag.get('enabledPlugins') or {}))}",
           f"- 끌 스킬 {len(frag.get('skillOverrides') or {})}: {clip(sorted(k for k in frag.get('skillOverrides') or {} if ':' not in k))}",
           f"- 끌 MCP 서버 {len(frag.get('deniedMcpServers') or [])}: {clip([x['serverName'] for x in frag.get('deniedMcpServers') or []])}",
           f"- claude.ai 커넥터: {'남김' if keep['connectors'] else '끔'}",
           f"- 남기는 것(harness.keep): 스킬 {clip(keep['skills'])} · 플러그인 {clip(keep['plugins'])} · MCP {clip(keep['mcp'])}"]
    m = state.get("measured") or {}
    if m:
        out.append("- 첫 호출 문맥 실측: " + " → ".join(f"{v.get('mode')} {v.get('tokens', 0) / 1000:.1f}k" for v in m.get("log", [])[-3:]))
    if state.get("mode") != mode:
        out.append("→ python3 orchestration/tools/harness.py --apply")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="에이전트 세션의 깔린 문맥(하네스) 줄이기")
    ap.add_argument("--apply", action="store_true"), ap.add_argument("--off", action="store_true")
    ap.add_argument("--measure", action="store_true", help="첫 호출 문맥을 잰다(--apply와 같이 주면 적용 전후)")
    ap.add_argument("--json", action="store_true"), ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    root = kitlib.main_repo_root(repo) or repo
    rec = record_path(root)

    def note_measure(label):
        n, why = measure(root)
        if n is None:
            print(f"  {label}: {why}")
            return None
        st = _json(rec)
        log = ((st.get("measured") or {}).get("log") or [])[-9:] + [{"mode": label, "tokens": n, "ts": int(time.time())}]
        st["measured"] = {"log": log}
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  첫 호출 문맥({label}): {n / 1000:.1f}k")
        return n

    if a.json:
        print(json.dumps({"found": scan(), "plan": plan(cfg, scan()), "state": _json(rec) if rec else {}}, ensure_ascii=False, indent=1))
        return 0
    if a.apply or a.off:
        before = note_measure("적용 전") if a.measure else None
        rc, lines = apply(repo, cfg, off=a.off)
        print("\n".join(lines))
        if a.measure and rc == 0:
            after = note_measure((_json(rec).get("mode") or "?"))
            if before and after:
                print(f"  → {(before - after) / 1000:.1f}k 줄었다({(before - after) / before * 100:.0f}%)" if before >= after else f"  → {(after - before) / 1000:.1f}k 늘었다")
        return rc
    if a.measure:
        note_measure((_json(rec).get("mode") if rec else None) or "지금")
        return 0
    print("\n".join(show(repo, cfg)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
