#!/usr/bin/env python3
"""역할별 모델·effort 설정: 기획·구현·검토·판단 세션에 쓸 모델과 effort 범위를 한곳에서 보고 바꾼다. 기본은 모두 auto(라우팅이 작업마다 고른다).

  orchestration/tools/setup.py                       # 지금 설정을 보인다
  orchestration/tools/setup.py --set work.model=claude-opus --set review.min_effort=high
  orchestration/tools/setup.py --set work.model=auto # 그 값만 기본으로
  orchestration/tools/setup.py --reset               # 전부 기본으로 (--reset review: 그 역할만. 동시 상한은 건드리지 않는다)
  orchestration/tools/setup.py --set concurrency=unlimited      # 구독별 동시 워커 상한을 모두 푼다(기본) · concurrency=4: 쓰는 구독마다 4
  orchestration/tools/setup.py --set concurrency.claude=4       # 그 구독만 묶는다 · concurrency.claude=unlimited: 그 구독만 푼다
  orchestration/tools/setup.py -i                    # 하나씩 묻는다(Enter는 그대로)
  orchestration/tools/setup.py --json | --dry-run

역할과 값이 적히는 곳(주석을 지키며 그 줄만 고친다. 이 도구 없이 파일을 직접 고쳐도 같다):
  plan   기획: 작업 항목에 phase: plan, 또는 제목에 기획·설계·조사가 있고 '구현'이 없는 작업. 값이 없으면 구현(work) 값을 따른다
  work   구현: 그 밖의 작업(보완·이어받기 포함)
  review 검토: launch --review
         → models.yaml routing.pin.<역할>(model) · routing.min_effort.<역할> · routing.max_first_effort.<역할>(max_effort: 첫 시도 상한)
  judge  판단 세션(drive.py) → kit.yaml drive.judge.{agent, model, effort}. 라우팅을 거치지 않아 effort는 범위가 아니라 그 값 그대로다
  objective  quality | balanced | economy | speed → models.yaml routing.objective
  concurrency  구독별 동시 워커 상한 → models.yaml routing.max_concurrent. 기본은 무제한(적지 않은 구독은 묶지 않는다). 한도가 차면 routing.quota가
               다른 구독으로 넘기거나 보류한다 — 동시 수를 묶는 것은 그 시점을 늦출 뿐이다. 전체 동시 수는 kit.yaml flow.tick.max_running

model은 카탈로그 키(models.py discover)다. 고정한 모델을 쓸 수 없으면(미설치·한도·쿨다운) 그 투입만 자동으로 고른다.
우선순위는 그대로다: launch --agent/--model > 작업 항목 agent·model·route > kit.yaml review.* > 여기 설정 > 자동.
"""
from contextlib import ExitStack, contextmanager, redirect_stdout
import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402
import routing  # noqa: E402

ROLES = {"plan": "기획", "work": "구현", "review": "검토", "judge": "판단"}
FIELDS = {"plan": ("model", "min_effort", "max_effort"), "work": ("model", "min_effort", "max_effort"),
          "review": ("model", "min_effort", "max_effort"), "judge": ("model", "effort")}
ROUTE_KEY = {"model": "pin", "min_effort": "min_effort", "max_effort": "max_first_effort"}
KIT_DEFAULT = {("work", "min_effort"): "medium", ("work", "max_effort"): "high"}   # auto일 때 적는 키트 기본값(벤치 근거: models.yaml 주석)
OBJECTIVES = ("quality", "balanced", "economy", "speed")
AUTO = ("auto", "", "default", "기본", "자동")
CONC = ["routing", "max_concurrent"]


def conc_value(name, val):
    """동시 상한 값 → None(무제한: 그 키를 지운다) | 0 이상의 정수. 틀리면 SystemExit."""
    v = str(val).strip().lower()
    if v in AUTO or v in routing.UNLIMITED:
        return None
    if not re.fullmatch(r"\d+", v):
        raise SystemExit(f"{name}은 0 이상의 정수 | unlimited 중 하나다: {val}")
    return int(v)


# ───────────────────────── YAML 한 값만 고치기(주석·순서 보존)
def _scalar(v):
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    if isinstance(v, (bool, list)):
        return _flow(v).split("\n")[0]
    s = "" if v is None else str(v)
    if re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", s) and yaml.compose(s).tag == "tag:yaml.org,2002:str":
        return s
    return json.dumps(s, ensure_ascii=False)


