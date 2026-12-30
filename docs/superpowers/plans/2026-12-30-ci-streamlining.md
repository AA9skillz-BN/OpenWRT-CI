# OpenWRT-CI 减负与高效构建优化 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut AP3000M CI build time from 109 min to ~20–30 min warm / ~55 min cold, eliminate cache bloat and silent toolchain seal failures, automate green-lock advancement (A1), auto-expand the 13 ZWRT plugins' verification/repack file lists from source roots, and remove the unused L2 `SDK-IB-CORE` track.

**Architecture:** Delivered in two gated batches inside `AA9skillz-BN/OpenWRT-CI`. Batch 1 (Tasks 1–4) fixes `toolchain_cache.py` (`noop.sh`/`xxdi.pl` + conditional Rust inputs), disables unused upstream Rust host tools in `Config/BASE.txt`, upgrades `ccache`/`dl-v2` and adds `prune_ci_caches.py`, refreshes `Profiles/*.lock.json` from green run `#52552093134`, deletes legacy feed-Rust compatibility, wires `Refresh-Locks.yml` `workflow_run` auto-trigger, and fixes `package-size-report.py` manifest selection — verified on live `BUILD-CHECKS`, `Upstream Canary`, and an `AP3000M` (`BUILD_ONLY=true`) run. Batch 2 (Tasks 5–6) introduces `required_plugin_roots` + shared `expand_plugin_root_files()` across `device_assets.py`, `device_image.py`, `device-repack.py`, and `device-build.py`, and removes unused `SDK-IB-CORE.yml`/`sdk-ib-build.py` — verified on `BUILD-CHECKS` and a live `FAST-REPACK` (`BUILD_ONLY=true`) run.

**Tech Stack:** Python 3.12 (stdlib + PyYAML), Bash, GitHub Actions YAML, OpenWrt/ImmortalWrt Make/Kconfig, `unittest`, `gh` CLI.

**Spec:** `docs/superpowers/specs/2026-12-30-ci-streamlining-design.md`

## Global Constraints

- Never touch production router `192.168.88.1`.
- Preserve 100% of firmware verification & publication isolation gates: DTB compatible/UBI check, ELF 183 checks (`clash_meta`, `fm350d`), LuCI `menu.d` view existence & byte verification, `forbidden_files`, and strict `core` (read-only) vs `publish` (write) job isolation.
- Preserve `FAST-REPACK.yml` and `AP3000M.yml`'s `SOURCE_MODE` (`latest` default, `locked` emergency) & `PLUGIN_MODE` (`auto` default, `latest`, `locked`).
- Run local Python tests via `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest ...` and shell checks via `python3 .github/scripts/check-shell-syntax.py`; never leave `__pycache__` committed.
- Execute Batch 1 and verify live CI (`Build logic checks`, `Upstream Canary`, `AP3000M` `BUILD_ONLY=true`) BEFORE starting Batch 2.

## Review Focus

- `toolchain_cache.py` with `rust` absent vs present in `tools-y`: edits to `tools/rust/Makefile`, `tools/bindgen/Makefile`, or `include/rust-values.mk` must NOT invalidate when `rust` is absent, while editing `tools/Makefile` to enable `CONFIG_USE_RUST_TOOLCHAIN` MUST invalidate immediately; `ldconfig -> scripts/noop.sh` and `xxd -> scripts/xxdi.pl` must seal and restore cleanly. (Pinned in Task 1)
- `prune_ci_caches.py` multi-profile safety & idempotency: `ci-rustup-*` must keep the newest 1 entry *per profile*, dry-run must delete nothing, and concurrent `404` during `gh cache delete` must be tolerated cleanly. (Pinned in Task 2)
- `Refresh-Locks.yml` `workflow_run` vs `workflow_dispatch` contract: `workflow_run` must exit 0 with `::notice::` on `TEST=true`, `BUILD_ONLY=true` (publish skipped), or alternate upstream (`openwrt/openwrt`), while manual `workflow_dispatch` must still fail loudly on mismatched URL/branch. (Pinned in Task 3)
- `package-size-report.py` manifest disambiguation: `bin/targets/.../packages/Packages.manifest` must be ignored in favor of the image `.manifest`, and a tree containing only `Packages.manifest` must report `installed_count == 0`. (Pinned in Task 4)
- `expand_plugin_root_files` & `FAST-REPACK` `mode=base` parity: hidden/cache files (`.DS_Store`, `__pycache__`) inside plugin dirs must be skipped, executable bits must match OpenWrt install rules, and `verify_repacked_image()` in `mode=base` (offline, no overlay) must still verify all 13 plugins' `menu_path` + `luci_view_entry` JS views + `fm350d` ELF 183. (Pinned in Task 5)

