# Design: Lazarus foundations

## Layout

```
fetch.sh               idempotent bootstrap (R1)
requirements*.txt      pinned deps
lazarus/prep.py        bag filter, writes ROS1 + rosbag2 (R2)
lazarus/oracle.py      metrics, verdict, reports (R3-R7)
tests/                 synthetic tests (pytest)
```

## prep

Reads the source ROS 1 bag with `rosbags` (`AnyReader`). Messages are
deserialised with the ROS1_NOETIC store, filtered, and written twice:
once to a ROS 1 bag (same store), once to a rosbag2 (messages converted to the
ROS2_JAZZY store by field name, dropping `Header.seq`). Bag timestamps are
preserved. The 1.0 s cut uses header stamps, since tf lookups use them.

## oracle

Runs are read with `AnyReader`, so a run may be a `.bag` or a rosbag2 dir.
`/slam_out_pose` → arrays (stamp ns, x, y, yaw). `/map` → last message only.

- Pose pair: inner join on stamp. unmatched = 1 - matched / max(nA, nB).
  ATE is the raw position difference (both runs share the map frame).
  Yaw difference is wrapped to [-pi, pi]. RPE compares relative motion
  `A_i^-1 A_{i+10}` to `B_i^-1 B_{i+10}` and takes the translation of the
  error transform.
- Map pair: geometry = count of differing fields. Cells are compared
  index-wise; if shapes differ both are padded with unknown (-1) to the larger
  shape. Occupied = value >= 50, known = value >= 0. Disagreement =
  xor count / or count over the union (0 if the union is empty).
- Band = per-metric max over all ROS1↔ROS1 pairs (0 with one run).
  Tolerance = max(band, floor). Candidate value = max over all
  ROS1↔cand pairs. Floors in metres use the ROS1 map resolution.
- INCONCLUSIVE is tested first: a band wider than 10 cells proves nothing.
- Exit codes: PASS 0, FAIL 1, INCONCLUSIVE 2.

Interface normaliser parses both formats into sorted lines `pub|sub|srv name
[type]`, dropping `/rosout`, `/rosout_agg`, `/parameter_events`, `/clock`,
logger services and ROS 2 parameter/type-description services, and ROS 1
connection details. Message types: `a/msg/B` → `a/B`.

## Errors

Missing runs or unreadable bags raise a clear error and exit 3. A missing
`/map` yields NaN map metrics (failing) without touching pose metrics.
