"""Exercise the locked zwrt-ota downloader with the locked OpenWrt shell/UCI libraries."""
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from _test_helpers import BASH, JQ, REPO, cached_download, run_bash, write_lf


@lru_cache(maxsize=3)
def libraries(model="AP3000M"):
    lock = json.loads((REPO / "Profiles/sources.lock.json").read_text(encoding="utf-8"))[model]
    slug = lock["url"].removeprefix("https://github.com/").removesuffix(".git")
    base = f"https://raw.githubusercontent.com/{slug}/{lock['commit']}/"
    data = {}
    for name, package in (("lib/functions.sh", "base-files"), ("lib/config/uci.sh", "system/uci")):
        key = f"openwrt-{lock['commit']}-{name.replace('/', '_')}"
        data[name] = cached_download(base + f"package/{package}/files/" + name, cache_name=key).decode("utf-8")
    return data


@lru_cache(maxsize=1)
def zwrt_ota_script():
    lock = json.loads((REPO / "Profiles/packages.lock.json").read_text(encoding="utf-8"))["zwrt-ota"]
    slug = lock["url"].removeprefix("https://github.com/").removesuffix(".git")
    url = f"https://raw.githubusercontent.com/{slug}/{lock['commit']}/root/usr/sbin/zwrt-ota"
    key = f"zwrt-ota-{lock['commit']}-script"
    return cached_download(url, cache_name=key).decode("utf-8")


@unittest.skipUnless(BASH and JQ, "Bash and jq required")
class OtaMirrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        libraries()
        zwrt_ota_script()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_download(self, model="AP3000M", *, mode="mirrors", broken=False, corrupt=False, shell=None):
        source = zwrt_ota_script().rsplit('\nmain "$@"', 1)[0]
        # Redirect only filesystem boundaries; execute the actual upstream helpers.
        source = source.replace('/lib/functions.sh', '"$TASK_TMP/functions.sh"')
        if broken:
            start = source.index("mirror_list() (")
            end = source.index("\nhuman_mb()", start)
            source = source[:start] + '''mirror_list() {
    [ "$(use_mirror)" = 1 ] || return 0
    . "$TASK_TMP/functions.sh"
    config_load zwrt_ota 2>/dev/null || return 0
    config_list_foreach main mirror echo
}
''' + source[end:]
        lib = libraries(model)["lib/functions.sh"].replace('/lib/config/uci.sh', '"$TASK_TMP/uci.sh"')
        write_lf(self.root / "functions.sh", lib)
        uci = libraries(model)["lib/config/uci.sh"].replace('/sbin/uci', 'uci_fixture')
        write_lf(self.root / "uci.sh", uci)
        tag = model + "-immortalwrt-master-test"
        name = "zwrt-airpi_ap3000m-sysupgrade.bin"
        api = [{"tag_name": tag, "draft": False, "prerelease": False, "assets": [
            {"name": name, "size": 4, "digest": "sha256:" + hashlib.sha256(b"good").hexdigest()}]}]
        (self.root / "api.json").write_text(json.dumps(api), encoding="utf-8")
        (self.root / "empty.env").write_text("", encoding="utf-8")
        fixture = '''
unset IPKG_INSTROOT CONFIG_LIST_STATE NO_CALLBACK
jq() { "$OTA_TEST_JQ" "$@"; }
use_mirror() { if [ "$TEST_MODE" = disabled ]; then echo 0; else echo 1; fi; }
cfg() { return 1; }
tag_prefix() { printf 'AP3000M-immortalwrt-master-'; }
asset_match() { printf 'airpi_ap3000m'; }
need_tools() { :; }
work_dir() { printf '%s' "$TASK_TMP"; }
free_kb() { echo 999999; }
fetch_api() { cat "$TASK_TMP/api.json"; }
uci_fixture() {
    printf '%s\\n' "$*" >> "$TASK_TMP/uci-calls"
    [ "$TEST_MODE" != missing ] || return 1
    [ "$TEST_MODE" != empty ] || { printf "package test\\nconfig main 'main'\\n"; return; }
    printf "package test\\nconfig main 'main'\\n list mirror 'https://one.invalid/'\\n list mirror 'https://two.invalid/'\\n"
}
curl() {
    output=''
    while [ "$#" -gt 0 ]; do
        if [ "$1" = -o ]; then shift; output="$1"; else url="$1"; fi
        shift
    done
    printf '%s\\n' "$url" >> "$TASK_TMP/download-urls"
    case "$url" in https://one.invalid/*) return 22;; esac
    if [ "$TEST_CORRUPT" = 1 ]; then printf evil > "$output"; else printf good > "$output"; fi
}
DIR_DEFAULT="$TASK_TMP"
DL_TAG_FILE="$TASK_TMP/dl.tag"; DL_RESULT_FILE="$TASK_TMP/dl.result"
OP_FILE="$TASK_TMP/op.json"; OP_LOG="$TASK_TMP/op.log"
'''
        trailer = '''
sentinel=caller
CONFIG_SECTION=caller
cmd_download
[ "$CONFIG_SECTION" = caller ] || exit 91
case "$-" in *u*) ;; *) exit 92;; esac
[ "$sentinel" = caller ] || exit 93
'''
        return run_bash(
            self.root,
            source + fixture + trailer,
            env=dict(
                TEST_MODE=mode,
                TEST_CORRUPT="1" if corrupt else "0",
                ZWRT_OTA_ENV_FILE=(self.root / "empty.env").as_posix(),
            ),
            shell=shell,
            timeout=30,
        )

    def test_old_helper_reproduces_real_library_abort_before_any_download(self):
        result = self.run_download(broken=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "download-urls").exists())
        self.assertFalse((self.root / "uci-calls").exists())

    def test_downloader_tries_configured_mirrors_and_retains_strict_caller(self):
        (self.root / "download-urls").unlink(missing_ok=True)
        result = self.run_download()
        self.assertEqual(result.returncode, 0, result.stderr)
        urls = (self.root / "download-urls").read_text().splitlines()
        self.assertEqual(len(urls), 2)
        self.assertTrue(urls[0].startswith("https://one.invalid/https://github.com/"))
        self.assertTrue(urls[1].startswith("https://two.invalid/https://github.com/"))
        self.assertIn("sha256 校验通过", result.stderr)

    def test_disabled_missing_or_empty_mirror_config_falls_back_to_direct(self):
        for mode in ("disabled", "missing", "empty"):
            with self.subTest(mode=mode):
                for pattern in ("*.bin*", "download-urls", "uci-calls"):
                    for path in self.root.glob(pattern):
                        path.unlink()
                result = self.run_download(mode=mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                urls = (self.root / "download-urls").read_text().splitlines()
                self.assertEqual(len(urls), 1)
                self.assertTrue(urls[0].startswith("https://github.com/"))
                if mode == "disabled":
                    self.assertFalse((self.root / "uci-calls").exists())

    def test_mirror_bytes_still_require_the_release_digest(self):
        result = self.run_download(corrupt=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("sha256 校验失败", result.stderr)
        self.assertFalse((self.root / "AP3000M-immortalwrt-master-test.bin").exists())

    @unittest.skipIf(os.name == "nt", "BusyBox ash executes on Linux")
    def test_real_busybox_ash_download_with_openwrt_config_helpers(self):
        busybox = shutil.which("busybox")
        self.assertIsNotNone(busybox, "busybox required to verify the router shell")
        result = self.run_download(shell=[busybox, "ash"])
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
