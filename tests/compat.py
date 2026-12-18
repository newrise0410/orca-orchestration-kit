#!/usr/bin/env python3
"""이식성 점검: 키트가 약속한 가장 낮은 환경(macOS 기본 /bin/bash 3.2 · /usr/bin/python3 3.9)에서 깨지는 꼴을 찾는다.

  python3 tests/compat.py [키트 폴더]        # 기본: 이 파일의 상위 폴더. 문제가 있으면 종료 코드 1
  KIT_MIN_PYTHON=/path/to/python3.9 python3 tests/compat.py   # 최소 판 파이썬을 직접 지정

1) 셸: 중괄호 없는 `$이름` 바로 뒤에 비ASCII 바이트(한글 등). bash 3.2는 UTF-8 로캘에서 한글 첫 바이트를 변수 이름으로 읽어
   `set -u`면 그 자리에서 죽는다(현장: run_logged.sh가 시간 제한 때 명령을 죽이기 전에 rc 1로 끝남). `${이름}`으로 쓴다.
2) 셸: bash 4+ 기능(${x^^}·declare -A·mapfile·|& 등)을 찾고, 모든 셸 스크립트를 /bin/bash(있으면)로 `bash -n` 문법 확인.
3) 파이썬: 모든 .py를 최소 판(kitlib.MIN_PYTHON)으로 컴파일한다(예: f-string 식 안의 역슬래시는 3.12 전에는 SyntaxError).
   그 판의 인터프리터를 못 찾으면 건너뛰었다고 알리고 실패로 치지 않는다(--strict면 실패).
4) 파이썬: 비ASCII가 든 1000바이트 넘는 줄. 3.9는 스크립트 파일을 직접 실행할 때(파일 토크나이저) 이런 줄을 'Non-UTF-8 code'
   SyntaxError로 거절한다(약 1 KiB 경계에 여러 바이트 글자가 걸리면. compile()·import로는 재현되지 않아 3)이 못 잡는다).
이 파일도 최소 판에서 돌아야 한다(표준 라이브러리만).
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

VAR_NONASCII = re.compile(rb"(?<![\\$])\$([A-Za-z_][A-Za-z0-9_]*)(?=[\x80-\xff])")
# /bin/bash 3.2(macOS)에 없는 bash 4+ 기능. `bash -n`은 확장을 실행하지 않아 못 잡는다(${x^^}는 실행할 때 bad substitution)
BASH4 = re.compile(rb"\$\{[A-Za-z_][A-Za-z0-9_]*(\^\^?|,,?)\}|\$\{[A-Za-z_][A-Za-z0-9_]*@[QEPAa]\}|\b(declare|local|typeset) -A\b|\b(mapfile|readarray|coproc)\b"
                   rb"|&>>|\|&|;;&|\bwait -n\b|\[\[ -v |shopt -s (globstar|lastpipe)|\$EPOCH(SECONDS|REALTIME)")
# GNU 전용 옵션(macOS BSD 도구에 없다). sed -i 뒤에 빈 접미사('')가 없으면 GNU 꼴. GNU·BSD를 가르는 줄(sed --version)은 뺀다
GNU_ONLY = re.compile(rb"\bsed -i(?!\s*(''|\"\"))|\bdate -d\b|\bcp --parents\b|\breadlink -f\b|\bstat -c\b|\bsetsid\b")
# Python이 셸에 넘기는 명령 문자열 안의 GNU 전용 명령(v0.35.1: kit.py의 'setsid nohup …'이 macOS에서 대시보드를 못 띄웠다)
PY_GNU = re.compile(rb"""["'][^"'#]*\bsetsid\b""")
# BSD에서 다르게 도는 꼴: 한 줄 sed의 `s/…/…/}`(BSD는 } 앞에 ;가 있어야 한다) · 빈칸이 붙는 BSD wc의 수를 문자열로 견주기(-eq로, 또는 tr -d ' ')
BSD_DIFF = re.compile(rb"\bsedi? [^|]*\{[^}]*\bs/(?:[^/\\]|\\.)*/(?:[^/\\]|\\.)*/[gp0-9]*\}|\$\([^()|]*\bwc -[lc][^()|]*\)\"? ==? \"?[0-9]")
TRAIL_COMMENT = re.compile(rb"\s#\s.*$")
LONG_LINE = 1000   # 바이트. 3.9 파일 토크나이저가 한 번에 읽는 약 1 KiB보다 조금 작게
SHEBANG_SH = re.compile(rb"#!.*\b(ba)?sh\b")


def files(root):
    p = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "-co", "--exclude-standard"], capture_output=True)
    if p.returncode == 0 and p.stdout:
        return [root / f for f in p.stdout.decode("utf-8", "replace").split("\0") if f]
    return [f for f in root.rglob("*") if f.is_file() and ".git" not in f.parts]


def shell_files(fs):
    out = []
    for f in fs:
        if f.suffix == ".sh":
            out.append(f)
            continue
        if f.suffix in ("", ".bash") and f.is_file():
            try:
                with open(f, "rb") as h:
                    if SHEBANG_SH.match(h.readline()):
                        out.append(f)
            except OSError:
                pass
    return out


def min_python(root):
    t = (root / "tools" / "kitlib.py").read_text(encoding="utf-8")
    m = re.search(r"^MIN_PYTHON = \((\d+), (\d+)\)", t, re.M)
    return (int(m.group(1)), int(m.group(2))) if m else (3, 9)


