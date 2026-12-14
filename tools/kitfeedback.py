#!/usr/bin/env python3
"""키트 피드백을 한 파일에 모은다. 번호는 도구가 매긴다(여러 세션이 함께 써도 겹치지 않는다).

  python3 orchestration/tools/kitfeedback.py add --title '<한 줄 제목>' --seen '<관찰>' [--cost '<비용>'] [--idea '<제안>'] [--by 매니저]
  python3 orchestration/tools/kitfeedback.py list            # 번호와 제목
  python3 orchestration/tools/kitfeedback.py path            # 파일 경로

파일은 <git 공용 폴더>/orca-kit/kit-feedback.md(커밋되지 않는다. 모든 워크트리가 같은 파일을 본다). 다른 곳이면 KIT_FEEDBACK_FILE.
번호는 파일 잠금 안에서 '지금 가장 큰 번호 + 1'로 정한다 — 마스터와 매니저들이 손으로 번호를 매기다 같은 번호가 두 번 쓰이고,
'번호가 없으면 넣는' 검사 때문에 항목이 빠진 일이 있었다.
항목에 개인 이메일·내부 호스트 주소·계정 이름을 적지 않는다(이 파일은 키트 저장소 담당에게 넘어간다).
"""
import argparse
import datetime as dt
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

HEAD_RX = re.compile(r"^###\s+KF-(\d+)\b(.*)$", re.M)


def fb_path(repo):
    env = os.environ.get("KIT_FEEDBACK_FILE")
    if env:
        return Path(env)
    g = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True).stdout.strip() or ".git"
    gd = Path(g) if os.path.isabs(g) else (Path(repo) / g)
    return gd.resolve() / "orca-kit" / "kit-feedback.md"


def add(repo, a):
    p = fb_path(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    with kitlib.locked(repo, path=p.with_suffix(".lock")):
        text = p.read_text(encoding="utf-8") if p.is_file() else "# 키트 피드백\n\n각 항목: 관찰 → 비용 → 제안. 번호는 kitfeedback.py가 매긴다.\n"
        n = max([int(x) for x, _ in HEAD_RX.findall(text)] or [0]) + 1
        one = lambda s: " ".join(str(s or "").split())  # noqa: E731
        block = [f"### KF-{n:02d} {one(a.title)}", f"- 관찰: {one(a.seen)}"]
        if a.cost:
            block.append(f"- 비용: {one(a.cost)}")
        if a.idea:
            block.append(f"- 제안: {one(a.idea)}")
        block.append(f"- 기록: {dt.datetime.now():%Y-%m-%d %H:%M}" + (f" · {one(a.by)}" if a.by else ""))
        p.write_text(text.rstrip("\n") + "\n\n" + "\n".join(block) + "\n", encoding="utf-8")
    print(f"KF-{n:02d} 기록: {p}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="키트 피드백 모으기(번호는 도구가 매긴다)")
    ap.add_argument("--repo")
    sp = ap.add_subparsers(dest="cmd", required=True)
    pa = sp.add_parser("add")
    pa.add_argument("--title", required=True), pa.add_argument("--seen", required=True, help="관찰한 것")
    pa.add_argument("--cost", default="", help="든 비용(왕복·호출·시간)"), pa.add_argument("--idea", default="", help="제안")
    pa.add_argument("--by", default="", help="적은 세션(마스터·매니저 등)")
    sp.add_parser("list"), sp.add_parser("path")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    if a.cmd == "add":
        return add(repo, a)
    p = fb_path(repo)
    if a.cmd == "path":
        print(p)
        return 0
    text = p.read_text(encoding="utf-8") if p.is_file() else ""
    rows = HEAD_RX.findall(text)
    for num, title in rows:
        print(f"KF-{int(num):02d}{title.rstrip()}")
    nums = [num for num, _ in rows]
    dup = [n_ for n_ in set(nums) if nums.count(n_) > 1]
    if dup:
        print(f"번호 겹침: {', '.join('KF-' + d for d in sorted(set(dup)))} — 손으로 고친 흔적이다. 뒤에 나온 것의 번호를 바꾼다", file=sys.stderr)
    if not rows:
        print(f"항목 없음 ({p})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
