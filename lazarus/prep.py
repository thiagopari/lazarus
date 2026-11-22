"""Prepare a hector_mapping bag for replay: keep /scan and /tf, fix frame ids.

Writes data/in/<case>/ros1.bag and data/in/<case>/ros2/ (rosbag2) holding
identical messages.
"""

from __future__ import annotations

import argparse
import dataclasses
import shutil
import sys
from pathlib import Path

from rosbags.highlevel import AnyReader
from rosbags.rosbag1 import Writer as Writer1
from rosbags.rosbag2 import Writer as Writer2
from rosbags.typesys import Stores, get_types_from_msg, get_typestore

KEEP = ("/scan", "/tf")
DROP_CHILD = "nav"
SETTLE_S = 1.0

TS1 = get_typestore(Stores.ROS1_NOETIC)
TS2 = get_typestore(Stores.ROS2_JAZZY)

# Noetic's store lacks the tf types. Old bags use tf/tfMessage, nodes use
# tf2_msgs/TFMessage; both have the same wire format and md5sum.
_TF_DEF = "geometry_msgs/TransformStamped[] transforms"
TS1.register(get_types_from_msg(_TF_DEF, "tf2_msgs/msg/TFMessage"))
TS1.register(get_types_from_msg(_TF_DEF, "tf/msg/tfMessage"))
TF_TYPE = "tf2_msgs/msg/TFMessage"


def _strip(frame: str) -> str:
    return frame[1:] if frame.startswith("/") else frame


def _stamp_s(stamp) -> float:
    return stamp.sec + stamp.nanosec * 1e-9


def to_store(obj, store):
    """Convert a rosbags message to the same type in another typestore."""
    if dataclasses.is_dataclass(obj):
        cls = store.types[obj.__msgtype__]
        kwargs = {
            f.name: to_store(getattr(obj, f.name), store)
            for f in dataclasses.fields(cls)
            if hasattr(obj, f.name)
        }
        return cls(**kwargs)
    if isinstance(obj, list):
        return [to_store(o, store) for o in obj]
    return obj


def filter_messages(messages, settle=SETTLE_S):
    """Filter (topic, bag_time_ns, msg) triples. Returns (kept, counts).

    messages: iterable of (topic, t_ns, msg) in bag order, ROS1 typed.
    settle: seconds after the first /tf below which scans are dropped; None
    keeps every scan (ablation only).
    """
    counts = {
        "scan_kept": 0, "scan_dropped_settle": 0, "scan_frames_stripped": 0,
        "tf_msgs_kept": 0, "tf_msgs_dropped": 0,
        "tf_transforms_kept": 0, "tf_transforms_dropped_nav": 0,
        "tf_frames_stripped": 0,
    }
    first_tf = None
    out = []
    for topic, t, msg in messages:
        if topic == "/tf":
            if first_tf is None and msg.transforms:
                first_tf = _stamp_s(msg.transforms[0].header.stamp)
            kept = []
            for tr in msg.transforms:
                counts["tf_frames_stripped"] += (
                    tr.header.frame_id.startswith("/")
                ) + tr.child_frame_id.startswith("/")
                tr.header.frame_id = _strip(tr.header.frame_id)
                tr.child_frame_id = _strip(tr.child_frame_id)
                if tr.child_frame_id == DROP_CHILD:
                    counts["tf_transforms_dropped_nav"] += 1
                else:
                    kept.append(tr)
                    counts["tf_transforms_kept"] += 1
            if kept:
                msg.transforms = kept
                counts["tf_msgs_kept"] += 1
                out.append((topic, t, msg))
            else:
                counts["tf_msgs_dropped"] += 1
        elif topic == "/scan":
            if settle is not None and (
                first_tf is None or _stamp_s(msg.header.stamp) < first_tf + settle
            ):
                counts["scan_dropped_settle"] += 1
                continue
            counts["scan_frames_stripped"] += msg.header.frame_id.startswith("/")
            msg.header.frame_id = _strip(msg.header.frame_id)
            counts["scan_kept"] += 1
            out.append((topic, t, msg))
    return out, counts


def read_bag(path: Path):
    with AnyReader([path], default_typestore=TS1) as reader:
        conns = [c for c in reader.connections if c.topic in KEEP]
        for conn, t, raw in reader.messages(connections=conns):
            msg = TS1.deserialize_ros1(raw, conn.msgtype)
            if conn.topic == "/tf":
                msg = TS1.types[TF_TYPE](transforms=msg.transforms)
                yield conn.topic, t, msg, TF_TYPE
            else:
                yield conn.topic, t, msg, conn.msgtype


def prep(bag: Path, out: Path, settle=SETTLE_S) -> dict:
    types = {}

    def stream():
        for topic, t, msg, mt in read_bag(bag):
            types[topic] = mt
            yield topic, t, msg

    msgs, counts = filter_messages(stream(), settle)
    out.mkdir(parents=True, exist_ok=True)
    p1, p2 = out / "ros1.bag", out / "ros2"
    for p in (p1, p2):
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()
    with Writer1(p1) as w1, Writer2(p2, version=9) as w2:
        c1 = {t: w1.add_connection(t, mt, typestore=TS1) for t, mt in types.items()}
        c2 = {t: w2.add_connection(t, mt, typestore=TS2) for t, mt in types.items()}
        for topic, t, msg in msgs:
            mt = types[topic]
            w1.write(c1[topic], t, TS1.serialize_ros1(msg, mt))
            w2.write(c2[topic], t, TS2.serialize_cdr(to_store(msg, TS2), mt))
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bag", type=Path)
    ap.add_argument("--case", help="case name (default: bag file stem)")
    ap.add_argument("--out", type=Path, default=Path("data/in"))
    ap.add_argument("--no-settle", action="store_true",
                    help="keep every scan (ablation only; use another --case)")
    a = ap.parse_args(argv)
    case = a.case or a.bag.stem
    counts = prep(a.bag, a.out / case, None if a.no_settle else SETTLE_S)
    print(f"prep {case}:")
    for k, v in counts.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
