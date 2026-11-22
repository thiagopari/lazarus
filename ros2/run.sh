#!/usr/bin/env bash
# ROS 2 runner. Usage: run.sh <input_rosbag2_dir> <outdir> <params.yaml>
# Writes <outdir>/bag (/slam_out_pose, /map) and <outdir>/interface.txt.
set -uo pipefail
set -m   # job control: without it `ros2 bag record` never receives SIGINT

IN=$1; OUT=$2; PARAMS=$3
mkdir -p "$OUT"
set +u
source /opt/ros/jazzy/setup.bash
source /ws/install/setup.bash
set -u

die() { echo "run.sh: $*" >&2; exit 1; }
wait_for() {  # wait_for <seconds> <command...>
  local n=$1; shift
  for ((i = 0; i < n * 10; i++)); do "$@" >/dev/null 2>&1 && return 0; sleep 0.1; done
  return 1
}
has_pub() { ros2 topic info -v "$1" 2>/dev/null | awk '/^Publisher count/{p=1} /^Subscription count/{p=0} p' | grep -q "Node name: $2"; }
has_sub() { ros2 topic info -v "$1" 2>/dev/null | awk '/^Subscription count/{p=1} p' | grep -q "Node name: $2"; }

# Flat params -> ros__parameters, plus sim time.
python3 - "$PARAMS" "$OUT/params.ros2.yaml" <<'PY'
import sys, yaml
flat = yaml.safe_load(open(sys.argv[1]))
flat["use_sim_time"] = True
yaml.safe_dump({"hector_mapping": {"ros__parameters": flat}}, open(sys.argv[2], "w"))
PY

ros2 run hector_mapping hector_mapping --ros-args --params-file "$OUT/params.ros2.yaml" \
  >"$OUT/node.log" 2>&1 &
NODE=$!
wait_for 30 ros2 node info /hector_mapping || die "node did not start"

rm -rf "$OUT/bag"
ros2 bag record -o "$OUT/bag" --topics /slam_out_pose /map >"$OUT/record.log" 2>&1 &
REC=$!
wait_for 30 has_sub /map rosbag2_recorder && wait_for 30 has_sub /slam_out_pose rosbag2_recorder \
  || die "recorder did not subscribe"

ros2 node info /hector_mapping >"$OUT/interface.txt" 2>&1

# No master: start the player paused and resume only once discovery has found
# it on /scan and /tf, else DDS discovery loses the first scans.
# ABL_NO_GATE / ABL_NO_CLOCK switch a fix off (ablation study only).
if [ -n "${ABL_NO_GATE:-}" ]; then
  ros2 bag play "$IN" --clock 100 >"$OUT/play.log" 2>&1 &
  PLAY=$!
else
  ros2 bag play "$IN" --clock 100 --start-paused >"$OUT/play.log" 2>&1 &
  PLAY=$!
  wait_for 60 has_pub /scan rosbag2_player && wait_for 60 has_pub /tf rosbag2_player \
    || die "player not visible on /scan and /tf"
  wait_for 60 has_sub /scan hector_mapping || die "node not subscribed to /scan"
  sleep 2
  ros2 service call /rosbag2_player/resume rosbag2_interfaces/srv/Resume >/dev/null || die "resume failed"
fi
wait "$PLAY"

# One more map timer iteration after the last scan: /clock = bag end + 2 s.
if [ -z "${ABL_NO_CLOCK:-}" ]; then
python3 - "$IN/metadata.yaml" <<'PY'
import sys, time, yaml, rclpy
from rclpy.qos import QoSProfile
from rosgraph_msgs.msg import Clock
info = yaml.safe_load(open(sys.argv[1]))["rosbag2_bagfile_information"]
end_ns = info["starting_time"]["nanoseconds_since_epoch"] + info["duration"]["nanoseconds"] + 2 * 10**9
rclpy.init()
node = rclpy.create_node("final_clock")
pub = node.create_publisher(Clock, "/clock", QoSProfile(depth=10))
msg = Clock()
msg.clock.sec, msg.clock.nanosec = divmod(end_ns, 10**9)
time.sleep(1.0)
for _ in range(40):
    pub.publish(msg)
    time.sleep(0.1)
node.destroy_node()
rclpy.shutdown()
PY
fi

# set -m put each job in its own process group. Signal the whole group:
# `ros2 run` does not forward SIGINT to the node it spawned.
kill -INT -- -"$REC"
wait "$REC"
kill -INT -- -"$NODE" 2>/dev/null; wait "$NODE" 2>/dev/null
ros2 bag info "$OUT/bag" | tee "$OUT/bag_info.txt"
