#!/usr/bin/env python3
"""워크트리 정리: 일이 끝나 필요 없어진 워커 워크트리를 찾아 지운다(잃을 것이 없을 때만).

  python3 orchestration/tools/worktree_sweep.py              # 미리 보기: 정리할 것 · 확인 필요 · 남겨 둠(이유)
  python3 orchestration/tools/worktree_sweep.py --apply      # '정리' 판정만 지운다
  python3 orchestration/tools/worktree_sweep.py --apply --orphans   # 어느 작업 것인지 모르는 것도(main에 다 들어 있을 때만)
옵션: --idle-min 60 (마지막 활동이 이보다 최근이면 건드리지 않는다) --json
launch.sh가 kit.yaml cleanup.auto_sweep(기본 true)이면 투입 전에 한 시간에 한 번 '정리'만 돌린다(주인 없는 것은 안 지운다).

'정리' = 아래를 모두 만족할 때만:
  - Orca 메인 워크트리가 아니고, 사용자가 고정(pin)하지 않았고, 자식 워크트리가 없다
  - 진행 중인 디스패치가 없다(이 워크트리의 Orca 워커가 모두 끝남)
  - 커밋하지 않은 변경이 없다
  - 마지막 활동이 idle-min보다 오래됐다
  - 일이 끝났다: 구현(new·retry·handoff)은 작업이 merged이고 HEAD가 기준·메인 브랜치에 들어 있다.
    '들어 있다' = 조상이거나, 해시는 달라도 내용이 다 들어 있다(같은 패치가 있거나, 병합해 봐도 기준이 바뀌지 않는다).
    워커 브랜치를 push하지 않고 내용만 통합 브랜치로 옮기는 운영에서도 정리가 돈다.
    검토(-RV)는 보고서 폴더가 메인에 들어왔거나 대상 작업이 merged다. 통합(L1)은 작업이 merged이고 HEAD가 메인에 있다.
지울 때: 끝난 워커의 터미널 해제(worker-release) → orca worktree rm --delete-branch(워크트리가 쓰던 로컬 브랜치만) →
         kit.yaml run.cleanup_hook → 그 작업의 한도 전환 보존 브랜치(wip/<ID>-quota-*). 기록: state/sweep.log
작업 브랜치(req/<ID>)·통합 브랜치는 지우지 않는다(이력이다).
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import routing  # noqa: E402
import status  # noqa: E402

SAFE, CHECK, KEEP = "정리", "확인 필요", "남겨 둠"
# 정리할 때 지우지 않고 옮기는 무시 대상(git이 보지 않는 파일). 워커가 남긴 실물 녹화·측정 원자료가 워크트리와 함께 사라진 사례(KF: out/ 아래 녹화)
KEEP_IGNORED = ["out/", "data/", "recordings/", "*.bag", "*.mcap", "*.db3", "*.mp4", "*.mkv", "*.avi", "*.mov", "*.h264", "*.h265"]


def git(repo, *a):
    p = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    return p.returncode, p.stdout.strip()


def keep_patterns(cfg):
    v = kitlib.cfg_get(cfg, "cleanup.keep_ignored", None)
    if v is None:
        return list(KEEP_IGNORED)
    return [str(x).strip() for x in (v if isinstance(v, list) else [v]) if str(x).strip()]


def kept_dir(repo, cfg):
    """옮길 곳. cleanup.kept_dir가 빈 문자열이면 옮기지 않는다(None → 그 워크트리를 지우지 않고 '확인 필요'로 남긴다)."""
    v = kitlib.cfg_get(cfg, "cleanup.kept_dir", None)
    if v is None:
        ld = kitlib.lock_dir(repo)      # <git 공용 폴더>/orca-kit/locks
        return (ld.parent if ld else kitlib.main_repo_root(repo) / ".git" / "orca-kit") / "kept"
    v = str(v).strip()
    if not v:
        return None
    p = Path(os.path.expanduser(v))
    return p if p.is_absolute() else kitlib.main_repo_root(repo) / p


def kept_ignored(path, cfg):
    """워크트리의 무시 대상 가운데 cleanup.keep_ignored에 드는 파일(워크트리 기준 경로). 'out/' 꼴은 그 폴더 아래 전부, '*.mp4' 꼴은 어느 깊이든."""
    specs = []
    for pat in keep_patterns(cfg):
        pat = pat.replace("\\", "/").lstrip("/")
        if pat.endswith("/"):
            specs.append(f":(glob){pat}**")
        elif "/" in pat:
            specs.append(f":(glob){pat}")
        else:
            specs.append(f":(glob)**/{pat}")
    if not specs or not Path(path).is_dir():
        return []
    p = subprocess.run(["git", "-C", str(path), "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", *specs],
                       capture_output=True, text=True)
    return [x for x in p.stdout.split("\0") if x] if p.returncode == 0 else []


def keep_files(repo, cfg, info, dry=False):
    """지우기 전에 남길 파일을 kept_dir/<워크트리 이름>/으로 옮긴다 → (옮긴 수, 옮긴 곳, 오류)."""
    import shutil
    files = info.get("kept") if info.get("kept") is not None else kept_ignored(info["path"], cfg)
    if not files:
        return 0, "", ""
    dst = kept_dir(repo, cfg)
    if dst is None:
        return 0, "", f"무시 대상에 남길 파일 {len(files)}개가 있는데 cleanup.kept_dir가 비어 있다"
    base = dst / info["name"]
    if base.exists():
        base = dst / f"{info['name']}-{time.strftime('%Y%m%d-%H%M%S')}"
    if dry:
        return len(files), str(base), ""
    try:
        for f in files:
            src, to = Path(info["path"]) / f, base / f
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(to))
        (base / "KEPT.txt").write_text(f"워크트리 {info['path']} (브랜치 {info.get('branch') or '?'}, 작업 {info.get('kit_id') or '?'})를 "
                                       f"{time.strftime('%F %T')}에 정리하면서 옮긴 무시 대상 {len(files)}개\n", encoding="utf-8")
    except OSError as e:
        return 0, str(base), f"옮기지 못했다: {e}"
    return len(files), str(base), ""


def ref(repo, cfg, b):
    """브랜치 → 비교에 쓸 참조(원격 운영이면 <원격>/<브랜치>). 없으면 None."""
    rem = kitlib.git_remote(cfg)
    for r in ([f"{rem}/{b}"] if rem else []) + [b]:
        if git(repo, "rev-parse", "-q", "--verify", r)[0] == 0:
            return r
    return None


def contained(repo, head, r):
    return bool(r) and git(repo, "merge-base", "--is-ancestor", head, r)[0] == 0


def content_merged(repo, head, r):
    """커밋 해시는 다르지만 head의 내용이 r에 다 들어 있는가. 워커 브랜치를 그대로 병합하지 않고 내용만 옮기는 운영
    (cherry-pick · squash · 손으로 옮긴 커밋)에서는 조상 관계가 없어 merged 작업이 모두 '확인 필요'로 남았다(현장).
      1) head에만 있는 커밋이 모두 r에 같은 패치로 들어 있다(git cherry가 전부 '-')
      2) head를 r에 병합해 봐도 r이 바뀌지 않는다(충돌 없이 병합한 트리 == r의 트리)
    둘 다 아니면 False(잃을 것이 있을 수 있다 → 사람이 본다)."""
    if not r or not head:
        return False
    rc, out = git(repo, "cherry", r, head)
    if rc == 0 and out and all(l.startswith("-") for l in out.splitlines()):
        return True
    p = subprocess.run(["git", "-C", str(repo), "merge-tree", "--write-tree", r, head], capture_output=True, text=True)
    if p.returncode != 0 or not p.stdout.strip():      # 충돌(1) · 옛 git(--write-tree 없음) → 내용 병합으로 보지 않는다
        return False
    return p.stdout.split()[0] == git(repo, "rev-parse", f"{r}^{{tree}}")[1]


def merged_into(repo, head, r):
    """(들어 있음, 방식) — 방식: 'ancestor'(그대로 병합) | 'content'(내용만 옮김) | ''."""
    if contained(repo, head, r):
        return True, "ancestor"
    if content_merged(repo, head, r):
        return True, "content"
    return False, ""


def repo_selectors(repo, cfg=None):
    """Orca 저장소 선택자 후보(차례로 시도한다): kit.yaml orca.repo → path:<메인 체크아웃> → path:<경로> → Orca 등록 목록에서 실경로가 같은 것.
    저장소를 다른 디스크로 옮기고 원래 자리에 심볼릭 링크를 두면 Orca에 등록된 경로(링크 쪽)와 git이 주는 경로(실경로)가 달라
    path:<경로>가 repo_not_found로 끝난다(현장)."""
    if cfg is None:
        cfg = kitlib.load_config(repo)
    sel = os.environ.get("KIT_REPO") or kitlib.cfg_get(cfg, "orca.repo", "") or ""
    # Orca는 저장소를 메인 체크아웃 경로로 안다: 키트가 연결된 워크트리(dev 줄기 등)에 있으면 그 워크트리 경로로는 못 찾는다
    main = kitlib.main_repo_root(repo)
    for s in ([str(sel)] if sel else []) + [f"path:{main}", f"path:{repo}"]:
        yield s
    real = os.path.realpath(str(main))
    d = status.orca_json(["repo", "list"])
    for r in (d.get("result") or {}).get("repos") or []:
        p = str(r.get("path") or "")
        if r.get("id") and p and os.path.realpath(os.path.expanduser(p)) == real:
            yield f"id:{r['id']}"


def orca_worktrees(repo, cfg=None):
    err, tried = "worktree list 실패", set()
    for sel in repo_selectors(repo, cfg):
        if sel in tried:
            continue
        tried.add(sel)
        d = status.orca_json(["worktree", "list", "--repo", sel, "--limit", "1000"])
        if d.get("ok", False):
            return (d.get("result") or {}).get("worktrees") or [], None
        err = (d.get("error") or {}).get("message", "worktree list 실패")
    return None, err


def refs_of(repo, cfg, b):
    """브랜치의 비교 참조들: 원격과 로컬 둘 다(있는 것만, 같은 커밋이면 하나). 보호 브랜치 push를 관문 때로 미루는 저장소에서는
    로컬 메인이 원격보다 앞서 있다 — 원격만 보면 로컬 메인에 다 들어 있는 워크트리가 '기준에 없는 커밋 N개'로 남는다(현장)."""
    rem = kitlib.git_remote(cfg)
    out, seen = [], set()
    for r in ([f"refs/remotes/{rem}/{b}"] if rem and b else []) + ([f"refs/heads/{b}"] if b else []):
        rc, sha = git(repo, "rev-parse", "-q", "--verify", r)
        if rc == 0 and sha and sha not in seen:
            seen.add(sha)
            out.append(r)
    return out


def merged_any(repo, head, refs):
    """여러 기준 가운데 하나라도 들어 있으면 (True, 방식). 그대로 병합된 것(ancestor)을 먼저 찾는다."""
    hows = [merged_into(repo, head, r)[1] for r in refs]
    how = "ancestor" if "ancestor" in hows else ("content" if "content" in hows else "")
    return bool(how), how


def classify(repo, cfg, tasks, workers, wts, idle_min=60, now=None, merged_idle_min=None):
    """워크트리마다 (판정, 이유, 정보). workers: Orca 워커 기록 전부(끝난 것 포함, status.all_workers).
    merged_idle_min: 작업이 merged인 워크트리에 쓰는 쉼 기준(기본 cleanup.merged_idle_min, 10분). 끝난 작업은 이어 쓸 일이 없어 한 시간을
    기다릴 이유가 없다 — 기다리는 동안 보완·검토 회차마다 하나씩 쌓인다(현장: 30분에 48개)."""
    now = now or time.time()
    if merged_idle_min is None:
        mi = kitlib.cfg_get(cfg, "cleanup.merged_idle_min", 10)
        merged_idle_min = min(idle_min, float(10 if mi in (None, "") else mi))
    main_b = kitlib.cfg_get(cfg, "project.main_branch", "") or ""
    if not main_b or not ref(repo, cfg, main_b):   # 설정이 없거나 그 브랜치가 없으면 메인 워크트리의 현재 브랜치(예: master)
        main_b = git(repo, "symbolic-ref", "--short", "HEAD")[1] or main_b or "main"
    main_r = ref(repo, cfg, main_b)
    main_rs = refs_of(repo, cfg, main_b) or ([main_r] if main_r else [])
    rows = routing.read_dispatch(repo, set(tasks))
    by_name, by_did = {}, {r["did"]: r for r in rows}
    for r in rows:   # launch.sh가 정한 워크트리 이름(dispatch.tsv 4번째 칸)
        if r.get("kit_id") and r.get("name"):
            by_name.setdefault(r["name"], []).append(r)
    by_path = {}
    for w in workers:
        by_path.setdefault(kitlib.workspace_path(w.get("workspace")).rstrip("/"), []).append(w)
    ids = set(tasks)
    here, main_wt = Path(repo).resolve(), kitlib.main_repo_root(repo)   # 도구가 도는 워크트리(연결된 것일 수 있다)와 메인 체크아웃은 지우지 않는다
    ev_pat = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    out = []
    for wt in wts:
        path = str(wt.get("path") or "").rstrip("/")
        name = os.path.basename(path)
        info = {"path": path, "name": name, "branch": str(wt.get("branch") or "").replace("refs/heads/", ""), "kit_id": None, "mode": None,
                "dispatches": []}
        if wt.get("isMainWorktree") or Path(path).resolve() in (here, main_wt):
            continue
        if wt.get("isPinned"):
            out.append((KEEP, "사용자가 고정함", info))
            continue
        if wt.get("childWorktreeIds"):
            out.append((KEEP, "자식 워크트리가 있다", info))
            continue
        if not info["branch"] and Path(path).is_dir():   # Orca가 브랜치를 안 주면 워크트리의 실제 브랜치
            info["branch"] = git(path, "symbolic-ref", "--short", "-q", "HEAD")[1]
        ws = by_path.get(path, [])
        info["dispatches"] = [{"dispatch": w.get("dispatchId"), "state": w.get("state"), "terminal": w.get("terminalState")} for w in ws]
        if any(str(w.get("state")) not in kitlib.SETTLED_WORKER_STATES for w in ws):
            out.append((KEEP, "진행 중인 디스패치", info))
            continue
        # 어느 작업 것인가: Orca 워커 제목 → dispatch.tsv 워크트리 이름 → 브랜치 이름(req/<ID>)
        cand = []
        for w in ws:
            r = by_did.get(w.get("dispatchId"))
            if r and r.get("kit_id"):
                cand.append(r)
        cand += by_name.get(name, [])
        if cand:
            info["kit_id"], info["mode"] = cand[-1]["kit_id"], cand[-1]["mode"]
        else:
            m = re.match(r"(?:req/)?(.+?)(?:-RV(?:-.+)?)?$", info["branch"])
            if m and m.group(1) in ids:
                info["kit_id"], info["mode"] = m.group(1), ("review" if "-RV" in info["branch"] else "new")
        if not Path(path).is_dir():
            out.append((SAFE if info["kit_id"] else CHECK, "폴더가 이미 없다(Orca 기록만 남음)", info))
            continue
        rc, dirty = git(path, "status", "--porcelain")
        if rc != 0:
            out.append((CHECK, "git 상태를 읽지 못했다", info))
            continue
        if dirty:
            out.append((CHECK if info["kit_id"] and str(tasks[info["kit_id"]].get("status")).lower() == "merged" else KEEP,
                        f"커밋하지 않은 변경 {len(dirty.splitlines())}개", info))
            continue
        info["kept"] = kept_ignored(path, cfg)
        if info["kept"] and kept_dir(repo, cfg) is None:
            out.append((CHECK, f"무시 대상에 남길 파일 {len(info['kept'])}개({', '.join(info['kept'][:3])}{' …' if len(info['kept']) > 3 else ''}) — "
                               "cleanup.kept_dir가 비어 있어 지우지 않는다", info))
            continue
        last = float(wt.get("lastActivityAt") or 0) / 1000
        idle = merged_idle_min if info["kit_id"] and str(tasks[info["kit_id"]].get("status", "")).lower() == "merged" else idle_min
        if last and now - last < idle * 60:
            out.append((KEEP, f"최근 활동 {int((now - last) // 60)}분 전(기준 {idle:g}분)", info))
            continue
        head = git(path, "rev-parse", "HEAD")[1]
        tid = info["kit_id"]
        if not tid and any(str((by_did.get(w.get("dispatchId")) or {}).get("title") or "").startswith("ASK ") for w in ws):
            # 조사 워커(ask.py): 읽기만 하고 답 한 줄로 끝난다. 남길 것이 없다(끝났고 변경이 없고 쉬었으면 치운다)
            out.append((SAFE, "조사 워커(끝남 · 남길 것 없음)", info))
            continue
        if not tid:
            ok, how = merged_any(repo, head, main_rs)
            out.append((CHECK, "어느 작업 것인지 모른다" + (f" — {'HEAD가' if how == 'ancestor' else '내용이'} {main_b}에 들어 있어 --orphans로 지울 수 있다" if ok else
                                                           f" — {main_b}에 없는 커밋이 있다"), dict(info, orphan_ok=ok, content=how == "content")))
            continue
        t = tasks[tid]
        st = str(t.get("status", "")).lower()
        if info["mode"] == "review":
            rid = info["branch"].replace("req/", "", 1) if "-RV" in info["branch"] else f"{tid}-RV"
            ev = PurePosixPath(ev_pat.replace("{id}", rid)).parent.as_posix()
            in_main = any(git(repo, "cat-file", "-e", f"{r}:{ev}")[0] == 0 for r in main_rs)
            if in_main or st == "merged":
                out.append((SAFE, "검토 보고서가 " + (f"{main_b}에 들어왔다" if in_main else "끝났다(대상 작업 merged)"), info))
            else:
                out.append((KEEP, f"검토 보고서({ev})가 아직 {main_b}에 없다", info))
            continue
        if st != "merged":
            out.append((KEEP, f"작업 {tid}가 아직 {st}", info))
            continue
        # 구현은 기준(int/<모듈>)이나 메인에, 통합(L1, 자기 브랜치가 int/*)은 메인에 들어 있어야 한다
        # 원격과 로컬을 둘 다 본다: push를 미루는 저장소에서는 로컬 쪽에만 들어 있다
        bases = list(main_rs) if str(t.get("layer")) == "L1" else refs_of(repo, cfg, str(t.get("base") or "")) + list(main_rs)
        hows = [merged_into(repo, head, r)[1] for r in bases]
        if "ancestor" in hows:
            out.append((SAFE, f"작업 {tid} merged · HEAD가 기준에 들어 있다", info))
        elif "content" in hows:   # 내용만 옮긴 병합: 해시는 다르지만 잃을 것이 없다
            out.append((SAFE, f"작업 {tid} merged · 내용이 기준에 다 들어 있다(커밋 해시는 다름)", dict(info, content=True)))
        else:
            n = git(path, "rev-list", "--count", head, "--not", *bases)[1] if bases else "?"
            out.append((CHECK, f"작업 {tid}는 merged인데 이 워크트리에 기준에 없는 커밋 {n}개", info))
    return out


def remove(repo, cfg, info, log):
    if Path(info["path"]).is_dir():      # 워커가 남긴 원자료(무시 대상)는 지우지 않고 옮긴다. 못 옮기면 지우지 않는다
        n, where, err = keep_files(repo, cfg, info)
        if err:
            return False, err
        if n:
            info["kept_to"] = where
    for d in info["dispatches"]:
        if d.get("terminal") != "released":
            status.orca_json(["orchestration", "worker-release", "--dispatch", d["dispatch"]])
    d = status.orca_json(["worktree", "rm", "--worktree", f"path:{info['path']}", "--delete-branch"])   # 폴더가 없어도 Orca 기록을 지운다
    if not d.get("ok", False):
        return False, (d.get("error") or {}).get("message", "worktree rm 실패")
    # 내용만 옮긴 병합이면 git이 그 브랜치를 '병합 안 됨'으로 봐서 --delete-branch가 남겨 둔다 → 내용이 다 들어 있음을 확인했으니 지운다
    # (작업·통합·메인 브랜치는 이력이라 건드리지 않는다)
    br = info.get("branch") or ""
    main_b = kitlib.cfg_get(cfg, "project.main_branch", "") or "main"
    if info.get("content") and br and not re.match(r"(req|int|sys|wip)/", br) and br not in (main_b, "main", "master") \
            and git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{br}")[0] == 0:
        git(repo, "branch", "-q", "-D", br)
    hook = os.environ.get("KIT_CLEANUP_HOOK") or kitlib.cfg_get(cfg, "run.cleanup_hook", "")
    if hook and os.access(hook if os.path.isabs(hook) else repo / hook, os.X_OK):
        subprocess.run([str(hook if os.path.isabs(hook) else repo / hook), info["name"]], capture_output=True)
    try:   # run_logged.sh가 이 워크트리에 준 시험 임시 폴더(<자리>/<경로의 cksum>. 자리는 test_tmp_parents)
        ck = subprocess.run(["cksum"], input=info["path"].encode(), capture_output=True, timeout=10).stdout.split()
        for par in test_tmp_parents():
            pt = par / (ck[0].decode() if ck else "-")
            if ck and pt.is_dir():
                import shutil
                shutil.rmtree(pt, ignore_errors=True)
    except (OSError, subprocess.SubprocessError, AttributeError):
        pass
    if info.get("kit_id"):
        _, wips = git(repo, "for-each-ref", "--format=%(refname:short)", f"refs/heads/wip/{info['kit_id']}-quota-*")
        for b in wips.split():
            git(repo, "branch", "-q", "-D", b)
    log.write("\t".join([dt.datetime.now().strftime("%F %T"), info["name"], info.get("kit_id") or "", info["branch"]]
                         + ([f"kept={info['kept_to']}"] if info.get("kept_to") else [])) + "\n")
    return True, ""


def release_terminals(repo, cfg, tasks=None, workers=None, only=None, dry=False):
    """merged 작업의 끝난 워커 터미널을 해제한다(워크트리는 그대로) → [(dispatch, 작업 ID)].

    워크트리 정리는 한 시간 넘게 쉰 것만 지우므로, 그때까지 끝난 워커의 터미널·에이전트 프로세스가 retained로 쌓였다(현장: 5개).
    작업이 merged면 그 워커에 보완을 이어 붙일 일이 없다 → 바로 해제한다. merged 전에는 건드리지 않는다(보완이 같은 터미널을 이어 쓴다)."""
    run = kitlib.cfg_get(cfg, "orca.work_run", "")
    if not run or not kitlib.cfg_get(cfg, "cleanup.release_on_merge", True):
        return []
    if tasks is None:
        _, tasks = kitlib.all_tasks(repo, cfg)
    if workers is None:
        workers, err = status.all_workers(run)
        if err:
            return []
    by_did = {r["did"]: r for r in routing.read_dispatch(repo, set(tasks))}
    # 메일로 생긴 후속 디스패치(제목이 작업 ID가 아니다)는 dispatch.tsv에 없다 → 같은 워크트리의 워커가 맡은 작업으로 본다(현장: 터미널 하나가 남았다)
    by_ws = {}
    for w in workers:
        tid_ = (by_did.get(w.get("dispatchId")) or {}).get("kit_id")
        p_ = kitlib.workspace_path(w.get("workspace")).rstrip("/")
        if tid_ and p_:
            by_ws[p_] = tid_
    out = []
    for w in workers:
        if str(w.get("state")) not in kitlib.SETTLED_WORKER_STATES or not w.get("terminal") \
                or str(w.get("terminalState")) in ("released", "closed", "None", ""):
            continue
        tid = (by_did.get(w.get("dispatchId")) or {}).get("kit_id") or by_ws.get(kitlib.workspace_path(w.get("workspace")).rstrip("/"))
        if not tid or (only and tid != only) or str((tasks.get(tid) or {}).get("status", "")).lower() != "merged":
            continue
        if not dry:
            d = status.orca_json(["orchestration", "worker-release", "--dispatch", w["dispatchId"]])
            if not d.get("ok", False):
                continue
        out.append((w["dispatchId"], tid))
    return out


def sweep(repo, cfg, apply=False, orphans=False, idle_min=60, quiet=False, limit=0, budget_s=0, only=None, merged_idle_min=None):
    """limit: 한 번에 지울 최대 수(0 = 전부), budget_s: 지우는 데 쓸 최대 초(0 = 제한 없음). 넘는 것은 남겨 두고 다음 호출이 잇는다
    (워크트리 하나를 지우는 데 터미널 해제 + Orca 호출로 2~3초가 든다 — 48개가 한 번에 몰려 도구 호출 제한 120초를 넘긴 사례).
    only: 이 작업의 워크트리만 지운다(병합 관문이 방금 merged로 닫은 작업 — 구현·보완·검토 회차 것을 그 자리에서). merged_idle_min: 그때 쓸 쉼 기준."""
    _, tasks = kitlib.all_tasks(repo, cfg)
    wts, err = orca_worktrees(repo, cfg)
    if err:
        return None, err
    run = kitlib.cfg_get(cfg, "orca.work_run", "")
    workers, werr = status.all_workers(run) if run else ([], None)
    if werr:
        return None, f"워커 목록을 읽지 못해 정리하지 않는다: {werr}"
    res = classify(repo, cfg, tasks, workers, wts, idle_min, merged_idle_min=merged_idle_min)
    done = []
    if apply:
        try:
            release_terminals(repo, cfg, tasks, workers)     # 아직 못 지우는 워크트리(최근 활동·확인 필요)의 터미널도 merged면 해제
        except Exception:  # noqa: BLE001 — 터미널 해제가 깨져도 정리는 돈다
            pass
        rem = kitlib.git_remote(cfg)
        if rem:
            git(repo, "fetch", "-q", rem)
        logp = routing.state_dir(repo) / "sweep.log"
        logp.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        with open(logp, "a", encoding="utf-8") as log:
            for verdict, why, info in res:
                if only and info.get("kit_id") != only:
                    continue
                if verdict == SAFE or (orphans and info.get("orphan_ok")):
                    if (limit and len(done) >= limit) or (budget_s and time.time() - t0 >= budget_s):
                        break
                    ok, e = remove(repo, cfg, info, log)
                    done.append((info, ok, e))
    n_safe = sum(1 for v, _, _ in res if v == SAFE)
    left = max(0, n_safe - sum(1 for i_, ok, _ in done if ok)) if apply else n_safe
    st = routing.state_dir(repo) / "sweep.json"
    try:
        st.write_text(json.dumps({"ts": time.time(), "safe": n_safe, "left": left,
                                  "check": sum(1 for v, _, _ in res if v == CHECK)}), encoding="utf-8")
    except OSError:
        pass
    return (res, done), None


def test_tmp_parents():
    """run_logged.sh가 시험 임시 폴더를 두는 자리들(있을 수 있는 곳 모두): KIT_PT_ROOT · <임시>/kit-pt-<uid> · <캐시>/orca-kit/pt."""
    out = []
    if os.environ.get("KIT_PT_ROOT", "").strip():
        out.append(Path(os.environ["KIT_PT_ROOT"].strip()))
    try:
        out.append(Path(os.environ.get("TMPDIR") or "/tmp") / f"kit-pt-{os.getuid()}")
    except AttributeError:
        pass
    home = os.environ.get("HOME", "").strip()
    cache = os.environ.get("XDG_CACHE_HOME", "").strip() or (str(Path(home) / ".cache") if home else "")
    if cache:
        out.append(Path(cache) / "orca-kit" / "pt")
    return list(dict.fromkeys(out))


def _newest(p):
    """폴더와 두 단계 아래까지에서 가장 최근에 바뀐 시각(pytest는 회차마다 <root>/pytest-of-<사용자>/pytest-<n>을 만든다)."""
    best = 0.0
    try:
        best = p.stat().st_mtime
        for a in os.scandir(p):
            best = max(best, a.stat(follow_symlinks=False).st_mtime)
            if a.is_dir(follow_symlinks=False):
                for b in os.scandir(a.path):
                    best = max(best, b.stat(follow_symlinks=False).st_mtime)
    except OSError:
        pass
    return best


def sweep_test_tmp(cfg, apply=True, now=None, budget_s=15):
    """쉬는 시험 임시 폴더를 지운다 → [(경로, 까닭)] (apply가 아니면 지울 것만).
    워크트리가 없어진 폴더(.kit-top에 적힌 경로가 없다)는 30분 쉬었으면, 워크트리가 살아 있는 폴더는 cleanup.test_tmp_idle_h(기본 24)시간 쉬었으면,
    표식이 없는 옛 폴더는 6시간 쉬었으면 지운다. 0이면 살아 있는 워크트리의 폴더는 두고 나머지만 본다. 다른 프로젝트의 폴더도 같은 규칙이다
    (같은 사용자의 자리를 함께 쓴다) — 지우는 것은 pytest가 남긴 지난 회차의 임시 파일뿐이다."""
    import shutil
    now = now or time.time()
    v = kitlib.cfg_get(cfg or {}, "cleanup.test_tmp_idle_h", 24)
    try:
        live_h = float(24 if v in (None, "") else v)
    except (TypeError, ValueError):
        live_h = 24.0
    t0, out = time.time(), []
    for par in test_tmp_parents():
        try:
            kids = [e for e in os.scandir(par) if e.is_dir(follow_symlinks=False) and e.name.isdigit()]
        except OSError:
            continue
        for e in kids:
            if budget_s and time.time() - t0 > budget_s:
                return out
            p = Path(e.path)
            try:
                top = (p / ".kit-top").read_text(encoding="utf-8").strip()
            except OSError:
                top = ""
            idle = now - _newest(p)
            if top and not Path(top).exists():
                lim, why = 1800, "워크트리 없음"
            elif top:
                lim, why = live_h * 3600, f"{live_h:g}시간 쉼"
            else:
                lim, why = 6 * 3600, "표식 없는 옛 폴더"
            if lim <= 0 or idle < lim:
                continue
            if apply:
                shutil.rmtree(p, ignore_errors=True)
            out.append((str(p), why))
    return out


def tmp_state(cfg):
    """임시 폴더의 여유 → {path, free_pct, free_gb, roots: [(자리, 폴더 수)]} | None(여유 충분·모름). status.tmp_free_warn_pct(기본 20, 0이면 끔)."""
    import shutil
    v = os.environ.get("KIT_TMP_WARN_PCT", "").strip() or kitlib.cfg_get(cfg or {}, "status.tmp_free_warn_pct", 20)
    try:
        warn = float(20 if v in (None, "") else v)
    except (TypeError, ValueError):
        warn = 20.0
    tmp = os.environ.get("TMPDIR") or "/tmp"
    if warn <= 0:
        return None
    try:
        du = shutil.disk_usage(tmp)
    except OSError:
        return None
    pct = du.free * 100.0 / du.total if du.total else 100.0
    if pct >= warn:
        return None
    roots = []
    for par in test_tmp_parents():
        try:
            roots.append((str(par), sum(1 for e in os.scandir(par) if e.is_dir(follow_symlinks=False))))
        except OSError:
            continue
    return {"path": tmp, "free_pct": pct, "free_gb": du.free / 2 ** 30, "roots": [r for r in roots if r[1]]}


def backlog(repo):
    """지난 정리가 남긴 '지워도 되는 워크트리' 수(모르면 0)."""
    try:
        return int(json.loads((routing.state_dir(repo) / "sweep.json").read_text(encoding="utf-8")).get("left") or 0)
    except (OSError, ValueError, TypeError):
        return 0


def sweep_due(repo, cfg, minutes=60, backlog=False):
    """backlog=True면 지난 정리가 상한 때문에 남긴 것(left)이 있을 때도 True — 간격을 기다리지 않고 이어서 지운다."""
    if not kitlib.cfg_get(cfg, "cleanup.auto_sweep", True):
        return False
    try:
        d = json.loads((routing.state_dir(repo) / "sweep.json").read_text(encoding="utf-8"))
        return time.time() - float(d.get("ts", 0)) >= minutes * 60 or (backlog and int(d.get("left") or 0) > 0)
    except (OSError, ValueError, TypeError):
        return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="워크트리 정리")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--orphans", action="store_true", help="어느 작업 것인지 모르는 워크트리도(HEAD가 메인에 다 들어 있을 때만)")
    ap.add_argument("--idle-min", dest="idle_min", type=int, default=60)
    ap.add_argument("--limit", type=int, default=0, help="--apply: 한 번에 지울 최대 수(0 = 전부)")
    ap.add_argument("--budget", type=int, default=90, help="--apply: 지우는 데 쓸 최대 초(기본 90, 0 = 제한 없음). 남은 것은 다시 돌리면 잇는다")
    ap.add_argument("--brief", action="store_true", help="'남겨 둠' 목록은 수만 보인다(줄 수를 줄인다)")
    ap.add_argument("--test-tmp", dest="test_tmp", action="store_true",
                    help="쉬는 시험 임시 폴더(run_logged.sh의 pytest 임시 폴더)만 본다. --apply면 지운다")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--merged", nargs=2, metavar=("HEAD", "REF"),
                    help="HEAD가 REF에 들어 있는지만 본다: 'ancestor'(그대로 병합) 또는 'content'(내용만 옮김)를 찍고 0, 아니면 1 (cleanup_worker.sh가 쓴다)")
    ap.add_argument("--keep", metavar="WORKTREE", help="그 워크트리의 무시 대상 가운데 cleanup.keep_ignored에 드는 파일을 cleanup.kept_dir로 옮긴다"
                    "(cleanup_worker.sh가 지우기 전에 부른다). --dry-run이면 옮길 것만. 못 옮기면 1")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    if a.keep:
        cfg = kitlib.load_config(repo, a.config)
        wt = str(Path(a.keep).resolve())
        n, where, err = keep_files(repo, cfg, {"path": wt, "name": os.path.basename(wt), "branch": "", "kit_id": None}, dry=a.dry_run)
        if err:
            print(f"보류: {err}", file=sys.stderr)
            return 1
        if n:
            print(f"{'옮길 것' if a.dry_run else '옮김'}: 무시 대상 {n}개 → {where}")
        return 0
    if a.merged:
        ok, how = merged_into(repo, a.merged[0], a.merged[1])
        print(how)
        return 0 if ok else 1
    cfg = kitlib.load_config(repo, a.config)
    if a.test_tmp:
        got = sweep_test_tmp(cfg, apply=a.apply, budget_s=a.budget)
        for p, why in got:
            print(f"{'지움' if a.apply else '지울 것'}: {p} ({why})")
        print(f"시험 임시 폴더 {len(got)}개" + (" 지움" if a.apply else " — 지우려면 --apply") + f" (자리: {', '.join(str(x) for x in test_tmp_parents())})")
        return 0
    r, err = sweep(repo, cfg, a.apply, a.orphans, a.idle_min, limit=a.limit, budget_s=a.budget)
    if err:
        print(err, file=sys.stderr)
        return 1
    res, done = r
    if a.json:
        print(json.dumps({"worktrees": [{"verdict": v, "why": w, **i} for v, w, i in res],
                          "removed": [{"path": i["path"], "ok": ok, "error": e} for i, ok, e in done]}, ensure_ascii=False, indent=1))
        return 0
    for label in (SAFE, CHECK, KEEP):
        g = [(w, i) for v, w, i in res if v == label]
        if not g:
            continue
        print(f"# {label} {len(g)}")
        if a.brief and label == KEEP:
            continue
        for why, i in g:
            print(f"- {i['name']}" + (f" [{i['kit_id']}{'·' + i['mode'] if i.get('mode') else ''}]" if i.get("kit_id") else "") + f": {why}"
                  + (f" · 무시 대상 {len(i['kept'])}개는 지우지 않고 옮긴다({kept_dir(repo, cfg)}/{i['name']})" if label == SAFE and i.get("kept") else ""))
    if not res:
        print("이 저장소의 워커 워크트리 없음")
    if a.apply:
        ok = [i for i, k, _ in done if k]
        bad = [(i, e) for i, k, e in done if not k]
        left = sum(1 for v, _, _ in res if v == SAFE) - len(ok) - len(bad)
        print(f"\n정리함 {len(ok)}" + (f" · 실패 {len(bad)}" if bad else "")
              + (f" · 남은 {left}개(한 번에 지우는 상한·시간 예산 {a.budget}초) → 다시 돌리면 잇는다" if left > 0 else ""))
        for i, e in bad:
            print(f"  실패 {i['name']}: {e}")
    elif any(v == SAFE for v, _, _ in res):
        print("\n지우려면 --apply ('정리'만 지운다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
