#!/usr/bin/env bash
# Bootstrap each docker-exec shell once. Child processes must retain their own
# PATH/CANN overrides, particularly the upstream build-script isolation tests.
export BASH_ENV=/dev/null
# The self-hosted link to pypi.org times out; keep every bash session on the
# Huawei Cloud mirror. The container is also started with these variables, so
# non-bash invocations such as `docker exec python ...` inherit them too.
export PIP_INDEX_URL="${PIP_INDEX_URL:-https://repo.huaweicloud.com/repository/pypi/simple}"
export PIP_TRUSTED_HOST="${PIP_TRUSTED_HOST:-repo.huaweicloud.com}"
export PIP_DISABLE_PIP_VERSION_CHECK="${PIP_DISABLE_PIP_VERSION_CHECK:-1}"
source "${CATLASS_DSL_VENV:-/opt/dsl-venv}/bin/activate"
source "${ASCEND_HOME_PATH}/set_env.sh"
export BISHENG_COMPILER_PATH="${ASCEND_HOME_PATH}/bin"
export PATH="${CATLASS_DSL_PREBUILT_ASCENDNPU_IR}/build/bin:${CATLASS_DSL_PREBUILT_ASCENDNPU_IR}/build/install/bin:${PATH}"
export CMAKE_BUILD_PARALLEL_LEVEL=${CMAKE_BUILD_PARALLEL_LEVEL:-32}
if [[ "${CMAKE_ARGS:-}" != *"-DLLVM_EXTERNAL_LIT=/opt/dsl-venv/bin/lit"* ]]; then
    export CMAKE_ARGS="${CMAKE_ARGS:-} -DLLVM_EXTERNAL_LIT=/opt/dsl-venv/bin/lit"
fi