def _flow(obj):
    return yaml.safe_dump(obj, default_flow_style=True, allow_unicode=True, sort_keys=False, width=10 ** 6).strip()


def _edit(text, path, value, delete=False):
    """YAML 원본 위치(mark)로 블록 항목 하나 또는 한 줄 맵 하나만 고친다."""
    node = yaml.compose(text)
    newline = "\r\n" if "\r\n" in text else "\n"

    def suffix(keys):
        obj = value
        for key in reversed(keys):
            obj = {key: obj}
        return obj

    def append_block(offset, indent, keys):
        lines = [" " * (indent + 2 * i) + key + ":" for i, key in enumerate(keys)]
        lines[-1] += " " + _scalar(value)
        before, after = text[:offset], text[offset:]
        left = newline if before and not before.endswith("\n") else ""
        right = newline if after or text.endswith("\n") else ""
        return before + left + newline.join(lines) + right + after

    def splice(n, replacement):
        a, b = n.start_mark, n.end_mark
        if a.line != b.line or text[a.index:b.index].startswith(("&", "*", "!")):
            raise SystemExit(f"{'.'.join(path)}: 여러 줄 값·앵커·태그는 직접 고친다")
        return text[:a.index] + replacement + text[b.index:]

    if node is None:
        return text if delete else append_block(len(text), 0, path)
    for depth, key in enumerate(path):
        rest = path[depth:]
        if not isinstance(node, yaml.MappingNode):
            raise SystemExit(f"{'.'.join(path[:depth])}: 맵이 아니다")
        if node.flow_style:
            if node.start_mark.line != node.end_mark.line:
                raise SystemExit(f"{'.'.join(path)}: 여러 줄 맵은 직접 고친다")
            obj = yaml.safe_load(text[node.start_mark.index:node.end_mark.index])
            if delete and not _contains(obj, rest):
                return text
            return splice(node, _flow(_expect(obj, rest, value, delete)))
        entries = [(k, v) for k, v in node.value if k.tag == "tag:yaml.org,2002:str" and k.value == key]
        if len(entries) > 1:
            raise SystemExit(f"{'.'.join(path[:depth + 1])}: 중복 키")
        if not entries:
            if delete:
                return text
            end = node.end_mark.index
            line = text.rfind("\n", 0, end) + 1
            if not text[line:end].strip():
                end = line
            return append_block(end, node.start_mark.column, rest)
        k, child = entries[0]
        if child.start_mark.index < k.end_mark.index:
            raise SystemExit(f"{'.'.join(path)}: 별칭은 직접 고친다")
        if len(rest) == 1:
            row = isinstance(value, list) and isinstance(child, yaml.SequenceNode) and child.flow_style   # 한 줄 목록은 통째로 바꾼다
            if not (isinstance(child, yaml.ScalarNode) or row) or child.start_mark.line != k.start_mark.line:
                raise SystemExit(f"{'.'.join(path)}: 하위 값이 있는 자리는 직접 고친다")
            if not delete:
                space = " " if child.start_mark.index == child.end_mark.index else ""
                return splice(child, space + _scalar(value))
            # 뒤 주석은 남긴다. 마지막 키를 지운 블록은 빈 맵({})으로 둔다
            if child.end_mark.line != k.start_mark.line:
                raise SystemExit(f"{'.'.join(path)}: 여러 줄 값은 직접 고친다")
            start = k.start_mark.index - k.start_mark.column
            end = text.find("\n", child.end_mark.index)
            end = len(text) if end < 0 else end + 1
            tail = text[child.end_mark.index:end]
            if len(node.value) == 1 or tail.strip():
                empty = "{}" if len(node.value) == 1 else ""
                return text[:k.start_mark.index] + empty + tail + text[end:]
            if end == len(text) and not text.endswith("\n"):
                start -= 2 if text[:start].endswith("\r\n") else int(text[:start].endswith("\n"))
            return text[:start] + text[end:]
        if child.tag == "tag:yaml.org,2002:null":
            if delete:
                return text
            space = " " if child.start_mark.index == child.end_mark.index else ""
            return splice(child, space + _flow(suffix(rest[1:])))
        node = child
    raise AssertionError("empty edit path")


