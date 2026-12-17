#!/usr/bin/env python3
"""키트 자동 업데이트: 새 판이 나왔는지 때때로 보고, 정한 방식대로 적용하거나 알린다.

  python3 orchestration/tools/kit_update.py                        # 지금 상태(방식 · 설치본 · 새 판 · 왜 기다리는지)
  python3 orchestration/tools/kit_update.py --check                # 지금 새 판을 확인한다(확인만. 적용·알림은 하지 않는다)
  python3 orchestration/tools/kit_update.py --apply                # 지금 적용한다(방식·기다림과 상관없이. 도는 작업이 있어도 된다 — 도는 도구는 기다린다)
  python3 orchestration/tools/kit_update.py --mode auto|notify|off # 이 프로젝트의 방식을 바꾼다(kit.yaml update.mode)

방식(kit.yaml update.mode):
  auto    조용할 때 스스로 적용하고 로컬에 커밋한다(push하지 않는다). 무엇을 했는지 마스터·매니저 Run에 알린다
  notify  새 판이 나오면 마스터 Run에 한 번 알린다(이 칸이 없는 설치본도 이렇게 한다)
  off     보지 않는다
auto가 적용하는 때 — 모두 맞아야 한다. 하나라도 아니면 바꾸지 않고 다음에 다시 본다:
  나온 지 update.delay_h(기본 24)시간이 지났다 · 메인 체크아웃이 기본 브랜치(다른 곳에서 돌리면 update.branch)에 있다 · running·review 작업과 배경 관문이 없다 ·
  도는 키트 도구가 없다 · 바꿀 파일에 커밋하지 않은 변경이 없다 · 손으로 합칠 파일이 없다(있으면 사람에게 알린다)
적용한 뒤 도구 점검(구문 · 도구 띄우기 · 작업 목록 검사 · 현황)이 새로 떨어지면 전부 되돌리고, 그 판은 다시 시도하지 않는다.

새 판: 키트 저장소의 main에 커밋된 것만이다. 개발 중인 작업 폴더는 쓰지 않는다 — 따로 받아 둔 사본(~/.cache/orca-kit/release)에서 적용한다.
어디서 받나: kit.yaml update.source → 스킬 링크(~/.claude/skills/orca-orchestration-kit)가 가리키는 키트 저장소의 origin(원격이 없으면 그 폴더) → 설치할 때 쓴 키트 저장소.
  auto는 그 저장소의 main에 올라온 코드를 이 장비에서 돌린다는 뜻이다. 믿는 저장소에만 쓴다.
멈추기: 키트의 kit-manifest.yaml auto_update: false가 main에 올라오면 모든 설치본의 auto가 그 판을 적용하지 않고 알리기만 한다.
언제 보나: advance.py --tick과 예약 점검(quota_watch.py)이 부른다. 확인은 update.check_h(기본 6)시간에 한 번, 떨어져 나온 배경 프로세스가 한다.
상태: <git 공용 폴더>/orca-kit/update.json · 기록 update.log (커밋되지 않는다)
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

T = Path(__file__).resolve().parent
MODES = ("auto", "notify", "off")
KIT_PY = "skills/orca-orchestration-kit/scripts/kit.py"
RETRY_S = 900          # 기다리는 판을 다시 시도하는 간격
BUSY_S = 600           # 도는 도구가 끝나기를 이만큼까지 기다린다(잠금은 쥐지 않고)


def mode(cfg):
    """auto | notify | off. 칸이 없거나 모르는 값이면 notify(말없이 바꾸지 않는다). YAML의 off는 False로 읽힌다."""
    v = kitlib.cfg_get(cfg, "update.mode", None)
    v = "off" if v is False else str(v or "").strip().lower()
    return v if v in MODES else "notify"


def hours(cfg, key, default):
    try:
        v = kitlib.cfg_get(cfg, f"update.{key}", default)
        return max(0.0, float(default if v in (None, "") else v))
    except (TypeError, ValueError):
        return float(default)


def vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def git(repo, *args, timeout=120):
    """(rc, 출력). 로그인을 묻지 않는다."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_SSH_COMMAND=os.environ.get("GIT_SSH_COMMAND", "ssh -oBatchMode=yes"))
    try:
        p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout if p.returncode == 0 else p.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, f"{type(e).__name__}"


# ───────────────────────── 상태
def state_path(repo):
    d = kitlib.lock_dir(repo)
    return d.parent / "update.json" if d else None


