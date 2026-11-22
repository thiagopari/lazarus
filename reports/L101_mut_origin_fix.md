# Oracle report: L101_mut_origin_fix

**Verdict: FAIL**

Cell size 0.05000000074505806 m. ROS1 band ATE RMS 0 m (inconclusive above 0.5 m).

| metric | worst cand | band | floor | tolerance | ok |
|---|---|---|---|---|---|
| unmatched | 0 | 0 | 0.01 | 0.01 | yes |
| ate_rms | 0 | 0 | 0.025 | 0.025 | yes |
| ate_max | 0 | 0 | 0.05 | 0.05 | yes |
| yaw_rms | 0 | 0 | 0.5 | 0.5 | yes |
| rpe_rms | 0 | 0 | 0.025 | 0.025 | yes |
| geometry | 2 | 0 | 0 | 0 | NO |
| occ_disagree | 0 | 0 | 0.01 | 0.01 | yes |
| known_disagree | 0 | 0 | 0.01 | 0.01 | yes |

Interface match: yes

Failed metric families: map (geometry)

| run | poses | scans fed | maps |
|---|---|---|---|
| ros1_0 | 4177 | 4177 | 55 |
| ros1_1 | 4177 | 4177 | 55 |
| ros1_2 | 4177 | 4177 | 55 |
| mut_origin_fix_0 | 4177 | 4177 | 55 |

| ref | cand | only ref | only cand | common |
|---|---|---|---|---|
| ros1_0 | mut_origin_fix_0 | 0 | 0 | 4177 |
| ros1_1 | mut_origin_fix_0 | 0 | 0 | 4177 |
| ros1_2 | mut_origin_fix_0 | 0 | 0 | 4177 |
