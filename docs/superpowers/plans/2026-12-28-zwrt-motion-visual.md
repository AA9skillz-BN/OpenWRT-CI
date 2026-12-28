# ZWRT Motion & Visualization Upgrade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade existing `luci-theme-zwrt` (`v2.8.1` → `v2.9.0`) and `luci-app-zwrt-dash` (`v2.8.0` → `v2.9.0`) with the 5 `netqmon`-inspired animation engineering techniques (Canvas 2D fiber-optic particle topology + persistent DOM incremental updates, 4-factor activity scheduler `window.zwrtMotion`, zero-redraw hover spotlight + sine alpha envelope + radar AABB label collision avoidance, 4-tier semantic easing tokens + restrained desktop 3D tilt, and imperative SVG throughput lanes with Y-axis damping), then release both and sync `OpenWRT-CI/Profiles/packages.lock.json`.

**Architecture:** `luci-theme-zwrt` hosts the shared lightweight motion foundation (`window.zwrtMotion` in `zw-ui.js`, 4 semantic easing tokens in `tokens.css`, and zero-redraw path spotlight in `nft-flow.js`). `luci-app-zwrt-dash` adds a thin self-fallback adapter `zwrt_dash/motion.js` (delegating to `window.zwrtMotion` when present, self-sufficient on Bootstrap/Argon) powering the Canvas 2D + persistent DOM topology (`topology.js`), hardware twin tilt (`topology.js` + `drawer.js`), radar AABB labels + spotlight (`charts.js`), and imperative SVG throughput lanes (`charts.js`), with single-delegation clicks and full resource teardown in `overview.js`.

**Tech Stack:** Native OpenWrt LuCI ES5/ES6 JS (`baseclass`, `E()`), HTML5 Canvas 2D, SVG DOM, Modular CSS (`scripts/build_bundle.py`), Node.js test harness, Python `unittest`, OpenWrt `BuildPackage` `Makefile`.

**Spec:** `/Users/zhouxiaomei/.gemini/antigravity/scratch/OpenWRT-CI/docs/superpowers/specs/2026-12-28-zwrt-motion-visual-design.md`

## Global Constraints

- **Zero new plugin repos & zero backend changes**: Do NOT modify `zwrt-dash.uc`, `zwrt-theme.uc`, `config.uc`, UCI configs, ACLs, or `menu.d` in either repo.
- **Zero external JS/CSS libraries & `PKGARCH:=all`**: Pure native browser APIs only.
- **Zero `backdrop-filter` additions**: `luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.css` must keep 0 `backdrop-filter` rules; no blur overlays on Canvas/tilt cards.
- **Zero unescaped dynamic HTML**: Use `textContent`, `setAttribute`, `classList`, or `zfmt.escHtml()` exclusively.
- **`data-aurora-motion="off"` semantics**: Disables continuous/decorative motion (`ambientOff`: aurora ribbon, Canvas topology particle loops, radar pulse halos, 3D tilt) WITHOUT killing short functional CSS transitions (only `@media (prefers-reduced-motion: reduce)` clamps global transitions to `0.01ms`).
- **Pre-compressed asset sync**: Every CSS/JS edit in `luci-theme-zwrt` must run `python3 scripts/build_bundle.py` and pass `python3 scripts/build_bundle.py --check`.
- **No live router access**: Never touch `192.168.88.1`; all verification runs locally via Python/Node/Make and remotely via GitHub Actions CI.

## Review Focus

1. **Missing browser observer/Canvas APIs (`IntersectionObserver`, `ResizeObserver`, `matchMedia`, `getContext('2d')` returning `null`)**: Neither `window.zwrtMotion` nor `zwrt_dash/motion.js`/`topology.js` may throw; `observe()` defaults `inView = true` and topology falls back cleanly to static SVG tracks. *(Pinned in Tasks 2 & 4)*
2. **Resource & listener leaks across repeated 3s polls and LuCI view teardown**: Persistent DOM refreshes must preserve element identity (`===`) with zero duplicate listeners, and `destroyTopology()` / `destroyCharts()` / `drawer.destroy()` must stop all `rAF` loops, observers, and pointer listeners. *(Pinned in Tasks 5, 6, 7)*
3. **Mid-hover topology/client disconnects or chart mode switches (`area` ↔ `bar`)**: Disappearing hovered radar MAC must exit spotlight and restore default HUD cleanly; switching lane chart style or count must clear stale hover state without touching detached DOM nodes. *(Pinned in Task 6)*
4. **Degenerate geometry & high-density crowding**: `smoothCubicPoint()` with identical endpoints (`dx === 0 && dy === 0`) must return finite unit normals (zero `NaN`); `layoutRadarLabels()` with 16+ clustered clients at identical RSSI must cap at `maxLabels`, avoid the center AP circle (`cx=160, cy=130, r=24`) and `viewBox` edges, and guarantee zero pairwise AABB overlap. *(Pinned in Tasks 4 & 6)*
5. **XSS safety in persistent DOM & SVG label rendering**: Malicious SSIDs/aliases/hostnames containing `<img src=x onerror=1>` or `"><svg>` must render strictly as escaped text in persistent topology nodes and radar SVG labels. *(Pinned in Tasks 5 & 6)*

---

## File Map

