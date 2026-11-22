#!/usr/bin/env bash
# Usage: ./bench.sh <case> <N>
# Runs N ROS 1 and N ROS 2 replays at the same time (same machine load), then
# the oracle. Output: runs/<case>/{ros1,ros2}_<i>/ and reports/<case>.*.
# Env: STACKS="ros1 ros2" (default; "ros1" gives a band report only),
#      IN_CASE, CFG (see replay.sh),
#      ABLATE=queue|settle|start|clock|upstream turns one fix (or all four)
#      off. Runs go to runs/<case>_abl_<name>/, STACKS defaults to ros1
#      (ros2 for "start") and only a band report is written.
set -euo pipefail
cd "$(dirname "$0")"
export DOCKER_CONFIG=$PWD/.docker

case_=${1:?usage: bench.sh <case> <N>}
n=${2:?N}
abl=${ABLATE:-}
in_case=${IN_CASE:-$case_}
cfg=${CFG:-configs/hector_mapping.yaml}
off_queue=0; off_settle=0; off_start=0; off_clock=0
if [ -n "$abl" ]; then
  case "$abl" in
    queue) off_queue=1 ;;
    settle) off_settle=1 ;;
    start) off_start=1 ;;
    clock) off_clock=1 ;;
    upstream) off_queue=1; off_settle=1; off_start=1; off_clock=1 ;;
    *) echo "bench.sh: ABLATE must be queue, settle, start, clock or upstream" >&2; exit 2 ;;
  esac
  [ $off_queue = 1 ] && cfg=configs/hector_mapping_q5.yaml
  [ $off_settle = 1 ] && in_case=${in_case}_nosettle
  [ $off_start = 1 ] && export ABL_NO_GATE=1
  [ $off_clock = 1 ] && export ABL_NO_CLOCK=1
  if [ "$abl" = start ]; then stacks_default=ros2; else stacks_default=ros1; fi
  stacks=${STACKS:-$stacks_default}
  case_=${case_}_abl_$abl
else
  stacks=${STACKS:-"ros1 ros2"}
fi
[[ $n =~ ^[1-9][0-9]*$ ]] || { echo "bench.sh: N must be a positive integer" >&2; exit 2; }

# The determinism fixes must be in place on both stacks (see README).
check() { grep -q -- "$2" "$1" || { echo "bench.sh: fix missing: $3 ($1)" >&2; exit 2; }; }
# (only the q5 study may use another queue, and it never judges a verdict)
if [ "$stacks" != ros1 ] && [ $off_queue = 0 ]; then
  check "$cfg" '^scan_subscriber_queue_size: 1000' "scan queue 1000"
fi
[ $off_settle = 1 ] || check lazarus/prep.py '^SETTLE_S = 1.0' "1 s warm-up in prep"
if [ $off_start = 0 ]; then
  check ros2/run.sh '--start-paused' "ROS 2 paused start"
  check ros1/run.sh '--wait-for-subscribers' "ROS 1 wait for subscribers"
fi
if [ $off_clock = 0 ]; then
  check ros1/run.sh 'end = float(sys.argv\[1\]) + 2.0' "ROS 1 /clock advance"
  check ros2/run.sh '+ 2 \* 10\*\*9' "ROS 2 /clock advance"
fi

mkdir -p "runs/$case_"
start=$(date +%s)
pids=(); names=()
k=0
for stack in $stacks; do
  for ((i = 0; i < n; i++)); do
    run=${stack}_$i
    ( export IN_CASE=$in_case CFG=$cfg ROS_DOMAIN_ID=$((10 + k))
      ./replay.sh "$stack" "$case_" "$run" >"runs/$case_.$run.log" 2>&1 ) &
    pids+=($!); names+=("$run"); k=$((k + 1))
  done
done
fail=0
for j in "${!pids[@]}"; do
  if ! wait "${pids[$j]}"; then echo "bench.sh: ${names[$j]} failed (runs/$case_.${names[$j]}.log)" >&2; fail=1; fi
done
echo "bench: ${#pids[@]} replays, wall time $(( $(date +%s) - start )) s"
[ $fail = 0 ] || exit 1
rm -f "runs/$case_".*.log

if [ "$stacks" = ros1 ] || [ "$stacks" = ros2 ]; then
  exec .venv/bin/python -m lazarus.oracle "$case_" --band-only --in-case "$in_case" --prefix "$stacks"
fi
exec .venv/bin/python -m lazarus.oracle "$case_"
