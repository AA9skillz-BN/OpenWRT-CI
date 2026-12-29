"""Regression tests for dual-mode (core & legacy feed) Rust toolchain CI setup."""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
import yaml

from _test_helpers import REPO

DEVICE_CORE = REPO / ".github/workflows/DEVICE-CORE.yml"
PREPARE_RUST = REPO / ".github/scripts/prepare-rust.sh"


def _rust_ver_step_script():
    workflow = yaml.safe_load(DEVICE_CORE.read_text(encoding="utf-8"))
    for step in workflow["jobs"]["core"]["steps"]:
        if step.get("id") == "rust-ver":
            return step["run"]
    raise AssertionError("DEVICE-CORE.yml missing step with id 'rust-ver'")


def _write_executable(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_rustup(bin_dir: Path, sysroot: Path, version: str, target: str):
    for tool in ("cargo", "rustc", "rustdoc"):
        _write_executable(
            sysroot / "bin" / tool,
            f"#!/bin/sh\necho '{tool} {version} (fake)'\n",
        )
    (sysroot / "lib/rustlib" / target / "lib").mkdir(parents=True, exist_ok=True)
    _write_executable(
        bin_dir / "rustup",
        f"""#!/bin/sh
set -eu
if [ "$1" = "run" ]; then
    shift
    tc="$1"
    shift
    [ "$tc" = "{version}" ] || exit 1
    if [ "$1" = "rustc" ] && [ "${{2:-}}" = "--version" ]; then
        echo "rustc {version} (fake)"
        exit 0
    fi
    if [ "$1" = "rustc" ] && [ "${{2:-}}" = "--print" ] && [ "${{3:-}}" = "sysroot" ]; then
        printf '%s\\n' "{sysroot}"
        exit 0
    fi
fi
if [ "$1" = "toolchain" ] && [ "$2" = "install" ]; then
    exit 0
fi
if [ "$1" = "target" ] && [ "$2" = "add" ]; then
    exit 0
fi
echo "unexpected rustup args: $*" >&2
exit 1
""",
    )


class DeviceCoreRustVersionStepTests(unittest.TestCase):
    def _run_step(self, workspace: Path):
        out_file = workspace / "github_output.txt"
        out_file.write_text("", encoding="utf-8")
        env = dict(os.environ, GITHUB_OUTPUT=str(out_file))
        proc = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", _rust_ver_step_script()],
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
        )
        return proc, out_file.read_text(encoding="utf-8")

    def test_resolves_core_rust_version_without_packages_feed(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            rust_values = ws / "wrt/include/rust-values.mk"
            rust_values.parent.mkdir(parents=True)
            rust_values.write_text(
                "# Single source of truth\nRUST_VERSION:=1.99.1\nRUST_SRC_TARBALL_HASH:=abc\n",
                encoding="utf-8",
            )
            proc, output = self._run_step(ws)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("version=1.99.1\n", output)

    def test_resolves_legacy_feed_rust_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            rust_mk = ws / "wrt/feeds/packages/lang/rust/Makefile"
            rust_mk.parent.mkdir(parents=True)
            rust_mk.write_text(
                "PKG_NAME:=rust\nPKG_VERSION:=1.92.0\nPKG_RELEASE:=1\n",
                encoding="utf-8",
            )
            proc, output = self._run_step(ws)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("version=1.92.0\n", output)

    def test_fails_when_neither_core_nor_feed_rust_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "wrt").mkdir()
            proc, _ = self._run_step(ws)
            self.assertNotEqual(proc.returncode, 0)


