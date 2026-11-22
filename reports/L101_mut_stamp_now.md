# Oracle report: L101_mut_stamp_now

**Verdict: FAIL**

Cell size 0.05000000074505806 m. ROS1 band ATE RMS 0 m (inconclusive above 0.5 m).

| metric | worst cand | band | floor | tolerance | ok |
|---|---|---|---|---|---|
| unmatched | 1 | 0 | 0.01 | 0.01 | NO |
| ate_rms | nan | 0 | 0.025 | 0.025 | NO |
| ate_max | nan | 0 | 0.05 | 0.05 | NO |
| yaw_rms | nan | 0 | 0.5 | 0.5 | NO |
| rpe_rms | nan | 0 | 0.025 | 0.025 | NO |
| geometry | 0 | 0 | 0 | 0 | yes |
| occ_disagree | 0 | 0 | 0.01 | 0.01 | yes |
| known_disagree | 0 | 0 | 0.01 | 0.01 | yes |

Interface match: yes

Failed metric families: pose (unmatched, ate_rms, ate_max, yaw_rms, rpe_rms)

| run | poses | scans fed | maps |
|---|---|---|---|
| ros1_0 | 4177 | 4177 | 55 |
| ros1_1 | 4177 | 4177 | 55 |
| ros1_2 | 4177 | 4177 | 55 |
| mut_stamp_now_0 | 4176 | 4177 | 55 |

| ref | cand | only ref | only cand | common |
|---|---|---|---|---|
| ros1_0 | mut_stamp_now_0 | 4177 | 2999 | 0 |
| ros1_1 | mut_stamp_now_0 | 4177 | 2999 | 0 |
| ros1_2 | mut_stamp_now_0 | 4177 | 2999 | 0 |
