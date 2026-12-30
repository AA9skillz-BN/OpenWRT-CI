#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 VIKINGYFY

set -euo pipefail

REPORT_DIR="${GITHUB_WORKSPACE:-$PWD}/build-reports"
mkdir -p "$REPORT_DIR"

RUST_VALUES_REL="include/rust-values.mk"
RUST_VERSION_FILE="$PWD/$RUST_VALUES_REL"
if [ ! -f "$RUST_VERSION_FILE" ]; then
	echo "Missing $RUST_VALUES_REL in source tree" >&2
	exit 1
fi
RUST_TOOLCHAIN=$(sed -n 's/^RUST_VERSION:=//p' "$RUST_VERSION_FILE" | head -n 1 | tr -d '[:space:]')

# Ask OpenWrt's core Rust rules for its target triple so CI and OpenWrt use the same mapping.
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
printf 'Rust mode: core\nRust toolchain: %s\nRust target: %s\n' "$RUST_TOOLCHAIN" "$RUST_TARGET" | tee "$REPORT_DIR/rust-toolchain.txt"

RUST_ROOT=$(rustup run "$RUST_TOOLCHAIN" rustc --print sysroot)
if [ ! -d "$RUST_ROOT/lib/rustlib/$RUST_TARGET/lib" ]; then
	rustup target add --toolchain "$RUST_TOOLCHAIN" "$RUST_TARGET"
fi
test -d "$RUST_ROOT/lib/rustlib/$RUST_TARGET/lib"
for tool in cargo rustc rustdoc; do
	test -x "$RUST_ROOT/bin/$tool"
done

"$RUST_ROOT/bin/rustc" --version | tee -a "$REPORT_DIR/rust-toolchain.txt"
echo "Using runner Rust $RUST_TOOLCHAIN (core) for $RUST_TARGET" | tee -a "$REPORT_DIR/rust-toolchain.txt"
if command -v sha256sum >/dev/null 2>&1; then
	sha256sum "$RUST_VERSION_FILE" >> "$REPORT_DIR/rust-toolchain.txt"
else
	shasum -a 256 "$RUST_VERSION_FILE" >> "$REPORT_DIR/rust-toolchain.txt"
fi

# Re-link after cache restore too: cached runner paths must never be trusted.
echo "CI_RUST_ROOT=$RUST_ROOT" >> "$GITHUB_ENV"
