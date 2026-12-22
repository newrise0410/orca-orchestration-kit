#!/usr/bin/env python3
"""병합 관문을 한 번의 호출로: req/<ID> → 통합 브랜치(작업의 base) 병합 → build → 전체 시험 → (스모크) → 기록 → 반영 → status merged.

  orchestration/tools/gate.py <작업ID> [...]      # 관문 실행(여럿이면 비겹침·작은 변경 순으로 정렬해 차례로)
  orchestration/tools/gate.py --ready             # review 상태(hold 없음)이고 검토 통과 기록이 있는 통합 대상 작업을 순서대로 병합
  orchestration/tools/gate.py --plan [작업ID ...] # 파일 겹침·3방향 충돌(git merge-tree)을 미리 재고 병합 순서만 출력
  orchestration/tools/gate.py --dry-run <작업ID>  # 무엇을 할지만
  orchestration/tools/gate.py --no-push <작업ID>  # 원격에는 올리지 않는다

매니저·L1 세션이 손으로 하던 순서(관문 하나에 열 호출 안팎, DESIGN-NOTES 13.2)를 그대로 옮긴 것이다. 판단은 하지 않는다:
충돌·빌드 실패·시험 실패·범위 밖 변경은 고치지 않고 멈춘다(통합 브랜치는 그대로). 그때부터가 사람·세션의 일이다.

- 관문 전용 워크트리(저장소 .git 밖: kitlib.gate_root — KIT_GATE_ROOT · flow.gate.worktree_root · 기본 ~/.cache/orca-kit/gate/<저장소>-<해시>/<브랜치>)에서 돈다.
  .git 아래에 두면 웹 빌드 도구(vite)가 그 경로의 모듈을 내주지 않아 시험이 떨어진다. 로그·잠금·기준 결과는 <공용 git>/orca-kit/gate에 둔다. 메인 체크아웃의 브랜치·파일을 건드리지 않는다(교훈 L-04).
  워크트리는 남겨 둔다(다음 관문의 증분 빌드, 원격 실행의 폴더 이름이 그대로).
- 명령은 kit.yaml project.build_cmd · test_cmd · flow.gate.smoke_cmd. 각각 run_logged.sh(시간 제한 flow.gate.timeout_s, 기본 1500초),
  시험·스모크는 slot.sh test 안에서 돈다. 빈 명령은 건너뛴다.
- 통과하면 관문 기록(<증적 폴더>/<L1 ID>/merge_<ID>.md)을 같이 커밋하고, 통합 브랜치가 그 사이 움직이지 않았을 때만 반영한다.
- 동시 실행(v0.31, 교훈 L-66): 병합은 통합 브랜치마다 워크트리 하나에서 차례로, 서로 다른 통합 브랜치는 함께 돈다. 사전 시험(--check)은
  비어 있는 워크트리(<브랜치> → <브랜치>.c1 → …)를 골라 flow.gate.parallel(기본 = slots.test)개까지 함께 돈다. 1이면 종전대로 하나씩.
- 사전 시험의 범위(v0.31): 바뀐 모듈의 시험과 늘 도는 시험(계약·공용)만 돌린다(flow.pretest). 전체 시험은 병합 관문에서 돈다.
  어느 모듈에도 들지 않는 변경(공용·계약·설정)이 있으면 전체를 돌린다. `--check --dry-run <ID>`가 무엇을 돌릴지 보인다.
- 흔들린 시험(v0.32, 교훈 L-69): 시험이 떨어지면 실패한 시험만 한 번 따로 다시 돌린다(flow.gate.flaky_rerun, 기본 켬 · 실패가 flaky_max 5개 이하일 때).
  다시 돌려 통과하면 관문은 통과로 보고 요약에 '흔들림'을 적는다. 흔들린 시험은 <공용 git>/orca-kit/gate/flaky.jsonl에 쌓인다(`gate.py --flaky`).
- 종료 코드: 0 통과 · 1 관문 실패(build·test·smoke·범위) · 2 전제 불충족 · 3 충돌 · 4 통합 브랜치가 그 사이 움직임
  · 5 (사전 시험만) 통합 브랜치 단독으로도 같은 단계가 떨어진다 — 구현 탓이 아니다(flow.gate.baseline_check)
  · 6 시험을 통과로도 실패로도 볼 수 없다(사람이 본다) · 7 병합 승인이 없거나 승인한 커밋 뒤에 검토하지 않은 커밋이 있다
  · 9 아직 병합되지 않은 다른 작업의 커밋을 합쳐 품고 있다(마지막 줄 '앞 작업: A,B' — advance.py가 그 작업이 병합된 뒤 다시 세운다)
- 묶음 관문(v0.36, --batch, flow.gate.batch): 같은 통합 브랜치의 작업 여럿을 한 후보에 합쳐 build·test·smoke를 한 번만 돈다. 떨어지면 원인 작업을 가려 뺀다.
- 가벼운 작업(v0.36, light.py): 코드를 바꾸지 않은 작업은 build·test·smoke를 건너뛰고, 배포되지 않는 경로만 바꾼 작업은 flow.light.test_cmd를 돈다.
- 승인은 커밋에 묶인다(v0.35, 교훈 L-85, approval.py): 병합 직전에 '검토한 커밋 == 지금 합칠 커밋'을 본다. 직접 확인했으면 `gate.py <ID> --approve '<까닭>'`.
- 흔들림으로 넘기지 않는 시험(v0.35): flow.gate.flaky_never에 맞는 시험(동시성·보안·무결성)은 따로 돌려 통과해도 자동으로 넘기지 않고 멈춘다(6).
- 긴 시험이 도는 동안에는 업그레이드 잠금을 놓는다(v0.35, 교훈 L-86): 키트 적용이 한 시간 넘는 관문을 기다리지 않는다. 관문은 시작한 판으로 끝까지 돈다.
"""
import argparse
import hashlib
import json
import contextlib
import os
import re
import shlex
import subprocess
import tempfile
import sys
import time
from pathlib import Path, PurePosixPath

T = Path(__file__).resolve().parent
sys.path.insert(0, str(T))
if __name__ == "__main__":      # light.py 등이 'import gate'로 디스크에서 다시 읽지 않게: 도는 관문은 시작한 판 하나만 쓴다
    sys.modules.setdefault("gate", sys.modules[__name__])
import approval  # noqa: E402
import jobs  # noqa: E402
import kitlib  # noqa: E402
import store  # noqa: E402
import task_status  # noqa: E402
from approval import tip  # noqa: E402


def git(repo, *args, check=True):
    # 경로를 따옴표·8진 이스케이프 없이 받는다(KF-21: 한글 파일 이름이 pretest ignore·모듈 판별에 맞지 않아 사전 시험이 전체로 돌았다).
    # 경로를 내는 git 명령(diff --name-only·status --porcelain·ls-tree)을 부르는 곳이 여럿이라 여기서 한 번에 켠다
    p = subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *args], capture_output=True, text=True)
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {(p.stderr or p.stdout).strip()}")
    return p.stdout.strip() if check else p


def wt_of(repo, b):
    cur = None
    for ln in git(repo, "worktree", "list", "--porcelain").splitlines():
        if ln.startswith("worktree "):
            cur = ln[9:]
        elif ln == f"branch refs/heads/{b}":
            return cur
    return None


def glob_rx(p):
    """경로 glob → 정규식. `*`·`?`는 한 경로 마디 안에서만, `**`는 마디를 넘는다(`a/**/x.py`는 `a/x.py`도 맞는다). 끝이 `/`면 그 아래 전부."""
    out, i = "", 0
    while i < len(p):
        c = p[i]
        if p.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif p.startswith("**", i):
            out, i = out + ".*", i + 2
        elif c == "*":
            out, i = out + "[^/]*", i + 1
        elif c == "?":
            out, i = out + "[^/]", i + 1
        elif c == "[":
            j = i + 1
            if j < len(p) and p[j] == "!":
                j += 1
            if j < len(p) and p[j] == "]":   # 맨 앞의 `]`는 글자다(`[]]`, `[!]]`)
                j += 1
            j = p.find("]", j)
            if j < 0:                        # 닫는 괄호가 없으면 `[`는 글자
                out, i = out + re.escape(c), i + 1
                continue
            body = p[i + 1:j]
            neg = body.startswith("!")
            body = re.sub(r"([\\\[\]^])", r"\\\1", body[1:] if neg else body)
            # 문자 클래스도 한 마디 안의 한 글자다: `/`는 맞지 않는다(부정 클래스 포함)
            out, i = out + ("[^/" + body + "]" if neg else "(?!/)[" + body + "]"), j + 1
        else:
            out, i = out + re.escape(c), i + 1
    return re.compile("^" + out + ("" if not p.endswith("/") else ".*") + "$")


def in_scope(f, allow):
    for p in allow:
        p = p.strip().replace("\\", "/")     # Windows에서 적은 경로(docs\\06_evidence\\X/)도 git 경로와 같은 꼴로 본다(현장 KF-10)
        if not p:
            continue
        if any(c in p for c in "*?["):
            if glob_rx(p).match(f):
                return True
        else:
            d = p.rstrip("/")
            if f == d or f.startswith(d + "/"):
                return True
    return False


def outside_files(repo, d, s, allow):
    if git(repo, "merge-base", "--is-ancestor", s, d, check=False).returncode == 0:
        return []
    base = git(repo, "merge-base", d, s, check=False).stdout.strip()
    changed = git(repo, "-c", "core.quotePath=false", "diff", "--name-only", f"{base}..{s}").splitlines() if base else []
    return [f for f in changed if not in_scope(f, allow)]


def merge_clean(repo, a_sha, b_sha, base=None):
    """인메모리 3방향 병합(워크트리 불필요) → (깨끗한가 True|False|None, 충돌 파일[]).
    병합 결과 객체는 임시 객체 폴더에 쓰고 버린다(계획·미리 보기가 저장소에 객체를 남기지 않는다).
    `git merge-tree --write-tree`가 없는 Git(2.38 미만)은 옛 3인자 merge-tree의 충돌 표식으로 가린다. 둘 다 안 되면 None(파일 겹침으로 어림)."""
    objs = git(repo, "rev-parse", "--git-path", "objects", check=False).stdout.strip()
    with tempfile.TemporaryDirectory(prefix="kit-mt-") as td:
        env = dict(os.environ)
        if objs:
            real = str((Path(repo) / objs).resolve())
            alt = os.pathsep.join(x for x in (real, os.environ.get("GIT_ALTERNATE_OBJECT_DIRECTORIES", "")) if x)
            env.update(GIT_OBJECT_DIRECTORY=td, GIT_ALTERNATE_OBJECT_DIRECTORIES=alt)
        def g(*args):
            return subprocess.run(["git", "-C", str(repo), "-c", "core.quotePath=false", *args], capture_output=True, text=True, env=env)
        if not os.environ.get("KIT_OLD_MERGE_TREE"):   # (시험용) 옛 Git 경로를 강제한다
            opt = [f"--merge-base={base}"] if base else []
            p = g("merge-tree", "--write-tree", "--name-only", "--no-messages", *opt, a_sha, b_sha)
            if p.returncode == 0:
                return True, []
            if p.returncode == 1:
                return False, [ln.strip() for ln in (p.stdout or "").splitlines()[1:] if ln.strip()]
        mb = base or g("merge-base", a_sha, b_sha).stdout.strip()
        if not mb:
            return None, []
        p = g("merge-tree", mb, a_sha, b_sha)   # 옛 꼴: 바뀐 파일마다 머리 줄 + diff, 충돌이면 diff 안에 <<<<<<< 표식
        if p.returncode != 0:
            return None, []
        files, cur = [], None
        for ln in (p.stdout or "").splitlines():
            m = re.match(r"^  (?:base|our|their)\s+\d+ [0-9a-f]+ (.+)$", ln)
            if m:
                cur = m.group(1)
            elif ln.startswith("+<<<<<<< ") and cur and cur not in files:
                files.append(cur)
        return (not files), files


def candidate_ids(cfg, tasks, tids=None):
    if tids:
        return list(dict.fromkeys(str(x) for x in tids))
    return [str(t["id"]) for t in tasks.values() if kitlib.is_gate_target(t, cfg)
            and str(t.get("status", "")).lower() == "review" and not t.get("hold")]


def review_passed(repo, cfg, tasks, tid):
    """--ready용: 검토가 끝나 통과했는가 → (bool, 아니면 이유)."""
    if (tasks.get(tid) or {}).get("review") is False or not kitlib.cfg_get(cfg, "flow.auto_review", True):
        return True, ""
    return approval.review_state(repo, cfg, tasks, tid)[:2]


def plan_order(repo, cfg, tasks, tids=None):
    """병합 후보들의 파일 겹침·3방향 충돌을 비LLM으로 계산해 안전한 병합 순서를 돌려준다.
    반환: {order[], items[{id, branch, base, files[], already, base_conflict[]}], overlaps[], conflicts[], skipped[]}."""
    ids = candidate_ids(cfg, tasks, tids)
    ip = str(cfg.get("integration_prefix") or "int/")
    rem = kitlib.git_remote(cfg)
    by_dst, items, skipped = {}, {}, []
    for tid in ids:
        t = tasks.get(tid)
        if not t:
            skipped.append((tid, "tasks.yaml에 없음"))
            continue
        src, dst = str(t.get("branch") or ""), str(t.get("base") or "")
        if not kitlib.is_gate_target(t, cfg):
            skipped.append((tid, "통합 브랜치 병합 대상 아님"))
            continue
        try:
            s, d = tip(repo, rem, src), tip(repo, rem, dst)
        except RuntimeError as e:
            skipped.append((tid, str(e)))
            continue
        if not s or not d:
            skipped.append((tid, f"브랜치 없음({src if not s else dst})"))
            continue
        already = git(repo, "merge-base", "--is-ancestor", s, d, check=False).returncode == 0
        base = "" if already else git(repo, "merge-base", d, s, check=False).stdout.strip()
        files = [] if (already or not base) else git(repo, "-c", "core.quotePath=false", "diff", "--name-only", f"{base}..{s}").splitlines()
        ok_b, cf_b = (True, []) if already else merge_clean(repo, d, s)
        ent = {"id": tid, "branch": src, "base": dst, "src_sha": s, "dst_sha": d, "files": sorted(set(files)),
               "already": already, "base_conflict": cf_b if ok_b is False else []}
        items[tid] = ent
        by_dst.setdefault(dst, []).append(tid)
    overlaps, conflicts, peer_conf, peer_ov = [], [], set(), set()
    for dst, group in by_dst.items():
        live = [i for i in group if not items[i]["already"] and not items[i]["base_conflict"]]
        for idx, a_id in enumerate(live):
            for b_id in live[idx + 1:]:
                fa, fb = set(items[a_id]["files"]), set(items[b_id]["files"])
                ov = sorted(fa & fb)
                if not ov:
                    continue
                pa, pb = sorted((a_id, b_id))
                # 병합 기준은 두 브랜치의 실제 공통 조상(git이 계산). 통합 브랜치 끝을 기준으로 강제하면 분기 시점이 다른 쌍을 잘못 잰다
                ok_p, cf_p = merge_clean(repo, items[pa]["src_sha"], items[pb]["src_sha"])
                if ok_p is True:
                    overlaps.append({"a": pa, "b": pb, "base": dst, "files": ov})
                    peer_ov.update((pa, pb))
                else:
                    conflicts.append({"a": pa, "b": pb, "base": dst, "files": cf_p or ov})
                    peer_conf.update((pa, pb))
    # 정렬: 이미 포함됨 → 겹침 없는 작은 변경 → 파일은 겹치지만 자동 병합 가능 → 후보끼리 충돌(작은 쪽 먼저) → 기준과 이미 충돌
    order = sorted(items, key=lambda i: (
        0 if items[i]["already"] else (4 if items[i]["base_conflict"] else (3 if i in peer_conf else (2 if i in peer_ov else 1))),
        len(items[i]["files"]), i))
    return {"order": order, "items": [items[i] for i in order], "overlaps": overlaps, "conflicts": conflicts, "skipped": skipped}


