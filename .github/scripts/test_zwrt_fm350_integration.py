"""Fast offline contract tests for OpenWRT-CI integration with AA9skillz-BN/luci-app-zwrt-fm350."""
import json
from pathlib import Path
import tempfile
import unittest

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_fm350_device_build")


class ZwrtFm350IntegrationTests(unittest.TestCase):
    def test_packages_lock_and_profile_wire_standalone_zwrt_fm350_plugin(self):
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-fm350", locks)
        self.assertNotIn("fm350", locks)
        entry = locks["zwrt-fm350"]
        self.assertEqual(entry["url"], "https://github.com/AA9skillz-BN/luci-app-zwrt-fm350.git")
        self.assertRegex(entry["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(entry["directory"], "luci-app-zwrt-fm350")
        self.assertEqual(entry["replaces"], ["luci-app-zwrt-fm350", "luci-app-fm350"])

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("zwrt-fm350", profile["packages"])
        self.assertNotIn("fm350", profile["packages"])
        self.assertIn("luci-app-zwrt-fm350", profile["required_packages"])
        self.assertNotIn("luci-app-fm350", profile["required_packages"])
        self.assertNotIn("fm350", profile.get("plugin_hooks") or {})

        by_path = {item["path"]: item for item in profile["required_files"]}
        self.assertEqual(by_path["/usr/sbin/fm350d"]["elf_machine"], 183)
        self.assertTrue(by_path["/usr/sbin/fm350d"].get("executable"))
        roots_by_key = {item["key"]: item for item in profile["required_plugin_roots"]}
        fm_root = roots_by_key["zwrt-fm350"]
        self.assertEqual(fm_root["build_root"], "package/luci-app-zwrt-fm350")
        self.assertEqual(fm_root["menu_path"], "/usr/share/luci/menu.d/luci-app-zwrt-fm350.json")
        self.assertEqual(fm_root["luci_view_entry"], "admin/modem/fm350/overview")

        config = (REPO / "Devices/AP3000M/config.txt").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-fm350=y", config)
        self.assertNotIn("CONFIG_PACKAGE_luci-app-fm350=y", config)

        self.assertFalse((REPO / "Devices/AP3000M/hooks/fm350").exists(),
                         "Obsolete upstream FM350 patch hooks should be retired")

    def test_plugin_validator_accepts_complete_package_and_rejects_missing_files(self):
        rel_root, required = build.ZWRT_REQUIRED_FILES["zwrt-fm350"]
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            pkg = tree / rel_root
            for rel in required:
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")
            build.default_plugin_validator(REPO, "AP3000M", "zwrt-fm350", tree)

            (pkg / "root/usr/share/rpcd/ucode/fm350.uc").unlink()
            with self.assertRaisesRegex(build.PluginIncompatible, "fm350.uc"):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt-fm350", tree)


if __name__ == "__main__":
    unittest.main()
