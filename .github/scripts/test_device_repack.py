"""Unit tests for multi-device fast ImageBuilder repack overlay, declarative plugins, patches, manifest, and verification."""
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from _test_helpers import REPO, load_module

mod = load_module("device-repack.py")


class DeviceRepackTests(unittest.TestCase):
    def test_stage_overlay_populates_all_profile_source_files_links_and_appends_base_sysupgrade(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        expected = [item for item in profile["required_files"] if item.get("source")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ib_dir = root / "ib"
            pkg_dir = ib_dir / "packages"
            pkg_dir.mkdir(parents=True)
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
            staged = mod.stage_overlay(REPO, overlay, "AP3000M-immortalwrt-master-repack-test-1", device="AP3000M", ib_dir=ib_dir)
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
            for rel_link, _ in profile["rc_symlinks"]:
                p = overlay / rel_link
                self.assertTrue(p.exists() or p.is_symlink(), rel_link)

    def test_stage_base_files_populates_device_files_and_cleans_legacy_paths(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            bf = tree / "package/base-files/files"
            (bf / "etc/init.d").mkdir(parents=True)
            (bf / "etc/sysupgrade.conf").write_text("# upstream\n/etc/upstream.conf\n", encoding="utf-8")
            (bf / "etc/init.d/ap3000m-rdnis-guard").write_text("legacy\n", encoding="utf-8")

            staged = mod.device_assets.stage_base_files(REPO, tree, "AP3000M-tag-1", profile_name="AP3000M")
            self.assertTrue(staged)
            self.assertFalse((bf / "etc/init.d/ap3000m-rdnis-guard").exists())
            self.assertTrue((bf / "etc/zwrt-ota.env").is_file())
            sysupgrade = (bf / "etc/sysupgrade.conf").read_text(encoding="utf-8").splitlines()
            self.assertIn("/etc/upstream.conf", sysupgrade)
            for entry in profile["sysupgrade_keep"]:
                self.assertIn(entry, sysupgrade)
            for item in profile["required_files"]:
                if item.get("source"):
                    self.assertTrue((bf / item["path"].lstrip("/")).is_file(), item["path"])

    def test_parse_plugin_overrides_validates_keys_and_modes(self):
        allowed = ["zwrt", "zwrt-dash", "zwrt-ota"]
        self.assertEqual(mod.parse_plugin_overrides("", allowed), {})
        self.assertEqual(
            mod.parse_plugin_overrides("zwrt=locked, zwrt-dash=base", allowed),
            {"zwrt": "locked", "zwrt-dash": "base"},
        )
        with self.assertRaisesRegex(ValueError, "Unknown repack plugin override"):
            mod.parse_plugin_overrides("unknown=locked", allowed)
        with self.assertRaisesRegex(ValueError, "Unsupported mode"):
            mod.parse_plugin_overrides("zwrt=invalid", allowed)
        with self.assertRaisesRegex(ValueError, "expected key=mode"):
            mod.parse_plugin_overrides("zwrt", allowed)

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
            mod.device_assets.write_text(ota_overlay / "usr/sbin/zwrt-ota", "#!/bin/sh\necho ota\n")
            mod.device_assets.write_text(ota_overlay / "usr/share/zwrt-ota/runtime-abi", "2\n")

            plugins_info = {
                "zwrt-ota": {
                    "label": "ZWRT OTA",
                    "url": "https://github.com/AA9skillz-BN/luci-app-zwrt-ota.git",
                    "mode": "locked",
                    "commit": "6" * 40,
                    "files": ["/usr/sbin/zwrt-ota"],
                    "fallback": False,
                },
                "zwrt-dash": {
                    "label": "ZWRT 仪表盘",
                    "url": "https://github.com/AA9skillz-BN/luci-app-zwrt-dash.git",
                    "mode": "latest",
                    "commit": "e" * 40,
                    "files": ["/www/luci-static/resources/view/zwrt-dash/overview.js"],
                    "fallback": False,
                },
            }

            digest = mod.write_ota_metadata(
                up,
                img,
                tag,
                repo=REPO,
                device="AP3000M",
                manifest_path=manifest,
                config_path=cfg,
                ci_commit="a" * 40,
                notes_path=notes,
                base_run_id="888",
                base_attempt="2",
                source_info="immortalwrt",
                source_branch="master",
                ref_name="main",
                plugins_info=plugins_info,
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
            self.assertIn("AA9skillz-BN/luci-app-zwrt-dash", notes_text)

    def test_patch_single_device_imagebuilder_patches_image_mk_and_target_mk_idempotently(self):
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
                    device="AP3000M", manifest_path=manifest, fwtool_path=fwtool,
                )
            self.assertEqual(evidence["dtb_compatible"], ["airpi,ap3000m"])

            with self.assertRaisesRegex(ValueError, "required_packages"):
                mod.verify_repacked_image(REPO, tar_path, "AP3000M-test", device="AP3000M", manifest_path=bad_manifest)

            fw_meta["supported_devices"] = ["example,wrong-board"]
            with patch.object(mod.subprocess, "run", side_effect=fake_subproc), \
                 self.assertRaisesRegex(ValueError, "wrong supported_devices"):
                mod.verify_repacked_image(REPO, tar_path, "AP3000M-test", device="AP3000M", manifest_path=manifest, fwtool_path=fwtool)

    def test_private_sh_and_unified_fast_repack_workflow_contracts(self):
        private_sh = (REPO / "Devices/AP3000M/hooks/private.sh").read_text(encoding="utf-8")
        self.assertIn('device-repack.py" patch-ib --device AP3000M', private_sh)
        self.assertIn('device_assets.py" stage-base-files', private_sh)
        self.assertIn('openclash-core.py" --device AP3000M', private_sh)

        repack_wf = (REPO / ".github/workflows/FAST-REPACK.yml").read_text(encoding="utf-8")
        self.assertFalse((REPO / ".github/workflows/AP3000M-Fast-Repack.yml").exists())
        self.assertIn("device-repack.py select-base", repack_wf)
        self.assertIn("ZWRT_PLUGINS_MODE", repack_wf)
        self.assertIn("PLUGIN_OVERRIDES", repack_wf)
        self.assertIn("--plugins-mode", repack_wf)
        self.assertIn("--fwtool", repack_wf)
        self.assertIn('--ib-dir "$IB_DIR"', repack_wf)
        self.assertIn("release-evidence.py logic", repack_wf)
        self.assertIn("--plugins-meta /mnt/repack_ib/repack-plugins.json", repack_wf)
        self.assertNotIn("gh release create", repack_wf)

    @unittest.skipUnless(os.name != "nt", "POSIX shell execution required")
    def test_fast_repack_manifest_fallback_excludes_packages_manifest(self):
        repack_wf = (REPO / ".github/workflows/FAST-REPACK.yml").read_text(encoding="utf-8")
        self.assertIn('! -name "Packages.manifest"', repack_wf)
        self.assertIn('! -path "*/packages/*"', repack_wf)
        # Extract the exact manifest discovery lines and run them against a tree with Packages.manifest.
        lines = repack_wf.splitlines()
        start = next(i for i, line in enumerate(lines) if "repacked_manifest=$(find" in line)
        snippet = "\n".join(line.strip() for line in lines[start:start + 4]) + '\nprintf "%s" "$repacked_manifest"\n'
        with tempfile.TemporaryDirectory() as tmp:
            ib_dir = Path(tmp)
            target_dir = ib_dir / "bin/targets/mediatek/filogic"
            (target_dir / "packages").mkdir(parents=True)
            (target_dir / "packages/Packages.manifest").write_text("Package: foo\n", encoding="utf-8")
            real_manifest = target_dir / "zwrt-snapshot-r0-mediatek-filogic.manifest"
            real_manifest.write_text("base-files - 1\n", encoding="utf-8")
            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", snippet],
                env=dict(os.environ, IB_DIR=str(ib_dir), IMAGE_DEVICE="airpi_ap3000m"),
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(Path(proc.stdout).resolve(), real_manifest.resolve())

    def test_expand_plugin_root_files_maps_root_htdocs_ucode_skips_hidden_and_binds_menu(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            pkg = tree / "package/luci-app-demo"
            files = {
                "root/usr/sbin/demo-ctl": "#!/bin/sh\n",
                "root/etc/config/demo": "config demo\n",
                "root/usr/share/luci/menu.d/luci-app-demo.json": "{}\n",
                "htdocs/luci-static/resources/view/demo/overview.js": "view\n",
                "ucode/template/themes/demo/header.ut": "tpl\n",
                "root/.DS_Store": "junk\n",
                "htdocs/__pycache__/junk.pyc": "junk\n",
            }
            for rel, content in files.items():
                p = pkg / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
            spec = {
                "key": "demo",
                "build_root": "package/luci-app-demo",
                "menu_path": "/usr/share/luci/menu.d/luci-app-demo.json",
                "luci_view_entry": "admin/system/demo",
            }
            expanded = mod.device_assets.expand_plugin_root_files(tree, spec)
            by_path = {item["path"]: item for item in expanded}
            self.assertEqual(
                set(by_path),
                {
                    "/usr/sbin/demo-ctl",
                    "/etc/config/demo",
                    "/usr/share/luci/menu.d/luci-app-demo.json",
                    "/www/luci-static/resources/view/demo/overview.js",
                    "/usr/share/ucode/luci/template/themes/demo/header.ut",
                },
            )
            self.assertTrue(by_path["/usr/sbin/demo-ctl"].get("executable"))
            self.assertFalse(by_path["/etc/config/demo"].get("executable", False))
            self.assertEqual(
                by_path["/usr/share/luci/menu.d/luci-app-demo.json"]["luci_view_entry"],
                "admin/system/demo",
            )
            self.assertEqual(
                by_path["/usr/share/luci/menu.d/luci-app-demo.json"]["luci_view_build_root"],
                "package/luci-app-demo/htdocs/luci-static/resources/view",
            )

    def test_verify_repacked_image_checks_synced_bytes_and_base_plugin_menus(self):
        import device_image

        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(profile.get("required_plugin_roots", ())), 13)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tar_path = root / "repacked-sysupgrade.bin"
            with tarfile.open(tar_path, "w") as tf:
                for member_name, payload in (("sysupgrade-airpi_ap3000m/kernel", b"kern"),
                                             ("sysupgrade-airpi_ap3000m/root", b"root")):
                    info = tarfile.TarInfo(member_name)
                    info.size = len(payload)
                    tf.addfile(info, io.BytesIO(payload))
            overlay = root / "overlay"
            (overlay / "www/luci-static/resources/zwrt_dash").mkdir(parents=True)
            (overlay / "www/luci-static/resources/zwrt_dash/motion.js").write_text("// motion\n", encoding="utf-8")
            (overlay / "usr/share/luci/menu.d").mkdir(parents=True)
            (overlay / "usr/share/luci/menu.d/luci-app-zwrt-dash.json").write_text("{}\n", encoding="utf-8")

            plugins_meta = {
                "zwrt-dash": {
                    "commit": "a" * 40,
                    "mode": "latest",
                    "staged_entries": [
                        {"path": "/www/luci-static/resources/zwrt_dash/motion.js"},
                        {
                            "path": "/usr/share/luci/menu.d/luci-app-zwrt-dash.json",
                            "luci_view_entry": "admin/status/dashboard",
                        },
                    ],
                },
                "zwrt-ota": {"commit": None, "mode": "base", "staged_entries": []},
            }
            captured = {}

            def fake_verify_payload(archive, kernel, root_m, data, repo, reports, tree=None):
                captured["data"] = data
                captured["tree"] = tree
                (reports / "verified-payload.json").write_text(
                    json.dumps({"dtb_compatible": ["airpi,ap3000m"], "verified_files": []}),
                    encoding="utf-8",
                )

            with patch.object(device_image, "verify_payload", side_effect=fake_verify_payload):
                mod.verify_repacked_image(
                    REPO, tar_path, "AP3000M-repack-test",
                    device="AP3000M", overlay_dir=overlay, plugins_meta=plugins_meta,
                )

            by_path = {item["path"]: item for item in captured["data"]["required_files"]}
            # Synced plugin file is byte-verified against overlay
            self.assertEqual(
                by_path["/www/luci-static/resources/zwrt_dash/motion.js"].get("build_source"),
                "www/luci-static/resources/zwrt_dash/motion.js",
            )
            self.assertEqual(
                by_path["/usr/share/luci/menu.d/luci-app-zwrt-dash.json"].get("luci_view_build_root"),
                "www/luci-static/resources/view",
            )
            # Unsynced base/fm350 plugins still enforce menu.d + LuCI view existence + fm350d ELF
            self.assertEqual(
                by_path["/usr/share/luci/menu.d/luci-app-zwrt-ota.json"].get("luci_view_entry"),
                "admin/system/zwrt-ota",
            )
            self.assertNotIn("build_source", by_path["/usr/share/luci/menu.d/luci-app-zwrt-ota.json"])
            self.assertEqual(
                by_path["/usr/share/luci/menu.d/luci-app-zwrt-fm350.json"].get("luci_view_entry"),
                "admin/modem/fm350/overview",
            )
            self.assertEqual(by_path["/usr/sbin/fm350d"].get("elf_machine"), 183)


if __name__ == "__main__":
    unittest.main()
