# ZWRT Wave 3 社区最佳实践与硬件感知深度打磨 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Polish and release the 3 Wave 3 ZWRT hardware & dashboard plugins (`luci-app-zwrt-fm350 v1.5.0`, `luci-app-zwrt-fancontrol v1.5.0`, `luci-app-zwrt-dash v2.8.0`), fixing all audited P0/P1 reliability/security/UI bugs and landing 2025–2026 community best practices with full TDD and real Linux `ucode` + `aarch64-musl` CI verification.

**Architecture:** `zwrt-fm350` is upgraded across two cleanly bounded commits—Task 1 hardens the single-binary Rust daemon (`fm350d`, zero new crates) and Task 2 upgrades `acl.d`, `fm350.uc`, Multi-WAN/USB scripts, LuCI JS/CSS, and Linux `ucode` CI. Task 3 hardens `zwrt-fancontrol`'s thermal safety loop, async `curl -K` Webhook, `pwm_invert`/`min_spin_duty`, and non-destructive LuCI UI. Task 4 repairs all 4 P0 live UX breakages in `zwrt-dash`, hardens `zwrt-ledsched` & `block_client`, adds IPv6 dual-stack attribution, and completes Wave 2 ecosystem cohesion.

**Tech Stack:** Rust 2021 (`tokio`/`serde`/`serde_json`/`serialport`/`libc`, `--locked`), OpenWrt `ucode` C runtime, POSIX `sh` / BusyBox `ash` / `LC_ALL=C awk` / POSIX `sed`, Linux kernel C (`airpi-gpio-fan.c`), LuCI JS (`rpc`/`uci`/`ui`/`poll`), Python `unittest`, Node.js (`--check` + behavioral harness), GitHub Actions Linux `ucode` & `aarch64-unknown-linux-musl` CI.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-27-zwrt-community-polish-wave3-design.md`

## Global Constraints

- Never touch live router `192.168.88.1`; all validation runs locally (`cargo test --locked`, `unittest`, `node`) and in GitHub Actions CI.
- Zero new Cargo crates in `luci-app-zwrt-fm350/rust/Cargo.toml` (`--locked` preserved; bump `Cargo.toml` + `Cargo.lock` `fm350d` version to `1.5.0`).
- Zero new external hard `DEPENDS` (`+jq`/`+conntrack`/`+curl`/`+openssl-util`); only `zwrt-dash` adds core OpenWrt modules `+ucode-mod-fs +ucode-mod-uci +ucode-mod-ubus`.
- Maintain `PKGARCH:=all` on `zwrt-fancontrol` and `zwrt-dash`, zero new resident daemons, zero Flash polling wear, zero `$$f` in Makefiles, and zero `backdrop-filter` / `#333` / `#e6e6e6` in CSS.
- OpenWrt `ucode` C runtime: NO `/\x00/`, NO PCRE `(?:`/`+?`/`*?`/`??`, NO `\s`/`\d`/`\w` inside `[...]`, NO JS string prototype methods (`.toUpperCase()`/`.toLowerCase()`/`.startsWith()`/`.endsWith()`/`.includes()`); guard `json()` & `int()`.
- BusyBox `ash` / `awk` / `sed`: NO GNU `sed` `\?`/`\+` without `-E`, NO `awk` `{m,n}` intervals, NO trailing `sort FILE -o FILE`, `set -u` safe `${var:-}` in traps, `LC_ALL=C awk` for byte safety.
- Security: Never pass Webhook URL tokens/secrets in `curl` argv (use `umask 077` `curl -K` + subshell `trap` cleanup); never echo plaintext passwords/secrets in config/status RPCs; keep `read` ACL strictly read-only.

## Review Focus

