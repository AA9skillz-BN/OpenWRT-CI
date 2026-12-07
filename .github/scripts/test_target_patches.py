"""Unit tests for non-upstream target patch application (apply-target-patches.py)."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from _test_helpers import REPO, load_module

patcher = load_module("apply-target-patches.py", "target_patcher")


class TargetPatchesTests(unittest.TestCase):
    def _init_git_tree(self, tree):
        subprocess.run(["git", "init", "-q", str(tree)], check=True)
        subprocess.run(["git", "-C", str(tree), "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", str(tree), "config", "user.email", "test@example.invalid"], check=True)
        target = tree / "target/linux/mediatek/image/filogic.mk"
        target.parent.mkdir(parents=True)
        target.write_text("# header\nTARGET_DEVICES += existing_board\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(tree), "add", "."], check=True)
        subprocess.run(["git", "-C", str(tree), "commit", "-qm", "init"], check=True)
        return target

    def test_upstream_ap3000m_cleanly_skips_with_zero_patches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tree = root / "wrt"
            tree.mkdir()
            report_file = root / "target-patches.json"
            report = patcher.apply_patches(REPO, tree, "AP3000M", report_path=report_file)
            self.assertEqual(report["total"], 0)
            self.assertEqual(report["applied"], 0)
            self.assertEqual(report["patches"], [])
            saved = json.loads(report_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["profile"], "AP3000M")

    def test_ordered_non_upstream_patches_apply_idempotently_and_reject_bad_hunk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo = root / "repo"
            tree = root / "wrt"
            tree.mkdir()
            mk_file = self._init_git_tree(tree)

            (fake_repo / "Profiles").mkdir(parents=True)
            (fake_repo / "Profiles/CUSTOM_BOARD.json").write_text(
                json.dumps({
                    "title": "Custom Board",
                    "image_device": "custom_board",
                    "supported_device": "custom,board",
                    "target_patches_dir": "Devices/CUSTOM_BOARD/target-patches",
                }),
                encoding="utf-8",
            )
            pdir = fake_repo / "Devices/CUSTOM_BOARD/target-patches"
            pdir.mkdir(parents=True)
            (pdir / "0001-add-dts.patch").write_text(
                "diff --git a/target/linux/mediatek/dts/custom-board.dts b/target/linux/mediatek/dts/custom-board.dts\n"
                "new file mode 100644\n"
                "index 0000000..1111111\n"
                "--- /dev/null\n"
                "+++ b/target/linux/mediatek/dts/custom-board.dts\n"
                "@@ -0,0 +1,2 @@\n"
                "+/dts-v1/;\n"
                "+/ { compatible = \"custom,board\"; };\n",
                encoding="utf-8",
            )
            (pdir / "0002-register-image.patch").write_text(
                "diff --git a/target/linux/mediatek/image/filogic.mk b/target/linux/mediatek/image/filogic.mk\n"
                "--- a/target/linux/mediatek/image/filogic.mk\n"
                "+++ b/target/linux/mediatek/image/filogic.mk\n"
                "@@ -1,2 +1,3 @@\n"
                " # header\n"
                " TARGET_DEVICES += existing_board\n"
                "+TARGET_DEVICES += custom_board\n",
                encoding="utf-8",
            )

            # Dry-run check leaves tree unmodified.
            check_report = patcher.apply_patches(fake_repo, tree, "CUSTOM_BOARD", check_only=True)
            self.assertEqual(check_report["total"], 2)
            self.assertEqual(check_report["applied"], 0)
            self.assertFalse((tree / "target/linux/mediatek/dts/custom-board.dts").exists())

            # Real apply mutates tree and writes SHA-256 report.
            report_file = root / "target-patches.json"
            applied = patcher.apply_patches(fake_repo, tree, "CUSTOM_BOARD", report_path=report_file)
            self.assertEqual(applied["applied"], 2)
            self.assertTrue((tree / "target/linux/mediatek/dts/custom-board.dts").is_file())
            self.assertIn("TARGET_DEVICES += custom_board", mk_file.read_text(encoding="utf-8"))
            self.assertEqual([p["status"] for p in applied["patches"]], ["applied", "applied"])

            # Re-applying is cleanly idempotent.
            reapplied = patcher.apply_patches(fake_repo, tree, "CUSTOM_BOARD")
            self.assertEqual(reapplied["applied"], 0)
            self.assertEqual([p["status"] for p in reapplied["patches"]], ["already_applied", "already_applied"])

            # Broken hunk fails fast with clear patch name.
            (pdir / "0003-broken.patch").write_text(
                "diff --git a/target/linux/mediatek/image/filogic.mk b/target/linux/mediatek/image/filogic.mk\n"
                "--- a/target/linux/mediatek/image/filogic.mk\n"
                "+++ b/target/linux/mediatek/image/filogic.mk\n"
                "@@ -1,2 +1,2 @@\n"
                "-NON_EXISTENT_ANCHOR\n"
                "+REPLACEMENT\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "0003-broken.patch"):
                patcher.apply_patches(fake_repo, tree, "CUSTOM_BOARD")


if __name__ == "__main__":
    unittest.main()
