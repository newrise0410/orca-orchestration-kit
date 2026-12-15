#!/usr/bin/env python3
"""호스트 대장과 배치: 어느 컴퓨터에 무엇이 깔려 있고 자리가 있는지 모아, 프로젝트·작업을 보낼 곳을 고른다.

  python3 tools/hosts.py list [--refresh] [--json]                 # 호스트별 자원·에이전트·프로젝트
  python3 tools/hosts.py place --project <이름|ID> [--needs gpu,docker,os=linux] [--json]
  python3 tools/hosts.py place --needs gpu                          # 프로젝트 없이 자원만 맞출 때(시뮬·GPU 작업)
  python3 tools/hosts.py place --needs role=train,gpu               # 설정에 그 역할로 적어 둔 호스트만(학습 전용 장비)
  python3 tools/hosts.py dupes                                      # 두 호스트 이상에 올라가 있는 프로젝트
  python3 tools/hosts.py card [--json]                              # 이 컴퓨터가 스스로 적는 명함(도구·GPU·디스크)
  python3 tools/hosts.py probe <이름> [--user 계정,계정]            # ssh로 들어가 GPU·Docker GPU 런타임·Python·도구를 한 번에(읽기만)

배치 원칙은 '있는 환경을 먼저 쓴다'다. 환경을 새로 만드는 일(클론·도구 설치)은 기존 환경이 있는 호스트에 자리가 없을 때만 권한다.
  1) 프로젝트가 이미 올라가 있고 자리가 있는 호스트 → 그대로 쓴다(새로 만들 것 없음)
  2) 올라가 있는 호스트가 모두 꽉 찼다 → 요구를 이미 갖춘 다른 호스트에 새 환경(클론 명령을 보여 주기만 한다)
  3) 처음 만드는 프로젝트 → 요구를 이미 갖춘 호스트 가운데 여유가 큰 쪽
  4) 요구를 갖춘 호스트가 없다 → 자리가 있는 호스트와 거기 없는 것을 알려 준다(환경 구축은 사람이 정한다)
이 도구는 아무것도 바꾸지 않는다(읽기 전용). 클론·투입은 사람이나 다음 단계 도구가 한다.

수집: Orca가 주는 것(이름·OS, 코어·메모리·부하, 설치된 에이전트 CLI, 열린 에이전트, 올라간 프로젝트)은 페어링된 서버까지 마스터에서 읽는다.
      도구·GPU·디스크는 그 컴퓨터 안에서만 알 수 있다. 이 컴퓨터는 직접 살피고, 다른 호스트는 설정 파일에 적은 값을 쓴다.
설정: ~/.config/orca-kit/hosts.yaml (KIT_HOSTS_CONFIG로 바꿀 수 있다). 없어도 돈다.
  policy:
    cache_minutes: 10
    full: {mem_free_gb: 4, mem_percent: 92, load_per_core: 0.85, agents: 8}   # 이 가운데 하나라도 넘으면 '자리 없음'
  hosts:
    "workstation": {tools: [docker, unity], gpu: "<GPU 이름 · 메모리>", max_agents: 6, disabled: false, roles: [train]}
    "gpu-box": {ssh: "<ssh 대상>", ssh_user: "<접속 계정>", roles: [train]}   # Orca에 연결하지 않은 호스트: ssh로 명령만 보낸다
  ssh·ssh_user는 이 파일(내 컴퓨터)에만 둔다. 저장소·명세·보고서에는 호스트 주소와 계정을 적지 않는다. 캐시에도 담지 않는다.
  roles는 사람이 정한 쓰임새다(예: train·sim). `--needs role=train`은 그렇게 적은 호스트만 고른다. 실행 격리(kit.yaml run.remote)와는
  다른 것이다: run.remote는 빌드·시험을 돌릴 곳이고, 역할은 학습·시뮬처럼 오래 도는 일을 보낼 곳을 고르는 기준이다.
캐시: ~/.cache/orca-kit/hosts.json (XDG_CACHE_HOME을 따른다). 계정·이메일은 담지 않는다.
"""
import argparse
import concurrent.futures as cf
import glob
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

yaml = kitlib.yaml
GB = 1024 ** 3
DEFAULT_POLICY = {"cache_minutes": 10, "full": {"mem_free_gb": 4, "mem_percent": 92, "load_per_core": 0.85, "agents": 8}}
TOOLS = ["docker", "podman", "node", "pnpm", "python3", "uv", "cargo", "go", "java", "cmake", "colcon", "ros2", "gz",
         "blender", "ffmpeg", "nvidia-smi", "tailscale"]
