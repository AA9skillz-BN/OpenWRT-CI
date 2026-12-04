#!/bin/bash
# SPDX-License-Identifier: MIT
# AirPi AP3000M 专属扩展（2026-10-25 从 Scripts/PRIVATE.sh 拆出）
#
# 由公共核心通过独立 bash 进程执行，必需文件投放失败即终止。
#
set -euo pipefail

# 仅 AP3000M 配置生效（WRT_CONFIG 为空时也跳过）
if [[ "${WRT_CONFIG:-}" != "AP3000M" ]]; then
	return 0 2>/dev/null || exit 0
fi

_ap3000m_log() { echo "==> [AP3000M] $*"; }

# Rust and locked plugin installation are handled by the common build stages.

# Bundle the official static ARM64 Meta core in the upstream OpenClash package.
python3 "$GITHUB_WORKSPACE/.github/scripts/ap3000m-openclash-core.py" --tree .

# Same reviewed Arthur source as TR, with AP-owned settings import/cleanup.
python3 "$GITHUB_WORKSPACE/.github/scripts/ap3000m-turboacc.py" package/luci-app-turboacc

# Fresh-install system timezone/NTP/cronloglevel and Dnsmasq min_cache_ttl=300.
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/system-defaults.py" --tree .

# Restrict CONFIG_IB=y kernel compilation to the selected AP3000M profile only.
python3 "$GITHUB_WORKSPACE/.github/scripts/ap3000m-repack.py" patch-ib --tree .

# Relocate unaligned eMMC backup GPT header to the end of /dev/mmcblk0 once.
_ap3000m_gpt="$GITHUB_WORKSPACE/Scripts/AP3000M/98-ap3000m-gpt-fix"
if [ -f "$_ap3000m_gpt" ]; then
	mkdir -p "package/base-files/files/etc/uci-defaults"
	cp -f "$_ap3000m_gpt" "package/base-files/files/etc/uci-defaults/98-ap3000m-gpt-fix"
	chmod 0755 "package/base-files/files/etc/uci-defaults/98-ap3000m-gpt-fix"
	_ap3000m_log "已投放 eMMC GPT 备份表自检修复: 98-ap3000m-gpt-fix"
else
	echo "Missing required GPT backup header check script" >&2
	exit 1
fi

# Apply the unified structural-anchor patches (compatible with locked, latest, and auto modes).
case "${WRT_PLUGIN_MODE:-locked}" in
	locked|latest|auto) ;;
	*) echo "Unsupported AP3000M plugin mode: ${WRT_PLUGIN_MODE}" >&2; exit 1 ;;
esac
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/fancontrol/fix-confirm.py" \
	package/luci-app-airpi3000m-fancontrol
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/fm350/fix-pdp-dns.py" \
	package/luci-app-fm350
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/fm350/fix-packaging.py" \
	package/luci-app-fm350

# 6) 投放 AP3000M 专属的首次开机配置（FM350 的 AT 口 / APN / CID 自动纠正）
#    真机实测：插件默认 at_port=/dev/ttyUSB1 在本机是哑口（真 AT 口是 USB 接口 :1.6
#    = /dev/ttyUSB3），且默认 cid=1 会拨到运营商的 ims 承载，表现为「能读到模组却上不了网」。
_ap3000m_uci="$GITHUB_WORKSPACE/Scripts/AP3000M/fm350-ap3000m"
if [ -f "$_ap3000m_uci" ]; then
	_ap3000m_dst="package/base-files/files/etc/uci-defaults/99-ap3000m-fm350"
	mkdir -p "$(dirname "$_ap3000m_dst")"
	cp -f "$_ap3000m_uci" "$_ap3000m_dst"
	chmod 0755 "$_ap3000m_dst"
	_ap3000m_log "已投放开机自动配置: $_ap3000m_dst"
else
	echo "Missing required FM350 first-boot defaults" >&2
	exit 1
fi

