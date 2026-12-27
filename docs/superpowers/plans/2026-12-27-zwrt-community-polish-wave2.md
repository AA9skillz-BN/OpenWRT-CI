# ZWRT Wave 2 社区最佳实践打磨 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Polish and release the 4 Wave 2 ZWRT Ops & Lifecycle plugins (`zwrt-wizard v1.2.0`, `zwrt-store v1.2.0`, `zwrt-ota v2.1.0`, `zwrt-fix v1.2.0`), fixing confirmed production races/bugs and adopting 2025–2026 OpenWrt/ImmortalWrt community best practices with full TDD and real Linux `ucode` CI verification.

**Architecture:** Each plugin is upgraded in-place across its existing POSIX `sh` CLI, `rpcd` `ucode` backend, ACL manifest, LuCI JS view/modal, and `Makefile` while keeping `PKGARCH:=all`, zero resident daemons, dual `apk`/`opkg` parity, and strict read/write ACL boundaries. Cross-plugin contracts (standalone `0600` GitHub PAT files outside `/etc/config/*`, unified package manifest schema, and 11-service audit alignment) are pinned explicitly via `Interfaces` blocks and cross-checked in tests.

**Tech Stack:** OpenWrt `ucode` C runtime, POSIX `sh` / BusyBox `ash`, `LC_ALL=C awk`, `jq` (`--without-oniguruma`), LuCI ES5/ES6 JS (`rpc`/`uci`/`ui`), Python `unittest`, Node.js (`--check` + behavioral harness), GitHub Actions Linux `ucode` CI.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-27-zwrt-community-polish-wave2-design.md`

## Global Constraints

- Never touch live router `192.168.88.1`; all validation runs locally and in GitHub Actions CI.
- Maintain `PKGARCH:=all`, zero new resident daemons, zero Flash polling wear, and zero third-party UI/chart libraries.
- OpenWrt `ucode` C runtime: NO `/\x00/` regex literal, NO PCRE `(?:`/`+?`/`*?`/`??`, NO `\s`/`\d`/`\w` inside `[...]`, NO JS string prototype methods (`.toUpperCase()`/`.toLowerCase()`/`.startsWith()`/`.endsWith()`/`.includes()`); guard `json()` with `type(x)=='object'|'array'` and `int()` with `n==n`.
- BusyBox `ash` / POSIX `sh` / `awk` / `jq --without-oniguruma`: NO `jq` regex functions (`test`/`match`/`sub`/`gsub`); NO `{m,n}` intervals in `awk`; NO `"${v:-{\"ok\":false}}"` inside double quotes; `set -u` safe `${var:-}` in `EXIT` traps; close unrelated `flock` FD `9>&-` in background children; keep 32-bit shell arithmetic `<= 2147483647`; use `LC_ALL=C awk` for byte/UTF-8 safety.
- Security: GitHub PATs MUST live in `0600` files outside `/etc/config/*` (`/etc/zwrt-ota/github_token`, `/etc/zwrt-store/github_token`), passed ONLY via `umask 077` `curl -K` config (escaping `\`/`"`, stripping `\r\n`, parsing final HTTP response block case-insensitively), and NEVER returned plaintext by any RPC.
- Makefiles & CSS: NO `$$f`; bump `PKG_VERSION` and static asset `?v=`; no `backdrop-filter` and no hardcoded `#333`/`#e6e6e6`.

## Review Focus

1. **Track A 90s rollback race & atomic state (`zwrt-wizard`)**: When `plan.netOps.length > 0`, `applyAll()` must NOT invoke `opts.onComplete()` immediately on `ui.changes.apply(true)`; if `uci-rollback` fires, `opts.onComplete()` never executes and `zwrt_wizard.main.role`/`completed` revert atomically inside Track A. (Pinned in Task 1.)
2. **`apk` git-date/hyphenated version parsing & exact protected-pkg matching (`zwrt-store`)**: `netifd-2024-12-17-ea01ed41-r1`, `sing-box-1.11.4-20250301-r1`, `luci-app-openclash-0.46.079-beta-r1`, and `libfoo-2-1.2.3-r1` split accurately; `apk del --simulate` never false-matches `uci`/`ubus` inside unrelated names; any non-zero `simulate` `rc` sets `safe: false`. (Pinned in Task 2.)
3. **Standalone `0600` GitHub PAT secrecy & weak ETag `304` handling (`zwrt-store` & `zwrt-ota`)**: PAT is never written to UCI, never passed in `curl` argv, and never echoed in `status`/`ui-status`; weak ETags (`W/"abc"`) are escaped cleanly in `curl -K`, and HTTP `304` reuses cached metadata with `etag_hits` / zero quota spend while HTTP `403` (`X-RateLimit-Remaining: 0`) preserves cache and reports rate-limit guidance. (Pinned in Tasks 2 & 3.)
4. **x86_64 EFI/BIOS auto-disambiguation & multi-format download progress (`zwrt-ota`)**: Releases containing both `combined-efi.img.gz` and `combined.img.gz` auto-select via `ZWRT_OTA_EFI_DIR` (`/sys/firmware/efi`) while genuine multi-board collisions remain rejected; `cmd_ui_status` reads `.img.gz.part`/`.itb.part`/`.tar.part` bytes via `DL_TAG_FILE` field 3. (Pinned in Task 3.)
5. **Live `dnsmasq --test -C /var/etc/dnsmasq.conf.*` & zero-leak `diag-bundle` redaction (`zwrt-fix`)**: `config-audit` validates live `/var/etc/dnsmasq.conf.*` before falling back to bare `dnsmasq --test`; `diag-bundle` redacts PPPoE `username`, secrets, tokens, IMEI/ICCID/IMSI, `Authorization`/`://user:pass@`, public IPv4/IPv6, and MAC host octets (`aa:bb:cc:XX:XX:XX`) while preserving RFC1918/ULA/OUI and never reading `/etc/shadow` or `github_token` files. (Pinned in Task 4.)

---

### Task 1: `luci-app-zwrt-wizard` (`v1.1.0` → `v1.2.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-wizard/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-wizard/root/usr/share/rpcd/ucode/zwrt-wizard.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-wizard/htdocs/luci-static/resources/zwrt-wizard/modal.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-wizard/htdocs/luci-static/resources/view/zwrt-wizard/launcher.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-wizard/htdocs/luci-static/resources/zwrt-wizard/wizard.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-wizard/tests/test_wizard.py`

**Interfaces:**
- Consumes: Existing `acl.d/luci-app-zwrt-wizard.json` (`read`/`write` UCI: `network`, `wireless`, `dhcp`, `zwrt_wizard`; ubus: `status`, `apply_safe`, `mark_done`).
- Produces:
  - `luci.zwrt_wizard.status()` returning `version: '1.2.0'`, `role` (`'main'|'bypass'|'ap'`), extended `lan` (`gateway`, `dns`, `ra`, `dhcpv6`, `ndp`), extended `wan` (`dns`, `peerdns`), `ipv6` (`{ has_wan6, wan6_proto, wan6_disabled, mode }`), `radios` (`[{ device, band, band_key, country, channel, htmode }]`), and `wifi` (`encryption` preserved).
  - `modal.js` exports `buildPlan(orig, draft)` (emitting `{ action: 'set'|'unset', cfg, sec, opt, val }` `netOps` including `zwrt_wizard.main.role`/`completed` on Track A), `computeTopologyModel(orig, draft)`, `renderTopologySvg(model)`, and event-gated `applyAll()` awaiting `uci-applied` / handling `uci-rollback`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-wizard/tests/test_wizard.py`**
  - Update version assertions to `1.2.0` and add static ucode guards (no `[...]` `\s`, no JS `.toUpperCase(`. etc.).
  - Extend `test_ucode_rpcd_status_and_dual_track_safe_apply` to verify `version == '1.2.0'`, `role` inference (`main` vs `bypass` vs `ap`), `lan.gateway`/`lan.dns`/`lan.ra`/`lan.dhcpv6`/`lan.ndp`, `wan.dns`/`wan.peerdns`, `ipv6.has_wan6`/`ipv6.mode`, and `radios` (`country`, `channel`, `htmode`, `band_key`).
  - Add `test_v120_modes_ipv6_wan_dns_odhcpd_wifi_and_track_a_event_race` running Node.js against `modal.js`:
    1. **RF-1 Track A race**: Mock `ui.changes.apply` returning a resolved Promise without firing `uci-applied`; assert `onComplete` is NOT called yet; dispatch `uci-rollback` -> assert `onComplete` still NOT called; re-run and dispatch `uci-applied` -> assert `onComplete` called exactly once and `zwrt_wizard.main.role` + `completed` are in Track A `netOps` (while `safePayload.mark_done === false`).
    2. **3-mode & `odhcpd` guard**: `bypass` and `ap` modes emit `network.lan.gateway`, `network.lan.dns` (or `unset` when cleared), `dhcp.lan.ignore='1'`, `dhcp.lan.ra='disabled'`, `dhcp.lan.dhcpv6='disabled'`, `dhcp.lan.ndp='disabled'`, and `network.wan6.disabled='1'` (when `has_wan6`); disabling `lan_dhcp` in `main` mode also disables `ra`/`dhcpv6`/`ndp`; switching back to `main` emits `unset` for `lan.gateway`/`lan.dns`.
    3. **`wan.dns` & IPv6**: Setting `wan_dns='223.5.5.5, 119.29.29.29'` on DHCP sets `network.wan.dns` + `peerdns='0'`; clearing emits `unset` + `peerdns='1'`; IPv6 `relay` emits `ra/dhcpv6/ndp='relay'`; `has_wan6: false` emits zero `wan6` ops.
    4. **Wi-Fi encryption & radio tuning**: Changing `encryption='none'` emits `unset wireless.<sec>.key`; changing `country`/`channel`/`htmode` emits `wireless.<device>.*` ops only for changed radios; `computeTopologyModel` reflects `bypass`/`ap` upstream gateway and Wi-Fi bandwidth.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-wizard`
  - Expected: FAIL on new v1.2.0 assertions.

- [ ] **Step 3: Implement backend & frontend upgrades in `luci-app-zwrt-wizard`**
  - `Makefile`: bump `PKG_VERSION:=1.2.0`.
  - `zwrt-wizard.uc`: bump `version: '1.2.0'`, normalize UCI list/string via `joinDns(val)`, read `lan.{gateway,dns,ra,dhcpv6,ndp}`, `wan.{dns,peerdns}`, `ipv6` (`wan6` presence/proto/disabled/mode), `radios` (`wifi-device` `country`/`channel`/`htmode`/`band_key`), and infer `role`.
  - `modal.js` & `launcher.js` & `wizard.css`:
    - Bump CSS `?v=1.2.0`.
    - Fix `applyAll()` to close overlay, attach one-shot `uci-applied`/`uci-rollback` listeners when `plan.netOps.length > 0`, apply `uci.set`/`uci.unset` per `op.action`, and invoke `ui.changes.apply(true)` without premature `onComplete()`.
    - Implement 3-mode selector (`main` / `bypass` / `ap`), `wan.dns`, IPv6 policy (`auto` / `relay` / `disabled`), automatic `odhcpd` suppression, per-iface encryption + per-radio `country`/`channel`/`htmode` controls, validation, and role-aware live SVG topology preview.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-wizard`
  - Expected: PASS (`OK`, 1 `ucode` test skipped locally until Linux CI).
  - Commit: `feat: add 3-mode wizard, IPv6/DNS/Wi-Fi tuning, and fix Track A rollback race (v1.2.0)`

---

### Task 2: `luci-app-zwrt-store` (`v1.1.0` → `v1.2.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/root/lib/upgrade/keep.d/luci-app-zwrt-store`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/root/usr/sbin/zwrt-store`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/root/usr/share/rpcd/ucode/zwrt-store.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/root/usr/share/rpcd/acl.d/luci-app-zwrt-store.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/root/www/cgi-bin/zwrt-store-upload`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/htdocs/luci-static/resources/view/zwrt-store/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/htdocs/luci-static/resources/view/zwrt-store/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-store/tests/test_store.py`

**Interfaces:**
- Consumes: Optional read-only fallback `${SR}/etc/zwrt-ota/github_token` (produced by Task 3) and plain-text or `{ packages }` JSON manifest exported by `zwrt-ota pkg-audit` (Task 3).
- Produces:
  - CLI commands: `upgrade-all [--background]`, `simulate <install|remove|upgrade> <pkg>`, `manifest-export`, `manifest-restore [--background] (--pkgs CSV | --file PATH)`, `set-token [--clear]` (reads token from stdin).
  - Read RPCs: `pkg_simulate`, `pkg_manifest_export`.
  - Write RPCs: `pkg_upgrade_all`, `pkg_manifest_restore`, `set_token`.
  - `status` adds `has_github_token` (bool, never plaintext) and `version: "1.2.0"`.
  - `hot-check` adds per-item `etag`, top-level `etag_hits`, and `rate_limited` flag on 403/429.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-store/tests/test_store.py`**
  - Update version checks to `1.2.0`, ACL checks for new read (`pkg_simulate`, `pkg_manifest_export`) and write (`pkg_upgrade_all`, `pkg_manifest_restore`, `set_token`) RPCs, `keep.d` check for `/etc/zwrt-store/github_token`, and ucode static regex/method checks.
  - Add `test_v120_apk_versions_openwrt_mirrors_upgrade_all_simulate_manifest_and_etag`:
    1. **RF-2 `apk` parsing**: Verify `netifd-2024-12-17-ea01ed41-r1`, `sing-box-1.11.4-20250301-r1`, `luci-app-openclash-0.46.079-beta-r1`, `libfoo-2-1.2.3-r1`, `ca-bundle-20241223-r1`, `6in4-28-r1` split cleanly in `installed`/`upgradable`/`available`; verify `/lib/apk/db/installed` `P:`/`V:` priority when present.
    2. **OpenWrt mirror rewrite**: Verify `downloads.openwrt.org` lines rewrite to `mirrors.ustc.edu.cn/openwrt` (and back to `official`) while preserving `immortalwrt` lines in mixed feeds.
    3. **`upgrade-all`**: Verify `kmod-*` ABI mismatch is skipped and logged while safe upgradable packages upgrade and flush `luci-indexcache` when a `luci-*` package is included; verify all-kmod-skipped returns clean error JSON.
    4. **RF-2 `simulate`**: Verify `apk del --simulate` printing `Purging luci-base-25.09-r1` flags `luci-base` (protected -> `safe: false`), whereas `Purging libubus-2025-r1` does NOT false-match `ubus` (`safe: true`); verify non-zero `rc` on `opkg --noaction remove` or `apk add --simulate` sets `safe: false`.
    5. **Manifest export & restore**: Verify `/etc/apk/world` ignores `!pkg`, `@tag`, `#` comments, strips `=`/`<`/`>`/`~`/`@repo`; verify unified JSON schema (`schema: 1`, `packages`, `explicit`, `user_added`, `installed`); verify `manifest-restore` skips already-installed & bad-ABI `kmod-*` and installs remaining packages.
    6. **RF-3 `hot-check` ETag + standalone PAT**: Verify `set-token` writes `0600` `/etc/zwrt-store/github_token` (NOT `/etc/config/zwrt_store`), fallback reads `/etc/zwrt-ota/github_token`, `curl` receives `-K` (NOT token in argv), HTTP `304` reuses cached metadata and increments `etag_hits`, weak ETag `W/"abc"` survives escaping, and HTTP `403` (`X-RateLimit-Remaining: 0`) retains cached metadata with `rate_limited: true`.
    7. **CGI hardening**: Verify `zwrt-store-upload` rejects `%00` and returns `507 Insufficient Storage` when mock free space is below 16 MB reserve.
  - Extend JS behavioral test in `test_store.py` to test manifest import parser (`plain text`, JSON array, `{ packages }`, `{ user_added }`, `{ user_packages: [{name}] }`).

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-store`
  - Expected: FAIL on new v1.2.0 tests.

- [ ] **Step 3: Implement backend, CGI, ACL & UI upgrades in `luci-app-zwrt-store`**
  - `Makefile` (`PKG_VERSION:=1.2.0`), `keep.d` (add `/etc/zwrt-store/github_token`), `acl.d` (add new read/write methods).
  - `zwrt-store`: implement `apk_split_nv_awk()`, `/lib/apk/db/installed` reader in `list_installed_tsv()`, dual-distro `cmd_mirrors_set()`, `is_kmod_abi_safe()`, `cmd_upgrade_all()`, `cmd_simulate()`, `parse_apk_world()`, `cmd_manifest_export()`, `cmd_manifest_restore()`, `store_github_token()`, `cmd_set_token()`, `curl -K` + ETag `304` + rate-limit handling in `hot_fetch_remote_meta()`/`cmd_hot_check()`, and `upgrade_all|manifest_restore` in `run_pkg_task()` cache flush.
  - `zwrt-store.uc`: add `pkg_upgrade_all`, `pkg_simulate`, `pkg_manifest_export`, `pkg_manifest_restore` (temp file `--file`), and `set_token` (writing token via `popen(..., 'w')` stdin, never argv!).
  - `zwrt-store-upload`: `LC_ALL=C awk`, `%00` guard, KB-clamped 16 MB reserve returning `507`.
  - `overview.js` & `overview.css`: bump `?v=1.2.0`; add Upgrade All button, simulate confirmation modal (disabling confirm when `!res.safe`), Manifest Export/Import modal with multi-schema parser (`parseManifestInput`), and optional GitHub PAT card in Hot-Update/Mirrors tab.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-store`
  - Expected: PASS (`OK`, 1 `ucode` test skipped locally until Linux CI).
  - Commit: `feat: fix apk version split, add openwrt mirrors, upgrade-all, simulate, manifest & ETag (v1.2.0)`

---

### Task 3: `luci-app-zwrt-ota` (`v2.0.0` → `v2.1.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/root/lib/upgrade/keep.d/luci-app-zwrt-ota`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/root/usr/sbin/zwrt-ota`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/root/usr/share/rpcd/ucode/zwrt-ota.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/root/usr/share/rpcd/acl.d/luci-app-zwrt-ota.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/htdocs/luci-static/resources/view/zwrt-ota/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/htdocs/luci-static/resources/view/zwrt-ota/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-ota/tests/test_zwrt_ota.py`

**Interfaces:**
- Consumes: Existing `zwrt_ota` UCI & `acl.d` (preserving `write.uci: ["zwrt_ota"]`).
- Produces:
  - Standalone `0600` token file `${SR}/etc/zwrt-ota/github_token` (shared read-only by Task 2).
  - CLI: `pkg-audit`, `set-token [--clear]` (stdin), multi-format `check`/`download`/`upgrade`/`preflight`/`ui-status`/`delete-image`.
  - Read RPC: `luci.zwrt_ota.pkg_audit`.
  - Extended Write RPC: `luci.zwrt_ota.set_source` accepting optional `github_token` & `clear_token` (forwarded via stdin to `set-token` or written `0600` directly to `/etc/zwrt-ota/github_token`, never into UCI).
  - `ui-status` exposes `has_github_token` (bool); `preflight` adds check #9 `user_pkgs` + `user_installed_count` + `user_packages_preview`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-ota/tests/test_zwrt_ota.py`**
  - Update version to `2.1.0`, assert `pkg_audit` in read ACL, `/etc/zwrt-ota/github_token` in `keep.d`, preserve `zwrt_ota` in `write.uci`, and add static ucode POSIX ERE & JS-method guards.
  - Add `test_v210_multiformat_efi_disambiguation_pkg_audit_and_etag_pat`:
    1. **RF-4 Multi-format & x86_64 EFI/BIOS**: Verify `sysupgrade.itb`, `sysupgrade.tar`, `sysupgrade.img.gz`, and `combined-efi.img.gz` vs `combined.img.gz` download, verify SHA-256, track `.img.gz.part` bytes in `ui-status`, appear in `images`, and delete cleanly; verify EFI dir present picks `combined-efi.img.gz` and absent picks `combined.img.gz` while two different board assets still fail ambiguity check.
    2. **`pkg-audit` & preflight #9**: Test both `apk` (`/etc/apk/world` vs `/rom/etc/apk/world`, ignoring `!pkg`/`@tag`/version pins) and `opkg` (`/usr/lib/opkg/status` vs `/rom/usr/lib/opkg/status`): assert protected core packages are excluded, `kmod-*` land in `kmod_excluded` (NOT `reinstall_cmd` or `packages`), and `preflight` emits row #9 `user_pkgs` (`warn` when `>0`, `pass` when `0`).
    3. **RF-3 ETag & standalone PAT**: Verify `set_source` with `github_token` writes `0600` `/etc/zwrt-ota/github_token` (NOT `/etc/config/zwrt_ota`), `ui-status` returns `has_github_token: true` and never contains the token string, `curl` uses `-K` (no token in argv), HTTP `304` returns cached release list without error, repo change invalidates ETag cache, and HTTP `403` (`X-RateLimit-Remaining: 0`) emits rate-limit guidance.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-ota`
  - Expected: FAIL on new v2.1.0 tests.

- [ ] **Step 3: Implement backend, ACL & UI upgrades in `luci-app-zwrt-ota`**
  - `Makefile` (`PKG_VERSION:=2.1.0`), `keep.d` (add `/etc/zwrt-ota/github_token`), `acl.d` (add `pkg_audit` to `read.ubus`).
  - `zwrt-ota`:
    - Multi-format `parse_tag()` (with x86_64 EFI/BIOS auto-disambiguation via `ZWRT_OTA_EFI_DIR`), `validate_metadata()`, `asset_ext()`, `strip_img_ext()`, `find_local_image_for_tag()`, 3-column `DL_TAG_FILE` (`tag size filename`), and `build_custom_backup_tar()` preserving `/etc/zwrt-ota/github_token` when present.
    - `cmd_pkg_audit()` (dual `apk`/`opkg` + 20-pkg protected list + `kmod_excluded` + unified `packages` schema) and preflight check #9 `user_pkgs`.
    - `fetch_api()` using `umask 077` `curl -K` + list ETag cache (`/tmp/zwrt-ota-api-list.{etag,json,repo}`) + HTTP `304` reuse + HTTP `403`/`429` rate-limit diagnostic; `cmd_set_token()` (stdin) + `has_github_token` in `cmd_ui_status()`.
  - `zwrt-ota.uc`: add `pkg_audit` RPC; extend `set_source` with `github_token` / `clear_token` (writing `0600` token file and invalidating API ETag cache); preserve all existing `ucode` rules.
  - `overview.js` & `overview.css`: bump `?v=2.1.0`; add pre-flash User Packages card (count, preview badges, `kmod` warning note, Export `.txt` Blob download, Copy reinstall command) and optional GitHub PAT input + Clear checkbox in Source Channel settings.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-ota`
  - Expected: PASS (`OK`, 1 `ucode` test skipped locally until Linux CI).
  - Commit: `feat: add multi-format firmware, pre-flash pkg-audit, and ETag/PAT support (v2.1.0)`

---

### Task 4: `luci-app-zwrt-fix` (`v1.1.0` → `v1.2.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/root/usr/sbin/zwrt-fix`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/root/usr/share/rpcd/ucode/zwrt-fix.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/root/usr/share/rpcd/acl.d/luci-app-zwrt-fix.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/htdocs/luci-static/resources/view/zwrt-fix/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/htdocs/luci-static/resources/view/zwrt-fix/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fix/tests/test_fix.py`

**Interfaces:**
- Consumes: Live/sysroot OpenWrt services (`uhttpd`, `rpcd`, `cron`, `dnsmasq`, `firewall`, `network`, `fm350d`, `zwrt-fancontrol`, `zwrt-behav`, `zwrt-pbr`, `zwrt-ledsched`), `nft`, `fw4`, `dnsmasq`, `uci`.
- Produces:
  - CLI: `config-audit`, `diag-bundle`, upgraded `heal net_flush`, upgraded `heal config_audit`, upgraded 11-service `service-audit` & `service-restart zwrt-ledsched`.
  - Read RPCs: `luci.zwrt_fix.config_audit`, `luci.zwrt_fix.diag_bundle`.
  - `status` bumps `version: "1.2.0"`; `VALID_HEAL` adds `config_audit: true`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-fix/tests/test_fix.py`**
  - Update version assertions to `1.2.0`, ACL assertions for `config_audit` & `diag_bundle` in `read.ubus`, and static ucode guards.
  - Add `test_v120_flowtable_flush_11_services_config_audit_and_redacted_diag`:
    1. **`net_flush`**: Mock `nft`, `conntrack`, and `/etc/init.d/dnsmasq` -> assert `nft flush flowtable inet fw4 ft` runs before `conntrack -F` and `dnsmasq reload`, and response returns `flowtable_flushed: true`.
    2. **11-service parity**: Assert `service-audit` returns all 11 whitelisted services (`uhttpd`, `rpcd`, `cron`, `dnsmasq`, `firewall`, `network`, `fm350d`, `zwrt-fancontrol`, `zwrt-behav`, `zwrt-pbr`, `zwrt-ledsched`) with `zwrt-ledsched` as `oneshot`, and `computeServiceTopology()` in Node.js maps all 11 into `control`/`network`/`modules` with zero fallback labels.
    3. **RF-5 `config-audit`**: Mock `fw4`, `dnsmasq`, `uci`, `/var/etc/dnsmasq.conf.cfg01411c`, a broken `/etc/config/broken`, and a malformed `/etc/crontabs/root` line -> assert `dnsmasq` is invoked with `-C .../var/etc/dnsmasq.conf.cfg01411c`, broken UCI & cron lines report `status: "fail"` with exact identifiers, and clean fixtures report `all_passed: true`.
    4. **RF-5 `diag-bundle` redaction**: Feed mock UCI/logs containing `option password 's3cr3t'`, `option key 'wifipass'`, `option username '13800138000@163.gd'`, `Authorization: Bearer ghp_secret123`, `https://admin:topsecret@example.com`, public IPv4 `203.0.113.42`, RFC1918 `192.168.88.1`, CGNAT `100.64.1.2`, public IPv6 `240e:390:1234::5`, ULA `fd00::1`, link-local `fe80::1`, MAC `aa:bb:cc:11:22:33`, IMEI/ICCID, plus decoy `/etc/shadow` & `/etc/zwrt-ota/github_token` -> assert ZERO leaked secrets/public IPs/host MAC bytes/shadow/token content, while `192.168.88.1`, `100.64.1.2`, `fd00::1`, `fe80::1`, `aa:bb:cc:XX:XX:XX`, and SSID remain intact, and output is bounded `<= 98304` bytes.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-fix`
  - Expected: FAIL on new v1.2.0 tests.

- [ ] **Step 3: Implement backend, ACL & UI upgrades in `luci-app-zwrt-fix`**
  - `Makefile` (`PKG_VERSION:=1.2.0`), `acl.d` (add `config_audit`, `diag_bundle` to `read.ubus`).
  - `zwrt-fix`:
    - Bump `version: "1.2.0"`.
    - Upgrade `cmd_heal net_flush` to run `nft flush flowtable inet fw4 ft` first (allowing mockable command execution via `ZWRT_FIX_TEST_EXEC=1` or PATH mocks when `SR` is set!).
    - Expand `cmd_service_audit()` to all 11 services and add `zwrt-ledsched` fallback in `cmd_service_restart()`.
    - Implement `cmd_config_audit()` (4 checks: `fw4`, live `dnsmasq -C`, per-file `uci show`, `cron` field check) and wire `heal config_audit`.
    - Implement `redact_diag_text()` (`LC_ALL=C awk`) + `cmd_diag_bundle()` (96 KB cap, BusyBox `ip addr` fallback, never reading shadow/keys/tokens).
  - `zwrt-fix.uc`: add `config_audit` and `diag_bundle` RPC methods and `config_audit: true` in `VALID_HEAL`.
  - `overview.js` & `overview.css`: bump `?v=1.2.0`; add `cron`, `network`, `zwrt-ledsched` to `SERVICE_META`; add「配置语法体检」card (result modal) and「导出脱敏诊断包」card (preview modal + Blob `.txt` download + clipboard copy) in `renderHealTab()`.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-fix`
  - Expected: PASS (`OK`, 1 `ucode` test skipped locally until Linux CI).
  - Commit: `feat: add nft flowtable flush, 11-service audit, config audit & redacted diag bundle (v1.2.0)`

---

### Task 5: Wave 2 Cross-Repo Review, Real Linux `ucode` CI, Releases & `OpenWRT-CI` Lock Sync

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/packages.lock.json`
- Commit: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-27-zwrt-community-polish-wave2-design.md`
- Commit: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/plans/2026-12-27-zwrt-community-polish-wave2.md`

**Interfaces:**
- Consumes: Clean green commits on all 4 Wave 2 repos (`luci-app-zwrt-wizard`, `luci-app-zwrt-store`, `luci-app-zwrt-ota`, `luci-app-zwrt-fix`).
- Produces: 4 GitHub Releases (`v1.2.0`, `v1.2.0`, `v2.1.0`, `v1.2.0`), 4 green Linux `ucode` CI runs, updated `OpenWRT-CI/Profiles/packages.lock.json`, and green `BUILD-CHECKS.yml`.

- [ ] **Step 1: Dispatch one fresh `pro` cross-repo Final Code Reviewer**
  - Review unified diffs across all 4 repos against the Wave 2 spec and all 5 `Review Focus` items; apply one RED→GREEN fix pass for any Critical/Important findings and record explicit Rulings + Deferred Minors.

- [ ] **Step 2: Push all 4 Wave 2 repos & verify real Linux `ucode` GitHub Actions CI 100% green**
  - Push `main` on all 4 repos; watch all 4 workflow runs until `success`; fix any Linux `ucode` runtime discrepancy via RED→GREEN before tagging.

- [ ] **Step 3: Tag & publish 4 Wave 2 GitHub Releases**
  - Annotated tags + `gh release create`: `zwrt-wizard v1.2.0`, `zwrt-store v1.2.0`, `zwrt-ota v2.1.0`, `zwrt-fix v1.2.0`.

- [ ] **Step 4: Sync `OpenWRT-CI/Profiles/packages.lock.json`, archive Wave 2 spec/plan & verify `BUILD-CHECKS.yml` green**
  - Update all 4 exact 40-char SHAs in `OpenWRT-CI/Profiles/packages.lock.json`, commit + push `OpenWRT-CI`, watch `BUILD-CHECKS.yml` pass 100% green, clean scratch ledger, and deliver Wave 2 completion report.
