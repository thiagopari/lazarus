#!/usr/bin/env bash
# Usage: ros2/mutate.sh <param_typo|stamp_now|origin_fix> [package_dir]
# Applies one realistic one-line porting bug to the port sources, in place.
# Fails (exit 1) if the pattern is not found exactly once.
set -euo pipefail

name=${1:?usage: mutate.sh <param_typo|stamp_now|origin_fix> [package_dir]}
dir=${2:-/ws/src/hector_mapping}

case "$name" in
  param_typo)  # YAML says map_update_angle_thresh; the node reads the typo'd name
    file=src/HectorMappingRos.cpp
    old='declare_parameter("map_update_angle_thresh", 0.9)'
    new='declare_parameter("map_update_angle_threshold", 0.9)' ;;
  stamp_now)   # pose stamped with the clock instead of the scan
    file=src/HectorMappingRos.cpp
    old='slamProcessor->getLastScanMatchCovariance(), scan_stamp, p_map_frame_);'
    new='slamProcessor->getLastScanMatchCovariance(), this->now(), p_map_frame_);' ;;
  origin_fix)  # "fix" the upstream /1000 quirk in the map origin
    file=src/HectorMappingRos.cpp
    old='gridMap.getCellLength()/1000*0.5f;'
    new='gridMap.getCellLength()*0.5f;' ;;
  *) echo "mutate.sh: unknown mutant '$name'" >&2; exit 2 ;;
esac

python3 - "$dir/$file" "$old" "$new" <<'PY'
import sys
path, old, new = sys.argv[1:]
text = open(path).read()
n = text.count(old)
if n != 1:
    sys.exit(f"mutate.sh: pattern found {n} times in {path}, expected 1")
open(path, "w").write(text.replace(old, new))
print(f"mutate.sh: patched {path}")
PY