@unittest.skipUnless(os.name != "nt", "POSIX shell execution required")
class PrepareRustScriptTests(unittest.TestCase):
    def _run_prepare(self, tree: Path, ws: Path, version: str, target: str):
        bin_dir = ws / "fake-bin"
        sysroot = ws / f"sysroot-{version}"
        _make_fake_rustup(bin_dir, sysroot, version, target)
        gh_env = ws / "github_env.txt"
        gh_env.write_text("", encoding="utf-8")
        env = dict(
            os.environ,
            PATH=f"{bin_dir}:{os.environ.get('PATH', '')}",
            GITHUB_WORKSPACE=str(ws),
            GITHUB_ENV=str(gh_env),
        )
        proc = subprocess.run(
            ["bash", str(PREPARE_RUST)],
            cwd=tree,
            env=env,
            capture_output=True,
            text=True,
        )
        return proc, gh_env.read_text(encoding="utf-8"), sysroot

    def test_core_rust_tree_uses_include_rust_values_without_mutating_tools_rust(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            tree = ws / "wrt"
            (tree / "include").mkdir(parents=True)
            (tree / "tools/rust").mkdir(parents=True)
            (tree / "rules.mk").write_text(
                "ARCH:=aarch64\nREAL_GNU_TARGET_NAME:=aarch64-openwrt-linux-musl\n",
                encoding="utf-8",
            )
            (tree / "include/rust-values.mk").write_text(
                "RUST_VERSION:=1.99.1\n"
                "RUSTC_TARGET_ARCH:=$(subst openwrt,unknown,$(REAL_GNU_TARGET_NAME))\n",
                encoding="utf-8",
            )
            tools_rust_original = "include $(TOPDIR)/rules.mk\n$(eval $(call HostBuild))\n"
            (tree / "tools/rust/Makefile").write_text(tools_rust_original, encoding="utf-8")

            proc, gh_env, sysroot = self._run_prepare(tree, ws, "1.99.1", "aarch64-unknown-linux-musl")
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("RUSTUP_TOOLCHAIN=1.99.1\n", gh_env)
            self.assertIn(f"CI_RUST_ROOT={sysroot}\n", gh_env)
            self.assertEqual((tree / "tools/rust/Makefile").read_text(encoding="utf-8"), tools_rust_original)
            self.assertFalse((tree / "feeds/packages/lang/rust").exists())
            report = (ws / "build-reports/rust-toolchain.txt").read_text(encoding="utf-8")
            self.assertIn("Rust toolchain: 1.99.1", report)
            self.assertIn("Rust target: aarch64-unknown-linux-musl", report)

    def test_legacy_feed_rust_tree_still_injects_ci_prebuilt_mk(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            tree = ws / "wrt"
            rust_feed = tree / "feeds/packages/lang/rust"
            rust_feed.mkdir(parents=True)
            (tree / "rules.mk").write_text(
                "ARCH:=aarch64\nREAL_GNU_TARGET_NAME:=aarch64-openwrt-linux-musl\n",
                encoding="utf-8",
            )
            (rust_feed / "rust-values.mk").write_text(
                "RUSTC_TARGET_ARCH:=$(subst openwrt,unknown,$(REAL_GNU_TARGET_NAME))\n",
                encoding="utf-8",
            )
            (rust_feed / "Makefile").write_text(
                "PKG_NAME:=rust\nPKG_VERSION:=1.92.0\n$(eval $(call HostBuild))\n",
                encoding="utf-8",
            )

            proc, gh_env, sysroot = self._run_prepare(tree, ws, "1.92.0", "aarch64-unknown-linux-musl")
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("RUSTUP_TOOLCHAIN=1.92.0\n", gh_env)
            self.assertIn(f"CI_RUST_ROOT={sysroot}\n", gh_env)
            prebuilt = (rust_feed / "ci-prebuilt.mk").read_text(encoding="utf-8")
            self.assertIn(f"CI_RUST_ROOT:={sysroot}", prebuilt)
            mk_lines = (rust_feed / "Makefile").read_text(encoding="utf-8").splitlines()
            self.assertIn("include ./ci-prebuilt.mk", mk_lines)
            self.assertLess(mk_lines.index("include ./ci-prebuilt.mk"), mk_lines.index("$(eval $(call HostBuild))"))


if __name__ == "__main__":
    unittest.main()
