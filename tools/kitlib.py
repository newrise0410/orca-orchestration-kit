"""orca-orchestration-kit 공용 도우미: 저장소·설정·tasks.yaml 읽기.

표준 라이브러리 + PyYAML만 쓴다. 설치 위치는 <저장소>/orchestration/tools/ 이다.
"""
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path


# ───────────────────────── 이식성(Windows): 자식 프로세스의 글자 꼴 · 셸 스크립트 실행
# 현장(Windows 11, 시스템 코드페이지 cp949): text=True로 읽은 자식 출력(UTF-8)을 cp949로 풀다 죽어 메일함·워커 조회가 통째로 실패했다.
# 또 .sh 파일은 직접 실행하지 못한다(WinError 193) — launch.sh·run_logged.sh를 부르는 자리마다 바퀴가 끊겼다.
# 부르는 자리가 여든 곳이라 한곳에서 기본값을 정한다: 글자 꼴을 정하지 않은 text 호출은 UTF-8(못 읽는 바이트는 바꿔 읽는다), Windows의 .sh는 bash로.
def bash_exe(nt=None, env=None, which=shutil.which, isfile=os.path.isfile):
    """셸 스크립트를 돌릴 bash. Windows에서는 Git Bash를 찾는다(System32의 bash는 WSL이라 Windows 경로를 받지 못한다)."""
    nt = (os.name == "nt") if nt is None else nt
    env = os.environ if env is None else env
    if env.get("KIT_BASH"):
        return env["KIT_BASH"]
    if not nt:
        return "bash"
    cands = []
    git = which("git")
    if git:   # …\Git\cmd\git.exe → …\Git\bin\bash.exe
        root = os.path.dirname(os.path.dirname(git))
        cands += [os.path.join(root, "bin", "bash.exe"), os.path.join(root, "usr", "bin", "bash.exe")]
    for base in (env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("LocalAppData") and os.path.join(env["LocalAppData"], "Programs")):
        if base:
            cands.append(os.path.join(base, "Git", "bin", "bash.exe"))
    for c in cands:
        if isfile(c):
            return c
    w = which("bash")
    if w and "system32" not in w.lower():
        return w
    return "bash"


def sh_argv(args, nt=None, bash=None):
    """실행 인자 목록의 첫 칸이 .sh면 Windows에서는 앞에 bash를 붙인다. 그 밖에는 그대로."""
    nt = (os.name == "nt") if nt is None else nt
    if not nt or not isinstance(args, (list, tuple)) or not args:
        return args
    head = str(args[0])
    if not head.lower().endswith(".sh"):
        return args
    return [bash or bash_exe(nt=True), head.replace("\\", "/"), *args[1:]]


def _portable_subprocess():
    if getattr(subprocess.Popen, "_kit_portable", False):
        return
    orig = subprocess.Popen.__init__

    def init(self, *a, **k):
        if (k.get("text") or k.get("universal_newlines")) and not k.get("encoding"):
            k["encoding"] = "utf-8"
            k.setdefault("errors", "replace")
        if os.name == "nt" and not k.get("shell"):
            if a:
                a = (sh_argv(a[0]),) + tuple(a[1:])
            elif "args" in k:
                k["args"] = sh_argv(k["args"])
        orig(self, *a, **k)

    subprocess.Popen.__init__ = init
    subprocess.Popen._kit_portable = True
    if os.name == "nt":
        os.environ.setdefault("PYTHONUTF8", "1")          # 자식 파이썬(도구가 부르는 도구)도 UTF-8로 쓰고 읽는다
        os.environ.setdefault("PYTHONIOENCODING", "utf-8")
        for s in (sys.stdout, sys.stderr):                 # 이 프로세스의 출력을 부모 도구가 파이프로 읽을 때
            try:
                if s is not None and not s.isatty():
                    s.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError, OSError):
                pass


_portable_subprocess()


def have_flock():
    """파일 잠금(fcntl)을 쓸 수 있는가. Windows에는 없다 — 잠금에 기대는 배경 실행(jobs.py)은 쓰지 않는다."""
    try:
        import fcntl  # noqa: F401
        return True
    except ImportError:
        return False

# 키트가 약속하는 가장 낮은 파이썬(macOS 기본 /usr/bin/python3). 도구는 이 판에서 컴파일·실행돼야 한다(tests/compat.py가 확인).
MIN_PYTHON = (3, 9)
if sys.version_info < MIN_PYTHON:  # pragma: no cover
    sys.stderr.write("오류: Python %d.%d 이상이 필요하다 (지금 %d.%d)\n" % (MIN_PYTHON + sys.version_info[:2]))
    sys.exit(2)

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.stderr.write("오류: PyYAML이 필요하다 (Linux: sudo apt install python3-yaml · macOS: python3 -m pip install --user pyyaml)\n")
    sys.exit(2)

CONFIG_REL = "orchestration/kit.yaml"
ARCHIVE_REL = "orchestration/tasks.archive.yaml"
STATUSES = ["todo", "ready", "running", "review", "merged"]
LAYERS = ["L0", "L1", "L2"]
def workspace_path(v):
    """Orca 워커의 workspace 값 → 파일 시스템 경로. Orca는 '<워크스페이스 ID>::<경로>'로 준다(경로만 오기도 한다).
    Windows 경로의 'C:'는 '::'가 아니라서 그대로 남는다."""
    if isinstance(v, dict):
        v = v.get("path") or v.get("worktreePath") or ""
    v = str(v or "")
    return v.split("::", 1)[1] if "::" in v else v


