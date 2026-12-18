#!/usr/bin/env python3
"""바뀐 파이썬 파일을 import로 거꾸로 따라가 그 변경이 닿는 시험 파일만 고른다(부분 시험).

  python3 orchestration/tools/affected.py --base int/common                          # 고른 시험(한 줄에 하나)
  python3 orchestration/tools/affected.py --base int/common --cmd 'pytest -q {tests}'  # 경로를 채운 명령(돌리지는 않는다)
  python3 orchestration/tools/affected.py --base int/common --json                   # {tests, unmapped, why, full}

바뀐 파일: git diff <기준>...HEAD + 커밋하지 않은 변경(새 파일 포함).
고르는 법: 저장소의 .py에서 import를 읽고(문장은 정규식으로 찾아 ast로 읽는다. 못 읽으면 정규식) 거꾸로 따라간다 —
바뀐 파일을 바로·건너서 import하는 시험(test_*.py · *_test.py), 바뀐 시험 파일 자신, 바뀐(또는 import로 닿은) conftest.py 아래의 시험.
절대 import는 저장소 루트·src/·그 파일의 패키지 밖 첫 폴더(스크립트·pytest가 sys.path에 넣는 곳)에서, 상대 import는 그 파일의 패키지에서 찾는다.
어디서도 못 찾은 이름은 끝이 같은 모듈(셋까지)에 댄다(sys.path를 손으로 고친 시험).
모듈 시험 폴더를 통째로 돌리면 부분 시험이 45~120분 걸렸다(현장) — 계약 시험·기동 확인(smoke)은 여기서 고르지 않으니 함께 돌린다.
대지 못한 파일(.py가 아닌 파일 · 아무도 import하지 않는 패키지 밖 .py)은 따로 알린다: 그 변경은 고른 시험이 보증하지 않는다.
끝 코드: 0(고른 시험이 없어도 0) · 2(인자·git 오류) · 3(고르지 못함: 파이썬 파일이 너무 많다 → 전체 시험)
라이브러리: select(tree, changed) — tree는 gate.py의 FsTree·GitTree와 같은 꼴(exists·isfile·ls·read).
"""
import argparse
import ast
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "build", "dist"}
TEST_RX = re.compile(r"^(?:test_.*|.*_test)\.py$")
# import 문 하나(이 자리에서 시작하는 것). 괄호로 여러 줄에 걸친 것과 \ 이음 줄을 함께 잡는다. 문서 문자열 안의 것도 잡히지만 시험을 더 고를 뿐이다
STMT_RX = re.compile(r"[ \t]*(from(?=[ \t.])[ \t]*[\w.]+[ \t]+import\b[ \t]*(?:\([^)]*\)|(?:[^\n;#\\]|\\\n)*)"
                     r"|import[ \t]+(?:[^\n;#\\]|\\\n)*)")
SEP_RX = re.compile(r"[;:]")
DYN_RX = re.compile(r"""(?:import_module|__import__)\(\s*['"]([\w.]+)['"]""")
STDLIB = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names)


def ignored(p):
    """색인·변경에서 빼는 경로(.git · node_modules · 가상 환경 · 빌드 산출물 · 숨은 폴더 아래)."""
    return any(x in SKIP_DIRS or x.startswith(".") for x in p.split("/")[:-1])


def is_test(p):
    return bool(TEST_RX.match(p.rsplit("/", 1)[-1]))


def _dir(p):
    return p.rsplit("/", 1)[0] if "/" in p else ""


def _rx_names(stmt):
    """ast로 못 읽은 import 문 → [(level, 모듈, [이름])] (정규식)."""
    s = " ".join(stmt.replace("\\\n", " ").replace("(", " ").replace(")", " ").split())
    m = re.match(r"from\s*(\.*)\s*([\w.]*)\s+import\s+(.*)", s)
    if m:
        names = [x.strip().split(" as ")[0].strip() for x in m.group(3).split(",")]
        return [(len(m.group(1)), m.group(2), [x for x in names if re.match(r"^(?:\w+|\*)$", x)])]
    m = re.match(r"import\s+(.*)", s)
    if not m:
        return []
    mods = [x.strip().split(" as ")[0].strip() for x in m.group(1).split(",")]
    return [(0, x, []) for x in mods if re.match(r"^[\w.]+$", x)]


