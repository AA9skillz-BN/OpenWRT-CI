"""Unit tests for refreshing Profiles/*.lock.json from verified green build evidence."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import yaml

from _test_helpers import REPO, load_module

mod = load_module("refresh-locks.py")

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
        wf_text = (REPO / ".github/workflows/Refresh-Locks.yml").read_text(encoding="utf-8")
        self.assertIn("--from-run", wf_text)
        self.assertIn("pull-requests: write", wf_text)
        self.assertIn("gh pr create", wf_text)
        self.assertNotIn("git push origin HEAD:main", wf_text)
        wf = yaml.safe_load(wf_text)
        # Note: PyYAML parses unquoted YAML key `on:` as boolean True.
        triggers = wf.get("on", wf.get(True))
        self.assertIn("workflow_run", triggers)
        self.assertEqual(triggers["workflow_run"]["workflows"], ["AP3000M"])
        self.assertEqual(triggers["workflow_run"]["types"], ["completed"])
        self.assertEqual(triggers["workflow_run"]["branches"], ["main"])
        self.assertIn("conclusion == 'success'", wf["jobs"]["refresh"]["if"])

    def test_skip_mismatched_source_flag_skips_cleanly_while_default_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles, reports = self._fixture(root)
            (reports / "source-lock.json").write_text(json.dumps({
                "AP3000M": {
                    "url": "https://github.com/openwrt/openwrt.git",
                    "branch": "main",
                    "commit": NEW_SHA,
                    "feeds": {},
                }
            }), encoding="utf-8")
            strict = subprocess.run(
                [sys.executable, str(REPO / ".github/scripts/refresh-locks.py"),
                 "--repo", str(root), "--reports", str(reports)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(strict.returncode, 0)
            skipped = subprocess.run(
                [sys.executable, str(REPO / ".github/scripts/refresh-locks.py"),
                 "--repo", str(root), "--reports", str(reports), "--skip-mismatched-source"],
                capture_output=True, text=True,
            )
            self.assertEqual(skipped.returncode, 0, skipped.stderr + skipped.stdout)
            self.assertIn("::notice::", skipped.stdout)
            sources = json.loads((profiles / "sources.lock.json").read_text(encoding="utf-8"))
            self.assertEqual(sources["AP3000M"]["commit"], OLD_SHA)

    @unittest.skipUnless(os.name != "nt", "POSIX shell execution required")
    def test_refresh_workflow_publish_gate_skips_build_only_and_test_runs(self):
        wf = yaml.safe_load((REPO / ".github/workflows/Refresh-Locks.yml").read_text(encoding="utf-8"))
        gate = next(s for s in wf["jobs"]["refresh"]["steps"] if s.get("id") == "resolve-run")
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            fake_bin = ws / "bin"
            fake_bin.mkdir()
            gh_stub = fake_bin / "gh"
            gh_stub.write_text(
                '#!/bin/sh\n'
                'echo \'{"jobs":[{"name":"AP3000M / Publish verified device artifact","conclusion":"skipped"}]}\'\n',
                encoding="utf-8",
            )
            gh_stub.chmod(0o755)
            out_file = ws / "gh_output.txt"
            out_file.write_text("", encoding="utf-8")
            env = dict(
                os.environ,
                PATH=f"{fake_bin}:{os.environ.get('PATH', '')}",
                GITHUB_OUTPUT=str(out_file),
                GITHUB_REPOSITORY="owner/repo",
                EVENT_NAME="workflow_run",
                WORKFLOW_RUN_ID="52552093134",
                INPUT_RUN_ID="",
            )
            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", gate["run"]],
                cwd=ws, env=env, capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("should_run=false", out_file.read_text(encoding="utf-8"))
            self.assertIn("::notice::", proc.stdout)

    @unittest.skipUnless(os.name != "nt", "POSIX shell execution required")
    def test_refresh_workflow_updates_existing_pr_branch_from_shallow_checkout(self):
        wf = yaml.safe_load((REPO / ".github/workflows/Refresh-Locks.yml").read_text(encoding="utf-8"))
        pr_step = next(s for s in wf["jobs"]["refresh"]["steps"] if s.get("name") == "Open or update refresh-locks Pull Request")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = root / "remote.git"
            seed = root / "seed"
            work = root / "work"
            fake_bin = root / "bin"
            fake_bin.mkdir()
            gh_stub = fake_bin / "gh"
            gh_stub.write_text("#!/bin/sh\nif [ \"$1\" = \"pr\" ] && [ \"$2\" = \"list\" ]; then echo 42; fi\n", encoding="utf-8")
            gh_stub.chmod(0o755)

            subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)], check=True, capture_output=True)
            subprocess.run(["git", "clone", str(remote), str(seed)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(seed), "config", "user.name", "test"], check=True)
            subprocess.run(["git", "-C", str(seed), "config", "user.email", "test@example.test"], check=True)
            (seed / "Profiles").mkdir()
            for fname in ("sources.lock.json", "packages.lock.json", "openclash-core.lock.json"):
                (seed / "Profiles" / fname).write_text('{"v": 1}\n', encoding="utf-8")
            subprocess.run(["git", "-C", str(seed), "add", "Profiles"], check=True)
            subprocess.run(["git", "-C", str(seed), "commit", "-m", "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(seed), "push", "-u", "origin", "main"], check=True, capture_output=True)
            # Case 1: brand-new remote PR branch from shallow single-branch main checkout.
            work_new = root / "work-new"
            subprocess.run(
                ["git", "clone", "--depth=1", "--single-branch", "--branch", "main", f"file://{remote}", str(work_new)],
                check=True, capture_output=True,
            )
            (work_new / "Profiles/sources.lock.json").write_text('{"v": 2}\n', encoding="utf-8")
            env = dict(
                os.environ,
                PATH=f"{fake_bin}:{os.environ.get('PATH', '')}",
                GITHUB_REPOSITORY="owner/repo",
                RUN_ID="52552093134",
            )
            proc1 = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", pr_step["run"]],
                cwd=work_new, env=env, capture_output=True, text=True,
            )
            self.assertEqual(proc1.returncode, 0, proc1.stderr + proc1.stdout)

            # Case 2: updating the already-existing remote PR branch from a fresh shallow checkout.
            subprocess.run(
                ["git", "clone", "--depth=1", "--single-branch", "--branch", "main", f"file://{remote}", str(work)],
                check=True, capture_output=True,
            )
            (work / "Profiles/sources.lock.json").write_text('{"v": 3}\n', encoding="utf-8")
            env["RUN_ID"] = "52552093135"
            proc2 = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", pr_step["run"]],
                cwd=work, env=env, capture_output=True, text=True,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stderr + proc2.stdout)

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