# 7) 一键 OTA：CLI 脚本 + 构建标签 + 升级结果回写
#    DEVICE-CORE 在「Initialization Values」中写入 WRT_RELEASE_TAG，
#    固件与发布 job 使用同一个标签。
_ap3000m_ota_dir="$GITHUB_WORKSPACE/Scripts/AP3000M/ota"
_ap3000m_bf="package/base-files/files"
install -D -m 0644 "$_ap3000m_ota_dir/ap3000m-openclash-backup.sh" "$_ap3000m_bf/lib/upgrade/ap3000m-openclash-backup.sh"
install -D -m 0755 "$GITHUB_WORKSPACE/Scripts/AP3000M/09-ap3000m-optional-services" "$_ap3000m_bf/etc/uci-defaults/09-ap3000m-optional-services"
if [ -d "$_ap3000m_ota_dir" ]; then
	mkdir -p "$_ap3000m_bf/usr/sbin" "$_ap3000m_bf/etc/config" \
		"$_ap3000m_bf/etc/init.d" "$_ap3000m_bf/etc/uci-defaults"

	cp -f "$_ap3000m_ota_dir/ap3000m-ota" "$_ap3000m_bf/usr/sbin/ap3000m-ota"
	chmod 0755 "$_ap3000m_bf/usr/sbin/ap3000m-ota"
	mkdir -p "$_ap3000m_bf/usr/share/ap3000m-ota"
	cp -f "$_ap3000m_ota_dir/runtime-abi" "$_ap3000m_bf/usr/share/ap3000m-ota/runtime-abi"
	chmod 0644 "$_ap3000m_bf/usr/share/ap3000m-ota/runtime-abi"

	cp -f "$_ap3000m_ota_dir/ap3000m_ota.config" "$_ap3000m_bf/etc/config/ap3000m_ota"
	chmod 0644 "$_ap3000m_bf/etc/config/ap3000m_ota"

	# 每日自动检查（写 /tmp 缓存给 LuCI 页面秒开），auto_check=0 时脚本自己跳过
	cp -f "$_ap3000m_ota_dir/99-ap3000m-ota-cron" "$_ap3000m_bf/etc/uci-defaults/99-ap3000m-ota-cron"
	chmod 0755 "$_ap3000m_bf/etc/uci-defaults/99-ap3000m-ota-cron"

	_ap3000m_tag="${WRT_RELEASE_TAG:?missing release tag}"
	printf '%s\n' "$_ap3000m_tag" >"$_ap3000m_bf/etc/ap3000m-build.tag"
	chmod 0644 "$_ap3000m_bf/etc/ap3000m-build.tag"

	# 升级状态、最近 3 份配置备份与可选 Open-Box 路径跨越 sysupgrade 保留（build.tag 必须用新镜像里的；不存在的路径会被 sysupgrade 自动跳过）
	for _keep_entry in \
		'/etc/ap3000m-pending' \
		'/etc/ap3000m-result' \
		'/etc/ap3000m-backups' \
		'/etc/ap3000m-ota-post.sh' \
		'/etc/ap3000m-ota-post.pending' \
		'/etc/ap3000m-ota-post.log' \
		'/etc/ap3000m-openbox-tune.state' \
		'/opt/open-box' \
		'/etc/init.d/openbox' \
		'/etc/init.d/openbox-panel' \
		'/etc/rc.d/S98openbox-panel' \
		'/etc/rc.d/S99openbox' \
		'/usr/share/luci/menu.d/luci-app-openbox.json' \
		'/www/luci-static/resources/view/openbox'; do
		if ! grep -qxF "$_keep_entry" "$_ap3000m_bf/etc/sysupgrade.conf" 2>/dev/null; then
			printf '%s\n' "$_keep_entry" >>"$_ap3000m_bf/etc/sysupgrade.conf"
		fi
	done
	unset _keep_entry

	# 开机回写升级结果：自带 init.d 脚本 + 构建期建 rc.d 软链（不碰 rc.local）
	cp -f "$_ap3000m_ota_dir/ap3000m-ota-boot" "$_ap3000m_bf/etc/init.d/ap3000m-ota-boot"
	chmod 0755 "$_ap3000m_bf/etc/init.d/ap3000m-ota-boot"
	mkdir -p "$_ap3000m_bf/etc/rc.d"
	ln -sf ../init.d/ap3000m-ota-boot "$_ap3000m_bf/etc/rc.d/S99ap3000m-ota-boot"

	_ap3000m_log "已投放 OTA：ap3000m-ota（构建标签 $_ap3000m_tag）"
else
	echo "Missing required OTA files" >&2
	exit 1
fi

# Optional, user-enabled USB 2.0 compatibility. Run before fm350d (S95).
# Preserve the user's UCI choice; fresh firmware keeps USB 3.0 available.
_ap3000m_usb_compat="$GITHUB_WORKSPACE/Scripts/AP3000M/ap3000m-fm350-usb-compat"
cp -f "$_ap3000m_usb_compat" "$_ap3000m_bf/etc/init.d/ap3000m-fm350-usb-compat"
chmod 0755 "$_ap3000m_bf/etc/init.d/ap3000m-fm350-usb-compat"
ln -sf ../init.d/ap3000m-fm350-usb-compat "$_ap3000m_bf/etc/rc.d/S90ap3000m-fm350-usb-compat"

# Prepare the observed inactive PDP before S95 starts the normal AT owner.
_ap3000m_prepare="$GITHUB_WORKSPACE/Scripts/AP3000M/fm350"
cp -f "$_ap3000m_prepare/ap3000m-fm350-prepare" "$_ap3000m_bf/usr/sbin/ap3000m-fm350-prepare"
chmod 0755 "$_ap3000m_bf/usr/sbin/ap3000m-fm350-prepare"
cp -f "$_ap3000m_prepare/ap3000m-fm350-prepare.init" "$_ap3000m_bf/etc/init.d/ap3000m-fm350-prepare"
chmod 0755 "$_ap3000m_bf/etc/init.d/ap3000m-fm350-prepare"
ln -sf ../init.d/ap3000m-fm350-prepare "$_ap3000m_bf/etc/rc.d/S94ap3000m-fm350-prepare"

