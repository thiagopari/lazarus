# ROS 2 port of hector_mapping on Jazzy.
# Build from the repo root: docker build -f ros2/Dockerfile -t lazarus-kiro/ros2 .
# Mutants: add --build-arg MUTANT=<name> (see ros2/mutate.sh).
FROM ros:jazzy

RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential cmake python3-colcon-common-extensions \
      ros-jazzy-rosidl-default-generators ros-jazzy-rosidl-default-runtime \
      ros-jazzy-ament-cmake ros-jazzy-eigen3-cmake-module libeigen3-dev \
      ros-jazzy-geometry-msgs ros-jazzy-nav-msgs ros-jazzy-sensor-msgs \
      ros-jazzy-std-msgs ros-jazzy-std-srvs ros-jazzy-visualization-msgs \
      ros-jazzy-tf2 ros-jazzy-tf2-ros ros-jazzy-message-filters \
      ros-jazzy-laser-geometry ros-jazzy-rosbag2 ros-jazzy-rosbag2-storage-default-plugins \
      ros-jazzy-rosgraph-msgs ros-jazzy-rosbag2-interfaces python3-yaml \
    && rm -rf /var/lib/apt/lists/*

COPY ros2_ws/src /ws/src
# Optional porting bug for the oracle's negative controls:
#   docker build --build-arg MUTANT=param_typo -t lazarus-kiro/ros2-mut-param_typo ...
ARG MUTANT=
COPY ros2/mutate.sh /mutate.sh
RUN chmod 755 /mutate.sh && { [ -z "$MUTANT" ] || /mutate.sh "$MUTANT"; }
RUN chmod -R a+rX /ws/src
RUN . /opt/ros/jazzy/setup.sh && cd /ws && colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release

COPY ros2/run.sh /run.sh
RUN chmod 755 /run.sh
ENTRYPOINT ["/run.sh"]
