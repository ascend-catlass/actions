"""Resolve and verify the joint CATLASS + CATCCOS wheel.

The workflow resolves source revisions with Git. This module owns the two
contracts that are cheaper to keep in Python: the PEP 440 version derived from
CATLASS release tags and the payload a usable wheel must contain.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

DISTRIBUTION = "ascend_catlass"
STABLE_TAG = re.compile(r"v([0-9]+)\.([0-9]+)\.([0-9]+)")
EXACT_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
BUILD_DAY = re.compile(r"[0-9]{8}")

REQUIRED_MEMBERS = (
    "catlass/__init__.py",
    "catlass/_version.py",
    "catccos/__init__.py",
    "catccos/tla_dist/__init__.py",
    "catccos/tla_dist/bin/TlaDistCompile",
    "catccos/tla_dist/bin/TlaDistCompile.json",
    "catccos/tla_dist/bc/shmem.aiv.c310.bc",
    "catccos/tla_dist/bc/shmem.mix_aiv.c310.bc",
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


def verify_wheel(path: str | Path, expected_version: str = "", expected_arch: str = "") -> dict:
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
    if expected_arch and platform_tag != f"linux_{expected_arch}":
        raise ValueError(
            f"Unexpected wheel platform {platform_tag}; expected linux_{expected_arch}"
        )

    with zipfile.ZipFile(path) as archive:
        members = archive.namelist()
        names = set(members)
        missing = [member for member in REQUIRED_MEMBERS if member not in names]
        if missing:
            raise ValueError("Wheel is missing required members: " + ", ".join(missing))
        for pattern in REQUIRED_PATTERNS:
            if not any(pattern.fullmatch(member) for member in members):
                raise ValueError(f"Wheel is missing a required payload matching {pattern.pattern}")
        forbidden = [member for member in FORBIDDEN_MEMBERS if member in names]
        if forbidden:
            raise ValueError("Wheel contains forbidden members: " + ", ".join(forbidden))
        cache_files = [
            member for member in members if "__pycache__/" in member or member.endswith(".pyc")
        ]
        if cache_files:
            raise ValueError("Wheel contains Python cache files: " + ", ".join(cache_files[:5]))

        version_source = archive.read("catlass/_version.py").decode("utf-8")
        if expected_version and f'"{expected_version}"' not in version_source:
            raise ValueError(
                f"catlass/_version.py does not report {expected_version}: {version_source.strip()}"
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

    args = parser.parse_args()
    try:
        if args.command == "version":
            print(resolve_version(args.requested, _read_tags(args.tags_file), args.build_day))
        else:
            print(json.dumps(verify_wheel(args.wheel, args.version, args.arch), sort_keys=True))
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    sys.exit(main())
