"""Integration contract tests for external AA9skillz-BN/luci-theme-zwrt plugin lock."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_device_build")


class ZwrtThemeIntegrationTests(unittest.TestCase):
    def test_external_plugin_lock_profile_and_workflow_contract(self):
        self.assertFalse(
            (REPO / "Scripts/AP3000M/luci-theme-zwrt").exists(),
            "luci-theme-zwrt is maintained in AA9skillz-BN/luci-theme-zwrt; avoid inline duplication",
        )

        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt", locks)
        lock = locks["zwrt"]
        self.assertEqual(lock["url"], "https://github.com/AA9skillz-BN/luci-theme-zwrt.git")
        self.assertRegex(lock["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(lock["directory"], "luci-theme-zwrt")
        self.assertEqual(lock["replaces"], ["luci-theme-zwrt"])

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt", profile["packages"])
        self.assertIn("luci-theme-zwrt", profile["required_packages"])
        self.assertIn("luci-theme-aurora", profile["required_packages"])
        self.assertIn("luci-app-ap3000m-dash", profile["required_packages"])

        by_path = {item["path"]: item for item in profile["required_files"]}
        for path, expected_build_src in (
            ("/usr/share/ucode/luci/template/themes/zwrt/header.ut", "package/luci-theme-zwrt/ucode/template/themes/zwrt/header.ut"),
            ("/usr/share/ucode/luci/template/themes/zwrt/footer.ut", "package/luci-theme-zwrt/ucode/template/themes/zwrt/footer.ut"),
            ("/usr/share/ucode/luci/template/themes/zwrt/sysauth.ut", "package/luci-theme-zwrt/ucode/template/themes/zwrt/sysauth.ut"),
            ("/usr/share/ucode/luci/zwrt/config.uc", "package/luci-theme-zwrt/root/usr/share/ucode/luci/zwrt/config.uc"),
            ("/www/luci-static/resources/menu-zwrt.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/menu-zwrt.js"),
            ("/www/luci-static/resources/view/zwrt/settings.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/view/zwrt/settings.js"),
            ("/usr/share/luci/menu.d/luci-theme-zwrt.json", "package/luci-theme-zwrt/root/usr/share/luci/menu.d/luci-theme-zwrt.json"),
            ("/usr/share/rpcd/acl.d/luci-theme-zwrt.json", "package/luci-theme-zwrt/root/usr/share/rpcd/acl.d/luci-theme-zwrt.json"),
            ("/usr/share/rpcd/ucode/zwrt-theme.uc", "package/luci-theme-zwrt/root/usr/share/rpcd/ucode/zwrt-theme.uc"),
            ("/etc/config/zwrt", "package/luci-theme-zwrt/root/etc/config/zwrt"),
            ("/etc/uci-defaults/30_luci-theme-zwrt", "package/luci-theme-zwrt/root/etc/uci-defaults/30_luci-theme-zwrt"),
            ("/lib/upgrade/keep.d/luci-theme-zwrt", "package/luci-theme-zwrt/root/lib/upgrade/keep.d/luci-theme-zwrt"),
        ):
            self.assertIn(path, by_path)
            self.assertEqual(by_path[path].get("build_source"), expected_build_src)
            self.assertNotIn("source", by_path[path])

        menu_entry = by_path["/usr/share/luci/menu.d/luci-theme-zwrt.json"]
        self.assertEqual(menu_entry.get("luci_view_entry"), "admin/system/zwrt")
        self.assertEqual(menu_entry.get("luci_view_build_root"), "package/luci-theme-zwrt/htdocs/luci-static/resources/view")
        self.assertTrue(by_path["/etc/uci-defaults/30_luci-theme-zwrt"].get("executable"))

        ap_cfg = (REPO / "Config/AP3000M.txt").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-theme-zwrt=y", ap_cfg)
        ap_wf = (REPO / ".github/workflows/AP3000M.yml").read_text(encoding="utf-8")
        self.assertIn("WRT_THEME: zwrt", ap_wf)

    def test_plugin_validator_accepts_complete_tree_and_rejects_broken_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            pkg = tree / "package/luci-theme-zwrt"
            required = (
                "Makefile",
                "ucode/template/themes/zwrt/header.ut",
                "ucode/template/themes/zwrt/footer.ut",
                "ucode/template/themes/zwrt/sysauth.ut",
                "root/usr/share/ucode/luci/zwrt/config.uc",
                "root/usr/share/luci/menu.d/luci-theme-zwrt.json",
                "root/usr/share/rpcd/ucode/zwrt-theme.uc",
                "htdocs/luci-static/resources/menu-zwrt.js",
                "htdocs/luci-static/resources/view/zwrt/settings.js",
            )
            for rel in required:
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")

            build.default_plugin_validator(REPO, "AP3000M", "zwrt", tree)

            (pkg / "ucode/template/themes/zwrt/header.ut").unlink()
            with self.assertRaises(build.PluginIncompatible):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt", tree)


if __name__ == "__main__":
    unittest.main()