ORCA_TIMEOUT = 40


# ───────────────────────── 설정·캐시

def config_path():
    return Path(os.environ.get("KIT_HOSTS_CONFIG") or Path.home() / ".config/orca-kit/hosts.yaml")


def cache_path():
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "orca-kit" / "hosts.json"


def load_config():
    p = config_path()
    cfg = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}
    pol = dict(DEFAULT_POLICY, **{k: v for k, v in (cfg.get("policy") or {}).items() if k != "full"})
    pol["full"] = dict(DEFAULT_POLICY["full"], **((cfg.get("policy") or {}).get("full") or {}))
    return {"policy": pol, "hosts": cfg.get("hosts") or {}}


# ───────────────────────── 수집

def orca_json(args, env=None):
    """orca <args> --json → result 딕셔너리. 실패하면 (None, 이유)."""
    cmd = [kitlib.orca_cli(), *args] + (["--environment", env] if env else []) + ["--json"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=ORCA_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, "응답 없음(시간 초과)"
    except OSError as e:
        return None, f"orca 실행 실패: {e}"
    try:
        d = json.loads(p.stdout)
    except ValueError:
        return None, (p.stderr or p.stdout).strip().splitlines()[-1][:160] if (p.stderr or p.stdout).strip() else "빈 응답"
    if not d.get("ok"):
        err = d.get("error") or {}
        return None, str(err.get("message") if isinstance(err, dict) else err)[:160] or "실패"
    return d.get("result") or {}, ""


def local_card():
    """이 컴퓨터 안에서만 알 수 있는 것: 도구, GPU, 디스크. 다른 호스트는 그 호스트에서 이 명령을 돌려야 한다."""
    tools = sorted(t for t in TOOLS if shutil.which(t))
    ros = sorted(Path(p).name for p in glob.glob("/opt/ros/*") if Path(p).is_dir())
    if ros and "ros2" not in tools:
        tools.append("ros2")
    gpus = []
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=15).stdout
            for ln in out.splitlines():
                c = [x.strip() for x in ln.split(",")]
                if len(c) == 3 and c[1].isdigit():
                    gpus.append({"name": c[0], "mem_gb": round(int(c[1]) / 1024, 1), "used_gb": round(int(c[2] or 0) / 1024, 1)})
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        du = shutil.disk_usage(Path.home())
        disk = round(du.free / GB, 1)
    except OSError:
        disk = None
    return {"machine": platform.node(), "tools": tools, "ros": ros, "gpus": gpus, "disk_free_gb": disk}


def probe_one(name, env, declared):
    """호스트 하나. env: Orca --environment 값('local' 또는 페어링된 서버 ID)."""
    h = {"name": name, "environment": env, "kind": "local" if env == "local" else "server", "reachable": True, "notes": []}
    calls = {"id": ["host", "name"], "mem": ["diagnostics", "memory"], "installed": ["agent", "installed"],
             "agents": ["agent", "list"], "setups": ["project", "setups"]}
    with cf.ThreadPoolExecutor(max_workers=len(calls)) as ex:
        got = {k: f.result() for k, f in {k: ex.submit(orca_json, a, env) for k, a in calls.items()}.items()}
    ident, why = got["id"]
    if ident is None:
        h.update(reachable=False, reason=why)
        return h
    h["machine"], h["platform"] = ident.get("machineName", ""), ident.get("platform", "")
    mem = (got["mem"][0] or {}).get("host") or {}
    if mem:
        h["cores"] = mem.get("cpuCoreCount")
        h["mem_total_gb"] = round((mem.get("totalMemory") or 0) / GB, 1)
        h["mem_avail_gb"] = round((mem.get("availableMemory") or mem.get("freeMemory") or 0) / GB, 1)
        h["mem_percent"] = round(mem.get("memoryUsagePercent") or 0, 1)
        h["load1"] = mem.get("loadAverage1m")
    else:
        h["notes"].append("자원 수치를 읽지 못함: " + got["mem"][1])
    h["agent_clis"] = [a.get("id") for a in (got["installed"][0] or {}).get("agents", []) if a.get("id")]
    live = [a for a in (got["agents"][0] or {}).get("agents", []) if a.get("hostId", "local") == "local"]
    h["agents_open"] = len(live)
    h["agents_working"] = sum(1 for a in live if a.get("state") == "working")
    h["projects"] = [{"id": s.get("projectId", ""), "name": s.get("displayName") or Path(str(s.get("path", "")).replace("\\", "/")).name,
                      "path": s.get("path", ""), "state": s.get("setupState", "")}
                     for s in (got["setups"][0] or {}).get("setups", []) if s.get("hostId", "local") == "local"]
    if env == "local":
        card = local_card()
        h.update(tools=card["tools"], ros=card["ros"], gpus=card["gpus"], disk_free_gb=card["disk_free_gb"], detail="probed")
    else:
        h["detail"] = "declared" if declared.get("tools") is not None or declared.get("gpu") else "unknown"
        h["tools"] = sorted(declared.get("tools") or [])
        h["gpus"] = [{"name": str(declared["gpu"])}] if declared.get("gpu") else []
    for k in ("max_agents", "disabled"):
        if declared.get(k) is not None:
            h[k] = declared[k]
    h["roles"] = sorted(str(r).strip().lower() for r in (declared.get("roles") or []) if str(r).strip())
    return h