def _flock(path, block=True):
    """파일 잠금을 쥔 파일 | None(기다리지 않기로 했는데 남이 쥐고 있다). fcntl이 없으면(Windows) 잠그지 않은 파일."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a")
    try:
        import fcntl
    except ImportError:
        return f
    try:
        fcntl.flock(f, fcntl.LOCK_EX | (0 if block else fcntl.LOCK_NB))
    except OSError:
        f.close()
        return None
    return f


@contextlib.contextmanager
def gate_slot(common, root, slug, check, cap):
    """이 실행이 쓸 관문 워크트리를 잠그고 그 경로를 준다.
    cap 1(동시 실행 끔): 종전대로 저장소에 잠금 하나(.lock), 워크트리 하나(<브랜치>).
    cap 2 이상: 병합은 <브랜치> 워크트리의 잠금을 기다린다 — 같은 통합 브랜치는 차례로, 다른 통합 브랜치와는 함께 돈다.
    사전 시험은 <브랜치> → <브랜치>.c1 → … <브랜치>.c(cap-1) 가운데 비어 있는 것을 쥔다(모두 차 있으면 하나가 빌 때까지 본다)."""
    g = common / "gate"
    held, wt = [], root / slug
    try:
        with kitlib.run_paused():      # 앞 관문이 끝나기를 기다리는 동안 업그레이드를 막지 않는다
            if cap <= 1:
                held.append(_flock(g / ".lock"))
                held.append(_flock(g / f"wt-{slug}.lock"))      # 설정이 다른 실행(동시 실행 켬)과도 같은 워크트리에서 겹치지 않게
            elif not check:
                held.append(_flock(g / f"wt-{slug}.lock"))
            else:
                names = [slug] + [f"{slug}.c{i}" for i in range(1, cap)]
                while True:
                    for n in names:
                        f = _flock(g / f"wt-{n}.lock", block=False)
                        if f is not None:
                            held.append(f)
                            wt = root / n
                            break
                    if held:
                        break
                    time.sleep(float(os.environ.get("KIT_GATE_POLL", 2)))
        yield wt
    finally:
        for f in held:
            if f is not None:
                f.close()


class FsTree:
    """워크트리의 파일(사전 시험 범위를 정할 때 본다)."""

    def __init__(self, root):
        self.r = Path(root)

    def _ok(self, p):
        return bool(p) and not str(p).startswith(("/", "-", "~")) and ".." not in Path(str(p)).parts

    def exists(self, p):
        return self._ok(p) and (self.r / p).exists()

    def isfile(self, p):
        return self._ok(p) and (self.r / p).is_file()

    def ls(self, p):
        try:
            return sorted(os.listdir(self.r / p)) if self._ok(p) else []
        except OSError:
            return []

    def read(self, p):
        try:
            return (self.r / p).read_text(encoding="utf-8", errors="replace")[:20000] if self._ok(p) else ""
        except OSError:
            return ""


class GitTree(FsTree):
    """커밋의 트리(--dry-run: 워크트리를 만들지 않고 본다)."""

    def __init__(self, repo, rev):
        self.repo, self.rev = repo, rev

    def _t(self, p):
        return git(self.repo, "cat-file", "-t", f"{self.rev}:{str(p).rstrip('/')}", check=False).stdout.strip() if self._ok(p) else ""

    def exists(self, p):
        return bool(self._t(p))

    def isfile(self, p):
        return self._t(p) == "blob"

    def ls(self, p):
        if not self._ok(p):
            return []
        out = git(self.repo, "ls-tree", "--name-only", self.rev, str(p).rstrip("/") + "/", check=False).stdout
        return sorted(x.rsplit("/", 1)[-1] for x in out.splitlines() if x)

    def read(self, p):
        return git(self.repo, "show", f"{self.rev}:{p}", check=False).stdout[:20000] if self._ok(p) else ""


PRETEST_IGNORE = ["docs/", "orchestration/", "**/*.md"]                       # 시험과 무관한 변경(증적 폴더는 따로 더한다)
PRETEST_ALWAYS = ["tests/contract", "tests/contracts", "tests/common", "tests/shared", "common/tests", "contracts/tests"]
MODULE_TESTS = ["tests/{m}", "test/{m}", "{m}/tests", "src/{m}/tests", "tests/unit/{m}", "tests/test_{m}.py"]


def auto_pretest_cmd(test_cmd, tree):
    """project.test_cmd에서 '시험 경로를 뒤에 붙이면 그것만 도는' 명령 꼴을 알아본다 → '<명령> {tests}' | ''(모르겠다 → 전체를 돌린다).
    아는 꼴은 둘뿐이다: pytest를 직접 부르는 명령(경로 인자가 아직 없을 때), 인자를 pytest에 그대로 넘기는 스크립트("$@").
    셸 연산자가 든 명령·다른 시험 도구는 짐작하지 않는다 — kit.yaml flow.pretest.cmd에 적는다."""
    if not test_cmd or re.search(r"[;&|<>`$()\n]", test_cmd):
        return ""
    try:
        tok = shlex.split(test_cmd)
    except ValueError:
        return ""
    while tok and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok[0]):     # 앞에 붙은 환경 변수(FOO=1 pytest)
        tok = tok[1:]
    if not tok:
        return ""
    i = next((k for k, x in enumerate(tok) if os.path.basename(x) in ("pytest", "py.test")
              or (x == "-m" and k + 1 < len(tok) and tok[k + 1] == "pytest")), None)
    if i is not None:
        rest = [x for x in tok[i + 1:] if x != "pytest"]
    else:
        script = tok[1] if tok[0] in ("sh", "bash", "zsh") and len(tok) > 1 else tok[0]
        text = tree.read(script) if tree.isfile(script) else ""
        # 파일 안에 pytest와 인자 넘김("$@")이 함께 있으면 경로를 받는다고 본다(v0.36 규칙, v0.37.1에서 되돌림).
        # 같은 줄만 보면 인자를 변수·검사를 거쳐 넘기는 스크립트를 놓친다(현장: 사전 시험이 매번 전체로 돌 뻔했다).
        # 틀려도 안전하다: 좁힌 명령이 시험 결과 없이 떨어지면 전체로 다시 돈다(no_test_output)
        if not (re.search(r"\bpytest\b", text) and re.search(r'\$@|\$\*|\$\{@\}', text)):
            return ""
        rest = tok[tok.index(script) + 1:]
    if any(not x.startswith("-") and tree.exists(x) for x in rest):   # 이미 경로를 준 명령: 뒤에 붙이면 합집합이 된다
        return ""
    return test_cmd + " {tests}"


def pretest_scope(cfg, t, tree, changed, test_cmd, ev_root=""):
    """사전 시험에서 돌릴 시험 → {cmd, tests, full, why, hint}. full이면 전체 시험(cmd = test_cmd).
    바뀐 파일을 모듈(kit.yaml modules의 key가 경로 마디에 있다)에 대고, 그 모듈의 시험 경로와 늘 도는 시험(계약·공용)만 돌린다.
    확실하지 않으면 전체다: 어느 모듈에도 들지 않는 변경(공용 코드·계약·설정·스크립트) · 시험 경로를 못 찾은 모듈 · 경로를 줄 자리를 모르는 시험 명령.
    검토 전에 빨리 걸러 내는 것이 목적이다 — 전체 시험은 병합 관문이 돌린다."""
    pc = kitlib.cfg_get(cfg, "flow.pretest", None)
    pc = pc if isinstance(pc, dict) else {}

    def full(why, hint=""):
        return {"cmd": test_cmd, "tests": [], "full": True, "why": why, "hint": hint}

    if not test_cmd:
        return full("시험 명령 없음")
    mode = str("affected" if pc.get("scope") in (None, "") else pc.get("scope")).lower()
    if mode in ("full", "off", "false", "no", "0"):
        return full("flow.pretest.scope: full")
    if str((t or {}).get("pretest") or "").lower() == "full":
        return full("작업의 pretest: full")
    tmpl = str(pc.get("cmd") or "").strip() or auto_pretest_cmd(test_cmd, tree)
    if not tmpl:
        return full("시험 명령에 경로를 줄 자리를 모른다", "kit.yaml flow.pretest.cmd: '<시험 명령> {tests}' 를 적으면 바뀐 모듈의 시험만 돈다")
    mp = pc.get("map") if isinstance(pc.get("map"), dict) else {}
    names = list(dict.fromkeys([str(m.get("key")) for m in (cfg.get("modules") if isinstance(cfg.get("modules"), list) else []) if isinstance(m, dict) and m.get("key")] + [str(k) for k in mp]))
    ignore = ([str(x) for x in kitlib.as_list(pc.get("ignore"))] or PRETEST_IGNORE) + ([ev_root] if ev_root else [])
    full_on = [str(x) for x in kitlib.as_list(pc.get("full_on"))]
    changed = [f for f in changed if f]
    for f in changed:
        if full_on and in_scope(f, full_on):
            return full(f"{f}: flow.pretest.full_on")
    code = [f for f in changed if not in_scope(f, ignore)]
    picked, rest, via = [], code, ""
    if mode == "imports" and code:
        # import를 거꾸로 따라가 바뀐 파일에 닿는 시험 파일만(affected.py, KF-113: 모듈 시험 폴더를 통째로 돌려 45~120분). 대지 못한 파일만 모듈로 댄다
        try:
            import affected
            r = affected.select(tree, code)
        except Exception as e:  # noqa: BLE001 — 고르지 못하면 모듈 단위로
            r = {"full": True, "why": f"affected 실패: {str(e)[:100]}"}
        if not r.get("full"):
            picked, rest = list(r["tests"]), list(r["unmapped"])
            via = f"import {len(picked)}곳"
    if rest and not names:
        return full("kit.yaml에 모듈이 없다(modules) — 변경을 모듈에 대지 못한다")
    touched = []
    for f in rest:
        m = next((p for p in f.split("/")[:-1] if p in names), None)
        if not m:
            return full(f"{f}는 어느 모듈에도 들지 않는다(공용·계약·설정 변경은 전체 시험)")
        if m not in touched:
            touched.append(m)
    tests = list(picked)
    for m in touched:
        paths = [p for p in ([str(x) for x in kitlib.as_list(mp[m])] if m in mp else [c.replace("{m}", m) for c in MODULE_TESTS]) if tree.exists(p)]
        if not paths:
            return full(f"모듈 {m}의 시험 경로를 못 찾았다", f"kit.yaml flow.pretest.map: {{{m}: [<시험 경로>]}}")
        tests += paths
    al = pc.get("always", "auto")
    if al in (None, "", "auto"):
        always = [p for p in PRETEST_ALWAYS if tree.exists(p)] + [f"tests/{x}" for x in tree.ls("tests") if re.match(r"(?:test_.*|.*_test)\.py$", x)]
    else:
        always = [p for p in (str(x) for x in kitlib.as_list(al)) if tree.exists(p)]
    tests = list(dict.fromkeys(tests + always))
    why = " · ".join(x for x in (via, f"모듈 {', '.join(touched)}" if touched else "") if x) or ("코드 변경 없음(문서·증적만)" if not code else "닿는 시험 없음")
    why += f" · 변경 {len(changed)}개"
    if not tests:
        return {"cmd": "", "tests": [], "full": False, "why": why, "hint": ""}
    cmd = tmpl.replace("{tests}", " ".join(shlex.quote(p) for p in tests)) if "{tests}" in tmpl else tmpl
    return {"cmd": cmd, "tests": tests, "full": False, "why": why, "hint": ""}


def scope_text(sc):
    if sc["full"]:
        return f"전체({sc['why']})"
    if not sc["tests"]:
        return f"돌릴 시험 없음({sc['why']})"
    return f"영향 범위 {len(sc['tests'])}곳({sc['why']}): " + " ".join(sc["tests"][:8]) + (" …" if len(sc["tests"]) > 8 else "")


def no_test_output(log):
    """시험 로그에 시험 결과가 하나도 없는가(pytest 요약·수집 줄이 없다). 경로를 받지 않는 명령이 사용법을 찍고 끝난 꼴(rc 2)."""
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            body = fh.read()
    except (OSError, TypeError):
        return False
    return not re.search(r"\b\d+ (?:passed|failed|errors?|skipped|deselected|xfailed|xpassed|tests? ran)\b|collected \d+ items?|^(?:FAILED|ERROR) ", body, re.M)


def no_tests_ran(log):
    """시험 로그가 '모은 시험 0건'으로 끝났는가(pytest rc 5: 준 경로에 시험이 없다)."""
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            tail = fh.read()[-3000:]
    except (OSError, TypeError):
        return False
    return bool(re.search(r"no tests ran|collected 0 items", tail)) and not re.search(r"\b[1-9]\d* (?:failed|errors?)\b", tail)


FAILED_RX = re.compile(r"^(?:FAILED|ERROR) (\S.*?)(?: - .*)?$", re.M)


def failed_tests(log):
    """시험 로그의 요약(pytest 'short test summary')에서 실패·오류 시험의 노드 ID(순서대로, 겹침 없이). 못 읽으면 []."""
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            text = fh.read()[-400000:]
    except (OSError, TypeError):
        return []
    out = []
    for m in FAILED_RX.finditer(text):
        nid = m.group(1).strip()
        if (("::" in nid) or re.search(r"\.py$", nid)) and not nid.startswith("-") and nid not in out:
            out.append(nid)
    return out


def flaky_path(common):
    return common / "gate" / "flaky.jsonl"


def flaky_add(common, tid, kind, tests):
    """흔들린 시험(떨어졌다가 따로 다시 돌려 통과)을 적는다. 커지면 뒤쪽만 남긴다."""
    f = flaky_path(common)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        with kitlib.locked(None, "gateflaky", path=common / "gate" / ".flaky.lock"):
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": time.time(), "tid": tid, "kind": kind, "tests": tests[:20], "load": kitlib.load_now()}, ensure_ascii=False) + "\n")
            if f.stat().st_size > 200000:
                keep = f.read_text(encoding="utf-8").splitlines()[-400:]
                tmp = f.with_name("flaky.jsonl.kit-tmp")
                tmp.write_text("\n".join(keep) + "\n", encoding="utf-8")
                os.replace(tmp, f)
    except OSError:
        pass


FLAKY_NEVER = ["*concurren*", "*thread*safe*", "*data_race*", "*deadlock*", "*security*", "*integrity*"]


def flaky_never(cfg, test):
    """따로 다시 돌려 통과해도 넘기지 않을 시험인가(flow.gate.flaky_never: 시험 ID의 glob. 대소문자를 가리지 않는다. 빈 목록이면 모두 넘긴다)."""
    import fnmatch
    pats = kitlib.cfg_get(cfg, "flow.gate.flaky_never", None)
    return any(fnmatch.fnmatchcase(test.lower(), str(p).lower()) for p in (FLAKY_NEVER if pats is None else kitlib.as_list(pats)) if str(p).strip())


def flaky_stats(common, since=0):
    """흔들린 시험 → [(시험, 횟수, 마지막 시각, 작업들)] 많이 흔들린 것부터."""
    by = {}
    try:
        for ln in flaky_path(common).read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if not isinstance(r, dict) or float(r.get("ts") or 0) < since:
                continue
            for t_ in r.get("tests") or []:
                e = by.setdefault(str(t_), [0, 0.0, []])
                e[0] += 1
                e[1] = max(e[1], float(r.get("ts") or 0))
                if r.get("tid") and r["tid"] not in e[2]:
                    e[2].append(str(r["tid"]))
    except OSError:
        pass
    return sorted(((k, v[0], v[1], v[2]) for k, v in by.items()), key=lambda x: (-x[1], -x[2]))


def flaky_text(rows, n=3):
    """'3개(7일) — tests/a.py::test_x 4회 · …' | ''."""
    if not rows:
        return ""
    return f"{len(rows)}개 — " + " · ".join(f"{k[-70:]} {c}회" for k, c, _, _ in rows[:n]) + (" …" if len(rows) > n else "")


NO_RUNNER = "실행기를 띄우지 못했다"


def script_in_tree(wt, cmd):
    """명령의 첫 실행 파일(앞의 환경 변수·sh/bash는 건너뜀)이 워크트리 안의 파일로 있는가 → 그 경로 | ''."""
    try:
        tok = shlex.split(str(cmd or ""))
    except ValueError:
        return ""
    while tok and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok[0]):
        tok = tok[1:]
    if tok and os.path.basename(tok[0]) in ("sh", "bash", "zsh") and len(tok) > 1:
        tok = tok[1:]
    if not tok or "/" not in tok[0] or os.path.isabs(tok[0]):
        return ""
    return tok[0] if (Path(wt) / tok[0]).is_file() else ""


def env_mismatch(wt, cmd, rc, out):
    """rc 127인데 명령 파일은 워크트리에 있다: 명령을 도는 환경(컨테이너가 마운트한 경로 등)이 이 워크트리를 보지 않는다 → 그 파일 | ''.
    구현 탓이 아니다(현장: 관문 워크트리를 옮긴 뒤 컨테이너가 옛 경로를 마운트해 build가 1초 만에 rc 127 'No such file')."""
    if rc != 127 or str(out or "").startswith(NO_RUNNER):
        return ""
    return script_in_tree(wt, cmd)


SLOT = {"cls": "gate", "tag": "-"}      # 지금 도는 것이 관문인지 사전 시험인지(run_one이 정한다)


def killed(rc):
    """신호로 끝났는가(사람이 멈췄다 143 · OOM 137 …) — 시험 결과가 아니다."""
    return rc < 0 or rc > 128


def env_retry(repo, cfg, wt, name, cmd, res, limit, logdir, slot, module="", who=""):
    """단계 결과 res=(rc, sec, log, out)가 실행 환경 불일치(env_mismatch)면 flow.gate.env_reset_cmd를 한 번 돌리고 그 단계를 다시 돈다
    → (rc, sec, log, out, 남은 불일치 파일 | ''). 단독 관문만 하던 일을 통합 시험(--full)·묶음 관문도 한다
    (KF-26: 통합 시험이 옛 컨테이너를 그대로 써 build가 1초 만에 떨어졌다)."""
    rc, sec, log, out = res
    miss = env_mismatch(wt, cmd, rc, out)
    reset = str(kitlib.cfg_get(cfg, "flow.gate.env_reset_cmd", "") or "").strip()
    if not miss or not reset:
        return rc, sec, log, out, miss
    rcmd = reset.replace("{module}", shlex.quote(module)).replace("{worktree}", shlex.quote(str(wt)))
    print(f"[참고] {who}: {name}가 rc 127인데 {miss}는 워크트리에 있다 — 실행 환경이 옛 경로를 보는 것으로 보고 "
          f"flow.gate.env_reset_cmd를 한 번 돌린 뒤 다시 돌린다 · 앞 로그 {log}", flush=True)
    rr, _s, _l, _o = stage(repo, wt, f"{name}-env-reset", rcmd, limit, logdir, False)
    kitlib.log_event(repo, "gate", who, stage="env-reset", text=f"{name} rc 127 · {miss} · 재기동 rc {rr}")
    rc, sec, log, out = stage(repo, wt, name, cmd, limit, logdir, slot)
    return rc, sec, log, out, env_mismatch(wt, cmd, rc, out)


def env_hint(cfg):
    return ("" if str(kitlib.cfg_get(cfg, "flow.gate.env_reset_cmd", "") or "").strip() else
            " · 자동으로 하려면 kit.yaml flow.gate.env_reset_cmd에 그 명령을 적는다({module}·{worktree} 자리)")


def stage(repo, wt, name, cmd, limit, logdir, slot):
    """명령 하나를 run_logged로. (rc, 초, 로그 경로, 출력 끝)"""
    log = logdir / f"{name}.log"
    args = [str(T / "run_logged.sh"), str(limit), str(log), "--", "bash", "-c", cmd]
    if slot:
        args = [str(T / "slot.sh"), "test", "--"] + args
    t0 = time.time()
    try:      # 한 시간 넘게 걸릴 수 있다: 그동안 키트 업그레이드를 막지 않는다(slot.sh·run_logged.sh는 부르는 꼴을 판 사이에 바꾸지 않는다)
        with kitlib.run_paused():
            env = dict(os.environ, KIT_SLOT_CLASS=SLOT["cls"], KIT_SLOT_TAG=SLOT["tag"]) if slot else None     # 시험 자리는 관문 → 사전 시험 → 워커 순으로 받는다
            p = subprocess.run(args, cwd=str(wt), env=env, capture_output=True, text=True)
    except OSError as e:   # 실행기를 띄우지 못했다(Windows에서 bash를 못 찾음 등): 시험 실패(rc 1)가 아니라 중단(rc 2)으로 올린다
        return 127, time.time() - t0, log, f"{NO_RUNNER}({Path(str(args[0])).name}): {e}"
    return p.returncode, time.time() - t0, log, (p.stdout + p.stderr).strip()


def base_worktree(repo, wt, slug, d, common):
    """기준 확인용 워크트리(<브랜치>.base)를 통합 브랜치 끝(d)으로 맞춘다. 부르는 쪽이 wt-<브랜치>.base.lock을 쥔다."""
    bwt = wt.with_name(slug + ".base")
    if not (bwt / ".git").exists():
        with kitlib.locked(repo, "gatewt", path=common / "gate" / ".wt.lock"):
            git(repo, "worktree", "prune")
            git(repo, "worktree", "add", "-q", "--detach", str(bwt), d)
    else:
        git(bwt, "checkout", "-q", "-f", "--detach", d)
        git(bwt, "clean", "-fdq")
    return bwt


def baseline_tests(repo, wt, d, head, build, tmpl, ft, limit, logdir, common, light):
    """떨어진 시험(ft)만 통합 브랜치(d) 단독으로 돌려 가른다 → {시험: 'fail' | 'pass' | 'absent'(기준에 없는 시험)} | None(이 길로는 모른다 → 전체로 잰다).
    전체를 기준에서 다시 돌리면 시험 자리 하나를 한 시간 넘게 쥔다(현장: 실패 1건을 가르려고 25 ~ 80분). 결과는 기준 커밋별로 남겨 다음 작업이 바로 쓴다.
    light: 몇 개뿐이면 시험 자리를 기다리지 않고 돈다(병렬 1)."""
    if not ft or len(ft) > 200 or "{tests}" not in tmpl:
        return None
    out = {}
    for x in ft:
        f = x.split("::")[0]
        if git(repo, "cat-file", "-e", f"{d}:{f}", check=False).returncode != 0:
            if git(repo, "cat-file", "-e", f"{head}:{f}", check=False).returncode != 0:
                return None          # 저장소 기준 경로가 아니다(시험 명령이 다른 폴더에서 돈다): 있는지 가릴 수 없다
            out[x] = "absent"
    cache = common / "gate" / "baseline-tests.json"
    key = d + ":" + hashlib.sha256(json.dumps([build, tmpl, str(wt.parent)]).encode()).hexdigest()[:16]

    def load():
        try:
            v = json.loads(cache.read_text(encoding="utf-8"))
            return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            return {}

    git(wt, "checkout", "-q", "-f", "--detach", d)   # 시험용 병합은 버린다
    slug = re.sub(r"\.c\d+$", "", wt.name)
    lk = _flock(common / "gate" / f"wt-{slug}.base.lock")
    try:
        seen = load().get(key) or {}
        out.update({x: seen[x] for x in ft if x in seen and x not in out})
        todo = [x for x in ft if x not in out]
        if todo:
            bwt = base_worktree(repo, wt, slug, d, common)
            if build and stage(repo, bwt, "base-build", build, limit, logdir, False)[0] != 0:
                return None
            cmd = "export PYTEST_XDIST_AUTO_NUM_WORKERS=1; " + tmpl.replace("{tests}", " ".join(shlex.quote(x) for x in todo))
            rc, _sec, log, _o = stage(repo, bwt, "base-test", cmd, limit, logdir, not light)
            if rc in (124, 126, 127) or killed(rc):
                return None
            bad = set(failed_tests(log)) if rc else set()
            if rc and not bad & set(todo):
                try:
                    miss = set(re.findall(r"not found: (?:\S*?/)?(\S+::\S+)", log.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    miss = set()
                gone = [x for x in todo if any(x.endswith(m) or m.endswith(x) for m in miss)]
                if not gone:
                    return None
                out.update({x: "absent" for x in gone})      # 기준에 없는 시험이 섞이면 pytest는 하나도 돌리지 않는다: 나머지는 모른다
                return out
            got = {x: "fail" if x in bad else "pass" for x in todo}
            out.update(got)
            with kitlib.locked(repo, "gatebase", path=common / "gate" / ".baseline.lock"):
                allv = load()
                allv[key] = dict(allv.pop(key, {}), **got)
                tmp = cache.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(list(allv.items())[-30:]), ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, cache)
        return out
    finally:
        if lk is not None:
            lk.close()


def baseline_fails(repo, wt, d, stages, limit, logdir, common):
    """사전 시험이 떨어졌을 때: 통합 브랜치(d) 단독으로 같은 단계까지 돌려 본다. 거기서도 떨어지면 (단계, rc, 로그), 아니면 None.
    기준 확인은 따로 둔 워크트리(<관문 워크트리>.base)에서 돈다 — 합친 상태의 빌드가 남긴 무시되는 산출물이 기준 결과를 바꾸지 않게,
    그리고 관문 워크트리의 증분 빌드 산출물을 지우지 않게.
    결과는 (커밋, 단계 이름·명령, 시간 제한)별로 <공용 git>/orca-kit/gate/baseline.json에 남겨, 깨진 통합 브랜치 위의 워커마다 전체 시험을
    다시 돌리지 않는다. 실패 로그는 그 결과와 함께 baseline-<키>.log로 남긴다(작업별 로그는 다음 실행이 덮어쓴다).
    시간 제한(124)·명령 실행 불가(126·127)·신호로 끝난 것(128 초과: 손으로 멈춤·메모리 부족)·로그 없음은 '원래 깨져 있다'의 근거로 쓰지 않는다(모름 → None, 저장하지 않음)."""
    # 키에 돌린 자리도 넣는다: 워크트리 자리가 결과를 바꾼 일이 있다(.git 아래에서는 web 시험이 항상 떨어졌다) — 자리가 바뀌면 다시 잰다
    # 사전 시험 워크트리가 여럿이어도(<브랜치>.c1 …) 기준 워크트리는 통합 브랜치마다 하나다(<브랜치>.base). 자리는 모두 같은 폴더 아래라 폴더로 가른다
    slug = re.sub(r"\.c\d+$", "", wt.name)
    key = hashlib.sha256(json.dumps([d, [(n, c) for n, c, _ in stages], limit, str(wt.parent)]).encode()).hexdigest()
    cache = common / "gate" / "baseline.json"

    def load():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def hit(seen):
        v = seen[key]
        return (v["stage"], v["rc"], v["log"] + " (앞서 확인한 결과)") if v else None

    git(wt, "checkout", "-q", "-f", "--detach", d)   # 시험용 병합은 버린다(통과했을 때와 같게)
    seen = load()
    if key in seen:
        return hit(seen)
    lk = _flock(common / "gate" / f"wt-{slug}.base.lock")   # 같은 기준을 두 사전 시험이 함께 재지 않는다: 뒤에 온 쪽은 앞의 결과를 쓴다
    try:
        seen = load()
        if key in seen:
            return hit(seen)
        bwt = base_worktree(repo, wt, slug, d, common)
        found = None
        for name, cmd, slot in stages:
            rc, _sec, log, _out = stage(repo, bwt, f"base-{name}", cmd, limit, logdir, slot)
            if rc in (124, 126, 127) or killed(rc):
                return None
            if rc != 0:
                evidence = cache.with_name(f"baseline-{key}.log")
                try:
                    os.replace(log, evidence)
                except OSError:      # 로그가 없다: 돌지 못했다(자리를 기다리다 멈춤 등)
                    return None
                found = {"stage": name, "rc": rc, "log": str(evidence)}
                break
        with kitlib.locked(repo, "gatebase", path=common / "gate" / ".baseline.lock"):   # 다른 통합 브랜치의 결과와 섞어 쓴다
            seen = load()
            seen[key] = found
            evicted = list(seen)[:-30]
            for old in evicted:
                del seen[old]
            tmp = cache.with_suffix(".tmp")
            tmp.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, cache)
        for old in evicted:
            if re.fullmatch(r"[0-9a-f]{64}", old):
                cache.with_name(f"baseline-{old}.log").unlink(missing_ok=True)
        return (found["stage"], found["rc"], found["log"]) if found else None
    finally:
        if lk is not None:
            lk.close()


def print_plan(pl, as_json=False):
    if as_json:
        print(json.dumps(pl, ensure_ascii=False, indent=2))
        return 0
    if not pl["items"] and not pl["skipped"]:
        print("병합 계획 대상 없음(review 상태 작업 없음)")
        return 0
    print(f"# 병합 계획 (추천 순서: {' → '.join(pl['order']) or '없음'})")
    conf_ids = {x["a"] for x in pl["conflicts"]} | {x["b"] for x in pl["conflicts"]}
    ov_ids = {x["a"] for x in pl["overlaps"]} | {x["b"] for x in pl["overlaps"]}
    for it in pl["items"]:
        tag = ("이미 포함됨" if it["already"] else f"기준 충돌({', '.join(it['base_conflict'][:4])})" if it["base_conflict"]
               else "후보 간 충돌 예상" if it["id"] in conf_ids else "같은 파일 수정(자동 병합 가능)" if it["id"] in ov_ids else "겹침 없음")
        print(f"- {it['id']} ({it['branch']} → {it['base']}, 변경 {len(it['files'])}개): {tag}")
    for c in pl["conflicts"]:
        print(f"  ! 충돌 예상 {c['a']} ↔ {c['b']} ({c['base']}): {', '.join(c['files'][:6])}")
    for o in pl["overlaps"]:
        print(f"  ~ 파일 겹침(3방향 병합 깨끗함) {o['a']} ↔ {o['b']}: {', '.join(o['files'][:6])}")
    for tid, why in pl["skipped"]:
        print(f"  - 제외 {tid}: {why}")
    return 0


RC_AFTER = 9    # 앞 작업 대기: 작업 브랜치가 아직 병합되지 않은 다른 작업의 커밋을 품고 있다(그 작업이 병합된 뒤 다시 선다)
DONE = ("merged", "done", "closed", "dropped", "cancelled")


def own_commits(repo, d, s):
    """작업 브랜치(s)에 직접 쌓은 커밋(첫째 부모 줄기)과 합쳐 들어온 커밋으로 나눈다 → (내 것, 남의 것). 통합 브랜치(d)에 있는 것은 뺀다."""
    allc = set(git(repo, "rev-list", f"{d}..{s}", check=False).stdout.split())
    fp = set(git(repo, "rev-list", "--first-parent", f"{d}..{s}", check=False).stdout.split())
    return fp, allc - fp


def contains_unmerged(repo, cfg, tasks, tid, s, d, skip=()):
    """작업 브랜치 끝(s)이 아직 병합되지 않은 다른 작업의 커밋을 합쳐 품고 있는가 → [(작업 ID, 품은 커밋 수)].
    현장: 데모 작업 넷이 검토 전의 앞 작업 커밋을 자기 브랜치에 합쳐 두었다. 관문은 이를 몰라, 먼저 병합되면 앞 작업의 검토 전 커밋이 같이 들어간다 —
    마스터가 손으로 보류를 걸어 순서를 맞췄다. 커밋의 주인은 그것을 첫째 부모 줄기에 둔 작업이다(합친 쪽이 아니라 쌓은 쪽):
    A를 합친 B는 A를 기다리고, A는 B를 기다리지 않는다. 빨리 감기로 합쳤거나 다시 쌓은(rebase·cherry-pick) 것은 알아보지 못한다.
    skip: 같이 병합하는 작업."""
    _, foreign = own_commits(repo, d, s)
    if not foreign:
        return []
    rem = kitlib.git_remote(cfg)
    out = []
    for oid, o in tasks.items():
        if oid == tid or oid in skip or str(o.get("status", "")).lower() in DONE or not kitlib.is_gate_target(o, cfg):
            continue
        try:
            ot = tip(repo, rem, str(o.get("branch") or ""))
        except RuntimeError:
            continue
        if not ot or ot == s:
            continue
        n = len(foreign & own_commits(repo, d, ot)[0])
        if n:
            out.append((oid, n))
    return out


def after_text(found):
    """앞 작업 대기의 한 줄(advance.py가 '앞 작업: A,B'를 읽어 그 작업들이 병합된 뒤 관문을 다시 세운다)."""
    return (f"아직 병합되지 않은 작업의 커밋을 품고 있다({', '.join(f'{o} {n}개' for o, n in found)}) — 그 작업이 병합된 뒤 다시 선다\n"
            f"앞 작업: {','.join(o for o, _ in found)}")


def light_kind(repo, cfg, t, d, s):
    """관문이 쓸 가벼운 작업 등급(light.py) → (등급 | None, 까닭)."""
    try:
        import light
        r = light.classify(repo, cfg, t, d, s)
        return r["kind"], r["why"]
    except Exception as e:  # noqa: BLE001 — 판정을 못 하면 보통 관문
        return None, str(e)[:120]


def relandable(repo, cfg, d, now, s):
    """관문 도중 통합 브랜치가 움직였어도 다시 시험하지 않고 반영해도 되는가 → 까닭 | ''.
    움직인 커밋이 코드를 바꾸지 않았거나, 이 작업의 변경이 코드가 아니면 시험한 코드가 그대로다(현장 KF-108: 상태·문서 커밋만 들어와 관문이 멈췄다)."""
    try:
        import light
    except Exception:  # noqa: BLE001
        return ""
    if git(repo, "merge-base", "--is-ancestor", d, now, check=False).returncode != 0:
        return ""          # 앞으로 간 것이 아니다(되감김·강제 push): 다시 돈다
    moved = git(repo, "-c", "core.quotePath=false", "diff", "--name-only", d, now, check=False).stdout.splitlines()
    if light.is_docs(cfg, moved):
        return f"들어온 커밋이 코드를 바꾸지 않았다(파일 {len(moved)}개)"
    own = git(repo, "-c", "core.quotePath=false", "diff", "--name-only", f"{d}...{s}", check=False).stdout.splitlines()
    if light.is_docs(cfg, own):
        return "이 작업이 코드를 바꾸지 않았다"
    return ""


def gate_scoped(cfg, dst):
    """병합 관문이 바뀐 모듈의 시험만 도는가(v0.38): 통합 브랜치로 가는 관문은 좁혀 돌고 전체 시험은 통합 시험(gate.py --full, inttest.py)이 맡는다.
    main으로 가는 관문은 늘 전체다. kit.yaml flow.gate.test_scope: affected(기본) | full(작업마다 전체, v0.37까지)."""
    return kitlib.gate_test_scoped(cfg, dst)


def ev_root_of(cfg):
    ev_pat = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    return PurePosixPath(ev_pat.replace("{id}", "\0")).parent.as_posix().split("\0")[0]


def batch_unready(repo, cfg, tasks, tid, s, d, mates, force=False):
    """묶음에 넣으면 반영 단계에서 멈출 작업인가 → 까닭 | ''. 후보를 시험한 뒤 앞 작업만 반영되고 멈추면 통합 브랜치에
    시험하지 않은 상태가 남는다(검토 지적) — 시험 전에 알 수 있는 멈춤(상태·보류·범위·승인·앞 작업 대기)은 미리 뺀다."""
    t = tasks.get(tid) or {}
    stat = str(t.get("status") or "").lower()
    if not force and stat not in ("review", "running"):
        return f"status가 {stat or '?'}다"
    if t.get("hold"):
        return f"hold: {str(t.get('hold'))[:60]}"
    if str(kitlib.cfg_get(cfg, "flow.gate.scope", "warn")) == "block":
        allow = [str(x) for x in kitlib.as_list(t.get("write_scope"))] + [f"{ev_root_of(cfg)}{tid}/"]
        if outside_files(repo, d, s, allow):
            return "범위 밖 변경(flow.gate.scope: block)"
    try:
        ap = approval.check(repo, cfg, tasks, tid, s, d)
    except Exception as e:  # noqa: BLE001
        return f"승인을 확인하지 못했다({str(e)[:60]})"
    if ap.get("stop"):
        return f"승인 없음({str(ap.get('why') or '')[:60]})"
    if contains_unmerged(repo, cfg, tasks, tid, s, d, skip=tuple(mates)):
        return "묶음 밖 앞 작업을 기다린다"
    return ""


def preload():
    """관문이 끝날 때까지 쓸 모듈을 먼저 읽어 둔다: 시험이 도는 사이 키트가 바뀌어도 한 관문에서 두 판이 섞이지 않게(v0.35)."""
    import account_check, affected, handoff, harness, inttest, kit_update, light, rec, report, routing, setup, usage, worktree_sweep  # noqa: E401, F401


def run_one(repo, cfg, tasks, tid, a):
    t = tasks.get(tid)
    preload()

    check = bool(getattr(a, "check", False))   # 사전 시험: 합쳐서 build·test만 돌려 보고 아무것도 반영하지 않는다(검토 전에 쓴다)
    what = "사전 시험" if check else "관문"
    SLOT.update(cls="check" if check else "gate", tag=f"{'check' if check else 'gate'}:{tid}")

    def stop(code, msg):
        print(f"{what} {'실패' if code == 1 else '중단'}({tid}): {msg}", file=sys.stderr if code else sys.stdout)
        if not a.dry_run and code:
            kitlib.log_event(repo, "pretest" if check else "gate", tid, result="fail", code=code, text=msg[:300])
        return code

    if not t:
        return stop(2, "tasks.yaml에 없는 작업")
    src, dst = str(t.get("branch") or ""), str(t.get("base") or "")
    if not kitlib.is_gate_target(t, cfg):
        return stop(2, f"req → 통합 브랜치 병합 작업이 아니다(체계 작업은 layer L0 · sys/<ID> → main. layer {t.get('layer')}, branch {src or '?'}, base {dst or '?'})")
    stat = str(t.get("status", "")).lower()
    if stat not in ("review", "running") and not a.force:
        return stop(2, f"status가 {stat or '?'}다(review·running일 때만. 무시하려면 --force)")
    if t.get("hold"):
        return stop(2, f"hold: {t.get('hold')}")
    rem = kitlib.git_remote(cfg)
    if rem and not a.dry_run:
        git(repo, "fetch", "-q", rem, check=False)
    try:
        s, d = tip(repo, rem, src), tip(repo, rem, dst)
    except RuntimeError as e:
        return stop(2, str(e))
    if not s or not d:
        return stop(2, f"브랜치가 없다({src if not s else dst})")
    build = str(kitlib.cfg_get(cfg, "project.build_cmd", "") or "").strip()
    test = str(kitlib.cfg_get(cfg, "project.test_cmd", "") or "").strip()
    smoke = str(kitlib.cfg_get(cfg, "flow.gate.smoke_cmd", "") or "").strip()
    limit = int(kitlib.cfg_get(cfg, "flow.gate.timeout_s", 1500) or 1500)
    baseline_check = check and kitlib.cfg_get(cfg, "flow.gate.baseline_check", True)
    scope_block = str(kitlib.cfg_get(cfg, "flow.gate.scope", "warn")) == "block"
    ap = {}
    merged_already = git(repo, "merge-base", "--is-ancestor", s, d, check=False).returncode == 0
    # 범위 밖 변경(교훈 L-08): 쓰기 범위·자기 증적 폴더 밖 파일
    ev_pat = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    ev_root = PurePosixPath(ev_pat.replace("{id}", "\0")).parent.as_posix().split("\0")[0]      # docs/06_evidence/
    allow = [str(x) for x in kitlib.as_list(t.get("write_scope"))] + [f"{ev_root}{tid}/"]
    outside = outside_files(repo, d, s, allow)
    # 병합 기록을 둘 증적 폴더: 모듈의 L1 통합 작업. 체계 작업(L0, sys/<ID> → main)은 통합 세션이 없으니 자기 폴더에 둔다
    l1 = tid if str(t.get("layer")) == "L0" else (next((str(x["id"]) for x in tasks.values() if str(x.get("layer")) == "L1"
                                                        and kitlib.task_module(x) == kitlib.task_module(t)), None)
                                                  or "I-" + kitlib.task_module(t).upper())
    rec = PurePosixPath(ev_pat.replace("{id}", l1)).parent / f"merge_{tid}.md"
    if a.dry_run:
        print(f"(dry-run) {src}({s[:9]}) → {dst}({d[:9]})" + (" · 이미 포함됨 → status merged만" if merged_already else ""))
        print(f"  build: {build or '(없음)'}\n  test: {test or '(없음)'}\n  smoke: {smoke or '(없음)'}\n  기록: {rec}\n  반영: 로컬 {dst}" +
              (f" + {rem}" if rem and not a.no_push else ""))
        if outside:
            print(f"  범위 밖 변경 {len(outside)}개({'차단' if scope_block else '경고'}): " + ", ".join(outside[:5]))
        if not check and not merged_already:
            ap = approval.check(repo, cfg, tasks, tid, s, d)
            print("  승인: " + (ap["line"] or "보지 않는 작업" if ap["ok"] else ("(멈춘다) " if ap["stop"] else "(경고) ") + ap["why"]))
            found = contains_unmerged(repo, cfg, tasks, tid, s, d)
            if found:
                print("  (멈춘다) " + after_text(found).splitlines()[0])
        if not merged_already:
            lk, lw = light_kind(repo, cfg, t, d, s)
            if lk:
                print(f"  가벼운 작업: {lk} · {lw}")
        if check and test and not merged_already:
            sc = pretest_scope(cfg, t, GitTree(repo, s), git(repo, "diff", "--name-only", f"{d}...{s}", check=False).stdout.splitlines(), test, ev_root)
            print(f"  사전 시험 범위: {scope_text(sc)}" + (f"\n  실제 명령: {sc['cmd']}" if sc["cmd"] and not sc["full"] else "")
                  + (f"\n  [참고] {sc['hint']}" if sc.get("hint") else ""))
        return 0

    def finish(commit, text):
        store.set_status(repo, cfg, tid, "merged")
        kitlib.log_event(repo, "gate", tid, result="pass", commit=commit, text=text, approved=ap.get("sha"), by=ap.get("by"))
        kitlib.log_event(repo, "status", tid, status="merged")
        rel = kitlib.release_merged_terminals(repo, cfg, tid)
        try:   # 추적표의 그 요구 행을 맞춘다(매니저가 문서를 열어 손으로 고치지 않게)
            import rec
            for ln in rec.rtm_on_merge(repo, cfg, tid, kitlib.all_tasks(repo, cfg)[1]):
                print(ln)
        except Exception as e:   # noqa: BLE001 — 문서 갱신 실패가 병합 결과를 바꾸지 않는다
            print(f"[참고] 추적표 갱신을 건너뛴다: {str(e)[:120]}")
        swept = 0
        if kitlib.cfg_get(cfg, "cleanup.gate_sweep", True) and not os.environ.get("KIT_NO_SWEEP"):
            # 병합으로 안전이 확정된 순간이다: 이 작업의 구현·보완·검토 회차 워크트리를 그 자리에서 치운다(변경 없음·진행 중 디스패치 없음은 그대로 본다)
            try:
                import worktree_sweep
                r_, err_ = worktree_sweep.sweep(repo, cfg, apply=True, only=tid, budget_s=15, merged_idle_min=2, quiet=True)
                swept = sum(1 for _, ok_, _ in (r_[1] if r_ else []) if ok_)
            except Exception:  # noqa: BLE001 — 정리가 깨져도 병합은 끝났다
                swept = 0
        print(f"관문 통과({tid}): {text}" + (f" · 끝난 워커 터미널 {rel}개 해제" if rel else "") + (f" · 워크트리 {swept}개 정리" if swept else ""))
        return 0

    def finish_already(commit):
        pushed = ""
        if rem and not a.no_push:
            rtip = git(repo, "rev-parse", "-q", "--verify", f"refs/remotes/{rem}/{dst}", check=False).stdout.strip()
            if rtip != commit:
                p = git(repo, "push", "-q", rem, f"{commit}:refs/heads/{dst}", check=False)
                if p.returncode != 0:
                    return stop(4, f"로컬 {dst}는 {src}를 포함하지만 {rem} push 실패: {(p.stderr or p.stdout).strip()[:200]}")
                pushed = f" · {rem} 반영"
        return finish(commit, f"{dst}가 이미 {src}를 포함 → status merged{pushed}")

    if merged_already:
        if check:
            print(f"사전 시험 건너뜀({tid}): {dst}가 이미 {src}를 포함한다")
            return 0
        return finish_already(d)
    if outside and scope_block:
        return stop(1, f"범위 밖 변경 {len(outside)}개: " + ", ".join(outside[:8]))
    if not check and getattr(a, "approve", None):
        approval.record(repo, tid, s, "hand", why=a.approve)
    ap = {} if check else approval.check(repo, cfg, tasks, tid, s, d)      # 검토한 커밋을 병합하는가(줄에서 기다리기 전에 먼저 본다)
    if ap.get("stop"):
        return stop(approval.RC, f"{ap['why']} → {approval.ways(tid)}")
    common = kitlib.slots_dir(repo).parent                     # <공용 git>/orca-kit
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", dst)
    old_wt = common / "gate" / slug                            # v0.20.1까지의 자리(.git 아래). 남아 있으면 치운다
    logdir = common / "gate" / "logs" / tid
    logdir.mkdir(parents=True, exist_ok=True)
    trailer = os.environ.get("KIT_TRAILER", "").strip()
    co = ("\n\n" + trailer) if trailer else ""
    with gate_slot(common, kitlib.gate_root(repo, cfg), slug, check, kitlib.gate_parallel(cfg)) as wt:
        # 잠금을 기다리는 동안 앞 관문이 통합 브랜치를 옮겼을 수 있다 — 잠금 안에서 다시 읽는다(벤치 C1: 두 관문이 겹쳐 rc 4)
        if rem:
            git(repo, "fetch", "-q", rem, check=False)
        try:
            s, d = tip(repo, rem, src), tip(repo, rem, dst)
        except RuntimeError as e:
            return stop(2, str(e))
        if git(repo, "merge-base", "--is-ancestor", s, d, check=False).returncode == 0:
            if check:
                print(f"사전 시험 건너뜀({tid}): {dst}가 이미 {src}를 포함한다")
                return 0
            return finish_already(d)
        outside = outside_files(repo, d, s, allow)
        if outside and scope_block:
            return stop(1, f"범위 밖 변경 {len(outside)}개: " + ", ".join(outside[:8]))
        if not check:      # 기다리는 동안 브랜치가 움직였을 수 있다: 합칠 바로 그 커밋(s)으로 다시 본다
            ap = approval.check(repo, cfg, tasks, tid, s, d)
            if ap["stop"]:
                return stop(approval.RC, f"{ap['why']} → {approval.ways(tid)}")
            if not ap["ok"]:
                print(f"[참고] {tid}: {ap['why']} (flow.gate.approval: warn이라 진행한다)")
            found = contains_unmerged(repo, cfg, tasks, tid, s, d, skip=getattr(a, "with_ids", ()))
            if found:
                return stop(RC_AFTER, after_text(found))
        for stale in (old_wt, old_wt.with_name(old_wt.name + ".base")):
            if stale != wt and (stale / ".git").exists():
                git(repo, "worktree", "remove", "--force", str(stale), check=False)
        if not (wt / ".git").exists():
            wt.parent.mkdir(parents=True, exist_ok=True)
            with kitlib.locked(repo, "gatewt", path=common / "gate" / ".wt.lock"):   # 워크트리 목록은 저장소에 하나다: 함께 도는 관문이 동시에 고치지 않게
                git(repo, "worktree", "prune")
                git(repo, "worktree", "add", "-q", "--detach", str(wt), d)
        else:
            git(wt, "merge", "--abort", check=False)
            git(wt, "checkout", "-q", "-f", "--detach", d)
            git(wt, "clean", "-fdq")                           # 추적 안 된 것만(무시되는 빌드 산출물은 남긴다)
        m = git(wt, "merge", "-q", "--no-ff", s, "-m", f"[G] Merge {src} → {dst}{co}", check=False)
        if m.returncode != 0:
            files = [x for x in git(wt, "diff", "--name-only", "--diff-filter=U", check=False).stdout.splitlines() if x]   # 공백이 든 이름도 한 줄
            git(wt, "merge", "--abort", check=False)
            return stop(3, f"충돌 {src} → {dst}: " + (", ".join(files[:8]) or (m.stderr or m.stdout).strip()[:200]))
        head = git(wt, "rev-parse", "HEAD")
        res, flaky = [], []
        fr = kitlib.cfg_get(cfg, "flow.gate.flaky_rerun", 1)
        flaky_n = 0 if str(fr).lower() in ("0", "false", "no", "off") else 1
        try:
            flaky_max = int(kitlib.cfg_get(cfg, "flow.gate.flaky_max", 5) or 5)
        except (TypeError, ValueError):
            flaky_max = 5
        test_run, sc = test, None
        build_run, smoke_run = build, smoke
        lk, lw = light_kind(repo, cfg, t, d, s)
        pre = (getattr(a, "pretested", None) or {}).get(tid)
        if pre and not check and lk != "docs":
            import light
            same = git(wt, "-c", "core.quotePath=false", "diff", "--name-only", pre, head, check=False).stdout.splitlines()
            if not same or light.is_docs(cfg, same):
                lk, lw = "batch", f"묶음 관문 후보 {pre[:9]}에서 build·test·smoke 통과(코드가 같다)"
            else:
                print(f"[참고] {tid}: 묶음 후보 {pre[:9]}와 코드가 다르다({len(same)}개 파일) → 이 작업만으로 다시 시험한다")
        if lk == "batch":
            build_run = test_run = smoke_run = ""
            print(f"[참고] {tid}: {lw}")
        elif lk == "docs":
            build_run = test_run = smoke_run = ""
            print(f"[참고] {tid}: 가벼운 작업({lw}) → build·test·smoke를 건너뛴다(flow.light.docs)")
        elif lk == "tool" and not check:
            import light
            test_run = light.test_cmd(cfg, lk, test)
            if test_run != test:
                print(f"[참고] {tid}: 가벼운 작업({lw}) → 관문 시험은 flow.light.test_cmd: {test_run}")
        if test_run and (check or (lk not in ("tool", "batch", "docs") and gate_scoped(cfg, dst))):
            # 사전 시험은 바뀐 모듈의 시험과 늘 도는 시험만. 통합 브랜치로 가는 관문도 같다(v0.38) — 전체는 통합 시험(gate.py --full)과
            # main으로 가는 관문이 돌린다. 확실하지 않으면 전체다
            sc = pretest_scope(cfg, t, FsTree(wt), git(wt, "diff", "--name-only", d, head, check=False).stdout.splitlines(), test, ev_root)
            test_run = sc["cmd"]
            print(f"[참고] {tid}: {'사전 시험' if check else '관문 시험'} 범위 — {scope_text(sc)}" + (f" · {sc['hint']}" if sc.get("hint") else "")
                  + ("" if check or sc["full"] else f" · 전체 시험은 통합 시험(gate.py --full {dst})이 돈다(flow.gate.test_scope)"))
        ran_cmd = {"build": build_run, "test": test_run, "smoke": smoke_run}
        for name, cmd, slot in (("build", build_run, False), ("test", test_run, True), ("smoke", smoke_run, True)):
            if not cmd or (check and name == "smoke"):   # 체계 스모크는 병합 관문에서만
                continue
            rc, sec, log, out = stage(repo, wt, name, cmd, limit, logdir, slot)
            if rc != 0 and name == "test" and sc and not sc["full"] and no_tests_ran(log):
                # 고른 경로에 시험이 하나도 없다: 실패가 아니다 → 전체로 다시 돌린다
                print(f"[참고] {tid}: 고른 경로에 시험이 없다(모은 시험 0건) → 전체 시험으로 다시 돌린다 · 앞 로그 {log}")
                sc = dict(sc, full=True, cmd=test, tests=[], why="고른 경로에 시험이 없다")
                rc, sec, log, out = stage(repo, wt, name, test, limit, logdir, slot)
            elif rc not in (0, 124, 126, 127) and name == "test" and sc and not sc["full"] and not killed(rc) and no_test_output(log):
                # 경로를 붙인 명령이 시험을 하나도 돌리지 않고 떨어졌다: 명령이 경로를 받지 않는 꼴이다(사용법 오류 rc 2 등). 구현 탓도, 통합 브랜치 탓도 아니다
                print(f"[참고] {tid}: 범위를 좁힌 시험 명령이 시험 결과 없이 rc {rc}로 끝났다 — 시험 경로를 받지 않는 명령으로 보인다 → 전체 시험으로 다시 돌린다 · "
                      f"앞 로그 {log} · 고치려면 kit.yaml flow.pretest.cmd에 경로를 받는 명령('<명령> {{tests}}')을 적거나 flow.pretest.scope: full")
                kitlib.log_event(repo, "pretest", tid, stage="scope-mismatch", text=f"rc {rc} · {sc.get('cmd', '')[:120]}")
                sc = dict(sc, full=True, cmd=test, tests=[], why="좁힌 명령이 시험을 돌리지 않았다")
                rc, sec, log, out = stage(repo, wt, name, test, limit, logdir, slot)
            rc, sec, log, out, miss = env_retry(repo, cfg, wt, name, cmd, (rc, sec, log, out), limit, logdir, slot,
                                                module=str(t.get("module") or ""), who=tid)
            if miss:
                return stop(6, f"{name}가 rc 127(명령을 찾지 못함)인데 {miss}는 관문 워크트리({wt})에 있다 — 구현 탓이 아니라 실행 환경 불일치다"
                               f"(컨테이너가 옛 워크트리 경로를 마운트하는 등). 환경을 이 워크트리로 다시 띄운 뒤 관문을 다시 부른다"
                               + env_hint(cfg) + f" · 로그 {log}\n" + "\n".join(out.splitlines()[-4:]))
            if killed(rc):   # 사람이 멈췄거나 메모리가 모자라 죽었다: 시험 결과가 아니다 → 다시 돌리거나 기준과 견주지 않고 알린다
                return stop(1, f"{name} 실패(rc {rc}, 신호로 끝남, {sec:.0f}초) · HEAD {head[:9]} · 로그 {log} — 시험 결과가 아니다(손으로 멈춤·메모리 부족)")
            if rc not in (0, 124, 126, 127) and name == "test" and tmp_vanished(log):
                # 실패는 없고 오류뿐인데 사유가 '시험 임시 폴더가 사라짐'이다: 다른 세션이 공용 임시 폴더를 지운 것이지 구현 탓이 아니다 → 한 번 다시 돌린다
                print(f"[참고] {tid}: 시험 임시 폴더가 도중에 사라졌다(실패 0·오류만, FileNotFoundError) → 한 번 다시 돌린다 · 앞 로그 {log}")
                rc, sec, log, out = stage(repo, wt, name, cmd, limit, logdir, slot)
            elif rc not in (0, 124, 126, 127) and name == "test" and clean_tail(log):
                # 시험 요약은 '실패 0'으로 끝났는데 종료 코드가 0이 아니다: 도는 도중에 스크립트가 바뀌었거나(업그레이드) 감싼 도구가 깨진 모양이다.
                # 구현 탓으로 보완을 내기 전에 한 번 다시 돌린다(현장: 585 passed · rc 2로 헛보완 투입). 다시 같은 꼴이면 구현 실패로 적지 않고 판단으로 올린다(rc 6)
                print(f"[참고] {tid}: 시험 요약은 실패 0인데 종료 코드 {rc} → 한 번 다시 돌린다 · 앞 로그 {log}")
                rc, sec, log, out = stage(repo, wt, name, cmd, limit, logdir, slot)
                if rc not in (0, 124, 126, 127) and clean_tail(log):
                    return stop(6, f"시험 요약은 실패 0인데 종료 코드 {rc}(두 번 돌려 같다, {sec:.0f}초) — 구현 탓으로 보지 않는다 · HEAD {head[:9]} · 로그 {log}\n"
                                   + "\n".join(out.splitlines()[-4:]))
            again, ft, tmpl = "", [], ""
            if rc == 127 and out.startswith(NO_RUNNER):   # 구현 탓이 아니다: 보완을 내지 않게 실패(1)가 아니라 중단(2)으로
                return stop(2, f"{name}: {out}" + (" — Git Bash가 필요하다(경로를 KIT_BASH에 적을 수 있다)" if os.name == "nt" else ""))
            if rc not in (0, 124, 126, 127) and name == "test" and flaky_n:
                # 실패한 시험만 한 번 따로 다시 돌린다: 관문 여럿이 함께 도는 부하에서만 떨어지는 시험(시간 단정 등)이 있다(현장: 부하 27.6에서 1건 실패, 혼자서는 3/3 통과)
                # 몇 개뿐이라 시험 자리를 기다리지 않는다(자리 줄이 길 때 1초짜리 확인에 한 시간을 기다렸다)
                ft = failed_tests(log)
                tmpl = str(kitlib.cfg_get(cfg, "flow.gate.flaky_cmd", "") or "").strip() or str(kitlib.cfg_get(cfg, "flow.pretest.cmd", "") or "").strip() \
                    or auto_pretest_cmd(test, FsTree(wt))
                if ft and len(ft) <= flaky_max and "{tests}" in tmpl:
                    rcmd = "export PYTEST_XDIST_AUTO_NUM_WORKERS=1; " + tmpl.replace("{tests}", " ".join(shlex.quote(x) for x in ft))
                    rc2, sec2, log2, _o2 = stage(repo, wt, "test-rerun", rcmd, limit, logdir, False)
                    never = [x for x in ft if flaky_never(cfg, x)]
                    if rc2 == 0 and not no_tests_ran(log2) and never:
                        flaky_add(common, tid, "check" if check else "gate", ft)
                        return stop(6, f"떨어진 시험 {len(ft)}개가 따로 다시 돌리니 통과했지만, 그 가운데 {len(never)}개는 흔들림으로 넘기지 않는 시험이다"
                                       f"({', '.join(x[-60:] for x in never[:3])}{' …' if len(never) > 3 else ''}; flow.gate.flaky_never) — 동시성·보안·무결성 결함은 혼자 돌리면 통과할 수 있다 · "
                                       f"HEAD {head[:9]} · 처음 로그 {log} · 다시 돌린 로그 {log2}")
                    if rc2 == 0 and not no_tests_ran(log2):
                        flaky += ft
                        flaky_add(common, tid, "check" if check else "gate", ft)
                        print(f"[참고] {tid}: 흔들림 — 떨어진 시험 {len(ft)}개만 따로 다시 돌려 통과했다({', '.join(x[-60:] for x in ft[:3])}{' …' if len(ft) > 3 else ''}) "
                              f"· 처음 로그 {log} · 다시 돌린 로그 {log2}")
                        rc, sec = 0, sec + sec2
                    else:
                        again = f" · 떨어진 시험 {len(ft)}개를 따로 다시 돌려도 실패(rc {rc2}, 로그 {log2})"
            res.append((name, rc, sec))
            if rc != 0:
                tail = "\n".join(out.splitlines()[-12:])
                bt = None
                if baseline_check and name == "test" and rc not in (124, 126, 127):
                    ft = ft or failed_tests(log)
                    tmpl = tmpl or str(kitlib.cfg_get(cfg, "flow.pretest.cmd", "") or "").strip() or auto_pretest_cmd(test, FsTree(wt))
                    bt = baseline_tests(repo, wt, d, head, build, tmpl, ft, limit, logdir, common, len(ft) <= flaky_max)
                    if bt is not None:
                        old = [x for x in ft if bt.get(x) == "fail"]
                        if len(old) == len(ft):
                            return stop(5, f"통합 브랜치 {dst}({d[:9]}) 단독으로도 test 실패 — 떨어진 시험 {len(ft)}개가 기준에서도 모두 떨어진다"
                                           f"({', '.join(x[-60:] for x in ft[:3])}{' …' if len(ft) > 3 else ''}), 구현 탓이 아니다\n"
                                           f"(합친 상태: test 실패(rc {rc}, {sec:.0f}초) · 로그 {log})\n{tail}")
                        if old:
                            again += f" · 그 가운데 {len(old)}개는 통합 브랜치 단독으로도 실패(구현 탓 아님): {', '.join(x[-60:] for x in old[:3])}{' …' if len(old) > 3 else ''}"
                if baseline_check and bt is None and rc not in (124, 126, 127):
                    tbase = test
                    if sc and not sc["full"]:
                        # 통합 브랜치 단독에는 없는 시험 경로(이 작업이 새로 만든 것)는 뺀다: 없는 경로로 돌리면 '기준도 깨졌다'로 잘못 읽힌다
                        keep = [p for p in sc["tests"] if git(repo, "cat-file", "-e", f"{d}:{p}", check=False).returncode == 0]
                        tmpl = str(kitlib.cfg_get(cfg, "flow.pretest.cmd", "") or "").strip() or auto_pretest_cmd(test, FsTree(wt))
                        tbase = (tmpl.replace("{tests}", " ".join(shlex.quote(p) for p in keep)) if "{tests}" in tmpl else tmpl) if keep else ""
                    ran = [(n, c, sl) for n, c, sl in (("build", build, False), ("test", tbase, True)) if c]
                    ran = ran[:[n for n, _, _ in ran].index(name) + 1] if name in [n for n, _, _ in ran] else []
                    b = baseline_fails(repo, wt, d, ran, limit, logdir, common) if ran else None
                    if b and b[0] == name:
                        return stop(5, f"통합 브랜치 {dst}({d[:9]}) 단독으로도 {b[0]} 실패(rc {b[1]}) — 구현 탓이 아니다 · 로그 {b[2]}\n"
                                       f"(합친 상태: {name} 실패(rc {rc}, {sec:.0f}초) · 로그 {log})\n{tail}")
                return stop(1, f"{name} 실패(rc {rc}{', 시간 제한' if rc == 124 else ''}, {sec:.0f}초) · HEAD {head[:9]} · 로그 {log}{again}\n{tail}")
        if git(wt, "rev-parse", "HEAD") != head or git(wt, "status", "--porcelain", "--untracked-files=no"):
            return stop(1, f"관문이 도는 동안 워크트리가 바뀌었다(HEAD {head[:9]}) — 이 회차는 버린다")
        summary = " · ".join(f"{n} 통과({sec:.0f}초)" for n, _, sec in res) or (lw if lk == "batch" else "코드 변경 없음 → build·test·smoke 건너뜀" if lk == "docs" else "돌린 명령 없음")
        if sc:
            summary += " · 시험 범위 " + ("전체" if sc["full"] else f"{len(sc['tests'])}곳({sc['why']})" if sc["tests"] else "없음")
        if flaky:
            summary += f" · 흔들림 {len(flaky)}({', '.join(x[-50:] for x in flaky[:2])}{' …' if len(flaky) > 2 else ''}: 따로 다시 돌려 통과)"
        if check:
            git(wt, "checkout", "-q", "-f", "--detach", d)   # 시험용 병합은 버린다(통합 브랜치·status·기록 그대로)
            kitlib.log_event(repo, "pretest", tid, result="pass", commit=s, text=summary)
            print(f"사전 시험 통과({tid}): {src}({s[:9]}) + {dst}({d[:9]}) · {summary} · 반영하지 않음")
            return 0
        if kitlib.cfg_get(cfg, "flow.gate.evidence", True):
            p = wt / rec
            p.parent.mkdir(parents=True, exist_ok=True)
            rows = "".join(f"| {n} | 통과 | {sec:.0f}초 | `{ran_cmd.get(n, '')}` |\n" for n, _, sec in res) \
                or (f"| (묶음) | 통과 | - | {lw} |\n" if lk == "batch" else f"| (없음) | 건너뜀 | - | 가벼운 작업: {lw} |\n")
            p.write_text(f"# 병합 관문 기록: {src} → {dst}\n\n- 작업: {tid} {t.get('title', '')}\n- 시각: {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                         f"- 병합 커밋(시험 대상 HEAD): `{head}`\n- 원천: `{src}` `{s[:9]}` · 대상: `{dst}` `{d[:9]}`\n"
                         f"- 승인: {ap.get('line') or ap.get('why') or '보지 않는 작업(검토 없이 가는 작업이거나 flow.gate.approval: off)'}\n- 도구: orchestration/tools/gate.py(판단 없이 순서만)\n\n| 단계 | 결과 | 걸린 시간 | 명령 |\n|---|---|---|---|\n{rows}"
                         + (f"\n범위 밖 변경(경고): {', '.join(outside)}\n" if outside else "")
                         + ("\n흔들린 시험(처음에 떨어졌고, 그 시험만 따로 다시 돌려 통과):\n" + "".join(f"- `{x}`\n" for x in flaky) if flaky else ""), encoding="utf-8")
            git(wt, "add", "--", str(rec))
            git(wt, "commit", "-q", "-m", f"[{l1}] {src} 병합 관문 기록{co}")
        new = git(wt, "rev-parse", "HEAD")
        loc = git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{dst}", check=False).stdout.strip()     # 아래 확인보다 먼저 읽는다: 반영은 이 값에서만 옮긴다
        try:
            now_tip = tip(repo, rem if not a.no_push else "", dst)
        except RuntimeError as e:
            return stop(4, str(e))
        if rem and not a.no_push:
            git(repo, "fetch", "-q", rem, check=False)
            now_tip = tip(repo, rem, dst)
        for _ in range(3):
            if now_tip == d:
                break
            why = relandable(repo, cfg, d, now_tip, s)
            if not why:
                return stop(4, f"{dst}가 관문 도중 움직였다({d[:9]} → {now_tip[:9]}). 다시 돌린다")
            m3 = git(wt, "merge", "-q", "--no-ff", now_tip, "-m", f"[G] Merge {dst} {now_tip[:9]} → 관문 후보({why}){co}", check=False)
            if m3.returncode != 0:
                git(wt, "merge", "--abort", check=False)
                return stop(4, f"{dst}가 관문 도중 움직였고({d[:9]} → {now_tip[:9]}) 합치면 충돌한다. 다시 돌린다")
            print(f"[참고] {tid}: {dst}가 관문 도중 움직였다({d[:9]} → {now_tip[:9]}) — {why} → 다시 시험하지 않고 합쳐 반영한다")
            d, new = now_tip, git(wt, "rev-parse", "HEAD")
            loc = git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{dst}", check=False).stdout.strip()
            now_tip = tip(repo, rem if not a.no_push else "", dst)
            if rem and not a.no_push:
                git(repo, "fetch", "-q", rem, check=False)
                now_tip = tip(repo, rem, dst)
        if now_tip != d:
            return stop(4, f"{dst}가 관문 도중 계속 움직였다({d[:9]} → {now_tip[:9]}). 다시 돌린다")
        w = wt_of(repo, dst)
        if w:
            # 체크아웃에 커밋 안 된 변경이 있어도, 관문이 바꾼 파일과 겹치지 않으면 빨리 감기로 반영한다.
            # main이 매니저 체크아웃이면 도구가 쓰는 상태 파일(tasks.yaml·실적 기록)이 늘 바뀌어 있다 — 전부 막으면 체계 작업 관문이 돌 수 없다
            dirty = {ln[3:].split(" -> ")[-1].strip('"') for ln in git(w, "status", "--porcelain", "--untracked-files=no").splitlines() if len(ln) > 3}
            touched = {x for x in git(repo, "diff", "--name-only", d, new).splitlines() if x}
            clash = sorted(dirty & touched)
            if clash:
                return stop(4, f"{dst}가 체크아웃된 {w}에 관문이 바꾼 파일의 커밋 안 된 변경이 있다: {', '.join(clash[:5])} "
                               f"(관문 커밋 {new[:9]}은 반영하지 않았다)")
            with kitlib.main_git(repo):      # 체크아웃된 통합 브랜치(매니저 체크아웃일 수 있다)에 반영: 한 바퀴의 상태 커밋과 겹치지 않게
                m2 = git(w, "merge", "-q", "--ff-only", new, check=False)
            if m2.returncode != 0:
                return stop(4, f"{dst}({w})에 빨리 감기로 반영하지 못했다: {(m2.stderr or m2.stdout).strip()[:200]} (관문 커밋 {new[:9]})")
        else:
            # 확인과 반영 사이에 남의 커밋이 들어왔으면 git이 거절한다(loc가 비었으면 '아직 없어야 한다'는 뜻). 지금 값을 다시 읽어 주면 그 커밋을 덮어쓴다
            u = git(repo, "update-ref", f"refs/heads/{dst}", new, loc, check=False)
            if u.returncode != 0:
                return stop(4, f"{dst}가 반영 직전에 움직였다({loc[:9] or '없음'} → {git(repo, 'rev-parse', '-q', '--verify', f'refs/heads/{dst}', check=False).stdout.strip()[:9]}). "
                               f"다시 돌린다(관문 커밋 {new[:9]}은 반영하지 않았다)")
        pushed = ""
        if rem and not a.no_push:
            p = git(repo, "push", "-q", rem, f"{new}:refs/heads/{dst}", check=False)
            if p.returncode != 0:
                return stop(4, f"로컬 {dst}는 {new[:9]}로 옮겼지만 {rem} push 실패: {(p.stderr or p.stdout).strip()[:200]}")
            pushed = f" · {rem} 반영"
        git(wt, "checkout", "-q", "--detach", new)
        try:      # 관문이 도는 동안 작업 브랜치에 붙은 커밋은 이 병합에 없다: merged로 닫히면서 조용히 빠지지 않게 알린다
            late = git(repo, "rev-list", "--count", f"{s}..{tip(repo, rem, src)}", check=False).stdout.strip()
        except RuntimeError:
            late = "?"
        late = f" · [주의] 관문이 도는 동안 {src}에 붙은 커밋 {late}개는 들어가지 않았다" if late not in ("", "0") else ""
    return finish(new, f"{src} → {dst} {new[:9]} · {summary}{pushed}" + (f" · 범위 밖 변경 {len(outside)}개(경고)" if outside else "") + late)


# ───────────────────────── 묶음 관문(KF-100, v0.36)
def batch_order(repo, cfg, tasks, tids):
    """묶음 안의 순서: 다른 작업의 커밋을 합쳐 품은 작업은 그 작업 뒤로(앞 작업 대기를 묶음 안에서 푼다, contains_unmerged와 같은 기준). 나머지는 받은 순서."""
    rem = kitlib.git_remote(cfg)
    try:
        d = tip(repo, rem, str((tasks.get(tids[0]) or {}).get("base") or "")) if tids else ""
    except RuntimeError:
        d = ""
    own, foreign = {}, {}
    for x in tids:
        try:
            s = tip(repo, rem, str((tasks.get(x) or {}).get("branch") or ""))
        except RuntimeError:
            s = ""
        own[x], foreign[x] = own_commits(repo, d, s) if s and d else (set(), set())
    order, left = [], list(tids)
    while left:
        for x in left:
            if not any(y != x and foreign[x] & own[y] for y in left):     # 아직 순서에 들지 않은 작업의 커밋을 품고 있지 않다
                order.append(x)
                left.remove(x)
                break
        else:       # 서로 품는다: 받은 순서로
            order += left
            break
    return order


def run_batch(repo, cfg, tasks, tids, a, emit=None):
    """같은 통합 브랜치로 가는 작업 여럿을 한 후보에 합쳐 build·test·smoke를 한 번만 돈다 → {작업: rc}.
    통과: 작업마다 보통 관문(run_one)으로 승인·범위·기록·반영을 하되, 후보와 코드가 같으면 시험은 건너뛴다(같으면 다시 돌릴 까닭이 없다).
    실패: 떨어진 시험만 작업마다 따로(통합 브랜치 + 그 작업) 다시 돌려 원인 작업을 빼고 나머지를 다시 묶는다.
    가려내지 못하면(빌드·스모크 실패 · 시험 이름을 못 읽음 · 혼자서는 모두 통과) 하나씩 차례로 돈다.
    emit(작업, rc, 출력): 배경 줄의 작업마다 결과를 남긴다(jobs.py). 없으면 출력에 그대로."""
    import contextlib
    import io
    import light
    res = {}

    def one(tid, pretested=None):
        buf = io.StringIO()
        a2 = argparse.Namespace(**vars(a))
        a2.pretested, a2.with_ids = pretested or {}, ()
        _, cur = kitlib.all_tasks(repo, cfg)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                rc = run_one(repo, cfg, cur, tid, a2)
            except Exception as e:  # noqa: BLE001 — 한 작업의 예외가 묶음의 다른 작업을 잃게 하지 않는다
                print(f"관문 중단({tid}): {type(e).__name__}: {str(e)[:300]}")
                rc = 2
        done(tid, rc, buf.getvalue())

    def done(tid, rc, text):
        res[tid] = rc
        if emit:
            emit(tid, rc, text)
        else:
            sys.stdout.write(text if text.endswith("\n") else text + "\n")

    def say(msg):
        print(f"[묶음] {msg}")

    def serial(ids, why):
        say(f"하나씩 차례로 돈다({why}): {' → '.join(ids)}")
        for x in ids:
            one(x)
        return res

    order = batch_order(repo, cfg, tasks, tids)
    if len(order) < 2 or a.dry_run:
        return serial(order, "묶을 것이 하나뿐이다" if len(order) < 2 else "dry-run")
    rem = kitlib.git_remote(cfg)
    if rem:
        git(repo, "fetch", "-q", rem, check=False)
    dst = str((tasks.get(order[0]) or {}).get("base") or "")
    if any(str((tasks.get(x) or {}).get("base") or "") != dst for x in order):
        return serial(order, "통합 브랜치가 서로 다르다")
    build = str(kitlib.cfg_get(cfg, "project.build_cmd", "") or "").strip()
    test = str(kitlib.cfg_get(cfg, "project.test_cmd", "") or "").strip()
    smoke = str(kitlib.cfg_get(cfg, "flow.gate.smoke_cmd", "") or "").strip()
    limit = int(kitlib.cfg_get(cfg, "flow.gate.timeout_s", 1500) or 1500)
    common = kitlib.slots_dir(repo).parent
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", dst)
    logdir = common / "gate" / "logs" / ("batch-" + time.strftime("%Y%m%d-%H%M%S"))
    logdir.mkdir(parents=True, exist_ok=True)
    SLOT.update(cls="gate", tag=f"gate:{'+'.join(order)}")
    cand, drop, again = {}, [], []
    with gate_slot(common, kitlib.gate_root(repo, cfg), slug, False, kitlib.gate_parallel(cfg)) as wt:
        try:
            d = tip(repo, rem, dst)
        except RuntimeError as e:
            return serial(order, str(e)[:120])
        if not (wt / ".git").exists():
            wt.parent.mkdir(parents=True, exist_ok=True)
            with kitlib.locked(repo, "gatewt", path=common / "gate" / ".wt.lock"):
                git(repo, "worktree", "prune")
                git(repo, "worktree", "add", "-q", "--detach", str(wt), d)
        git(wt, "merge", "--abort", check=False)
        git(wt, "checkout", "-q", "-f", "--detach", d)
        git(wt, "clean", "-fdq")
        kinds = []
        for x in order:
            t = tasks.get(x) or {}
            try:
                s = tip(repo, rem, str(t.get("branch") or ""))
            except RuntimeError:
                s = ""
            if not s or git(repo, "merge-base", "--is-ancestor", s, d, check=False).returncode == 0:
                drop.append(x)      # 없거나 이미 들어 있다: 보통 관문이 제 이유로 끝낸다
                continue
            why = batch_unready(repo, cfg, tasks, x, s, d, [y for y in order if y != x], bool(getattr(a, "force", False)))
            if why:
                say(f"{x}: {why} → 묶음에서 빼고 따로 돈다(반영이 묶음 중간에 멈추지 않게)")
                drop.append(x)
                continue
            m = git(wt, "merge", "-q", "--no-ff", s, "-m", f"[G] 묶음 후보: {t.get('branch')}", check=False)
            if m.returncode != 0:
                git(wt, "merge", "--abort", check=False)
                say(f"{x}: 앞 작업들과 합치면 충돌한다 → 묶음에서 빼고 따로 돈다")
                drop.append(x)
                continue
            cand[x] = git(wt, "rev-parse", "HEAD")
            kinds.append(light_kind(repo, cfg, t, d, s)[0])
        pre = None
        if len(cand) < 2:      # 합쳐진 것이 하나뿐이다: 묶을 까닭이 없다 → 보통 관문
            drop = list(cand) + drop
            cand = {}
            git(wt, "checkout", "-q", "-f", "--detach", d)
        else:
            ids = list(cand)
            head = cand[ids[-1]]
            if kinds and all(k == "docs" for k in kinds):
                runs = []
            else:
                tc = light.conf(cfg)["test_cmd"] if kinds and all(k in ("docs", "tool") for k in kinds) and light.conf(cfg)["test_cmd"] else test
                bsc = None
                if tc == test and test and gate_scoped(cfg, dst):     # 통합 브랜치로 가는 묶음: 묶인 작업들이 바꾼 모듈의 시험만(v0.38)
                    full_any = any(str((tasks.get(x) or {}).get("pretest") or "").lower() == "full" for x in ids)
                    bsc = pretest_scope(cfg, {"pretest": "full"} if full_any else {}, FsTree(wt),
                                        git(wt, "-c", "core.quotePath=false", "diff", "--name-only", d, head, check=False).stdout.splitlines(), test, ev_root_of(cfg))
                    tc = bsc["cmd"]
                    say(f"관문 시험 범위 — {scope_text(bsc)}" + ("" if bsc["full"] else f" · 전체 시험은 통합 시험(gate.py --full {dst})이 돈다"))
                runs = [(n, c, sl) for n, c, sl in (("build", build, False), ("test", tc, True), ("smoke", smoke, True)) if c]
            say(f"후보 {head[:9]} = {dst}({d[:9]}) + {' + '.join(ids)} · " + (" · ".join(n for n, _, _ in runs) or "코드 변경 없음(시험 없음)"))
            failed = None
            for n, c, sl in runs:
                rc, sec, log, out = stage(repo, wt, n, c, limit, logdir, sl)
                rc, sec, log, out, miss = env_retry(repo, cfg, wt, n, c, (rc, sec, log, out), limit, logdir, sl,
                                                    module=dst.split("/", 1)[1] if "/" in dst else "", who="+".join(ids))
                if miss:
                    say(f"{n}: rc 127인데 {miss}는 관문 워크트리에 있다 — 실행 환경 불일치(구현 탓 아님). 환경을 다시 띄운 뒤 관문을 다시 부른다{env_hint(cfg)}")
                if n == "test" and rc != 0 and bsc and not bsc["full"] and not killed(rc) and (no_tests_ran(log) or no_test_output(log)):
                    say(f"좁힌 시험 명령이 시험을 돌리지 않았다(rc {rc}) → 전체 시험으로 다시 돈다 · 앞 로그 {log}")
                    rc, sec, log, out = stage(repo, wt, n, test, limit, logdir, sl)
                say(f"{n}: {'통과' if rc == 0 else f'실패(rc {rc})'} {sec:.0f}초 · 로그 {log}")
                if rc != 0:
                    failed = (n, rc, log, out)
                    break
            if failed is None:
                git(wt, "checkout", "-q", "-f", "--detach", d)
                pre = dict(cand)
            else:
                pre = None
                n, rc, log, out = failed
                ft = failed_tests(log) if n == "test" and not killed(rc) and rc not in (124, 126, 127) else []
                tmpl = str(kitlib.cfg_get(cfg, "flow.gate.flaky_cmd", "") or "").strip() or str(kitlib.cfg_get(cfg, "flow.pretest.cmd", "") or "").strip() \
                    or auto_pretest_cmd(test, FsTree(wt))
                cap = 30
                if not ft or len(ft) > cap or "{tests}" not in tmpl:
                    git(wt, "checkout", "-q", "-f", "--detach", d)
                    why = (f"{n} 실패" if n != "test" else "떨어진 시험을 읽지 못했다" if not ft else f"떨어진 시험 {len(ft)}개 > {cap}" if len(ft) > cap
                           else "시험 경로를 줄 명령 꼴을 모른다(flow.pretest.cmd)")
                    say(f"원인 작업을 가려내지 못한다({why}) · 로그 {log}")
                    culprits, keep = None, ids
                else:
                    def run_ft(tree_head, label):
                        git(wt, "checkout", "-q", "-f", "--detach", tree_head)
                        git(wt, "clean", "-fdq")
                        have = [x for x in ft if FsTree(wt).exists(x.split("::", 1)[0])]
                        if not have:
                            return None, ""
                        if build:
                            brc, _, blog, _ = stage(repo, wt, f"build-{label}", build, limit, logdir, False)
                            if brc != 0:
                                return brc, str(blog)
                        cmd = "export PYTEST_XDIST_AUTO_NUM_WORKERS=1; " + tmpl.replace("{tests}", " ".join(shlex.quote(x) for x in have))
                        r2, _, l2, _ = stage(repo, wt, f"test-{label}", cmd, limit, logdir, False)
                        return r2, str(l2)
                    r_all, _ = run_ft(head, "again")      # 흔들림: 같은 후보에서 떨어진 시험만 다시
                    never = [x for x in ft if flaky_never(cfg, x)]
                    if r_all == 0 and not never:
                        flaky_add(common, "+".join(ids), "gate", ft)
                        say(f"흔들림 — 떨어진 시험 {len(ft)}개를 같은 후보에서 다시 돌려 통과했다 → 후보 통과로 본다")
                        git(wt, "checkout", "-q", "-f", "--detach", d)
                        pre, culprits, keep = dict(cand), [], ids
                    else:
                        r_base, _ = run_ft(d, "base")
                        culprits = []
                        if r_base not in (0, None):
                            say(f"떨어진 시험이 {dst}({d[:9]}) 단독으로도 떨어진다 → 원인 작업을 가려낼 수 없다")
                            culprits, keep = None, ids
                        else:
                            for x in ids:
                                t = tasks.get(x) or {}
                                git(wt, "checkout", "-q", "-f", "--detach", d)
                                git(wt, "merge", "-q", "--no-ff", tip(repo, rem, str(t.get("branch") or "")), "-m", f"[G] 묶음 가려내기: {x}", check=False)
                                r1, l1 = run_ft(git(wt, "rev-parse", "HEAD"), x)
                                if r1 not in (0, None):
                                    culprits.append((x, l1))
                            keep = [x for x in ids if x not in {c for c, _ in culprits}]
                        git(wt, "checkout", "-q", "-f", "--detach", d)
                if pre is None:
                    for x, l1 in (culprits or []):
                        done(x, 1, f"관문 실패({x}): 묶음 관문에서 떨어진 시험이 이 작업만 합친 상태에서도 떨어진다"
                                   f"({', '.join(y[-60:] for y in ft[:3])}{' …' if len(ft) > 3 else ''}) · 묶음 로그 {log} · 이 작업만 돌린 로그 {l1}\n")
                    if culprits and len(keep) >= 2:
                        drop = [x for x in drop if x not in keep]
                        say(f"원인 작업 {', '.join(c for c, _ in culprits)}을 빼고 나머지 {len(keep)}개를 다시 묶는다")
                        again, keep = keep, []      # 관문 자리를 놓은 뒤에 묶는다(쥔 채로 부르면 같은 자리를 기다리며 멈춘다)
                    elif culprits is not None and not culprits:
                        say("혼자서는 모두 통과한다(작업끼리 만나야 떨어진다) → 하나씩 차례로")
                    cand = {}
                    for x in keep:
                        drop.append(x)
    if cand:       # 후보 통과: 보통 관문으로 하나씩 반영(시험은 후보와 코드가 같으면 건너뛴다)
        for x in cand:
            one(x, pretested=pre)
        got = [x for x in cand if res.get(x) == 0]
        if got and len(got) < len(cand):
            # 앞 작업만 반영되고 멈췄다: 통합 브랜치가 시험하지 않은 상태다(후보는 모두 합친 상태만 시험했다) → 통합 시험을 바로 세운다
            left_ = [x for x in cand if res.get(x) != 0]
            say(f"반영이 묶음 중간에 멈췄다(반영 {', '.join(got)} · 남음 {', '.join(left_)}) — {dst}의 지금 상태는 시험하지 않았다 → 통합 시험을 바로 세운다(gate.py --full {dst})")
            try:
                import inttest
                inttest.mark_due(repo, dst, f"묶음 반영이 중간에 멈췄다({', '.join(left_)})")
            except Exception as e:  # noqa: BLE001
                say(f"통합 시험을 세우지 못했다({str(e)[:100]}) → 손으로 gate.py --full {dst}")
    if again:
        res.update(run_batch(repo, cfg, kitlib.all_tasks(repo, cfg)[1], again, a, emit))
    for x in drop:
        if x not in res:
            one(x)
    return res


def run_full(repo, cfg, branch, a):
    """통합 시험(inttest.py): 통합 브랜치 끝에서 build·전체 test·smoke → rc 0 통과 · 1 실패 · 2 중단. 반영하지 않는다."""
    import inttest
    rem = kitlib.git_remote(cfg)
    if rem and not a.dry_run:
        git(repo, "fetch", "-q", rem, check=False)
    try:
        d = tip(repo, rem, branch)
    except RuntimeError as e:
        print(f"통합 시험 중단({branch}): {e}")
        return 2
    st = inttest.state(repo).get(branch) or {}
    if st.get("ok_sha") == d and not st.get("due"):
        print(f"통합 시험 통과(이미): {branch} {d[:9]} · {time.strftime('%m-%d %H:%M', time.localtime(float(st.get('ok_at') or 0)))}")
        return 0
    if a.dry_run:
        print(f"통합 시험(dry-run): {branch} {d[:9]} — build·전체 test·smoke를 돌린다")
        return 0
    build = str(kitlib.cfg_get(cfg, "project.build_cmd", "") or "").strip()
    test = str(kitlib.cfg_get(cfg, "project.test_cmd", "") or "").strip()
    smoke = str(kitlib.cfg_get(cfg, "flow.gate.smoke_cmd", "") or "").strip()
    limit = int(kitlib.cfg_get(cfg, "flow.gate.timeout_s", 1500) or 1500)
    common = kitlib.slots_dir(repo).parent
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", branch)
    logdir = common / "gate" / "logs" / ("full-" + slug + "-" + time.strftime("%Y%m%d-%H%M%S"))
    logdir.mkdir(parents=True, exist_ok=True)
    SLOT.update(cls="check", tag=f"full:{branch}")
    t0 = time.time()
    inttest.update(repo, branch, at=t0, running=d)
    rc, fail, log = 0, "", ""
    with gate_slot(common, kitlib.gate_root(repo, cfg), slug, True, kitlib.gate_parallel(cfg)) as wt:     # 사전 시험 자리: 그 브랜치의 병합 관문을 막지 않는다
        if not (wt / ".git").exists():
            wt.parent.mkdir(parents=True, exist_ok=True)
            with kitlib.locked(repo, "gatewt", path=common / "gate" / ".wt.lock"):
                git(repo, "worktree", "prune")
                git(repo, "worktree", "add", "-q", "--detach", str(wt), d)
        git(wt, "merge", "--abort", check=False)
        git(wt, "checkout", "-q", "-f", "--detach", d)
        git(wt, "clean", "-fdq")
        for n, c, sl in (("build", build, False), ("test", test, True), ("smoke", smoke, True)):
            if not c:
                continue
            r, sec, lg, out = stage(repo, wt, n, c, limit, logdir, sl)
            r, sec, lg, out, miss = env_retry(repo, cfg, wt, n, c, (r, sec, lg, out), limit, logdir, sl,
                                              module=branch.split("/", 1)[1] if "/" in branch else "", who=f"full:{branch}")
            print(f"{n}: {'통과' if r == 0 else f'실패(rc {r})'} {sec:.0f}초 · 로그 {lg}")
            log = str(lg)
            if miss:     # 구현 탓이 아니다 → 실패(1)가 아니라 중단(2)으로, 그 까닭을 적어 매니저가 반영을 의심하지 않게
                rc, fail = 2, (f"{n} rc {r}: 실행 환경 불일치 — {miss}는 워크트리에 있는데 명령을 찾지 못했다(컨테이너가 옛 경로를 보는 등). "
                               f"환경을 다시 띄운 뒤 gate.py --full {branch}{env_hint(cfg)}")
                break
            if r != 0:
                rc, fail = (2 if killed(r) else 1), f"{n} rc {r}\n" + "\n".join(out.splitlines()[-10:])
                break
    now = time.time()
    if rc == 0:
        inttest.update(repo, branch, sha=d, rc=0, at=t0, log=log, ok_sha=d, ok_at=now, due="", running="")
        print(f"통합 시험 통과: {branch} {d[:9]} ({now - t0:.0f}초)")
        kitlib.log_event(repo, "inttest", branch, text=f"통과 {d[:9]}")
        return 0
    inttest.update(repo, branch, sha=d, rc=rc, at=t0, log=log, due="", running="")
    sus = inttest.landed(repo, str(st.get("ok_sha") or ""), d)
    print(f"통합 시험 실패: {branch} {d[:9]} · 마지막 통과 {str(st.get('ok_sha') or '없음')[:9]} · 로그 {log}\n{fail}")
    if sus:
        print("그 사이 들어온 반영(첫 부모):\n" + "\n".join("  " + x for x in sus))
    print(f"→ 원인 반영을 되돌리거나 보완 작업을 낸다. main에는 올리지 않는다(모듈 게이트가 gate.py --full {branch}로 막는다)")
    kitlib.log_event(repo, "inttest", branch, text=f"실패 {d[:9]} · {fail.splitlines()[0] if fail else ''}")
    return rc


def clean_tail(log):
    """시험 로그가 '통과만 있고 실패·오류 0'인 요약 줄로 끝났는가(요약 뒤에 다른 단계의 출력이 이어지면 False — 그 단계가 떨어진 것일 수 있다)."""
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            lines = [ln.strip() for ln in fh.read()[-6000:].splitlines() if ln.strip()]
    except (OSError, TypeError):
        return False
    lines = [ln for ln in lines if not ln.startswith(("[run_logged]", "run_logged:", "# run_logged"))][-6:]
    for ln in lines[-3:]:
        if re.search(r"\b[1-9]\d* passed\b", ln) and re.search(r"\bin [0-9.]+ ?s", ln) and not re.search(r"\b(?:failed|errors?)\b", ln):
            return True
    return False


def tmp_vanished(log):
    """시험 로그가 '실패 0건 · 오류만 · 사유가 임시 폴더의 FileNotFoundError'인가(다른 세션이 공용 시험 임시 폴더를 지웠을 때의 모양)."""
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            text = fh.read()[-400000:]
    except (OSError, TypeError):
        return False
    tail = text[-3000:]
    if re.search(r"\b[1-9]\d* failed\b", tail) or re.search(r"^FAILED ", text, re.M) or not re.search(r"\b[1-9]\d* errors?\b", tail):
        return False
    hits = re.findall(r"FileNotFoundError[^\n]*", text)
    return bool(hits) and any(re.search(r"pytest-of-|pytest-\d+|/tmp/|kit-pt-|tmp_path|basetemp", h) for h in hits)


def main(argv=None):
    ap = argparse.ArgumentParser(description="병합 관문: req → 통합 브랜치 병합·build·전체 시험·기록·반영(다중 작업은 비겹침 순 정렬)")
    ap.add_argument("tasks", nargs="*")
    ap.add_argument("--plan", action="store_true", help="파일 겹침·3방향 충돌을 미리 재고 병합 순서만 출력")
    ap.add_argument("--ready", action="store_true", help="status가 review(hold 없음)이고 검토 통과 기록이 있는 통합 대상 작업을 순서대로 병합")
    ap.add_argument("--json", action="store_true", help="--plan 결과를 JSON으로")
    ap.add_argument("--check", action="store_true", help="사전 시험: 통합 브랜치에 합친 상태로 build·test만 돌리고 아무것도 반영하지 않는다(검토 투입 전)")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--no-push", dest="no_push", action="store_true")
    ap.add_argument("--approve", metavar="까닭", help="지정한 작업의 지금 커밋을 직접 확인했다고 적고 병합한다(검토 판정·마스터 승인 대신. 누가 왜인지 적는다)")
    ap.add_argument("--force", action="store_true", help="status가 review·running이 아니어도 돈다")
    ap.add_argument("--flaky", action="store_true", help="흔들린 시험(떨어졌다가 따로 다시 돌려 통과한 것) 목록 — 최근 7일")
    ap.add_argument("--full", metavar="통합 브랜치", help="통합 시험: 통합 브랜치의 끝에서 build·전체 test·smoke를 돌려 기록한다(그 끝이 이미 통과했으면 바로 0). 모듈 게이트가 main에 올리기 전에 부른다")
    ap.add_argument("--batch", action="store_true", help="묶음 관문: 주어진 작업(같은 통합 브랜치)을 한 후보에 합쳐 build·test·smoke를 한 번만 돈다. 떨어지면 원인 작업을 가려 빼고 나머지를 다시 묶는다")
    ap.add_argument("--emit-jobs", dest="emit_jobs", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--emit-dir", dest="emit_dir", help=argparse.SUPPRESS)      # 바퀴 안에서 묶을 때(advance.py): 작업마다 <폴더>/<ID>.rc · <ID>.out   # 배경 줄(jobs.py)이 띄울 때: 첫 작업 말고는 작업마다 줄의 결과 파일에 남긴다
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    kitlib.set_dry(a.dry_run or a.plan)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    _, tasks = kitlib.all_tasks(repo, cfg)
    if a.approve is not None and (not a.tasks or a.ready or a.plan or a.check or not a.approve.strip()):
        ap.error("--approve는 작업 ID를 주고 실제로 병합할 때만, 까닭과 함께 쓴다")
    if a.flaky:
        rows = flaky_stats(kitlib.slots_dir(repo).parent, time.time() - 7 * 86400)
        if not rows:
            print("흔들린 시험 없음(최근 7일)")
            return 0
        print(f"흔들린 시험 {len(rows)}개(최근 7일: 떨어졌다가 그 시험만 따로 다시 돌려 통과)")
        for k, c, ts, tids in rows[:30]:
            print(f"- {k}: {c}회 · 마지막 {time.strftime('%m-%d %H:%M', time.localtime(ts))} · {', '.join(tids[:4])}")
        print("되풀이되는 것은 시험을 고친다(시간 단정·공유 자원·순서 의존). 끄기: kit.yaml flow.gate.flaky_rerun: 0")
        return 0
    if a.full:
        return run_full(repo, cfg, a.full.strip(), a)
    if a.plan:
        rem = kitlib.git_remote(cfg)
        if rem and not a.dry_run:
            git(repo, "fetch", "-q", rem, check=False)
        return print_plan(plan_order(repo, cfg, tasks, a.tasks or None), as_json=a.json)
    if not a.tasks and not a.ready:
        ap.error("작업 ID를 주거나 --ready 또는 --plan을 지정한다")
    if a.batch:
        if a.check or a.ready or a.approve is not None:
            ap.error("--batch는 작업 ID만 받는다(--check·--ready·--approve와 함께 쓰지 않는다)")
        lead, emit = {}, None
        if a.emit_dir:
            od = Path(a.emit_dir)
            od.mkdir(parents=True, exist_ok=True)

            def emit(tid, rc, text):
                (od / f"{tid}.out").write_text(text, encoding="utf-8")
                (od / f"{tid}.rc").write_text(str(int(rc)), encoding="utf-8")
                print(f"[묶음] {tid}: rc {rc}")
        elif a.emit_jobs:
            first = a.tasks[0]
            jobs.member_start(repo, a.tasks[1:])

            def emit(tid, rc, text):
                if tid == first:
                    lead.update(rc=rc, text=text)
                else:
                    jobs.member_done(repo, tid, rc, text)
        r = run_batch(repo, cfg, tasks, list(dict.fromkeys(a.tasks)), a, emit)
        if a.emit_dir:
            return 0
        if a.emit_jobs:
            for x in a.tasks[1:]:        # 결과를 남기지 못한 작업(예외 등)은 중단으로 남긴다: 줄이 '결과 없음'으로 두 번 다시 세우지 않게
                if x not in r:
                    jobs.member_done(repo, x, 2, f"관문 중단({x}): 묶음 관문이 이 작업의 결과를 남기지 못했다 — 직접 돌려 본다\n")
            sys.stdout.write(lead.get("text") or f"관문 중단({a.tasks[0]}): 묶음 관문이 결과를 남기지 못했다\n")
            return int(lead.get("rc", 2))
        return next((v for v in r.values() if v), 0)
    if len(a.tasks) == 1 and not a.ready:
        return run_one(repo, cfg, tasks, a.tasks[0], a)
    want = a.tasks or None
    if not want:   # --ready: 검토 통과가 확인된 것만. 나머지는 이유를 보이고 건드리지 않는다
        want = []
        for tid in candidate_ids(cfg, tasks):
            ok, why = review_passed(repo, cfg, tasks, tid)
            if ok:
                want.append(tid)
            else:
                print(f"제외 {tid}: {why} — 검토 통과를 직접 확인했으면 ID를 지정해 실행한다(gate.py {tid})")
        if not want:
            print("병합할 대상 작업 없음")
            return 0
    rem = kitlib.git_remote(cfg)
    if rem and not a.dry_run:
        git(repo, "fetch", "-q", rem, check=False)   # 원격에만 있는 req 브랜치가 계획에서 빠지지 않게
    pl = plan_order(repo, cfg, tasks, want)
    for tid, why in pl["skipped"]:
        print(f"제외 {tid}: {why}", file=sys.stderr)
    bad = 2 if (a.tasks and pl["skipped"]) else 0   # 직접 지정한 ID를 처리하지 못했으면 성공으로 끝내지 않는다
    if not pl["order"]:
        print("병합할 대상 작업 없음")
        return bad
    if len(pl["order"]) > 1:
        print(f"병합 순서(비겹침·작은 변경 우선): {' → '.join(pl['order'])}")
    rc_last = 0
    for tid in pl["order"]:
        _, tasks = kitlib.all_tasks(repo, cfg)
        rc = run_one(repo, cfg, tasks, tid, a)
        if rc != 0:
            rc_last = rc
    return rc_last or bad


if __name__ == "__main__":
    sys.exit(jobs.recorded(lambda: kitlib.guarded_main(main, "gate", wait=600, busy_rc=2), sys.argv[sys.argv.index("--repo") + 1] if "--repo" in sys.argv[:-1] else "."))