def _contains(obj, path):
    for key in path:
        if not isinstance(obj, dict) or key not in obj:
            return False
        obj = obj[key]
    return True


def _get(obj, path):
    for k in path:
        if not isinstance(obj, dict) or k not in obj:
            return None
        obj = obj[k]
    return obj


def _expect(obj, path, value, delete):
    obj = dict(obj or {})
    cur = obj
    for k in path[:-1]:
        child = cur.get(k)
        if child is not None and not isinstance(child, dict):
            if delete:
                return obj
            raise SystemExit(f"{'.'.join(path)}: {k}가 맵이 아니다")
        if delete and child is None:
            return obj
        cur[k] = dict(child or {})
        cur = cur[k]
    if delete:
        cur.pop(path[-1], None)
    else:
        cur[path[-1]] = value
    return obj


def edited_text(p, changes):
    """changes: [(path, value | None=지움)]. 고친 본문을 다시 읽어 의도한 값만 바뀌었는지 확인한 뒤에만 쓴다."""
    text = p.read_bytes().decode("utf-8")
    want = yaml.safe_load(text) or {}
    new = text
    for path, value in changes:
        new = _edit(new, path, value, delete=value is None)
        want = _expect(want, path, value, value is None)
    got = yaml.safe_load(new) or {}
    if got != want:
        bad = [".".join(path) for path, value in changes if _get(got, path) != (None if value is None else value)]
        raise SystemExit(f"{p.name}을 안전하게 고치지 못했다({', '.join(bad) or '다른 값이 함께 바뀜'}). 파일을 직접 고친다")
    return new if new != text else None


@contextmanager
def staged_file(path, new):
    target = path.resolve()
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_bytes(new.encode("utf-8"))
        tmp.chmod(target.stat().st_mode & 0o7777)
        yield tmp, target
    finally:
        tmp.unlink(missing_ok=True)


def edit_file(p, changes, dry):
    new = edited_text(p, changes)
    if new is not None and not dry:
        with staged_file(p, new) as (tmp, target):
            os.replace(tmp, target)
    return new is not None


# ───────────────────────── 읽기
def current(repo, cfg, pol):
    out = {}
    for role in ("plan", "work", "review"):
        out[role] = {f: (_get(pol, ["routing", ROUTE_KEY[f], role]) or None) for f in FIELDS[role]}
    jd = _get(cfg, ["drive", "judge"]) or {}
    out["judge"] = {"model": (f"{jd.get('agent') or ''} {jd.get('model') or ''}".strip() or None), "effort": jd.get("effort") or None}
    out["objective"] = _get(pol, ["routing", "objective"]) or "balanced"
    out["concurrency"] = routing.concurrent_caps(pol)   # 상한을 적은 구독만. 빈 맵이면 모두 무제한
    return out


def show(repo, cfg, pol, cur):
    def cell(role, f):
        v = cur[role].get(f)
        if f not in FIELDS[role]:
            return "-"
        if v and KIT_DEFAULT.get((role, f)) == v:
            return f"auto({v})"
        if v:
            return str(v)
        if role == "plan" and cur["work"].get(f) and KIT_DEFAULT.get(("work", f)) != cur["work"][f]:
            return f"auto(구현: {cur['work'][f]})"
        return "auto"
    print("역할별 모델·effort (auto: 라우팅이 작업마다 고른다)")
    print(f"  {'역할':<12}{'model':<24}{'min_effort':<16}{'max_effort(첫 시도)'}")
    for role in ("plan", "work", "review"):
        print(f"  {ROLES[role] + ' ' + role:<12}{cell(role, 'model'):<24}{cell(role, 'min_effort'):<16}{cell(role, 'max_effort')}")
    j = cur["judge"]
    print(f"  {'판단 judge':<12}{j['model'] or 'auto':<24}effort: {j['effort'] or 'auto'}")
    print(f"  목표 objective: {cur['objective']}")
    cc = cur.get("concurrency") or {}
    print("  구독별 동시 상한 concurrency: " + (" · ".join(f"{k} {v}" for k, v in cc.items()) + " · 그 밖 무제한" if cc else "무제한"))
    notes = []
    if not pol.get("_present"):
        notes.append("orchestration/models.yaml이 없다: 자동 라우팅을 쓰지 않으므로 기획·구현·검토 설정은 적용되지 않는다")
    elif not routing.enabled(pol):
        notes.append("routing.enabled: false — 자동 라우팅이 꺼져 있어 기획·구현·검토 설정은 적용되지 않는다")
    rv = cfg.get("review") or {}
    if rv.get("agent") or rv.get("model") or rv.get("effort"):
        notes.append("kit.yaml review.{agent, model, effort}가 채워져 있어 검토는 그 값이 먼저다("
                     + " ".join(str(rv.get(k)) for k in ("agent", "model", "effort") if rv.get(k)) + ")")
    for n in notes:
        print(f"  참고: {n}")
    print("바꾸기: setup.py --set <역할>.<항목>=<값|auto> …   예) --set work.model=claude-opus --set review.min_effort=high   · 모델 키: models.py discover"
          "\n        동시 상한: --set concurrency=unlimited | --set concurrency.<구독>=<수|unlimited>")


