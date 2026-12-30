"""Prevent worker execution and service writes outside the main branch."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BRANCH_TEST_WORKFLOWS = {"build-dsl-wheel.yml", "check-dsl-wheel-image.yml"}
BRANCH_TEST_REF = "refs/heads/codex/dsl-wheel-image-pipeline"
BRANCH_TEST_GUARD = (
    "${{ github.ref == 'refs/heads/main' || "
    "(github.event_name == 'workflow_dispatch' && "
    f"github.ref == '{BRANCH_TEST_REF}') }}}}"
)
BRANCH_TEST_ALWAYS_GUARD = (
    "${{ (github.ref == 'refs/heads/main' || "
    "(github.event_name == 'workflow_dispatch' && "
    f"github.ref == '{BRANCH_TEST_REF}')) && (always()) }}}}"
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
                        # Temporary branch test exception: exact manual-dispatch
                        # guard on the dedicated branch only, never a wildcard.
                        self.assertIn(condition, {BRANCH_TEST_GUARD, BRANCH_TEST_ALWAYS_GUARD})
                        continue
                    self.assertTrue(condition.startswith("${{ github.ref == 'refs/heads/main'"))
                    self.assertNotIn("||", condition.split("&&", 1)[0])

    def test_branch_test_exception_is_limited_to_the_two_dsl_wheel_workflows(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            if path.name in BRANCH_TEST_WORKFLOWS:
                continue
            with self.subTest(workflow=path.name):
                self.assertNotIn(BRANCH_TEST_REF, path.read_text(encoding="utf-8"))

    def test_issue_has_no_automatic_test_branch_trigger(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/reply-atomgit-issue.yml").read_text(encoding="utf-8"))
        triggers = workflow.get("on", workflow.get(True))
        self.assertEqual(set(triggers), {"workflow_dispatch"})


if __name__ == "__main__":
    unittest.main()
