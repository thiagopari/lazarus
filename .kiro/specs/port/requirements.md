# Requirements: port (wave 2)

Wave 2 ports hector_mapping to ROS 2 Jazzy and builds two replay harnesses
(ROS 1 Noetic reference, ROS 2 Jazzy port) in Docker. Terms follow
`lazarus-foundations`. A *runner* is the in-container script that records one
run. The *final map* is the last `/map` message in a run bag.

## R1 ROS 1 reference

1. THE SYSTEM SHALL build unmodified `upstream/hector_mapping` on
   `ros:noetic-ros-base` into the image `lazarus-kiro/ros1`.
2. WHEN `ros1/run.sh <input> <outdir> <params.yaml>` runs, THE SYSTEM SHALL, in
   order: start roscore and the node; start `rosbag record` of
   `/slam_out_pose` and `/map`; save `rosnode info` to `interface.txt`; run
   `rosbag play --clock`; publish `/clock` = bag end + 2 s; stop the recorder
   with SIGINT.
3. THE SYSTEM SHALL set `use_sim_time` and load the flat params file under the
   node's private namespace.

## R2 Port

1. THE SYSTEM SHALL provide `ros2_ws/src/hector_mapping`, a rclcpp port of
   upstream hector_mapping with the same BSD headers, parameter names and
   defaults, topics, services and message types.
2. THE SYSTEM SHALL keep upstream quirks: `mapOrigin -=
   getCellLength()/1000*0.5f`, and `reset_map` never sets `success`.
3. THE SYSTEM SHALL map latched publishers (map, map_metadata, markers, debug
   info) to transient_local depth-1 QoS.
4. THE SYSTEM SHALL subscribe to the scan topic with `SensorDataQoS` and the
   configured `scan_subscriber_queue_size` as depth.
5. THE SYSTEM SHALL publish `/slam_cloud` as `sensor_msgs/PointCloud`.
6. THE SYSTEM SHALL run the map publisher as a timer in its own callback group
   on a 2-thread MultiThreadedExecutor; all other callbacks share the default
   group, so they stay mutually exclusive as in ROS 1.
7. THE SYSTEM SHALL compute yaw with the `getRPY` maths of `tf::getYaw`.
8. THE SYSTEM SHALL create the listener as `TransformListener(buffer, node,
   true)`.
9. THE SYSTEM SHALL use snake_case in `HectorIterData` / `HectorDebugInfo`.
10. THE SYSTEM SHALL name the executable `hector_mapping` through OUTPUT_NAME.
11. THE SYSTEM SHALL record each porting hazard in `PORTING_NOTES.md` with the
    ROS 1 behaviour, the ROS 2 trap, the fix and file:line.

## R3 ROS 2 runner

1. WHEN `ros2/run.sh <input> <outdir> <params.yaml>` runs, THE SYSTEM SHALL
   follow the R1.2 contract, wrapping the flat params in `ros__parameters`
   and setting `use_sim_time`.
2. THE SYSTEM SHALL start `ros2 bag play --clock --start-paused`, wait until
   `ros2 topic info -v` lists the player on `/scan` and `/tf`, then resume.
3. THE SYSTEM SHALL enable job control (`set -m`) so `ros2 bag record` receives
   SIGINT.

## R4 Config

1. `configs/hector_mapping.yaml` SHALL hold the `mapping_default.launch`
   values, base_frame `base_footprint`, odom_frame `nav` and
   `scan_subscriber_queue_size: 1000`, as one flat file for both stacks.

## R5 Replay

1. WHEN `replay.sh <ros1|ros2> <case> <run> [image]` runs, THE SYSTEM SHALL run
   one container with `data/in/<case>` read-only and write
   `runs/<case>/<run>/`.
2. THE SYSTEM SHALL use only `lazarus-kiro/*` images and
   `DOCKER_CONFIG=$PWD/.docker`.
3. WHEN a smoke test of one ROS 1 and one ROS 2 L101 run completes, THE SYSTEM
   SHALL run the oracle and report scan and pose counts and the metrics.
