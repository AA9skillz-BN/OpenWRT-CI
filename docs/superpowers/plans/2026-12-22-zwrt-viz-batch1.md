# ZWRT 全系统可视化升级 — 第 1 批（Dashboard & Theme）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver Batch 1 of the ZWRT visualization roadmap — Wi-Fi Polar Signal Radar, 5-Minute Network Quality Heatmap Strip, Zero-Fork Conntrack Protocol Donut + Top 5 Active Clients Bar in `luci-app-zwrt-dash v2.7.0`, plus Sidebar Live Telemetry Mini Sparkline in `luci-theme-zwrt v2.7.0`, verified with real `ucode` CI and synced into `OpenWRT-CI/Profiles/packages.lock.json`.

**Architecture:** Approach A — self-contained pure native SVG visualizations inside each plugin repo using unified ZWRT CSS tokens (`--zw-*` / `--zd-*`), zero shared cross-package JS runtime, zero third-party chart libraries, zero resident daemons, and zero new installed OpenWrt file paths in Batch 1. Backend telemetry extends existing single-pass `/proc/net/nf_conntrack` and `/proc/stat` reads with zero extra forks; frontend history stays strictly in memory or bounded `sessionStorage`.

**Tech Stack:** OpenWrt `ucode` rpcd modules, LuCI JS (`baseclass`, `view`, `rpc`), pure inline SVG, CSS custom properties (ZWRT light/dark + Aurora dark + Bootstrap fallback), Python `unittest` + Node.js + real `ucode` runtime + `scripts/build_bundle.py`.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-22-zwrt-visualization-roadmap-and-batch1-design.md`

## Global Constraints

- Pure native SVG + LuCI JS + `ucode` + POSIX `sh`: zero third-party chart libraries (no ECharts / Chart.js / D3 / jQuery), zero Python on router, zero resident background daemons, zero Flash/SQLite/RRD history writes.
- Packaging hygiene: `PKGARCH:=all`, zero `$$f` shell loops in OpenWrt Makefiles, zero new installed file paths in Batch 1, zero `/\x00/` and zero PCRE `(?:` in any `.uc` file.
- Versioning: bump `luci-app-zwrt-dash` from `2.6.2` to `2.7.0` (`Makefile`, `zwrt-dash.uc`, `overview.js` `?v=2.7.0`); bump `luci-theme-zwrt` from `2.6.2` to `2.7.0` (`Makefile`, regenerate `zwrt.min.css` and `.gz` sidecars via `scripts/build_bundle.py`).
- Visual & Accessibility: consume `--zd-*` / `--zw-*` tokens for ZWRT light/dark & Aurora dark (`html.dark`) & Bootstrap fallback; never encode status by color alone (weak radar nodes use dashed warning rings, heatmap uses height/stripe/hollow-dashed distinctions + legend, interactive nodes carry `tabindex="0"`, `role="button"`, `aria-label`, Enter/Space triggers); suppress animations under `prefers-reduced-motion: reduce`, `html[data-aurora-motion="off"]`, and `.zd-page.is-lowpower`; use `font-variant-numeric: tabular-nums` for live readouts; escape all untrusted strings via `zfmt.escHtml` / `textContent`.
- Never touch live router `192.168.88.1`.

## Review Focus

- **Non-atomic `/proc` conntrack drift at low counts:** `nf_conntrack_count` may read `413` while `nf_conntrack` yields `412` lines; `renderConntrackInsights` MUST show the "基于前 8,000 条连接抽样" footnote ONLY when `sampled >= 8000 && count > sampled` (pinned in Task 3).
- **Uplink failover or counter reset error-delta underflow:** When primary uplink switches interfaces or kernel counters reset downward, `errDelta` in `model.js` MUST clamp to `0` and never produce negative numbers or false `warn`/`bad` heatmap cells (pinned in Task 2).
- **XSS / SVG markup breakout via device name or SSID:** Malicious strings like `<img src=x onerror=alert(1)>` or `" onclick="...` in client names/SSIDs MUST be escaped inside radar tooltips, `aria-label`, and Top 5 client bars (pinned in Task 3).
- **Unavailable or corrupted `sessionStorage` in `luci-theme-zwrt`:** Private browsing (`SecurityError`), quota errors, or malformed JSON / `NaN` entries in `zw-tel-hist-v1` MUST degrade silently to an in-memory buffer without breaking `#zw-telemetry` polling (pinned in Task 5).
- **Zero-Wi-Fi x86 / zero-client / zero-conntrack empty states:** On non-Wi-Fi routers (`radios: []`, `clients: []`, `conntrack.count: 0`), `overview.js` MUST hide the radar panel (`.is-single`), `renderConntrackInsights` MUST render the neutral empty ring without `NaN`, and `renderQualityHeatmap` MUST render cleanly with just 1 sample (pinned in Task 3 & Task 4).

---

### Task 1: `luci-app-zwrt-dash` Backend Zero-Fork Conntrack Protocol Bucketing & `v2.7.0` Bump

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/root/usr/share/rpcd/ucode/zwrt-dash.uc:1455-1480,1635-1645`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/Makefile:11-13`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Consumes: `/proc/net/nf_conntrack`, `/proc/sys/net/netfilter/nf_conntrack_count`, `/proc/sys/net/netfilter/nf_conntrack_max` (via existing `sp(...)` sysroot wrapper).
- Produces: `luci.zwrt_dash.summary` returns `version: '2.7.0'` and `conntrack: { count: int, max: int, sampled: int, protocols: { https: int, quic: int, dns: int, http: int, other: int } }`. Existing `clients[].conns` (`per_ip`) behavior remains unchanged.

- [ ] **Step 1: Write failing backend protocol-bucketing and version tests in `tests/test_dash.py`**

Update `test_dash.py`:
1. In `test_package_layout_makefile_menu_acl_and_assets`, update version check to `PKG_VERSION:=2.7.0`.
2. In `test_ucode_rpcd_multi_device_and_v2_endpoints`, expand mock `proc/net/nf_conntrack` to 7 diverse lines covering IPv4/IPv6 + original/reply tuples:
   - `ipv4 2 tcp 6 432000 ESTABLISHED src=192.168.10.50 dst=1.1.1.1 sport=51234 dport=443 src=1.1.1.1 dst=10.0.0.1 sport=443 dport=51234` (`https`)
   - `ipv6 10 udp 17 179 src=fd00::50 dst=2606:4700::1 sport=52000 dport=443 src=2606:4700::1 dst=fd00::50 sport=443 dport=52000` (`quic`)
   - `ipv4 2 udp 17 30 src=192.168.10.50 dst=223.5.5.5 sport=53000 dport=53 src=223.5.5.5 dst=10.0.0.1 sport=53 dport=53000` (`dns`)
   - `ipv4 2 tcp 6 120 ESTABLISHED src=192.168.10.60 dst=8.8.8.8 sport=41234 dport=853 src=8.8.8.8 dst=10.0.0.1 sport=853 dport=41234` (`dns` DoT)
   - `ipv4 2 tcp 6 120 ESTABLISHED src=192.168.10.60 dst=93.184.216.34 sport=41235 dport=80 src=93.184.216.34 dst=10.0.0.1 sport=80 dport=41235` (`http`)
   - `ipv4 2 tcp 6 120 ESTABLISHED src=192.168.10.60 dst=1.2.3.4 sport=41236 dport=22` (`other`)
   - `ipv4 2 icmp 1 29 src=192.168.10.50 dst=1.1.1.1 type=8 code=0 id=1234` (`other`, no `dport=`)
3. Assert:
   - `data["version"] == "2.7.0"`
   - `data["conntrack"]["sampled"] == 7`
   - `data["conntrack"]["protocols"] == {"https": 1, "quic": 1, "dns": 2, "http": 1, "other": 2}`
   - `by_mac["aa:bb:cc:dd:ee:01"]["conns"] == 3` and `by_mac["00:11:32:aa:bb:cc"]["conns"] == 3` (matching the 3 `192.168.10.50` and 3 `192.168.10.60` lines).

- [ ] **Step 2: Run `test_dash.py` to verify RED failure**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: FAIL on `PKG_VERSION:=2.7.0` and (when `ucode` is installed) missing `conntrack.protocols` / `sampled` / `version == '2.7.0'`.

- [ ] **Step 3: Implement single-pass protocol bucketing in `zwrt-dash.uc` and bump `Makefile` to `2.7.0`**

1. In `root/usr/share/rpcd/ucode/zwrt-dash.uc`:
   - In `readConntrackStats()`: initialize `let protocols = { https: 0, quic: 0, dns: 0, http: 0, other: 0 };` and `let sampled = 0;`.
   - Inside the existing `while (lines < 8000 && (line = fp.read('line')) != null)` loop (zero regexes, zero extra forks):
     - Increment `lines++` and `sampled = lines`.
     - Detect protocol via `let is_tcp = index(line, ' tcp ') >= 0; let is_udp = !is_tcp && index(line, ' udp ') >= 0;`.
     - Extract first `dport=` token (original direction): locate `let dp = index(line, 'dport=');`; if `dp >= 0`, take substring from `dp + 6` up to next space (or trimmed end of line).
     - Classify: `is_tcp && dport == '443'` → `protocols.https++`; else `is_udp && dport == '443'` → `protocols.quic++`; else `(is_tcp || is_udp) && (dport == '53' || dport == '853')` → `protocols.dns++`; else `is_tcp && dport == '80'` → `protocols.http++`; else `protocols.other++`.
     - Keep existing `src=` extraction for `per_ip` unchanged.
   - Return `{ count, max, sampled, protocols, per_ip }`.
   - In `summary.call`: set `version: '2.7.0'` and `conntrack: { count: ct.count, max: ct.max, sampled: ct.sampled, protocols: ct.protocols }`.
2. In `Makefile`: update `PKG_VERSION:=2.7.0`.

- [ ] **Step 4: Run `test_dash.py` (plus `ucode -c -o /dev/null` if available) to verify GREEN**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: PASS (note: keep `overview.js` `?v=2.6.2` assertion untouched until Task 4 so Task 1 stays strictly green).

- [ ] **Step 5: Commit Task 1**

```bash
cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash
git add Makefile root/usr/share/rpcd/ucode/zwrt-dash.uc tests/test_dash.py
git commit -m "feat(backend): add zero-fork conntrack protocol bucketing for v2.7.0"
```

---

### Task 2: `luci-app-zwrt-dash` Quality Heatmap Ring Buffer in `model.js`

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/model.js`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Consumes: `summary` payload fields `uplink`, `wan`, `fm350`, `conntrack`, `system.cpu`.
- Produces:
  - `zmodel.evaluateQualitySample(data, ctx)` where `ctx = { nowMs, cpuPct, upRx, upTx, errDelta }` → `{ ts, level: 'ok'|'warn'|'bad'|'down', reason, primary, rx, tx, errDelta, sinr, rsrp, cpuPct, conntrackPct }`.
  - `store.ingest(data)` returns `derived.qualityHist` (array aligned 1:1 with `derived.tsHist`, capped at `MAX_SAMPLES = 100`).

- [ ] **Step 1: Write failing Node unit tests in `tests/test_dash.py`**

Extend `test_frontend_model_and_fmt_logic_in_node` to assert:
1. `typeof zmodel.evaluateQualitySample === 'function'`.
2. Healthy 5G sample (`fm350.active: true, sinr: 18, rsrp: -82, errDelta: 0, cpuPct: 20`) → `level === 'ok'`, `reason` contains `'SINR 18 dB'`.
3. `down` sample (`uplink.primary: 'fm350', fm350.active: false` and also `uplink.primary: 'wan', wan.up: false`) → `level === 'down'`.
4. `warn` samples: `errDelta: 2`, `sinr: 8`, `rsrp: -105`, `cpuPct: 78`, `conntrack: { count: 800, max: 1000 }` → all return `level === 'warn'`.
5. `bad` samples: `errDelta: 5`, `sinr: 2`, `rsrp: -115`, `cpuPct: 95`, `conntrack: { count: 910, max: 1000 }` → all return `level === 'bad'`.
6. Review Focus #2 (failover / counter reset underflow): run `store.ingest` with `eth2` errors `100` → then `eth2` errors `10` (counter reset) → assert latest `qualityHist` entry has `errDelta === 0` and `level === 'ok'`; then switch `uplink.iface` to `eth1` with errors `50` → assert `errDelta === 0`; then increment `eth1` errors to `56` → assert `errDelta === 6` and `level === 'bad'`.
7. Ring buffer cap: `derived.qualityHist.length === derived.tsHist.length` and never exceeds `zmodel.MAX_SAMPLES` (`100`).

- [ ] **Step 2: Run `test_dash.py` to verify RED failure**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: FAIL with `evaluateQualitySample` undefined / assertion failure.

- [ ] **Step 3: Implement `evaluateQualitySample` and `qualityHist` tracking in `model.js`**

1. Implement pure `evaluateQualitySample(data, ctx)` matching exact thresholds from spec §4.1.2 (`down` → `bad` → `warn` → `ok` priority order).
2. In `createStore()`:
   - Add `uplinkErrPrev: null` and `qualityHist: []` to `state`.
   - In `ingest(data)`: compute `curErr = Number(up.rx_errors || 0) + Number(up.tx_errors || 0)`. Compute `errDelta = (state.uplinkErrPrev && state.uplinkErrPrev.iface === up.iface && curErr >= state.uplinkErrPrev.total) ? (curErr - state.uplinkErrPrev.total) : 0`. Update `state.uplinkErrPrev = { iface: up.iface, total: curErr }`.
   - Call `evaluateQualitySample(data, { nowMs, cpuPct: state.cpuPct, upRx, upTx, errDelta })`, `pushRing(state.qualityHist, qSample)`, and expose `qualityHist: state.qualityHist` on `derived`.
3. Export `evaluateQualitySample` in `baseclass.extend({ ... })`.

- [ ] **Step 4: Run `test_dash.py` to verify GREEN**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: PASS (all existing + new `model.js` tests green).

- [ ] **Step 5: Commit Task 2**

```bash
cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash
git add htdocs/luci-static/resources/zwrt_dash/model.js tests/test_dash.py
git commit -m "feat(model): add 5-minute network quality heatmap ring buffer"
```

---

### Task 3: `luci-app-zwrt-dash` Native SVG Renderers in `charts.js`

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/charts.js`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Consumes: `zfmt` (`escHtml`, `fmtRate`, `fmtClock`), `derived.clients`, `data.wifi.radios`, `derived.qualityHist`, `data.conntrack`.
- Produces (exported on `zwrt_dash.charts`):
  - `computeRadarLayout(clients, opts)` where `opts = { bandFilter?: 'all'|'5g'|'2g'|'6g', activeBands?: string[] }` → `{ nodes: Array<{ client, mac, bandKey, x, y, r, angle, weak, active }>, counts: { total, strong, good, weak } }`.
  - `renderWifiRadar(container, clients, radios, opts)` where `opts = { bandFilter, unit, lowPower, onSelectClient, onChangeBand }`.
  - `renderQualityHeatmap(container, qualityHist, opts)` where `opts = { unit }`.
  - `renderConntrackInsights(container, conntrack, clients, opts)` where `opts = { unit, onSelectClient }`.

- [ ] **Step 1: Write failing Node unit tests for all 3 renderers + Review Focus #1, #3, #5 in `tests/test_dash.py`**

Add a new test method `test_batch1_svg_charts_in_node` (or extend Node test block) loading `fmt.js`, `model.js`, and `charts.js` with a minimal DOM container stub (`innerHTML`, `querySelector`, `querySelectorAll`, `addEventListener`) asserting:
1. `computeRadarLayout`:
   - Determinism: running twice on identical clients produces exact same `(x, y)` coordinates.
   - Threshold ring accuracy: client at `-55 dBm` has `r ≈ 35` (±0.5), `-70 dBm` has `r ≈ 70` (±0.5), `-85 dBm` has `r ≈ 104` (±0.5).
   - Weak flag: `-79 dBm` client has `weak === true`; with `ignore_signal_warn: true`, `weak === false`.
   - Anti-overlap repulsion: 4 Wi-Fi clients all at `-60 dBm` on `5g` end up with pairwise Euclidean distance `>= 12` px.
   - Band filtering: `bandFilter: '2g'` returns only `2g` clients.
2. `renderWifiRadar`:
   - Contains `<svg`, `-55`, `-70`, `-85 dBm`, `zd-radar-node`, `tabindex="0"`, `role="button"`, dashed warning ring for weak node, and band pills matching `radios`.
   - Review Focus #3 (XSS): client with `dhcp_name: '<img src=x onerror=alert(1)>'` and `ssid: '" onmouseover="x'` does NOT emit raw `<img` or unescaped quotes in `container.innerHTML`; contains `&lt;img`.
   - Review Focus #5 (empty state): 0 Wi-Fi clients renders empty message `当前暂无在线无线终端` without throwing.
3. `renderQualityHeatmap`:
   - With 1 sample (`[{ ts: 1700000000000, level: 'ok', reason: '主上行链路稳定', rx: 1000, tx: 500, cpuPct: 12 }]`), renders cleanly with `在线率 100%`, placeholder slots + 1 active `zd-hm-cell is-ok`, and legend (`正常`, `波动`, `异常`, `断线`).
   - With mixed `ok`/`warn`/`bad`/`down` samples, computes exact availability % (non-`down` / total) and emits `is-ok`, `is-warn`, `is-bad`, `is-down` buttons with `aria-label`.
4. `renderConntrackInsights`:
   - With `{ count: 413, max: 16384, sampled: 412, protocols: { https: 200, quic: 100, dns: 50, http: 12, other: 50 } }` (Review Focus #1: low-count non-atomic drift): renders SVG donut arcs + percentages and MUST NOT contain `抽样`.
   - With `{ count: 9500, max: 16384, sampled: 8000, protocols: { https: 5000, quic: 1500, dns: 500, http: 200, other: 800 } }`: MUST contain `8,000` / `抽样`.
   - With `{ count: 0, max: 16384, sampled: 0, protocols: { https: 0, quic: 0, dns: 0, http: 0, other: 0 } }` and `clients: []` (Review Focus #5): contains `暂无活跃连接` and contains NO `NaN`.
   - Idle fallback: when all clients have `_rateTotal === 0` and non-zero `conns`, Top 5 header shows `按活跃连接` and sorts by `conns` descending; when `_rateTotal > 0`, header shows `按实时速率` and sorts by `_rateTotal` descending.
   - Review Focus #3 (XSS): malicious client name in Top 5 bar is escaped via `escHtml`.

- [ ] **Step 2: Run `test_dash.py` to verify RED failure**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: FAIL because `computeRadarLayout` / `renderWifiRadar` / `renderQualityHeatmap` / `renderConntrackInsights` do not exist yet.

- [ ] **Step 3: Implement `computeRadarLayout`, `renderWifiRadar`, `renderQualityHeatmap`, `renderConntrackInsights` in `charts.js`**

Implementation rules from spec §4.1.3:
- `rssiToRadius(dbm)`: piecewise linear mapping `-35 → 14`, `-55 → 35`, `-70 → 70`, `-85 → 104`, `-92 → 112` (clamped to `[-92, -35]`).
- `fnv1aHash(str)`: deterministic 32-bit unsigned FNV-1a hash of normalized lowercase MAC.
- Band sectors when `bandFilter === 'all'` and `> 1` band present: `5g` `[-120°, +60°]`, `2g` `[+65°, +215°]`, `6g` `[+220°, +235°]` (converted to radians); single band uses full `[0, 2π)`.
- 2-pass deterministic angular separation: sort nodes by `(r, angle)`; if adjacent pair Euclidean distance `< 15px`, nudge angles symmetrically along the circle by `delta = Math.max(0.18, 15 / Math.max(18, avgR)) / 2`.
- All rendered HTML/SVG strings escape user/network strings via `zfmt.escHtml(...)`.
- Bind click + keyboard (`Enter`/` `) handlers on radar nodes, band pills, heatmap cells, and Top 5 rows; guard all DOM queries so headless/minimal DOM stubs never crash.
- Export all 4 new functions alongside existing exports in `charts.js`.

- [ ] **Step 4: Run `test_dash.py` to verify GREEN**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: PASS (all existing + new `charts.js` tests green, `node --check` passes).

- [ ] **Step 5: Commit Task 3**

```bash
cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash
git add htdocs/luci-static/resources/zwrt_dash/charts.js tests/test_dash.py
git commit -m "feat(charts): add native SVG Wi-Fi radar, quality heatmap, and conntrack insights"
```

---

### Task 4: `luci-app-zwrt-dash` Page Integration, Responsive Dark/Light CSS & `v2.7.0` Contracts

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.js`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.css`
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Consumes: `zcharts.renderWifiRadar`, `zcharts.renderQualityHeatmap`, `zcharts.renderConntrackInsights`, `derived.qualityHist`, `data.conntrack`, existing `drawer.open('client', mac, ...)`.
- Produces: Complete `v2.7.0` Dashboard view with `.zd-quality-host`, `.zd-bento-insights` (`.is-single` collapse when no Wi-Fi radios), `?v=2.7.0` CSS cache busting, hover/focus anti-clobber deferred refresh, and full light/dark/reduced-motion/low-power styling.

- [ ] **Step 1: Write failing integration & CSS contract tests in `tests/test_dash.py`**

Update `test_package_layout_makefile_menu_acl_and_assets` and `test_frontend_js_syntax_and_contracts`:
1. Assert `overview.js` contains `?v=2.7.0`, `data-zd="quality-host"`, `data-zd="insights-row"`, `data-zd="radar-host"`, `data-zd="conntrack-host"`, `renderQualityHeatmap`, `renderWifiRadar`, `renderConntrackInsights`, `is-single`.
2. Assert `overview.css` contains `.zd-bento-insights`, `.zd-bento-insights.is-single`, `.zd-hm-cell`, `.zd-hm-cell.is-down`, `.zd-radar-node`, `.zd-ct-donut`, `.zd-top-cli-row`, `prefers-reduced-motion`, and preserves balanced braces.

- [ ] **Step 2: Run `test_dash.py` to verify RED failure**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: FAIL on missing `?v=2.7.0` and new DOM/CSS selectors.

- [ ] **Step 3: Wire views in `overview.js` and add styles in `overview.css`**

1. In `overview.js`:
   - Bump CSS cache-bust query `?v=2.6.2` → `?v=2.7.0`.
   - Inside `.zd-chart-panel` right below `[data-zd="lanes-host"]`, add `<div class="zd-quality-host" data-zd="quality-host"></div>`.
   - Between `.zd-bento-mid` and `.zd-clients-panel`, add `<section class="zd-bento-insights" data-zd="insights-row">` with `[data-zd="radar-panel"]` (`[data-zd="radar-host"]`) and `[data-zd="conntrack-panel"]` (`[data-zd="conntrack-host"]`).
   - Add local state `var radarBand = 'all';` plus lightweight hover/focus lock (`radarBusy`, `qualityBusy`, `radarDirty`, `qualityDirty`) on `[data-zd="radar-host"]` and `[data-zd="quality-host"]` (`mouseenter`/`focusin` locks; `mouseleave`/`focusout` unlocks and immediately flushes pending `latestData`/`latestDerived` render).
   - Add `renderQuality(data, derived)` and `renderInsights(data, derived)` invoked from `renderAll(data, derived)`:
     - When `radios.length === 0`: hide `[data-zd="radar-panel"]` and add `.is-single` on `[data-zd="insights-row"]`.
     - Otherwise show `[data-zd="radar-panel"]`, remove `.is-single`, validate `radarBand` against available bands (fallback `'all'`), and call `zcharts.renderWifiRadar(...)` with `onSelectClient` → `drawer.open('client', mac, latestData, latestDerived, { unit: prefs.unit, imgUrl: imgUrl })` and `onChangeBand` → update `radarBand` and re-render immediately.
     - Always call `zcharts.renderConntrackInsights(...)` with `unit: prefs.unit` and `onSelectClient` → `drawer.open(...)`.
2. In `overview.css`:
   - Add cohesive styles for `.zd-quality-host`, `.zd-hm-*` (including diagonal stripe pattern for `.is-warn`, top highlight for `.is-bad`, dashed hollow border for `.is-down`), `.zd-bento-insights` (2-col grid, `.is-single` & `@media (max-width: 960px)` 1-col), `.zd-radar-*` (rings, axes, band pills, nodes, dashed weak halo, anchored tooltip), `.zd-ct-*` (donut + legend + Top 5 horizontal progress rows), tabular numerals, and `@media (prefers-reduced-motion: reduce)` / `.zd-page.is-lowpower` animation suppression.

- [ ] **Step 4: Run full `luci-app-zwrt-dash` test suite to verify GREEN**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash && python3 -m unittest tests/test_dash.py -v`
Expected: PASS (100% green, zero skipped core assertions except if host lacks `ucode`, which we will also verify via GitHub Actions real `ucode` CI).

- [ ] **Step 5: Commit Task 4**

```bash
cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash
git add htdocs/luci-static/resources/view/zwrt-dash/overview.js htdocs/luci-static/resources/view/zwrt-dash/overview.css tests/test_dash.py
git commit -m "feat(ui): integrate Wi-Fi radar, quality heatmap, and conntrack insights (v2.7.0)"
```

---

### Task 5: `luci-theme-zwrt` Sidebar Live Telemetry Sparkline & `v2.7.0` Bundle

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/root/usr/share/rpcd/ucode/zwrt-theme.uc:184-245`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/ucode/template/themes/zwrt/header.ut:288-298`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/resources/menu-zwrt.js:360-405`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/htdocs/luci-static/zwrt/css/layout.css:205-260`
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/Makefile:8-10`
- Regenerate: `htdocs/luci-static/zwrt/zwrt.min.css`, `zwrt.min.css.gz`, `zw-ui.js.gz`, `menu-zwrt.js.gz` (via `python3 scripts/build_bundle.py`)
- Test: `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt/tests/test_theme.py`

**Interfaces:**
- Consumes: `/proc/stat`, `/proc/loadavg`, `/proc/meminfo`, `/sys/class/hwmon`, existing `callTelemetry()` 8s poll loop.
- Produces:
  - `luci.zwrt_theme.telemetry` returns `{ ok: true, load1, mem_pct, temp_c, cpu_total, cpu_idle }` (additive, backward-compatible).
  - `#zw-telemetry` retains `#zw-tel-text`, `.zw-tel-bar`, `#zw-tel-fill` and adds `#zw-tel-spark`, `#zw-tel-spark-area`, `#zw-tel-spark-line`, `#zw-tel-spark-dot`.
  - Pure helper `buildTelemetrySpark(samples, width, height)` + `pushTelemetrySample(state, r, nowMs)` exposed on `menu-zwrt.js` module / helper for Node testing without DOM coupling.

- [ ] **Step 1: Write failing tests in `tests/test_theme.py` (including Review Focus #4)**

Update `tests/test_theme.py`:
1. Update `PKG_VERSION:=2.6.2` → `PKG_VERSION:=2.7.0`.
2. Add contract assertions:
   - `header.ut` keeps `zw-tel-fill` AND contains `zw-tel-spark`, `zw-tel-spark-area`, `zw-tel-spark-line`, `zw-tel-spark-dot`.
   - `layout.css` keeps `.zw-tel-fill` AND contains `.zw-tel-spark-wrap`, `.zw-tel-spark-line`, `.zw-tel-spark-dot`, `prefers-reduced-motion`.
   - `menu-zwrt.js` contains `zw-tel-hist-v1`, `buildTelemetrySpark`, `zw-tel-spark-line`, `cpu_total`, `cpu_idle`.
3. Add a Node unit test (`test_telemetry_sparkline_logic_in_node`) extracting/executing `buildTelemetrySpark` and telemetry ring-buffer update logic from `menu-zwrt.js`:
   - 0 samples → `hasPoint === false`, empty paths.
   - 1 sample (`[{ ts: 1000, v: 40 }]`) → horizontal baseline across `0..180`, `hasPoint === true`, `lastX === 180`.
   - Multi-sample (`0`, `50`, `100`) → `lineD` starts with `M`, `areaD` closes with `Z`, all `Y` coordinates stay within `[2.5, 17.5]` (no clipping).
   - CPU delta calculation: first tick with `cpu_total: 1000, cpu_idle: 800, load1: '0.50'` falls back to load (`25`); second tick with `cpu_total: 1200, cpu_idle: 900` computes real CPU `50%`; stale samples older than `300000ms` are pruned; ring buffer caps at `16`.
   - Review Focus #4: simulate throwing `sessionStorage` (`SecurityError`) and corrupted JSON (`"{bad json"`) — assert zero uncaught exceptions and in-memory history still accumulates cleanly.
4. In `test_ucode_modules_and_templates_compile`: add a mock `fs.uc` / `uci.uc` harness under `-L tmp_dir` that loads `zwrt-theme.uc` and invokes `telemetry.call()` against mock `/proc/stat`, `/proc/loadavg`, `/proc/meminfo`, asserting `res.ok == true`, `res.cpu_total == 980`, `res.cpu_idle == 820`, `res.load1 == '0.24'`, `res.mem_pct == 38`.

- [ ] **Step 2: Run `test_theme.py` to verify RED failure**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt && python3 -m unittest tests/test_theme.py -v`
Expected: FAIL on `PKG_VERSION:=2.7.0`, missing sparkline selectors/helpers, and missing `cpu_total`/`cpu_idle`.

- [ ] **Step 3: Implement backend `/proc/stat`, template SVG, `menu-zwrt.js` sparkline, CSS & bundle rebuild**

1. `root/usr/share/rpcd/ucode/zwrt-theme.uc`: in `readTelemetry()`, read `/proc/stat` first line (`cpu  ...`), split numeric columns (skip label `cpu`), sum into `cpu_total`, set `cpu_idle = cols[3] + (cols[4] ?? 0)` (only when `length(cols) >= 4` and `cpu_total > 0`), and include `cpu_total, cpu_idle` in return object. (No PCRE `(?:`, no `/\x00/`.)
2. `ucode/template/themes/zwrt/header.ut`: insert `.zw-tel-spark-wrap` + `<svg id="zw-tel-spark" viewBox="0 0 180 20" preserveAspectRatio="none">` between `.zw-tel-row` and `.zw-tel-bar` inside `#zw-telemetry`.
3. `htdocs/luci-static/resources/menu-zwrt.js`:
   - Add pure helpers `buildTelemetrySpark(samples, width, height)` and `stepTelemetryHistory(store, r, nowMs)` (also exposed cleanly on the menu view prototype so Node tests can invoke them directly without mocking the entire LuCI runtime!).
   - In `initTelemetry()`: safely read/write `sessionStorage` key `zw-tel-hist-v1` inside `try/catch` (falling back to in-memory `memStore` if storage throws or parses invalidly), prune entries older than `300000ms`, cap at `16` points, compute `warn = (r.mem_pct >= 85) || (r.temp_c !== null && r.temp_c >= 72) || (step.cpuPct !== null && step.cpuPct >= 88)`, update `#zw-tel-spark-line`, `#zw-tel-spark-area`, `#zw-tel-spark-dot`, keep `#zw-tel-text` & `#zw-tel-fill` intact, and update `box.title` + `aria-label` with CPU/Load/Mem/Temp summary.
4. `htdocs/luci-static/zwrt/css/layout.css`: add `.zw-tel-spark-wrap`, `.zw-tel-spark`, `.zw-tel-spark-area`, `.zw-tel-spark-line`, `.zw-tel-spark-dot`, `.zw-telemetry.is-warn` color switches, `html[data-density="compact"] .zw-tel-spark-wrap` slim height (`15px`), and `@media (prefers-reduced-motion: reduce)` + `html[data-aurora-motion="off"]` transition/motion disable rules.
5. `Makefile`: bump `PKG_VERSION:=2.7.0`.
6. Run `python3 scripts/build_bundle.py` to rebuild `zwrt.min.css` and all `.gz` sidecars.

- [ ] **Step 4: Run `test_theme.py` and `build_bundle.py --check` to verify GREEN**

Run: `cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt && python3 scripts/build_bundle.py --check && python3 -m unittest tests/test_theme.py -v`
Expected: PASS (`build_bundle.py --check` prints `OK:` and all `test_theme.py` tests pass).

- [ ] **Step 5: Commit Task 5**

```bash
cd /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt
git add Makefile root/usr/share/rpcd/ucode/zwrt-theme.uc ucode/template/themes/zwrt/header.ut htdocs/luci-static/resources/menu-zwrt.js htdocs/luci-static/resources/menu-zwrt.js.gz htdocs/luci-static/zwrt/css/layout.css htdocs/luci-static/zwrt/zwrt.min.css htdocs/luci-static/zwrt/zwrt.min.css.gz htdocs/luci-static/zwrt/zw-ui.js.gz tests/test_theme.py
git commit -m "feat(telemetry): add sidebar live mini sparkline with zero extra RPCs (v2.7.0)"
```

---

### Task 6: Final Fresh-Context Review, GitHub Actions Real `ucode` CI, `v2.7.0` Releases & `OpenWRT-CI` Lock Sync

**Files:**
- Modify: `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/packages.lock.json`
- Verify: GitHub Actions on `luci-app-zwrt-dash`, `luci-theme-zwrt`, and `OpenWRT-CI`

**Interfaces:**
- Consumes: Final commit SHAs from `luci-app-zwrt-dash` (`v2.7.0`) and `luci-theme-zwrt` (`v2.7.0`).
- Produces: Published Releases `v2.7.0` on both repos + synced `OpenWRT-CI/Profiles/packages.lock.json` + green `BUILD-CHECKS.yml` dual-job run.

- [ ] **Step 1: Run fresh-context whole-branch Final Code Review**

Dispatch one fresh `research` reviewer across the full diffs of both `luci-app-zwrt-dash` and `luci-theme-zwrt` against the spec and the 5 Review Focus items. Re-grade findings; fix any Critical/Important finding via RED→GREEN TDD in one pass; record any deferred Minors.

- [ ] **Step 2: Push `luci-app-zwrt-dash` & `luci-theme-zwrt` to `main` and wait for GitHub Actions CI green**

Run:
```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash push origin main
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt push origin main
```
Verify both workflows (including real `ucode` compile & runtime tests) pass green via `gh run list` / `gh run watch`.

- [ ] **Step 3: Tag & publish `v2.7.0` GitHub Releases on both repos**

Run `git tag -a v2.7.0 ... && git push origin v2.7.0` and `gh release create v2.7.0 ...` for both `luci-app-zwrt-dash` and `luci-theme-zwrt`.

- [ ] **Step 4: Sync `OpenWRT-CI/Profiles/packages.lock.json` and verify `BUILD-CHECKS.yml` green**

Update `zwrt` and `zwrt-dash` commit SHAs in `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/Profiles/packages.lock.json`, commit (along with the Batch 1 spec & plan docs), push `OpenWRT-CI` `main`, and confirm `BUILD-CHECKS.yml` passes both `Fast offline gate` and `Upstream & compilation integration tests`.
