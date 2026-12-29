#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 VIKINGYFY

set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPORT_DIR="${GITHUB_WORKSPACE:-$PWD}/build-reports"
mkdir -p "$REPORT_DIR"

if [ -f "$PWD/include/rust-values.mk" ]; then
	RUST_MODE="core"
	RUST_VALUES_REL="include/rust-values.mk"
	RUST_VERSION_FILE="$PWD/$RUST_VALUES_REL"
	RUST_TOOLCHAIN=$(sed -n 's/^RUST_VERSION:=//p' "$RUST_VERSION_FILE" | head -n 1 | tr -d '[:space:]')
elif [ -f "$PWD/feeds/packages/lang/rust/Makefile" ]; then
	RUST_MODE="feed"
	RUST_FEED="$PWD/feeds/packages/lang/rust"
	RUST_MAKEFILE="$RUST_FEED/Makefile"
	RUST_VALUES_REL="feeds/packages/lang/rust/rust-values.mk"
	RUST_VERSION_FILE="$RUST_MAKEFILE"
	RUST_TOOLCHAIN=$(sed -n 's/^PKG_VERSION:=//p' "$RUST_MAKEFILE" | head -n 1 | tr -d '[:space:]')
else
	echo "Neither include/rust-values.mk nor feeds/packages/lang/rust/Makefile exists" >&2
	exit 1
fi

# Ask OpenWrt's Rust rules for its target triple so CI and OpenWrt use the same mapping.
RUST_TARGET=$(make --no-print-directory -s -f - TOPDIR="$PWD" RUST_VALUES_REL="$RUST_VALUES_REL" ci-rust-target <<'MAKE'
include $(TOPDIR)/rules.mk
include $(TOPDIR)/$(RUST_VALUES_REL)
.PHONY: ci-rust-target
ci-rust-target:
	@printf '%s\n' '$(RUSTC_TARGET_ARCH)'
MAKE
)
[ -n "$RUST_TARGET" ] || { echo "Failed to resolve RUSTC_TARGET_ARCH from $RUST_VALUES_REL" >&2; exit 1; }

RUSTUP_BIN=$(command -v rustup || true)
if [ -z "$RUSTUP_BIN" ]; then
	for candidate in "$HOME/.cargo/bin/rustup" /usr/bin/rustup; do
		if [ -x "$candidate" ]; then RUSTUP_BIN=$candidate; break; fi
	done
fi
if [ -z "$RUSTUP_BIN" ]; then
	echo "rustup is missing from the GitHub runner" >&2
	exit 1
fi
PATH="$(dirname "$RUSTUP_BIN"):$PATH"
export PATH

[[ "$RUST_TOOLCHAIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Invalid Rust version in $RUST_VERSION_FILE: $RUST_TOOLCHAIN" >&2; exit 1; }
if ! rustup run "$RUST_TOOLCHAIN" rustc --version >/dev/null 2>&1; then
	rustup toolchain install "$RUST_TOOLCHAIN" --profile minimal --no-self-update
fi
echo "RUSTUP_TOOLCHAIN=$RUST_TOOLCHAIN" >> "$GITHUB_ENV"
export RUSTUP_TOOLCHAIN="$RUST_TOOLCHAIN"
printf 'Rust mode: %s\nRust toolchain: %s\nRust target: %s\n' "$RUST_MODE" "$RUST_TOOLCHAIN" "$RUST_TARGET" | tee "$REPORT_DIR/rust-toolchain.txt"

RUST_ROOT=$(rustup run "$RUST_TOOLCHAIN" rustc --print sysroot)
if [ ! -d "$RUST_ROOT/lib/rustlib/$RUST_TARGET/lib" ]; then
	rustup target add --toolchain "$RUST_TOOLCHAIN" "$RUST_TARGET"
fi
test -d "$RUST_ROOT/lib/rustlib/$RUST_TARGET/lib"
for tool in cargo rustc rustdoc; do
	test -x "$RUST_ROOT/bin/$tool"
done

if [ "$RUST_MODE" = "feed" ]; then
	# Replace the legacy packages-feed source bootstrap before OpenWrt expands its host build rules.
	{
		printf 'CI_RUST_ROOT:=%s\n' "$RUST_ROOT"
		cat "$SCRIPT_DIR/rust-prebuilt.mk"
	} > "$RUST_FEED/ci-prebuilt.mk"
	tmp_mk=$(mktemp "${RUST_MAKEFILE}.XXXXXX")
	awk '
		$0 == "include ./ci-prebuilt.mk" { next }
		$0 == "$(eval $(call HostBuild))" { print "include ./ci-prebuilt.mk" }
		{ print }
	' "$RUST_MAKEFILE" > "$tmp_mk"
	mv "$tmp_mk" "$RUST_MAKEFILE"
	grep -Fxq 'include ./ci-prebuilt.mk' "$RUST_MAKEFILE"
fi

"$RUST_ROOT/bin/rustc" --version | tee -a "$REPORT_DIR/rust-toolchain.txt"
echo "Using runner Rust $RUST_TOOLCHAIN ($RUST_MODE) for $RUST_TARGET" | tee -a "$REPORT_DIR/rust-toolchain.txt"
if command -v sha256sum >/dev/null 2>&1; then
	sha256sum "$RUST_VERSION_FILE" >> "$REPORT_DIR/rust-toolchain.txt"
else
	shasum -a 256 "$RUST_VERSION_FILE" >> "$REPORT_DIR/rust-toolchain.txt"
fi

# Re-link after cache restore too: cached runner paths must never be trusted.
echo "CI_RUST_ROOT=$RUST_ROOT" >> "$GITHUB_ENV"