| Repo | File | Responsibility |
| :--- | :--- | :--- |
| `luci-theme-zwrt` | `htdocs/luci-static/zwrt/css/tokens.css` | Add 4 semantic easing curves (`--zw-ease-snap/smooth/spring/exit`) + durations (`--zw-dur-fast/med/spring/exit`), keep `--zw-ease` |
| `luci-theme-zwrt` | `htdocs/luci-static/zwrt/css/base.css`, `components.css`, `firewall.css` | Consume semantic easing tokens, add `[data-zw-tilt]` glare styles & `.zw-nft-pipeline.has-spotlight` rules, keep `data-aurora-motion="off"` scoped to ambient/tilt only |
| `luci-theme-zwrt` | `htdocs/luci-static/zwrt/zw-ui.js` | Expose ES5 `window.zwrtMotion` (`getProfile`, `observe`, `bindTilt`) + auto-enhance `[data-zw-tilt]` |
| `luci-theme-zwrt` | `htdocs/luci-static/resources/zwrt-theme/nft-model.js` | Export pure `getStageSpotlightSet(hookId)` returning `{ nodes, conns }` for packet traversal paths |
| `luci-theme-zwrt` | `htdocs/luci-static/resources/zwrt-theme/nft-flow.js` | Wire zero-redraw hover/focus `.has-spotlight` / `.is-spot` on `.zw-nft-pipeline` |
| `luci-theme-zwrt` | `htdocs/luci-static/resources/view/zwrt/firewall.js` | Add `data-zw-tilt="subtle"` to the 4 static `.zw-fw-kpi` cards |
| `luci-theme-zwrt` | `Makefile`, `zwrt.min.css`, `*.gz`, `tests/test_theme.py`, `tests/test_firewall_models.mjs` | Bump `PKG_VERSION:=2.9.0`, rebuild bundle/gz, add unit & DOM sandbox tests |
| `luci-app-zwrt-dash` | `htdocs/luci-static/resources/zwrt_dash/motion.js` *(Create)* | Proxy `window.zwrtMotion` with self-fallback + pure math (`smoothCubicPoint`, `beamMetrics`, `stepSmoothRate`, `sineEnvelopeAlpha`) |
| `luci-app-zwrt-dash` | `htdocs/luci-static/resources/zwrt_dash/topology.js` | Canvas 2D fiber-optic beams, persistent DOM incremental patch, `computeTopoSpotlight`, Pause/Play button (`localStorage`), `.zd-cnc-frame` tilt, `destroyTopology()` |
| `luci-app-zwrt-dash` | `htdocs/luci-static/resources/zwrt_dash/drawer.js` | Bind `motion.bindTilt` to `.zd-cnc-frame-lg` on device inspect and destroy cleanly on `close()` / `destroy()` |
| `luci-app-zwrt-dash` | `htdocs/luci-static/resources/zwrt_dash/charts.js` | `niceCeiling` (`2.5` step), `dampCeiling`, imperative SVG `renderThroughputLanes` (hover preserved), `layoutRadarLabels` AABB avoidance, zero-redraw radar spotlight + `_zdRadarHoverMac`, `destroyCharts()` |
| `luci-app-zwrt-dash` | `htdocs/luci-static/resources/view/zwrt-dash/overview.js` & `overview.css` | Single-delegation topology click handler, remove `lanesBusy`/`radarBusy` hover-freeze guards, wire `destroyTopology`/`destroyCharts` in `cleanupView()`, bump `?v=2.9.0`, add canvas/spotlight/tilt/radar-label CSS (zero `backdrop-filter`) |
| `luci-app-zwrt-dash` | `Makefile`, `tests/test_dash.py` | Install `motion.js`, bump `PKG_VERSION:=2.9.0`, add comprehensive Node & packaging tests |
| `OpenWRT-CI` | `Profiles/packages.lock.json` | Update `luci-theme-zwrt` & `luci-app-zwrt-dash` to `v2.9.0` commits/tags and verify `BUILD-CHECKS.yml` |

---

### Task 1: `luci-theme-zwrt` Semantic Easing Tokens & Ambient-Only Motion Scoping

**Files:**
- Modify: `luci-theme-zwrt/htdocs/luci-static/zwrt/css/tokens.css`
- Modify: `luci-theme-zwrt/htdocs/luci-static/zwrt/css/base.css`
- Modify: `luci-theme-zwrt/htdocs/luci-static/zwrt/css/components.css`
- Modify: `luci-theme-zwrt/htdocs/luci-static/zwrt/css/firewall.css`
- Regenerate: `luci-theme-zwrt/htdocs/luci-static/zwrt/zwrt.min.css` & `.gz` sidecars
- Test: `luci-theme-zwrt/tests/test_theme.py`

**Interfaces:**
- Produces CSS custom properties on `:root`: `--zw-ease` (preserved), `--zw-ease-snap`, `--zw-ease-smooth`, `--zw-ease-spring`, `--zw-ease-exit`, `--zw-dur-fast` (`120ms`), `--zw-dur-med` (`240ms`), `--zw-dur-spring` (`300ms`), `--zw-dur-exit` (`160ms`).
- Produces `[data-zw-tilt]` specular glare CSS (`--zw-glare-x`, `--zw-glare-y`, zero `backdrop-filter`) disabled under `@media (prefers-reduced-motion: reduce)`, `:root[data-aurora-motion="off"]`, and `@media (pointer: coarse)`.

- [ ] **Step 1: Write the failing test in `luci-theme-zwrt/tests/test_theme.py`**

