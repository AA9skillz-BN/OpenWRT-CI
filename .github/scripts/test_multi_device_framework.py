"""End-to-end synthetic multi-device framework tests (profile discovery, multi-arch OpenClash, cleanup, lock refresh)."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from _test_helpers import REPO, load_module
import device_assets
import profile_registry

build = load_module("device-build.py", "multi_device_build")
openclash = load_module("openclash-core.py", "multi_openclash")
cleanup = load_module("release-cleanup.py", "multi_cleanup")
refresh = load_module("refresh-locks.py", "multi_refresh")


def _elf64_static(machine):
    binary = bytearray(128)
    binary[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHI", binary, 16, 2, machine, 1)
    struct.pack_into("<Q", binary, 32, 64)
    struct.pack_into("<HH", binary, 54, 56, 1)
    struct.pack_into("<IIQQQQQQ", binary, 64, 1, 5, 0, 0, 0, len(binary), len(binary), 4096)
    return bytes(binary)


class MultiDeviceFrameworkTests(unittest.TestCase):
    def test_profile_registry_discovers_multiple_devices_and_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdir = root / "Profiles"
            pdir.mkdir()
            (pdir / "sources.lock.json").write_text("{}", encoding="utf-8")
            (pdir / "packages.lock.json").write_text("{}", encoding="utf-8")
            (pdir / "AP3000M.json").write_text(
                json.dumps({
                    "title": "AirPi AP3000M",
                    "model_id": "ap3000m",
                    "workflow": ".github/workflows/AP3000M.yml",
                    "legacy_workflows": ["AP3000M-Fast-Repack.yml"],
                    "image_device": "airpi_ap3000m",
                    "supported_device": "airpi,ap3000m",
                    "target": "mediatek",
                    "subtarget": "filogic",
                }),
                encoding="utf-8",
            )
            (pdir / "X86_N100.json").write_text(
                json.dumps({
                    "title": "x86_64 N100",
                    "model_id": "x86-n100",
                    "workflow": ".github/workflows/X86_N100.yml",
                    "image_device": "generic",
                    "supported_device": "generic,x86-64",
                    "target": "x86",
                    "subtarget": "64",
                    "openclash_arch": "amd64",
                }),
                encoding="utf-8",
            )

            profiles = profile_registry.discover_profiles(root)
            self.assertEqual(sorted(profiles), ["AP3000M", "X86_N100"])
            wfs = profile_registry.device_workflows(root)
            self.assertEqual(wfs["AP3000M"], ".github/workflows/AP3000M.yml")
            self.assertEqual(wfs["X86_N100"], ".github/workflows/X86_N100.yml")
            self.assertEqual(profile_registry.profile_by_workflow(root, ".github/workflows/X86_N100.yml@refs/heads/main"), "X86_N100")

            models, workflows, patterns = profile_registry.models_and_workflows(root)
            self.assertEqual(models, {"ap3000m", "x86-n100"})
            self.assertIn("FAST-REPACK.yml", workflows["x86-n100"])
            self.assertIn("AP3000M-Fast-Repack.yml", workflows["ap3000m"])
            self.assertEqual(len(patterns), 2)

            for bad in ("", "../etc/passwd", "sources.lock", "NO_SUCH_BOARD"):
                with self.assertRaises(ValueError):
                    profile_registry.load_profile(root, bad)

    def test_multi_arch_openclash_core_supports_amd64_device_profile_and_lock_refresh(self):
        amd64_bin = _elf64_static(62)
        amd64_gz = gzip.compress(amd64_bin)
        amd64_sha = hashlib.sha256(amd64_gz).hexdigest()
        lock = {
            "repository": "MetaCubeX/mihomo",
            "arches": {
                "arm64": {
                    "tag": "v1.19.34",
                    "asset": "mihomo-linux-arm64-v1.19.34.gz",
                    "size": 100,
                    "sha256": "0" * 64,
                },
                "amd64": {
                    "tag": "v1.19.34",
                    "asset": "mihomo-linux-amd64-compatible-v1.19.34.gz",
                    "size": len(amd64_gz),
                    "sha256": amd64_sha,
                },
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Profiles").mkdir()
            (root / "Profiles/openclash-core.lock.json").write_text(json.dumps(lock), encoding="utf-8")
            (root / "Profiles/X86_N100.json").write_text(
                json.dumps({
                    "title": "x86_64 N100",
                    "model_id": "x86-n100",
                    "image_device": "generic",
                    "supported_device": "generic,x86-64",
                    "openclash_arch": "amd64",
                }),
                encoding="utf-8",
            )
            tree = root / "tree"
            pkg = tree / "package/luci-app-openclash"
            (pkg / "root/etc/config").mkdir(parents=True)
            (pkg / "Makefile").write_text("\ninclude $(INCLUDE_DIR)/package.mk\n", encoding="utf-8")
            (pkg / "root/etc/config/openclash").touch()

            def fake_fetch(url, _limit):
                return b"GPL-3.0\n" if url.endswith("/LICENSE") else amd64_gz

            with patch.object(openclash, "fetch", side_effect=fake_fetch):
                rec = openclash.install(root, tree, "locked", device="X86_N100", reports=root / "reports")
            self.assertEqual(rec["arch"], "amd64")
            self.assertEqual(rec["elf_machine"], 62)
            self.assertTrue((pkg / "root/usr/share/openclash/x86-n100-core.json").is_file())
            self.assertEqual((pkg / "root/etc/openclash/core/clash_meta").read_bytes(), amd64_bin)

            # Verify refresh-locks updates only the matching arch in multi-arch openclash-core.lock.json.
            new_report = dict(rec, tag="v1.19.35", asset="mihomo-linux-amd64-compatible-v1.19.35.gz", sha256="f" * 64)
            updated, changes = refresh.refresh_openclash_core_lock(lock, new_report)
            self.assertEqual(changes, ["openclash-core:amd64 v1.19.34 -> v1.19.35"])
            self.assertEqual(updated["arches"]["arm64"]["tag"], "v1.19.34")
            self.assertEqual(updated["arches"]["amd64"]["tag"], "v1.19.35")

    def test_device_build_and_assets_work_for_arbitrary_second_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Profiles").mkdir()
            (root / "Config").mkdir()
            (root / "Config/BASE.txt").write_text("CONFIG_CCACHE=y\n", encoding="utf-8")
            (root / "Devices/DEMO_X86/files").mkdir(parents=True)
            (root / "Devices/DEMO_X86/config.txt").write_text(
                "CONFIG_TARGET_x86=y\nCONFIG_TARGET_x86_64=y\n"
                "CONFIG_TARGET_DEVICE_x86_64_DEVICE_generic=y\n"
                "CONFIG_PACKAGE_luci-theme-zwrt=y\n",
                encoding="utf-8",
            )
            (root / "Devices/DEMO_X86/files/zwrt-ota.env").write_text('ZWRT_OTA_MODEL="demo-x86"\n', encoding="utf-8")
            profile = {
                "title": "Demo x86",
                "model_id": "demo-x86",
                "target": "x86",
                "subtarget": "64",
                "image_device": "generic",
                "supported_device": "generic,x86-64",
                "device_symbol": "CONFIG_TARGET_DEVICE_x86_64_DEVICE_generic",
                "config_fragments": ["Config/BASE.txt"],
                "required_packages": ["luci-theme-zwrt"],
                "build_tag_file": "/etc/zwrt-build.tag",
                "sysupgrade_keep": ["/etc/zwrt-ota-backups"],
                "rc_symlinks": [["etc/rc.d/S99zwrt-ota-boot", "../init.d/zwrt-ota-boot"]],
                "required_files": [{"path": "/etc/zwrt-ota.env", "source": "Devices/DEMO_X86/files/zwrt-ota.env"}],
            }
            (root / "Profiles/DEMO_X86.json").write_text(json.dumps(profile), encoding="utf-8")

            tree = root / "tree"
            tree.mkdir()
            loaded = build.profile(root, "DEMO_X86")
            build.merge_config(root, tree, "DEMO_X86", loaded)
            build.check_config(tree, loaded)
            staged = device_assets.stage_base_files(root, tree, "DEMO_X86-tag-1", profile_name="DEMO_X86")
            self.assertEqual(staged, ["/etc/zwrt-ota.env"])
            self.assertTrue((tree / "package/base-files/files/etc/zwrt-build.tag").is_file())
            self.assertIn("/etc/zwrt-ota-backups", (tree / "package/base-files/files/etc/sysupgrade.conf").read_text(encoding="utf-8"))

    def test_ap3000m_profile_declares_all_twelve_zwrt_standalone_plugins(self):
        profile = profile_registry.load_profile(REPO, "AP3000M")
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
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
        ):
            self.assertIn(key, profile["packages"])
            self.assertIn(key, profile["repack_plugins"])
            self.assertIn(key, locks)
            self.assertTrue(locks[key].get("repack_prefix"), key)
            self.assertTrue(locks[key]["url"].startswith("https://github.com/AA9skillz-BN/"), key)


if __name__ == "__main__":
    unittest.main()