---

## Batch 1 — Speedup, Cache Hygiene, A1 Lock Automation, and Size Report

### Task 1: Fix Toolchain Cache Sealing (`noop.sh`/`xxdi.pl`), Gate Rust Inputs on `tools-y`, and Disable Unused Upstream Rust Host Tools

**Files:**
- Modify: `.github/scripts/toolchain_cache.py`
- Modify: `Config/BASE.txt`
- Modify: `.github/workflows/DEVICE-CORE.yml`
- Modify: `docs/TOOLCHAIN-CACHE.md`
- Test: `.github/scripts/test_toolchain_cache.py`

**Interfaces:**
- Consumes: `toolchain_cache.TOOLCHAIN_SCRIPTS`, `toolchain_cache.input_paths(tree, values)`, `toolchain_cache.fingerprint(tree, ...)`
- Produces:
  - `toolchain_cache.TOOLCHAIN_SCRIPTS` containing `"scripts/noop.sh"` and `"scripts/xxdi.pl"`
  - `toolchain_cache.TOOLCHAIN_RUST_INPUTS = ("scripts/rust-cc-wrapper.sh", "scripts/rust-target-wrapper.sh", "include/rust-values.mk", "include/rust-host-build.mk")`
  - `toolchain_cache.INACTIVE_RUST_TOOL_DIRS = ("tools/rust/", "tools/bindgen/", "tools/cbindgen/", "tools/corrosion/", "tools/sccache/")`
  - `Config/BASE.txt` setting `CONFIG_RUST_TOOLCHAINOPTS=y` and `CONFIG_RUST_TOOLCHAIN_NONE=y`

- [ ] **Step 1: Write failing tests in `.github/scripts/test_toolchain_cache.py`**

Add two test methods to `ToolchainCacheTests` (and update `test_core_rust_wrapper_symlinks_and_rust_values_are_cached_inputs` to set `self.values["tools-y"] = "rust"` when testing active core-Rust caching):
1. `test_noop_and_xxdi_host_symlinks_seal_and_restore`: creates `scripts/noop.sh`, `scripts/xxdi.pl`, calls `self.setup_installed()`, creates symlinks `staging_dir/host/bin/ldconfig -> ../../../scripts/noop.sh` and `staging_dir/host/bin/xxd -> ../../../scripts/xxdi.pl`, asserts `cache.seal()` and `cache.restore(..., True)` validate cleanly.
2. `test_inactive_rust_tools_do_not_invalidate_when_rust_disabled_but_enabling_does`: puts `tools/rust/Makefile`, `tools/bindgen/Makefile`, `tools/cbindgen/Makefile`, `tools/corrosion/Makefile`, `include/rust-values.mk`, `scripts/rust-cc-wrapper.sh` with `self.values["tools-y"] = "cmake"`; asserts mutating `tools/rust/Makefile`, `tools/bindgen/Makefile`, `include/rust-values.mk`, `scripts/rust-cc-wrapper.sh` does NOT change `self.key()`, whereas adding `$(CONFIG_USE_RUST_TOOLCHAIN)` to `tools/Makefile` or adding `"rust"` to `self.values["tools-y"]` DOES change `self.key()`.
3. Assert `DEVICE-CORE.yml` `Seal Installed Toolchain Cache` step emits `::warning::` on failure while retaining `continue-on-error: true`, and `Config/BASE.txt` sets `CONFIG_RUST_TOOLCHAINOPTS=y` and `CONFIG_RUST_TOOLCHAIN_NONE=y`.

