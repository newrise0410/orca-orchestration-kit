#!/usr/bin/env bash
# 머지가 끝난 워커 정리 (orchestration/README.md 7.1 '종료 정리')
#   사용: orchestration/tools/cleanup_worker.sh [--dry-run] <워크트리이름> <원격 브랜치> <상위 브랜치>
#   예)   orchestration/tools/cleanup_worker.sh r-api-001 req/R-API-001 int/api
#   세 조건(보고 완료·상위에 들어 있음·변경 없음)을 하나라도 못 맞추면 아무것도 지우지 않고 이유를 출력한 뒤 종료코드 1.
#   '상위에 들어 있음' = HEAD가 상위 브랜치의 조상이거나, 해시는 달라도 내용이 다 들어 있다(내용만 옮긴 병합: cherry-pick·squash).
#   내용이 상위에 있으면 잃을 것이 없으므로 워커 브랜치를 원격에 올렸는지는 따지지 않는다(워커 브랜치를 push하지 않는 운영).
#   설정: orca.work_run(KIT_RUN), run.cleanup_hook(KIT_CLEANUP_HOOK: '<훅> <워크트리이름>'으로 호출. 예: scripts/run/cleanup_hook.sh)
#         project.git_remote(비면 로컬 전용: 브랜치 비교를 로컬 브랜치로 한다)
#   이 스크립트는 표준 입력을 쓰지 않는다. 안에서 부르는 orca·ssh·정리 훅이 호출한 쪽의 표준 입력을 읽어 버리지 않게 닫아 둔다
#   (`git worktree list | while read …; do cleanup_worker.sh …; done`이 첫 줄만 처리하고 끝난 사례).
set -euo pipefail
exec </dev/null
cd "$(git rev-parse --show-toplevel)"
T=orchestration/tools
ORCA="${ORCA_CLI_COMMAND:-orca}"
DRY=0; [ "${1:-}" = "--dry-run" ] && { DRY=1; shift; }
[ $# -eq 3 ] || { sed -n '2,6p' "$0"; exit 2; }
n=$1; rb=$2; up=$3
RUN="${KIT_RUN:-$(python3 $T/kitcfg.py orca.work_run)}"
HOOK="${KIT_CLEANUP_HOOK:-$(python3 $T/kitcfg.py run.cleanup_hook)}"
REM="$(python3 $T/kitcfg.py project.git_remote origin)"; P=""; [ -n "$REM" ] && P="$REM/"
# 워크트리 경로: git worktree 목록에서 폴더 이름이 n인 것
d=$(git worktree list --porcelain | awk -v n="$n" '/^worktree /{p=substr($0,10); k=split(p,a,"/"); if (a[k]==n) print p}' | head -1)
[ -n "$d" ] || { echo "보류 $n: 워크트리를 찾지 못했다 (git worktree list)"; exit 1; }
[ -n "$REM" ] && git fetch -q "$REM"
head=$(git -C "$d" rev-parse HEAD)
wb=$(git -C "$d" symbolic-ref --short -q HEAD || true)
upr="$P$up"; git rev-parse -q --verify "$upr" >/dev/null || upr="$up"     # 원격에 올리지 않은 상위 브랜치면 로컬 것으로 본다
how=$(python3 $T/worktree_sweep.py --merged "$head" "$upr") || how=""
# 원격 상위에는 없어도 로컬 상위에 들어 있으면 '들어 있음'이다(보호 브랜치 push를 관문·승인 때로 미루는 저장소)
if [ -z "$how" ] && [ "$upr" != "$up" ] && git rev-parse -q --verify "refs/heads/$up" >/dev/null; then
  how=$(python3 $T/worktree_sweep.py --merged "$head" "$up") || how=""
  [ -n "$how" ] && upr="$up"
fi
[ -n "$how" ] || { echo "보류 $n: ${upr}에 들어 있지 않다(조상이 아니고, 내용도 다 들어 있지 않다)"; exit 1; }
[ -z "$(git -C "$d" status --porcelain)" ] || { echo "보류 $n: 작업 트리에 변경이 있다"; exit 1; }
# 워커가 남긴 원자료(무시 대상 out/·data/·녹화 파일)는 지우지 않고 옮긴다(cleanup.keep_ignored · cleanup.kept_dir). 못 옮기면 지우지 않는다
if [ $DRY = 1 ]; then python3 $T/worktree_sweep.py --keep "$d" --dry-run || exit 1
else python3 $T/worktree_sweep.py --keep "$d" || { echo "보류 $n: 남길 원자료를 옮기지 못했다"; exit 1; }; fi
# 워커가 100개를 넘는 Run도 있으므로 페이지를 넘겨 전부 읽는다(status.all_workers)
wl=$(python3 -c "
import json,sys; sys.path.insert(0,'$T'); import status
ws,err=status.all_workers(sys.argv[1])
if err: sys.stderr.write('worker-list 실패: '+err+chr(10)); sys.exit(1)
print(json.dumps({'result':{'workers':ws}}))" "$RUN")
act=$(printf '%s' "$wl" | python3 -c "
import json,sys
ws=json.load(sys.stdin).get('result',{}).get('workers',[])
done={'succeeded','failed','abandoned','stopped','cancelled','canceled'}
wp=lambda w: str(w.get('workspace') or '').split('::',1)[-1].rstrip('/')
print(' '.join(w['dispatchId'] for w in ws if wp(w).endswith('/$n') and w.get('state') not in done))")
[ -z "$act" ] || { echo "보류 $n: 끝나지 않은 디스패치 $act"; exit 1; }
# 한도 전환 보존 브랜치(wip/<ID>-quota-*): 작업이 상위에 머지됐으니 더는 필요 없다
id="${rb#req/}"; wips=$(git for-each-ref --format='%(refname:short)' "refs/heads/wip/${id}-quota-*")
dsps=$(printf '%s' "$wl" | python3 -c "
import json,sys
for w in json.load(sys.stdin).get('result',{}).get('workers',[]):
  if str(w.get('workspace') or '').split('::',1)[-1].rstrip('/').endswith('/$n') and w.get('terminalState')!='released': print(w['dispatchId'])")
if [ $DRY = 1 ]; then
  echo "[dry-run] 조건 충족: $n ($d)$([ "$how" = content ] && echo " — 내용이 ${upr}에 다 들어 있다(커밋 해시는 다름)")"
  for dsp in $dsps; do echo "[dry-run] $ORCA orchestration worker-release --dispatch $dsp"; done
  echo "[dry-run] $ORCA worktree rm --worktree path:$d --delete-branch"
  [ -n "$HOOK" ] && echo "[dry-run] $HOOK $n"
  for b in $wips; do echo "[dry-run] git branch -D $b"; done
  exit 0
fi
for dsp in $dsps; do
  "$ORCA" orchestration worker-release --dispatch "$dsp" >/dev/null 2>&1 || "$ORCA" orchestration worker-stop --dispatch "$dsp" >/dev/null 2>&1 || true
done
"$ORCA" worktree rm --worktree "path:$d" --delete-branch >/dev/null
# 내용만 옮긴 병합이면 git이 워커 브랜치를 '병합 안 됨'으로 봐서 남겨 둔다 → 내용이 상위에 있음을 확인했으니 지운다(작업·통합·메인 브랜치는 이력이라 둔다)
if [ "$how" = content ] && [ -n "$wb" ] && git rev-parse -q --verify "refs/heads/$wb" >/dev/null; then
  case "$wb" in req/*|int/*|sys/*|wip/*|main|master|"$up") ;; *) git branch -q -D "$wb" ;; esac
fi
[ -n "$HOOK" ] && [ -x "$HOOK" ] && "$HOOK" "$n" </dev/null
for b in $wips; do git branch -q -D "$b"; done
echo "정리 $n$([ "$how" = content ] && echo "(내용 기준)"): 터미널 해제, 워크트리·로컬 브랜치 제거${wips:+, 한도 전환 보존 브랜치 제거}${HOOK:+, 정리 훅 실행}"
