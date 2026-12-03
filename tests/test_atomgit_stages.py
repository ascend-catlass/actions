"""Check shared workflow stage wiring without making any publishing requests."""
from pathlib import Path
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]


class StageContracts(unittest.TestCase):
    def test_workflows_do_not_embed_atomgit_rest_calls(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            with self.subTest(path=path.name):
                self.assertNotIn("api.atomgit.com", path.read_text(encoding="utf-8"))

    def test_pr_workflow_uses_metadata_stage(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/test-atomgit-pr.yml").read_text(encoding="utf-8"))
        stage = next(step for step in workflow["jobs"]["prepare"]["steps"] if step.get("id") == "pr")
        self.assertIn("yuantao313/actions/atomgit-pr-metadata@", stage["uses"])

    def test_issue_workflow_uses_a_generic_reply_without_trae(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/reply-atomgit-issue.yml").read_text(encoding="utf-8"))
        steps = workflow["jobs"]["reply"]["steps"]
        # The local issue action is only used to snapshot context now.
        api_steps = [s for s in steps if s.get("uses") == "./.github/actions/atomgit-issue"]
        self.assertEqual([s["with"]["operation"] for s in api_steps], ["prepare"])
        # No model stage survives.
        self.assertFalse(any("catlass-ai" in s.get("uses", "") for s in steps))
        self.assertFalse(any(s.get("id") == "trae" for s in steps))
        text = (ROOT / ".github/workflows/reply-atomgit-issue.yml").read_text(encoding="utf-8")
        self.assertNotIn("stage-result", text)
        self.assertNotIn("catlass-ai", text)
        self.assertNotIn("TRAE", text)
        # The reply is a fixed body posted through the public comment action.
        publish = next(s for s in steps if "atomgit-issue-comment" in s.get("uses", ""))
        self.assertEqual(publish["with"]["body-file"], "_issue-result/reply.md")
        self.assertEqual(publish["with"]["context-file"], "_issue-result/context.json")

    def test_trae_features_are_removed_from_workflows(self):
        for name in ("fix-atomgit-issue", "review-atomgit-pr"):
            self.assertFalse((ROOT / f".github/workflows/{name}.yml").exists(), name)
        self.assertFalse((ROOT / ".github/actions/catlass-ai").exists())
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            text = path.read_text(encoding="utf-8")
            for token in ("catlass-ai", "setup-traecn", "actions/traecn", "TRAE", "traecn"):
                self.assertNotIn(token, text, f"{path.name} still references {token}")
        # The log collector is not a model stage: it must not consume a model result.
        action = yaml.safe_load(
            (ROOT / ".github/actions/collect-ci-logs/action.yml").read_text(encoding="utf-8")
        )
        for step in action["runs"]["steps"]:
            env = step.get("env", {})
            self.assertNotIn("TRAE_RESULT", env)
            self.assertNotIn("ANALYSIS_MODEL", env)
            self.assertNotIn("ANALYSIS_RESPONSE", env)

    def test_release_workflow_uses_release_stage(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/release-dsl-wheel.yml").read_text(encoding="utf-8"))
        self.assertTrue(any(s.get("uses") == "./.github/actions/atomgit-release"
                            for s in workflow["jobs"]["publish-atomgit"]["steps"]))

    def test_release_publishes_assets_without_touching_the_release_body(self):
        """Only assets are uploaded; a supplied body would replace existing notes."""
        action = yaml.safe_load(
            (ROOT / ".github/actions/atomgit-release/action.yml").read_text(encoding="utf-8")
        )
        publish = next(
            step for step in action["runs"]["steps"]
            if step.get("uses", "").startswith("yuantao313/actions/atomgit-release@")
        )
        self.assertNotIn("body-file", publish["with"])
        # SHA256SUMS still travels as an asset, so dropping the body loses no
        # published checksum data.
        self.assertEqual(publish["with"]["assets-file"], "${{ inputs.bundle }}/assets.json")
        prepared = next(
            step for step in action["runs"]["steps"] if step.get("shell") == "bash"
        )
        self.assertIn("prepare_atomgit_assets", prepared["run"])

    def test_issue_role_gate_controls_the_reply(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/reply-atomgit-issue.yml").read_text(encoding="utf-8"))
        steps = workflow["jobs"]["reply"]["steps"]
        roles = next(s for s in steps if s.get("id") == "roles")
        self.assertEqual(roles["uses"], "./.github/actions/community-repo-roles")
        gate_index = next(i for i, s in enumerate(steps) if s.get("id") == "eligibility")
        for sid in ("context", "reply"):
            step = next(s for s in steps if s.get("id") == sid)
            self.assertLess(gate_index, steps.index(step))
            self.assertIn("steps.eligibility.outputs.analyze == 'true'", step["if"])
        publish = next(s for s in steps if "atomgit-issue-comment" in s.get("uses", ""))
        self.assertLess(gate_index, steps.index(publish))
        self.assertFalse(any(s.get("id") == "assign" for s in steps))


if __name__ == "__main__":
    unittest.main()