1. **RF-1 (`zwrt-fm350` Rust watchdog, IMEI chaining & SMS PDU safety)**: Monotonic `Instant` AT watchdog never resets USB or underflow-panics on forward/backward NTP steps; `;`-chained AT commands (`AT+CSQ;+EGMREXT=...`) are blocked; truncated/malformed PDUs never panic; GSM-7 UDH fill bits unpack cleanly without losing initial chars; incomplete multipart SMS webhooks flush after 60s with `[部分分片缺失 x/N]`. (Pinned in Task 1.)
2. **RF-2 (`zwrt-fm350` zero-`jq` Multi-WAN failover, debounce & `route_guard` coordination)**: `zwrt-wan-failover` parses `ubus` default IPv4 route (`target=="0.0.0.0" && mask==0`) + PPPoE `0.0.0.0` nexthop in pure `LC_ALL=C awk` without `jq`, deletes old-metric default route on switch, runs `nft flush flowtable inet fw4 ft` + `conntrack -F` (best-effort), debounces 2-round fail/recover atomically in `/tmp/zwrt-multiwan.json`, and `route_guard` yields when `failover_enable=1`. (Pinned in Tasks 1 & 2.)
3. **RF-3 (`zwrt-fm350` & `zwrt-fancontrol` secret preservation/clear & ACL isolation)**: `GET /api/config` & `fancontrol` `status`/`export_config` mask secrets (`has_password`/`has_webhook_secret` / `webhook_secret_set`/`webhook_url_set`/`webhook_url_masked`); empty submissions on `/api/set` & `set_config` preserve stored secrets unless explicit `clear_*` is passed; `zwrt-fm350` `read` ACL strips `task_submit`, `task_cancel`, `/usr/sbin/fm350d` exec, and writable `sms`/`storage` (allowing only `list`/`sms_read`); `fancontrol` webhooks run async via `umask 077` `curl -K`. (Pinned in Tasks 1, 2 & 3.)
4. **RF-4 (`zwrt-fancontrol` thermal safety precedence, `min_spin_duty` hysteresis & `0`-value UI persistence)**: `crit_latched` stays latched at 255 on transient `null` sensor reads; `crit_guard` preempts low-duty `selftest`; `need_kickstart` bypasses `ramp_step` clamp; `stall_streak` ignores `forced` wakes & startup grace; `-15°C` is valid while `0.0°C` is rejected; `min_spin_duty` holds `0` from rest and floors to `min_spin_duty` while spinning (auto only); UI saves `0` (`night_max_duty=0`, `stop_duty=0`) cleanly. (Pinned in Task 3.)
5. **RF-5 (`zwrt-dash` P0 live UX fixes, `zwrt-ledsched` netdev restore/Flash safety & `fw4` multi-zone `block_client`)**: Kick Client renders via `c.ifname`, FM350 pill renders via `available`/`active`, 5G drawer links to `admin/modem/fm350/overview`, 5G redial calls `luci.fm350 dial`; `zwrt-ledsched` runs `/etc/init.d/led restart` on restore and uses `cmp -s` before touching `/etc/crontabs/root`; `block_client` creates `src='lan'` forward `REJECT` rules for `wan` + non-`lan` egress zones (never an `INPUT` rule) and flushes conntrack/flowtable; zero `backdrop-filter` in `overview.css`. (Pinned in Task 4.)

---

### Task 1: `luci-app-zwrt-fm350` Rust `fm350d` Engine Hardening & Community Features (`v1.5.0` Part 1)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/Cargo.toml`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/Cargo.lock`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/at/worker.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/at/guard.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/sms/pdu.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/sms/mod.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/sms/archive.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/sms/webhook.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/daemon/traffic.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/daemon/guard.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/modem/signal.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/modem/pdp.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/net/probe.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/net/heal.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/net/v6.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/config.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/api/route.rs`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/rust/src/rpc/mod.rs`

**Interfaces:**
- Consumes: UCI `/etc/config/fm350` (`main` & `multiwan` sections).
- Produces:
  - `fm350d` `version = "1.5.0"` in `/api/ping` and `/api/diag`.
  - `GET /api/config` returning masked `password: ""`, `webhook_secret: ""` plus `has_password: bool`, `has_webhook_secret: bool`, plus new keys `net_guard_probes`, `v6_lan_relay`, `sms_auto_prune`.
  - `/api/set` preserving stored `password`/`webhook_secret` when submitted empty unless `clear_password='1'` or `clear_webhook_secret='1'` is present in the batch; strict key allowlist (rejecting unknown keys); keeping `uci set fm350.main=main`.
  - `sms` list returning reassembled multipart entries (`concat: { ref_id, total, seq }`, `parts: [idx...]`); `sms` send supporting multipart GSM-7 (>160) & UCS2 (>70) PDUs.

