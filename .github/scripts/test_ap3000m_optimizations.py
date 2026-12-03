"""Regression tests for AP3000M FM350 USB3/RNDIS tuning, guard, OTA UI and defaults."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") or ("C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else None)
NODE = shutil.which("node")

SPEC = importlib.util.spec_from_file_location(
    "ap3000m_system_defaults", REPO / "Scripts/AP3000M/system-defaults.py"
)
sys_defaults = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sys_defaults)


IMMORTAL_CONFIG_GENERATE = """#!/bin/sh
generate_static_network() {
\tuci -q batch <<-EOF
\t\tdelete network.globals
\t\tset network.globals='globals'
\t\tset network.globals.dhcp_default_duid='auto'
\tEOF
}

generate_static_system() {
\tuci -q batch <<-EOF
\t\tdelete system.@system[0]
\t\tadd system system
\t\tset system.@system[-1].hostname='ImmortalWrt'
\t\tset system.@system[-1].timezone='GMT0'
\t\tset system.@system[-1].zonename='UTC'
\t\tset system.@system[-1].ttylogin='0'
\t\tset system.@system[-1].log_size='128'
\t\tset system.@system[-1].urandom_seed='0'

\t\tdelete system.ntp
\t\tset system.ntp='timeserver'
\t\tset system.ntp.enabled='1'
\t\tset system.ntp.enable_server='0'
\t\tadd_list system.ntp.server='time.apple.com'
\t\tadd_list system.ntp.server='time1.google.com'
\t\tadd_list system.ntp.server='time.cloudflare.com'
\t\tadd_list system.ntp.server='pool.ntp.org'
\tEOF
}
"""

OPENWRT_CONFIG_GENERATE = IMMORTAL_CONFIG_GENERATE.replace(
    "\t\tadd_list system.ntp.server='time.apple.com'\n"
    "\t\tadd_list system.ntp.server='time1.google.com'\n"
    "\t\tadd_list system.ntp.server='time.cloudflare.com'\n"
    "\t\tadd_list system.ntp.server='pool.ntp.org'\n",
    "\t\tadd_list system.ntp.server='0.openwrt.pool.ntp.org'\n"
    "\t\tadd_list system.ntp.server='1.openwrt.pool.ntp.org'\n"
    "\t\tadd_list system.ntp.server='2.openwrt.pool.ntp.org'\n"
    "\t\tadd_list system.ntp.server='3.openwrt.pool.ntp.org'\n",
)

IMMORTAL_DHCP = """config dnsmasq
\toption expandhosts\t1
\toption min_cache_ttl\t3600
\toption use_stale_cache\t3600
\toption cachesize\t8000
"""

OPENWRT_DHCP = """config dnsmasq
\toption expandhosts\t1
\toption cachesize\t1000
"""


class Ap3000mDefaultsTests(unittest.TestCase):
    def test_config_generate_patches_immortalwrt_and_openwrt_repeatably(self):
        for source in (IMMORTAL_CONFIG_GENERATE, OPENWRT_CONFIG_GENERATE):
            patched = sys_defaults.patch_config_generate(source)
            self.assertEqual(patched, sys_defaults.patch_config_generate(patched))
            self.assertIn("set system.@system[-1].timezone='CST-8'", patched)
            self.assertIn("set system.@system[-1].zonename='Asia/Shanghai'", patched)
            self.assertIn("set system.@system[-1].cronloglevel='9'", patched)
            self.assertIn("set system.@system[-1].log_size='256'", patched)
            self.assertNotIn("set system.@system[-1].log_size='128'", patched)
            self.assertIn("set network.globals.packet_steering='1'", patched)
            self.assertIn("add_list system.ntp.server='ntp.aliyun.com'", patched)
            self.assertIn("add_list system.ntp.server='ntp.tencent.com'", patched)
            self.assertNotIn("time1.google.com", patched)
            self.assertNotIn("0.openwrt.pool.ntp.org", patched)

    def test_dhcp_conf_normalizes_min_cache_ttl_to_300_repeatably(self):
        for source in (IMMORTAL_DHCP, OPENWRT_DHCP):
            patched = sys_defaults.patch_dhcp_conf(source)
            self.assertEqual(patched, sys_defaults.patch_dhcp_conf(patched))
            self.assertIn("\toption min_cache_ttl\t300\n", patched)
            self.assertIn("\toption cachesize\t8000\n", patched)
            self.assertIn("\toption dnsforwardmax\t1000\n", patched)
            self.assertIn("\toption allservers\t1\n", patched)
            self.assertIn("\tlist server\t'223.5.5.5'\n", patched)
            self.assertIn("\tlist server\t'119.29.29.29'\n", patched)
            self.assertIn("\tlist server\t'2400:3200::1'\n", patched)
            self.assertNotIn("min_cache_ttl\t3600", patched)

    def test_drift_in_config_generate_or_dhcp_conf_fails_before_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp)
            cg = tree / sys_defaults.CONFIG_GENERATE
            dhcp = tree / sys_defaults.DHCP_CONF
            cg.parent.mkdir(parents=True)
            dhcp.parent.mkdir(parents=True)
            cg.write_text(IMMORTAL_CONFIG_GENERATE, encoding="utf-8", newline="\n")
            dhcp.write_text("config dnsmasq\n\toption unknown\t1\n", encoding="utf-8", newline="\n")
            with self.assertRaisesRegex(ValueError, "dhcp.conf"):
                sys_defaults.configure(tree)
            self.assertEqual(cg.read_text(encoding="utf-8"), IMMORTAL_CONFIG_GENERATE)

    def test_profile_and_config_include_all_ap3000m_gates_and_retire_old_hotplug(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        for pkg in ("sgdisk", "iputils-ping", "kmod-usb-net-cdc-mbim"):
            self.assertIn(pkg, profile["required_packages"])
        for retired in (
            "/etc/hotplug.d/net/20-ap3000m-net-tune",
            "/etc/init.d/ap3000m-rdnis-guard",
            "/etc/rc.d/S98ap3000m-rdnis-guard",
            "/etc/uci-defaults/99-ap3000m-rdnis-cron",
        ):
            self.assertIn(retired, profile["forbidden_files"])
        self.assertFalse((REPO / "Scripts/AP3000M/net-tune/20-ap3000m-net-tune").exists())
        self.assertFalse((REPO / "Scripts/AP3000M/rdnis-guard/99-ap3000m-rdnis-cron").exists())
        self.assertFalse((REPO / "Scripts/AP3000M/rdnis-guard/ap3000m-rdnis-guard-boot").exists())
        required = {item["path"]: item for item in profile["required_files"]}
        expected_sources = {
            "/etc/uci-defaults/98-ap3000m-gpt-fix": ("Scripts/AP3000M/98-ap3000m-gpt-fix", True),
            "/etc/hotplug.d/net/90-ap3000m-net-tune": ("Scripts/AP3000M/net-tune/90-ap3000m-net-tune", True),
            "/etc/hotplug.d/iface/90-ap3000m-iface-tune": ("Scripts/AP3000M/net-tune/90-ap3000m-iface-tune", True),
            "/etc/sysctl.d/99-ap3000m-tune.conf": ("Scripts/AP3000M/net-tune/99-ap3000m-tune.conf", False),
            "/usr/sbin/ap3000m": ("Scripts/AP3000M/toolbox/ap3000m", True),
            "/usr/sbin/ap": ("Scripts/AP3000M/toolbox/ap", True),
            "/etc/config/ap3000m_ota": ("Scripts/AP3000M/ota/ap3000m_ota.config", False),
            "/usr/share/luci/menu.d/luci-app-ap3000m-ota.json": (
                "Scripts/AP3000M/luci-app-ap3000m-ota/root/usr/share/luci/menu.d/luci-app-ap3000m-ota.json", False
            ),
            "/usr/share/rpcd/acl.d/luci-app-ap3000m-ota.json": (
                "Scripts/AP3000M/luci-app-ap3000m-ota/root/usr/share/rpcd/acl.d/luci-app-ap3000m-ota.json", False
            ),
        }
        for path, (src, exe) in expected_sources.items():
            self.assertEqual(required[path]["source"], src)
            if exe:
                self.assertTrue(required[path].get("executable"))
        self.assertTrue(required["/etc/uci-defaults/99-ap3000m-ota-cron"].get("executable"))
        self.assertEqual(required["/bin/config_generate"]["build_source"], "package/base-files/files/bin/config_generate")
        self.assertEqual(required["/etc/config/dhcp"]["build_source"], "package/network/services/dnsmasq/files/dhcp.conf")
        tune_conf = (REPO / "Scripts/AP3000M/net-tune/99-ap3000m-tune.conf").read_text(encoding="utf-8")
        self.assertIn("net.core.rps_sock_flow_entries=32768", tune_conf)
        self.assertIn("net.core.netdev_budget=600", tune_conf)

    def test_ota_overview_uses_darkmode_safe_tokens_and_luci_modal(self):
        view_path = REPO / "Scripts/AP3000M/luci-app-ap3000m-ota/htdocs/luci-static/resources/view/ap3000m-ota/overview.js"
        text = view_path.read_text(encoding="utf-8")
        self.assertIn("'require ui';", text)
        self.assertIn("ui.showModal(", text)
        self.assertNotIn("confirm(", text)
        self.assertNotIn("#333", text)
        self.assertNotIn("#e6e6e6", text)
        if NODE:
            res = subprocess.run([NODE, "--check", str(view_path)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)


@unittest.skipUnless(BASH, "bash required")
class Ap3000mRuntimeScriptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_sh(self, script_text):
        script = self.root / "test.sh"
        prefix = 'TASK_TMP=$(cygpath -u "$TASK_TMP")\n' if os.name == "nt" else ""
        script.write_text(prefix + script_text, encoding="utf-8", newline="\n")
        return subprocess.run(
            [BASH, script.as_posix()],
            text=True,
            capture_output=True,
            encoding="utf-8",
            env=dict(os.environ, TASK_TMP=self.root.as_posix()),
        )

    def test_gpt_fix_runs_only_for_ap3000m_with_unaligned_backup_header(self):
        source = (REPO / "Scripts/AP3000M/98-ap3000m-gpt-fix").read_text(encoding="utf-8")
        adapted = (
            source.replace("/tmp/sysinfo/board_name", '"$TASK_TMP/board_name"')
            .replace('[ -b /dev/mmcblk0 ]', '[ -e "$TASK_TMP/mmcblk0" ]')
            .replace("/dev/mmcblk0", '"$TASK_TMP/mmcblk0"')
            .replace("exit 0", "return 0")
        )
        harness = f"""
