"""Inject a CATCCOS build into a CATLASS wheel, preserving wheel RECORD hashes."""
import argparse
from datetime import datetime, timezone
from email.parser import Parser
import json
import hashlib
from pathlib import Path
import re
import shutil
import tempfile

from packaging.version import Version
from wheel.cli.pack import pack
from wheel.cli.unpack import unpack

SHMEM_VERSION = "1.9.0.post20261214"


def normalize_version(value):
    return str(Version(value.removeprefix("v")))


def matching_release(requested, tags):
    version = normalize_version(requested)
    matches = []
    for tag in tags:
        try:
            if tag.startswith("v") and normalize_version(tag) == version:
                matches.append(tag)
        except ValueError:
            continue
    if not matches:
        raise ValueError(f"Expected CATLASS tag v{version} (or PEP 440 equivalent); actual tags: {', '.join(tags)}")
    return version, matches


def merge_wheel(wheel, catccos_source, build_dir, output_dir, info):
    wheel, build_dir, output_dir = map(Path, (wheel, build_dir, output_dir))
    version = normalize_version(info["package_version"])
    if wheel.name.split("-")[1] != version:
        raise ValueError(f"Expected wheel version {version}; actual {wheel.name}")
    native = build_dir / "python/catccos/tla_dist"
    for required in ("bin/TlaDistCompile", "bc_src/Vector", "bc_src/include"):
        if not (native / required).exists():
            raise ValueError(f"Missing CATCCOS build payload: {native / required}")
    if len(list(native.glob("_pipeline*.so"))) != 1:
        raise ValueError("Expected exactly one CATCCOS _pipeline*.so")
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        unpack(str(wheel), temporary)
        root = next(Path(temporary).iterdir())
        shutil.copytree(catccos_source, root / "catccos", symlinks=False,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.so"))
        # copytree follows directory and file links, including bc_src's external trees.
        # CATCCOS also links its shmem source tree into bc_src/shmem for offline builds.
        # The wheel must not carry that tree: headers come from the installed
        # cann-shmem package and upstream packaging excludes that link as well.
        def ignore_native(directory, names):
            ignored = {n for n in names if n == "__pycache__" or n.endswith(".pyc")}
            if Path(directory) == native / "bc_src":
                ignored.add("shmem")
            return ignored
        shutil.copytree(native, root / "catccos/tla_dist", dirs_exist_ok=True,
                        symlinks=False, ignore=ignore_native)
        metadata = next(root.glob("*.dist-info/METADATA"))
        text = metadata.read_text(encoding="utf-8")
        parsed = Parser().parsestr(text)
        if normalize_version(parsed["Version"]) != version:
            raise ValueError(f"Expected METADATA version {version}; actual {parsed['Version']}")
        # Insert before the first blank line: appending after the description is not a header.
        headers, separator, body = text.partition("\n\n")
        if not separator:
            raise ValueError("METADATA has no header/body separator")
        headers = re.sub(r"(?im)^Requires-Dist: cann[-_]shmem[^\n]*\n?", "", headers)
        metadata.write_text(headers.rstrip() + f"\nRequires-Dist: cann-shmem=={SHMEM_VERSION}\n\n" + body,
                            encoding="utf-8", newline="\n")
        # CATLASS wheels ship a top_level.txt that only names catlass; importlib.metadata
        # uses it (instead of RECORD) for packages_distributions(), so CATCCOS's official
        # wheel_smoke check cannot attribute catccos to this wheel unless it is listed.
        top_level = next(iter(root.glob("*.dist-info/top_level.txt")), None)
        if top_level is not None:
            levels = {line.strip() for line in top_level.read_text(encoding="utf-8").splitlines() if line.strip()}
            levels.add("catccos")
            top_level.write_text("\n".join(sorted(levels)) + "\n", encoding="utf-8", newline="\n")
        info = dict(info, package_version=version, shmem_version=SHMEM_VERSION)
        info.setdefault("build_time", datetime.now(timezone.utc).isoformat())
        provenance = json.dumps(info, indent=2, sort_keys=True) + "\n"
        (root / "catccos/CATCCOS_BUILD_INFO.json").write_text(provenance, encoding="utf-8")
        # pack regenerates RECORD for all injected payloads and changed metadata.
        pack(str(root), str(output_dir), None)
    result = output_dir / wheel.name
    if not result.is_file():
        raise ValueError(f"Packed wheel name differs from input: {wheel.name}")
    result.with_suffix(".metadata.json").write_text(provenance, encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catlass-wheel", required=True, type=Path)
    parser.add_argument("--catccos-source", required=True, type=Path, help="Source catccos/ package directory")
    parser.add_argument("--catccos-build-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--package-version", required=True)
    for name in ("catlass-sha", "catccos-sha", "shmem-sha", "npuir-sha"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--cann-version", required=True)
    parser.add_argument("--python-version", required=True)
    parser.add_argument("--catccos-patch", type=Path, help="Applied source patch, recorded by SHA256")
    args = parser.parse_args()
    info = {name: getattr(args, name) for name in (
        "package_version", "catlass_sha", "catccos_sha", "shmem_sha", "npuir_sha", "cann_version", "python_version")}
    if args.catccos_patch:
        info["catccos_patch_sha256"] = hashlib.sha256(args.catccos_patch.read_bytes()).hexdigest()
    for name in ("catlass_sha", "catccos_sha", "shmem_sha", "npuir_sha"):
        if not re.fullmatch(r"[0-9a-f]{40}", info[name]):
            parser.error(f"{name} must be an exact SHA")
    try:
        print(merge_wheel(args.catlass_wheel, args.catccos_source, args.catccos_build_dir, args.output_dir, info))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