- [ ] **Step 1: Write failing Rust unit tests across `at/`, `sms/`, `daemon/`, `net/`, `config.rs`, `api/route.rs`, `rpc/mod.rs`**
  - `at/worker.rs`: assert monotonic elapsed helper uses `Instant` and handles `saturating_sub` without underflow panic.
  - `at/guard.rs`: assert `is_imei_write("AT+CSQ;+EGMREXT=1,7,\"123\"") == true`, `is_imei_write("AT+CSQ; +GTIMEI=\"123\"") == true`, while quoted `AT+CMGS="abc;+EGMREXT"` does not false-trigger.
  - `sms/pdu.rs` & `sms/mod.rs`: assert truncated/oversized UDH & OA PDUs return `Err` (no panic); GSM-7 multipart UDH (`05 00 03 RR 02 01` + fill bits) decodes exact first & second chunks without dropping first 7 chars; UCS2 UDH slices `udl - udh_octets`; alphanumeric sender (`TON=0x50`) decodes ASCII/GSM-7 sender name; SMS-SUBMIT (`status >= 2`) decodes destination & text; `reassemble_messages()` merges matching `(sender, ref_id, total)` with `parts` indices; `encode_submit_pdus()` splits >160 GSM-7 and >70 UCS2 messages into valid UDH parts.
  - `sms/archive.rs` & `sms/webhook.rs`: assert deterministic FNV-1a fingerprint stability, `record_sent` with distinct timestamps keeps duplicate messages & `store_drop` matches both new FNV-1a and legacy `time=None` fingerprints; assert pure-Rust SHA-256 + HMAC-SHA256 + Base64 matches RFC 4231 test vector; assert `extract_otp()` picks OTP near keyword over `10086`/`2026`; assert incomplete multipart buffer flushes after 60s with `[部分分片缺失 1/2]`; assert thermal alert triggers on `peak >= 80.0` even when `modem < 80.0`.
  - `daemon/traffic.rs`: assert `512 MiB` threshold does not flush at `10 MiB` within 60s and sub-500ms concurrent `sample()` reuses previous bps.
  - `config.rs` & `net/probe.rs` & `net/heal.rs` & `rpc/mod.rs`: assert unknown UCI key rejected, empty `password`/`webhook_secret` preserved on batch save while `clear_password=1` clears it, `parse_probe_targets()` feeds `net_health` & `data_health`, `DataGuard` caps hourly hardware reboots at 3, and `rpc::read_line` returns `TooLong` on overflow.

- [ ] **Step 2: Run Rust tests to verify RED**
  - Run: `cargo test --locked -- --nocapture` in `luci-app-zwrt-fm350/rust`
  - Expected: FAIL on new v1.5.0 test cases.

- [ ] **Step 3: Implement Rust `fm350d` upgrades**
  - Bump `Cargo.toml` + `Cargo.lock` `fm350d` version `1.2.0` → `1.5.0` (zero crate additions).
  - Implement all fixes in `at/worker.rs`, `at/guard.rs`, `sms/{pdu,mod,archive,webhook}.rs`, `daemon/{traffic,guard}.rs`, `modem/{signal,pdp}.rs`, `net/{probe,heal,v6}.rs`, `config.rs`, `api/route.rs`, and `rpc/mod.rs` per Spec §5.1.B.

- [ ] **Step 4: Run full Rust tests to verify GREEN and commit**
  - Run: `cargo test --locked -- --nocapture` in `luci-app-zwrt-fm350/rust`
  - Expected: PASS (`0 failed`).
  - Commit: `feat(fm350d): monotonic AT watchdog, multipart SMS, IMEI guard, flash-safe traffic & 5G SA/v6 relay (v1.5.0)`

---

### Task 2: `luci-app-zwrt-fm350` ACL, `fm350.uc`, Multi-WAN Scripts, Frontend & Linux `ucode` CI (`v1.5.0` Part 2)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/.github/workflows/ci.yml`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/etc/config/fm350`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/lib/upgrade/keep.d/luci-app-zwrt-fm350`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/usr/share/rpcd/acl.d/luci-app-zwrt-fm350.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/usr/share/rpcd/ucode/fm350.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/usr/sbin/zwrt-wan-failover`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/usr/sbin/zwrt-usbnic`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/etc/init.d/zwrt-multiwan`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/root/etc/init.d/fm350-usb-compat`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/htdocs/luci-static/resources/zwrt-fm350/api.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/htdocs/luci-static/resources/zwrt-fm350/fm350.css`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/htdocs/luci-static/resources/view/zwrt-fm350/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/htdocs/luci-static/resources/view/zwrt-fm350/dial.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/htdocs/luci-static/resources/view/zwrt-fm350/sms.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/htdocs/luci-static/resources/view/zwrt-fm350/diag.js`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fm350/tests/test_package_contracts.py`

