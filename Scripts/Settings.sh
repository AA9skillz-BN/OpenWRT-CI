#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 VIKINGYFY

set -euo pipefail

# 移除 luci-app-attendedsysupgrade
find ./feeds/luci/collections/ -type f -name "Makefile" -exec sed -i "/attendedsysupgrade/d" {} +
# 当启用 ZWRT 商店时，剥离 luci 元包中的原生软件包管理器，防止 CONFIG_PACKAGE_luci=y 将其拉回导致冲突
if [ -f ./.config ] && grep -qx 'CONFIG_PACKAGE_luci-app-zwrt-store=y' ./.config; then
	find ./feeds/luci/collections/ -type f -name "Makefile" -exec sed -i "/luci-app-package-manager/d; /luci-app-opkg/d" {} +
fi
# 修改默认主题
find ./feeds/luci/collections/ -type f -name "Makefile" -exec sed -i "s/luci-theme-bootstrap/luci-theme-$WRT_THEME/g" {} +
# 修改 immortalwrt.lan 关联 IP
find ./feeds/luci/modules/luci-mod-system/ -type f -name "flash.js" -exec sed -i "s/192\.168\.[0-9]*\.[0-9]*/$WRT_IP/g" {} +
# 添加编译日期标识
find ./feeds/luci/modules/luci-mod-status/ -type f -name "10_system.js" -exec sed -i "s/(\(luciversion || ''\))/(\1) + (' \/ $WRT_MARK-$WRT_DATE')/g" {} +

# Single-device sources emit UCI assignments from ucode.
wifi_enabled="true"
wifi_args=(--tree .)
if [ -n "${WRT_PROFILE:-}" ] && [ -f "$GITHUB_WORKSPACE/Profiles/$WRT_PROFILE.json" ]; then
	wifi_meta=$(python3 -c '
import json, sys
p = json.load(open(sys.argv[1], encoding="utf-8"))
print(("true" if p.get("wifi_enabled", True) else "false") + ":" + str(p.get("wifi_radio_defaults", "")))
' "$GITHUB_WORKSPACE/Profiles/$WRT_PROFILE.json")
	wifi_enabled=${wifi_meta%%:*}
	wifi_preset=${wifi_meta#*:}
	if [ "$wifi_preset" = "ap3000m" ]; then
		wifi_args+=(--ap3000m-radio-defaults)
	fi
elif [ "${WRT_PROFILE:-}" = "AP3000M" ]; then
	wifi_args+=(--ap3000m-radio-defaults)
fi
if [ "$wifi_enabled" = "true" ]; then
	python3 "$GITHUB_WORKSPACE/.github/scripts/wifi-defaults.py" "${wifi_args[@]}"
fi

CFG_FILE="./package/base-files/files/bin/config_generate"
# 修改默认 IP 地址与主机名
sed -i "s/192\.168\.[0-9]*\.[0-9]*/$WRT_IP/g" "$CFG_FILE"
sed -i "s/hostname='.*'/hostname='$WRT_NAME'/g" "$CFG_FILE"

# LuCI 基础与主题配置（PRIVATE.txt 与手动 WRT_PACKAGE 已在 device-build.py merge 中统一合并）
{
	echo "CONFIG_PACKAGE_luci=y"
	echo "CONFIG_LUCI_LANG_zh_Hans=y"
	echo "CONFIG_PACKAGE_luci-theme-$WRT_THEME=y"
	if [ -f ./.config ] && grep -qx 'CONFIG_PACKAGE_luci-app-zwrt-store=y' ./.config; then
		echo "CONFIG_PACKAGE_luci-app-package-manager=n"
		echo "CONFIG_PACKAGE_luci-app-opkg=n"
	fi
	# A theme may have a separate settings app; request only recipes that actually exist.
	for _theme_app in "luci-app-$WRT_THEME" "luci-app-$WRT_THEME-config"; do
		if [ -n "$(find ./package ./feeds -path "*/$_theme_app/Makefile" -print -quit)" ]; then
			echo "CONFIG_PACKAGE_$_theme_app=y"
		fi
	done
} >> ./.config
unset _theme_app