- [ ] **Step 2: Run targeted tests to verify RED failures**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_toolchain_cache.ToolchainCacheTests.test_noop_and_xxdi_host_symlinks_seal_and_restore test_toolchain_cache.ToolchainCacheTests.test_inactive_rust_tools_do_not_invalidate_when_rust_disabled_but_enabling_does -v`
Expected: FAIL (`InstalledLinksError` on `noop.sh`/`xxdi.pl`; `AssertionError` on inactive `tools/rust` invalidating key).

- [ ] **Step 3: Implement minimal GREEN changes**

- In `.github/scripts/toolchain_cache.py`:
  - Add `"scripts/noop.sh"`, `"scripts/xxdi.pl"` to `TOOLCHAIN_SCRIPTS`.
  - Define `TOOLCHAIN_RUST_INPUTS` and `INACTIVE_RUST_TOOL_DIRS`.
  - In `input_paths(tree, values)`: determine `rust_enabled = "rust" in (values.get("tools-y") or "").split()`; append `TOOLCHAIN_RUST_INPUTS` only when `rust_enabled`; when `not rust_enabled`, filter `INACTIVE_RUST_TOOL_DIRS` out of the `git ls-files` `paths` set (before adding discovered `MAKEFILE_LIST` files, so any file actually included by Make is still covered).
- In `Config/BASE.txt`: append `CONFIG_RUST_TOOLCHAINOPTS=y` and `CONFIG_RUST_TOOLCHAIN_NONE=y` with concise Chinese comment.
- In `.github/workflows/DEVICE-CORE.yml` `Seal Installed Toolchain Cache`: wrap `run:` with `|| { echo "::warning::Toolchain cache seal failed; see build-reports/toolchain-links-rejected.json"; exit 1; }`.
- Update `docs/TOOLCHAIN-CACHE.md` to document `noop.sh`/`xxdi.pl` and conditional Rust input tracking.

- [ ] **Step 4: Run tests to verify GREEN**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_toolchain_cache.ToolchainCacheTests.test_noop_and_xxdi_host_symlinks_seal_and_restore test_toolchain_cache.ToolchainCacheTests.test_inactive_rust_tools_do_not_invalidate_when_rust_disabled_but_enabling_does test_toolchain_cache.ToolchainCacheTests.test_core_rust_wrapper_symlinks_and_rust_values_are_cached_inputs test_toolchain_cache.ToolchainCacheTests.test_packages_devices_feeds_plugins_and_rust_do_not_invalidate test_pipeline_contracts -v`
Expected: All PASS (0 failures).

- [ ] **Step 5: Commit Task 1**

```bash
git add .github/scripts/toolchain_cache.py .github/scripts/test_toolchain_cache.py Config/BASE.txt .github/workflows/DEVICE-CORE.yml docs/TOOLCHAIN-CACHE.md
git commit -m "ci: fix toolchain cache seal links and skip unused host Rust tools"
```

---

### Task 2: Expand `ccache` to 2.5G, Self-Compact `dl-v2` Cache, and Prune Stale CI Caches

**Files:**
- Create: `.github/scripts/prune_ci_caches.py`
- Create: `.github/scripts/test_prune_ci_caches.py`
- Modify: `.github/scripts/device-build.py` (`download_key`)
- Modify: `.github/scripts/refresh-rust-links.sh` (`CCACHE_MAXSIZE`)
- Modify: `.github/workflows/DEVICE-CORE.yml` (`CCACHE_MAXSIZE`, `dl-v2-` restore-key, `DL_CACHE_MAX_MB` pre-download compaction, invoke `prune_ci_caches.py --apply` in `device-cache-rollover`)
- Modify: `.github/workflows/Auto-Clean.yml` (`actions: write` permission + run `prune_ci_caches.py`)
- Modify: `.github/scripts/test_device_build.py`

**Interfaces:**
- Consumes: `gh cache list` / `gh cache delete` CLI, `DEVICE-CORE.yml` env `CCACHE_MAXSIZE` / `DL_CACHE_MAX_MB`
- Produces:
  - `prune_ci_caches.select_deletions(entries: list[dict]) -> list[dict]`
  - `prune_ci_caches.main(argv=None) -> int` (`--repo`, `--apply`, `--ref` optional)
  - `device-build.py` `download_key(...)` returning `f"{prefix}-dl-v2-{digest}"`

- [ ] **Step 1: Write failing tests in `.github/scripts/test_prune_ci_caches.py` and `.github/scripts/test_device_build.py`**

In `test_prune_ci_caches.py`:
1. `test_select_deletions_keeps_newest_per_prefix_and_per_rustup_profile`: verifies `ci-test-cache-v1-*` (keeps newest 1), `ci-integration-cargo-*` (keeps newest 1), `ci-ucode-*` (keeps newest 1), `ci-rustup-ubuntu2404-AP3000M-1.99.1` vs `1.96.1` (deletes `1.96.1`), and `ci-rustup-ubuntu2404-OTHER-1.99.1` (preserved untouched!), while NEVER touching `wrt-v2-*` or `wrt-v3-toolchain-*`.
2. `test_main_dry_run_vs_apply_and_tolerates_404`: verifies dry-run calls `gh cache list` only; `--apply` calls `gh cache delete` and ignores 404 stderr.
3. `test_workflows_wire_ccache_2_5g_dl_v2_and_ci_cache_pruning`: parses `DEVICE-CORE.yml`, `refresh-rust-links.sh`, and `Auto-Clean.yml` to verify `CCACHE_MAXSIZE: '2.5G'`, `${CCACHE_MAXSIZE:-2.5G}`, `-dl-v2-` restore-key, `DL_CACHE_MAX_MB` compaction logic (executes the compaction shell snippet on a temp `./dl` directory exceeding a 1 MB test threshold and confirms it empties `./dl` and forces `dl_changed=true`), `prune_ci_caches.py --apply` in `device-cache-rollover`, and `actions: write` + `prune_ci_caches.py` in `Auto-Clean.yml`.

