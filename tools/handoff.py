#!/usr/bin/env python3
"""매니저 인계 메모를 한 번의 호출로 만든다(초안 → 채움 → 커밋 → 마스터 알림).

  python3 orchestration/tools/handoff.py                       # 초안을 화면에 보인다(파일을 쓰지 않는다)
  python3 orchestration/tools/handoff.py --note '<도구가 모르는 것>' [--note …] --commit --send
      # orchestration/state/handoff/manager.md에 쓰고 [L0]로 커밋한 뒤 마스터에 '인계 준비 완료'를 보낸다

도구가 아는 것(보류와 그 사유, 사용자 결정 대기, 최근 [판단] 전이, 미처리 메일, 진행 중 워커 수)은 스스로 채운다.
매니저는 도구가 모르는 것만 --note로 넘긴다(한 줄씩): 진행 중인 판단과 그 이유, 마스터에게 약속하고 아직 안 한 것,
워커에게 준 답 가운데 명세에 반영하지 않은 것, 이 프로젝트에서 겪은 함정.
왜: 교체 한 번에 메모 작성·커밋·알림으로 호출이 여럿 들고, 그 호출들은 가장 큰 문맥(교체 직전)에서 일어난다.
"""
import argparse
import datetime as dt
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kitlib  # noqa: E402

REL = "orchestration/state/handoff/manager.md"


