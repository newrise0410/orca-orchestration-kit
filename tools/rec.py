#!/usr/bin/env python3
"""기록 문서에 한 줄을 쓴다 — 매니저가 문서를 열어 손으로 고치지 않게(읽은 문서와 손으로 쓴 편집문이 모두 문맥에 남는다).

  python3 orchestration/tools/rec.py decide '<결정 한 줄>' [--task R-API-001] [--area 운영] [--by 매니저] [--why '<근거>'] [--alt '<대안>']
                                            [--impact '<영향>'] [--supersede D-07]     # 의사결정기록에 D-nn 행 추가 · 개정이력 한 줄
  python3 orchestration/tools/rec.py rtm R-API-001 --mark pass|partial|fail|none [--stage ①] [--limit '<한계 한 줄>']   # 추적표 그 행의 검증 단계 칸
  ... --dry-run: 바뀔 줄만 보인다 · --commit: 그 문서만 커밋한다

현장: 매니저가 추적표·의사결정기록·tasks.yaml을 읽고 손으로 고치는 데 문맥 증가의 절반을 썼다(문서 70천 자 · 도구 입력 51천 자).
표의 열은 머리 줄의 이름으로 찾는다(프로젝트가 열을 늘리거나 순서를 바꿔도 된다). 못 찾으면 아무것도 바꾸지 않고 알린다.
"""
import argparse
import glob
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

MARKS = {"pass": "●", "partial": "◐", "fail": "✕", "none": "-"}
D_RX = re.compile(r"^D-(\d+)$")
NOTE_COL = re.compile(r"비고|한계|limit|note|remark", re.I)


def cells(line):
    """표의 한 줄 → 칸 목록(앞뒤 | 제거, \\| 는 칸 안의 글자) | None."""
    s = line.strip()
    if not s.startswith("|"):
        return None
    parts = re.split(r"(?<!\\)\|", s)
    return [p.strip() for p in parts[1:-1 if s.endswith("|") and not s.endswith("\\|") else None]]


def row(cs):
    return "| " + " | ".join(cs) + " |"


def esc(text, cap=400):
    return " ".join(str(text or "").split()).replace("|", "\\|")[:cap]


def is_sep(cs):
    return bool(cs) and all(re.fullmatch(r":?-{2,}:?", c or "") for c in cs)


def tables(lines):
    """[(머리 줄 번호, 머리 칸, [본문 줄 번호])] — 머리 줄 다음에 구분 줄(|---|)이 있는 것만 표로 본다."""
    out, i = [], 0
    while i < len(lines) - 1:
        h, s = cells(lines[i]), cells(lines[i + 1])
        if h and s and is_sep(s):
            j, body = i + 2, []
            while j < len(lines) and cells(lines[j]) is not None:
                body.append(j)
                j += 1
            out.append((i, h, body))
            i = j
        else:
            i += 1
    return out


def col(head, *names):
    """머리 칸에서 이름이 같은(없으면 그 이름으로 시작하는) 열 번호 | None."""
    low = [h.strip().strip("*`").lower() for h in head]
    for n in names:
        if n.lower() in low:
            return low.index(n.lower())
    for n in names:
        for k, h in enumerate(low):
            if h.startswith(n.lower()):
                return k
    return None


def doc_path(repo, cfg, key, default):
    hits = sorted(glob.glob(str(Path(repo) / str(kitlib.cfg_get(cfg, key, default) or default))))
    return Path(hits[-1]) if hits else None