run_gpt() {{
{adapted}
}}
logger() {{ :; }}
sgdisk() {{
  printf '%s\\n' "$*" >> "$TASK_TMP/calls"
  if [ "$1" = "-v" ]; then
    cat "$TASK_TMP/verify_out"
  fi
  return 0
}}
printf 'other,board\\n' > "$TASK_TMP/board_name"
touch "$TASK_TMP/mmcblk0"
printf "Problem: The secondary header's self-pointer indicates that it doesn't reside at the end of the disk.\\n" > "$TASK_TMP/verify_out"
run_gpt
[ ! -e "$TASK_TMP/calls" ] || exit 90

printf 'airpi,ap3000m\\n' > "$TASK_TMP/board_name"
printf 'No problems found.\\n' > "$TASK_TMP/verify_out"
run_gpt
[ "$(wc -l < "$TASK_TMP/calls")" -eq 1 ] || exit 91

rm -f "$TASK_TMP/calls"
printf "Problem: GPT claims the disk is larger than it is!\\n" > "$TASK_TMP/verify_out"
run_gpt
grep -q '^-e ' "$TASK_TMP/calls" || exit 92
"""
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_net_tune_locks_usb3_u0_gro_rfs_irq_and_dual_stack_mtu(self):
        source = (REPO / "Scripts/AP3000M/net-tune/ap3000m-net-tune").read_text(encoding="utf-8")
        funcs = source.rsplit('\ncase "${1:-apply}" in', 1)[0]
        adapted = (
            funcs.replace("/proc/interrupts", '"$TASK_TMP/interrupts"')
            .replace("/proc/irq/", '"$TASK_TMP/irq/"')
            .replace("/sys/class/net/", '"$TASK_TMP/net/"')
        )
        harness = f"""
{adapted}
USB3_PORT="$TASK_TMP/usb/port1"
USB3_DEV="$TASK_TMP/usb/2-1"
USB3_BUS="$TASK_TMP/usb/usb2"
MTU_CACHE="$TASK_TMP/ap3000m-mtu"
mkdir -p "$USB3_PORT" "$USB3_DEV/power" "$USB3_BUS/power" "$TASK_TMP/irq/73" "$TASK_TMP/irq/78"
mkdir -p "$TASK_TMP/net/eth2/queues/rx-0" "$TASK_TMP/net/eth2/queues/tx-0" "$TASK_TMP/net/phy1-ap0/queues/rx-0"

