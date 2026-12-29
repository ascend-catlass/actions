#!/usr/bin/env bash
set -eo pipefail

# Use the same toolchain and source package as the upstream IR/Lit jobs.
cd "${RDV_WORKTREE}/python/tla_dsl"
if [[ -z "${ASCEND_HOME_PATH:-}" || ! -f "${ASCEND_HOME_PATH}/set_env.sh" ]]; then
    echo "ASCEND_HOME_PATH must point to the image's CANN toolkit" >&2
    exit 1
fi
source "${ASCEND_HOME_PATH}/set_env.sh"
export BISHENG_COMPILER_PATH="${BISHENG_COMPILER_PATH:-${ASCEND_HOME_PATH}/bin}"
export CATLASS_DSL_PREBUILT_ASCENDNPU_IR="${CATLASS_DSL_PREBUILT_ASCENDNPU_IR:-/opt/AscendNPU-IR}"
export PATH="${CATLASS_DSL_PREBUILT_ASCENDNPU_IR}/build/bin:${CATLASS_DSL_PREBUILT_ASCENDNPU_IR}/build/install/bin:${PATH}"
export PYTHONPATH="${PWD}:${PYTHONPATH:-}"

case "$1" in
    dsl-dev)
        # build.sh installs the editable package with --no-build-isolation.
        # Install cann-shmem explicitly because it is a build-system requirement
        # and the default RDV image does not preinstall it.
        # Workaround until CATLASS declares cann-shmem in build-system.requires:
        # fall back to the version pinned by the wheel build so the RDV image
        # can still exercise the distributed DSL build.
        shmem_requirement=$(python - <<'PY2'
import tomllib
from pathlib import Path

requirements = tomllib.loads(Path("pyproject.toml").read_text())["build-system"]["requires"]
for requirement in requirements:
    if requirement.lower().startswith("cann-shmem"):
        print(requirement)
        break
else:
    print("cann-shmem==1.9.0.post20261214")
PY2
        )
        python -m pip install --disable-pip-version-check --no-cache-dir "$shmem_requirement"
        # Exercise the distributed compiler path in the RDV development build.
        bash build.sh --enable-dist
        python -c 'import catlass; print("Dev package:", catlass.__file__)'
        ;;
    dsl-ir)
        python -m pytest -q tests -p no:randomly --durations=20
        ;;
    dsl-lit)
        # This target resolves lit/llvm-lit and FileCheck through upstream CMake.
        cmake --build csrc/mlir/build --target check-tla-lit
        ;;
    *)
        echo "Unknown DSL unit test stage: $1" >&2
        exit 1
        ;;
esac
