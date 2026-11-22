#!/usr/bin/env bash
# Usage: ./replay.sh <ros1|ros2> <case> <run> [image]
# Runs one container; output goes to runs/<case>/<run>/ (the oracle expects
# run names ros1_<i> and ros2_<i>). Images are lazarus-kiro/<stack> by default.
# Env overrides: IN_CASE (input dir under data/in, default <case>),
# CFG (params file, default configs/hector_mapping.yaml),
# ROS_DOMAIN_ID (set per container so concurrent ROS 2 runs stay apart).
set -euo pipefail
cd "$(dirname "$0")"
export DOCKER_CONFIG=$PWD/.docker

stack=${1:?usage: replay.sh <ros1|ros2> <case> <run> [image]}
case_=${2:?case}
run=${3:?run}
image=${4:-lazarus-kiro/$stack}

case "$stack" in
  ros1) input=/in/ros1.bag ;;
  ros2) input=/in/ros2 ;;
  *) echo "replay.sh: stack must be ros1 or ros2" >&2; exit 2 ;;
esac
case "$image" in lazarus-kiro/*) ;; *) echo "replay.sh: image must be lazarus-kiro/*" >&2; exit 2 ;; esac
in_case=${IN_CASE:-$case_}
cfg=${CFG:-configs/hector_mapping.yaml}
[ -d "data/in/$in_case" ] || { echo "replay.sh: no data/in/$in_case (run ./fetch.sh)" >&2; exit 2; }
[ -f "$cfg" ] || { echo "replay.sh: no $cfg" >&2; exit 2; }
cfg=$(realpath "$cfg")

out=runs/$case_/$run
rm -rf "$out"
mkdir -p "$out"

docker run --rm \
  --user "$(id -u):$(id -g)" -e HOME=/tmp -e ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-0}" \
  -e ABL_NO_GATE -e ABL_NO_CLOCK \
  -v "$PWD/data/in/$in_case:/in:ro" \
  -v "$cfg:/cfg/params.yaml:ro" \
  -v "$PWD/$out:/out" \
  "$image" "$input" /out /cfg/params.yaml