def load(repo):
    p = state_path(repo)
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(repo, st):
    p = state_path(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def installed(repo):
    try:
        return json.loads((Path(repo) / ".orca-kit/installed.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ───────────────────────── 새 판 받기
def source(cfg, st=None):
    """키트 저장소의 주소 | ''."""
    given = os.environ.get("KIT_UPDATE_SOURCE", "").strip() or str(kitlib.cfg_get(cfg, "update.source", "") or "").strip()
    if given:
        return os.path.expanduser(given)
    homes = [os.environ.get("ORCA_CLAUDE_CONFIG_DIR"), os.environ.get("CLAUDE_CONFIG_DIR"), str(Path.home() / ".claude")]
    for h in homes:
        sk = Path(h or "/nonexistent") / "skills/orca-orchestration-kit"
        if (sk / "SKILL.md").is_file():
            root = sk.resolve().parents[1]
            if (root / "kit-manifest.yaml").is_file() and git(root, "rev-parse", "--git-dir")[0] == 0:
                rc, url = git(root, "remote", "get-url", "origin")
                return url if rc == 0 and url else str(root)
    return str((st or {}).get("source") or "")


def release_dir(src):
    base = Path(os.environ.get("XDG_CACHE_HOME", "").strip() or Path.home() / ".cache")
    return base / "orca-kit" / "release" / hashlib.sha256(src.encode()).hexdigest()[:12]


def fetch(src):
    """main의 지금 판을 받는다 → ({version, sha, released, auto}, 오류). released: 그 판 번호가 main에 올라온 시각."""
    d = release_dir(src)
    if not (d / ".git").exists():
        d.parent.mkdir(parents=True, exist_ok=True)
        rc, out = git(d.parent, "clone", "-q", "--no-checkout", "--branch", "main", "--", src, str(d), timeout=600)
    else:
        rc, out = git(d, "fetch", "-q", "--prune", "origin", "+refs/heads/main:refs/remotes/origin/main", timeout=600)
    if rc:
        return None, f"키트 저장소를 받지 못했다({' '.join(re.sub(r'//[^/@ ]+@', '//', out).split())[:160]})"
    rc, sha = git(d, "rev-parse", "origin/main")
    rv, ver = git(d, "show", f"{sha}:VERSION")
    if rc or rv or not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        return None, "키트 저장소의 main에서 판 번호(VERSION)를 읽지 못했다"
    ts = git(d, "log", "--first-parent", "-1", "--format=%ct", sha, "--", "VERSION")[1]
    man = git(d, "show", f"{sha}:kit-manifest.yaml")[1]
    return {"version": ver, "sha": sha, "released": int(ts) if ts.isdigit() else int(time.time()),
            "auto": not re.search(r"(?m)^auto_update:\s*(false|off|no)\b", man)}, ""


def checkout(src, sha):
    """사본을 그 커밋으로 맞춘다 → kit.py 경로 | None."""
    d = release_dir(src)
    if git(d, "checkout", "-q", "-f", "--detach", sha)[0] or not (d / KIT_PY).is_file():
        return None
    return d / KIT_PY


def lineage(src, inst, sha):
    """설치된 판의 커밋이 새 판의 조상인가 → True | False | None(모른다: 커밋 기록이 없다)."""
    c = str(inst.get("kit_commit") or "").split("+")[0]
    if not re.fullmatch(r"[0-9a-f]{40}", c):
        return None
    d = release_dir(src)
    return git(d, "cat-file", "-e", f"{c}^{{commit}}")[0] == 0 and git(d, "merge-base", "--is-ancestor", c, sha)[0] == 0


# ───────────────────────── 알림
def send(cfg, to, subj, body):
    run = str(kitlib.cfg_get(cfg, f"orca.{to}", "") or "")
    if not run or run.startswith("<") or os.environ.get("KIT_NO_ORCA"):
        return False
    try:
        p = subprocess.run([kitlib.orca_cli(), "orchestration", "send", "--to", f"run:{run}", "--type", "status", "--subject", subj[:160], "--body", body[:2400]],
                           capture_output=True, text=True, timeout=60)
        return p.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def tell(repo, cfg, st, key, subj, body, to=("master_run",)):
    """같은 일은 한 번만 알린다."""
    if st.get("told") == key:
        return
    print(f"{subj} — {body}")
    if any([send(cfg, t, subj, body) for t in to]):
        st["told"] = key
        save(repo, st)


CMD = "python3 orchestration/tools/kit_update.py"


# ───────────────────────── 한 번 돌기
def run(repo, cfg, check=False, force=False):
    """확인 → 적용 또는 알림 → 결과 한 줄. force: 사람이 지금 적용하라고 했다."""
    p = state_path(repo)
    if p is None:
        return 1, "git 저장소가 아니다"
    p.parent.mkdir(parents=True, exist_ok=True)
    fh = open(p.with_name("update.lock"), "a")
    try:
        import fcntl
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        pass
    except OSError:
        return 0, "다른 업데이트 확인이 돌고 있다"
    with fh:
        return _run(repo, cfg, check, force)


def _run(repo, cfg, check, force):
    st, now, m = load(repo), time.time(), mode(cfg)
    src = source(cfg, st)
    if not src:
        st.update(checked=now, error="키트 저장소를 모른다 → kit.yaml update.source에 적는다")
        save(repo, st)
        return 1, st["error"]
    if check or force or not st.get("latest") or now - float(st.get("checked") or 0) >= hours(cfg, "check_h", 6) * 3600:
        with kitlib.locked(repo, path=release_dir(src).with_suffix(".lock")):
            latest, err = fetch(src)
        st["checked"] = now
        if err:
            st["error"] = err
            save(repo, st)
            return 1, err
        st.pop("error", None)
        st["latest"] = latest
        save(repo, st)
    new, inst = st["latest"], installed(repo)
    if not inst.get("kit_version"):
        return 1, "설치 기록(.orca-kit/installed.json)이 없다 — 키트가 깔린 브랜치에서 부른다"
    have, ver = str(inst["kit_version"]), new["version"]
    if vkey(ver) <= vkey(have):
        st.pop("wait", None)
        save(repo, st)
        return 0, f"키트 v{have}: 최신이다"
    head = f"키트 새 판 v{ver}(지금 v{have})"
    if check and not force:          # 확인만: 적용도 알림도 하지 않는다
        return 0, f"{head} · 방식 {m}"
    if m == "off" and not force:
        return 0, f"{head} · 자동 업데이트 꺼짐"
    if m == "notify" and not force:
        tell(repo, cfg, st, f"notify:{ver}", head, f"이 프로젝트는 알리기만 한다(kit.yaml update.mode). 조용한 때에 적용한다: `{CMD} --apply`. "
             "합칠 파일이 있으면 적용하지 않고 알려 준다. 사용자 확인이 필요하면 먼저 받는다.")
        return 0, f"{head} · 알림만"
    why = ""
    if not force:
        left = float(new.get("released") or 0) + hours(cfg, "delay_h", 24) * 3600 - now
        if new.get("auto") is False:
            why = "키트 쪽에서 이 판의 자동 적용을 멈췄다(auto_update: false)"
        elif (st.get("failed") or {}).get("sha") == new["sha"]:
            return 1, f"{head} · 앞서 실패한 판이다: {st['failed'].get('why')}"
        elif left > 0:
            why = f"나온 지 얼마 안 됐다({left / 3600:.0f}시간 뒤부터 적용)"
    if not why and lineage(src, inst, new["sha"]) is False:
        why = "설치된 판이 키트 main의 이력에 없다(이력이 바뀌었거나 다른 저장소다)"
        tell(repo, cfg, st, f"manual:{ver}", f"{head}: 자동으로 적용하지 않았다", f"{why}. 사람이 본다: {src if '@' not in src else '키트 저장소'}")
        if force:
            return 4, f"{head} · {why}"
    if why:
        st["wait"] = why
        save(repo, st)
        return 0, f"{head} · {why}"
    # 다른 프로젝트가 같은 사본을 다른 판으로 바꾸지 못하게 적용이 끝날 때까지 쥔다
    res, end = {"state": "busy", "why": ""}, now + float(os.environ.get("KIT_UPDATE_BUSY_S", BUSY_S))
    while True:
        with kitlib.locked(repo, path=release_dir(src).with_suffix(".lock")):
            kp = checkout(src, new["sha"])
            if kp is None:
                st["wait"] = "받아 둔 키트 사본을 펼치지 못했다"
                save(repo, st)
                return 1, f"{head} · {st['wait']}"
            env = {k: v for k, v in os.environ.items() if k not in ("KIT_RUN_LOCKED", "KIT_DRY")}
            p = subprocess.run([sys.executable, str(kp), "upgrade", "--target", str(repo), "--auto", "--wait", "0"] + (["--busy-ok"] if force else []),
                               capture_output=True, text=True, env=dict(env, PYTHONDONTWRITEBYTECODE="1"), stdin=subprocess.DEVNULL)
        last = [ln for ln in p.stdout.splitlines() if ln.startswith("AUTO ")]
        try:
            res = json.loads(last[-1][5:])
        except (IndexError, ValueError):
            res = {"state": "failed", "why": "적용 도구가 결과 없이 끝났다: " + " ".join((p.stderr or p.stdout).split())[-200:]}
        if res["state"] != "busy" or time.time() >= end:
            break
        time.sleep(float(os.environ.get("KIT_UPDATE_POLL", 15)))
    s, why = res["state"], res.get("why") or ""
    st["tried"] = time.time()
    if s == "applied":
        st.pop("wait", None), st.pop("failed", None)
        st["applied"] = {"from": have, "to": ver, "ts": int(time.time()), "commit": res.get("commit")}
        notes = res.get("notes") or []
        np = state_path(repo).with_name("update-notes.md")
        np.write_text(f"# v{have} → v{ver} 적용 뒤 볼 것\n\n" + "\n".join(notes) + "\n", encoding="utf-8")
        save(repo, st)
        body = (f"커밋 {res.get('commit')}(파일 {res.get('files')}개, 로컬에만. push는 하지 않았다). 점검 통과. 적용 뒤 볼 것 {len(notes)}줄: {np}"
                + (f" · 매니저는 {', '.join(Path(x).name for x in res['sessions'][:4])}을 다시 읽는다" if res.get("sessions") else "")
                + (f" · 프로젝트 소유라 바꾸지 않은 파일: {', '.join(Path(x).name for x in res['seeds'][:5])}" if res.get("seeds") else "")
                + " · 되돌리기: git revert " + str(res.get("commit")))
        tell(repo, cfg, st, f"applied:{ver}", f"키트 v{have} → v{ver} {'적용' if force else '자동 적용'}", body, to=("master_run", "work_run"))
        return 0, f"키트 v{have} → v{ver} 적용 · 커밋 {res.get('commit')}"
    if s == "current":
        return 0, f"키트 v{have}: 최신이다"
    if s == "failed":
        st["failed"] = {"version": ver, "sha": new["sha"], "why": why}
        st.pop("wait", None)
        save(repo, st)
        tell(repo, cfg, st, f"failed:{new['sha']}", f"{head}: 적용하지 못했다", f"{why}. 이 판은 다시 시도하지 않는다. 키트 피드백으로 남긴다.")
        return 1, f"{head} · {why}"
    st["wait"] = why or "도는 키트 도구가 있다"
    save(repo, st)
    if s == "manual":
        tell(repo, cfg, st, f"manual:{ver}", f"{head}: 자동으로 적용하지 않았다", f"{why}. 손으로 합친다: python3 {release_dir(src) / KIT_PY} upgrade --target {repo}")
        return 4, f"{head} · {st['wait']}"
    return 3 if force else 0, f"{head} · 기다린다: {st['wait']}"


def due(repo, cfg):
    """배경 확인을 띄울 때인가(빠르다: 파일 둘만 본다)."""
    m = mode(cfg)
    if m == "off" or os.environ.get("KIT_NO_UPDATE"):
        return False
    st, now = load(repo), time.time()
    if now - float(st.get("checked") or 0) >= hours(cfg, "check_h", 6) * 3600:
        return now - float(st.get("kicked") or 0) >= 60
    new = st.get("latest") or {}
    if m != "auto" or not new or vkey(new.get("version")) <= vkey(installed(repo).get("kit_version") or "0"):
        return False
    return ((st.get("failed") or {}).get("sha") != new.get("sha") and new.get("auto") is not False
            and now >= float(new.get("released") or 0) + hours(cfg, "delay_h", 24) * 3600
            and now - max(float(st.get("kicked") or 0), float(st.get("tried") or 0)) >= RETRY_S)


def kick(repo):
    """때가 됐으면 배경에서 한 번 돌린다(바퀴를 붙잡지 않는다) → 띄웠는가. 실패해도 조용하다."""
    try:
        root = kitlib.main_repo_root(repo) or Path(repo)
        cfg = kitlib.load_config(root)
        if not due(root, cfg):
            return False
        st = load(root)
        st["kicked"] = time.time()
        save(root, st)
        log = state_path(root).with_name("update.log")
        if log.is_file() and log.stat().st_size > 200_000:
            log.unlink()
        env = {k: v for k, v in os.environ.items() if k not in ("KIT_RUN_LOCKED", "KIT_DRY")}
        with open(log, "a", encoding="utf-8") as lf:
            subprocess.Popen([sys.executable, str(root / "orchestration/tools/kit_update.py"), "--run", "--repo", str(root)], cwd=str(root), env=env,
                             stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
        return True
    except Exception:  # noqa: BLE001 — 업데이트 확인이 깨져도 바퀴는 돈다
        return False


def line(repo, cfg):
    """현황 한 줄(알릴 것이 없으면 '')."""
    root = kitlib.main_repo_root(repo) or Path(repo)
    st, m = load(root), mode(cfg)
    have = str(installed(root).get("kit_version") or "")
    if m == "off" or not have:
        return ""
    new = st.get("latest") or {}
    if not new or vkey(new.get("version")) <= vkey(have):
        stale = time.time() - float(st.get("checked") or 0) < 86400 and st.get("error")
        return f"키트 업데이트: 새 판을 확인하지 못했다 — {st['error']}" if stale else ""
    out = f"키트 업데이트: v{have} → v{new['version']} 나옴 · {'자동' if m == 'auto' else '알림만'}"
    if (st.get("failed") or {}).get("sha") == new.get("sha"):
        return out + f" · 적용하지 못했다({st['failed'].get('why')})"
    if m == "auto":
        return out + (f" · 기다린다: {st['wait']}" if st.get("wait") else " · 조용해지면 적용한다")
    return out + f" → 조용한 때에 {CMD} --apply"


def set_mode(repo, cfg, v, config=None):
    import setup
    p = Path(config) if config else Path(repo) / kitlib.CONFIG_REL
    cur = kitlib.cfg_get(cfg, "update.mode", None)
    if str("off" if cur is False else cur) != v:
        setup.edit_file(p, [(["update", "mode"], v)], False)
    st = load(repo)
    for k in ("wait", "told"):
        st.pop(k, None)
    save(repo, st)
    return {"auto": "조용할 때 스스로 적용하고 로컬에 커밋한다", "notify": "새 판이 나오면 알리기만 한다", "off": "새 판을 보지 않는다"}[v]


def main(argv=None):
    ap = argparse.ArgumentParser(description="키트 자동 업데이트")
    ap.add_argument("--check", action="store_true", help="지금 새 판을 확인한다"), ap.add_argument("--apply", action="store_true", help="지금 적용한다")
    ap.add_argument("--mode", choices=MODES, help="이 프로젝트의 방식을 바꾼다")
    ap.add_argument("--run", action="store_true", help=argparse.SUPPRESS), ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    root = kitlib.main_repo_root(kitlib.repo_root(a.repo))
    cfg = kitlib.load_config(root, a.config)
    if a.mode:
        print(f"자동 업데이트: {a.mode} — {set_mode(root, cfg, a.mode, a.config)} ({kitlib.CONFIG_REL} update.mode. 커밋은 매니저가 한다)")
        return 0
    if a.check or a.apply or a.run:
        rc, out = run(root, cfg, check=a.check, force=a.apply)
        print((time.strftime("%m-%d %H:%M ") if a.run else "") + out)
        return rc
    st = load(root)
    print(f"자동 업데이트: {mode(cfg)}" + ("" if kitlib.cfg_get(cfg, "update.mode", None) is not None else " (kit.yaml에 update.mode가 없다 → 알리기만 한다. 바꾸기: --mode auto)"))
    print(f"- 설치본 v{installed(root).get('kit_version') or '?'} · 확인한 새 판 " + (f"v{st['latest']['version']}" if st.get("latest") else "없음")
          + (f" · 마지막 확인 {time.strftime('%m-%d %H:%M', time.localtime(st['checked']))}" if st.get("checked") else " · 확인한 적 없음"))
    src = source(cfg, st)
    print(f"- 키트 저장소: {re.sub(r'//[^/@ ]+@', '//', src) or '모른다 → kit.yaml update.source에 적는다'}")
    for k, lab in (("error", "확인 실패"), ("wait", "기다리는 까닭")):
        if st.get(k):
            print(f"- {lab}: {st[k]}")
    if st.get("applied"):
        x = st["applied"]
        print(f"- 마지막 적용: v{x['from']} → v{x['to']} ({time.strftime('%m-%d %H:%M', time.localtime(x['ts']))}, 커밋 {x.get('commit')})")
    ln = line(root, cfg)
    if ln:
        print(f"→ {ln}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