# 8) RNDIS 排障与兜底工具（运行期与开机自动自愈已交由 fm350d 的 data_guard / net_guard / route_guard 统一负责）
_ap3000m_guard_dir="$GITHUB_WORKSPACE/Scripts/AP3000M/rdnis-guard"
if [ -f "$_ap3000m_guard_dir/ap3000m-rdnis-guard" ]; then
	cp -f "$_ap3000m_guard_dir/ap3000m-rdnis-guard" "$_ap3000m_bf/usr/sbin/ap3000m-rdnis-guard"
	chmod 0755 "$_ap3000m_bf/usr/sbin/ap3000m-rdnis-guard"
	rm -f "$_ap3000m_bf/etc/init.d/ap3000m-rdnis-guard" \
		"$_ap3000m_bf/etc/rc.d/S98ap3000m-rdnis-guard" \
		"$_ap3000m_bf/etc/uci-defaults/99-ap3000m-rdnis-cron"

	_ap3000m_log "已投放 RNDIS 手动排障与兜底工具：ap3000m-rdnis-guard（日常自愈由 fm350d 负责）"
else
	echo "Missing required RNDIS guard" >&2
	exit 1
fi

# 9) LuCI OTA 页面（luci-app-ap3000m-ota：JS 视图 + rpcd ucode 后端）
_ap3000m_luci="$GITHUB_WORKSPACE/Scripts/AP3000M/luci-app-ap3000m-ota"
if [ -d "$_ap3000m_luci" ]; then
	rm -rf package/luci-app-ap3000m-ota
	cp -rf "$_ap3000m_luci" package/luci-app-ap3000m-ota
	_ap3000m_log "已投放 LuCI OTA 页面（package/luci-app-ap3000m-ota）"
else
	echo "Missing required LuCI OTA package" >&2
	exit 1
fi

# 10) RNDIS 数据面与 USB 3.0 U0 稳定性调优（net + iface 双 hotplug 防止 packet_steering 覆盖）
_ap3000m_tune="$GITHUB_WORKSPACE/Scripts/AP3000M/net-tune"
if [ -d "$_ap3000m_tune" ]; then
	mkdir -p "$_ap3000m_bf/usr/sbin" "$_ap3000m_bf/etc/hotplug.d/net" \
		"$_ap3000m_bf/etc/hotplug.d/iface" "$_ap3000m_bf/etc/sysctl.d" "$_ap3000m_bf/etc/uci-defaults"

	rm -f "$_ap3000m_bf/etc/hotplug.d/net/20-ap3000m-net-tune"

	cp -f "$_ap3000m_tune/ap3000m-net-tune" "$_ap3000m_bf/usr/sbin/ap3000m-net-tune"
	chmod 0755 "$_ap3000m_bf/usr/sbin/ap3000m-net-tune"

	cp -f "$_ap3000m_tune/90-ap3000m-net-tune" "$_ap3000m_bf/etc/hotplug.d/net/90-ap3000m-net-tune"
	chmod 0755 "$_ap3000m_bf/etc/hotplug.d/net/90-ap3000m-net-tune"

	cp -f "$_ap3000m_tune/90-ap3000m-iface-tune" "$_ap3000m_bf/etc/hotplug.d/iface/90-ap3000m-iface-tune"
	chmod 0755 "$_ap3000m_bf/etc/hotplug.d/iface/90-ap3000m-iface-tune"

	cp -f "$_ap3000m_tune/99-ap3000m-tune.conf" "$_ap3000m_bf/etc/sysctl.d/99-ap3000m-tune.conf"
	_ap3000m_log "已投放 FM350 USB3 U0 与 RNDIS 调优（net/iface hotplug + sysctl；分载及 BBR 由 TurboACC 管理）"
else
	echo "Missing required network tuning" >&2
	exit 1
fi

# 11) AP3000M 快捷运维工具箱（交互式菜单 + Open-Box 配套优化/还原：ap / ap3000m）
_ap3000m_toolbox="$GITHUB_WORKSPACE/Scripts/AP3000M/toolbox"
if [ -f "$_ap3000m_toolbox/ap3000m" ] && [ -f "$_ap3000m_toolbox/ap" ]; then
	install -D -m 0755 "$_ap3000m_toolbox/ap3000m" "$_ap3000m_bf/usr/sbin/ap3000m"
	install -D -m 0755 "$_ap3000m_toolbox/ap" "$_ap3000m_bf/usr/sbin/ap"
	_ap3000m_log "已投放快捷运维工具箱：/usr/sbin/ap3000m 与 /usr/sbin/ap"
else
	echo "Missing required AP3000M toolbox scripts" >&2
	exit 1
fi

# Upstream refreshed fullcone in 21ae803c. Preserve its patches.
# Future patch incompatibilities must fail the build instead of losing features.
_ap3000m_log "扩展准备完成"
