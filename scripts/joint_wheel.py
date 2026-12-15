"""Resolve and verify the joint CATLASS + CATCCOS wheel.

The workflow resolves source revisions with Git. This module owns the two
contracts that are cheaper to keep in Python: the PEP 440 version derived from
CATLASS release tags and the payload a usable wheel must contain.

The wheel does not carry device bitcode. It carries the JIT inputs for
``catccos.bc_compile`` (the five SHMEM stub sources plus the CATCCOS and
pinned ACLSHMEM header trees) and the ``TlaDistCompile.json`` sidecar that
describes the RDMA backend the compiler was configured with.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
import zipfile
from pathlib import Path

DISTRIBUTION = "ascend_catlass"
STABLE_TAG = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)")
EXACT_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
BUILD_DAY = re.compile(r"[0-9]{8}")

BC_INPUT_ROOT = "catccos/tla_dist/bc_inputs/"
STUB_MODULES = ("amo", "collective", "direct", "mem", "rma")
SIDECAR_MEMBER = "catccos/tla_dist/bin/TlaDistCompile.json"
RDMA_BACKENDS = {"NONE", "XSCALE", "HNS_1825"}

REQUIRED_MEMBERS = (
    "catlass/__init__.py",
    "catlass/_version.py",
    "catccos/__init__.py",
    "catccos/tla_dist/__init__.py",
    "catccos/tla_dist/bin/TlaDistCompile",
    SIDECAR_MEMBER,
    BC_INPUT_ROOT + "catccos/include/catccos/catccos.hpp",
    BC_INPUT_ROOT + "shmem/include/shmem.h",
    *(f"{BC_INPUT_ROOT}stubs/Vector/{module}.cpp" for module in STUB_MODULES),
)
# Trees the import-time JIT compiles against. At least one staged input must
# exist in each, otherwise the wheel would only fail later on a user machine.
REQUIRED_TREES = (
    BC_INPUT_ROOT + "catccos/include/catccos/",
    BC_INPUT_ROOT + "shmem/include/",
    BC_INPUT_ROOT + "shmem/src/device/",
    "catlass/include/catlass/",
    "catlass/csrc/mlir/bc/",
)
# Native payloads carry the interpreter/LLVM version in their file name.
REQUIRED_PATTERNS = (
    re.compile(r"catccos/tla_dist/_pipeline\.cpython-[0-9]+-.*\.so"),
    re.compile(r"catlass/_tla_type_bridge_native\.cpython-[0-9]+-.*\.so"),
    re.compile(r"catlass/_mlir/_mlir_libs/_mlir\.cpython-[0-9]+-.*\.so"),
    re.compile(r"catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI\.so\.[0-9]+(\.[0-9]+)*"),
)
FORBIDDEN_MEMBERS = (
    # setup.py strips this development symlink on purpose; the versioned
    # library is what _pipeline resolves through its RUNPATH.
    "catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI.so",
)


def _platform_matches(platform_tag: str, arch: str) -> bool:
    """Accept a raw Linux tag or the manylinux tags cibuildwheel repairs to.

    auditwheel can emit a compressed tag set such as
    ``manylinux_2_27_x86_64.manylinux_2_28_x86_64``; every component is an
    alternative, so one match is enough.
    """
    for tag in platform_tag.split("."):
        if tag == f"linux_{arch}":
            return True
        if re.fullmatch(rf"manylinux[0-9_]*_{re.escape(arch)}", tag):
            return True
    return False


def _verify_sidecar(archive: zipfile.ZipFile) -> None:
    """Validate the compiler/JIT configuration shared by the wheel."""
    try:
        config = json.loads(archive.read(SIDECAR_MEMBER).decode("utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{SIDECAR_MEMBER} is not valid JSON: {error}") from error
    if not isinstance(config, dict):
        raise ValueError(f"{SIDECAR_MEMBER} must contain a JSON object")
    if config.get("bc_schema") != 1:
        raise ValueError(
            f"{SIDECAR_MEMBER} must declare bc_schema 1, got {config.get('bc_schema')!r}"
        )
    if config.get("rdma_backend") not in RDMA_BACKENDS:
        raise ValueError(
            f"{SIDECAR_MEMBER} has an unsupported rdma_backend: {config.get('rdma_backend')!r}"
        )
    pi_on_chip = config.get("pi_on_chip")
    if not isinstance(pi_on_chip, int) or isinstance(pi_on_chip, bool):
        raise ValueError(f"{SIDECAR_MEMBER} must declare an integer pi_on_chip")
    defines = config.get("bc_defines")
    if (
        not isinstance(defines, list)
        or not defines
        or any(not isinstance(item, str) or not item.startswith("-D") for item in defines)
    ):
        raise ValueError(f"{SIDECAR_MEMBER} must declare a nonempty list of -D defines")
    if not any(item.startswith("-DTLA_DIST_ENABLE_RDMA=") for item in defines):
        raise ValueError(f"{SIDECAR_MEMBER} must define TLA_DIST_ENABLE_RDMA")


def resolve_version(requested: str, tags, build_day: str) -> str:
    """Return the wheel version for a dev build day or a release version."""
    requested = requested.strip()
    if requested == "dev":
        if not BUILD_DAY.fullmatch(build_day):
            raise ValueError("build_day must use YYYYMMDD")
        stable = []
        for tag in tags:
            match = STABLE_TAG.fullmatch(tag.strip())
            if match:
                stable.append(tuple(int(part) for part in match.groups()))
        if not stable:
            raise ValueError("No stable vMAJOR.MINOR.PATCH tag found in CATLASS")
        major, minor, patch = max(stable)
        return f"{major}.{minor}.{patch + 1}.dev{build_day}"
    if not EXACT_VERSION.fullmatch(requested):
        raise ValueError("requested version must be dev or MAJOR.MINOR.PATCH")
    return requested


def verify_wheel(path: str | Path, expected_version: str = "", expected_arch: str = "", source_bitcode: bool = False) -> dict:
    """Validate the wheel name and that both packages are complete."""
    path = Path(path)
    name = path.name
    if not name.endswith(".whl"):
        raise ValueError(f"Not a wheel: {name}")
    fields = name[: -len(".whl")].split("-")
    if len(fields) not in {5, 6}:
        raise ValueError(f"Invalid wheel filename: {name}")
    distribution, version = fields[0], fields[1]
    platform_tag = fields[-1]
    if distribution != DISTRIBUTION:
        raise ValueError(f"Unexpected distribution {distribution}; expected {DISTRIBUTION}")
    if expected_version and version != expected_version:
        raise ValueError(f"Unexpected wheel version {version}; expected {expected_version}")
    if expected_arch and not _platform_matches(platform_tag, expected_arch):
        raise ValueError(
            f"Unexpected wheel platform {platform_tag}; expected linux_{expected_arch} "
            f"or manylinux_*_{expected_arch}"
        )

    with zipfile.ZipFile(path) as archive:
        members = archive.namelist()
        names = set(members)
        required = REQUIRED_MEMBERS
        if source_bitcode:
            required = tuple(member for member in required if not member.startswith(BC_INPUT_ROOT) and member != SIDECAR_MEMBER)
            required += tuple(f"catccos/tla_dist/bc_src/Vector/{module}.cpp" for module in STUB_MODULES)
            required += ("catccos/tla_dist/bc_src/RemoteCopyTypes.inc", "catccos/tla_dist/bc_src/include/catccos/catccos.hpp")
            required += ("catccos/CATCCOS_BUILD_INFO.json",)
            for prefix in ("catccos/tla_dist/bc_src/Vector/", "catccos/tla_dist/bc_src/include/"):
                if not any(name.startswith(prefix) and not name.endswith("/") for name in members):
                    raise ValueError(f"Wheel is missing required source tree: {prefix}")
        missing = [member for member in required if member not in names]
        if missing:
            raise ValueError("Wheel is missing required members: " + ", ".join(missing))
        trees = tuple(prefix for prefix in REQUIRED_TREES if not source_bitcode or not prefix.startswith(BC_INPUT_ROOT))
        for prefix in trees:
            if not any(
                member.startswith(prefix) and not member.endswith("/") for member in members
            ):
                raise ValueError(
                    f"Wheel is missing the JIT input tree {prefix}; "
                    "device bitcode could not be compiled at import time"
                )
        for pattern in REQUIRED_PATTERNS:
            if not any(pattern.fullmatch(member) for member in members):
                raise ValueError(f"Wheel is missing a required payload matching {pattern.pattern}")
        forbidden = [member for member in FORBIDDEN_MEMBERS if member in names]
        if forbidden:
            raise ValueError("Wheel contains forbidden members: " + ", ".join(forbidden))
        bitcode = [
            member
            for member in members
            if member.endswith(".bc") or member.startswith("catccos/tla_dist/bc/")
        ]
        if bitcode:
            raise ValueError(
                "Wheel must not contain build-time device bitcode: "
                + ", ".join(bitcode[:5])
            )
        cache_files = [
            member for member in members if "__pycache__/" in member or member.endswith(".pyc")
        ]
        if cache_files:
            raise ValueError("Wheel contains Python cache files: " + ", ".join(cache_files[:5]))

        if not source_bitcode:
            _verify_sidecar(archive)

        version_source = archive.read("catlass/_version.py").decode("utf-8")
        if expected_version:
            try:
                assignments = ast.parse(version_source).body
                reported = [
                    ast.literal_eval(node.value)
                    for node in assignments
                    if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "__version__"
                            for target in node.targets)
                ]
            except (SyntaxError, ValueError) as error:
                raise ValueError("catlass/_version.py has no valid literal version") from error
            if reported != [expected_version]:
                raise ValueError(
                    f"catlass/_version.py reports {reported!r}; expected {expected_version}"
                )

    return {
        "distribution": distribution,
        "version": version,
        "platform": platform_tag,
        "members": len(members),
    }


def _read_tags(path: str) -> list[str]:
    return Path(path).read_text(encoding="utf-8").splitlines()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    version = commands.add_parser("version", help="Resolve the PEP 440 wheel version")
    version.add_argument("requested", help="dev or MAJOR.MINOR.PATCH")
    version.add_argument("tags_file", help="One CATLASS tag per line")
    version.add_argument("build_day", help="YYYYMMDD used by dev versions")

    verify = commands.add_parser("verify", help="Validate a built joint wheel")
    verify.add_argument("wheel")
    verify.add_argument("--version", default="")
    verify.add_argument("--arch", default="")
    verify.add_argument("--source-bitcode", action="store_true", help="Require bc_src runtime inputs and provenance instead of the legacy bc_inputs layout")

    args = parser.parse_args()
    try:
        if args.command == "version":
            print(resolve_version(args.requested, _read_tags(args.tags_file), args.build_day))
        else:
            print(json.dumps(verify_wheel(args.wheel, args.version, args.arch, args.source_bitcode), sort_keys=True))
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