def orca_cli():
    """Orca CLI 실행 파일. Linux 일반 셸·예약 실행에서는 PATH의 orca가 화면 낭독기(/usr/bin/orca)일 수 있어 orca-ide를 먼저 쓴다."""
    if os.environ.get("ORCA_CLI_COMMAND"):
        return os.environ["ORCA_CLI_COMMAND"]
    if os.environ.get("ORCA_DEV_REPO_ROOT") and shutil.which("orca-dev"):
        return shutil.which("orca-dev")
    p = shutil.which("orca")
    if p and p != "/usr/bin/orca" and os.path.realpath(p) != "/usr/bin/orca":
        return p
    return shutil.which("orca-ide") or p or "orca"


DRY = False   # 미리 보기(--dry-run) 중: 잠금 파일도 만들지 않는다(set_dry)


def set_dry(on=True):
    """미리 보기로 도는 도구가 부른다. 저장소 계층(store)이 안에서 잡는 잠금까지 파일을 만들지 않게 한다(자식 프로세스에도 전한다)."""
    global DRY
    if on:   # 켜기만 한다: 미리 보기로 도는 부모가 띄운 자식이 이것을 끄지 않게
        DRY = True
        os.environ["KIT_DRY"] = "1"


def reset_dry():
    """한 프로세스 안에서 미리 보기 뒤 실제 쓰기를 이어서 부를 때만 명시적으로 해제한다."""
    global DRY
    DRY = False
    os.environ.pop("KIT_DRY", None)


class locked:
    """orchestration/state/.<name>.lock 파일 잠금(여러 세션이 dispatch.tsv·tasks.yaml을 동시에 고칠 때). fcntl이 없으면(Windows) 그냥 지나간다."""

    def __init__(self, repo, name="state", dry=False, *, path=None):
        self.path = path or Path(repo) / "orchestration" / "state" / f".{name}.lock"
        self.f = None
        self.dry = dry or DRY or os.environ.get("KIT_DRY") == "1"   # 미리 보기(--dry-run)는 아무것도 쓰지 않는다: 잠금 파일도 만들지 않는다

    _held = {}    # 이 프로세스가 쥔 잠금 {경로: [횟수, 파일]} — 같은 잠금을 안쪽에서 다시 잡아도 멈추지 않게(저장소 계층이 안에서 또 잡는다)
    _thread = {}  # {경로: RLock} — 같은 프로세스의 다른 스레드는 여기서 기다린다(재진입은 같은 스레드만)

    def __enter__(self):
        if self.dry:
            return self
        try:
            import fcntl
        except ImportError:
            return self
        import threading
        key = str(self.path.resolve() if self.path.parent.exists() else self.path.absolute())
        rl = locked._thread.setdefault(key, threading.RLock())
        rl.acquire()
        try:
            h = locked._held.get(key)
            if h and h[2] == os.getpid():   # fork한 자식은 부모의 잠금을 물려받은 것으로 치지 않는다
                h[0] += 1
            else:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                f = open(self.path, "a")
                fcntl.flock(f, fcntl.LOCK_EX)
                locked._held[key] = [1, f, os.getpid()]
        except BaseException:
            rl.release()
            raise
        self.key, self.rl = key, rl
        return self

    def __exit__(self, *exc):
        key, rl = getattr(self, "key", None), getattr(self, "rl", None)
        if not key:
            return False
        self.key = self.rl = None
        try:
            h = locked._held.get(key)
            if h:
                h[0] -= 1
                if h[0] <= 0:
                    import fcntl
                    locked._held.pop(key, None)
                    fcntl.flock(h[1], fcntl.LOCK_UN)
                    h[1].close()
        finally:
            rl.release()
        return False


def gate_test_scoped(cfg, dst):
    """통합 브랜치(main이 아님)로 가는 병합 관문이 바뀐 모듈의 시험만 도는가(v0.38, gate.gate_scoped · inttest).
    kit.yaml flow.gate.test_scope: affected(기본) | full. 환경 변수 KIT_GATE_TEST_SCOPE가 앞선다."""
    main_b = str(cfg_get(cfg or {}, "project.main_branch", "main") or "main")
    mode = (os.environ.get("KIT_GATE_TEST_SCOPE", "").strip() or str(cfg_get(cfg or {}, "flow.gate.test_scope", "affected") or "affected")).strip().lower()
    return bool(dst) and dst != main_b and mode == "affected"


def gate_batch(cfg, waiting=0):
    """묶음 관문(v0.36, KF-100): 같은 통합 브랜치에서 기다리는 병합 관문을 몇 개까지 한 후보에 합쳐 시험을 한 번만 도는가.
    kit.yaml flow.gate.batch(기본 4) · 0·1이면 묶지 않는다. 환경 변수 KIT_GATE_BATCH가 앞선다.
    줄이 길면(같은 브랜치에서 기다리는 관문 waiting개 > batch) flow.gate.batch_max(기본 8)까지 키운다(v0.38): 시험 한 번에 더 많이 들어간다."""
    v = os.environ.get("KIT_GATE_BATCH", "").strip() or cfg_get(cfg or {}, "flow.gate.batch", 4)
    try:
        n = max(0, min(16, int(v or 0)))
    except (TypeError, ValueError):
        return 0
    if n >= 2 and waiting > n:
        try:
            n = max(n, min(16, int(cfg_get(cfg or {}, "flow.gate.batch_max", 8) or n)))
        except (TypeError, ValueError):
            pass
    return n


def gate_parallel(cfg):
    """관문·사전 시험을 한 번에 몇 개까지 돌리는가(교훈 L-66). kit.yaml flow.gate.parallel: auto(기본) = 시험 자리 수(slots.test) · 숫자 · 1이면 끔.
    시험 단계는 어차피 slot.sh test 안에서 돈다 — 자리 수보다 많이 띄워도 자리 앞에서 기다릴 뿐이다. 환경 변수 KIT_GATE_PARALLEL이 앞선다."""
    v = os.environ.get("KIT_GATE_PARALLEL", "").strip() or cfg_get(cfg or {}, "flow.gate.parallel", "auto")
    if v is None or v is True or str(v).strip().lower() in ("", "auto", "true"):
        v = cfg_get(cfg or {}, "slots.test", 1)
    elif v is False or str(v).strip().lower() in ("false", "off", "no"):
        v = 1
    try:
        return max(1, min(16, int(v)))
    except (TypeError, ValueError):
        return 1


