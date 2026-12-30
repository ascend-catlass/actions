"""Prevent worker execution and service writes outside the main branch."""
import json
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BRANCH_TEST_REF = "refs/heads/codex/dsl-wheel-image-pipeline"
BRANCH_TEST_WORKFLOWS = {"build-dsl-wheel.yml", "check-dsl-wheel-image.yml", "branch-test-build.yml"}
BRANCH_TEST_GUARD = (
    "${{ github.ref == 'refs/heads/main' || "
    "(github.event_name == 'workflow_dispatch' && "
    f"github.ref == '{BRANCH_TEST_REF}') || "
    f"(github.event_name == 'push' && github.ref == '{BRANCH_TEST_REF}') }}}}"
)
BRANCH_TEST_ALWAYS_GUARD = (
    "${{ (github.ref == 'refs/heads/main' || "
    "(github.event_name == 'workflow_dispatch' && "
    f"github.ref == '{BRANCH_TEST_REF}') || "
    f"(github.event_name == 'push' && github.ref == '{BRANCH_TEST_REF}')) && (always()) }}}}"
)
BRANCH_TEST_PUSH_GUARD = (
    f"${{{{ github.event_name == 'push' && github.ref == '{BRANCH_TEST_REF}' }}}}"
)


class MainOnlyWorkflowTests(unittest.TestCase):
    def test_every_job_requires_main_including_cleanup_and_reusable_jobs(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
            for name, job in workflow["jobs"].items():
                with self.subTest(workflow=path.name, job=name):
                    condition = job["if"]
                    if path.name == 'docs-build.yml':
                        self.assertEqual(condition, "${{ github.ref == 'refs/heads/main' || github.event_name == 'pull_request' }}")
                        self.assertNotIn('secrets.', path.read_text(encoding='utf-8'))
                        continue
                    if path.name in BRANCH_TEST_WORKFLOWS:
                        # Temporary branch test exceptions: exact branch guards
                        # on the dedicated branch only, never a wildcard.
                        allowed = ({BRANCH_TEST_PUSH_GUARD} if path.name == 'branch-test-build.yml'
                                   else {BRANCH_TEST_GUARD, BRANCH_TEST_ALWAYS_GUARD})
                        self.assertIn(condition, allowed)
                        continue
                    self.assertTrue(condition.startswith("${{ github.ref == 'refs/heads/main'"))
                    self.assertNotIn("||", condition.split("&&", 1)[0])

    def test_branch_test_exception_is_limited_to_the_dsl_wheel_test_workflows(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            if path.name in BRANCH_TEST_WORKFLOWS:
                continue
            with self.subTest(workflow=path.name):
                self.assertNotIn(BRANCH_TEST_REF, path.read_text(encoding="utf-8"))

    def test_branch_test_caller_workflow_is_push_only_on_test_branch(self):
        config = yaml.safe_load((ROOT / ".github/workflows/branch-test-build.yml").read_text(encoding="utf-8"))
        triggers = config.get("on", config.get(True))
        self.assertEqual(triggers, {"push": {"branches": ["codex/dsl-wheel-image-pipeline"]}})
        job = config["jobs"]["build"]
        self.assertEqual(job["if"], BRANCH_TEST_PUSH_GUARD)
        self.assertEqual(job["uses"], "./.github/workflows/build-dsl-wheel.yml")
        self.assertEqual(job["secrets"], "inherit")
        self.assertEqual(job["with"], {
            "catlass_ref": "v2.4.0",
            "package_version": "2.4.0",
            "image_date": "20261230",
            "target_arch": "",
            "python_versions": '["3.10","3.11","3.12","3.13"]',
        })
        self.assertEqual(json.loads(job["with"]["python_versions"]), ["3.10", "3.11", "3.12", "3.13"])

    def test_issue_has_no_automatic_test_branch_trigger(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/reply-atomgit-issue.yml").read_text(encoding="utf-8"))
        triggers = workflow.get("on", workflow.get(True))
        self.assertEqual(set(triggers), {"workflow_dispatch"})


if __name__ == "__main__":
    unittest.main()
