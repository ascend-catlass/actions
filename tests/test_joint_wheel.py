"""Joint CATLASS + CATCCOS wheel version, payload, and workflow contracts."""
from pathlib import Path
import tempfile
import unittest
import zipfile

import yaml

from scripts.joint_wheel import resolve_version, verify_wheel

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/build-joint-wheel.yml"

PAYLOAD = {
    "catlass/__init__.py": "",
    "catlass/_version.py": '__version__ = "1.2.3"\n',
    "catlass/_tla_type_bridge_native.cpython-312-x86_64-linux-gnu.so": "",
    "catlass/_mlir/_mlir_libs/_mlir.cpython-312-x86_64-linux-gnu.so": "",
    "catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI.so.19.1": "",
    "catccos/__init__.py": "",
    "catccos/tla_dist/__init__.py": "",
    "catccos/tla_dist/_pipeline.cpython-312-x86_64-linux-gnu.so": "",
    "catccos/tla_dist/bin/TlaDistCompile": "",
    "catccos/tla_dist/bin/TlaDistCompile.json": "{}",
    "catccos/tla_dist/bc/shmem.aiv.c310.bc": "",
    "catccos/tla_dist/bc/shmem.mix_aiv.c310.bc": "",
}


def workflow():
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def triggers(config):
    # PyYAML 1.1 parses the unquoted `on` key as the boolean True.
    return config.get("on", config.get(True))


def job(config, name):
    return config["jobs"][name]


def step(config, name):
    return next(item for item in config["steps"] if item.get("name") == name)


def write_wheel(directory, filename, overrides=None, additions=None):
    path = Path(directory) / filename
    members = dict(PAYLOAD)
    for name, content in (overrides or {}).items():
        if content is None:
            members.pop(name)
        else:
            members[name] = content
    members.update(additions or {})
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return path


class VersionTests(unittest.TestCase):
    def test_dev_uses_the_highest_stable_tag_and_next_patch(self):
        tags = ["v2.1.0.1-cppgen", "v2.2.1", "v2.3.0", "not-a-tag", "v2.1.10"]
        self.assertEqual(resolve_version("dev", tags, "20261210"), "2.3.1.dev20261210")

    def test_dev_requires_a_stable_tag(self):
        with self.assertRaises(ValueError):
            resolve_version("dev", ["v2.1.0.1-cppgen", "release"], "20261210")

    def test_dev_requires_a_calendar_day(self):
        with self.assertRaises(ValueError):
            resolve_version("dev", ["v2.3.0"], "2026-12-10")

    def test_release_version_is_used_verbatim(self):
        self.assertEqual(resolve_version("2.3.0", [], "20261210"), "2.3.0")

    def test_rejects_malformed_release_versions(self):
        for requested in ["", "v2.3.0", "2.3", "2.3.0.1", "2.3.0-rc1", "dev1"]:
            with self.subTest(requested=requested):
                with self.assertRaises(ValueError):
                    resolve_version(requested, ["v2.3.0"], "20261210")


class WheelPayloadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = self._tmp.name

    def test_complete_wheel_passes(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-linux_x86_64.whl",
        )
        summary = verify_wheel(wheel, "1.2.3", "x86_64")
        self.assertEqual(summary["distribution"], "ascend_catlass")
        self.assertEqual(summary["version"], "1.2.3")
        self.assertEqual(summary["platform"], "linux_x86_64")
        self.assertEqual(summary["members"], len(PAYLOAD))

    def test_rejects_missing_package_or_native_payload(self):
        for missing in [
            "catccos/tla_dist/bin/TlaDistCompile",
            "catccos/tla_dist/bc/shmem.mix_aiv.c310.bc",
            "catccos/tla_dist/_pipeline.cpython-312-x86_64-linux-gnu.so",
            "catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI.so.19.1",
        ]:
            with self.subTest(missing=missing):
                wheel = write_wheel(
                    self.directory,
                    "ascend_catlass-1.2.3-cp312-cp312-linux_x86_64.whl",
                    overrides={missing: None},
                )
                with self.assertRaises(ValueError):
                    verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_the_unversioned_development_symlink(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-linux_x86_64.whl",
            additions={"catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI.so": ""},
        )
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_python_cache_files(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-linux_x86_64.whl",
            additions={"catccos/__pycache__/__init__.cpython-312.pyc": ""},
        )
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_name_and_version_mismatches(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-linux_x86_64.whl",
        )
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.4", "x86_64")
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "aarch64")
        renamed = write_wheel(
            self.directory,
            "ascend_catccos-1.2.3-cp312-cp312-linux_x86_64.whl",
        )
        with self.assertRaises(ValueError):
            verify_wheel(renamed, "1.2.3", "x86_64")

    def test_rejects_a_stale_catlass_version_marker(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-linux_x86_64.whl",
            overrides={"catlass/_version.py": '__version__ = "1.2.2"\n'},
        )
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "x86_64")