def seats_used(repo, tasks):
    """동시 투입 상한(max_running)에 셀 작업 → (일하는 작업 수, 배경 줄만 기다리는 작업 수). running·review이고 보류가 아닌 작업 가운데,
    배경 줄(jobs.py)에 관문·사전 시험이 서 있거나 그 결과가 아직 안 받아진 작업은 워커가 없다 → 자리를 쓰지 않는다(그 수는 시험 자리 slots.test가 묶는다).
    현장: 상한 14에 15로 세었는데 일하는 워커는 9였고, 낼 수 있는 작업 셋이 22분을 기다렸다."""
    ids = [str(t.get("id")) for t in tasks if str(t.get("status", "")).lower() in ("running", "review") and not t.get("hold")]
    try:
        import jobs
        wait = {str(j.get("tid")) for j in jobs.snapshot(repo)["items"]}
    except Exception:  # noqa: BLE001 — 줄을 못 읽으면 예전처럼 모두 센다
        wait = set()
    parked = sum(1 for i in ids if i in wait)
    return len(ids) - parked, parked


def load_now():
    """장비의 1분 load average | None(모름). 시험: KIT_LOADAVG_FILE(slot.sh와 같은 변수)."""
    f = os.environ.get("KIT_LOADAVG_FILE", "").strip()
    try:
        if f:
            return float(Path(f).read_text(encoding="utf-8").split()[0])
        return float(os.getloadavg()[0])
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def gate_cap(cfg):
    """지금 돌려도 되는 동시 실행 수 → (수, 줄인 까닭). 장비가 이미 차 있으면 줄인다: load가 코어 수 × soft(1.0)를 넘으면 절반(올림),
    × hard(1.5)를 넘으면 하나. 더 띄워도 서로 느려질 뿐이고 타이밍에 민감한 시험이 헛실패한다(현장: 24코어에 load 31 ~ 43).
    kit.yaml flow.gate.load: {soft: 1.0, hard: 1.5} — soft 0이면 부하를 보지 않는다."""
    cap = gate_parallel(cfg)
    if cap <= 1:
        return 1, ""

    def num(k, d):
        v = cfg_get(cfg or {}, f"flow.gate.load.{k}", d)
        try:
            return float(d if v in (None, "") else v)
        except (TypeError, ValueError):
            return float(d)
    soft, hard = num("soft", 1.0), num("hard", 1.5)
    load = load_now() if soft > 0 else None
    if load is None:
        return cap, ""
    try:
        cores = int(os.environ.get("KIT_CORES", "") or os.cpu_count() or 1)
    except ValueError:
        cores = os.cpu_count() or 1
    if hard > 0 and load > hard * cores:
        return 1, f"load {load:.0f} > 코어 {cores} × {hard:g}"
    if load > soft * cores:
        return max(1, (cap + 1) // 2), f"load {load:.0f} > 코어 {cores} × {soft:g}"
    return cap, ""


def main_git(repo):
    """메인 체크아웃의 인덱스를 건드리는 짧은 구간(add·commit·빨리 감기)의 잠금. 배경에서 도는 병합 관문(추적표 커밋·통합 브랜치 반영)과
    매니저의 한 바퀴(상태 커밋)가 같은 순간에 git을 부르면 한쪽이 index.lock에 걸려 실패한다 — 차례로 하게 한다. 다른 잠금을 쥔 채로 길게 쥐지 않는다."""
    return locked(repo, "gitmain")


TRUST_REASON = "작업 폴더 신뢰 확인 창"   # 이 사유로 건 쿨다운은 신뢰가 등록되면 launch.py가 푼다


class KitBusy(RuntimeError):
    """키트 업그레이드가 돌고 있어(또는 차례를 기다리고 있어) 지금은 도구를 돌리지 않는다."""


def lock_dir(repo):
    """업그레이드와 도는 도구가 서로를 보는 자리: <git 공용 폴더>/orca-kit/locks (커밋되지 않고 워크트리가 함께 본다). 못 구하면 None."""
    try:
        p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10)
        out = p.stdout.strip()
        if p.returncode != 0 or not out:
            return None
        g = Path(out)
        return (g if g.is_absolute() else Path(repo) / g).resolve() / "orca-kit" / "locks"
    except (OSError, subprocess.TimeoutExpired):
        return None


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def upgrade_pending(repo, d=None):
    """돌고 있거나 차례를 기다리는 kit.py upgrade --apply → {pid, ts} | None. 죽은 것·30분 넘은 것은 치운다."""
    d = d or lock_dir(repo)
    if d is None:
        return None
    f = d / "upgrade.pending"
    try:
        info = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not _alive(info.get("pid")) or time.time() - float(info.get("ts") or 0) > 1800:
        try:
            f.unlink()
        except OSError:
            pass
        return None
    return info


def run_holders(repo, d=None, phase=False):
    """지금 도는 키트 도구(공유 잠금을 쥔 것) → [(이름, pid, 시작 시각)]. phase=True면 [(이름, pid, 시작 시각, 지금 하는 일)]."""
    d = d or lock_dir(repo)
    out = []
    for f in sorted(d.glob("run.[0-9]*")) if d and d.is_dir() else []:
        try:
            parts = f.read_text(encoding="utf-8").strip().split("\t")
            name, ts, ph = parts[0], (parts[1] if len(parts) > 1 else "0"), (parts[2] if len(parts) > 2 else "")
            pid = int(f.name.split(".", 1)[1])
        except (OSError, ValueError):
            continue
        if _alive(pid):
            out.append((name, pid, float(ts or 0), ph) if phase else (name, pid, float(ts or 0)))
        else:
            try:
                f.unlink()
            except OSError:
                pass
    return out


