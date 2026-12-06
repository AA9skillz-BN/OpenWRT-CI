#!/bin/bash
# SPDX-License-Identifier: MIT
# AirPi AP3000M build-time source adaptations & runtime asset staging.
# Invoked by DEVICE-CORE.yml in an isolated bash process; any failure aborts the build.
set -euo pipefail

_ap3000m_log() { echo "==> [AP3000M] $*"; }

# Validate plugin mode before applying unified structural-anchor patches.
case "${WRT_PLUGIN_MODE:-locked}" in
	locked|latest|auto) ;;
	*) echo "Unsupported AP3000M plugin mode: ${WRT_PLUGIN_MODE}" >&2; exit 1 ;;
esac

# Bundle the official static ARM64 Meta core in the upstream OpenClash package.
python3 "$GITHUB_WORKSPACE/.github/scripts/ap3000m-openclash-core.py" --tree .

# Apply AP3000M TurboACC settings import/cleanup on Arthur source.
python3 "$GITHUB_WORKSPACE/.github/scripts/ap3000m-turboacc.py" package/luci-app-turboacc

# Fresh-install system timezone/NTP/cronloglevel and Dnsmasq defaults.
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/system-defaults.py" --tree .

# Restrict CONFIG_IB=y kernel compilation to airpi_ap3000m only.
python3 "$GITHUB_WORKSPACE/.github/scripts/ap3000m-repack.py" patch-ib --tree .

# Apply the unified structural-anchor patches (compatible with locked, latest, and auto modes).
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/fancontrol/fix-confirm.py" \
	package/luci-app-airpi3000m-fancontrol
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/fm350/fix-pdp-dns.py" \
	package/luci-app-fm350
python3 "$GITHUB_WORKSPACE/Scripts/AP3000M/fm350/fix-packaging.py" \
	package/luci-app-fm350

# Stage all AP3000M runtime files, rc.d symlinks, build tag, sysupgrade.conf, and luci-app-ap3000m-dash
# from the single source of truth (Profiles/AP3000M.json + ap3000m_assets.py).
python3 "$GITHUB_WORKSPACE/.github/scripts/ap3000m_assets.py" stage-base-files \
	--repo "$GITHUB_WORKSPACE" \
	--tree . \
	--tag "${WRT_RELEASE_TAG:?missing release tag}"

_ap3000m_log "扩展准备完成"