# ───────────────────────── 쓰기
def plan_changes(repo, cfg, pol, catalog, sets, dry=False):
    """[(역할.항목, 값)] → (models.yaml 변경, kit.yaml 변경, 설명 줄, 경고). 값이 틀리면 SystemExit."""
    mch, kch, said, warn = [], [], [], []
    judge = dict(_get(cfg, ["drive", "judge"]) or {})
    resolved = None
    conc = None   # 이 명령 안에서 바뀌어 가는 routing.max_concurrent(같은 구독을 두 번 적어도 마지막이 이긴다)
    for name, raw in sets:
        val = str(raw).strip()
        auto = val.lower() in AUTO
        if (name == "objective" or name.partition(".")[0] in ("plan", "work", "review", "concurrency")) and not pol.get("_present"):
            raise SystemExit("orchestration/models.yaml이 없다(자동 라우팅을 쓰지 않는 프로젝트). 기획·구현·검토 설정은 라우팅이 있어야 한다")
        if name == "objective":
            if auto:
                val = "balanced"
            if val not in OBJECTIVES:
                raise SystemExit(f"objective는 {' | '.join(OBJECTIVES)} 중 하나다: {val}")
            mch.append((["routing", "objective"], val))
            said.append(f"목표 = {val}")
            continue
        role, _, field = name.partition(".")
        if role == "concurrency":
            n = conc_value(name, val)
            have = _get(pol, CONC)
            if have is not None and not isinstance(have, dict):
                raise SystemExit("routing.max_concurrent가 맵이 아니다. models.yaml에서 그 줄을 `max_concurrent: {}`로 고친 뒤 다시 돌린다")
            conc = dict(have or {}) if conc is None else conc
            if field:
                known = list(catalog.get("agents") or {})
                if known and field not in known:
                    raise SystemExit(f"{name}: 모르는 구독 {field}. 쓸 수 있는 것: {', '.join(known)}")
                targets = [field]
            elif n is None:
                targets = list(conc)                      # 적혀 있는 상한을 모두 지운다
            else:                                         # 쓰는 구독마다 같은 수
                targets = list(dict.fromkeys(list(routing.rcfg(pol, "agents") or catalog.get("agents") or {}) + list(conc)))
            for ag in targets:
                if n is None and ag not in conc:
                    continue
                mch.append((CONC + [ag], n))
                conc.pop(ag, None) if n is None else conc.__setitem__(ag, n)
            said.append(f"동시 상한 {field or '전체'} = {'무제한' if n is None else n}")
            if n == 0:
                warn.append(f"{field or '모든 구독'}: 0은 그 구독에 내지 않는다는 뜻이다(무제한은 unlimited)")
            continue
        if role not in FIELDS or field not in FIELDS[role]:
            raise SystemExit(f"모르는 설정: {name}. 쓸 수 있는 것: objective, concurrency[.<구독>], "
                             + ", ".join(f"{r}.{f}" for r in FIELDS for f in FIELDS[r]))
        if field != "model" and not auto and val not in routing.EFFORTS:
            raise SystemExit(f"{name}은 {' | '.join(routing.EFFORTS)} | auto 중 하나다: {val}")
        if field == "model" and not auto:
            m = catalog["models"].get(val)
            if m is None:
                raise SystemExit(f"{name}: 카탈로그에 없는 모델 키 {val}. 쓸 수 있는 키: {', '.join(sorted(catalog['models']))}")
            if role != "judge":
                if m.get("agent") not in (routing.rcfg(pol, "agents") or [m.get("agent")]):
                    warn.append(f"{val}의 구독({m.get('agent')})이 routing.agents에 없다 → 지금은 이 고정이 무시된다")
                if val in (routing.rcfg(pol, "exclude") or []):
                    warn.append(f"{val}은 routing.exclude에 있다 → 지금은 이 고정이 무시된다")
        if role == "judge":
            if field == "model":
                if not auto:   # 판단 세션은 라우팅을 거치지 않으므로 지금 CLI가 받는 모델 ID로 풀어 적는다
                    resolved = routing.resolve_catalog(catalog, routing.discover(repo, catalog, write_cache=not dry))
                m = {} if auto else resolved["models"][val]
                mid = "" if auto else str(m.get("model") or "")
                if not auto and not mid:
                    je = str(judge.get("effort") or "high")
                    mid = routing.pick_effort(m, 3, "balanced", float(m.get("quality", 3)), je, je)[1]
                if not auto and (not mid or mid == "None"):
                    raise SystemExit(f"{name}: {val}의 모델 ID를 정하지 못했다(models.py discover로 확인)")
                for k, v in (("agent", "" if auto else str(m.get("agent"))), ("model", mid)):
                    if not auto or k in judge:   # 없는 키를 빈 값으로 새로 적지는 않는다
                        judge[k] = v
                        kch.append((["drive", "judge", k], v))
                said.append("판단 모델 = " + ("auto" if auto else f"{m.get('agent')} {mid}"))
            else:
                if not auto or "effort" in judge:
                    judge["effort"] = "" if auto else val
                    kch.append((["drive", "judge", "effort"], judge["effort"]))
                said.append(f"판단 effort = {'auto' if auto else val}")
                if not auto and not (judge.get("model") or any(n == "judge.model" and str(v).lower() not in AUTO for n, v in sets)):
                    warn.append("판단 effort는 judge.model을 정했을 때만 전달된다")
            continue
        keep = KIT_DEFAULT.get((role, field)) if auto else val
        mch.append((["routing", ROUTE_KEY[field], role], keep))
        said.append(f"{ROLES[role]} {field} = " + (f"auto({keep})" if auto and keep else ("auto" if auto else val)))
    if kch and judge.get("model"):
        entry = routing.effort_model(resolved or catalog, judge.get("agent"), judge["model"])
        if entry:
            if resolved is None:
                resolved = routing.resolve_catalog(catalog, routing.discover(repo, catalog, write_cache=not dry))
                entry = routing.effort_model(resolved, judge["agent"], judge["model"]) or entry
            effort = judge.get("effort")
            variants = entry["model_by_effort"]
            if effort and effort not in variants:
                raise SystemExit(f"judge.effort: {judge['model']}은 {', '.join(variants)} 중 하나다")
            model = variants[effort] if effort else entry.get("model") or next(iter(variants.values()))
            if model != judge["model"]:
                kch.append((["drive", "judge", "model"], model))
                said.append(f"판단 모델 ID = {model}")
    # effort 범위가 뒤집히지 않았는지(변경을 반영한 값으로)
    after = {(r, f): _get(pol, ["routing", ROUTE_KEY[f], r]) for r in ("plan", "work", "review") for f in ("min_effort", "max_effort")}
    for path, v in mch:
        if path[1] in ("min_effort", "max_first_effort"):
            after[(path[2], "min_effort" if path[1] == "min_effort" else "max_effort")] = v
    for r in ("plan", "work", "review"):
        lo = after[(r, "min_effort")] or (after[("work", "min_effort")] if r == "plan" else None)
        hi = after[(r, "max_effort")] or (after[("work", "max_effort")] if r == "plan" else None)
        if lo in routing.EFFORTS and hi in routing.EFFORTS and routing.EFFORTS.index(lo) > routing.EFFORTS.index(hi):
            warn.append(f"{ROLES[r]}: min_effort({lo})가 max_effort({hi})보다 높다 → 하한이 이긴다({lo})")
    return mch, kch, said, warn


