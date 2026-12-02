"""Unit tests for AP3000M fast ImageBuilder repack overlay and manifest helpers."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ap3000m_repack", REPO / ".github/scripts/ap3000m-repack.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class Ap3000mRepackTests(unittest.TestCase):
    def test_stage_overlay_populates_all_profile_source_files_links_and_sysupgrade(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        expected = [item for item in profile["required_files"] if item.get("source")]
        with tempfile.TemporaryDirectory() as tmp:
            overlay = Path(tmp) / "overlay"
            staged = mod.stage_overlay(REPO, overlay, "AP3000M-repack-test-1")
            self.assertEqual(len(staged), len(expected))
            for item in expected:
                dst = overlay / item["path"].lstrip("/")
                self.assertTrue(dst.is_file(), item["path"])
                self.assertEqual(dst.read_bytes(), (REPO / item["source"]).read_bytes())
            self.assertEqual((overlay / "etc/ap3000m-build.tag").read_text(encoding="utf-8").strip(),
                             "AP3000M-repack-test-1")
            sysupgrade = (overlay / "etc/sysupgrade.conf").read_text(encoding="utf-8")
            self.assertIn("/opt/open-box", sysupgrade)
            self.assertIn("/etc/ap3000m-backups", sysupgrade)
            for rel_link, _ in mod.RC_SYMLINKS:
                p = overlay / rel_link
                self.assertTrue(p.exists() or p.is_symlink(), rel_link)

    def test_packages_from_manifest_filters_pseudo_packages_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "test.manifest"
            manifest.write_text(
                "kernel - 6.18.1\n"
                "libc - 1.2.5\n"
                "luci-app-fm350 - 1.2.0-r9\n"
                "luci-app-openclash - 0.46\n"
                "luci-app-fm350 - 1.2.0-r9\n",
                encoding="utf-8",
            )
            self.assertEqual(mod.packages_from_manifest(manifest), ["luci-app-fm350", "luci-app-openclash"])

    def test_write_ota_metadata_generates_matching_sha256sums_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            up = Path(tmp)
            img = up / "ap3000m-sysupgrade.bin"
            img.write_bytes(b"firmware-bytes")
            digest = mod.write_ota_metadata(up, img, "AP3000M-repack-1")
            self.assertIn(f"{digest}  ap3000m-sysupgrade.bin", (up / "sha256sums").read_text(encoding="utf-8"))
            meta = json.loads((up / "AP3000M-ota-update.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["sha256"], digest)
            self.assertTrue(meta["repack"])


if __name__ == "__main__":
    unittest.main()
