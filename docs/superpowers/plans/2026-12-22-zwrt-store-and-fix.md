# ZWRT Store, ZWRT Fix & OTA v2.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and publish two standalone pure-script ZWRT packages (`luci-app-zwrt-store v1.0.0` replacing OpenWrt's built-in `luci-app-package-manager` and hosting 12-component hot-updates, and `luci-app-zwrt-fix v1.0.0` providing declarative atomic hotfixes, self-rollback watchdog, and offline self-heal), slim `luci-app-zwrt-ota` to `v2.0.0` firmware-only OTA, wire `luci-theme-zwrt v2.6.2` and `luci-app-zwrt-dash v2.6.2`, and integrate all changes into `OpenWRT-CI` with green CI across all 6 repos.

**Architecture:** All packages use pure `ucode` RPCD backends + POSIX `/bin/sh` engines + LuCI JS ES-free view modules (`'use strict'; 'require ...'`), zero resident daemons, zero jQuery/Python/legacy `iptables`, and strict OpenWrt `BuildPackage` Makefiles (no `$$f` shell loops). `zwrt-store` abstracts both `apk` (ImmortalWrt `master` / 25.12+) and `opkg` (24.10) behind a single JSON CLI + `flock` background log-streaming worker, while `zwrt-fix` fetches authoritative `Patches/manifest.json` exclusively from official GitHub and accelerates payload files via mirrors with mandatory SHA-256 verification and dual power-loss + 90s LuCI health rollback.

**Tech Stack:** OpenWrt/ImmortalWrt `ucode`, LuCI JS, POSIX `/bin/sh`, `jq`, `flock`, `curl`, `apk`/`opkg`, Python `unittest` + `node --check` + GNU `make` harness, GitHub Actions CI.

**Spec:** `docs/superpowers/specs/2026-12-22-zwrt-store-and-fix-design.md`

## Global Constraints

- 100% original MIT code and Chinese catalog metadata; zero copying or extraction from any proprietary firmware.
- Pure `ucode + LuCI JS + POSIX sh`; zero resident daemons, zero Python, zero SQLite, zero jQuery, zero legacy `iptables`.
- Zero single-escaped `$$var` shell loops inside OpenWrt `Package/.../install` blocks; `PKGARCH:=all`.
- No PCRE non-capturing groups `(?:` or `/\x00/` regex literals in any `.uc` file; `ucode` module checks always pass `-o /dev/null`.
- Never touch live router `192.168.88.1`; every repo must pass local unit tests + `make` install harness + GitHub Actions real-`ucode` CI before claiming completion.
- Exact `executable` flags in `Profiles/AP3000M.json` must match each package `Makefile`'s `INSTALL_BIN` vs `INSTALL_DATA`.

## Review Focus

- **Corrupt / mismatched local package upload in `zwrt-store`**: uploading `.ipk` on an `apk` system, oversized (>64MB) or invalid-filename upload, or unauthenticated CGI request must be rejected cleanly with HTTP 400/403/413 JSON before touching package managers (pinned in Task 1).
- **Incomplete or missing `build_tag` & cross-`sysupgrade` backup poisoning in `zwrt-fix`**: bounded patches (`min_build`/`max_build` set) on a router with unparseable build tag must fail closed; boot after `sysupgrade` (`build_tag` changed) must purge old `applied/`, `backups/`, `pending.json`, `reboot-watch.json` without overwriting new-firmware files (pinned in Task 2).
- **Overlapping file edits on `zwrt-fix undo`**: undoing Patch A after Patch B or `zwrt-store` modified the same file must refuse silent overwrite by default and only proceed with `--force` (pinned in Task 2).
- **Existing `zwrt-ota v1.x` router upgrading to `v2.0.0` without `zwrt-store`**: `zwrt-ota v2.0.0` UI must still render firmware upgrade notice when `has_store == false`, and CLI `zwrt-ota hot-*` must either exec `/usr/sbin/zwrt-store` or return clear migration JSON (pinned in Task 3).
- **`luci` metapackage Kconfig pull-back in `OpenWRT-CI`**: `Scripts/Settings.sh` appending `CONFIG_PACKAGE_luci=y` must strip `luci-app-package-manager` / `luci-app-opkg` from `feeds/luci/collections/*/Makefile` only when `CONFIG_PACKAGE_luci-app-zwrt-store=y`, leaving other profiles intact (pinned in Task 5).

---

