#!/usr/bin/env bash
set -euo pipefail
[[ ! -e "$WORK_ROOT" ]] || { echo "::error::Per-run directory already exists: $WORK_ROOT"; exit 1; }
mkdir -p "$WORK_ROOT/catccos/3rdparty"
askpass="${RUNNER_TEMP}/joint-cibw-askpass-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
trap 'rm -f -- "$askpass"' EXIT
printf '%s\n' '#!/usr/bin/env bash' 'case "$1" in *Username*) echo x-oauth-basic;; *Password*) echo "$ATOMGIT_TOKEN";; esac' > "$askpass"
chmod 700 "$askpass"
export GIT_ASKPASS="$askpass" GIT_TERMINAL_PROMPT=0
fetch() {
  local name=$1 sha=$2 path=$3
  git init --quiet "$path"
  git -C "$path" remote add origin "https://atomgit.com/cann/${name}.git"
  git -C "$path" fetch --quiet --depth 1 origin "$sha"
  git -C "$path" checkout --quiet --detach FETCH_HEAD
  [[ "$(git -C "$path" rev-parse HEAD)" == "$sha" ]]
}
fetch catccos "$CATCCOS_SHA" "$WORK_ROOT/catccos"
# Put the selected CATLASS in the conventional third-party tree too: downstream
# CMake FORCEs CATLASS_INCLUDE_DIR from that location on some revisions.
fetch catlass "$CATLASS_SHA" "$WORK_ROOT/catccos/3rdparty/catlass"
fetch shmem "$SHMEM_SHA" "$WORK_ROOT/catccos/3rdparty/shmem"
[[ "$(git -C "$WORK_ROOT/catccos" ls-tree HEAD 3rdparty/shmem | awk '{print $3}')" == "$SHMEM_SHA" ]]
[[ "$(git -C "$WORK_ROOT/catccos/3rdparty/catlass" ls-tree HEAD python/tla_dsl/3rdparty/AscendNPU-IR | awk '{print $3}')" == "$NPUIR_SHA" ]]
# CATCCOS FORCE-overwrites -DCATLASS_INCLUDE_DIR with its default. Preserve
# the explicit selected tree so a stale default checkout cannot supply headers.
git -C "$WORK_ROOT/catccos" apply --check "$GITHUB_WORKSPACE/scripts/catccos-include.patch"
git -C "$WORK_ROOT/catccos" apply "$GITHUB_WORKSPACE/scripts/catccos-include.patch"