**Interfaces:**
- Consumes: Task 1 `fm350d` `/api/config` (`has_password`/`has_webhook_secret`), `/api/set` (`clear_password`/`clear_webhook_secret`, `v6_lan_relay`, `net_guard_probes`, `sms_auto_prune`), multipart `sms` API.
- Produces:
  - `luci.fm350.sms.sms_read` (read-only ACL) & tightened `read` ACL (`no task_submit/task_cancel/file.exec/sms/storage`).
  - `/tmp/zwrt-multiwan.json` atomic state with per-egress `fail_streak`/`ok_streak`.
  - `/tmp/fm350.cache.status` (consumed zero-fork by Task 3 `zwrt-fancontrol` & Task 4 `zwrt-dash`).
  - `admin/modem/fm350/overview` route & `luci.fm350.dial` RPC (consumed by Task 4 `zwrt-dash`).

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-fm350/tests/test_package_contracts.py`**
  - Update version assertions to `1.5.0` (`Makefile`, `Cargo.toml`, `api.js`); verify `keep.d` includes `/etc/fm350/` & `/usr/share/fm350/sms_archive`; verify `prerm` cleans `# zwrt-wan-failover`; add static `ucode` guards on `fm350.uc`.
  - **RF-3 ACL test**: Assert `read.ubus["luci.fm350"]` does NOT contain `task_submit`/`task_cancel`, `read` has NO `file` `/usr/sbin/fm350d` exec, `read.ubus["luci.fm350.sms"]` is strictly `["list", "sms_read"]` (NO `sms`, NO `storage`).
  - **RF-2 Multi-WAN & USB tests**:
    - Test `zwrt-wan-failover` with mock `ubus` containing IPv6 `::` route BEFORE IPv4 `0.0.0.0/0` route + PPPoE `0.0.0.0` nexthop + mock `ip`, `nft`, `conntrack`: verify pure `awk` picks the IPv4 default gateway, requires 2 consecutive probe failures to fail over (no 1-tick flap), deletes old metric default route before replacing new metric, invokes `nft flush flowtable inet fw4 ft` & `conntrack -F`, and writes valid atomic `/tmp/zwrt-multiwan.json` with `fail_streak`/`ok_streak`.
    - Test `zwrt-usbnic` idempotency: attaching already-attached `$dev` does NOT call `uci commit` or `network reload`; detaching when absent does NOT call `uci commit firewall`.
    - Test `fm350-usb-compat`: empty USB3 slot with `usb2_compat=1` does NOT disable `usb2-port1`; positive FM350 VID:PID DOES disable it; `usb2_compat=force` with empty slot DOES disable it while non-FM350 device is still protected.
  - **ucode & JS contract tests**:
    - Add `ucode` test executing `fm350.uc` (runs in Linux CI): verify `probe_host="-f1.1.1.1"` rejected, `sms_read` rejects `action="send"`/`"delete"` and allows `action="list"`, `toHexUpper(80)` returns `"0050"`.
    - Verify via Node/static checks: `diag.js` uses `sshfwd_fwd_port` and excludes USB mode `18`; `sms.js` uses `sum.summary.operator_name` and `sms_read` for read actions; `overview.js` guards `huntTimer` with `document.hidden` + cleanup and wraps neighbor table in scrollable container; `dial.js` defaults `cid` to `1` and renders Multi-WAN egress table + `v6_lan_relay` + `net_guard_probes`.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-fm350`
  - Expected: FAIL on new v1.5.0 assertions.

- [ ] **Step 3: Implement packaging, CI `ucode`, ACL, `fm350.uc`, shell scripts & LuCI JS/CSS upgrades**
  - Update `Makefile`, `.github/workflows/ci.yml` (add cached pinned `ucode` build to `package-contracts`), `etc/config/fm350`, `keep.d`, `acl.d`, `fm350.uc`, `zwrt-wan-failover`, `zwrt-usbnic`, `init.d/zwrt-multiwan`, `init.d/fm350-usb-compat`, `api.js`, `fm350.css`, and `overview.js`/`dial.js`/`sms.js`/`diag.js` per Spec §5.1.A & §5.1.C.

- [ ] **Step 4: Run all tests to verify GREEN and commit**
  - Run: `cargo test --locked -- --nocapture` (in `rust/`) AND `python3 -B -m unittest discover -s tests -v` (in repo root)
  - Expected: PASS (`OK`, 1 `ucode` test skipped locally until Linux CI).
  - Commit: `feat: harden ACL/fm350.uc, zero-jq debounced failover, UI fixes & Linux ucode CI (v1.5.0)`

---

### Task 3: `luci-app-zwrt-fancontrol` (`v1.4.0` → `v1.5.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/root/etc/config/zwrt_fancontrol`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/root/etc/init.d/zwrt-fancontrol`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/root/usr/share/ucode/zwrt_fan/core.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/root/usr/bin/zwrt-fand`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/root/usr/bin/zwrt-fanctl`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/root/usr/bin/airpi-fanctl`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/root/usr/share/rpcd/ucode/zwrt-fancontrol.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/airpi-gpio-fan/src/airpi-gpio-fan.c`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/tests/test_zwrt_fancontrol.py`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-fancontrol/tests/fancontrol-ui-test.js`