def bump_history(lines, what, who):
    """개정이력 표(첫 칸 '판')에 한 줄. 같은 날 같은 종류의 줄이 마지막이면 그 줄에 잇는다(결정마다 판이 늘지 않게)."""
    today = time.strftime("%Y-%m-%d")
    for hi, head, body in tables(lines):
        if not head or head[0].strip() not in ("판", "버전", "version", "rev") or not body:
            continue
        last = cells(lines[body[-1]])
        kind = what.split(" ", 1)[1] if " " in what else what
        if len(last) >= 3 and last[1] == today and last[2].endswith(kind) and len(last[2]) < 160:
            last[2] = last[2][:-len(kind)].rstrip() + ", " + what
            lines[body[-1]] = row(last)
            return last[0]
        m = re.match(r"^(v?)(\d+)\.(\d+)$", last[0].strip())
        ver = f"{m.group(1)}{m.group(2)}.{int(m.group(3)) + 1}" if m else last[0].strip()
        new = ["-"] * len(head)
        new[0] = ver
        for k, v in ((col(head, "일자", "date"), today), (col(head, "내용", "change"), what), (col(head, "작성", "author"), who)):
            if k is not None:
                new[k] = v
        lines.insert(body[-1] + 1, row(new))
        return ver
    return ""


def commit(repo, path, msg, dry):
    if dry:
        return ""
    rel = str(Path(path).resolve().relative_to(Path(repo).resolve()))
    with kitlib.main_git(repo):
        subprocess.run(["git", "-C", str(repo), "add", "--", rel], capture_output=True, text=True)
        p = subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", msg, "--", rel], capture_output=True, text=True)
    return " · 커밋" if p.returncode == 0 else f" · 커밋 실패({(p.stderr or p.stdout).strip()[:80]})"


def decide(repo, cfg, text, task="", area="", by="", why="", alt="", impact="", supersede="", dry=False, do_commit=False, card=True):
    """의사결정기록에 행 하나 → (rc, 한 줄). 잠금 안에서 번호를 매긴다(동시에 둘이 써도 같은 번호가 나오지 않게)."""
    text = esc(text)
    if len(text) < 6:
        return 2, "결정 한 줄이 비었다(무엇을 받고 무엇을 거부하는지 한 문장으로)"
    p = doc_path(repo, cfg, "paths.decisions", "docs/07_process/02_의사결정기록_*.md")
    if p is None:
        return 1, "의사결정기록 문서를 찾지 못했다(kit.yaml paths.decisions, 기본 docs/07_process/02_의사결정기록_*.md) — 기록하지 않았다"
    with kitlib.locked(repo, "rec", dry=dry):
        lines = p.read_text(encoding="utf-8").split("\n")
        tb = next(((hi, h, b) for hi, h, b in tables(lines) if any(D_RX.match((cells(lines[j]) or [""])[0]) for j in b)), None)
        if tb is None:
            return 1, f"{p.name}: 첫 칸이 D-nn인 행이 있는 표를 찾지 못했다 — 기록하지 않았다"
        hi, head, body = tb
        nums = [(int(D_RX.match(c[0]).group(1)), len(D_RX.match(c[0]).group(1))) for c in (cells(lines[j]) for j in body) if c and D_RX.match(c[0])]
        did = f"D-{max(n for n, _ in nums) + 1:0{max(2, max(w for _, w in nums))}d}"
        by = by or "매니저"
        vals = {"id": did, "일자": time.strftime("%Y-%m-%d"), "영역": area or "운영", "결정": (f"[{task}] " if task else "") + text, "검토한 대안": esc(alt, 200) or "-",
                "결정자": by, "근거": esc(why, 240) or "-", "영향": esc(impact, 200) or (task or "-"), "상태": "유효"}
        new = [vals.get(h.strip().strip("*`").lower(), vals.get(h.strip().strip("*`"), "-")) for h in head]
        new[0] = did
        note = ""
        if supersede:
            k = col(head, "상태", "status")
            j = next((j for j in body if (cells(lines[j]) or [""])[0] == supersede), None)
            if j is None:
                return 1, f"{supersede} 행을 찾지 못했다 — 기록하지 않았다"
            if k is not None:
                old = cells(lines[j])
                old[k] = f"대체됨({did})"
                lines[j] = row(old)
                note = f" · {supersede} → 대체됨"
            else:   # '상태' 열이 없는 표: 새 행의 결정 칸에 적는다
                kd = col(head, "결정", "decision")
                if kd is not None:
                    new[kd] += f" ({supersede} 대체)"
                note = f" · {supersede} 대체(상태 열 없음: 새 행에 적음)"
        lines.insert(body[-1] + 1, row(new))
        ver = bump_history(lines, f"{did} 추가", by)
        if dry:
            return 0, f"(dry-run) {p.name}: {row(new)}"
        p.write_text("\n".join(lines), encoding="utf-8")
    if task and card:
        try:
            import report
            report.card_decision(repo, task, f"{did} {text}", who=by)
        except Exception:   # noqa: BLE001 — 카드는 덧붙이는 기록이다
            pass
    kitlib.log_event(repo, "rec:decide", task or "-", id=did)
    done = commit(repo, p, f"[{task or 'docs'}] 의사결정기록 {did}", dry) if do_commit else ""
    return 0, f"{did} 기록: {p.name}{' ' + ver if ver else ''}{note}{done} — 문서를 열어 확인하지 않는다(look.py {did})"