Add assertions in `test_single_container_bridge_and_frontend_invariants` verifying:
- `tokens.css` defines `--zw-ease`, `--zw-ease-snap`, `--zw-ease-smooth`, `--zw-ease-spring`, `--zw-ease-exit`, `--zw-dur-fast`, `--zw-dur-med`, `--zw-dur-spring`, `--zw-dur-exit`.
- `components.css` consumes `--zw-ease-snap`, `--zw-ease-smooth`, `--zw-ease-spring`.
- `base.css` keeps the `0.01ms` wildcard transition reset strictly inside `@media (prefers-reduced-motion: reduce)` and does NOT attach `[data-aurora-motion="off"]` to `*, *::before, *::after`.
- `components.css` defines `[data-zw-tilt]` glare styling with zero `backdrop-filter` and disables tilt transform under `:root[data-aurora-motion="off"]` and `@media (pointer: coarse)`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests/test_theme.py` in `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt`
Expected: FAIL (`AssertionError: '--zw-ease-snap' not found in ...`)

- [ ] **Step 3: Implement semantic easing tokens, tilt glare CSS, and scoped motion rules**

1. In `tokens.css` (`:root` right after `--zw-ease`), add the 4 semantic easing tokens and 4 duration tokens with exact values from Spec §1.1.
2. In `components.css`, update button/toggle/chip transitions to `var(--zw-dur-fast) var(--zw-ease-snap)`, panel/modal/drawer transitions to `var(--zw-dur-med) var(--zw-ease-smooth)`, and toast entrance animation to `var(--zw-dur-spring) var(--zw-ease-spring)`. Add `[data-zw-tilt]` / `.zw-tilt-active` radial glare overlay (`::after` using `var(--zw-glare-x, 50%)` / `var(--zw-glare-y, 50%)`, `pointer-events: none`, zero `backdrop-filter`), plus reset rules under `:root[data-aurora-motion="off"] [data-zw-tilt]` and `@media (pointer: coarse) { [data-zw-tilt] { transform: none !important; } }`.
3. In `firewall.css`, switch `.zw-fw-kpi` / `.zw-nft-node` transitions to semantic tokens (`--zw-ease-snap` / `--zw-ease-smooth`).
4. Run `python3 scripts/build_bundle.py` to rebuild `zwrt.min.css` and `.gz` sidecars.

- [ ] **Step 4: Run tests and bundle check to verify pass**

Run: `python3 scripts/build_bundle.py --check && python3 -m unittest tests/test_theme.py`
Expected: PASS (`OK: zwrt.min.css ... in sync`, all unittest checks pass).

- [ ] **Step 5: Commit**

```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt add htdocs/luci-static/zwrt/css/tokens.css htdocs/luci-static/zwrt/css/base.css htdocs/luci-static/zwrt/css/components.css htdocs/luci-static/zwrt/css/firewall.css htdocs/luci-static/zwrt/zwrt.min.css htdocs/luci-static/zwrt/zwrt.min.css.gz tests/test_theme.py
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt commit -m "feat(css): add semantic easing tokens and restrained tilt glare layer"
```

---

### Task 2: `luci-theme-zwrt` Global Motion Scheduler (`window.zwrtMotion`) & Firewall KPI Tilt

**Files:**
- Modify: `luci-theme-zwrt/htdocs/luci-static/zwrt/zw-ui.js`
- Modify: `luci-theme-zwrt/htdocs/luci-static/resources/view/zwrt/firewall.js`
- Regenerate: `luci-theme-zwrt/htdocs/luci-static/zwrt/zw-ui.js.gz`
- Test: `luci-theme-zwrt/tests/test_theme.py`

**Interfaces:**
- Produces `window.zwrtMotion`:
  - `getProfile() -> { reduced, auroraOff, ambientOff, coarse, hidden, fps, maxDpr, densityScale, allowTilt }`
  - `observe(el, onChange, opts?) -> { setPaused(bool), setLowPower(bool), getState(), destroy() }`
  - `bindTilt(el, opts?) -> { setDisabled(bool), reset(), destroy() }` (default `maxDeg: 3`, `perspective: 900`; `data-zw-tilt="subtle"` uses `maxDeg: 2.2`).

- [ ] **Step 1: Write failing Node DOM-sandbox tests in `luci-theme-zwrt/tests/test_theme.py`**

Add `test_zwrt_motion_scheduler_and_tilt_in_node` running `zw-ui.js` inside a stubbed browser globals sandbox in Node.js verifying:
1. Desktop normal profile: `reduced: false, auroraOff: false, ambientOff: false, coarse: false, fps: 60, maxDpr: 2, densityScale: 1, allowTilt: true`.
2. Touch (`pointer: coarse`) profile: `coarse: true, fps: 24, maxDpr: 1, densityScale: 0.4, allowTilt: false`.
3. `data-aurora-motion="off"` profile: `reduced: false, auroraOff: true, ambientOff: true, fps: 0, densityScale: 0, allowTilt: false`.
4. `observe(el, onChange, { lowPower: false })`:
   - fires `active: true` when `inView: true`, toggles `active: false` when `IntersectionObserver` reports `isIntersecting: false`, toggles `active: false` on `document.hidden = true`, toggles `active: false` on `setPaused(true)` and `setLowPower(true)`, reacts to `MutationObserver` changing `data-aurora-motion="off"`;
   - `destroy()` disconnects IO/MO and removes visibility/matchMedia listeners (subsequent events invoke `onChange` 0 times).
5. **Review Focus #1 (Missing observer APIs)**: With `IntersectionObserver = undefined`, `MutationObserver = undefined`, `matchMedia = undefined`, `observe()` does not throw and defaults `inView: true`, `active: true`.
6. `bindTilt(el, { maxDeg: 3 })`:
   - desktop `pointermove` (`pointerType: 'mouse'`) sets bounded `perspective(900px) rotateX(...) rotateY(...)` (within `±3°`) and `--zw-glare-x` / `--zw-glare-y`;
   - touch `pointermove` (`pointerType: 'touch'`) or `coarse: true` or `ambientOff: true` applies no transform;
   - `pointerleave` and `destroy()` reset inline transform cleanly and remove listeners.
7. Assert `firewall.js` adds `'data-zw-tilt': 'subtle'` to the 4 `.zw-fw-kpi` cards.

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests/test_theme.py`
Expected: FAIL (`window.zwrtMotion` undefined / `'data-zw-tilt'` missing in `firewall.js`).

- [ ] **Step 3: Implement `window.zwrtMotion` in `zw-ui.js` and wire `data-zw-tilt="subtle"` in `firewall.js`**

