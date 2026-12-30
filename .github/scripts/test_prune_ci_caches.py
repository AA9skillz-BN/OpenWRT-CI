"""Unit tests for stale CI auxiliary cache pruning, ccache 2.5G, and dl-v2 self-compaction."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import yaml

from _test_helpers import REPO
import prune_ci_caches as pruner


class PruneCiCachesTests(unittest.TestCase):
    def test_select_deletions_keeps_newest_per_prefix_and_per_rustup_profile(self):
        entries = [
            # ci-test-cache-v1: keep newest (id 12), delete older (id 10, 11)
            {"id": 10, "key": "ci-test-cache-v1-aaa", "createdAt": "2026-12-01T00:00:00Z"},
            {"id": 11, "key": "ci-test-cache-v1-bbb", "createdAt": "2026-12-10T00:00:00Z"},
            {"id": 12, "key": "ci-test-cache-v1-ccc", "createdAt": "2026-12-20T00:00:00Z"},
            # ci-integration-cargo: keep newest (id 21), delete id 20
            {"id": 20, "key": "ci-integration-cargo-old", "createdAt": "2026-12-05T00:00:00Z"},
            {"id": 21, "key": "ci-integration-cargo-new", "createdAt": "2026-12-25T00:00:00Z"},
            # ci-ucode: keep newest (id 31), delete id 30
            {"id": 30, "key": "ci-ucode-v2-ubuntu2404-old", "createdAt": "2026-11-01T00:00:00Z"},
            {"id": 31, "key": "ci-ucode-v2-ubuntu2404-new", "createdAt": "2026-12-01T00:00:00Z"},
            # ci-rustup: grouped per (os, profile) — keep newest AP3000M (41) AND newest OTHER (42), delete 40
            {"id": 40, "key": "ci-rustup-ubuntu2404-AP3000M-1.96.1", "createdAt": "2026-12-01T00:00:00Z"},
            {"id": 41, "key": "ci-rustup-ubuntu2404-AP3000M-1.99.1", "createdAt": "2026-12-29T00:00:00Z"},
            {"id": 42, "key": "ci-rustup-ubuntu2404-OTHER-1.96.1", "createdAt": "2026-12-02T00:00:00Z"},
            # Device & toolchain caches must NEVER be touched by prune_ci_caches
            {"id": 90, "key": "wrt-v2-ap3000m-linux-x64-dl-v2-old", "createdAt": "2026-12-01T00:00:00Z"},
            {"id": 91, "key": "wrt-v2-ap3000m-linux-x64-dl-v2-new", "createdAt": "2026-12-29T00:00:00Z"},
            {"id": 92, "key": "wrt-v3-toolchain-mediatek-filogic-" + "a" * 64, "createdAt": "2026-12-01T00:00:00Z"},
            {"id": 93, "key": "wrt-v3-toolchain-mediatek-filogic-" + "b" * 64, "createdAt": "2026-12-29T00:00:00Z"},
        ]
        victims = pruner.select_deletions(entries)
        self.assertEqual(sorted(item["id"] for item in victims), [10, 11, 20, 30, 40])

    def test_select_deletions_isolates_hyphenated_rustup_profiles(self):
        entries = [
            {"id": 100, "key": "ci-rustup-ubuntu2404-GL-MT6000-1.96.1", "createdAt": "2026-12-01T00:00:00Z"},
            {"id": 101, "key": "ci-rustup-ubuntu2404-GL-MT6000-1.99.1", "createdAt": "2026-12-29T00:00:00Z"},
            {"id": 102, "key": "ci-rustup-ubuntu2404-GL-AX1800-1.96.1", "createdAt": "2026-12-02T00:00:00Z"},
            {"id": 103, "key": "ci-rustup-ubuntu2404-TR3000-512-1.99.1", "createdAt": "2026-12-03T00:00:00Z"},
        ]
        victims = pruner.select_deletions(entries)
        self.assertEqual([item["id"] for item in victims], [100])

    def test_main_dry_run_vs_apply_and_tolerates_404(self):
        entries = [
            {"id": 1, "key": "ci-test-cache-v1-old", "createdAt": "2026-12-01T00:00:00Z"},
            {"id": 2, "key": "ci-test-cache-v1-new", "createdAt": "2026-12-29T00:00:00Z"},
        ]
        with patch.object(pruner.subprocess, "check_output", return_value=json.dumps(entries)), \
             patch.object(pruner.subprocess, "run") as run_mock:
            rc = pruner.main(["--repo", "owner/repo"])
            self.assertEqual(rc, 0)
            run_mock.assert_not_called()

        with patch.object(pruner.subprocess, "check_output", return_value=json.dumps(entries)), \
             patch.object(pruner.subprocess, "run") as run_mock:
            run_mock.return_value.returncode = 1
            run_mock.return_value.stderr = "HTTP 404: Not Found"
            rc = pruner.main(["--repo", "owner/repo", "--apply"])
            self.assertEqual(rc, 0)
            self.assertEqual(run_mock.call_args.args[0][:4], ["gh", "cache", "delete", "1"])

    @unittest.skipUnless(os.name != "nt", "POSIX shell execution required")
    def test_workflows_wire_ccache_2_5g_dl_v2_compaction_and_ci_cache_pruning(self):
        device_core = yaml.safe_load((REPO / ".github/workflows/DEVICE-CORE.yml").read_text(encoding="utf-8"))
        core_job = device_core["jobs"]["core"]
        self.assertEqual(core_job["env"]["CCACHE_MAXSIZE"], "2.5G")
        refresh_sh = (REPO / ".github/scripts/refresh-rust-links.sh").read_text(encoding="utf-8")
        self.assertIn("${CCACHE_MAXSIZE:-2.5G}", refresh_sh)

        steps = {s.get("name"): s for s in core_job["steps"]}
        self.assertEqual(steps["Restore Downloads"]["with"]["restore-keys"], "${{steps.device-cache.outputs.prefix}}-dl-v2-")
        dl_step_run = steps["Download Packages"]["run"]
        self.assertIn("DL_CACHE_MAX_MB", dl_step_run)

        # Execute the real Download Packages step with a stubbed make to confirm dl compaction
        # empties oversized ./wrt/dl before make download and marks dl_changed=true.
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            wrt_dl = ws / "wrt/dl"
            wrt_dl.mkdir(parents=True)
            (wrt_dl / "stale-huge.tar.xz").write_bytes(b"0" * (2 * 1024 * 1024))
            fake_bin = ws / "bin"
            fake_bin.mkdir()
            make_stub = fake_bin / "make"
            make_stub.write_text(
                "#!/bin/sh\n"
                "test ! -e ./dl/stale-huge.tar.xz || { echo 'stale tarball not compacted' >&2; exit 9; }\n"
                "echo fresh > ./dl/current.tar.xz\n",
                encoding="utf-8",
            )
            make_stub.chmod(0o755)
            out_file = ws / "gh_output.txt"
            out_file.write_text("", encoding="utf-8")
            env = dict(
                os.environ,
                PATH=f"{fake_bin}:{os.environ.get('PATH', '')}",
                RUNNER_TEMP=str(ws),
                GITHUB_OUTPUT=str(out_file),
                CARGO_HOME=str(ws / ".cargo"),
                DL_CACHE_MAX_MB="1",
            )
            proc = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", dl_step_run],
                cwd=ws,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertFalse((wrt_dl / "stale-huge.tar.xz").exists())
            self.assertTrue((wrt_dl / "current.tar.xz").exists())
            self.assertIn("dl_changed=true", out_file.read_text(encoding="utf-8"))

        rollover_runs = "\n".join(s.get("run", "") for s in device_core["jobs"]["device-cache-rollover"]["steps"])
        self.assertIn("prune_ci_caches.py --apply", rollover_runs)

        auto_clean = yaml.safe_load((REPO / ".github/workflows/Auto-Clean.yml").read_text(encoding="utf-8"))
        self.assertEqual(auto_clean["permissions"]["actions"], "write")
        ac_runs = "\n".join(s.get("run", "") for s in auto_clean["jobs"]["auto_clean"]["steps"])
        self.assertIn("prune_ci_caches.py", ac_runs)


if __name__ == "__main__":
    unittest.main()