def declared_host(name, d):
    """Orca 밖의 호스트를 설정에 적은 값으로만 만든 항목(자원 수치·프로젝트·에이전트는 모른다)."""
    return {"name": name, "environment": "", "kind": "declared", "ssh_only": True, "reachable": True, "machine": "", "platform": str(d.get("os") or ""),
            "detail": "declared" if d.get("tools") is not None or d.get("gpu") else "unknown",
            "tools": sorted(d.get("tools") or []), "gpus": [{"name": str(d["gpu"])}] if d.get("gpu") else [],
            "roles": sorted(str(r).strip().lower() for r in (d.get("roles") or []) if str(r).strip()),
            "agent_clis": [], "projects": [], "agents_open": 0, "agents_working": 0,
            **{k: d[k] for k in ("max_agents", "disabled") if d.get(k) is not None},
            "notes": ["Orca에 연결돼 있지 않다(설정에 적은 값). 프로젝트·에이전트는 다루지 못하고 ssh로 명령만 보낸다 — 확인: hosts.py probe " + name]}


REMOTE_PROBE = r"""
echo "host=$(hostname 2>/dev/null)"; echo "user=$(id -un 2>/dev/null)"; echo "os=$(uname -s 2>/dev/null)"
echo "cores=$(nproc 2>/dev/null)"; echo "mem_kb=$(awk '/MemTotal/{print $2}' /proc/meminfo 2>/dev/null)"
echo "disk_kb=$(df -Pk "$HOME" 2>/dev/null | awk 'NR==2{print $4}')"
if command -v nvidia-smi >/dev/null 2>&1; then nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv,noheader,nounits 2>/dev/null | sed 's/^/gpu=/'; fi
for t in docker podman python3 uv conda tmux git; do command -v "$t" >/dev/null 2>&1 && echo "tool=$t"; done
echo "python=$(python3 --version 2>&1 | head -1)"
if command -v docker >/dev/null 2>&1; then echo "docker_runtimes=$(docker info --format '{{range $k,$v := .Runtimes}}{{$k}} {{end}}' 2>/dev/null)"; fi
"""


def probe_bytes():
    """원격 sh에 보낼 탐침 스크립트(바이트, 줄 끝 LF). text 모드로 보내면 Windows에서 줄 끝이 CRLF가 돼 원격 sh가 문법 오류를 낸다."""
    return REMOTE_PROBE.replace("\r\n", "\n").encode("utf-8")