1. In `zw-ui.js` (strict ES5 `var`/`function` matching file style), implement `window.zwrtMotion` with `getProfile`, `observe`, `bindTilt`, and auto-scan `[data-zw-tilt]` in `boot()` + `flushMutations` (guarding via `el._zwTiltHandle` so elements are never bound twice; `data-zw-tilt="subtle"` passes `{ maxDeg: 2.2 }`).
2. In `firewall.js` (`renderKpiGrid`), add `'data-zw-tilt': 'subtle'` to each of the 4 `.zw-fw-kpi` cards.
3. Run `python3 scripts/build_bundle.py` to refresh `zw-ui.js.gz`.

- [ ] **Step 4: Run syntax, bundle, and unit tests to verify pass**

Run: `node --check htdocs/luci-static/zwrt/zw-ui.js && node --check htdocs/luci-static/resources/view/zwrt/firewall.js && python3 scripts/build_bundle.py --check && python3 -m unittest tests/test_theme.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt add htdocs/luci-static/zwrt/zw-ui.js htdocs/luci-static/zwrt/zw-ui.js.gz htdocs/luci-static/resources/view/zwrt/firewall.js tests/test_theme.py
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt commit -m "feat(motion): add window.zwrtMotion scheduler, bindTilt, and firewall KPI tilt"
```

---

### Task 3: `luci-theme-zwrt` Firewall Pipeline Spotlight & `v2.9.0` Bump

**Files:**
- Modify: `luci-theme-zwrt/htdocs/luci-static/resources/zwrt-theme/nft-model.js`
- Modify: `luci-theme-zwrt/htdocs/luci-static/resources/zwrt-theme/nft-flow.js`
- Modify: `luci-theme-zwrt/htdocs/luci-static/zwrt/css/firewall.css`
- Modify: `luci-theme-zwrt/Makefile` (`PKG_VERSION:=2.9.0`)
- Regenerate: `luci-theme-zwrt/htdocs/luci-static/zwrt/zwrt.min.css` & `.gz`
- Test: `luci-theme-zwrt/tests/test_firewall_models.mjs`, `luci-theme-zwrt/tests/test_theme.py`

**Interfaces:**
- Produces `nftModel.getStageSpotlightSet(hookId) -> { nodes: string[], conns: string[] }`:
  - `'input'` / `'output'` / `'local'`: nodes `['ingress', 'prerouting', 'input', 'local', 'output', 'postrouting', 'egress']`, conns `['in-pre', 'pre-branch', 'in-local', 'local-out', 'branch-post', 'post-eg']`
  - `'forward'`: nodes `['ingress', 'prerouting', 'forward', 'postrouting', 'egress']`, conns `['in-pre', 'pre-branch', 'branch-post', 'post-eg']`
  - `'ingress'` / `'prerouting'` / `'postrouting'` / `'egress'`: all reachable nodes & conns on both branches.

- [ ] **Step 1: Write failing tests in `tests/test_firewall_models.mjs` and `tests/test_theme.py`**

1. In `tests/test_firewall_models.mjs`, add assertions calling `nftModel.getStageSpotlightSet('forward')` (includes `'prerouting'`, `'forward'`, `'postrouting'`, excludes `'input'`, `'output'`, `'local'`, excludes `'in-local'`/`'local-out'`), `getStageSpotlightSet('input')` (includes `'local'`, `'output'`, excludes `'forward'`), `getStageSpotlightSet('prerouting')` (includes both `'input'` and `'forward'`), and unknown hook `getStageSpotlightSet('unknown')` (returns empty `{ nodes: [], conns: [] }`).
2. In `tests/test_theme.py`, update `PKG_VERSION:=2.9.0` assertions and verify `nft-flow.js` & `firewall.css` contain `.has-spotlight` / `.is-spot` / `getStageSpotlightSet`.

- [ ] **Step 2: Run tests to verify failure**

Run: `node tests/test_firewall_models.mjs && python3 -m unittest tests/test_theme.py`
Expected: FAIL (`nftModel.getStageSpotlightSet is not a function`, `PKG_VERSION:=2.9.0` missing).

- [ ] **Step 3: Implement pipeline spotlight and bump version to `2.9.0`**

1. In `nft-model.js`, add and export `getStageSpotlightSet(hookId)`.
2. In `nft-flow.js` (`renderPipeline`), tag every stage button with `data-stage-id`, `.zw-nft-local-pill` with `data-stage-id="local"`, and every `.zw-nft-conn` arrow with `data-conn-id` (`in-pre`, `pre-branch`, `in-local`, `local-out`, `branch-post`, `post-eg`). Attach delegated `pointerenter`/`pointerleave`/`focusin`/`focusout` on the `.zw-nft-pipeline` element toggling `.has-spotlight` and `.is-spot` via `classList` (zero DOM rebuild).
3. In `firewall.css`, add `.zw-nft-pipeline.has-spotlight` rules dimming non-`.is-spot` nodes, local pill, and arrows smoothly to `opacity: 0.25` via `var(--zw-dur-med) var(--zw-ease-smooth)`, while accenting `.is-spot` connectors.
4. Bump `PKG_VERSION:=2.9.0` in `Makefile` and run `python3 scripts/build_bundle.py`.

- [ ] **Step 4: Run full `luci-theme-zwrt` test suite**

Run: `node --check htdocs/luci-static/resources/zwrt-theme/nft-model.js && node --check htdocs/luci-static/resources/zwrt-theme/nft-flow.js && node tests/test_firewall_models.mjs && python3 scripts/build_bundle.py --check && python3 -m unittest tests/test_theme.py`
Expected: ALL PASS.

- [ ] **Step 5: Commit**

```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt add Makefile htdocs/luci-static/resources/zwrt-theme/nft-model.js htdocs/luci-static/resources/zwrt-theme/nft-flow.js htdocs/luci-static/zwrt/css/firewall.css htdocs/luci-static/zwrt/zwrt.min.css htdocs/luci-static/zwrt/zwrt.min.css.gz tests/test_firewall_models.mjs tests/test_theme.py
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-theme-zwrt commit -m "feat(firewall): add zero-redraw pipeline spotlight and release v2.9.0"
```