printf 'u1_u2\\n' > "$USB3_PORT/usb3_lpm_permit"
printf 'auto\\n' > "$USB3_DEV/power/control"
printf 'auto\\n' > "$USB3_BUS/power/control"
printf '0e8d\\n' > "$USB3_DEV/idVendor"
printf '7127\\n' > "$USB3_DEV/idProduct"
printf '3\\n' > "$TASK_TMP/irq/73/smp_affinity"
printf '3\\n' > "$TASK_TMP/irq/78/smp_affinity"
printf '0\\n' > "$TASK_TMP/net/eth2/queues/rx-0/rps_cpus"
printf '0\\n' > "$TASK_TMP/net/eth2/queues/rx-0/rps_flow_cnt"
printf '0\\n' > "$TASK_TMP/net/eth2/queues/tx-0/xps_cpus"
printf '0\\n' > "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_cpus"
printf '0\\n' > "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_flow_cnt"
printf '0\\n' > "$TASK_TMP/net/eth2/gro_flush_timeout"
printf '0\\n' > "$TASK_TMP/net/eth2/napi_defer_hard_irqs"
printf '1000\\n' > "$TASK_TMP/net/eth2/tx_queue_len"
printf '1500\\n' > "$TASK_TMP/net/eth2/mtu"

cat > "$TASK_TMP/interrupts" <<'EOF'
           CPU0       CPU1
 73:   15732210          0    GICv3 237 Level     mt7915e
 78:    1165143          0    GICv3 205 Level     xhci-hcd:usb1
