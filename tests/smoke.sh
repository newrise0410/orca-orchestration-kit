#!/usr/bin/env bash
# 키트 회귀 시험 (임시 폴더에서만 돈다. Orca·네트워크 불필요)
#   사용: tests/smoke.sh [-j <함께 돌릴 수>] [-v] [묶음 …]     종료코드 0 = 전부 통과
#   묶음: tests/smoke/<이름>.sh(lib.sh는 공통 준비). 이름을 주지 않으면 모두 함께 돌린다. 묶음끼리는 작업 폴더도 프로젝트도 따로라 서로 기대지 않는다
#   -j 기본: 묶음 수와 코어 수의 절반 가운데 작은 쪽(KIT_SMOKE_JOBS) · -v: 통과한 줄도 보인다 · KIT_SMOKE_DIR: 작업 폴더(기본: 새 임시 폴더. 모두 통과하면 지운다)
set -uo pipefail
S="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/smoke"
jobs="${KIT_SMOKE_JOBS:-}"; show='^  FAIL|^  skip|^      '; parts=()
while [ $# -gt 0 ]; do
  case "$1" in
    -j) jobs=${2:?-j 뒤에 수가 필요하다}; shift 2 ;;
    -v) show='^  |^\['; shift ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    -*) echo "모르는 옵션: $1" >&2; exit 2 ;;
    *) [ "$1" != lib ] && [ -f "$S/$1.sh" ] || { echo "없는 묶음: $1 (있는 것: $(cd "$S" && ls | sed 's/\.sh$//' | grep -vx lib | tr '\n' ' '))" >&2; exit 2; }
       parts+=("$1"); shift ;;
  esac
done
if [ ${#parts[@]} -eq 0 ]; then for f in "$S"/*.sh; do n=$(basename "$f" .sh); [ "$n" = lib ] || parts+=("$n"); done; fi
if [ -z "$jobs" ]; then
  jobs=$(python3 -c 'import os; print(max(1, (os.cpu_count() or 2) // 2))'); [ "$jobs" -le ${#parts[@]} ] || jobs=${#parts[@]}
fi
own=""; D="${KIT_SMOKE_DIR:-}"; [ -n "$D" ] || { D=$(mktemp -d); own=1; }
mkdir -p "$D" && D=$(cd "$D" && pwd -P)      # 도구는 정리된 경로(git 최상위)로 말한다: `..`나 링크(macOS /var → /private/var)가 남으면 견주는 시험이 어긋난다
t0=$(date +%s)
echo "묶음 ${#parts[@]}개(${parts[*]}) · 함께 ${jobs}개 · 작업 폴더 $D"
export S D
# KIT_SMOKE_PART_MIN(분, 기본 0 = 끔): 묶음 하나가 이만큼 넘게 돌면 마지막 출력과 도는 프로세스를 보이고 끝낸다.
# CI의 작업 시간 제한에 걸려 취소되면 로그가 남지 않는다(macOS field1, v0.37.0) — 그 전에 어디서 멈췄는지 남긴다
runpart() {
  local s p lim rc; s=$(date +%s); lim=$(( ${KIT_SMOKE_PART_MIN:-0} * 60 ))
  bash "$S/$1.sh" "$D/$1" > "$D/$1.log" 2>&1 & p=$!
  while kill -0 "$p" 2>/dev/null; do
    if [ "$lim" -gt 0 ] && [ $(( $(date +%s) - s )) -ge "$lim" ]; then
      { echo "== $1: ${KIT_SMOKE_PART_MIN}분을 넘겨 멈춘다 — 마지막 출력"; tail -40 "$D/$1.log"
        echo "== $1: 도는 프로세스"; ps -ax -o pid,ppid,etime,command | grep -F "$D/$1" | grep -v grep | cut -c1-240 | head -40; } >&2
      pkill -f "$D/$1" 2>/dev/null; kill "$p" 2>/dev/null; echo "  FAIL $1: ${KIT_SMOKE_PART_MIN}분을 넘겨 멈췄다(KIT_SMOKE_PART_MIN)" >> "$D/$1.log"; break
    fi
    sleep 5
  done
  wait "$p"; rc=$?; echo "$rc $(( $(date +%s) - s ))" > "$D/$1.rc"
}
export -f runpart
printf '%s\n' "${parts[@]}" | xargs -P "$jobs" -I '{}' bash -c 'runpart "$1"' _ '{}'
pass=0; fail=0; broken=0
for n in "${parts[@]}"; do
  read -r rc sec < "$D/$n.rc" 2>/dev/null || { rc="?"; sec="?"; }
  r=$(sed -n 's/^결과: 통과 \([0-9]*\) · 실패 \([0-9]*\).*/\1 \2/p' "$D/$n.log" | tail -1)
  if [ -z "$r" ]; then      # 끝까지 가지 못했다: 확인을 세지 못한 것을 통과로 치지 않는다
    broken=$((broken+1)); echo "$n: 도중에 끝났다(rc $rc, ${sec}초) · $D/$n.log"; tail -5 "$D/$n.log" | sed 's/^/    /'; continue
  fi
  pass=$((pass + ${r% *})); fail=$((fail + ${r#* }))
  echo "$n: 통과 ${r% *} · 실패 ${r#* } (${sec}초)$([ "$rc" = 0 ] || echo " · $D/$n.log")"
  grep -E "$show" "$D/$n.log"
done
echo
echo "결과: 통과 $pass · 실패 $fail$([ $broken -eq 0 ] || echo " · 끝까지 못 간 묶음 $broken")  ($(( $(date +%s) - t0 ))초)"
[ $fail -eq 0 ] && [ $broken -eq 0 ] || exit 1
[ -z "$own" ] || rm -rf "${D:?}"
