# ROS 1 reference: unmodified upstream hector_mapping on Noetic.
# Build from the repo root: docker build -f ros1/Dockerfile -t lazarus-kiro/ros1 .
FROM ros:noetic-ros-base

RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential cmake libeigen3-dev libboost-thread-dev \
      ros-noetic-nav-msgs ros-noetic-visualization-msgs ros-noetic-tf \
      ros-noetic-message-filters ros-noetic-laser-geometry \
      ros-noetic-message-generation ros-noetic-message-runtime \
      ros-noetic-std-srvs ros-noetic-geometry-msgs ros-noetic-rosbag \
      python3-rospy ros-noetic-rosgraph-msgs \
    && rm -rf /var/lib/apt/lists/*

# upstream/hector_mapping is copied untouched.
COPY upstream/hector_mapping /ws/src/hector_mapping
RUN chmod -R a+rX /ws/src
RUN . /opt/ros/noetic/setup.sh && cd /ws && catkin_make -DCMAKE_BUILD_TYPE=Release

COPY ros1/run.sh /run.sh
RUN chmod 755 /run.sh
ENTRYPOINT ["/run.sh"]
