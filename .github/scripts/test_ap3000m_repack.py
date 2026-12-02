"""Unit tests for AP3000M fast ImageBuilder repack overlay, patches, manifest and verification helpers."""
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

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
            staged = mod.stage_overlay(REPO, overlay, "AP3000M-immortalwrt-master-repack-test-1")
            self.assertEqual(len(staged), len(expected))
            for item in expected:
                dst = overlay / item["path"].lstrip("/")
                self.assertTrue(dst.is_file(), item["path"])
                self.assertEqual(dst.read_bytes(), (REPO / item["source"]).read_bytes())
            self.assertEqual(
                (overlay / "etc/ap3000m-build.tag").read_text(encoding="utf-8").strip(),
                "AP3000M-immortalwrt-master-repack-test-1",
            )
            sysupgrade = (overlay / "etc/sysupgrade.conf").read_text(encoding="utf-8")
            self.assertIn("/opt/open-box", sysupgrade)
            self.assertIn("/etc/ap3000m-backups", sysupgrade)
            for rel_link, _ in mod.RC_SYMLINKS:
                p = overlay / rel_link
                self.assertTrue(p.exists() or p.is_symlink(), rel_link)

    def test_packages_from_manifest_filters_pseudo_packages_dedups_and_excludes_replaced_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "test.manifest"
            manifest.write_text(
                "kernel - 6.18.1\n"
                "libc - 1.2.5\n"
                "dnsmasq-full - 2.91\n"
                "luci-app-fm350 - 1.2.0-r9\n"
                "luci-app-openclash - 0.46\n"
                "luci-app-fm350 - 1.2.0-r9\n",
                encoding="utf-8",
            )
            ib_info = (
                "Default Packages: base-files dnsmasq odhcpd-ipv6only\n"
                "Available Profiles:\n"
                "airpi_ap3000m:\n"
                "    Airpi AP3000M\n"
                "    Packages: kmod-mt7915e automount\n"
                "other_device:\n"
                "    Packages: kmod-other\n"
            )
            defaults = mod.default_packages_from_ib_info(ib_info, "airpi_ap3000m")
            self.assertEqual(defaults, ["base-files", "dnsmasq", "odhcpd-ipv6only", "kmod-mt7915e", "automount"])
            pkgs = mod.packages_from_manifest(manifest, ib_defaults=defaults)
            self.assertEqual(
                pkgs,
                [
                    "-dnsmasq",
                    "-dnsmasq-dhcpv6",
                    "-base-files",
                    "-odhcpd-ipv6only",
                    "-kmod-mt7915e",
                    "-automount",
                    "dnsmasq-full",
                    "luci-app-fm350",
                    "luci-app-openclash",
                ],
            )

    def test_write_ota_metadata_generates_matching_sha256sums_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            up = Path(tmp)
            img = up / "ap3000m-sysupgrade.bin"
            img.write_bytes(b"firmware-bytes")
            digest = mod.write_ota_metadata(up, img, "AP3000M-immortalwrt-master-repack-1", repo=REPO)
            sums = (up / "sha256sums").read_text(encoding="utf-8")
            self.assertIn(f"{digest}  ap3000m-sysupgrade.bin", sums)
            self.assertIn("  ap3000m-ota\n", sums)
            self.assertIn("  ap3000m-ota-update.json\n", sums)
            meta = json.loads((up / "ap3000m-ota-update.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["model"], "ap3000m")
            self.assertEqual(meta["tag"], "AP3000M-immortalwrt-master-repack-1")
            self.assertEqual(meta["asset"], "ap3000m-ota")
            self.assertEqual((up / "ap3000m-ota").read_bytes(), (REPO / "Scripts/AP3000M/ota/ap3000m-ota").read_bytes())

    def test_patch_single_device_imagebuilder_patches_image_mk_and_filogic_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            image_mk = tree / "include/image.mk"
            filogic_mk = tree / "target/linux/mediatek/image/filogic.mk"
            targetinfo = tree / "tmp/.targetinfo"
            image_mk.parent.mkdir(parents=True)
            filogic_mk.parent.mkdir(parents=True)
            targetinfo.parent.mkdir(parents=True)
            targetinfo.write_text("stale\n", encoding="utf-8")

            image_mk.write_text(
                "define Device/Check\n  ifndef IB\n"
                + mod.IMAGE_MK_PATCHES[0][1]
                + "  endif\nendef\n"
                "define Device/Build/kernel\n  ifndef IB\n"
                + mod.IMAGE_MK_PATCHES[1][1]
                + "  endif\nendef\n"
                "define Device/BuildSelected\n"
                + mod.IMAGE_MK_PATCHES[2][1]
                + "$(call Device/Build,$(1))\n  endif\nendef\n",
                encoding="utf-8",
            )
            filogic_mk.write_text(
                "define Device/airpi_ap3000m\n"
                "  DEVICE_VENDOR := Airpi\n"
                "  DEFAULT := n\n"
                "endef\n"
                "define Device/other_default_n\n"
                "  DEFAULT := n\n"
                "endef\n",
                encoding="utf-8",
            )

            self.assertTrue(mod.patch_single_device_imagebuilder(tree))
            self.assertFalse(targetinfo.exists())
            patched_img = image_mk.read_text(encoding="utf-8")
            for _, old, new in mod.IMAGE_MK_PATCHES:
                self.assertIn(new, patched_img)
                self.assertNotIn(old, patched_img)
            patched_filogic = filogic_mk.read_text(encoding="utf-8")
            self.assertNotIn("define Device/airpi_ap3000m\n  DEVICE_VENDOR := Airpi\n  DEFAULT := n\n", patched_filogic)
            self.assertIn("define Device/other_default_n\n  DEFAULT := n\nendef\n", patched_filogic)

            # Second run must be a clean no-op.
            self.assertFalse(mod.patch_single_device_imagebuilder(tree))

            # Drift in image.mk must fail closed.
            image_mk.write_text("define Device/Check\nendef\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                mod.patch_single_device_imagebuilder(tree)

    def test_verify_repacked_image_passes_tar_members_to_device_image(self):
        import sys
        scripts_dir = str(REPO / ".github/scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import device_image

        with tempfile.TemporaryDirectory() as tmp:
            tar_path = Path(tmp) / "repacked-sysupgrade.bin"
            with tarfile.open(tar_path, "w") as tf:
                for member_name, payload in (("sysupgrade-airpi_ap3000m/kernel", b"kern"),
                                             ("sysupgrade-airpi_ap3000m/root", b"root")):
                    info = tarfile.TarInfo(member_name)
                    info.size = len(payload)
                    tf.addfile(info, io.BytesIO(payload))

            captured = {}

            def fake_verify_payload(archive, kernel, root, data, repo, reports, tree=None):
                captured["kernel"] = kernel.name
                captured["root"] = root.name
                captured["has_build_source"] = any("build_source" in item for item in data["required_files"])
                captured["has_source"] = any("source" in item for item in data["required_files"])
                captured["tag"] = mod.os.environ.get("WRT_RELEASE_TAG")
                (reports / "verified-payload.json").write_text(
                    json.dumps({"dtb_compatible": ["airpi,ap3000m"], "verified_files": ["etc/ap3000m-build.tag"]}),
                    encoding="utf-8",
                )

            with patch.object(device_image, "verify_payload", side_effect=fake_verify_payload):
                evidence = mod.verify_repacked_image(REPO, tar_path, "AP3000M-immortalwrt-master-repack-test-1")

            self.assertEqual(evidence["dtb_compatible"], ["airpi,ap3000m"])
            self.assertEqual(evidence["verified_files"], ["etc/ap3000m-build.tag"])
            self.assertEqual(captured["kernel"], "sysupgrade-airpi_ap3000m/kernel")
            self.assertEqual(captured["root"], "sysupgrade-airpi_ap3000m/root")
            self.assertFalse(captured["has_build_source"])
            self.assertTrue(captured["has_source"])
            self.assertEqual(captured["tag"], "AP3000M-immortalwrt-master-repack-test-1")

    def test_private_sh_and_repack_workflow_contracts(self):
        private_sh = (REPO / "Scripts/AP3000M/private.sh").read_text(encoding="utf-8")
        self.assertIn('ap3000m-repack.py" patch-ib --tree .', private_sh)
        repack_wf = (REPO / ".github/workflows/AP3000M-Fast-Repack.yml").read_text(encoding="utf-8")
        self.assertIn('REPACK_TAG="AP3000M-immortalwrt-master-repack-', repack_wf)
        self.assertIn('--ib-dir "$IB_DIR"', repack_wf)


if __name__ == "__main__":
    unittest.main()