---

### Task 4: `luci-app-zwrt-dash` Standalone Motion Adapter & Beam Math (`zwrt_dash/motion.js`)

**Files:**
- Create: `luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/motion.js`
- Modify: `luci-app-zwrt-dash/Makefile` (install `motion.js`)
- Test: `luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Consumes: optional `window.zwrtMotion` (from `luci-theme-zwrt v2.9.0+`); falls back locally when absent.
- Produces LuCI `baseclass` (`zwrt_dash.motion`):
  - `getProfile() -> { reduced, auroraOff, ambientOff, coarse, hidden, fps, maxDpr, densityScale, allowTilt }`
  - `observe(el, onChange, opts?) -> { setPaused(bool), setLowPower(bool), getState(), destroy() }`
  - `bindTilt(el, opts?) -> { setDisabled(bool), reset(), destroy() }`
  - `smoothCubicPoint(p0x, p0y, p1x, p1y, t, vertical) -> { x, y, nx, ny }`
  - `beamMetrics(bytesPerSec, profile) -> { idle, width, count, speed }`
  - `stepSmoothRate(current, target, dtSec) -> number`
  - `sineEnvelopeAlpha(t) -> number`

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-dash/tests/test_dash.py`**

1. Add `htdocs/luci-static/resources/zwrt_dash/motion.js` to `MODULE_FILES`, Makefile token checks, and `test_makefile_openwrt_buildpackage_install_harness` expected installed files.
2. Add `test_motion_adapter_and_beam_math_in_node` verifying:
   - **Proxy mode**: When `window.zwrtMotion` exists, `motion.getProfile()` / `observe()` / `bindTilt()` delegate directly to it.
   - **Standalone fallback + Review Focus #1 (missing observers)**: Without `window.zwrtMotion`, `IntersectionObserver`, or `matchMedia`, `observe()` never throws, defaults `inView: true`, respects `document.hidden`, `html[data-aurora-motion="off"]`, `setPaused`, `setLowPower`, and cleans up on `destroy()`.
   - **`smoothCubicPoint` + Review Focus #4 (degenerate coincident endpoints)**:
     - Horizontal midpoint `t = 0.5` returns exact midpoint `(p0x + p1x)/2`, `(p0y + p1y)/2` with unit normal `Math.hypot(nx, ny) ≈ 1`;
     - Vertical layout (`vertical = true`) returns exact vertical smooth curve with unit normal;
     - Coincident endpoints `(100, 50, 100, 50, 0.5, false)` return finite `{ x: 100, y: 50, nx: 0, ny: 1 }` with zero `NaN`.
   - **`beamMetrics(bytesPerSec, profile)`**:
     - `< 2048` B/s returns `{ idle: true, width: 0, count: 0, speed: 0 }`;
     - `10 * 1048576` B/s on desktop (`densityScale: 1, coarse: false`) returns `width` in `[8, 20]`, `count` in `[14, 64]`, `speed` in `[48, 190]`;
     - Same rate on touch (`densityScale: 0.4, coarse: true`) scales `count` down to ~40% and clamps `width` to `[6, 14]`;
     - `ambientOff` (`densityScale: 0`) returns `count: 0`.
   - **`stepSmoothRate`**: converges monotonically toward `target` and clamps `dtSec <= 0.05`.
   - **`sineEnvelopeAlpha(t)`**: `t = 0` → `0.25`, `t = 0.5` → `1.0`, `t = 1` → `0.25`.

- [ ] **Step 2: Run test to verify failure**

Run: `python3 -m unittest tests/test_dash.py` in `/Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash`
Expected: FAIL (`Missing JS file: htdocs/luci-static/resources/zwrt_dash/motion.js`).

- [ ] **Step 3: Implement `motion.js` and register in `Makefile`**

1. Create `htdocs/luci-static/resources/zwrt_dash/motion.js` implementing the `zwrt_dash.motion` `baseclass` with all exported methods above.
2. Add `$(INSTALL_DATA) ./htdocs/luci-static/resources/zwrt_dash/motion.js $(1)/www/luci-static/resources/zwrt_dash/motion.js` to `Makefile`.

- [ ] **Step 4: Run syntax, Make install harness, and unit tests**

Run: `node --check htdocs/luci-static/resources/zwrt_dash/motion.js && python3 -m unittest tests/test_dash.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash add Makefile htdocs/luci-static/resources/zwrt_dash/motion.js tests/test_dash.py
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash commit -m "feat(motion): add standalone motion adapter and fiber-optic beam math"
```

---

### Task 5: `luci-app-zwrt-dash` Canvas 2D Fiber-Optic Topology, Persistent DOM, Spotlight & Twin 3D Tilt

**Files:**
- Modify: `luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/topology.js`
- Modify: `luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/drawer.js`
- Modify: `luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.css`
- Test: `luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Consumes: `zwrt_dash.motion` (`observe`, `bindTilt`, `smoothCubicPoint`, `beamMetrics`, `stepSmoothRate`, `sineEnvelopeAlpha`).
- Produces on `zwrt_dash.topology`:
  - `buildHardwareTwinVisual(data, imgUrl, large)` (preserved)
  - `renderTopology(container, data, derived, opts)` (persistent DOM + Canvas 2D beams + spotlight + Pause/Play + `.zd-cnc-frame` tilt)
  - `computeTopoSpotlight(nodeId, connections) -> { nodes: Object, edges: Object }` (pure, exported for testing)
  - `destroyTopology(container)` (stops `rAF`, disconnects `ResizeObserver` / `motion` observer / tilt handle, removes listeners)
- Produces on `zwrt_dash.drawer`: binds `motion.bindTilt` onto `.zd-cnc-frame-lg` on `open('device', ...)` and destroys it on `close()` / re-open / `destroy()`.

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-dash/tests/test_dash.py`**