def ssh_probe(name, declared, users=()):
    """ssh로 그 컴퓨터에 들어가 읽기만 한다 → (결과 dict | None, 시도 기록[]). 접속 계정 후보를 차례로 써 본다.
    암호를 묻지 않는다(BatchMode): 키·tailnet 정책으로 들어갈 수 있는 계정만 통과한다."""
    target = str(declared.get("ssh") or name)
    cands = [u for u in ([declared.get("ssh_user")] if declared.get("ssh_user") else []) + list(users) if u]
    cands = list(dict.fromkeys(cands)) or [None]          # 후보가 없으면 ssh 설정의 기본 계정
    if not declared.get("ssh_user") and None not in cands:
        cands.append(None)
    ssh = (os.environ.get("KIT_SSH") or "ssh").split()
    tries = []
    for u in cands:
        dest = f"{u}@{target}" if u and "@" not in target else target
        try:
            r = subprocess.run(ssh + ["-o", "BatchMode=yes", "-o", "ConnectTimeout=8", dest, "sh", "-s"],
                               input=probe_bytes(), capture_output=True, timeout=45)
            r.stdout, r.stderr = (x.decode("utf-8", "replace").replace("\r\n", "\n") for x in (r.stdout or b"", r.stderr or b""))
        except (OSError, subprocess.TimeoutExpired) as e:
            tries.append((u, f"실행 실패: {str(e)[:80]}"))
            continue
        if r.returncode != 0 or "host=" not in r.stdout:
            tries.append((u, (r.stderr.strip().splitlines() or ["응답 없음"])[-1][:160]))
            continue
        kv = {}
        for ln in r.stdout.splitlines():
            if "=" in ln:
                k_, v = ln.split("=", 1)
                kv.setdefault(k_, []).append(v.strip())
        gpus = []
        for g in kv.get("gpu", []):
            bits = [b.strip() for b in g.split(",")]
            if bits and bits[0]:
                gpus.append({"name": bits[0], **({"mem_gb": round(float(bits[1]) / 1024, 1), "used_gb": round(float(bits[2]) / 1024, 1)}
                                               if len(bits) > 2 and bits[1].replace(".", "").isdigit() and bits[2].replace(".", "").isdigit() else {})})
        one = lambda k_: (kv.get(k_) or [""])[0]  # noqa: E731
        num = lambda k_: float(one(k_)) if one(k_).replace(".", "").isdigit() else 0  # noqa: E731
        res = {"name": name, "user_ok": u, "machine": one("host"), "os": one("os").lower(), "cores": int(num("cores")) or None,
               "mem_total_gb": round(num("mem_kb") / 1024 / 1024, 1) or None, "disk_free_gb": round(num("disk_kb") / 1024 / 1024) or None,
               "gpus": gpus, "tools": sorted(kv.get("tool", [])), "python": one("python"),
               "docker_gpu": "nvidia" in one("docker_runtimes").split() if "docker" in kv.get("tool", []) else None}
        tries.append((u, "접속됨"))
        return res, tries
    return None, tries


def show_probe(name, res, tries, declared):
    for u, why in tries:
        print(f"  접속 {u or '(ssh 기본 계정)'}: {why}")
    if res is None:
        print(f"✗ {name}: 들어가지 못했다. 접속 계정이 다르면 `--user <계정>`으로 후보를 주거나 hosts.yaml 그 호스트 항목에 ssh_user를 적는다"
              "(계정은 그 파일에만 둔다 — 저장소·명세·보고서에 적지 않는다). 정책에 막힌 것이면(tailnet ACL 등) 그 계정으로는 못 들어간다는 뜻이다")
        return
    gp = ", ".join(g["name"] + (f" {g['mem_gb']}GB(사용 {g['used_gb']})" if "mem_gb" in g else "") for g in res["gpus"]) or "없음"
    dg = {True: "있음", False: "없음(컨테이너에서 GPU를 못 쓴다)", None: "docker 없음"}[res["docker_gpu"]]
    print(f"● {name}  [{res['machine']} · {res['os']}]")
    print(f"    자원      {res['cores']}코어 · 메모리 {res['mem_total_gb']}GB · 디스크 {res['disk_free_gb']}GB 남음")
    print(f"    환경      GPU {gp} · Docker GPU 런타임 {dg} · {res['python'] or 'python3 없음'}")
    print(f"    도구      {', '.join(res['tools']) or '없음'}")
    entry = {"tools": res["tools"], **({"gpu": gp} if res["gpus"] else {}), **({"roles": declared["roles"]} if declared.get("roles") else {})}
    print(f"\nhosts.yaml에 옮겨 적을 꼴(접속 계정 ssh_user는 손으로, 이 파일에만):\n  \"{name}\": " + json.dumps(entry, ensure_ascii=False))