**Interfaces:**
- Consumes: `/tmp/zwrt-fm350-temp` and `/tmp/fm350.cache.status` (line 1 timestamp + JSON `.status.temperature.{peak,modem}`) from `zwrt-fm350`.
- Produces:
  - `/tmp/zwrt-fan/state.json` (consumed zero-fork by Task 4 `zwrt-dash`, with `fan.mode_effective` including `'override'`, `fan.duty`, `fan.pct`, `fan.rpm`, `thermal.peak_temp`).
  - `luci.zwrt_fancontrol` RPCs preserving `webhook_secret_set`, adding `webhook_url_set`, `webhook_url_masked`, `clear_webhook_url`, `clear_webhook_secret`, `pwm_invert`, `min_spin_duty`.

- [ ] **Step 1: Write failing tests in `tests/test_zwrt_fancontrol.py` and `tests/fancontrol-ui-test.js`**
  - Update version checks to `1.5.0` and add static ucode guards (`no /[^/]*\[[^\]]*\\[sdw]/`, `no .toUpperCase(`, etc.).
  - **RF-4 & RF-3 ucode/engine tests (`test_zwrt_fancontrol.py`)**:
    1. `crit_latched` stays `true` (duty `255`) when `crit_t == null` transiently, and only releases when `crit_t <= release_t`; `crit_guard` preempts active low-duty `selftest`.
    2. `need_kickstart` from `0` bypasses `ramp_step=16` downward clamp.
    3. `validate_temp_reading(-15.0)` is valid (`true`), `0.0` is rejected (`false`), `-45.0` is rejected (`false`).
    4. Duplicate `hwmon` (`hwmon2`/`hwmon3` both `nvme`) and `thermal_zone` (`tz0`/`tz1` both `acpitz`) produce distinct IDs while legacy unindexed `disabled_sensors` still matches.
    5. `read_modem_temp_live()` reads `/tmp/fm350.cache.status` (skipping timestamp line 1, parsing `.status.temperature.peak`) without forking `ubus`.
    6. `pwm_invert=1` writes `255 - duty` to hardware while keeping `fan.pct` semantic; `min_spin_duty=80` holds `0` when stopped and target `< 80`, clamps floor to `80` when spinning (`last_duty >= 80`) and target in `[48..79]`, and bypasses `manual`/`override`/`selftest`/`crit_guard`.
    7. Webhook uses `umask 077` `curl -K` (never token/URL in `argv`), async dispatch in `zwrt-fand`, recovery events `fan_overheat_resolved`/`fan_stall_resolved`, explicit error when Feishu `webhook_secret` is set without `openssl`, `build_status`/`export_config` mask `webhook_url` and preserve `webhook_secret_set`, `set_config` preserves empty URL/secret unless `clear_*` is passed.
    8. `init.d/zwrt-fancontrol` uses atomic `mv` for `cmd.seq` and handles `pwmchip` in `apply_stop_duty_all`; `airpi-gpio-fan.c` validates `cycle`/`period` via `kernel_param_ops` callbacks and guards `hrtimer_start` at `duty==0 || duty>=cycle`.
  - **RF-4 UI tests (`fancontrol-ui-test.js`)**:
    - Assert saving `night_max_duty=0` and `stop_duty=0` sends `0` (NOT `128`/`64`).
    - Assert `poll` skips when `document.hidden === true`, has `inFlight` lock, does not clobber focused inputs, `renderCurveEditor` does not wipe SVG mid-drag, `s.category === 'modem'` filter works, CSV export handler generates valid CSV, and `pwm_invert` / `min_spin_duty` / `webhook_url_masked` + clear checkboxes wire cleanly.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `node tests/fancontrol-ui-test.js luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.js` AND `python3 -B -m unittest discover -s tests -v` in `luci-app-zwrt-fancontrol`
  - Expected: FAIL on new v1.5.0 assertions.

