#!/usr/bin/env bash
# 워크트리 사이 동시 실행 제한: 공용 git 디렉터리의 잠금(flock)으로 같은 이름의 명령을 N개까지만 돌린다.
#   사용: orchestration/tools/slot.sh [-n 슬롯수] [--max-load N] <이름> -- <명령...>
#   예)   orchestration/tools/slot.sh test -- npm test        # 전체 시험 동시 수 제한(메모리 부족으로 앱이 죽은 사례)
#   슬롯 수: -n → 환경변수 KIT_SLOTS_<이름> → 메인 체크아웃의 kit.yaml slots.<이름> → 1
#     kit.yaml에서 읽은 수는 기다리는 동안에도 다시 본다(파일이 바뀌면). 워크트리마다 다른 사본이 아니라 메인 체크아웃 하나를 본다 → 늘리면 이미 선 줄이
#     바로 쓰고, 줄이면 돌던 것은 그대로 끝나고 새로 잡는 쪽부터 지킨다(번호가 아니라 지금 잡힌 수를 센다)
#   차례: 병합 관문(KIT_SLOT_CLASS=gate) → 사전 시험(check) → 그 밖(worker), 같은 부류는 온 순서. kit.yaml flow.slot_age_min(기본 90)분 넘게 기다린 것은
#     관문과 같은 부류로 올린다(관문이 이어져도 워커가 끝없이 밀리지 않게. 0이면 올리지 않는다)
#   --max-load N (또는 KIT_SLOT_MAX_LOAD): 장비의 load average(1분)가 N보다 높으면 내려갈 때까지 시작을 미룬다(같은 장비의 다른
#     프로젝트 부하로 타이밍에 민감한 시험이 헛실패하는 것을 줄인다). KIT_SLOT_LOAD_WAIT초(기본 1800)를 넘기면 알리고 그대로 시작한다.
#   부분 시험처럼 가벼운 명령에는 쓰지 않는다. 실행 격리 모듈(scripts/run)을 쓰면 RUN_HEAVY가 같은 일을 한다.
# 다 차 있으면 KIT_SLOT_POLL초(기본 5)마다 모든 슬롯을 다시 본다(어느 슬롯이든 먼저 비는 것을 잡는다).
# 기다리는 동안 <공용 git>/orca-kit/slots/<이름>.wait.<pid>, 잡은 뒤 <이름>.<i>.holder에 시각·워크트리·명령을 적는다.
# 둘째 줄은 '#  부류  마지막으로 본 시각  프로세스 시작 표식  꼬리표  슬롯 수  그 출처(-n·env·cfg)' — pid가 다른 프로세스에 다시 쓰여도 속지 않게, 멈춘 대기가 남의 차례를 막지 않게
# → status.py가 '슬롯 대기'로 보여 준다(그냥 보면 '진행 중'으로만 보인다). 슬롯 수는 이 명령이 실제로 쓰는 수다
#   (현장: 워커가 -n 3을 주고 kit.yaml에는 없어 현황이 '사용 3/1'로 보였다 → status.py가 적힌 수를 보이고 kit.yaml과 다르면 그렇다고 적는다).
set -uo pipefail
n=""; maxload="${KIT_SLOT_MAX_LOAD:-}"
while :; do
  case "${1:-}" in
    -n) n=${2:?-n 뒤에 슬롯 수가 필요하다}; shift 2 ;;
    --max-load) maxload=${2:?--max-load 뒤에 숫자가 필요하다}; shift 2 ;;
    *) break ;;
  esac