class WorkflowContractTests(unittest.TestCase):
    def setUp(self):
        self.config = workflow()

    def test_workflow_is_reusable_and_dispatchable(self):
        events = triggers(self.config)
        self.assertEqual(set(events), {"workflow_call", "workflow_dispatch"})
        inputs = events["workflow_dispatch"]["inputs"]
        self.assertTrue(inputs["catccos_ref"]["required"])
        self.assertEqual(inputs["catccos_ref"]["default"], "master")
        self.assertEqual(inputs["pr_number"]["default"], "")
        self.assertEqual(inputs["package_version"]["default"], "dev")
        self.assertNotIn("catlass_ref", inputs)

    def test_run_name_is_a_complete_expression(self):
        value = self.config["run-name"]
        self.assertEqual(value.count("${{"), value.count("}}"))
        self.assertIn("CATCCOS PR #", value)

    def test_reusable_outputs_cover_the_dependency_chain(self):
        outputs = triggers(self.config)["workflow_call"]["outputs"]
        self.assertEqual(
            set(outputs),
            {"catccos_sha", "catlass_sha", "shmem_sha", "npuir_sha", "package_version"},
        )
        self.assertEqual(outputs["catlass_sha"]["value"], "${{ jobs.resolve.outputs.catlass_sha }}")

    def test_every_job_runs_only_from_main(self):
        for name, config in self.config["jobs"].items():
            with self.subTest(job=name):
                self.assertTrue(config["if"].startswith("${{ github.ref == 'refs/heads/main'"))

    def test_resolve_reads_every_gitlink_and_the_release_tag(self):
        source = step(self.config["jobs"]["resolve"], "Resolve exact source revisions and package version")
        script = source["run"]
        for marker in [
            "3rdparty/catlass",
            "3rdparty/shmem",
            "python/tla_dsl/3rdparty/AscendNPU-IR",
            'refs/merge-requests/${PR_NUMBER}/head',
            "scripts/joint_wheel.py version",
            'refs/tags/v${REQUESTED_VERSION}',
        ]:
            self.assertIn(marker, script)

    def test_build_uses_cann_container_and_the_worker_npuir(self):
        build = job(self.config, "build")
        self.assertEqual(build["runs-on"], ["self-hosted", "Linux", "ascend950"])
        self.assertEqual(build["needs"], ["resolve", "tools"])
        npuir = step(build, "Select the worker-local NPUIR archive")
        self.assertEqual(npuir["with"]["operation"], "lookup")
        self.assertEqual(npuir["with"]["source_sha"], "${{ needs.resolve.outputs.npuir_sha }}")
        container = step(build, "Create the CANN build container")
        self.assertEqual(container["with"]["cann-root"], "/opt/cann_weekly/latest/ascend-toolkit")
        self.assertEqual(container["with"]["npuir-root"], "${{ steps.npuir.outputs.path }}")
        self.assertEqual(
            container["with"]["expected-npuir-sha"], "${{ needs.resolve.outputs.npuir_sha }}"
        )
        self.assertFalse(any(
            item.get("uses", "").startswith("actions/checkout@") for item in build["steps"]
        ))

    def test_build_passes_explicit_roots_and_one_release_build(self):
        build = self.config["jobs"]["build"]
        step_config = step(build, "Build the joint wheel")
        script = step_config["run"]
        for marker in [
            "CATLASS_ROOT=${WORKTREE}/3rdparty/catlass",
            "TLA_DIST_DSL_SHMEM_ROOT=${WORKTREE}/3rdparty/shmem",
            "CATLASS_DSL_ASCENDNPU_IR_ROOT=${NPUIR_PATH}",
            "CATLASS_DSL_ASCENDNPU_IR_INSTALL_DIR=${NPUIR_PATH}/build/install",
            "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASCEND_CATLASS=${EXPECTED_VERSION}",
            "bash build.sh --release",
        ]:
            self.assertIn(marker, script)

    def test_payload_and_installed_package_are_checked(self):
        build = self.config["jobs"]["build"]
        verify = step(build, "Verify the wheel payload")
        self.assertIn("scripts/joint_wheel.py verify", verify["run"])
        smoke = step(build, "Smoke-test the installed wheel")
        self.assertIn("tests/test_kernel_compilation.py", smoke["run"])
        self.assertIn("_find_hivmc_a5", smoke["run"])
        upload = step(build, "Upload the joint wheel")
        self.assertEqual(upload["with"]["name"], "joint-wheels-${{ steps.arch.outputs.target_arch }}")
        self.assertEqual(upload["with"]["if-no-files-found"], "error")

    def test_cleanup_is_guarded(self):
        build = self.config["jobs"]["build"]
        cleanup = step(build, "Clean up the build container and sources")
        self.assertEqual(cleanup["if"], "${{ always() }}")
        script = cleanup["run"]
        self.assertIn("Refusing to clean an unexpected source directory", script)
        self.assertIn("joint-wheel-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}", script)


if __name__ == "__main__":
    unittest.main()
