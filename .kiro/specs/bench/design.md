# Design: bench (wave 3)

## bench.sh

`bench.sh <case> <N>`: build the list of jobs `ros1_0..N-1`, `ros2_0..N-1`,
launch `replay.sh` for each in the background with `ROS_DOMAIN_ID=10+k`, wait
for each pid, fail if any failed. Then `python -m lazarus.oracle <case>`.
`replay.sh` gains three env overrides: `IN_CASE` (input dir, default the case),
`CFG` (params file), `ROS_DOMAIN_ID`. The q5 study is
`STACKS=ros1 IN_CASE=L101 CFG=configs/hector_mapping_q5.yaml ./bench.sh L101_Building_q5 3`.

## Determinism

ROS 2 already starts paused. ROS 1 adds `rosbag play --wait-for-subscribers`
(blocks until every published topic has a subscriber). Both runners advance
`/clock` to bag end + 2 s. Queue 1000 lives in `configs/hector_mapping.yaml`;
`configs/hector_mapping_q5.yaml` differs by that one line. bench.sh runs a
`check` step that greps these four fixes before starting containers.

## Mutants

`ros2/mutate.sh <name> [src_dir]` edits `src_dir` (default
`/ws/src/hector_mapping`) with python string replacement. It asserts the
pattern occurs exactly once, otherwise exits 1. Dockerfile:
`ARG MUTANT=` then `RUN [ -z "$MUTANT" ] || /mutate.sh "$MUTANT"` before
colcon. Image tag `lazarus-kiro/ros2-mut-<name>`; runs `runs/L101/mut_<name>_0`.

## Oracle changes

- `--name` sets the report basename (default case), so mutant reports do not
  overwrite `reports/<case>.*`.
- `--band-only` writes md/json with the ROS 1 band only.
- Per-run counts (poses, maps, scans fed) and per-pair unmatched counts.
- Failing metrics are grouped in families: pose (unmatched, ate, yaw, rpe),
  map (geometry, occ, known), interface; the md names the families that failed.