def recent_judgments(repo, hours=3, limit=8):
    """최근 [판단] 전이(advance가 매니저에게 남긴 줄) → ['<시각> <작업>: <글>'] (같은 작업은 마지막 것만)."""
    try:
        import store
        evs = store.events(repo, "advance:판단")
    except Exception:  # noqa: BLE001
        return []
    cut = (dt.datetime.now() - dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%S")
    last = {}
    for e in evs:
        if str(e.get("ts", "")) >= cut:
            last[str(e.get("task") or "?")] = e
    rows = sorted(last.values(), key=lambda e: str(e.get("ts")))[-limit:]
    return [f"{str(e.get('ts', ''))[11:16]} {e.get('task') or '?'}: {' '.join(str(e.get('text') or '').split())[:200]}" for e in rows]


def draft(repo, cfg, notes, orca=True):
    import status
    _, tasks = kitlib.all_tasks(repo, cfg)
    held = [(i, str(t["hold"])) for i, t in tasks.items() if t.get("hold") and str(t.get("status", "")).lower() != "merged"]
    dec = status.pending_decisions(repo, cfg)
    wr, mr = kitlib.cfg_get(cfg, "orca.work_run", ""), kitlib.cfg_get(cfg, "orca.master_run", "")
    live, unread = None, []
    if orca and wr:
        ws, err = status.all_workers(wr)
        if not err:
            live = sum(1 for w in ws if str(w.get("state")) not in kitlib.SETTLED_WORKER_STATES)
        msgs, merr = status.inbox(wr, 50)
        if not merr:
            unread = [m for m in msgs if kitlib.msg_handled(m) is False and m.get("type") in ("question", "escalation", "status", "reply")]
    out = [f"# 매니저 인계 메모 ({dt.datetime.now():%Y-%m-%d %H:%M})", "",
           "진행 중 워커·투입 가능·메일함은 `python3 orchestration/tools/status.py`가 보여 준다. 여기에는 그것으로 알 수 없는 것만 있다.", "",
           "## 도구가 모르는 것 (앞 매니저가 적음)"]
    out += [f"- {' '.join(n.split())}" for n in notes] or ["- (없음: 앞 매니저가 적지 않았다 — 아래 자동 항목과 status.py로 파악한다)"]
    out += ["", "## 보류 중인 작업과 사유"] + ([f"- {i}: {why}" for i, why in held] or ["- 없음"])
    out += ["", "## 사용자 결정 대기"] + ([f"- {d['text']}" + (f" ({d['days']}일째)" if d.get("days") else "") for d in dec] or ["- 없음"])
    j = recent_judgments(repo)
    out += ["", "## 최근 [판단] 줄 (처리했는지 확인할 것)"] + ([f"- {x}" for x in j] or ["- 없음"])
    if unread:
        out += ["", "## 작업 Run 메일함의 미처리 메일"] + [f"- [{m.get('type')}] {m.get('id')} {str(m.get('subject') or '')[:80]}" for m in unread[:10]]
    out += ["", f"진행 중 워커 {live if live is not None else '?'} · 작업 Run {wr or '?'} · 마스터 Run {mr or '?'}", ""]
    return "\n".join(out), live


CTX_REL = "orchestration/state/manager_ctx.tsv"


def ctx_record(repo, cfg):
    """넘기는 매니저 세션의 '기본 문맥 → 마지막 문맥 · 호출 수 · 증가분 구성'을 한 줄 남긴다(판마다 견주는 자료) → 화면에 보일 줄 | None.
    칸: 시각, 세션, 기본(토큰), 마지막(토큰), 호출 수, 걸린 분, 갈래별 글자 수(JSON)."""
    import json
    import time
    import usage
    ms = usage.root_session(repo, cfg, "manager", since=time.time() - 6 * 3600)
    if not ms or ms["kind"] != "claude":
        return None
    gr = usage.growth(ms["file"])
    su = usage.summarize(ms["kind"], ms["file"]) or {}
    if not gr or not gr["calls"]:
        return None
    mix = usage.growth_mix(gr)
    mins = int(max(0, (su.get("end") or 0) - (su.get("first") or 0)) // 60) if su.get("end") and su.get("first") else 0
    f = repo / CTX_REL
    f.parent.mkdir(parents=True, exist_ok=True)
    new = not f.is_file()
    with open(f, "a", encoding="utf-8") as fh:
        if new:
            fh.write("# ts\tsession\tbase\tlast\tcalls\tminutes\tmix\traw_chars\tspecs_written\thook_chars\tinput_chars\tfiles\n")
        hook = usage.hook_injection(ms["file"])[0]
        fh.write("\t".join([time.strftime("%Y-%m-%d %H:%M"), Path(ms["file"]).stem[:8], str(gr["first"]), str(gr["last"]), str(su.get("calls") or gr["calls"]),
                            str(mins), json.dumps(mix, ensure_ascii=False), str(gr.get("raw") or 0), str(gr.get("wrote") or 0), str(hook), str(gr.get("sent") or 0),
                            json.dumps([list(x) for x in gr.get("files") or []], ensure_ascii=False)]) + "\n")
    # 역할 경계의 회귀 신호: 매니저가 요약 도구를 거치지 않고 직접 읽은 양과 손으로 쓴 명세 파일 수(판마다 견준다)
    edge = (f" · 직접 읽기 {gr['raw'] / 1000:.0f}천 자({gr.get('raw_n', 0)}회)" if gr.get("raw") else "") + (f" · 손으로 쓴 명세 {gr['wrote']}개" if gr.get("wrote") else "")
    edge += f" · 도구 입력 {gr['sent'] / 1000:.0f}천 자" if (gr.get("sent") or 0) >= 5000 else ""
    ft = usage.files_text(gr.get("files"))
    edge += f" · 파일 {ft}" if ft else ""      # 어느 문서·명세가 키웠는가(파일별)
    return (f"이 매니저의 문맥: 기본 {gr['first'] // 1000}k → {gr['last'] // 1000}k (+{max(0, gr['last'] - gr['first']) // 1000}k) · 호출 {su.get('calls') or gr['calls']}"
            + (f" · {mins}분" if mins else "") + (f" · {usage.mix_text(mix)}" if usage.mix_text(mix) else "") + edge + f" → {CTX_REL}")


def _files(cell):
    """교체 기록의 파일 칸(JSON) → [(경로, 글자, 횟수)]. 예전 줄(칸 없음)·깨진 칸은 []."""
    import json
    try:
        v = json.loads(cell) if cell.strip() else []
        return [(str(x[0]), int(x[1]), int(x[2])) for x in v if isinstance(x, list) and len(x) >= 3]
    except (ValueError, TypeError):
        return []


def ctx_rows(repo, n=5):
    """최근 교체 기록 → [{ts, session, base, last, calls, minutes, mix}]."""
    import json
    out = []
    try:
        lines = (Path(repo) / CTX_REL).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        c = ln.split("\t")
        if ln.startswith("#") or len(c) < 7:
            continue
        try:
            num = lambda i: int(c[i]) if len(c) > i and c[i].strip().isdigit() else 0  # noqa: E731 — 뒤 칸은 v0.29부터
            out.append({"ts": c[0], "session": c[1], "base": int(c[2]), "last": int(c[3]), "calls": int(c[4]), "minutes": int(c[5]), "mix": json.loads(c[6]),
                        "raw": num(7), "wrote": num(8), "hook": num(9), "sent": num(10), "files": _files(c[11] if len(c) > 11 else "")})
        except ValueError:
            continue
    return out[-n:]


def main(argv=None):
    ap = argparse.ArgumentParser(description="매니저 인계 메모(초안 자동 + --note로 채움 → 커밋 → 마스터 알림)")
    ap.add_argument("--note", action="append", default=[], help="도구가 모르는 것 한 줄(여러 번 줄 수 있다)")
    ap.add_argument("--commit", action="store_true", help="메모를 쓰고 [L0]로 커밋한다")
    ap.add_argument("--send", action="store_true", help="마스터 Run에 '인계 준비 완료'를 question으로 보낸다(--commit과 함께)")
    ap.add_argument("--write", action="store_true", help="파일만 쓴다(커밋하지 않는다)")
    ap.add_argument("--no-orca", dest="no_orca", action="store_true")
    ap.add_argument("--repo"), ap.add_argument("--config")
    a = ap.parse_args(argv)
    repo = kitlib.repo_root(a.repo)
    cfg = kitlib.load_config(repo, a.config)
    text, live = draft(repo, cfg, a.note, orca=not a.no_orca)
    if a.send and not a.commit:
        print("--send는 --commit과 함께 쓴다(커밋되지 않은 메모는 새 매니저가 다른 판을 볼 수 있다)", file=sys.stderr)
        return 2
    if not (a.commit or a.write):
        print(text)
        print(f"(초안이다. 쓰려면 --note '<도구가 모르는 것>' … --commit --send — 파일: {REL})")
        return 0
    p = repo / REL
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    print(f"인계 메모: {REL} ({len(text.splitlines())}줄, 직접 적은 것 {len(a.note)}줄)")
    if not a.commit:
        return 0
    g = lambda *x: subprocess.run(["git", "-C", str(repo), *x], capture_output=True, text=True)  # noqa: E731
    g("add", "-f", "--", REL)
    trailer = os.environ.get("KIT_TRAILER", "").strip()
    c = g("commit", "-q", "-m", "[L0] 매니저 인계 메모" + (f"\n\n{trailer}" if trailer else ""), "--", REL)
    if c.returncode != 0 and "nothing to commit" not in (c.stdout + c.stderr) and g("diff", "--quiet", "HEAD", "--", REL).returncode != 0:
        print(f"커밋 실패: {' '.join((c.stderr or c.stdout).split())[:200]}", file=sys.stderr)
        return 1
    print("커밋: " + g("rev-parse", "--short", "HEAD").stdout.strip())
    try:
        line = ctx_record(repo, cfg)
        if line:
            print(line)
    except Exception:  # noqa: BLE001 — 기록을 못 남겨도 인계는 계속한다
        pass
    if a.send:
        mr = kitlib.cfg_get(cfg, "orca.master_run", "")
        if not mr:
            print("kit.yaml orca.master_run이 비어 있어 알리지 못했다 — 마스터에 직접 알린다", file=sys.stderr)
            return 1
        body = f"메모 {REL} · 진행 중 {live if live is not None else '?'} · 직접 적은 것 {len(a.note)}줄. 마스터: kit.py bootstrap --step swap"
        r = subprocess.run([kitlib.orca_cli(), "orchestration", "send", "--to", f"run:{mr}", "--type", "question",
                            "--subject", "인계 준비 완료", "--body", body, "--json"], capture_output=True, text=True)
        if r.returncode != 0:
            print(f"전송 실패: {' '.join((r.stderr or r.stdout).split())[:200]} — 같은 내용을 send --to run:{mr} --type question으로 보낸다", file=sys.stderr)
            return 1
        print("마스터에 '인계 준비 완료'를 보냈다. 이 뒤로는 메일을 처리하지 않고 턴을 끝낸다(새 매니저가 같은 메일을 받는다).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
