# Oracle report: Arena

**Verdict: PASS**

Cell size 0.05000000074505806 m. ROS1 band ATE RMS 0 m (inconclusive above 0.5 m).

| metric | worst cand | band | floor | tolerance | ok |
|---|---|---|---|---|---|
| unmatched | 0.007441 | 0.007005 | 0.01 | 0.01 | yes |
| ate_rms | 0 | 0 | 0.025 | 0.025 | yes |
| ate_max | 0 | 0 | 0.05 | 0.05 | yes |
| yaw_rms | 0 | 0 | 0.5 | 0.5 | yes |
| rpe_rms | 0 | 0 | 0.025 | 0.025 | yes |
| geometry | 0 | 0 | 0 | 0 | yes |
| occ_disagree | 0 | 0 | 0.01 | 0.01 | yes |
| known_disagree | 0 | 0 | 0.01 | 0.01 | yes |

Interface match: yes

| run | poses | scans fed | maps |
|---|---|---|---|
| ros1_0 | 10282 | 10349 | 132 |
| ros1_1 | 10272 | 10349 | 132 |
| ros1_2 | 10278 | 10349 | 132 |
| ros2_0 | 10348 | 10349 | 132 |
| ros2_1 | 10349 | 10349 | 132 |
| ros2_2 | 10348 | 10349 | 132 |

| ref | cand | only ref | only cand | common |
|---|---|---|---|---|
| ros1_0 | ros2_0 | 1 | 67 | 10281 |
| ros1_0 | ros2_1 | 0 | 67 | 10282 |
| ros1_0 | ros2_2 | 1 | 67 | 10281 |
| ros1_1 | ros2_0 | 1 | 77 | 10271 |
| ros1_1 | ros2_1 | 0 | 77 | 10272 |
| ros1_1 | ros2_2 | 1 | 77 | 10271 |
| ros1_2 | ros2_0 | 1 | 71 | 10277 |
| ros1_2 | ros2_1 | 0 | 71 | 10278 |
| ros1_2 | ros2_2 | 1 | 71 | 10277 |
