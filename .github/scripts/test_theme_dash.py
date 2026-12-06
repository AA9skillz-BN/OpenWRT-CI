"""Regression tests for luci-theme-ap3000m templates, CSS, JS, and 5G Bento dashboard RPC."""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from _test_helpers import NODE, REPO, UCODE

THEME_DIR = REPO / "Scripts/AP3000M/luci-theme-ap3000m"


class ThemeAndDashboardTests(unittest.TestCase):
    def test_theme_templates_json_makefile_and_js_syntax(self):
        header = (THEME_DIR / "ucode/template/themes/ap3000m/header.ut").read_text(encoding="utf-8")
        footer = (THEME_DIR / "ucode/template/themes/ap3000m/footer.ut").read_text(encoding="utf-8")
        sysauth = (THEME_DIR / "ucode/template/themes/ap3000m/sysauth.ut").read_text(encoding="utf-8")
        css = (THEME_DIR / "htdocs/luci-static/ap3000m/cascade.css").read_text(encoding="utf-8")
        makefile = (THEME_DIR / "Makefile").read_text(encoding="utf-8")

        self.assertIn('data-darkmode', header)
        self.assertIn("version?.distname", footer)
        self.assertIn("version?.distname", sysauth)
        self.assertIn('name="luci_username"', sysauth)
        self.assertIn('name="luci_password"', sysauth)
        self.assertIn('name="luci_magic"', sysauth)
        self.assertIn(':root[data-darkmode="true"]', css)
        for token in ("--surface", "--control-bg", "--hairline", "--text", "--brand", "--danger"):
            self.assertIn(token, css)

        dash_css = (THEME_DIR / "htdocs/luci-static/resources/view/ap3000m-dash/overview.css").read_text(encoding="utf-8")
        for aurora_token in ("--surface-sunken", "--success", "--warning", "--radius-base", "body[data-bg]"):
            self.assertIn(aurora_token, dash_css)

        menu = json.loads((THEME_DIR / "root/usr/share/luci/menu.d/luci-theme-ap3000m-dash.json").read_text(encoding="utf-8"))
        self.assertEqual(menu["admin/status/dashboard"]["order"], 0)
        self.assertEqual(menu["admin/status/dashboard"]["action"]["path"], "ap3000m-dash/overview")

        acl = json.loads((THEME_DIR / "root/usr/share/rpcd/acl.d/luci-theme-ap3000m-dash.json").read_text(encoding="utf-8"))
        self.assertIn("summary", acl["luci-theme-ap3000m-dash"]["read"]["ubus"]["luci.ap3000m_dash"])

        for asset in ("header.ut", "footer.ut", "sysauth.ut", "cascade.css", "menu-ap3000m.js",
                      "overview.js", "overview.css", "ap3000m-model.png", "ap3000m-dash.uc", "30_luci-theme-ap3000m"):
            self.assertIn(asset, makefile)

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("luci-theme-ap3000m", profile["required_packages"])
        required_paths = {item["path"] for item in profile["required_files"]}
        for path in (
            "/usr/share/ucode/luci/template/themes/ap3000m/sysauth.ut",
            "/www/luci-static/ap3000m/cascade.css",
            "/www/luci-static/resources/menu-ap3000m.js",
            "/www/luci-static/resources/view/ap3000m-dash/overview.js",
            "/www/luci-static/resources/view/ap3000m-dash/ap3000m-model.png",
            "/usr/share/rpcd/ucode/ap3000m-dash.uc",
        ):
            self.assertIn(path, required_paths)

        if NODE:
            for js in (
                THEME_DIR / "htdocs/luci-static/resources/menu-ap3000m.js",
                THEME_DIR / "htdocs/luci-static/resources/view/ap3000m-dash/overview.js",
            ):
                res = subprocess.run([NODE, "--check", str(js)], capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)

    @unittest.skipUnless(UCODE, "ucode runtime required (installed by Linux CI)")
    def test_dashboard_ucode_rpc_compiles_cleanly(self):
        source = (THEME_DIR / "root/usr/share/rpcd/ucode/ap3000m-dash.uc").read_text(encoding="utf-8")
        # CI host ucode binary is built without OpenWrt fs/uci C modules; strip imports like test_ota_rpc.py.
        stripped = re.sub(r"^import .*?;$", "", source, flags=re.M)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "ap3000m-dash.uc"
            target.write_text(stripped, encoding="utf-8")
            res = subprocess.run([UCODE, "-c", str(target)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

    @unittest.skipUnless(UCODE, "ucode runtime required (installed by Linux CI)")
    def test_theme_templates_compile_cleanly(self):
        for name in ("header.ut", "footer.ut", "sysauth.ut"):
            tpl = (THEME_DIR / "ucode/template/themes/ap3000m" / name).read_text(encoding="utf-8")
            # Keep import syntax validation (catches non-top-level imports!) by only stripping module imports
            # AFTER verifying any import statement appears before HTML markup.
            if "import " in tpl:
                first_import = tpl.index("import ")
                first_tag = tpl.find("<!DOCTYPE") if "<!DOCTYPE" in tpl else tpl.find("<")
                if first_tag != -1:
                    self.assertLess(first_import, first_tag, f"{name}: import must precede markup")
            stripped = re.sub(r"^\s*import .*?;$", "", tpl, flags=re.M)
            with tempfile.TemporaryDirectory() as tmp:
                target = Path(tmp) / name
                target.write_text(stripped, encoding="utf-8")
                res = subprocess.run([UCODE, "-T", "-c", str(target)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{name}: {res.stderr}{res.stdout}")


if __name__ == "__main__":
    unittest.main()
