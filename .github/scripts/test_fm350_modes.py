"""Check the real AP build hook invokes the unified plugin adaptations and rejects unknown modes."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest

REPO = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") or ("C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else None)


@unittest.skipUnless(BASH, "Bash is required for the device hook")
class Fm350ModeTests(unittest.TestCase):
    def test_modes_invoke_unified_patch_scripts_and_reject_unknown(self):
        script = (
            'set -eu\n'
            'python3() { printf "%s\\n" "$1"; }\n'
            f'source "{(REPO / "Devices/AP3000M/hooks/private.sh").as_posix()}"\n'
        )
        for mode, success in (("locked", True), ("latest", True), ("auto", True), ("other", False)):
            with self.subTest(mode=mode):
                result = subprocess.run(
                    [BASH, "-c", script],
                    text=True,
                    capture_output=True,
                    env=dict(
                        os.environ,
                        GITHUB_WORKSPACE="/repo",
                        WRT_PLUGIN_MODE=mode,
                        WRT_RELEASE_TAG="AP3000M-test-1-1",
                    ),
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)
                if success:
                    invoked = result.stdout.splitlines()
                    self.assertIn("/repo/.github/scripts/openclash-core.py", invoked)
                    self.assertIn("/repo/Devices/AP3000M/hooks/system-defaults.py", invoked)
                    self.assertIn("/repo/.github/scripts/device-repack.py", invoked)
                    self.assertNotIn("/repo/Devices/AP3000M/hooks/fm350/fix-pdp-dns.py", invoked)
                    self.assertNotIn("/repo/Devices/AP3000M/hooks/fm350/fix-packaging.py", invoked)
                    self.assertIn("/repo/.github/scripts/device_assets.py", invoked)
                else:
                    self.assertIn("Unsupported AP3000M plugin mode", result.stderr)


if __name__ == "__main__":
    unittest.main()
