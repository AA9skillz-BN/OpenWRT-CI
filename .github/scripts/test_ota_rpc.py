"""Exercise the rpcd backend in ucode; only its process/UCI I/O is replaced."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]
UCODE = os.environ.get("UCODE_TEST_BIN") or shutil.which("ucode")


@unittest.skipUnless(UCODE, "ucode runtime required (installed by Linux CI)")
class OtaRpcTests(unittest.TestCase):
    def test_ap_rpc_contract(self):
        self.exercise_device("AP3000M", "ap3000m")

    def exercise_device(self, device, cli):
        source = (REPO / f"Scripts/{device}/luci-app-{cli}-ota/root/usr/share/rpcd/ucode/{cli}-ota.uc").read_text(encoding="utf-8")
        source = re.sub(r"^import .*?;$", "", source, flags=re.M)
        harness = '''
let code = 0, output = 'started', calls = [], is_enabled = '1', files = {}, store = {};
function popen(command, mode) {
    push(calls, command);
    return { read: function() { return output; }, close: function() { return code; } };
}
function readfile(p) {
    if (p == '/etc/ap3000m-build.tag') return 'fixture-tag';
    return files[p] ?? null;
}
function writefile(p, v) { files[p] = '' + v; return length('' + v); }
function unlink(p) { delete files[p]; return true; }
function chmod(p, m) { return true; }
function cursor() {
    return {
        get: function(c, s, k) {
            if (k == 'enabled') return is_enabled;
            return store[k] ?? null;
        },
        set: function(c, s, k, v) { store[k] = v; return true; },
        delete: function(c, s, k) { delete store[k]; return true; },
        commit: function() { return true; }
    };
}
function load_backend() {
''' + source + '''
}
let api = load_backend()['luci.ap3000m_ota'];
let req = { args: { keep: true, tag: 'AP3000M-test' } };
let r = api.upgrade.call(req);
assert(r.started == true);
assert(index(calls[0], 'upgrade --background --keep --yes --tag AP3000M-test') >= 0);
let rm = api.upgrade.call({ args: { keep: true, tag: 'AP3000M-test', mode: 'custom' } });
assert(rm.started == true);
assert(index(calls[length(calls) - 1], 'upgrade --background --mode custom --yes --tag AP3000M-test') >= 0);
assert(api.upgrade.call({ args: { keep: true, tag: 'AP3000M-test', mode: 'bad;cmd' } }).error != null);
assert(api.save_keep.call({ args: { mode: 'custom', items: ['fm350', 'openbox'] } }).ok == true);
assert(store.keep_mode == 'custom' && length(store.keep_item) == 2);
assert(api.save_keep.call({ args: { mode: 'custom', items: ['../bad'] } }).error != null);
output = '{"ok":true,"syntax_ok":true,"syntax_error":"","lines":2,"bytes":20,"has_crlf":false,"warnings":[]}';
assert(api.script_check.call({ args: { content: '#!/bin/sh\\necho hi\\n' } }).syntax_ok == true);
assert(api.script_save.call({ args: { enabled: true, content: '#!/bin/sh\\necho hi\\n' } }).ok == true);
assert(api.script_get.call().enabled == true);
output = '{"ok":true,"can_proceed":true,"blocked_count":0,"warn_count":0,"checks":[]}';
assert(api.preflight.call({ args: { tag: 'AP3000M-test', mode: 'custom' } }).can_proceed == true);
assert(api.preflight.call({ args: { tag: 'bad;tag', mode: 'custom' } }).error != null);
code = 1; output = 'image check failed';
r = api.upgrade_tag.call(req);
assert(r.started != true && r.error == output);
code = 0; output = 'unexpected output';
assert(api.download.call(req).started != true);
output = 'started';
let count = length(calls);
is_enabled = '0';
assert(api.upgrade.call(req).error != null);
assert(api.download.call(req).error != null);
assert(api.check.call().error != null);
assert(api.save_keep.call({ args: { mode: 'custom', items: ['fm350'] } }).error != null);
assert(api.script_save.call({ args: { enabled: true, content: 'echo 1' } }).error != null);
assert(length(calls) == count);
is_enabled = '1';
req.args.tag = 'AP3000M-test; echo injected';
assert(api.upgrade.call(req).error != null);
assert(api.upgrade_tag.call(req).error != null);
assert(api.download.call(req).error != null);
assert(length(calls) == count);
code = 1; output = '{"latest":"AP3000M-false-success"}';
assert(api.check.call().error != null);
code = 0; output = '{"latest":"AP3000M-ok"}';
assert(api.check.call().latest == 'AP3000M-ok');
print('rpc behavior verified\\n');
'''
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "rpc.uc"
            script.write_text(harness, encoding="utf-8", newline="\n")
            result = subprocess.run([UCODE, str(script)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("rpc behavior verified", result.stdout)


if __name__ == "__main__":
    unittest.main()
