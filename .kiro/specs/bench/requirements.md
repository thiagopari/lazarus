# Requirements: bench (wave 3)

Wave 3 runs ROS 1 and ROS 2 replays under the same machine load, explains any
ROS 1 run-to-run spread, and proves the oracle fails realistic porting bugs.
Terms follow `lazarus-foundations` and `port`. A *mutant* is the port with one
deliberate one-line bug. The *fixed band* is the ROS 1 band with all
determinism fixes in place; the *q5 band* is the ROS 1 band with upstream's
`scan_subscriber_queue_size: 5`.

## R1 Benchmark

1. WHEN `bench.sh <case> <N>` runs, THE SYSTEM SHALL start N ROS 1 and N ROS 2
   replay containers at the same time, named `ros1_<i>` and `ros2_<i>`, in
   `runs/<case>/`.
2. THE SYSTEM SHALL give every container its own `ROS_DOMAIN_ID`, so ROS 2
   runs cannot discover each other.
3. WHEN all containers have finished, THE SYSTEM SHALL run the oracle and write
   `reports/<case>.{md,json,png}`.
4. IF any container fails, THEN THE SYSTEM SHALL exit non-zero and not run the
   oracle.
5. THE SYSTEM SHALL print the wall time of the replays.
6. WHERE `STACKS=ros1` is set, THE SYSTEM SHALL run only ROS 1 and write a band
   report (`--band-only`) instead of a verdict.

## R2 Determinism

1. THE SYSTEM SHALL NOT widen a floor or tolerance to obtain a verdict.
2. THE SYSTEM SHALL apply each of these fixes identically to both stacks, and
   check each is in place: scan queue 1000 (shared config); 1 s warm-up in
   prep; no scan published before the node is subscribed (ROS 2 paused start,
   ROS 1 `--wait-for-subscribers`); final `/clock` advance.
3. THE SYSTEM SHALL measure three ROS 1 runs with queue 5 in
   `runs/L101_Building_q5/` and report that band next to the fixed band.
4. THE README SHALL contain "What it took to make the replay deterministic".

## R3 Mutants

1. `ros2/mutate.sh <name>` SHALL patch the port sources in place and exit
   non-zero if the patch does not apply or changes nothing.
2. `ros2/Dockerfile` SHALL apply the mutant given by the `MUTANT` build arg
   before compiling.
3. Mutants: `param_typo` (map_update_angle_thresh declared under another name),
   `stamp_now` (pose stamped with `now()`), `origin_fix` (the `/1000` origin
   quirk removed).
4. Each mutant SHALL build without warnings about the patch and run to the end.
5. THE ORACLE SHALL judge `--cand mut_<name>` and SHALL report FAIL for each;
   the report names the metric family that caught it.

## R4 Missing poses

1. THE ORACLE SHALL report per run the pose count, the scans fed (from the
   prep log) and per pair the stamps present in only one run.
2. THE README caveats SHALL explain any non-zero count.

## R5 Disk and constraints

1. `runs/` SHALL stay under 20 GB; nothing outside `runs/` is deleted.
2. `DOCKER_CONFIG=$PWD/.docker`; only `lazarus-kiro/*` images.
3. No commit, push or remote; nothing read outside the repo.