EOF

readlink() {{ printf '/sys/devices/platform/soc/11200000.usb/usb2/2-0:1.0/usb2-port1\\n'; }}
cpu_count() {{ printf '2'; }}
log() {{ :; }}
uci() {{
  case "$*" in
    "-q get network.fm350.mtu") cat "$TASK_TMP/uci_mtu" 2>/dev/null || true ;;
    "-q set network.fm350.mtu="*)
      printf '%s\n' "${{#2}}" >/dev/null
      printf '%s\n' "${{3#*=}}" > "$TASK_TMP/uci_mtu"
      printf 'set:%s\n' "$3" >> "$TASK_TMP/uci_calls"
      ;;
    "-q commit network") printf 'commit\n' >> "$TASK_TMP/uci_calls" ;;
  esac
}}
ip() {{
  case "$*" in
    "-4 -o addr show dev eth2") printf '7: eth2    inet 10.10.10.2/24\\n' ;;
    "-6 -o addr show dev eth2 scope global") printf '7: eth2    inet6 2409:891f::2/64 scope global\\n' ;;
    *) return 0 ;;
  esac
}}

# Non-FM350 USB device must not have LPM modified
printf '1234\\n' > "$USB3_DEV/idVendor"
apply_tuning eth2
[ "$(cat "$USB3_PORT/usb3_lpm_permit")" = "u1_u2" ] || exit 89

# Reviewed FM350 locks LPM=0, power=on, RFS=4096, GRO=20000, IRQ=2
printf '0e8d\\n' > "$USB3_DEV/idVendor"
apply_tuning eth2
[ "$(cat "$USB3_PORT/usb3_lpm_permit")" = "0" ] || exit 90
[ "$(cat "$USB3_DEV/power/control")" = "on" ] || exit 91
[ "$(cat "$USB3_BUS/power/control")" = "on" ] || exit 92
[ "$(cat "$TASK_TMP/irq/78/smp_affinity")" = "2" ] || exit 93
[ "$(cat "$TASK_TMP/net/eth2/queues/rx-0/rps_cpus")" = "3" ] || exit 94
[ "$(cat "$TASK_TMP/net/eth2/queues/rx-0/rps_flow_cnt")" = "4096" ] || exit 95
[ "$(cat "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_cpus")" = "3" ] || exit 94
[ "$(cat "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_flow_cnt")" = "4096" ] || exit 95
[ "$(cat "$TASK_TMP/net/eth2/gro_flush_timeout")" = "20000" ] || exit 96
[ "$(cat "$TASK_TMP/net/eth2/napi_defer_hard_irqs")" = "2" ] || exit 97

