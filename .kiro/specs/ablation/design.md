# Design: ablation

- `ABLATE` is parsed in `bench.sh`. It selects the config (`queue`: the existing
  `configs/hector_mapping_q5.yaml`), the input case (`settle`: `data/in/<case>_nosettle`,
  made by `python -m lazarus.prep --no-settle --case <case>_nosettle`), and two
  env vars passed through `replay.sh` into the container: `ABL_NO_GATE=1` and
  `ABL_NO_CLOCK=1`. Both runners test them; the default paths are unchanged.
- Images are rebuilt from the same Dockerfiles so the runners honour the vars.
- `lazarus.oracle --band-only` gets `--prefix` (default `ros1`) so the ROS 2
  band can be reported.
- Baselines for the table come from existing runs: `reports/L101.md`,
  `reports/Arena.md` (ROS 1 band, fixed) and a ROS 2 band of `runs/L101/ros2_*`.
