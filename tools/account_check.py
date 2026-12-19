#!/usr/bin/env python3
"""계정 전환 전 점검(v0.38.1, 현장 KF-27).

  python3 orchestration/tools/account_check.py            # 계정 확인 창 설정 · 이 장비에서 도는 Claude 세션(다른 프로젝트 것까지)
  python3 orchestration/tools/account_check.py --enable   # 사용자가 켜기로 정했을 때만: Claude 설정 폴더마다 settings.json env에 넣는다
  종료코드: 0 바꿔도 된다(도는 Claude 세션 0 · 설정 켜짐) · 1 확인할 것이 있다

왜: 세션이 도는 중에 `orca account select --agent claude`로 계정을 바꾸면, 이미 열린 Claude 세션이
"This session belongs to another account" 창에서 멈춘다. 이 장비의 다른 프로젝트 세션도 같이 멈춘다.
창의 기본 선택은 "Exit Claude Code"라 Enter를 보내면 세션이 꺼진다 — 이 창에 Enter를 자동으로 보내지 않는다.
이미 뜬 창은 사람이 터미널에서 "Copy to … and continue"를 고른다.

Claude Code의 CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG=1이면 이 창이 뜨지 않는다. 계정 확인을 끄는 설정이라 키트도
에이전트도 말없이 켜지 않는다 — 사용자에게 묻고, 사용자가 정하면 --enable. 대화가 섞이면 안 되는 계정이 있으면 켜지 않는다.
Orca는 Claude 설정 동기화에서 env를 옮기지 않는다 → 계정 폴더(~/.config/orca/claude-profiles/*/home)마다 넣는다.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ENV = "CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG"
DIALOG_RX = re.compile(r"This session belongs to another account", re.I)
FIX = ('사람이 그 터미널에서 "Copy to … and continue"를 고른다(Enter를 보내면 기본 선택 Exit로 세션이 꺼진다 — 자동으로 보내지 않는다). '
       "다음 계정 전환부터 창을 없애려면 사용자에게 물어 account_check.py --enable")


def homes():
    """Claude 설정 폴더들(있는 것만). KIT_CLAUDE_HOMES(':'로 나눔)가 있으면 그것만 — 시험용."""
    if os.environ.get("KIT_CLAUDE_HOMES") is not None:
        cand = [p for p in os.environ["KIT_CLAUDE_HOMES"].split(os.pathsep) if p]
    else:
        cand = [str(Path.home() / ".claude"), os.environ.get("CLAUDE_CONFIG_DIR") or "", os.environ.get("ORCA_CLAUDE_CONFIG_DIR") or ""]
        cand += sorted(glob.glob(str(Path.home() / ".config/orca/claude-profiles/*/home")))
    out, seen = [], set()
    for c in cand:
        if not c or not Path(c).is_dir():
            continue
        r = str(Path(c).resolve())
        if r not in seen:
            seen.add(r)
            out.append(Path(c))
    return out


def _on(v):
    return str(v or "").strip().lower() in ("1", "true", "yes", "on")


def _settings(home):
    p = Path(home) / "settings.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return p, None
    return p, d if isinstance(d, dict) else None


def dialog_state():
    """{폴더: True(꺼짐) | False(켜져 있음) | None(settings.json을 못 읽음)}"""
    out = {}
    for h in homes():
        _, d = _settings(h)
        out[str(h)] = None if d is None else _on((d.get("env") or {}).get(ENV))
    return out


def dialog_off():
    """이 장비의 Claude 세션이 계정 확인 창 없이 이어 가나: 환경에 있거나, 모든 설정 폴더에 있다. 폴더가 없으면 None(모름)."""
    if _on(os.environ.get(ENV)):
        return True
    st = dialog_state()
    if not st:
        return None
    return all(v is True for v in st.values())


def note():
    """현황·설치 때 한 줄(꺼져 있으면 빈 글)."""
    st = dialog_state()
    if _on(os.environ.get(ENV)) or not st or all(v is True for v in st.values()):
        return ""
    miss = [h for h, v in st.items() if v is not True]
    return (f"계정 확인 창 설정 없음({len(miss)}/{len(st)} Claude 설정 폴더): 계정을 바꾸면 열린 Claude 세션이 'This session belongs to another account'에서 "
            f"멈춘다(이 장비의 다른 프로젝트 것까지) → 사용자에게 켤지 묻는다: python3 orchestration/tools/account_check.py --enable "
            f"({ENV}=1, 계정 확인을 끄는 설정이라 말없이 켜지 않는다)")


def enable(dry=False):
    """설정 폴더마다 settings.json env에 넣는다(다른 키는 그대로). → [(폴더, '넣음'|'이미'|'못 읽음')]"""
    out = []
    for h in homes():
        p, d = _settings(h)
        if d is None:
            out.append((str(h), "못 읽음"))
            continue
        env = d.get("env") if isinstance(d.get("env"), dict) else {}
        if _on(env.get(ENV)):
            out.append((str(h), "이미"))
            continue
        env[ENV] = "1"
        d["env"] = env
        if not dry:
            tmp = p.with_name(p.name + ".kit-tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, p)
        out.append((str(h), "넣음"))
    return out


def _procs():
    """[{pid, comm, cwd, home}] — Linux는 /proc, 그 밖은 ps(작업 폴더는 모른다)."""
    out = []
    if Path("/proc/self").is_dir():
        uid = os.getuid()
        for d in Path("/proc").iterdir():
            if not d.name.isdigit():
                continue
            try:
                if d.stat().st_uid != uid:
                    continue
                comm = (d / "comm").read_text().strip()
                if comm != "claude":
                    continue
                cwd = os.readlink(d / "cwd")
                env = (d / "environ").read_bytes().split(b"\0")
            except OSError:
                continue
            home = next((e.split(b"=", 1)[1].decode(errors="replace") for e in env if e.startswith(b"CLAUDE_CONFIG_DIR=")), "")
            out.append({"pid": int(d.name), "comm": comm, "cwd": cwd, "home": home})
        return out
    try:
        p = subprocess.run(["ps", "-U", str(os.getuid()), "-o", "pid=,comm="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return out
    for ln in p.stdout.splitlines():
        parts = ln.split(None, 1)
        if len(parts) == 2 and Path(parts[1].strip()).name == "claude":
            out.append({"pid": int(parts[0]), "comm": "claude", "cwd": "", "home": ""})
    return out


def project_of(cwd):
    """작업 폴더 → 프로젝트 이름(Orca 워크트리 …/workspaces/<프로젝트>/<작업>, 저장소 …/projects/<프로젝트>). 모르면 폴더 이름."""
    if not cwd:
        return "?"
    parts = Path(cwd).parts
    for key in ("workspaces", "projects"):
        if key in parts:
            i = parts.index(key)
            if i + 1 < len(parts):
                return parts[i + 1]
    return Path(cwd).name or cwd


def sessions(procs=None):
    """이 장비에서 도는 Claude 세션 → {프로젝트: [pid…]} (이 사용자 것만)."""
    out = {}
    for p in _procs() if procs is None else procs:
        out.setdefault(project_of(p.get("cwd")), []).append(p["pid"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="계정 전환 전 점검")
    ap.add_argument("--enable", action="store_true", help=f"사용자가 정했을 때만: 설정 폴더마다 {ENV}=1")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.enable:
        res = enable(a.dry_run)
        for h, r in res:
            print(f"  {r}: {h}/settings.json")
        if not res:
            print("Claude 설정 폴더를 찾지 못했다")
            return 1
        print(f"{ENV}=1 — 새로 여는 Claude 세션부터 계정 전환 때 확인 창 없이 이어 간다(지금 떠 있는 세션은 다시 띄울 때부터)"
              + (" · 미리 보기" if a.dry_run else ""))
        return 1 if any(r == "못 읽음" for _, r in res) else 0
    rc = 0
    st = dialog_state()
    off = dialog_off()
    if off:
        print(f"계정 확인 창: 꺼짐({ENV})")
    else:
        rc = 1
        print(f"계정 확인 창: 켜져 있음 — 계정을 바꾸면 열린 Claude 세션이 'This session belongs to another account'에서 멈춘다")
        for h, v in st.items():
            print(f"  {'설정 있음(창 안 뜸)' if v else ('settings.json 못 읽음' if v is None else '설정 없음(창 뜸)')}: {h}")
        print(f"  → 사용자에게 켤지 묻는다: account_check.py --enable (계정 확인을 끄는 설정 — 대화가 섞이면 안 되는 계정이 있으면 켜지 않는다)")
    ss = sessions()
    n = sum(len(v) for v in ss.values())
    if n:
        rc = 1
        print(f"도는 Claude 세션 {n}개(이 장비 · 이 사용자, 다른 프로젝트 포함): "
              + ", ".join(f"{k} {len(v)}" for k, v in sorted(ss.items(), key=lambda kv: -len(kv[1]))))
        print("  → 계정을 바꾸면 이 세션들이 모두 영향을 받는다. 프로젝트마다 진행 중 워커·배경 시험이 0인지 확인하고(그쪽 status.py --stall), "
              "다른 프로젝트 사용자에게도 알린 뒤 바꾼다" + ("" if off else ". 확인 창이 켜져 있으면 바꾼 뒤 세션마다 사람이 창을 넘겨야 한다"))
    else:
        print("도는 Claude 세션 없음")
    return rc


if __name__ == "__main__":
    sys.exit(main())
