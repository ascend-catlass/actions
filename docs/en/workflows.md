# Workflow guide

[中文](../zh/workflows.md) · [English](../en/workflows.md)

## PR wheel packages

Run **Build PR ascend-catlass wheels** (`pr-dsl-wheel.yml`) from `main`.
Enter the PR number in AtomGit `cann/catlass`, or leave it empty to build the
default branch's current HEAD. Then check Python 3.10, 3.11,
3.12 and/or 3.13 and CPU x86_64 and/or aarch64 (ARM64). All six boxes are
checked by default; at least one Python and one architecture must be selected.
GitHub has no multi-select dropdown, so each option uses its own checkbox.

The entry resolves the PR head or default branch HEAD once and builds that exact commit on every
selected architecture, without merging the target branch. It reuses the existing
wheel and matching NPUIR preparation workflows, restricted to selected targets.
The development version includes `+pr<PR>.g<12-character-source-SHA>` to identify
the PR source; a default branch HEAD build uses the regular development version
without a PR suffix. Download `dsl-wheels-x86_64` and/or `dsl-wheels-aarch64` from the
run's Artifacts section; PR wheels and source/NPUIR metadata are retained for
7 days and then automatically deleted. The per-run source directory, including
its build outputs and wheelhouse, is cleaned up at job completion even on failure.
Every selected Python must produce exactly one wheel per architecture. This
entry does not publish releases, packages, PR comments or RDV statuses.
Daily and release builds still default to all four Python versions and both CPUs.

Every wheel job prepares an isolated host Python 3.12 environment through
`astral-sh/setup-uv` before running cibuildwheel, on both x86_64 and ARM64.
This also covers daily and release builds and replacement workers; it does not
depend on the operating system's preinstalled Python. The selected wheel Python
versions remain independent of the host Python used to run the build tool.

Wheel containers pull from `quay.m.daocloud.io` with the exact upstream
manylinux digests bundled with cibuildwheel 4.2.1. Both architectures use this
explicit Quay mirror; Docker Hub's `registry-mirrors` setting does not redirect
Quay images. Keep the image digests and cibuildwheel version in sync when upgrading.

## Four community workflows

| Entry | Trigger | Result |
| --- | --- | --- |
| `reply-atomgit-issue.yml` · Community 1 | New/reopened public Issue by any author, or manual | One AI execution for classification and eligible source-grounded replies |
| `reply-atomgit-ci-passed.yml` · Community 2 | Passed label added to an open PR, or manual | Deduplicated reminder for PRs by every author |

Community 1 runs one AI request for analysis and classification. All authors are
eligible for classification; only non-role authors receive source-grounded replies.
Existing categories and unrelated labels are preserved. See [Issue classification](actions/atomgit-issue-label.md).

