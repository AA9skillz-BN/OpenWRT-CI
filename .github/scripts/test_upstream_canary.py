"""Unit tests for upstream canary discovery, source anchors, and markdown formatting."""
import json
import unittest
from unittest.mock import MagicMock, patch

from _test_helpers import REPO, load_module

canary = load_module("upstream-canary.py")


class UpstreamCanaryFormatTests(unittest.TestCase):
    def test_discovers_all_zwrt_adapted_plugins_including_dash(self):
        adapted = dict(canary.discover_adapted_plugins(REPO))
        for key in (
            "zwrt",
            "zwrt-dash",
            "zwrt-ota",
            "zwrt-fancontrol",
            "zwrt-turboacc",
            "zwrt-wizard",
            "zwrt-behav",
            "zwrt-files",
            "zwrt-pbr",
            "zwrt-ai",
            "zwrt-store",
            "zwrt-fix",
            "openclash",
            "zwrt-fm350",
        ):
            self.assertIn(key, adapted)
            self.assertIn("AP3000M", adapted[key])

    def test_ap3000m_canary_checks_source_anchors(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        fake_sys = MagicMock()
        with patch.object(canary.wifi_mod, "patch_generator") as mock_wifi, \
             patch.object(canary, "load_module", return_value=fake_sys), \
             patch.object(canary.repack_mod, "patch_single_device_imagebuilder") as mock_ib, \
             patch.object(canary, "fetch_bytes", return_value=b"fixture"):
            locked, head = canary.check_source_anchors(
                "AP3000M", "immortalwrt/immortalwrt", "master",
                "AP3000M", {"AP3000M": {"commit": "a" * 40}}, head_sha="b" * 40,
                profile=profile, repo=REPO,
            )
            self.assertEqual(locked, "a" * 40)
            self.assertEqual(head, "b" * 40)
            mock_wifi.assert_called_once()
            fake_sys.patch_config_generate.assert_called_once()
            fake_sys.patch_dhcp_conf.assert_called_once()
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
