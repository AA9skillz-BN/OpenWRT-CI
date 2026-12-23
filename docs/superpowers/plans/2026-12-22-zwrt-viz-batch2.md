# ZWRT 全系统可视化升级 — 第 2 批（PBR / Behav / Files `v1.1.0`）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (Native inline execution selected) + superpowers:test-driven-development + superpowers:verification-before-completion. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Batch 2 of the ZWRT visualization roadmap — interactive Multi-Uplink SVG Sankey & Trace path highlight in `luci-app-zwrt-pbr v1.1.0`, interactive 24h Cross-Midnight Gantt Timeline + HTB Rate Bars & Quota SVG Rings in `luci-app-zwrt-behav v1.1.0`, and pure-ucode sandboxed `du` RPC + interactive Squarified SVG Space Treemap & Streaming Upload Rate Sparkline in `luci-app-zwrt-files v1.1.0`, verified by fresh-context code review, real `ucode` CI, `v1.1.0` releases, and `OpenWRT-CI/Profiles/packages.lock.json` sync.

**Architecture:** Approach A — self-contained pure native SVG visualizations inside each plugin repo using `--zw-*` tokens, zero third-party chart libraries, zero resident daemons, and zero new installed OpenWrt file paths in Batch 2. `root/usr/sbin/zwrt-pbr` firewall datapath stays untouched; `zwrt-files.uc` adds a zero-fork `lstat`-based bounded `du` RPC; `zwrt-behav.uc` adds zero-fork `localtime()` `server_time`.

