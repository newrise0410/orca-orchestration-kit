#!/usr/bin/env python3
"""orca-orchestration-kit 설치·운영 도우미 (Claude Code 스킬 보조 스크립트).

명령
  init       대상 저장소에 키트 파일을 깐다(kit.yaml·tasks.yaml W0 초안 생성 포함)
  bootstrap  Orca 단계(한 번에 하나): master-run → manager → (기동 보고 대기) → abandon → hooks → dashboard. 새 마스터 세션은 attach
  status     현황·정지 점검 (본체: <키트>/tools/status.py). --stall: 정지 점검만
  upgrade    키트 새 버전을 기존 프로젝트에 반영 (기본은 diff만 보여 준다. --apply로 적용)
  hosts      호스트 대장과 배치 (본체: <키트>/tools/hosts.py). list · place · dupes · card · probe. 읽기 전용

공통: --target <대상 저장소> (기본 현재 디렉터리), --dry-run (아무것도 쓰거나 실행하지 않고 계획만 출력)
예:
  kit.py init --target ~/src/todo-app --name "할 일 관리 웹앱" --slug todo \\
      --modules "api:API 서버:API,web:웹 UI:WEB" --review-preset none --run --remote "" --dry-run
  kit.py bootstrap --target ~/src/todo-app --step master-run
  kit.py upgrade --target ~/src/todo-app            # diff 보기
  kit.py upgrade --target ~/src/todo-app --apply    # 사용자 확인 뒤 적용
"""
import argparse
import datetime as dt
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("오류: PyYAML이 필요하다 (Linux: sudo apt install python3-yaml · macOS: python3 -m pip install --user pyyaml)")

KIT_ROOT = Path(__file__).resolve().parents[3]          # <키트>/skills/orca-orchestration-kit/scripts/kit.py
MANIFEST = KIT_ROOT / "kit-manifest.yaml"
STATE_DIR = ".orca-kit"
INSTALLED = f"{STATE_DIR}/installed.json"
PH = re.compile(r"\{\{([A-Z_]+)\}\}")
GI_BEGIN, GI_END = "# >>> orca-orchestration-kit >>>", "# <<< orca-orchestration-kit <<<"
DEFAULT_FOLDERS = ["01_requirements", "02_interface", "03_design", "04_test"]
FOLDER_DESC = {"01_requirements": "요구사항 추적표(RTM), TBD/TBC 관리대장, 요구 요약",
               "02_interface": "인터페이스 계약(API 스키마·메시지·ICD)", "03_design": "구조·상세 설계",
               "04_test": "시험 계획·절차·결과"}
FIXED_FOLDERS = [("05_reports", "기술 검토 보고서 (단계와 무관한 의사결정 자료)"),
                 ("06_evidence", "작업별 시험 증적 (`<작업ID>/report.md`, 워커가 작성)"),
                 ("07_process", "개발 과정 기록: 프로세스·지표, 의사결정, 운영 이슈·교훈, 대시보드 스냅샷(`snapshots/`)")]
VSTAGES_DEFAULT = [("①", "① 로컬", "개발 머신·컨테이너", "기능 구현, 단위·시나리오 시험"),
                   ("②", "② 통합 환경", "스테이징·모사 환경", "통합 동작, 자원 제한 상태"),
                   ("③", "③ 대상 환경", "실제 대상 하드웨어·플랫폼", "성능·자원 점유"),
                   ("④", "④ 운영", "실사용 환경", "최종 확인")]


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def git(target, *args, check=False):
    p = subprocess.run(["git", "-C", str(target), *args], capture_output=True, text=True)
    if check and p.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} 실패: {p.stderr.strip()}")
    return p.stdout.strip() if p.returncode == 0 else None


def kit_version():
    return str(yaml.safe_load(MANIFEST.read_text(encoding="utf-8")).get("version", "0.0.0"))


# ─────────────────────────── 답변 → 자리표시자 값 ───────────────────────────

def parse_modules(spec):
    """'api:API 서버:API,web:웹 UI' → [{key,name,short}]"""
    out = []
    for part in [p.strip() for p in (spec or "").split(",") if p.strip()]:
        f = [x.strip() for x in part.split(":")]
        key = re.sub(r"[^a-z0-9-]", "", f[0].lower())
        if not key or key in ("common", "system"):
            raise SystemExit(f"모듈 키 '{f[0]}'은 쓸 수 없다(영소문자·숫자, common·system 예약)")
        out.append({"key": key, "name": f[1] if len(f) > 1 and f[1] else key,
                    "short": f[2] if len(f) > 2 and f[2] else key.upper()})
    if not out:
        raise SystemExit("--modules가 비었다. 예: --modules 'api:API 서버:API,web:웹 UI:WEB'")
    return out


def review_preset(name):
    if not name or name == "none":
        return []
    presets = yaml.safe_load((KIT_ROOT / "templates/docs/review-stages/stages.yaml").read_text(encoding="utf-8"))["presets"]
    if name not in presets:
        raise SystemExit(f"알 수 없는 검토 단계 프리셋: {name} (있는 것: {', '.join(presets)}, none)")
    return presets[name]


def yaml_inline(d):
    return yaml.safe_dump(d, allow_unicode=True, default_flow_style=True, width=1000).strip()


AGENT_BINS = {"claude": "claude", "codex": "codex", "antigravity": "agy", "grok": "grok"}


def test_slots(ans):
    """(slots.test 값, kit.yaml 주석) — 답변 test_slots가 없으면 설치 기계의 코어·메모리로 제안한다."""
    sys.path.insert(0, str(KIT_ROOT / "tools"))
    import kitlib
    if ans.get("test_slots"):
        return max(1, int(ans["test_slots"])), "설치 때 정한 값"
    c, m = kitlib.machine_spec()
    n = kitlib.suggest_slots(c, m)
    return n, (f"설치 기계(코어 {c or '?'}·메모리 {round(m) if m else '?'} GiB) 기준 제안(코어 4개·메모리 8 GiB당 1). "
               "시험 하나가 쓰는 메모리를 재 보고 조정한다. 줄이 길면 status.py가 '슬롯 줄'로 알린다")