# Dual-stack MTU probe picks largest MTU passing BOTH IPv4 and IPv6 DF (1452 here)
ping() {{
  case "$*" in
    "-M do -c 1 -W 1 127.0.0.1") return 0 ;;
    "-6 -c 1 -W 1 -I eth2 "*) return 0 ;;
    "-6 -M do -s "*)
      local prev="" sz=0
      for a in "$@"; do
        case "$prev" in -s) sz="$a" ;; esac
        prev="$a"
      done
      [ "$sz" -le 1404 ]
      ;;
    "-M do -s "*) return 0 ;;
  esac
}}
probe_mtu eth2
[ "$(cat "$MTU_CACHE")" = "1452" ] || exit 98
[ "$(grep -c '^commit$' "$TASK_TMP/uci_calls")" -eq 1 ] || exit 99

# Repeated probe with unchanged MTU skips redundant flash/UCI writes
probe_mtu eth2
[ "$(grep -c '^commit$' "$TASK_TMP/uci_calls")" -eq 1 ] || exit 100

# Standalone Wi-Fi RPS/RFS tuning works even without eth2
printf '0\n' > "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_cpus"
printf '0\n' > "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_flow_cnt"
apply_wifi_tuning
[ "$(cat "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_cpus")" = "3" ] || exit 101
[ "$(cat "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_flow_cnt")" = "4096" ] || exit 102
"""
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_fm350_identity_lookup_follows_usb_bus_symlinks(self):
        for script in ("fm350-ap3000m", "rdnis-guard/ap3000m-rdnis-guard"):
            with self.subTest(script=script):
                source = (REPO / "Scripts/AP3000M" / script).read_text(encoding="utf-8")
                start = source.index("is_fm350_ifc() {")
                identity_check = source[start:source.index("\n}\n", start) + 3]
                result = self.run_sh(identity_check + r'''
set -eu
export MSYS=winsymlinks:nativestrict
bus="$TASK_TMP/bus/usb/devices"
fm350="$TASK_TMP/devices/2-1"
other="$TASK_TMP/devices/1-1"
mkdir -p "$bus" "$fm350/interface" "$other/interface"
printf '0e8d\n' > "$fm350/idVendor"
printf '7127\n' > "$fm350/idProduct"
printf '0e8d\n' > "$other/idVendor"
printf '1234\n' > "$other/idProduct"
ln -s "$fm350/interface" "$bus/fm350"
ln -s "$other/interface" "$bus/other"
is_fm350_ifc "$bus/fm350" || exit 90
if is_fm350_ifc "$bus/other"; then exit 91; fi
if is_fm350_ifc "$bus/missing"; then exit 92; fi
''')
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_rdnis_guard_stops_daemon_before_cfun_and_filters_usb_vid_pid(self):
        source = (REPO / "Scripts/AP3000M/rdnis-guard/ap3000m-rdnis-guard").read_text(encoding="utf-8")
        funcs = source.rsplit('\nmain "$@"', 1)[0]
        adapted = funcs.replace("/sys/bus/usb/devices/", '"$TASK_TMP/usb/"').replace(
            "/etc/init.d/fm350d", "fm350d_init"
        )
        harness = f"""
{adapted}
sleep() {{ :; }}
log() {{ printf '%s\\n' "$*" >> "$TASK_TMP/logs"; }}
timeout() {{ shift; "$@"; }}
mkdir -p "$TASK_TMP/usb/1-1/1-1:1.6/ttyUSB0" "$TASK_TMP/usb/2-1/2-1:1.6/ttyUSB3"
printf '1a86\\n' > "$TASK_TMP/usb/1-1/idVendor"
printf '7523\\n' > "$TASK_TMP/usb/1-1/idProduct"
printf '0e8d\\n' > "$TASK_TMP/usb/2-1/idVendor"
printf '7127\\n' > "$TASK_TMP/usb/2-1/idProduct"

