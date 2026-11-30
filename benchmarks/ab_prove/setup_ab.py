#!/usr/bin/env python3
"""A/B 벤치마크 환경 대칭 생성기 (Arm A: 단독 세션 vs Arm B: orca-orchestration-kit v0.16.0).

동일한 시드 코드와 동일한 10개 작업 명세(보장 목록·반례 조건·쓰기 범위)로부터:
  - <workdir>/arm-a : 단독 최고 모델 세션용 저장소 (int/app 브랜치 + SINGLE_SESSION_SPEC.md)
  - <workdir>/arm-b : orca-orchestration-kit v0.16.0 설치 저장소 (main 체크아웃 + int/app 브랜치 + tasks.yaml + drive/auto_gate 설정)
을 생성하고, 선택적으로 Orca에 저장소를 등록해 repo ID를 kit.yaml에 기록한다.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
KIT_ROOT = HERE.parents[1]
sys.path.insert(0, str(KIT_ROOT / "tools"))
sys.path.insert(0, str(HERE))

import kitlib  # noqa: E402
import validate_dag  # noqa: E402
from seed_project import TASKS, write_seed_tree  # noqa: E402


def git(cwd: Path, *args: str) -> str:
    env = dict(os.environ)
    env.setdefault("GIT_AUTHOR_NAME", "bench")
    env.setdefault("GIT_AUTHOR_EMAIL", "bench@eventledger.invalid")
    env.setdefault("GIT_COMMITTER_NAME", "bench")
    env.setdefault("GIT_COMMITTER_EMAIL", "bench@eventledger.invalid")
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, check=True)
    return p.stdout.strip()


def render_single_session_spec(tasks: list[dict], orca_cli: str) -> str:
    """Arm A 단독 세션이 받을 통합 명세서 (Arm B의 10개 작업 명세와 단어 단위까지 동일한 요구·보장·반례 제공)."""
    parts = [
        "# EventLedger 전체 구현 명세 (단독 세션 기준선: T-01 ~ T-10)",
        "",
        "당신은 이 저장소(`int/app` 브랜치)에서 아래 **10개 작업(`T-01` ~ `T-10`)** 을 모두 구현하고 검증하는 단독 개발 세션이다.",
        "",
        "## 공통 규칙 (공정 비교 기준)",
        "- 수정 금지 계약: `contracts/types.py`의 데이터클래스 서명과 필드 이름은 바꾸지 않는다.",
        "- 공용 플러그인 레지스트리(`eventledger/plugins.py`): 가운데 공용 헬퍼는 유지하고, Section A(`INGEST_NORMALIZERS`)에는 `T-05`를, Section B(`ALERT_SINKS`)에는 `T-08`을 각각 등록한다.",
        "- 각 작업마다 지정된 구현 파일과 단위시험 파일(`tests/test_tXX_*.py`) 및 작업 증적 보고서(`docs/06_evidence/<ID>/report.md`, 양식: `docs/06_evidence/TEMPLATE.md`, 항목별 시험 이름 매핑 포함)를 모두 작성하고, **작업 하나가 끝날 때마다 `[T-XX] <요약>` 형식으로 git commit** 해 진행 시각을 남긴다(Arm B 워커와 100% 동일한 산출물 요건).",
        "- 각 작업의 **보장하는 것**과 **반례·경계 시험** 항목을 모두 단위시험으로 입증한다.",
        "- 외부 패키지 설치 없이 Python 3 표준 라이브러리만 사용한다.",
        "- 10개 작업을 모두 마친 뒤 `scripts/dev/build.sh`, `scripts/dev/test.sh`, `python3 scripts/dev/evidence_lint.py docs/06_evidence`를 실행해 전체 통과와 깨끗한 `git status`(추적 안 된 임시 파일·미커밋 변경 없음)를 확인한다.",
        "- 모든 작업과 검증이 끝나면 프롬프트 서두(preamble)의 안내대로 `worker_done` (`--outcome succeeded`, 본문 첫 줄 `결과: 통과`)으로 완료 보고하고 턴을 종료한다.",
        "",
        "---",
        "",
    ]
    for idx, t in enumerate(tasks, 1):
        deps = ", ".join(t["deps"]) if t["deps"] else "없음"
        scope = ", ".join(f"`{p}`" for p in t["write_scope"])
        parts.append(f"## {idx}. [{t['id']}] {t['title']} (선행: {deps})")
        parts.append(f"- **쓰기 대상 파일**: {scope}")
        parts.append(f"- **완료 조건**: {t['acceptance']}")
        parts.append("")
        parts.append("### 보장하는 것")
        for g in t["guarantees"]:
            parts.append(f"- {g}")
        parts.append("")
        parts.append("### 반례·경계 시험 (반드시 시험으로 입증)")
        for ce in t["counterexamples"]:
            parts.append(f"- {ce}")
        parts.append("")
        parts.append("### 범위 밖")
        for oos in t["out_of_scope"]:
            parts.append(f"- {oos}")
        parts.append("")
    parts.append("Placement: this machine (local), benchmark Arm A single-session baseline.")
    return "\n".join(parts) + "\n"


def trust_for_grok(path: Path) -> bool:
    """벤치 저장소를 Grok의 신뢰 폴더 목록(~/.grok/trusted_folders.toml)에 넣는다. 새 저장소에서 Grok 워커가 작업 폴더 신뢰 확인 창에
    멈추지 않게(v0.18.4 벤치에서 T-02가 10분 서 있었다). 신뢰는 저장소 루트 기준이라 워크트리의 워커에도 통한다. Grok이 없으면 아무것도 안 한다."""
    store = Path.home() / ".grok" / "trusted_folders.toml"
    if not store.parent.is_dir():
        return False
    key = f'[folders."{path.resolve()}"]'
    old = store.read_text(encoding="utf-8") if store.is_file() else ""
    if key in old:
        return True
    import time
    with open(store, "a", encoding="utf-8") as f:
        f.write(("" if not old or old.endswith("\n") else "\n") + f"\n{key}\ntrusted = true\ndecided_at = {int(time.time())}\n")
    return True


def setup_ab(workdir: Path, register_orca: bool = False, master_run: str = "", max_running: int = 4, agents: str = "") -> dict:
    workdir = workdir.resolve()
    if workdir.exists() and any(workdir.iterdir()):
        raise SystemExit(f"오류: 대상 폴더가 비어 있지 않다: {workdir}")
    workdir.mkdir(parents=True, exist_ok=True)

    # 1) 공통 시드 저장소 생성 → arm-a, arm-b에 동일 해시로 복제
    seed_repo = workdir / "_seed"
    seed_repo.mkdir()
    git(seed_repo, "init", "-q", "-b", "main")
    write_seed_tree(seed_repo)
    git(seed_repo, "add", "-A")
    git(seed_repo, "commit", "-qm", "[seed] EventLedger base contracts and skeletons")
    seed_sha = git(seed_repo, "rev-parse", "HEAD")

    arm_a = workdir / "arm-a"
    arm_b = workdir / "arm-b"
    subprocess.run(["git", "clone", "-q", str(seed_repo), str(arm_a)], check=True)
    subprocess.run(["git", "clone", "-q", str(seed_repo), str(arm_b)], check=True)
    git(arm_a, "remote", "remove", "origin")
    git(arm_b, "remote", "remove", "origin")
    for repo in (arm_a, arm_b):
        git(repo, "config", "user.name", "bench")
        git(repo, "config", "user.email", "bench@eventledger.invalid")

    orca_cli = kitlib.orca_cli()

    # 2) Arm A 설정: int/app 브랜치 체크아웃 + 통합 명세 파일 및 동일한 증적 양식/린터 배치
    git(arm_a, "checkout", "-q", "-b", "int/app", "main")
    (arm_a / "docs/06_evidence").mkdir(parents=True, exist_ok=True)
    (arm_a / "docs/06_evidence/TEMPLATE.md").write_text(
        (KIT_ROOT / "templates/orchestration/templates/evidence.md").read_text(encoding="utf-8"), encoding="utf-8"
    )
    import shutil
    shutil.copy2(KIT_ROOT / "tools/kitlib.py", arm_a / "scripts/dev/kitlib.py")
    shutil.copy2(KIT_ROOT / "tools/evidence_lint.py", arm_a / "scripts/dev/evidence_lint.py")
    spec_a = arm_a / "SINGLE_SESSION_SPEC.md"
    spec_a.write_text(render_single_session_spec(TASKS, orca_cli), encoding="utf-8")
    git(arm_a, "add", "-A")
    git(arm_a, "commit", "-qm", "[bench] add SINGLE_SESSION_SPEC.md and evidence template")

    # 3) Arm B 설정: orca-orchestration-kit v0.16.0 설치 + 10개 작업 DAG + drive/auto_gate 활성화
    kit_py = KIT_ROOT / "skills/orca-orchestration-kit/scripts/kit.py"
    subprocess.run(
        [
            sys.executable, str(kit_py), "init",
            "--target", str(arm_b),
            "--name", "EventLedger",
            "--slug", "eventledger",
            "--modules", "app:EventLedger 엔진:APP",
            "--review-preset", "none",
            "--git-remote", "",
            "--build-cmd", "scripts/dev/build.sh",
            "--test-cmd", "scripts/dev/test.sh",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    # 시드 README 보존 (kit init은 비어 있지 않은 README를 덮어쓰지 않거나 유지함)
    (arm_b / "README.md").write_text((seed_repo / "README.md").read_text(encoding="utf-8"), encoding="utf-8")

    # tasks.yaml 작성
    tasks_doc = {
        "defaults": {"stage": "①", "evidence": "docs/06_evidence/{id}/report.md"},
        "runtime": {"remote": False, "sim": False},
        "tasks": copy.deepcopy(TASKS),
    }
    tasks_path = arm_b / "orchestration/tasks.yaml"
    tasks_path.write_text(yaml.safe_dump(tasks_doc, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")

    # kit.yaml 조정: drive + auto_gate + local-only
    kit_cfg_path = arm_b / "orchestration/kit.yaml"
    kcfg = yaml.safe_load(kit_cfg_path.read_text(encoding="utf-8"))
    kcfg["project"]["git_remote"] = ""
    kcfg["project"]["build_cmd"] = "scripts/dev/build.sh"
    kcfg["project"]["test_cmd"] = "scripts/dev/test.sh"
    kcfg["orca"]["master_run"] = master_run
    kcfg["orca"]["work_run"] = ""
    kcfg["orca"]["repo"] = ""
    kcfg["flow"] = {
        "auto_review": False,
        "auto_retry": True,
        "auto_gate": True,
        "auto_trust": ["grok"],   # 벤치 저장소는 우리가 만든 것이라 신뢰 등록을 켠다(v0.18.5 키트 경로도 같이 탄다)
        "max_age_hours": 24,
        "gate": {"smoke_cmd": "", "timeout_s": 300, "scope": "warn", "evidence": True},
    }
    kcfg["drive"] = {
        "auto_launch": True,
        "max_running": max_running,
        "tick_s": 20,
        "reconcile": True,
        "watch_s": 120,
        "commit": True,
        "exit_when_done": True,
        "judge": {"agent": "claude", "model": "opus", "effort": "high"},
    }

    # models.yaml 조정: v0.16 기본 다중 구독 라우팅 + CLI 업데이트 비활성(벤치 시간 왜곡 방지)
    models_path = arm_b / "orchestration/models.yaml"
    mcfg = yaml.safe_load(models_path.read_text(encoding="utf-8"))
    mcfg["routing"]["auto_update"] = "off"
    if agents.strip():
        mcfg["routing"]["agents"] = [x.strip() for x in agents.split(",") if x.strip()]

    repo_ids = {"arm_a": "", "arm_b": ""}
    if register_orca:
        for key, path in (("arm_a", arm_a), ("arm_b", arm_b)):
            p = subprocess.run([orca_cli, "repo", "add", "--environment", "local", "--path", str(path), "--json"],
                               capture_output=True, text=True, check=True)
            d = json.loads(p.stdout)
            rid = ((d.get("result") or {}).get("repo") or {}).get("id") or (d.get("result") or {}).get("id") or ""
            if not rid:
                # fallback: repo list match by path
                lp = subprocess.run([orca_cli, "repo", "list", "--environment", "local", "--json"],
                                    capture_output=True, text=True, check=True)
                for r in ((json.loads(lp.stdout).get("result") or {}).get("repos") or []):
                    if Path(r.get("path") or "").resolve() == path.resolve():
                        rid = r.get("id") or ""
                        break
            repo_ids[key] = f"id:{rid}" if rid and not str(rid).startswith("id:") else str(rid)
        kcfg["orca"]["repo"] = repo_ids["arm_b"]

    kit_cfg_path.write_text(yaml.safe_dump(kcfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    models_path.write_text(yaml.safe_dump(mcfg, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # kit.yaml에 work_run: "" 정규식 치환이 동작하도록 형식 보장 확인 (drive.py --create-run 호환)
    ktxt = kit_cfg_path.read_text(encoding="utf-8")
    if '  work_run: ""' not in ktxt:
        ktxt = ktxt.replace("  work_run: ''", '  work_run: ""')
        kit_cfg_path.write_text(ktxt, encoding="utf-8")

    # DAG 검증 (오류 0 보장; 경고는 T-05 ↔ T-08의 의도된 공용 plugins.py 겹침 1건만 있어야 함)
    vres = validate_dag.validate(tasks_path.read_text(encoding="utf-8"), kcfg)
    if vres["errors"]:
        raise SystemExit(f"Arm B DAG 오류: {vres['errors']}")

    git(arm_b, "add", "-A")
    git(arm_b, "commit", "-qm", "[L0] init orca-orchestration-kit v0.16.0 benchmark")
    git(arm_b, "branch", "int/app", "main")

    grok_trusted = trust_for_grok(arm_b) if register_orca else False   # 실제로 돌릴 때만(Orca 등록과 같이)

    meta = {
        "workdir": str(workdir),
        "seed_commit": seed_sha,
        "arm_a": str(arm_a),
        "arm_b": str(arm_b),
        "orca_repos": repo_ids,
        "dag_warnings": vres["warnings"],
        "tasks": len(TASKS),
        "grok_trusted": grok_trusted,
    }
    (workdir / "bench_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="EventLedger A/B 벤치마크 환경 생성")
    ap.add_argument("--dir", required=True, help="생성할 벤치마크 루트 디렉터리(비어 있어야 함)")
    ap.add_argument("--register-orca", action="store_true", help="Orca에 arm-a, arm-b 저장소를 등록하고 repo ID 설정")
    ap.add_argument("--master-run", default="", help="Arm B drive.py가 완료 알림을 보낼 코디네이터 Run ID")
    ap.add_argument("--max-running", type=int, default=4, help="Arm B 동시 실행 워커 상한 (기본 4)")
    ap.add_argument("--agents", default="", help="Arm B routing.agents 덮어쓰기 (예: claude,codex,antigravity)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    meta = setup_ab(Path(a.dir), register_orca=a.register_orca, master_run=a.master_run, max_running=a.max_running, agents=a.agents)
    if a.json:
        print(json.dumps(meta, ensure_ascii=False, indent=2))
    else:
        print(f"생성 완료: {meta['workdir']}")
        print(f"  시드 커밋: {meta['seed_commit'][:10]} · 작업 {meta['tasks']}개")
        print(f"  Arm A (단독 세션): {meta['arm_a']}")
        print(f"  Arm B (v0.16 키트): {meta['arm_b']} (Orca repo: {meta['orca_repos']['arm_b'] or '미등록'})")
        if meta["dag_warnings"]:
            print(f"  DAG 사전 경고({len(meta['dag_warnings'])}건): {meta['dag_warnings'][0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
