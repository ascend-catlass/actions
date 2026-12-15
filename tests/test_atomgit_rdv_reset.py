"""Tests for scripts/atomgit_rdv_reset.py (no network)."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

EVENT_TIME = "2026-10-28T02:00:00Z"

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "atomgit_rdv_reset", ROOT / "scripts" / "atomgit_rdv_reset.py")


class FakeAPI:
    def __init__(self, state="opened", labels=(), updated_at=EVENT_TIME, sha="a" * 40):
        self.sha = sha
        self.updated_at = updated_at
        self.state = state
        self.labels = list(labels)
        self.calls = []

    def request(self, method, path, body=None, encoding="form"):
        self.calls.append((method, path))
        if method == "GET":
            return {"state": self.state, "updated_at": self.updated_at,
                    "head": {"sha": self.sha},
                    "labels": [{"title": name} for name in self.labels]}
        if method == "DELETE":
            name = path.rsplit("/", 1)[-1]
            if name in self.labels:
                self.labels.remove(name)
            return {}
        raise AssertionError(f"unexpected {method}")


def load():
    """Import the script with a stubbed transport."""
    module = importlib.util.module_from_spec(SPEC)
    fake = mock.MagicMock()
    fake.AtomGitAPI = FakeAPI
    fake.resolve_token = lambda: "token"
    with mock.patch.dict("sys.modules", {"atomgit_api": fake}):
        SPEC.loader.exec_module(module)
    return module


class RdvResetTests(unittest.TestCase):
    def test_removes_every_rdv_label_and_verifies(self):
        api = FakeAPI(labels=["RDV-SUCC", "RDV-FAIL", "RDV-RUNNING", "cann-cla/yes"])
        self.assertEqual(
            load().remove(api, "100", EVENT_TIME),
            "removed:RDV-SUCC,RDV-FAIL,RDV-RUNNING")
        # 每个标签一次 DELETE，最后 GET 复查
        deletes = [c for c in api.calls if c[0] == "DELETE"]
        self.assertEqual(len(deletes), 3)
        self.assertEqual(api.calls[-1][0], "GET")
        self.assertEqual(api.labels, ["cann-cla/yes"])

    def test_no_rdv_label_is_a_noop(self):
        api = FakeAPI(labels=["cann-cla/yes", "approved"])
        self.assertEqual(load().remove(api, "100", EVENT_TIME), "no_rdv_label")
        self.assertFalse([c for c in api.calls if c[0] == "DELETE"])

    def test_closed_pr_is_skipped(self):
        api = FakeAPI(state="closed", labels=["RDV-FAIL"])
        self.assertEqual(load().remove(api, "100", EVENT_TIME), "pr_not_open")
        self.assertFalse([c for c in api.calls if c[0] == "DELETE"])

    def test_delete_that_did_not_take_effect_raises(self):
        """DELETE 返回成功但标签还在，必须报错而不是当作成功。"""
        class Stubborn(FakeAPI):
            def request(self, method, path, body=None, encoding="form"):
                self.calls.append((method, path))
                if method == "GET":
                    return {"state": "opened", "updated_at": EVENT_TIME,
                            "labels": [{"title": "RDV-SUCC"}]}
                return {}
        with self.assertRaises(RuntimeError):
            load().remove(Stubborn(), "100", EVENT_TIME)

    def test_queued_event_preserves_new_labels(self):
        api = FakeAPI(labels=["RDV-SUCC", "RDV-FAIL"],
                      updated_at="2026-10-28T02:00:01Z")
        self.assertEqual(load().remove(api, "100", EVENT_TIME), "stale_event")
        self.assertEqual(api.labels, ["RDV-SUCC", "RDV-FAIL"])
        self.assertEqual([method for method, _ in api.calls], ["GET"])

    def test_queued_event_preserves_labels_after_another_push(self):
        api = FakeAPI(labels=["RDV-SUCC"], sha="b" * 40)
        self.assertEqual(load().remove(api, "100", EVENT_TIME, "a" * 40), "stale_event")
        self.assertEqual(api.labels, ["RDV-SUCC"])
        self.assertEqual([method for method, _ in api.calls], ["GET"])

    def test_matching_commit_removes_labels(self):
        api = FakeAPI(labels=["RDV-SUCC"])
        self.assertEqual(load().remove(api, "100", EVENT_TIME, "a" * 40), "removed:RDV-SUCC")
        api = FakeAPI(labels=["RDV-FAIL"])
        self.assertEqual(load().remove(api, "100", event_sha="a" * 40), "removed:RDV-FAIL")

    def test_matching_commit_still_preserves_new_labels(self):
        api = FakeAPI(labels=["RDV-SUCC"], updated_at="2026-10-28T02:00:01Z")
        self.assertEqual(load().remove(api, "100", EVENT_TIME, "a" * 40), "stale_event")
        self.assertEqual(api.labels, ["RDV-SUCC"])

    def test_missing_head_is_stale_and_invalid_event_sha_never_deletes(self):
        api = FakeAPI(labels=["RDV-SUCC"], sha=None)
        self.assertEqual(load().remove(api, "100", EVENT_TIME, "a" * 40), "stale_event")
        for sha in ("abc", "g" * 40):
            with self.assertRaises(ValueError):
                load().remove(api, "100", EVENT_TIME, sha)
        self.assertFalse([c for c in api.calls if c[0] == "DELETE"])

    def test_equivalent_timezones_can_remove_labels(self):
        api = FakeAPI(labels=["RDV-SUCC"], updated_at="2026-10-28T10:00:00+08:00")
        self.assertEqual(load().remove(api, "100", EVENT_TIME), "removed:RDV-SUCC")

    def test_stale_result_is_written_for_publishers(self):
        module = load()
        api = FakeAPI(labels=["RDV-SUCC"], sha="b" * 40)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            with mock.patch.dict(os.environ, PR_NUMBER="100", EVENT_SHA="a" * 40,
                                 EVENT_UPDATED_AT=EVENT_TIME, GITHUB_OUTPUT=str(output)), \
                    mock.patch.object(module, "AtomGitAPI", return_value=api):
                module.main()
            self.assertEqual(output.read_text(encoding="utf-8"), "result=stale_event\n")
        self.assertFalse([c for c in api.calls if c[0] == "DELETE"])

    def test_invalid_versions_never_delete(self):
        for bad in (None, "", "bad", "2026-10-28T02:00:00"):
            with self.subTest(bad=bad):
                api = FakeAPI(labels=["RDV-SUCC"], updated_at=bad)
                with self.assertRaises(ValueError):
                    load().remove(api, "100", EVENT_TIME)
                self.assertFalse([c for c in api.calls if c[0] == "DELETE"])
                api = FakeAPI(labels=["RDV-SUCC"])
                with self.assertRaises(ValueError):
                    load().remove(api, "100", bad)
                self.assertFalse([c for c in api.calls if c[0] == "DELETE"])

    def test_rejects_bad_pr_number(self):
        api = FakeAPI()
        for bad in ("", "0", "-1", "abc", "1\n2", "１０"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                load().remove(api, bad, EVENT_TIME)

    def test_rejects_invalid_pr_response(self):
        class Broken(FakeAPI):
            def request(self, method, path, body=None, encoding="form"):
                return {"state": "opened"}          # 没有 labels
        with self.assertRaises(ValueError):
            load().remove(Broken(), "100", EVENT_TIME)


if __name__ == "__main__":
    unittest.main()
