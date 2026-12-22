"""Fast offline contract tests for OpenWRT-CI integration with ZWRT B1-B5 plugins."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from _test_helpers import REPO, load_module

build = load_module("device-build.py", "zwrt_b1_b5_device_build")
repack = load_module("device-repack.py", "zwrt_b1_b5_repack")

SUITE = {
    "zwrt-wizard": {
        "pkg": "luci-app-zwrt-wizard",
        "repo": "https://github.com/AA9skillz-BN/luci-app-zwrt-wizard.git",
        "menu": "/usr/share/luci/menu.d/luci-app-zwrt-wizard.json",
        "entry": "admin/system/zwrt-wizard",
        "probe_edit": "htdocs/luci-static/resources/zwrt-wizard/modal.js",
        "probe_installed": "www/luci-static/resources/zwrt-wizard/modal.js",
        "break_file": "root/usr/share/rpcd/ucode/zwrt-wizard.uc",
        "expected_count": 8,
        "exec_paths": (),
    },
    "zwrt-behav": {
        "pkg": "luci-app-zwrt-behav",
        "repo": "https://github.com/AA9skillz-BN/luci-app-zwrt-behav.git",
        "menu": "/usr/share/luci/menu.d/luci-app-zwrt-behav.json",
        "entry": "admin/network/zwrt-behav",
        "probe_edit": "root/usr/sbin/zwrt-behav",
        "probe_installed": "usr/sbin/zwrt-behav",
        "break_file": "root/usr/share/rpcd/ucode/zwrt-behav.uc",
        "expected_count": 9,
        "exec_paths": ("usr/sbin/zwrt-behav", "etc/init.d/zwrt-behav"),
    },
    "zwrt-files": {
        "pkg": "luci-app-zwrt-files",
        "repo": "https://github.com/AA9skillz-BN/luci-app-zwrt-files.git",
        "menu": "/usr/share/luci/menu.d/luci-app-zwrt-files.json",
        "entry": "admin/system/zwrt-files",
        "probe_edit": "root/www/cgi-bin/zwrt-files-io",
        "probe_installed": "www/cgi-bin/zwrt-files-io",
        "break_file": "root/usr/share/rpcd/ucode/zwrt-files.uc",
        "expected_count": 8,
        "exec_paths": ("www/cgi-bin/zwrt-files-io",),
        "repack_dirs": ("mnt/share",),
    },
    "zwrt-pbr": {
        "pkg": "luci-app-zwrt-pbr",
        "repo": "https://github.com/AA9skillz-BN/luci-app-zwrt-pbr.git",
        "menu": "/usr/share/luci/menu.d/luci-app-zwrt-pbr.json",
        "entry": "admin/network/zwrt-pbr",
        "probe_edit": "root/usr/sbin/zwrt-pbr",
        "probe_installed": "usr/sbin/zwrt-pbr",
        "break_file": "root/usr/share/rpcd/ucode/zwrt-pbr.uc",
        "expected_count": 10,
        "exec_paths": ("usr/sbin/zwrt-pbr", "etc/init.d/zwrt-pbr"),
        "non_exec_paths": ("etc/hotplug.d/iface/92-zwrt-pbr",),
    },
    "zwrt-ai": {
        "pkg": "luci-app-zwrt-ai",
        "repo": "https://github.com/AA9skillz-BN/luci-app-zwrt-ai.git",
        "menu": "/usr/share/luci/menu.d/luci-app-zwrt-ai.json",
        "entry": "admin/system/zwrt-ai",
        "probe_edit": "htdocs/luci-static/resources/zwrt-ai/drawer.js",
        "probe_installed": "www/luci-static/resources/zwrt-ai/drawer.js",
        "break_file": "root/usr/share/rpcd/ucode/zwrt-ai.uc",
        "expected_count": 8,
        "exec_paths": (),
    },
}


class ZwrtSuiteB1B5IntegrationTests(unittest.TestCase):
    def test_locks_profile_and_config_wire_all_five_plugins_and_deps(self):
        locks = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        config = (REPO / "Devices/AP3000M/config.txt").read_text(encoding="utf-8")
        by_path = {item["path"]: item for item in profile["required_files"]}

        for dep in ("tc-tiny", "kmod-sched-core", "ksmbd-server"):
            self.assertIn(dep, profile["required_packages"])
            self.assertIn(f"CONFIG_PACKAGE_{dep}=y", config)

        for key, meta in SUITE.items():
            with self.subTest(plugin=key):
                self.assertIn(key, locks)
                lock = locks[key]
                self.assertEqual(lock["url"], meta["repo"])
                self.assertRegex(lock["commit"], r"^[0-9a-f]{40}$")
                self.assertEqual(lock["directory"], meta["pkg"])
                self.assertIn(meta["pkg"], lock["replaces"])
                self.assertEqual(lock["repack_prefix"], f"package/{meta['pkg']}/")

                self.assertIn(key, profile["packages"])
                self.assertIn(key, profile["repack_plugins"])
                self.assertIn(meta["pkg"], profile["required_packages"])
                self.assertIn(f"CONFIG_PACKAGE_{meta['pkg']}=y", config)

                menu_entry = by_path[meta["menu"]]
                self.assertEqual(menu_entry["luci_view_entry"], meta["entry"])
                self.assertEqual(
                    menu_entry["luci_view_build_root"],
                    f"package/{meta['pkg']}/htdocs/luci-static/resources/view",
                )
                for rel in meta["exec_paths"]:
                    self.assertTrue(by_path["/" + rel].get("executable"), rel)
                for rel in meta.get("non_exec_paths", ()):
                    self.assertFalse(by_path["/" + rel].get("executable", False), rel)

    def test_plugin_validator_validates_all_five_and_rejects_missing_or_double_dollar(self):
        for key, meta in SUITE.items():
            with self.subTest(plugin=key), tempfile.TemporaryDirectory() as tmp:
                tree = Path(tmp)
                rel_root, required = build.ZWRT_REQUIRED_FILES[key]
                pkg = tree / rel_root
                for rel in required:
                    p = pkg / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text("ok\n", encoding="utf-8")
                build.default_plugin_validator(REPO, "AP3000M", key, tree)

                (pkg / "Makefile").write_text(
                    f"define Package/{meta['pkg']}/install\n\tfor f in a; do echo $$f; done\nendef\n",
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(build.PluginIncompatible, "double-expansion"):
                    build.default_plugin_validator(REPO, "AP3000M", key, tree)
                (pkg / "Makefile").write_text("ok\n", encoding="utf-8")

                (pkg / meta["break_file"]).unlink()
                with self.assertRaisesRegex(build.PluginIncompatible, Path(meta["break_file"]).name):
                    build.default_plugin_validator(REPO, "AP3000M", key, tree)

    def test_fast_repack_stages_b1_b5_and_auto_falls_back(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        for key, meta in SUITE.items():
            with self.subTest(plugin=key), tempfile.TemporaryDirectory() as tmp:
                prefix = f"package/{meta['pkg']}/"
                items = [
                    item for item in profile["required_files"]
                    if item.get("build_source", "").startswith(prefix)
                ]
                self.assertEqual(len(items), meta["expected_count"], key)

                root = Path(tmp).resolve()
                remote = root / f"remote-{key}"
                remote.mkdir()

                def git(*args):
                    return subprocess.check_output(
                        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-C", str(remote), *args],
                        text=True,
                    ).strip()

                git("init", "-q", "--initial-branch=main")
                (remote / "Makefile").write_text(f"PKG_NAME:={meta['pkg']}\n", encoding="utf-8")
                for item in items:
                    rel = item["build_source"].removeprefix(prefix)
                    p = remote / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(f"v1:{rel}\n", encoding="utf-8")
                git("add", ".")
                git("commit", "-qm", "v1")
                sha_v1 = git("rev-parse", "HEAD")

                (remote / meta["probe_edit"]).write_text("v2-updated\n", encoding="utf-8")
                git("add", ".")
                git("commit", "-qm", "v2")
                sha_v2 = git("rev-parse", "HEAD")

                lock_entry = {
                    "url": remote.as_uri(),
                    "commit": sha_v1,
                    "directory": meta["pkg"],
                    "replaces": [meta["pkg"]],
                    "repack_prefix": prefix,
                }
                if meta.get("repack_dirs"):
                    lock_entry["repack_dirs"] = list(meta["repack_dirs"])

                fake_repo = root / "repo"
                (fake_repo / "Profiles").mkdir(parents=True)
                (fake_repo / "Profiles/AP3000M.json").write_text(json.dumps(profile), encoding="utf-8")
                (fake_repo / "Profiles/packages.lock.json").write_text(json.dumps({key: lock_entry}), encoding="utf-8")

                ov_latest = root / "ov-latest"
                ov_latest.mkdir()
                info = repack.stage_external_plugin(fake_repo, ov_latest, key, device="AP3000M", mode="latest")
                self.assertEqual(info["commit"], sha_v2)
                self.assertEqual(len(info["files"]), meta["expected_count"])
                self.assertEqual((ov_latest / meta["probe_installed"]).read_text(encoding="utf-8"), "v2-updated\n")
                for rel in meta.get("repack_dirs", ()):
                    self.assertTrue((ov_latest / rel).is_dir(), rel)
                if os.name != "nt":
                    for rel in meta["exec_paths"]:
                        self.assertTrue((ov_latest / rel).stat().st_mode & 0o111, rel)
                    for rel in meta.get("non_exec_paths", ()):
                        self.assertFalse((ov_latest / rel).stat().st_mode & 0o111, rel)

                (remote / meta["break_file"]).unlink()
                git("add", "-A")
                git("commit", "-qm", "v3-broken")
                ov_auto = root / "ov-auto"
                ov_auto.mkdir()
                info_auto = repack.stage_external_plugin(fake_repo, ov_auto, key, device="AP3000M", mode="auto")
                self.assertTrue(info_auto["fallback"])
                self.assertEqual(info_auto["commit"], sha_v1)
                self.assertEqual(info_auto["mode"], "locked")


if __name__ == "__main__":
    unittest.main()