def probe(cfg):
    listing, why = orca_json(["host", "list"])
    if listing is None:
        raise SystemExit(f"오류: orca host list 실패 — {why}")
    targets, ssh = [], []
    for row in listing.get("hosts", []):
        if row.get("kind") == "local":
            targets.append((row.get("machineName") or "local", "local"))
        elif row.get("kind") == "environment":
            targets.append((row.get("name"), row.get("id")))
        elif row.get("kind") == "ssh":
            ssh.append({"name": row.get("name"), "kind": "ssh", "reachable": False, "environment": "",
                        "reason": "SSH 대상은 마스터에서 프로젝트·에이전트를 다룰 수 없다. 그 컴퓨터에서 `orca serve`를 띄워 페어링한다"})
    with cf.ThreadPoolExecutor(max_workers=max(1, len(targets))) as ex:
        hosts = list(ex.map(lambda t: probe_one(t[0], t[1], cfg["hosts"].get(t[0]) or {}), targets))
    # Orca에 연결되지 않았지만 설정에 적어 둔 호스트(학습 전용 장비 등): ssh로 명령만 보낼 수 있다. 접속 계정은 캐시에 담지 않는다
    seen = {t[0] for t in targets}
    extra = [declared_host(n, d) for n, d in cfg["hosts"].items() if n not in seen and isinstance(d, dict)]
    ssh = [x for x in ssh if x["name"] not in {e["name"] for e in extra}]
    data = {"collected_at": int(time.time()), "hosts": hosts + extra + ssh}
    cp = cache_path()
    cp.parent.mkdir(parents=True, exist_ok=True)
    tmp = cp.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(cp)
    return data


def inventory(cfg, refresh=False):
    cp = cache_path()
    if not refresh and cp.is_file():
        try:
            data = json.loads(cp.read_text(encoding="utf-8"))
            if time.time() - data.get("collected_at", 0) < cfg["policy"]["cache_minutes"] * 60:
                return data
        except ValueError:
            pass
    return probe(cfg)


# ───────────────────────── 판정

def full_reasons(h, policy):
    """자리가 없는 이유(없으면 빈 목록). 열려만 있는 에이전트는 세지 않고 일하는 에이전트만 센다."""
    f, out = policy["full"], []
    if h.get("mem_avail_gb") is not None and h["mem_avail_gb"] < f["mem_free_gb"]:
        out.append(f"남은 메모리 {h['mem_avail_gb']}GB < {f['mem_free_gb']}GB")
    elif h.get("mem_percent") and h["mem_percent"] > f["mem_percent"]:
        out.append(f"메모리 사용 {h['mem_percent']}% > {f['mem_percent']}%")
    # Windows는 부하 평균을 0으로 준다 → 판단에 쓰지 않는다
    if h.get("cores") and h.get("load1") and h.get("platform") != "win32" and h["load1"] / h["cores"] > f["load_per_core"]:
        out.append(f"부하 {h['load1']:.1f} / {h['cores']}코어 > {f['load_per_core']}")
    cap = h.get("max_agents") or f["agents"]
    if h.get("agents_working", 0) >= cap:
        out.append(f"일하는 에이전트 {h['agents_working']}개 ≥ 상한 {cap}")
    return out


def parse_needs(text):
    needs = [n.strip().lower() for n in (text or "").replace(" ", ",").split(",") if n.strip()]
    return needs


def missing(h, needs):
    """(없는 것, 모르는 것). 다른 호스트의 도구는 적어 둔 것만 안다 → 안 적혀 있으면 '모름'."""
    miss, unknown = [], []
    known = h.get("detail") in ("probed", "declared")
    for n in needs:
        if n.startswith("os="):
            if h.get("platform") != n[3:]:
                miss.append(n)
        elif n == "gpu":
            if not h.get("gpus"):
                (miss if known else unknown).append(n)
        elif n.startswith("agent="):
            if n[6:] not in (h.get("agent_clis") or []):
                miss.append(n)
        elif n.startswith("role="):   # 사람이 설정에 적은 쓰임새(학습·시뮬 전용 장비 등). 적지 않은 호스트는 그 역할이 아니다
            if n[5:] not in (h.get("roles") or []):
                miss.append(n)
        elif n not in [t.lower() for t in h.get("tools", [])]:
            (miss if known else unknown).append(n)
    return miss, unknown


def headroom(h):
    """여유가 큰 호스트가 앞에 오게 하는 정렬 키."""
    return (h.get("agents_working", 0), -(h.get("mem_avail_gb") or 0))


def find_project(hosts, key):
    """프로젝트 열쇠(ID·이름·폴더 이름) → [(호스트, 설치 항목)], 그리고 이름으로만 맞췄는지."""
    k = key.strip().lower()
    by_id = [(h, p) for h in hosts for p in h.get("projects", []) if p["id"].lower() == k or p["id"].lower().endswith("/" + k)]
    if by_id:
        ids = {p["id"] for _, p in by_id}
        return [(h, p) for h in hosts for p in h.get("projects", []) if p["id"] in ids], False
    by_name = [(h, p) for h in hosts for p in h.get("projects", [])
               if k in (p["name"].lower(), Path(p["path"].replace("\\", "/")).name.lower())]
    if not by_name:
        return [], False
    shared = {p["id"] for _, p in by_name if not p["id"].startswith("repo:")}   # repo:<uuid>는 호스트마다 다른 ID다
    if shared:
        return [(h, p) for h in hosts for p in h.get("projects", []) if p["id"] in shared or (h, p) in by_name], False
    return by_name, len({h["name"] for h, _ in by_name}) > 1