def apply(repo, cfg, pol, catalog, sets, dry, config=None):
    mch, kch, said, warn = plan_changes(repo, cfg, pol, catalog, sets, dry)
    changed = []
    with ExitStack() as stack:
        staged = []
        for name, changes in ((routing.POLICY_REL, mch), (Path(config).resolve() if config else kitlib.CONFIG_REL, kch)):
            if changes:
                path = Path(repo) / name
                new = edited_text(path, changes)
                if new is not None:
                    if changes is mch:
                        pol = yaml.safe_load(new)
                    else:
                        cfg = yaml.safe_load(new)
                    changed.append(name)
                    if not dry:
                        staged.append(stack.enter_context(staged_file(path, new)))
        for tmp, target in staged:
            os.replace(tmp, target)
    for s in said:
        print(f"  {s}")
    for w in warn:
        print(f"  경고: {w}")
    if dry:
        print("(dry-run: 아무 파일도 바꾸지 않았다)" + (f" 바뀔 파일: {', '.join(map(str, changed))}" if changed else ""))
    elif changed:
        print(f"고친 파일: {', '.join(map(str, changed))} — 다음 투입부터 적용된다. 커밋은 매니저(또는 drive.py)가 한다")
    else:
        print("바뀐 것이 없다(이미 그 값이다)")
    return current(repo, cfg, pol)


