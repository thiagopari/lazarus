# Lazarus

**Kiroween 2026, Resurrection category:** a dead robot stack (ROS 1 Noetic) is
brought back on ROS 2 Jazzy, and an oracle checks that it behaves the same.

Lazarus ports hector_mapping (ROS 1 Noetic, BSD) to ROS 2 Jazzy and proves the
port behaves like the original. Upstream:
github.com/tu-darmstadt-ros-pkg/hector_slam at
7887da5d4e43655e7405ed7c433bfc475665e9c9. Results page: `docs/index.html`.

## Why now

- ROS 1 Noetic reached end of life in May 2025. Nothing in that stack gets
  free security fixes any more.
- Porting by LLM is not solved. ROSTrans ([arXiv 2610.41168](https://arxiv.org/abs/2610.41168),
  Oct 2026) reports frontier LLMs under 10.9 % pass@1 on ROS 1 to ROS 2 porting,
  and most generated ports compiled and then failed at run time. A port needs a
  run-time check, not only a build.
- EU Cyber Resilience Act: reporting of actively exploited vulnerabilities
  applies from 11 Sep 2026, the main obligations from 11 Dec 2027. Makers need
  to know what ships in the product.

## The three pieces

1. **The port.** `ros2_ws/src/hector_mapping`, written file by file from upstream
   with the hazards in `ros2_ws/src/hector_mapping/PORTING_NOTES.md`. The ROS 1 reference is the unmodified
   upstream package built in `ros1/Dockerfile`.
2. **The equivalence oracle.** `lazarus/oracle.py` compares `/slam_out_pose` and the
   last `/map` of ROS 1 runs against ROS 2 runs, using the run-to-run spread of
   ROS 1 as the tolerance. Verdicts: PASS, FAIL, INCONCLUSIVE. Mutants of the port
   show that it fails real bugs.
3. **The SBOM and CVE report.** `lazarus/sbom.py` lists the packages the node
   loads in each image (CycloneDX 1.5), looks them up in OSV.dev (Ubuntu LTS and
   Ubuntu Pro feeds), flags CISA KEV entries and sorts each CVE into fixed in
   free updates, fixed only in Pro, or no fix.

## Results

### Equivalence (ROS 1 vs ROS 2, N=3 each)

| Case | Verdict | ROS 1 poses | ROS 2 poses | Scans fed | Last maps | Worst unmatched (floor 1 %) | Other metrics |
|---|---|---|---|---|---|---|---|
| L101 | PASS | 4177, 4177, 4177 | 4176, 4175, 4175 | 4177 | 55 each | 0.048 % | all 0 |
| Arena | PASS | 10282, 10272, 10278 | 10348, 10349, 10348 | 10349 | 132 each | 0.74 % | all 0 |

"Other metrics": ATE RMS and max, yaw RMS, RPE RMS, map geometry, occupied-cell
and known-cell disagreement. Pose counts differ because the recorder drops
poses (see Caveats). Reports: `reports/L101.md`, `reports/Arena.md`.

### Mutants (the oracle must say FAIL)

| Mutant | Verdict | ATE RMS | Occupied-cell disagreement |
|---|---|---|---|
| `param_typo` | FAIL | 0.208 m | 59.7 % |
| `stamp_now` | FAIL | NaN (100 % unmatched) | 0 % |
| `origin_fix` | FAIL | 0 m | 0 % (geometry metric 2, tolerance 0) |

Details are in the Negative controls section.

### SBOM and CVEs (runtime closure of the node binary, OSV run of Nov 22)

| Image | Packages | Not covered by OSV | CVEs | Fixed in free updates | Fixed only in Pro | No fix | In KEV |
|---|---|---|---|---|---|---|---|
| Noetic (Ubuntu 20.04) | 27 | 12 | 100 | 0 | 37 | 63 | 0 |
| Jazzy (Ubuntu 24.04) | 47 | 38 | 14 | 7 | 0 | 7 | 0 |
| Jazzy after `apt-get upgrade` | 47 | 38 | 7 | 0 | 0 | 7 | 0 |

Source: `reports/sbom.md` and `reports/sbom_*.json`. Noetic's 100 findings are
mostly expat (39) and glibc (34). Updating Jazzy for free removes every
fixable finding; the seven left have no fix in either feed. On Noetic no
finding has a free update, and 37 are fixed only with Ubuntu Pro. No finding is
in the CISA KEV catalogue. OSV is a live feed, so the counts move: a Dec 1
re-run found 102 (Noetic), 16 (Jazzy) and 9 (Jazzy patched).

## Determinism: what it took to make the replay repeatable

Four things were suspected of making replays differ from run to run. Each fix
is applied to both stacks, and `bench.sh` refuses to start if one is missing.
What each one buys is measured below; the table here only says what each does.

| Suspected source | Fix | Where |
|---|---|---|
| Scan queue overflow: a slow scan match may let the subscriber queue drop scans. | `scan_subscriber_queue_size: 1000` (upstream launch default is 5). | `configs/hector_mapping.yaml`, read by both runners |
| First tf missed: the first scans may arrive before the tf listener has a transform. | Prep drops scans stamped earlier than first `/tf` + 1 s. | `lazarus/prep.py` `SETTLE_S` |
| Early scans lost before the node is subscribed (DDS discovery in ROS 2, connection set-up in ROS 1). | ROS 2: `ros2 bag play --start-paused`, resume once the player is visible on `/scan` and `/tf` and the node is subscribed. ROS 1: `rosbag play --wait-for-subscribers`. | `ros2/run.sh`, `ros1/run.sh` |
| The last map may depend on where the map publish timer last fired. | After play, publish `/clock` = bag end + 2 s (held 4 s) so one more timer iteration runs. | both `run.sh` |

Containers run concurrently with their own `ROS_DOMAIN_ID`, so ROS 2 runs do
not discover each other, and all replays share the same machine load.

### What the fixes buy (ablation, 3 runs per setup)

`ABLATE=<queue|settle|start|clock|upstream> ./bench.sh <case> 3` turns one fix
off (all four for `upstream`) and writes `runs/<case>_abl_<name>/` and a band
report `reports/<case>_abl_<name>.md`. Without `ABLATE` the fixed setup runs.
Band = largest difference between any two of the 3 runs. "unmatched" is the
share of poses present in one run and missing in the other (recorder loss, see
caveats). The ROS 2 fixed row comes from the `ros2_*` runs of the main bench
(`reports/L101_ros2_fixed_band.md`).

| Case | Setup (what is off) | Stack | ATE RMS band | ATE max band | yaw RMS band | map occupied disagreement band | unmatched band |
|---|---|---|---|---|---|---|---|
| L101 | none (fixed) | ROS 1 | 0 m | 0 m | 0 | 0 | 0 |
| L101 | none (fixed) | ROS 2 | 0 m | 0 m | 0 | 0 | 0.048 % |
| L101 | queue fix off (queue 5) | ROS 1 | 0 m | 0 m | 0 | 0 | 0.024 % |
| L101 | settle fix off (all scans kept) | ROS 1 | 0 m | 0 m | 0 | 0 | 0.071 % |
| L101 | start fix off (no paused start) | ROS 2 | 0 m | 0 m | 0 | 0 | 0.024 % |
| L101 | clock fix off (no final `/clock`) | ROS 1 | 0 m | 0 m | 0 | 0 | 0.024 % |
| L101 | all four off (upstream defaults) | ROS 1 | 0.588 m | 2.02 m | 1.18 | 0.833 | 0.119 % |
| Arena | fixed (main bench) | ROS 1 | 0 m | 0 m | 0 | 0 | 0.70 % |
| Arena | all four off (upstream defaults) | ROS 1 | 15.3 m | 56.6 m | 66.5 | 0.708 | 0.52 % |

What the data says:

- On L101, turning off any one fix leaves the band at zero for every
  trajectory and map metric. Taken alone, none of the four buys a measurable
  gain in run-to-run spread there. This includes the queue fix, as before.
- With all four off, the runs differ a lot: on L101 the ATE RMS band is
  0.59 m, on Arena 15.3 m, and the maps disagree on 83 % and 71 % of occupied
  cells. So the four fixes together matter. The data does not say which
  combination is needed: only single fixes and the all-off setup were run, so
  an interaction between fixes is possible and was not isolated.
- Settle off is reproducible but is a different input, not a noisier one. It
  feeds 4222 scans instead of 4177, and the 3 runs agree with each other. How
  far its result differs from the fixed run was not measured.
- Clock off gives one map fewer (54 instead of 55) with the same poses; the
  3 runs are identical to each other, and the poses match the fixed run. The
  map difference to the fixed run was not measured.
- The upstream-defaults pose counts are lower than the scans fed (L101 4202 to
  4207 of 4222, Arena 10307 to 10322 of 10376). The unmatched share there mixes
  recorder loss with the runs having diverged.
- ROS 1 spread is exactly zero in the fixed setup on both bags for every
  trajectory and map metric, so no tolerance had to be argued.
- Load: each ablation ran 3 containers; the fixed main bench ran 3+3.

Could the oracle have caught the `param_typo` bug without these fixes? No. On
L101 its ATE RMS is 0.208 m (`reports/L101_mut_param_typo.md`), below the ATE RMS band of the
upstream-defaults setup on the same bag: 0.588 m on the Nov 22 bench
(`reports/L101_abl_upstream.md`) and 0.480 m on a Dec 1 rerun. Both bands are
above 0.208 m, so the conclusion holds for either. Four more of its pose and map
metrics (ATE max 1.54 m, yaw 0.284, occupied-cell disagreement 0.597, known-cell
disagreement 0.101) also fall below the matching upstream-defaults bands; only
RPE RMS (0.0564 against 0.0555) is above its band, by 1.6 %.

## Negative controls (mutants)

`ros2/mutate.sh <name>` applies a one-line porting bug at image build time
(`docker build --build-arg MUTANT=<name> -f ros2/Dockerfile -t
lazarus-kiro/ros2-mut-<name> .`). It exits non-zero if the pattern is not found
exactly once. Each mutant builds without warnings and runs to the end. Judged
with `.venv/bin/python -m lazarus.oracle L101 --cand mut_<name> --name L101_mut_<name>`:

| Mutant | Bug | Verdict | Caught by |
|---|---|---|---|
| `param_typo` | `map_update_angle_thresh` declared as `..._threshold`; YAML value ignored, default 0.9 used instead of 0.06 | FAIL | pose and map: ATE RMS 0.208 m, ATE max 1.54 m, occupied-cell disagreement 59.7 % |
| `stamp_now` | pose stamped with `now()` instead of the scan stamp | FAIL | pose only: 100 % unmatched, so every other pose metric is NaN |
| `origin_fix` | the upstream `/1000` origin quirk "fixed" | FAIL | map only: geometry (origin x and y differ by half a cell) |

Reports: `reports/L101_mut_<name>.{md,json,png}`.

## How to run

```
./fetch.sh                  # upstream, bags, venv, prepped inputs (idempotent)
docker build -f ros1/Dockerfile -t lazarus-kiro/ros1 .
docker build -f ros2/Dockerfile -t lazarus-kiro/ros2 .
./bench.sh <case> <N>       # N ROS 1 + N ROS 2 replays at once, then the oracle
ABLATE=<name> ./bench.sh <case> <N>   # one fix off, band report only (see below)
.venv/bin/python -m pytest -q

# ABLATE=settle and ABLATE=upstream read data/in/<case>_nosettle; make it first
# (<file>: Team_Hector_MappingBox_L101_Building.bag or
#  Team_Hector_MappingBox_RoboCup_2011_Rescue_Arena.bag)
.venv/bin/python -m lazarus.prep data/bags/<file> --no-settle --case <case>_nosettle

# Mutants (after ./bench.sh L101 <N>, which makes the ros1_<i> runs);
# build the image (see Negative controls), replay i = 0 .. N-1, then judge
./replay.sh ros2 L101 mut_<name>_<i> lazarus-kiro/ros2-mut-<name>
.venv/bin/python -m lazarus.oracle L101 --cand mut_<name> --name L101_mut_<name>

# SBOM and CVE report (needs Docker and network; KEV file is gitignored)
.venv/bin/python -m lazarus.sbom --fetch-kev
docker build -f ros2/Dockerfile.patched -t lazarus-kiro/jazzy-hector:patched .
.venv/bin/python -m lazarus.sbom lazarus-kiro/ros1 /ws/devel/lib/hector_mapping/hector_mapping 20.04 reports/sbom_noetic.json
.venv/bin/python -m lazarus.sbom lazarus-kiro/ros2 /ws/install/hector_mapping/lib/hector_mapping/hector_mapping 24.04 reports/sbom_jazzy.json
.venv/bin/python -m lazarus.sbom lazarus-kiro/jazzy-hector:patched /ws/install/hector_mapping/lib/hector_mapping/hector_mapping 24.04 reports/sbom_jazzy_patched.json
.venv/bin/python -m lazarus.sbom --summary reports/sbom.md Noetic=reports/sbom_noetic.json Jazzy=reports/sbom_jazzy.json "Jazzy patched=reports/sbom_jazzy_patched.json"
```

`bench.sh` rewrites the tracked `reports/<case>*` files; `git checkout reports/` restores the published ones.

The results page is `docs/index.html` (static, no scripts).

Docker needs `export DOCKER_CONFIG=$PWD/.docker`; only `lazarus-kiro/*` images
are used. Reports land in `reports/<case>.{md,json,png}`. The oracle verdict
is PASS, FAIL or INCONCLUSIVE; the tolerance of each metric is
max(ROS 1 run-to-run spread, floor). Floors are never changed to fit a verdict.

## Caveats

- **Two bags, one node.** Everything here is measured on two 2011 Team Hector
  bags (L101 and the RoboCup 2011 Rescue Arena) and one node, hector_mapping.
  Nothing says the oracle's tolerances carry over to other nodes or datasets.
- **The test config.** Runs use `configs/hector_mapping.yaml` (queue 1000, see
  above), not upstream's launch defaults, except in the ablation rows.
- **`dlopen`'d libraries are not counted.** The SBOM is the `ldd` closure of the
  node binary. Libraries opened at run time, such as the RMW plug-ins in ROS 2,
  are missing.
- **ROS packages have no OSV feed.** `ros-noetic-*` and `ros-jazzy-*` packages
  come from packages.ros.org, so their CVEs are not queried (12 of 27 packages
  in Noetic, 38 of 47 in Jazzy). Two workspace libraries in Jazzy are not owned
  by any package and also are not covered.
- **SBOM scope.** Findings are (source package, CVE) pairs for the installed
  version, taken from OSV's Ubuntu feeds. A listed CVE means the feed says the
  installed version is affected, not that the node can reach the flaw. The KEV
  file is the catalogue as downloaded on the day of the run.
- **Missing poses.** Upstream publishes `/slam_out_pose` with queue size 1, so
  the recorder can miss poses when a new one replaces the previous one before
  it is sent. The counts are in the "run" and "ref/cand" tables of each report.
  - L101: ROS 1 recorded all 4177 poses in every run; ROS 2 recorded 4176,
    4175 and 4175. `ros2 bag record` logged the same number as "messages lost
    on the transport layer". ATE over the common poses is 0 and the last maps are identical, so the node handled every scan.
  - Arena (10349 scans fed): ROS 1 recorded 10282, 10272 and 10278 (67 to 77
    missing, 0.7 %), ROS 2 10348, 10349 and 10348. The missing stamps differ
    from run to run and are not clustered. The poses that were recorded match
    exactly (ATE 0), and the last maps are identical, so the node processed
    every scan; only the recorder missed messages.
  - This is why the `unmatched` metric has a 1 % floor. The ROS 1 band on Arena
    is 0.70 %, close to that floor; a heavier load could push ROS 1 over it.
    The floor was not widened. Recording with a deeper pose queue would remove
    the loss but would change the interface under test.
- The q5 study ran 3 ROS 1 containers (and 6 in the load check), not the 3+3
  mix of the main benchmark.

## Credits

hector_mapping is (c) Team Hector, TU Darmstadt, BSD licensed. The port keeps
its licence and headers. The 2011 bags come from the Google Code archive.

## Built with Kiro

Specs, steering, a hook and the agent session that wrote this repo are in
[`KIRO_LOG.md`](KIRO_LOG.md) and [`.kiro/`](.kiro/).

## Licence

BSD-3-Clause for the whole repo, see `LICENSE` (Copyright (c) 2026 Lazarus
contributors). The port also keeps Team Hector's own BSD headers.

## How this was built

All code and specs in this repo were generated by Kiro (see `.kiro/` and `KIRO_LOG.md`). The ROS 2 port is derived from Team Hector's hector_mapping (BSD-3-Clause); see Credits.