def find_python(ver):
    """그 판(major.minor)의 인터프리터 경로. 없으면 None."""
    want = "%d.%d" % ver
    cands = [os.environ.get("KIT_MIN_PYTHON", ""), shutil.which("python" + want) or "", "/usr/bin/python3", shutil.which("python3") or ""]
    if shutil.which("uv"):
        p = subprocess.run(["uv", "python", "find", "--no-project", want], capture_output=True, text=True)   # 내려받지 않는다(찾기만)
        cands.append(p.stdout.strip() if p.returncode == 0 else "")
    if shutil.which("pyenv"):
        p = subprocess.run(["pyenv", "versions", "--bare"], capture_output=True, text=True)
        root = subprocess.run(["pyenv", "root"], capture_output=True, text=True).stdout.strip()
        for v in (p.stdout.split() if p.returncode == 0 else []):
            if v == want or v.startswith(want + "."):
                cands.append(os.path.join(root, "versions", v, "bin", "python3"))
    for c in cands:
        if not c or not os.access(c, os.X_OK):
            continue
        p = subprocess.run([c, "-c", "import sys;print('%d.%d' % sys.version_info[:2])"], capture_output=True, text=True)
        if p.returncode == 0 and p.stdout.strip() == want:
            return c
    return None


COMPILE = r"""
import sys
bad = 0
for f in sys.argv[1:]:
    try:
        with open(f, encoding="utf-8") as h:
            compile(h.read(), f, "exec", dont_inherit=True)
    except SyntaxError as e:
        bad += 1
        print("%s:%s: %s" % (f, e.lineno, e.msg))
sys.exit(1 if bad else 0)
"""


def main(argv):
    strict = "--strict" in argv
    args = [a for a in argv if a != "--strict"]
    root = Path(args[0] if args else Path(__file__).resolve().parent.parent).resolve()
    fs = files(root)
    problems = []
    shs = shell_files(fs)
    for f in shs:
        for i, ln in enumerate(f.read_bytes().split(b"\n"), 1):
            for m in VAR_NONASCII.finditer(ln):
                problems.append("%s:%d: $%s 바로 뒤에 비ASCII → ${%s}로 (bash 3.2 + UTF-8에서 변수 이름으로 읽힌다)"
                                % (f.relative_to(root), i, m.group(1).decode(), m.group(1).decode()))
            if not ln.lstrip().startswith(b"#"):
                for m in BASH4.finditer(ln):
                    problems.append("%s:%d: bash 4+ 기능 %r — macOS /bin/bash 3.2에 없다" % (f.relative_to(root), i, m.group(0).decode("utf-8", "replace")))
                code = TRAIL_COMMENT.sub(b"", ln)
                if b"sed --version" not in code:
                    for m in GNU_ONLY.finditer(code):
                        problems.append("%s:%d: GNU 전용 %r — macOS(BSD)에서 다르게 돈다" % (f.relative_to(root), i, m.group(0).decode("utf-8", "replace")))
                for m in BSD_DIFF.finditer(code):
                    problems.append("%s:%d: %r — BSD sed·wc에서 다르게 돈다(} 앞에 ; · 수는 -eq로)" % (f.relative_to(root), i, m.group(0).decode("utf-8", "replace")[-60:]))
    bash = "/bin/bash" if os.access("/bin/bash", os.X_OK) else shutil.which("bash")
    if bash:
        for f in shs:
            p = subprocess.run([bash, "-n", str(f)], capture_output=True, text=True)
            if p.returncode != 0:
                problems.append("%s: %s -n 실패: %s" % (f.relative_to(root), bash, (p.stderr or "").strip()[:300]))
    ver = min_python(root)
    py = find_python(ver)
    pys = [str(f) for f in fs if f.suffix == ".py"]
    for f in pys:
        for i, ln in enumerate(Path(f).read_bytes().split(b"\n"), 1):
            if not ln.lstrip().startswith(b"#"):
                for m in PY_GNU.finditer(ln):
                    problems.append("%s:%d: 셸 명령 문자열에 GNU 전용 %r — macOS에 없다(subprocess의 start_new_session=True로)"
                                    % (Path(f).relative_to(root), i, m.group(0).decode("utf-8", "replace")[-40:]))
            if len(ln) > LONG_LINE and re.search(rb"[\x80-\xff]", ln):
                problems.append("%s:%d: 비ASCII가 든 %d바이트 줄 → 나눠 쓴다(Python 3.9가 스크립트로 실행할 때 Non-UTF-8 code SyntaxError)"
                                % (Path(f).relative_to(root), i, len(ln)))
    note = ""
    if py:
        p = subprocess.run([py, "-c", COMPILE, *pys], capture_output=True, text=True)
        if p.returncode != 0:
            problems += ["Python %d.%d 컴파일 실패 %s" % (ver[0], ver[1], ln) for ln in p.stdout.splitlines()] or [p.stderr.strip()[:300]]
        note = "Python %d.%d(%s)로 .py %d개 컴파일" % (ver[0], ver[1], py, len(pys))
    else:
        note = "Python %d.%d 인터프리터를 못 찾아 컴파일 확인을 건너뜀(KIT_MIN_PYTHON으로 지정)" % ver
        if strict:
            problems.append(note)
    for x in problems:
        print(x)
    print("compat: 셸 %d개(%s) · %s · 문제 %d" % (len(shs), bash or "bash 없음", note, len(problems)))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
