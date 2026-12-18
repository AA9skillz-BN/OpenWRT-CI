"""Regression tests for the AP3000M interactive toolbox (ap / ap3000m)."""
from pathlib import Path
import tempfile
import unittest

from _test_helpers import BASH, REPO, run_bash, write_lf


@unittest.skipUnless(BASH, "bash required")
class ToolboxTests(unittest.TestCase):
    def test_ap3000m_toolbox_apply_revert_menu_and_ap_shortcut(self):
        toolbox = (REPO / "Devices/AP3000M/files/toolbox/ap3000m").read_text(encoding="utf-8")
        shortcut = (REPO / "Devices/AP3000M/files/toolbox/ap").read_text(encoding="utf-8")
        self.assertIn('exec /usr/sbin/ap3000m "$@"', shortcut)

        adapted = (
            toolbox.replace('STATE_FILE="/etc/ap3000m-openbox-tune.state"', 'STATE_FILE="$TASK_TMP/state"')
            .replace('BUILD_TAG_FILE="/etc/ap3000m-build.tag"', 'BUILD_TAG_FILE="$TASK_TMP/build.tag"')
        )
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            script_copy = write_lf(root / "ap3000m-test", adapted)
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
grep -qx 'uci:set:turboacc.config.proxy_bypass=1' "$TASK_TMP/events" || exit 106
grep -qx 'uci:set:firewall.@defaults\\[0\\].flow_offloading_hw=0' "$TASK_TMP/events" || exit 107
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
grep -qx 'uci:set:turboacc.config.proxy_bypass=0' "$TASK_TMP/events" || exit 108

# 3) interactive numbered menu dispatches option 3 (status) and exits cleanly on 0
printf '3\\n\\n0\\n' | sh "{script_copy.as_posix()}" > "$TASK_TMP/menu.out"
grep -q '1) 一键应用 Open-Box 配套优化' "$TASK_TMP/menu.out" || exit 104
grep -q '6) FM350 5G 快捷锁频' "$TASK_TMP/menu.out" || exit 109
grep -q 'AP3000M 网络与 FM350 实时状态' "$TASK_TMP/menu.out" || exit 105
grep -q '风扇温控' "$TASK_TMP/menu.out" || exit 110
"""
            result = run_bash(root, harness)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
