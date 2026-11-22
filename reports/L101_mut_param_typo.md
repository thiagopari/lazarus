# Oracle report: L101_mut_param_typo

**Verdict: FAIL**

Cell size 0.05000000074505806 m. ROS1 band ATE RMS 0 m (inconclusive above 0.5 m).

| metric | worst cand | band | floor | tolerance | ok |
|---|---|---|---|---|---|
| unmatched | 0 | 0 | 0.01 | 0.01 | yes |
| ate_rms | 0.2078 | 0 | 0.025 | 0.025 | NO |
| ate_max | 1.539 | 0 | 0.05 | 0.05 | NO |
| yaw_rms | 0.2841 | 0 | 0.5 | 0.5 | yes |
| rpe_rms | 0.05642 | 0 | 0.025 | 0.025 | NO |
| geometry | 0 | 0 | 0 | 0 | yes |
| occ_disagree | 0.5967 | 0 | 0.01 | 0.01 | NO |
| known_disagree | 0.1012 | 0 | 0.01 | 0.01 | NO |

Interface match: yes

Failed metric families: pose, map (ate_rms, ate_max, rpe_rms, occ_disagree, known_disagree)

| run | poses | scans fed | maps |
|---|---|---|---|
| ros1_0 | 4177 | 4177 | 55 |
| ros1_1 | 4177 | 4177 | 55 |
| ros1_2 | 4177 | 4177 | 55 |
| mut_param_typo_0 | 4177 | 4177 | 55 |

| ref | cand | only ref | only cand | common |
|---|---|---|---|---|
| ros1_0 | mut_param_typo_0 | 0 | 0 | 4177 |
| ros1_1 | mut_param_typo_0 | 0 | 0 | 4177 |
| ros1_2 | mut_param_typo_0 | 0 | 0 | 4177 |
