"""Unit tests for AP3000M fast ImageBuilder repack overlay, patches, manifest, assets, and verification helpers."""
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from _test_helpers import REPO, load_module

mod = load_module("ap3000m-repack.py")


class Ap3000mRepackTests(unittest.TestCase):
    def test_stage_overlay_populates_all_profile_source_files_links_and_appends_base_sysupgrade(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        expected = [item for item in profile["required_files"] if item.get("source")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ib_dir = root / "ib"
            pkg_dir = ib_dir / "packages"
            pkg_dir.mkdir(parents=True)
            # Build a realistic base-files .ipk (tar.gz containing data.tar.gz -> ./etc/sysupgrade.conf).
            data_buf = io.BytesIO()
            with tarfile.open(fileobj=data_buf, mode="w:gz") as data_tar:
                upstream_conf = b"# Upstream base-files entries\n/etc/example.keep\n/opt/open-box\n"
                info = tarfile.TarInfo("./etc/sysupgrade.conf")
                info.size = len(upstream_conf)
                data_tar.addfile(info, io.BytesIO(upstream_conf))
            data_bytes = data_buf.getvalue()
            with tarfile.open(pkg_dir / "base-files_1600-r1_aarch64_cortex-a53.ipk", "w:gz") as ipk:
                info = tarfile.TarInfo("./data.tar.gz")
                info.size = len(data_bytes)
                ipk.addfile(info, io.BytesIO(data_bytes))

            overlay = root / "overlay"
            staged = mod.stage_overlay(REPO, overlay, "AP3000M-immortalwrt-master-repack-test-1", ib_dir=ib_dir)
            self.assertEqual(len(staged), len(expected))
            for item in expected:
                dst = overlay / item["path"].lstrip("/")
                self.assertTrue(dst.is_file(), item["path"])
                self.assertEqual(dst.read_bytes(), (REPO / item["source"]).read_bytes())
            self.assertEqual(
                (overlay / "etc/ap3000m-build.tag").read_text(encoding="utf-8").strip(),
                "AP3000M-immortalwrt-master-repack-test-1",
            )
            sysupgrade_lines = (overlay / "etc/sysupgrade.conf").read_text(encoding="utf-8").splitlines()
            self.assertIn("/etc/example.keep", sysupgrade_lines)
            self.assertEqual(sysupgrade_lines.count("/opt/open-box"), 1)
            self.assertIn("/etc/zwrt-ota-backups", sysupgrade_lines)
            self.assertIn("/etc/zwrt-ota-post.sh", sysupgrade_lines)
            for rel_link, _ in mod.RC_SYMLINKS:
                p = overlay / rel_link
                self.assertTrue(p.exists() or p.is_symlink(), rel_link)

    def test_stage_base_files_matches_profile_without_luci_dash_conflict(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            bf = tree / "package/base-files/files"
            (bf / "etc").mkdir(parents=True)
            (bf / "etc/sysupgrade.conf").write_text("# upstream\n/etc/upstream.conf\n", encoding="utf-8")
            staged = mod.ap3000m_assets.stage_base_files(REPO, tree, "AP3000M-tag-1")
            self.assertTrue(staged)
            # LuCI dashboard files belong in their own package, not package/base-files/files.
            self.assertFalse((bf / "www/luci-static/resources/view/ap3000m-dash/overview.js").exists())
            self.assertTrue((tree / "package/luci-app-ap3000m-dash/Makefile").is_file())
            self.assertTrue((tree / "package/luci-app-ap3000m-dash/htdocs/luci-static/resources/view/ap3000m-dash/overview.css").is_file())
            self.assertTrue((bf / "etc/zwrt-ota.env").is_file())
            sysupgrade = (bf / "etc/sysupgrade.conf").read_text(encoding="utf-8").splitlines()
            self.assertIn("/etc/upstream.conf", sysupgrade)
            for entry in mod.SYSUPGRADE_KEEP:
                self.assertIn(entry, sysupgrade)
            for item in profile["required_files"]:
                src = item.get("source")
                if src and not src.startswith(mod.ap3000m_assets.PACKAGE_OWNED_PREFIXES):
                    self.assertTrue((bf / item["path"].lstrip("/")).is_file(), item["path"])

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
            )
            defaults = mod.default_packages_from_ib_info(ib_info)
            self.assertEqual(defaults, ["base-files", "dnsmasq", "odhcpd-ipv6only"])
            pkgs = mod.packages_from_manifest(manifest, ib_defaults=defaults)
            self.assertEqual(
                pkgs,
                [
                    "-dnsmasq",
                    "-dnsmasq-dhcpv6",
                    "-base-files",
                    "-odhcpd-ipv6only",
                    "dnsmasq-full",
                    "luci-app-fm350",
                    "luci-app-openclash",
                ],
            )

    def test_write_ota_metadata_generates_matching_sha256sums_provenance_and_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            up = root / "upload"
            up.mkdir()
            img = up / "ap3000m-sysupgrade.bin"
            img.write_bytes(b"firmware-bytes")
            manifest = root / "ap3000m.manifest"
            manifest.write_text("luci-app-fm350 - 1.2.0\n", encoding="utf-8")
            cfg = root / ".config"
            cfg.write_text("CONFIG_TARGET_mediatek=y\n", encoding="utf-8")
            notes = root / "release-notes.md"
            tag = "AP3000M-immortalwrt-master-repack-26.12.04-12.00.00-100-1"
            ota_overlay = root / "ota-overlay"
            mod.ap3000m_assets.write_text(ota_overlay / "usr/sbin/zwrt-ota", "#!/bin/sh\necho ota\n")
            mod.ap3000m_assets.write_text(ota_overlay / "usr/share/zwrt-ota/runtime-abi", "2\n")

            digest = mod.write_ota_metadata(
                up,
                img,
                tag,
                repo=REPO,
                manifest_path=manifest,
                config_path=cfg,
                ci_commit="a" * 40,
                notes_path=notes,
                base_run_id="888",
                base_attempt="2",
                source_info="immortalwrt",
                source_branch="master",
                ref_name="main",
                zwrt_ota_info={"mode": "locked", "commit": "6" * 40, "files": ["/usr/sbin/zwrt-ota"], "fallback": False},
                ota_source=ota_overlay,
            )
            sums = (up / "sha256sums").read_text(encoding="utf-8")
            self.assertIn(f"{digest}  ap3000m-sysupgrade.bin", sums)
            self.assertIn("  zwrt-ota\n", sums)
            self.assertIn("  zwrt-ota-update.json\n", sums)
            self.assertIn(f"  Config-{tag}.txt\n", sums)
            self.assertIn("  ci-commit.txt\n", sums)
            self.assertIn("  ap3000m.manifest\n", sums)
            meta = json.loads((up / "zwrt-ota-update.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["runtime_abi"], "2")
            self.assertEqual(meta["model"], "zwrt")
            self.assertEqual(meta["asset"], "zwrt-ota")
            self.assertEqual(meta["tag"], tag)
            notes_text = notes.read_text(encoding="utf-8")
            self.assertIn("<!-- firmware-model: ap3000m -->", notes_text)
            self.assertIn("AA9skillz-BN/luci-app-zwrt-ota", notes_text)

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
            self.assertFalse(mod.patch_single_device_imagebuilder(tree))

            image_mk.write_text("define Device/Check\nendef\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                mod.patch_single_device_imagebuilder(tree)

    def test_verify_repacked_image_enforces_manifest_fwtool_and_payload(self):
        import device_image

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tar_path = root / "repacked-sysupgrade.bin"
            with tarfile.open(tar_path, "w") as tf:
                for member_name, payload in (("sysupgrade-airpi_ap3000m/kernel", b"kern"),
                                             ("sysupgrade-airpi_ap3000m/root", b"root")):
                    info = tarfile.TarInfo(member_name)
                    info.size = len(payload)
                    tf.addfile(info, io.BytesIO(payload))
            manifest = root / "ok.manifest"
            manifest.write_text("".join(f"{p} - 1.0\n" for p in profile["required_packages"]), encoding="utf-8")
            bad_manifest = root / "bad.manifest"
            bad_manifest.write_text("ttyd - 1.0\n", encoding="utf-8")
            fwtool = root / "fwtool"
            fwtool.write_text("#!/bin/sh\n", encoding="utf-8")

            fw_meta = {"supported_devices": ["airpi,ap3000m"], "version": {"target": "mediatek/filogic"}}
            def fake_subproc(cmd, check=True):
                Path(cmd[2]).write_text(json.dumps(fw_meta), encoding="utf-8")

            def fake_verify_payload(archive, kernel, root_m, data, repo, reports, tree=None):
                (reports / "verified-payload.json").write_text(
                    json.dumps({"dtb_compatible": ["airpi,ap3000m"], "verified_files": ["etc/ap3000m-build.tag"]}),
                    encoding="utf-8",
                )

            with patch.object(mod.subprocess, "run", side_effect=fake_subproc), \
                 patch.object(device_image, "verify_payload", side_effect=fake_verify_payload):
                evidence = mod.verify_repacked_image(
                    REPO, tar_path, "AP3000M-immortalwrt-master-repack-test-1",
                    manifest_path=manifest, fwtool_path=fwtool,
                )
            self.assertEqual(evidence["dtb_compatible"], ["airpi,ap3000m"])

            # Missing required package must be rejected.
            with self.assertRaisesRegex(ValueError, "required_packages"):
                mod.verify_repacked_image(REPO, tar_path, "AP3000M-test", manifest_path=bad_manifest)

            # Wrong fwtool device must be rejected.
            fw_meta["supported_devices"] = ["example,wrong-board"]
            with patch.object(mod.subprocess, "run", side_effect=fake_subproc), \
                 self.assertRaisesRegex(ValueError, "wrong supported_devices"):
                mod.verify_repacked_image(REPO, tar_path, "AP3000M-test", manifest_path=manifest, fwtool_path=fwtool)

    def test_private_sh_and_repack_workflow_contracts(self):
        private_sh = (REPO / "Scripts/AP3000M/private.sh").read_text(encoding="utf-8")
        self.assertIn('ap3000m-repack.py" patch-ib --tree .', private_sh)
        self.assertIn('ap3000m_assets.py" stage-base-files', private_sh)
        repack_wf = (REPO / ".github/workflows/AP3000M-Fast-Repack.yml").read_text(encoding="utf-8")
        self.assertIn("ap3000m-repack.py select-base", repack_wf)
        self.assertIn("ZWRT_THEME_MODE", repack_wf)
        self.assertIn("ZWRT_OTA_MODE", repack_wf)
        self.assertIn("--zwrt-ota-mode", repack_wf)
        self.assertIn("ZWRT_FAN_MODE", repack_wf)
        self.assertIn("--zwrt-fan-mode", repack_wf)
        self.assertIn("ZWRT_TURBOACC_MODE", repack_wf)
        self.assertIn("--zwrt-turboacc-mode", repack_wf)
        self.assertIn("--fwtool", repack_wf)
        self.assertIn("--ib-dir \"$IB_DIR\"", repack_wf)
        self.assertIn("release-evidence.py logic", repack_wf)
        self.assertNotIn("gh release create", repack_wf)


if __name__ == "__main__":
    unittest.main()