def imports(text):
    """파일 글 → [(level, 모듈, [이름])]. 파일 전체를 ast로 읽으면 파일 5천 개에 10초를 넘겨, 'import' 낱말이 든 줄에서
    import 문(줄 머리 · ; 뒤 · : 뒤)만 찾아 하나씩 ast로 읽는다."""
    out, stmts = [], []
    i, last = text.find("import"), -1
    while i >= 0:
        ls = text.rfind("\n", 0, i) + 1
        if ls != last:                                         # 이 줄은 처음 본다
            last = ls
            for s in [ls] + [m.end() for m in SEP_RX.finditer(text, ls, i)]:
                m = STMT_RX.match(text, s)
                if m:
                    stmts.append(m.group(1).strip())
        i = text.find("import", i + 6)
    for stmt in stmts:
        try:
            body = ast.parse(stmt).body
        except (SyntaxError, ValueError):
            out += _rx_names(stmt)
            continue
        for n in body:
            if isinstance(n, ast.Import):
                out += [(0, a.name, []) for a in n.names]
            elif isinstance(n, ast.ImportFrom):
                out.append((n.level or 0, n.module or "", [a.name for a in n.names]))
    if "import_module" in text or "__import__" in text:
        out += [(0, x, []) for x in DYN_RX.findall(text)]
    return out


def _git(repo, *args, data=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, timeout=120)


def _z(b):
    return [x for x in b.decode("utf-8", "surrogateescape").split("\0") if x]


def _listing(tree):
    """저장소의 .py 경로(저장소 기준)와 읽는 함수. 워크트리(r)는 git ls-files(.gitignore를 따른다), 커밋(repo·rev)은 git 한 번에 읽는다."""
    if getattr(tree, "r", None) is not None:
        root = Path(tree.r)
        try:
            out = _git(root, "ls-files", "-z", "-co", "--exclude-standard")
            names = _z(out.stdout) if out.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            names = None
        if names is None:          # git이 아니면 폴더를 걷는다
            names = []
            for d, ds, fs in os.walk(root):
                ds[:] = sorted(x for x in ds if x not in SKIP_DIRS and not x.startswith("."))
                rel = Path(d).relative_to(root).as_posix()
                names += [f if rel == "." else f"{rel}/{f}" for f in fs if f.endswith(".py")]
        else:                      # 색인에는 있어도 워크트리에서 지운 파일은 뺀다
            names = [x for x in dict.fromkeys(names) if x.endswith(".py") and (root / x).is_file()]

        def read(p):
            try:
                with open(root / p, encoding="utf-8", errors="replace") as fh:
                    return fh.read()
            except OSError:
                return ""
        return names, read, None
    if getattr(tree, "repo", None) is not None and getattr(tree, "rev", None):
        try:
            out = _git(tree.repo, "ls-tree", "-r", "-z", "--name-only", tree.rev)
        except (OSError, subprocess.TimeoutExpired):
            out = None
        if out is not None and out.returncode == 0:
            return _z(out.stdout), None, tree
    names = []

    def walk(d, depth=0):          # 그 밖의 나무: ls로 걷는다(느리다)
        for x in tree.ls(d):
            p = x if d == "." else f"{d}/{x}"
            if x.endswith(".py"):
                names.append(p)
            elif x not in SKIP_DIRS and not x.startswith(".") and depth < 30:
                walk(p, depth + 1)
    walk(".")
    return names, tree.read, None


def _batch_read(tree, paths):
    """커밋의 파일 여럿을 git cat-file --batch 한 번에 → {경로: 글}."""
    ok = [p for p in paths if "\n" not in p]
    try:
        out = _git(tree.repo, "cat-file", "--batch", data="".join(f"{tree.rev}:{p}\n" for p in ok).encode("utf-8", "surrogateescape"))
    except (OSError, subprocess.TimeoutExpired):
        return {}
    buf, pos, texts = out.stdout, 0, {}
    for p in ok:
        nl = buf.find(b"\n", pos)
        if nl < 0:
            break
        head = buf[pos:nl].split()
        pos = nl + 1
        if len(head) == 3 and head[2].isdigit():
            size = int(head[2])
            if head[1] == b"blob":
                texts[p] = buf[pos:pos + size].decode("utf-8", "replace")
            pos += size + 1
    return texts


