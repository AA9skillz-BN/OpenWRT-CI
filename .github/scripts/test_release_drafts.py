"""Draft cleanup and release retention must prove ownership, terminal failure and grace day."""
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import yaml

from _test_helpers import BASH, JQ, REPO as REPO_PATH, load_module, write_lf

cleanup = load_module("release-cleanup.py", "cleanup")
REPO = "owner/repo"
SHA = "a" * 40
NOW = datetime(2026, 10, 28, 12, tzinfo=timezone.utc)


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.release = {"id": 10, "draft": True, "tag_name": "AP3000M-build-123-1",
                        "created_at": "2020-01-01T00:00:00Z", "updated_at": "2026-10-27T11:00:00Z",
                        "body": f"<!-- firmware-model: ap3000m -->\n<!-- firmware-ci: repo={REPO} run=123 attempt=1 sha={SHA} tag=AP3000M-build-123-1 started=2026-10-27T10:00:00Z -->"}
        self.run = {"id": 123, "run_attempt": 1, "head_sha": SHA, "status": "completed",
                    "conclusion": "failure", "updated_at": "2026-10-27T11:00:00Z",
                    "head_repository": {"full_name": REPO}, "path": ".github/workflows/AP3000M.yml"}

    def test_owned_failed_draft_older_than_day_is_eligible(self):
        self.assertTrue(cleanup.stale_draft(self.release, REPO, self.run, NOW))
        for wf in ("FAST-REPACK.yml", "AP3000M-Fast-Repack.yml"):
            repack_run = dict(self.run, path=f".github/workflows/{wf}")
            self.assertTrue(cleanup.stale_draft(self.release, REPO, repack_run, NOW), wf)

    def test_release_cleanup_deletes_tags_when_pruning_published_releases(self):
        src = (Path(__file__).with_name("release-cleanup.py")).read_text(encoding="utf-8")
        self.assertIn('"--cleanup-tag"', src)

    def test_failed_recovery_promotion_draft_older_than_day_is_reclaimed(self):
        head_sha = "c" * 40
        promo_release = dict(
            self.release,
            tag_name="AP3000M-build-123-1",
            body=(f"<!-- firmware-model: ap3000m -->\n"
                  f"<!-- firmware-ci: repo={REPO} run=456 attempt=2 sha={head_sha} "
                  f"tag=AP3000M-build-123-1 started=2026-10-27T10:00:00Z -->"),
        )
        promo_run = dict(self.run, id=456, run_attempt=2, head_sha=head_sha,
                         path=".github/workflows/RELEASE-EXISTING.yml@refs/heads/main")
        self.assertTrue(cleanup.stale_draft(promo_release, REPO, promo_run, NOW))
        # A normal device workflow run 456-2 must never claim a draft tagged 123-1.
        self.assertFalse(cleanup.stale_draft(promo_release, REPO,
                                             dict(promo_run, path=".github/workflows/AP3000M.yml"), NOW))
        # Tag must still carry a valid build run/attempt suffix.
        bad_tag = dict(
            promo_release,
            tag_name="AP3000M-manual",
            body=promo_release["body"].replace("tag=AP3000M-build-123-1", "tag=AP3000M-manual"),
        )
        self.assertFalse(cleanup.stale_draft(bad_tag, REPO, promo_run, NOW))

    def test_commit_created_at_does_not_make_a_fresh_draft_stale(self):
        for field in ("marker", "release", "run"):
            release, run = copy.deepcopy(self.release), copy.deepcopy(self.run)
            if field == "marker":
                release["body"] = release["body"].replace("started=2026-10-27T10:00:00Z", "started=2026-10-28T11:00:00Z")
            elif field == "release":
                release["updated_at"] = "2026-10-28T11:00:00Z"
            else:
                run["updated_at"] = "2026-10-28T11:00:00Z"
            self.assertFalse(cleanup.stale_draft(release, REPO, run, NOW))

    def test_running_successful_wrong_attempt_source_or_workflow_is_preserved(self):
        for change in ({"status": "in_progress"}, {"conclusion": "success"}, {"run_attempt": 2},
                       {"id": 124}, {"head_sha": "b" * 40}, {"path": ".github/workflows/OTHER-WORKFLOW.yml"},
                       {"head_repository": {"full_name": "other/repo"}}, {"updated_at": "invalid"}):
            with self.subTest(change=change):
                self.assertFalse(cleanup.stale_draft(self.release, REPO, dict(self.run, **change), NOW))

    def test_manual_published_foreign_or_ambiguous_drafts_are_preserved(self):
        for change in ({"body": "manual draft"}, {"draft": False}, {"tag_name": "AP3000M-build-124-1"},
                       {"body": self.release["body"] * 2}, {"updated_at": "invalid"}):
            with self.subTest(change=change):
                self.assertFalse(cleanup.stale_draft(dict(self.release, **change), REPO, self.run, NOW))
        self.assertFalse(cleanup.stale_draft(self.release, "foreign/repo", self.run, NOW))

    def test_read_only_mode_and_run_api_failure_never_delete(self):
        with patch.object(cleanup, "api", return_value=self.run), patch.object(cleanup.subprocess, "run") as delete:
            cleanup.clean_drafts([self.release], REPO)
            delete.assert_not_called()
        with patch.object(cleanup, "api", side_effect=subprocess.CalledProcessError(1, "gh")), \
                patch.object(cleanup.subprocess, "run") as delete:
            cleanup.clean_drafts([self.release], REPO, True)
            delete.assert_not_called()

    def test_rereads_and_preserves_a_draft_that_was_published(self):
        with patch.object(cleanup, "stale_draft", side_effect=[True, False]), \
                patch.object(cleanup, "api", side_effect=[self.run, dict(self.release, draft=False), self.run]), \
                patch.object(cleanup.subprocess, "run") as delete:
            cleanup.clean_drafts([self.release], REPO, True)
            delete.assert_not_called()

    def test_apply_deletes_only_the_verified_release_id_without_its_tag(self):
        with patch.object(cleanup, "stale_draft", return_value=True), \
                patch.object(cleanup, "api", side_effect=[self.run, self.release, self.run]), \
                patch.object(cleanup.subprocess, "run") as delete:
            cleanup.clean_drafts([self.release], REPO, True)
            delete.assert_called_once_with(["gh", "api", "--method", "DELETE", "repos/owner/repo/releases/10"], check=True)


    @unittest.skipUnless(BASH and JQ, "bash and jq required")
    def test_publication_failure_cleanup_executes_only_for_its_own_unpublished_draft(self):
        for wf_name in ("DEVICE-CORE.yml", "SDK-IB-CORE.yml", "RELEASE-EXISTING.yml", "FAST-REPACK.yml"):
            workflow = yaml.safe_load((REPO_PATH / ".github/workflows" / wf_name).read_text(encoding="utf-8"))
            steps = workflow["jobs"]["publish"]["steps"]
            mark = next(step for step in steps if step["name"] == "Mark pipeline draft ownership")
            self.assertIn('"$GITHUB_SHA"', mark["run"], wf_name)
            script = next(step for step in steps if step["name"] == "Remove this run's failed draft")
            self.assertIn("failure()", script["if"])
            self.assertIn("cancelled()", script["if"])
            for case in ("owned", "manual", "other-attempt", "published", "published-during-check", "ambiguous"):
                with self.subTest(workflow=wf_name, case=case), tempfile.TemporaryDirectory() as directory:
                    draft = copy.deepcopy(self.release)
                    if wf_name == "RELEASE-EXISTING.yml":
                        draft["tag_name"] = "AP3000M-build-99-1"
                        draft["body"] = draft["body"].replace("tag=AP3000M-build-123-1", "tag=AP3000M-build-99-1")
                    if case == "manual":
                        draft["body"] = "manual"
                    elif case == "other-attempt":
                        draft["body"] = draft["body"].replace("attempt=1", "attempt=2")
                    elif case == "published":
                        draft["draft"] = False
                    pages = [[draft, draft] if case == "ambiguous" else [draft]]
                    current = dict(draft, draft=False) if case == "published-during-check" else draft
                    path = write_lf(Path(directory) / "test.sh", '''
set -eu
jq() { "$OTA_TEST_JQ" "$@"; }
gh() {
    case "$*" in
        *'--method DELETE'*) printf '%s' "$*" > deleted;;
        *'--paginate --slurp'*) printf '%s' "$PAGES";;
        *) printf '%s' "$DETAIL";;
    esac
}
''' + script["run"])
                    env = dict(os.environ, GITHUB_REPOSITORY=REPO, GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1",
                               GITHUB_SHA=SHA, BUILD_SHA="b" * 40, RELEASE_TAG=draft["tag_name"],
                               OTA_TEST_JQ=Path(JQ).as_posix(), PAGES=json.dumps(pages), DETAIL=json.dumps(current))
                    result = subprocess.run([BASH, path.as_posix()], cwd=directory, env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    deleted = Path(directory) / "deleted"
                    self.assertEqual(deleted.exists(), case == "owned")
                    if deleted.exists():
                        self.assertEqual(deleted.read_text(), "api --method DELETE repos/owner/repo/releases/10")


class ReleaseRetentionTests(unittest.TestCase):
    def test_previews_cannot_evict_stable_and_other_devices_are_untouched(self):
        releases = [{"id": i, "tag_name": f"AP3000M-build-{i}", "published_at": str(i),
                     "draft": False, "prerelease": False} for i in range(1, 5)]
        releases += [{"id": i, "tag_name": f"preview-AP3000M-build-{i}", "published_at": str(i),
                      "draft": False, "prerelease": True} for i in range(5, 9)]
        releases += [{"id": 99, "tag_name": "OTHER-MODEL-build", "draft": False}]
        plan = cleanup.plan(releases)
        self.assertEqual([(channel, r["id"]) for _, channel, delete, r in plan if delete],
                         [("stable", 1), ("preview", 5)])
        self.assertEqual(len(plan), 8)

    def test_drafts_and_unknown_markers_are_preserved(self):
        self.assertEqual(cleanup.plan([{"draft": True}]), [])
        self.assertIsNone(cleanup.model_of({"tag_name": "AP3000M-test", "body": "<!-- firmware-model: other -->"}))
        with self.assertRaises(ValueError):
            cleanup.plan([], keep=0)


if __name__ == "__main__":
    unittest.main()
