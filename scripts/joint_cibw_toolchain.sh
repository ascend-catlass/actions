#!/usr/bin/env bash
set -euo pipefail
printf '[global]\nindex-url = https://repo.huaweicloud.com/repository/pypi/simple\ntrusted-host = repo.huaweicloud.com\n' > /etc/pip.conf
sed -i -e 's|^mirrorlist=|#mirrorlist=|g' -e 's|^# *baseurl=https://repo.almalinux.org/almalinux|baseurl=https://repo.huaweicloud.com/almalinux|g' /etc/yum.repos.d/*.repo
dnf clean all
dnf install -y --nobest 'clang-19.1.7-2.module_el8.10.0+3990+33d0d926' 'lld-19.1.7-2.module_el8.10.0+3990+33d0d926'
/usr/bin/clang --version | grep -F 'clang version 19.1.7'
/usr/bin/ld.lld --version | grep -F 'LLD 19.1.7'
test -f /opt/AscendNPU-IR/build/install/lib/cmake/mlir/MLIRConfig.cmake
