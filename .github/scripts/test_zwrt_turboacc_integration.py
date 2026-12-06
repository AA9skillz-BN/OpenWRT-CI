"""Fast offline contract tests for OpenWRT-CI integration with AA9skillz-BN/luci-app-zwrt-turboacc."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_turboacc_device_build")
repack = load_module("ap3000m-repack.py", "zwrt_turboacc_repack")


class ZwrtTurboaccIntegrationTests(unittest.TestCase):
    def test_packages_lock_and_profile_wire_standalone_zwrt_turboacc_plugin(self):
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-turboacc", locks)
        self.assertNotIn("turboacc", locks)
        entry = locks["zwrt-turboacc"]
        self.assertEqual(entry["url"], "https://github.com/AA9skillz-BN/luci-app-zwrt-turboacc.git")
        self.assertRegex(entry["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(entry["directory"], "luci-app-zwrt-turboacc")
        self.assertIn("luci-app-zwrt-turboacc", entry["replaces"])
        self.assertIn("luci-app-turboacc", entry["replaces"])

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-turboacc", profile["packages"])
        self.assertNotIn("turboacc", profile["packages"])
        self.assertIn("luci-app-zwrt-turboacc", profile["required_packages"])
        self.assertNotIn("luci-app-turboacc", profile["required_packages"])
        self.assertNotIn("luci-i18n-turboacc-zh-cn", profile["required_packages"])

        config = (REPO / "Config/AP3000M.txt").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-turboacc=y", config)
        self.assertNotIn("CONFIG_PACKAGE_luci-app-turboacc=y", config)
        self.assertNotIn("CONFIG_PACKAGE_luci-i18n-turboacc-zh-cn=y", config)

        # Retired monkey-patcher must not exist or be invoked by private.sh.
        self.assertFalse((REPO / ".github/scripts/ap3000m-turboacc.py").exists())
        self.assertFalse((REPO / "Scripts/AP3000M/turboacc").exists())
        private_sh = (REPO / "Scripts/AP3000M/private.sh").read_text(encoding="utf-8")
        self.assertNotIn("ap3000m-turboacc.py", private_sh)

    def test_plugin_validator_accepts_complete_package_and_rejects_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            pkg = tree / "package/luci-app-zwrt-turboacc"
            required = (
                "Makefile",
                "root/etc/config/turboacc",
                "root/etc/init.d/turboacc",
                "root/etc/uci-defaults/90-zwrt-turboacc",
                "root/lib/upgrade/keep.d/luci-app-zwrt-turboacc",
                "root/usr/share/luci/menu.d/luci-app-zwrt-turboacc.json",
                "root/usr/share/rpcd/acl.d/luci-app-zwrt-turboacc.json",
                "root/usr/share/rpcd/ucode/zwrt-turboacc.uc",
                "root/usr/share/ucitrack/luci-app-zwrt-turboacc.json",
                "root/usr/share/ucode/zwrt_turboacc/core.uc",
                "root/usr/share/ucode/zwrt_turboacc/main.uc",
                "htdocs/luci-static/resources/view/zwrt-turboacc/overview.js",
                "htdocs/luci-static/resources/view/zwrt-turboacc/overview.css",
            )
            for rel in required:
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")
            build.default_plugin_validator(REPO, "AP3000M", "zwrt-turboacc", tree)

            (pkg / "root/usr/share/ucode/zwrt_turboacc/core.uc").unlink()
            with self.assertRaisesRegex(build.PluginIncompatible, "core.uc"):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt-turboacc", tree)

    def test_dashboard_targets_zwrt_turboacc_with_legacy_fallback(self):
        dash_uc = (
            REPO / "Scripts/AP3000M/luci-app-ap3000m-dash/root/usr/share/rpcd/ucode/ap3000m-dash.uc"
        ).read_text(encoding="utf-8")
        dash_js = (
            REPO / "Scripts/AP3000M/luci-app-ap3000m-dash/htdocs/luci-static/resources/view/ap3000m-dash/overview.js"
        ).read_text(encoding="utf-8")
        self.assertIn("luci-app-zwrt-turboacc.json", dash_uc)
        self.assertIn("admin/network/zwrt-turboacc", dash_uc)
        self.assertIn("caps.turboacc_path", dash_js)

    def test_fast_repack_stages_external_zwrt_turboacc_and_auto_falls_back(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        ta_items = [
            item for item in profile["required_files"]
            if item.get("build_source", "").startswith(repack.ZWRT_TURBOACC_BUILD_PREFIX)
        ]
        self.assertEqual(len(ta_items), 12)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            remote = root / "remote-zwrt-turboacc"
            remote.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-C", str(remote), *args],
                    text=True,
                ).strip()

            git("init", "-q", "--initial-branch=main")
            (remote / "Makefile").write_text("PKG_NAME:=luci-app-zwrt-turboacc\n", encoding="utf-8")
            for item in ta_items:
                rel = item["build_source"].removeprefix(repack.ZWRT_TURBOACC_BUILD_PREFIX)
                p = remote / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"v1:{rel}\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v1")
            sha_v1 = git("rev-parse", "HEAD")

            (remote / "root/usr/share/ucode/zwrt_turboacc/core.uc").write_text("// v2\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v2")
            sha_v2 = git("rev-parse", "HEAD")

            fake_repo = root / "repo"
            (fake_repo / "Profiles").mkdir(parents=True)
            (fake_repo / "Profiles/AP3000M.json").write_text(json.dumps(profile), encoding="utf-8")
            (fake_repo / "Profiles/packages.lock.json").write_text(
                json.dumps({
                    "zwrt-turboacc": {
                        "url": remote.as_uri(),
                        "commit": sha_v1,
                        "directory": "luci-app-zwrt-turboacc",
                        "replaces": ["luci-app-zwrt-turboacc", "luci-app-turboacc"],
                    }
                }),
                encoding="utf-8",
            )

            ov_base = root / "ov-base"
            ov_base.mkdir()
            self.assertEqual(repack.stage_external_zwrt_turboacc(fake_repo, ov_base, mode="base")["files"], [])

            ov_latest = root / "ov-latest"
            ov_latest.mkdir()
            info_latest = repack.stage_external_zwrt_turboacc(fake_repo, ov_latest, mode="latest")
            self.assertEqual(info_latest["commit"], sha_v2)
            self.assertEqual(len(info_latest["files"]), 12)
            self.assertEqual(
                (ov_latest / "usr/share/ucode/zwrt_turboacc/core.uc").read_text(encoding="utf-8"),
                "// v2\n",
            )
            if os.name != "nt":
                self.assertTrue((ov_latest / "etc/init.d/turboacc").stat().st_mode & 0o111)
                self.assertTrue((ov_latest / "usr/share/ucode/zwrt_turboacc/main.uc").stat().st_mode & 0o111)

            (remote / "root/usr/share/ucode/zwrt_turboacc/core.uc").unlink()
            git("add", "-A")
            git("commit", "-qm", "v3-broken")
            ov_auto = root / "ov-auto"
            ov_auto.mkdir()
            info_auto = repack.stage_external_zwrt_turboacc(fake_repo, ov_auto, mode="auto")
            self.assertTrue(info_auto["fallback"])
            self.assertEqual(info_auto["commit"], sha_v1)
            self.assertEqual(info_auto["mode"], "locked")


if __name__ == "__main__":
    unittest.main()