at_port_from_usb() {{
  for ifc in "$TASK_TMP"/usb/*/*:1.6 "$TASK_TMP"/usb/*/*:1.2; do
    [ -d "$ifc" ] && is_fm350_ifc "$ifc" || continue
    for node in "$ifc"/ttyUSB*; do
      [ -e "$node" ] || continue
      printf '/dev/%s' "${{node##*/}}"
      return 0
    done
  done
  return 1
}}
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
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_iface_tune_coalesces_burst_events_and_reapplies_two_stages(self):
        source = (REPO / "Scripts/AP3000M/net-tune/90-ap3000m-iface-tune").read_text(encoding="utf-8")
        adapted = (
            source.replace("[ -x /usr/sbin/ap3000m-net-tune ]", "true")
            .replace("/usr/sbin/ap3000m-net-tune", "net_tune_mock")
            .replace("/sys/class/net/", '"$TASK_TMP/net/"')
            .replace("/var/run", '"$TASK_TMP/run"')
            .replace("</dev/null >/dev/null 2>&1 &", "")
            .replace("exit 0", "return 0")
        )
        harness = f"""
run_hotplug() {{
{adapted}
}}
mkdir -p "$TASK_TMP/net/eth2" "$TASK_TMP/run"
uci() {{ printf 'eth2'; }}
sleep() {{ printf 'sleep:%s\\n' "$1" >> "$TASK_TMP/events"; }}
net_tune_mock() {{ printf 'apply:%s:%s\\n' "$1" "$2" >> "$TASK_TMP/events"; }}

ACTION=ifdown run_hotplug
grep -qx 'sleep:2' "$TASK_TMP/events" || exit 90
grep -qx 'sleep:6' "$TASK_TMP/events" || exit 91
[ "$(grep -c '^apply:apply:eth2$' "$TASK_TMP/events")" -eq 2 ] || exit 92

rm -f "$TASK_TMP/events"
sleep() {{
  printf 'sleep:%s\\n' "$1" >> "$TASK_TMP/events"
  printf 'superseded\\n' > "$TASK_TMP/run/ap3000m-iface-tune.seq"
}}
ACTION=ifup run_hotplug
[ ! -f "$TASK_TMP/events" ] || ! grep -q '^apply:' "$TASK_TMP/events" || exit 93
"""
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_net_hotplug_handles_wifi_independently_and_coalesces_usb_flaps(self):
        source = (REPO / "Scripts/AP3000M/net-tune/90-ap3000m-net-tune").read_text(encoding="utf-8")
        adapted = (
            source.replace("[ -x /usr/sbin/ap3000m-net-tune ]", "true")
            .replace("/usr/sbin/ap3000m-net-tune", "net_tune_mock")
            .replace("/sys/class/net/", '"$TASK_TMP/net/"')
            .replace("/var/run", '"$TASK_TMP/run"')
            .replace("</dev/null >/dev/null 2>&1 &", "")
            .replace("exit 0", "return 0")
        )
        harness = f"""
run_net_hotplug() {{
{adapted}
}}
mkdir -p "$TASK_TMP/net/phy1-ap0" "$TASK_TMP/net/eth2/device" "$TASK_TMP/run"
net_tune_mock() {{ printf '%s:%s\\n' "$1" "${{2:-}}" >> "$TASK_TMP/events"; return 0; }}
readlink() {{ printf '/sys/bus/usb/drivers/cdc_mbim\\n'; }}
ip() {{ printf '7: eth2    inet 10.10.10.2/24\\n'; }}
sleep() {{
  printf 'sleep:%s\\n' "$1" >> "$TASK_TMP/events"
  printf 'superseded\\n' > "$TASK_TMP/run/ap3000m-net-tune.seq"
}}

# Wi-Fi AP add runs standalone wifi tuning without eth2
ACTION=add DEVICE=phy1-ap0 run_net_hotplug
grep -qx 'wifi:' "$TASK_TMP/events" || exit 90

# USB cdc_mbim add applies once and exits loop when superseded by newer event
rm -f "$TASK_TMP/events"
ACTION=add DEVICE=eth2 run_net_hotplug
grep -qx 'apply:eth2' "$TASK_TMP/events" || exit 91
! grep -q '^probe:' "$TASK_TMP/events" || exit 92
"""
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_first_boot_fm350_sets_legacy_unbound_policy_for_stock_17_firmware(self):
        source = (REPO / "Scripts/AP3000M/fm350-ap3000m").read_text(encoding="utf-8")
        adapted = (
            source.replace("$(find_at_port)", "$(mock_find_at_port)")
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
grep -q '460022\*\*\*\*' "$TASK_TMP/out" || exit 95
! grep -q '460022891828267' "$TASK_TMP/out" || exit 96
"""
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_ota_retains_latest_three_surviving_backups_and_uses_posix_df(self):
        source = (REPO / "Scripts/AP3000M/ota/ap3000m-ota").read_text(encoding="utf-8")
        self.assertIn('df -Pk "$(work_dir)"', source)
        funcs = source.rsplit('\nmain "$@"', 1)[0]
        harness = f"""
{funcs}
BACKUP_DIR="$TASK_TMP/backups"
PENDING_FILE="$TASK_TMP/pending"
mkdir -p "$BACKUP_DIR"
touch -t 202601010001 "$BACKUP_DIR/config-old1.tar.gz"
touch -t 202601010002 "$BACKUP_DIR/config-old2.tar.gz"
touch -t 202601010003 "$BACKUP_DIR/config-old3.tar.gz"
printf 'good' > "$TASK_TMP/img.bin"
need_tools() {{ :; }}
ensure_dir() {{ :; }}
current_tag() {{ printf 'AP3000M-now'; }}
sysupgrade() {{
  if [ "$1" = "-b" ]; then
    printf 'bk' > "$2"
    touch -t 202601010004 "$2"
    return 0
  fi
  return 0
}}
cmd_upgrade --image "$TASK_TMP/img.bin" --keep --yes >/dev/null 2>&1
[ "$(ls -1 "$BACKUP_DIR"/config-*.tar.gz | wc -l)" -eq 3 ] || exit 90
[ ! -e "$BACKUP_DIR/config-old1.tar.gz" ] || exit 91
"""
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_ap3000m_toolbox_apply_revert_menu_and_ap_shortcut(self):
        toolbox = (REPO / "Scripts/AP3000M/toolbox/ap3000m").read_text(encoding="utf-8")
        shortcut = (REPO / "Scripts/AP3000M/toolbox/ap").read_text(encoding="utf-8")
        self.assertIn('exec /usr/sbin/ap3000m "$@"', shortcut)

        adapted = (
            toolbox.replace('STATE_FILE="/etc/ap3000m-openbox-tune.state"', 'STATE_FILE="$TASK_TMP/state"')
            .replace('BUILD_TAG_FILE="/etc/ap3000m-build.tag"', 'BUILD_TAG_FILE="$TASK_TMP/build.tag"')
        )
        script_copy = self.root / "ap3000m-test"
        script_copy.write_text(adapted, encoding="utf-8", newline="\n")
        script_copy.chmod(0o755)

        harness = f"""
set -eu
mkdir -p "$TASK_TMP/bin" "$TASK_TMP/init.d"
printf 'AP3000M-test-build-1\\n' > "$TASK_TMP/build.tag"

cat > "$TASK_TMP/uci.db" <<'EOF'
fm350.main=main
fm350.main.ipv6=1
network.globals.ula_prefix=fd12:3456:789a::/48
dhcp.lan.ra=server
dhcp.@dnsmasq[0].filter_aaaa=0
dhcp.@dnsmasq[0].cachesize=8000
turboacc.config=turboacc
turboacc.config.fastpath_fo_hw=1
EOF

cat > "$TASK_TMP/bin/uci" <<'EOF'
#!/bin/sh
db="$TASK_TMP/uci.db"
log="$TASK_TMP/events"
if [ "${{1:-}}" = "-q" ]; then shift; fi
cmd="${{1:-}}"; shift || true
case "$cmd" in
  get)
    key="$1"
    awk -F= -v k="$key" '$1==k {{print substr($0, length(k)+2)}}' "$db" | tail -n 1
    ;;
  set)
    kv="$1"
    key="${{kv%%=*}}"
    awk -F= -v k="$key" '$1!=k' "$db" > "$db.tmp" && mv "$db.tmp" "$db"
    printf '%s\\n' "$kv" >> "$db"
    printf 'uci:set:%s\\n' "$kv" >> "$log"
    ;;
  delete)
    key="$1"
    awk -F= -v k="$key" '$1!=k' "$db" > "$db.tmp" && mv "$db.tmp" "$db"
    printf 'uci:del:%s\\n' "$key" >> "$log"
    ;;
  commit)
    printf 'uci:commit:%s\\n' "$1" >> "$log"
    ;;
