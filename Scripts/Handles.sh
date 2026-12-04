#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 VIKINGYFY

set -euo pipefail

FEEDS_PATH="./feeds"
PACKAGE_PATH="./package"

# Fail-fast patch runner: skip only when optional target package is absent;
# any failed patch on a present package aborts the build.
FIX() {
	local NAME=$1
	local GUARD=$2
	shift 2

	[ -d "$GUARD" ] || [ -f "$GUARD" ] || return 0

	echo " "
	"$@"
	echo "$NAME has been fixed!"
}

# Disable GnuTLS TPM2 auto-detection to avoid undeclared TSS2 dependency (idempotent).
patch_gnutls() {
	local f=$1
	if grep -Fq 'CONFIGURE_ARGS += --without-tpm2' "$f"; then
		return 0
	fi
	grep -Fq 'package.mk' "$f" || { echo "gnutls Makefile missing package.mk anchor" >&2; return 1; }
	sed -i '/package.mk/a CONFIGURE_ARGS += --without-tpm2' "$f"
	grep -Fq 'CONFIGURE_ARGS += --without-tpm2' "$f"
}
FIX "gnutls" "$FEEDS_PATH/packages/libs/gnutls/Makefile" \
	patch_gnutls "$FEEDS_PATH/packages/libs/gnutls/Makefile"

# Set Aurora default navigation style and radius.
AURORA_PATH="$PACKAGE_PATH/luci-app-aurora-config/root/usr/share/aurora"
FIX "theme-aurora" "$AURORA_PATH" find "$AURORA_PATH" -type f -name '*.template' -exec sed -i \
	"s/nav_type '.*'/nav_type 'dropdown'/g; s/struct_radius_base '.*'/struct_radius_base '0.125rem'/g" {} +

# Move NATMap menu from Network to Services (scoped precisely to its menu key).
patch_natmapt() {
	local f=$1
	if grep -Fq '"admin/services/natmap"' "$f"; then
		return 0
	fi
	grep -Fq '"admin/network/natmap"' "$f" || { echo "natmapt menu missing expected key" >&2; return 1; }
	sed -i 's|"admin/network/natmap"|"admin/services/natmap"|g' "$f"
	grep -Fq '"admin/services/natmap"' "$f"
}
NATMAPT_FILE="$PACKAGE_PATH/luci-app-natmapt/root/usr/share/luci/menu.d/luci-app-natmap.json"
FIX "natmapt" "$NATMAPT_FILE" patch_natmapt "$NATMAPT_FILE"
