"""Fast offline contract tests for OpenWRT-CI integration with AA9skillz-BN/luci-app-zwrt-ota."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_ota_device_build")
repack = load_module("ap3000m-repack.py", "zwrt_ota_repack")


class ZwrtOtaIntegrationTests(unittest.TestCase):
    def test_packages_lock_and_profile_wire_standalone_zwrt_ota_plugin(self):
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-ota", locks)
        entry = locks["zwrt-ota"]
        self.assertEqual(entry["url"], "https://github.com/AA9skillz-BN/luci-app-zwrt-ota.git")
        self.assertRegex(entry["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(entry["directory"], "luci-app-zwrt-ota")
        self.assertEqual(entry["replaces"], ["luci-app-zwrt-ota"])

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-ota", profile["packages"])
        self.assertIn("luci-app-zwrt-ota", profile["required_packages"])
        self.assertNotIn("luci-app-ap3000m-ota", profile["required_packages"])

        config = (REPO / "Config/AP3000M.txt").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-ota=y", config)
        self.assertNotIn("CONFIG_PACKAGE_luci-app-ap3000m-ota=y", config)

    def test_ap3000m_ota_env_preserves_compatible_channel_defaults(self):
        env_text = (REPO / "Scripts/AP3000M/zwrt-ota.env").read_text(encoding="utf-8")
        self.assertIn('ZWRT_OTA_REPO="AA9skillz-BN/OpenWRT-CI"', env_text)
        self.assertIn('ZWRT_OTA_TAG_PREFIX="AP3000M-immortalwrt-master-"', env_text)
        self.assertIn('ZWRT_OTA_ASSET_MATCH="airpi_ap3000m"', env_text)
        self.assertIn('ZWRT_OTA_BUILD_TAG_FILE="/etc/ap3000m-build.tag"', env_text)
        self.assertIn('ZWRT_OTA_MODEL="ap3000m"', env_text)

    def test_plugin_validator_accepts_complete_package_and_rejects_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            pkg = tree / "package/luci-app-zwrt-ota"
            required = (
                "Makefile",
                "root/usr/sbin/zwrt-ota",
                "root/usr/share/zwrt-ota/runtime-abi",
                "root/etc/config/zwrt_ota",
                "root/etc/init.d/zwrt-ota-boot",
                "root/etc/uci-defaults/99-zwrt-ota",
                "root/lib/upgrade/keep.d/luci-app-zwrt-ota",
                "root/lib/upgrade/zwrt-openclash-backup.sh",
                "root/usr/share/luci/menu.d/luci-app-zwrt-ota.json",
                "root/usr/share/rpcd/acl.d/luci-app-zwrt-ota.json",
                "root/usr/share/rpcd/ucode/zwrt-ota.uc",
                "htdocs/luci-static/resources/view/zwrt-ota/overview.js",
                "htdocs/luci-static/resources/view/zwrt-ota/overview.css",
            )
            for rel in required:
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")
            build.default_plugin_validator(REPO, "AP3000M", "zwrt-ota", tree)

            (pkg / "root/usr/share/rpcd/ucode/zwrt-ota.uc").unlink()
            with self.assertRaisesRegex(build.PluginIncompatible, "zwrt-ota.uc"):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt-ota", tree)

    def test_dashboard_and_toolbox_target_zwrt_ota_with_legacy_fallback(self):
        dash_uc = (
            REPO / "Scripts/AP3000M/luci-app-ap3000m-dash/root/usr/share/rpcd/ucode/ap3000m-dash.uc"
        ).read_text(encoding="utf-8")
        dash_js = (
            REPO / "Scripts/AP3000M/luci-app-ap3000m-dash/htdocs/luci-static/resources/view/ap3000m-dash/overview.js"
        ).read_text(encoding="utf-8")
        self.assertIn("luci-app-zwrt-ota.json", dash_uc)
        self.assertIn("admin/system/zwrt-ota", dash_uc)
        self.assertIn("caps.ota_path", dash_js)

        toolbox = (REPO / "Scripts/AP3000M/toolbox/ap3000m").read_text(encoding="utf-8")
        self.assertIn("/usr/sbin/zwrt-ota", toolbox)

    def test_fast_repack_stages_external_zwrt_ota_and_auto_falls_back(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        ota_items = [
            item for item in profile["required_files"]
            if item.get("build_source", "").startswith(repack.ZWRT_OTA_BUILD_PREFIX)
        ]
        self.assertEqual(len(ota_items), 12)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            remote = root / "remote-zwrt-ota"
            remote.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-C", str(remote), *args],
                    text=True,
                ).strip()

            git("init", "-q", "--initial-branch=main")
            (remote / "Makefile").write_text("PKG_NAME:=luci-app-zwrt-ota\n", encoding="utf-8")
            for item in ota_items:
                rel = item["build_source"].removeprefix(repack.ZWRT_OTA_BUILD_PREFIX)
                p = remote / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"v1:{rel}\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v1")
            sha_v1 = git("rev-parse", "HEAD")

            (remote / "root/usr/sbin/zwrt-ota").write_text("#!/bin/sh\necho v2\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v2")
            sha_v2 = git("rev-parse", "HEAD")

            fake_repo = root / "repo"
            (fake_repo / "Profiles").mkdir(parents=True)
            (fake_repo / "Profiles/AP3000M.json").write_text(json.dumps(profile), encoding="utf-8")
            (fake_repo / "Profiles/packages.lock.json").write_text(
                json.dumps({
                    "zwrt-ota": {
                        "url": remote.as_uri(),
                        "commit": sha_v1,
                        "directory": "luci-app-zwrt-ota",
                        "replaces": ["luci-app-zwrt-ota"],
                    }
                }),
                encoding="utf-8",
            )

            ov_base = root / "ov-base"
            ov_base.mkdir()
            self.assertEqual(repack.stage_external_zwrt_ota(fake_repo, ov_base, mode="base")["files"], [])

            ov_latest = root / "ov-latest"
            ov_latest.mkdir()
            info_latest = repack.stage_external_zwrt_ota(fake_repo, ov_latest, mode="latest")
            self.assertEqual(info_latest["commit"], sha_v2)
            self.assertEqual(len(info_latest["files"]), 12)
            self.assertEqual((ov_latest / "usr/sbin/zwrt-ota").read_text(encoding="utf-8"), "#!/bin/sh\necho v2\n")
            compat = ov_latest / "usr/sbin/ap3000m-ota"
            self.assertTrue(compat.is_symlink() or compat.is_file())
            if os.name != "nt":
                self.assertTrue((ov_latest / "usr/sbin/zwrt-ota").stat().st_mode & 0o111)

            (remote / "root/usr/share/rpcd/ucode/zwrt-ota.uc").unlink()
            git("add", "-A")
            git("commit", "-qm", "v3-broken")
            ov_auto = root / "ov-auto"
            ov_auto.mkdir()
            info_auto = repack.stage_external_zwrt_ota(fake_repo, ov_auto, mode="auto")
            self.assertTrue(info_auto["fallback"])
            self.assertEqual(info_auto["commit"], sha_v1)
            self.assertEqual(info_auto["mode"], "locked")


if __name__ == "__main__":
    unittest.main()
