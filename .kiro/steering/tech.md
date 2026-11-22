# Tech

- Python 3.12, venv at `.venv`, deps pinned in `requirements.txt` (rosbags,
  numpy, matplotlib) and `requirements-dev.txt` (pytest).
- Bags are read and written with `rosbags` only. No ROS install is needed in
  wave 1.
- Run tests: `.venv/bin/python -m pytest -q`.
- `fetch.sh` must stay idempotent. Bag sha256 sums are checked in the script.
- Gitignored: `data/ runs/ upstream/ .venv/ .docker/`. Never gitignore `.kiro`.
- Generated output goes to `reports/<case>.{md,json,png}`.
- Keep code small and dependency-light; no network access in tests.