def run_phase(repo, text=""):
    """이 도구가 지금 하는 긴 일(예: '관문 R-1')을 자기 표식에 적는다 — 정지 점검이 '바퀴가 N분째 돈다(관문 X 중)'로 보인다. 빈 값이면 지운다."""
    d = lock_dir(repo)
    f = d / f"run.{os.getpid()}" if d else None
    try:
        name, ts = (f.read_text(encoding="utf-8").strip().split("\t") + ["0"])[:2]
        f.write_text(f"{name}\t{ts}" + (f"\t{' '.join(str(text).split())[:80]}" if text else ""), encoding="utf-8")
    except (OSError, AttributeError, ValueError):
        pass     # 표식이 없다(부모 도구 아래에서 돈다·잠금 없이 돈다): 적지 않는다


class run_guard:
    """키트 도구가 도는 동안 `kit.py upgrade --apply`가 도구·템플릿을 바꾸지 못하게 한다(공유 잠금). 반대로 업그레이드가 돌거나 차례를
    기다리는 중이면 wait초까지 기다린 뒤 KitBusy — 도는 도중에 판이 바뀌어 옛 판과 새 판이 섞이거나(현장), bash가 읽던 스크립트가
    바뀌어 통과한 시험이 rc 2로 끝나는 일(현장: 585 passed인데 헛보완 투입)을 막는다. 자식 프로세스는 부모의 잠금 아래에서 돈다(KIT_RUN_LOCKED)."""

    def __init__(self, repo, name, wait=0):
        self.repo, self.name, self.wait, self.fh, self.mark, self.since = repo, name, wait, None, None, time.time()

    def __enter__(self):
        if os.environ.get("KIT_RUN_LOCKED") or os.environ.get("KIT_NO_RUN_LOCK") or DRY or os.environ.get("KIT_DRY") == "1":
            return self
        try:
            import fcntl
        except ImportError:
            return self
        d = lock_dir(self.repo)
        if d is None:
            return self
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            return self
        end = time.time() + max(0, self.wait)
        while True:
            pend = upgrade_pending(self.repo, d)
            if not pend:
                fh = open(d / "run.lock", "a+")
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                    self.fh = fh
                    break
                except OSError:
                    fh.close()
            if time.time() >= end:
                raise KitBusy(f"키트 업그레이드가 돌고 있다(pid {(pend or {}).get('pid', '?')}) — {self.name}는 끝난 뒤에 돈다")
            time.sleep(1)
        self.mark = d / f"run.{os.getpid()}"
        try:
            self.mark.write_text(f"{self.name}\t{self.since:.0f}", encoding="utf-8")
        except OSError:
            self.mark = None
        os.environ["KIT_RUN_LOCKED"] = "1"
        return self

    def __exit__(self, *exc):
        if self.fh is None:
            return False
        os.environ.pop("KIT_RUN_LOCKED", None)
        try:
            if self.mark:
                self.mark.unlink()
        except OSError:
            pass
        try:
            import fcntl
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        except (ImportError, OSError):
            pass
        self.fh.close()
        self.fh = None
        return False


_GUARD = None      # 이 프로세스가 쥔 run_guard(guarded_main)


@contextlib.contextmanager
def run_paused(wait=1800):
    """오래 기다리는 일(시험 · 시험 자리 · 앞 관문) 동안 업그레이드 잠금을 놓는다(교훈 L-86). 끝나면 다시 쥔다 — 업그레이드가 돌고 있으면 끝날 때까지.
    부르는 쪽은 그 뒤에 쓸 모듈을 미리 읽어 두어야 한다(디스크의 도구가 새 판일 수 있다). 부모 도구의 잠금 아래에서 돌거나 잠금이 없으면 그냥 지나간다."""
    g = _GUARD
    if g is None or g.fh is None:
        yield
        return
    g.__exit__(None, None, None)
    try:
        yield
    finally:
        g.wait = wait
        try:
            g.__enter__()
        except KitBusy:      # 업그레이드가 멈춘 채 남았다: 한 시간 걸린 시험 결과를 버리지 않고, 읽어 둔 판으로 마친다
            pass


def guarded_main(main, name, wait=20, busy_rc=0):
    """도구의 진입점을 업그레이드 잠금 아래에서 돌린다(미리 보기는 잠그지 않는다). 업그레이드 중이면 한 줄 알리고 busy_rc."""
    argv = sys.argv[1:]
    if any(x in argv for x in ("--dry-run", "--plan", "--help", "-h", "--list")):
        return main()
    repo = argv[argv.index("--repo") + 1] if "--repo" in argv[:-1] else "."
    try:
        wait = float(os.environ.get("KIT_RUN_WAIT", wait))      # 시험·급할 때: 기다릴 초
    except ValueError:
        pass
    try:
        global _GUARD
        guard = run_guard(repo, name, wait=wait)
        guard.__enter__()
        _GUARD = guard
    except KitBusy as e:
        print(f"[참고] {e}. 판이 섞이지 않게 이번에는 돌리지 않는다 — 다음 바퀴에 다시 돈다" if busy_rc == 0 else f"{e} → 끝난 뒤 다시 돌린다",
              file=sys.stdout if busy_rc == 0 else sys.stderr)
        return busy_rc
    try:
        return main()
    finally:
        _GUARD = None
        guard.__exit__(None, None, None)


