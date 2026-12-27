# ZWRT 全插件社区最佳实践打磨 — Wave 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Wave 1 of the 13-repo ZWRT community polish across `luci-app-zwrt-turboacc` (`v1.8.0`), `luci-app-zwrt-pbr` (`v1.2.0`), `luci-app-zwrt-behav` (`v1.2.0`), and `luci-app-zwrt-files` (`v1.2.0`)—fixing all confirmed crashes, security escapes, Flash-wear/drop bugs, and establishing the non-overlapping 32-bit `fwmark` bitmask registry.

**Architecture:** All three network plugins share one non-overlapping 32-bit `fwmark`/`ct mark` allocation (`0x000fffff` reserved for third-party proxies/mwan3/WG, `0x00f00000` for `zwrt-pbr`, `0x7f000000` for `zwrt-behav`, bit 31 always `0`) using constant-RHS nftables bitwise expressions compatible with Linux 5.15–6.18. `zwrt-behav` moves download/no-offload marking to `forward (priority filter - 5)` ahead of `fw4 forward` and moves runtime usage accounting to tmpfs with state-diff skip-rebuild ticks, while `zwrt-files` hardens CGI/symlink/archive/block-mount boundaries without breaking read-only ACL separation.

**Tech Stack:** OpenWrt / ImmortalWrt `ucode`, POSIX `sh` / BusyBox `ash`, `nftables` (`fw4`), `ip-full`, `tc-tiny`, `dnsmasq` (`nftset` runtime probe), LuCI JavaScript (`view`/`rpc`/`ui`) & CSS, Python `unittest` + Node.js + real Linux `ucode` GitHub Actions CI.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-27-zwrt-community-polish-wave1-design.md`

## Global Constraints

- Four target repositories under `/Users/zhouxiaomei/.gemini/antigravity/scratch/`:
  - `luci-app-zwrt-turboacc` → `PKG_VERSION:=1.8.0`, `VERSION = '1.8.0'`, CSS `?v=1.8.0`
  - `luci-app-zwrt-pbr` → `PKG_VERSION:=1.2.0`, `version: '1.2.0'`, CSS `?v=1.2.0`
  - `luci-app-zwrt-behav` → `PKG_VERSION:=1.2.0`, `version: '1.2.0'`, CSS `?v=1.2.0`
  - `luci-app-zwrt-files` → `PKG_VERSION:=1.2.0`, `version: '1.2.0'`, CSS `?v=1.2.0`
- All 4 packages remain `PKGARCH:=all`, zero third-party chart/UI libraries, zero new resident daemons, zero `$$f` in Makefiles.
- OpenWrt `ucode` syntax contract: forbid `/\x00/` regex literal (string `"\x00"` allowed), forbid PCRE `(?:`, guard `json()` results with `type(x) == 'object'`/`'array'`, guard `int()`/`hex()` with `n == n`, compare `lstat().dev` via scalar `devKey(st)`, check `fp.read('line')` EOF via `&& length(line) > 0`.
- POSIX `sh` / BusyBox `ash` contract: forbid `"${var:-{\"ok\":false}}"` inside double quotes, close `flock` FD `9>&-` in background children, use `${var:-}` in `EXIT` traps under `set -u`, keep all 32-bit shell math `<= 2147483647`, use only constant RHS bitwise expressions in `nftables`.
- Unified 32-bit `fwmark`/`ct mark` bitmask map:
  - `0x000fffff` (bits 0–19): untouched third-party proxy / mwan3 / WG space.
  - `0x00f00000` (bits 20–23, inv `0xff0fffff`): `zwrt-pbr` slots `1..15` (`0x00100000`..`0x00f00000`, tables `101..115`).
  - `0x7f000000` (bits 24–30, inv `0x80ffffff`): `zwrt-behav` slots `1..126` (`0x01000000`..`0x7e000000`, HTB `1:11..1:136`) + slot `127` (`0x7f000000`) `NO_OFFLOAD_ONLY`.
  - `0x80000000` (bit 31): always `0`.
- Preserve all existing SVG visualizations, light/dark theme tokens, `prefers-reduced-motion`, and `html[data-aurora-motion="off"]`.
- Never touch live router `192.168.88.1`.

## Review Focus

1. **`zwrt-turboacc` proxy reheal false-positive & cooldown**: Active TUN proxy (`utun`/`Meta`) that already owns its standalone `table inet openclash`/`nikki` MUST NOT be reloaded by `reheal_proxy_forward_rules()`; repeated `openbox-tun` heal calls within 30s MUST be suppressed by `/tmp/zwrt-turboacc-reheal.ts`. (Pinned in Task 1)
2. **`zwrt-pbr` IPv6-only merged `wan`+`wan6` & compressed CIDR trace**: When `wan` IPv4 is down (`up=0`) while `wan6` sharing the same `l3_device` is `up=1`, the merged `wan` slot stays `up=1`, generates valid IPv6 routes/rules without choking on empty IPv4 fields, and `trace` accurately matches `240e:390::/32` while rejecting `240e:391::1`. (Pinned in Task 2)
3. **`zwrt-behav` no-op / failed-apply counter continuity & multi-slot Gantt data safety**: A no-op `tick` (unchanged desired rules) or failed `nft -f` keeps `last_nft = cur_nft` in `/tmp/zwrt-behav-usage.state` (zero double-counting on next tick, zero `/etc` Flash write before 3600s); clicking a 2–4 slot device row in the Gantt table opens the edit modal instead of wiping Slots 2–4. (Pinned in Task 3)
4. **`zwrt-files` CGI raw-query injection + symlink GET/POST + non-dereferencing recursive `remove`**: `GET` on `/mnt/leak -> /etc/shadow` returns `403 outside_sandbox`; `POST` onto an existing symlink returns `403 symlink_denied`; raw query `path=/mnt/a%0a` or `%5c` returns `400` before decoding; `remove({ path: '/mnt/dir_link', recursive: true })` pointing to `/mnt/precious` unlinks ONLY `dir_link` and leaves `/mnt/precious` untouched. (Pinned in Task 4)
5. **`zwrt-files` Tar-Slip symlink rejection, `-`-prefixed filename compress, & system-disk mount block**: Extracting a tarball containing a symlink (`l`) or `../escape` fails with `unsafe_archive_entry` and writes zero files; compressing `-rf.txt` uses `./-rf.txt` without option injection; `disk_mount({ device: '/dev/mmcblk0p5' })` when `/dev/mmcblk0p6` backs `/overlay` fails with `system_disk_denied`. (Pinned in Task 4)

---

### Task 1: `luci-app-zwrt-turboacc` (`v1.7.0` → `v1.8.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/root/usr/share/ucode/zwrt_turboacc/core.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/root/etc/hotplug.d/iface/91-zwrt-turboacc-ft`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/htdocs/luci-static/resources/view/zwrt-turboacc/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/Makefile`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/tests/test_zwrt_turboacc.py`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/tests/turboacc-ui-test.js`

**Interfaces:**
- Consumes: Shared 32-bit `fwmark` rule (`ct mark != 0` / `meta mark != 0` skips `flow offload @ft` for proxy, PBR, and Behav marks).
- Produces:
  - `export const VERSION = '1.8.0'`
  - `export function reheal_proxy_forward_rules(fwd_override, tables_override)` → `{ healed: string[], skipped_cooldown: bool }`
  - `export function parse_bypass_targets(raw, bare_mode)` → `{ ok: bool, rules: string[], tokens: string[], normalized: string, error?: string }` supporting IPv4/CIDR, MAC, IPv6/CIDR, `dscp:<name|0-63>` (`be`→`cs0`), `iface:`/`dev:`, `tcp:`/`udp:`/port
  - `fw4_caps().chain_pre_before_offload: bool` (parsed from `/usr/share/firewall4/templates/ruleset.uc`)
  - `read_mtk_ppe()` → `{ available, path, paths, ppe_count, bound, total }`
  - `status().proxy_bypass_mode: 'chain_pre' | 'ruleset_post' | null`
  - `find_wed_info()` supporting numbered `/etc/modules.d/50-mt7915e`

- [ ] **Step 1: Write failing tests for v1.8.0 contracts, hotplug flock, UI hints, and ucode core behaviors**
  In `tests/test_zwrt_turboacc.py`:
  - Update version contract assertions to `PKG_VERSION:=1.8.0` and add static checks in `PackageContractTests`:
    - `core.uc` MUST NOT contain `find_bin(` or `run_cmd(`.
    - `core.uc` MUST contain `VERSION = '1.8.0'`, `chain_pre_before_offload`, `reheal_proxy_forward_rules`, `ppe_count`, `dscp:`.
    - `91-zwrt-turboacc-ft` MUST pass `sh -n`, contain `flock` (and `mkdir` fallback) and `9>&-`.
    - Add a new local shell test `test_hotplug_ft_rebind_flock_and_debounce` that executes `91-zwrt-turboacc-ft` in a mocked `PATH` (mock `uci`, `nft`, `date`, `flock`, mock `/etc/init.d/firewall` via env override or inspectable temp script) verifying debounce prevents duplicate triggers and lock FD is not leaked.
  - In `UcodeCoreTests`, add test `test_v180_reheal_bypass_formats_multippe_and_numbered_wed`:
    - Verifies `reheal_proxy_forward_rules()` does not throw when `/etc/init.d/openbox` + `/sys/class/net/openbox-tun` exist, triggers `/etc/init.d/openbox restart`, returns `healed: ['openbox']`; second call within 30s returns `skipped_cooldown: true, healed: []`.
    - Review Focus #1: verifies active `utun` + `/etc/init.d/openclash` with standalone `openclash` table in `tables_override` does NOT reload `openclash`; when `openclash` table is absent and `utun` absent from `fwd_override`, reloads `openclash`.
    - Verifies `parse_bypass_targets('240e::/32, aa:bb:cc:dd:ee:01, dscp:be, dscp:ef, iface:wg0')` normalizes `dscp:be` → `cs0`, emits `ip6 saddr 240e::/32`, `ether saddr aa:bb:cc:dd:ee:01`, `ip dscp cs0`, `ip6 dscp ef`, `iifname "wg0"`, `oifname "wg0"`, all with `meta l4proto { tcp, udp }` and `counter`. Rejects malformed IPv6 (`240e:::1`, `1:2:3:4:5:6:7:8:9`), invalid DSCP (`dscp:99`), invalid iface (`iface:bad;id`).
    - Verifies `ruleset.uc` with `flow offload @ft` BEFORE `chain-prepend` sets `chain_pre_before_offload == false` and writes `/usr/share/nftables.d/ruleset-post/90-zwrt-turboacc-proxy-bypass.nft` with `meta l4proto { tcp, udp }` and reverse-inserted order; `ruleset.uc` with `chain-prepend` BEFORE `flow offload @ft` sets `chain_pre_before_offload == true`, writes bare rules to `/usr/share/nftables.d/chain-pre/forward/90-zwrt-turboacc-proxy-bypass.nft`, and removes legacy `ruleset-post` file.
    - Verifies `read_mtk_ppe()` aggregates `/sys/kernel/debug/ppe0/entries` + `ppe1/entries` (`ppe_count == 2`, summed `bound` and `total`).
    - Verifies `find_wed_info()` + `persist_wed_module_conf()` locates `/etc/modules.d/50-mt7915e`, updates `wed_enable=Y` in-place while preserving sibling lines in the file.
  - In `tests/turboacc-ui-test.js`: assert `overview.js` uses `?v=1.8.0`, renders `MTK PPE (2x)` when `mtk_ppe.ppe_count === 2`, and `inpBypassTargets` placeholder mentions `IPv6` and `dscp:ef`.

- [ ] **Step 2: Run test suite to verify RED**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/tests -v`
  Expected: FAIL on v1.8.0 contract assertions, hotplug `flock` test, and `turboacc-ui-test.js`.

- [ ] **Step 3: Implement Task 1 changes across `core.uc`, `91-zwrt-turboacc-ft`, `overview.js`, and `Makefile`**
  - `core.uc`:
    - Bump `VERSION = '1.8.0'`.
    - Add `PROXY_BYPASS_CHAIN_PRE_DIR` / `PROXY_BYPASS_CHAIN_PRE` / `REHEAL_STAMP = '/tmp/zwrt-turboacc-reheal.ts'`.
    - Update `fw4_caps()` to inspect `/usr/share/firewall4/templates/ruleset.uc` for `chain_pre_before_offload` (search `chain forward {` block, compare `chain-prepend` for `forward` index vs `flow offload @ft` index).
    - Update `find_wed_info()` to scan sorted `fs.lsdir(sp('/etc/modules.d'))` in priority order (exact `<mod>`, `/^[0-9]+-<mod>$/`, content line match `^\s*<mod>(\s|$)`, fallback `/etc/modules.d/<mod>` when dir exists).
    - Update `read_mtk_ppe()` to scan `/sys/kernel/debug/mtk_ppe/entries`, else aggregate `ppe0..ppe3/entries` returning `{ available, path, paths, ppe_count, bound, total }`.
    - Expand `parse_bypass_targets(raw, bare_mode)` with strict IPv4/CIDR, MAC, IPv6/CIDR helper `is_valid_ipv6_cidr()`, DSCP map (`be`→`cs0`, `cs0..cs7`, `ef`, `af11..af43`, `0..63`), `iface:`/`dev:`, and `tcp:`/`udp:`/port, emitting `meta l4proto { tcp, udp }` + `counter`.
    - Update `sync_proxy_bypass_include(enable_proxy_bypass, bypass_targets_raw, caps)` to write bare rules to `PROXY_BYPASS_CHAIN_PRE` (deleting `PROXY_BYPASS_NFT`) when `caps.chain_pre_before_offload`, else write reverse-ordered `insert rule` lines to `PROXY_BYPASS_NFT` (deleting `PROXY_BYPASS_CHAIN_PRE`). Update `stop()` and `status()` accordingly.
    - Fix & export `reheal_proxy_forward_rules(fwd_override, tables_override)` using `nft_bin()` and `run_out()`, 30s cooldown via `REHEAL_STAMP`, and 4-condition standalone-table check for `openclash`/`nikki`/`homeproxy` plus `openbox`.
  - `root/etc/hotplug.d/iface/91-zwrt-turboacc-ft`:
    - Add `ZWRT_TA_HOTPLUG_TEST_ROOT` support? Keep standard paths with optional `ZWRT_TA_FT_LOCK_DIR` / `ZWRT_TA_FW_CMD` env defaults (`/var/lock`, `/etc/init.d/firewall`) so local tests can exercise the exact production script cleanly without root!
    - Acquire non-blocking/timed `flock` on FD 9 (`/var/lock/zwrt-turboacc-ft.lock`, fallback `mkdir` lockdir) around the 15s debounce stamp read+write, close `9>&-` before backgrounding `( sleep 2; recheck nft; flock -x reload.lock "$FW_CMD" reload ) &`.
  - `overview.js`: bump `?v=1.8.0`, update `inpBypassTargets` placeholder, render `(Nx)` when `dPpe.ppe_count > 1`, mention `chain_pre` mode in `proxyBypassDescEl` when `st.proxy_bypass_mode === 'chain_pre'`.
  - `Makefile`: bump `PKG_VERSION:=1.8.0`.

- [ ] **Step 4: Run full test suite to verify GREEN**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc/tests -v`
  Expected: All executed local tests PASS (0 failures, 0 errors; `UcodeCoreTests` skipped only if macOS lacks `ucode`, verified on Linux CI).

- [ ] **Step 5: Commit Task 1**
  ```bash
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc add -A
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-turboacc commit -m "feat: v1.8.0 fix proxy reheal crash, broaden bypass targets, multi-PPE, WED & flock"
  ```

---

### Task 2: `luci-app-zwrt-pbr` (`v1.1.0` → `v1.2.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/root/usr/sbin/zwrt-pbr`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/root/etc/hotplug.d/iface/92-zwrt-pbr`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/root/etc/config/zwrt_pbr`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/root/usr/share/rpcd/ucode/zwrt-pbr.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/htdocs/luci-static/resources/view/zwrt-pbr/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/htdocs/luci-static/resources/view/zwrt-pbr/overview.css`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/Makefile`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/tests/test_pbr.py`

**Interfaces:**
- Consumes: Shared 32-bit `fwmark` mask `0x00f00000` (inv `0xff0fffff`, slots `1..15` = `0x00100000`..`0x00f00000`, tables `101..115`).
- Produces:
  - 9-column uplink TSV: `iface \t up \t dev \t gw4 \t ip4 \t tid \t mark_hex \t gw6 \t ip6`
  - RPC `state` fields: `version: '1.2.0'`, `global.src_ifaces`, `dnsmasq_nftset_supported: bool`, uplink `gateway6`, `ip6`, `mark_mask: '0x00f00000'`
  - RPC `save_global(enabled, auto_flush_accel, default_on_fail, src_ifaces)`
  - RPC `save_rule(...)` validating IPv6/CIDR, `!` prefix, rejecting `negated_mixed_types_unsupported` & `family_mismatch`
  - RPC `trace(src_ip, dst, proto, dport)` supporting multi-MAC lists, IPv6/CIDR, `!` negation, live `dom_*`/`dom6_*` nftset lookup, returning `family`

- [ ] **Step 1: Write failing tests for Task 2 (`tests/test_pbr.py`)**
  - Update version assertions to `1.2.0` (`Makefile`, `zwrt-pbr.uc`, `overview.js` `?v=1.2.0`).
  - Update shell engine test + add `test_v120_bitmask_ipv6_dualstack_negation_src_ifaces_and_dnsmasq_probe`:
    - Verify bitmask ops: `meta mark set meta mark & 0xff0fffff | 0x00100000 ct mark set ct mark & 0xff0fffff | 0x00100000`, guarded `ct mark` restore `${in_cond} ct state established,related ct mark & 0x00f00000 == 0x00100000 meta mark set meta mark & 0xff0fffff | 0x00100000 return`, and private IPv6 return rule `ip6 daddr { ::1/128, fc00::/7, fe80::/10, ff00::/8 } return`.
    - Verify `src_ifaces = 'auto'` emits `iifname != { "lo", "eth1", "eth2" }` (excluding only real uplinks, NOT internal VLAN/guest interfaces!).
    - Verify mixed positive `src_addr = 'aa:bb:cc:dd:ee:01, 192.168.10.20, 240e:390::10'` emits family-clean `ether saddr`, `ip saddr`, and `ip6 saddr` rules sharing `comment "pbr:..."`.
    - Verify `!` single-family negation (`!192.168.10.50`) emits `ip saddr != { 192.168.10.50 }`, and mixed negated field is safely skipped.
    - Verify dual-stack `domains` emits BOTH `set dom_<sec> { type ipv4_addr ... }` AND `set dom6_<sec> { type ipv6_addr ... }` and single-line `nftset=/example.com/4#inet#zwrt_pbr#dom_<sec>,6#inet#zwrt_pbr#dom6_<sec>`.
    - Verify `mock-dnsmasq-ver` lacking `nftset` suppresses writing `95-zwrt-pbr.conf` and records `0` in `zwrt-pbr-dnsmasq-cap`.
    - Review Focus #2: test `discover` with mock `/etc/config/network` + `/etc/config/firewall` (containing `lan`, `guest`, `wan`, `wan6`, `fm350`) and mock `ubus` binary in `PATH` where `wan` has `up=false` and `wan6` (same `l3_device: eth1`) has `up=true` + `240e:390::2` + `fe80::1`: verify `guest` is excluded, `wan`+`wan6` merge into ONE slot (`tid=101`, `mark=0x00100000`, `up=1`, `ip6=240e:390::2`), and `apply` succeeds cleanly.
  - Extend `test_ucode_rpcd_state_save_and_trace_engine`:
    - Test `save_global` with `src_ifaces: 'auto'` and reject invalid `src_ifaces: 'br-lan;id'`.
    - Test `save_rule` accepts IPv6 CIDR & `!192.168.10.50`, rejects `negated_mixed_types_unsupported` (`!192.168.10.1, aa:bb:cc:dd:ee:01`) and `family_mismatch` (`src_addr: '192.168.10.1', dst_addr: '240e::1'`).
    - Test `trace` with comma-separated MACs (`'aa:bb:cc:dd:ee:01, aa:bb:cc:dd:ee:02'`), IPv6 compressed CIDR (`240e:390::/32` matches `240e:390:0:1::5`, rejects `240e:391::1`), `!` negation, and IP lookup matching live `dom_r1` / `dom6_r1` elements in `mock-nft-json`.

- [ ] **Step 2: Run test suite to verify RED**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/tests -v`
  Expected: FAIL on v1.2.0 bitmask, IPv6, `src_ifaces`, `dnsmasq` probe, and `wan`+`wan6` merge assertions.

- [ ] **Step 3: Implement Task 2 changes**
  - `root/usr/sbin/zwrt-pbr`:
    - Add `acquire_lock()` (`flock` on `${SR}/var/lock/zwrt-pbr.lock` FD 9, fallback `mkdir` lockdir, closing `9>&-` when reloading `dnsmasq`/`turboacc`).
    - Update `read_global()` to read `SRC_IFACES` (default `br-lan`).
    - Upgrade `discover_uplinks()`: parse `/etc/config/firewall` zones to separate WAN vs internal interfaces; query `ubus` via `jsonfilter` (POSIX `awk`/`sed` fallback); extract `ip4`/`gw4`/`ip6`/`gw6`; merge `<base>6` into `<base>` when sharing `l3_device` or `@<base>`; cap strictly at `slot <= 15` (`tid <= 115`, `mark_hex = 0x00100000..0x00f00000`); emit 9-column TSV.
    - Add `probe_dnsmasq_nftset()` writing `${SR}/tmp/zwrt-pbr-dnsmasq-cap`.
    - Upgrade `clear_ip_rules()` & `apply_pbr()`: dual-stack `ip -4` & `ip -6` tables (`101..115`, copying non-default/non-blackhole routes from main table + default via gw/dev + `fwmark "${mark_hex}/0x00f00000"`); build `${in_cond}` from `SRC_IFACES`; emit `${in_cond}`-guarded constant `ct mark` restore lines + dual-stack private-range bypass; split tokens cleanly into MAC/v4/v6 buckets with De Morgan guard on `!`; emit dual-stack `dom_*`/`dom6_*` sets & single-line `dnsmasq` `nftset=` only when `dnsmasq` supports `nftset`.
  - `root/etc/hotplug.d/iface/92-zwrt-pbr`: add 1s debounce stamp + invoke `/usr/sbin/zwrt-pbr apply >/dev/null 2>&1 &`.
  - `root/etc/config/zwrt_pbr`: add `option src_ifaces 'br-lan'`.
  - `root/usr/share/rpcd/ucode/zwrt-pbr.uc`: bump `'1.2.0'`, update `readUplinks` (9 cols + `mark_mask`), `state` (`global.src_ifaces`, `dnsmasq_nftset_supported`), `save_global` (`src_ifaces`), `save_rule` (IPv6, `!`, De Morgan & family-mismatch guards), `trace` (multi-MAC, `ip6MatchesSpec`, `!`, live `nft -j` `set.elem` lookup for `dom_*`/`dom6_*`, `family`).
  - `overview.js` & `overview.css` & `Makefile`: bump `1.2.0`, add `src_ifaces` selector in header, display IPv6 on uplink cards, show `dnsmasq-full` advisory banner when `!state.dnsmasq_nftset_supported` and domain rules exist, update placeholders.

- [ ] **Step 4: Run full test suite to verify GREEN**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/tests -v`
  Expected: All executed tests PASS (0 failures, 0 errors).

- [ ] **Step 5: Commit Task 2**
  ```bash
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr add -A
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr commit -m "feat: v1.2.0 bitmask-safe fwmark, dual-stack IPv6 PBR, auto src_ifaces, dnsmasq probe & trace upgrade"
  ```

---

### Task 3: `luci-app-zwrt-behav` (`v1.1.0` → `v1.2.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/root/usr/sbin/zwrt-behav`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/root/etc/init.d/zwrt-behav`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/root/usr/share/rpcd/ucode/zwrt-behav.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/htdocs/luci-static/resources/view/zwrt-behav/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/htdocs/luci-static/resources/view/zwrt-behav/overview.css`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/Makefile`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/tests/test_behav.py`

**Interfaces:**
- Consumes: Shared 32-bit `fwmark` mask `0x7f000000` (inv `0x80ffffff`, slots `1..126` = `0x01000000`..`0x7e000000` for HTB `1:11..1:136`; slot `127` = `0x7f000000` `NO_OFFLOAD_ONLY`).
- Produces:
  - `/tmp/zwrt-behav-usage.state` (hot RAM counters) + throttled `/etc/zwrt-behav-usage.state` (max 1 write/hour or on `stop`/`reset-quota`/`flush-usage`/period-rollover)
  - `zwrt-behav` CLI subcommand `flush-usage`
  - RPC `overview` fields: `version: '1.2.0'`, `tc_warning: string`, per-device `sched_slots: string`, `ip6s: string[]`
  - RPC `save_device(..., sched_slots)`
  - JS pure helpers exported on `view.extend`: `parseSchedSlots(str, fallbackStart, fallbackEnd, fallbackDays, enabled)`, `computeMultiSlotMask(slots, dow, enabled)`

- [ ] **Step 1: Write failing tests for Task 3 (`tests/test_behav.py`)**
  - Update version assertions to `1.2.0` (`Makefile`, `zwrt-behav.uc`, `overview.js` `?v=1.2.0`).
  - Add `test_v120_ram_usage_skip_rebuild_ipv6_bitmask_sqm_guard_and_multislot`:
    - Review Focus #3 (Flash wear + skip-rebuild + counter continuity):
      - Run `apply` at `10:00` with `mock-nft-counters` = `1000` → creates `/tmp/zwrt-behav-usage.state` (`last_nft=0`), `/tmp/zwrt-behav.nft`, does NOT rewrite `/etc/zwrt-behav-usage.state` on subsequent unchanged `tick`!
      - Run `tick` #1 with unchanged rules and `mock-nft-counters` = `2500` → verifies `zwrt-behav-nft-applied` count does NOT increment (skip-rebuild!), `USAGE_RAM` records `total=3500, last_nft=2500`, `/etc/zwrt-behav-usage.state` still NOT written (zero Flash wear!).
      - Run `tick` #2 with `mock-nft-counters` = `4000` → verifies `total=5000, last_nft=4000` (delta = `4000 - 2500 = 1500`, zero double-counting!).
      - Run `stop` → verifies `/etc/zwrt-behav-usage.state` IS flushed with `5000`!
    - Verify `forward`-only bitmask architecture:
      - `zwrt-behav.nft` contains `oifname "br-lan" ip daddr 192.168.10.20 meta mark set meta mark & 0x80ffffff | 0x01000000 ct mark set ct mark & 0x80ffffff | 0x01000000`, `ip6 daddr { 240e:390::20 }` with `0x01000000`, `0x7f000000` for upload/quota-only client, `@blocked_ips4`, `@blocked_ips6`, and does **NOT** contain `chain postrouting` or `ether daddr`!
      - `burst 32 kbytes` floor enforced for low upload rates.
    - Verify flowtable flush trigger:
      - Passive IPv6 neighbor address change in `mock-ip6-neigh` updates `zwrt-behav.nft` WITHOUT creating `zwrt-behav-flushed`.
      - Transitioning a device `none → quota` DOES create `zwrt-behav-flushed`.
    - Verify SQM non-destructive guard:
      - With `mock-tc-qdisc` containing `qdisc cake 8001: root` and no `zwrt-behav-tc-owned`, `apply` writes `foreign_qdisc:cake:br-lan` to `zwrt-behav-tc-warn` and does NOT create `zwrt-behav-tc-owned`.
    - Verify multi-slot schedule (`sched_slots = '21:30-07:00@1,2,3,4,5;23:30-08:00@6,7'`): blocks Monday `22:00` (Slot 1), allows Saturday `22:00`, blocks Saturday `23:45` (Slot 2).
  - Extend `test_ucode_rpcd_endpoints`: test `save_device` with `sched_slots`, invalid `sched_slots` rejection, and `overview` returning `tc_warning`, `sched_slots`, and reading `/tmp/zwrt-behav-usage.state` ahead of `/etc`.
  - Extend `test_gantt_schedule_and_quota_ring_in_node`:
    - Test `parseSchedSlots` and `computeMultiSlotMask` across weekday vs weekend slots (Review Focus #3: verify multi-slot row renders union of today's slots and `overview.js` routes multi-slot Gantt clicks to `openEditModal` rather than `toggleScheduleHour`).

- [ ] **Step 2: Run test suite to verify RED**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/tests -v`
  Expected: FAIL on v1.2.0 RAM usage, skip-rebuild, forward bitmask, IPv6, SQM guard, and multi-slot assertions.

- [ ] **Step 3: Implement Task 3 changes**
  - `root/usr/sbin/zwrt-behav`:
    - Add `acquire_lock()` (`/var/lock/zwrt-behav.lock` FD 9, fallback `mkdir` lockdir).
    - Separate `USAGE_RAM="${SR}/tmp/zwrt-behav-usage.state"` and `USAGE_PERSIST="${SR}/etc/zwrt-behav-usage.state"`, add `init_ram_usage()` and `persist_usage_if_due(force_flag)` (3600s throttle + `cmp -s` guard), plus `flush-usage` subcommand.
    - Add `resolve_mac_ips6()` merging `ip -6 neigh show` (or `${SR}/tmp/mock-ip6-neigh`) + `${SR}/tmp/hosts/odhcpd` (skipping `fe80::` / `FAILED`, max 8 unique addrs per MAC).
    - Add `in_any_slot(now_hm, now_dow, sched_slots, ss, se, sd)` evaluating up to 4 `;`-separated `HH:MM-HH:MM@d,d` slots (falling back to single slot when `sched_slots` empty).
    - Refactor `apply_rules(mode, now_hm, now_dow, today)`:
      - Build `$nft_next`, `$tc_next`, `$policy_sig_next`, `$usage_keep`, `$usage_reset`, and `$state_next` in temp files WITHOUT mutating `$USAGE_RAM` first.
      - Move ALL marking (`0x01000000..0x7e000000` for DL slots `1..126`, `0x7f000000` for upload/quota-only) into `chain forward (priority filter - 5)` with `meta mark` + `ct mark` constant bitwise ops, IPv4 + IPv6 blocking sets (`@blocked_ips4`, `@blocked_ips6`), upload burst `clamp(up_kB * 2, 32, 4096)`, removing `chain postrouting` and `ether daddr` completely.
      - Compare `$nft_next` vs `$NFT_DUMP_OUT` and `$tc_next` vs `$TC_LOG_OUT`: on unchanged `tick`, skip `nft -f` and `tc` completely and commit `$usage_keep` → `$USAGE_RAM`.
      - When applying `nft -f`: commit `$usage_reset` ONLY on success (exit 0), else commit `$usage_keep`! Record `${SR}/tmp/zwrt-behav-nft-applied` counter in `$SR` mode for testability.
      - Update `tc` ONLY when `$tc_next` differs (or forced `apply`), using SQM non-destructive guard (`zwrt-behav-tc-owned` + `qdisc (cake|htb|hfsc|tbf)` detection → `zwrt-behav-tc-warn`) and `handle "${mark_hex}/0x7f000000" fw flowid "1:${cid}"`.
      - Flush `fw4 ft` + `conntrack -D` ONLY when policy signature changes or any device transitions `none → blocked` (NOT on passive IPv6 neigh churn).
    - Update `stop_rules()` to call `persist_usage_if_due 1` BEFORE cleanup, and only delete `tc root` if `zwrt-behav-tc-owned` exists.
  - `root/usr/share/rpcd/ucode/zwrt-behav.uc`: bump `'1.2.0'`, prioritize `/tmp/zwrt-behav-usage.state`, expose `tc_warning`, `sched_slots`, validate multi-slot `sched_slots` in `save_device` (syncing Slot 1 back to `sched_start`/`sched_end`/`sched_days`).
  - `overview.js` & `overview.css` & `Makefile`: bump `1.2.0`, add `parseSchedSlots` & `computeMultiSlotMask`, add 4 quick templates (`儿童学习`, `访客限速`, `夜间睡眠`, `工作日专注`) + 1–4 slot editor in modal, guard multi-slot Gantt row clicks to open modal, render `tc_warning` banner.

- [ ] **Step 4: Run full test suite to verify GREEN**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/tests -v`
  Expected: All executed tests PASS (0 failures, 0 errors).

- [ ] **Step 5: Commit Task 3**
  ```bash
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav add -A
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav commit -m "feat: v1.2.0 RAM usage accounting, zero-drop diff tick, forward bitmask, IPv6, SQM guard & multi-slot"
  ```

---

### Task 4: `luci-app-zwrt-files` (`v1.1.0` → `v1.2.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/root/www/cgi-bin/zwrt-files-io`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/root/etc/config/zwrt_files`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/root/usr/share/rpcd/ucode/zwrt-files.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/root/usr/share/rpcd/acl.d/luci-app-zwrt-files.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/htdocs/luci-static/resources/view/zwrt-files/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/htdocs/luci-static/resources/view/zwrt-files/overview.css`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/Makefile`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/tests/test_files.py`

**Interfaces:**
- Consumes: Independent storage/CGI subsystem (no `fwmark` dependency).
- Produces:
  - Hardened `/www/cgi-bin/zwrt-files-io` (`max_upload_mb` 1..2047, leaf symlink canonicalization, raw query pre-check, full JSON escaping)
  - RPC `luci.zwrt_files` new/updated methods:
    - `roots` (`version: '1.2.0'`, `max_upload_mb`)
    - `list` (entries include `mode`, `is_link`)
    - `read_text` (`binary_file` guard)
    - `remove({ path, recursive })` (leaf-symlink safe!)
    - `copy({ src, dst_dir, new_name })`
    - `move({ src, dst_dir, new_name })`
    - `chmod({ path, mode })`
    - `extract({ path, dst_dir })` (Tar-Slip/Zip-Slip/symlink/bomb guarded)
    - `compress({ paths, dst_dir, name, format })` (`./<name>` safe)
    - `disks` (keeps `disks: [...]`, adds `block_devices: [...]` with `is_system_disk`, `removable`, `smart`)
    - `disk_mount({ device })` (non-system external partition only)
    - `disk_eject({ mount })` (`/mnt/*` or `/opt/*` mounted subpaths only)
  - ACL: `luci-app-zwrt-files-disk` remains strictly READ-ONLY (`disks`, `du`); all write methods live only in `luci-app-zwrt-files`.

- [ ] **Step 1: Write failing tests for Task 4 (`tests/test_files.py`)**
  - Update version assertions to `1.2.0` (`Makefile`, `zwrt-files.uc`, `overview.js` `?v=1.2.0`).
  - Verify ACL contract: `copy`, `move`, `chmod`, `extract`, `compress`, `disk_mount`, `disk_eject` are in `luci-app-zwrt-files.write`, and `luci-app-zwrt-files-disk` has NO `write` section (remains strictly read-only!).
  - Expand `test_raw_binary_stream_cgi_sandbox_and_auth` (Review Focus #4):
    - `GET` on symlink `/mnt/leak -> /etc/shadow` returns `403 outside_sandbox` (must NOT leak `root:secret`).
    - `POST` onto existing symlink `/mnt/leak` returns `403 symlink_denied`.
    - Raw query `path=/mnt/a%0a` and `path=/mnt/a%5cb` return `400` BEFORE decoding.
    - `POST` with `max_upload_mb '1'` (or `CONTENT_LENGTH` > max) returns `413 upload_too_large`; payload exceeding available space (`ZWRT_FILES_RESERVE_KB` huge) returns `507 insufficient_space`.
    - `POST` with filename containing `"` (`a"b.bin`) returns valid JSON parseable by `json.loads()`!
  - Expand `test_ucode_rpcd_sandbox_file_ops_and_ksmbd` (Review Focus #4 & #5):
    - `read_text` on file containing `\x00` returns `{ ok: false, error: 'binary_file' }`.
    - `remove({ path: '/mnt/dir_link', recursive: true })` where `/mnt/dir_link -> /mnt/precious` unlinks ONLY `dir_link` and leaves `/mnt/precious/keep.txt` intact!
    - `remove({ path: '/mnt/leak_link', recursive: false })` safely unlinks the escaping symlink itself!
    - `remove({ path: '/mnt/nonempty', recursive: false })` returns `directory_not_empty`; with `recursive: true` deletes it; `remove({ path: '/mnt', recursive: true })` returns `cannot_delete_root`.
    - `copy`, `move`, `chmod` (rejects `chmod` on symlink with `cannot_chmod_symlink`, applies `0755` on real file, prevents copying/moving folder into itself).
    - `compress` handles `-rf.txt` via `./-rf.txt` into `.tar.gz`, then `extract` unpacks it cleanly into a new dir.
    - `extract` rejects crafted malicious tarballs containing (a) `../escape.txt`, (b) symlink entry `evil_link -> /etc/passwd`, and (c) pre-existing symlink inside `dst_dir` — verifying zero files extracted!
    - `disks` parses `mock-block-info`, `mock-proc-mounts`, and `mock-smart-sda` (`PASSED`, `38`°C), marks `mmcblk0p5` as `is_system_disk: true` (since `mmcblk0p6` is `/overlay`) and `sda1` as `is_system_disk: false, removable: true`.
    - `disk_mount({ device: '/dev/mmcblk0p5' })` fails with `system_disk_denied`; `disk_mount({ device: '/dev/sda' })` fails with `invalid_device`; `disk_mount({ device: '/dev/sda1' })` succeeds (mocked in `SYSROOT`).
    - `disk_eject({ mount: '/overlay' })` and `disk_eject({ mount: '/mnt' })` fail with `protected_mount`; `disk_eject({ mount: '/mnt/sda1' })` succeeds (mocked in `SYSROOT`).

- [ ] **Step 2: Run test suite to verify RED**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/tests -v`
  Expected: FAIL on CGI symlink/size/JSON/raw-query security tests and ACL/version assertions.

- [ ] **Step 3: Implement Task 4 changes**
  - `root/www/cgi-bin/zwrt-files-io`:
    - Add `get_raw_param()`, raw control-char / `%00` / `%0[0-9a-f]` / `%1[0-9a-f]` / `%5c` rejection BEFORE decoding.
    - Replace `xargs printf '%b'` with pure `awk` literal `%XX` decoder + sentinel `x` capture so trailing newlines are never stripped silently.
    - Add `canonical_existing_path()` (`realpath` → `readlink -f` → reject `-L`), `json_escape()` (escaping `\`, `"`, `\r`, `\n`, `\t`, `<0x20`), `get_max_upload_mb()` (default 512, clamped `1..2047`).
    - Harden `GET` (canonicalize target leaf itself!) and `POST` (reject `-L` destination, check `CONTENT_LENGTH` & `df -kP` against `16384 KB` reserve, stream with `head -c` probe or `411` fallback, emit `json_escape`d path).
  - `root/etc/config/zwrt_files`: add `option max_upload_mb '512'` and `option max_extract_mb '256'`.
  - `root/usr/share/rpcd/ucode/zwrt-files.uc`:
    - Bump `'1.2.0'`, add `resolveSandboxedLink(logicalPath)`, `isBinaryContent(content)`, `maxUploadMb()`, `maxExtractBytes()`, `inspectTarArchive()`, `inspectZipArchive()`, `hasSymlinkInDest()`, `parseProcMounts()`, `readSmartInfo()`.
    - Upgrade `list` (`mode`, `is_link`), `read_text` (`binary_file`), `rename` & `remove` (use `resolveSandboxedLink`, optional `recursive: true`), add `copy`, `move`, `chmod`, `extract`, `compress` (`'./' + name`), upgrade `disks` (`block_devices` + optional `smart`), add `disk_mount` & `disk_eject`.
  - `root/usr/share/rpcd/acl.d/luci-app-zwrt-files.json`: add new write methods ONLY to `luci-app-zwrt-files`, keeping `luci-app-zwrt-files-disk` strictly read-only.
  - `overview.js` & `overview.css` & `Makefile`: bump `1.2.0`, add `+ 新建文件`, row checkboxes + batch action bar (`批量压缩`/`批量移动`/`批量删除`), per-row `复制`/`移动`/`权限`/`解压`, non-empty dir confirm modal, and Tab 3 USB mount/eject + SMART pills.

- [ ] **Step 4: Run full test suite to verify GREEN**
  Run: `python3 -m unittest discover -s /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/tests -v`
  Expected: All executed tests PASS (0 failures, 0 errors).

- [ ] **Step 5: Commit Task 4**
  ```bash
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files add -A
  git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files commit -m "feat: v1.2.0 harden CGI/symlink/archive security, add copy/move/chmod/extract/compress & USB mount/eject"
  ```

---

### Post-Tasks Closure (Final Review, CI, Release & Lock Sync)

1. Generate unified `origin/main..HEAD` review package across all 4 repos and dispatch a fresh `pro` model reviewer using `requesting-code-review/code-reviewer.md` + the **Review Focus** list + ledger `Ruling:` lines.
2. Re-grade all findings by real user effect; fix all Critical/Important findings in **ONE** RED→GREEN pass; ledger Deferred Minors & Rulings.
3. Push all 4 repos to GitHub, watch all 4 real Linux `ucode` GitHub Actions CI workflows pass green (`gh run watch`), and publish `v1.8.0` / `v1.2.0` Releases.
4. Sync `OpenWRT-CI/Profiles/packages.lock.json`, archive the Wave 1 spec & plan into `OpenWRT-CI`, push `OpenWRT-CI`, and verify `BUILD-CHECKS.yml` passes both jobs green before delivering the final report.
