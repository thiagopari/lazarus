from __future__ import annotations

from rosbags.highlevel import AnyReader
from rosbags.rosbag1 import Writer as Writer1

from lazarus.prep import TS1, TS2, prep

T = TS1.types


def _stamp(s):
    return T["builtin_interfaces/msg/Time"](sec=int(s), nanosec=int(round((s % 1) * 1e9)))


def _hdr(s, frame):
    return T["std_msgs/msg/Header"](seq=0, stamp=_stamp(s), frame_id=frame)


def _tf(s, parent, child):
    tr = T["geometry_msgs/msg/TransformStamped"](
        header=_hdr(s, parent), child_frame_id=child,
        transform=T["geometry_msgs/msg/Transform"](
            translation=T["geometry_msgs/msg/Vector3"](x=0.0, y=0.0, z=0.0),
            rotation=T["geometry_msgs/msg/Quaternion"](x=0.0, y=0.0, z=0.0, w=1.0)))
    return tr


def _scan(s):
    import numpy as np
    return T["sensor_msgs/msg/LaserScan"](
        header=_hdr(s, "/laser"), angle_min=0.0, angle_max=1.0,
        angle_increment=0.1, time_increment=0.0, scan_time=0.1,
        range_min=0.1, range_max=10.0,
        ranges=np.zeros(3, dtype=np.float32), intensities=np.zeros(0, dtype=np.float32))


def test_prep(tmp_path):
    src = tmp_path / "in.bag"
    TFM = "tf2_msgs/msg/TFMessage"
    with Writer1(src) as w:
        ctf = w.add_connection("/tf", TFM, typestore=TS1)
        csc = w.add_connection("/scan", "sensor_msgs/msg/LaserScan", typestore=TS1)
        cx = w.add_connection("/other", "std_msgs/msg/String", typestore=TS1)

        def wtf(s, *trs):
            w.write(ctf, int(s * 1e9), TS1.serialize_ros1(T[TFM](transforms=list(trs)), TFM))

        def wscan(s):
            w.write(csc, int(s * 1e9), TS1.serialize_ros1(_scan(s), "sensor_msgs/msg/LaserScan"))

        w.write(cx, 0, TS1.serialize_ros1(T["std_msgs/msg/String"](data="x"), "std_msgs/msg/String"))
        wscan(9.5)                                   # before first tf: dropped
        wtf(10.0, _tf(10.0, "/odom", "/base"), _tf(10.0, "/map", "nav"))
        wscan(10.5)                                  # inside 1 s: dropped
        wscan(11.0)                                  # kept (== first + 1.0)
        wtf(11.0, _tf(11.0, "/map", "/nav"))         # only nav: msg dropped
        wscan(12.0)                                  # kept

    c = prep(src, tmp_path / "out")
    assert c["scan_kept"] == 2 and c["scan_dropped_settle"] == 2
    assert c["tf_msgs_kept"] == 1 and c["tf_msgs_dropped"] == 1
    assert c["tf_transforms_kept"] == 1 and c["tf_transforms_dropped_nav"] == 2

    seen = {}
    for p in (tmp_path / "out" / "ros1.bag", tmp_path / "out" / "ros2"):
        with AnyReader([p], default_typestore=TS2) as r:
            rows = []
            for conn, t, raw in r.messages():
                m = r.deserialize(raw, conn.msgtype)
                if conn.topic == "/scan":
                    rows.append((conn.topic, t, m.header.frame_id, m.header.stamp.sec))
                else:
                    tr = m.transforms[0]
                    rows.append((conn.topic, t, tr.header.frame_id, tr.child_frame_id))
        seen[p.name] = rows
    assert seen["ros1.bag"] == seen["ros2"]
    assert ("/tf", 10_000_000_000, "odom", "base") in seen["ros2"]
    assert all(r[0] in ("/scan", "/tf") for r in seen["ros2"])
    assert [r for r in seen["ros2"] if r[0] == "/scan"][0][2] == "laser"