def main_repo_root(repo):
    """연결된 워크트리가 아니라 메인 체크아웃의 루트(에이전트의 폴더 신뢰·Orca의 저장소 이름은 여기 기준이다). 못 구하면 repo 그대로.
    `--git-common-dir`(상대 경로일 수 있다)의 부모가 메인 체크아웃이다. `--path-format`은 git 2.31부터라 쓰지 않는다."""
    try:
        p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10)
        out = p.stdout.strip()
        if p.returncode == 0 and out:
            g = Path(out)
            g = (g if g.is_absolute() else Path(repo) / g).resolve()
            if g.name == ".git":
                return g.parent
    except (OSError, subprocess.TimeoutExpired):
        pass
    return Path(repo).resolve()


def orca_repo_selector(repo, cfg):
    """Orca CLI의 `--repo` 값. kit.yaml `orca.repo`(예: id:<repoId>, 환경 변수 KIT_REPO가 먼저)가 있으면 그것,
    없으면 `path:<메인 체크아웃>`. Orca는 저장소를 메인 체크아웃 경로로만 안다 — 키트가 연결된 워크트리(예: dev 줄기)에
    있을 때 `path:<그 워크트리>`를 주면 repo_not_found가 난다(현장 확인). 상태 파일(state/)은 여전히 repo(도구가 도는 워크트리)에 쓴다."""
    sel = os.environ.get("KIT_REPO") or cfg_get(cfg or {}, "orca.repo", "") or ""
    return str(sel) if sel else f"path:{main_repo_root(repo)}"


def folder_trust(agent, repo, add=False):
    """에이전트가 이 저장소를 신뢰 폴더로 알고 있는가: True | False | None(알 수 없음 — 그 에이전트의 신뢰 목록을 읽는 법을 모르거나 설치돼 있지 않다).
    지금은 Grok만 안다(~/.grok/trusted_folders.toml, 저장소 루트 기준이라 워크트리의 워커에도 통한다). add=True면 없을 때 등록한다 —
    폴더 신뢰는 그 저장소의 훅·MCP 설정을 에이전트가 실행하게 허용하는 것이라, 부르는 쪽이 사용자의 허락(kit.yaml flow.auto_trust)을 확인하고 부른다."""
    if agent != "grok":
        return None
    store = Path(os.environ.get("GROK_HOME") or Path.home() / ".grok") / "trusted_folders.toml"
    if not store.parent.is_dir():
        return None
    root = main_repo_root(repo)
    key = f'[folders."{root}"]'
    try:
        old = store.read_text(encoding="utf-8") if store.is_file() else ""
    except OSError:
        return None
    i = old.find(key)
    if i >= 0:
        block = old[i + len(key):].split("\n[", 1)[0]
        if re.search(r"^\s*trusted\s*=\s*true\s*$", block, re.M):
            return True
        return False   # 거절로 적혀 있다: 사용자의 결정이라 덮지 않는다
    if not add:
        return False
    try:
        with open(store, "a", encoding="utf-8") as f:
            f.write(("" if not old or old.endswith("\n") else "\n") + f"\n{key}\ntrusted = true\ndecided_at = {int(time.time())}\n")
    except OSError:
        return False
    return True


def msg_epoch(m):
    """Orca 메일의 작성 시각 → epoch 초. 없거나 못 읽으면 0.
    `inbox --full`은 `created_at`에 ISO 문자열('2026-12-03T04:20:56Z')을 준다(현장 확인 — 예전에는 `createdAt` 숫자만 읽어
    늘 0이 나와 나이 검사가 통째로 꺼져 있었다). 숫자(밀리초·초)·숫자 문자열·ISO 문자열(Z·시간대·소수 초)을 모두 받는다."""
    m = m or {}
    v = m.get("createdAt")
    if v in (None, ""):
        v = m.get("created_at")
    if v in (None, ""):
        return 0.0
    try:
        f = float(v)
    except (TypeError, ValueError):
        f = None
    if f is None:
        import datetime as _dt
        s = str(v).strip().replace(" ", "T", 1)
        if s.endswith(("Z", "z")):
            s = s[:-1] + "+00:00"
        s = re.sub(r"(\.\d{6})\d+", r"\1", s)   # 3.9 fromisoformat은 소수 초를 6자리까지만 받는다
        try:
            d = _dt.datetime.fromisoformat(s)
        except ValueError:
            return 0.0
        if d.tzinfo is None:   # 시간대가 없으면 UTC로 본다(Orca는 UTC로 적는다)
            d = d.replace(tzinfo=_dt.timezone.utc)
        return d.timestamp()
    return f / 1000 if f > 1e11 else f


def msg_handled(m):
    """메일이 처리(읽음) 표시됐는가: True | False | None(모름). 짧은 보기는 `handled`, `--full`은 `read`(0·1)로 준다(현장 확인)."""
    m = m or {}
    for k in ("handled", "read"):
        v = m.get(k)
        if v is not None and v != "":
            return str(v).strip().lower() not in ("0", "false", "no")
    return None


def msg_payload(m):
    """Orca 메일의 payload → dict. --full로 읽으면 JSON 문자열로 온다(현장 확인)."""
    pl = (m or {}).get("payload")
    if isinstance(pl, str):
        try:
            pl = json.loads(pl)
        except ValueError:
            return {}
    return pl if isinstance(pl, dict) else {}


def machine_spec():
    """(코어 수, 메모리 GiB) — 모르는 값은 None."""
    mem = None
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for ln in f:
                if ln.startswith("MemTotal:"):
                    mem = int(ln.split()[1]) / 1048576
                    break
    except (OSError, ValueError):
        try:
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
            mem = int(out.stdout.strip()) / 2 ** 30 if out.returncode == 0 else None
        except (OSError, ValueError, subprocess.TimeoutExpired):
            mem = None
    return os.cpu_count(), mem


