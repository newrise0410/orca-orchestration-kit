#!/usr/bin/env python3
"""추적표·의사결정기록·TBD·작업 목록에서 ID나 낱말이 든 줄만 본다(문서를 grep으로 넓게 훑지 않는다).

  python3 orchestration/tools/look.py R-API-001          # 작업 한 줄 · 카드의 다음 행동 · 추적표 행 · 그 ID가 나온 결정
  python3 orchestration/tools/look.py D-56 allowlist     # 여러 낱말(어느 하나라도 든 줄)
옵션: --max 5(원천마다 줄 수) · --width 240(한 줄 글자 수) · --all(상한 없이)

원천: tasks.yaml(보관 포함) · 작업 카드 · kit.yaml paths.rtm · paths.tbd · paths.decisions(기본 docs/07_process/02_의사결정기록_*.md)
· paths.decisions_pending. 매니저 문맥의 14%가 이 문서들을 grep으로 훑은 것이었다(현장).
"""
import argparse
import glob
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import report  # noqa: E402


def grep(repo, pattern, keys, limit, width):
    out, more = [], 0
    for f in sorted(glob.glob(str(Path(repo) / pattern))):
        try:
            lines = Path(f).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for n, ln in enumerate(lines, 1):
            low = ln.lower()
            if any(k in low for k in keys) and not set(ln.strip()) <= set("|-: "):
                if limit and len(out) >= limit:
                    more += 1
                    continue
                s = " ".join(ln.split())
                out.append(f"  {Path(f).name}:{n}: {s[:width]}" + (" …" if width and len(s) > width else ""))
    return out, more


def main(argv=None):
    ap = argparse.ArgumentParser(description="ID·낱말로 한 줄 조회")
    ap.add_argument("keys", nargs="+")
    ap.add_argument("--max", type=int, default=5), ap.add_argument("--width", type=int, default=240), ap.add_argument("--all", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    limit, width = (0, 0) if a.all else (max(1, a.max), max(40, a.width))
    keys = [k.lower() for k in a.keys]
    _, tasks = kitlib.all_tasks(repo, cfg)
    found = False
    hit = [t for i, t in tasks.items() if any(k == str(i).lower() for k in keys)] \
        or [t for i, t in tasks.items() if any(k in str(i).lower() or k in str(t.get("title", "")).lower() for k in keys)]
    for t in hit[:limit or None]:
        found = True
        print(f"task {t['id']}: {t.get('status', '?')}" + (f" · HOLD {str(t['hold'])[:100]}" if t.get("hold") else "")
              + f" · {str(t.get('title', ''))[:70]}" + (f" · deps {','.join(kitlib.as_list(t.get('deps')))}" if t.get("deps") else ""))
        c = report.read_card(repo, str(t["id"]))
        if c.get("next"):
            print(f"  next: {c['next']}" + (f" · open {len(c.get('open') or [])}" if c.get("open") else ""))
    if len(hit) > (limit or len(hit)):
        print(f"  … 작업 {len(hit) - limit}건 더(--all)")
    for label, key, default in (("rtm", "paths.rtm", "docs/01_requirements/01_요구사항추적표_*.md"),
                                ("decisions", "paths.decisions", "docs/07_process/02_의사결정기록_*.md"),
                                ("tbd", "paths.tbd", "docs/01_requirements/02_TBD관리대장_*.md"),
                                ("pending", "paths.decisions_pending", "orchestration/state/decisions_pending.md")):
        rows, more = grep(repo, str(kitlib.cfg_get(cfg, key, default) or default), keys, limit, width)
        if rows:
            found = True
            print(f"{label}:")
            print("\n".join(rows) + (f"\n  … {more}줄 더(--all 또는 낱말을 좁힌다)" if more else ""))
    if not found:
        print(f"없다: {' '.join(a.keys)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
