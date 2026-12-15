#!/usr/bin/env bash
set -euo pipefail
export PATH=/opt/python/cp312-cp312/bin:$PATH
# Match the existing DSL workflow's toolchain and Huawei package mirrors.
export CIBW_BEFORE_ALL='bash {project}/.joint-cibw-toolchain.sh'
cat > "$WORK_ROOT/catccos/3rdparty/catlass/python/tla_dsl/.joint-cibw-toolchain.sh" <<'TOOLCHAIN'
set -euo pipefail
printf '[global]\nindex-url = https://repo.huaweicloud.com/repository/pypi/simple\ntrusted-host = repo.huaweicloud.com\n' > /etc/pip.conf
sed -i -e 's|^mirrorlist=|#mirrorlist=|g' -e 's|^# *baseurl=https://repo.almalinux.org/almalinux|baseurl=https://repo.huaweicloud.com/almalinux|g' /etc/yum.repos.d/*.repo
dnf clean all
dnf install -y --nobest 'clang-19.1.7-2.module_el8.10.0+3990+33d0d926' 'lld-19.1.7-2.module_el8.10.0+3990+33d0d926'
/usr/bin/clang --version | grep -F 'clang version 19.1.7'
/usr/bin/ld.lld --version | grep -F 'LLD 19.1.7'
test -f /opt/AscendNPU-IR/build/install/lib/cmake/mlir/MLIRConfig.cmake
TOOLCHAIN
bash "$WORK_ROOT/catccos/3rdparty/catlass/python/tla_dsl/.joint-cibw-toolchain.sh"
# Static Docker CLI, installed only in this disposable launcher container.
curl --fail --location --retry 3 --retry-all-errors --connect-timeout 20 \
  "https://mirrors.huaweicloud.com/docker-ce/linux/static/stable/${TARGET_ARCH}/docker-28.5.1.tgz" \
  -o "$WORK_ROOT/tmp/docker.tgz"
tar -xzf "$WORK_ROOT/tmp/docker.tgz" -C /usr/local/bin --strip-components=1 docker/docker
python -m pip install 'cibuildwheel==4.2.1' 'wheel==0.45.1' packaging
export CIBW_BUILD='cp310-* cp311-* cp312-* cp313-*'
export CIBW_ARCHS_LINUX="$TARGET_ARCH"
export CIBW_SKIP='*-musllinux_*'
export CIBW_REPAIR_WHEEL_COMMAND_LINUX=''
export CIBW_CONTAINER_ENGINE="docker; create_args: -v $NPUIR_HOST_PATH:/opt/AscendNPU-IR:ro --label joint-cibw-run=${WORK_ROOT##*/}"
export CIBW_ENVIRONMENT="CMAKE_BUILD_TYPE=Release ASCEND_HOME_PATH=\"\" CATLASS_DSL_PREBUILT_ASCENDNPU_IR=/opt/AscendNPU-IR CATLASS_DSL_ASCENDNPU_IR_ROOT=/opt/AscendNPU-IR CATLASS_DSL_ASCENDNPU_IR_INSTALL_DIR=/opt/AscendNPU-IR/build/install CC=/usr/bin/clang CXX=/usr/bin/clang++ LDFLAGS=-fuse-ld=lld CMAKE_BUILD_PARALLEL_LEVEL=$(nproc) SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASCEND_CATLASS=$PACKAGE_VERSION PIP_INDEX_URL=$PIP_INDEX_URL PIP_TRUSTED_HOST=$PIP_TRUSTED_HOST"
catlass="$WORK_ROOT/catccos/3rdparty/catlass"
python -m cibuildwheel "$catlass/python/tla_dsl" --output-dir "$WORK_ROOT/wheelhouse"
export CATLASS_DSL_PREBUILT_ASCENDNPU_IR=/opt/AscendNPU-IR
export CATLASS_DSL_ASCENDNPU_IR_ROOT=/opt/AscendNPU-IR
export CATLASS_DSL_ASCENDNPU_IR_INSTALL_DIR=/opt/AscendNPU-IR/build/install
export CC=/usr/bin/clang CXX=/usr/bin/clang++ LDFLAGS=-fuse-ld=lld
export CMAKE_BUILD_PARALLEL_LEVEL=$(nproc)
# CATCCOS checks this variable for non-emptiness, but its host compiler target
# consumes no CANN headers/libraries. Record that no CANN toolkit was used.
export ASCEND_HOME_PATH=/cann-not-used
shopt -s nullglob
for abi in cp310-cp310 cp311-cp311 cp312-cp312 cp313-cp313; do
  python="/opt/python/$abi/bin/python"
  "$python" -m pip install 'cmake>=3.28,<4' 'ninja>=1.12' 'pybind11==2.13.6' 'wheel==0.45.1' packaging
  export PATH="/opt/python/$abi/bin:$PATH"
  build="$WORK_ROOT/build-$abi"
  cmake -G Ninja -S "$WORK_ROOT/catccos/python/tla_dist_dsl/csrc/mlir" -B "$build" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER="$CC" -DCMAKE_CXX_COMPILER="$CXX" \
    -DCMAKE_EXE_LINKER_FLAGS=-fuse-ld=lld -DCMAKE_SHARED_LINKER_FLAGS=-fuse-ld=lld \
    -DPython3_EXECUTABLE="$python" -DPYTHON_EXECUTABLE="$python" \
    -Dpybind11_DIR="$("$python" -m pybind11 --cmakedir)" \
    -DCATLASS_TLA_DSL_ROOT="$catlass/python/tla_dsl" \
    -DCATLASS_INCLUDE_DIR="$catlass/include" \
    -DTLA_DIST_DSL_SHMEM_ROOT="$WORK_ROOT/catccos/3rdparty/shmem" \
    -DCATLASS_DSL_PREBUILT_ASCENDNPU_IR=/opt/AscendNPU-IR \
    -DBISHENGIR_BUILD_TEMPLATE=ON
  cmake --build "$build" --target tla_dist-compiler
  wheels=("$WORK_ROOT/wheelhouse/ascend_catlass-$PACKAGE_VERSION-$abi-linux_$TARGET_ARCH.whl")
  [[ ${#wheels[@]} == 1 && -f "${wheels[0]}" ]]
  "$python" scripts/joint_wheel_pack.py --catlass-wheel "${wheels[0]}" \
    --catccos-source "$WORK_ROOT/catccos/python/tla_dist_dsl/catccos" \
    --catccos-build-dir "$build" --output-dir "$WORK_ROOT/dist" \
    --package-version "$PACKAGE_VERSION" --catlass-sha "$CATLASS_SHA" \
    --catccos-sha "$CATCCOS_SHA" --shmem-sha "$SHMEM_SHA" --npuir-sha "$NPUIR_SHA" \
    --cann-version 'not-used (host compiler build; runtime CANN supplied by consumer)' \
    --python-version "$("$python" -c 'import platform; print(platform.python_version())')"
  "$python" scripts/joint_wheel.py verify "$WORK_ROOT/dist/$(basename "${wheels[0]}")" \
    --version "$PACKAGE_VERSION" --arch "$TARGET_ARCH" --source-bitcode
done
wheels=("$WORK_ROOT"/dist/*.whl)
[[ ${#wheels[@]} == 4 ]]
