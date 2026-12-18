#!/usr/bin/env python3
"""tasks.yaml 항목을 명세 템플릿으로 렌더링해 specs/<ID>.md로 저장한다.

템플릿: orchestration/templates/<작업의 spec_template 또는 kit.yaml spec_templates[layer] 또는 default>
  - 작업마다 spec_template: review-spec.md 처럼 주면 그것이 우선한다(검토 작업 등).
  - 자리표시자: {id} {title} {layer} {module} {module_name} {reqs} {branch} {base} {write_scope}
               {acceptance} {perf_line} {deps_block} {env_block} {evidence} {evidence_dir}
               {stage} {rtm} {tbd} {main_branch} {project} {target}(검토 대상, 없으면 '-')
               {push}(작업 브랜치 올리기 명령) {sync_base}(기준 브랜치 따라가기 명령) {ref}(원격 브랜치 접두, 로컬 전용이면 빈 값)
               그 밖에 작업 항목의 문자열 필드도 {필드명}으로 쓸 수 있다.
  - 알려진 이름만 바꾸고 나머지 중괄호는 그대로 둔다(코드 예시가 깨지지 않는다).
프로젝트 덧붙임: templates/<템플릿 이름>.local.md(예: worker-spec.local.md)가 있으면 렌더링해 명세의 '## 종료' 앞에 넣는다.
  키트 템플릿(managed)을 고치지 않고 프로젝트 규칙을 더하는 곳이다. upgrade가 충돌하지 않는다.
실행 환경 블록: orchestration/templates/blocks/
  - _always.md는 항상 넣는다.
  - 작업의 env: [이름, ...] 마다 <이름>.md를 넣는다. tasks.yaml runtime.<이름>이 false이고
    <이름>.pending.md가 있으면 그것을 넣는다('모의로 먼저, 실제로 다시').
인계 사항: tasks.yaml의 notes(task_status.py --note)는 '인계 사항' 절로 들어간다. specs/<ID>.extra.md가 있으면 명세 끝에 붙인다(--no-extra로 끔).

사용:
  python3 orchestration/tools/render_spec.py <ID> [ID ...]
  python3 orchestration/tools/render_spec.py --ready         # 투입 가능한 작업 전부(게이트 제외)
  python3 orchestration/tools/render_spec.py --list-ready    # 렌더링 없이 ID만 출력
  python3 orchestration/tools/render_spec.py <ID> --review [--suffix r2]        # <ID>를 검토하는 명세 → specs/<ID>.review[-r2].md
  python3 orchestration/tools/render_spec.py <ID> --retry <지적.md> --suffix r1  # req/<ID>에서 남은 지적 수정 → specs/<ID>.retry-r1.md
옵션:
  --stdout  파일 대신 표준출력      --out-dir DIR  저장 폴더 (기본: kit.yaml paths.specs)
  --repo / --config / --tasks / --templates  경로 지정
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

LAYER_NAME = {"L0": "L0 공통 기반", "L1": "L1 모듈 통합", "L2": "L2 요구사항"}
PLACEHOLDER = re.compile(r"(?<!\{)\{([a-z_][a-z0-9_]*)\}(?!\})")


def fill(text, vals):
    return PLACEHOLDER.sub(lambda m: str(vals[m.group(1)]) if m.group(1) in vals else m.group(0), text)


def ready_ids(tasks, cfg=None):
    """투입 가능한 작업 ID(보관 작업 제외, 게이트 제외). L1은 flow.l1_launch에 따른다(기본 gate: 선행이 모두 merged일 때)."""
    cfg = cfg or {}
    return [str(t["id"]) for t in tasks.values() if not t.get("_archived") and kitlib.is_ready(t, tasks, cfg)]


def git_cmds(cfg, branch, base):
    rem = kitlib.git_remote(cfg)
    if rem:
        return {"ref": f"{rem}/",
                "push": f"git push {rem} HEAD:{branch}",
                "sync_base": f'git fetch {rem} && git merge {rem}/{base} -m "[G] Sync {base}"'}
    return {"ref": "",
            "push": f"git push . HEAD:{branch}",
            "sync_base": f'git merge {base} -m "[G] Sync {base}"'}


def env_block(t, runtime, blocks_dir, vals, warn):
    parts = []
    always = blocks_dir / "_always.md"
    if always.is_file():
        parts.append(always.read_text(encoding="utf-8").rstrip())
    for name in kitlib.as_list(t.get("env")):
        f = blocks_dir / f"{name}.md"
        pend = blocks_dir / f"{name}.pending.md"
        if runtime.get(name) is False and pend.is_file():
            f = pend
        if not f.is_file():
            warn(f"{t['id']}: env 블록 {name}.md 없음 ({blocks_dir})")
            continue
        parts.append(f.read_text(encoding="utf-8").rstrip())
    return fill("\n".join(parts), vals) if parts else "- 특별한 실행 환경 요구 없음"


def insert_before_end(text, block):
    """'## 종료' 절 앞에 넣는다. 없으면 끝에 붙인다."""
    m = re.search(r"^## 종료", text, flags=re.M)
    if not m:
        return text.rstrip() + "\n\n" + block.rstrip() + "\n"
    return text[:m.start()] + block.rstrip() + "\n\n" + text[m.start():]


def no_build(t):
    """작업 항목의 build: none|false — 프로젝트 빌드·시험 골격 이전 단계."""
    v = t.get("build")
    return v is False or (isinstance(v, str) and v.strip().lower() in ("none", "no", "false", "off"))


def render(t, tasks, cfg, runtime, tpl_dir, warn, template=None):
    deps = kitlib.as_list(t.get("deps"))
    if deps:
        deps_block = "\n".join(
            f"- `{d}` {tasks.get(d, {}).get('title', '(없는 작업)')} (status: {tasks.get(d, {}).get('status', '?')})"
            for d in deps)
        deps_block += "\n- merged인 선행 작업은 기준 브랜치에 들어 있다. 선행 작업의 경로는 읽기만 한다."
    else:
        deps_block = "- 없음"
    mod = kitlib.task_module(t)
    mod_names = {str(m.get("key")): str(m.get("name", m.get("key"))) for m in (cfg.get("modules") or []) if isinstance(m, dict)}
    mod_names.setdefault("common", "공통")
    mod_names.setdefault("system", "체계")
    ev_pat = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    evidence = ev_pat.replace("{id}", str(t["id"]))
    stext = cfg.get("spec_text") or {}
    vals = {
        "id": t["id"], "title": t.get("title", ""),
        "layer": LAYER_NAME.get(str(t.get("layer")), t.get("layer", "")),
        "module": mod, "product": mod, "module_name": mod_names.get(mod, mod),
        "reqs": ", ".join(kitlib.as_list(t.get("reqs"))) or "-",
        "branch": t.get("branch", ""), "base": t.get("base", ""),
        "write_scope": "\n".join(f"- `{p}`" for p in kitlib.as_list(t.get("write_scope"))) or "- (없음)",
        "acceptance": " ".join(str(t.get("acceptance", "")).split()),
        "perf_line": stext.get("perf_line", "처리 지연 p50/p95를 계기별로 측정해 report.md 3절에 남긴다")
        if t.get("perf") else stext.get("no_perf_line", "처리 지연 측정은 필수가 아니다(해당 시 기록)"),
        "deps_block": deps_block,
        "evidence": evidence, "evidence_dir": PurePosixPath(evidence).parent.as_posix() + "/",
        "stage": t.get("stage", "①"),
        "rtm": kitlib.cfg_get(cfg, "paths.rtm", "docs/01_requirements/01_요구사항추적표_*.md"),
        "tbd": kitlib.cfg_get(cfg, "paths.tbd", "docs/01_requirements/02_TBD관리대장_*.md"),
        "main_branch": kitlib.cfg_get(cfg, "project.main_branch", "main"),
        "project": kitlib.cfg_get(cfg, "project.name", ""),
        "target": t.get("target", "-"),
        "first_line": first_line(cfg, review=(template == "review-spec.md")),
        # 프로젝트 빌드·시험 골격이 생기기 전의 작업(기획·계약·공통 라이브러리): 전체 빌드·시험 로그를 요구하면 워커가 투입 직후 ask로 멈춘다(현장)
        "build_note": ("\n   **이 작업은 프로젝트의 빌드·시험 골격이 생기기 전 단계다(`build: none`).** 전체 빌드·시험이 아직 돌 수 없으면 그 로그는 "
                       "요구하지 않는다: 자기 산출물을 검증하는 명령(스키마 검사·자기 폴더의 시험)의 로그를 남기고 보고서에 '전체 빌드·시험: 해당 없음"
                       "(골격 전)'으로 적는다. 이 일로 `ask`하지 않는다.") if no_build(t) else "",
    }
    vals.update(git_cmds(cfg, vals["branch"], vals["base"]))
    for k, v in t.items():   # 작업 항목의 다른 문자열 필드
        if isinstance(v, (str, int, float)) and k not in vals and not k.startswith("_"):
            vals[k] = v
    vals["env_block"] = env_block(t, runtime, tpl_dir / "blocks", vals, warn)
    vals["sim_block"] = vals["env_block"]   # 예전 템플릿 호환
    sel = cfg.get("spec_templates") or {}
    name = template or t.get("spec_template") or sel.get(str(t.get("layer")), sel.get("default", "worker-spec.md"))
    tpl = tpl_dir / name
    if not tpl.is_file():
        warn(f"{t['id']}: 명세 템플릿 {name} 없음 → worker-spec.md로 대신 렌더링 ({tpl_dir})")
        tpl = tpl_dir / "worker-spec.md"
    text = fill(tpl.read_text(encoding="utf-8"), vals)
    local = tpl.with_name(tpl.stem + ".local.md")
    if local.is_file():
        text = insert_before_end(text, fill(local.read_text(encoding="utf-8"), vals))
    return text


def rev_of(repo, ref):
    """참조의 커밋 해시(없으면 '')."""
    if not repo or not ref:
        return ""
    p = subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def review_task(t, cfg, suffix="", repo=None):
    """작업 t의 구현(작업 브랜치)을 검토하는 가상 작업. 보고서 브랜치는 메인 기준, 쓰기 범위는 검토 증적 폴더뿐.
    범위 확인은 워크트리가 갈라진 자리(로컬 메인과의 공통 조상)를 기준으로 한다: 확인을 원격 이름(origin/main)으로 하면, 보호 브랜치 push를
    미루는 저장소에서는 로컬에만 있는 커밋이 전부 '범위 밖 변경'으로 잡혀 검토 워커가 멈춘다(현장: 검토마다 질문 1회). scope_base는 로컬 메인이
    없는 곳(다른 장비의 워크트리)에서 쓸 대신 이름이다. 커밋 해시는 명세에 넣지 않는다 — 다시 만들 때마다 추적 파일이 바뀌어 작업 트리가 더러워진다."""
    rid = f"{t['id']}-RV" + (f"-{suffix}" if suffix else "")
    main = kitlib.cfg_get(cfg, "project.main_branch", "main")
    rem0 = kitlib.git_remote(cfg)
    ev_pat = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    ev_dir = PurePosixPath(ev_pat.replace("{id}", rid)).parent.as_posix() + "/"
    rem = kitlib.git_remote(cfg)
    target = f"{rem}/{t.get('branch')}" if rem else str(t.get("branch"))
    acc = " ".join(str(t.get("acceptance", "")).split())
    return {
        "id": rid, "title": f"{t['id']} 구현 검토 — {t.get('title', '')}", "layer": "L0",
        "module": kitlib.task_module(t), "reqs": t.get("reqs") or [], "branch": f"req/{rid}", "base": main,
        "deps": [], "write_scope": [ev_dir], "target": target, "status": "todo",
        "acceptance": f"검토 대상 작업 {t['id']}의 완료 판정을 실행으로 다시 확인한다: {acc} "
                      f"명세(orchestration/specs/{t['id']}.md)·쓰기 범위·시험 누락을 본다. 머지 차단 H는 실행 재현 반례만이다."
                      + (" 대상은 프로젝트의 빌드·시험 골격이 생기기 전 단계다(build: none): 전체 빌드·시험 로그가 없는 것은 지적하지 않고, "
                         "산출물을 검증한 명령의 로그가 있는지만 본다." if no_build(t) else ""),
        "env": t.get("env") or [],
        "scope_base": (f"{rem0}/" if rem0 else "") + str(main),
    }


def prior_review_section(t, cfg, repo, suffix, rows=None):
    """2회차부터: 앞 회차 보고서가 어디 있는지, 그 뒤에 들어온 보완 커밋 범위가 무엇인지 적는다(검토자가 찾느라 묻지 않게)."""
    if not suffix:
        return ""
    tid = str(t["id"])
    ev_pat = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md"))
    specs = repo / kitlib.cfg_get(cfg, "paths.specs", "orchestration/specs")
    prev = sorted((p.stem for p in specs.glob(f"{tid}.review*.md") if not p.name.endswith(".extra.md")
                   and p.stem != f"{tid}.review-{suffix}"), key=lambda s_: (len(s_), s_))
    if not prev:
        return ""
    rem = kitlib.git_remote(cfg)
    lines = []
    for st in prev:
        rid = f"{tid}-RV" + st[len(f"{tid}.review"):]
        ev = ev_pat.replace("{id}", rid)
        ref = next((r for r in ([f"{rem}/req/{rid}"] if rem else []) + [f"req/{rid}"] if rev_of(repo, r)), "")
        where = f"`git show {ref}:{ev}`" if ref else f"`{ev}`(브랜치 `req/{rid}`)"
        lines.append(f"- {rid}: {where}" + (f" · 그때 정리한 지적: `orchestration/state/advance/{rid}.report.md`"
                                            if (repo / "orchestration/state/advance" / f"{rid}.report.md").is_file() else ""))
    br = str(t.get("branch") or "")
    tip = next((r for r in ([f"{rem}/{br}"] if rem else []) + [br] if rev_of(repo, r)), "")
    last_rid = f"{tid}-RV" + prev[-1][len(f"{tid}.review"):]
    seen = ""
    for r in ([f"{rem}/req/{last_rid}"] if rem else []) + [f"req/{last_rid}"]:   # 앞 보고서 맨 위의 '대상 커밋 해시'
        p = subprocess.run(["git", "-C", str(repo), "show", f"{r}:{ev_pat.replace('{id}', last_rid)}"], capture_output=True, text=True)
        m = re.search(r"\b[0-9a-f]{7,40}\b", "\n".join(p.stdout.splitlines()[:15])) if p.returncode == 0 else None
        if m and rev_of(repo, m.group(0)):
            seen = m.group(0)
            break
    rng = (f"- 앞 회차가 본 커밋 `{seen[:12]}` 뒤의 보완: `git log --oneline {seen[:12]}..{tip}` · `git diff {seen[:12]}..{tip}`" if seen and tip
           else "- 앞 회차가 본 커밋은 그 보고서 맨 위에 있다. 그 뒤의 커밋(`git log <그 해시>..<대상>`)이 이번에 볼 보완이다")
    return ("## 앞 회차 (이번은 좁은 확인이다)\n지난 지적의 해소 여부부터 판정하고(해소 판정 표), 보완이 건드린 범위에서 새로 생긴 결함만 더 본다. "
            "처음부터 다시 검토하지 않는다. 해소 판정은 지적된 줄만 보지 말고 **그 지적의 이웃 경로**(같은 함수의 다른 분기, 같은 입력의 다른 순서·경계, "
            "같은 검사를 따로 구현한 다른 자리)까지 본다 — 보완 워커는 그것까지 고치게 돼 있다. 보완이 건드리지 않은 코드에서 새 계열을 찾았으면 "
            "지적 표에 '앞 회차 누락'으로 표시한다(차단 여부는 같은 기준이다. 1회차 전수 대조가 되고 있는지를 이 표시로 잰다).\n"
            + "\n".join(lines) + "\n" + rng + "\n")


def retry_section(t, notes_text, cfg):
    g = git_cmds(cfg, t.get("branch", ""), t.get("branch", ""))
    sync = git_cmds(cfg, t.get("branch", ""), t.get("base", ""))["sync_base"]
    return (f"## 재투입 (남은 지적 수정)\n"
            f"이 작업은 이미 구현돼 있다. 이 워크트리는 `{t.get('branch')}`에서 분기했다. **처음부터 다시 만들지 말고** 아래 지적을 모두 해소하라.\n"
            f"- 시작: `{sync}`로 기준을 따라간다.\n"
            f"- **지적된 줄만 고치지 않는다 — 같은 꼴의 이웃 경로를 스스로 찾아 함께 고친다.** 지적 하나는 그 결함의 표본이다. 지적마다 "
            f"(1) 같은 함수·모듈의 다른 분기, (2) 같은 입력의 다른 순서·되풀이·경계값, (3) 같은 검사를 따로 구현한 다른 자리(복사된 코드·다른 진입점)를 "
            f"찾아보고, 같은 결함이 있으면 같이 고치고 시험을 더한다. 지적 줄만 고치면 다음 검토가 바로 옆에서 같은 계열을 또 찾는다"
            f"(현장: 요구 9개 가운데 7개가 검토 3 ~ 4회).\n"
            f"- 끝: 빌드·전체 시험 통과 → `[{t['id']}] 남은 지적 수정` 커밋 → `{g['push']}` → `worker_done`(해소한 지적 / 못 한 지적과 이유). "
            f"**지적마다 살펴본 이웃 경로와 거기서 더 고친 것**은 증적 보고서 '이웃 경로' 절에 적는다(없었으면 '없음'과 본 범위).\n\n"
            f"### 지적\n{notes_text.rstrip()}\n")


def promise_section(t, review=False):
    """보장하는 것 / 범위 밖 / 반례·경계 시험(tasks.yaml guarantees·out_of_scope·counterexamples). 검토는 이 목록 안에서만 차단한다."""
    g = kitlib.as_list(t.get("guarantees"))
    o = kitlib.as_list(t.get("out_of_scope"))
    ce = kitlib.as_list(t.get("counterexamples"))
    lim = kitlib.as_list(t.get("limits"))
    if not g and not o and not ce and not lim:
        return ""
    if review:
        ce_note = " '반례·경계 시험' 항목도 보장 목록과 똑같이 시험 존재와 실행 통과를 확인한다." if ce else ""
        body = ("머지를 막는 H는 **아래 '보장하는 것' 항목을 깨는 실행 반례**만이다." + ce_note + " '범위 밖'이나 목록에 없는 약속의 반례는 "
                "'범위 밖'으로 적고 차단 사유로 삼지 않는다(정보로 남긴다).\n")
    else:
        body = ("이 작업이 지키는 약속은 아래 '보장하는 것'이 전부다. 항목마다 그것을 확인하는 시험을 두고, "
                "판정·차단·가림·폴트 항목은 **정상 입력에서 오탐하지 않는 반례 시험**을 함께 둔 뒤 `worker_done`에 '항목 → 시험 이름'을 적는다. "
                "'범위 밖'은 하지 않는다(필요해 보이면 `ask`). "
                "**입력을 막거나 가리는 보장(차단·격리·검증·필터)은 허용 목록으로 구현한다:** 받아들일 경로·구문·타입을 정해 두고 모르는 것은 기본으로 거부한다. "
                "막을 것을 나열하는 금지 목록은 검토가 우회 입력을 찾을 때마다 다시 막힌다.\n"
                "**구현하기 전에 반례 목록부터 쓴다.** 보장 항목마다 그것을 깨뜨릴 입력을 스스로 적는다 — 경계값(0·음수·상한·빈 값·아주 긴 값), "
                "순서(같은 입력의 다른 순서·되풀이·동시), 허용 목록 밖(모르는 키·타입·경로·인코딩), 실패 경로(중간에 끊김·부분 쓰기). "
                "그 목록을 시험으로 만든 뒤 구현하고, 증적 보고서 '반례 점검' 절에 '항목 → 깨뜨려 본 입력 → 시험 이름'으로 남긴다. "
                "검토자는 이 목록에 없는 반례를 찾는다: 여기서 걸러 낼수록 검토 회차가 준다(회차 하나는 워커 둘과 수십 분이다).\n")
    return ("## 보장하는 것 / 범위 밖 (닫힌 목록)\n"
            + body
            + ("\n### 보장하는 것\n" + "\n".join(f"- G{n}: {x}" for n, x in enumerate(g, 1)) + "\n" if g else "")
            + ("\n### 반례·경계 시험 (반드시 시험으로 입증)\n" + "\n".join(f"- {x}" for x in ce) + "\n" if ce else "")
            + ("\n### 범위 밖\n" + "\n".join(f"- {x}" for x in o) + "\n" if o else "")
            + ("\n### 알려진 한계 (결정으로 남긴 것)\n"
               + ("이미 알고 남기기로 한 것이다. 다시 찾아도 차단 사유(H)로 삼지 않고 '알려진 한계'로만 적는다.\n" if review
                  else "이번에 고치지 않는다(결정으로 남겼다). 보고의 남은 것에 그대로 적는다.\n")
               + "\n".join(f"- {x}" for x in lim) + "\n" if lim else ""))


def notes_section(t):
    """인계 사항(tasks.yaml notes: task_status.py --note로 적는다) — 손으로 쓰는 <ID>.extra.md를 대신한다. 구현·검토 명세에 함께 들어간다."""
    notes = [str(x) for x in kitlib.as_list(t.get("notes")) if str(x).strip()]
    if not notes:
        return ""
    return "## 인계 사항 (매니저)\n" + "\n".join(f"- {x}" for x in notes) + "\n"


FIRST_LINE = {
    ("en", "impl"): "`result: pass`, `result: partial` or `result: fail`",
    ("en", "review"): "`verdict: block · H <n> · M <n> · family: <name>[, <name>]` or `verdict: pass · H 0 · M <n>`",
    ("ko", "impl"): "`결과: 통과`, `결과: 부분`, `결과: 실패` 중 하나",
    ("ko", "review"): "`판정: 차단 · H <수> · M <수> · 계열: <이름>[, <이름>]` 또는 `판정: 통과 · H 0 · M <수>`",
}


def first_line(cfg, review=False):
    return FIRST_LINE[("en" if kitlib.agent_lang(cfg) == "en" else "ko", "review" if review else "impl")]


def report_section(t, cfg, kind, evidence):
    """보고 형식: 보고서 맨 위의 머리 칸(단일 요약) · 앵커 절 · worker_done 본문. 에이전트끼리 읽는 글이라 project.agent_lang(기본 en)으로 쓴다."""
    if not kitlib.header_on(cfg):
        return ""
    en = kitlib.agent_lang(cfg) == "en"
    review = kind == "review"
    rid = str(t["id"])
    verdicts = "pass | block" if review else "pass | partial | fail"
    sample = (f"  ```yaml\n  ---\n  kit_report: 1\n  id: {rid}\n  kind: {kind}\n  verdict: pass            # {verdicts}\n"
              + ("  target: <sha you reviewed>\n" if review else "  commit: <sha this report describes>\n")
              + ("  findings:                # every finding, H/M/L\n    - {id: H1, sev: H, family: <root cause>, at: \"path:line\", one: \"<what breaks, under 200 chars>\"}\n"
                 if review else "  findings: []\n")
              + "  guarantees:              # one per item of the guarantee list, in order: G1, G2 ...   met: yes | partial | no | na\n"
              "    - {id: G1, met: yes, by: <test name or file:line>}\n"
              + ("  prior: []                # round 2+: {id: H1, state: fixed | partial | open}\n" if review or kind == "retry" else "")
              + "  remaining: []            # left for someone else, one line each\n  evidence: {test_log: <path>}\n  ---\n  ```\n")
    fl = first_line(cfg, review)
    if en:
        return ("## Report format (read by agents, keep it terse)\n"
                f"- Put this YAML header at the very top of `{evidence}`. It is the only summary — do not write a second one. English, one line per item:\n"
                + sample +
                f"- Detail goes in the body under a heading that starts with the same id (`### H1 ...`, `### G2 ...`). The manager opens one item at a time "
                f"(`digest.py '{rid}#H1'`), never the whole report. The body may be in the project language.\n"
                "- `python3 orchestration/tools/evidence_lint.py` checks the header too; it must report 0.\n"
                f"- `worker_done` body: first line {fl}, then at most 8 short English lines (counts, paths, what the manager must do). No prose recap.\n")
    return ("## 보고 형식 (에이전트가 읽는다. 짧게)\n"
            f"- `{evidence}` 맨 위에 아래 YAML 머리 칸을 둔다. 요약은 이것 하나다(따로 한 번 더 쓰지 않는다). 키는 그대로, 항목마다 한 줄:\n"
            + sample +
            f"- 자세한 것은 본문에서 같은 ID로 시작하는 제목 아래에 쓴다(`### H1 ...`, `### G2 ...`). 매니저는 보고서를 통째로 읽지 않고 "
            f"항목 하나씩 연다(`digest.py '{rid}#H1'`).\n"
            "- `python3 orchestration/tools/evidence_lint.py`가 머리 칸도 검사한다. 0건이어야 한다.\n"
            f"- `worker_done` 본문: 첫 줄 {fl}, 그 아래 8줄 안쪽(수·경로·매니저가 할 일). 줄글 요약을 다시 쓰지 않는다.\n")


def checklist_items(repo, cfg):
    """프로젝트 핵심 약속 점검표(orchestration/checklist.md)의 '## 항목' 절 줄(- 로 시작, '- [예]' 제외)."""
    p = repo / kitlib.cfg_get(cfg, "paths.checklist", "orchestration/checklist.md")
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out, on = [], False
    for ln in lines:
        t = ln.strip()
        if t.startswith("#"):
            on = t.lstrip("#").strip() == "항목"
        elif on and t.startswith("- ") and not t.startswith("- [예]"):
            out.append(t[2:].strip())
    return out


def checklist_section(items, review=False):
    if not items:
        return ""
    head = ("## 핵심 약속 점검표 (먼저 본다)\n워커의 '항목 → 시험 이름' 목록부터 확인한다. 시험이 없거나 시험이 항목을 실제로 확인하지 않으면 그것이 첫 지적이다.\n"
            if review else
            "## 핵심 약속 점검표 (완료 보고 전에 스스로 확인)\n지난 검토들이 되풀이해 잡은 항목이다. 이 작업에 해당하는 항목마다 확인하는 시험을 두고, "
            "`worker_done`과 증적 보고서에 '항목 → 시험 이름(또는 해당 없음과 이유)'을 적는다.\n")
    return head + "\n".join(f"- {x}" for x in items) + "\n"


def handoff_section(t, notes_text, cfg, review=False):
    """한도 전환 이어받기: 앞 워커가 구독 한도로 멈춘 같은 워크트리에서 이어서 끝낸다(quota_switch.py가 부른다)."""
    b = t.get("branch", "")
    end = ("검토 명세의 끝 절차대로 보고서를 쓰고 `worker_done`"
           if review else f"원 명세의 끝 절차(빌드·전체 시험 → 커밋 → `{git_cmds(cfg, b, b)['push']}` → `worker_done`)")
    return (f"## 이어받기 (앞 워커가 구독 사용량 한도로 멈췄다)\n"
            f"이 워크트리에는 앞 워커의 진행분이 그대로 있다(커밋 + 커밋하지 않은 변경). **처음부터 다시 하지 말고** 이어서 끝내라.\n"
            f"- 시작: `git status`와 `git log --oneline -15`, 커밋하지 않은 변경의 `git diff`로 어디까지 했는지 본다. "
            f"아래 보존 브랜치는 멈춘 순간의 전체 스냅샷이다(작업 트리가 이상하면 그것과 비교한다. 그 브랜치에는 커밋하지 않는다).\n"
            f"- 앞 워커가 남긴 완료 조건 확인·시험 결과를 믿지 말고 다시 돌려 확인한다.\n"
            f"- 끝: {end}. 보고 첫머리에 `이어받기: 앞 워커 진행분 중 쓴 것 / 고친 것`을 한 줄로 적는다.\n\n"
            f"### 앞 워커\n{notes_text.rstrip()}\n")


def light_review_section(repo, cfg, t):
    """가벼운 작업(tools/light.py의 tool 등급, light.review: once)의 검토 범위 — 좁게, 한 번. 아니면 빈 문자열."""
    try:
        import approval
        import light
        rem = kitlib.git_remote(cfg)
        s, d = approval.tip(repo, rem, str(t.get("branch") or "")), approval.tip(repo, rem, str(t.get("base") or ""))
        r = light.classify(repo, cfg, t, d, s) if s and d else {"kind": None}
    except Exception:  # noqa: BLE001 — 판정을 못 하면 보통 검토
        return ""
    if r["kind"] != "tool" or light.skips_review(cfg, "tool"):
        return ""
    return ("## 가벼운 작업 검토(좁게, 한 번)\n"
            f"이 작업은 배포되지 않는 코드만 바꿨다({r['why']}). 이번 검토가 마지막이다: 차단하면 보완 한 번 뒤 다시 검토하지 않고 병합 관문으로 간다.\n"
            "- 막는 것(H)은 셋뿐이다. (1) 실패를 성공으로 보고한다: 오류·빈 결과·거부·시간 초과를 통과나 완료로 적는다. "
            "(2) 남의 자원을 건드린다: 외부 호스트·공용 포트·다른 프로젝트의 컨테이너·프로세스·파일을 멈추거나 지우거나 바꾼다, 정리 대상을 이 작업이 만든 이름으로 한정하지 않는다. "
            "(3) 보장 항목을 깨는 실행 반례.\n"
            "- 그 밖(품질·구조·문서·결과물의 보기 좋음)은 M·L로 '남은 이슈'에 적고 막지 않는다. 영상·음성 같은 결과물의 품질은 사람이 직접 보고 듣는다.\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="tasks.yaml → 작업 명세 렌더링")
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--ready", action="store_true")
    ap.add_argument("--list-ready", action="store_true")
    ap.add_argument("--review", action="store_true", help="작업의 구현을 검토하는 명세를 만든다")
    ap.add_argument("--retry", metavar="NOTES", help="남은 지적 파일: req/<ID>에서 수정하는 재투입 명세를 만든다")
    ap.add_argument("--handoff", metavar="NOTES", help="한도 전환 이어받기 메모: 멈춘 워커의 워크트리에서 이어서 끝내는 명세(--review와 같이 쓸 수 있다)")
    ap.add_argument("--suffix", default="", help="검토·재투입·이어받기 차수 이름 (예: r1, h1)")
    ap.add_argument("--stdout", action="store_true")
    ap.add_argument("--no-extra", action="store_true", help="specs/<ID>.extra.md를 붙이지 않는다")
    ap.add_argument("--repo"), ap.add_argument("--config"), ap.add_argument("--tasks")
    ap.add_argument("--templates", help="템플릿 폴더 (기본: kit.yaml paths.templates)")
    ap.add_argument("--out-dir", help="저장 폴더 (기본: kit.yaml paths.specs)")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    data, tasks = kitlib.all_tasks(repo, cfg, a.tasks)
    active = {str(t["id"]) for t in data.get("tasks") or [] if isinstance(t, dict) and t.get("id") is not None}
    for k, t in tasks.items():
        if k not in active:
            t["_archived"] = True
    runtime = data.get("runtime") or {}
    tpl_dir = Path(a.templates) if a.templates else repo / kitlib.cfg_get(cfg, "paths.templates", "orchestration/templates")
    out_dir = Path(a.out_dir) if a.out_dir else repo / kitlib.cfg_get(cfg, "paths.specs", "orchestration/specs")
    warn = lambda m: print(f"경고: {m}", file=sys.stderr)  # noqa: E731

    if a.list_ready:
        print("\n".join(ready_ids(tasks, cfg)))
        return 0
    if a.review and a.retry:
        print("--review와 --retry는 함께 쓸 수 없다", file=sys.stderr)
        return 2
    if a.retry and not a.suffix:
        print("--retry에는 --suffix(차수 이름, 예: r1)가 필요하다", file=sys.stderr)
        return 2
    if a.handoff and (a.retry or not a.suffix):
        print("--handoff에는 --suffix(예: h1)가 필요하고 --retry와 함께 쓰지 않는다(재투입의 지적은 이어받기 메모에 넣는다)", file=sys.stderr)
        return 2
    ids = ready_ids(tasks, cfg) if a.ready else a.ids
    if not ids:
        print("렌더링할 작업이 없다", file=sys.stderr)
        return 1
    for i in ids:
        if i not in tasks:
            print(f"알 수 없는 작업 ID: {i}", file=sys.stderr)
            return 1
        t = tasks[i]
        if a.review:
            rt = review_task(t, cfg, a.suffix, repo)
            text = render(rt, tasks, cfg, runtime, tpl_dir, warn, template="review-spec.md")
            stem = f"{i}.review" + (f"-{a.suffix}" if a.suffix else "")
            prior = prior_review_section(t, cfg, repo, a.suffix)
            if prior:
                text = insert_before_end(text, prior)
            if a.handoff:
                text = insert_before_end(text, handoff_section(t, Path(a.handoff).read_text(encoding="utf-8"), cfg, review=True))
        else:
            text = render(t, tasks, cfg, runtime, tpl_dir, warn)
            stem = i
            if a.retry:
                text = insert_before_end(text, retry_section(t, Path(a.retry).read_text(encoding="utf-8"), cfg))
                stem = f"{i}.retry-{a.suffix}"
            elif a.handoff:
                text = insert_before_end(text, handoff_section(t, Path(a.handoff).read_text(encoding="utf-8"), cfg))
                stem = f"{i}.handoff-{a.suffix}"
        kind = "review" if a.review else ("retry" if a.retry else ("integration" if str(t.get("layer")) == "L1" else "impl"))
        ev_id = str(review_task(t, cfg, a.suffix, repo)["id"]) if a.review else str(t["id"])
        ev_path = str(kitlib.cfg_get(cfg, "paths.evidence", "docs/06_evidence/{id}/report.md")).replace("{id}", ev_id)
        for block in (promise_section(t, review=a.review), notes_section(t), checklist_section(checklist_items(repo, cfg), review=a.review),
                      light_review_section(repo, cfg, t) if a.review else "", report_section({"id": ev_id}, cfg, kind, ev_path)):
            if block:
                text = insert_before_end(text, block)
        # 인계 사항: 원 작업의 <ID>.extra.md(검토 명세 제외) + 이 명세 전용 <stem>.extra.md.
        # 검토 2회차부터는 <ID>.review.extra.md(검토 공통 인계)를 먼저 붙인다 — 회차 전용 파일만 찾아 매니저가 정한 사항이 말없이 빠졌다(현장)
        extras = ([f"{i}.review.extra.md"] if a.review and a.suffix else []) + ([] if a.review else [f"{i}.extra.md"]) \
            + ([f"{stem}.extra.md"] if stem != i else [])
        for name in extras:
            extra = out_dir / name
            if not a.no_extra and extra.is_file():
                text = text.rstrip() + "\n\n" + extra.read_text(encoding="utf-8")
        if a.stdout:
            print(text)
        else:
            out_dir.mkdir(parents=True, exist_ok=True)
            out = out_dir / f"{stem}.md"
            out.write_text(text, encoding="utf-8")
            try:
                print(out.relative_to(repo))
            except ValueError:
                print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
