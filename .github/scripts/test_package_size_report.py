"""Fast offline tests for firmware & Top-N installed package size audit report."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from _test_helpers import REPO, load_module

size_mod = load_module("package-size-report.py", "zwrt_package_size_report")


class PackageSizeReportTests(unittest.TestCase):
    def test_matches_ipk_and_apk_against_manifest_and_writes_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_dir = root / "bin/targets/mediatek/filogic"
            pkg_dir = root / "bin/packages/aarch64_cortex-a53/packages"
            target_dir.mkdir(parents=True)
            pkg_dir.mkdir(parents=True)
            report_dir = root / "build-reports"
            summary = root / "step-summary.md"

            (target_dir / "immortalwrt-mediatek-filogic-airpi_ap3000m.manifest").write_text(
                "luci-app-openclash - 0.46.0-r1\n"
                "luci-app-zwrt-fm350 - 1.4.0-r1\n"
                "zram-swap - 32\n",
                encoding="utf-8",
            )
            (target_dir / "immortalwrt-mediatek-filogic-airpi_ap3000m-squashfs-sysupgrade.bin").write_bytes(b"I" * 2048)
            # Matched .ipk, matched .apk, and an uninstalled huge .ipk that must be excluded
            (pkg_dir / "luci-app-openclash_0.46.0-r1_all.ipk").write_bytes(b"A" * 50000)
            (pkg_dir / "luci-app-zwrt-fm350-1.4.0-r1.apk").write_bytes(b"B" * 120000)
            (pkg_dir / "zram-swap-32.apk").write_bytes(b"C" * 3000)
            (pkg_dir / "uninstalled-giant_1.0_all.ipk").write_bytes(b"X" * 999999)

            env = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary))
            res = subprocess.run(
                [
                    sys.executable,
                    str(REPO / ".github/scripts/package-size-report.py"),
                    "--tree",
                    str(root),
                    "--report-dir",
                    str(report_dir),
                    "--top",
                    "2",
                ],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr + res.stdout)

            data = json.loads((report_dir / "package-sizes.json").read_text(encoding="utf-8"))
            self.assertEqual(data["installed_count"], 3)
            self.assertEqual(data["matched_archive_count"], 3)
            self.assertEqual(data["total_archive_bytes"], 173000)
            self.assertEqual(len(data["images"]), 1)
            self.assertEqual(data["images"][0]["size_bytes"], 2048)
            self.assertEqual([p["name"] for p in data["top_packages"]], ["luci-app-zwrt-fm350", "luci-app-openclash"])

            md = (report_dir / "package-sizes.md").read_text(encoding="utf-8")
            self.assertIn("luci-app-zwrt-fm350", md)
            self.assertNotIn("uninstalled-giant", md)
            self.assertIn("Firmware & Package Size Audit", summary.read_text(encoding="utf-8"))

    def test_empty_tree_produces_graceful_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = size_mod.build_report(Path(tmp), top_n=20)
            self.assertEqual(report["installed_count"], 0)
            self.assertEqual(report["top_packages"], [])

    def test_ignores_packages_index_manifest_in_favor_of_image_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_dir = root / "bin/targets/mediatek/filogic"
            index_dir = target_dir / "packages"
            pkg_dir = root / "bin/packages/aarch64_cortex-a53/base"
            index_dir.mkdir(parents=True)
            pkg_dir.mkdir(parents=True)

            # Packages.manifest sorts alphabetically before zwrt-*.manifest and must be ignored.
            (index_dir / "Packages.manifest").write_text(
                "Package: fake\nDescription: foo - bar\nDescription: baz - qux\n",
                encoding="utf-8",
            )
            only_index = size_mod.build_report(root, top_n=20)
            self.assertIsNone(only_index["manifest"])
            self.assertEqual(only_index["installed_count"], 0)

            (target_dir / "zwrt-snapshot-r0-b84931d-mediatek-filogic.manifest").write_text(
                "apk-openssl - 3.0.10-r1\n"
                "luci-app-zwrt-dash - 2.9.0-r1\n",
                encoding="utf-8",
            )
            (target_dir / "zwrt-snapshot-r0-b84931d-mediatek-filogic-airpi_ap3000m-squashfs-sysupgrade.bin").write_bytes(b"I" * 4096)
            (pkg_dir / "apk-openssl-3.0.10-r1.apk").write_bytes(b"A" * 80000)
            (pkg_dir / "luci-app-zwrt-dash-2.9.0-r1.apk").write_bytes(b"B" * 30000)

            report = size_mod.build_report(root, top_n=20)
            self.assertEqual(
                report["manifest"],
                "bin/targets/mediatek/filogic/zwrt-snapshot-r0-b84931d-mediatek-filogic.manifest",
            )
            self.assertEqual(report["installed_count"], 2)
            self.assertEqual(report["matched_archive_count"], 2)
            self.assertEqual(report["total_archive_bytes"], 110000)


if __name__ == "__main__":
    unittest.main()
