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
curl --fail --location --retry 3 --connect-timeout 20 \
  "https://mirrors.huaweicloud.com/docker-ce/linux/static/stable/${TARGET_ARCH}/docker-28.5.1.tgz" \
  -o "$WORK_ROOT/tmp/docker.tgz"
tar -xzf "$WORK_ROOT/tmp/docker.tgz" -C /usr/local/bin --strip-components=1 docker/docker
python -m pip install 'cibuildwheel==4.2.1' 'wheel==0.45.1' packaging auditwheel
export CIBW_BUILD='cp310-* cp311-* cp312-* cp313-*'
export CIBW_ARCHS_LINUX="$TARGET_ARCH"
export CIBW_SKIP='*-musllinux_*'
export CIBW_CONTAINER_ENGINE="docker; create_args: -v $NPUIR_HOST_PATH:/opt/AscendNPU-IR:ro --label joint-cibw-run=${WORK_ROOT##*/}"
export CIBW_ENVIRONMENT="CMAKE_BUILD_TYPE=Release ASCEND_HOME_PATH=\"\" CATLASS_DSL_PREBUILT_ASCENDNPU_IR=/opt/AscendNPU-IR CATLASS_DSL_ASCENDNPU_IR_ROOT=/opt/AscendNPU-IR CATLASS_DSL_ASCENDNPU_IR_INSTALL_DIR=/opt/AscendNPU-IR/build/install CC=/usr/bin/clang CXX=/usr/bin/clang++ LDFLAGS=-fuse-ld=lld CMAKE_BUILD_PARALLEL_LEVEL=$(nproc) SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASCEND_CATLASS=$PACKAGE_VERSION PIP_INDEX_URL=$PIP_INDEX_URL PIP_TRUSTED_HOST=$PIP_TRUSTED_HOST"
catlass="$WORK_ROOT/catccos/3rdparty/catlass"
python -m cibuildwheel "$catlass/python/tla_dsl" --output-dir "$WORK_ROOT/wheelhouse"
export CATLASS_DSL_PREBUILT_ASCENDNPU_IR=/opt/AscendNPU-IR
export CATLASS_DSL_ASCENDNPU_IR_ROOT=/opt/AscendNPU-IR
export CATLASS_DSL_ASCENDNPU_IR_INSTALL_DIR=/opt/AscendNPU-IR/build/install
export CC=/usr/bin/clang CXX=/usr/bin/clang++ LDFLAGS=-fuse-ld=lld
export CMAKE_BUILD_PARALLEL_LEVEL=$(nproc)
# CATLASS cibuildwheel runs with an empty ASCEND_HOME_PATH; CATCCOS native
# passes require the CANN headers mounted read-only into this container.
export ASCEND_HOME_PATH=/opt/cann
cann_version=$(python -c 'from pathlib import Path; import re
root = Path("/opt/cann")
paths = [root / "version.cfg", root / "version.info", root / "compiler/version.info", *root.glob("*-linux/ascend_toolkit_install.info")]
for path in paths:
    if path.is_file():
        match = re.search(r"(?im)^\s*(?:version|version_dir)\s*=\s*(.+)$", path.read_text())
        if match:
            print(match.group(1).strip()); break
else:
    raise SystemExit("Cannot determine the mounted CANN toolkit version")')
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
  wheels=("$WORK_ROOT"/wheelhouse/ascend_catlass-"$PACKAGE_VERSION"-"$abi"-*"$TARGET_ARCH".whl)
  [[ ${#wheels[@]} == 1 && -f "${wheels[0]}" ]]
  "$python" scripts/joint_wheel_pack.py --catlass-wheel "${wheels[0]}" \
    --catccos-source "$WORK_ROOT/catccos/python/tla_dist_dsl/catccos" \
    --catccos-build-dir "$build" --output-dir "$WORK_ROOT/dist" \
    --package-version "$PACKAGE_VERSION" --catlass-sha "$CATLASS_SHA" \
    --catccos-sha "$CATCCOS_SHA" --shmem-sha "$SHMEM_SHA" --npuir-sha "$NPUIR_SHA" \
    --cann-version "$cann_version" --catccos-patch scripts/catccos-include.patch \
    --python-version "$("$python" -c 'import platform; print(platform.python_version())')"
  "$python" scripts/joint_wheel.py verify "$WORK_ROOT/dist/$(basename "${wheels[0]}")" \
    --version "$PACKAGE_VERSION" --arch "$TARGET_ARCH" --source-bitcode
  /opt/python/cp312-cp312/bin/python -m auditwheel show "$WORK_ROOT/dist/$(basename "${wheels[0]}")"
done
wheels=("$WORK_ROOT"/dist/*.whl)
[[ ${#wheels[@]} == 4 ]]
