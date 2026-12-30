"""Regression checks for credentials, source snapshots and final image content."""
import io
import json
import os
from pathlib import Path
import re
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import yaml
import device_image

from _test_helpers import REPO, load_module

sources = load_module("device-sources.py")


class PipelineTests(unittest.TestCase):
    def test_cache_maintenance_cannot_gate_verified_firmware_publication(self):
        data = yaml.safe_load((REPO / ".github/workflows/DEVICE-CORE.yml").read_text(encoding="utf-8"))
        steps = {step.get("name"): step for step in data["jobs"]["core"]["steps"]}
        for name in ("Seal Installed Toolchain Cache", "Save Exact Toolchain Cache", "Save Downloads",
                     "Save Compiler Cache", "Save Cargo Crate Cache", "Report Toolchain Cache Reuse",
                     "Restore Exact Toolchain Cache", "Restore Cargo Crate Cache"):
            self.assertTrue(steps[name]["continue-on-error"], name)
        self.assertNotIn("continue-on-error", steps["Verify and Package Device Firmware"])
        self.assertIn("steps.device-dl.outputs.cache-hit != 'true'", steps["Save Downloads"]["if"])
        self.assertEqual(steps["Restore Downloads"]["with"]["key"], "${{steps.device-cache.outputs.dl}}")
        self.assertEqual(steps["Save Downloads"]["with"]["key"], "${{steps.device-cache.outputs.dl}}")
        self.assertIn("bad_toolchain_key", data["jobs"]["device-cache-rollover"]["if"])

    def test_builder_has_no_publication_credentials(self):
        data = yaml.safe_load((REPO / ".github/workflows/DEVICE-CORE.yml").read_text(encoding="utf-8"))
        builder = data["jobs"]["core"]
        self.assertEqual(builder["permissions"], {"contents": "read", "actions": "read"})
        self.assertNotIn("GITHUB_TOKEN", data["env"])
        identity = data["jobs"]["prepare-release"]
        self.assertEqual(builder["needs"], "prepare-release")
        self.assertFalse(any("checkout@" in step.get("uses", "") for step in identity["steps"]))
        initialize = next(step for step in identity["steps"] if step.get("id") == "identity")["run"]
        self.assertIn("$GITHUB_REF\" != 'refs/heads/main'", initialize)
        self.assertIn('WRT_RELEASE_TAG="preview-$WRT_RELEASE_TAG"', initialize)
        for step in builder["steps"]:
            if step.get("name") in ("Apply Device Source and Files", "Load Verified Configuration Preview"):
                # This job's contents:read token authenticates public release API
                # requests; it cannot publish. Keep the exception step-scoped.
                self.assertEqual(step.get("env"), {"GH_TOKEN": "${{secrets.GITHUB_TOKEN}}"})
                self.assertNotIn("secrets.GITHUB_TOKEN", json.dumps({k: v for k, v in step.items() if k != "env"}))
            else:
                self.assertNotIn("secrets.GITHUB_TOKEN", json.dumps(step))
            if "checkout@" in step.get("uses", ""):
                self.assertFalse(step["with"]["persist-credentials"])
        publisher = data["jobs"]["publish"]
        self.assertEqual(publisher["permissions"], {"contents": "write", "actions": "read"})
        checkout = next(step for step in publisher["steps"] if "checkout@" in step.get("uses", ""))
        self.assertEqual(checkout["with"]["ref"], "${{ github.sha }}")
        self.assertFalse(checkout["with"]["persist-credentials"])
        self.assertIn("inputs.WRT_PUBLISH", publisher["if"])

    def test_every_device_uses_isolated_core(self):
        import profile_registry
        for name, prof in profile_registry.discover_profiles(REPO).items():
            wf_path = REPO / profile_registry.workflow_path(name, prof)
            data = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
            self.assertTrue(
                all(job["uses"].endswith("/DEVICE-CORE.yml") for job in data["jobs"].values()),
                name,
            )

    def test_publish_jobs_preserve_isolation_and_sdk_ib_core_removed(self):
        self.assertFalse((REPO / ".github/workflows/SDK-IB-CORE.yml").exists())
        self.assertFalse((REPO / ".github/scripts/sdk-ib-build.py").exists())
        self.assertFalse((REPO / ".github/scripts/test_sdk_ib_build.py").exists())
        for wf_name in ("DEVICE-CORE.yml", "RELEASE-EXISTING.yml", "FAST-REPACK.yml"):
            wf = yaml.safe_load((REPO / ".github/workflows" / wf_name).read_text(encoding="utf-8"))
            pub = wf["jobs"]["publish"]
            self.assertEqual(pub["permissions"], {"contents": "write", "actions": "read"}, wf_name)
            checkout = next(step for step in pub["steps"] if "checkout@" in step.get("uses", ""))
            sparse = checkout["with"].get("sparse-checkout", "")
            self.assertIn(".github/scripts", sparse, wf_name)
            self.assertIn("Profiles", sparse, wf_name)

    def test_workflow_shell_scripts_are_executable_or_invoked_via_bash(self):
        pattern = re.compile(r"\.github/scripts/[\w.-]+\.sh\b")
        for wf in sorted((REPO / ".github/workflows").glob("*.yml")):
            data = yaml.safe_load(wf.read_text(encoding="utf-8"))
            for job in (data.get("jobs") or {}).values():
                for step in job.get("steps") or []:
                    run = step.get("run") or ""
                    for line in run.splitlines():
                        stripped = line.strip()
                        if not stripped.startswith("#") and pattern.search(stripped):
                            self.assertTrue(
                                stripped.startswith(("bash ", "sh ")),
                                f"{wf.name}: invoke {stripped!r} via bash/sh",
                            )
        for sh_file in sorted((REPO / ".github/scripts").glob("*.sh")):
            if os.name != "nt":
                self.assertTrue(sh_file.stat().st_mode & 0o111, f"{sh_file.name} must have +x bit")

    def test_version_lock_does_not_follow_a_different_source_silently(self):
        with self.assertRaisesRegex(ValueError, "source differs"):
            sources.resolve(REPO, "AP3000M", "https://github.com/openwrt/openwrt.git", "main", "locked")

    def test_feed_lock_replaces_branch_with_exact_commit(self):
        lock = {"packages": {"url": "https://example.test/packages.git", "commit": "a" * 40}}
        result = sources.feed_config("src-git packages https://example.test/packages.git;master\n"
                                     "src-git video https://example.test/video\n", lock)
        self.assertEqual(result, "src-git packages https://example.test/packages.git^" + "a" * 40 + "\n")
        with self.assertRaisesRegex(ValueError, "feed set"):
            sources.feed_config("", lock)
        with self.assertRaisesRegex(ValueError, "URL differs"):
            sources.feed_config("src-git packages https://wrong.test/packages.git", lock)

    def test_every_source_and_feed_is_locked_to_a_full_commit(self):
        data = json.loads((REPO / "Profiles/sources.lock.json").read_text())
        self.assertEqual(set(data), {"AP3000M"})
        for item in data.values():
            sources.sha(item["commit"])
            self.assertTrue(item["feeds"])
            for feed in item["feeds"].values():
                sources.sha(feed["commit"])

    def test_wrong_final_ubi_partition_is_rejected(self):
        data = {"supported_device": "example,nand-board", "ubi_reg": [0x5c0000, 0x1da40000]}
        def fdt(*args):
            if "-l" in args:
                return "partition@5c0000" if args[-1] == "/" else ""
            return {"compatible": "example,nand-board mediatek,mt7981", "label": "ubi",
                    "reg": "5c0000 4000000"}[args[-1]]
        with patch.object(device_image, "output", side_effect=fdt), self.assertRaisesRegex(ValueError, "wrong UBI"):
            device_image.check_dtb(Path("fixture.dtb"), data)

    def test_correct_final_ubi_partition_is_accepted(self):
        data = {"supported_device": "example,nand-board", "ubi_reg": [0x5c0000, 0x1da40000]}
        def fdt(*args):
            if "-l" in args:
                return "partition@5c0000" if args[-1] == "/" else ""
            return {"compatible": "example,nand-board mediatek,mt7981", "label": "ubi",
                    "reg": "5c0000 1da40000"}[args[-1]]
        with patch.object(device_image, "output", side_effect=fdt):
            self.assertIn("example,nand-board", device_image.check_dtb(Path("fixture.dtb"), data))


    def test_missing_script_in_final_rootfs_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "image.tar"
            with tarfile.open(image, "w") as archive:
                for name in ("kernel", "root"):
                    item = tarfile.TarInfo("sysupgrade-device/" + name)
                    item.size = 4
                    archive.addfile(item, io.BytesIO(b"test"))
            data = {"required_files": [{"path": "/usr/sbin/missing"}], "build_tag_file": "/etc/build.tag"}
            answers = ["config-1", "fdt-1", "kernel-1 fdt-1"]
            with tarfile.open(image) as archive, patch.object(device_image, "output", side_effect=answers), \
                 patch.object(device_image, "check_dtb", return_value=["device"]), \
                 patch.object(device_image.subprocess, "run"), self.assertRaisesRegex(ValueError, "missing required file"):
                device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root)

    def test_menu_selected_luci_view_gate_verifies_exact_installed_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tree = root / "tree"
            menu_rel = "usr/share/luci/menu.d/luci-app-airpi-fancontrol.json"
            view_rel = "www/luci-static/resources/view/airpi-fancontrol/fancontrol-abc123def456.js"
            menu_bytes = json.dumps({
                "admin/status/airpi-fancontrol": {
                    "action": {"type": "view", "path": "airpi-fancontrol/fancontrol-abc123def456"}
                }
            }).encode("utf-8")
            view_bytes = b"'use strict';\n"
            menu_src = tree / "pkg/files" / menu_rel
            view_src = tree / "pkg/htdocs/luci-static/resources/view/airpi-fancontrol/fancontrol-abc123def456.js"
            menu_src.parent.mkdir(parents=True)
            view_src.parent.mkdir(parents=True)
            menu_src.write_bytes(menu_bytes)
            view_src.write_bytes(view_bytes)
            image = root / "image.tar"
            with tarfile.open(image, "w") as archive:
                for name in ("kernel", "root"):
                    item = tarfile.TarInfo("sysupgrade-device/" + name)
                    item.size = 4
                    archive.addfile(item, io.BytesIO(b"test"))
            data = {
                "required_files": [{
                    "path": "/" + menu_rel,
                    "build_source": "pkg/files/" + menu_rel,
                    "luci_view_entry": "admin/status/airpi-fancontrol",
                    "luci_view_build_root": "pkg/htdocs/luci-static/resources/view",
                }],
                "build_tag_file": "/etc/build.tag",
            }

            def make_unsquash(installed_view_bytes):
                def fake_run(cmd, check=True):
                    if cmd[0] == "unsquashfs":
                        dest = Path(cmd[cmd.index("-d") + 1])
                        for target in cmd[cmd.index("-d") + 3:]:
                            out = dest / target
                            out.parent.mkdir(parents=True, exist_ok=True)
                            if target == menu_rel:
                                out.write_bytes(menu_bytes)
                            elif target == "etc/build.tag":
                                out.write_text("tag-1\n", encoding="utf-8")
                            elif target == view_rel and installed_view_bytes is not None:
                                out.write_bytes(installed_view_bytes)
                return fake_run

            env = {"WRT_RELEASE_TAG": "tag-1"}
            with tarfile.open(image) as archive, patch.dict(os.environ, env), \
                 patch.object(device_image, "output", side_effect=["config-1", "fdt-1", "kernel-1 fdt-1"]), \
                 patch.object(device_image, "check_dtb", return_value=["airpi,ap3000m"]), \
                 patch.object(device_image.subprocess, "run", side_effect=make_unsquash(view_bytes)):
                device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root, tree=tree)
            report = json.loads((root / "verified-payload.json").read_text(encoding="utf-8"))
            self.assertIn(view_rel, report["verified_files"])

            for bad_bytes, err in ((None, "missing menu-selected LuCI view"),
                                   (b"stale", "LuCI view differs from adapted source")):
                with tarfile.open(image) as archive, patch.dict(os.environ, env), \
                     patch.object(device_image, "output", side_effect=["config-1", "fdt-1", "kernel-1 fdt-1"]), \
                     patch.object(device_image, "check_dtb", return_value=["airpi,ap3000m"]), \
                     patch.object(device_image.subprocess, "run", side_effect=make_unsquash(bad_bytes)), \
                     self.assertRaisesRegex(ValueError, err):
                    device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root, tree=tree)

    def test_verify_payload_expands_required_plugin_roots_with_tree_and_checks_menus_without_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tree = root / "tree"
            pkg = tree / "package/luci-app-demo"
            menu_rel = "usr/share/luci/menu.d/luci-app-demo.json"
            view_rel = "www/luci-static/resources/view/demo/overview.js"
            menu_bytes = json.dumps({
                "admin/system/demo": {"action": {"type": "view", "path": "demo/overview"}}
            }).encode("utf-8")
            view_bytes = b"'use strict';\n"
            (pkg / "root" / menu_rel).parent.mkdir(parents=True)
            (pkg / "root" / menu_rel).write_bytes(menu_bytes)
            (pkg / "htdocs/luci-static/resources/view/demo").mkdir(parents=True)
            (pkg / "htdocs/luci-static/resources/view/demo/overview.js").write_bytes(view_bytes)
            image = root / "image.tar"
            with tarfile.open(image, "w") as archive:
                for name in ("kernel", "root"):
                    item = tarfile.TarInfo("sysupgrade-device/" + name)
                    item.size = 4
                    archive.addfile(item, io.BytesIO(b"test"))
            data = {
                "required_files": [],
                "required_plugin_roots": [{
                    "key": "demo",
                    "build_root": "package/luci-app-demo",
                    "menu_path": "/" + menu_rel,
                    "luci_view_entry": "admin/system/demo",
                }],
                "build_tag_file": "/etc/build.tag",
            }

            def fake_unsquash(cmd, check=True):
                if cmd[0] == "unsquashfs":
                    dest = Path(cmd[cmd.index("-d") + 1])
                    for target in cmd[cmd.index("-d") + 3:]:
                        out = dest / target
                        out.parent.mkdir(parents=True, exist_ok=True)
                        if target == menu_rel:
                            out.write_bytes(menu_bytes)
                        elif target == view_rel:
                            out.write_bytes(view_bytes)
                        elif target == "etc/build.tag":
                            out.write_text("tag-1\n", encoding="utf-8")

            env = {"WRT_RELEASE_TAG": "tag-1"}
            with tarfile.open(image) as archive, patch.dict(os.environ, env), \
                 patch.object(device_image, "output", side_effect=["config-1", "fdt-1", "kernel-1 fdt-1"]), \
                 patch.object(device_image, "check_dtb", return_value=["airpi,ap3000m"]), \
                 patch.object(device_image.subprocess, "run", side_effect=fake_unsquash):
                device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root, tree=tree)
            report_with_tree = json.loads((root / "verified-payload.json").read_text(encoding="utf-8"))
            self.assertIn(menu_rel, report_with_tree["verified_files"])
            self.assertIn(view_rel, report_with_tree["verified_files"])

            with tarfile.open(image) as archive, patch.dict(os.environ, env), \
                 patch.object(device_image, "output", side_effect=["config-1", "fdt-1", "kernel-1 fdt-1"]), \
                 patch.object(device_image, "check_dtb", return_value=["airpi,ap3000m"]), \
                 patch.object(device_image.subprocess, "run", side_effect=fake_unsquash):
                device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root, tree=None)
            report_no_tree = json.loads((root / "verified-payload.json").read_text(encoding="utf-8"))
            self.assertIn(menu_rel, report_no_tree["verified_files"])
            self.assertIn(view_rel, report_no_tree["verified_files"])

    def test_symlink_required_file_extracts_target_and_rejects_broken_or_escape(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "image.tar"
            with tarfile.open(image, "w") as archive:
                for name in ("kernel", "root"):
                    item = tarfile.TarInfo("sysupgrade-device/" + name)
                    item.size = 4
                    archive.addfile(item, io.BytesIO(b"test"))

            # Simulate squashfs containing etc/rc.d/S99svc -> ../init.d/svc, where ONLY the symlink is in required_files.
            def make_unsquash(include_target=True, link_target="../init.d/svc"):
                def fake_unsquash(cmd, check=True):
                    if cmd[0] != "unsquashfs":
                        return
                    dest = Path(cmd[cmd.index("-d") + 1])
                    for target in cmd[cmd.index("-d") + 3:]:
                        out = dest / target
                        out.parent.mkdir(parents=True, exist_ok=True)
                        if target == "etc/rc.d/S99svc":
                            if out.is_symlink() or out.exists():
                                out.unlink()
                            out.symlink_to(link_target)
                        elif target == "etc/init.d/svc" and include_target:
                            out.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                            out.chmod(0o755)
                        elif target == "etc/build.tag":
                            out.write_text("tag-1\n", encoding="utf-8")
                return fake_unsquash

            data = {
                "required_files": [{"path": "/etc/rc.d/S99svc", "executable": True}],
                "build_tag_file": "/etc/build.tag",
            }
            env = {"WRT_RELEASE_TAG": "tag-1"}
            with tarfile.open(image) as archive, patch.dict(os.environ, env), \
                 patch.object(device_image, "output", side_effect=["config-1", "fdt-1", "kernel-1 fdt-1"]), \
                 patch.object(device_image, "check_dtb", return_value=["airpi,ap3000m"]), \
                 patch.object(device_image.subprocess, "run", side_effect=make_unsquash(True)):
                device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root, tree=None)

            with tarfile.open(image) as archive, patch.dict(os.environ, env), \
                 patch.object(device_image, "output", side_effect=["config-1", "fdt-1", "kernel-1 fdt-1"]), \
                 patch.object(device_image, "check_dtb", return_value=["airpi,ap3000m"]), \
                 patch.object(device_image.subprocess, "run", side_effect=make_unsquash(False)), \
                 self.assertRaisesRegex(ValueError, "rootfs missing required file"):
                device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root, tree=None)

            with tarfile.open(image) as archive, patch.dict(os.environ, env), \
                 patch.object(device_image, "output", side_effect=["config-1", "fdt-1", "kernel-1 fdt-1"]), \
                 patch.object(device_image, "check_dtb", return_value=["airpi,ap3000m"]), \
                 patch.object(device_image.subprocess, "run", side_effect=make_unsquash(True, "../../../../etc/passwd")), \
                 self.assertRaisesRegex(ValueError, "resolves outside rootfs"):
                device_image.verify_payload(archive, *archive.getmembers(), data, REPO, root, tree=None)


if __name__ == "__main__":
    unittest.main()
