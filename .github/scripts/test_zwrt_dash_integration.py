"""Fast offline contract tests for OpenWRT-CI integration with AA9skillz-BN/luci-app-zwrt-dash."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_dash_device_build")
repack = load_module("device-repack.py", "zwrt_dash_repack")


class ZwrtDashIntegrationTests(unittest.TestCase):
    def test_packages_lock_and_profile_wire_standalone_zwrt_dash_plugin(self):
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-dash", locks)
        entry = locks["zwrt-dash"]
        self.assertEqual(entry["url"], "https://github.com/AA9skillz-BN/luci-app-zwrt-dash.git")
        self.assertRegex(entry["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(entry["directory"], "luci-app-zwrt-dash")
        self.assertIn("luci-app-zwrt-dash", entry["replaces"])
        self.assertIn("luci-app-ap3000m-dash", entry["replaces"])
        self.assertEqual(entry["repack_prefix"], "package/luci-app-zwrt-dash/")

        # Retired inline dashboard directory must not exist.
        self.assertFalse((REPO / "Scripts/AP3000M/luci-app-ap3000m-dash").exists())
        self.assertFalse((REPO / "Devices/AP3000M/luci-app-ap3000m-dash").exists())

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-dash", profile["packages"])
        self.assertIn("zwrt-dash", profile["repack_plugins"])
        self.assertIn("luci-app-zwrt-dash", profile["required_packages"])
        self.assertNotIn("luci-app-ap3000m-dash", profile["required_packages"])
        self.assertIn("/www/luci-static/resources/view/ap3000m-dash/overview.js", profile["forbidden_files"])
        self.assertIn("/usr/share/rpcd/ucode/ap3000m-dash.uc", profile["forbidden_files"])

        roots_by_key = {item["key"]: item for item in profile["required_plugin_roots"]}
        dash_root = roots_by_key["zwrt-dash"]
        self.assertEqual(dash_root["build_root"], "package/luci-app-zwrt-dash")
        self.assertEqual(dash_root["menu_path"], "/usr/share/luci/menu.d/luci-app-zwrt-dash.json")
        self.assertEqual(dash_root["luci_view_entry"], "admin/status/dashboard")

        config = (REPO / "Devices/AP3000M/config.txt").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-dash=y", config)
        self.assertNotIn("CONFIG_PACKAGE_luci-app-ap3000m-dash=y", config)

    def test_plugin_validator_accepts_complete_package_and_rejects_missing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            pkg = tree / "package/luci-app-zwrt-dash"
            required = (
                "Makefile",
                "htdocs/luci-static/resources/view/zwrt-dash/overview.js",
                "htdocs/luci-static/resources/view/zwrt-dash/overview.css",
                "htdocs/luci-static/resources/view/zwrt-dash/ap3000m-model.png",
                "htdocs/luci-static/resources/zwrt_dash/fmt.js",
                "htdocs/luci-static/resources/zwrt_dash/model.js",
                "htdocs/luci-static/resources/zwrt_dash/charts.js",
                "htdocs/luci-static/resources/zwrt_dash/topology.js",
                "htdocs/luci-static/resources/zwrt_dash/clients.js",
                "htdocs/luci-static/resources/zwrt_dash/drawer.js",
                "root/usr/share/luci/menu.d/luci-app-zwrt-dash.json",
                "root/usr/share/rpcd/acl.d/luci-app-zwrt-dash.json",
                "root/usr/share/rpcd/ucode/zwrt-dash.uc",
                "root/etc/config/zwrt_dash",
                "root/lib/upgrade/keep.d/luci-app-zwrt-dash",
                "root/etc/uci-defaults/95-zwrt-dash",
                "root/usr/bin/zwrt-ledsched",
                "root/etc/init.d/zwrt-ledsched",
            )
            for rel in required:
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")
            build.default_plugin_validator(REPO, "AP3000M", "zwrt-dash", tree)

            (pkg / "root/usr/share/rpcd/ucode/zwrt-dash.uc").unlink()
            with self.assertRaisesRegex(build.PluginIncompatible, "zwrt-dash.uc"):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt-dash", tree)

    def test_fast_repack_stages_external_zwrt_dash_and_auto_falls_back(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        prefix = "package/luci-app-zwrt-dash/"
        sample_rels = (
            "htdocs/luci-static/resources/view/zwrt-dash/overview.js",
            "htdocs/luci-static/resources/zwrt_dash/motion.js",
            "root/usr/share/luci/menu.d/luci-app-zwrt-dash.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-dash.json",
            "root/usr/share/rpcd/ucode/zwrt-dash.uc",
            "root/etc/uci-defaults/95-zwrt-dash",
            "root/usr/bin/zwrt-ledsched",
            "root/etc/init.d/zwrt-ledsched",
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            remote = root / "remote-zwrt-dash"
            remote.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-C", str(remote), *args],
                    text=True,
                ).strip()

            git("init", "-q", "--initial-branch=main")
            (remote / "Makefile").write_text("PKG_NAME:=luci-app-zwrt-dash\n", encoding="utf-8")
            for rel in sample_rels:
                p = remote / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"v1:{rel}\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v1")
            sha_v1 = git("rev-parse", "HEAD")

            (remote / "htdocs/luci-static/resources/view/zwrt-dash/overview.js").write_text("// v2\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v2")
            sha_v2 = git("rev-parse", "HEAD")

            fake_repo = root / "repo"
            (fake_repo / "Profiles").mkdir(parents=True)
            (fake_repo / "Profiles/AP3000M.json").write_text(json.dumps(profile), encoding="utf-8")
            (fake_repo / "Profiles/packages.lock.json").write_text(
                json.dumps({
                    "zwrt-dash": {
                        "url": remote.as_uri(),
                        "commit": sha_v1,
                        "directory": "luci-app-zwrt-dash",
                        "replaces": ["luci-app-zwrt-dash", "luci-app-ap3000m-dash"],
                        "repack_prefix": prefix,
                    }
                }),
                encoding="utf-8",
            )

            ov_base = root / "ov-base"
            ov_base.mkdir()
            self.assertEqual(repack.stage_external_plugin(fake_repo, ov_base, "zwrt-dash", device="AP3000M", mode="base")["files"], [])

            ov_latest = root / "ov-latest"
            ov_latest.mkdir()
            info_latest = repack.stage_external_plugin(fake_repo, ov_latest, "zwrt-dash", device="AP3000M", mode="latest")
            self.assertEqual(info_latest["commit"], sha_v2)
            self.assertEqual(len(info_latest["files"]), len(sample_rels))
            self.assertEqual(
                (ov_latest / "www/luci-static/resources/view/zwrt-dash/overview.js").read_text(encoding="utf-8"),
                "// v2\n",
            )
            self.assertTrue((ov_latest / "www/luci-static/resources/zwrt_dash/motion.js").is_file())
            if os.name != "nt":
                self.assertTrue((ov_latest / "etc/uci-defaults/95-zwrt-dash").stat().st_mode & 0o111)

            (remote / "root/usr/share/rpcd/ucode/zwrt-dash.uc").unlink()
            git("add", "-A")
            git("commit", "-qm", "v3-broken")
            ov_auto = root / "ov-auto"
            ov_auto.mkdir()
            info_auto = repack.stage_external_plugin(fake_repo, ov_auto, "zwrt-dash", device="AP3000M", mode="auto")
            self.assertTrue(info_auto["fallback"])
            self.assertEqual(info_auto["commit"], sha_v1)
            self.assertEqual(info_auto["mode"], "locked")


if __name__ == "__main__":
    unittest.main()
