#!/usr/bin/env bash
# Idempotent bootstrap: upstream source, bags, venv, prepped inputs.
set -euo pipefail
cd "$(dirname "$0")"

UPSTREAM_URL=https://github.com/tu-darmstadt-ros-pkg/hector_slam.git
UPSTREAM_SHA=7887da5d4e43655e7405ed7c433bfc475665e9c9
BAG_URL=https://storage.googleapis.com/google-code-archive-downloads/v2/code.google.com/tu-darmstadt-ros-pkg

# case|file|sha256
BAGS=(
  "L101|Team_Hector_MappingBox_L101_Building.bag|55525e6ace3a42655279af9fc20d24af6f40c9c48911c7c9a65843295fa8f5cf"
  "Arena|Team_Hector_MappingBox_RoboCup_2011_Rescue_Arena.bag|ce9009b8c91bb5b695ba7848d136f2b12ed5ba69ad524dbea0e5153aa7fde3e7"
)

sha_of() { sha256sum "$1" | cut -d' ' -f1; }

# 1. upstream at the pinned commit
if [ "$(git -C upstream rev-parse HEAD 2>/dev/null || true)" != "$UPSTREAM_SHA" ]; then
  echo "fetch: upstream @ $UPSTREAM_SHA"
  mkdir -p upstream
  [ -d upstream/.git ] || git init -q upstream
  git -C upstream fetch -q --depth 1 "$UPSTREAM_URL" "$UPSTREAM_SHA"
  git -C upstream checkout -q --detach "$UPSTREAM_SHA"
else
  echo "ok: upstream already at $UPSTREAM_SHA"
fi

# 2. bags
mkdir -p data/bags
for entry in "${BAGS[@]}"; do
  IFS='|' read -r case file sha <<<"$entry"
  dest=data/bags/$file
  if [ -f "$dest" ] && [ "$(sha_of "$dest")" = "$sha" ]; then
    echo "ok: $file"
    continue
  fi
  echo "fetch: $file"
  curl -fL --retry 3 -C - -o "$dest.part" "$BAG_URL/$file"
  if [ "$(sha_of "$dest.part")" != "$sha" ]; then
    echo "error: sha256 mismatch for $file" >&2
    rm -f "$dest.part"
    exit 1
  fi
  mv "$dest.part" "$dest"
done

# 3. venv
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/pip install -q -r requirements.txt -r requirements-dev.txt

# 4. prep (skipped when bag and prep.py are unchanged)
prep_hash=$(cat lazarus/prep.py | sha256sum | cut -d' ' -f1)
mkdir -p data/in
for entry in "${BAGS[@]}"; do
  IFS='|' read -r case file sha <<<"$entry"
  stamp=data/in/$case/.prep_stamp
  want="$sha $prep_hash"
  if [ -f "$stamp" ] && [ "$(cat "$stamp")" = "$want" ] \
     && [ -f "data/in/$case/ros1.bag" ] && [ -f "data/in/$case/ros2/metadata.yaml" ]; then
    echo "ok: prep $case"
    continue
  fi
  .venv/bin/python -m lazarus.prep "data/bags/$file" --case "$case" | tee "data/in/$case.prep.log.tmp" \
    || { rm -f "data/in/$case.prep.log.tmp"; exit 1; }
  mv "data/in/$case.prep.log.tmp" "data/in/$case/prep.log"
  echo "$want" >"$stamp"
done
echo "done"
