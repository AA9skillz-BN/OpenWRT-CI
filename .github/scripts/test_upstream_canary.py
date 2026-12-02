"""Unit tests for upstream canary reporting and markdown formatting."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("upstream_canary", Path(__file__).with_name("upstream-canary.py"))
canary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(canary)


class UpstreamCanaryFormatTests(unittest.TestCase):
    def test_ap3000m_canary_checks_source_anchors(self):
        with patch.object(canary.wifi_mod, "patch_generator") as mock_wifi, \
             patch.object(canary.ap_sys_mod, "patch_config_generate") as mock_cg, \
             patch.object(canary.ap_sys_mod, "patch_dhcp_conf") as mock_dhcp, \
             patch.object(canary.repack_mod, "patch_single_device_imagebuilder") as mock_ib, \
             patch.object(canary, "fetch_bytes", return_value=b"fixture"):
            locked, head = canary.check_source_anchors(
                "AP3000M", "immortalwrt/immortalwrt", "master",
                "AP3000M", {"AP3000M": {"commit": "a" * 40}}, head_sha="b" * 40,
            )
            self.assertEqual(locked, "a" * 40)
            self.assertEqual(head, "b" * 40)
            mock_wifi.assert_called_once()
            mock_cg.assert_called_once()
            mock_dhcp.assert_called_once()
            mock_ib.assert_called_once()

    def test_markdown_summary_distinguishes_clean_and_drifted_items(self):
        clean = {
            "schema": 1,
            "all_ok": True,
            "results": [
                {"category": "plugin", "target": "fm350 (AP3000M)", "locked": "3a101af3620e",
                 "latest": "a78e780cc6b9", "ok": True, "detail": "分支 main 适配校验通过"}
            ],
        }
        md_ok = canary.format_markdown(clean)
        self.assertIn("已覆盖的上游适配预检全部通过", md_ok)
        self.assertIn("✅ 通过", md_ok)

        drifted = {
            "schema": 1,
            "all_ok": False,
            "results": [
                {"category": "plugin", "target": "fancontrol (AP3000M)", "locked": "f931c4681f7c",
                 "latest": "HEAD", "ok": False, "detail": "auto 模式将自动回退锁版本；原因: anchor|changed"}
            ],
        }
        md_bad = canary.format_markdown(drifted)
        self.assertIn("PLUGIN_MODE=auto", md_bad)
        self.assertIn("⚠️ 漂移", md_bad)
        self.assertIn("anchor\\|changed", md_bad)


if __name__ == "__main__":
    unittest.main()