**Tech Stack:** OpenWrt `ucode` rpcd modules, LuCI JS (`view`, `rpc`, `ui`), pure inline SVG, CSS custom properties (ZWRT light/dark + Aurora `html.dark` + Bootstrap fallback), Python `unittest` + Node.js + real `ucode` CI.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-22-zwrt-viz-batch2-design.md`

## Global Constraints

- Pure native SVG + LuCI JS + `ucode` + POSIX `sh`: zero third-party chart libs, zero Python on router, zero resident daemons, zero new Makefile install paths in Batch 2.
- Packaging & `ucode` safety: `PKGARCH:=all`, zero `$$f` in Makefiles, zero `/\x00/` and zero PCRE `(?:` in `.uc` files, stop `fp.read('line')` loops on `length(line) > 0` if used.
- Versioning: bump `luci-app-zwrt-pbr`, `luci-app-zwrt-behav`, and `luci-app-zwrt-files` from `1.0.0` to `1.1.0` (`Makefile`, rpcd `version`, CSS `?v=1.1.0`).
- Visual & Accessibility: consume `--zw-*` tokens + `:root[data-theme="dark"]` & `html.dark`; non-color redundant cues (dashed fallback/drop ribbons, diagonal-hatched schedule blocks, type badges); `tabindex="0"`, `role="button"`, `aria-label`, Enter/Space handlers; suppress animations/transitions under BOTH `@media (prefers-reduced-motion: reduce)` AND `html[data-aurora-motion="off"]`; `font-variant-numeric: tabular-nums`; uniform card interior padding and mobile `<= 620px` overflow safety; escape all untrusted strings via `escHtml` / `textContent`.
- Never touch live router `192.168.88.1`.

## Review Focus

- **PBR multi-rule / zero-counter / malformed nft JSON:** If `nft -j` returns empty output, non-JSON error text, or >7 enabled rules (triggering overflow aggregation), `zwrt-pbr.uc` MUST return `hits_packets: 0, hits_bytes: 0` without throwing and `computeSankeyLayout` MUST aggregate overflow rules cleanly and still highlight the overflow node when a Trace matches an overflowed rule (pinned in Task 1).
- **Behav cross-midnight + 24th-hour clamp + off-day visibility:** Clicking the final open hour of a 23-hour schedule (`23:00–22:00`) MUST NOT emit `start == end` (which `zwrt-behav` treats as inactive); it MUST return `clamped_24h: true` while keeping the 23h window intact and showing a visible toast; cross-midnight schedules (`23:00–07:00`) MUST render hours `23,0..6` blocked and respect router `server_time.dow` (pinned in Task 2).
- **Files symlink loop & `/mnt` cross-mountpoint direct children:** A symlink inside `/mnt` pointing to `/etc/passwd` or back to `/mnt` MUST NOT be followed (`lstat` only) and MUST NOT leak bytes or loop infinitely; a direct child mountpoint like `/mnt/sda1` (`est.dev != baseDev`) MUST still be traversed using `childDev = est.dev` and marked `is_mount: true` (pinned in Task 3).
- **XSS breakout in SVG labels / tooltips across all 3 plugins:** Malicious rule names (`<img src=x onerror=alert(1)>`), device names, or filenames (`" onclick="x`) MUST be HTML-escaped inside SVG Sankey labels/HUD, Gantt `aria-label`/titles, and Treemap tiles/HUD (pinned in Tasks 1, 2, 3).
- **Zero-entry / zero-byte / division-by-zero empty states:** 0 PBR rules, 0 managed Behav devices / `quota_mb == 0`, and 0-byte empty directories or 0-sample upload sparklines MUST render clean empty states with zero `NaN` coordinates (pinned in Tasks 1, 2, 3).

---

### Task 1: `luci-app-zwrt-pbr v1.1.0` — nftables Hit Counters, Interactive SVG Sankey & Trace Highlight

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/Makefile:9-12`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/root/usr/share/rpcd/ucode/zwrt-pbr.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/htdocs/luci-static/resources/view/zwrt-pbr/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/htdocs/luci-static/resources/view/zwrt-pbr/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-pbr/tests/test_pbr.py`

**Interfaces:**
- Consumes: `table inet zwrt_pbr` existing inline counters with `comment "pbr:<sec>"` (without modifying `root/usr/sbin/zwrt-pbr`).
- Produces:
  - `luci.zwrt_pbr.state`: `version: '1.1.0'`, `rules[].hits_packets` (int), `rules[].hits_bytes` (int).
  - View helpers on `overview.js`: `escHtml(s)`, `fmtBytes(n)`, `computeSankeyLayout(uplinks, rules, globalCfg, traceResult)`.

- [ ] **Step 1: Write failing tests in `tests/test_pbr.py`**
  - Update `PKG_VERSION:=1.1.0`, assert `?v=1.1.0`, `zp-sankey`, `prefers-reduced-motion`, `html[data-aurora-motion="off"]`.
  - In `test_ucode_rpcd_state_save_and_trace_engine`, write `/tmp/mock-nft-json` with counters for `pbr:r1` (`packets: 42, bytes: 3200`) and `pbr:r2` (`packets: 7, bytes: 420`) and assert `version == '1.1.0'`, `r1.hits_packets == 42`, `r1.hits_bytes == 3200`, `r2.hits_packets == 7`.
  - Add Node unit test `test_sankey_layout_and_xss_in_node` verifying `computeSankeyLayout` for: live hit log-weighting vs 0-hit preview mode, online target vs offline `fallback` (dashed amber → default) vs offline `strict` (dashed red → DROP), >7 rules overflow aggregation + Trace highlighting both normal rule, overflow rule, and unmatched default route, 0-rule empty layout with zero `NaN`, and XSS escaping in rendered SVG markup.
- [ ] **Step 2: Run `python3 -m unittest tests/test_pbr.py -v` to verify RED**
- [ ] **Step 3: Implement backend `readNftCounters`, frontend Sankey & Trace highlight, CSS, and `v1.1.0` bump**
- [ ] **Step 4: Run `python3 -m unittest tests/test_pbr.py -v` to verify GREEN**
- [ ] **Step 5: Commit Task 1**

---

### Task 2: `luci-app-zwrt-behav v1.1.0` — Router `server_time`, Interactive 24h Cross-Midnight Gantt, HTB Bars & Quota Rings

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/Makefile:9-12`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/root/usr/share/rpcd/ucode/zwrt-behav.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/htdocs/luci-static/resources/view/zwrt-behav/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/htdocs/luci-static/resources/view/zwrt-behav/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-behav/tests/test_behav.py`

**Interfaces:**
- Consumes: `localtime()` (or `ZWRT_BEHAV_MOCK_TIME=HH:MM:D`), existing `overview` device fields (`down_kbps`, `up_kbps`, `sched_*`, `quota_mb`, `used_bytes`) and `save_device`.
- Produces:
  - `luci.zwrt_behav.overview`: `version: '1.1.0'`, `server_time: { hhmm, hour, minute, dow }` (`dow` 1..7 ISO Mon..Sun).
  - View helpers on `overview.js`: `parseHHMM(s)`, `computeHourMask(start, end, enabled)`, `toggleScheduleHour(enabled, start, end, clickedHour)`, `buildQuotaRingSvg(usedBytes, quotaMb, period)`.

- [ ] **Step 1: Write failing tests in `tests/test_behav.py`**
  - Update `PKG_VERSION:=1.1.0`, assert `?v=1.1.0`, `.zb-gantt-panel`, `.zb-g-cell.is-block`, `.zb-qring`, `.zb-htb-bar`, `prefers-reduced-motion`, `html[data-aurora-motion="off"]`.
  - In `test_ucode_rpcd_endpoints`, pass `ZWRT_BEHAV_MOCK_TIME=01:30:1` and assert `version == '1.1.0'` and `server_time == {'hhmm': '01:30', 'hour': 1, 'minute': 30, 'dow': 1}`.
  - Add Node unit test `test_gantt_schedule_and_quota_ring_in_node` asserting `computeHourMask` (daytime, cross-midnight `23:00–07:00`, disabled, empty `00:00–00:00`), `toggleScheduleHour` (enable single hour from off, boundary expand/shrink across midnight, disable last hour, 24th-hour clamp `clamped_24h === true` keeping 23h window intact, middle-split & external bridge), and `buildQuotaRingSvg` (0%/50%/80%/100% tone classes, zero `NaN`).
- [ ] **Step 2: Run `python3 -m unittest tests/test_behav.py -v` to verify RED**
- [ ] **Step 3: Implement backend `readServerTime`, frontend 24h Gantt + draft save/undo + modal sync + HTB bars + Quota rings, CSS, and `v1.1.0` bump**
- [ ] **Step 4: Run `python3 -m unittest tests/test_behav.py -v` to verify GREEN**
- [ ] **Step 5: Commit Task 2**

---

### Task 3: `luci-app-zwrt-files v1.1.0` — Sandboxed `du` RPC, Squarified SVG Space Treemap & Streaming Upload Rate Sparkline

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/Makefile:9-12`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/root/usr/share/rpcd/acl.d/luci-app-zwrt-files.json`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/root/usr/share/rpcd/ucode/zwrt-files.uc`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/htdocs/luci-static/resources/view/zwrt-files/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/htdocs/luci-static/resources/view/zwrt-files/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-files/tests/test_files.py`

**Interfaces:**
- Consumes: `resolveSandboxed`, `lstat`, `lsdir`, existing `disks` / `roots` / `list`, `XMLHttpRequest.upload.onprogress`.
- Produces:
  - `luci.zwrt_files.roots`: `version: '1.1.0'`.
  - `luci.zwrt_files.du({ path })`: `{ ok, path, root, total_bytes, truncated, items: [{ name, path, type, bytes, children_count?, drillable, is_mount }] }` (ACL granted in `luci-app-zwrt-files` and `luci-app-zwrt-files-disk`).
  - View helpers on `overview.js`: `escHtml(s)`, `classifyFileCategory(item)`, `computeTreemapLayout(items, width, height)`, `buildUploadSparkline(samples, width, height)`.

- [ ] **Step 1: Write failing tests in `tests/test_files.py`**
  - Update `PKG_VERSION:=1.1.0`, assert `?v=1.1.0`, ACL `"du"` in both read groups, `.zf2-tm-card`, `.zf2-tm-tile`, `.zf2-up-spark`, `prefers-reduced-motion`, `html[data-aurora-motion="off"]`.
  - In `test_ucode_rpcd_sandbox_file_ops_and_ksmbd`, create nested files + a symlink to `/etc/passwd` + a self-pointing symlink inside `/mnt`, call `du('/etc')` (assert `outside_sandbox`) and `du('/mnt')` (assert `ok == True`, symlink not followed, recursive bytes accurate, descending order, `roots.version == '1.1.0'`).
  - Add Node unit test `test_treemap_and_upload_sparkline_in_node` asserting `computeTreemapLayout` (total tile area covers `width*height`, no `NaN`/negative bounds, category classification `dir`/`archive`/`media`/`text`/`other`, 0-byte empty list), `buildUploadSparkline` (0/1/multi-point bounds within `[2, height-2]`), and XSS escaping.
- [ ] **Step 2: Run `python3 -m unittest tests/test_files.py -v` to verify RED**
- [ ] **Step 3: Implement ACL `"du"`, pure-ucode bounded `du` RPC, frontend Squarified Treemap & Upload Rate Sparkline, CSS, and `v1.1.0` bump**
- [ ] **Step 4: Run `python3 -m unittest tests/test_files.py -v` to verify GREEN**
- [ ] **Step 5: Commit Task 3**

---

### Task 4: Final Fresh-Context Review, Real `ucode` CI, `v1.1.0` Releases & `OpenWRT-CI` Lock Sync

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/packages.lock.json`

- [ ] **Step 1: Generate clean combined diff bundle and dispatch fresh-context Final Code Reviewer across all 3 repos**
- [ ] **Step 2: Re-grade findings; execute ONE RED→GREEN TDD fix pass for any Critical/Important findings; ledger rulings & deferred Minors**
- [ ] **Step 3: Push all 3 repos to `origin main` and watch all 3 real `ucode` GitHub Actions CIs pass green**
- [ ] **Step 4: Tag & publish GitHub Releases `v1.1.0` for `luci-app-zwrt-pbr`, `luci-app-zwrt-behav`, and `luci-app-zwrt-files`**
- [ ] **Step 5: Sync `OpenWRT-CI/Profiles/packages.lock.json`, commit & push with Batch 2 spec/plan docs, and confirm `BUILD-CHECKS.yml` passes both jobs green**