esac
EOF
chmod +x "$TASK_TMP/bin/uci"

cat > "$TASK_TMP/bin/ip" <<'EOF'
#!/bin/sh
printf 'ip:%s\\n' "$*" >> "$TASK_TMP/events"
if [ "$1" = "-br" ]; then
  printf 'br-lan UP 192.168.10.1/24\\n'
fi
EOF
chmod +x "$TASK_TMP/bin/ip"

cat > "$TASK_TMP/bin/nft" <<'EOF'
#!/bin/sh
case "$*" in
  *"flowtable"*) printf 'table inet fw4 {{\\n\\tflowtable ft {{\\n\\t\\tcounter\\n\\t}}\\n}}\\n' ;;
  *"forward"*) printf 'iifname "openbox-tun" accept\\n' ;;
esac
EOF
chmod +x "$TASK_TMP/bin/nft"

cat > "$TASK_TMP/bin/ubus" <<'EOF'
#!/bin/sh
exit 1
EOF
chmod +x "$TASK_TMP/bin/ubus"

for svc in fm350d odhcpd dnsmasq turboacc openbox; do
  cat > "$TASK_TMP/init.d/$svc" <<EOF
#!/bin/sh
printf 'init:$svc:%s\\n' "\\$1" >> "$TASK_TMP/events"
EOF
  chmod +x "$TASK_TMP/init.d/$svc"
