"""Integration contract tests for ZWRT Store, ZWRT Fix, Settings.sh detachment, and toolbox wiring."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from _test_helpers import REPO, load_module

device_build = load_module("device-build.py")
device_repack = load_module("device-repack.py")


class ZwrtStoreFixIntegrationTests(unittest.TestCase):
    def test_profile_locks_required_files_and_forbidden_files(self):
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        cfg = (REPO / "Devices/AP3000M/config.txt").read_text(encoding="utf-8")

        for key in ("zwrt-store", "zwrt-fix"):
            self.assertIn(key, locks)
            self.assertRegex(locks[key]["commit"], r"^[0-9a-f]{40}$")
            self.assertTrue(locks[key].get("repack_prefix"), key)
            self.assertIn(key, profile["packages"])
            self.assertIn(key, profile["repack_plugins"])
            self.assertIn(key, device_build.ZWRT_REQUIRED_FILES)

        self.assertEqual(len(profile["repack_plugins"]), 12)
        self.assertIn("luci-app-zwrt-store", profile["required_packages"])
        self.assertIn("luci-app-zwrt-fix", profile["required_packages"])
        self.assertIn(["etc/rc.d/S96zwrt-fix", "../init.d/zwrt-fix"], profile["rc_symlinks"])

        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-store=y", cfg)
        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-fix=y", cfg)
        self.assertIn("CONFIG_PACKAGE_luci-app-package-manager=n", cfg)
        self.assertIn("CONFIG_PACKAGE_luci-app-opkg=n", cfg)

        forbid = set(profile.get("forbidden_files", []))
        self.assertIn("/usr/share/luci/menu.d/luci-app-package-manager.json", forbid)
        self.assertIn("/www/luci-static/resources/view/package-manager.js", forbid)

        req_by_path = {e["path"]: e for e in profile["required_files"]}
        self.assertTrue(req_by_path["/usr/sbin/zwrt-store"].get("executable"))
        self.assertTrue(req_by_path["/www/cgi-bin/zwrt-store-upload"].get("executable"))
        self.assertTrue(req_by_path["/etc/uci-defaults/99-zwrt-store"].get("executable"))
        self.assertEqual(req_by_path["/usr/share/luci/menu.d/luci-app-zwrt-store.json"].get("luci_view_entry"), "admin/zwrt-store")
        self.assertTrue(req_by_path["/usr/sbin/zwrt-fix"].get("executable"))
        self.assertTrue(req_by_path["/etc/init.d/zwrt-fix"].get("executable"))
        self.assertTrue(req_by_path["/etc/rc.d/S96zwrt-fix"].get("executable"))
        self.assertTrue(req_by_path["/etc/uci-defaults/99-zwrt-fix"].get("executable"))
        self.assertEqual(req_by_path["/usr/share/luci/menu.d/luci-app-zwrt-fix.json"].get("luci_view_entry"), "admin/system/zwrt-fix")

    def test_settings_sh_conditionally_detaches_package_manager_only_when_zwrt_store_enabled(self):
        settings = (REPO / "Scripts/Settings.sh").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-app-zwrt-store=y", settings)
        self.assertIn("luci-app-package-manager", settings)
        self.assertIn("luci-app-opkg", settings)

        def run_settings_snippet(with_store: bool) -> tuple[str, str]:
            with tempfile.TemporaryDirectory() as tmp:
                t = Path(tmp)
                (t / "feeds/luci/collections/luci").mkdir(parents=True)
                (t / "feeds/luci/modules/luci-mod-system").mkdir(parents=True)
                (t / "feeds/luci/modules/luci-mod-status").mkdir(parents=True)
                (t / "package/base-files/files/bin").mkdir(parents=True)
                (t / "package/luci-theme-zwrt").mkdir(parents=True)
                mk = t / "feeds/luci/collections/luci/Makefile"
                mk.write_text(
                    "LUCI_DEPENDS:= \\\n"
                    "  +luci-mod-admin-full \\\n"
                    "  +luci-app-package-manager \\\n"
                    "  +luci-app-opkg \\\n"
                    "  +luci-app-attendedsysupgrade \\\n"
                    "  +luci-theme-bootstrap\n",
                    encoding="utf-8",
                )
                (t / "feeds/luci/modules/luci-mod-system/flash.js").write_text("192.168.1.1\n", encoding="utf-8")
                (t / "feeds/luci/modules/luci-mod-status/10_system.js").write_text("(luciversion || '')\n", encoding="utf-8")
                (t / "package/base-files/files/bin/config_generate").write_text("192.168.1.1 hostname='ImmortalWrt'\n", encoding="utf-8")
                (t / "package/luci-theme-zwrt/Makefile").write_text("PKG_NAME:=luci-theme-zwrt\n", encoding="utf-8")
                cfg = t / ".config"
                cfg.write_text("CONFIG_PACKAGE_luci-app-zwrt-store=y\n" if with_store else "# no store\n", encoding="utf-8")

                env = os.environ.copy()
                env.update({
                    "WRT_THEME": "zwrt",
                    "WRT_IP": "192.168.10.1",
                    "WRT_NAME": "ZWRT",
                    "WRT_MARK": "ZWRT",
                    "WRT_DATE": "20261222",
                    "WRT_PROFILE": "NO_WIFI_TEST",
                    "GITHUB_WORKSPACE": str(REPO),
                })
                # Run with wifi_enabled skipped by providing a stub profile with wifi_enabled=false
                stub_ws = t / "ws"
                (stub_ws / "Profiles").mkdir(parents=True)
                (stub_ws / "Profiles/NO_WIFI_TEST.json").write_text('{"wifi_enabled": false}\n', encoding="utf-8")
                env["GITHUB_WORKSPACE"] = str(stub_ws)
                if os.uname().sysname == "Darwin":
                    # Settings.sh targets Ubuntu GNU sed (`sed -i "expr" file`); translate BSD sed -i on macOS
                    shim = t / "bin"
                    shim.mkdir()
                    sed_shim = shim / "sed"
                    sed_shim.write_text(
                        '#!/bin/sh\nif [ "${1:-}" = "-i" ]; then shift; exec /usr/bin/sed -i "" "$@"; fi\nexec /usr/bin/sed "$@"\n',
                        encoding="utf-8",
                    )
                    sed_shim.chmod(0o755)
                    env["PATH"] = f"{shim}:{env.get('PATH', '')}"
                res = subprocess.run(["bash", str(REPO / "Scripts/Settings.sh")], cwd=str(t), env=env, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
                return mk.read_text(encoding="utf-8"), cfg.read_text(encoding="utf-8")

        mk_with, cfg_with = run_settings_snippet(True)
        self.assertNotIn("luci-app-package-manager", mk_with)
        self.assertNotIn("luci-app-opkg", mk_with)
        self.assertIn("CONFIG_PACKAGE_luci-app-package-manager=n", cfg_with)
        self.assertIn("CONFIG_PACKAGE_luci-app-opkg=n", cfg_with)

        mk_without, cfg_without = run_settings_snippet(False)
        self.assertIn("luci-app-package-manager", mk_without)
        self.assertNotIn("CONFIG_PACKAGE_luci-app-package-manager=n", cfg_without)

    def test_packages_from_manifest_excludes_package_manager_when_zwrt_store_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = Path(tmp) / "store.manifest"
            m.write_text(
                "luci - git\n"
                "luci-app-zwrt-store - 1.0.0\n"
                "luci-app-zwrt-fix - 1.0.0\n",
                encoding="utf-8",
            )
            pkgs = device_repack.packages_from_manifest(m, ib_defaults=["base-files"])
            self.assertIn("-luci-app-package-manager", pkgs)
            self.assertIn("-luci-app-opkg", pkgs)
            self.assertIn("luci-app-zwrt-store", pkgs)

    def test_ap3000m_toolbox_prefers_zwrt_store_and_exposes_zwrt_fix(self):
        tb = (REPO / "Devices/AP3000M/files/toolbox/ap3000m").read_text(encoding="utf-8")
        self.assertIn("/usr/sbin/zwrt-store", tb)
        self.assertIn("hot-check", tb)
        self.assertIn("/usr/sbin/zwrt-fix", tb)


if __name__ == "__main__":
    unittest.main()
