# Design: port (wave 2)

## Layout

```
ros1/Dockerfile, ros1/run.sh      reference image and runner
ros2/Dockerfile, ros2/run.sh      port image and runner
ros2_ws/src/hector_mapping/       the port (ament_cmake)
configs/hector_mapping.yaml       flat params for both stacks
replay.sh                         one container -> runs/<case>/<run>/
```

Docker build context is the repo root (`-f ros1/Dockerfile .`), trimmed by
`.dockerignore` (no `data/ runs/ .venv/ .git`).

## Port structure

Same files as upstream. `lib` headers (`include/hector_slam_lib`) are copied
as is, except `UtilFunctions.h` (tf2 `Matrix3x3::getRPY` yaw).
`HectorMappingRos` becomes an `rclcpp::Node` named `hector_mapping`:

- parameters: `declare_parameter` with the upstream default, same names.
  Doubles are declared as doubles, so YAML values must be written as floats.
- scan: `create_subscription<LaserScan>(topic, SensorDataQoS().keep_last(n))`.
- map: `create_wall_timer` is wrong under sim time, so `create_timer` on the
  node clock, in a MutuallyExclusive group of its own. One publish happens in
  the constructor (ROS 1 loop publishes at start).
- tf: `tf2_ros::Buffer` + `TransformListener(buffer, this, true)`;
  `canTransform(..., 0.5 s)` replaces `waitForTransform`.
- `/slam_cloud`: laser_geometry gives PointCloud2; a small converter fills
  `sensor_msgs/PointCloud` (points plus `intensity`/`index` channels).

## Runners

Both runners: set sim time, start node, start recorder, write
`interface.txt`, play bag with clock, publish final `/clock` (bag end + 2 s,
held for a few seconds), SIGINT the recorder, wait for it.

ROS 1: roscore, `rosparam load` of the flat file into `/hector_mapping`.
ROS 2: params file wrapped in `hector_mapping: ros__parameters:` plus
`use_sim_time: true`; paused play; discovery wait; `ros2 service call
/pause`-style resume (`ros2 service call /rosbag2_player/resume`).

## Replay

`replay.sh` mounts `data/in/<case>` at `/in:ro`, `runs/<case>/<run>` at
`/out`, `configs` at `/cfg:ro`, runs `/run.sh /in/<bag> /out /cfg/hector_mapping.yaml`.
ROS 1 input is `ros1.bag`, ROS 2 input is `ros2/`.