In `test_device_build.py`:
4. Assert `build.download_key(...)` starts with `f"{prefix}-dl-v2-"`.

- [ ] **Step 2: Run tests to verify RED failures**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_prune_ci_caches test_device_build.DeviceContractTests.test_download_identity_tracks_effective_snapshots_config_and_patched_recipes -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'prune_ci_caches'` and `-dl-v2-` prefix mismatch).

- [ ] **Step 3: Implement `prune_ci_caches.py`, `dl-v2` compaction, `ccache 2.5G`, and workflow wiring**

- Create `.github/scripts/prune_ci_caches.py`:
  - Prefixes managed: `ci-test-cache-v1-`, `ci-integration-cargo-`, `ci-ucode-`, and `ci-rustup-` (grouped by `re.match(r"^(ci-rustup-[^-]+-[^-]+)-", key)` so each `(os, profile)` retains its newest 1 entry).
  - Never matches `wrt-v2-*` or `wrt-v3-toolchain-*`.
  - CLI: `--repo` (default `$GITHUB_REPOSITORY`), `--ref` (optional), `--apply` (default preview-only). Handles `404` on delete gracefully.
- Update `.github/scripts/device-build.py`: `download_key` returns `prefix + "-dl-v2-" + toolchain_cache.json_digest(inputs)`.
- Update `.github/scripts/refresh-rust-links.sh`: `${CCACHE_MAXSIZE:-2.5G}`.
- Update `.github/workflows/DEVICE-CORE.yml`:
  - `CCACHE_MAXSIZE: '2.5G'`
  - `Restore Downloads` `restore-keys: ${{steps.device-cache.outputs.prefix}}-dl-v2-`
  - `Download Packages`: check `dl_mb=$(du -sm ./dl | awk '{print $1}')`; if `[ "$dl_mb" -gt "${DL_CACHE_MAX_MB:-2048}" ]`, echo notice, clear `./dl/*`, set `dl_compacted=true`, and mark `dl_changed=true` when `dl_compacted=true` or file list changed.
  - `device-cache-rollover`: add a `continue-on-error: true` step running `python3 .github/scripts/prune_ci_caches.py --apply`.
- Update `.github/workflows/Auto-Clean.yml`: change `actions: read` → `actions: write`, and add a step running `python3 .github/scripts/prune_ci_caches.py --apply` when `$APPLY = true` else dry-run.

- [ ] **Step 4: Run tests and shell syntax check to verify GREEN**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_prune_ci_caches test_device_build test_plugin_modes test_pipeline_contracts -v && uv run --with pyyaml python3 .github/scripts/check-shell-syntax.py`
Expected: All PASS.

- [ ] **Step 5: Commit Task 2**

```bash
git add .github/scripts/prune_ci_caches.py .github/scripts/test_prune_ci_caches.py .github/scripts/device-build.py .github/scripts/test_device_build.py .github/scripts/refresh-rust-links.sh .github/workflows/DEVICE-CORE.yml .github/workflows/Auto-Clean.yml
git commit -m "ci: expand ccache, self-compact dl-v2 cache, and prune stale CI caches"
```

---

### Task 3: Execute Scheme A1 — Refresh Locks from `#52552093134`, Remove Legacy Feed-Rust Compatibility, and Auto-Trigger `Refresh-Locks.yml`

**Files:**
- Modify: `Profiles/sources.lock.json`, `Profiles/packages.lock.json`, `Profiles/openclash-core.lock.json`
- Delete: `.github/scripts/rust-prebuilt.mk`
- Modify: `.github/workflows/DEVICE-CORE.yml` (`Resolve Rust Version`)
- Modify: `.github/scripts/prepare-rust.sh`
- Modify: `.github/scripts/upstream-canary.py`
- Modify: `.github/scripts/refresh-locks.py` (`--skip-mismatched-source` + `SourceMismatchSkip`)
- Modify: `.github/workflows/Refresh-Locks.yml` (`workflow_run` trigger + publish-job gate + `--skip-mismatched-source`)
- Modify: `.github/scripts/test_rust_toolchain_setup.py`, `.github/scripts/test_upstream_canary.py`, `.github/scripts/test_refresh_locks.py`, `docs/TOOLCHAIN-CACHE.md`

**Interfaces:**
- Consumes: `/tmp/fw-52552093134/wrt/upload/{source-lock.json,packages.lock.json,openclash-core.json}` (from verified green run `#52552093134`)
- Produces:
  - `refresh-locks.py`: `--skip-mismatched-source` CLI flag; `SourceMismatchError(ValueError)` raised on URL/branch mismatch in `refresh_sources_lock` (skipped cleanly with exit 0 + `::notice::` ONLY when `--skip-mismatched-source` is passed; still raises/exits non-zero by default).
  - Pure core-Rust `prepare-rust.sh`, `DEVICE-CORE.yml` `rust-ver`, and `upstream-canary.py` (`check_source_anchors` requires core Rust; `check_packages_feed_anchors(sources_lock)` checks `python3` only).
  - `Refresh-Locks.yml` supporting both `workflow_run` (published `AP3000M` runs on `main`) and manual `workflow_dispatch`.

- [ ] **Step 1: Write failing tests in `test_rust_toolchain_setup.py`, `test_upstream_canary.py`, and `test_refresh_locks.py`**

1. In `test_rust_toolchain_setup.py`:
   - Assert `.github/scripts/rust-prebuilt.mk` does NOT exist.
   - Update `DeviceCoreRustVersionStepTests` & `PrepareRustScriptTests`: core `include/rust-values.mk` succeeds; a legacy-only tree (only `feeds/packages/lang/rust/Makefile`, no `include/rust-values.mk`) now fails cleanly with non-zero exit code.
2. In `test_upstream_canary.py`:
   - Assert `check_source_anchors()` raises (404 or ValueError) when `include/rust-values.mk` is missing or malformed; `check_packages_feed_anchors(locks)` succeeds when `lang/rust/Makefile` is 404 (no `require_rust` kwarg needed).
3. In `test_refresh_locks.py`:
   - `test_skip_mismatched_source_flag_skips_cleanly_while_default_still_fails`: verifies `refresh-locks.py --reports <dir> --skip-mismatched-source` exits 0 on `openwrt/openwrt@main` mismatch without modifying `Profiles/sources.lock.json`, while omitting `--skip-mismatched-source` exits non-zero.
   - `test_refresh_workflow_auto_triggers_only_on_published_ap3000m_runs`: parses `Refresh-Locks.yml`, verifies `on.workflow_run` targets `workflows: ["AP3000M"]`, `branches: ["main"]`, `types: ["completed"]`, verifies `jobs.refresh.if` requires `conclusion == 'success'` for `workflow_run`, and verifies the publish-job gate step skips cleanly when `Publish verified device artifact` is `skipped` (simulating `TEST=true` / `BUILD_ONLY=true` via stubbed `gh` CLI).

- [ ] **Step 2: Run tests to verify RED failures**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_rust_toolchain_setup test_upstream_canary test_refresh_locks -v`
Expected: FAIL on all new assertions (`rust-prebuilt.mk` still exists, legacy feed still accepted, `--skip-mismatched-source` unrecognized, `workflow_run` missing).

- [ ] **Step 3: Apply Scheme A1 changes and refresh lock files from `#52552093134`**

- Run `python3 .github/scripts/refresh-locks.py --repo . --reports /tmp/fw-52552093134/wrt/upload` to update `Profiles/sources.lock.json`, `Profiles/packages.lock.json`, `Profiles/openclash-core.lock.json` cleanly from verified green run `#52552093134`.
- Delete `.github/scripts/rust-prebuilt.mk`.
- Simplify `DEVICE-CORE.yml` `Resolve Rust Version` and `.github/scripts/prepare-rust.sh` to core `include/rust-values.mk` only.
- Simplify `.github/scripts/upstream-canary.py`: `check_core_rust_anchors` always required in `check_source_anchors`; `check_packages_feed_anchors(sources_lock)` checks `lang/python/python3/Makefile` only.
- Update `.github/scripts/refresh-locks.py`: add `SourceMismatchError(ValueError)` and `--skip-mismatched-source` flag.
- Update `.github/workflows/Refresh-Locks.yml`: add `workflow_run` trigger, gate job on `workflow_dispatch || conclusion == 'success'`, add step checking `Publish verified device artifact` job succeeded in `workflow_run` mode (sets `should_run=false` + `::notice::` otherwise), and pass `--skip-mismatched-source` in `workflow_run` mode.
- Update `docs/TOOLCHAIN-CACHE.md` removing legacy feed-Rust mention.

- [ ] **Step 4: Run tests and shell syntax check to verify GREEN**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_rust_toolchain_setup test_upstream_canary test_refresh_locks test_pipeline_contracts test_device_build -v && uv run --with pyyaml python3 .github/scripts/check-shell-syntax.py`
Expected: All PASS.

- [ ] **Step 5: Commit Task 3**

```bash
git add Profiles/sources.lock.json Profiles/packages.lock.json Profiles/openclash-core.lock.json .github/scripts/prepare-rust.sh .github/scripts/upstream-canary.py .github/scripts/refresh-locks.py .github/scripts/test_rust_toolchain_setup.py .github/scripts/test_upstream_canary.py .github/scripts/test_refresh_locks.py .github/workflows/DEVICE-CORE.yml .github/workflows/Refresh-Locks.yml docs/TOOLCHAIN-CACHE.md
git rm .github/scripts/rust-prebuilt.mk
git commit -m "ci: adopt core-Rust single layout and auto-refresh green locks (A1)"
```

---

### Task 4: Fix `package-size-report.py` Image Manifest Selection & Verify Batch 1 Live on GitHub Actions

**Files:**
- Modify: `.github/scripts/package-size-report.py`
- Modify: `.github/scripts/test_package_size_report.py`

**Interfaces:**
- Consumes: `bin/targets/<target>/<subtarget>/*.manifest`
- Produces: `package-size-report.py` `find_image_manifest(targets_dir: Path) -> Path | None`

- [ ] **Step 1: Write failing test in `.github/scripts/test_package_size_report.py`**

Add `test_ignores_packages_index_manifest_in_favor_of_image_manifest`:
- Creates `bin/targets/mediatek/filogic/packages/Packages.manifest` (containing `Package: foo\nDescription: a - b\n`) AND `bin/targets/mediatek/filogic/zwrt-snapshot-r0-b84931d-mediatek-filogic.manifest` + matching `.apk` files.
- Asserts `build_report()` selects `zwrt-snapshot-...manifest` (NOT `Packages.manifest`) and reports exact `installed_count` and `matched_archive_count`.
- Also verifies a tree with ONLY `packages/Packages.manifest` reports `installed_count == 0` and `manifest is None`.

- [ ] **Step 2: Run test to verify RED failure**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_package_size_report -v`
Expected: FAIL (`Packages.manifest` selected first alphabetically).

- [ ] **Step 3: Implement `find_image_manifest(targets_dir)` in `.github/scripts/package-size-report.py`**

Filter out `p.name == "Packages.manifest"` and any manifest under a `"packages"` directory component; prefer manifests residing in the same directory as a `*sysupgrade*` image if multiple exist.

- [ ] **Step 4: Run tests to verify GREEN & commit Task 4**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_package_size_report -v`
Expected: PASS.

```bash
git add .github/scripts/package-size-report.py .github/scripts/test_package_size_report.py
git commit -m "fix(ci): ignore Packages.manifest index when auditing firmware package sizes"
```

- [ ] **Step 5: Batch 1 Gate — Push & Verify Live CI (`Build logic checks`, `Upstream Canary`, and `AP3000M` `BUILD_ONLY=true`)**

1. Clean `/tmp/report-52552093134` and `/tmp/fw-52552093134`.
2. Push `main`, watch `Build logic checks` (both `Fast offline gate` and `Upstream & compilation integration tests`, including `test_toolchain_upstream.py` on new core-Rust `b84931d5`) to 100% `success`.
3. Trigger `UPSTREAM-CANARY.yml` (`FAIL_ON_DRIFT=true`) and confirm `success`.
4. Trigger `AP3000M.yml` with `BUILD_ONLY=true` and confirm:
   - `Seal Installed Toolchain Cache` succeeds and saves `wrt-v3-toolchain-mediatek-filogic-*` (0 rejected links!)
   - `tools/rust`, `tools/bindgen`, `tools/cbindgen`, `tools/corrosion` are NOT compiled in `parallel.tsv`
   - `dl-v2` cache is saved well below 2 GB (vs 3.54 GB previously)
   - `package-sizes.md` lists real installed count & Top-20 `.apk` packages
   - `device-cache-rollover` prunes stale `ci-test-cache-v1-*` / `ci-rustup-*-1.96.1` caches cleanly.

---

## Batch 2 — Auto-Expanded Plugin Verification & Unused `SDK-IB-CORE` Removal

### Task 5: Introduce `required_plugin_roots` + Shared `expand_plugin_root_files()` Across `DEVICE-CORE` and `FAST-REPACK`

**Files:**
- Modify: `.github/scripts/device_assets.py`
- Modify: `.github/scripts/device_image.py`
- Modify: `.github/scripts/device-repack.py`
- Modify: `.github/workflows/FAST-REPACK.yml`
- Modify: `.github/scripts/device-build.py`
- Modify: `Profiles/AP3000M.json`
- Modify: `.github/scripts/test_device_repack.py`, `.github/scripts/test_pipeline_contracts.py`, and ZWRT integration tests (`test_zwrt_theme.py`, `test_zwrt_dash_integration.py`, `test_zwrt_ota_integration.py`, `test_zwrt_fancontrol_integration.py`, `test_zwrt_turboacc_integration.py`, `test_zwrt_fm350_integration.py`, `test_zwrt_suite_b1_b5_integration.py`, `test_zwrt_store_fix_integration.py`)

**Interfaces:**
- Consumes: `Profiles/AP3000M.json["required_plugin_roots"]` entries `{key, build_root, menu_path, luci_view_entry, executable_paths?, non_executable_paths?, exclude_paths?}`
- Produces:
  - `device_assets.expand_plugin_root_files(tree: Path, spec: dict) -> list[dict]`
  - `device_assets.resolve_required_files(profile: dict, tree: Path | None = None) -> list[dict]`
  - `device-repack.py` `stage_external_plugin(...)` recording `"staged_entries"` into `repack-plugins.json`, and `verify_repacked_image(..., plugins_meta=None)` (`--plugins-meta` CLI flag in `FAST-REPACK.yml`)

- [ ] **Step 1: Verify 100% parity against all 13 live ZWRT plugin repositories before editing**

Run a one-off read-only verification script cloning/checking the 13 locked plugin commits (from `Profiles/packages.lock.json`) against current `Profiles/AP3000M.json["required_files"]` to confirm every single file path and executable flag matches 1-to-1 (recording any plugin-specific `exclude_paths` or `non_executable_paths` exceptions if found).

- [ ] **Step 2: Write failing tests for `expand_plugin_root_files`, `resolve_required_files`, and `FAST-REPACK` `mode=base` + synced verification**

In `test_device_repack.py` and `test_pipeline_contracts.py`:
1. `test_expand_plugin_root_files_maps_root_htdocs_ucode_skips_hidden_and_binds_menu`: builds a mock plugin tree with `root/usr/sbin/tool`, `root/etc/config/app`, `root/usr/share/luci/menu.d/app.json`, `htdocs/luci-static/resources/view/app/overview.js`, `ucode/template/themes/app/header.ut`, plus `.DS_Store` and `__pycache__/x.pyc`; verifies exact mapped paths, executable flags, menu binding, and hidden-file exclusion.
2. `test_verify_payload_expands_required_plugin_roots_with_tree_and_checks_menus_without_tree`: verifies `device_image.verify_payload()` byte-checks expanded plugin files when `tree` is given, and checks `menu_path` + `luci_view_entry` view existence when `tree` is `None` (offline `mode=base` repack).
3. `test_stage_and_verify_repacked_image_checks_synced_bytes_and_base_menus`: verifies `stage_external_plugin()` emits `staged_entries` into `repack-plugins.json`, `verify_repacked_image(..., plugins_meta=...)` byte-verifies synced plugin files against overlay AND verifies unsynced (`mode=base` / `zwrt-fm350`) plugins' `menu_path` + `luci_view_entry` views + `fm350d` ELF 183.

- [ ] **Step 3: Run tests to verify RED failures**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_device_repack test_pipeline_contracts -v`
Expected: FAIL (`AttributeError: module 'device_assets' has no attribute 'expand_plugin_root_files'`).

- [ ] **Step 4: Implement `expand_plugin_root_files`, `resolve_required_files`, `FAST-REPACK` wiring, and slim `Profiles/AP3000M.json` + `ZWRT_REQUIRED_FILES`**

- Implement `expand_plugin_root_files()` & `resolve_required_files()` in `device_assets.py`.
- Wire `device_image.py` `verify_payload()` to use `resolve_required_files(data, tree=tree)`.
- Wire `device-repack.py` `stage_external_plugin()` & `verify_repacked_image()` + pass `--plugins-meta` in `FAST-REPACK.yml`.
- Migrate the 13 ZWRT plugins in `Profiles/AP3000M.json` from ~900 hand-written lines in `required_files` to 13 concise entries in `required_plugin_roots` (keeping device files, OpenClash, `ucitrack`, `fm350d` ELF 183, `config_generate`, `dhcp`, `mac80211.uc`, and `rc.d` symlinks explicit in `required_files`).
- Trim `device-build.py` `ZWRT_REQUIRED_FILES` to structural entry anchors (`Makefile`, `menu.d`, `rpcd/ucode`, plus `fm350` Cargo files and `fancontrol` kernel module files) while retaining `_check_makefile_install_blocks`.
- Update ZWRT integration tests to validate `required_plugin_roots` / `resolve_required_files`.

- [ ] **Step 5: Run full offline suite to verify GREEN & commit Task 5**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_device_repack test_pipeline_contracts test_device_build test_zwrt_theme test_zwrt_dash_integration test_zwrt_ota_integration test_zwrt_fancontrol_integration test_zwrt_turboacc_integration test_zwrt_fm350_integration test_zwrt_suite_b1_b5_integration test_zwrt_store_fix_integration test_upstream_canary -v`
Expected: All PASS.

```bash
git add .github/scripts/device_assets.py .github/scripts/device_image.py .github/scripts/device-repack.py .github/scripts/device-build.py .github/workflows/FAST-REPACK.yml Profiles/AP3000M.json .github/scripts/test_*.py
git commit -m "refactor(ci): auto-expand ZWRT plugin files across full build and fast repack"
```

---

### Task 6: Remove Unused `SDK-IB-CORE` Track & Final Whole-Branch Review + Live Verification

**Files:**
- Delete: `.github/workflows/SDK-IB-CORE.yml`, `.github/scripts/sdk-ib-build.py`, `.github/scripts/test_sdk_ib_build.py`
- Modify: `.github/scripts/test_pipeline_contracts.py`, `.github/scripts/test_release_drafts.py`, `.github/scripts/test_release_recovery.py`, `.github/scripts/test_multi_device_framework.py`
- Modify: `AGENTS.md`, `README.md`, `Scripts/README.md`, `docs/BUILD-PIPELINE.md`, `docs/OTA-DESIGN.md`

**Interfaces:**
- Consumes: remaining workflows (`DEVICE-CORE.yml`, `FAST-REPACK.yml`, `RELEASE-EXISTING.yml`)
- Produces: clean 2-track pipeline with zero `SDK-IB-CORE` references.

- [ ] **Step 1: Update contract tests to assert `SDK-IB-CORE.yml` is removed and all devices use `DEVICE-CORE.yml`**

Update `test_pipeline_contracts.py`, `test_release_drafts.py`, `test_release_recovery.py`, and `test_multi_device_framework.py` to remove `SDK-IB-CORE.yml` from workflow lists and assert `not (REPO / ".github/workflows/SDK-IB-CORE.yml").exists()`.

- [ ] **Step 2: Run updated tests to verify RED failure**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_pipeline_contracts test_release_drafts test_release_recovery test_multi_device_framework -v`
Expected: FAIL (`SDK-IB-CORE.yml` still exists).

- [ ] **Step 3: Delete `SDK-IB-CORE` files and update documentation**

Remove `.github/workflows/SDK-IB-CORE.yml`, `.github/scripts/sdk-ib-build.py`, `.github/scripts/test_sdk_ib_build.py`; update `AGENTS.md`, `README.md`, `Scripts/README.md`, `docs/BUILD-PIPELINE.md`, `docs/OTA-DESIGN.md`. Verify via grep that zero stale `SDK-IB-CORE` / `sdk-ib-build` references remain.

- [ ] **Step 4: Run tests and shell syntax check to verify GREEN & commit Task 6**

Run: `PYTHONPATH=.github/scripts PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml python3 -m unittest test_pipeline_contracts test_release_drafts test_release_recovery test_multi_device_framework -v && uv run --with pyyaml python3 .github/scripts/check-shell-syntax.py`
Expected: All PASS.

```bash
git rm .github/workflows/SDK-IB-CORE.yml .github/scripts/sdk-ib-build.py .github/scripts/test_sdk_ib_build.py
git add .github/scripts/test_pipeline_contracts.py .github/scripts/test_release_drafts.py .github/scripts/test_release_recovery.py .github/scripts/test_multi_device_framework.py AGENTS.md README.md Scripts/README.md docs/BUILD-PIPELINE.md docs/OTA-DESIGN.md
git commit -m "chore(ci): remove unused SDK-IB-CORE workflow and scaffolding"
```

- [ ] **Step 5: Final Whole-Branch Review & Batch 2 Live CI Gate**

1. Run a fresh senior code reviewer (`pro` model) over the full diff against the spec + Review Focus; fix any Critical/Important findings via TDD in one pass.
2. Push `main`, confirm `Build logic checks` (offline + integration) 100% `success`.
3. Trigger `FAST-REPACK.yml` (`BUILD_ONLY=true`) and confirm 2–3 min `success` with auto-expanded verification passing 100%.
