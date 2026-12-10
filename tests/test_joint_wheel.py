"""Joint CATLASS + CATCCOS wheel version, payload, and workflow contracts."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import yaml

from scripts.joint_wheel import resolve_version, verify_wheel

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/build-joint-wheel.yml"

BC_INPUTS = "catccos/tla_dist/bc_inputs/"
SIDECAR = {
    "rdma_backend": "NONE",
    "pi_on_chip": -1,
    "bc_defines": ["-DTLA_DIST_ENABLE_RDMA=0"],
    "bc_schema": 1,
}

PAYLOAD = {
    "catlass/__init__.py": "",
    "catlass/_version.py": '__version__ = "1.2.3"\n',
    "catlass/_tla_type_bridge_native.cpython-312-x86_64-linux-gnu.so": "",
    "catlass/_mlir/_mlir_libs/_mlir.cpython-312-x86_64-linux-gnu.so": "",
    "catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI.so.19.1": "",
    "catlass/include/catlass/catlass.hpp": "",
    "catlass/csrc/mlir/bc/common.h": "",
    "catccos/__init__.py": "",
    "catccos/tla_dist/__init__.py": "",
    "catccos/tla_dist/_pipeline.cpython-312-x86_64-linux-gnu.so": "",
    "catccos/tla_dist/bin/TlaDistCompile": "",
    "catccos/tla_dist/bin/TlaDistCompile.json": json.dumps(SIDECAR),
    BC_INPUTS + "catccos/include/catccos/catccos.hpp": "",
    BC_INPUTS + "shmem/include/shmem.h": "",
    BC_INPUTS + "shmem/src/device/shmemi_def.h": "",
    **{BC_INPUTS + f"stubs/Vector/{module}.cpp": "" for module in
       ("amo", "collective", "direct", "mem", "rma")},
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


def manylinux_wheel(directory, filename="ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl"):
    return write_wheel(directory, filename)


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

    def test_complete_manylinux_wheel_passes(self):
        wheel = manylinux_wheel(self.directory)
        summary = verify_wheel(wheel, "1.2.3", "x86_64")
        self.assertEqual(summary["distribution"], "ascend_catlass")
        self.assertEqual(summary["version"], "1.2.3")
        self.assertEqual(summary["platform"], "manylinux_2_28_x86_64")
        self.assertEqual(summary["members"], len(PAYLOAD))

    def test_raw_linux_tags_are_still_accepted(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-linux_x86_64.whl",
        )
        self.assertEqual(verify_wheel(wheel, "1.2.3", "x86_64")["platform"], "linux_x86_64")

    def test_compressed_manylinux_tag_sets_are_accepted(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-"
            "manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
        )
        self.assertEqual(
            verify_wheel(wheel, "1.2.3", "x86_64")["platform"],
            "manylinux_2_27_x86_64.manylinux_2_28_x86_64",
        )

    def test_rejects_missing_package_native_or_jit_input(self):
        for missing in [
            "catccos/tla_dist/bin/TlaDistCompile",
            BC_INPUTS + "stubs/Vector/rma.cpp",
            BC_INPUTS + "shmem/include/shmem.h",
            BC_INPUTS + "catccos/include/catccos/catccos.hpp",
            BC_INPUTS + "shmem/src/device/shmemi_def.h",
            "catccos/tla_dist/_pipeline.cpython-312-x86_64-linux-gnu.so",
            "catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI.so.19.1",
            "catlass/include/catlass/catlass.hpp",
            "catlass/csrc/mlir/bc/common.h",
        ]:
            with self.subTest(missing=missing):
                wheel = write_wheel(
                    self.directory,
                    "ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl",
                    overrides={missing: None},
                )
                with self.assertRaises(ValueError):
                    verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_stub_modules_that_are_not_the_expected_five(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl",
            overrides={BC_INPUTS + "stubs/Vector/mem.cpp": None},
            additions={BC_INPUTS + "stubs/Vector/legacy.cpp": ""},
        )
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_build_time_bitcode(self):
        for addition in [
            "catccos/tla_dist/bc/shmem.aiv.c310.bc",
            "catccos/tla_dist/bc/shmem.mix_aiv.c310.bc",
        ]:
            with self.subTest(addition=addition):
                wheel = write_wheel(
                    self.directory,
                    "ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl",
                    additions={addition: ""},
                )
                with self.assertRaises(ValueError):
                    verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_an_invalid_compiler_sidecar(self):
        cases = {
            "not-json": "{",
            "not-an-object": "[]",
            "wrong-schema": {"bc_schema": 2},
            "unknown-backend": {"rdma_backend": "UDP"},
            "string-pi": {"pi_on_chip": "0"},
            "missing-defines": {"bc_defines": None},
            "plain-defines": {"bc_defines": ["TLA_DIST_ENABLE_RDMA=0"]},
            "missing-rdma-define": {"bc_defines": ["-DOTHER=1"]},
        }
        for label, override in cases.items():
            with self.subTest(case=label):
                sidecar = dict(SIDECAR)
                if isinstance(override, dict):
                    sidecar.update(override)
                    if sidecar.get("bc_defines") is None:
                        sidecar.pop("bc_defines")
                    content = json.dumps(sidecar)
                else:
                    content = override
                wheel = write_wheel(
                    self.directory,
                    "ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl",
                    overrides={"catccos/tla_dist/bin/TlaDistCompile.json": content},
                )
                with self.assertRaises(ValueError):
                    verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_the_unversioned_development_symlink(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl",
            additions={"catlass/_mlir/_mlir_libs/libCatlassAggregateCAPI.so": ""},
        )
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_python_cache_files(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl",
            additions={"catccos/__pycache__/__init__.cpython-312.pyc": ""},
        )
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "x86_64")

    def test_rejects_name_version_and_arch_mismatches(self):
        wheel = manylinux_wheel(self.directory)
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.4", "x86_64")
        with self.assertRaises(ValueError):
            verify_wheel(wheel, "1.2.3", "aarch64")
        renamed = manylinux_wheel(
            self.directory, "ascend_catccos-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl"
        )
        with self.assertRaises(ValueError):
            verify_wheel(renamed, "1.2.3", "x86_64")

    def test_rejects_a_stale_catlass_version_marker(self):
        wheel = write_wheel(
            self.directory,
            "ascend_catlass-1.2.3-cp312-cp312-manylinux_2_28_x86_64.whl",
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
        self.assertEqual(inputs["python_versions"]["default"], '["3.10","3.11","3.12","3.13"]')
        self.assertEqual(inputs["target_arch"]["default"], "")
        self.assertNotIn("catlass_ref", inputs)
        call = events["workflow_call"]["inputs"]
        self.assertEqual(call["python_versions"]["default"], '["3.10","3.11","3.12","3.13"]')
        self.assertEqual(call["target_arch"]["default"], "")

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
        resolve = self.config["jobs"]["resolve"]
        source = step(resolve, "Resolve exact source revisions and package version")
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
        selection = step(resolve, "Validate the requested build")
        self.assertIn("scripts/wheel_build_selection.py build", selection["run"])

    def test_npuir_is_prepared_as_a_reusable_dependency(self):
        npuir = job(self.config, "npuir")
        self.assertEqual(npuir["needs"], "resolve")
        self.assertEqual(
            npuir["uses"], "./.github/workflows/build-ascendnpu-ir-20261013.yml"
        )
        self.assertEqual(npuir["with"]["ref"], "${{ needs.resolve.outputs.npuir_sha }}")
        self.assertNotIn("tools", self.config["jobs"])

    def test_build_runs_cibuildwheel_on_dsl_workers(self):
        build = job(self.config, "build")
        self.assertEqual(
            build["runs-on"],
            ["self-hosted", "Linux", "ascend-catlass-dsl-build", "${{ matrix.runner_arch }}"],
        )
        self.assertEqual(build["needs"], ["resolve", "npuir"])
        self.assertEqual(build["strategy"]["matrix"], "${{ fromJSON(needs.resolve.outputs.build_matrix) }}")
        npuir = step(build, "Select worker-local NPUIR for the embedded CATLASS")
        self.assertEqual(npuir["uses"], "./.github/actions/npuir-local-archive")
        self.assertEqual(npuir["with"]["operation"], "lookup")
        self.assertEqual(npuir["with"]["source_sha"], "${{ needs.resolve.outputs.npuir_sha }}")
        self.assertEqual(npuir["with"]["target_arch"], "${{ matrix.target_arch }}")
        self.assertFalse(any(
            "create-ascend-container" in item.get("uses", "") for item in build["steps"]
        ))

    def test_checkout_pins_catccos_catlass_and_shmem(self):
        build = job(self.config, "build")
        source = step(build, "Check out CATCCOS and its pinned dependencies")
        script = source["run"]
        for marker in [
            'git -C "${SOURCE_DIR}" fetch --quiet --depth 1 origin "${CATCCOS_SHA}"',
            'fetch_pinned 3rdparty/catlass "${CATLASS_URL}" "${CATLASS_SHA}"',
            'fetch_pinned 3rdparty/shmem "${SHMEM_URL}" "${SHMEM_SHA}"',
            "worktree=${SOURCE_DIR}",
        ]:
            self.assertIn(marker, script)

    def test_wheels_are_built_without_cann_and_jit_inputs_are_mounted(self):
        build = job(self.config, "build")
        step_config = step(build, "Build wheels")
        env = step_config["env"]
        self.assertEqual(env["CIBW_BUILD"], "${{ needs.resolve.outputs.cibw_build }}")
        self.assertEqual(env["CIBW_ARCHS_LINUX"], "${{ matrix.target_arch }}")
        self.assertIn("cibuildwheel", step_config["run"])
        engine = " ".join(env["CIBW_CONTAINER_ENGINE"].split())
        self.assertIn("-v ${{ steps.npuir.outputs.path }}:/opt/AscendNPU-IR:ro", engine)
        self.assertIn("-v ${{ env.SOURCE_DIR }}:/catccos:ro", engine)
        environment = " ".join(env["CIBW_ENVIRONMENT"].split())
        for marker in [
            'ASCEND_HOME_PATH=""',
            "CATCCOS_ROOT=/catccos",
            "CATLASS_ROOT=/catccos/3rdparty/catlass",
            "TLA_DIST_DSL_SHMEM_ROOT=/catccos/3rdparty/shmem",
            "CATLASS_DSL_ASCENDNPU_IR_ROOT=/opt/AscendNPU-IR",
            "CATLASS_DSL_ASCENDNPU_IR_INSTALL_DIR=/opt/AscendNPU-IR/build/install",
            "SETUPTOOLS_SCM_PRETEND_VERSION_FOR_ASCEND_CATLASS="
            "${{ needs.resolve.outputs.package_version }}",
        ]:
            self.assertIn(marker, environment)
        self.assertNotIn("CANN", environment)

    def test_payload_check_forbids_bitcode_and_runs_no_device_tests(self):
        build = job(self.config, "build")
        verify = step(build, "Verify the wheel payload")
        self.assertIn("scripts/joint_wheel.py verify", verify["run"])
        self.assertIn("scripts/wheel_build_selection.py verify", verify["run"])
        self.assertNotIn("test_kernel_compilation", verify["run"])
        joined = " ".join(
            item.get("run", "") for item in build["steps"] if isinstance(item, dict)
        )
        self.assertNotIn("test_kernel_compilation", joined)
        self.assertNotIn("hivmc", joined)
        upload = step(build, "Upload the joint wheel")
        self.assertEqual(upload["with"]["name"], "joint-wheels-${{ matrix.target_arch }}")
        self.assertEqual(upload["with"]["if-no-files-found"], "error")

    def test_cleanup_is_guarded(self):
        build = job(self.config, "build")
        cleanup = step(build, "Clean up per-run wheel sources")
        self.assertEqual(cleanup["if"], "${{ always() }}")
        self.assertIn("Refusing to clean unexpected path", cleanup["run"])


if __name__ == "__main__":
    unittest.main()
