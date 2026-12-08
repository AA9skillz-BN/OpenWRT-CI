"""Integration contract tests for ZWRT branding, external luci-theme-zwrt lock, and Fast-Repack sync."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_device_build")
repack = load_module("device-repack.py", "zwrt_repack")


class ZwrtThemeIntegrationTests(unittest.TestCase):
    def test_zwrt_system_brand_identity_and_banner(self):
        base_cfg = (REPO / "Config/BASE.txt").read_text(encoding="utf-8")
        for line in (
            "CONFIG_IMAGEOPT=y",
            "CONFIG_VERSIONOPT=y",
            'CONFIG_VERSION_DIST="ZWRT"',
            'CONFIG_VERSION_MANUFACTURER="ZWRT"',
        ):
            self.assertIn(line, base_cfg)

        core_wf = (REPO / ".github/workflows/DEVICE-CORE.yml").read_text(encoding="utf-8")
        self.assertIn('echo "WRT_MARK=ZWRT"', core_wf)

        banner = (REPO / "Devices/AP3000M/files/banner").read_text(encoding="utf-8")
        self.assertIn("ZWRT", banner)
        # No OpenWrt base-files sed macros (%D/%V/...) so byte-for-byte payload verification stays exact.
        self.assertNotIn("%", banner)

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        by_path = {item["path"]: item for item in profile["required_files"]}
        self.assertEqual(by_path["/etc/banner"]["source"], "Devices/AP3000M/files/banner")

    def test_external_plugin_lock_profile_and_workflow_contract(self):
        self.assertFalse(
            (REPO / "Devices/AP3000M/luci-theme-zwrt").exists(),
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
        self.assertIn("luci-app-zwrt-dash", profile["required_packages"])

        by_path = {item["path"]: item for item in profile["required_files"]}
        for path, expected_build_src in (
            ("/usr/share/ucode/luci/template/themes/zwrt/header.ut", "package/luci-theme-zwrt/ucode/template/themes/zwrt/header.ut"),
            ("/usr/share/ucode/luci/template/themes/zwrt/footer.ut", "package/luci-theme-zwrt/ucode/template/themes/zwrt/footer.ut"),
            ("/usr/share/ucode/luci/template/themes/zwrt/sysauth.ut", "package/luci-theme-zwrt/ucode/template/themes/zwrt/sysauth.ut"),
            ("/usr/share/ucode/luci/zwrt/config.uc", "package/luci-theme-zwrt/root/usr/share/ucode/luci/zwrt/config.uc"),
            ("/www/luci-static/resources/menu-zwrt.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/menu-zwrt.js"),
            ("/www/luci-static/resources/menu-zwrt.js.gz", "package/luci-theme-zwrt/htdocs/luci-static/resources/menu-zwrt.js.gz"),
            ("/www/luci-static/zwrt/zwrt.min.css", "package/luci-theme-zwrt/htdocs/luci-static/zwrt/zwrt.min.css"),
            ("/www/luci-static/zwrt/zwrt.min.css.gz", "package/luci-theme-zwrt/htdocs/luci-static/zwrt/zwrt.min.css.gz"),
            ("/www/luci-static/zwrt/zw-ui.js.gz", "package/luci-theme-zwrt/htdocs/luci-static/zwrt/zw-ui.js.gz"),
            ("/www/luci-static/resources/view/zwrt/settings.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/view/zwrt/settings.js"),
            ("/www/luci-static/resources/view/zwrt/firewall.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/view/zwrt/firewall.js"),
            ("/www/luci-static/resources/zwrt-theme/fw-audit.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/zwrt-theme/fw-audit.js"),
            ("/www/luci-static/resources/zwrt-theme/nft-model.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/zwrt-theme/nft-model.js"),
            ("/www/luci-static/resources/zwrt-theme/nft-flow.js", "package/luci-theme-zwrt/htdocs/luci-static/resources/zwrt-theme/nft-flow.js"),
            ("/www/luci-static/zwrt/css/firewall.css", "package/luci-theme-zwrt/htdocs/luci-static/zwrt/css/firewall.css"),
            ("/www/luci-static/zwrt/css/icons.css", "package/luci-theme-zwrt/htdocs/luci-static/zwrt/css/icons.css"),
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

        ap_cfg = (REPO / "Devices/AP3000M/config.txt").read_text(encoding="utf-8")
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
                "htdocs/luci-static/resources/menu-zwrt.js.gz",
                "htdocs/luci-static/resources/view/zwrt/settings.js",
                "htdocs/luci-static/resources/view/zwrt/firewall.js",
                "htdocs/luci-static/resources/zwrt-theme/fw-audit.js",
                "htdocs/luci-static/resources/zwrt-theme/nft-model.js",
                "htdocs/luci-static/resources/zwrt-theme/nft-flow.js",
                "htdocs/luci-static/zwrt/zwrt.min.css",
                "htdocs/luci-static/zwrt/zwrt.min.css.gz",
                "htdocs/luci-static/zwrt/zw-ui.js.gz",
                "htdocs/luci-static/zwrt/css/firewall.css",
                "htdocs/luci-static/zwrt/css/icons.css",
            )
            for rel in required:
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("ok\n", encoding="utf-8")

            build.default_plugin_validator(REPO, "AP3000M", "zwrt", tree)

            # Reject $$f double-expansion hazard inside Package/.../install
            (pkg / "Makefile").write_text(
                "define Package/luci-theme-zwrt/install\n"
                "\tfor f in tokens; do $(INSTALL_DATA) ./css/$$f.css $(1)/$$f.css; done\n"
                "endef\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(build.PluginIncompatible, "double-expansion"):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt", tree)
            (pkg / "Makefile").write_text("ok\n", encoding="utf-8")

            (pkg / "ucode/template/themes/zwrt/header.ut").unlink()
            with self.assertRaises(build.PluginIncompatible):
                build.default_plugin_validator(REPO, "AP3000M", "zwrt", tree)

    def test_fast_repack_stages_external_zwrt_theme_and_auto_falls_back(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        prefix = "package/luci-theme-zwrt/"
        zwrt_items = [
            item for item in profile["required_files"]
            if item.get("build_source", "").startswith(prefix)
        ]
        self.assertEqual(len(zwrt_items), 36)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            remote = root / "remote-zwrt"
            remote.mkdir()

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-C", str(remote), *args],
                    text=True,
                ).strip()

            git("init", "-q", "--initial-branch=main")
            (remote / "Makefile").write_text("PKG_NAME:=luci-theme-zwrt\n", encoding="utf-8")
            for item in zwrt_items:
                rel = item["build_source"].removeprefix(prefix)
                p = remote / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"v1:{rel}\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v1")
            sha_v1 = git("rev-parse", "HEAD")

            # Commit v2 updates tokens.css cleanly
            (remote / "htdocs/luci-static/zwrt/css/tokens.css").write_text("v2:tokens\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-qm", "v2")
            sha_v2 = git("rev-parse", "HEAD")

            fake_repo = root / "repo"
            (fake_repo / "Profiles").mkdir(parents=True)
            (fake_repo / "Profiles/AP3000M.json").write_text(json.dumps(profile), encoding="utf-8")
            (fake_repo / "Profiles/packages.lock.json").write_text(
                json.dumps({
                    "zwrt": {
                        "url": remote.as_uri(),
                        "commit": sha_v1,
                        "directory": "luci-theme-zwrt",
                        "replaces": ["luci-theme-zwrt"],
                        "repack_prefix": prefix,
                        "repack_dirs": ["www/luci-static/zwrt/wallpapers"],
                    }
                }),
                encoding="utf-8",
            )

            # 1. base mode skips overlay
            ov_base = root / "ov-base"
            ov_base.mkdir()
            info_base = repack.stage_external_plugin(fake_repo, ov_base, "zwrt", device="AP3000M", mode="base")
            self.assertEqual(info_base["files"], [])
            self.assertIsNone(info_base["commit"])

            # 2. latest mode overlays v2 and sets +x on 30_luci-theme-zwrt
            ov_latest = root / "ov-latest"
            ov_latest.mkdir()
            info_latest = repack.stage_external_plugin(fake_repo, ov_latest, "zwrt", device="AP3000M", mode="latest")
            self.assertEqual(info_latest["commit"], sha_v2)
            self.assertEqual(len(info_latest["files"]), 36)
            self.assertEqual(
                (ov_latest / "www/luci-static/zwrt/css/tokens.css").read_text(encoding="utf-8"),
                "v2:tokens\n",
            )
            self.assertTrue((ov_latest / "www/luci-static/zwrt/wallpapers").is_dir())
            if os.name != "nt":
                self.assertTrue((ov_latest / "etc/uci-defaults/30_luci-theme-zwrt").stat().st_mode & 0o111)

            # 3. auto mode falls back to locked v1 when latest breaks header.ut
            (remote / "ucode/template/themes/zwrt/header.ut").unlink()
            git("add", "-A")
            git("commit", "-qm", "v3-broken")
            ov_auto = root / "ov-auto"
            ov_auto.mkdir()
            info_auto = repack.stage_external_plugin(fake_repo, ov_auto, "zwrt", device="AP3000M", mode="auto")
            self.assertTrue(info_auto["fallback"])
            self.assertEqual(info_auto["commit"], sha_v1)
            self.assertEqual(info_auto["mode"], "locked")
            self.assertEqual(
                (ov_auto / "www/luci-static/zwrt/css/tokens.css").read_text(encoding="utf-8"),
                "v1:htdocs/luci-static/zwrt/css/tokens.css\n",
            )


if __name__ == "__main__":
    unittest.main()
