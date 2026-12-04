"""Unit tests for refreshing Profiles/*.lock.json from verified green build evidence."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("refresh_locks", REPO / ".github/scripts/refresh-locks.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

OLD_SHA = "1" * 40
NEW_SHA = "a" * 40
FEED_SHA = "b" * 40
FEED2_SHA = "d" * 40
PKG_SHA = "c" * 40


class RefreshLocksTests(unittest.TestCase):
    def _fixture(self, root):
        profiles = root / "Profiles"
        reports = root / "reports"
        profiles.mkdir()
        reports.mkdir()
        (profiles / "sources.lock.json").write_text(json.dumps({
            "AP3000M": {
                "url": "https://github.com/immortalwrt/immortalwrt.git",
                "branch": "master",
                "commit": OLD_SHA,
                "feeds": {"packages": {"url": "https://github.com/immortalwrt/packages.git", "commit": OLD_SHA}},
            },
            "OTHER-BOARD": {
                "url": "https://github.com/example/other.git",
                "branch": "main",
                "commit": OLD_SHA,
                "feeds": {},
            },
        }, indent=2) + "\n", encoding="utf-8")
        (profiles / "packages.lock.json").write_text(json.dumps({
            "fm350": {
                "url": "https://github.com/LianXia233/luci-app-fm350.git",
                "commit": OLD_SHA,
                "directory": "luci-app-fm350",
                "replaces": ["luci-app-fm350"],
            },
            "other-plugin": {
                "url": "https://github.com/example/other-plugin.git",
                "commit": OLD_SHA,
                "directory": "other-plugin",
                "replaces": ["other-plugin"],
            },
        }, indent=2) + "\n", encoding="utf-8")
        return profiles, reports

    def test_refreshes_matching_profile_feeds_and_packages_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles, reports = self._fixture(root)
            (reports / "source-lock.json").write_text(json.dumps({
                "AP3000M": {
                    "url": "https://github.com/immortalwrt/immortalwrt.git",
                    "branch": "master",
                    "commit": NEW_SHA,
                    "feeds": {
                        "packages": {"url": "https://github.com/immortalwrt/packages.git", "commit": FEED_SHA},
                        "luci": {"url": "https://github.com/immortalwrt/luci.git", "commit": FEED2_SHA},
                        "video": {"url": "https://github.com/openwrt/video.git", "commit": FEED2_SHA},
                    },
                }
            }), encoding="utf-8")
            (reports / "packages.lock.json").write_text(json.dumps({
                "fm350": {
                    "url": "https://github.com/LianXia233/luci-app-fm350.git",
                    "commit": PKG_SHA,
                }
            }), encoding="utf-8")

            changes = mod.refresh(root, reports)
            self.assertEqual(len(changes), 4)
            sources = json.loads((profiles / "sources.lock.json").read_text(encoding="utf-8"))
            packages = json.loads((profiles / "packages.lock.json").read_text(encoding="utf-8"))
            self.assertEqual(sources["AP3000M"]["commit"], NEW_SHA)
            self.assertEqual(sources["AP3000M"]["feeds"]["packages"]["commit"], FEED_SHA)
            self.assertEqual(sources["AP3000M"]["feeds"]["luci"]["commit"], FEED2_SHA)
            self.assertNotIn("video", sources["AP3000M"]["feeds"])
            self.assertEqual(sources["OTHER-BOARD"]["commit"], OLD_SHA)
            self.assertEqual(packages["fm350"]["commit"], PKG_SHA)
            self.assertEqual(packages["fm350"]["directory"], "luci-app-fm350")
            self.assertEqual(packages["other-plugin"]["commit"], OLD_SHA)
            self.assertEqual(mod.refresh(root, reports), [])

            # Removing a feed from the green report removes it cleanly from the lock.
            (reports / "source-lock.json").write_text(json.dumps({
                "AP3000M": {
                    "url": "https://github.com/immortalwrt/immortalwrt.git",
                    "branch": "master",
                    "commit": NEW_SHA,
                    "feeds": {
                        "packages": {"url": "https://github.com/immortalwrt/packages.git", "commit": FEED_SHA},
                    },
                }
            }), encoding="utf-8")
            removed = mod.refresh(root, reports)
            self.assertEqual(removed, ["feed:AP3000M.luci removed"])
            sources = json.loads((profiles / "sources.lock.json").read_text(encoding="utf-8"))
            self.assertEqual(set(sources["AP3000M"]["feeds"]), {"packages"})

    def test_rejects_mismatched_url_branch_or_invalid_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, reports = self._fixture(root)
            (reports / "source-lock.json").write_text(json.dumps({
                "AP3000M": {
                    "url": "https://github.com/immortalwrt/immortalwrt.git",
                    "branch": "openwrt-24.10",
                    "commit": NEW_SHA,
                    "feeds": {},
                }
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "branch mismatch"):
                mod.refresh(root, reports)
            (reports / "source-lock.json").unlink()

            (reports / "packages.lock.json").write_text(json.dumps({
                "fm350": {"url": "https://github.com/other/repo.git", "commit": PKG_SHA}
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "URL mismatch"):
                mod.refresh(root, reports)

            (reports / "packages.lock.json").write_text(json.dumps({
                "fm350": {"url": "https://github.com/LianXia233/luci-app-fm350.git", "commit": "not-a-sha"}
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid 40-char commit SHA"):
                mod.refresh(root, reports)

    def test_refreshes_openclash_core_lock_using_real_report_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles, reports = self._fixture(root)
            (profiles / "openclash-core.lock.json").write_text(json.dumps({
                "repository": "MetaCubeX/mihomo",
                "tag": "v1.19.34",
                "asset": "mihomo-linux-arm64-v1.19.34.gz",
                "size": 100,
                "sha256": "0" * 64,
            }, indent=2) + "\n", encoding="utf-8")
            (reports / "openclash-core.json").write_text(json.dumps({
                "repository": "MetaCubeX/mihomo",
                "tag": "v1.19.35",
                "asset": "mihomo-linux-arm64-v1.19.35.gz",
                "size": 200,
                "sha256": "f" * 64,
            }), encoding="utf-8")
            changes = mod.refresh(root, reports)
            self.assertEqual(changes, ["openclash-core v1.19.34 -> v1.19.35"])
            updated = json.loads((profiles / "openclash-core.lock.json").read_text(encoding="utf-8"))
            self.assertEqual((updated["tag"], updated["size"], updated["sha256"]), ("v1.19.35", 200, "f" * 64))
            self.assertEqual(mod.refresh(root, reports), [])

            (reports / "openclash-core.json").write_text(json.dumps({
                "repository": "other/repo",
                "tag": "v1.19.35",
                "asset": "mihomo-linux-arm64-v1.19.35.gz",
                "size": 200,
                "sha256": "f" * 64,
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "repository mismatch"):
                mod.refresh(root, reports)

    def test_refresh_workflow_opens_pr_and_uses_verified_run_selection(self):
        wf = (REPO / ".github/workflows/Refresh-Locks.yml").read_text(encoding="utf-8")
        self.assertIn("--from-run", wf)
        self.assertIn("pull-requests: write", wf)
        self.assertIn("gh pr create", wf)
        self.assertNotIn("git push origin HEAD:main", wf)

    def test_download_verified_run_reports_enforces_winning_attempt_and_steps(self):
        good_run = {
            "id": 999,
            "path": ".github/workflows/AP3000M.yml",
            "conclusion": "success",
            "run_attempt": 2,
            "head_sha": NEW_SHA,
        }
        artifact = {"id": 55, "name": "firmware-AP3000M-999-2", "digest": "sha256:" + "0" * 64}
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            def fake_unzip(_archive, extracted):
                up = extracted / "wrt/upload"
                up.mkdir(parents=True)
                (up / "source-lock.json").write_text("{}", encoding="utf-8")
            with patch.object(mod, "device_run", return_value=good_run), \
                 patch.object(mod, "artifact_for_run", return_value=(artifact, 2)) as art_fn, \
                 patch.object(mod, "require_steps") as steps_fn, \
                 patch.object(mod, "download_zip"), \
                 patch.object(mod, "unzip_firmware", side_effect=fake_unzip):
                reports_dir, attempt = mod.download_verified_run_reports("owner/repo", "999", dest)
            self.assertEqual(attempt, 2)
            self.assertTrue((reports_dir / "source-lock.json").is_file())
            art_fn.assert_called_once_with("owner/repo", good_run, "AP3000M", "firmware", only_attempt=2)
            steps_fn.assert_called_once()


if __name__ == "__main__":
    unittest.main()