def place(data, cfg, project="", needs=()):
    pol = cfg["policy"]
    # Orca 밖(ssh 전용) 호스트에는 프로젝트를 둘 수 없다 → 자원 작업(프로젝트 없이)일 때만 후보다
    usable = [h for h in data["hosts"] if h.get("reachable") and not h.get("disabled") and not (project and h.get("ssh_only"))]
    skipped = [{"host": h["name"], "why": h.get("reason") or ("설정에서 꺼 둠" if h.get("disabled") else
                                                               "Orca 밖(ssh 전용): 프로젝트를 둘 수 없다" if h.get("ssh_only") else "연결 안 됨")}
               for h in data["hosts"] if h not in usable]
    rows = []
    for h in usable:
        miss, unknown = missing(h, needs)
        rows.append({"h": h, "full": full_reasons(h, pol), "miss": miss, "unknown": unknown})
    homes, guessed = find_project(usable, project) if project else ([], False)
    home_names = [h["name"] for h, _ in homes]
    res = {"project": project, "needs": list(needs), "existing": [{"host": h["name"], "path": p["path"], "id": p["id"]} for h, p in homes],
           "skipped": skipped, "guessed_by_name": guessed, "choice": None, "action": "", "why": [], "alternatives": []}

    def fit(r):
        return not r["full"] and not r["miss"] and not r["unknown"]

    at_home = sorted([r for r in rows if r["h"]["name"] in home_names], key=lambda r: headroom(r["h"]))
    ok_home = [r for r in at_home if fit(r)]
    others = sorted([r for r in rows if r["h"]["name"] not in home_names and fit(r)], key=lambda r: headroom(r["h"]))
    if ok_home:
        r = ok_home[0]
        res.update(choice=r["h"]["name"], action="reuse")
        res["why"].append("프로젝트가 이미 올라가 있고 자리가 있다 → 새로 만들 것 없음")
        res["alternatives"] = [x["h"]["name"] for x in ok_home[1:]]
    elif at_home and others:
        r = others[0]
        res.update(choice=r["h"]["name"], action="new-environment")
        for x in at_home:
            res["why"].append(f"기존 호스트 {x['h']['name']}: " + "; ".join(x["full"] + ["없음 " + m for m in x["miss"]] + ["확인 필요 " + u for u in x["unknown"]]))
        res["why"].append("요구를 이미 갖추고 자리가 있는 다른 호스트에 새 환경을 만든다(일시적인 혼잡이면 기다리는 편이 싸다)")
        res["alternatives"] = [x["h"]["name"] for x in others[1:]]
    elif not at_home and others:
        r = others[0]
        res.update(choice=r["h"]["name"], action="new-environment" if project else "run")
        res["why"].append(("어느 호스트에도 없는 프로젝트다. " if project else "") + "요구를 이미 갖춘 호스트 가운데 여유가 가장 크다")
        res["alternatives"] = [x["h"]["name"] for x in others[1:]]
    else:
        res["action"] = "none"
        for x in rows:
            bits = x["full"] + ["없음 " + m for m in x["miss"]] + ["확인 필요 " + u for u in x["unknown"]]
            res["why"].append(f"{x['h']['name']}: " + ("; ".join(bits) or "조건은 맞지만 후보에서 빠짐"))
        build = sorted([x for x in rows if not x["full"] and (x["miss"] or x["unknown"])], key=lambda r: (len(r["miss"]), headroom(r["h"])))
        if build:
            b = build[0]
            res["build"] = {"host": b["h"]["name"], "missing": b["miss"], "unknown": b["unknown"]}
    if res["choice"]:
        h = next(x for x in usable if x["name"] == res["choice"])
        res["on"] = "" if h["environment"] == "local" else h["environment"]
        if h.get("ssh_only"):
            res["via"] = "ssh"
        if res["action"] == "new-environment" and homes:
            res["command"] = (f"orca project setup-clone --project {homes[0][1]['id']} --host "
                              + ("local" if h["environment"] == "local" else f"runtime:{h['environment']}")
                              + " --url <클론 주소> --destination <부모 폴더 절대 경로>")
    return res


