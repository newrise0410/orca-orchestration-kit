#!/usr/bin/env python3
"""에이전트 세션이 일을 시작하기 전에 깔리는 문맥(하네스)을 줄인다 — Claude Code 설정으로.

  python3 orchestration/tools/harness.py              # 지금 상태와 끌 것·남길 것(바꾸지 않는다)
  python3 orchestration/tools/harness.py --keep 'a,b'  # 결정: 이것만 남기고 나머지는 끈다(--keep none = 모두 끈다) → kit.yaml harness.keep에 적고 바로 적용
  python3 orchestration/tools/harness.py --apply      # 메인 체크아웃의 .claude/settings.local.json에 반영(kit.yaml harness.mode: lean일 때. 결정된 것만)
  python3 orchestration/tools/harness.py --off        # 이 도구가 넣은 항목만 걷어 낸다(mode: full과 같다)
  python3 orchestration/tools/harness.py --measure    # 첫 호출 문맥을 한 번 잰다(작은 모델로 한 번 호출. 구독 사용량이 조금 든다)

결정이 먼저다: 설치가 알아서 끄지 않는다. 마스터가 끌 후보(설명 · 이 저장소의 세션이 최근에 실제로 쓴 횟수)를 보고 남길 것을 정해
  --keep으로 적은 뒤에야 켜진다. 그 뒤에 새로 깔린 플러그인·스킬·MCP도 결정하기 전에는 끄지 않는다. 결정은 장비마다(공용 git 폴더) 남는다.

무엇을 끄나(kit.yaml harness.keep에 적은 것은 남긴다):
  플러그인(enabledPlugins: false) · 사용자 스킬과 claude.ai 동기화 스킬(skillOverrides: off) · 사용자 MCP 서버(deniedMcpServers)
  · claude.ai 커넥터(disableClaudeAiConnectors)
끄지 않는 것: 내장 스킬(끄면 시스템 도구의 지연 로딩이 풀려 문맥이 오히려 는다 — 실측), 훅(Orca가 세션 상태를 훅으로 받는다).
훅이 넣는 글: 설정으로는 사용자 훅을 저장소별로 뺄 수 없다. 그 훅의 주인이 주는 끄기 표식을 쓴다(아는 것: ai-memory →
  메인 체크아웃과 워크트리 부모 폴더의 .ai-memory.toml에 '세션 시작 때 넣지 않음'. 수집은 그대로 둔다). 남기려면 harness.keep.hooks.
매니저 지킴이(harness.guard: warn 기본 | block | off): 매니저 세션이 소스·시험 로그·보고서 전문을 직접 읽으려 하면 대신 쓸 명령을
  알린다(tools/guard.py, PreToolUse 훅). 매니저가 아닌 세션에서는 아무것도 하지 않는다.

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
GUARD_MARK = "orchestration/tools/guard.py"
# 세션 시작 때 문맥에 글을 넣는 훅의 주인과 그 끄기 표식. detect: 사용자 설정의 훅 명령에 이 글자가 있으면 깔린 것으로 본다.
# 표식은 '넣지 않음'만 적는다 — 수집(capture)은 건드리지 않는다. Orca의 에이전트 훅은 여기에 올리지 않는다(끄면 세션 상태 보고가 끊긴다)
PROVIDERS = {
    "ai-memory": {"detect": "ai-memory", "file": ".ai-memory.toml",
                  "body": "# orca-kit harness: no context injection for agent sessions here (capture stays on). Remove via harness.keep.hooks: [ai-memory]\n"
                          "[profile]\nconsume = false\ncontribute = false\n\n[briefing]\ninject_on_session_start = false\n",
                  "ok": re.compile(r"inject_on_session_start\s*=\s*false")},
}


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
    return {"plugins": g("plugins"), "skills": g("skills", KEEP_SKILLS), "mcp": g("mcp"), "hooks": g("hooks"),
            "connectors": bool(kitlib.cfg_get(cfg, "harness.keep.connectors", False))}


def guard_mode(cfg):
    v = kitlib.cfg_get(cfg, "harness.guard", "warn")
    v = "off" if v is False else str(v or "warn").strip().lower()
    return v if v in ("warn", "block", "off") else "warn"


def hook_providers(hs=None):
    """사용자 설정의 훅 명령에서 아는 주인을 찾는다 → 이름의 정렬된 목록."""
    out = set()
    for h in hs if hs is not None else homes():
        blob = json.dumps(_json(h / "settings.json").get("hooks") or {}, ensure_ascii=False)
        out |= {name for name, p in PROVIDERS.items() if p["detect"] in blob}
    return sorted(out)


def marker_dirs(root):
    """끄기 표식을 둘 폴더: 메인 체크아웃 + 이 저장소의 워크트리만 들어 있는 부모 폴더(다른 저장소와 함께 쓰는 폴더에는 두지 않는다)."""
    root = Path(root).resolve()
    out = [root]
    common = record_path(root)
    common = common.parent.parent if common else None
    p = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"], capture_output=True, text=True)
    parents = []
    for ln in p.stdout.splitlines():
        if ln.startswith("worktree "):
            w = Path(ln[9:].strip())
            if w.resolve() != root and w.parent not in parents:
                parents.append(w.parent)
    home = Path.home().resolve()
    for d in parents:
        try:
            dr = d.resolve()
            if dr in (home, Path("/")) or not dr.is_dir() or str(home).startswith(str(dr) + os.sep):   # 홈과 그 위는 건드리지 않는다
                continue
            mine = True
            for c in dr.iterdir():
                g = c / ".git"
                if not g.exists():
                    continue
                cd = subprocess.run(["git", "-C", str(c), "rev-parse", "--git-common-dir"], capture_output=True, text=True).stdout.strip()
                cd = (Path(cd) if Path(cd).is_absolute() else c / cd).resolve() if cd else None
                if cd != common:
                    mine = False
                    break
            if mine:
                out.append(dr)
        except OSError:
            continue
    return out


# ───────────────────────── 결정(무엇을 남길지)
KINDS = {"plugin": "플러그인", "skill": "스킬", "mcp": "MCP 서버", "hook": "시작 훅", "connectors": "커넥터"}
KEEP_KEY = {"plugin": "plugins", "skill": "skills", "mcp": "mcp", "hook": "hooks"}
CONNECTORS = "connectors"


def off_items(cfg, found, hs=None, own=None):
    """keep에 없어 끌 대상인 것 → 'plugin:a@m' · 'skill:foo' · 'mcp:mem' · 'hook:ai-memory' · 'connectors'의 정렬된 목록.
    own: 지금 설정 파일에서 이 도구가 넣지 않은 내용. 사용자가 거기 직접 적은 것은 이미 정한 것이라 뺀다."""
    keep, own = keep_of(cfg), own or {}
    kp = set(keep["plugins"])
    denied = {x.get("serverName") for x in own.get("deniedMcpServers") or [] if isinstance(x, dict)}
    out = {f"plugin:{p}" for p in found["plugins"] if p not in kp and p.split("@")[0] not in kp and p not in (own.get("enabledPlugins") or {})}
    out |= {f"skill:{s}" for s in found["skills"] + found["synced"] if s not in keep["skills"] and s not in (own.get("skillOverrides") or {})}
    out |= {f"mcp:{m}" for m in found["mcp"] if m not in keep["mcp"] and m not in denied}
    out |= {f"hook:{h}" for h in hook_providers(hs) if h not in keep["hooks"]}
    if not keep["connectors"] and "disableClaudeAiConnectors" not in own:
        out.add(CONNECTORS)
    return sorted(out)


def decided_of(state):
    """끄기로(또는 남기기로) 정한 것의 집합. 결정 기록이 생기기 전에 lean을 켠 설치본은 지금 꺼 둔 것을 정한 것으로 본다(다시 켜지 않는다)."""
    if isinstance(state.get("decided"), list):
        return {str(x) for x in state["decided"]}
    if state.get("mode") != "lean":
        return set()
    put = state.get("put") or {}
    out = {f"plugin:{p}" for p in put.get("enabledPlugins") or {}} | {f"skill:{s}" for s in put.get("skillOverrides") or {} if ":" not in s}
    out |= {f"mcp:{x.get('serverName')}" for x in put.get("deniedMcpServers") or [] if isinstance(x, dict)}
    return out | {f"hook:{h}" for h in PROVIDERS} | {CONNECTORS}


def pending(root, cfg, state=None, hs=None):
    """아직 정하지 않은 끌 후보(lean이 아니면 빈 목록)."""
    if str(kitlib.cfg_get(cfg, "harness.mode", "lean") or "lean").lower() != "lean":
        return []
    if state is None:
        rec = record_path(root)
        state = _json(rec) if rec else {}
    own, _ = _merge(_json(Path(root) / SETTINGS), {}, state.get("put") or {})
    done = decided_of(state)
    return [x for x in off_items(cfg, scan(hs), hs, own) if x not in done]


def _desc(md):
    """SKILL.md 머리의 description 한 줄."""
    try:
        head = Path(md).read_text(encoding="utf-8", errors="replace")[:6000]
    except OSError:
        return ""
    m = re.search(r"^description:[ \t]*(?:[>|][-+]?[ \t]*\n)?[ \t]*(.+)$", head, re.M)
    return m.group(1).strip().strip("\"'") if m else ""


def describe(hs=None):
    """끌 후보의 설명 → {항목: 한 줄}. 못 찾으면 빠진다."""
    out = {}
    for h in hs if hs is not None else homes():
        sk = h / "skills"
        for md in list(sk.glob("*/SKILL.md")) + list(sk.glob("synced/*/*/SKILL.md")):
            out.setdefault(f"skill:{md.parent.name}", _desc(md))
        for p, rows in (_json(h / "plugins" / "installed_plugins.json").get("plugins") or {}).items():
            for r in rows if isinstance(rows, list) else [rows]:
                d = _json(Path(str((r or {}).get("installPath") or "/nonexistent")) / ".claude-plugin" / "plugin.json") if isinstance(r, dict) else {}
                if d.get("description"):
                    out.setdefault(f"plugin:{p}", str(d["description"]))
    out[CONNECTORS] = "claude.ai에 연결한 서비스(메일·일정·문서 등)의 도구"
    out["hook:ai-memory"] = "세션 시작 때 넣는 프로필·브리핑 글(수집은 그대로 둔다)"
    return {k: re.sub(r"\s+", " ", v) for k, v in out.items() if v}


USE_RX = re.compile(rb'"type":\s*"tool_use"[^{}]{0,200}?"name":\s*"(mcp__[^"]+|Skill|Agent|Task)"(?:,\s*"input":\s*\{([^{}]{0,4000}))?')
ARG_RX = re.compile(rb'"(?:skill|subagent_type)":\s*"([^"\\]+)"')
CMD_RX = re.compile(rb"<command-name>/?([\w:.@-]+)</command-name>")


def recent_use(root, days=14, cap_mb=300):
    """이 저장소와 워크트리의 Claude 세션이 실제로 부른 것 → (Counter{항목의 이름꼴: 횟수}, 본 기록 수, 다 봤는가).
    이름꼴: 'plugin:<이름>' · 'skill:<이름>' · 'mcp:<서버>' · 'connectors'. 기록은 새것부터 cap_mb까지만 읽는다."""
    from collections import Counter
    c, files = Counter(), []
    try:
        import usage
        since, seen = time.time() - days * 86400, set()
        me = usage.slug(Path(root).resolve())
        pats = [me] + [usage.slug(d) + "-*" for d in marker_dirs(root)[1:]]   # 지운 워크트리의 기록도 본다(부모 폴더 이름으로)
        for h in homes():
            for pat in pats:
                for f in (h / "projects").glob(pat + "/*.jsonl"):
                    r = os.path.realpath(f)
                    if r not in seen and f.stat().st_mtime >= since:
                        seen.add(r)
                        files.append((f.stat().st_mtime, f.stat().st_size, f))
    except Exception:  # noqa: BLE001
        return c, 0, False
    left, n = cap_mb * 1024 * 1024, 0

    def named(s):
        if s.startswith("anthropic-skills:"):
            c["skill:" + s.split(":", 1)[1]] += 1
        elif ":" in s:
            c["plugin:" + s.split(":", 1)[0]] += 1
        else:
            c["skill:" + s] += 1

    for _, size, f in sorted(files, key=lambda x: -x[0]):
        if size > left:
            break
        left -= size
        n += 1
        try:
            with open(f, "rb") as fh:
                for ln in fh:
                    for m in USE_RX.finditer(ln):
                        t = m.group(1).decode("utf-8", "replace")
                        if t.startswith("mcp__"):
                            srv = t[5:].split("__")[0]
                            if srv.startswith("claude_ai_"):
                                c[CONNECTORS] += 1
                            elif srv.startswith("plugin_"):
                                c["plugin:" + srv[7:].split("_")[0]] += 1
                            else:
                                c["mcp:" + srv] += 1
                        else:
                            a = ARG_RX.search(m.group(2) or b"")
                            s = a.group(1).decode("utf-8", "replace") if a else ""
                            if s and (t == "Skill" or ":" in s):
                                named(s)
                    for m in CMD_RX.finditer(ln):
                        named(m.group(1).decode("utf-8", "replace"))
        except OSError:
            continue
    return c, n, n == len(files)


def used(item, c):
    if item.startswith("plugin:"):
        return c.get(item.split("@")[0], 0)
    if item.startswith("mcp:"):          # 도구 이름에서는 글자·숫자·_·- 말고는 _로 바뀐다
        return c.get("mcp:" + re.sub(r"[^A-Za-z0-9_-]", "_", item[4:]), 0)
    return c.get(item, 0)


def ask_lines(root, cfg, items, first, hs=None):
    """마스터가 판단할 목록."""
    c, n, full = recent_use(root)
    desc = describe(hs)
    out = [(f"하네스: 결정 전 — 아직 아무것도 끄지 않았다. 끌 후보 {len(items)}개 가운데 남길 것을 마스터가 정한다" if first
            else f"하네스: 새로 생긴 끌 후보 {len(items)}개 — 정하기 전에는 끄지 않는다. 남길 것을 마스터가 정한다"),
           f"  쓴 횟수 = 최근 14일 이 저장소의 Claude 세션 기록 {n}개" + ("" if full else "(기록이 커서 새것부터 일부만)") + " · 사용한 적이 없어도 앞으로의 작업에 필요하면 남긴다"]
    for k in KINDS:
        xs = [x for x in items if x.split(":")[0] == k]
        for x in sorted(xs, key=lambda x: (-used(x, c), x)):
            d = desc.get(x, "")
            u = used(x, c)
            out.append(f"  - {x}" + (f" · {u}회" if u else "") + (f" — {d[:90]}{'…' if len(d) > 90 else ''}" if d else ""))
    out += ["  판단 기준: 이 저장소의 남은 작업(tasks.yaml)과 마스터·매니저·워커·검토, 사용자가 여기서 직접 여는 세션에 필요한가. 설정은 세션을 가리지 못한다",
            "  → python3 orchestration/tools/harness.py --keep '<남길 것,…>'   (예: --keep 'plugin:a,mcp:b,connectors' · 모두 끄기: --keep none · 줄이지 않기: kit.yaml harness.mode: full)"]
    return out


def decide(root, cfg, spec, hs=None, config=None):
    """남길 것을 kit.yaml harness.keep에 더하고 지금 후보를 모두 '정함'으로 적는다 → (rc, 줄들, 새 cfg). 모르는 이름이 하나라도 있으면 아무것도 바꾸지 않는다."""
    rec = record_path(root)
    if rec is None:
        return 1, ["git 저장소가 아니다"], cfg
    names = [x.strip() for x in str(spec).split(",") if x.strip()]
    if not names:
        return 2, ["--keep: 남길 것을 적는다(모두 끄려면 --keep none)"], cfg
    if names == ["none"]:
        names = []
    found = scan(hs)
    have = ([f"plugin:{x}" for x in found["plugins"]] + sorted({f"skill:{x}" for x in found["skills"] + found["synced"]})
            + [f"mcp:{x}" for x in found["mcp"]] + [f"hook:{x}" for x in hook_providers(hs)] + [CONNECTORS])
    keep, bad = [], []
    for s in names:
        hit = [x for x in have if s in (x, x.split("@")[0]) or (":" not in s and s in (x.split(":", 1)[-1], x.split(":", 1)[-1].split("@")[0]))]
        if len(hit) == 1:
            keep.append(hit[0])
        else:
            bad.append(f"{s}: " + (f"여럿과 맞는다({', '.join(hit)}) — 종류까지 적는다" if hit else "깔려 있지 않다"))
    if bad:
        return 2, ["--keep: 바꾸지 않았다"] + [f"  {b}" for b in bad], cfg
    cur, ch = keep_of(cfg), []
    for kind, key in KEEP_KEY.items():
        add = [x.split(":", 1)[1] for x in keep if x.startswith(kind + ":")]
        add = [a for a in add if a not in cur[key] and a.split("@")[0] not in (cur[key] if kind == "plugin" else [])]
        if add:
            ch.append((["harness", "keep", key], cur[key] + add))
    if CONNECTORS in keep and not cur["connectors"]:
        ch.append((["harness", "keep", "connectors"], True))
    if ch:
        import setup
        p = Path(config) if config else Path(root) / kitlib.CONFIG_REL
        setup.edit_file(p, ch, False)
        cfg = kitlib.load_config(root, config)
    state = _json(rec)
    state["decided"] = sorted(decided_of(state) | set(have))
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0, ["하네스 결정: 남김 " + (", ".join(keep) or "없음(기본으로 남기는 것만)")
               + (f" → {kitlib.CONFIG_REL} harness.keep에 적었다(커밋은 매니저가 한다)" if ch else "")], cfg


def apply_markers(root, cfg, state, lean, hs=None):
    """아는 훅 주인의 끄기 표식을 쓴다/걷는다 → 줄들. 이 도구가 만든 파일만 지운다(있던 파일은 건드리지 않는다)."""
    lines, made = [], dict(state.get("markers") or {})
    keep = set(keep_of(cfg)["hooks"])
    done = decided_of(state)
    want = [n for n in (hook_providers(hs) if lean else []) if n not in keep and f"hook:{n}" in done]
    dirs = marker_dirs(root) if (want or made) else []
    for path, name in list(made.items()):          # 걷기: 더는 원하지 않거나 폴더가 대상에서 빠진 것
        f, p = Path(path), PROVIDERS.get(name)
        if name in want and f.parent in dirs:
            continue
        try:
            if p and f.is_file() and f.read_text(encoding="utf-8") == p["body"]:
                f.unlink()
        except OSError:
            pass
        made.pop(path, None)
    for name in want:
        p = PROVIDERS[name]
        n_new, n_have, n_other = 0, 0, []
        for d in dirs:
            f = d / p["file"]
            try:
                if f.is_file():
                    if str(f) in made or p["ok"].search(f.read_text(encoding="utf-8", errors="replace")):
                        n_have += 1
                    else:
                        n_other.append(str(f))
                    continue
                f.write_text(p["body"], encoding="utf-8")
                made[str(f)] = name
                n_new += 1
            except OSError:
                continue
        _exclude(root, p["file"])
        lines.append(f"  훅 주입 끔({name}): 표식 {p['file']} {n_new}곳에 새로 씀 · {n_have}곳은 이미 있음(세션 시작 때 넣는 글만 끈다. 수집은 그대로) — 남기려면 harness.keep.hooks: [{name}]")
        if n_other:
            lines.append(f"  {name}: 이미 있는 표식에 끄기 설정이 없다(손으로 더한다: [briefing] inject_on_session_start = false) — {', '.join(n_other[:3])}")
    state["markers"] = made
    return lines


def _guard_entry(root, mode):
    tool = Path(root) / GUARD_MARK   # 경로는 늘 '/'로 적는다: Windows에서 '\\'로 적으면 표식(GUARD_MARK)과 달라 실행마다 항목이 하나씩 늘었다
    return {"matcher": "Bash|Read|Write|Edit", "hooks": [{"type": "command", "command": f"python3 {json.dumps(tool.as_posix())} --mode {mode}", "timeout": 5}]}


def _is_guard(cmd):
    return GUARD_MARK in str(cmd).replace("\\", "/").replace("//", "/")


def _merge_guard(cur, entry):
    """settings의 hooks.PreToolUse에서 이 도구의 지킴이 항목만 갈아 끼운다(다른 훅은 그대로)."""
    out = dict(cur)
    hooks = dict(out.get("hooks") or {})
    lst = [e for e in hooks.get("PreToolUse") or []
           if not (isinstance(e, dict) and any(_is_guard((h or {}).get("command", "")) for h in e.get("hooks") or [] if isinstance(h, dict)))]
    if entry:
        lst.append(entry)
    if lst:
        hooks["PreToolUse"] = lst
    else:
        hooks.pop("PreToolUse", None)
    if hooks:
        out["hooks"] = hooks
    else:
        out.pop("hooks", None)
    return out


def settled(found, done):
    """깔린 것 가운데 정한 것만 → scan()과 같은 꼴."""
    kind = {"plugins": "plugin:", "skills": "skill:", "synced": "skill:", "mcp": "mcp:"}
    return {k: [x for x in v if kind[k] + x in done] for k, v in found.items()}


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
    """메인 체크아웃의 settings.local.json에 반영 → (rc, 줄들). mode: full이거나 off면 넣은 것만 걷는다.
    lean은 마스터가 남길 것을 정한 뒤에만 켠다: 한 번도 정하지 않았으면 아무것도 바꾸지 않고 후보를 보인다(rc 3).
    켠 뒤에 새로 생긴 후보는 그대로 두고 알린다."""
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
    done = decided_of(state)
    wait = pending(root, cfg, state, hs) if lean else []
    if wait and not done:
        return 3, ask_lines(root, cfg, wait, True, hs)
    frag = plan(cfg, settled(scan(hs), done)) if lean else {}
    if CONNECTORS not in done:
        frag.pop("disableClaudeAiConnectors", None)
    new, put = _merge(cur, frag, prev)
    gm = guard_mode(cfg) if lean and (Path(root) / GUARD_MARK).is_file() else "off"
    new = _merge_guard(new, _guard_entry(root, gm) if gm != "off" else None)
    if new != cur:
        if new:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        elif f.is_file():
            f.unlink()
    rec.parent.mkdir(parents=True, exist_ok=True)
    mlines = apply_markers(root, cfg, state, lean, hs)
    if lean:
        state["decided"] = sorted(done)
    state.update({"put": put, "mode": "lean" if lean else "full", "ts": int(time.time()), "guard": gm})
    rec.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    _exclude(root)
    if not lean:
        return 0, [f"하네스: full — 이 도구가 넣은 항목을 걷었다({SETTINGS})" if prev else "하네스: full — 넣은 것이 없다"]
    n = lambda k: len(put.get(k) or {})
    lines = [f"하네스: lean — 플러그인 {n('enabledPlugins')} · 스킬 {n('skillOverrides')} · MCP 서버 {n('deniedMcpServers')}개를 끄고"
             + (" claude.ai 커넥터도 껐다" if put.get("disableClaudeAiConnectors") else "") + f" ({SETTINGS}, 커밋되지 않는다)",
             "  이 저장소와 워크트리에서 이 장비로 여는 모든 Claude 세션에 적용된다(마스터·직접 여는 세션 포함). 새로 뜨는 세션부터다. "
             "더 남기려면 harness.py --keep '<이름,…>', 전부 되돌리려면 harness.mode: full 뒤 다시 --apply"]
    if gm != "off":
        lines.append(f"  매니저 지킴이: {gm} — 매니저 세션이 소스·시험 로그·보고서 전문을 직접 읽으려 하면 "
                     + ("막는다" if gm == "block" else "대신 쓸 명령을 알린다") + "(다른 세션에는 아무것도 하지 않는다. 끄려면 harness.guard: off)")
    return 0, lines + mlines + (ask_lines(root, cfg, wait, False, hs) if wait else [])


def ensure_markers(repo, cfg):
    """새 워크트리 부모 폴더가 생겼을 수 있다(투입 뒤): 끄기 표식만 다시 맞춘다. 조용히, 실패해도 그만."""
    try:
        root = kitlib.main_repo_root(repo) or repo
        rec = record_path(root)
        state = _json(rec) if rec else {}
        if not rec or state.get("mode") != "lean":
            return
        before = dict(state.get("markers") or {})
        apply_markers(root, cfg, state, True)
        if state.get("markers") != before:
            rec.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _exclude(root, name=SETTINGS):
    """이 도구가 쓰는 파일이 커밋되지 않게 한다(추적 파일을 바꾸지 않고 .git/info/exclude에). 이미 추적 중인 파일이면 두지 않는다."""
    gd = record_path(root)
    if gd is None:
        return
    if name != SETTINGS and subprocess.run(["git", "-C", str(root), "ls-files", "--error-unmatch", name], capture_output=True).returncode == 0:
        return
    ex = gd.parent.parent / "info" / "exclude"
    try:
        text = ex.read_text(encoding="utf-8") if ex.is_file() else ""
        if name not in text.split("\n"):
            ex.parent.mkdir(parents=True, exist_ok=True)
            ex.write_text(text + ("" if text.endswith("\n") or not text else "\n") + name + "\n", encoding="utf-8")
    except OSError:
        pass


def measure(repo):
    """첫 호출 문맥(토큰)을 한 번 잰다 → (값 | None, 설명). 시험: KIT_HARNESS_MEASURE_CMD(JSON을 찍는 명령)."""
    cmd = os.environ.get("KIT_HARNESS_MEASURE_CMD")
    argv = ["bash", "-c", cmd] if cmd else ["claude", "-p", "reply ok", "--model", "haiku", "--output-format", "json"]
    try:
        p = subprocess.run(argv, cwd=str(repo), capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
        d = json.loads(p.stdout) or {}
        u = d.get("usage") or {}
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return None, f"재지 못했다({type(e).__name__}): claude 명령이 없거나 로그인이 필요하다"
    n = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return (n, hook_chars(str(d.get("session_id") or ""))) if n else (None, "재지 못했다: 응답에 usage가 없다")


def hook_chars(sid):
    """방금 잰 세션에서 시작 훅이 문맥에 넣은 글 → '훅 주입 N자(주인 …)' | ''. 세션 기록을 못 찾으면 ''."""
    if not sid or not re.fullmatch(r"[0-9A-Za-z-]{8,64}", sid):
        return ""
    try:
        import usage
        for h in homes():
            for f in (h / "projects").glob(f"*/{sid}.jsonl"):
                tot, by = usage.hook_injection(f)
                return f"세션 시작 때 훅이 넣은 글 {tot}자" + (f"({', '.join(f'{k} {v}' for k, v in sorted(by.items(), key=lambda x: -x[1])[:3])})" if by else "")
    except Exception:  # noqa: BLE001
        pass
    return ""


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
           f"- 남기는 것(harness.keep): 스킬 {clip(keep['skills'])} · 플러그인 {clip(keep['plugins'])} · MCP {clip(keep['mcp'])}",
           f"- 훅 주입(세션 시작 때 글을 넣는 훅): 깔린 것 {clip(hook_providers())} · 끄기 표식 {len(state.get('markers') or {})}곳"
           + (f" · 남김(keep.hooks) {clip(keep['hooks'])}" if keep["hooks"] else ""),
           f"- 매니저 지킴이(harness.guard): {guard_mode(cfg)}" + (f" · 지금 적용 {state.get('guard')}" if state.get("guard") else "")]
    m = state.get("measured") or {}
    if m:
        out.append("- 첫 호출 문맥 실측: " + " → ".join(f"{v.get('mode')} {v.get('tokens', 0) / 1000:.1f}k" for v in m.get("log", [])[-3:]))
    wait = pending(root, cfg, state)
    if wait:
        out += ask_lines(root, cfg, wait, not decided_of(state))
    elif state.get("mode") != mode:
        out.append("→ python3 orchestration/tools/harness.py --apply")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="에이전트 세션의 깔린 문맥(하네스) 줄이기")
    ap.add_argument("--apply", action="store_true"), ap.add_argument("--off", action="store_true")
    ap.add_argument("--keep", metavar="이름,…", help="남길 것을 정하고 적용한다(none: 모두 끈다)")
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
        hook = why
        st = _json(rec)
        log = ((st.get("measured") or {}).get("log") or [])[-9:] + [{"mode": label, "tokens": n, "ts": int(time.time())}]
        st["measured"] = {"log": log}
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  첫 호출 문맥({label}): {n / 1000:.1f}k" + (f" · {hook}" if hook else ""))
        return n

    if a.json:
        print(json.dumps({"found": scan(), "plan": plan(cfg, scan()), "pending": pending(root, cfg), "state": _json(rec) if rec else {}}, ensure_ascii=False, indent=1))
        return 0
    if a.keep is not None:
        if a.off:
            ap.error("--keep과 --off는 함께 쓰지 않는다")
        cfg = kitlib.load_config(root, a.config)   # 워크트리에서 불러도 메인 체크아웃의 kit.yaml을 고친다
        rc, lines, cfg = decide(root, cfg, a.keep, config=a.config)
        print("\n".join(lines))
        if rc:
            return rc
    if a.apply or a.off or a.keep is not None:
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
