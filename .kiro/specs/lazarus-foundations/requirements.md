# Requirements: Lazarus foundations (wave 1)

Lazarus ports hector_mapping (ROS 1 Noetic) to ROS 2 Jazzy. Wave 1 delivers the
data pipeline and the equivalence oracle, in Python only.

Terms: a *case* is one bag (`L101`, `Arena`). A *run* is one execution of a
node on a case, stored in `runs/<case>/<name>_<i>/`. A *cell* is one map cell
(`resolution` metres). The *band* is the worst ROS1↔ROS1 pair.

## R1 Fetch

1. WHEN `fetch.sh` runs, THE SYSTEM SHALL place upstream hector_slam at commit
   7887da5d4e43655e7405ed7c433bfc475665e9c9 in `upstream/`.
2. WHEN `fetch.sh` runs, THE SYSTEM SHALL download each bag into `data/bags/`
   and verify its sha256.
3. IF a bag exists with a correct sha256, THEN THE SYSTEM SHALL NOT download it
   again.
4. IF a download has a wrong sha256, THEN THE SYSTEM SHALL delete it and exit
   non-zero.
5. WHEN `fetch.sh` runs, THE SYSTEM SHALL create `.venv` with pinned `rosbags`,
   numpy and matplotlib, and run prep on both bags.
6. WHEN `fetch.sh` runs a second time, THE SYSTEM SHALL leave existing results
   unchanged and succeed.

## R2 Prep

1. WHEN prep processes a bag, THE SYSTEM SHALL write `data/in/<case>/` holding a
   ROS 1 bag and a rosbag2 with identical messages.
2. THE SYSTEM SHALL keep only `/scan` and `/tf`.
3. THE SYSTEM SHALL strip one leading `/` from every frame id.
4. THE SYSTEM SHALL drop transforms whose child frame is `nav`, and drop a `/tf`
   message left with no transforms.
5. THE SYSTEM SHALL drop scans stamped earlier than first `/tf` stamp + 1.0 s.
6. THE SYSTEM SHALL print kept and dropped counts.

## R3 Oracle: pose metrics

1. WHEN two runs are compared, THE SYSTEM SHALL match `/slam_out_pose` messages
   by exact stamp.
2. THE SYSTEM SHALL report unmatched fraction, ATE RMS and max (m), yaw RMS
   (deg), and RPE RMS over 10-pose steps in the body frame (m).
3. IF no poses match, THEN the pose metrics SHALL be NaN and count as failing.

## R4 Oracle: map metrics

1. WHEN two runs are compared, THE SYSTEM SHALL compare the last `/map` of each.
2. THE SYSTEM SHALL report geometry mismatch (count of differing fields among
   width, height, resolution, origin x, y, yaw), occupied-cell disagreement and
   known-cell disagreement.
3. THE SYSTEM SHALL compute map metrics independently of pose metrics, so a
   failure or NaN in one family never blanks the other.

## R5 Oracle: verdict

1. THE SYSTEM SHALL set each metric's tolerance to max(band value, floor).
2. Floors: unmatched 1%, geometry 0, ATE RMS and RPE half a cell, ATE max one
   cell, yaw 0.5°, map fractions 1%.
3. IF the band ATE RMS exceeds 10 cells, THEN the verdict SHALL be INCONCLUSIVE.
4. ELSE IF the worst ROS1↔cand value is within tolerance on every metric AND the
   normalised interfaces match, THEN the verdict SHALL be PASS.
5. OTHERWISE the verdict SHALL be FAIL.
6. WHERE `--cand <prefix>` is given, THE SYSTEM SHALL judge `<prefix>_*` runs
   in place of `ros2_*`.

## R6 Interface

1. THE SYSTEM SHALL normalise `rosnode info` and `ros2 node info` text: drop
   infrastructure topics and services, map `pkg/msg/T` to `pkg/T`.
2. THE SYSTEM SHALL diff the normalised ROS 1 and candidate interfaces.

## R7 Output

1. THE SYSTEM SHALL write `reports/<case>.md`, `.json` and `.png`.
2. THE PNG SHALL overlay the trajectories and the maps.

## R8 Constraints

1. No commit, push or remote; nothing read outside the repo.
2. `.kiro` is never gitignored; `data/ runs/ upstream/ .venv/ .docker/` are.