def stage_default(cfg):
    st = kitlib.cfg_get(cfg, "verification_stages", None) or []
    first = st[0] if isinstance(st, list) and st else {}
    return str((first.get("mark") if isinstance(first, dict) else first) or "①")


def rtm(repo, cfg, req, mark, stage="", limit="", dry=False, do_commit=False, keep_final=False, tag=""):
    """추적표의 그 요구 행에서 검증 단계 칸을 바꾼다 → (rc, 한 줄). keep_final: 이미 ●·✕면 그대로 둔다(자동 갱신용)."""
    mark = MARKS.get(str(mark).lower(), str(mark))
    p = doc_path(repo, cfg, "paths.rtm", "docs/01_requirements/01_요구사항추적표_*.md")
    if p is None:
        return 1, "요구사항 추적표를 찾지 못했다(kit.yaml paths.rtm) — 바꾸지 않았다"
    stage = stage or stage_default(cfg)
    with kitlib.locked(repo, "rec", dry=dry):
        lines = p.read_text(encoding="utf-8").split("\n")
        for hi, head, body in tables(lines):
            for j in body:
                cs = cells(lines[j])
                if not cs or cs[0].strip("※ *`") != req:
                    continue
                k = col(head, stage)
                if k is None or k >= len(cs):
                    return 1, f"{req}: 추적표에 '{stage}' 열이 없다(열: {' · '.join(head)}) — 바꾸지 않았다. --stage로 열 이름을 준다"
                was = cs[k]
                if keep_final and was in ("●", "✕"):
                    return 0, f"{req}: {stage} {was} 그대로(이미 판정된 칸은 자동으로 바꾸지 않는다)"
                cs[k] = mark
                nk, extra = next((x for x, h in enumerate(head) if NOTE_COL.search(h)), None), ""
                if limit:
                    if nk is not None and nk < len(cs):
                        cs[nk] = esc(limit, 200)
                        extra = f" · {head[nk]} 칸에 한계"
                    else:
                        extra = " · 한계는 개정이력 줄에 적었다(표에 비고 열이 없다)"
                same = cs == cells(lines[j])
                to_hist = bool(limit) and (nk is None or nk >= len(cs))   # 비고 열이 없다: 한계는 개정이력 줄에만 남는다
                if same and to_hist and any(esc(limit, 120) in ln and f"{req} {stage} {mark}" in ln for ln in lines):
                    return 0, f"{req}: {stage} {mark} 그대로 · 같은 한계가 이미 개정이력에 있다"
                if same and not to_hist:
                    return 0, f"{req}: {stage} {mark} 그대로" + (" · 한계 문구도 그대로다" if limit else "")
                # 표시는 그대로여도 한계가 바뀌었으면 적는다(후속 작업 병합은 대개 ◐ 그대로에 한계만 바뀐다 — 조용히 넘기면 손으로 고치게 된다)
                lines[j] = row(cs)
                ver = bump_history(lines, f"{req} {stage} {mark}" + (f" — {esc(limit, 120)}" if to_hist else ""), "매니저")
                if dry:
                    return 0, f"(dry-run) {p.name}: {row(cs)}"
                p.write_text("\n".join(lines), encoding="utf-8")
                kitlib.log_event(repo, "rec:rtm", req, stage=stage, mark=mark)
                done = commit(repo, p, f"[{tag or req}] 추적표 {req} {stage} {mark}", dry) if do_commit else ""
                return 0, (f"{req}: {stage} {mark} 그대로 · 한계만 바꿨다{extra}" if same or was == mark
                           else f"{req}: {stage} {was or '(빈칸)'} → {mark}{extra}") + f" · {p.name}{' ' + ver if ver else ''}{done}"
    return 1, f"{req}: 추적표에 그 식별자의 행이 없다 — 바꾸지 않았다(look.py {req})"


