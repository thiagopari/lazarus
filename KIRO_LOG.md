# Kiro feature log

| Feature | Where | Why |
|---|---|---|
| Specs (requirements, design, tasks) | `.kiro/specs/lazarus-foundations/` | Task rule: specs before code. EARS requirements fixed the metric definitions and verdict order before any implementation. |
| Steering: `product.md` | `.kiro/steering/` | Keeps the project goal, pinned upstream commit and repo rules in every session. |
| Steering: `tech.md` | `.kiro/steering/` | Records stack, test command and gitignore rules so later sessions stay consistent. |
| Agent hook: Run tests on save (`PostFileSave`, `*.py`) | `.kiro/hooks/test-on-save.json` | Task rule: tests run on save. Catches oracle regressions at once. |
| `createHook` tool | session | The supported way to write the hook file. |
| Autopilot agent with file, shell and search tools | session | Built the pipeline, ran tests and the real `./fetch.sh` end to end. |

## Wave 2: port and replay harnesses

| Feature | Where | Why |
|---|---|---|
| Spec `port` (requirements, design, tasks) | `.kiro/specs/port/` | Task rule: spec before code. Fixed the runner contract and the hazard list first. |
| Steering `product.md` / `tech.md` | `.kiro/steering/` | Kept the pinned commit, Docker rules and test command in context. |
| Test-on-save hook | `.kiro/hooks/test-on-save.json` | Kept the oracle tests green while editing; `pytest -q` passes (10 tests). |
| Autopilot agent with shell tools | session | Built `lazarus-kiro/ros1` and `lazarus-kiro/ros2`, ran both L101 replays and the oracle. |

Steps: ROS 1 image builds unmodified upstream with catkin. Port written file by
file from upstream (`ros2_ws/src/hector_mapping`), hazards in `PORTING_NOTES.md`.
Fixes found while running: image files needed `a+rX` (container runs as host
uid), `ros2 bag record --use-sim-time` waits for `/clock` and never subscribes
before play (dropped the flag), `ros2 run` does not forward SIGINT (signal the
process group), maintainer email must be non-empty (placeholder used).
Smoke result L101: ROS 1 4177 poses / 55 maps, ROS 2 4177 poses / 55 maps,
oracle PASS with every metric 0 and matching interface.

## Wave 3: fair benchmark, negative controls, verdicts

| Feature | Where | Why |
|---|---|---|
| Spec `bench` (requirements, design, tasks) | `.kiro/specs/bench/` | Task rule: spec before code. Fixed the bench contract, the mutant contract and the missing-pose reporting first. |
| Steering `product.md` / `tech.md` | `.kiro/steering/` | Kept the repo rules and test command in context. |
| Test-on-save hook | `.kiro/hooks/test-on-save.json` | Kept `pytest -q` green while changing `lazarus/oracle.py`. |
| Autopilot agent with shell tools | session | Ran 6-container benches, the q5 study, three mutant image builds and runs. |

Steps and findings: `bench.sh` runs N+N containers at once with separate
`ROS_DOMAIN_ID`s. ROS 1 had no equivalent of the ROS 2 paused start, so
`rosbag play --wait-for-subscribers` was added. L101 and Arena PASS with N=3.
ROS 1 spread is 0 on trajectory and map metrics; queue 5 gave the same band on
L101, so the queue fix shows no measurable gain there. Missing poses come from
the queue-1 pose publisher and the recorder (ROS 2 recorder logs the loss);
details in README caveats. All three mutants FAIL. One slip: a first `bench.sh`
call used a 1.5 s tool timeout and left containers running; they were killed
and the bench restarted with `setsid nohup`.

## Wave 4a: ablation of the determinism fixes

| Feature | Where | Why |
|---|---|---|
| Spec `ablation` (requirements, design, tasks) | `.kiro/specs/ablation/` | Task rule: spec before code. Fixed the `ABLATE` names and the runs to measure first. |
| Steering `product.md` / `tech.md` | `.kiro/steering/` | Kept the repo rules and test command in context. |
| Test-on-save hook | `.kiro/hooks/test-on-save.json` | Kept `pytest -q` green while editing `prep.py` and `oracle.py`. |
| Autopilot agent with shell tools | session | Rebuilt both images, ran six ablation benches (3 containers each), computed bands. |

Steps and findings: `bench.sh` got `ABLATE`; runners honour `ABL_NO_GATE` and
`ABL_NO_CLOCK`; `prep --no-settle` makes `data/in/<case>_nosettle`; oracle
`--band-only` got `--prefix` for a ROS 2 band. Single fixes off: band 0 on L101
for all four. All four off: ATE RMS band 0.59 m (L101), 15.3 m (Arena). README
table replaced by these bands; claims the data did not support were removed.
Slip: the first long command hit a 0.9 s tool timeout, so the image build and
prep were rerun detached; a helper script was written to /tmp (outside the repo,
write only).

## Wave 4: SBOM/CVE report, README, results page

| Feature | Where | Why |
|---|---|---|
| Spec `sbom` (requirements, design, tasks) | `.kiro/specs/sbom/` | Task rule: spec before code. Fixed the closure, classes (free fix, Pro-only fix, no fix) and offline test rule first. |
| Steering `product.md` / `tech.md` | `.kiro/steering/` | Kept repo rules (no commit, no personal names, stdlib-light) in context. |
| Test-on-save hook | `.kiro/hooks/test-on-save.json` | Kept `pytest -q` green while adding `lazarus/sbom.py` (18 tests pass, 8 new, offline). |
| Autopilot agent with shell, web search and file tools | session | Wrote `lazarus/sbom.py`, built `lazarus-kiro/jazzy-hector:patched`, ran the SBOM on three images, wrote README, `LICENSE`, `docs/index.html`. |

Steps and findings: `ldd` plus `dpkg -S` inside each image gave 27 (Noetic) and 47
(Jazzy) packages. `dpkg -S` prints diversion lines first; they are skipped. OSV
Ubuntu records are keyed by source package, so queries use source name and
version. Noetic: 100 findings, none fixed by free updates, 37 only by Pro, 63 no
fix. Jazzy: 14, of which `apt-get upgrade` removes 7. No KEV hit in any image.
Screenshot: playwright-core is not installed, so system Chrome headless
(`--screenshot`) was used. One slip: an early `ls` looked at a directory outside
the repo (listing only, nothing read).

Wave 4b: anchored `.gitignore` rules (`/data/`, `/runs/`, `/upstream/`, `/.venv/`, `/.docker/`) so `docs/data/` is tracked-able; all `docs/index.html` links exist and none is ignored; top-level `data/` still ignored.

## Wave 6: fresh-clone fixes

A fresh clone following the README hit gaps; fixed with a small diff.
`fetch.sh` now runs `mkdir -p data/in` before the prep loop, so `tee` can open
its log on the first run. README "How to run" gained the two image builds, the
`--no-settle` prep line for `ABLATE=settle|upstream`, the mutant replay step,
`.venv/bin/python` for every `lazarus` command, and a note that `bench.sh`
rewrites tracked reports. `PORTING_NOTES.md` now has its full path. The SBOM
table is labelled as the Nov 22 OSV run, with the Dec 1 counts (102, 16, 9).
The upstream-defaults paragraph cites both ATE RMS bands (0.588 m Nov 22,
0.480 m Dec 1); the INCONCLUSIVE claim was dropped because with the 0.480 m
band (below the oracle's 10-cell, 0.5 m limit) the verdict depends on bands
for other metrics that were not recorded in the repo. `bash -n fetch.sh` and
`pytest -q` (18 passed) were run; `fetch.sh`, `bench.sh` and Docker were not.
