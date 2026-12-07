"""Unit tests for the L2 Official SDK + ImageBuilder track (sdk-ib-build.py and SDK-IB-CORE.yml)."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from _test_helpers import REPO, load_module

sdk_ib = load_module("sdk-ib-build.py", "sdk_ib_build")


class SdkIbBuildTests(unittest.TestCase):
    def test_parse_sha256sums_and_resolve_official_archives(self):
        sdk_sha = "a" * 64
        ib_sha = "b" * 64
        other_sha = "c" * 64
        sums_text = (
            f"{sdk_sha} *immortalwrt-sdk-24.10.1-x86-64_gcc-13.3.0_musl.Linux-x86_64.tar.zst\n"
            f"{ib_sha} *immortalwrt-imagebuilder-24.10.1-x86-64.Linux-x86_64.tar.zst\n"
            f"{other_sha} *immortalwrt-24.10.1-x86-64-generic-squashfs-combined-efi.img.gz\n"
        )
        profile = {
            "title": "x86_64 N100 Soft Router",
            "target": "x86",
            "subtarget": "64",
            "image_device": "generic",
            "supported_device": "generic,x86-64",
            "sdk_ib": {
                "distro": "immortalwrt",
                "release_version": "24.10.1",
                "mirror_base": "https://downloads.immortalwrt.org",
            },
        }
        resolved = sdk_ib.resolve_official_archives(profile, sums_text)
        self.assertEqual(resolved["version"], "24.10.1")
        self.assertEqual(resolved["target"], "x86")
        self.assertEqual(resolved["subtarget"], "64")
        self.assertEqual(resolved["sdk"]["sha256"], sdk_sha)
        self.assertEqual(resolved["imagebuilder"]["sha256"], ib_sha)
        self.assertTrue(resolved["sdk"]["url"].startswith("https://downloads.immortalwrt.org/releases/24.10.1/targets/x86/64/"))

        with self.assertRaisesRegex(ValueError, "Expected 1 SDK archive"):
            sdk_ib.resolve_official_archives(profile, f"{ib_sha} *immortalwrt-imagebuilder-24.10.1-x86-64.tar.zst\n")
        with self.assertRaisesRegex(ValueError, "Malformed sha256sums"):
            sdk_ib.parse_sha256sums("not-a-valid-line\n")

    def test_verify_file_sha256_and_collect_sdk_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = root / "archive.tar.zst"
            f.write_bytes(b"official-sdk-bytes")
            good_sha = hashlib.sha256(b"official-sdk-bytes").hexdigest()
            self.assertEqual(sdk_ib.verify_file_sha256(f, good_sha), good_sha)
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                sdk_ib.verify_file_sha256(f, "0" * 64)

            sdk_dir = root / "sdk"
            pkg_out = sdk_dir / "bin/packages/x86_64/base"
            pkg_out.mkdir(parents=True)
            (pkg_out / "luci-theme-zwrt_1.1.0_all.ipk").write_bytes(b"ipk1")
            (pkg_out / "luci-app-zwrt-dash_1.0.0_all.apk").write_bytes(b"apk1")
            (pkg_out / "Packages.gz").write_bytes(b"index-skip")

            ib_pkgs = root / "ib/packages"
            copied = sdk_ib.collect_sdk_packages(sdk_dir, ib_pkgs)
            self.assertEqual(sorted(copied), ["luci-app-zwrt-dash_1.0.0_all.apk", "luci-theme-zwrt_1.1.0_all.ipk"])
            self.assertFalse((ib_pkgs / "Packages.gz").exists())

    def test_build_package_list_handles_dnsmasq_full_exclusions_and_extra_packages(self):
        profile = {
            "required_packages": ["luci-theme-zwrt", "luci-app-zwrt-dash", "dnsmasq-full"],
            "sdk_ib": {
                "extra_packages": ["htop"],
                "excluded_packages": ["-odhcpd-ipv6only"],
            },
        }
        pkgs = sdk_ib.build_package_list(
            profile,
            ib_defaults=["base-files", "dnsmasq", "firewall4"],
            extra_packages="-luci-app-upnp curl",
        )
        self.assertIn("-dnsmasq", pkgs)
        self.assertIn("-dnsmasq-dhcpv6", pkgs)
        self.assertIn("-odhcpd-ipv6only", pkgs)
        self.assertIn("-luci-app-upnp", pkgs)
        self.assertIn("-firewall4", pkgs)
        self.assertIn("luci-theme-zwrt", pkgs)
        self.assertIn("curl", pkgs)

    def test_package_release_stages_synthetic_x86_sdk_ib_firmware_with_ota_and_checksums(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo = root / "repo"
            (fake_repo / "Profiles").mkdir(parents=True)
            profile = {
                "title": "ZWRT x86_64 N100",
                "model_id": "x86-n100",
                "build_mode": "sdk-ib",
                "target": "x86",
                "subtarget": "64",
                "image_device": "generic",
                "supported_device": "generic,x86-64",
                "image_format": "x86-combined",
                "image_glob": "*generic*combined-efi.img.gz",
                "build_tag_file": "/etc/zwrt-build.tag",
                "required_packages": ["luci-theme-zwrt", "luci-app-zwrt-dash", "luci-app-zwrt-ota"],
                "packages": ["zwrt", "zwrt-dash", "zwrt-ota"],
                "repack_plugins": ["zwrt", "zwrt-dash", "zwrt-ota"],
                "required_files": [],
                "release_note": "x86_64 N100 软路由官方 SDK+IB 极速构建。",
                "ota": {"enabled": True},
            }
            (fake_repo / "Profiles/X86_N100.json").write_text(json.dumps(profile), encoding="utf-8")
            (fake_repo / "Profiles/packages.lock.json").write_text("{}", encoding="utf-8")

            ib_dir = root / "ib"
            tdir = ib_dir / "bin/targets/x86/64"
            tdir.mkdir(parents=True)
            img = tdir / "immortalwrt-24.10.1-x86-64-generic-squashfs-combined-efi.img.gz"
            img.write_bytes(b"fake-x86-efi-image-bytes")
            manifest = tdir / "immortalwrt-24.10.1-x86-64-generic.manifest"
            manifest.write_text(
                "luci-theme-zwrt - 1.1.0\nluci-app-zwrt-dash - 1.0.0\nluci-app-zwrt-ota - 1.0.0\n",
                encoding="utf-8",
            )
            sdk_dir = root / "sdk"
            (sdk_dir / "package/luci-app-zwrt-ota/root/usr/sbin").mkdir(parents=True)
            (sdk_dir / "package/luci-app-zwrt-ota/root/usr/share/zwrt-ota").mkdir(parents=True)
            (sdk_dir / "package/luci-app-zwrt-ota/root/usr/sbin/zwrt-ota").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
            (sdk_dir / "package/luci-app-zwrt-ota/root/usr/share/zwrt-ota/runtime-abi").write_text("2\n", encoding="utf-8")

            upload = root / "upload"
            reports = root / "reports"
            reports.mkdir()
            (reports / "packages.lock.json").write_text("{}\n", encoding="utf-8")
            tag = "X86_N100-sdkib-24.10.1-26.12.07-10.00.00-55-1"
            out = sdk_ib.package_release(
                fake_repo,
                "X86_N100",
                ib_dir,
                upload,
                reports,
                tag,
                sdk_dir=sdk_dir,
                manifest_info={"distro": "immortalwrt", "version": "24.10.1"},
                ci_commit="a" * 40,
            )
            self.assertTrue(out.is_file())
            self.assertTrue((upload / f"Config-{tag}.txt").is_file())
            self.assertTrue((upload / "zwrt-ota").is_file())
            self.assertTrue((upload / "zwrt-ota-update.json").is_file())
            self.assertTrue((upload / "sha256sums").is_file())
            notes = (reports / "release-notes.md").read_text(encoding="utf-8")
            self.assertIn("<!-- firmware-model: x86-n100 -->", notes)
            self.assertIn("官方 SDK + ImageBuilder 轨道", notes)

    def test_sdk_ib_core_workflow_matches_release_recovery_step_contracts(self):
        wf = (REPO / ".github/workflows/SDK-IB-CORE.yml").read_text(encoding="utf-8")
        for expected in (
            "name: Compile Firmware",
            "name: Verify and Package Device Firmware",
            "name: Upload Validated Firmware",
            "name: Upload ImageBuilder Artifact",
            "sdk-ib-build.py resolve",
            "sdk-ib-build.py fetch",
            "sdk-ib-build.py package",
            "release-evidence.py logic",
            "release-evidence.py publish",
        ):
            self.assertIn(expected, wf)


if __name__ == "__main__":
    unittest.main()