Add `test_topology_persistent_dom_spotlight_and_cleanup_in_node` verifying:
1. **`computeTopoSpotlight(nodeId, connections)`**:
   - Hovering an SSID (`ssid-radio0-0`) highlights `ssid-radio0-0`, `radio-radio0`, `center-twin`, and **online** uplink `up-5g`, while **offline** `up-wan` (`online: false`) is NOT in `nodes`/`edges`;
   - When both uplinks are offline, falls back to highlighting `primary: true` uplink;
   - Hovering `up-5g` highlights `up-5g` → `center-twin` → online radios/wired-hub/leaves while excluding `up-wan`;
   - Hovering `center-twin` highlights `center-twin` and online paths while excluding offline ports/radios/uplinks.
2. **Persistent DOM reuse + Review Focus #2 (no rebuild/leak) & #5 (XSS safety)**:
   - Call `renderTopology(container, data1, derived1, opts)` then `renderTopology(container, data2, derived2, opts)` with same structure (`topoSig`) and updated rates + malicious SSID `<img src=x onerror=1>`:
   - Assert exact `.zd-topo-stage` and `.zd-node` DOM object identity (`stage1 === stage2`, `node1 === node2`);
   - Assert text updated in place and raw `<img` tag is NOT inserted as an element (escaped text only);
   - Call `renderTopology` with `compact: true` (changed `topoSig`): asserts smooth rate state (`smoothRates`) migrated for surviving edges (`up-5g->center-twin`);
   - Call `destroyTopology(container)`: cancels active `rAF`, disconnects `ResizeObserver` & `motion` handle, destroys tilt handle, clears `container._zdTopoState`.
3. **Pause/Play & `lowPower` priority**:
   - When `lowPower: true`, `.zd-topo-motion-btn` is disabled with `aria-pressed="true"`;
   - When `lowPower: false`, toggling `.zd-topo-motion-btn` persists `'1'`/`'0'` to `localStorage['zw-dash-topo-paused']` and pauses Canvas rendering without altering data.
4. **Canvas fallback + Review Focus #1**: When `canvas.getContext('2d')` returns `null`, `renderTopology` does not throw and falls back to SVG tracks cleanly.
5. **CSS contract**: `overview.css` defines `.zd-topo-canvas`, `.zd-topo-motion-btn`, `.zd-topo-stage.has-spotlight`, `.zd-cnc-frame` glare styles, and STILL has ZERO `backdrop-filter`.
6. **Drawer tilt teardown**: Assert `drawer.js` requires `zwrt_dash.motion`, binds tilt onto `.zd-cnc-frame-lg`, and calls `tiltHandle.destroy()` on `close()` and `destroy()`.

- [ ] **Step 2: Run test to verify failure**

Run: `python3 -m unittest tests/test_dash.py`
Expected: FAIL (`computeTopoSpotlight` / `destroyTopology` missing, `innerHTML` replaced stage).

- [ ] **Step 3: Implement Canvas 2D fiber-optic topology, persistent DOM patching, spotlight, Pause/Play, and hardware twin tilt**

1. In `topology.js`:
   - Require `zwrt_dash.motion as zmotion`.
   - Implement and export `computeTopoSpotlight(nodeId, connections)` using exact online/primary rules from Spec §2.2.
   - Refactor `renderTopology()` to build `topoSig`, reuse existing stage/nodes/canvas/particles when `topoSig` matches (patching per-node text/classes/LED chips/signal dots via `data-field` slots and throttling wire telemetry text updates to `>= 300ms`), and migrate `smoothRates` by `from->to` key when `topoSig` changes.
   - Implement Canvas 2D fiber-optic renderer (`syncGeometry`, `stepFrame` with `dt <= 0.05`, `profile.fps` frame pacing, triangular lateral spread `(Math.random() + Math.random() - 1) * 0.95`, `sineEnvelopeAlpha(t)`, spotlight multiplier `0.15` for dimmed edges, cached computed CSS theme colors refreshed on theme/data change, graceful clear on pause/lowPower/ambientOff/no-2d-context).
   - Add `.zd-topo-motion-btn` bound to `localStorage['zw-dash-topo-paused']` with `lowPower`/`ambientOff` disabled state.
   - Bind `zmotion.bindTilt` strictly to `.zd-cnc-frame` (not `.zd-node-twin`) and wire delegated spotlight hover/focus handlers on `.zd-topo-stage`.
   - Implement and export `destroyTopology(container)`.
2. In `drawer.js`:
   - Require `zwrt_dash.motion as zmotion`; track `var twinTilt = null;`, destroy previous handle before re-rendering/closing/destroying, and bind `zmotion.bindTilt(frameEl, { maxDeg: 3 })` onto `.zd-cnc-frame-lg` when `!opts.lowPower`.
3. In `overview.css`:
   - Style `.zd-topo-canvas`, `.zd-topo-motion-btn`, `.zd-topo-stage.has-spotlight .zd-node:not(.is-spot)` (`opacity: 0.28`, transition via `var(--zw-dur-med, 240ms) var(--zw-ease-smooth, cubic-bezier(0.22, 1, 0.36, 1))`), and `.zd-cnc-frame` subtle radial glare (`::after`, zero `backdrop-filter`).

- [ ] **Step 4: Run syntax and unit tests**

Run: `node --check htdocs/luci-static/resources/zwrt_dash/topology.js && node --check htdocs/luci-static/resources/zwrt_dash/drawer.js && python3 -m unittest tests/test_dash.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash add htdocs/luci-static/resources/zwrt_dash/topology.js htdocs/luci-static/resources/zwrt_dash/drawer.js htdocs/luci-static/resources/view/zwrt-dash/overview.css tests/test_dash.py
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash commit -m "feat(topology): Canvas 2D fiber-optic beams, persistent DOM, spotlight, and CNC tilt"
```