- [ ] **Step 3: Implement backend, init, kernel driver & UI upgrades in `luci-app-zwrt-fancontrol`**
  - Update `Makefile` (`1.5.0`), `etc/config/zwrt_fancontrol`, `init.d/zwrt-fancontrol`, `core.uc`, `zwrt-fand`, `zwrt-fanctl`, `airpi-fanctl`, `zwrt-fancontrol.uc`, `overview.js`, and `airpi-gpio-fan.c` per Spec §5.2.

- [ ] **Step 4: Run all tests to verify GREEN and commit**
  - Run: `node --check luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.js && node tests/fancontrol-ui-test.js luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.js && python3 -B -m unittest discover -s tests -v`
  - Expected: PASS (`OK`, `ucode` tests run in Linux CI).
  - Commit: `feat: harden thermal safety, async curl-K webhooks, pwm_invert/min_spin_duty & zero-clobber UI (v1.5.0)`

---

### Task 4: `luci-app-zwrt-dash` (`v2.7.0` → `v2.8.0`)

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/Makefile`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/root/usr/bin/zwrt-ledsched`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/root/usr/share/rpcd/ucode/zwrt-dash.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.css`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/model.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/drawer.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/clients.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/topology.js`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Consumes:
  - `/tmp/zwrt-fan/state.json` from Task 3 (`fan.mode_effective`, `fan.duty`, `fan.pct`, `fan.rpm`).
  - `/tmp/fm350.cache.status`, `luci.fm350.dial`, and route `admin/modem/fm350/overview` from Tasks 1–2.
  - Wave 2 artifacts: `/tmp/zwrt-fix-cache.json` (`critical_count`, `pending_count`), `/tmp/zwrt-ota-check.json` (`update`, `latest`), `/etc/config/zwrt_wizard` (`completed`, `role`, route `admin/system/zwrt-wizard`), and `admin/network/zwrt-behav`.
