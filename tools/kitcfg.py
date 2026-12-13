#!/usr/bin/env python3
"""셸 스크립트용 kit.yaml 값 읽기.  사용: kitcfg.py <점 경로> [기본값]   예) kitcfg.py orca.work_run
목록 값은 공백으로 이어 출력한다. 모듈 키 목록은 'modules.keys'.
  kitcfg.py --brief [절 ...]   주석·빈 값을 뺀 설정 요약(세션이 kit.yaml을 통째로 읽지 않게: 주석이 본문의 대부분이다). 절 이름을 주면 그 절만."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

repo = kitlib.repo_root()
cfg = kitlib.load_config(repo)


def _brief(v):
    """빈 값(None · '' · [] · {})을 뺀 사본. 다 빠지면 None."""
    if isinstance(v, dict):
        out = {k: b for k, b in ((k, _brief(x)) for k, x in v.items()) if b is not None}
        return out or None
    if isinstance(v, list):
        out = [b for b in (_brief(x) for x in v) if b is not None]
        return out or None
    return None if v is None or v == "" else v


if len(sys.argv) > 1 and sys.argv[1] == "--brief":
    want = sys.argv[2:]
    data = _brief({k: v for k, v in cfg.items() if not want or k in want}) or {}
    print(f"# kit.yaml 요약(주석·빈 값 제외{'' if not want else ', 절: ' + ' '.join(want)}). 한 값만: kitcfg.py <점 경로>")
    for k, v in data.items():      # 절마다 한 덩어리, 잎은 한 줄로
        print(kitlib.yaml.safe_dump({k: v}, allow_unicode=True, sort_keys=False, width=200, default_flow_style=None).rstrip())
    sys.exit(0)
if len(sys.argv) < 2:
    sys.exit(__doc__)
key = sys.argv[1]
default = sys.argv[2] if len(sys.argv) > 2 else ""
if key == "modules.keys":
    print(" ".join(str(m["key"]) for m in cfg.get("modules") or [] if str(m.get("key")) not in ("common", "system")))
    sys.exit(0)
v = kitlib.cfg_get(cfg, key, default)
if isinstance(v, list):
    print(" ".join(str(x) for x in v))
elif isinstance(v, bool):
    print("true" if v else "false")
else:
    print("" if v is None else v)