def dupes(data):
    seen = {}
    for h in data["hosts"]:
        for p in h.get("projects", []):
            if not p["id"].startswith("repo:"):
                seen.setdefault(p["id"], []).append((h["name"], p["path"]))
    return {k: v for k, v in seen.items() if len({n for n, _ in v}) > 1}


# ───────────────────────── 출력

def show_list(data, cfg):
    age = int(time.time() - data["collected_at"])
    print(f"호스트 {len(data['hosts'])}대 (수집 {age // 60}분 {age % 60}초 전)\n")
    for h in data["hosts"]:
        if not h.get("reachable"):
            print(f"✗ {h['name']}  [{h['kind']}]  쓸 수 없음: {h.get('reason', '')}\n")
            continue
        full = full_reasons(h, cfg["policy"])
        mark = "꺼 둠" if h.get("disabled") else ("자리 없음: " + "; ".join(full) if full else "자리 있음")
        if h.get("ssh_only"):
            mark = "꺼 둠" if h.get("disabled") else "ssh 전용(Orca 밖 · 자원 수치 모름)"
        print(f"● {h['name']}  [{h.get('machine', '') or '설정에 적은 호스트'} · {h.get('platform', '') or '?'}]  {mark}")
        if h.get("cores"):
            load = "" if h.get("platform") == "win32" else f" · 부하 {h.get('load1') or 0:.1f}"
            print(f"    자원      {h['cores']}코어 · 메모리 {h['mem_avail_gb']}/{h['mem_total_gb']}GB 남음({h['mem_percent']}% 사용){load}"
                  + (f" · 디스크 {h['disk_free_gb']}GB 남음" if h.get("disk_free_gb") is not None else ""))
        gp = ", ".join(g["name"] + (f" {g['mem_gb']}GB(사용 {g['used_gb']})" if "mem_gb" in g else "") for g in h.get("gpus", []))
        src = {"probed": "", "declared": " (설정에 적은 값)", "unknown": " — 아직 모름: 그 호스트에서 `hosts.py card`를 돌려 hosts.yaml에 적는다"}[h.get("detail", "unknown")]
        if h.get("detail", "unknown") == "unknown":
            print(f"    환경      GPU·도구{src}")
        else:
            print(f"    환경      GPU {gp or '없음'} · 도구 {', '.join(h.get('tools', [])) or '없음'}{src}")
        if h.get("roles"):
            print(f"    역할      {', '.join(h['roles'])} (설정에 적은 값)")
        print(f"    에이전트  CLI {', '.join(h.get('agent_clis', [])) or '없음'} · 열림 {h.get('agents_open', 0)} (일하는 중 {h.get('agents_working', 0)})")
        names = [p["name"] for p in h.get("projects", [])]
        print(f"    프로젝트  {len(names)}개: " + ", ".join(names[:12]) + (" …" if len(names) > 12 else ""))
        for n in h.get("notes", []):
            print(f"    참고      {n}")
        print()
    d = dupes(data)
    if d:
        print("같은 프로젝트가 두 호스트 이상에 올라가 있다(중복 환경 후보):")
        for pid, rows in d.items():
            print(f"  {pid}: " + " · ".join(f"{n} {p}" for n, p in rows))