def rtm_on_merge(repo, cfg, tid, tasks):
    """병합 관문이 부른다: 그 작업의 reqs마다 첫 검증 단계 칸을 맞춘다 → 출력 줄들. 그 요구를 맡은 작업이 모두 merged이고 카드에 남은 한계가
    없으면 ●, 아니면 ◐(한계 한 줄). 이미 ●·✕인 칸은 건드리지 않는다. kit.yaml flow.rtm_on_merge: auto(기본) | <열 이름> | off."""
    mode = kitlib.cfg_get(cfg, "flow.rtm_on_merge", "auto")
    if mode in (False, None) or str(mode).lower() in ("off", "false", ""):
        return []
    t = tasks.get(tid) or {}
    reqs = [str(r) for r in kitlib.as_list(t.get("reqs"))]
    if not reqs:
        return []
    try:
        import report
        card = report.read_card(repo, tid) or {}
    except Exception:   # noqa: BLE001
        card = {}
    left = [str(x) for k in ("not_met", "remaining") for x in (card.get(k) or [])]
    left += [str(x) for x in kitlib.as_list(t.get("limits")) if str(x) not in left]   # 결정으로 남긴 한계(advance.py --extend): 보고가 비워도 남는다
    out = []
    for r in reqs:
        others = [str(o.get("id")) for o in tasks.values() if r in [str(x) for x in kitlib.as_list(o.get("reqs"))]
                  and str(o.get("id")) != tid and str(o.get("status", "")).lower() != "merged"]
        full = not others and not left
        why = "" if full else (left[0] if left else f"남은 작업 {', '.join(others[:3])}")
        rc, line = rtm(repo, cfg, r, "pass" if full else "partial", "" if str(mode).lower() in ("auto", "true") else str(mode), why, keep_final=True, do_commit=True, tag=tid)
        out.append(("[자동] 추적표 " if rc == 0 else "[참고] 추적표를 고치지 못했다: ") + line)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="기록 문서(의사결정기록·추적표)에 한 줄을 쓴다")
    sub = ap.add_subparsers(dest="cmd")
    d = sub.add_parser("decide", help="의사결정기록에 D-nn 행 추가")
    d.add_argument("text"), d.add_argument("--task", default=""), d.add_argument("--area", default=""), d.add_argument("--by", default="")
    d.add_argument("--why", default=""), d.add_argument("--alt", default=""), d.add_argument("--impact", default=""), d.add_argument("--supersede", default="")
    r = sub.add_parser("rtm", help="추적표의 요구 행에서 검증 단계 칸을 바꾼다")
    r.add_argument("req"), r.add_argument("--mark", required=True, help="pass(●) · partial(◐) · fail(✕) · none(-) 또는 글자 그대로")
    r.add_argument("--stage", default="", help="열 이름(기본: kit.yaml verification_stages의 첫 단계 표식)"), r.add_argument("--limit", default="")
    for x in (d, r):
        x.add_argument("--dry-run", dest="dry_run", action="store_true"), x.add_argument("--commit", action="store_true")
        x.add_argument("--repo"), x.add_argument("--config")
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.error("decide 또는 rtm")
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    if a.cmd == "decide":
        rc, line = decide(repo, cfg, a.text, a.task, a.area, a.by, a.why, a.alt, a.impact, a.supersede, a.dry_run, a.commit)
    else:
        rc, line = rtm(repo, cfg, a.req, a.mark, a.stage, a.limit, a.dry_run, a.commit)
    print(line, file=sys.stdout if rc == 0 else sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
