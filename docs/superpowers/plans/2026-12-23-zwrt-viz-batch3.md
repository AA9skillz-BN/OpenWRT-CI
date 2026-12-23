# ZWRT 全系统可视化升级 — 第 3 批（Store / Fix / AI / Wizard）实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (chosen Native inline TDD + final fresh-context whole-branch reviewer across all 4 repos) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver `v1.1.0` pure-SVG visualizations and lightweight zero-daemon backend telemetry across `luci-app-zwrt-store`, `luci-app-zwrt-fix`, `luci-app-zwrt-ai`, and `luci-app-zwrt-wizard`, then verify real `ucode` GitHub Actions CI, publish `v1.1.0` releases, and sync `OpenWRT-CI/Profiles/packages.lock.json`.

**Architecture:** Self-contained pure native SVG renderers + pure testable layout/scoring/state-machine functions inside each plugin's existing JS/CSS files (zero new Makefile install paths, zero third-party chart libraries, zero cross-package runtime coupling), backed by minimal read-only / tmpfs-only telemetry extensions in existing POSIX `sh` / `ucode` backends.

**Tech Stack:** OpenWrt `ucode`, POSIX `sh` + `jq`, LuCI JS (`view`/`baseclass`/`rpc`/`ui`), native inline SVG, CSS custom properties, Python `unittest` + Node.js (`v26`) harness + GNU `make` install harness.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-23-zwrt-viz-batch3-design.md`

## Global Constraints

- Pure native SVG + LuCI JS + `ucode` + POSIX `sh`; zero ECharts / Chart.js / D3 / jQuery / Python; zero resident daemons; zero Flash history/polling writes.
- Zero new Makefile install file paths across all 4 repos; `PKG_VERSION:=1.1.0`; `PKGARCH:=all`; no `$$f` in Makefiles.
- `.uc` files forbid `/\x00/` and PCRE `(?:`, guard `fp.read('line')` with `&& length(line) > 0`, guard `json()` types with `type(x) == 'object'`/`'array'`, guard `int()` with `n == n`, and check `type(c.foreach) == 'function'` before invoking `foreach`.
- POSIX `sh` scripts pass `sh -n`; background children close FD 9 (`9>&-`) so `flock` is never leaked.
- `luci-app-zwrt-fix/htdocs/luci-static/resources/view/zwrt-fix/overview.css` must NEVER contain `--zwrt-` or `rgba(255, 255, 255`.
- All 4 repos' CSS must suppress animations under BOTH `@media (prefers-reduced-motion: reduce)` and `html[data-aurora-motion="off"]`, and support light/dark themes (`:root[data-theme="dark"]`, `html.dark`).
- Non-color redundant encoding for warning/danger/guard/disabled states; `tabindex="0" role="button"` elements wire both `click` and `keydown` (`Enter`/` `); external strings escaped via `escHtml`; CJK labels in SVG boxes wrapped in nested `<svg overflow="hidden">`.
- Zero PII leakage in `zwrt-ai` snapshot (no WAN/LAN/DNS/gateway IPs, MACs, IMEI, IMSI, ICCID, API keys) and zero password display in `zwrt-wizard` topology.
- Never touch live router `192.168.88.1`.

## Review Focus

1. **`zwrt-store` extreme storage math & SVG XSS**: `total_kb === 0`, `hot_backup_kb > used_kb`, `min_free_kb > total_kb`, and HTML metacharacters in `operation.message`/`current_name` must never yield `NaN`, negative widths, clipped marker labels, or unescaped markup (pinned in Task 1).
2. **`zwrt-fix` real async watchdog PID, startup race, reboot precedence & mid-watch undo**: async `sh "$0" watch "$id" &` pre-seeds real child PID so `kill -0` succeeds and immediate `status` sees `probing`; subsequent `reboot_required` patch clears old `WATCH_STATE_FILE` so `pending_reboot` wins; mid-watch manual undo stops watchdog without overwriting state (pinned in Task 2).
3. **`zwrt-ai` empty/failed RPC snapshot, zero-PII enforcement & loopback DNS stub**: `computeHealthScores({})` returns 6 `'na'` axes and `overall === null`; `/etc/resolv.conf` containing only `127.0.0.1` / `::1` reports `upstream_count: 0`; snapshot JSON never leaks DNS/gateway/WAN IPs, MACs, IMEI, or IMSI (pinned in Task 3).
4. **`zwrt-wizard` live partial-edit IPv4, zero-Wi-Fi soft-router, >3 SSIDs overflow & zero password leak**: incomplete `lan_ip` (`192.168.1.`) sets `lanIpValid: false` gracefully; `wifi: []` renders LAN-only downlink cleanly; `>3` APs fold into `+N 个无线接口`; root/PPPoE/Wi-Fi passwords never appear in rendered SVG (pinned in Task 4).
5. **Cross-repo dark-mode, reduced-motion & a11y contracts**: `zwrt-fix` CSS token/alpha regression guard, dual motion suppression (`prefers-reduced-motion: reduce` + `html[data-aurora-motion="off"]`), keyboard `Enter`/`Space` on interactive SVG nodes, and nested `<svg overflow="hidden">` CJK clipping (pinned across Tasks 1–4).

---

### Task 1: `luci-app-zwrt-store` (`v1.0.0` → `v1.1.0`) — Overlay Storage Anatomy Bar & 4-Stage Hot-Update Pipeline

**Files:**
- Modify: `luci-app-zwrt-store/Makefile` (`PKG_VERSION:=1.1.0`)
- Modify: `luci-app-zwrt-store/root/usr/sbin/zwrt-store` (`cmd_status` storage anatomy fields; `cmd_hot_apply` / `cmd_hot_apply_all` 4-stage `--track-op` & `partial`/`failed_stage` reporting)
- Modify: `luci-app-zwrt-store/htdocs/luci-static/resources/view/zwrt-store/overview.js` (`?v=1.1.0`, exported `escHtml`, `computeStorageAnatomy`, `renderStorageAnatomySvg`, `computeHotPipelineModel`, `renderHotPipelineSvg`, header bar + hot-tab pipeline + auto-resume polling)
- Modify: `luci-app-zwrt-store/htdocs/luci-static/resources/view/zwrt-store/overview.css` (anatomy bar, 4-stage SVG pipeline, dark mode, reduced-motion + `aurora-motion="off"`)
- Test: `luci-app-zwrt-store/tests/test_store.py`

**Interfaces:**
- Consumes: existing `luci.zwrt_store.status`, `hot_list`, `cache_clean` RPCs.
- Produces:
  - `zwrt-store status` JSON adds `version: "1.1.0"` and `storage: { total_kb, used_kb, free_kb, min_free_kb, hot_backup_kb, pkg_cache_kb, tmp_cache_kb }` (keeping top-level `free_kb`, `total_kb`, `min_free_kb` unchanged).
  - `zwrt-store hot-list` `operation` adds `stage`, `stage_index`, `failed_stage`, and `state: "partial"` (with `ok_count`, `fail_count`) on batch partial failure.
  - `overview.js` view prototype exports `escHtml`, `computeStorageAnatomy`, `renderStorageAnatomySvg`, `computeHotPipelineModel`, `renderHotPipelineSvg`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-store/tests/test_store.py`**
  - Update version contract check to `PKG_VERSION:=1.1.0` and add CSS assertions (`prefers-reduced-motion`, `data-aurora-motion="off"`).
  - Add backend engine test verifying:
    - `zwrt-store status` returns `version == "1.1.0"` and `storage` with `hot_backup_kb`, `pkg_cache_kb`, `tmp_cache_kb` (using mock env vars & real files in `${HOT_STATE_DIR}/backups` + `${UPLOAD_DIR}` ensuring `/tmp` uploads stay in `tmp_cache_kb` and NOT Overlay).
    - `hot-apply` failure at syntax check (`verify` stage) returns `stage == "verify"`; `hot-apply` success writes `stage == "reload", stage_index == 4`; `hot-apply-all` with 1 success + 1 failure writes `state == "partial"`, `failed_stage != ""`, `ok_count == 1`, `fail_count == 1`.
  - Add Node.js unit test loading `overview.js` and testing `computeStorageAnatomy` (healthy, below 15MB guard, `total_kb === 0`, `hot_backup_kb > used_kb`, `min_free_kb > total_kb`), `renderStorageAnatomySvg` (marker positioning + XSS escaping + `<pattern>` hatch), `computeHotPipelineModel` (`null`, `running`, `completed`, `partial`, `failed`, `rollback`), and `renderHotPipelineSvg` (XSS-safe `<svg overflow="hidden">` + non-color icons `✓`/`✕`/`!`).
- [ ] **Step 2: Run test to verify RED**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-store`
  - Expected: FAIL on `1.1.0`, missing `storage` object, missing `stage`/`partial`, and missing JS exports.
- [ ] **Step 3: Implement backend + frontend + CSS + Makefile changes**
  - Update `root/usr/sbin/zwrt-store`, `overview.js`, `overview.css`, `Makefile`.
- [ ] **Step 4: Run full suite to verify GREEN**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-store`
  - Expected: All tests PASS (0 failures, 0 errors; only `test_ucode_rpcd_contract` skipped if local `ucode` absent).
- [ ] **Step 5: Commit Task 1**
  - Commit cleanly on `luci-app-zwrt-store` with message `feat: add Overlay storage anatomy bar and 4-stage hot-update pipeline (v1.1.0)`.

---

### Task 2: `luci-app-zwrt-fix` (`v1.0.0` → `v1.1.0`) — 90s Watchdog Live Pulse Ring & Service Health Topology Cards

**Files:**
- Modify: `luci-app-zwrt-fix/Makefile` (`PKG_VERSION:=1.1.0`)
- Modify: `luci-app-zwrt-fix/root/usr/sbin/zwrt-fix` (`WATCH_STATE_FILE`, `write_watch_state`, async `sh "$0" watch "$id" &` + pre-seed, mid-watch undo abort, `cmd_status` `watchdog` priority & zombie guard)
- Modify: `luci-app-zwrt-fix/htdocs/luci-static/resources/view/zwrt-fix/overview.js` (`?v=1.1.0`, exported `escHtml`, `computeWatchdogViewModel`, `renderWatchdogRingSvg`, `computeServiceTopology`, `renderServiceTopologySvg`, live 3s watch polling, Patches watchdog card, Heal 3-tier topology cards)
- Modify: `luci-app-zwrt-fix/htdocs/luci-static/resources/view/zwrt-fix/overview.css` (pulse ring, probe stepper, 3-tier topology SVG & cards, reduced-motion + `aurora-motion="off"`, ZERO `--zwrt-`, ZERO `rgba(255, 255, 255`)
- Test: `luci-app-zwrt-fix/tests/test_fix.py`

**Interfaces:**
- Consumes: existing `luci.zwrt_fix.status`, `service_audit`, `apply`, `undo`, `service_restart` RPCs.
- Produces:
  - `zwrt-fix status` JSON adds `version: "1.1.0"` and `watchdog: { state, id, step, max_steps, ok_streak, ok_target, fail_streak, fail_limit, window_sec, elapsed_sec, server_now, message }`.
  - `overview.js` view prototype exports `escHtml`, `computeWatchdogViewModel`, `renderWatchdogRingSvg`, `computeServiceTopology`, `renderServiceTopologySvg`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-fix/tests/test_fix.py`**
  - Update version contract to `PKG_VERSION:=1.1.0` and assert CSS has `prefers-reduced-motion` & `data-aurora-motion="off"` while preserving zero `--zwrt-` and zero `rgba(255, 255, 255`.
  - Add backend engine test covering:
    - Standby `watchdog` state in fresh `status`;
    - Sync `apply` → `status` shows `watchdog.state == "verified"`, `ok_streak == 2`;
    - Failing health probe → `status` shows `watchdog.state == "rolled_back"`, `fail_streak == 3` (preserved after watchdog rollback);
    - Subsequent `reboot_required: true` patch clears old `WATCH_STATE_FILE` and `status` returns `watchdog.state == "pending_reboot"`;
    - Real async `ZWRT_FIX_WATCH_SYNC=0` + `ZWRT_FIX_WATCH_INTERVAL=1` apply immediately pre-seeds `watchdog.state == "probing"` with a real running child PID (differs from parent) and manual `undo` mid-watch removes `WATCH_STATE_FILE` without watchdog overwriting it;
    - Stale `probing` state with `updated_at` > 180s old degrades to `timeout`.
  - Add Node.js unit test loading `overview.js` and testing `computeWatchdogViewModel`, `renderWatchdogRingSvg` (all 6 states + XSS escaping), `computeServiceTopology` (3 tiers + unknown service fallback + `oneshot` semantics), and `renderServiceTopologySvg` (`<svg overflow="hidden">`).
- [ ] **Step 2: Run test to verify RED**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-fix`
  - Expected: FAIL on `1.1.0`, missing `watchdog` field, and missing JS exports.
- [ ] **Step 3: Implement backend + frontend + CSS + Makefile changes**
  - Update `root/usr/sbin/zwrt-fix`, `overview.js`, `overview.css`, `Makefile`.
- [ ] **Step 4: Run full suite to verify GREEN**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-fix`
  - Expected: All tests PASS (0 failures, 0 errors).
- [ ] **Step 5: Commit Task 2**
  - Commit cleanly on `luci-app-zwrt-fix` with message `feat: add 90s LuCI watchdog pulse ring and service health topology cards (v1.1.0)`.

---

### Task 3: `luci-app-zwrt-ai` (`v1.0.0` → `v1.1.0`) — 6-Axis Local Health Radar & Bullet Score Bars

**Files:**
- Modify: `luci-app-zwrt-ai/Makefile` (`PKG_VERSION:=1.1.0`)
- Modify: `luci-app-zwrt-ai/root/usr/share/rpcd/ucode/zwrt-ai.uc` (`version: '1.1.0'`, zero-PII `wan`, `dns`, `firewall`, `storage` snapshot extensions with `probed` flags, loopback DNS exclusion, `synflood_protect` priority, `type(c.foreach) == 'function'` guard)
- Modify: `luci-app-zwrt-ai/htdocs/luci-static/resources/zwrt-ai/drawer.js` (`?v=1.1.0`, exported `escHtml`, `computeHealthScores`, `renderHealthRadarSvg`, `renderHealthPanel`, live pre-LLM health card inside drawer)
- Modify: `luci-app-zwrt-ai/htdocs/luci-static/resources/view/zwrt-ai/overview.js` (`?v=1.1.0`, full-width 6-axis radar + bullet score card using `aiDrawer.renderHealthPanel`)
- Modify: `luci-app-zwrt-ai/htdocs/luci-static/resources/zwrt-ai/ai.css` (radar + bullet styles for full page & compact drawer, dark mode, reduced-motion + `aurora-motion="off"`)
- Test: `luci-app-zwrt-ai/tests/test_ai.py`

**Interfaces:**
- Consumes: existing `luci.zwrt_ai.snapshot` and `get_config` RPCs; `overview.js` consumes `aiDrawer.computeHealthScores` and `aiDrawer.renderHealthPanel`.
- Produces:
  - `zwrt-ai.uc` `snapshot` adds zero-PII `wan`, `dns`, `firewall`, `storage` objects; `get_config.version` becomes `"1.1.0"`.
  - `drawer.js` `baseclass` exports `escHtml`, `computeHealthScores(snap)`, `renderHealthRadarSvg(model, opts)`, `renderHealthPanel(snap, opts)`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-ai/tests/test_ai.py`**
  - Update version contract to `PKG_VERSION:=1.1.0`, verify CSS motion suppression & dark rules, verify `.uc` static contracts (`synflood_protect`, `127.0.0.1` loopback filter, `type(c.foreach) == 'function'`).
  - Expand `test_ucode_rpcd_secret_masking_sanitized_snapshot_and_chat` with mock `/proc/net/route`, `/sys/class/net/eth1/operstate`, `/tmp/resolv.conf.d/resolv.conf.auto` (containing real DNS IPs + loopback `127.0.0.1` to prove IPs are NEVER leaked and loopback is excluded), `/var/run/dnsmasq/dnsmasq.pid`, `/tmp/mock-overlay-df`, and `firewall/defaults` (`synflood_protect: '1'`), asserting all 4 new objects AND asserting zero DNS/gateway IP leakage!
  - Add Node.js unit test loading `drawer.js` and testing `computeHealthScores` across:
    - Full healthy 5G + BBR + `mediatek_hnat` + `fullcone: '2'` snapshot (`overall >= 95`, all 6 `'ok'`);
    - Empty `{}` / RPC failure snapshot (all 6 axes `'na'`, `overall === null`);
    - Degraded cases (low SINR/RSRP, dnsmasq stopped / 0 upstream, `fw4_present: false`, `syn_flood: false`, `fastpath: 'disabled'`, high CPU temp 82°C, Overlay `free_kb = 12000` + `used_pct = 88` verifying mutually-exclusive Overlay penalty = `-35` → `65`, NOT double-penalized to `45`);
    - `renderHealthRadarSvg` (`tabindex="0" role="button"`, no `NaN` when axes are `'na'`, XSS escaping, CJK safe coordinates);
    - `renderHealthPanel` (full + compact modes, keyboard `Enter`/`Space` on radar vertices invokes `onAskAxis`).
- [ ] **Step 2: Run test to verify RED**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-ai`
  - Expected: FAIL on `1.1.0`, missing `.uc` snapshot fields/contracts, and missing `drawer.js` exports.
- [ ] **Step 3: Implement backend + frontend + CSS + Makefile changes**
  - Update `root/usr/share/rpcd/ucode/zwrt-ai.uc`, `drawer.js`, `overview.js`, `ai.css`, `Makefile`.
- [ ] **Step 4: Run full suite to verify GREEN**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-ai`
  - Expected: All tests PASS (0 failures, 0 errors; `test_ucode_*` skipped only if local `ucode` absent).
- [ ] **Step 5: Commit Task 3**
  - Commit cleanly on `luci-app-zwrt-ai` with message `feat: add 6-axis local health radar and bullet score bars (v1.1.0)`.

---

### Task 4: `luci-app-zwrt-wizard` (`v1.0.0` → `v1.1.0`) — 6-Step SVG Progress Rail & Live Network Topology Preview Card

**Files:**
- Modify: `luci-app-zwrt-wizard/Makefile` (`PKG_VERSION:=1.1.0`)
- Modify: `luci-app-zwrt-wizard/root/usr/share/rpcd/ucode/zwrt-wizard.uc` (`version: '1.1.0'`)
- Modify: `luci-app-zwrt-wizard/htdocs/luci-static/resources/zwrt-wizard/modal.js` (`?v=1.1.0`, exported `escHtml`, `buildStepRailSvg`, `computeTopologyModel`, `renderTopologySvg`, SVG connector rail, zero-focus-loss live topology card in modal)
- Modify: `luci-app-zwrt-wizard/htdocs/luci-static/resources/view/zwrt-wizard/launcher.js` (`?v=1.1.0`, read-only topology preview card)
- Modify: `luci-app-zwrt-wizard/htdocs/luci-static/resources/zwrt-wizard/wizard.css` (SVG rail connector + mobile progress fallback, live topology card, dark mode, reduced-motion + `aurora-motion="off"`)
- Test: `luci-app-zwrt-wizard/tests/test_wizard.py`

**Interfaces:**
- Consumes: existing `luci.zwrt_wizard.status` RPC; `launcher.js` consumes `wizModal.computeTopologyModel` and `wizModal.renderTopologySvg`.
- Produces:
  - `zwrt-wizard.uc` `status.version` becomes `"1.1.0"`.
  - `modal.js` `baseclass` exports `escHtml`, `buildStepRailSvg(stepIdx, totalSteps)`, `computeTopologyModel(orig, draft)`, `renderTopologySvg(model)`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-wizard/tests/test_wizard.py`**
  - Update version contract to `PKG_VERSION:=1.1.0` and assert CSS motion suppression + `launcher.js` topology integration.
  - Add Node.js unit test loading `modal.js` and testing:
    - `buildStepRailSvg(0..5, 6)` (exact completed checkmarks, active halo, valid SVG markup);
    - `computeTopologyModel(orig, null)` (read-only overview, zero changed flags, no password fields);
    - `computeTopologyModel(orig, draft)` with modified hostname, PPPoE + secret password, 5G custom APN, modified SSID + secret Wi-Fi key + disabled AP + hidden AP, invalid partial `lan_ip: '192.168.1.'`, verifying `changed` flags, `lanIpValid === false`, `keyChanged === true`, and zero password leakage in `renderTopologySvg(model)`;
    - Zero-Wi-Fi soft-router (`wifi: []`) renders cleanly with LAN-only downlink;
    - `>3` Wi-Fi APs folds remainder into `+N 个无线接口`;
    - XSS-laden hostname/SSID escaped cleanly inside `<svg overflow="hidden">`.
- [ ] **Step 2: Run test to verify RED**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-wizard`
  - Expected: FAIL on `1.1.0`, missing `launcher.js` topology call, and missing `modal.js` exports.
- [ ] **Step 3: Implement backend version bump + frontend + CSS + Makefile changes**
  - Update `zwrt-wizard.uc`, `modal.js`, `launcher.js`, `wizard.css`, `Makefile`.
- [ ] **Step 4: Run full suite to verify GREEN**
  - Run: `python3 -m unittest discover -s tests -v` in `luci-app-zwrt-wizard`
  - Expected: All tests PASS (0 failures, 0 errors).
- [ ] **Step 5: Commit Task 4**
  - Commit cleanly on `luci-app-zwrt-wizard` with message `feat: add 6-step SVG connector rail and live network topology preview (v1.1.0)`.

---

### Task 5: Fresh-Context Cross-Repo Final Code Review, Release `v1.1.0` & `OpenWRT-CI` Lock Sync

- [ ] **Step 1: Generate unified cross-repo review package (`git diff` across all 4 repos) & dispatch fresh-context `research` Final Code Reviewer (`code-reviewer.md`)** with all 5 Review Focus items + ledger rulings.
- [ ] **Step 2: Re-grade findings; fix all Critical/Important issues in ONE RED→GREEN TDD pass; record Rulings & Deferred Minors in ledger.**
- [ ] **Step 3: Push all 4 repos to `origin main`, watch all 4 real `ucode` GitHub Actions CI runs pass green, then tag & publish `v1.1.0` GitHub Releases on all 4 repos.**
- [ ] **Step 4: Update `OpenWRT-CI/Profiles/packages.lock.json` (`zwrt-store`, `zwrt-fix`, `zwrt-ai`, `zwrt-wizard` refs & tarball SHA-256), commit with Batch 3 spec + plan docs, push `OpenWRT-CI`, and verify `BUILD-CHECKS.yml` passes both jobs green.**
- [ ] **Step 5: Clean temporary scratch files and deliver exhaustive final report (with Rulings & Deferred Minors).**
