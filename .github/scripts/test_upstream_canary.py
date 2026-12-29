"""Unit tests for upstream canary discovery, source anchors, and markdown formatting."""
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import urllib.error
import yaml

from _test_helpers import REPO, load_module

canary = load_module("upstream-canary.py")
CANARY_WORKFLOW = REPO / ".github/workflows/UPSTREAM-CANARY.yml"


class UpstreamCanaryFormatTests(unittest.TestCase):
    def test_discovers_all_zwrt_adapted_plugins_including_dash(self):
        adapted = dict(canary.discover_adapted_plugins(REPO))
        for key in (
            "zwrt",
            "zwrt-dash",
            "zwrt-ota",
            "zwrt-fancontrol",
            "zwrt-turboacc",
            "zwrt-wizard",
            "zwrt-behav",
            "zwrt-files",
            "zwrt-pbr",
            "zwrt-ai",
            "zwrt-store",
            "zwrt-fix",
            "openclash",
            "zwrt-fm350",
        ):
            self.assertIn(key, adapted)
            self.assertIn("AP3000M", adapted[key])

    def test_ap3000m_canary_checks_source_anchors(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        fake_sys = MagicMock()

        def fake_fetch(url, timeout=60):
            if url.endswith("/include/rust-values.mk"):
                return b"RUST_VERSION:=1.99.1\n"
            if url.endswith("/tools/rust/Makefile"):
                return b"include $(TOPDIR)/rules.mk\n$(eval $(call HostBuild))\n"
            return b"fixture"

        with patch.object(canary.wifi_mod, "patch_generator") as mock_wifi, \
             patch.object(canary, "load_module", return_value=fake_sys), \
             patch.object(canary.repack_mod, "patch_single_device_imagebuilder") as mock_ib, \
             patch.object(canary, "fetch_bytes", side_effect=fake_fetch):
            locked, head = canary.check_source_anchors(
                "AP3000M", "immortalwrt/immortalwrt", "master",
                "AP3000M", {"AP3000M": {"commit": "a" * 40}}, head_sha="b" * 40,
                profile=profile, repo=REPO,
            )
            self.assertEqual(locked, "a" * 40)
            self.assertEqual(head, "b" * 40)
            mock_wifi.assert_called_once()
            fake_sys.patch_config_generate.assert_called_once()
            fake_sys.patch_dhcp_conf.assert_called_once()
            mock_ib.assert_called_once()

    def test_core_rust_anchors_rejected_when_malformed_and_packages_feed_allows_removed_lang_rust(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        fake_sys = MagicMock()

        def bad_core_rust_fetch(url, timeout=60):
            if url.endswith("/include/rust-values.mk"):
                return b"# broken rust-values without version\n"
            return b"fixture"

        with patch.object(canary.wifi_mod, "patch_generator"), \
             patch.object(canary, "load_module", return_value=fake_sys), \
             patch.object(canary.repack_mod, "patch_single_device_imagebuilder"), \
             patch.object(canary, "fetch_bytes", side_effect=bad_core_rust_fetch):
            with self.assertRaisesRegex(ValueError, "RUST_VERSION"):
                canary.check_source_anchors(
                    "AP3000M", "immortalwrt/immortalwrt", "master",
                    "AP3000M", {"AP3000M": {"commit": "a" * 40}}, head_sha="b" * 40,
                    profile=profile, repo=REPO,
                )

        locks = {
            "AP3000M": {
                "branch": "master",
                "feeds": {
                    "packages": {
                        "url": "https://github.com/immortalwrt/packages.git",
                        "commit": "c" * 40,
                    }
                },
            }
        }

        def packages_without_rust(url, timeout=60):
            if url.endswith("/lang/python/python3/Makefile"):
                return b"HOST_CONFIGURE_ARGS += --enable-optimizations\n"
            if url.endswith("/lang/rust/Makefile"):
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            raise AssertionError(f"unexpected URL: {url}")

        with patch.object(canary, "resolve_branch_head", return_value="d" * 40), \
             patch.object(canary, "fetch_bytes", side_effect=packages_without_rust):
            slug, locked_sha, head_sha = canary.check_packages_feed_anchors(locks, require_rust=False)
            self.assertEqual(slug, "immortalwrt/packages")
            self.assertEqual(locked_sha, "c" * 40)
            self.assertEqual(head_sha, "d" * 40)
            with self.assertRaises(urllib.error.HTTPError):
                canary.check_packages_feed_anchors(locks, require_rust=True)

        def legacy_source_fetch(url, timeout=60):
            if url.endswith("/include/rust-values.mk"):
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return b"fixture"

        meta = {}
        with patch.object(canary.wifi_mod, "patch_generator"), \
             patch.object(canary, "load_module", return_value=fake_sys), \
             patch.object(canary.repack_mod, "patch_single_device_imagebuilder"), \
             patch.object(canary, "fetch_bytes", side_effect=legacy_source_fetch):
            canary.check_source_anchors(
                "AP3000M", "immortalwrt/immortalwrt", "master",
                "AP3000M", {"AP3000M": {"commit": "a" * 40}}, head_sha="b" * 40,
                profile=profile, repo=REPO, meta=meta,
            )
            self.assertIs(meta["core_rust"], False)

    @unittest.skipUnless(os.name != "nt", "POSIX shell execution required")
    def test_canary_workflow_skips_issue_sync_when_repo_issues_disabled(self):
        workflow = yaml.safe_load(CANARY_WORKFLOW.read_text(encoding="utf-8"))
        step = next(
            s for s in workflow["jobs"]["canary"]["steps"]
            if s.get("name") == "Sync deduplicated upstream drift issue"
        )
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            bin_dir = ws / "bin"
            bin_dir.mkdir()
            calls_log = ws / "gh-calls.log"
            (ws / "canary-report.json").write_text('{"all_ok": false}\n', encoding="utf-8")
            (ws / "canary-report.md").write_text("# drift\n", encoding="utf-8")
            gh_stub = bin_dir / "gh"
            gh_stub.write_text(
                f"""#!/bin/sh
echo "$*" >> "{calls_log}"
if [ "$1" = "api" ]; then
    echo "false"
    exit 0
fi
echo "the 'owner/repo' repository has disabled issues" >&2
exit 1
""",
                encoding="utf-8",
            )
            gh_stub.chmod(gh_stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            env = dict(
                os.environ,
                PATH=f"{bin_dir}:{os.environ.get('PATH', '')}",
                GITHUB_REPOSITORY="owner/repo",
                GH_TOKEN="dummy",
            )
            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", step["run"]],
                cwd=ws,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            logged = calls_log.read_text(encoding="utf-8") if calls_log.exists() else ""
            self.assertNotIn("issue ", logged)

            # When Issues are enabled, drift must still create an issue as before.
            calls_log.unlink(missing_ok=True)
            gh_stub.write_text(
                f"""#!/bin/sh
echo "$*" >> "{calls_log}"
if [ "$1" = "api" ]; then
    echo "true"
    exit 0
fi
if [ "$1" = "issue" ] && [ "$2" = "list" ]; then
    echo "[]"
    exit 0
fi
if [ "$1" = "issue" ] && [ "$2" = "create" ]; then
    exit 0
fi
exit 1
""",
                encoding="utf-8",
            )
            proc2 = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", step["run"]],
                cwd=ws,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc2.returncode, 0, proc2.stderr + proc2.stdout)
            logged2 = calls_log.read_text(encoding="utf-8")
            self.assertIn("issue list", logged2)
            self.assertIn("issue create", logged2)

    def test_markdown_summary_distinguishes_clean_and_drifted_items(self):
        clean = {
            "schema": 1,
            "all_ok": True,
            "results": [
                {"category": "plugin", "target": "fm350 (AP3000M)", "locked": "3a101af3620e",
                 "latest": "a78e780cc6b9", "ok": True, "detail": "分支 main 适配校验通过"}
            ],
        }
        md_ok = canary.format_markdown(clean)
        self.assertIn("已覆盖的上游适配预检全部通过", md_ok)
        self.assertIn("✅ 通过", md_ok)

        drifted = {
            "schema": 1,
            "all_ok": False,
            "results": [
                {"category": "plugin", "target": "fancontrol (AP3000M)", "locked": "f931c4681f7c",
                 "latest": "HEAD", "ok": False, "detail": "auto 模式将自动回退锁版本；原因: anchor|changed"}
            ],
        }
        md_bad = canary.format_markdown(drifted)
        self.assertIn("PLUGIN_MODE=auto", md_bad)
        self.assertIn("⚠️ 漂移", md_bad)
        self.assertIn("anchor\\|changed", md_bad)


if __name__ == "__main__":
    unittest.main()
