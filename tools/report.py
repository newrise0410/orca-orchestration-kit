#!/usr/bin/env python3
"""보고서 머리 칸(L1) · 앵커(L2) · 작업 상태 카드 — 에이전트끼리 주고받는 요약의 단일 원천.

층:  L0 작업 상태 한 줄(현황·메일 제목) → L1 보고서 머리 칸 / 작업 카드(평소에 읽는 것은 여기까지)
     → L2 앵커 절(`<ID>#H2`, `<ID>#G3`: 지적 하나·보장 하나) → L3 원시 로그·증적 파일

머리 칸은 보고서 맨 위의 YAML 구역이다(영문 키, 값은 짧게). 요약을 따로 한 번 더 쓰지 않는다 — digest.py와 카드가 이 칸을 읽는다.

    ---
    kit_report: 1
    id: R-API-001-RV-r2          # 구현·보완은 작업 ID, 검토는 검토 ID
    kind: review                 # impl | retry | review | integration
    verdict: block               # 구현: pass | partial | fail      검토: pass | block
    commit: 1a2b3c4              # 이 보고가 가리키는 커밋(검토는 target에 본 커밋)
    target: 9f8e7d6
    findings:                    # 지적 전부(없으면 []). 본문에 같은 ID의 '### H1 …' 절을 둔다
      - {id: H1, sev: H, family: allowlist, at: "src/a.py:120", one: "rejects unknown keys only on create path"}
    guarantees:                  # 명세 '보장하는 것'의 순서대로 G1…
      - {id: G1, met: yes, by: test_R_API_001_rejects_unknown}
      - {id: G2, met: partial, by: "mock only"}
    prior:                       # 보완·2회차 검토: 앞 지적의 상태
      - {id: H1, state: fixed}   # fixed | partial | open
    remaining: ["perf run on real hardware"]
    evidence: {test_log: "docs/06_evidence/R-API-001/test.log"}
    ---

카드는 작업마다 하나(orchestration/state/cards/<ID>.yaml)를 advance.py가 회차마다 덮어쓴다. 이력은 git에 있다.

  python3 orchestration/tools/report.py check <보고서.md> [--kind review]   # 머리 칸 형식 검사(0 = 이상 없음)
"""
import re
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