---

### Task 6: `luci-app-zwrt-dash` Imperative SVG Throughput Lanes & Radar AABB Labels + Spotlight

**Files:**
- Modify: `luci-app-zwrt-dash/htdocs/luci-static/resources/zwrt_dash/charts.js`
- Modify: `luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.css`
- Test: `luci-app-zwrt-dash/tests/test_dash.py`

**Interfaces:**
- Produces on `zwrt_dash.charts`:
  - `niceCeiling(maxVal, unit) -> number` (steps `1 / 1.5 / 2 / 2.5 / 5 / 10`)
  - `dampCeiling(prevCeil, targetCeil) -> number` (instant rise, `0.25` decay factor, snaps within `4%`)
  - `layoutRadarLabels(nodes, opts?) -> Array<{ mac, text, x, y, box: { x1, y1, x2, y2 }, anchor }>`
  - `renderThroughputLanes(container, lanes, tsHist, opts)` (imperative `setAttribute('d')` incremental update when `sig` matches, preserves active hover crosshair)
  - `renderWifiRadar(container, clients, radios, opts)` (zero-redraw `.has-spotlight`/`.is-spot`, AABB labels, preserves `_zdRadarHoverMac` across 3s polls and clears gracefully if MAC disconnects)
  - `destroyCharts(lanesHost, radarHost)` (clears cached DOM state & hover refs)

- [ ] **Step 1: Write failing tests in `luci-app-zwrt-dash/tests/test_dash.py`**

Extend `test_batch1_svg_charts_in_node` (or add `test_charts_imperative_svg_damping_and_radar_labels_in_node`) verifying:
1. **`niceCeiling` (`2.5` step)**: e.g. `maxVal = 2.6 * 1e6 / 8` bytes/s (~2.6 Mbps) → `niceCeiling` returns `5 Mbps` equivalent (`625000`); `maxVal = 2.0 * 1e6 / 8` (2.0 × 1.18 = 2.36 Mbps) → `2.5 Mbps` equivalent (`312500`).
2. **`dampCeiling`**:
   - Spike rise: `dampCeiling(1000, 5000) === 5000`;
   - Decay damping: `dampCeiling(5000, 1000) === 4000` (25% step toward target, not immediate drop to `1000`);
   - Snap threshold: `dampCeiling(1030, 1000) === 1000` (`(1030-1000)/1030 <= 0.04`).
3. **`layoutRadarLabels` + Review Focus #4 (16+ clustered clients at identical RSSI) & #5 (XSS)**:
   - Feed 18 clients clustered at `-62 dBm` (including 2 weak `-80 dBm` clients and a malicious alias `<script>alert(1)</script>`):
   - Placed label count `<= 8`, weak clients prioritized first;
   - Every placed label box is strictly inside `[4, 316] x [6, 254]`, does NOT overlap the center AP circle (`cx=160, cy=130, r=24`), and has **zero pairwise AABB overlap** with any other placed label;
   - Rendered radar label text escapes `<script>` safely.
4. **Imperative SVG throughput lanes + Review Focus #2 & #3**:
   - Render `area` lanes twice with updated series & active hover (`hoverRatio = 0.5`): assert `<svg>` and `<path data-role="rx-line">` keep exact DOM identity (`===`), `d` attribute updated, and crosshair tooltip stays visible with fresh rate values;
   - Switch `chartStyle` from `'area'` to `'bar'`: rebuilds cleanly and clears stale hover without throwing;
   - Call `destroyCharts(lanesHost, radarHost)` clears `_zdLanesState` and `_zdRadarHoverMac`.
5. **Radar zero-redraw spotlight + Review Focus #3 (disconnecting hovered MAC)**:
   - Hover MAC `aa:bb:cc:dd:ee:01` sets `.has-spotlight` on `.zd-radar-svg` and `.is-spot` on matching node + label without rebuilding SVG;
   - Re-render with that MAC still online: spotlight & HUD stay active with updated signal/rate;
   - Re-render with that MAC removed: `.has-spotlight` clears and HUD resets cleanly to default text without throwing.

- [ ] **Step 2: Run test to verify failure**

Run: `python3 -m unittest tests/test_dash.py`
Expected: FAIL (`dampCeiling` / `layoutRadarLabels` / `destroyCharts` missing).

- [ ] **Step 3: Implement imperative SVG lanes, Y-axis damping, radar AABB labels, and spotlight**

1. In `charts.js`:
   - Update `niceCeiling` scale steps to `1 / 1.5 / 2 / 2.5 / 5 / 10`.
   - Implement and export `dampCeiling(prevCeil, targetCeil)` and `layoutRadarLabels(nodes, opts)`.
   - Refactor `renderThroughputLanes` to maintain `container._zdLanesState` (`sig`, `ceilByKey`, `laneEls`, `hoverRatio`, `hoverClientX`, `hoverClientY`, `laneMeta`, `tsHist`, `unit`): when `sig` matches, imperatively patch stat `textContent`, `setAttribute('d', ...)` on `[data-role="rx-area|tx-area|rx-line|tx-line"]`, `cx`/`cy` on end dots (or `<g class="zd-bars-layer">` in `bar` mode), time axis labels, and re-run `showHover()` if `hoverRatio != null`. On `sig` mismatch, rebuild cleanly and reset hover state.
   - Refactor `renderWifiRadar` to render AABB-placed `<g class="zd-radar-lbl" data-mac="...">` labels, support `.has-spotlight`/`.is-spot` hover & focus without rebuilding SVG, preserve `_zdRadarHoverMac` across polls (incrementally updating existing SVG or seamlessly restoring spotlight & HUD for live MAC, and resetting cleanly when the MAC disconnects).
   - Export `destroyCharts(lanesHost, radarHost)`.
