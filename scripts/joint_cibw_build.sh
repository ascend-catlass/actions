#!/usr/bin/env bash
set -euo pipefail
case "$TARGET_ARCH" in
  x86_64) image=$CIBW_MANYLINUX_X86_64_IMAGE ;;
  aarch64) image=$CIBW_MANYLINUX_AARCH64_IMAGE ;;
  *) exit 1 ;;
esac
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
  -v "$NPUIR_PATH:/opt/AscendNPU-IR:ro" \
  -w "$GITHUB_WORKSPACE" \
  -e WORK_ROOT -e TARGET_ARCH -e CATLASS_SHA -e CATCCOS_SHA -e SHMEM_SHA -e NPUIR_SHA \
  -e PACKAGE_VERSION -e PIP_INDEX_URL -e PIP_TRUSTED_HOST \
  -e CIBW_MANYLINUX_X86_64_IMAGE -e CIBW_MANYLINUX_AARCH64_IMAGE \
  -e "NPUIR_HOST_PATH=$NPUIR_PATH" -e "TMPDIR=$WORK_ROOT/tmp" \
  "$image" bash scripts/joint_cibw_container.sh