HEAD_RX = re.compile(r"\A﻿?\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
VERDICTS = {"impl": ("pass", "partial", "fail"), "retry": ("pass", "partial", "fail"), "integration": ("pass", "partial", "fail"),
            "review": ("pass", "block")}
MET = ("yes", "partial", "no", "na")
STATES = ("fixed", "partial", "open")
KO = {"pass": "통과", "partial": "부분", "fail": "실패", "block": "차단"}   # advance.py 안쪽 값(한국어)과 맞춘다
EN = {v: k for k, v in KO.items()}
MAX_HEAD = 3000
MAX_ONE = 200


def split(text):
    """(머리 칸 원문 | None, 본문)."""
    m = HEAD_RX.match(text or "")
    return (m.group(1), text[m.end():]) if m else (None, text or "")


def parse_header(text):
    """보고서 글 → (머리 칸 dict | None, 사유). 사유: '' | 'none'(머리 칸 없음) | 'broken: …'(읽지 못함)."""
    raw, _ = split(text)
    if raw is None:
        return None, "none"
    try:
        h = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        return None, "broken: " + " ".join(str(e).split())[:120]
    if not isinstance(h, dict) or not str(h.get("verdict") or "").strip():
        return None, "broken: no verdict"
    h["verdict"] = EN.get(str(h["verdict"]).strip(), str(h["verdict"]).strip().lower())
    for k in ("findings", "guarantees", "prior", "remaining"):
        v = h.get(k)
        h[k] = v if isinstance(v, list) else ([] if v in (None, "", {}) else [v])
    return h, ""


def check_header(text, kind=""):
    """머리 칸 형식 문제 목록(빈 목록 = 이상 없음)."""
    raw, _ = split(text)
    h, why = parse_header(text)
    if h is None:
        return ["report header missing: put the YAML block (--- … ---) at the very top" if why == "none" else "report header " + why]
    out = []
    kind = kind or str(h.get("kind") or "")
    if kind and kind not in VERDICTS:
        out.append(f"kind '{kind}': use impl | retry | review | integration")
    ok = VERDICTS.get(kind) or ("pass", "partial", "fail", "block")
    if h["verdict"] not in ok:
        out.append(f"verdict '{h['verdict']}': use {' | '.join(ok)}")
    for n, f in enumerate(h["findings"], 1):
        if not isinstance(f, dict) or not f.get("id") or str(f.get("sev") or "").upper() not in ("H", "M", "L") or not f.get("one"):
            out.append(f"findings[{n}]: need {{id, sev: H|M|L, one}} (family for H, at: path:line)")
        elif len(str(f["one"])) > MAX_ONE:
            out.append(f"findings[{n}] ({f['id']}): 'one' is {len(str(f['one']))} chars — keep it under {MAX_ONE}; detail goes under '### {f['id']}'")
        elif str(f["sev"]).upper() == "H" and not f.get("family"):
            out.append(f"findings[{n}] ({f['id']}): H needs 'family' (root-cause name; same cause = same name)")
    for n, g in enumerate(h["guarantees"], 1):
        if not isinstance(g, dict) or not g.get("id") or str(g.get("met")).lower() not in MET + ("true", "false"):
            out.append(f"guarantees[{n}]: need {{id: G<n>, met: {' | '.join(MET)}}}")
    for n, p in enumerate(h["prior"], 1):
        if not isinstance(p, dict) or not p.get("id") or str(p.get("state") or "").lower() not in STATES:
            out.append(f"prior[{n}]: need {{id, state: {' | '.join(STATES)}}}")
    if kind == "review" and h["verdict"] == "block" and not any(isinstance(f, dict) and str(f.get("sev") or "").upper() == "H" for f in h["findings"]):
        out.append("verdict block without an H finding in 'findings'")
    if raw is not None and len(raw) > MAX_HEAD:
        out.append(f"header is {len(raw)} chars — keep it under {MAX_HEAD} (one line per item; detail in the body)")
    return out


def _met(g):
    v = str(g.get("met")).lower()
    return {"true": "yes", "false": "no"}.get(v, v)


def head_lines(h, rid=""):
    """머리 칸 → 읽기용 줄(영문 압축). 충족한 보장은 수만 센다."""
    fs = [f for f in h["findings"] if isinstance(f, dict)]
    gs = [g for g in h["guarantees"] if isinstance(g, dict)]
    cnt = lambda s: sum(1 for f in fs if str(f.get("sev") or "").upper() == s)  # noqa: E731
    out = [f"{rid or h.get('id') or '?'} [{h.get('kind') or '?'}] verdict: {h['verdict']}"
           + (f" · H {cnt('H')} M {cnt('M')} L {cnt('L')}" if fs else "")
           + (f" · commit {str(h.get('commit'))[:10]}" if h.get("commit") else "") + (f" · target {str(h.get('target'))[:10]}" if h.get("target") else "")]
    for f in fs:
        out.append(f"  {f.get('id')} {str(f.get('sev') or '?').upper()}" + (f" [{f.get('family')}]" if f.get("family") else "")
                   + (f" {f.get('at')}" if f.get("at") else "") + f": {str(f.get('one') or '')[:MAX_ONE]}")
    bad = [g for g in gs if _met(g) not in ("yes", "na")]
    if gs:
        out.append(f"  guarantees: {len(gs) - len(bad)}/{len(gs)} met" + ("" if not bad else " · not met: "
                   + "; ".join(f"{g.get('id')} {_met(g)}" + (f" ({str(g.get('by'))[:60]})" if g.get("by") else "") for g in bad)))
    ps = [p for p in h["prior"] if isinstance(p, dict)]
    if ps:
        out.append("  prior: " + ", ".join(f"{p.get('id')} {p.get('state')}" for p in ps))
    if h["remaining"]:
        out.append("  remaining: " + " | ".join(str(x)[:160] for x in h["remaining"][:6]) + (f" (+{len(h['remaining']) - 6})" if len(h["remaining"]) > 6 else ""))
    ev = h.get("evidence")
    if isinstance(ev, dict) and ev:
        out.append("  evidence: " + ", ".join(f"{k}={v if not isinstance(v, list) else len(v)}" for k, v in list(ev.items())[:6]))
    return out


# ───────────────────────── 앵커(L2)

def anchors(text):
    """본문에서 앵커로 쓸 수 있는 ID(절 제목·표 첫 칸의 H1·M2·L3·G4 꼴)."""
    _, body = split(text)
    ids = re.findall(r"^#{2,6}\s+\W*([HMLG]-?\d+[a-z]?)\b", body, re.M) + re.findall(r"^\|\s*[*`]*([HMLG]-?\d+[a-z]?)[*`]*\s*\|", body, re.M)
    return list(dict.fromkeys(ids))


def anchor(text, aid):
    """앵커 하나의 본문 → 글 | None. 1) '### H2 …' 절(다음 같은·높은 수준 제목 전까지) 2) 표에서 첫 칸이 H2인 줄(머리 줄과 함께)."""
    _, body = split(text)
    lines = body.split("\n")
    rx = re.compile(r"^(#{2,6})\s+\W*" + re.escape(aid) + r"(?![\w-])", re.I)
    for i, ln in enumerate(lines):
        m = rx.match(ln)
        if m:
            lv = len(m.group(1))
            j = i + 1
            while j < len(lines) and not re.match(r"^#{1,%d}\s" % lv, lines[j]):
                j += 1
            return "\n".join(lines[i:j]).rstrip()
    row = re.compile(r"^\|\s*[*`]*" + re.escape(aid) + r"[*`]*\s*\|", re.I)
    for i, ln in enumerate(lines):
        if row.match(ln):
            j = i
            while j > 0 and lines[j - 1].lstrip().startswith("|"):
                j -= 1
            head = lines[j:j + 2] if j < i else []
            return "\n".join(head + [ln]).rstrip()
    h, _ = parse_header(text)
    for f in (h or {}).get("findings", []) + (h or {}).get("guarantees", []):
        if isinstance(f, dict) and str(f.get("id")).lower() == aid.lower():
            return yaml.safe_dump(f, allow_unicode=True, default_flow_style=True, width=1000).strip() + "\n(header entry only: the body has no section for this id)"
    return None


# ───────────────────────── 작업 상태 카드

EVENTS = [   # advance.py의 줄 → 카드의 next(영문 한 줄). 위에서부터 처음 맞는 것
    (r"범위 결정 필요", "DECIDE scope (same family blocked twice; on hold): tighten → advance.py --decide, reduce → ask master"),
    (r"범위 결정\(매니저\)", "auto: scope decided by manager → retry launched"),
    (r"투입 대기", "wait: every subscription at cap/quota → next tick relaunches (do not launch by hand)"),
    (r"병합 관문 통과", "done: merged"),
    (r"병합 관문에서 멈춤", "JUDGE: merge gate stopped (integration branch untouched) → fix cause, rerun gate.py"),
    (r"병합 관문", "JUDGE: run merge gate (gate.py)"),
    (r"보완 투입 --suffix|보완 투입\(|대기하던 보완 투입", "auto: retry launched → wait for its report"),
    (r"검토 투입", "auto: review launched → wait for its report"),
    (r"부분 완료", "JUDGE: partial → launch next slice from 'remaining'"),
    (r"보류 중\(hold", "hold: nothing launched until the hold is cleared"),
    (r"시간 제한", "JUDGE: pre-test timed out → hang or slow machine?"),
    (r"통합 브랜치.*깨져", "JUDGE: integration branch already broken → fix it first"),
    (r"형식 없음|없다 → 보고서를 직접", "JUDGE: report without a verdict line → read the header (digest.py)"),
    (r"실패", "JUDGE: failed → see tick line"),
]


def event_code(tag, text):
    for rx, code in EVENTS:
        if re.search(rx, text):
            return code
    return {"자동": "auto", "판단": "JUDGE: see tick line", "참고": "note"}.get(tag, tag)


def cards_dir(repo):
    return Path(repo) / "orchestration" / "state" / "cards"


def read_card(repo, tid):
    try:
        d = yaml.safe_load((cards_dir(repo) / f"{tid}.yaml").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, yaml.YAMLError):
        return {}


def dump_card(card):
    return yaml.safe_dump(card, allow_unicode=True, sort_keys=False, default_flow_style=None, width=1000)


def write_card(repo, tid, card):
    d = cards_dir(repo)
    d.mkdir(parents=True, exist_ok=True)
    card = {"id": tid, **{k: v for k, v in card.items() if k != "id" and v not in (None, "", [], {})}}
    (d / f"{tid}.yaml").write_text(dump_card(card), encoding="utf-8")
    return card


def _stamp():
    return time.strftime("%m-%d %H:%M")


def card_report(repo, tid, kind, rid, parsed, header, why="", ref="", path=""):
    """보고 하나를 카드에 반영한다. parsed: advance.parse()의 결과(한국어 값), header: 머리 칸 dict | None."""
    c = read_card(repo, tid)
    verdict = (header or {}).get("verdict") or EN.get(parsed.get("verdict") or parsed.get("result") or "", "")
    last = {"kind": kind, "id": rid, "verdict": verdict or "?", "at": _stamp()}
    if kind == "review":
        last.update({k: parsed.get(k) for k in ("h", "m") if parsed.get(k) is not None})
        if parsed.get("categories"):
            last["families"] = list(parsed["categories"])
    if (header or {}).get("commit"):
        last["commit"] = str(header["commit"])[:12]
    if ref:
        last["ref"] = ref
    if path:
        last["report"] = path
    if header is None:
        last["header"] = "none (old format)" if why == "none" else (why or "unread")
    c["last"] = last
    if header is not None:
        fs = [dict(f) for f in header["findings"] if isinstance(f, dict)]
        if kind == "review":
            c["open"] = [f for f in fs if str(f.get("sev") or "").upper() == "H" or verdict == "block"]
            c["minor"] = [f"{f.get('id')}: {str(f.get('one') or '')[:120]}" for f in fs if f not in c["open"]][:8]
            c["review_report"] = rid
        else:
            st = {str(p.get("id")): str(p.get("state")) for p in header["prior"] if isinstance(p, dict)}
            for f in c.get("open") or []:
                if isinstance(f, dict) and str(f.get("id")) in st:
                    f["claimed"] = st[str(f["id"])]
        bad = [f"{g.get('id')} {_met(g)}" for g in header["guarantees"] if isinstance(g, dict) and _met(g) not in ("yes", "na")]
        c["not_met"] = bad
        if kind != "review" or header["remaining"]:
            c["remaining"] = [str(x)[:200] for x in header["remaining"]][:8]
    elif kind == "review" and verdict == "pass":
        c["open"] = []
    return write_card(repo, tid, c)


def card_event(repo, tid, tag, text):
    """advance.py가 그 작업에 대해 낸 줄 하나 → 카드의 next·log."""
    c = read_card(repo, tid)
    code = event_code(tag, text)
    c["next"] = code
    c["log"] = (c.get("log") or [])[-5:] + [f"{_stamp()} {code.split(' → ')[0][:70]}"]
    return write_card(repo, tid, c)


def card_decision(repo, tid, note, who="manager"):
    c = read_card(repo, tid)
    c["decisions"] = (c.get("decisions") or [])[-5:] + [f"{time.strftime('%Y-%m-%d')} {who}: {' '.join(str(note).split())[:240]}"]
    return write_card(repo, tid, c)


def card_sync(repo, tid, task, rounds=None):
    """tasks.yaml의 지금 상태(status·hold)와 회차 수를 카드에 맞춘다. 카드가 없으면 만들지 않는다."""
    c = read_card(repo, tid)
    if not c:
        return None
    c["status"] = str(task.get("status") or "")
    c["hold"] = str(task.get("hold") or "")
    if rounds:
        c["rounds"] = {k: v for k, v in rounds.items() if v}
    order = ["id", "status", "hold", "rounds", "next", "last", "open", "not_met", "remaining", "minor", "decisions", "review_report", "log"]
    return write_card(repo, tid, {k: c[k] for k in order + [k for k in c if k not in order] if k in c})


def card_lines(card, live=None):
    """카드 → 읽기용 줄. live: 지금 tasks.yaml의 작업(있으면 status·hold는 그쪽이 맞다)."""
    c = dict(card)
    if live:
        c["status"] = str(live.get("status") or c.get("status") or "")
        c["hold"] = str(live.get("hold") or "")
    r = c.get("rounds") or {}
    out = [f"{c.get('id')} status: {c.get('status') or '?'}" + (f" · rounds impl {r.get('impl', 0)} retry {r.get('retry', 0)} review {r.get('review', 0)}" if r else "")
           + (f" · HOLD: {c['hold'][:120]}" if c.get("hold") else "")]
    if c.get("next"):
        out.append(f"  next: {c['next']}")
    la = c.get("last") or {}
    if la:
        out.append(f"  last: {la.get('id')} [{la.get('kind')}] {la.get('verdict')}"
                   + (f" · H {la.get('h')} M {la.get('m')}" if la.get("h") is not None else "")
                   + (f" · family {', '.join(la['families'])}" if la.get("families") else "")
                   + (f" · {la.get('at')}" if la.get("at") else "") + (f" · header {la['header']}" if la.get("header") else ""))
    for f in c.get("open") or []:
        if isinstance(f, dict):
            out.append(f"  open {f.get('id')} {str(f.get('sev') or '?').upper()}" + (f" [{f.get('family')}]" if f.get("family") else "")
                       + (f" {f.get('at')}" if f.get("at") else "") + f": {str(f.get('one') or '')[:MAX_ONE]}" + (f" (claimed {f['claimed']})" if f.get("claimed") else ""))
    if c.get("not_met"):
        out.append("  not met: " + "; ".join(map(str, c["not_met"])))
    if c.get("remaining"):
        out.append("  remaining: " + " | ".join(str(x)[:160] for x in c["remaining"][:5]))
    if c.get("minor"):
        out.append(f"  minor: {len(c['minor'])} (M/L)")
    for d in c.get("decisions") or []:
        out.append(f"  decision: {d}")
    for x in c.get("answers") or []:      # 조사 워커의 한 줄 답(advance.py --investigate)
        if isinstance(x, dict):
            out.append(f"  answer {str(x.get('q') or '')[:90]} → {str(x.get('a') or '')[:300]}")
    if c.get("log"):
        out.append("  log: " + " / ".join(c["log"][-4:]))
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) >= 2 and argv[0] == "check":
        kind = argv[argv.index("--kind") + 1] if "--kind" in argv and argv.index("--kind") + 1 < len(argv) else ""
        try:
            text = Path(argv[1]).read_text(encoding="utf-8")
        except OSError as e:
            print(f"cannot read {argv[1]}: {e}", file=sys.stderr)
            return 2
        bad = check_header(text, kind)
        for b in bad:
            print(f"{argv[1]}: {b}")
        return 1 if bad else 0
    print(__doc__.strip())
    return 2


if __name__ == "__main__":
    sys.exit(main())