def inotify_usage():
    """(이 사용자가 연 inotify 인스턴스 수, 한도) — Linux가 아니거나 읽지 못하면 None.

    한도(fs.inotify.max_user_instances, 흔한 기본값 128)는 사용자 단위라 에이전트 세션·편집기·파일 감시 도구가 나눠 쓴다. 차면 새 프로세스의
    파일 감시가 'Too many open files'·'inotify instance limit reached'로 실패한다(현장: 에이전트 세션 스무 개 남짓에서 128이 차
    시뮬 실행이 14회 가운데 4회 실패, 512로 올린 뒤 0회). 수는 프로세스별 fd로 센다(포크로 물려받은 것은 겹쳐 세어 조금 크게 나올 수 있다).
    시험·다른 환경: KIT_INOTIFY='<쓴 수>/<한도>'."""
    ov = os.environ.get("KIT_INOTIFY")
    if ov is not None:
        try:
            u, m = ov.split("/")
            return int(u), int(m)
        except ValueError:
            return None
    try:
        with open("/proc/sys/fs/inotify/max_user_instances", encoding="utf-8") as f:
            mx = int(f.read().strip())
        uid, n = os.getuid(), 0
        for d in os.scandir("/proc"):
            if not d.name.isdigit():
                continue
            try:
                if d.stat().st_uid != uid:
                    continue
                for f in os.scandir(d.path + "/fd"):
                    try:
                        if os.readlink(f.path) == "anon_inode:inotify":
                            n += 1
                    except OSError:
                        pass
            except OSError:
                continue
        return n, mx
    except (OSError, ValueError):
        return None


def inotify_note(used, mx, warn_pct=80):
    """한도에 가까우면 한 줄 안내, 아니면 ''. 올리는 것은 장비 설정이라 사용자가 한다."""
    if not mx or used * 100 < mx * warn_pct:
        return ""
    rec = 512 if mx < 512 else mx * 2
    return (f"inotify 인스턴스 {used}/{mx}({used * 100 // mx}%): 에이전트 세션·파일 감시 도구가 사용자 한도를 나눠 쓴다. 차면 새 프로세스의 파일 감시가 "
            f"실패해 시험·시뮬·개발 서버가 드문드문 죽는다 → 사용자에게 올린다(장비 설정): sudo sysctl fs.inotify.max_user_instances={rec} "
            f"(재부팅 뒤에도: /etc/sysctl.d/에 같은 줄). 세는 법: find /proc/*/fd -lname anon_inode:inotify 2>/dev/null | wc -l")