def ask(cur):
    """하나씩 묻는다. 빈 입력은 그대로."""
    sets = []
    print("값을 넣는다(Enter: 그대로 · auto: 기본으로). 모델은 카탈로그 키(models.py discover).")
    for role in ("plan", "work", "review", "judge"):
        for f in FIELDS[role]:
            hint = "카탈로그 키" if f == "model" else "|".join(routing.EFFORTS)
            v = input(f"  {ROLES[role]} {f} [{cur[role].get(f) or 'auto'}] ({hint}): ").strip()
            if v:
                sets.append((f"{role}.{f}", v))
    v = input(f"  목표 objective [{cur['objective']}] ({'|'.join(OBJECTIVES)}): ").strip()
    if v:
        sets.append(("objective", v))
    return sets


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", dest="sets", action="append", default=[], metavar="역할.항목=값")
    ap.add_argument("--reset", nargs="?", const="all", metavar="역할", help="그 역할(없으면 전부)을 기본으로")
    ap.add_argument("-i", "--interactive", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    if not cfg:
        raise SystemExit(f"{repo}에 orchestration/kit.yaml이 없다(키트가 설치된 저장소에서 돌린다)")
    catalog, pol = routing.load(repo)
    cur = current(repo, cfg, pol)
    sets = []
    for s in a.sets:
        k, eq, v = s.partition("=")
        if not eq:
            raise SystemExit(f"--set은 '역할.항목=값' 꼴이다: {s}")
        sets.append((k.strip(), v))
    if a.reset:
        roles = list(FIELDS) if a.reset == "all" else [a.reset]
        if any(r not in FIELDS for r in roles):
            raise SystemExit(f"--reset은 {' | '.join(FIELDS)} 중 하나(또는 값 없이 전부)다: {a.reset}")
        have = bool(pol.get("_present"))
        sets = [(f"{r}.{f}", "auto") for r in roles for f in FIELDS[r] if r == "judge" or have] \
            + ([("objective", "auto")] if a.reset == "all" and have else []) + sets
    if a.interactive:
        with redirect_stdout(sys.stderr if a.json else sys.stdout):
            sets += ask(cur)
    if sets:
        with kitlib.locked(repo, "setup", dry=a.dry_run):
            cfg = kitlib.load_config(repo, a.config)
            catalog, pol = routing.load(repo)
            with redirect_stdout(sys.stderr if a.json else sys.stdout):
                cur = apply(repo, cfg, pol, catalog, sets, a.dry_run, a.config)
        if not a.json:
            if a.dry_run:
                return 0
            print()
    if a.json:
        print(json.dumps(cur, ensure_ascii=False, indent=2))
    else:
        show(repo, cfg, pol, cur)
    return 0


if __name__ == "__main__":
    sys.exit(main())
