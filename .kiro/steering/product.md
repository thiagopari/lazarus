# Product

Lazarus ports hector_mapping (ROS 1 Noetic SLAM, BSD) to ROS 2 Jazzy.
Upstream: github.com/tu-darmstadt-ros-pkg/hector_slam, pinned at commit
7887da5d4e43655e7405ed7c433bfc475665e9c9.

An equivalence oracle (`lazarus/oracle.py`) proves the port behaves like the
original. It compares `/slam_out_pose` and the last `/map` of ROS 1 runs
against ROS 2 runs, using the run-to-run spread of ROS 1 as the tolerance.
Verdicts: PASS, FAIL, INCONCLUSIVE.

Rules: write specs (requirements, design, tasks) before code. No LICENSE yet.
No personal names or emails in any file. No commit, push or remote unless the
task says so. Read nothing outside the repo.