Select the entry in GitHub Actions, click **Run workflow**, and choose `main`. The three model tasks reuse [trae-cn](https://github.com/yuantao313/actions/tree/02defff4ec04b38b33adfaec06bcb1406f5a2150/traecn), pinned official China enterprise CLI 0.209.1 and DeepSeek-V4.1-Flash.

## 1. Issue analysis and classification

The Action prepares live category labels for every author and source/discussion context for non-role authors. One AI execution returns classification and an eligible reply. Committers/maintainers receive labels but no automated reply; existing categories are preserved. Both publishers consume projections of the same verified response and provenance, recheck live state and read back writes. Manual input is `issue_url`; `publish=false` writes neither labels nor comments.

## 2. CI-passed reminder

Manually supply an open PR number. The Action requires its current `ci-pipeline-passed` label before publishing. Every PR author is eligible.

The Action's current-state query is a final publication guard. It scans all ordinary comment pages and posts the review/SIG/Ascend 950 reminder once. Runs for the same PR are serialized.

## 3. Quick simple-Issue fix

Manual inputs: `issue_number` and `validation_command`. This manual task is independent of brief Issue analysis: it needs no prior run or reply, has no author-role restriction, and neither task triggers the other. The workflow pins upstream master and the Issue discussion. TRAE CN reads the source and returns a structured simple/not-simple decision plus a minimal unified patch. Complex or unclear problems end as `needs-human` without a PR.

A separate step checks paths, applies a patch of at most ten files and runs the maintainer-selected command without publishing credentials. Automation configuration, symlinks and submodules cannot be changed by a simple fix. Failed validation stops publication. The runner is disposable Linux without an NPU; include dependency setup and meaningful tests in the command. Device-dependent problems need human handling.

After validation and a fresh discussion check, the publisher pushes a `codex/issue-*` branch to its existing personal CATLASS fork and opens an upstream master PR. It reads the PR back and posts one exact `compile` comment. Retries reuse the owned PR and command. The AtomGit account needs fork push/PR/comment permissions.

## 4. Inline PR review

Manual input: `pr_number`. The workflow pins head and base, then provides source and diff to TRAE CN. At most ten findings are accepted, each on an added/modified line in that pinned diff. No findings means no comments. Head/base changes block publication. Owned matching findings are deduplicated by source revision and content.

Publication uses AtomGit's [inline comment endpoint](https://docs.atomgit.com/en/docs/apis/post-api-v-5-repos-owner-repo-pulls-number-comments/), followed by body, author, path and head read-back. It does not approve or merge PRs. Model and publication evidence is retained for seven days.

## Tests, builds and releases

| Workflow | Purpose / schedule (Asia/Shanghai) |
| --- | --- |
| `test-atomgit-pr.yml` | Manual PR number; selective Ascend 950 tests and RDV status. A failing test stage stops the remaining stages and goes straight to diagnosis and reporting |
| `nightly-dsl-wheel.yml` | Daily 01:00: ascend-catlass development wheels, GitHub Releases and Chinese/English Read the Docs triggers |
| `release-dsl-wheel.yml` | Manual stable-tag validation, wheel build, PyPI and AtomGit release |
| `build-dsl-wheel.yml` | Shared build, called by nightly/release or manually |
| `build-joint-wheel.yml` | Manual joint wheel from CATCCOS that contains both `catlass` and `catccos` |
| `build-ascendnpu-ir-20261013.yml` | Current NPUIR preparation/archive baseline |
| `build-ascendnpu-ir-20260720.yml` | Legacy NPUIR preparation retained for diagnosis |
| `install-cann-weekly.yml` | Daily 02:00: install the same official build on all 11 managed hosts |
| `sync-atomgit.yml` | Daily 02:00: mirror AtomGit master and tags to GitHub |

See [build and runner operations](operations.md) and individual [Action guides](index.md). Schedules may queue. Production jobs execute from main; the documentation PR check only tests and builds the site.

`build-joint-wheel.yml` builds wheels from an AtomGit `cann/catccos` branch, tag, exact commit or PR number.
The CATCCOS gitlinks pin CATLASS and SHMEM, and CATLASS pins the required NPUIR commit. The pipeline
prepares that NPUIR commit, then builds `python/tla_dist_dsl` with cibuildwheel for the selected
Python versions on the `ascend-catlass-dsl-build` x86_64 and aarch64 workers. The wheel build does not
mount CANN: the package ships the SHMEM stub sources, the CATCCOS headers and the pinned ACLSHMEM header
tree, and `catccos.bc_compile` compiles the device bitcode at import time from the user's CANN toolkit.
The `joint-wheels-<arch>` artifact carries one wheel per selected Python plus dependency metadata. Before
upload the pipeline checks that `catlass/` and `catccos/` are complete, that every import-time JIT input
and the `TlaDistCompile.json` sidecar are present, and that no build-time `.bc` file is packaged. Device
and kernel tests stay in the CATCCOS CI; this pipeline only packages and validates the wheel.

## Read the Docs daily builds

The `readthedocs` matrix job in `nightly-dsl-wheel.yml` triggers `latest` for
`catlass` (Chinese, integration `331563`) and `catlass-en` (English, integration
`331564`) at 01:00 Asia/Shanghai, or when the daily workflow is dispatched on
`main`. It runs on GitHub-hosted runners independently of the wheel jobs.
A failed language does not cancel the other language; missing tokens, transport
errors and non-2xx responses fail the affected job. Success means the webhook
was accepted, not that the remote documentation build passed. Follow the
project build link in the job summary to inspect the final result.

Configure repository Actions secrets `READTHEDOCS_ZH_WEBHOOK_TOKEN` and
`READTHEDOCS_EN_WEBHOOK_TOKEN` with the respective integration tokens from the
existing Jenkins job `catlass-readthedocs-build-nightly`. Tokens stay in secrets,
not workflow source or logs. The generic webhook uses the documented
[`branches=master` form parameter](https://docs.readthedocs.com/platform/latest/guides/setup/git-repo-manual.html#using-the-generic-api-integration). RTD matches this value against the version identifier (the real branch name), so it must be `master`, not the version alias `latest` (which returns HTTP 200 but builds nothing).

For cutover: provision both secrets, merge the PR, dispatch the daily workflow
on `main` (this also runs the wheel jobs), and verify both remote documentation
builds. Then turn off the Jenkins job's scheduled trigger; retain its configuration
and history for rollback. The migration moves documentation triggering to 01:00
alongside the daily workflow; it does not retain Jenkins's separate cron.
To roll back, remove/disable the Actions documentation job before restoring
Jenkins scheduling so that only one scheduler triggers the builds.

## TestPR failure logs

After RDV has started, a failed preparation or test job starts a separate GitHub-hosted collection job. It calls the [`collect-ci-logs`](actions/collect-ci-logs.md) Action with the run ID and attempt. That Action composes official `actions/github-script` to fetch the failed job logs, then a small standalone script locates the failure marker, keeps 200 lines around it and redacts credentials before publishing the excerpt as the comment attachment. There is **no AI analysis**: the pipeline stops at the first failure, so the surrounding log already identifies it. No PR source is checked out or executed for collection.

The report job appends cause, log evidence and a next step below the existing RDV Failed run link. Missing logs, invalid model output, timeout or missing artifacts produce an unavailable-analysis note instead; RDV-FAIL is still reported. Success and cancellation comments are unchanged. The optional job has a 12-minute limit and the model a 5-minute budget. The comment attachment is retained for seven days. Only the collector gets Actions read permission; the model receives no publishing token.

## Python package names and compatibility releases

Build sources must already use the `ascend-catlass` distribution name; older tags are not renamed dynamically. PR builds and nightly runs produce native wheels only. Stable preparation uses [prepare-wheel-bundle](actions/prepare-wheel-bundle.md) to build one metadata-only `ascend-catlass-dsl` wheel at the same version, requiring exactly `ascend-catlass==X.Y.Z` with the same Python range as the main package.

PyPI publication uploads eight main-package wheels first, then the compatibility wheel only after success. Either failure fails the PyPI job; the summary records both results separately. AtomGit receives only the eight native wheels and `SHA256SUMS`, preserving the existing release body.

Both PyPI projects need a Trusted Publisher for `ascend-catlass/actions`, `release-dsl-wheel.yml` and the `pypi` environment; configure a Pending Publisher before a new project's first release. New users install `python -m pip install ascend-catlass`. Installing `ascend-catlass-dsl==X.Y.Z` resolves the same version of the main package.

The older native `ascend-catlass-dsl` distribution and the new main package own the same `catlass` files. Uninstall the old distribution before installing the new one to avoid shared files being removed during an upgrade:

```bash
python -m pip uninstall -y ascend-catlass-dsl
python -m pip install --upgrade --force-reinstall ascend-catlass
```

If the old distribution name is still needed, install the matching compatibility version afterwards. `import catlass` is unchanged.

Every publication, including `artifact_run_id` retries, revalidates package name, version, source ref/commit, wheel matrix, metadata and checksums. Retries reuse the existing compatibility wheel without rebuilding it. Older bundles without it must be rebuilt. Existing PyPI files are skipped only when filenames and SHA256 hashes match; conflicting versions fail. Historical releases are not backfilled or overwritten; use an unpublished stable version for the first renamed release.

Nightly wheels are published as `ascend-catlass` GitHub Release assets. The separate index repository currently only collects the old name and is outside this change. Until it is migrated, download the matching nightly wheel directly from the GitHub Release.

## Credentials and rollout

| Configuration | Consumer |
| --- | --- |
| `ATOMGIT_TOKEN` → `GITCODE_TOKEN` fallback | Action context, PR/Issue publication, fork pushes and AtomGit releases |
| `CATLASS_DEPLOY_KEY` | GitHub mirror writes |
| PyPI Trusted Publisher | Stable release publishing in the pypi environment |

Publishing tokens are not passed into model execution. Submit feature changes through PRs and publish them only after merge.

## Shared Action dependency

General stages come from `yuantao313/actions` at reviewed commit `02defff4ec04b38b33adfaec06bcb1406f5a2150`; RDV status publishing uses fix `02defff4ec04b38b33adfaec06bcb1406f5a2150`. Project workflows check out the same revision into `shared_actions` when CATLASS Python policies need its transport helpers. The directory is ignored locally; shared implementations and their unit tests stay upstream.

Credentials prefer `ATOMGIT_TOKEN`; if it is unset or empty, the existing `GITCODE_TOKEN` is used. Existing installations do not need to rename their secret. The release environment keeps its original identifier `gitcode-release` and its configured permissions. Workflow entry files now use `atomgit` names. The historical NPUIR 20260720 build keeps its diagnostic behavior; only its upstream domain and platform wording change.

## Automated replies and removed model stages

Issue replies now post a fixed generic message and no longer call a model. The TRAE stages for manual fixes (Community 3) and inline PR review (Community 4) have been removed entirely. CI failures now attach a raw log excerpt around the failure, produced by `collect-ci-logs`.
## Prepare dependencies on one host

Manual runs of `build-ascendnpu-ir-20261013.yml` and `install-cann-weekly.yml`
accept `runner_label` and `target_arch`. Supply a unique custom host label such
as `host-179-223-2-2`, and select `x86_64` or `aarch64`. The worker must also
match `self-hosted`, `Linux` and the corresponding `X64` / `ARM64` label.
Use a label that uniquely identifies the host, not its runner display name.

```sh
gh workflow run install-cann-weekly.yml --repo ascend-catlass/actions --ref main \
  -f runner_label=host-179-223-2-2 -f target_arch=x86_64
gh workflow run build-ascendnpu-ir-20261013.yml --repo ascend-catlass/actions --ref main \
  -f runner_label=host-179-223-2-2 -f target_arch=x86_64 \
  -f branch=feature/regbase -f ref=693abf31f3d88d13d30d9578fcf6513b90c0ee33 \
  -f use_mirror=true -f build_jobs=64
```

Dispatch separately with `host-179-228-2-2` for the second host. Empty
`runner_label` retains both architectures and the original worker pools;
`target_arch` does not filter those default runs. Scheduled CANN runs and
existing reusable NPUIR calls keep their previous defaults. The historical
20260720 diagnostic workflow is unchanged. Both entry points execute only on
`main`.

NPUIR archives remain under `/opt/AscendNPU-IR` on the selected worker; CANN
installs under `/opt/cann_weekly`. The runner user needs Docker access and the
passwordless sudo permissions required by the existing installation steps.

## Released CANN environments

[install-cann-release](actions/install-cann-release.md) checks the release mirror on Monday at 03:00 Asia/Shanghai, or manually on main. Semantic precedence ranks 9.2.0 above 9.2.0-beta.2. Both bz hosts install one pinned version under /opt/cann/<version>; latest advances only to completed versions and never downgrades. Optional runner_label and target_arch select one host. The workflow shares the weekly concurrency group and retains logs for 30 days.