def select(tree, changed, roots=None, max_files=6000):
    """바뀐 파일(저장소 기준 경로) → {tests, unmapped, why, full}.
    tests: 고른 시험 파일(정렬) · unmapped: 대지 못한 바뀐 파일(.py가 아닌 것 · 아무도 import하지 않는 패키지 밖 .py)
    why: 한 줄 · full: 고르지 못했다(파이썬 파일이 max_files보다 많다) → 전체 시험."""
    changed = list(dict.fromkeys(re.sub(r"^\./", "", str(c).strip()) for c in changed or []))
    changed = [c for c in changed if c and not ignored(c)]
    unmapped = [c for c in changed if not c.endswith(".py")]
    cpy = [c for c in changed if c.endswith(".py")]

    def res(tests, why, full=False):
        return {"tests": sorted(set(tests)), "unmapped": sorted(unmapped), "why": why, "full": full}

    if not cpy:
        return res([], "바뀐 파이썬 파일 없음" + (f" · 대지 못한 파일 {len(unmapped)}개" if unmapped else ""))
    names, read, gt = _listing(tree)
    py = [p for p in names if p.endswith(".py") and not ignored(p)]
    if len(py) > max_files:
        return res([], f"파이썬 파일 {len(py)}개 > {max_files}: 고르지 않는다(전체 시험)", True)
    if gt is not None:
        texts = _batch_read(gt, py)
        read = texts.get
    files = set(py) | set(cpy)                                 # 지운 파일도 넣는다: 그것을 import하던 시험이 깨진다
    dirs = set()
    for p in files:
        d = _dir(p)
        while d and d not in dirs:
            dirs.add(d)
            d = _dir(d)
    inits = {_dir(p) for p in files if p.endswith("__init__.py") and p.rsplit("/", 1)[-1] == "__init__.py"}
    roots = [re.sub(r"^\.?/?|/+$", "", str(r)) for r in (roots if roots is not None else ["", "src"])]
    roots = list(dict.fromkeys(r for r in roots if r == "" or r in dirs))
    by_last = {}
    for p in files:
        stem = p[:-3]
        if stem.endswith("/__init__") or stem == "__init__":
            stem = _dir(p)
        if stem:
            by_last.setdefault(stem.rsplit("/", 1)[-1], []).append((stem.replace("/", "."), p))

    def find(base, parts):
        """base 아래에서 parts의 가장 긴 앞부분이 닿는 파일들(지나는 패키지의 __init__.py 포함) | None(이 바탕에 없다)."""
        hit, cur, ok = [], base, False
        for x in parts:
            cur = f"{cur}/{x}" if cur else x
            if cur in inits:
                hit.append(cur + "/__init__.py")
            elif cur + ".py" in files:
                hit.append(cur + ".py")
                return hit
            elif cur in dirs:                                  # 이름공간 패키지(__init__.py 없는 폴더)
                ok = True
                continue
            else:
                break
        return hit if hit or (ok and cur in dirs) else None

    def suffix(dotted):
        """어느 바탕에서도 못 찾은 이름: 끝이 같은 모듈(sys.path를 손으로 고친 시험). 셋보다 많으면 모르는 것으로 둔다."""
        if not dotted or dotted.split(".")[0] in STDLIB:
            return []
        c = [p for full, p in by_last.get(dotted.rsplit(".", 1)[-1], []) if full == dotted or full.endswith("." + dotted)]
        return c if len(c) <= 3 else []

    rev = {}
    for f in py:
        text = read(f) or ""
        if not text:
            continue
        here = top = _dir(f)
        while top and top in inits:                            # 패키지 밖 첫 폴더: 스크립트·pytest가 sys.path 앞에 넣는 곳
            top = _dir(top)
        bases = list(dict.fromkeys(roots + [top]))
        tg = set()
        if is_test(f) or f.rsplit("/", 1)[-1] == "conftest.py":   # pytest가 시험을 패키지로 읽으면 그 패키지의 __init__.py가 먼저 돈다
            d = here
            while d and d in inits:
                tg.add(d + "/__init__.py")
                d = _dir(d)
        for level, mod, nm in imports(text):
            if level:
                b = here
                for _ in range(level - 1):
                    b = _dir(b)
                mp = [x for x in mod.split(".") if x]
                if b and b in inits:
                    tg.add(b + "/__init__.py")
                for n in ([x for x in nm if x != "*"] or [None]):
                    tg.update(find(b, mp + ([n] if n else [])) or [])
                continue
            mp = [x for x in mod.split(".") if x]
            if not mp:
                continue
            for n in ([x for x in nm if x != "*"] or [None]):
                parts = mp + ([n] if n else [])
                got = False
                for b in bases:
                    h = find(b, parts)
                    if h is not None:
                        tg.update(h)
                        got = True
                if not got:
                    tg.update(suffix(".".join(parts)) or suffix(".".join(mp)))
        tg.discard(f)
        for t in tg:
            rev.setdefault(t, set()).add(f)
    seen, todo = set(cpy), list(cpy)
    while todo:
        for imp in rev.get(todo.pop(), ()):
            if imp not in seen:
                seen.add(imp)
                todo.append(imp)
    exist = set(py)
    tests = {p for p in seen if is_test(p) and p in exist}
    for c in seen:
        if c.rsplit("/", 1)[-1] == "conftest.py":
            d = _dir(c)
            tests.update(p for p in py if is_test(p) and (not d or p.startswith(d + "/")))
    lone = 0
    for c in cpy:
        if is_test(c) or c.rsplit("/", 1)[-1] == "conftest.py" or rev.get(c):
            continue
        if _dir(c) in inits:
            lone += 1                                          # 패키지 안인데 아무도 import하지 않는다: 닿는 시험이 없다
        else:
            unmapped.append(c)                                 # 패키지 밖 스크립트: 시험이 명령으로 부를 수 있다
    why = (f"바뀐 .py {len(cpy)}개 → import로 닿는 시험 {len(tests)}개(파이썬 {len(py)}개)"
           + (f" · 아무도 import하지 않는 .py {lone}개" if lone else "") + (f" · 대지 못한 파일 {len(unmapped)}개" if unmapped else ""))
    return res(tests, why)