def write_atomic(p, text, mode=None):
    """임시 파일에 쓰고 rename으로 바꾼다. 제자리에 덮어쓰면 그 파일을 실행 중인 bash가 바뀐 내용을 이어 읽는다(시험은 통과했는데 rc 2)."""
    p = Path(p)
    tmp = p.with_name(p.name + ".kit-tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        if mode:
            os.chmod(tmp, int(str(mode), 8))
        elif p.exists():
            os.chmod(tmp, p.stat().st_mode & 0o7777)
    except OSError:
        pass
    os.replace(tmp, p)


def _locks_dir(target):
    out = git(target, "rev-parse", "--git-common-dir")
    if not out:
        return None
    g = Path(out)
    return (g if g.is_absolute() else Path(target) / g).resolve() / "orca-kit" / "locks"


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def upgrade_lock(target, wait):
    """도는 키트 도구(advance·gate·launch: tools/kitlib.py run_guard의 공유 잠금)가 끝나기를 wait초까지 기다려 단독 잠금을 쥔다 → 잠금 | None.
    먼저 '기다리는 중' 표식을 써서 새로 시작하는 도구가 물러나게 한다. 시간 안에 못 쥐면 도는 것을 알리고 끝낸다(아무것도 바꾸지 않는다)."""
    d = _locks_dir(target)
    try:
        import fcntl
    except ImportError:
        return None
    if d is None:
        return None
    d.mkdir(parents=True, exist_ok=True)
    pend = d / "upgrade.pending"
    try:
        other = json.loads(pend.read_text(encoding="utf-8"))
        if _alive(other.get("pid")) and int(other.get("pid")) != os.getpid() and time.time() - float(other.get("ts") or 0) < 1800:
            raise SystemExit(f"다른 upgrade --apply가 돌고 있다(pid {other.get('pid')}). 끝난 뒤 다시 한다")
    except (OSError, ValueError):
        pass
    pend.write_text(json.dumps({"pid": os.getpid(), "ts": time.time()}), encoding="utf-8")
    fh = open(d / "run.lock", "a+")
    end, told = time.time() + max(0, wait), False

    def holders():
        out = []
        for f in sorted(d.glob("run.[0-9]*")):
            try:
                name, ts = (f.read_text(encoding="utf-8").strip().split("\t") + ["0"])[:2]
                pid = int(f.name.split(".", 1)[1])
            except (OSError, ValueError):
                continue
            if _alive(pid):
                out.append(f"{name}(pid {pid}, {int((time.time() - float(ts or 0)) // 60)}분째)")
        return out
    while True:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fh, pend
        except OSError:
            pass
        if time.time() >= end:
            fh.close()
            try:
                pend.unlink()
            except OSError:
                pass
            raise SystemExit(f"키트 도구가 돌고 있어 적용하지 않았다: {', '.join(holders()) or '?'} — 끝난 뒤 다시 하거나 더 기다린다(--wait <초>, 지금 {wait}). "
                             "아무것도 바꾸지 않았다")
        if not told:
            print(f"  도는 키트 도구를 기다린다({', '.join(holders()) or '?'}) — 최대 {wait}초. 그동안 새로 시작하는 advance·gate·launch는 물러난다", flush=True)
            told = True
        time.sleep(1)


def upgrade_unlock(lk):
    if not lk:
        return
    fh, pend = lk
    try:
        pend.unlink()
    except OSError:
        pass
    try:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except (ImportError, OSError):
        pass
    fh.close()


def harness_apply(target):
    """에이전트 세션의 깔린 문맥 줄이기(tools/harness.py --apply): kit.yaml harness.mode(기본 lean)대로 메인 체크아웃의
    .claude/settings.local.json에 반영한다(커밋되지 않는다). 마스터가 남길 것을 정하기 전에는 끄지 않고 후보만 보인다. 실패해도 설치는 계속한다."""
    tool = Path(target) / "orchestration" / "tools" / "harness.py"
    if not tool.is_file() or os.environ.get("KIT_NO_HARNESS"):
        return
    try:
        p = subprocess.run([sys.executable, str(tool), "--apply", "--repo", str(target)], capture_output=True, text=True, timeout=60)
        for ln in (p.stdout or p.stderr).rstrip().splitlines()[:None if p.stdout else 4]:
            print(f"  {ln}")
    except (OSError, subprocess.SubprocessError) as e:
        print(f"  하네스 설정을 적용하지 못했다({type(e).__name__}) → python3 orchestration/tools/harness.py --apply")


def remember_source(target):
    """이 키트를 어디서 받았는지 이 장비의 상태에 적어 둔다(스킬 링크로 못 찾을 때 자동 업데이트가 쓴다. 커밋되지 않는다)."""
    try:
        sys.path.insert(0, str(KIT_ROOT / "tools"))
        import kit_update
        if (KIT_ROOT / ".git").exists() and kit_update.state_path(target):
            st = kit_update.load(target)
            st["source"] = git(KIT_ROOT, "remote", "get-url", "origin") or str(KIT_ROOT)
            kit_update.save(target, st)
    except Exception:  # noqa: BLE001 — 설치는 계속한다
        pass


def machine_check():
    """설치·적용 때 한 번 보는 장비 자원 → 안내 줄들. 병렬 에이전트 세션이 나눠 쓰는 사용자 단위 한도만 본다(올리는 것은 사용자가 한다)."""
    sys.path.insert(0, str(KIT_ROOT / "tools"))
    import kitlib
    out = []
    iu = kitlib.inotify_usage()
    if iu:
        used, mx = iu
        ln = kitlib.inotify_note(used, mx, 50)
        if not ln and mx < 512:
            ln = (f"inotify 인스턴스 한도 {mx}(지금 {used}): 병렬 에이전트 세션이 스무 개 안팎이면 128이 찬다(세션·사이드카가 나눠 쓴다) → "
                  "여러 워커를 돌릴 장비면 미리 올린다: sudo sysctl fs.inotify.max_user_instances=512 (재부팅 뒤에도: /etc/sysctl.d/에 같은 줄)")
        if ln:
            out.append(ln)
    try:   # 계정 확인 창 설정(KF-27): 계정을 바꾸면 열린 Claude 세션이 멈춘다 — 켤지는 사용자가 정한다
        import account_check
        ln = account_check.note()
        if ln:
            out.append(ln)
    except Exception:  # noqa: BLE001 — 설치는 이것 때문에 멈추지 않는다
        pass
    return out


def build_vars(ans, today):
    mods = ans["modules"]
    stages = review_preset(ans.get("review_preset"))
    folders = [s["folder"] for s in stages] if stages else DEFAULT_FOLDERS
    req_folder = folders[0]
    run_on = bool(ans.get("run"))
    rs = ans.get("restricted") or "*.pdf,.orca/"
    restricted = [x.strip() for x in (rs.split(",") if isinstance(rs, str) else rs) if str(x).strip()]
    rem = ans.get("git_remote", "origin")
    rem = "" if rem in (None, False) else str(rem).strip()
    prot = ans.get("protected") or ""
    prot = [x.strip() for x in (prot.split(",") if isinstance(prot, str) else prot) if str(x).strip()]
    gate_push = str(ans.get("gate_push") or "ask").strip().lower()
    gate_push = gate_push if gate_push in ("auto", "ask") else "ask"
    update_mode = ans.get("update_mode")
    update_mode = "off" if update_mode is False else str(update_mode or "auto").strip().lower()
    update_mode = update_mode if update_mode in ("auto", "notify", "off") else "notify"
    agents = ans.get("agents") or ""
    agents = [x.strip() for x in (agents.split(",") if isinstance(agents, str) else agents) if str(x).strip()]
    if not agents:   # 설치된 구독 CLI로 정한다 (Orca 에이전트 ID → 실행 파일)
        agents = [ag for ag, b in AGENT_BINS.items() if shutil.which(b)] or ["claude"]
    build_cmd = ans.get("build_cmd") or ("scripts/run/run.sh 'scripts/dev/build.sh'" if run_on else "scripts/dev/build.sh")
    test_cmd = ans.get("test_cmd") or ("scripts/run/run.sh 'scripts/dev/test.sh'" if run_on else "scripts/dev/test.sh")
    v = {
        "KIT_VERSION": kit_version(), "PROJECT_NAME": ans["name"], "PROJECT_SLUG": ans["slug"],
        "MAIN_BRANCH": ans["main_branch"], "COMMIT_EMAIL": ans.get("commit_email") or f"dev@{ans['slug']}.invalid",
        "TEAM_NAME": ans.get("team_name") or f"{ans['name']} team",
        "BUILD_CMD": build_cmd, "TEST_CMD": test_cmd,
        **dict(zip(("TEST_SLOTS", "TEST_SLOTS_NOTE"), test_slots(ans))),
        "TODAY": today.isoformat(), "TODAY_COMPACT": today.strftime("%Y%m%d"),
        "REQ_FOLDER": req_folder,
        "MODULES_YAML": "\n".join(f"  - {yaml_inline(m)}" for m in mods),
        "MODULE_BRANCHES": ", ".join(f"`int/{m['key']}`({m['name']})" for m in mods),
        "VSTAGES_YAML": "\n".join(f"  - {yaml_inline({'mark': m, 'name': n})}" for m, n, _, _ in VSTAGES_DEFAULT),
        "VSTAGES_TABLE": "\n".join(f"| {n} | {e} | {p} |" for _, n, e, p in VSTAGES_DEFAULT),
        "REVIEW_ENABLED": "true" if stages else "false",
        "REVIEW_STAGES_YAML": "\n".join(
            "    - " + yaml_inline({"code": s["code"], "name": s["name"], "folder": s["folder"], "artifacts": s["artifacts"]})
            for s in stages) or "    []",
        "MASTER_RUN": "", "WORK_RUN": "", "MANAGER_RUN": "", "MANAGER_DISPATCH": "",
        "RUN_ENABLED": "true" if run_on else "false", "REMOTE": ans.get("remote") or "",
        "RUN_PROFILE": ans.get("profile") or "", "RUN_IMAGE": ans.get("image") or f"{ans['slug']}-dev:latest",
        "CLEANUP_HOOK": "scripts/run/cleanup_hook.sh" if run_on else "",
        "RESTRICTED_PATTERNS": ", ".join(f"`{x}`" for x in restricted),
        "RESTRICTED_YAML": yaml_inline(restricted),
        "GIT_REMOTE": rem, "REF": f"{rem}/" if rem else "",
        "PROTECTED_BRANCHES": ", ".join(prot),
        "PUSH_INT_COMMON": f" && git push {rem} int/common" if rem else "",
        "PUSH_RULE": (f"커밋한 뒤 자기 브랜치를 `git push {rem} HEAD:<브랜치>`로 올린다(Orca가 만든 로컬 브랜치 이름과 달라도 원격 이름은 규칙대로)."
                      if rem else "**원격에 push하지 않는다**(이 저장소는 로컬 전용 운영이다). 커밋한 뒤 `git push . HEAD:<브랜치>`로 로컬 브랜치만 갱신한다. 워크트리끼리 같은 저장소를 공유한다."),
        "GATE_PUSH": gate_push, "UPDATE_MODE": yaml_inline([update_mode])[1:-1],
        "PUSH_POLICY": ((f"브랜치는 `{rem}`에 올린다."
                         + ((f" 보호 브랜치({', '.join(prot)})로의 push는 **미리 승인돼 있다**(`project.gate_push: auto`): 머지 관문을 통과하고(전체 시험 실패 0) "
                             f"배포 제한 파일이 0건이면 `KIT_PUSH_OK=1 git push …`로 올리고 마스터에 보고만 한다. 관문을 거치지 않은 push는 하지 않는다."
                             if gate_push == "auto" else
                             f" 보호 브랜치({', '.join(prot)})로의 push는 마스터(사용자) 승인 뒤에만 한다(pre-push 훅이 `KIT_PUSH_OK=1` 없이 막는다). "
                             f"**승인을 기다리는 동안 다음 웨이브를 세워 두지 않는다:** 관문은 로컬 병합과 시험 통과로 닫고(게이트 작업 merged), "
                             f"통합 브랜치(`int/*`)는 보호 대상이 아니므로 로컬 `{ans['main_branch']}`에서 만들어 올린 뒤 투입한다. push 승인은 "
                             f"`decisions_pending.md`에 남기고 답이 오면 올린다(현장: 승인 대기로 4시간 넘게 진행 중 워커가 0이었다).") if prot else ""))
                        if rem else "로컬 전용 운영이다(`project.git_remote: \"\"`). 원격 push는 하지 않는다. 배포·공개는 사용자 결정으로 따로 한다(pre-push 훅이 막는다)."),
        "RESTRICTED_EXCLUDES": " ".join(shlex.quote(x if "/" in x or x.startswith("*") else f"/{x}") for x in restricted),
        "PROJECT_SUMMARY": ans.get("summary") or f"{ans['name']}을(를) 개발하는 저장소다. 모듈: "
        + ", ".join(f"{m['short']}({m['name']})" for m in mods) + ".",
        "DASHBOARD_URL": "http://127.0.0.1:8765/",
        "ROUTING_AGENTS": yaml_inline(agents),
    }
    # 문서 폴더 표
    rows = []
    for k, f in enumerate(folders):
        if stages:
            s = stages[k]
            rows.append(f"| `{f}/` | {s['name']}({s['code']}) 산출물 — {s.get('purpose', '')} |")
        else:
            rows.append(f"| `{f}/` | {FOLDER_DESC.get(f, '')} |")
    rows += [f"| `{f}/` | {d} |" for f, d in FIXED_FOLDERS]
    v["DOC_FOLDERS_TABLE"] = "\n".join(rows)
    v["_DOC_DIRS"] = [f"docs/{f}" for f in folders[1:]]
    if stages:
        lines = ["## 2. 단계 검토 (선택 모듈 사용 중)", "",
                 "| 단계 | 목적 | 진입 조건 | 주요 산출물 | 폴더 |", "|---|---|---|---|---|"]
        for s in stages:
            arts = ", ".join(a["name"] for a in s["artifacts"])
            lines.append(f"| **{s['code']}** {s['name']} | {s.get('purpose', '')} | {s.get('entry', '')} | {arts} | `{s['folder']}/` |")
        lines += ["", "단계 약어가 요구사항 식별자 안의 기호와 같을 수 있다. 문서에서는 단계를 \"SRR 회의\", \"설계 단계\"처럼 쓰고, "
                  "요구사항은 항상 전체 식별자로만 쓴다. 단계 이름은 `orchestration/kit.yaml`의 `review_stages`에서 바꾼다."]
        v["REVIEW_SECTION"] = "\n".join(lines)
    else:
        v["REVIEW_SECTION"] = ("## 2. 진행 단계\n\n단계 검토회의를 쓰지 않는다. 진행 관리는 웨이브(W0~W3)와 작업 DAG로 한다. "
                               "단계 검토가 필요해지면 `kit.py upgrade --review-preset <이름>` 대신, kit.yaml의 `review_stages`를 켜고 "
                               "폴더를 `git mv`로 맞춘다(`docs/05_reports/`는 그대로).")
    # RTM 섹션
    sec = []
    marks = [m for m, _, _, _ in VSTAGES_DEFAULT]
    for k, m in enumerate(mods, 1):
        sec += [f"## {k}. {m['name']} ({m['short']})", "",
                "| 식별자 | 요약 | 검증 | 예비 설계 할당 | 관련 TBD | " + " | ".join(marks) + " |",
                "|---|---|---|---|---|" + "---|" * len(marks),
                f"| R-{m['short'].upper()}-001 | (요구 요약) | 시험 | {m['key']}/ | | " + " | ".join("-" for _ in marks) + " |", ""]
    v["RTM_SECTIONS"] = "\n".join(sec)
    # 실행 환경 규칙
    if run_on:
        env = ["- **빌드·시험·실행은 반드시 컨테이너에서 한다:** `scripts/run/run.sh '<명령>'` (워크트리별 격리 컨테이너, 전용 네트워크). host network 금지.",
               "  - 자원·GPU·이미지는 컨테이너 생성 때만 적용된다. 바꾸려면 `scripts/run/run.sh --stop` 후 다시 띄운다.",
               "  - 무거운 작업(다중 인스턴스, 학습, 대규모 시나리오)에는 `RUN_HEAVY=1`을 붙인다. 슬롯이 빌 때까지 기다린다.",
               "  - 끝나면 `scripts/run/run.sh --stop`으로 정리한다. 사용법: `scripts/run/README.md`."]
        if ans.get("remote"):
            env.insert(1, f"  - 컨테이너 작업은 원격 머신에서 돌린다(`RUN_REMOTE`, 기본값은 `scripts/run/run.conf`). 로컬은 워커 세션 호스트다.")
        if ans.get("profile") == "ros2":
            env.append("  - ROS 2: 격리 변수(`ROS_DOMAIN_ID`·`GZ_PARTITION`)는 프로필이 준다. 시험은 기본 순차(`scripts/run/profiles/ros2/test.sh`). 토픽 확인은 `ros2 topic list --no-daemon --spin-time 10`.")
        v["ENV_RULES"] = "\n".join(env)
        v["CONTAINER_NOTE"] = " 컨테이너에서 실행한다(`scripts/run/run.sh`, 워크트리별 격리). host network 금지."
    else:
        v["ENV_RULES"] = ("- 실행 격리 모듈을 쓰지 않는다. 빌드·시험은 정해진 스크립트로만 하고, 동시 실행이 포트·파일·DB를 공유하지 않게 시험마다 고유 자원을 쓴다.\n"
                          "  - 전체 시험은 워크트리 사이에서 동시 수를 제한한다: `orchestration/tools/slot.sh test -- <시험 명령>`(동시 전체 시험으로 메모리가 부족해 앱이 죽은 사례). 부분 시험은 그냥 돌린다.")
        v["CONTAINER_NOTE"] = ""
    return v


def render(text, v, keep=()):
    missing = set()

    def rep(m):
        k = m.group(1)
        if k in keep:
            return m.group(0)
        if k in v:
            return str(v[k])
        missing.add(k)
        return m.group(0)
    return PH.sub(rep, text), missing


def modules_on(ans):
    on = {"core"}
    if ans.get("run"):
        on.add("run")
        if ans.get("profile") == "ros2":
            on.add("ros2")
    if ans.get("review_preset") and ans["review_preset"] != "none":
        on.add("review")
    return on


def plan_files(ans, v):
    """[(dst, content, entry)] — 설치할 파일 내용(렌더링 결과)."""
    man = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    on = modules_on(ans)
    out, warn = [], set()
    for e in man["files"]:
        if e.get("module", "core") not in on:
            continue
        src = KIT_ROOT / e["src"]
        text = src.read_text(encoding="utf-8")
        if e.get("render"):
            text, miss = render(text, v, keep=set(e.get("keep") or []))
            warn |= {f"{e['src']}: {m}" for m in miss}
        dst, _ = render(e["dst"], v)
        dst = dst.replace("YYYYMMDD", v["TODAY_COMPACT"])
        out.append((dst, text, e))
    out.append(("orchestration/tasks.yaml", w0_tasks(ans, v), {"kind": "seed", "module": "core"}))
    return out, man, sorted(warn)


# ─────────────────────────── tasks.yaml W0 초안 ───────────────────────────

def w0_tasks(ans, v):
    tpl = (KIT_ROOT / "templates/orchestration/tasks.yaml").read_text(encoding="utf-8")
    header = tpl[:tpl.index("tasks:")]
    header = header.replace('evidence: "docs/06_evidence/{id}/report.md"', 'evidence: "docs/06_evidence/{id}/report.md"')
    if ans.get("run"):
        header = header.replace("remote: false", "remote: " + ("true" if ans.get("remote") else "false"))
    main = ans["main_branch"]
    mods = ans["modules"]
    iface = "docs/02_interface/" if not ans.get("review_preset") or ans["review_preset"] == "none" \
        else f"docs/{review_preset(ans['review_preset'])[1]['folder']}/"
    stages = review_preset(ans.get("review_preset"))
    folders = [s["folder"] for s in stages] if stages else DEFAULT_FOLDERS
    plan_docs = [f"docs/{f}/" for f in folders[:3]]            # 요구 · 인터페이스(기능 정의) · 설계
    T = []

    def task(**kw):
        T.append(kw)
    # 계약 앞의 기획 두 단계. 요구·설계가 이미 있는 프로젝트는 F-00a를 지우거나 merged로 두되 F-00b는 거친다
    task(id="F-00a", title="기획 (요구 정리·기능 정의·구조 설계 초안)", layer="L0", module="common", reqs=[],
         branch="int/common", base=main, deps=[], write_scope=list(plan_docs),
         acceptance="사용자 요구(인터뷰·요구 문서)를 요구사항 추적표(요구 ID·검증 단계)와 TBD 관리대장에 반영하고, 기능 정의와 구조 설계 "
                    "초안(모듈 책임·경계, 기술 스택 후보, 모듈 구성안 비교)을 문서화한다. 요구사항마다 W1 작업 초안(ID·모듈·완료 판정)을 제안한다. "
                    "작업 초안마다 고칠 경로, 다른 작업에서 받아 쓰는 것과 다른 작업에 내주는 것(이름·형식 그대로), 완료를 확인할 명령을 적는다.",
         hold="사용자 요구 확인 대기 (마스터가 요구를 specs/F-00a.extra.md로 넘긴 뒤 푼다)", status="todo", phase="plan", build="none")
    task(id="F-00b", title="유사 오픈소스 조사·반영", layer="L0", module="common", reqs=[],
         branch="int/common", base=main, deps=["F-00a"], write_scope=list(plan_docs),
         acceptance="기획(F-00a)과 겹치는 공개 프로젝트를 범주가 한쪽에 몰리지 않게 조사한다. 프로젝트마다 저장소 주소, 라이선스, 최근 활동, "
                    "기술 스택, 겹치는 요구, 배울 점, 프로젝트 제약과 맞지 않는 점을 적고 확인하지 못한 것은 미확인으로 둔다. 요구별로 직접 구현·"
                    "가져다 쓰기·설계만 참고를 판단하고, 기존 프로젝트를 토대로 삼는 안을 직접 구현과 비교한다(가져다 쓸 때의 라이선스 의무 포함). "
                    "문서 보강은 반영하고, 사용자 결정이 필요한 변경(범위·모듈 구성·토대 프로젝트 채택·기술 스택의 큰 방향)은 보고서의 '사용자 결정 제안' 절에 "
                    "제안마다 선택지·권고·근거·미루면 막히는 작업으로 낸다. 사용자가 이미 정한 것(specs/F-00a.extra.md·의사결정기록)과 같은 결론은 "
                    "'확정'으로만 적고 제안에 넣지 않는다. 제안끼리 서로 걸리면 '상호 의존'에 조합별 해석을 적는다. 토대·포크 후보마다 배포 제한 "
                    "패턴(AGENTS.md)에 걸리는 파일 수와 경로를 적는다.",
         status="todo", phase="plan", build="none")
    task(id="F-01", title="계약 정의 (모듈 간 인터페이스·스키마·공통 규약)", layer="L0", module="common", reqs=[],
         branch="int/common", base=main, deps=["F-00b"], write_scope=["contracts/", iface],
         acceptance="모듈 사이의 모든 인터페이스(요청·응답·이벤트·오류 형식)와 공통 규약(이름, 시각, 식별자, 로그 형식)을 "
                    "정의·문서화하고 계약 검사(스키마 검증·코드 생성)가 통과한다. 계약 검사가 돌 최소한의 프로젝트 파일(매니페스트 등)이 "
                    "없으면 이 작업이 만든다(전체 빌드·시험 골격은 F-03).", status="todo", build="none")
    task(id="F-02", title="공통 라이브러리 (로그·설정·헬스·오류 처리·처리시간 측정)", layer="L0", module="common", reqs=[],
         branch="int/common", base=main, deps=["F-01"], write_scope=["common/"],
         acceptance="구조화 로그, 설정 로더, 헬스 체크, 처리시간 측정, 종료 처리 공용 도우미를 제공하고 단위시험이 통과한다.",
         status="todo", build="none")
    task(id="F-03", title="모듈 골격·빌드/시험 스크립트", layer="L0", module="common", reqs=[],
         branch="int/common", base=main, deps=["F-01", "F-02"],
         write_scope=[f"{m['key']}/" for m in mods] + ["scripts/dev/"],
         acceptance="W1 작업이 쓸 골격(빈 진입점, 설정 파일, 기동 스크립트)을 미리 만들어 두 작업이 같은 파일을 새로 만들지 않게 한다. "
                    "골격은 F-02 공용 도우미를 쓴다. 전체 빌드·시험 스크립트가 통과한다. "
                    "전체 시험은 증적 폴더(docs/)를 수집하지 않게 설정한다(예: pytest norecursedirs·testpaths) — "
                    "검토 보고서와 함께 들어오는 반례 재현 코드가 전체 시험에 섞이지 않게.", status="todo")
    task(id="G-0", title=f"기반 머지 → int/<모듈> 생성", layer="L0", module="common", reqs=[],
         branch=main, base=main, deps=["F-01", "F-02", "F-03"], write_scope=[],
         acceptance=f"int/common → {main} 머지, {main}에서 " + "·".join(f"int/{m['key']}" for m in mods)
         + " 생성·푸시, 공통 스모크 통과", status="todo")
    for m in mods:
        task(id=f"I-{m['short'].upper()}", title=f"{m['name']} 모듈 통합", layer="L1", module=m["key"], reqs=[],
             branch=f"int/{m['key']}", base=main, deps=["G-0"],
             write_scope=[f"{m['key']}/bringup/", f"docs/06_evidence/I-{m['short'].upper()}/"],
             acceptance=f"req/R-{m['short'].upper()}-* 전부 머지, 모듈 종단 스모크 통과", status="todo")
    task(id="S-01", title="체계 통합 (종단 시나리오)", layer="L0", module="system", reqs=[], branch="sys/S-01", base=main,
         deps=[f"I-{m['short'].upper()}" for m in mods], write_scope=["system/", "docs/06_evidence/S-01/"],
         acceptance=f"int/* → {main} 머지, 모듈 전체 종단 시나리오 통과", status="todo")
    body = yaml.safe_dump({"tasks": T}, allow_unicode=True, sort_keys=False, width=110)
    m0 = mods[0]
    w1 = (f"\n  # ───────────────── W1 요구사항 (L2) — 요구사항마다 하나씩 추가하고, I-<모듈>의 deps에 넣는다 ─────────────────\n"
          f"  # - id: R-{m0['short'].upper()}-001\n"
          f"  #   title: (요구 요약)\n  #   layer: L2\n  #   module: {m0['key']}\n  #   reqs: [R-{m0['short'].upper()}-001]\n"
          f"  #   branch: req/R-{m0['short'].upper()}-001\n  #   base: int/{m0['key']}\n  #   deps: [G-0]\n"
          f"  #   write_scope: [{m0['key']}/<기능>/]\n  #   acceptance: \"(측정 가능한 완료 판정)\"\n  #   perf: false\n  #   status: todo\n")
    return header + ("# W0 초안 — init이 만들었다. 프로젝트에 맞게 경로·acceptance를 고치고 W1 작업을 채운다.\n"
                     "# 순서: 기획(F-00a) → 유사 오픈소스 조사·반영(F-00b) → 계약(F-01). 개발 착수 전에 F-00b의 사용자 결정 사항을 확정한다.\n"
                     "# build: none = 프로젝트의 빌드·시험 골격(F-03)이 생기기 전 단계. 명세가 전체 빌드·시험 로그를 요구하지 않는다(F-03부터는 지운다).\n"
                     "# F-01~F-03은 투입 전에 guarantees(만들 것의 닫힌 목록: 모듈·파일·개수)를 적는다. '모든 인터페이스' 한 줄이면 일부만 하고 끝날 수 있다.\n") + body + w1


# ─────────────────────────── init ───────────────────────────

def load_answers(a):
    ans = {}
    if a.answers:
        ans.update(yaml.safe_load(Path(a.answers).read_text(encoding="utf-8")) or {})
    for k in ("name", "slug", "review_preset", "remote", "profile", "build_cmd", "test_cmd", "test_slots", "image",
              "restricted", "summary", "commit_email", "team_name", "main_branch", "git_remote", "protected", "gate_push", "agents", "update_mode"):
        val = getattr(a, k, None)
        if val is not None:
            ans[k] = val
    if a.modules:
        ans["modules"] = a.modules
    if a.run is not None:
        ans["run"] = a.run
    for req in ("name", "slug", "modules"):
        if not ans.get(req):
            raise SystemExit(f"필수 답변 없음: {req} (--{req} 또는 --answers)")
    if isinstance(ans["modules"], str):
        ans["modules"] = parse_modules(ans["modules"])
    ans["slug"] = re.sub(r"[^a-z0-9-]", "-", ans["slug"].lower()).strip("-")
    return ans


def gitignore_plan(target, man):
    """.gitignore의 키트 블록을 매니페스트 목록과 맞춘다. 반환: (현재 본문, 새 본문, 상태).
    상태: None(같음) · "추가"(블록 없음) · "갱신"(블록 내용이 다름). 블록 밖의 줄은 건드리지 않는다."""
    gi = target / ".gitignore"
    block = "\n".join([GI_BEGIN, *man.get("gitignore", []), GI_END]) + "\n"
    cur = gi.read_text(encoding="utf-8") if gi.exists() else ""
    i = cur.find(GI_BEGIN)
    if i < 0:
        return cur, cur + ("\n" if cur and not cur.endswith("\n") else "") + block, "추가"
    j = cur.find(GI_END, i)
    if j < 0:
        return cur, cur, None                          # 끝 표시가 없다: 사람이 고친 블록이라 손대지 않는다
    k = j + len(GI_END)
    k += 1 if cur[k:k + 1] == "\n" else 0
    new = cur[:i] + block + cur[k:]
    return cur, new, (None if new == cur else "갱신")


def cmd_init(a):
    target = Path(a.target).resolve()
    if not (target / ".git").exists() and git(target, "rev-parse", "--git-dir") is None:
        raise SystemExit(f"{target}는 git 저장소가 아니다 (git init 먼저)")
    ans = load_answers(a)
    if not ans.get("main_branch"):
        ans["main_branch"] = git(target, "symbolic-ref", "--short", "HEAD") or "main"
    today = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    v = build_vars(ans, today)
    files, man, warn = plan_files(ans, v)
    exists = [d for d, _, _ in files if (target / d).exists()]
    if (target / INSTALLED).exists() and not a.force:
        raise SystemExit(f"이미 설치돼 있다({INSTALLED}). 새 버전 반영은 'kit.py upgrade'를 쓴다. 다시 깔려면 --force")
    print(f"키트 v{v['KIT_VERSION']} → {target}")
    print(f"  프로젝트 {ans['name']} ({ans['slug']}) · 메인 {ans['main_branch']} · 모듈 "
          + ", ".join(f"{m['key']}({m['short']})" for m in ans["modules"]))
    print(f"  모듈: {', '.join(sorted(modules_on(ans)))} · 검토 단계 {ans.get('review_preset') or 'none'} · "
          f"실행 격리 {'사용' if ans.get('run') else '안 씀'}{' · 원격 ' + ans['remote'] if ans.get('remote') else ''}"
          f"{' · 프로필 ' + ans['profile'] if ans.get('profile') else ''}")
    if exists and not a.force:
        print("  이미 있는 파일(덮어쓰지 않음, --force로 덮어씀):")
        for d in exists:
            print(f"    = {d}")
    record = {}
    for dst, text, e in files:
        p = target / dst
        skip = p.exists() and not a.force
        mark = "=" if skip else ("+" if not p.exists() else "~")
        print(f"  {mark} {dst}  [{e.get('kind')}/{e.get('module', 'core')}]")
        if not skip:
            record[dst] = sha(text)
            if not a.dry_run:
                p.parent.mkdir(parents=True, exist_ok=True)
                write_atomic(p, text, e.get("mode"))
        elif dst in record:
            pass
    for d in (man.get("dirs") or []) + v["_DOC_DIRS"]:
        print(f"  + {d}/.gitkeep")
        if not a.dry_run:
            (target / d).mkdir(parents=True, exist_ok=True)
            (target / d / ".gitkeep").touch()
    gi_cur, gi_new, gi_state = gitignore_plan(target, man)
    if gi_state:
        print(f"  ~ .gitignore (키트 블록 {gi_state})")
        if not a.dry_run:
            (target / ".gitignore").write_text(gi_new, encoding="utf-8")
    inst = {"kit_version": v["KIT_VERSION"], "installed": today.isoformat(), "kit_root_hint": "skills/orca-orchestration-kit",
            "kit_commit": kit_commit(),
            "answers": {k: ans[k] for k in ans}, "files": record}
    print(f"  + {INSTALLED}")
    if not a.dry_run:
        (target / STATE_DIR).mkdir(exist_ok=True)
        (target / INSTALLED).write_text(json.dumps(inst, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for w in warn:
        print(f"  경고: 채우지 못한 자리표시자 {w}")
    for ln in machine_check():
        print(f"  장비 점검: {ln}")
    if not a.dry_run:
        remember_source(target)
        harness_apply(target)
    print("\n다음 단계")
    print(f"  1) tasks.yaml W0 초안 검토: python3 {target}/orchestration/tools/validate_dag.py --repo {target}")
    print(f"  2) 커밋: git -C {target} add -A && git -C {target} commit -m '[L0] orchestration kit v{v['KIT_VERSION']} init'")
    print(f"  3) W0 브랜치: git -C {target} branch int/common {ans['main_branch']}" + (f" && git -C {target} push {v['GIT_REMOTE']} int/common" if v['GIT_REMOTE'] else ""))
    print(f"  4) Orca: kit.py bootstrap --target {target} --step master-run   (--dry-run으로 명령만 보기)")
    if a.dry_run:
        print("\n(dry-run: 아무 파일도 쓰지 않았다)")
    return 0


# ─────────────────────────── bootstrap ───────────────────────────

def set_kit_yaml(target, key, value, dry):
    """kit.yaml의 orca.<key> 한 줄만 바꾼다(주석 보존)."""
    p = target / "orchestration/kit.yaml"
    text = p.read_text(encoding="utf-8")
    new, n = re.subn(rf'^(\s*{re.escape(key)}:\s*)"[^"]*"', rf'\g<1>"{value}"', text, count=1, flags=re.M)
    if not n:
        raise SystemExit(f"kit.yaml에서 {key}를 찾지 못했다")
    print(f"  kit.yaml orca.{key} = {value}")
    if not dry:
        p.write_text(new, encoding="utf-8")


def orca_cmd():
    sys.path.insert(0, str(KIT_ROOT / "tools"))
    import kitlib
    return kitlib.orca_cli()


def run_orca(args, dry):
    cmd = [orca_cmd(), *args]
    print("  $ " + " ".join(shlex.quote(c) for c in cmd))
    if dry:
        return ""
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"실패({p.returncode}): {p.stderr.strip() or p.stdout.strip()}")
    return p.stdout


def orca_json(args):
    """읽기 전용 Orca 조회 → result(dict). 실패면 None. 명령 줄을 찍지 않는다."""
    try:
        p = subprocess.run([orca_cmd(), *args, "--json"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    try:
        r = json.loads(p.stdout or "{}").get("result")
    except ValueError:
        return None
    return r if isinstance(r, dict) else None


def run_coordinator(rid):
    """그 Run을 지금 쥔 터미널(run-show의 coordinator_handle). 모르면 ''."""
    r = orca_json(["orchestration", "run-show", "--id", rid, "--full"]) if rid else None
    return str(((r or {}).get("run") or {}).get("coordinator_handle") or "")


def live_terminals():
    """살아 있는 Orca 터미널 핸들 집합. 조회하지 못하면 None."""
    r = orca_json(["terminal", "list", "--limit", "1000"])
    if r is None:
        return None
    return {str(t.get("handle")) for t in r.get("terminals") or [] if t.get("handle")}


def dispatch_terminal(did):
    """그 dispatch의 터미널(worker-show). 모르면 ''."""
    r = orca_json(["orchestration", "worker-show", "--dispatch", did]) if did and not did.startswith("<") else None
    return str((r or {}).get("terminal") or "")


HANDOFF_DIR = "orchestration/state/handoff"


def handoff_memo(target, given=""):
    """인계 메모의 저장소 기준 경로(없으면 ''). --memo가 먼저고, 없으면 handoff/manager*.md 가운데 가장 최근에 고친 것
    (날짜를 붙인 이름 manager-20261214.md도 받는다 — 이름이 정확히 manager.md가 아니라고 거부해 왕복이 한 번 더 생긴 사례)."""
    if given:
        p = Path(given) if os.path.isabs(given) else target / given
        if not p.is_file():
            return ""
        try:
            return str(p.resolve().relative_to(target))
        except ValueError:
            return str(p.resolve())
    cands = sorted((target / HANDOFF_DIR).glob("manager*.md"), key=lambda x: x.stat().st_mtime)
    return str(cands[-1].relative_to(target)) if cands else ""


def handover_block(mr, wr, memo_path):
    """새 매니저 명세 맨 앞에 붙는 인수 절차. 처음 기동 절차(procedures/manager-start.md)를 대신한다."""
    memo = (f"`{memo_path}`를 읽는다(앞 매니저가 남긴 것: 진행 중인 판단, 마스터에게 약속한 것, 다음 순서)."
            if memo_path else "인계 메모는 없다(앞 세션이 쓰지 못하고 끝났다). `orchestration/state/issues.md` 끝 30줄과 최근 커밋으로 파악한다.")
    return f"""# 인수 기동 (매니저 교체) — 처음 기동 절차 대신 이것을 한다

당신은 앞 매니저 세션의 일을 이어받는 **새 매니저**다. 앞 세션은 교체 도구가 닫는다(못 닫으면 마스터가 닫는다). `procedures/manager-start.md`는 읽지 않는다(Run·`int/common`은 이미 있다).
1. **작업 Run은 새로 만들지 않는다.** `orca orchestration run-use --id {wr}`. 거부되면 만들지 말고 마스터에 `--type question`으로 알린다(Run이 바뀌면 진행 중 워커의 보고가 갈 곳을 잃는다).
2. {memo}
3. `python3 orchestration/tools/status.py` 한 번으로 진행 중 워커·투입 가능·미처리 메일·사용자 결정 대기를 본다. `tasks.yaml`·`kit.yaml`을 통째로 읽지 않는다.
4. 앞 세션이 받고 처리하지 못한 것: `python3 orchestration/tools/advance.py --tick` 한 번(남은 worker_done의 전이와 새 메일 요약까지 한다). 메일함을 통째로 읽지 않는다.
5. `orchestration/kit.yaml`에 미커밋 변경(교체로 바뀐 `orca.manager_dispatch`)이 있으면 `git add -- orchestration/kit.yaml`로 `[L0]` 커밋한다(마스터가 따로 지시하지 않는다). 예약 점검은 `python3 orchestration/tools/quota_watch.py status`로 확인만 한다.
6. **기동 보고:** `orca orchestration send --to run:{mr} --type question --subject '매니저 기동(교체)' --body '작업 Run {wr} 인수. 진행 중 <N> · 다음 할 일 <한 줄>'`. 마스터가 받고 당신의 dispatch를 해제한다.

---

"""


def close_old_manager(orca, mr, dry, hint="", keep=()):
    """앞 매니저의 터미널을 닫는다(두 세션이 같은 작업 Run 메일을 나눠 받지 않게) → 아직 살아 있는 앞 터미널 목록([]면 닫힘).
    대상: 새 매니저를 띄우기 **전에** 작업 Run을 쥐고 있던 터미널(hint, run-show의 coordinator_handle)과 kit.yaml 앞 dispatch의 터미널.
    dispatch의 terminal 칸은 투입 때 값이라 앞 매니저가 재기동했으면 낡았다 — 그것만 보고 닫다가 terminal_handle_stale로 실패해
    매니저 둘이 살아 있었다(현장). 이 명령을 돌린 터미널과 새 매니저의 터미널(keep)은 닫지 않는다."""
    old = orca.get("manager_dispatch")
    if dry:
        print(f"  (앞 매니저 터미널을 닫는다: 작업 Run을 쥔 터미널 {hint or '?'} · 앞 dispatch {old or '?'}의 터미널 → terminal close → terminal list로 확인)")
        return []
    cands = [hint] if hint else []
    if old:
        try:
            d = json.loads(run_orca(["orchestration", "worker-list", "--run", mr, "--limit", "100", "--json"], False) or "{}")
            for w in (d.get("result") or {}).get("workers") or []:
                if w.get("dispatchId") == old:
                    cands.append(w.get("terminal") or "")
        except (SystemExit, ValueError) as e:
            print(f"  앞 dispatch {old}의 터미널을 찾지 못했다({str(e)[:120]})")
    keep = {k for k in (*keep, os.environ.get("ORCA_TERMINAL_HANDLE", "")) if k}
    cands = [c for c in dict.fromkeys(cands) if c and c not in keep]
    if not cands:
        print("  앞 매니저 터미널을 찾지 못했다(작업 Run을 쥔 터미널도, 앞 dispatch의 터미널도 없다) → 남아 있으면 손으로 닫는다")
        return []
    live, closed = live_terminals(), set()
    for c in cands:
        if live is not None and c not in live:
            print(f"  앞 매니저 터미널 {c}: 이미 닫혔다")
            closed.add(c)
            continue
        try:
            run_orca(["terminal", "close", "--terminal", c, "--json"], False)
            print(f"  앞 매니저 터미널을 닫았다: {c}")
            closed.add(c)
        except SystemExit as e:
            print(f"  앞 매니저 터미널 {c} 닫기 실패({str(e)[:120]})")
    live = live_terminals()
    if live is None:      # 목록을 못 읽으면 닫기 명령의 결과를 믿는다. 닫기가 실패한 것만 남았다고 본다
        return [c for c in cands if c not in closed]
    return [c for c in cands if c in live]


def left_warning(left):
    """닫지 못한 앞 매니저 터미널 → 안내 줄(없으면 '')."""
    if left:
        return (f"  [판단] 앞 매니저 터미널이 아직 살아 있다: {', '.join(left)} → 닫는다: "
                + " · ".join(f"orca terminal close --terminal {c}" for c in left) + " (두 매니저가 작업 Run 메일을 나눠 받는다)")
    return ""

def swap_finish(target, mr, wr, did, wait_s, dry, also="", left=(), old_terms=()):
    """새 매니저의 기동 보고('매니저 기동…' 질문)를 마스터 메일함에서 기다렸다가 dispatch를 해제한다.
    전에는 마스터가 띄우고 턴을 끝낸 뒤 보고에 깨어나 abandon을 따로 불렀다(교체 한 번에 마스터 왕복 2회)."""
    sys.path.insert(0, str(KIT_ROOT / "tools"))
    import kitlib
    if dry:
        print(f"  (기동 보고를 {wait_s}초까지 기다린 뒤: orchestration worker-abandon --dispatch {did} · 보고 메일에 reply)")
        print("\n(dry-run: Orca 명령을 실행하지 않았고 kit.yaml도 바꾸지 않았다)")
        return 0
    t0, hit, new_term = time.time(), None, ""
    print(f"  새 매니저의 기동 보고를 기다린다(최대 {wait_s}초) …", flush=True)
    while True:
        new_term = new_term or dispatch_terminal(did)
        msgs = []
        for rid in dict.fromkeys(r for r in (mr, also) if r):   # 마스터 Run과, 새 매니저의 dispatch가 붙은 Run(다르면)
            p = subprocess.run([orca_cmd(), "orchestration", "inbox", "--terminal", f"run:{rid}", "--limit", "30", "--full", "--json"],
                               capture_output=True, text=True)
            try:
                msgs += (json.loads(p.stdout or "{}").get("result") or {}).get("messages") or []
            except ValueError:
                pass
        for m in msgs:
            # 읽음 여부는 보지 않는다: 마스터가 기다리는 동안 check로 먼저 읽으면 보고를 놓치고 rc 3으로 끝났다(현장).
            # 대신 보낸 쪽으로 가린다 — 새 매니저의 터미널이 보낸 것, 그 터미널을 아직 모르면 이번 교체 뒤에 앞 매니저가 아닌 쪽이 보낸 것
            if "매니저 기동" not in str(m.get("subject") or ""):
                continue
            ts, frm = kitlib.msg_epoch(m), str(m.get("from_handle") or "")
            if (frm == new_term and (not ts or ts >= t0 - 30)) if new_term else (ts and ts >= t0 - 30 and frm not in old_terms):
                hit = m
        if hit or time.time() - t0 >= wait_s:
            break
        time.sleep(min(10, max(1, wait_s / 10)))
    if not hit:
        print(f"  {wait_s}초 안에 기동 보고가 오지 않았다. 새 매니저 화면을 본 뒤(orchestration worker-read --dispatch {did}) 보고가 오면: "
              f"kit.py bootstrap --target {target} --step abandon")
        return 3
    print(f"  기동 보고: {' '.join(str(hit.get('body') or '').split())[:160]}")
    run_orca(["orchestration", "worker-abandon", "--dispatch", did, "--json"], False)
    if hit.get("id"):
        try:
            run_orca(["orchestration", "reply", "--id", str(hit["id"]), "--body", "인수 확인. dispatch를 해제했다 — 이제 상시 세션이다", "--json"], False)
        except SystemExit as e:
            print(f"  (보고 메일에 답하지 못했다: {str(e)[:120]} — 해제는 끝났다)")
    warn = left_warning(left)
    if warn:
        print(warn)
        print(f"  → 새 매니저는 떴다({int(time.time() - t0)}초). 앞 터미널을 닫은 뒤에 교체가 끝난다.")
        return 5
    print(f"  → 교체 끝({int(time.time() - t0)}초). 작업 Run {wr}은 그대로다. kit.yaml(orca.manager_dispatch) 커밋은 새 매니저가 기동 때 한다(인수 기동 5).")
    return 0


# ─────────────────────────── 대시보드 기동 ───────────────────────────

def _port_busy(port):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as so:
        so.settimeout(0.5)
        return so.connect_ex(("127.0.0.1", int(port))) == 0


def _dash_title(cfg):
    import html
    return html.escape((cfg.get("dashboard") or {}).get("title") or f'{cfg["project"]["name"]} 개발 현황')


def _dash_ok(url, cfg, timeout=3):
    """그 주소가 이 프로젝트의 대시보드인가 → (맞음, 이유). 다른 서버가 같은 포트에서 답하는 것을 성공으로 보지 않는다."""
    import urllib.request
    import ssl
    try:
        ctx = ssl.create_default_context() if url.startswith("https") else None
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "kit-dashboard-check"}), timeout=timeout, context=ctx) as r:
            body = r.read(20000).decode("utf-8", "replace")
            if r.status != 200:
                return False, f"HTTP {r.status}"
    except Exception as e:  # noqa: BLE001
        return False, str(getattr(e, "reason", e))[:100] or type(e).__name__
    if 'name="build-id"' in body and f"<title>{_dash_title(cfg)}</title>" in body:
        return True, ""
    return False, "다른 서버가 답했다(이 프로젝트의 대시보드 표식이 없다)"


def _dash_wait(url, cfg, secs):
    end, why = time.time() + secs, ""
    while True:
        ok, why = _dash_ok(url, cfg)
        if ok or time.time() >= end:
            return ok, why
        time.sleep(0.5)


def _cmdline(pid):
    """그 pid의 명령 줄(없으면 ''). Linux는 /proc, macOS·BSD는 ps — /proc가 없다(v0.36.0까지 macOS에서 --stop이 서버를 찾지 못했다)."""
    try:
        return Path(f"/proc/{int(pid)}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except (OSError, ValueError):
        pass
    try:
        return subprocess.run(["ps", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def _serve_pid(pidfile):
    """PID 파일의 서버가 살아 있고 serve.sh가 맞으면 pid. 아니면 0(패턴으로 찾아 끄지 않는다: 자기 셸과도 맞는다)."""
    try:
        pid = int(pidfile.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return 0
    return pid if "dashboard/serve.sh" in _cmdline(pid) else 0      # 죽은 pid는 명령 줄이 비어 있다(신호 0은 Windows에서 Ctrl+C라 쓰지 않는다)


def _stop_serve(pidfile, dry):
    pid = _serve_pid(pidfile)
    if not pid:
        return False
    print(f"  이전 서버를 내린다: pid {pid} (PID 파일 {pidfile})")
    if dry:
        return True
    import signal
    try:
        os.killpg(pid, signal.SIGTERM) if os.getpgid(pid) == pid else os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    for _ in range(30):
        if "dashboard/serve.sh" not in _cmdline(pid):
            break
        time.sleep(0.1)
    return True


def _set_dash_port(target, port, dry):
    p = target / "orchestration/kit.yaml"
    text = p.read_text(encoding="utf-8")
    new, n = re.subn(r"(?m)^(dashboard:\s*(?:#.*)?\n(?:[ \t]+.*\n|\s*\n)*?[ \t]+port:\s*)\d+", rf"\g<1>{port}", text, count=1)
    if not n:
        raise SystemExit(f"kit.yaml dashboard.port를 찾지 못했다 → 손으로 {port}로 바꾼다")
    print(f"  kit.yaml dashboard.port = {port} (매니저에게 커밋을 지시한다)")
    if not dry:
        p.write_text(new, encoding="utf-8")


def _tool(name):
    return shlex.split(os.environ.get(f"KIT_{name.upper()}") or name)


def _run(cmd, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=kw.pop("timeout", 30), **kw)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


def _tailnet(target, cfg, gdir, port, dry, stop=False):
    """tailnet 안에서만 보이게 HTTPS 프록시를 둔다(tailscale serve). Funnel(인터넷 공개)은 쓰지 않고, 남이 쓰는 포트도 건드리지 않는다."""
    ts = _tool("tailscale")
    state = gdir / "orca-kit" / "dashboard.json"     # git 밖: 주소·포트를 저장소에 남기지 않는다
    try:
        st = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    back = f"http://127.0.0.1:{port}"

    def status():
        r = _run(ts + ["serve", "status", "--json"])
        if r.returncode:
            raise SystemExit(f"tailscale serve status 실패: {(r.stderr or r.stdout).strip()[:200]} — tailscale이 깔려 있고 로그인돼 있는지 확인한다")
        try:
            return json.loads(r.stdout or "{}") or {}
        except ValueError:
            return {}

    def mine(d):
        """이 대시보드로 가는 항목 → [(호스트:포트, HTTPS 포트, funnel 여부)]"""
        out = []
        for key, web in (d.get("Web") or {}).items():
            if any((h or {}).get("Proxy", "").rstrip("/") == back for h in ((web or {}).get("Handlers") or {}).values()):
                out.append((key, key.rsplit(":", 1)[-1], bool((d.get("AllowFunnel") or {}).get(key))))
        return out

    d = status()
    cur = mine(d)
    if stop:
        for key, hp, _ in cur:
            cmd = ts + ["serve", f"--https={hp}", "off"]
            print("  $ " + " ".join(cmd))
            if not dry:
                _run(cmd)
        if not cur:
            print("  tailnet 공개: 없음")
        return 0
    if any(f for _, _, f in cur):
        key = next(k for k, _, f in cur if f)
        print(f"  오류: 이 대시보드가 Funnel(인터넷 공개)로 열려 있다 — {key.rsplit(':', 1)[-1]}번 포트. 먼저 내린다: "
              f"tailscale funnel --https={key.rsplit(':', 1)[-1]} off", file=sys.stderr)
        return 1
    if cur:
        key, hp, _ = cur[0]
        print(f"  tailnet 공개: 이미 있다 (HTTPS {hp} → {back})")
    else:
        used = {str(k) for k in (d.get("TCP") or {})} | {k.rsplit(":", 1)[-1] for k in (d.get("Web") or {})} | {"443"}
        hp = next((str(n) for n in range(8443, 8543) if str(n) not in used), None)
        if not hp:
            print("  오류: 8443~8542에 빈 HTTPS 포트가 없다 → tailscale serve status로 정리한다", file=sys.stderr)
            return 1
        cmd = ts + ["serve", "--bg", f"--https={hp}", back]
        print("  $ " + " ".join(cmd) + f"   (쓰는 중인 포트 {', '.join(sorted(used, key=lambda x: int(x) if x.isdigit() else 0))}는 건드리지 않는다)")
        if dry:
            return 0
        r = _run(cmd, timeout=60)
        if r.returncode:
            print(f"  오류: tailscale serve 실패: {(r.stderr or r.stdout).strip()[:300]}", file=sys.stderr)
            return 1
        got = [x for x in mine(status()) if x[1] == hp]
        if not got or got[0][2]:
            print("  오류: 설정한 뒤 다시 보니 항목이 없거나 Funnel로 표시된다 → tailscale serve status로 확인한다", file=sys.stderr)
            return 1
        key = got[0][0]
    if dry:
        return 0
    st["tailnet_port"] = hp
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps(st) + "\n", encoding="utf-8")
    url = f"https://{key}/"
    ok, why = _dash_wait(url, cfg, float(os.environ.get("KIT_DASH_TAILNET_WAIT", "15")))
    print(f"  tailnet 주소: {url}  " + ("(응답 확인)" if ok else f"(응답 확인 못 함: {why} — 인증서 발급에 시간이 걸릴 수 있다. 같은 tailnet 기기에서 열어 확인한다)"))
    print(f"  내리기: tailscale serve --https={hp} off   · 이 주소는 저장소 문서에 적지 않는다(사설망 주소도 내부 정보다)")
    return 0


def _persist(target, cfg, gdir, dry):
    """systemd user 서비스로 상시 기동. 재부팅·로그아웃 뒤에도 뜬다."""
    sysctl, logctl = _tool("systemctl"), _tool("loginctl")
    slug = re.sub(r"[^a-z0-9_-]+", "-", str((cfg.get("project") or {}).get("slug") or target.name).lower()).strip("-") or "project"
    unit = f"{slug}-dashboard.service"
    tpl = target / "orchestration/tools/dashboard/systemd/orchestration-dashboard.service"
    if not tpl.is_file():
        raise SystemExit(f"{tpl}가 없다 → kit.py upgrade")
    body = "".join(l for l in tpl.read_text(encoding="utf-8").splitlines(True) if not l.startswith("#   ") and not l.startswith("# systemd user"))
    body = body.replace("@REPO@", str(target)).replace("@ORCA@", orca_cmd())
    udir = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd/user"
    up = udir / unit
    print(f"  유닛: {up}")
    if dry:
        print("  $ systemctl --user daemon-reload && systemctl --user enable --now " + unit)
        return 0, unit
    udir.mkdir(parents=True, exist_ok=True)
    up.write_text(body, encoding="utf-8")
    for args in (["--user", "daemon-reload"], ["--user", "enable", unit], ["--user", "restart", unit]):
        r = _run(sysctl + args, timeout=60)
        print("  $ systemctl " + " ".join(args))
        if r.returncode:
            print(f"  오류: {(r.stderr or r.stdout).strip()[:300]}", file=sys.stderr)
            return 1, unit
    user = os.environ.get("USER") or os.environ.get("LOGNAME") or ""
    r = _run(logctl + ["show-user", user, "-p", "Linger"])
    if "Linger=yes" in (r.stdout or ""):
        print("  linger: 켜져 있다(로그아웃 뒤에도 유지)")
    else:
        r2 = _run(logctl + ["enable-linger", user])
        print("  linger: " + ("켰다(로그아웃 뒤에도 유지)" if r2.returncode == 0
                              else f"꺼져 있고 켜지 못했다 → 손으로: loginctl enable-linger {user or '$USER'} (안 켜면 로그아웃할 때 내려간다)"))
    return 0, unit


def bootstrap_dashboard(target, cfg, gdir, a):
    """대시보드 기동: 빈 포트 고르기 → 띄우기(nohup 또는 systemd) → 이 프로젝트의 대시보드가 답하는지 확인 → (선택) tailnet 공개."""
    dry = a.dry_run
    port = int((cfg.get("dashboard") or {}).get("port") or 8765)
    kdir = gdir / "orca-kit"
    log, pidfile = kdir / "dashboard.log", kdir / "dashboard.pid"
    url = f"http://127.0.0.1:{port}/"
    sysctl = _tool("systemctl")
    slug = re.sub(r"[^a-z0-9_-]+", "-", str((cfg.get("project") or {}).get("slug") or target.name).lower()).strip("-") or "project"
    unit = f"{slug}-dashboard.service"
    unit_on = _run(sysctl + ["--user", "is-active", unit]).stdout.strip() == "active"
    if a.stop:
        if a.tailnet:
            _tailnet(target, cfg, gdir, port, dry, stop=True)
        if unit_on:
            print(f"  $ systemctl --user disable --now {unit}")
            if not dry:
                _run(sysctl + ["--user", "disable", "--now", unit], timeout=60)
        if not _stop_serve(pidfile, dry) and not unit_on:
            print("  떠 있는 서버가 없다(PID 파일 기준)")
        return 0
    mine = _serve_pid(pidfile)
    ok, _ = _dash_ok(url, cfg) if not dry else (False, "")
    if ok and not a.force and not a.persist:
        print(f"  이미 떠 있다: {url}" + (f" (pid {mine})" if mine else " (다른 방식으로 기동됨: systemd 등)"))
    else:
        if unit_on and not a.persist:      # 유닛이 관리하는 서버를 PID로 끄면 systemd가 실패로 보고 다시 띄운다
            print(f"  systemd 유닛 {unit}이 떠 있다 → --persist로 다시 띄우거나 --stop으로 내린다")
            return 1
        if mine and not unit_on:
            _stop_serve(pidfile, dry)       # 답하지 않는 서버·다시 띄우기(--force)·systemd로 넘기기(--persist)
        if not dry and not unit_on and _port_busy(port):
            free = next((n for n in range(port + 1, port + 51) if not _port_busy(n)), None)
            if not free:
                print(f"  오류: 포트 {port}~{port + 50}이 모두 쓰이고 있다 → kit.yaml dashboard.port를 정한다", file=sys.stderr)
                return 1
            print(f"  포트 {port}은 다른 프로세스가 쓰고 있다(이 프로젝트의 대시보드가 아니다) → {free}로 옮긴다")
            _set_dash_port(target, free, dry)
            port, url = free, f"http://127.0.0.1:{free}/"
        if a.persist:
            rc, unit = _persist(target, cfg, gdir, dry)
            if rc:
                return rc
        else:
            serve = target / "orchestration" / "tools" / "dashboard" / "serve.sh"
            print(f"  $ nohup {shlex.quote(str(serve))} --orca -p {port} > {shlex.quote(str(log))} 2>&1 &")
            if not dry:
                # 새 세션에서 띄운다(이 셸·터미널이 닫혀도 남는다). setsid 명령은 macOS에 없다 — v0.35.1까지 macOS에서 대시보드가 뜨지 않았다
                kdir.mkdir(parents=True, exist_ok=True)
                with open(log, "w", encoding="utf-8") as lf:
                    try:
                        subprocess.Popen([str(serve), "--orca", "-p", str(port)], cwd=target, env={**os.environ, "ORCA_CLI_COMMAND": orca_cmd()},
                                         stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
                    except OSError as e:      # 실행 권한이 없다 등: 아래 응답 확인이 오류로 끝내고 이 줄을 보인다
                        lf.write(f"띄우지 못했다: {e}\n")
        if not dry:
            ok, why = _dash_wait(url, cfg, float(os.environ.get("KIT_DASH_WAIT", "40")))
            if not ok:
                print(f"  오류: 대시보드가 답하지 않는다({why}) — {url}", file=sys.stderr)
                tail = (_run(sysctl + ["--user", "status", unit, "--no-pager", "-n", "15"]).stdout if a.persist
                        else (log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""))
                for l in tail.strip().splitlines()[-12:]:
                    print(f"    | {l}", file=sys.stderr)
                return 1
        print(f"  대시보드: {url}" + (f"  (systemd user {unit})" if a.persist else "") + ("" if dry else "  — 응답 확인"))
        print("  내리기: kit.py bootstrap --target <경로> --step dashboard --stop" + ("" if a.persist else " · 재부팅 뒤에도 띄우려면 --persist"))
    if a.tailnet:
        return _tailnet(target, cfg, gdir, port, dry)
    return 0


def cmd_bootstrap(a):
    target = Path(a.target).resolve()
    cfg = yaml.safe_load((target / "orchestration/kit.yaml").read_text(encoding="utf-8"))
    orca = cfg.get("orca") or {}
    name = cfg["project"]["name"]
    dry, st = a.dry_run, a.step
    gdir = Path(git(target, "rev-parse", "--git-common-dir") or ".git")
    gdir = gdir if gdir.is_absolute() else (target / gdir).resolve()
    print(f"\n[{st}]")
    swap = st == "swap"
    if swap:        # 교체를 한 번에: 새 매니저 띄우기(--handover) → 기동 보고 기다리기 → dispatch 해제
        st, a.handover = "manager", True
    if st == "master-run":
        if orca.get("master_run") and not a.force:
            print(f"  이미 있음: {orca['master_run']} (새 마스터 세션이면 --step attach, 새 Run이 필요하면 --force)")
            return 0
        out = run_orca(["orchestration", "run-create", "--objective", f"{name} 마스터 Run (사용자 소통·결정)", "--json"], dry)
        rid = (re.findall(r"run_[0-9a-f]{6,}", out) or ["<master_run_id>"])[0]
        set_kit_yaml(target, "master_run", rid, dry)
    elif st == "attach":
        mr = orca.get("master_run")
        if not mr:
            raise SystemExit("kit.yaml orca.master_run이 없다. 처음이면 --step master-run")
        run_orca(["orchestration", "run-use", "--id", mr, "--json"], dry)
        print(f"  → 이 세션이 마스터 Run {mr}의 메일을 받는다. 이전 마스터 세션이 살아 있으면 닫는다.")
        print(f"  → 놓친 메일: {orca_cmd()} orchestration inbox --terminal run:{mr} --limit 50 · 현황: python3 orchestration/tools/status.py")
    elif st == "manager":
        mr = orca.get("master_run")
        if not mr and not dry:
            raise SystemExit("orca.master_run이 없다. 먼저 --step master-run")
        spec = (target / "orchestration/sessions/MANAGER.md").read_text(encoding="utf-8")
        local = target / "orchestration/sessions/MANAGER.local.md"
        if local.is_file():
            spec = spec.rstrip() + "\n\n## 프로젝트 덧붙임 (MANAGER.local.md)\n\n" + local.read_text(encoding="utf-8")
        spec = spec.replace("{{MASTER_RUN}}", mr or "<master_run_id>").replace("{{WORK_RUN}}", orca.get("work_run") or "")
        if a.handover:
            wr = orca.get("work_run")
            if not wr:
                raise SystemExit("인수할 작업 Run이 없다(kit.yaml orca.work_run이 비었다). 처음 띄우는 것이면 --handover 없이 한다")
            memo = handoff_memo(target, a.memo)
            if not memo and not a.force and not dry:
                raise SystemExit(f"인계 메모가 없다({HANDOFF_DIR}/manager*.md" + (f", --memo {a.memo}" if a.memo else "") + "). "
                                 "앞 매니저에게 먼저 쓰게 한다(MASTER.md '매니저 교체'). 다른 이름이면 --memo <경로>, "
                                 "앞 세션이 죽어 쓸 수 없으면 --force (새 매니저가 status.py·tasks.yaml로 파악한다)")
            print(f"  인계 메모: {memo or '없음(--force)'}")
            spec = handover_block(mr or "<master_run_id>", wr, memo) + spec
            # 닫을 앞 매니저: 새 매니저가 run-use를 하기 전에 작업 Run을 쥔 터미널을 읽어 둔다(뒤에 읽으면 새 매니저가 나온다)
            old_hold = "" if dry else run_coordinator(wr)
        launch = gdir / "orca-kit" / "MANAGER.launch.md"     # git 밖(커밋되지 않음)
        print(f"  명세: {launch} (MANAGER.md{' + MANAGER.local.md' if local.is_file() else ''} + Run ID)")
        if not dry:
            launch.parent.mkdir(parents=True, exist_ok=True)
            launch.write_text(spec, encoding="utf-8")
        # 기존 워크트리(path:)에는 --name·--display-name 같은 생성 플래그를 주면 Orca가 거부한다
        # 마스터 Run에 띄운다: --run이 없으면 이 명령을 돌린 터미널의 Run에 붙는다 — 그 터미널이 마스터 Run에 묶여 있지 않으면
        # 새 매니저의 기동 보고가 다른 Run으로 가고(dispatch_run_mismatch) swap이 시간 초과로 끝났다(현장)
        start = ["orchestration", "worker-start", "--spec-file", str(launch), "--task-title", "작업관리 매니저",
                 "--agent", orca.get("agent") or "claude", "--worktree", f"path:{target}"] + (["--run", mr] if mr else []) + ["--json"]
        # 매니저의 모델을 고정한다: 안 주면 그 계정의 기본 모델로 뜨는데, 누가 세션에 /model을 보내면 그 기본값이 바뀐다(현장)
        mm, me = str(orca.get("manager_model") or "").strip(), str(orca.get("manager_effort") or "").strip()
        if mm:
            start += ["--model", mm] + (["--effort", me] if me else [])
        else:
            print("  참고: 매니저를 모델 지정 없이 띄운다(그 계정의 기본 모델). 고정하려면 kit.yaml orca.manager_model · manager_effort")
        try:
            out = run_orca(start, dry)
        except SystemExit as e:
            # Orca에 등록되지 않은 저장소(새로 만든 프로젝트)면 path: 선택자를 찾지 못한다 → 등록하고 한 번 더
            if "selector_not_found" in str(e):
                print("  이 저장소가 Orca에 등록돼 있지 않다 → 등록하고 다시 띄운다")
                run_orca(["repo", "add", "--path", str(target), "--json"], dry)
                out = run_orca(start, dry)
            elif mr and "--run" in start:
                # Run을 지정한 기동을 Orca가 거절했다(이 터미널이 그 Run에 쓸 수 없는 경우 등) → 종전처럼 이 터미널의 Run에 띄운다
                print(f"  마스터 Run({mr})을 지정한 기동을 Orca가 받지 않았다({str(e)[:140]}) → Run 지정 없이 다시 띄운다")
                i = start.index("--run")
                start = start[:i] + start[i + 2:]
                out = run_orca(start, dry)
            else:
                raise
        did = (re.findall(r"ctx_[0-9a-f]{6,}", out) or ["<manager_dispatch>"])[0]
        got_run = next((r for r in re.findall(r"run_[0-9a-f]{6,}", out) if r != mr), "")   # Orca가 다른 Run에 붙였으면 거기도 본다
        if got_run:
            print(f"  참고: 새 매니저의 dispatch가 마스터 Run({mr})이 아니라 {got_run}에 붙었다 → 기동 보고를 두 Run에서 기다린다")
        left, olds = [], ()
        if a.handover:      # 새 매니저가 뜬 것을 확인한 뒤에 앞 터미널을 닫는다(띄우기가 실패하면 앞 세션이 남아 있어야 한다)
            olds = tuple(x for x in (old_hold, dispatch_terminal(str(orca.get("manager_dispatch") or ""))) if x)
            left = close_old_manager(orca, mr, dry, hint=old_hold, keep=(dispatch_terminal(did) if not dry else "",))
        set_kit_yaml(target, "manager_dispatch", did, dry)
        if swap:
            return swap_finish(target, mr, orca.get("work_run"), did, a.wait, dry, also=got_run, left=left, old_terms=olds)
        if left_warning(left):
            print(left_warning(left))
        if a.handover:
            print("  → 턴을 끝내고 새 매니저의 '매니저 기동(교체)' 질문(마스터 Run 메일함)을 기다린 뒤 --step abandon (작업 Run은 그대로라 --work-run을 주지 않는다).")
        else:
            print("  → 턴을 끝내고 매니저의 '매니저 기동' 질문(마스터 Run 메일함)을 기다린 뒤 --step abandon --work-run <보고된 Run>.")
    elif st == "abandon":
        wr = a.work_run or orca.get("work_run")     # 매니저 교체 뒤에는 작업 Run이 그대로다 → kit.yaml 값을 쓴다
        if not wr and not dry:
            raise SystemExit("--work-run <매니저가 '매니저 기동'에 적은 작업 Run>이 필요하다. 기동 보고를 받기 전에는 abandon하지 않는다")
        did = a.dispatch or orca.get("manager_dispatch") or "<manager_dispatch>"
        run_orca(["orchestration", "worker-abandon", "--dispatch", did, "--json"], dry)
        if wr != orca.get("work_run") or dry:
            set_kit_yaml(target, "work_run", wr or "<work_run>", dry)
        else:
            print(f"  kit.yaml orca.work_run 그대로: {wr}")
        print("  → 매니저는 이제 상시 세션이다. 보고·질문은 run:<마스터 Run>, 지시는 run:<작업 Run>. kit.yaml 커밋은 매니저에게 지시한다.")
    elif st == "hooks":
        cmd = [str(target / "orchestration/tools/install_hooks.sh")] + (["--dry-run"] if dry else []) + (["--force"] if a.force else [])
        print("  $ " + " ".join(cmd))
        p = subprocess.run(cmd, cwd=target, capture_output=True, text=True)
        print("  " + (p.stdout + p.stderr).strip().replace("\n", "\n  "))
        if p.returncode:
            return p.returncode
    elif st == "dashboard":
        rc = bootstrap_dashboard(target, cfg, gdir, a)
        if rc:
            return rc
    if dry:
        print("\n(dry-run: Orca 명령을 실행하지 않았고 kit.yaml도 바꾸지 않았다)")
    return 0


# ─────────────────────────── setup ───────────────────────────

def cmd_setup(a, rest):
    """역할별 모델·effort 설정. 본체는 대상에 설치된 orchestration/tools/setup.py다(그 프로젝트의 라우팅 판과 맞아야 한다)."""
    target = Path(a.target).resolve()
    tool = target / "orchestration/tools/setup.py"
    if not tool.is_file():
        raise SystemExit(f"{tool}가 없다. 키트 v0.19.0부터 있는 도구다 → 'kit.py upgrade --target {target}' 뒤에 다시 한다")
    return subprocess.run([sys.executable, str(tool), *rest, "--repo", str(target)]).returncode


# ─────────────────────────── status ───────────────────────────

def cmd_status(a):
    """설치된 프로젝트의 현황·정지 점검. 본체는 키트의 tools/status.py(항상 최신)다."""
    target = Path(a.target).resolve()
    args = [sys.executable, str(KIT_ROOT / "tools/status.py"), "--repo", str(target), "--limit", str(a.limit)]
    args += (["--stall"] if a.stall else []) + (["--warnings"] if a.warnings else []) + (["--no-orca"] if a.no_orca else [])
    rc = subprocess.run(args).returncode
    ip = target / INSTALLED
    if ip.is_file():
        iv = json.loads(ip.read_text(encoding="utf-8")).get("kit_version")
        if iv and iv != kit_version():
            print(f"\n## 키트: 설치본 v{iv} · 키트 v{kit_version()} → 'kit.py upgrade --target {target}'로 diff를 보고 반영을 권한다")
    return rc


# ─────────────────────────── upgrade ───────────────────────────

def kit_commit():
    c = git(KIT_ROOT, "rev-parse", "HEAD")
    dirty = git(KIT_ROOT, "status", "--porcelain", "--untracked-files=no")
    return f"{c}{'+dirty' if dirty else ''}" if c else None


def base_text(e, v, want_sha, hint, v_old=None):
    """설치(또는 마지막 반영) 당시 키트가 렌더링한 원본을 키트 git 이력에서 되살린다. sha가 맞을 때만 쓴다.
    v_old: 설치 당시 답변으로 만든 값. 지금 값(kit.yaml이 정본)으로는 sha가 맞지 않으면 이것으로 그때의 원본을 찾고,
    찾은 그 원본(같은 키트 커밋)을 지금 값으로 다시 렌더링해 기준으로 쓴다 — 프로젝트가 kit.yaml에서 바꾼 값(빌드·시험 명령 등)을
    본문에도 손으로 고쳐 둔 줄은 '사용자 수정'이 아니게 되어, 키트가 같은 줄을 고쳐도 판마다 충돌하지 않는다."""
    if not e.get("src"):            # kit.py가 생성한 파일(tasks.yaml 초안)은 원본이 없다
        return None
    commits = []
    if hint:
        commits.append(hint.split("+")[0])
    log = git(KIT_ROOT, "log", "--format=%H", "-n", "300", "--", e["src"]) or ""
    commits += [c for c in log.split() if c not in commits]
    keep = set(e.get("keep") or [])
    alts = [v] + ([v_old] if e.get("render") and v_old is not None and v_old != v else [])
    for c in commits:
        old = git(KIT_ROOT, "show", f"{c}:{e['src']}")
        if old is None:
            continue
        for vv in alts:
            text = render(old + "\n", vv, keep=keep)[0] if e.get("render") else old + "\n"
            for cut, cand in ((False, text), (True, text[:-1])):   # git show는 끝 줄바꿈을 뗀다
                if sha(cand) == want_sha:
                    if vv is v:
                        return cand
                    now = render(old + "\n", v, keep=keep)[0]
                    return now[:-1] if cut else now
    return None


def merge3(cur, base, new):
    """git merge-file로 3방향 병합. (병합 결과, 충돌 수)."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for n, t in (("cur", cur), ("base", base), ("new", new)):
            q = Path(d) / n
            q.write_text(t, encoding="utf-8")
            paths.append(str(q))
        p = subprocess.run(["git", "merge-file", "-p", "-L", "현재(프로젝트)", "-L", "설치 당시 키트", "-L", "새 키트", *paths],
                           capture_output=True, text=True)
    return p.stdout, p.returncode


def upgrade_plan(target, include_seed=False):
    """설치본과 이 키트의 차이 → {inst, cfg, v, changes: [(경로, 상태, 지금, 새 글, 병합, 항목)], gi: (지금, 새 글, 상태)}. 아무것도 쓰지 않는다."""
    ip = target / INSTALLED
    if not ip.exists():
        raise SystemExit(f"{INSTALLED}가 없다. 먼저 init")
    inst = json.loads(ip.read_text(encoding="utf-8"))
    ans = inst["answers"]
    ans0 = json.loads(json.dumps(ans))      # 설치(또는 마지막 반영) 당시 답변: 그때 렌더링한 원본을 찾는 데 쓴다(base_text)
    cfg = yaml.safe_load((target / "orchestration/kit.yaml").read_text(encoding="utf-8"))
    # kit.yaml이 정본: 사용자가 바꾼 값(이름·모듈·메인 브랜치·원격)을 반영한다
    proj = cfg.get("project") or {}
    ans["name"] = proj.get("name", ans["name"])
    ans["main_branch"] = proj.get("main_branch", ans.get("main_branch"))
    if "git_remote" in proj:
        ans["git_remote"] = proj.get("git_remote") or ""
    elif "git_remote" not in ans:
        print("참고: kit.yaml에 project.git_remote가 없어 기본값 origin으로 렌더링한다. 로컬 전용(원격 push 금지)으로 운영해 왔다면 "
              "먼저 kit.yaml project에 git_remote: \"\"를 넣고 다시 미리보기한다(push 문구 충돌이 줄어든다).")
    if proj.get("protected_branches"):
        ans["protected"] = proj["protected_branches"]
    if proj.get("gate_push"):
        ans["gate_push"] = proj["gate_push"]
    for k in ("build_cmd", "test_cmd"):      # 설치 뒤 kit.yaml에서 바꾼 빌드·시험 명령으로 문서(작업 명세·통합 명세 등)를 렌더링한다
        if str(proj.get(k) or "").strip():
            ans[k] = str(proj[k]).strip()
    ans["modules"] = [m for m in cfg.get("modules") or ans["modules"] if m.get("key") not in ("common", "system")]
    v = build_vars(ans, dt.date.fromisoformat(inst["installed"]))
    v_old = build_vars(ans0, dt.date.fromisoformat(inst["installed"]))
    files, man, _ = plan_files(ans, v)
    base = inst.get("files") or {}
    print(f"키트 v{inst['kit_version']} → v{v['KIT_VERSION']} ({target})")
    changes = []
    for dst, new, e in files:
        p = target / dst
        cur = p.read_text(encoding="utf-8") if p.exists() else None
        kind = e.get("kind")
        if cur is not None and sha(cur) == sha(new):
            continue
        merged = None
        if cur is None:
            state = "삭제됨(사용자)" if dst in base else "새 파일"
        elif dst not in base:
            state = "키트 밖 파일과 겹침"
        elif sha(cur) == base[dst]:
            state = "키트 갱신"
        elif sha(new) == base[dst]:
            continue                                   # 사용자 수정, 키트 변경 없음
        else:
            state = "충돌(사용자 수정 + 키트 변경)"
            bt = base_text(e, v, base[dst], inst.get("kit_commit"), v_old)
            if bt is not None:
                merged, nconf = merge3(cur, bt, new)
                state = "자동 병합(사용자 수정 + 키트 변경, 겹침 없음)" if nconf == 0 else f"충돌 {nconf}곳(병합 표시를 넣은 .kit-new)"
        if kind == "seed" and state != "새 파일":
            if not include_seed:
                changes.append((dst, state + " · seed(프로젝트 소유) — --include-seed로 diff 보기", None, None, None, e))
                continue
            state += " · seed(프로젝트 소유): 적용하면 .kit-new로만 쓴다"
        changes.append((dst, state, cur, new, merged, e))
    return {"inst": inst, "cfg": cfg, "v": v, "changes": changes, "gi": gitignore_plan(target, man)}


def write_upgrade(target, pl, overwrite=False):
    """계획을 파일에 쓴다 → 키트가 바꾼 경로들(.kit-new로 쓴 것은 그 원래 경로)."""
    inst, v, changes, (_, gi_new, gi_state) = pl["inst"], pl["v"], pl["changes"], pl["gi"]
    base, ip = inst.get("files") or {}, target / INSTALLED
    touched = []
    for dst, state, cur, new, merged, e in changes:
        if new is None or state.startswith("삭제됨"):
            continue
        p = target / dst
        p.parent.mkdir(parents=True, exist_ok=True)
        side = state.startswith(("충돌", "키트 밖")) or "seed(" in state
        if side and not (overwrite and "seed(" not in state):
            text = merged if merged is not None and state.startswith("충돌") else new
            p.with_name(p.name + ".kit-new").write_text(text, encoding="utf-8")
            print(f"  ! {dst}.kit-new (직접 합친 뒤 지운다)")
            touched.append(dst)   # 합친 결과가 이 경로에 들어간다
            continue
        write_atomic(p, merged if state.startswith("자동 병합") else new, e.get("mode"))
        base[dst] = sha(new)
        touched.append(dst)
        print(f"  ~ {dst}" + ("  (자동 병합)" if state.startswith("자동 병합") else ""))
    if gi_state:
        touched.append(".gitignore")
        (target / ".gitignore").write_text(gi_new, encoding="utf-8")
        print(f"  ~ .gitignore  (키트 블록 {gi_state}. 이제 무시되지 않는 파일은 'git status'로 보고 git add 한다)")
    inst["files"], inst["kit_version"] = base, v["KIT_VERSION"]
    inst["kit_commit"] = kit_commit()
    ip.write_text(json.dumps(inst, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    touched.append(".orca-kit/installed.json")
    return touched


# ───────────────────────── 자동 업데이트(tools/kit_update.py가 부른다: upgrade --auto)
AUTO_APPLIED, AUTO_FAILED, AUTO_WAIT, AUTO_MANUAL, AUTO_BUSY = 0, 1, 3, 4, 5
SMOKE_TOOLS = ("advance.py", "gate.py", "launch.py", "jobs.py", "status.py", "render_spec.py", "task_status.py", "validate_dag.py", "models.py")


def auto_blockers(target, pl, busy_ok=False):
    """자동으로 적용하지 못하는 까닭 → (기다리면 풀리는 것, 사람이 봐야 하는 것)."""
    sys.path.insert(0, str(KIT_ROOT / "tools"))
    import kitlib
    wait, manual = [], []
    cfg = pl["cfg"]
    given = str((cfg.get("update") or {}).get("branch") or "").strip()      # 오케스트레이션이 기본 브랜치가 아닌 곳에서 도는 저장소
    main = given or str(pl["inst"]["answers"].get("main_branch") or "")
    paths = [d for d, _, _, new, _, _ in pl["changes"] if new is not None] + [INSTALLED] + ([".gitignore"] if pl["gi"][2] else [])
    dirty = [ln[3:].strip('"') for ln in (git_raw(target, "-c", "core.quotepath=off", "status", "--porcelain", "--", *paths) or "").splitlines()]
    hard = [d for d, s, _, new, _, _ in pl["changes"] if new is not None and s.startswith(("충돌", "키트 밖")) and d not in dirty]   # 고치는 중인 파일은 커밋된 뒤에 본다
    if hard:
        manual.append(f"합쳐야 할 파일 {len(hard)}개({', '.join(hard[:4])}{' …' if len(hard) > 4 else ''})")
    if not kitlib.have_flock():
        manual.append("이 장비에는 파일 잠금이 없어 도는 도구를 기다릴 수 없다")
    gd, cd = git(target, "rev-parse", "--git-dir"), git(target, "rev-parse", "--git-common-dir")
    if not gd or (target / gd).resolve() != (target / cd).resolve():
        manual.append("메인 체크아웃이 아니다(연결된 워크트리)")
        return wait, manual
    if git(target, "ls-files", "--", INSTALLED) != INSTALLED:
        manual.append(f"{INSTALLED}이 git에 없다(되돌릴 기준이 없다)")
    br = git(target, "symbolic-ref", "--short", "-q", "HEAD") or ""
    if br != main:
        no_kit = not given and git(target, "cat-file", "-e", f"{main}:{INSTALLED}") is None
        wait.append(f"메인 체크아웃의 브랜치가 {main}이(가) 아니다(지금 {br or '커밋에 고정'})"
                    + (f" — {main}에는 키트가 없다. 늘 이 브랜치에서 돌린다면 kit.yaml update.branch에 적는다" if no_kit and br else ""))
    g = (target / gd).resolve()
    if any((g / x).exists() for x in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")):
        wait.append("병합·리베이스가 끝나지 않았다")
    if dirty:
        wait.append(f"바꿀 파일에 커밋하지 않은 변경이 있다({', '.join(dirty[:3])}{' …' if len(dirty) > 3 else ''})")
    if not manual:
        try:
            import fcntl
            with open(target / "orchestration/state/.drive.lock", encoding="utf-8") as f:     # 무인 대기 루프가 한 바퀴를 도는 중인가
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, FileNotFoundError):
            pass
        except OSError:
            wait.append("drive.py가 한 바퀴를 돌고 있다")
    if not busy_ok:
        try:
            import jobs
            tasks = [x for x in kitlib.load_tasks_text(kitlib.tasks_path(target, cfg).read_text(encoding="utf-8"))[0].get("tasks") or [] if isinstance(x, dict)]
            on = [str(x.get("id")) for x in tasks if str(x.get("status", "")).lower() == "running" or (str(x.get("status", "")).lower() == "review" and not x.get("hold"))]
            on += [str(j.get("tid")) for j in jobs.snapshot(target)["items"] if str(j.get("tid")) not in on]
            if on:
                wait.append(f"도는 작업 {len(on)}개({', '.join(on[:4])}{' …' if len(on) > 4 else ''})")
        except Exception as e:  # noqa: BLE001 — 작업 목록을 못 읽으면 조용한지 모른다
            wait.append(f"작업 목록을 읽지 못했다({str(e)[:100]})")
    return wait, manual


def git_raw(target, *args):
    p = subprocess.run(["git", "-C", str(target), *args], capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else None


def project_checks(target, touched=()):
    """깔린 도구가 이 프로젝트에서 도는지 → {이름: 오류 한 줄}(통과한 것은 없다). 아무것도 쓰지 않고 Orca를 부르지 않는다."""
    tools, bad = target / "orchestration/tools", {}
    env = dict(os.environ, KIT_NO_RUN_LOCK="1", KIT_NO_ORCA="1", KIT_NO_UPDATE="1", KIT_NO_FETCH="1", PYTHONDONTWRITEBYTECODE="1")

    def run(name, args):
        try:
            p = subprocess.run(args, cwd=str(target), env=env, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
            if p.returncode:
                bad[name] = (" ".join((p.stderr or p.stdout).strip().splitlines()[-1:]) or f"rc {p.returncode}")[:200]
        except (OSError, subprocess.SubprocessError) as e:
            bad[name] = f"{type(e).__name__}: {str(e)[:160]}"
    for d in touched:
        f = target / d
        if d.endswith(".py") and f.is_file():
            try:
                compile(f.read_bytes(), str(f), "exec")
            except (SyntaxError, ValueError) as e:
                bad[f"구문 {d}"] = str(e)[:200]
        elif d.endswith(".sh") and f.is_file():
            run(f"구문 {d}", ["bash", "-n", str(f)])
    for n in SMOKE_TOOLS:
        if (tools / n).is_file():
            run(n, [sys.executable, str(tools / n), "--help"])
    run("작업 목록 검사", [sys.executable, str(tools / "validate_dag.py"), "-q", "--repo", str(target)])
    run("현황", [sys.executable, str(tools / "status.py"), "--stall", "--no-orca", "--no-read", "--repo", str(target)])
    return bad


def version_key(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def upgrade_notes(old, new):
    """UPGRADE-NOTES.md에서 (old, new] 판의 줄들."""
    out = []
    try:
        for ln in (KIT_ROOT / "docs/UPGRADE-NOTES.md").read_text(encoding="utf-8").splitlines():
            m = re.match(r"- \(v(\d+\.\d+\.\d+)\) ", ln)
            if m and version_key(old) < version_key(m.group(1)) <= version_key(new):
                out.append(ln)
    except OSError:
        pass
    return out


def cmd_upgrade_auto(a, target):
    """묻지 않고 적용한다: 합칠 것이 없고 조용할 때만. 점검이 떨어지면 되돌린다. 통과하면 키트가 바꾼 경로만 커밋한다(push는 하지 않는다).
    마지막 줄에 'AUTO {json}'. rc: 0 적용(또는 할 것 없음) · 1 실패해 되돌렸다 · 3 기다린다 · 4 사람이 본다 · 5 도구가 돌고 있다."""
    def end(rc, state, why="", **kw):
        print("AUTO " + json.dumps({"state": state, "why": why, **kw}, ensure_ascii=False))
        return rc
    pl = upgrade_plan(target)
    old, new = str(pl["inst"].get("kit_version")), pl["v"]["KIT_VERSION"]
    ver = {"from": old, "to": new}
    if version_key(new) <= version_key(old):
        return end(AUTO_APPLIED, "current", **ver)
    wait, manual = auto_blockers(target, pl, a.busy_ok)
    if manual or wait:
        return end(AUTO_MANUAL if manual else AUTO_WAIT, "manual" if manual else "wait", " · ".join(manual + wait), **ver)
    if a.dry_run:
        return end(AUTO_APPLIED, "ready", **ver)
    import contextlib
    import io
    import signal
    import kitlib
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            lk = upgrade_lock(target, a.wait)
    except SystemExit as e:
        return end(AUTO_BUSY, "busy", str(e)[:200], **ver)
    if not lk:
        return end(AUTO_MANUAL, "manual", "업그레이드 잠금을 쥘 수 없다", **ver)

    def stop(*_):
        raise KeyboardInterrupt
    for s in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, s):
            signal.signal(getattr(signal, s), stop)
    keep, touched, done = {}, [], False
    try:
        pl = upgrade_plan(target)                      # 기다리는 동안 바뀌었을 수 있다: 잠금 안에서 다시 본다
        wait, manual = auto_blockers(target, pl, a.busy_ok)
        if manual or wait:
            return end(AUTO_MANUAL if manual else AUTO_WAIT, "manual" if manual else "wait", " · ".join(manual + wait), **ver)
        before = project_checks(target)
        for d in [x[0] for x in pl["changes"] if x[3] is not None] + [INSTALLED, ".gitignore"]:
            f = target / d
            keep[d] = (f.read_bytes(), f.stat().st_mode & 0o7777) if f.is_file() else None
        touched = [x for x in write_upgrade(target, pl)]
        bad = {k: e for k, e in project_checks(target, touched).items() if k not in before}     # 전부터 떨어지던 것은 이번 탓이 아니다
        if bad:
            raise RuntimeError("점검 실패 — " + " · ".join(f"{k}: {e}" for k, e in list(bad.items())[:3]))
        with kitlib.main_git(target):
            ig = set((git_raw(target, "check-ignore", "--no-index", "--", *touched) or "").splitlines())
            own = sorted({x for x in touched if x not in ig or git(target, "ls-files", "--", x)})
            env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true")
            trailer = os.environ.get("KIT_TRAILER", "").strip()
            for args in (["add", "-f", "--", *own],
                         ["commit", "-q", "-m", f"[L0] orchestration kit v{new} upgrade (자동)" + (f"\n\n{trailer}" if trailer else ""), "--only", "--", *own]):
                for _ in range(5):       # 사람이 같은 순간에 git을 쓰고 있으면 잠깐 뒤에 다시
                    rc, out = run_soft(["git", "-C", str(target), *args], env, 300)
                    if not rc or "index.lock" not in out:
                        break
                    time.sleep(2)
                if rc:
                    raise RuntimeError(f"git {args[0]} 실패 — {' '.join(out.split())[:200]}")
        done = True
    except BaseException as e:  # noqa: BLE001 — 무엇으로 끊겼든(멈춤 신호 포함) 반쯤 바뀐 채로 두지 않는다
        for s in ("SIGTERM", "SIGHUP", "SIGINT"):
            if hasattr(signal, s):
                signal.signal(getattr(signal, s), signal.SIG_IGN)
        for d, was in keep.items():
            f = target / d
            if was is None:
                f.unlink(missing_ok=True)
            elif not f.is_file() or f.read_bytes() != was[0]:
                write_atomic_bytes(f, *was)
        if keep:
            git(target, "reset", "-q", "--", *keep)
        if isinstance(e, KeyboardInterrupt):      # 이 판의 결함이 아니다: 다음에 다시 시도한다
            return end(AUTO_WAIT, "wait", f"멈춤 신호로 끊겼다 → v{old}으로 되돌렸다", **ver)
        return end(AUTO_FAILED, "failed", f"{str(e) or type(e).__name__} → v{old}으로 되돌렸다", **ver)
    finally:
        upgrade_unlock(lk)
    if done:
        harness_apply(target)
    return end(AUTO_APPLIED, "applied", commit=git(target, "rev-parse", "--short", "HEAD"), files=len(touched),
               sessions=[x for x in touched if x.startswith("orchestration/sessions/")], notes=upgrade_notes(old, new),
               seeds=[x[0] for x in pl["changes"] if x[3] is None], **ver)


def run_soft(args, env, timeout):
    """끊길 때 자식을 먼저 점잖게 멈춘다(SIGTERM이면 git이 index.lock을 스스로 치운다. 바로 죽이면 남아 그 뒤의 git이 모두 막힌다) → (rc, 출력)."""
    p = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
        return p.returncode, out or ""
    except BaseException:
        import signal
        for sig, wait in ((signal.SIGTERM, 10), (getattr(signal, "SIGKILL", signal.SIGTERM), 5)):
            try:
                os.killpg(p.pid, sig) if hasattr(os, "killpg") else p.terminate()
                p.wait(timeout=wait)
                break
            except (OSError, subprocess.TimeoutExpired):
                continue
        raise


def write_atomic_bytes(p, data, mode):
    tmp = p.with_name(p.name + ".kit-tmp")
    tmp.write_bytes(data)
    os.chmod(tmp, mode)
    os.replace(tmp, p)


def cmd_upgrade(a):
    target = Path(a.target).resolve()
    if a.auto:
        return cmd_upgrade_auto(a, target)
    pl = upgrade_plan(target, a.include_seed)
    v, changes, (gi_cur, gi_new, gi_state) = pl["v"], pl["changes"], pl["gi"]
    if not changes and not gi_state:
        print("변경 없음")
        return 0
    if gi_state:
        print(f"\n=== .gitignore: 키트 블록 {gi_state}")
        if not a.summary:
            sys.stdout.writelines(difflib.unified_diff(gi_cur.splitlines(True), gi_new.splitlines(True),
                                                       fromfile="현재/.gitignore", tofile="적용 후/.gitignore"))
    for dst, state, cur, new, merged, e in changes:
        print(f"\n=== {dst}: {state}")
        if new is not None and not a.summary:
            show = merged if merged is not None and state.startswith("자동 병합") else new
            diff = difflib.unified_diff((cur or "").splitlines(True), show.splitlines(True),
                                        fromfile=f"현재/{dst}", tofile=f"적용 후/{dst}")
            sys.stdout.writelines(diff)
    if not a.apply:
        print("\n(미리보기: 적용하려면 사용자 확인 뒤 --apply. 자동 병합은 그대로 쓰고, 충돌·키트 밖 파일·seed는 <파일>.kit-new로 쓴다."
              " 키트 판으로 덮어쓰려면 --overwrite-conflicts)")
        print("(적용 직전에 매니저에게 알린다: 적용이 끝날 때까지 기록 커밋을 미루거나 경로를 지정해 담게 한다 — 키트 변경이 엉뚱한 커밋에 섞이지 않게)")
        return 0
    # 도는 advance·gate·launch가 있으면 끝나기를 기다린다: 도는 도중에 도구가 바뀌면 옛 판과 새 판이 섞이고, bash가 읽던 스크립트가 바뀌면
    # 통과한 시험이 엉뚱한 종료 코드로 끝난다(현장: 585 passed · rc 2 → 헛보완). 기다리는 동안 새로 시작하는 도구는 이 업그레이드를 보고 물러난다
    lk = None if a.no_lock else upgrade_lock(target, a.wait)
    try:
        touched = write_upgrade(target, pl, a.overwrite_conflicts)
        remember_source(target)
        harness_apply(target)
        if "mode" not in (pl["cfg"].get("update") or {}):
            print("  자동 업데이트: 새 판을 알리기만 한다(kit.yaml에 update.mode가 없다). 스스로 적용하게 하려면: python3 orchestration/tools/kit_update.py --mode auto")
        print(f"적용 완료. .kit-new가 있으면 합친 뒤 지우고, 매니저에게 커밋을 지시한다: '[L0] orchestration kit v{v['KIT_VERSION']} upgrade'")
        print("매니저 커밋은 키트가 바꾼 경로만 담는다(그사이 매니저 기록 변경이 섞이지 않게, 키트 변경이 기록 커밋에 섞이지 않게):")
        print("  git add -- " + " ".join(shlex.quote(x) for x in sorted(set(touched))))
        print(f"  git commit -m '[L0] orchestration kit v{v['KIT_VERSION']} upgrade'")
    finally:
        upgrade_unlock(lk)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="orca-orchestration-kit 설치·운영 도우미")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="키트 파일 설치")
    pi.add_argument("--target", default=".")
    pi.add_argument("--answers", help="답변 YAML (name, slug, modules, review_preset, run, remote, profile, ...)")
    pi.add_argument("--name"), pi.add_argument("--slug")
    pi.add_argument("--modules", help="'키:이름:약칭,…' 예: 'api:API 서버:API,web:웹 UI:WEB'")
    pi.add_argument("--review-preset", dest="review_preset", help="none | defense | product")
    g = pi.add_mutually_exclusive_group()
    g.add_argument("--run", dest="run", action="store_true", default=None, help="실행 격리 모듈 설치")
    g.add_argument("--no-run", dest="run", action="store_false")
    pi.add_argument("--remote", help="원격 실행 머신 user@host (없으면 빈 값)")
    pi.add_argument("--profile", help="실행 격리 프로필 (예: ros2)")
    pi.add_argument("--build-cmd", dest="build_cmd"), pi.add_argument("--test-cmd", dest="test_cmd")
    pi.add_argument("--test-slots", dest="test_slots", type=int, help="전체 시험 동시 수(kit.yaml slots.test). 기본: 이 기계 코어·메모리로 제안")
    pi.add_argument("--image"), pi.add_argument("--restricted", help="배포 제한 파일 패턴 (쉼표). 기본 '*.pdf,.orca/'")
    pi.add_argument("--summary"), pi.add_argument("--commit-email", dest="commit_email")
    pi.add_argument("--team-name", dest="team_name"), pi.add_argument("--main-branch", dest="main_branch")
    pi.add_argument("--git-remote", dest="git_remote",
                    help="브랜치를 올릴 git 원격 (기본 origin). 빈 값('')이면 로컬 전용 운영(원격 push가 배포를 일으키는 저장소)")
    pi.add_argument("--protected", help="원격 push에 승인이 필요한 브랜치 (쉼표, 예: main)")
    pi.add_argument("--gate-push", dest="gate_push", choices=["ask", "auto"],
                    help="보호 브랜치 push: ask(기본, 관문마다 사용자 승인) | auto(관문 통과·시험 실패 0·제한 0건이면 매니저가 올리고 보고만 — 비공개 원격일 때)")
    pi.add_argument("--update-mode", dest="update_mode", choices=["auto", "notify", "off"],
                    help="키트 새 판: auto(기본, 조용할 때 스스로 적용하고 로컬에 커밋) | notify(알리기만) | off")
    pi.add_argument("--agents", help="모델 자동 라우팅에 쓸 구독(Orca 에이전트 ID, 쉼표: claude,codex,antigravity,grok). 기본: 설치된 CLI")
    pi.add_argument("--date", help="설치일 YYYY-MM-DD (기본 오늘)")
    pi.add_argument("--force", action="store_true"), pi.add_argument("--dry-run", action="store_true")
    pb = sub.add_parser("bootstrap", help="Orca 단계 실행")
    pb.add_argument("--target", default=".")
    pb.add_argument("--step", required=True, choices=["master-run", "manager", "swap", "abandon", "attach", "hooks", "dashboard"],
                    help="한 단계씩 실행한다. manager 뒤에는 매니저 기동 보고를 받은 다음 abandon")
    pb.add_argument("--dispatch", help="abandon 대상 dispatch (기본 kit.yaml orca.manager_dispatch)")
    pb.add_argument("--work-run", dest="work_run", help="매니저가 보고한 작업 Run ID (abandon 때 kit.yaml에 기록)")
    pb.add_argument("--force", action="store_true"), pb.add_argument("--dry-run", action="store_true")
    pb.add_argument("--handover", action="store_true", help="manager: 매니저 교체(작업 Run은 그대로 인수, 앞 매니저 터미널을 닫고 인계 메모를 읽게 한다)")
    pb.add_argument("--memo", help="manager --handover·swap: 인계 메모 경로(기본 orchestration/state/handoff/manager*.md 가운데 가장 최근 것)")
    pb.add_argument("--wait", type=int, default=240, help="swap: 새 매니저의 기동 보고를 기다리는 최대 초(기본 240). 넘기면 rc 3 — 보고가 온 뒤 --step abandon. 앞 매니저 터미널을 닫지 못했으면 rc 5(닫을 명령을 보인다)")
    pb.add_argument("--persist", action="store_true", help="dashboard: systemd user 서비스로 상시 기동(재부팅·로그아웃 뒤에도)")
    pb.add_argument("--tailnet", action="store_true", help="dashboard: tailscale serve로 tailnet 안에서만 공개(빈 HTTPS 포트, Funnel 아님)")
    pb.add_argument("--stop", action="store_true", help="dashboard: 띄운 서버를 내린다(PID 파일·systemd 유닛, --tailnet이면 공개도)")
    ps = sub.add_parser("status", help="현황 요약")
    ps.add_argument("--target", default="."), ps.add_argument("--limit", type=int, default=10)
    ps.add_argument("--no-orca", action="store_true"), ps.add_argument("--stall", action="store_true", help="정지 점검만")
    ps.add_argument("--warnings", action="store_true", help="DAG 경고 목록")
    pu = sub.add_parser("upgrade", help="키트 새 버전 반영 (diff → 확인 → --apply)")
    pu.add_argument("--target", default=".")
    pu.add_argument("--apply", action="store_true"), pu.add_argument("--include-seed", action="store_true", help="seed 파일 diff도 본다(적용은 .kit-new로만)")
    pu.add_argument("--wait", type=int, default=300, help="--apply: 도는 키트 도구(advance·gate·launch)가 끝나기를 기다릴 최대 초(기본 300). 넘으면 적용하지 않는다")
    pu.add_argument("--no-lock", dest="no_lock", action="store_true", help="--apply: 도는 도구를 기다리지 않고 바로 적용한다(권하지 않는다)")
    pu.add_argument("--auto", action="store_true", help="묻지 않고 적용한다: 합칠 파일이 없고 도는 작업이 없을 때만. 점검이 떨어지면 되돌리고, 통과하면 로컬에 커밋한다(tools/kit_update.py가 부른다)")
    pu.add_argument("--busy-ok", dest="busy_ok", action="store_true", help="--auto: 도는 작업이 있어도 적용한다(도는 도구는 기다린다)")
    pu.add_argument("--dry-run", dest="dry_run", action="store_true", help="--auto: 적용할 수 있는지만 본다")
    pu.add_argument("--overwrite-conflicts", action="store_true"), pu.add_argument("--summary", action="store_true",
                                                                                   help="diff 없이 목록만")
    pt = sub.add_parser("setup", help="역할별 모델·effort 설정(기획·구현·검토·판단). 인자 없이 부르면 지금 값을 보인다",
                        epilog="나머지 인자는 대상의 orchestration/tools/setup.py로 넘긴다: --set 역할.항목=값 · --reset [역할] · -i · --json · --dry-run")
    targets = pt.add_mutually_exclusive_group()
    targets.add_argument("--target", default=".")
    targets.add_argument("--repo", dest="target", help=argparse.SUPPRESS)
    sub.add_parser("hosts", add_help=False, help="호스트 대장과 배치(list · place · dupes · card · probe). 나머지 인자는 tools/hosts.py로 넘긴다")
    raw = list(argv) if argv is not None else sys.argv[1:]
    if raw[:1] == ["hosts"]:   # 프로젝트 밖에서 도는 명령: 인자를 그대로 넘긴다
        return subprocess.run([sys.executable, str(KIT_ROOT / "tools/hosts.py"), *raw[1:]]).returncode
    a, rest = ap.parse_known_args(argv)
    if a.cmd == "setup":
        return cmd_setup(a, rest)
    if rest:
        ap.error("알 수 없는 인자: " + " ".join(rest))
    return {"init": cmd_init, "bootstrap": cmd_bootstrap, "status": cmd_status, "upgrade": cmd_upgrade}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
