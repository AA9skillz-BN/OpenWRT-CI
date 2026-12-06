"""Regression tests for standalone luci-theme-zwrt (ZWRT Architectural Aurora Glass theme)."""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from _test_helpers import NODE, REPO, UCODE

ZWRT_DIR = REPO / "Scripts/AP3000M/luci-theme-zwrt"

CSS_LAYERS = (
    "tokens",
    "base",
    "layout",
    "navigation",
    "container",
    "components",
    "background",
    "wallpaper",
    "dark",
    "responsive",
    "login",
)


class ZwrtThemeTests(unittest.TestCase):
    def test_package_layout_makefile_acl_menu_and_profile(self):
        makefile = (ZWRT_DIR / "Makefile").read_text(encoding="utf-8")
        self.assertIn("PKG_NAME:=luci-theme-zwrt", makefile)
        self.assertIn("/etc/config/zwrt", makefile)
        self.assertIn("30_luci-theme-zwrt", makefile)
        self.assertIn("zwrt-theme.uc", makefile)
        self.assertIn("config.uc", makefile)
        self.assertIn("menu-zwrt.js", makefile)
        self.assertIn("settings.js", makefile)

        for layer in CSS_LAYERS:
            css_file = ZWRT_DIR / f"htdocs/luci-static/zwrt/css/{layer}.css"
            self.assertTrue(css_file.is_file(), f"missing CSS layer: {layer}.css")
            self.assertIn(layer, makefile)

        menu = json.loads((ZWRT_DIR / "root/usr/share/luci/menu.d/luci-theme-zwrt.json").read_text(encoding="utf-8"))
        entry = menu["admin/system/zwrt"]
        self.assertEqual(entry["action"]["type"], "view")
        self.assertEqual(entry["action"]["path"], "zwrt/settings")
        self.assertEqual(entry["depends"]["acl"], ["luci-theme-zwrt"])

        acl = json.loads((ZWRT_DIR / "root/usr/share/rpcd/acl.d/luci-theme-zwrt.json").read_text(encoding="utf-8"))
        grant = acl["luci-theme-zwrt"]
        self.assertIn("wp_list", grant["read"]["ubus"]["luci.zwrt_theme"])
        self.assertIn("save", grant["write"]["ubus"]["luci.zwrt_theme"])
        self.assertIn("upload", grant["write"]["ubus"]["cgi-io"])
        self.assertIn("write", grant["write"]["file"]["/www/luci-static/zwrt/wallpapers/*"])

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("luci-theme-zwrt", profile["required_packages"])
        self.assertIn("luci-theme-aurora", profile["required_packages"])
        self.assertIn("luci-app-ap3000m-dash", profile["required_packages"])

        required_paths = {item["path"] for item in profile["required_files"]}
        for path in (
            "/usr/share/ucode/luci/template/themes/zwrt/header.ut",
            "/usr/share/ucode/luci/template/themes/zwrt/footer.ut",
            "/usr/share/ucode/luci/template/themes/zwrt/sysauth.ut",
            "/usr/share/ucode/luci/zwrt/config.uc",
            "/www/luci-static/resources/menu-zwrt.js",
            "/www/luci-static/resources/view/zwrt/settings.js",
            "/www/luci-static/zwrt/zw-ui.js",
            "/www/luci-static/zwrt/favicon.svg",
            "/usr/share/luci/menu.d/luci-theme-zwrt.json",
            "/usr/share/rpcd/acl.d/luci-theme-zwrt.json",
            "/usr/share/rpcd/ucode/zwrt-theme.uc",
            "/etc/config/zwrt",
            "/etc/uci-defaults/30_luci-theme-zwrt",
            "/lib/upgrade/keep.d/luci-theme-zwrt",
        ):
            self.assertIn(path, required_paths)

        ap_cfg = (REPO / "Config/AP3000M.txt").read_text(encoding="utf-8")
        self.assertIn("CONFIG_PACKAGE_luci-theme-zwrt=y", ap_cfg)
        ap_wf = (REPO / ".github/workflows/AP3000M.yml").read_text(encoding="utf-8")
        self.assertIn("WRT_THEME: zwrt", ap_wf)

    def test_single_container_aurora_bridge_and_login_invariants(self):
        container_css = (ZWRT_DIR / "htdocs/luci-static/zwrt/css/container.css").read_text(encoding="utf-8")
        view_match = re.search(r"^\.zw-view\s*\{([^}]*)\}", container_css, flags=re.M | re.S)
        self.assertIsNotNone(view_match, ".zw-view rule must exist in container.css")
        view_body = view_match.group(1)
        self.assertNotIn("backdrop-filter", view_body, ".zw-view must not open a backdrop-filter stacking context")
        self.assertNotRegex(view_body, r"overflow\s*:\s*(hidden|clip)", ".zw-view must never clip dropdowns")

        tokens_css = (ZWRT_DIR / "htdocs/luci-static/zwrt/css/tokens.css").read_text(encoding="utf-8")
        for token in (
            "--surface:",
            "--surface-sunken:",
            "--hairline:",
            "--brand:",
            "--success:",
            "--warning:",
            "--danger:",
            "--radius-base:",
            'data-accent="teal"',
            'data-accent="violet"',
            'data-accent="emerald"',
            'data-accent="amber"',
        ):
            self.assertIn(token, tokens_css)

        header_ut = (ZWRT_DIR / "ucode/template/themes/zwrt/header.ut").read_text(encoding="utf-8")
        self.assertIn("data-darkmode", header_ut)
        for layer in CSS_LAYERS:
            self.assertIn(f"/css/{layer}.css?v={{{{ ZWRT_ASSET_REV }}}}", header_ut)

        sysauth_ut = (ZWRT_DIR / "ucode/template/themes/zwrt/sysauth.ut").read_text(encoding="utf-8")
        self.assertIn("luci_magic", sysauth_ut)
        self.assertNotIn(".disabled = true", sysauth_ut, "disabling submit button during submit can abort Blink form POST")

        menu_js = (ZWRT_DIR / "htdocs/luci-static/resources/menu-zwrt.js").read_text(encoding="utf-8")
        self.assertIn("rootNode", menu_js, "menu-zwrt.js must unwrap the root admin node")
        self.assertIn("i >= 2", menu_js, "only 3rd-level+ views should populate #tabmenu")

        components_css = (ZWRT_DIR / "htdocs/luci-static/zwrt/css/components.css").read_text(encoding="utf-8")
        self.assertIn(".cbi-tooltip:empty", components_css)
        self.assertIn(".btn.cbi-button-apply", components_css)

        if NODE:
            for js_rel in (
                "htdocs/luci-static/resources/menu-zwrt.js",
                "htdocs/luci-static/zwrt/zw-ui.js",
                "htdocs/luci-static/resources/view/zwrt/settings.js",
            ):
                res = subprocess.run([NODE, "--check", str(ZWRT_DIR / js_rel)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"{js_rel}: {res.stderr}")

    @unittest.skipUnless(UCODE, "ucode runtime required (installed by Linux CI)")
    def test_ucode_modules_and_templates_compile_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # config.uc is an ES module (uses export { ... };) — validate by importing it via ucode -L
            cfg_src = (ZWRT_DIR / "root/usr/share/ucode/luci/zwrt/config.uc").read_text(encoding="utf-8")
            self.assertNotIn("export function", cfg_src, "avoid export function for older libucode compat")
            cfg_stripped = re.sub(r"^\s*import .*?;$", "", cfg_src, flags=re.M)
            (tmp_dir / "zwrt_cfg_test.uc").write_text(cfg_stripped, encoding="utf-8")
            res = subprocess.run(
                [UCODE, "-L", str(tmp_dir), "-e", "import * as m from 'zwrt_cfg_test';"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"config.uc: {res.stderr}{res.stdout}")

            rpcd_src = (ZWRT_DIR / "root/usr/share/rpcd/ucode/zwrt-theme.uc").read_text(encoding="utf-8")
            self.assertNotIn("export function", rpcd_src, "avoid export function for older libucode compat")
            rpcd_stripped = re.sub(r"^\s*import .*?;$", "", rpcd_src, flags=re.M)
            rpcd_target = tmp_dir / "zwrt-theme.uc"
            rpcd_target.write_text(rpcd_stripped, encoding="utf-8")
            res = subprocess.run([UCODE, "-c", str(rpcd_target)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"zwrt-theme.uc: {res.stderr}{res.stdout}")

            for ut_rel in (
                "ucode/template/themes/zwrt/header.ut",
                "ucode/template/themes/zwrt/footer.ut",
                "ucode/template/themes/zwrt/sysauth.ut",
            ):
                src = (ZWRT_DIR / ut_rel).read_text(encoding="utf-8")
                # Imports in .ut templates must appear only in the top-level preamble before HTML markup.
                html_pos = src.find("<")
                if html_pos != -1:
                    self.assertNotRegex(src[html_pos:], r"^\s*import\s+", f"{ut_rel}: import after HTML markup")
                stripped = re.sub(r"^\s*import .*?;$", "", src, flags=re.M)
                target = tmp_dir / Path(ut_rel).name
                target.write_text(stripped, encoding="utf-8")
                res = subprocess.run([UCODE, "-T", "-c", str(target)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, f"{ut_rel}: {res.stderr}{res.stdout}")


if __name__ == "__main__":
    unittest.main()
