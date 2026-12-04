"""Run actual device runtime scripts (FM350 shared lib, first-boot, RNDIS guard, cron) in isolation."""
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from _test_helpers import BASH, FM350_COMMON, REPO, run_bash


def read(name):
    return (REPO / name).read_text(encoding="utf-8")


@unittest.skipUnless(BASH, "bash required")
class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def shell(self, source, body="", args=()):
        return run_bash(self.root, source + "\n" + body, args=args, filename="run.sh")

    def guard(self, body):
        source = read("Scripts/AP3000M/rdnis-guard/ap3000m-rdnis-guard").rsplit('\nmain "$@"', 1)[0]
        return self.shell(source, 'sleep() { :; }\nlog() { :; }\n' + body)

    def test_fm350_common_identity_at_port_and_carrier_apn_helpers(self):
        result = self.shell(f'. "{FM350_COMMON.as_posix()}"', r'''
set -eu
export MSYS=winsymlinks:nativestrict
bus="$TASK_TMP/bus/usb/devices"
fm350="$TASK_TMP/devices/2-1"
other="$TASK_TMP/devices/1-1"
mkdir -p "$bus" "$fm350/2-1:1.6/ttyUSB3" "$other/1-1:1.6/ttyUSB0"
printf '0e8d\n' > "$fm350/idVendor"
printf '7127\n' > "$fm350/idProduct"
printf '0e8d\n' > "$other/idVendor"
printf '1234\n' > "$other/idProduct"
ln -s "$fm350/2-1:1.6" "$bus/2-1:1.6"
ln -s "$other/1-1:1.6" "$bus/1-1:1.6"
ln -s "$fm350" "$bus/2-1"
ln -s "$other" "$bus/1-1"

fm350_is_ifc "$bus/2-1:1.6" || exit 90
if fm350_is_ifc "$bus/1-1:1.6"; then exit 91; fi
if fm350_is_ifc "$bus/missing"; then exit 92; fi
fm350_usb_present "$bus" || exit 93
[ "$(fm350_find_at_port "$bus")" = "/dev/ttyUSB3" ] || exit 94
[ "$(fm350_apn_for_imsi 460022891828267)" = "CMNET" ] || exit 95
[ "$(fm350_apn_for_imsi 460115674800448)" = "CTNET" ] || exit 96
[ "$(fm350_apn_for_imsi 460011234567890)" = "3GNET" ] || exit 97
[ "$(fm350_apn_for_imsi 460151234567890)" = "CBNET" ] || exit 98
if fm350_apn_for_imsi 999991234567890 >/dev/null; then exit 99; fi
fm350_is_default_apn "ctnet" || exit 100
fm350_is_default_apn "" || exit 101
if fm350_is_default_apn "custom.vpdn.apn"; then exit 102; fi
''')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_first_boot_fm350_sets_legacy_unbound_policy_for_stock_17_firmware(self):
        source = read("Scripts/AP3000M/fm350-ap3000m")
        adapted = (
            source.replace("$(fm350_find_at_port)", "$(mock_find_at_port)")
            .replace("/etc/init.d/fm350d", "mock_init")
            .replace("exit 0", "return 0")
            .replace("exit 1", "return 1")
        )
        harness = f"""
run_first_boot() {{
{adapted}
}}
mock_find_at_port() {{ printf '/dev/ttyUSB3'; }}
mock_init() {{ return 1; }}
logger() {{ :; }}

fm350d() {{
  case "$1" in
    info) printf '{{"info":{{"imsi":"460022891828267","firmware":"81600.0000.00.29.23.17"}},"ok":true}}\\n' ;;
    at) printf '{{"result":"+CGDCONT: 1,\\"IPV4V6\\",\\"ims\\"\\\\n+CGDCONT: 2,\\"IPV4V6\\",\\"CMNET\\"\\\\nOK"}}\\n' ;;
  esac
}}
uci() {{
  case "$*" in
    "-q get fm350.main.at_port") printf '/dev/ttyUSB1' ;;
    "-q get fm350.main.unbound_policy") printf 'auto' ;;
    "-q get fm350.main.apn") printf 'ctnet' ;;
    "-q get fm350.main.cid") printf '1' ;;
    set*) printf '%s\\n' "$*" >> "$TASK_TMP/uci_sets" ;;
  esac
}}
run_first_boot > "$TASK_TMP/out" || exit 90
grep -qx 'set fm350.main.at_port=/dev/ttyUSB3' "$TASK_TMP/uci_sets" || exit 91
grep -qx 'set fm350.main.unbound_policy=legacy' "$TASK_TMP/uci_sets" || exit 92
grep -qx 'set fm350.main.apn=CMNET' "$TASK_TMP/uci_sets" || exit 93
grep -qx 'set fm350.main.cid=2' "$TASK_TMP/uci_sets" || exit 94
grep -q '460022\\*\\*\\*\\*' "$TASK_TMP/out" || exit 95
! grep -q '460022891828267' "$TASK_TMP/out" || exit 96
"""
        result = self.shell(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_rdnis_guard_stops_daemon_before_cfun_and_filters_usb_vid_pid(self):
        source = read("Scripts/AP3000M/rdnis-guard/ap3000m-rdnis-guard").rsplit('\nmain "$@"', 1)[0]
        adapted = source.replace("/etc/init.d/fm350d", "fm350d_init")
        harness = f"""
{adapted}
sleep() {{ :; }}
log() {{ printf '%s\\n' "$*" >> "$TASK_TMP/logs"; }}
timeout() {{ shift; "$@"; }}
mkdir -p "$TASK_TMP/devices/1-1/1-1:1.6/ttyUSB0" "$TASK_TMP/devices/2-1/2-1:1.6/ttyUSB3" "$TASK_TMP/bus"
printf '1a86\\n' > "$TASK_TMP/devices/1-1/idVendor"
printf '7523\\n' > "$TASK_TMP/devices/1-1/idProduct"
printf '0e8d\\n' > "$TASK_TMP/devices/2-1/idVendor"
printf '7127\\n' > "$TASK_TMP/devices/2-1/idProduct"
ln -s "$TASK_TMP/devices/1-1/1-1:1.6" "$TASK_TMP/bus/1-1:1.6"
ln -s "$TASK_TMP/devices/2-1/2-1:1.6" "$TASK_TMP/bus/2-1:1.6"
FM350_USB_DEVICES_DIR="$TASK_TMP/bus"

[ "$(at_port_from_usb)" = "/dev/ttyUSB3" ] || exit 90

# Verify watch_once is silent when offline
uci() {{ printf '1'; }}
fm350d_init() {{ printf 'init:%s\\n' "$1" >> "$TASK_TMP/events"; [ "$1" != running ]; }}
fm350d() {{ printf 'at:%s\\n' "$*" >> "$TASK_TMP/events"; printf '{{"ok":false}}'; }}
jsonfilter() {{ cat >/dev/null; printf 'false'; }}
verify_healed() {{ return 0; }}
watch_once
[ ! -e "$TASK_TMP/logs" ] || exit 91

# Verify level1 stops fm350d BEFORE sending AT+CFUN=1,1
rm -f "$TASK_TMP/events"
uci() {{ if [ "$1" = "-q" ]; then printf '/dev/ttyUSB3'; fi; }}
level1
head -n 3 "$TASK_TMP/events" | tr '\\n' ',' | grep -q '^init:stop,init:running,at:at AT+CFUN=1,1,' || exit 92
grep -q '未收到 AT 复位确认' "$TASK_TMP/logs" || exit 93
"""
        result = self.shell(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_disappeared_modem_and_timeout_never_report_recovery(self):
        result = self.guard('''
wait_dial() { return 1; }
snapshot() { printf '0 0 0'; }
verify_healed && exit 90
wait_dial() { return 0; }
dev_exists() { return 1; }
verify_healed && exit 91
exit 0
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_recovery_requires_fresh_probe_reply(self):
        for counters, probe_status, expected in (("5 10 0", 1, 11), ("", 0, 11), ("5 10 0", 0, 0)):
            result = self.guard('''
wait_dial() { return 0; }
dev() { printf 'eth2'; }
modem_link() { printf '7 usb'; }
have_ipv4() { return 0; }
have_route() { return 0; }
snapshot() { printf '%s' ''' + repr(counters) + '''; [ -n ''' + repr(counters) + ''' ]; }
probe_link() { return ''' + str(probe_status) + '''; }
verify_healed
''')
            self.assertEqual(result.returncode, expected, result.stderr)

    def test_reset_cooldown_blocks_another_attempt(self):
        result = self.guard('''
LAST_RESET="$TASK_TMP/last-reset"
claim_reset || exit 87
if claim_reset; then exit 88; fi
exit 0
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_probe_window_classifies_fresh_activity_on_same_device(self):
        for after, probe_status, new_index, expected in (
                ("100 200 6", 1, 7, 12), ("100 203 5", 1, 7, 10),
                ("100 200 5", 1, 7, 11), ("101 203 5", 1, 7, 11),
                ("100 200 6", 2, 7, 11), ("1 2 0", 1, 7, 11),
                ("100 200 6", 1, 8, 11), ("101 201 5", 0, 7, 0)):
            with self.subTest(after=after, probe_status=probe_status, new_index=new_index):
                result = self.guard(f'''
dev() {{ printf 'eth2'; }}
modem_link() {{ if [ -f "$TASK_TMP/probed" ]; then printf '{new_index} usb'; else printf '7 usb'; fi; }}
have_ipv4() {{ return 0; }}
have_route() {{ return 0; }}
snapshot() {{ if [ -f "$TASK_TMP/probed" ]; then printf '{after}'; else printf '100 200 5'; fi; }}
probe_link() {{ touch "$TASK_TMP/probed"; return {probe_status}; }}
sample_window eth2 '7 usb'
''')
                (self.root / "probed").unlink(missing_ok=True)
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_automatic_reset_requires_two_error_windows_and_daemon_opt_out(self):
        for first, second, data_guard, net_guard, allow_reset, expected in (
                (12, 12, "", "1", 0, 0), (12, 12, "0", "", 0, 0),
                (10, 12, "0", "0", 0, 0), (12, 0, "0", "0", 0, 0),
                (12, 12, "0", "0", 1, 0), (12, 12, "0", "0", 0, 88)):
            with self.subTest(first=first, second=second, data_guard=data_guard, net_guard=net_guard):
                result = self.guard(f'''
dev() {{ printf 'eth2'; }}
modem_link() {{ printf '7 usb'; }}
have_ipv4() {{ return 0; }}
have_route() {{ return 0; }}
watch_enabled() {{ return 0; }}
uci() {{
  case "$*" in
    *data_guard) printf '%s' '{data_guard}' ;;
    *net_guard) printf '%s' '{net_guard}' ;;
  esac
}}
claim_reset() {{ return {allow_reset}; }}
heal() {{ exit 88; }}
sample_window() {{
  if [ -f "$TASK_TMP/sampled" ]; then return {second}; fi
  touch "$TASK_TMP/sampled"
  return {first}
}}
watch_once
''')
                (self.root / "sampled").unlink(missing_ok=True)
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_missing_counters_are_unknown_rather_than_healthy(self):
        result = self.guard('''
dev() { printf 'eth2'; }; modem_link() { printf '7 usb'; }
have_ipv4() { return 0; }; have_route() { return 0; }
stat() { return 1; }
cmd_check
''')
        self.assertEqual(result.returncode, 11, result.stderr)

    def test_route_must_belong_to_the_modem(self):
        result = self.guard('''
dev() { printf 'usb0'; }
ip() { printf '%s\n' "$*" > "$TASK_TMP/ip-args"; return 0; }
have_route
''')
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.root / "ip-args").read_text().strip(), "-4 route show default dev usb0")

    def test_watch_switch_stops_existing_cron_calls(self):
        result = self.guard('''
uci() { printf 0; }
heal() { exit 90; }
watch_once
MODE=watch
acquire_lock() { exit 91; }
main
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipIf(os.name == "nt" or not shutil.which("flock"), "Linux flock required")
    def test_recovery_modes_share_kernel_lock_and_ignore_old_pid_contents(self):
        result = self.guard('''
LOCK="$TASK_TMP/guard.lock"
printf 99999999 > "$LOCK"
( acquire_lock && touch "$TASK_TMP/first"; ) || exit 90
acquire_lock || exit 91
( exec 9>&-; acquire_lock ) && exit 92
exit 0
''')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_cron_installation_is_idempotent_preserves_other_jobs_and_retires_rdnis_cron(self):
        cron = self.root / "crontabs/root"
        cron.parent.mkdir(exist_ok=True)
        cron.write_text("0 0 * * * other-job\n*/5 * * * * /usr/sbin/ap3000m-rdnis-guard --watch >/dev/null 2>&1\n")
        source = read("Scripts/AP3000M/ota/99-ap3000m-ota-cron").replace("/etc/crontabs", '"$TASK_TMP/crontabs"')
        source = source.replace("/etc/init.d/cron", "cron_mock").replace("exit 0", ":")
        result = self.shell('cron_mock() { :; }; logger() { :; }\n' + source + source)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = cron.read_text().splitlines()
        self.assertEqual(lines, [
            "0 0 * * * other-job",
            "15 4 * * * /usr/sbin/ap3000m-ota check --cache >/dev/null 2>&1",
        ])


if __name__ == "__main__":
    unittest.main()