def suggest_slots(cores=None, mem=None):
    """전체 시험 동시 수 제안: 코어 4개·메모리 8 GiB당 하나(1~8). 시험 하나가 코어 서너 개·메모리 수 GiB를 쓴다고 본 보수적 값."""
    if cores is None and mem is None:
        cores, mem = machine_spec()
    return max(1, min(int((cores or 4) // 4), int((mem or 8) // 8), 8))


def slots_dir(repo):
    """slot.sh 잠금 폴더(<공용 git 디렉터리>/orca-kit/slots). git이 아니면 None."""
    try:
        out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True, text=True, timeout=10)
    except OSError:
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    gd = Path(out.stdout.strip())
    return (gd if gd.is_absolute() else Path(repo) / gd).resolve() / "orca-kit" / "slots"


def pid_start(pid):
    """프로세스 시작 표식(slot.sh pstart와 같은 값: Linux는 부팅 뒤 틱, 그 밖은 ps의 시작 시각). 모르면 '-'."""
    st = Path(f"/proc/{int(pid)}/stat")
    try:
        return st.read_text(encoding="utf-8", errors="replace").rsplit(") ", 1)[1].split()[19]
    except (OSError, IndexError, ValueError):
        if Path("/proc/self/stat").exists():
            return "-"
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5).stdout
        return re.sub(r"[ \n]+", "_", out) or "-"
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return "-"


def pid_live(pid, start=""):
    """그 프로세스가 아직 도는가: 시작 표식이 다르면 pid가 다른 프로세스에 다시 쓰인 것이고, 좀비는 끝난 것이다."""
    if not _alive(pid):
        return False
    try:
        if Path(f"/proc/{int(pid)}/stat").read_text(encoding="utf-8", errors="replace").rsplit(") ", 1)[1][:1] == "Z":
            return False
    except (OSError, IndexError, ValueError):
        pass
    return start in (None, "", "-") or pid_start(pid) in (start, "-")


def slot_entries(repo):
    """slot.sh의 표시 → [{name, slot(잡은 번호 | None = 대기), since, pid, worktree, cmd, cls, tag, n, nsrc}]. 죽은 것은 뺀다:
    둘째 줄의 시작 표식이 지금 그 pid의 것과 다르면 pid가 다른 프로세스에 다시 쓰인 것이다(현장: 46시간 된 대기로 보였다).
    둘째 줄이 없는 옛 판의 표시는 그 pid의 명령이 slot.sh일 때만 산 것으로 본다.
    n·nsrc: 그 명령이 실제로 쓰는 슬롯 수와 출처('-n'·'env'·'cfg'). 그 칸이 없는 옛 판의 표시는 None·''.
    id: 지정 순서(slot.sh --order)에 쓰는 작업 ID(없으면 '')."""
    d = slots_dir(repo)
    out = []
    for f in sorted(d.iterdir()) if d and d.is_dir() else []:
        m = re.match(r"(.+)\.(?:(\d+)\.holder|wait\.(\d+))$", f.name)
        if not m:
            continue
        try:
            text, _, meta = f.read_text(encoding="utf-8", errors="replace").rstrip("\n").partition("\n#\t")
            ts, pid, wt, cmd = (text.split("\t", 3) + ["", "", "", ""])[:4]
            cls, _beat, start, tag, cap, src, wid = (meta.split("\t") + [""] * 7)[:7]
            e = {"name": m.group(1), "slot": int(m.group(2)) if m.group(2) else None, "since": float(ts), "pid": int(pid), "worktree": wt, "cmd": cmd,
                 "cls": cls or "worker", "tag": "" if tag in ("", "-") else tag,
                 "n": int(cap) if cap.isdigit() and int(cap) > 0 else None, "nsrc": src.strip() if cap.isdigit() else "",
                 "id": "" if wid.strip() in ("", "-") else wid.strip()}
        except (OSError, ValueError):
            continue
        if not _alive(e["pid"]):
            continue
        if meta:
            if start not in ("", "-") and pid_start(e["pid"]) not in (start, "-"):
                continue
        else:
            try:
                args = subprocess.run(["ps", "-o", "args=", "-p", pid], capture_output=True, text=True, timeout=5).stdout
            except (OSError, subprocess.TimeoutExpired):
                args = "slot.sh"
            if "slot.sh" not in args:
                continue
        out.append(e)
    return out


def gate_root(repo, cfg=None):
    """관문 워크트리를 둘 폴더. 저장소의 .git 밖이고(웹 빌드 도구가 .git 아래 경로의 모듈을 내주지 않는다),
    /tmp가 아니고(공유 할당량), 경로가 짧다(브라우저 시험의 소켓 경로 길이 한도).
    루트를 정하는 순서: 환경 변수 KIT_GATE_ROOT → kit.yaml flow.gate.worktree_root → ${XDG_CACHE_HOME:-~/.cache}/orca-kit/gate.
    그 아래 <저장소 이름>-<공용 git 경로 해시>를 돌려준다.
    git이 아니면 None."""
    sd = slots_dir(repo)
    if sd is None:
        return None
    gd = sd.parent.parent                                      # 공용 git 디렉터리
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", (gd.parent.name if gd.name == ".git" else gd.name) or "repo")[:24]
    sub = f"{name}-{hashlib.sha256(str(gd).encode()).hexdigest()[:8]}"   # 저장소마다 다른 폴더(같은 루트를 여러 저장소가 써도 섞이지 않는다)
    given = os.environ.get("KIT_GATE_ROOT", "").strip() or str(cfg_get(cfg or {}, "flow.gate.worktree_root", "") or "").strip()
    if given:
        g = Path(os.path.expanduser(given))
        return (g if g.is_absolute() else Path(repo) / g).resolve() / sub
    base = Path(os.environ.get("XDG_CACHE_HOME", "").strip() or Path.home() / ".cache")
    return base / "orca-kit" / "gate" / sub


def log_event(repo, kind, task="", **fields):
    """전이 이력(append-only): orchestration/state/events.jsonl 한 줄 {ts, kind, task, ...}. 현재 상태만 남는 tasks.yaml을 보완한다
    (되짚기·지표). 쓰기 실패는 무시한다(기록 때문에 운영이 멈추지 않게)."""
    import time as _t
    try:
        rec = {"ts": _t.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, "task": task}
        rec.update({k: v for k, v in fields.items() if v not in (None, "")})
        import store
        store.add_event(repo, rec)   # 상태 저장소(DB) + events.jsonl
    except Exception:   # noqa: BLE001  (기록 때문에 운영이 멈추지 않게)
        pass


# Orca worker-list의 state 중 '끝난' 것. 나머지(running 등)는 진행 중으로 본다.
SETTLED_WORKER_STATES = {"succeeded", "failed", "abandoned", "stopped", "cancelled", "canceled"}


def release_merged_terminals(repo, cfg, tid):
    """작업이 merged가 된 자리에서 부른다: 그 작업의 끝난 워커 터미널 해제(실패해도 조용히 넘어간다). 해제한 수."""
    if os.environ.get("KIT_NO_SWEEP") or not cfg_get(cfg, "orca.work_run", ""):
        return 0
    try:
        import worktree_sweep
        return len(worktree_sweep.release_terminals(repo, cfg, only=tid))
    except Exception:  # noqa: BLE001
        return 0


def repo_root(start=None):
    """start(기본 현재 디렉터리)가 속한 git 저장소 최상위. git이 아니면 start 그대로."""
    start = Path(start or Path.cwd()).resolve()
    try:
        out = subprocess.run(["git", "-C", str(start), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10)
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip())
    except OSError:
        pass
    return start


def load_config(repo, path=None):
    """kit.yaml을 읽는다. 없으면 빈 dict."""
    p = Path(path) if path else Path(repo) / CONFIG_REL
    if not p.is_file():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def header_on(cfg):
    """보고서 머리 칸을 요구하나(kit.yaml report.header: require | off). YAML은 따옴표 없는 off를 false로 읽는다 — 둘 다 끔이다."""
    v = cfg_get(cfg, "report.header", "require")
    return not (v is False or str(v).strip().lower() in ("off", "false", "no", "none", "0"))


def agent_lang(cfg):
    """에이전트끼리 주고받는 글(보고 머리 칸·worker_done 본문·도구가 보내는 메일)의 언어: 'en'(기본) | 'ko' 등 프로젝트 언어.
    사람이 읽는 문서(docs/·추적표·의사결정기록·사용자 보고)는 이 값과 관계없이 프로젝트 언어다. 한국어는 같은 내용에 토큰이 더 든다."""
    v = str(cfg_get(cfg, "project.agent_lang", "en") or "en").strip().lower()
    return "en" if v in ("en", "english", "영문", "영어") else v


def cfg_get(cfg, dotted, default=None):
    cur = cfg
    for k in dotted.split("."):
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


class DupKeyLoader(yaml.SafeLoader):
    """같은 매핑 안의 중복 키를 기록하는 로더 (PyYAML 기본은 조용히 덮어쓴다)."""

    duplicates = []


def _construct_mapping(loader, node, deep=False):
    seen = {}
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            hash(key)
        except TypeError:
            continue
        if key in seen:
            DupKeyLoader.duplicates.append((key, key_node.start_mark.line + 1, seen[key]))
        else:
            seen[key] = key_node.start_mark.line + 1
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


DupKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def load_tasks_text(text):
    """tasks.yaml 문자열 → (data, 중복 키 목록[(키, 줄, 처음 줄)])."""
    DupKeyLoader.duplicates = []
    data = yaml.load(text, Loader=DupKeyLoader) or {}
    return data, list(DupKeyLoader.duplicates)


def tasks_path(repo, cfg, override=None):
    if override:
        return Path(override)
    return Path(repo) / cfg_get(cfg, "paths.tasks", "orchestration/tasks.yaml")


def archive_path(repo, cfg):
    return Path(repo) / cfg_get(cfg, "paths.tasks_archive", ARCHIVE_REL)


def load_archive(repo, cfg):
    """보관 파일(merged 작업을 옮겨 둔 곳)의 작업 목록. 없으면 []."""
    p = archive_path(repo, cfg)
    if not p.is_file():
        return []
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return [t for t in (data.get("tasks") or []) if isinstance(t, dict) and t.get("id")]


def all_tasks(repo, cfg, override=None):
    """(tasks.yaml data, {id: 작업}) — 보관 파일 작업도 포함한다(같은 ID면 tasks.yaml이 이긴다)."""
    if not override:   # 상태 저장소(DB)에서 읽는다. tasks.yaml이 바뀌었으면 먼저 들여온다
        import store
        return store.all_tasks(repo, cfg)
    data, _ = load_tasks_text(tasks_path(repo, cfg, override).read_text(encoding="utf-8"))
    out = {}
    for t in load_archive(repo, cfg) + [t for t in (data.get("tasks") or []) if isinstance(t, dict)]:
        if t.get("id") is not None:
            out[str(t["id"])] = t
    return data, out


def git_remote(cfg):
    """브랜치를 올릴 git 원격 이름. 빈 값이면 로컬 전용 운영(원격 push 없음)."""
    v = cfg_get(cfg, "project.git_remote", "origin")
    return "" if v in (None, False) else str(v).strip()


def is_gate(t, cfg):
    tid = str(t.get("id", ""))
    return tid.startswith("G-") or tid in [str(g) for g in (cfg.get("gates") or [])]


def is_gate_target(t, cfg):
    """병합 관문(gate.py)이 다루는 작업인가.
    · 요구사항 작업: L1·게이트가 아니고, 통합 브랜치가 아닌 작업 브랜치(req/…)가 있고, base가 통합 브랜치(int/…)다.
    · 체계 작업: layer L0이고 작업 브랜치(sys/<ID>)가 main 브랜치로 들어간다. main은 매니저 체크아웃이라 워커가 직접 쓸 수 없다.
    작업 브랜치가 통합 브랜치·main 그 자체인 작업(L0 공통 int/common, 옛 양식의 branch: main)은 관문 대상이 아니다 —
    그 브랜치에 바로 커밋되므로 반영을 확인하고 status로 닫는다."""
    ip = str(cfg.get("integration_prefix") or "int/")
    main_b = str(cfg_get(cfg, "project.main_branch", "main") or "main")
    src, dst = str(t.get("branch") or ""), str(t.get("base") or "")
    if str(t.get("layer")) == "L1" or is_gate(t, cfg) or not src or src == dst or src == main_b or src.startswith(ip):
        return False
    return dst.startswith(ip) or (dst == main_b and str(t.get("layer")) == "L0")


def l1_standing(cfg):
    """L1 통합 세션을 G-0 뒤에 미리 띄워 두는 운영인가(kit.yaml flow.l1_launch: standing). 기본은 gate —
    req 병합은 병합 관문(gate.py)이 하고, L1 세션은 모듈의 req가 모두 merged일 때 모듈 게이트를 하러 뜬다.
    미리 띄워 둔 통합 세션은 '머지 지시 대기'로 구독 슬롯을 차지한다(현장: 진행 10개 가운데 4개가 대기 중인 통합 세션)."""
    return str(cfg_get(cfg or {}, "flow.l1_launch", "gate") or "gate").strip().lower() == "standing"


NO_REQ_DEP = "모듈의 req(L2)가 deps에 없음"


def open_deps(t, tasks, cfg=None):
    """아직 merged가 아닌 선행 작업. flow.l1_launch: standing이면 L1 통합 작업은 L2 선행을 기다리지 않는다(먼저 띄워 두고 req마다 머지)."""
    out = []
    standing = l1_standing(cfg)
    for d in as_list(t.get("deps")):
        dt = tasks.get(d)
        if dt is None:
            out.append(d)
            continue
        if standing and str(t.get("layer")) == "L1" and str(dt.get("layer")) == "L2":
            continue
        if str(dt.get("status", "todo")).strip().lower() != "merged":
            out.append(d)
    # gate 방식의 L1은 모듈 게이트다: 모듈의 req(L2)가 deps에 하나도 없으면 아직 할 일이 없다(G-0 직후에 빈 통합 세션이 뜨지 않게)
    if not standing and str(t.get("layer")) == "L1" and not any(str((tasks.get(d) or {}).get("layer")) == "L2" for d in as_list(t.get("deps"))):
        out.append(NO_REQ_DEP)
    return out


def is_ready(t, tasks, cfg):
    """투입 가능: status todo/ready, hold(보류 사유) 없음, 게이트 아님, 선행 작업 충족."""
    if str(t.get("status", "todo")).strip().lower() not in ("todo", "ready") or t.get("hold"):
        return False
    return not is_gate(t, cfg) and not open_deps(t, tasks, cfg)


def task_module(t):
    """module 필드(구 이름 product 허용)."""
    return str(t.get("module", t.get("product", "common")))


def as_list(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v]
    return [str(v)]
