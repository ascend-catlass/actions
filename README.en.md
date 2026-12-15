# CATLASS Actions

[中文](README.md) · [English guide](docs/en/index.md)

This repository owns CATLASS community workflows, PR tests, builds and releases. General stages are consumed from [yuantao313/actions](https://github.com/yuantao313/actions); only project policies and hardware stages are maintained here.

Detailed workflow guides (internal documentation; Feishu access required): https://ecnvne0wiuaw.feishu.cn/wiki/WJ7twDBwEiQ7M2kqH7Zcrl7Xncd. Covers the shared wheel build, PR wheel builds, nightly and stable releases, joint wheels, NPUIR archives, PR testing, test stages and logs, community workflows, and environment maintenance and synchronization.

## Inbound entry

AtomGit webhooks point at [gateway/](gateway/gateway.py), which handles authentication, allow-list checks and event dispatch before triggering the pipelines below and PR testing. Triggering users off the list are dropped here and consume no Actions minutes. See the [gateway guide](docs/en/gateway.md) for configuration, routing and deployment.

Detailed workflow instructions have moved to the team Feishu document library (internal documentation; access required); the repository retains Action interface references and READMEs.

## Testing, builds and releases

| Category | Workflow | Purpose / schedule (Asia/Shanghai) |
| --- | --- | --- |
| PR testing | [test-atomgit-pr](.github/workflows/test-atomgit-pr.yml) | Manual PR number; Ascend 950 validation and RDV status; a bounded log excerpt around the failure is attached to failure comments |
| Daily build | [nightly-dsl-wheel](.github/workflows/nightly-dsl-wheel.yml) | Daily 01:00; dual-architecture wheels and GitHub package index |
| Stable release | [release-dsl-wheel](.github/workflows/release-dsl-wheel.yml) | Manual tag validation, wheel build, PyPI and AtomGit publication |
| Shared wheel build | [build-dsl-wheel](.github/workflows/build-dsl-wheel.yml) | Shared nightly/release build, also manual |
| Temporary joint build | [build-joint-wheel-cibw](.github/workflows/build-joint-wheel-cibw.yml) | Temporary joint packaging entry: build CATLASS with cibuildwheel and inject CATCCOS, with native architecture selection |
| NPUIR dependencies | [20261013](.github/workflows/build-ascendnpu-ir-20261013.yml) / [legacy 20260720](.github/workflows/build-ascendnpu-ir-20260720.yml) | Source/architecture-specific archives; legacy entry retained for diagnosis |
| Environment | [install-cann-weekly](.github/workflows/install-cann-weekly.yml) | Daily 02:00; install the same weekly build on both architectures |
| Mirror | [sync-atomgit](.github/workflows/sync-atomgit.yml) | Daily 02:00; mirror AtomGit master and tags |

Schedules may queue. See [runner and build operations](docs/en/operations.md) for images, paths, dependencies and release credentials.

## Reusable Actions by purpose

| Category | Actions |
| --- | --- |
| Community | [trae-cn](https://github.com/yuantao313/actions/tree/02defff4ec04b38b33adfaec06bcb1406f5a2150/traecn), [atomgit-issue](.github/actions/atomgit-issue/README.md), [atomgit-ci-passed](.github/actions/atomgit-ci-passed/README.md), [community-repo-roles](.github/actions/community-repo-roles/README.md) |
| PR testing | [atomgit-pr-metadata](https://github.com/yuantao313/actions/tree/02defff4ec04b38b33adfaec06bcb1406f5a2150/atomgit-pr-metadata), [create-ascend-container](.github/actions/create-ascend-container/README.md), [prepare-ci-tests](.github/actions/prepare-ci-tests/README.md), [run-ci-tests](.github/actions/run-ci-tests/README.md), [rdv-status](.github/actions/rdv-status/README.md) |
| Build / delivery | [npuir-local-archive](.github/actions/npuir-local-archive/README.md), [atomgit-release](.github/actions/atomgit-release/README.md) |
| Analysis / runtime | [collect-ci-logs](.github/actions/collect-ci-logs/README.md) |
| Shared API | [atomgit-api](https://github.com/yuantao313/actions/tree/02defff4ec04b38b33adfaec06bcb1406f5a2150/atomgit-api) |

Each Action has bilingual usage, input/output and example documentation.

## Configuration and contribution


```text
python -m pip install -r requirements-docs.txt
git clone https://github.com/yuantao313/actions.git shared_actions
git -C shared_actions checkout 02defff4ec04b38b33adfaec06bcb1406f5a2150
python -m unittest discover -s tests -p "test_*.py"
python scripts/check_docs.py
python -m mkdocs build --strict
python -m mkdocs serve
```

Full tests include Bash/Linux cases. The built site is `site/`; CI uploads it as an artifact without publishing Pages.