### Task 1: Build, Test, and Publish `AA9skillz-BN/luci-app-zwrt-store` (`v1.0.0`)

**Files:**
- Create repo: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/`
- Create: `Makefile`, `LICENSE`, `README.md`, `.github/workflows/ci.yml`
- Create: `root/usr/sbin/zwrt-store` (`0755`), `root/www/cgi-bin/zwrt-store-upload` (`0755`), `root/etc/uci-defaults/99-zwrt-store` (`0755`)
- Create: `root/usr/share/zwrt-store/catalog.json`, `root/usr/share/rpcd/ucode/zwrt-store.uc`, `root/usr/share/rpcd/acl.d/luci-app-zwrt-store.json`, `root/usr/share/luci/menu.d/luci-app-zwrt-store.json`, `root/etc/config/zwrt_store`, `root/lib/upgrade/keep.d/luci-app-zwrt-store`
- Create: `htdocs/luci-static/resources/view/zwrt-store/overview.js`, `htdocs/luci-static/resources/view/zwrt-store/overview.css`
- Test: `tests/test_store.py`

**Interfaces:**
- Produces ubus object `luci.zwrt_store`:
  - Read: `status()`, `catalog()`, `search(q, category, filter, page, page_size)`, `installed()`, `task_status(offset)`, `hot_list()`, `hot_check(id, channel)`, `mirrors_get()`
  - Write: `update_lists()`, `pkg_install(name)`, `pkg_remove(name)`, `pkg_upgrade(name)`, `pkg_install_local(path, allow_untrusted)`, `cache_clean()`, `mirrors_set(preset)`, `hot_apply(id, ref, channel)`, `hot_apply_all(ids, channel)`, `hot_rollback(id)`, `upload_pkg()` (ACL-only gate for CGI)
- Produces CGI: `POST /cgi-bin/zwrt-store-upload?name=<safe_pkg_file>&sid=<sid>` (or `X-LuCI-Session` header) -> `{ok, path, bytes, sha256}`
- Produces cache file `/tmp/zwrt-store-hotlist-cache.json` (`{ts, sig, data: {updates_count, plugins, ...}}`) consumed by `zwrt-dash`.
- Produces CLI `/usr/sbin/zwrt-store` subcommands: `status`, `catalog`, `search`, `installed`, `update-lists`, `install`, `remove`, `upgrade`, `install-local`, `cache-clean`, `task-status`, `mirrors-get`, `mirrors-set`, `hot-list`, `hot-check`, `hot-apply`, `hot-apply-all`, `hot-rollback`, `sync-cron`.

- [ ] **Step 1: Scaffold repo and write `tests/test_store.py` (failing tests)**
  Include test cases pinning:
  1. `test_package_contracts_and_makefile_install_harness`: asserts `PKG_NAME:=luci-app-zwrt-store`, `PKG_VERSION:=1.0.0`, `PROVIDES:=luci-app-package-manager`, `CONFLICTS:=luci-app-package-manager luci-app-opkg`, no `$$f`, GNU `make` install harness installs all 11 files with exact exec bits (`zwrt-store`, `zwrt-store-upload`, `99-zwrt-store`), `menu.d` registers `admin/zwrt-store` + `admin/system/package-manager`, `catalog.json` valid JSON with >=25 curated entries, `sh -n`, `node --check`, no `/\x00/` or `(?:` in `.uc`.
  2. `test_dual_backend_apk_and_opkg_guards`: mocks both `apk` and `opkg` under `ZWRT_STORE_ROOT`; verifies `status`, `catalog`, `search`, `installed`, core-package uninstall refusal (`luci-base`, `luci-app-zwrt-store`), low-overlay (<15360 KB) install refusal, `kmod-*` kernel-ABI mismatch refusal, `mirrors-set ustc` + `.zwrt-bak` restore for both `distfeeds.list` and `distfeeds.conf`, and async `flock` task status + offset log tailing.
  3. `test_upload_cgi_auth_size_and_backend_validation`: verifies `zwrt-store-upload` rejects missing/invalid sid (403), rejects `../` or bad extension (400), rejects `.ipk` when backend is `apk` (400), rejects >64MB (413), and writes valid `.apk`/`.ipk` returning `{ok:true, path, bytes, sha256}`.
  4. `test_hot_update_12_plugins_migration_ucode_check_and_rollback`: seeds legacy `/etc/zwrt-ota-hotplug` state and verifies auto-migration to `/etc/zwrt-store-hotplug`, verifies all 12 plugin IDs (`zwrt`, `zwrt-dash`, `zwrt-ota`, `zwrt-fancontrol`, `zwrt-turboacc`, `zwrt-wizard`, `zwrt-behav`, `zwrt-files`, `zwrt-pbr`, `zwrt-ai`, `zwrt-store`, `zwrt-fix`), verifies `hot-check --cache` writes `/tmp/zwrt-store-hotlist-cache.json`, verifies traversal/bad-json/bad-sh/bad-ucode rejection, `/etc/config/*` preservation, `www/cgi-bin/*` `0755` mode, and `hot-rollback`.
  5. `test_ucode_rpcd_contract`: real `ucode` execution verifying input validation (injection rejection on pkg names, hot IDs, mirror presets, local paths) and method dispatch.

- [ ] **Step 2: Run tests to confirm failure**
  Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store && python3 -m unittest discover -s tests -v`
  Expected: FAIL (implementation files missing).

- [ ] **Step 3: Implement `Makefile`, manifests, `catalog.json`, `zwrt-store`, `zwrt-store-upload`, `99-zwrt-store`, `zwrt-store.uc`, and 4-Tab LuCI UI (`overview.js`, `overview.css`)**
  - Reuse verified hot-update engine mechanics from `luci-app-zwrt-ota` (lines 1720–2750) upgraded to 12 components + `/etc/zwrt-store-hotplug` auto-migration + `hot-check --cache` atomic cache emission.
  - Keep `overview.js` dark/light token-compliant with hash deep-links (`#market`, `#hot`, `#installed`, `#sources`), live incremental task log drawer, and untrusted local package confirmation modal.

- [ ] **Step 4: Run local tests, create GitHub repo `AA9skillz-BN/luci-app-zwrt-store`, push, verify CI green, and publish `v1.0.0`**
  Run: `python3 -m unittest discover -s tests -v`, `gh repo create AA9skillz-BN/luci-app-zwrt-store --public`, push `main`, verify Actions run `completed/success`, `gh release create v1.0.0`.

---

### Task 2: Build, Test, and Publish `AA9skillz-BN/luci-app-zwrt-fix` (`v1.0.0`)

**Files:**
- Create repo: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/`
- Create: `Makefile`, `LICENSE`, `README.md`, `.github/workflows/ci.yml`
- Create: `root/usr/sbin/zwrt-fix` (`0755`), `root/etc/init.d/zwrt-fix` (`0755`), `root/etc/uci-defaults/99-zwrt-fix` (`0755`)
- Create: `root/usr/share/rpcd/ucode/zwrt-fix.uc`, `root/usr/share/rpcd/acl.d/luci-app-zwrt-fix.json`, `root/usr/share/luci/menu.d/luci-app-zwrt-fix.json`, `root/etc/config/zwrt_fix`, `root/lib/upgrade/keep.d/luci-app-zwrt-fix`
- Create: `htdocs/luci-static/resources/view/zwrt-fix/overview.js`, `htdocs/luci-static/resources/view/zwrt-fix/overview.css`
- Test: `tests/test_fix.py`

**Interfaces:**
- Produces ubus object `luci.zwrt_fix`:
  - Read: `status()`, `check()`, `preflight(id)`, `audit(limit)`, `service_audit()`
  - Write: `apply(id)`, `undo(id, force)`, `heal(action)`, `service_restart(service)`, `set_config(repo, branch, use_mirror, auto_check)`
- Produces CLI `/usr/sbin/zwrt-fix`: `status`, `check [--cache]`, `preflight <id>`, `apply <id>`, `undo <id> [--force] [--reason <r>]`, `boot`, `watch <id>`, `audit [n]`, `heal <action>`, `service-audit`, `service-restart <svc>`, `sync-cron`.
- Produces cache file `/tmp/zwrt-fix-cache.json` (`{pending_count, critical_count, checked_at}`) consumed by `zwrt-dash`.

- [ ] **Step 1: Scaffold repo and write `tests/test_fix.py` (failing tests)**
  Include test cases pinning:
  1. `test_package_contracts_and_makefile_install_harness`: asserts `PKG_NAME:=luci-app-zwrt-fix`, `PKG_VERSION:=1.0.0`, no `$$f`, `keep.d` contains ONLY `/etc/config/zwrt_fix` and `/etc/zwrt-fix/audit.jsonl`, GNU `make` harness installs all 10 files with exact exec bits (`zwrt-fix`, `init.d/zwrt-fix` `START=96`, `99-zwrt-fix`), `sh -n`, `node --check`, no `/\x00/` or `(?:`.
  2. `test_manifest_trust_boundary_and_eligibility`: mocks `curl` to assert `manifest.json` is NEVER requested through a mirror URL (official `api.github.com` / `raw.githubusercontent.com` only), payload files may use mirror + mandatory SHA-256 verification; tests `YYYYMMDD` and `YY.MM.DD` parsing across `preview-` and `-repack-` tags, fail-closed when bounded and build tag missing, and `models` resolution (`ZWRT_OTA_MODEL` -> `board_name` suffix -> `all`).
  3. `test_security_rejections_and_atomic_lifecycle`: rejects forbidden `dst` (`/etc/shadow`, `/etc/config/network`, `../escape`), rejects non-allowlisted `reload_services`, rejects bad `sh`/`json`/`ucode` syntax before writing; verifies `preflight` -> `apply` -> `audit.jsonl` -> `undo`; verifies tamper guard blocks `undo` when target file's live SHA-256 changed after apply, and allows `undo --force`.
  4. `test_boot_sysupgrade_reset_powerloss_and_reboot_watchdog`: verifies `zwrt-fix boot` (a) purges stale `applied/`/`backups/`/`pending.json`/`reboot-watch.json` when `build_tag` changed after `sysupgrade` without touching new-firmware files, (b) rolls back `pending.json` on same-firmware power loss, (c) runs post-boot watchdog for `reboot-watch.json` and auto-rolls back when mocked health probe fails 3 times while exiting cleanly on 2 healthy probes.
  5. `test_offline_self_heal_and_ucode_rpcd_contract`: tests all 5 offline heal actions (`luci_cache`, `net_flush`, `ntp_sync`, `space_clean`, `service_audit`) + real `ucode` RPCD validation.

- [ ] **Step 2: Run tests to confirm failure**
  Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix && python3 -m unittest discover -s tests -v`
  Expected: FAIL.

- [ ] **Step 3: Implement `zwrt-fix`, `init.d/zwrt-fix`, `99-zwrt-fix`, `zwrt-fix.uc`, manifests, and LuCI UI (`overview.js`, `overview.css`)**
  - Structure UI with 3 clear sections/tabs: **热补丁中心** (status banner, patch cards with severity/preflight/apply/undo, mirror & source settings), **离线自愈工具箱** (5 safe actions + service health matrix), **事务审计日志** (`audit.jsonl` timeline).

- [ ] **Step 4: Run local tests, create GitHub repo `AA9skillz-BN/luci-app-zwrt-fix`, push, verify CI green, and publish `v1.0.0`**

---

### Task 3: Slim `AA9skillz-BN/luci-app-zwrt-ota` to `v2.0.0` (Firmware-Only OTA)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/root/usr/sbin/zwrt-ota`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/root/usr/share/rpcd/ucode/zwrt-ota.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/root/usr/share/rpcd/acl.d/luci-app-zwrt-ota.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/htdocs/luci-static/resources/view/zwrt-ota/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/htdocs/luci-static/resources/view/zwrt-ota/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/tests/test_zwrt_ota.py`

**Interfaces:**
- Consumes: `/usr/sbin/zwrt-store` (optional pass-through), `/usr/share/luci/menu.d/luci-app-zwrt-store.json` (detected as `has_store` in `ui-status`).
- Produces: `luci.zwrt_ota` firmware-only RPC (`status`, `plugins`, `preflight`, `check`, `download`, `upgrade`, `upgrade_tag`, `set_settings`, `set_source`, `save_keep`, `script_*`, `delete_image`, `mirror_test`, `snapshots_*`), with `hot_*` methods removed from RPCD/UI and CLI `hot-*` forwarding to `/usr/sbin/zwrt-store` (or returning clean migration JSON).

- [ ] **Step 1: Update `tests/test_zwrt_ota.py` first for `v2.0.0` contract**
  - Update `PKG_VERSION:=2.0.0`; remove old in-OTA hot-update engine tests; add `test_v200_hot_cli_passthrough_and_ui_migration_notice` verifying (a) `ui-status` returns `has_store` boolean, (b) `zwrt-ota hot-list` forwards to mock `zwrt-store` when present and returns structured migration JSON when absent, (c) `zwrt-ota.uc` no longer exposes `hot_apply` and `overview.js` renders both `has_store=true` link to `admin/zwrt-store#hot` and `has_store=false` firmware-upgrade guidance.

- [ ] **Step 2: Run tests to verify new assertions fail before edits**
  Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota && python3 -m unittest discover -s tests -v`

- [ ] **Step 3: Apply slimming edits across `Makefile`, `zwrt-ota`, `zwrt-ota.uc`, `acl.d`, `overview.js`, `overview.css`**
  - Remove `ZWRT_HOT_PLUGINS` & `cmd_hot_*` implementation (~1000 lines), remove `cmd_hot_check` from `cmd_check --cache`, add 6-line `hot-*` CLI pass-through and `has_store` field in `cmd_ui_status`, remove Hot-Update Tab from `overview.js` and add clean migration banner.

- [ ] **Step 4: Run local tests, commit, push, verify GitHub Actions CI green, and release `v2.0.0`**

---

### Task 4: Wire `luci-theme-zwrt` (`v2.6.2`) and `luci-app-zwrt-dash` (`v2.6.2`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/{Makefile,htdocs/luci-static/resources/menu-zwrt.js,tests/test_theme.py}` (+ regenerated `.gz` via `scripts/build_bundle.py`)
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/{Makefile,root/usr/share/rpcd/ucode/zwrt-dash.uc,htdocs/luci-static/resources/view/zwrt-dash/overview.js,tests/test_dash.py}`

**Interfaces:**
- Consumes: `admin/zwrt-store`, `admin/system/zwrt-fix`, `/tmp/zwrt-store-hotlist-cache.json` (fallback `/tmp/zwrt-ota-hotlist-cache.json`), `/tmp/zwrt-fix-cache.json`.
- Produces: `luci-theme-zwrt v2.6.2` (`⌘K` launchers + `zst-`/`zfx-`/`admin-zwrt-store` disclosure guards) and `luci-app-zwrt-dash v2.6.2` (`capabilities.{store,fix}`, `store.hot_updates`, `fix.{pending_count,critical_count}`, quick-eco pills).

- [ ] **Step 1: Update `tests/test_theme.py` and `tests/test_dash.py` with `v2.6.2` assertions**
- [ ] **Step 2: Implement theme (`menu-zwrt.js` + `build_bundle.py`) and dashboard (`zwrt-dash.uc` + `overview.js`) updates**
- [ ] **Step 3: Run local tests in both repos, commit, push, verify both CI runs green, and release `v2.6.2` on both repos**

---

### Task 5: Integrate into `OpenWRT-CI` and Verify Full `BUILD-CHECKS.yml` CI

**Files:**
- Create: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Patches/manifest.json`
- Create: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/.github/scripts/test_patches_manifest.py`
- Create: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/.github/scripts/test_zwrt_store_fix_integration.py`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Scripts/Settings.sh`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Devices/AP3000M/config.txt`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Devices/AP3000M/files/toolbox/ap3000m`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/packages.lock.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/AP3000M.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/.github/scripts/device-build.py`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/.github/scripts/device-repack.py`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/.github/scripts/test_multi_device_framework.py`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/.github/scripts/test_upstream_canary.py`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/.github/scripts/test_device_repack.py`

**Interfaces:**
- Consumes: Final commit SHAs from Tasks 1–4 (`zwrt-store`, `zwrt-fix`, `zwrt-ota`, `zwrt`, `zwrt-dash`).
- Produces: 12-plugin `repack_plugins` & `ZWRT_REQUIRED_FILES`, conditional `luci-app-package-manager` detachment in `Settings.sh`, `Patches/manifest.json` schema gate, and updated `ap3000m` toolbox.

- [ ] **Step 1: Write `test_patches_manifest.py`, `test_zwrt_store_fix_integration.py`, and add `Settings.sh` conditional detachment + `packages_from_manifest` store-exclusion tests**
- [ ] **Step 2: Create `Patches/manifest.json` and update `Settings.sh`, `config.txt`, `ap3000m`, `packages.lock.json`, `AP3000M.json`, `device-build.py`, `device-repack.py`, and existing canary/framework tests**
- [ ] **Step 3: Run all local offline tests (`check-shell-syntax.py` + `unittest`) in `OpenWRT-CI`**
  Expected: 0 failures, 0 skips.
- [ ] **Step 4: Commit `docs/superpowers/` + integration changes, push `OpenWRT-CI`, and watch `BUILD-CHECKS.yml` until BOTH `Fast offline gate` and `Upstream & compilation integration tests` complete with `conclusion: success`**
