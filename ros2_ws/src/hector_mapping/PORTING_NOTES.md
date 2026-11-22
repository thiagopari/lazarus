# Porting notes: hector_mapping, ROS 1 Noetic to ROS 2 Jazzy

Upstream: hector_slam @ 7887da5d4e43655e7405ed7c433bfc475665e9c9,
`hector_mapping/`. The SLAM library (`include/hector_slam_lib/`) is copied
unchanged except `util/UtilFunctions.h`. Paths below are relative to this
package unless they start with `ros2/`.

Behaviour is kept on purpose, bugs included:

- `mapOrigin.array() -= gridMap.getCellLength()/1000*0.5f;` stays as it is
  (`src/HectorMappingRos.cpp:631`). The `/1000` makes the half-cell shift
  almost zero; the map origin matches ROS 1 to the bit.
- `reset_map` never sets `success`, so callers see `false`
  (`src/HectorMappingRos.cpp:496`).
- Parameter names and defaults match `private_nh_.param(...)` calls,
  including `scan_subscriber_queue_size` default 5
  (`src/HectorMappingRos.cpp:139`).

## Hazards

| # | ROS 1 behaviour | ROS 2 trap | Fix | Where |
|---|---|---|---|---|
| 1 | `advertise(..., 1, true)` latches `/map`, `/map_metadata`, markers and debug info; late subscribers get the last message. | Default QoS is volatile: a late subscriber (rviz, recorder) never sees the metadata published once at start-up. | `rclcpp::QoS(depth).transient_local()` with the ROS 1 queue size as depth. | `src/HectorMappingRos.cpp:228-229`, `src/HectorDrawings.h:57,59`, `src/HectorDebugInfoProvider.h:51` |
| 2 | `subscribe(scan_topic, queue_size)` over TCP; the queue size is the only drop policy. | Default reliable QoS does not match best-effort laser drivers; ignoring the depth changes which scans are dropped under load. | `SensorDataQoS().keep_last(scan_subscriber_queue_size)`. | `src/HectorMappingRos.cpp:265` |
| 3 | `LaserProjection::projectLaser` fills a `sensor_msgs/PointCloud`; `/slam_cloud` has that type. | ROS 2 laser_geometry only emits `PointCloud2`; publishing it would change the topic type. | Project to `PointCloud2`, convert to `sensor_msgs/msg/PointCloud` (xyz plus `intensities`/`index` channels) and feed that to `rosPointCloudToDataContainer`. | `src/HectorMappingRos.cpp:81`, `:365` |
| 4 | `publishMapLoop` runs in a `boost::thread` with `ros::Rate`, beside `ros::spin()`. | A single-threaded executor serialises the map publish with the scan callback; a wall timer ignores sim time. | `rclcpp::create_timer` on the node clock (sim time aware) in its own MutuallyExclusive callback group, spun by a 2-thread `MultiThreadedExecutor`. The map mutex still guards the grid. | `src/HectorMappingRos.cpp:295-298`, `src/main.cpp:43` |
| 5 | `util::getYawFromQuat` and the tf start estimate use `tf::getYaw` (`Matrix3x3::getRPY`). | `tf2::getYaw` uses a different formula and differs in the last bits, which can flip a scan-match result. | `util::tfGetYaw` builds a `tf2::Matrix3x3` and calls `getRPY`, the same maths as `tf::getYaw`. | `include/hector_slam_lib/util/UtilFunctions.h:97-108`, `src/HectorMappingRos.cpp:392` |
| 6 | `tf::TransformListener` subscribes `/tf` and `/tf_static` from the node itself; `rosnode info` lists them. | `TransformListener(buffer)` creates a hidden helper node, so `/tf` vanishes from `ros2 node info` and the interface diff fails. Blocking `canTransform(timeout)` also needs a thread feeding the buffer. | `TransformListener(*buffer, this, true)`: subscriptions live on this node and a dedicated thread spins them. | `src/HectorMappingRos.cpp:281` |
| 7 | `HectorIterData` has `conditionNum`, `determinant2d`, `conditionNum2d`; `HectorDebugInfo` has `iterData`. | rosidl rejects camelCase field names. | Fields renamed to `condition_num`, `determinant_2d`, `condition_num_2d`, `iter_data`; users updated. | `msg/HectorIterData.msg:2-5`, `msg/HectorDebugInfo.msg:1`, `src/HectorDebugInfoProvider.h:57,72-82` |
| 8 | catkin target `hector_mapping` is the executable. | `rosidl_generate_interfaces(${PROJECT_NAME})` already owns the target `hector_mapping`; `add_executable(hector_mapping)` fails. | Target `hector_mapping_node` with `OUTPUT_NAME hector_mapping`, so `ros2 run hector_mapping hector_mapping` still works. | `CMakeLists.txt:40` |
| 9 | `rosbag record` in a script stops on `kill -INT`. | Without job control, bash starts background jobs with SIGINT ignored, so `ros2 bag record` never stops and the bag is not finalised. `ros2 run` also does not forward SIGINT to the node. | `set -m` in the runner; signal the job's process group (`kill -INT -- -PID`). | `ros2/run.sh:5`, `ros2/run.sh:77-79` |

## Smaller changes

- `boost::mutex` → `std::mutex`, `boost::lexical_cast` → `std::to_string`,
  `boost::array` → `std::array`.
- `tf::poseMsgToTF` → explicit `tf2::Transform` fill with the raw quaternion
  (no normalisation, as in tf).
- `waitForTransform(..., 0.5 s)` + `lookupTransform` → `canTransform(..., 0.5 s)`
  + `lookupTransform`; failures caught as `tf2::TransformException`.
- Service callbacks return `void`; the ROS 1 handlers always returned `true`.
- The ROS 1 map loop publishes once at start; the port calls `publishMapLoop()`
  once in the constructor before starting the timer.

## Observed, not changed

- `/slam_out_pose` keeps the upstream queue size 1 (reliable, keep_last 1).
  In one smoke run `ros2 bag record` reported one message lost on the
  transport layer (1 of 4177 poses); a rerun lost none. The node itself
  processed every scan. The oracle's `unmatched` floor (1 %) absorbs this.
