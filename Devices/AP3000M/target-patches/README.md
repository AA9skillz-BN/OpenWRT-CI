# Non-Upstream Target Patches (`Devices/<DEVICE>/target-patches/`)

AirPi AP3000M is already maintained upstream in ImmortalWrt (`airpi,ap3000m`), so this directory contains no `.patch` files for AP3000M.

## How to add a non-upstream device to ZWRT

When adding a future board that is **not yet merged into upstream ImmortalWrt/OpenWrt**, keep the upstream repository untouched and place ordered unified-diff patches in `Devices/<DEVICE>/target-patches/`:

```text
Devices/<DEVICE>/target-patches/
  0001-dts-add-board.patch
  0002-image-mk-register-device.patch
  0003-board-d-network-leds.patch
```

During `DEVICE-CORE.yml` (before `Apply Device Source and Files`), `.github/scripts/apply-target-patches.py` automatically:
1. Discovers `*.patch` files in lexical order.
2. Verifies each patch with `git apply --check` (or detects idempotent re-application via `git apply --reverse --check`).
3. Applies each patch cleanly and records SHA-256 provenance into `build-reports/target-patches.json` (published alongside release provenance).
4. Fails fast if any upstream change breaks a patch hunk.
