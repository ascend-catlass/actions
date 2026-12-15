#!/usr/bin/env bash
set -euo pipefail
case "$TARGET_ARCH" in
  x86_64) image=$CIBW_MANYLINUX_X86_64_IMAGE ;;
  aarch64) image=$CIBW_MANYLINUX_AARCH64_IMAGE ;;
  *) exit 1 ;;
esac
cann=''
for candidate in "${ASCEND_HOME_PATH:-}" /opt/cann_weekly/latest/ascend-toolkit /usr/local/Ascend/ascend-toolkit/latest; do
  if [[ -n "$candidate" && -d "$candidate/include" ]]; then
    cann=$(realpath "$candidate")
    break
  fi
done
[[ -n "$cann" ]] || {
  echo '::error::CATCCOS needs CANN headers. Install a toolkit on this runner or set ASCEND_HOME_PATH to its root.'
  exit 1
}
if ! docker pull "$image"; then
  echo "::error::Cannot pull $image. Preload this exact digest or restore quay.m.daocloud.io access; an equivalent quay.io/pypa image with the same digest may be mirrored by operations. No mutable-tag fallback is used."
  exit 1
fi
mkdir "$WORK_ROOT/tmp"
# Run cibuildwheel's launcher in manylinux too. Its sibling build containers use
# the host daemon; identical absolute mounts make all bind paths visible to it.
docker run --rm --name "joint-cibw-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$GITHUB_WORKSPACE:$GITHUB_WORKSPACE" \
  -v "$REPO_DIR:$REPO_DIR:ro" \
  -v "$NPUIR_PATH:/opt/AscendNPU-IR:ro" \
  -v "$cann:/opt/cann:ro" \
  -w "$REPO_DIR" \
  -e WORK_ROOT -e TARGET_ARCH -e CATLASS_SHA -e CATCCOS_SHA -e SHMEM_SHA -e NPUIR_SHA \
  -e PACKAGE_VERSION -e PIP_INDEX_URL -e PIP_TRUSTED_HOST \
  -e CIBW_MANYLINUX_X86_64_IMAGE -e CIBW_MANYLINUX_AARCH64_IMAGE \
  -e CIBW_BEFORE_ALL \
  -e "NPUIR_HOST_PATH=$NPUIR_PATH" -e "TMPDIR=$WORK_ROOT/tmp" \
  "$image" bash scripts/joint_cibw_container.sh
