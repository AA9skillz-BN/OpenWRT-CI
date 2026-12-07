"""Replay PDP/DNS responses through the locked AA9skillz-BN/luci-app-zwrt-fm350 Rust daemon and a Linux PTY."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from _test_helpers import REPO, cached_download


class Fm350PdpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lock = json.loads((REPO / "Profiles/packages.lock.json").read_text())["zwrt-fm350"]
        if lock["url"] != "https://github.com/AA9skillz-BN/luci-app-zwrt-fm350.git":
            raise AssertionError("review the FM350 PDP test for a changed package source")
        url = "https://codeload.github.com/AA9skillz-BN/luci-app-zwrt-fm350/tar.gz/" + lock["commit"]
        cls.archive = cached_download(url, cache_name=f"luci-app-zwrt-fm350-{lock['commit']}.tar.gz")
        with tarfile.open(fileobj=io.BytesIO(cls.archive)) as archive:
            member = next(m for m in archive.getmembers() if m.name.endswith("/rust/src/modem/pdp.rs"))
            cls.pdp_src = archive.extractfile(member).read()

    def test_native_pdp_source_carries_cid_filter_and_ipv6_dns_separation(self):
        self.assertIn(b"contr_dns.push(a6);", self.pdp_src)
        self.assertIn(b"Some(cfg.cid)", self.pdp_src)
        self.assertIn(b"C5GREG_READ", self.pdp_src)

    @unittest.skipIf(os.name == "nt", "the real serial-port regression requires Linux PTYs")
    def test_real_pdp_and_dial_pass_natively_without_external_patches(self):
        cargo = shutil.which("cargo")
        self.assertIsNotNone(cargo, "Cargo is required on the Linux checks runner")
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp)
            with tarfile.open(fileobj=io.BytesIO(self.archive)) as archive:
                for member in archive.getmembers():
                    parts = Path(member.name).parts
                    if len(parts) < 3 or parts[1] != "rust" or not member.isfile():
                        continue
                    relative = Path(*parts[2:])
                    self.assertNotIn("..", relative.parts)
                    dest = tree / relative
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(archive.extractfile(member).read())
            tests = tree / "tests"
            tests.mkdir(exist_ok=True)
            shutil.copyfile(Path(__file__).with_name("fm350-pdp-regression.rs"),
                            tests / "repository_pdp_regression.rs")
            command = [cargo, "test", "--locked", "--test", "repository_pdp_regression", "--", "--test-threads=1"]
            res = subprocess.run(command, cwd=tree, capture_output=True, text=True, timeout=300)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("7 passed; 0 failed", res.stdout)
            print("ZWRT FM350 native real PTY PDP/DNS tests passed: " + res.stdout)


if __name__ == "__main__":
    unittest.main()
