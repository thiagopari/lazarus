#!/usr/bin/env bash
# ROS 1 runner. Usage: run.sh <input.bag> <outdir> <params.yaml>
# Writes <outdir>/run.bag (/slam_out_pose, /map) and <outdir>/interface.txt.
set -uo pipefail
set -m   # job control: background jobs get their own process group and SIGINT

IN=$1; OUT=$2; PARAMS=$3
mkdir -p "$OUT"
set +u
source /opt/ros/noetic/setup.bash
source /ws/devel/setup.bash
set -u

die() { echo "run.sh: $*" >&2; exit 1; }
wait_for() {  # wait_for <seconds> <command...>
  local n=$1; shift
  for ((i = 0; i < n * 10; i++)); do "$@" >/dev/null 2>&1 && return 0; sleep 0.1; done
  return 1
}

roscore >"$OUT/roscore.log" 2>&1 &
wait_for 30 rosparam list || die "roscore did not start"
rosparam set use_sim_time true
rosparam load "$PARAMS" /hector_mapping

rosrun hector_mapping hector_mapping __name:=hector_mapping \
  >"$OUT/node.log" 2>&1 &
NODE=$!
wait_for 30 rosnode info /hector_mapping || die "node did not start"

rm -f "$OUT/run.bag"
rosbag record -q -O "$OUT/run.bag" __name:=recorder /slam_out_pose /map \
  >"$OUT/record.log" 2>&1 &
REC=$!
wait_for 30 bash -c 'rostopic info /map | grep -q recorder && rostopic info /slam_out_pose | grep -q recorder' \
  || die "recorder did not subscribe"

rosnode info /hector_mapping >"$OUT/interface.txt" 2>&1

END=$(python3 -c 'import rosbag,sys; print(rosbag.Bag(sys.argv[1]).get_end_time())' "$IN")
# Like the ROS 2 paused start: publish nothing until /scan and /tf have a subscriber.
# ABL_NO_GATE / ABL_NO_CLOCK switch a fix off (ablation study only).
GATE=--wait-for-subscribers; [ -n "${ABL_NO_GATE:-}" ] && GATE=
rosbag play -q --clock $GATE "$IN" >"$OUT/play.log" 2>&1

# One more map loop iteration after the last scan: /clock = bag end + 2 s.
if [ -z "${ABL_NO_CLOCK:-}" ]; then
python3 - "$END" <<'PY'
import sys, time, rospy
from rosgraph_msgs.msg import Clock
end = float(sys.argv[1]) + 2.0
rospy.init_node("final_clock", anonymous=True)
pub = rospy.Publisher("/clock", Clock, queue_size=1)
time.sleep(1.0)
msg = Clock(clock=rospy.Time.from_sec(end))
for _ in range(40):
    pub.publish(msg)
    time.sleep(0.1)
PY
fi

kill -INT "$REC"
wait "$REC"
kill -INT "$NODE" 2>/dev/null; wait "$NODE" 2>/dev/null
killall -q roscore rosmaster rosout 2>/dev/null
rosbag info "$OUT/run.bag" | tee "$OUT/bag_info.txt"
