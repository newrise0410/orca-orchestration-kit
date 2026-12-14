#!/usr/bin/env python3
"""절차 문서에서 지금 필요한 항목 하나만 꺼내 본다(명세·절차 문서를 통째로 읽지 않는다).

  python3 orchestration/tools/howto.py '한도 정지'      # 그 말이 제목·머리말에 든 항목 하나(아래 딸린 줄 포함)
  python3 orchestration/tools/howto.py --list           # 문서별 항목 목록(제목과 굵은 머리말)
  python3 orchestration/tools/howto.py --list stall     # 그 문서만
옵션: --max-chars 1800 · --full · --file <문서 이름 일부>

매니저 명세는 매 호출마다 다시 읽힌다. 깨어날 때마다 필요한 것만 명세에 두고, 드물게 쓰는 절차·정지 점검 줄 풀이·도구 표는
orchestration/sessions/procedures/*.md에 둔다. 정지 점검 줄이나 [판단] 줄을 처리할 때 그 줄의 머리말로 이 도구를 부른다.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

DIRS = ("orchestration/sessions/procedures", "orchestration/sessions")


def docs(repo, only=""):
    """찾을 문서. 매니저 명세(MANAGER*.md)는 매니저 문맥에 이미 있으므로 이름을 대지 않으면 뺀다."""
    out = []
    for d in DIRS:
        for f in sorted((Path(repo) / d).glob("*.md")):
            if f.name.startswith("MASTER") or (only and only.lower() not in f.name.lower()) or (not only and f.name.startswith("MANAGER")):
                continue
            out.append(f)
    return out


BUL = re.compile(r"^(\s*)(?:[-*]|\d+\.)\s+(.*)$")


def lead(text):
    """항목의 머리말: 굵은 글씨가 앞쪽에 있으면 그것, 없으면 첫 ':'·'('·'→' 앞까지."""
    m = re.match(r"\*\*(.+?)\*\*", text)
    t = m.group(1) if m else re.split(r"[:(→]", text, maxsplit=1)[0]
    return t.strip(" :.,*")[:60]


def items(path):
    """문서 → [(제목, 글, 종류)] — '#' 절, '- ' 항목(딸린 줄 포함. 딸린 항목도 저마다 하나), 표의 줄."""
    out, lines = [], path.read_text(encoding="utf-8").splitlines()
    sec = ""
    for i, ln in enumerate(lines):
        if re.match(r"^#{1,4}\s", ln):
            sec = ln.lstrip("# ").strip()
            j = i + 1
            while j < len(lines) and not re.match(r"^#{1,4}\s", lines[j]):
                j += 1
            out.append((sec, "\n".join(lines[i:j]).rstrip(), "절"))
            continue
        m = BUL.match(ln)
        if m:
            ind, j = len(m.group(1)), i + 1
            while j < len(lines) and not re.match(r"^#{1,4}\s", lines[j]):
                nxt = lines[j]
                if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= ind:
                    break
                j += 1
            out.append((lead(m.group(2)), "\n".join(x[ind:] if x[:ind].strip() == "" else x for x in lines[i:j]).rstrip(), "항목"))
        elif ln.lstrip().startswith("|") and not set(ln.strip()) <= set("|-: ") and ln.count("|") > 2:
            out.append((ln.strip().strip("|").split("|")[0].strip(" *`"), ln.strip(), "표"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="절차 문서의 항목 하나 보기")
    ap.add_argument("key", nargs="*")
    ap.add_argument("--list", action="store_true"), ap.add_argument("--file", default="")
    ap.add_argument("--max-chars", dest="max_chars", type=int, default=1800), ap.add_argument("--full", action="store_true")
    ap.add_argument("--repo")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    if a.list:
        for f in docs(repo, a.file or (a.key[0] if a.key else "")):
            names = [t for t, _, k in items(f) if k != "표" and t]
            print(f"{f.name}: " + " · ".join(dict.fromkeys(n[:28] for n in names)))
        return 0
    if not a.key:
        ap.print_usage()
        return 2
    key = " ".join(a.key).lower()
    hits = []
    for f in docs(repo, a.file):
        for title, text, kind in items(f):
            tl = title.lower().lstrip("'`\"‘“ ")
            rank = 0 if tl.startswith(key) else (1 if key in tl else (2 if key in text.split("\n", 1)[0].lower() else (3 if key in text.lower() else None)))
            if rank is not None:
                hits.append((rank, {"항목": 0, "표": 1, "절": 2}[kind], len(text), f.name, title, text))
    if not hits:
        print(f"'{' '.join(a.key)}'가 든 항목이 없다 → howto.py --list", file=sys.stderr)
        return 1
    hits.sort(key=lambda x: x[:3])
    _, _, _, name, title, text = hits[0]
    lim = 0 if a.full else max(200, a.max_chars)
    print(f"[{name}] " + (text if not lim or len(text) <= lim else text[:lim] + f"\n… (+{len(text) - lim}자: --full)"))
    rest = list(dict.fromkeys(f"{n}: {t[:30]}" for _, _, _, n, t, _ in hits[1:] if t != title))[:6]
    if rest:
        print("\n다른 곳: " + " · ".join(rest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
