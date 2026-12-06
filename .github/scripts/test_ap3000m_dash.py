"""Regression tests for standalone luci-app-ap3000m-dash (Aurora-native 5G CPE dashboard)."""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from _test_helpers import NODE, REPO, UCODE

DASH_DIR = REPO / "Scripts/AP3000M/luci-app-ap3000m-dash"


class Ap3000mDashboardTests(unittest.TestCase):
    def test_dashboard_package_assets_aurora_tokens_and_profile(self):
        self.assertFalse((REPO / "Scripts/AP3000M/luci-theme-ap3000m").exists(),
                         "Retired custom theme directory must stay deleted")

        makefile = (DASH_DIR / "Makefile").read_text(encoding="utf-8")
        dash_css = (DASH_DIR / "htdocs/luci-static/resources/view/ap3000m-dash/overview.css").read_text(encoding="utf-8")

        self.assertIn("PKG_NAME:=luci-app-ap3000m-dash", makefile)
        for asset in (
            "overview.js",
            "overview.css",
            "ap3000m-model.png",
            "luci-app-ap3000m-dash.json",
            "ap3000m-dash.uc",
        ):
            self.assertIn(asset, makefile)

        for aurora_token in ("--surface-sunken", "--success", "--warning", "--radius-base", "body[data-bg]"):
            self.assertIn(aurora_token, dash_css)

        png_bytes = (DASH_DIR / "htdocs/luci-static/resources/view/ap3000m-dash/ap3000m-model.png").read_bytes()
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"),
                        "ap3000m-model.png must retain valid PNG binary header (check .gitattributes)")

        menu = json.loads((DASH_DIR / "root/usr/share/luci/menu.d/luci-app-ap3000m-dash.json").read_text(encoding="utf-8"))
        self.assertEqual(menu["admin/status/dashboard"]["order"], 0)
        self.assertEqual(menu["admin/status/dashboard"]["action"]["path"], "ap3000m-dash/overview")
        self.assertEqual(menu["admin/status/dashboard"]["depends"]["acl"], ["luci-app-ap3000m-dash"])

        acl = json.loads((DASH_DIR / "root/usr/share/rpcd/acl.d/luci-app-ap3000m-dash.json").read_text(encoding="utf-8"))
        self.assertIn("summary", acl["luci-app-ap3000m-dash"]["read"]["ubus"]["luci.ap3000m_dash"])

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertIn("luci-app-ap3000m-dash", profile["required_packages"])
        self.assertIn("luci-theme-aurora", profile["required_packages"])
        self.assertNotIn("luci-theme-ap3000m", profile["required_packages"])

        required_paths = {item["path"] for item in profile["required_files"]}
        for path in (
            "/www/luci-static/resources/view/ap3000m-dash/overview.js",
            "/www/luci-static/resources/view/ap3000m-dash/overview.css",
            "/www/luci-static/resources/view/ap3000m-dash/ap3000m-model.png",
            "/usr/share/luci/menu.d/luci-app-ap3000m-dash.json",
            "/usr/share/rpcd/acl.d/luci-app-ap3000m-dash.json",
            "/usr/share/rpcd/ucode/ap3000m-dash.uc",
        ):
            self.assertIn(path, required_paths)

        if NODE:
            js = DASH_DIR / "htdocs/luci-static/resources/view/ap3000m-dash/overview.js"
            res = subprocess.run([NODE, "--check", str(js)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    @unittest.skipUnless(UCODE, "ucode runtime required (installed by Linux CI)")
    def test_dashboard_ucode_rpc_compiles_cleanly(self):
        source = (DASH_DIR / "root/usr/share/rpcd/ucode/ap3000m-dash.uc").read_text(encoding="utf-8")
        # CI host ucode binary is built without OpenWrt fs/uci C modules; strip imports like test_ota_rpc.py.
        stripped = re.sub(r"^import .*?;$", "", source, flags=re.M)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "ap3000m-dash.uc"
            target.write_text(stripped, encoding="utf-8")
            res = subprocess.run([UCODE, "-c", str(target)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)


if __name__ == "__main__":
    unittest.main()