- Produces:
  - `luci.zwrt_dash.summary` (and `luci.ap3000m_dash.summary`) extended with `wizard: { installed, completed, role }`, `ota.latest`, `wan6: { up, proto, ip6, prefix, dns6 }`, and per-client `ipv6: [...]` + IPv6-inclusive `conns`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-dash/tests/test_dash.py`**
  - Update version to `2.8.0`; assert `Makefile` includes `+ucode-mod-fs +ucode-mod-uci +ucode-mod-ubus` and `prerm`; assert ZERO `backdrop-filter` in `overview.css`; add static `ucode` guards & POSIX `sed` check (no `\\\?` or `\\\+` in bare `sed`).
  - **RF-5 `zwrt-ledsched` tests**:
    - Mock `/etc/init.d/led` -> verify `apply_restore` invokes `/etc/init.d/led restart` to recover `netdev` LED attributes.
    - Verify `sync_cron` does NOT change `/etc/crontabs/root` mtime/inode when unchanged (`cmp -s` guard), and `do_apply` skips redundant sysfs writes when state is already `dark`.
  - **RF-5 Frontend Node tests**:
    - Verify `drawer.js` renders Kick Client button using `c.ifname` (NOT `c.iface`), links 5G drawer to `admin/modem/fm350/overview`, renders `zwrt-behav` rate-limit jump (`admin/network/zwrt-behav`) when `capabilities.behav` is true, and renders client `ipv6` addresses.
    - Verify `overview.js` renders FM350 Quick Eco pill using `fm.available`/`fm.active`, renders `ota.firmware_update` + `ota.latest` in Mid-Right Eco Card, renders Setup Wizard CTA (`admin/system/zwrt-wizard`) when `wizard.installed && !wizard.completed`, validates Chinese SSID by UTF-8 byte length (`<= 32`), has `inFlight` lock & `lanesBusy` hover pause, and cleans up global listeners.
    - Verify `model.js` `evaluateHealth()` escalates `data.fix.critical_count > 0` to `attention` status.
  - **RF-5 `ucode` tests (run in Linux CI)**:
    - Verify `uplink_action` 5G redial calls `luci.fm350 dial` (NOT `reconnect`), `ubusCall` fallback forwards JSON `params`, `ip_check` `uclient-fetch` passes `-4`, zero-fork `/tmp/zwrt-fan/state.json` maps `override` to `'临时覆写'`, `wan6` + `ip -6 neigh` + IPv6 conntrack attribution + ARP-only static hosts work, `wizard` + `ota.latest` populate, and `block_client` writes `src='lan'` + `dest='wan'` + non-`lan` egress zones (never omitting `dest`, deleting all `zd_blk_<mac>*` on unblock) + invokes `conntrack -D` best-effort.

- [ ] **Step 2: Run tests to verify RED**
  - Run: `python3 -B -m unittest discover -s tests -p "test_*.py" -v` in `luci-app-zwrt-dash`
  - Expected: FAIL on new v2.8.0 assertions.

- [ ] **Step 3: Implement backend, `zwrt-ledsched`, Makefile, CSS & JS upgrades in `luci-app-zwrt-dash`**
  - Update `Makefile`, `zwrt-ledsched`, `zwrt-dash.uc`, `overview.js`, `overview.css`, `model.js`, `drawer.js`, `clients.js`, `topology.js` per Spec §5.3.

- [ ] **Step 4: Run tests to verify GREEN and commit**
  - Run: `python3 -B -m unittest discover -s tests -p "test_*.py" -v` in `luci-app-zwrt-dash`
  - Expected: PASS (`OK`, `ucode` tests run in Linux CI).
  - Commit: `feat: fix P0 live UI/5G/ledsched bugs, add Wave 2 cohesion, IPv6 attribution & clean CSS (v2.8.0)`

---

### Task 5: Wave 3 Cross-Repo Final Review, Linux `ucode` + `aarch64-musl` CI, Releases & `OpenWRT-CI` Lock Sync

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/packages.lock.json`
- Commit: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-27-zwrt-community-polish-wave3-design.md`
- Commit: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/plans/2026-12-27-zwrt-community-polish-wave3.md`

**Interfaces:**
- Consumes: Clean green commits on `luci-app-zwrt-fm350`, `luci-app-zwrt-fancontrol`, `luci-app-zwrt-dash`.
- Produces: 3 GitHub Releases (`v1.5.0`, `v1.5.0`, `v2.8.0`), green Linux `ucode` + `aarch64-musl` CI across all 3 repos, updated `OpenWRT-CI/Profiles/packages.lock.json`, and green `BUILD-CHECKS.yml`.

- [ ] **Step 1: Dispatch one fresh `pro` cross-repo Final Code Reviewer**
  - Generate unified Wave 3 diff package across all 3 repos; review against Wave 3 Spec + all 5 Review Focus items; fix all Critical & Important findings in ONE RED→GREEN pass; record all Rulings and Deferred Minors in ledger.

- [ ] **Step 2: Push all 3 repos & verify GitHub Actions CI 100% green**
  - Push `main` on all 3 repos; watch `zwrt-fm350` (`rust-test` + `rust-aarch64-build` + Linux `ucode` `package-contracts`), `zwrt-fancontrol` (Linux `ucode`), and `zwrt-dash` (Linux `ucode`) until 100% `success`.

- [ ] **Step 3: Tag & publish 3 Wave 3 GitHub Releases**
  - Annotated tags + `gh release create`: `luci-app-zwrt-fm350 v1.5.0`, `luci-app-zwrt-fancontrol v1.5.0`, `luci-app-zwrt-dash v2.8.0`.

- [ ] **Step 4: Sync `OpenWRT-CI/Profiles/packages.lock.json`, archive Wave 3 spec/plan & verify `BUILD-CHECKS.yml` green**
  - Update the 3 exact 40-char SHAs in `OpenWRT-CI/Profiles/packages.lock.json`, commit + push `OpenWRT-CI`, watch `BUILD-CHECKS.yml` pass 100% green, delete scratch ledger, verify all 4 repos clean, and deliver exhaustive Wave 3 report (including Rulings & Deferred Minors).
