"""Regression tests for AP3000M system defaults, profile contracts, and GPT fix."""
import json
from pathlib import Path
import tempfile
import unittest

from _test_helpers import BASH, REPO, load_module, run_bash, write_lf

sys_defaults = load_module("Devices/AP3000M/hooks/system-defaults.py", "ap3000m_system_defaults")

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
            cg = write_lf(tree / sys_defaults.CONFIG_GENERATE, IMMORTAL_CONFIG_GENERATE)
            write_lf(tree / sys_defaults.DHCP_CONF, "config dnsmasq\n\toption unknown\t1\n")
            with self.assertRaisesRegex(ValueError, "dhcp.conf"):
                sys_defaults.configure(tree)
            self.assertEqual(cg.read_text(encoding="utf-8"), IMMORTAL_CONFIG_GENERATE)

    def test_profile_and_config_include_all_ap3000m_gates_and_retire_old_hotplug(self):
        profile = json.loads((REPO / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        for pkg in (
            "sgdisk",
            "iputils-ping",
            "kmod-usb-net-cdc-mbim",
            "kmod-usb-net-ipheth",
            "kmod-usb-net-asix-ax88179",
            "usbmuxd",
            "zram-swap",
        ):
            self.assertIn(pkg, profile["required_packages"])
        for retired in (
            "/etc/hotplug.d/net/20-ap3000m-net-tune",
            "/etc/init.d/ap3000m-rdnis-guard",
            "/etc/rc.d/S98ap3000m-rdnis-guard",
            "/etc/uci-defaults/99-ap3000m-rdnis-cron",
        ):
            self.assertIn(retired, profile["forbidden_files"])
        self.assertFalse((REPO / "Devices/AP3000M/files/net-tune/20-ap3000m-net-tune").exists())
        self.assertFalse((REPO / "Devices/AP3000M/files/rdnis-guard/99-ap3000m-rdnis-cron").exists())
        self.assertFalse((REPO / "Devices/AP3000M/files/rdnis-guard/ap3000m-rdnis-guard-boot").exists())
        required = {item["path"]: item for item in profile["required_files"]}
        expected_sources = {
            "/usr/share/ap3000m/fm350-common.sh": ("Devices/AP3000M/files/fm350/fm350-common.sh", False),
            "/etc/uci-defaults/98-ap3000m-gpt-fix": ("Devices/AP3000M/files/98-ap3000m-gpt-fix", True),
            "/etc/hotplug.d/net/90-ap3000m-net-tune": ("Devices/AP3000M/files/net-tune/90-ap3000m-net-tune", True),
            "/etc/hotplug.d/iface/90-ap3000m-iface-tune": ("Devices/AP3000M/files/net-tune/90-ap3000m-iface-tune", True),
            "/etc/sysctl.d/80-ap3000m-tune.conf": ("Devices/AP3000M/files/net-tune/80-ap3000m-tune.conf", False),
            "/usr/sbin/ap3000m": ("Devices/AP3000M/files/toolbox/ap3000m", True),
            "/usr/sbin/ap": ("Devices/AP3000M/files/toolbox/ap", True),
            "/etc/zwrt-ota.env": ("Devices/AP3000M/files/zwrt-ota.env", False),
        }
        for path, (src, exe) in expected_sources.items():
            self.assertEqual(required[path]["source"], src)
            if exe:
                self.assertTrue(required[path].get("executable"))
        self.assertIn("luci-app-zwrt-ota", profile["required_packages"])
        self.assertIn("zwrt-ota", profile["packages"])
        roots_by_key = {entry["key"]: entry for entry in profile.get("required_plugin_roots", ())}
        self.assertEqual(roots_by_key["zwrt-ota"]["build_root"], "package/luci-app-zwrt-ota")
        self.assertEqual(roots_by_key["zwrt-ota"]["menu_path"], "/usr/share/luci/menu.d/luci-app-zwrt-ota.json")
        self.assertEqual(roots_by_key["zwrt-ota"]["luci_view_entry"], "admin/system/zwrt-ota")
        self.assertTrue(required["/etc/rc.d/S99zwrt-ota-boot"].get("executable"))
        self.assertEqual(required["/bin/config_generate"]["build_source"], "package/base-files/files/bin/config_generate")
        self.assertEqual(required["/etc/config/dhcp"]["build_source"], "package/network/services/dnsmasq/files/dhcp.conf")
        tune_conf = (REPO / "Devices/AP3000M/files/net-tune/80-ap3000m-tune.conf").read_text(encoding="utf-8")
        self.assertIn("net.core.rps_sock_flow_entries=32768", tune_conf)
        self.assertIn("net.core.netdev_budget=600", tune_conf)
        self.assertIn("net.core.bpf_jit_enable=1", tune_conf)
        self.assertIn("net.netfilter.nf_conntrack_max=65536", tune_conf)
        self.assertIn("net.netfilter.nf_conntrack_tcp_timeout_established=7440", tune_conf)
        self.assertNotIn("net.bridge.bridge-nf-call-", tune_conf, "bridge-nf sysctls break when kmod-br-netfilter is absent")

    @unittest.skipUnless(BASH, "bash required")
    def test_gpt_fix_runs_only_for_ap3000m_with_unaligned_backup_header(self):
        source = (REPO / "Devices/AP3000M/files/98-ap3000m-gpt-fix").read_text(encoding="utf-8")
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
        with tempfile.TemporaryDirectory() as temp:
            result = run_bash(temp, harness)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