done
name=${1:?이름이 필요하다}; shift
[ "${1:-}" = "--" ] && shift
[ $# -gt 0 ] || { sed -n '2,15p' "$0"; exit 2; }
if [ -n "$maxload" ] && ! [[ "$maxload" =~ ^[0-9]+([.][0-9]+)?$ ]]; then echo "slot: --max-load는 숫자다: $maxload" >&2; exit 2; fi
command -v flock >/dev/null || { echo "slot: flock이 없어 제한 없이 실행한다(macOS: brew install flock · Linux: util-linux). status.py --stall이 '슬롯 제한 꺼짐'으로 알린다" >&2; exec "$@"; }
gd=$(git rev-parse --git-common-dir 2>/dev/null) || { echo "slot: git 저장소 밖이라 제한 없이 실행한다" >&2; exec "$@"; }
T="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
var="KIT_SLOTS_${name//[^A-Za-z0-9_]/_}"
dir="$(cd "$gd" && pwd)/orca-kit/slots"; mkdir -p "$dir"
nsrc=cfg; [ -n "${!var:-}" ] && nsrc=env; [ -n "$n" ] && nsrc=-n     # 슬롯 수의 출처(표시에 적는다)
fixed=${n:-${!var:-}}; n=${fixed:-1}; cfgsig="-"
main=$(git worktree list --porcelain 2>/dev/null | sed -n '1s/^worktree //p')
[ -n "$main" ] && [ -f "$main/orchestration/kit.yaml" ] || main=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
limit() {   # 슬롯 수를 n에. 직접 준 수(-n·환경 변수)가 아니면 kit.yaml이 바뀔 때마다 다시 읽는다. 고치는 중이라 못 읽으면 앞의 값을 둔다
  local sig v
  if [ -z "$fixed" ]; then
    sig=$(cksum < "$main/orchestration/kit.yaml" 2>/dev/null || echo none)
    if [ "$sig" != "$cfgsig" ]; then
      v=$(cd "$main" && python3 "$T/kitcfg.py" "slots.$name" 1 2>/dev/null) && [[ "$v" =~ ^[0-9]+$ ]] && { n=$v; cfgsig=$sig; }
    fi
  fi
  [[ "$n" =~ ^[0-9]+$ ]] && [ "$n" -ge 1 ] || n=1
}
limit
wt=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
class=${KIT_SLOT_CLASS:-worker}; tag=${KIT_SLOT_TAG:--}
case "$class" in gate|check) ;; *) class=worker ;; esac
unset KIT_SLOT_CLASS KIT_SLOT_TAG       # 감싼 명령이 안에서 slot.sh를 또 부르면 그것은 그것대로 정한다
cmd="$*"; cmd=${cmd//$'\n'/ }
poll=${KIT_SLOT_POLL:-5}
pstart() {  # 프로세스 시작 표식(Linux: 부팅 뒤 틱, 그 밖: ps의 시작 시각). 같은 pid라도 다른 프로세스면 다르다
  local s
  if [ -r "/proc/$1/stat" ]; then
    read -r s < "/proc/$1/stat" 2>/dev/null || { printf '%s' -; return; }
    s=${s##*) }
    # shellcheck disable=SC2086
    set -- $s; printf '%s' "${20:--}"
  else
    s=$(ps -o lstart= -p "$1" 2>/dev/null | tr -s ' \n' '__'); printf '%s' "${s:--}"
  fi
}
me=$(pstart "$$")
mark=""
put() {     # put <파일> <시작 시각> <부류> <명령>: 표시를 적는다(읽는 쪽이 반쯤 적힌 것을 보지 않게 옮겨 넣는다). 슬롯 수·출처는 맨 뒤(옛 판이 읽어도 그대로)
  printf '%s\t%s\t%s\t%s\n#\t%s\t%s\t%s\t%s\t%s\t%s\n' "$2" "$$" "$wt" "$4" "$3" "$(date +%s)" "$me" "$tag" "$n" "$nsrc" > "$dir/.put.$$" && mv -f "$dir/.put.$$" "$1"
}
trap 'rm -f "$dir/.put.$$"; [ -n "$mark" ] && rm -f "$mark"' EXIT
trap 'exit 130' INT; trap 'exit 143' TERM
age=""
rank() {    # rank <부류> <시작 시각> <지금> → 작을수록 먼저
  if [ "$age" -gt 0 ] && [ $(( $3 - $2 )) -ge $(( age * 60 )) ]; then printf 0; return; fi
  case "$1" in gate) printf 0 ;; check) printf 1 ;; *) printf 2 ;; esac
}
ahead() {   # 나보다 먼저인 대기의 수. 죽은 대기의 표시는 치운다
  local f ts pid _wt _cmd h cl beat _st _tag _rest now k=0 mine r stale
  now=$(date +%s); mine=$(rank "$class" "$start" "$now")
  stale=$(awk -v p="$poll" 'BEGIN { s = p * 6; print int(s > 60 ? s : 60) }')
  for f in "$dir/$name".wait.*; do
    [ -f "$f" ] || continue
    [ "$f" = "$dir/$name.wait.$$" ] && continue
    ts=""; pid=""; h=""; cl=""; beat=""
    { IFS=$'\t' read -r ts pid _wt _cmd; IFS=$'\t' read -r h cl beat _st _tag _rest; } < "$f" 2>/dev/null
    [[ "$ts" =~ ^[0-9]+$ ]] && [[ "$pid" =~ ^[0-9]+$ ]] || continue
    if [ "$h" != "#" ] || ! [[ "$beat" =~ ^[0-9]+$ ]]; then
      # 옛 판의 slot.sh가 쓴 표시: 차례를 따지지 않는다(그쪽도 우리를 보지 않는다). 그 pid가 slot.sh가 아니면 남은 찌꺼기다
      case "$(ps -o args= -p "$pid" 2>/dev/null)" in *slot.sh*) ;; *) rm -f "$f" ;; esac
      continue
    fi
    if [ $(( now - beat )) -gt "$stale" ]; then       # 한동안 줄을 보지 않았다: 죽었거나 멈췄다 → 남의 차례를 막지 않는다
      if ! kill -0 "$pid" 2>/dev/null || [ "$(pstart "$pid")" != "$_st" ]; then rm -f "$f"; fi
      continue
    fi
    [ "$cl" = load ] && continue                       # 부하가 내려가기를 기다리는 중: 아직 줄에 선 것이 아니다
    r=$(rank "$cl" "$ts" "$now")
    if [ "$r" -lt "$mine" ] || { [ "$r" -eq "$mine" ] && { [ "$ts" -lt "$start" ] || { [ "$ts" -eq "$start" ] && [ "$pid" -lt "$$" ]; }; }; }; then k=$((k + 1)); fi
  done
  printf '%s' "$k"
}
grab() {    # 한 번에 하나만 줄을 본다(.<이름>.mutex): 지금 잡힌 수를 세고, 빈자리가 나보다 먼저인 대기보다 많을 때만 잡는다
  local i f held=0 rc=1
  limit
  exec 8>"$dir/.$name.mutex"
  flock -w 10 8 || { exec 8>&-; return 1; }
  for f in "$dir/$name".[0-9]*.lock; do
    [ -e "$f" ] || continue
    ( flock -n 7 ) 7>>"$f" 8>&- || held=$((held + 1))
  done
  if [ "$held" -lt "$n" ] && [ "$(ahead 8>&-)" -lt $(( n - held )) ]; then
    for i in $(seq 1 "$n"); do
      exec 9>"$dir/$name.$i.lock"
      if flock -n 9; then got=$i; rc=0; break; fi
      exec 9>&-
    done
  fi
  exec 8>&-
  return $rc
}
age=$(cd "$main" && python3 "$T/kitcfg.py" flow.slot_age_min 90 2>/dev/null); [[ "$age" =~ ^[0-9]+$ ]] || age=90
# 슬롯을 잡기 전에 기다린다(잡은 채로 기다리면 남의 차례를 막는다)
if [ -n "$maxload" ]; then
  loadnow() {
    local l=""
    if [ -r "${KIT_LOADAVG_FILE:-/proc/loadavg}" ]; then read -r l _ < "${KIT_LOADAVG_FILE:-/proc/loadavg}"
    else l=$(sysctl -n vm.loadavg 2>/dev/null | awk '{print $2}'); fi
    printf '%s' "$l"
  }
  lstart=$(date +%s); told=0; lwait=${KIT_SLOT_LOAD_WAIT:-1800}
  [[ "$lwait" =~ ^[0-9]+$ ]] || lwait=1800     # 숫자가 아니면 비교가 늘 실패해 끝없이 기다린다
  while l=$(loadnow); [ -n "$l" ] && awk -v a="$l" -v b="$maxload" 'BEGIN { exit !(a + 0 > b + 0) }'; do
    if [ $(( $(date +%s) - lstart )) -ge "$lwait" ]; then
      echo "slot: load $l > $maxload 인 채로 ${lwait}초가 지나 그대로 시작한다(결과에 부하를 적는다)" >&2; break
    fi
    if [ "$told" = 0 ]; then
      echo "slot: load $l > $maxload — 내려갈 때까지 시작을 미룬다" >&2; told=1
      mark="$dir/$name.wait.$$"     # 현황에 '슬롯 대기'로 보이게(안 남기면 30분까지 '커밋 없음'으로 보인다)
    fi
    put "$mark" "$lstart" load "(부하 대기: load > $maxload) $cmd"
    sleep "$poll"
  done
  if [ "$told" = 1 ]; then
    rm -f "$mark"; mark=""
    echo "slot: $(( $(date +%s) - lstart ))초 기다린 뒤 load ${l:-?}에서 시작한다" >&2
  fi
fi
got=""; start=$(date +%s)
if ! grab; then
  mark="$dir/$name.wait.$$"
  put "$mark" "$start" "$class" "$cmd"
  echo "slot: '$name' 슬롯 ${n}개가 모두 사용 중이다. 하나라도 비면 잡는다 ($dir)" >&2
  until grab; do sleep "$poll"; put "$mark" "$start" "$class" "$cmd"; done
  rm -f "$mark"
  echo "slot: $(( $(date +%s) - start ))초 기다려 슬롯 $got/$n" >&2
fi
mark="$dir/$name.$got.holder"
put "$mark" "$(date +%s)" "$class" "$cmd"
"$@"