2. In `overview.css`:
   - Add `.zd-radar-svg.has-spotlight .zd-radar-node:not(.is-spot)` & `.zd-radar-lbl:not(.is-spot)` (`opacity: 0.18`, smooth transition via `--zw-dur-med`/`--zw-ease-smooth`) and compact `.zd-radar-lbl-txt` / `.zd-radar-lbl-bg` styling (zero `backdrop-filter`).

- [ ] **Step 4: Run syntax and unit tests**

Run: `node --check htdocs/luci-static/resources/zwrt_dash/charts.js && python3 -m unittest tests/test_dash.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash add htdocs/luci-static/resources/zwrt_dash/charts.js htdocs/luci-static/resources/view/zwrt-dash/overview.css tests/test_dash.py
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash commit -m "feat(charts): imperative SVG lane updates with Y-axis damping and radar AABB spotlight"
```

---

### Task 7: `luci-app-zwrt-dash` Lifecycle Wiring (`overview.js`), `v2.9.0` Releases & `OpenWRT-CI` Lock Sync

**Files:**
- Modify: `luci-app-zwrt-dash/htdocs/luci-static/resources/view/zwrt-dash/overview.js`
- Modify: `luci-app-zwrt-dash/Makefile` (`PKG_VERSION:=2.9.0`)
- Modify: `luci-app-zwrt-dash/tests/test_dash.py`
- Modify: `OpenWRT-CI/Profiles/packages.lock.json`

**Interfaces:**
- Consumes: `ztopo.destroyTopology(host)`, `zcharts.destroyCharts(lanesHost, radarHost)`.
- Updates `overview.js`:
  - `bindTopologyClicks()` uses single event delegation on `[data-zd="topo-host"]` guarded by `host._zdClickBound = true` (Review Focus #2);
  - Removes `lanesBusy` / `lanesDirty` / `radarBusy` / `radarDirty` hover-freeze guards (keeps `qualityBusy` for the non-incremental quality heatmap);
  - Calls `ztopo.destroyTopology(topoHost)` and `zcharts.destroyCharts(lanesHost, radarHost)` inside `cleanupView()`;
  - Updates CSS cache-buster query string from `?v=2.8.0` to `?v=2.9.0`.

- [ ] **Step 1: Update failing contract tests in `luci-app-zwrt-dash/tests/test_dash.py`**

Update `test_package_layout_makefile_menu_acl_and_assets` and `test_frontend_js_syntax_and_contracts`:
- Expect `PKG_VERSION:=2.9.0` in `Makefile` and `?v=2.9.0` in `overview.js` (keep `zwrt-dash.uc` untouched per Global Constraint #1);
- Replace old `"lanesBusy"` assertion with assertions verifying single-delegation `_zdClickBound`, `destroyTopology`, `destroyCharts`, and absence of `lanesBusy`/`radarBusy` freeze gates in `overview.js`.

- [ ] **Step 2: Run test to verify failure**

Run: `python3 -m unittest tests/test_dash.py`
Expected: FAIL (`PKG_VERSION:=2.9.0` / `destroyTopology` / `_zdClickBound` missing).

- [ ] **Step 3: Wire `overview.js` lifecycle & bump `Makefile` to `2.9.0`**

1. In `overview.js`:
   - Change CSS query string to `?v=2.9.0`;
   - Remove `lanesBusy`/`lanesDirty`/`radarBusy`/`radarDirty` declarations, guards, and mouse/focus hover-freeze listeners on `lanesHostEl` and `rHostEl` (preserve `qualityBusy`/`qualityDirty` on `qHostEl`);
   - Refactor `bindTopologyClicks()` into a single delegated `click` listener on `topo-host` guarded by `if (host._zdClickBound) return; host._zdClickBound = true;` using `ev.target.closest('.zd-node')`;
   - In `cleanupView()`, call `ztopo.destroyTopology(root.querySelector('[data-zd="topo-host"]'))` and `zcharts.destroyCharts(root.querySelector('[data-zd="lanes-host"]'), root.querySelector('[data-zd="radar-host"]'))`.
2. Bump `PKG_VERSION:=2.9.0` in `luci-app-zwrt-dash/Makefile`.

- [ ] **Step 4: Run full local verification for BOTH repos**

Run in parallel/chain:
- `luci-theme-zwrt`: `python3 scripts/build_bundle.py --check && node tests/test_firewall_models.mjs && python3 -m unittest tests/test_theme.py`
- `luci-app-zwrt-dash`: `python3 -m unittest tests/test_dash.py`
Expected: 100% PASS in both repos, zero warnings, zero `backdrop-filter` in `overview.css`.

- [ ] **Step 5: Commit `luci-app-zwrt-dash` changes**

```bash
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash add Makefile htdocs/luci-static/resources/view/zwrt-dash/overview.js tests/test_dash.py
git -C /Users/zhouxiaomei/.gemini/antigravity/scratch/luci-app-zwrt-dash commit -m "feat(overview): wire single-delegation topology, live incremental hover, and teardown (v2.9.0)"
```

- [ ] **Step 6: Push, tag `v2.9.0` & verify GitHub Actions CI for both repos, then sync `OpenWRT-CI`**

*(Only run after final whole-branch code review passes!)*
1. Push `main` + tag `v2.9.0` + GitHub Release for `AA9skillz-BN/luci-theme-zwrt` and `AA9skillz-BN/luci-app-zwrt-dash`; watch both repos' GitHub Actions CI runs to 100% SUCCESS.
2. Update `OpenWRT-CI/Profiles/packages.lock.json` (`luci-theme-zwrt` & `luci-app-zwrt-dash` commit SHAs & `v2.9.0` tags), commit & push `OpenWRT-CI`, and verify `BUILD-CHECKS.yml` reaches 100% SUCCESS.
