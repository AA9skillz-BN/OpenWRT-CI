"""Fast offline contract tests for OpenWRT-CI integration with AA9skillz-BN/luci-app-zwrt-fancontrol."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_fan_device_build")
repack = load_module("ap3000m-repack.py", "zwrt_fan_repack")


class ZwrtFancontrolIntegrationTests(unittest.TestCase):
    def test_packages_lock_and_profile_wire_standalone_zwrt_fancontrol_plugin(self):
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-fancontrol", locks)
        self.assertNotIn("fancontrol", locks)
        entry = locks["zwrt-fancontrol"]
        self.assertEqual(entry["url"], "https://github.com/AA9skillz-BN/luci-app-zwrt-fancontrol.git")
        self.assertRegex(entry["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(entry["directory"], "luci-app-zwrt-fancontrol")
        self.assertIn("luci-app-zwrt-fancontrol", entry["replaces"])
        self.assertIn("airpi-gpio-fan", entry["replaces"])

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-fancontrol", profile["packages"])
        self.assertNotIn("fancontrol", profile["packages"])
        self.assertIn("luci-app-zwrt-fancontrol", profile["required_packages"])
        self.assertIn("kmod-airpi-gpio-fan", profile["required_packages"])
        self.assertNotIn("luci-app-airpi-fancontrol", profile["required_packages"])

        config = (REPO / "Config/AP3000M.txt").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-fancontrol=y", config)
        self.assertIn("CONFIG_PACKAGE_kmod-airpi-gpio-fan=y", config)
        self.assertNotIn("CONFIG_PACKAGE_luci-app-airpi-fancontrol=y", config)

    def test_plugin_validator_accepts_complete_dual_package_and_rejects_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            pkg = tree / "package/luci-app-zwrt-fancontrol"
            required = (
                "luci-app-zwrt-fancontrol/Makefile",
                "luci-app-zwrt-fancontrol/root/etc/config/zwrt_fancontrol",
                "luci-app-zwrt-fancontrol/root/etc/init.d/zwrt-fancontrol",
                "luci-app-zwrt-fancontrol/root/etc/uci-defaults/99-zwrt-fancontrol",
                "luci-app-zwrt-fancontrol/root/lib/upgrade/keep.d/luci-app-zwrt-fancontrol",
                "luci-app-zwrt-fancontrol/root/usr/share/ucode/zwrt_fan/core.uc",
                "luci-app-zwrt-fancontrol/root/usr/bin/zwrt-fand",
                "luci-app-zwrt-fancontrol/root/usr/bin/zwrt-fanctl",
                "luci-app-zwrt-fancontrol/root/usr/bin/airpi-fanctl",
                "luci-app-zwrt-fancontrol/root/usr/share/luci/menu.d/luci-app-zwrt-fancontrol.json",
                "luci-app-zwrt-fancontrol/root/usr/share/rpcd/acl.d/luci-app-zwrt-fancontrol.json",
                "luci-app-zwrt-fancontrol/root/usr/share/rpcd/ucode/zwrt-fancontrol.uc",
                "luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.js",
                "luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.css",
                "airpi-gpio-fan/Makefile",
                "airpi-gpio-fan/src/Makefile",
                "airpi-gpio-fan/src/airpi-gpio-fan.c",
            )
            for rel in required:
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")
            build.default_plugin_validator(REPO, "AP3000M", "zwrt-fancontrol", tree)

            (pkg / "luci-app-zwrt-fancontrol/root/usr/share/ucode/zwrt_fan/core.uc").unlink()
            with self.assertRaisesRegex(build.PluginIncompatible, "core.uc"):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt-fancontrol", tree)

    def test_dashboard_targets_zwrt_fancontrol_with_legacy_fallback(self):
        dash_uc = (
            REPO / "Scripts/AP3000M/luci-app-ap3000m-dash/root/usr/share/rpcd/ucode/ap3000m-dash.uc"
        ).read_text(encoding="utf-8")
        dash_js = (
            REPO / "Scripts/AP3000M/luci-app-ap3000m-dash/htdocs/luci-static/resources/view/ap3000m-dash/overview.js"
        ).read_text(encoding="utf-8")
        self.assertIn("/usr/bin/zwrt-fanctl", dash_uc)
        self.assertIn("admin/status/zwrt-fancontrol", dash_uc)
        self.assertIn("caps.fan_path", dash_js)

    def test_fast_repack_stages_external_zwrt_fancontrol_and_auto_falls_back(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        fan_items = [
            item for item in profile["required_files"]
            if item.get("build_source", "").startswith(repack.ZWRT_FAN_BUILD_PREFIX)
        ]
        self.assertEqual(len(fan_items), 13)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            remote = root / "remote-zwrt-fan"
            remote.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-C", str(remote), *args],
                    text=True,
                ).strip()

            git("init", "-q", "--initial-branch=main")
            for extra in (
                "luci-app-zwrt-fancontrol/Makefile",
                "airpi-gpio-fan/Makefile",
                "airpi-gpio-fan/src/Makefile",
                "airpi-gpio-fan/src/airpi-gpio-fan.c",
            ):
                p = remote / extra
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")
            for item in fan_items:
                rel = item["build_source"].removeprefix("package/luci-app-zwrt-fancontrol/")
                p = remote / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"v1:{rel}\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v1")
            sha_v1 = git("rev-parse", "HEAD")

            (remote / "luci-app-zwrt-fancontrol/root/usr/bin/zwrt-fanctl").write_text("#!/usr/bin/ucode\n// v2\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v2")
            sha_v2 = git("rev-parse", "HEAD")

            fake_repo = root / "repo"
            (fake_repo / "Profiles").mkdir(parents=True)
            (fake_repo / "Profiles/AP3000M.json").write_text(json.dumps(profile), encoding="utf-8")
            (fake_repo / "Profiles/packages.lock.json").write_text(
                json.dumps({
                    "zwrt-fancontrol": {
                        "url": remote.as_uri(),
                        "commit": sha_v1,
                        "directory": "luci-app-zwrt-fancontrol",
                        "replaces": ["luci-app-zwrt-fancontrol", "airpi-gpio-fan"],
                    }
                }),
                encoding="utf-8",
            )

            ov_base = root / "ov-base"
            ov_base.mkdir()
            self.assertEqual(repack.stage_external_zwrt_fancontrol(fake_repo, ov_base, mode="base")["files"], [])

            ov_latest = root / "ov-latest"
            ov_latest.mkdir()
            info_latest = repack.stage_external_zwrt_fancontrol(fake_repo, ov_latest, mode="latest")
            self.assertEqual(info_latest["commit"], sha_v2)
            self.assertEqual(len(info_latest["files"]), 13)
            self.assertEqual((ov_latest / "usr/bin/zwrt-fanctl").read_text(encoding="utf-8"), "#!/usr/bin/ucode\n// v2\n")
            if os.name != "nt":
                self.assertTrue((ov_latest / "usr/bin/zwrt-fand").stat().st_mode & 0o111)

            (remote / "luci-app-zwrt-fancontrol/root/usr/share/ucode/zwrt_fan/core.uc").unlink()
            git("add", "-A")
            git("commit", "-qm", "v3-broken")
            ov_auto = root / "ov-auto"
            ov_auto.mkdir()
            info_auto = repack.stage_external_zwrt_fancontrol(fake_repo, ov_auto, mode="auto")
            self.assertTrue(info_auto["fallback"])
            self.assertEqual(info_auto["commit"], sha_v1)
            self.assertEqual(info_auto["mode"], "locked")


if __name__ == "__main__":
    unittest.main()
