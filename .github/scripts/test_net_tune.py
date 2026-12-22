"""Regression tests for AP3000M USB3/RNDIS data-plane tuning and hotplug coalescing."""
import tempfile
import unittest

from _test_helpers import BASH, REPO, run_bash


@unittest.skipUnless(BASH, "bash required")
class NetTuneTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_net_tune_locks_usb3_u0_gro_rfs_irq_and_dual_stack_mtu(self):
        source = (REPO / "Devices/AP3000M/files/net-tune/ap3000m-net-tune").read_text(encoding="utf-8")
        funcs = source.rsplit('\ncase "${1:-apply}" in', 1)[0]
        adapted = (
            funcs.replace("/proc/interrupts", '"$TASK_TMP/interrupts"')
            .replace("/proc/irq/", '"$TASK_TMP/irq/"')
            .replace("/sys/class/net/", '"$TASK_TMP/net/"')
            .replace("/sys/module/nf_conntrack/parameters/hashsize", '"$TASK_TMP/nf_hashsize"')
            .replace("/proc/sys/net/bridge/", '"$TASK_TMP/bridge/"')
        )
        harness = f"""
{adapted}
USB3_PORT="$TASK_TMP/usb/port1"
USB3_DEV="$TASK_TMP/usb/2-1"
USB3_BUS="$TASK_TMP/usb/usb2"
MTU_CACHE="$TASK_TMP/ap3000m-mtu"
mkdir -p "$USB3_PORT" "$USB3_DEV/power" "$USB3_BUS/power" "$TASK_TMP/irq/73" "$TASK_TMP/irq/78" "$TASK_TMP/bridge"
mkdir -p "$TASK_TMP/net/eth2/queues/rx-0" "$TASK_TMP/net/eth2/queues/tx-0" "$TASK_TMP/net/phy1-ap0/queues/rx-0"
printf '4096\\n' > "$TASK_TMP/nf_hashsize"
printf '1\\n' > "$TASK_TMP/bridge/bridge-nf-call-iptables"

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
      printf '%s\\n' "${{3#*=}}" > "$TASK_TMP/uci_mtu"
      printf 'set:%s\\n' "$3" >> "$TASK_TMP/uci_calls"
      ;;
    "-q commit network") printf 'commit\\n' >> "$TASK_TMP/uci_calls" ;;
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
[ "$(cat "$TASK_TMP/nf_hashsize")" = "16384" ] || exit 103
[ "$(cat "$TASK_TMP/bridge/bridge-nf-call-iptables")" = "0" ] || exit 104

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
printf '0\\n' > "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_cpus"
printf '0\\n' > "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_flow_cnt"
apply_wifi_tuning
[ "$(cat "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_cpus")" = "3" ] || exit 101
[ "$(cat "$TASK_TMP/net/phy1-ap0/queues/rx-0/rps_flow_cnt")" = "4096" ] || exit 102
"""
        result = run_bash(self.temp.name, harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_iface_tune_coalesces_burst_events_and_reapplies_two_stages(self):
        source = (REPO / "Devices/AP3000M/files/net-tune/90-ap3000m-iface-tune").read_text(encoding="utf-8")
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
        result = run_bash(self.temp.name, harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_net_hotplug_handles_wifi_independently_and_coalesces_usb_flaps(self):
        source = (REPO / "Devices/AP3000M/files/net-tune/90-ap3000m-net-tune").read_text(encoding="utf-8")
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
        result = run_bash(self.temp.name, harness)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
