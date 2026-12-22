"""Schema and security contract tests for Patches/manifest.json."""
import hashlib
import json
import re
import unittest
from pathlib import Path

from _test_helpers import REPO

MANIFEST_PATH = REPO / "Patches/manifest.json"
VALID_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
VALID_DATE_RE = re.compile(r"^$|^20[0-9]{6}$")
VALID_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_SEVERITIES = {"critical", "recommended", "optional"}
ALLOWED_MODES = {"0600", "0644", "0755"}
ALLOWED_SERVICES = {
    "rpcd",
    "uhttpd",
    "dnsmasq",
    "firewall",
    "network",
    "fm350d",
    "zwrt-fancontrol",
    "zwrt-behav",
    "zwrt-pbr",
    "zwrt-ledsched",
    "cron",
}
ALLOWED_DST_PREFIXES = (
    "/usr/",
    "/www/",
    "/lib/",
    "/etc/init.d/",
    "/etc/hotplug.d/",
    "/etc/sysctl.d/",
    "/etc/uci-defaults/",
)
FORBIDDEN_DST_PREFIXES = (
    "/etc/config/",
    "/etc/passwd",
    "/etc/shadow",
    "/etc/dropbear/",
)


class PatchesManifestTests(unittest.TestCase):
    def test_manifest_exists_and_conforms_to_v1_schema(self):
        self.assertTrue(MANIFEST_PATH.is_file(), "Patches/manifest.json must exist")
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data.get("schema"), 1)
        self.assertIsInstance(data.get("updated_at"), str)
        self.assertIsInstance(data.get("patches"), list)

        seen_ids = set()
        for patch in data["patches"]:
            pid = patch.get("id", "")
            self.assertRegex(pid, VALID_ID_RE, f"Invalid patch id: {pid!r}")
            self.assertNotIn(pid, seen_ids, f"Duplicate patch id: {pid}")
            seen_ids.add(pid)
            self.assertIn(patch.get("severity"), ALLOWED_SEVERITIES)
            self.assertIsInstance(patch.get("models"), list)
            self.assertTrue(patch["models"], f"{pid}: models must not be empty")
            self.assertRegex(patch.get("min_build", ""), VALID_DATE_RE)
            self.assertRegex(patch.get("max_build", ""), VALID_DATE_RE)
            self.assertIsInstance(patch.get("reboot_required"), bool)

            for svc in patch.get("reload_services", []):
                self.assertIn(svc, ALLOWED_SERVICES, f"{pid}: forbidden service {svc!r}")

            files = patch.get("files", [])
            self.assertTrue(isinstance(files, list) and len(files) > 0, f"{pid}: files must be non-empty")
            for f in files:
                src = f.get("src", "")
                dst = f.get("dst", "")
                mode = f.get("mode", "")
                sha = f.get("sha256", "")
                self.assertTrue(src.startswith("Patches/files/"), f"{pid}: src must live under Patches/files/")
                self.assertNotIn("..", src)
                self.assertNotIn("..", dst)
                self.assertTrue(dst.startswith(ALLOWED_DST_PREFIXES), f"{pid}: forbidden dst {dst!r}")
                self.assertFalse(dst.startswith(FORBIDDEN_DST_PREFIXES), f"{pid}: forbidden dst {dst!r}")
                self.assertIn(mode, ALLOWED_MODES, f"{pid}: invalid mode {mode!r}")
                self.assertRegex(sha, VALID_SHA256_RE, f"{pid}: invalid sha256 {sha!r}")

                src_file = REPO / src
                self.assertTrue(src_file.is_file(), f"{pid}: missing payload file {src}")
                actual_sha = hashlib.sha256(src_file.read_bytes()).hexdigest()
                self.assertEqual(actual_sha, sha, f"{pid}: sha256 mismatch for {src}")


if __name__ == "__main__":
    unittest.main()
