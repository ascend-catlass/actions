"""Resolve joint cibuildwheel sources and release tags on the hosted resolver."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from joint_wheel_pack import matching_release


def git(*args):
    return subprocess.check_output(["git", *map(str, args)], text=True).strip()


def checkout(root, name, ref):
    path = root / name
    git("init", "--quiet", path)
    git("-C", path, "remote", "add", "origin", f"https://atomgit.com/cann/{name}.git")
    git("-C", path, "fetch", "--quiet", "--depth", "1", "origin", ref)
    git("-C", path, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    return path, git("-C", path, "rev-parse", "HEAD")


def gitlink(repo, path):
    parts = git("-C", repo, "ls-tree", "HEAD", path).split()
    if len(parts) != 4 or parts[:2] != ["160000", "commit"] or parts[3] != path:
        raise ValueError(f"Missing gitlink {path} at {repo}")
    return parts[2]


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        root = Path(temporary)
        catlass, catlass_sha = checkout(root, "catlass", os.environ["CATLASS_REF"])
        _, catccos_sha = checkout(root, "catccos", os.environ["CATCCOS_REF"])
        catccos = root / "catccos"
        tags = [line.split()[1].removeprefix("refs/tags/") for line in
                git("-C", catlass, "ls-remote", "--tags", "--refs", "origin", "v*").splitlines()]
        version, candidates = matching_release(os.environ["REQUESTED_VERSION"], tags)
        actual = {}
        for index, tag in enumerate(candidates):
            git("-C", catlass, "fetch", "--quiet", "--depth", "1", "origin", f"refs/tags/{tag}")
            actual[tag] = git("-C", catlass, "rev-parse", "FETCH_HEAD^{commit}")
        if catlass_sha not in actual.values():
            raise ValueError(f"Expected release {version} tags at {catlass_sha}; actual {actual}")
        arch = os.environ["TARGET_ARCH"]
        if arch not in ("both", "x86_64", "aarch64"):
            raise ValueError(f"Invalid target_arch: {arch}")
        matrix = [{"target_arch": a, "runner_arch": r} for a, r in
                  (("x86_64", "X64"), ("aarch64", "ARM64")) if arch in ("both", a)]
        result = dict(catlass_sha=catlass_sha, catccos_sha=catccos_sha,
                      shmem_sha=gitlink(catccos, "3rdparty/shmem"),
                      npuir_sha=gitlink(catlass, "python/tla_dsl/3rdparty/AscendNPU-IR"),
                      package_version=version, build_matrix=json.dumps({"include": matrix}))
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            for name, value in result.items():
                print(f"{name}={value}", file=output)
                print(f"{name}={value}")


if __name__ == "__main__":
    main()
