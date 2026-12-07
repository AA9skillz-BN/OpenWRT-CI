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
python3 "$GITHUB_WORKSPACE/.github/scripts/openclash-core.py" --device AP3000M --tree .

# Fresh-install system timezone/NTP/cronloglevel and Dnsmasq defaults.
python3 "$GITHUB_WORKSPACE/Devices/AP3000M/hooks/system-defaults.py" --tree .

# Restrict CONFIG_IB=y kernel compilation to airpi_ap3000m only.
python3 "$GITHUB_WORKSPACE/.github/scripts/device-repack.py" patch-ib --device AP3000M --repo "$GITHUB_WORKSPACE" --tree .

# Apply the unified structural-anchor patches (compatible with locked, latest, and auto modes).
python3 "$GITHUB_WORKSPACE/Devices/AP3000M/hooks/fm350/fix-pdp-dns.py" \
	package/luci-app-fm350
python3 "$GITHUB_WORKSPACE/Devices/AP3000M/hooks/fm350/fix-packaging.py" \
	package/luci-app-fm350

# Stage all AP3000M runtime files, rc.d symlinks, build tag, and sysupgrade.conf
# from the single source of truth (Profiles/AP3000M.json + device_assets.py).
python3 "$GITHUB_WORKSPACE/.github/scripts/device_assets.py" stage-base-files \
	--profile AP3000M \
	--repo "$GITHUB_WORKSPACE" \
	--tree . \
	--tag "${WRT_RELEASE_TAG:?missing release tag}"

_ap3000m_log "扩展准备完成"
