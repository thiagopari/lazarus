"""Synthetic run builders shared by the tests."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rosbags.rosbag1 import Writer as Writer1  # noqa: E402
from rosbags.rosbag2 import Writer as Writer2  # noqa: E402

from lazarus.prep import TS1, TS2, to_store  # noqa: E402

IFACE_ROS1 = """\
--------------------------------------------------------------------------------
Node [/hector_mapping]
Publications:
 * /map [nav_msgs/OccupancyGrid]
 * /slam_out_pose [geometry_msgs/PoseStamped]
 * /tf [tf2_msgs/TFMessage]
 * /rosout [rosgraph_msgs/Log]

Subscriptions:
 * /scan [sensor_msgs/LaserScan]
 * /tf [tf2_msgs/TFMessage]

Services:
 * /hector_mapping/get_loggers
 * /hector_mapping/set_logger_level

contacting node http://host:1234/ ...
Pid: 99
Connections:
 * topic: /rosout
    * to: /rosout
"""

IFACE_ROS2 = """\
/hector_mapping
  Subscribers:
    /parameter_events: rcl_interfaces/msg/ParameterEvent
    /scan: sensor_msgs/msg/LaserScan
    /tf: tf2_msgs/msg/TFMessage
  Publishers:
    /map: nav_msgs/msg/OccupancyGrid
    /parameter_events: rcl_interfaces/msg/ParameterEvent
    /rosout: rcl_interfaces/msg/Log
    /slam_out_pose: geometry_msgs/msg/PoseStamped
    /tf: tf2_msgs/msg/TFMessage
  Service Servers:
    /hector_mapping/describe_parameters: rcl_interfaces/srv/DescribeParameters
    /hector_mapping/get_parameters: rcl_interfaces/srv/GetParameters
  Service Clients:

  Action Servers:

  Action Clients:

"""

N = 200
RES = 0.05


def base_poses():
    i = np.arange(N)
    stamps = 10**9 + i * 50_000_000
    th = 0.02 * i
    return stamps, 3 * np.cos(th), 3 * np.sin(th), th + np.pi / 2


def base_map():
    d = np.zeros((100, 100), dtype=np.int8)
    d[0, :] = d[-1, :] = d[:, 0] = d[:, -1] = 100
    d[40:60, 40:60] = -1
    d[50, 10:30] = 100
    return d


def _header(stamp_ns, frame="map"):
    return TS1.types["std_msgs/msg/Header"](
        seq=0, stamp=TS1.types["builtin_interfaces/msg/Time"](
            sec=int(stamp_ns // 10**9), nanosec=int(stamp_ns % 10**9)),
        frame_id=frame)


def make_run(path: Path, fmt: str, *, dx=0.0, stamp_off=0, origin_dx=0.0,
             noise=0.0, seed=0, iface=None):
    """Write a synthetic run dir. fmt is 'ros1' or 'ros2'."""
    path.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    stamps, x, y, yaw = base_poses()
    x = x + dx + rng.normal(0, noise, N)
    y = y + rng.normal(0, noise, N)
    V3 = TS1.types["geometry_msgs/msg/Vector3"]
    P = TS1.types["geometry_msgs/msg/Point"]
    Q = TS1.types["geometry_msgs/msg/Quaternion"]
    Pose = TS1.types["geometry_msgs/msg/Pose"]
    PS = TS1.types["geometry_msgs/msg/PoseStamped"]
    del V3
    msgs = []
    for k in range(N):
        pose = Pose(position=P(x=float(x[k]), y=float(y[k]), z=0.0),
                    orientation=Q(x=0.0, y=0.0, z=float(np.sin(yaw[k] / 2)),
                                  w=float(np.cos(yaw[k] / 2))))
        t = int(stamps[k] + stamp_off)
        msgs.append(("/slam_out_pose", t, "geometry_msgs/msg/PoseStamped",
                     PS(header=_header(t), pose=pose)))
    d = base_map()
    Info = TS1.types["nav_msgs/msg/MapMetaData"]
    Grid = TS1.types["nav_msgs/msg/OccupancyGrid"]
    T = TS1.types["builtin_interfaces/msg/Time"]
    info = Info(map_load_time=T(sec=0, nanosec=0), resolution=RES, width=100,
                height=100,
                origin=Pose(position=P(x=-2.5 + origin_dx, y=-2.5, z=0.0),
                            orientation=Q(x=0.0, y=0.0, z=0.0, w=1.0)))
    last = int(stamps[-1] + stamp_off)
    msgs.append(("/map", last, "nav_msgs/msg/OccupancyGrid",
                 Grid(header=_header(last), info=info, data=d.ravel())))
    if fmt == "ros1":
        with Writer1(path / "run.bag") as w:
            conns = {}
            for topic, t, mt, m in msgs:
                if topic not in conns:
                    conns[topic] = w.add_connection(topic, mt, typestore=TS1)
                w.write(conns[topic], t, TS1.serialize_ros1(m, mt))
    else:
        with Writer2(path / "bag", version=9) as w:
            conns = {}
            for topic, t, mt, m in msgs:
                if topic not in conns:
                    conns[topic] = w.add_connection(topic, mt, typestore=TS2)
                w.write(conns[topic], t,
                        TS2.serialize_cdr(to_store(m, TS2), mt))
    (path / "interface.txt").write_text(
        iface if iface is not None
        else (IFACE_ROS1 if fmt == "ros1" else IFACE_ROS2))
    return path


@pytest.fixture
def case(tmp_path):
    """runs/c with two near-identical ROS1 runs (1 mm noise)."""
    root = tmp_path / "runs" / "c"
    make_run(root / "ros1_0", "ros1", noise=0.001, seed=1)
    make_run(root / "ros1_1", "ros1", noise=0.001, seed=2)
    return tmp_path
