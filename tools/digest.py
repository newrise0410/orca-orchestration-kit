#!/usr/bin/env python3
"""보고서를 통째로 읽지 않고 필요한 것만 본다(매니저 문맥 절감).

  python3 orchestration/tools/digest.py <ID>                       # 작업 카드(지금 회차·열린 지적·결정·다음 행동). 카드가 없으면 보고서 머리 칸
  python3 orchestration/tools/digest.py <ID> --head                # 그 보고서의 머리 칸(판정·지적 한 줄씩·충족이 아닌 보장·남은 일). 검토는 <ID>-RV[-rN]
  python3 orchestration/tools/digest.py '<ID>#H2'                  # 지적 하나·보장 하나의 본문 절만(앵커: H1·M2·G3 …)
  python3 orchestration/tools/digest.py <ID> --section '남은 이슈'  # 그 절만(이름 부분 일치, 여러 번 줄 수 있다)
  python3 orchestration/tools/digest.py <ID> --forward --section '사용자 결정' --type question --subject 'F-00b 결정 제안'
                                                                   # 그 절을 화면에 찍지 않고 마스터 Run으로 그대로 보낸다
옵션: --ref <git 참조>(기본: 작업 트리 → req/<ID> → 작업의 브랜치 → 메인, 원격 것 포함) --path <보고서 경로> --max-lines 80
      --full(상한 없이) · 상한: 기본 출력 kit.yaml digest.max_chars(1500자), 절·앵커는 그 3배

층: L0 현황 한 줄 → L1 카드·머리 칸(평소에는 여기까지) → L2 앵커 절 → L3 원시 로그. 머리 칸이 없는 옛 보고서는 그 사실을 한 줄로 알리고
충족이 아닌 줄만 뽑는 예전 요약으로 대신한다. 전문은 읽지 않는다(--full은 절·앵커를 지정했을 때만 쓴다).

매니저는 worker_done마다 보고서 전문을 읽어 왔다(한 건에 4~14천 자). 그 글은 세션이 끝날 때까지 호출마다 다시 읽힌다
(현장: 작업 4건에 매니저 문맥이 6만 → 22만 토큰). 판정과 전이는 advance.py가 보고 본문 첫 줄로 하므로, 매니저가 볼 것은
'통과가 아닌 것'과 '위로 올릴 것'뿐이다. 마스터에게 넘길 절은 --forward로 읽지 않고 보낸다.
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import advance  # noqa: E402
import report  # noqa: E402

SHOW = re.compile(r"남은 이슈|사용자 결정|결정 제안|원 요구 대비|판정|지적|마스터 보고|한계|차단|부분 완료|남은 항목|인터페이스 변경")
HEAD_KEEP = re.compile(r"결과|판정|커밋|요구사항")


def find_report(repo, cfg, tid, tasks, ref="", path=""):
    """(본문, 어디서 읽었나, 경로) — 없으면 (None, 찾아본 곳, 경로)."""
    ev = path or str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", tid)
    rem = kitlib.git_remote(cfg)
    base_id = re.sub(r"-RV(?:-.+)?$", "", tid)
    t = tasks.get(tid) or tasks.get(base_id) or {}
    main_b = kitlib.cfg_get(cfg, "project.main_branch", "main") or "main"
    names = [ref] if ref else [f"req/{tid}", str(t.get("branch") or ""), str(t.get("base") or ""), main_b]
    refs = []
    for n in names:
        for r in ([f"{rem}/{n}"] if rem and n and not ref else []) + [n]:
            if r and r not in refs:
                refs.append(r)
    tried = []
    if not ref:
        f = Path(repo) / ev
        tried.append("작업 트리")
        if f.is_file():
            return f.read_text(encoding="utf-8", errors="replace"), "작업 트리", ev
    for r in refs:
        p = subprocess.run(["git", "-C", str(repo), "show", f"{r}:{ev}"], capture_output=True, text=True)
        tried.append(r)
        if p.returncode == 0 and p.stdout.strip():
            return p.stdout, r, ev
    return None, ", ".join(tried), ev


def pick_sections(text, wants):
    """이름이 wants 가운데 하나를 품은 '## ' 절들."""
    out = []
    for sec in advance._sections(text):
        if sec.startswith("## ") and any(w.lower() in sec.split("\n", 1)[0].lower() for w in wants):
            out.append(sec.rstrip())
    return out


PASS_RX = re.compile(r"^\W*(충족|통과|해당 없음|해소|없음|ok|pass(ed)?|met)\b", re.I)
FAIL_RX = re.compile(r"미충족|부분|불일치|미해소|확인 불가|실패|차단")


def _open_rows(sec):
    """판정 표가 있는 절에서 '충족이 아닌' 줄만 → (남긴 줄들, 뺀 표 줄 수, 뺀 설명 줄 수, 판정 표가 있었나).
    판정은 머리글에 '판정'이 든 칸(없으면 마지막 칸)만 본다. 근거 칸의 '불일치 0건' 같은 글자에 걸리지 않게."""
    out, cut, prose, lines, i, sub, judged = [], 0, 0, sec.split("\n")[1:], 0, None, False
    while i < len(lines):
        ln = lines[i]
        if ln.lstrip().startswith("|") and i + 1 < len(lines) and re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", lines[i + 1]) and "-" in lines[i + 1]:
            head = [c.strip() for c in ln.strip().strip("|").split("|")]
            hs = [c.strip("*` ") for c in head]      # '완료 판정 항목 | … | 판정'이면 이름이 정확히 '판정'인 칸, 없으면 '판정'이 든 마지막 칸
            idx = next((n for n, c in enumerate(hs) if c in ("판정", "결과")), None)
            if idx is None:
                idx = next((n for n in range(len(hs) - 1, -1, -1) if "판정" in hs[n]), None)
            if idx is None:      # 판정 칸이 없는 표(구성 요소·의존성 목록 등)는 설명으로 센다
                j = i + 2
                while j < len(lines) and lines[j].lstrip().startswith("|"):
                    j += 1
                prose += j - i - 2
                sub, i = None, j
                continue
            judged = True
            j, rows = i + 2, []
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                cells = [c.strip().strip("*` ") for c in lines[j].strip().strip("|").split("|")]
                v = cells[idx] if idx < len(cells) else ""
                if PASS_RX.match(v) and not FAIL_RX.search(v):
                    cut += 1
                else:
                    rows.append(lines[j])
                j += 1
            if rows:
                out += ([sub] if sub else []) + [ln, lines[i + 1]] + rows
            sub, i = None, j
            continue
        if ln.startswith("### "):
            sub = ln
        elif ln.strip():
            prose += 1
        i += 1
    return out, cut, prose, judged


def _clip(ln, n=400):
    return ln if len(ln) <= n else ln[:n] + " …"


def digest(text, max_lines=80, per_section=25):
    parts = advance._sections(text)
    out, skipped = [], []
    head = parts[0] if parts and not parts[0].startswith("## ") else ""
    for ln in head.split("\n"):
        if ln.startswith("# ") or (ln.lstrip().startswith("|") and HEAD_KEEP.search(ln.split("|")[1] if ln.count("|") > 1 else "")):
            out.append(_clip(ln))
    for sec in parts:
        if not sec.startswith("## "):
            continue
        title = sec.split("\n", 1)[0][3:].strip()
        body = [l for l in sec.split("\n")[1:] if l.strip()]
        rows, cut, prose, judged = _open_rows(sec)
        if judged and not re.search(r"지적", title):
            note = f"충족 {cut}줄" + (f" · 설명 {prose}줄" if prose else "") + " 생략"
            if not rows:
                skipped.append(f"{title}({note})")
                continue
            out += ["", f"## {title} — {note}, 충족이 아닌 것만"] + [_clip(l) for l in rows[:per_section]]
            if len(rows) > per_section:
                out.append(f"… ({len(rows) - per_section}줄 더: --section '{title[:12]}')")
            continue
        if SHOW.search(title):
            out += ["", f"## {title}"] + [_clip(l) for l in body[:per_section]]
            if len(body) > per_section:
                out.append(f"… ({len(body) - per_section}줄 더: --section '{title[:12]}')")
        else:
            skipped.append(f"{title}({len(body)}줄)")
    if len(out) > max_lines:
        out = out[:max_lines] + [f"… (요약이 {max_lines}줄을 넘어 잘랐다: 절을 골라 --section)"]
    return out, skipped


def cap(lines, limit, hint):
    """줄들을 글자 상한에 맞춘다 → (줄들, 잘렸나). limit 0이면 그대로."""
    if not limit:
        return lines, False
    out, n = [], 0
    for ln in lines:
        if n + len(ln) + 1 > limit:
            rest = sum(len(x) + 1 for x in lines) - n
            return out + [f"… (+{rest} chars cut: {hint})"], True
        out.append(ln)
        n += len(ln) + 1
    return out, False


def main(argv=None):
    ap = argparse.ArgumentParser(description="보고서 요약·절 보기·마스터로 넘기기")
    ap.add_argument("id", help="작업 ID, 검토 ID(<ID>-RV[-rN]), 또는 '<ID>#<앵커>'")
    ap.add_argument("--section", action="append", default=[], help="이 이름을 품은 절만(여러 번)")
    ap.add_argument("--head", action="store_true", help="카드 대신 그 보고서의 머리 칸")
    ap.add_argument("--full", action="store_true", help="글자 상한을 두지 않는다")
    ap.add_argument("--forward", action="store_true", help="고른 절(없으면 요약)을 화면에 찍지 않고 마스터 Run으로 보낸다")
    ap.add_argument("--type", default="status", choices=["status", "question"], help="--forward의 메일 종류(사용자 결정이 걸리면 question)")
    ap.add_argument("--subject")
    ap.add_argument("--ref"), ap.add_argument("--path")
    ap.add_argument("--max-lines", dest="max_lines", type=int, default=80)
    ap.add_argument("--max-chars", dest="max_chars", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    _, tasks = kitlib.all_tasks(repo, cfg)
    en = kitlib.agent_lang(cfg) == "en"
    tid, _, aid = a.id.partition("#")
    try:
        limit = int(a.max_chars if a.max_chars is not None else kitlib.cfg_get(cfg, "digest.max_chars", 1500) or 0)
    except (TypeError, ValueError):
        limit = 1500
    limit = 0 if a.full or a.forward else max(0, limit)
    card = report.read_card(repo, tid) if tid in tasks or (report.cards_dir(repo) / f"{tid}.yaml").is_file() else {}
    # 1) 카드: 작업 ID만 줬을 때의 기본(회차별 보고서를 따라 읽지 않는다)
    if card and not (aid or a.section or a.head or a.forward or a.ref or a.path):
        lines, _ = cap(report.card_lines(card, tasks.get(tid)), limit, "--full")
        rr = card.get("review_report") or (card.get("last") or {}).get("id") or tid
        print("\n".join(lines))
        print(f"(card {tid}; one finding: digest.py '{rr}#<id>' · report header: digest.py {rr} --head)" if en
              else f"(카드 {tid}. 지적 하나: digest.py '{rr}#<ID>' · 보고서 머리 칸: digest.py {rr} --head)")
        return 0
    text, where, ev = find_report(repo, cfg, tid, tasks, a.ref or "", a.path or "")
    if text is None and aid and card.get("review_report"):
        text, where, ev = find_report(repo, cfg, str(card["review_report"]), tasks, "", "")
    if text is None:
        print(f"보고서를 찾지 못했다: {ev} (찾아본 곳: {where}) → --ref <브랜치> 또는 --path <경로>", file=sys.stderr)
        return 1
    total = len(text.split("\n"))
    foot = f"({a.id}: {where}:{ev}, {total} lines)" if en else f"(보고서 {a.id}: {where}:{ev}, 전문 {total}줄)"
    tail = ""
    if aid:
        sec = report.anchor(text, aid)
        if sec is None and card.get("review_report") and str(card["review_report"]) != tid:   # 작업 ID로 물었으면 마지막 검토 보고서에서
            t2, w2, e2 = find_report(repo, cfg, str(card["review_report"]), tasks, "", "")
            sec = report.anchor(t2, aid) if t2 else None
            if sec is not None:
                foot = f"({card['review_report']}#{aid}: {w2}:{e2})"
        if sec is None:
            print(f"no anchor '{aid}' in {tid} — available: {' · '.join(report.anchors(text)) or '(none)'}", file=sys.stderr)
            return 1
        lines, _ = cap(sec.split("\n"), limit * 3, "--full")
    elif a.section:
        secs = pick_sections(text, a.section)
        if not secs:
            names = [s.split("\n", 1)[0][3:].strip() for s in advance._sections(text) if s.startswith("## ")]
            print(f"그 이름의 절이 없다: {', '.join(a.section)} — 있는 절: {' · '.join(names) or '(없음)'}", file=sys.stderr)
            return 1
        lines, _ = cap("\n\n".join(secs).split("\n"), limit * 3, "--full, or one item: '<ID>#<anchor>'")
    else:
        h, why = report.parse_header(text)
        if h is not None:
            lines, _ = cap(report.head_lines(h, tid), limit, "--full")
            ids = report.anchors(text)
            tail = (" — detail: digest.py '" + tid + "#<id>'" + (f" ({' '.join(ids[:12])})" if ids else "")) if en \
                else (" — 자세히: digest.py '" + tid + "#<ID>'" + (f" ({' '.join(ids[:12])})" if ids else ""))
        else:
            lines, skipped = digest(text, a.max_lines)
            if skipped:
                lines += ["", "생략한 절: " + " · ".join(skipped)]
            lines, _ = cap(lines, limit, "--section '<name>' or --full")
            lines = [("no header block" if why == "none" else f"header {why}") + " — fallback: non-passing rows only"] + lines
            tail = " — 전문을 읽지 않는다. 더 볼 절은 --section, 마스터에게 넘길 절은 --forward"
    if not a.forward:
        print("\n".join(lines).strip())
        print(f"\n{foot}{tail}")
        return 0
    mr = kitlib.cfg_get(cfg, "orca.master_run", "")
    if not mr:
        print("kit.yaml orca.master_run이 없다", file=sys.stderr)
        return 1
    what = ("#" + aid) if aid else (", ".join(a.section) if a.section else ("summary" if en else "요약"))
    subject = a.subject or (f"{tid} report: {what}" if en else f"{tid} 보고서: {what}")
    body = "\n".join(lines).strip() + f"\n\n{foot}\n"
    if a.dry_run:
        print(f"(dry-run) run:{mr}로 보낼 것: {a.type} · '{subject}' · {len(lines)}줄 {len(body)}자")
        return 0
    with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as fh:
        fh.write(body)
        tmp = fh.name
    try:
        p = subprocess.run([kitlib.orca_cli(), "orchestration", "send", "--to", f"run:{mr}", "--type", a.type, "--subject", subject,
                            "--body-file", tmp], capture_output=True, text=True, timeout=60)
    finally:
        Path(tmp).unlink(missing_ok=True)
    if p.returncode != 0:
        print(f"전송 실패({p.returncode}): {(p.stderr or p.stdout).strip()[:300]}", file=sys.stderr)
        return 1
    mid = (re.findall(r"msg_[0-9a-f]{6,}", p.stdout) or [""])[0]
    print(f"보냈다: run:{mr} · {a.type} · '{subject}' · {len(lines)}줄" + (f" · {mid}" if mid else "") + " (본문은 이 세션에 읽히지 않았다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