def show_place(res):
    head = (f"프로젝트 '{res['project']}'" if res["project"] else "자원 작업") + (f" · 요구 {', '.join(res['needs'])}" if res["needs"] else "")
    print(head)
    if res["existing"]:
        print("  이미 있는 곳: " + " · ".join(f"{e['host']} {e['path']}" for e in res["existing"]))
        if res["guessed_by_name"]:
            print("  (ID가 호스트마다 달라 이름으로 맞췄다. 같은 프로젝트인지 확인한다)")
    label = {"reuse": "기존 환경 재사용", "new-environment": "새 환경 필요", "run": "실행할 곳", "none": "보낼 곳 없음"}[res["action"]]
    print(f"  판정: {label}" + (f" → {res['choice']}" + ("  (ssh 전용 — Orca 밖이라 명령만 보낸다. 접속은 hosts.yaml의 ssh·ssh_user, 확인은 hosts.py probe)" if res.get("via") == "ssh"
                                                      else f"  (--on {res['on']})" if res.get("on") else "  (이 컴퓨터)") if res["choice"] else ""))
    for w in res["why"]:
        print(f"    - {w}")
    if res.get("command"):
        print(f"  새 환경을 만들려면(이 도구는 실행하지 않는다):\n    {res['command']}")
    if res.get("build"):
        b = res["build"]
        print(f"  환경을 새로 갖춘다면 {b['host']}가 가장 가깝다: 없는 것 {', '.join(b['missing']) or '-'}"
              + (f" · 확인 필요 {', '.join(b['unknown'])}" if b["unknown"] else ""))
    if res["alternatives"]:
        print("  다음 후보: " + ", ".join(res["alternatives"]))
    for s in res["skipped"]:
        print(f"  제외: {s['host']} — {s['why']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="호스트 대장과 배치(읽기 전용)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("list", help="호스트별 자원·에이전트·프로젝트")
    pp = sub.add_parser("place", help="프로젝트나 자원 작업을 보낼 호스트(있는 환경 먼저)")
    pp.add_argument("--project", default="", help="프로젝트 ID(github:owner/repo)·이름·폴더 이름")
    pp.add_argument("--needs", default="", help="쉼표 목록: gpu, 도구 이름(docker·ros2 …), os=linux|win32|darwin, agent=<CLI>, role=<역할>")
    pd = sub.add_parser("dupes", help="두 호스트 이상에 올라가 있는 프로젝트")
    pc = sub.add_parser("card", help="이 컴퓨터의 도구·GPU·디스크(다른 호스트에서 돌려 hosts.yaml에 옮겨 적는다)")
    pb = sub.add_parser("probe", help="ssh로 그 컴퓨터에 들어가 GPU·Docker GPU 런타임·Python·도구를 한 번에 본다(읽기만)")
    pb.add_argument("name", help="hosts.yaml의 호스트 이름(없으면 ssh 대상 이름 그대로)")
    pb.add_argument("--user", default="", help="접속 계정 후보(쉼표). hosts.yaml ssh_user가 먼저다")
    for p in (pl, pp, pd, pc, pb):
        p.add_argument("--json", action="store_true")
    for p in (pl, pp, pd):
        p.add_argument("--refresh", action="store_true", help="캐시를 쓰지 않고 다시 수집")
    a = ap.parse_args(argv)
    if a.cmd == "card":
        card = local_card()
        if a.json:
            print(json.dumps(card, ensure_ascii=False, indent=1))
        else:
            gp = ", ".join(f"{g['name']} {g['mem_gb']}GB" for g in card["gpus"]) or "없음"
            print(f"{card['machine']}: GPU {gp} · 디스크 {card['disk_free_gb']}GB 남음\n  도구: {', '.join(card['tools']) or '없음'}"
                  + (f"\n  ROS: {', '.join(card['ros'])}" if card["ros"] else ""))
            print("\nhosts.yaml에 옮겨 적을 꼴:\n  " + json.dumps({"tools": card["tools"], **({"gpu": gp} if card["gpus"] else {})}, ensure_ascii=False))
        return 0
    cfg = load_config()
    if a.cmd == "probe":
        dec = cfg["hosts"].get(a.name) or {}
        res, tries = ssh_probe(a.name, dec if isinstance(dec, dict) else {}, [u.strip() for u in a.user.split(",") if u.strip()])
        if a.json:
            print(json.dumps({"result": res, "tries": [{"user": u, "outcome": w} for u, w in tries]}, ensure_ascii=False, indent=1))
        else:
            show_probe(a.name, res, tries, dec if isinstance(dec, dict) else {})
        return 0 if res else 1
    data = inventory(cfg, a.refresh)
    if a.cmd == "list":
        print(json.dumps(data, ensure_ascii=False, indent=1)) if a.json else show_list(data, cfg)
        return 0
    if a.cmd == "dupes":
        d = dupes(data)
        if a.json:
            print(json.dumps(d, ensure_ascii=False, indent=1))
        else:
            for pid, rows in d.items():
                print(f"{pid}: " + " · ".join(f"{n} {p}" for n, p in rows))
            if not d:
                print("두 호스트 이상에 올라간 프로젝트가 없다")
        return 0
    if not a.project and not a.needs:
        ap.error("place: --project나 --needs 가운데 하나는 줘야 한다")
    res = place(data, cfg, a.project, parse_needs(a.needs))
    print(json.dumps(res, ensure_ascii=False, indent=1)) if a.json else show_place(res)
    return 0 if res["choice"] else 1


if __name__ == "__main__":
    sys.exit(main())