done

export AP3000M_UCI_BIN="$TASK_TMP/bin/uci"
export AP3000M_IP_BIN="$TASK_TMP/bin/ip"
export AP3000M_NFT_BIN="$TASK_TMP/bin/nft"
export AP3000M_UBUS_BIN="$TASK_TMP/bin/ubus"
export AP3000M_INIT_DIR="$TASK_TMP/init.d"
export AP3000M_NET_TUNE_BIN="/nonexistent"
export AP3000M_OTA_BIN="/nonexistent"

# 1) apply sets all 4 groups, saves ULA, flushes br-lan IPv6, reloads turboacc BEFORE openbox
sh "{script_copy.as_posix()}" apply > "$TASK_TMP/apply.out"
grep -qx 'ULA_PREFIX=fd12:3456:789a::/48' "$TASK_TMP/state" || exit 90
grep -qx 'uci:set:fm350.main.ipv6=0' "$TASK_TMP/events" || exit 91
grep -qx 'uci:set:dhcp.lan.ra=disabled' "$TASK_TMP/events" || exit 92
grep -qx 'uci:set:network.lan.ipv6=0' "$TASK_TMP/events" || exit 93
grep -qx 'ip:-6 addr flush dev br-lan scope global' "$TASK_TMP/events" || exit 94
grep -qx 'uci:set:dhcp.@dnsmasq\\[0\\].filter_aaaa=1' "$TASK_TMP/events" || exit 95
grep -qx 'uci:set:dhcp.@dnsmasq\\[0\\].cachesize=0' "$TASK_TMP/events" || exit 96
grep -qx 'uci:set:turboacc.config.fastpath_fo_hw=0' "$TASK_TMP/events" || exit 97
t_line=$(grep -n '^init:turboacc:reload$' "$TASK_TMP/events" | cut -d: -f1 | tail -n 1)
o_line=$(grep -n '^init:openbox:restart$' "$TASK_TMP/events" | cut -d: -f1 | tail -n 1)
[ "$t_line" -lt "$o_line" ] || exit 98

# 2) revert restores dual-stack, saved ULA, default dnsmasq cache, and HW offload
rm -f "$TASK_TMP/events"
sh "{script_copy.as_posix()}" revert > "$TASK_TMP/revert.out"
grep -qx 'uci:set:fm350.main.ipv6=1' "$TASK_TMP/events" || exit 99
grep -qx 'uci:set:dhcp.lan.ra=server' "$TASK_TMP/events" || exit 100
grep -qx 'uci:set:network.globals.ula_prefix=fd12:3456:789a::/48' "$TASK_TMP/events" || exit 101
grep -qx 'uci:set:dhcp.@dnsmasq\\[0\\].cachesize=8000' "$TASK_TMP/events" || exit 102
grep -qx 'uci:set:turboacc.config.fastpath_fo_hw=1' "$TASK_TMP/events" || exit 103

# 3) interactive numbered menu dispatches option 3 (status) and exits cleanly on 0
printf '3\\n\\n0\\n' | sh "{script_copy.as_posix()}" > "$TASK_TMP/menu.out"
grep -q '1) 一键应用 Open-Box 配套优化' "$TASK_TMP/menu.out" || exit 104
grep -q 'AP3000M 网络与 FM350 实时状态' "$TASK_TMP/menu.out" || exit 105
"""
        result = self.run_sh(harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