class FsTree:
    """워크트리(gate.py의 FsTree와 같은 꼴). select는 r에서 파일을 직접 읽는다."""

    def __init__(self, root):
        self.r = Path(root)

    def exists(self, p):
        return (self.r / p).exists()

    def isfile(self, p):
        return (self.r / p).is_file()

    def ls(self, p):
        try:
            return sorted(os.listdir(self.r / p))
        except OSError:
            return []

    def read(self, p):
        try:
            return (self.r / p).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""


def changed_files(root, base):
    """기준과 갈린 뒤의 커밋 변경 + 커밋하지 않은 변경 + 새 파일(저장소 기준 경로). 이름 바꾸기는 옛 이름·새 이름 둘 다."""
    out = []
    for args in (("diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD"), ("diff", "--name-only", "--no-renames", "-z", "HEAD"),
                 ("ls-files", "-z", "--others", "--exclude-standard")):
        r = _git(root, *args)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace").strip() or " ".join(args))
        out += _z(r.stdout)
    return list(dict.fromkeys(out))


def main(argv=None):
    ap = argparse.ArgumentParser(description="바뀐 파이썬 파일을 import로 따라가 닿는 시험만 고른다(부분 시험)",
                                 epilog="끝 코드: 0(고른 시험이 없어도 0) · 2(인자·git 오류) · 3(고르지 못함 → 전체 시험)")
    ap.add_argument("--base", required=True, help="기준(통합 브랜치 등). 바뀐 파일 = git diff <기준>...HEAD + 커밋하지 않은 변경")
    ap.add_argument("--cmd", default="", help="시험 명령 꼴. {tests} 자리에 고른 경로를 넣어 보인다(돌리지는 않는다). 예) 'pytest -q {tests}'")
    ap.add_argument("--json", action="store_true", help="{tests, unmapped, why, full}을 JSON으로")
    ap.add_argument("--root", action="append", default=None, help="절대 import를 찾을 폴더(저장소 기준, 여러 번). 기본: 저장소 루트와 src")
    ap.add_argument("--max-files", type=int, default=6000, help="파이썬 파일이 이보다 많으면 고르지 않는다(기본 6000)")
    a = ap.parse_args(argv)
    if a.cmd and "{tests}" not in a.cmd:
        print("affected: --cmd에 {tests} 자리가 없다", file=sys.stderr)
        return 2
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=30)
        if top.returncode != 0:
            print("affected: git 저장소 안에서 돌린다", file=sys.stderr)
            return 2
        root = top.stdout.strip()
        if _git(root, "rev-parse", "--verify", "-q", f"{a.base}^{{commit}}").returncode != 0:
            print(f"affected: 기준 '{a.base}'를 찾지 못했다(브랜치·커밋 이름)", file=sys.stderr)
            return 2
        changed = changed_files(root, a.base)
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as e:
        print(f"affected: git 오류: {e}", file=sys.stderr)
        return 2
    r = select(FsTree(root), changed, roots=a.root, max_files=a.max_files)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    elif r["tests"]:
        print(a.cmd.replace("{tests}", " ".join(shlex.quote(p) for p in r["tests"])) if a.cmd else "\n".join(r["tests"]))
    if r["full"]:
        print(f"affected: 고르지 못했다({r['why']}) → 전체 시험을 돌린다", file=sys.stderr)
        return 3
    if not r["tests"]:
        print(f"affected: 고른 시험 없음({r['why']})", file=sys.stderr)
    elif not a.json:
        print(f"affected: {r['why']}", file=sys.stderr)
    if r["unmapped"] and not a.json:
        print(f"affected: import로 대지 못한 파일 {len(r['unmapped'])}개(고른 시험이 보증하지 않는다): "
              + " ".join(r["unmapped"][:8]) + (" …" if len(r["unmapped"]) > 8 else ""), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
