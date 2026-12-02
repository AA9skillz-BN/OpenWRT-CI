"""Unit tests for refreshing Profiles/*.lock.json from green build reports."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("refresh_locks", REPO / ".github/scripts/refresh-locks.py")
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)

OLD_SHA = "1" * 40
NEW_SHA = "a" * 40
FEED_SHA = "b" * 40
PKG_SHA = "c" * 40


class RefreshLocksTests(unittest.TestCase):
    def _fixture(self, root):
        profiles = root / "Profiles"
        reports = root / "reports"
        profiles.mkdir()
        reports.mkdir()
        (profiles / "sources.lock.json").write_text(json.dumps({
            "AP3000M": {
                "url": "https://github.com/immortalwrt/immortalwrt.git",
                "branch": "master",
                "commit": OLD_SHA,
                "feeds": {"packages": {"url": "https://github.com/immortalwrt/packages.git", "commit": OLD_SHA}},
            },
            "TR3000-512": {
                "url": "https://github.com/VIKINGYFY/immortalwrt.git",
                "branch": "owrt",
                "commit": OLD_SHA,
                "feeds": {},
            },
        }, indent=2) + "\n", encoding="utf-8")
        (profiles / "packages.lock.json").write_text(json.dumps({
            "fm350": {
                "url": "https://github.com/LianXia233/luci-app-fm350.git",
                "commit": OLD_SHA,
                "directory": "luci-app-fm350",
                "replaces": ["luci-app-fm350"],
            },
            "argon": {
                "url": "https://github.com/sbwml/luci-theme-argon.git",
                "commit": OLD_SHA,
                "directory": "luci-theme-argon",
                "replaces": ["luci-theme-argon"],
            },
        }, indent=2) + "\n", encoding="utf-8")
        return profiles, reports

    def test_refreshes_matching_profile_and_packages_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles, reports = self._fixture(root)
            (reports / "source-lock.json").write_text(json.dumps({
                "AP3000M": {
                    "url": "https://github.com/immortalwrt/immortalwrt.git",
                    "branch": "master",
                    "commit": NEW_SHA,
                    "feeds": {"packages": {"url": "https://github.com/immortalwrt/packages.git", "commit": FEED_SHA}},
                }
            }), encoding="utf-8")
            (reports / "packages.lock.json").write_text(json.dumps({
                "fm350": {
                    "url": "https://github.com/LianXia233/luci-app-fm350.git",
                    "commit": PKG_SHA,
                }
            }), encoding="utf-8")

            changes = mod.refresh(root, reports)
            self.assertEqual(len(changes), 3)
            sources = json.loads((profiles / "sources.lock.json").read_text(encoding="utf-8"))
            packages = json.loads((profiles / "packages.lock.json").read_text(encoding="utf-8"))
            self.assertEqual(sources["AP3000M"]["commit"], NEW_SHA)
            self.assertEqual(sources["AP3000M"]["feeds"]["packages"]["commit"], FEED_SHA)
            self.assertEqual(sources["TR3000-512"]["commit"], OLD_SHA)
            self.assertEqual(packages["fm350"]["commit"], PKG_SHA)
            self.assertEqual(packages["fm350"]["directory"], "luci-app-fm350")
            self.assertEqual(packages["argon"]["commit"], OLD_SHA)
            self.assertEqual(mod.refresh(root, reports), [])

    def test_rejects_mismatched_url_or_invalid_sha(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, reports = self._fixture(root)
            (reports / "packages.lock.json").write_text(json.dumps({
                "fm350": {"url": "https://github.com/other/repo.git", "commit": PKG_SHA}
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "URL mismatch"):
                mod.refresh(root, reports)

            (reports / "packages.lock.json").write_text(json.dumps({
                "fm350": {"url": "https://github.com/LianXia233/luci-app-fm350.git", "commit": "not-a-sha"}
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid 40-char commit SHA"):
                mod.refresh(root, reports)

    def test_refreshes_openclash_core_lock_and_rejects_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            profiles, reports = self._fixture(root)
            (profiles / "openclash-core.lock.json").write_text(json.dumps({
                "repository": "MetaCubeX/mihomo",
                "tag": "v1.19.34",
                "asset": "mihomo-linux-arm64-v1.19.34.gz",
                "size": 100,
                "sha256": "0" * 64,
            }, indent=2) + "\n", encoding="utf-8")
            (reports / "openclash-core.json").write_text(json.dumps({
                "repository": "MetaCubeX/mihomo",
                "tag": "v1.19.35",
                "asset": "mihomo-linux-arm64-v1.19.35.gz",
                "archive_size": 200,
                "archive_sha256": "f" * 64,
            }), encoding="utf-8")
            changes = mod.refresh(root, reports)
            self.assertEqual(changes, ["openclash-core v1.19.34 -> v1.19.35"])
            updated = json.loads((profiles / "openclash-core.lock.json").read_text(encoding="utf-8"))
            self.assertEqual((updated["tag"], updated["size"], updated["sha256"]), ("v1.19.35", 200, "f" * 64))
            self.assertEqual(mod.refresh(root, reports), [])

            (reports / "openclash-core.json").write_text(json.dumps({
                "repository": "other/repo",
                "tag": "v1.19.35",
                "asset": "mihomo-linux-arm64-v1.19.35.gz",
                "archive_size": 200,
                "archive_sha256": "f" * 64,
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "repository mismatch"):
                mod.refresh(root, reports)


if __name__ == "__main__":
    unittest.main()
