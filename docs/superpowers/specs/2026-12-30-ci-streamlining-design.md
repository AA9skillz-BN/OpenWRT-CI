# OpenWRT-CI 减负与高效构建优化设计

- **日期**：2026-12-30
- **仓库**：`AA9skillz-BN/OpenWRT-CI`
- **基线证据**：AP3000M 绿灯运行 `#52552093134`（总耗时 109 分钟；`tools/ + toolchain/` 墙钟 2,655.6 秒 / 44.3 分钟；`ccache` 1.5 GB 满载 99.87%、327 次淘汰、命中率 35.91%；`dl` 缓存 3.54 GB；总缓存 5.66 GB / 60 条；`toolchain-links-rejected.json` 暴露 `scripts/noop.sh` 与 `scripts/xxdi.pl` 拒封；`package-sizes.json` 误读 `packages/Packages.manifest`）

---

## 1. 目标与非目标

### 目标
1. **消除工具链缓存静默失效**：修复 `toolchain_cache.py` 漏收录 `scripts/noop.sh` 与 `scripts/xxdi.pl` 的缺陷，使 `Seal Installed Toolchain Cache` 成功封存 `wrt-v3-toolchain-*`，将热构建中的 44 分钟 `tools/ + toolchain/` 编译降至接近 0 秒，并在封存失败时打印显式 `::warning::`（仍不阻断固件发布）。
2. **关闭无用上游 Rust 宿主工具链**：在 `Config/BASE.txt` 显式禁用不需要的 `tools/rust`、`tools/bindgen`、`tools/cbindgen`、`tools/corrosion`（`CONFIG_RUST_TOOLCHAINOPTS=y` + `CONFIG_RUST_TOOLCHAIN_NONE=y`），同时保留 runner `rustup` 编译 `luci-app-zwrt-fm350`（实测 23.1 秒），且仅当 `tools-y` 含 `rust` 时才将 Rust 脚本/规则计入 `toolchain_cache.py` 输入，彻底避免上游 Rust 变动触发全量工具链冷编译。
3. **缓存扩容、瘦身与配额治理**：
   - 将 `CCACHE_MAXSIZE` 从 `1.5G` 提升至 `2.5G`（覆盖 `DEVICE-CORE.yml` 与 `refresh-rust-links.sh` 默认值）。
   - 为 `./wrt/dl` 引入安全自愈上限（`DL_CACHE_MAX_MB=2048`，并升级 `dl` 缓存命名空间至 `dl-v2-`）：超过上限时在 `make download -j8` 前清空旧目录，由 OpenWrt 精准重拉当前配置所需 tarball（从 3.54 GB 压回 ~800 MB）。
   - 清理 `ci-test-cache-v1-*`、`ci-integration-cargo-*`、`ci-rustup-*`、`ci-ucode-*` 历史僵尸缓存（每个前缀仅保留最新 1 条），纳入 `roll-device-cache.py` 与每日 `Auto-Clean.yml`。
4. **落地单架构追新 + 绿锁全自动（方案 A1）**：
   - 用 `#52552093134` 绿灯产物刷新 `Profiles/sources.lock.json`、`Profiles/packages.lock.json`、`Profiles/openclash-core.lock.json` 到新版核心 Rust 主线。
   - 删除旧版 `feeds/packages/lang/rust` 兼容分支与 `.github/scripts/rust-prebuilt.mk`，`DEVICE-CORE.yml`、`prepare-rust.sh`、`upstream-canary.py` 回归纯核心 Rust 单架构。
   - 保留 `AP3000M.yml` 的默认 `SOURCE_MODE=latest` / `PLUGIN_MODE=auto` 以及应急 `locked` 下拉入口。
   - 为 `Refresh-Locks.yml` 增加 `workflow_run` 自动触发（`AP3000M` 在 `main` 成功完成后自动跳过 `TEST=true` 等无固件产物的运行，并自动创建/更新 `chore/refresh-locks` PR）。
5. **修复包体积审计报告**：修复 `package-size-report.py` 误选 `bin/targets/.../packages/Packages.manifest` 的问题，确保正确解析固件 `.manifest` 与 `.apk`/`.ipk` 归档。
6. **消除插件文件校验清单三处重复手写**：在 `Profiles/AP3000M.json` 引入 `required_plugin_roots`，由共享展开器自动展开 13 个 ZWRT 自研插件的 `root/`、`htdocs/`、`ucode/` 文件，同时服务于 `device_image.py` 固件字节校验与 `device-repack.py` 快速重打包；将 `device-build.py` 的 `ZWRT_REQUIRED_FILES` 精简为关键结构锚点，减少日常改插件时对 `OpenWRT-CI` 的重复维护。
7. **移除闲置的 L2 `SDK-IB-CORE` 轨道**：删除 0 机型调用的 `SDK-IB-CORE.yml`、`sdk-ib-build.py`、`test_sdk_ib_build.py`，同步清理契约测试与文档（完整保留 `DEVICE-CORE.yml` 与 2 分钟 `FAST-REPACK.yml`）。

### 非目标与约束
- **不触碰生产路由器 `192.168.88.1`**。
- **不降低任何固件安全门禁强度**：DTB 校验、ELF 架构校验、LuCI `menu.d` 视图存在性与字节校验、`forbidden_files` 黑名单、发布权限隔离（`core` 只读、`publish` 独立写权限）全部 100% 保留。
- **不删除 `FAST-REPACK.yml` 或 `AP3000M.yml` 的 `locked` 应急选项**。
- **严格分两批提交与验证**：每批均遵循 TDD（先写失败测试 → 最小化实现 → 跑通 `BUILD-CHECKS.yml` 离线 + 集成门禁）；第一批完成后跑一次真实 `AP3000M` 构建实测验证工具链缓存封存与 `dl/` 瘦身效果，再落第二批。

---

## 2. 方案对比与决策

| 备选方案 | 核心做法 | 权衡 | 选择 |
| :--- | :--- | :--- | :---: |
| **方式 1（已选定）：分两批全量落地** | 第一批解决构建提速、缓存治理、方案 A1 与 `.apk` 报告；实测验证后再落第二批插件清单自动展开与 `SDK-IB-CORE` 清理 | 兼顾最大耗时收益与长期维护减负，两批独立回滚边界清晰 | **选定** |
| 方式 2：仅做第一批 | 只提速与自动化锁推进，保留 910 行手写 `AP3000M.json` 与闲置 `SDK-IB-CORE.yml` | 短期改动小，但每次增删插件 JS/CSS 仍需同步改 3 处文件 | 放弃 |
| 方式 3：纯 `latest` 彻底去锁 | 删除 `Profiles/*.lock.json` 与 `PLUGIN_MODE=auto` 回退 | 上游翻车无兜底，`BUILD-CHECKS` 集成测试失去确定性 | 放弃 |

---

## 3. 分批详细设计

### 第一批（Batch 1）：提速、缓存治理、方案 A1、体积报告修复

#### 3.1 `toolchain_cache.py` 修复封存与条件化 Rust 输入
- `TOOLCHAIN_SCRIPTS` 补充 `"scripts/noop.sh"`、`"scripts/xxdi.pl"`（解决 `staging_dir/host/bin/{ldconfig,xxd}` 软链拒封），并将 `"scripts/rust-cc-wrapper.sh"`、`"scripts/rust-target-wrapper.sh"` 移入 `TOOLCHAIN_RUST_INPUTS`（与 `"include/rust-values.mk"`、`"include/rust-host-build.mk"` 同组）。
- 在 `input_paths(tree, values)` 中按 `values.get("tools-y")` 精准控制 Rust 相关输入（**设计决策**）：
  - 若 `"rust" in tools_y`：将 `TOOLCHAIN_RUST_INPUTS` 全部纳入哈希输入，确保 `staging_dir/host/bin/rust-cc-wrapper` 软链通过封存且 Rust 版本/补丁变更正确触发缓存失效。
  - 若 `"rust" not in tools_y`（即启用 `CONFIG_RUST_TOOLCHAIN_NONE=y`）：不追加 `TOOLCHAIN_RUST_INPUTS`，且过滤掉非活跃的 `tools/{rust,bindgen,cbindgen,corrosion,sccache}/` 子目录（除非被 `MAKEFILE_LIST` 显式引入）；`tools/Makefile` 自身仍完整纳入哈希（确保重新开启 `CONFIG_USE_RUST_TOOLCHAIN` 立刻改变 `selected` 与 `tools-y` 并失效缓存）。
- 在 `DEVICE-CORE.yml` 的 `Seal Installed Toolchain Cache` 步骤中保留 `continue-on-error: true`（不阻断发布），但通过 `|| { echo "::warning::Toolchain cache seal failed; see build-reports/toolchain-links-rejected.json"; exit 1; }` 确保失败在 Actions Summary 醒目可见。

#### 3.2 `Config/BASE.txt` 关闭无用上游 Rust 宿主工具
- 在 `Config/BASE.txt` 追加：
  ```text
  # 关闭上游非必需 Rust 宿主工具链（bindgen/cbindgen/corrosion/tools/rust）；
  # fm350d 使用 CI runner rustup 直接交叉编译，避免白编重型宿主工具并减少工具链缓存体积与失效。
  CONFIG_RUST_TOOLCHAINOPTS=y
  CONFIG_RUST_TOOLCHAIN_NONE=y
  ```
- 关键校验：
  - `include/rust-values.mk` 在 ImmortalWrt 主线源码中无条件存在（不依赖 `CONFIG_USE_RUST_TOOLCHAIN`），因此 `Resolve Rust Version` 与 `prepare-rust.sh` 仍照常读取 `RUST_VERSION` 与 `RUSTC_TARGET_ARCH`，用 runner `rustup` 交叉编译 `fm350d`。
  - 现有 `device-build.py defconfig` + `check_config()` 会在构建早期验证所有 `required_packages` 均未被 `defconfig` 丢弃（确认 AP3000M 无任何包依赖 `@USE_RUST_TOOLCHAIN`）。
  - 注意：`include/rust-values.mk` 里的 `RUSTC_TARGET_ARCH` 计算不依赖 `CONFIG_USE_RUST_TOOLCHAIN`（仅依赖 `ARCH`、`REAL_GNU_TARGET_NAME` 等 `rules.mk` 变量），实测可由单测验证。

#### 3.3 `ccache` 扩容、`dl` 缓存自愈瘦身与僵尸缓存清理
- **`ccache` 扩容**：`DEVICE-CORE.yml` 中 `CCACHE_MAXSIZE: '2.5G'`，`refresh-rust-links.sh` 默认值同步为 `${CCACHE_MAXSIZE:-2.5G}`。
- **`dl` 缓存瘦身**：
  - `device-build.py` 中 `download_key()` 使用 `prefix + "-dl-v2-" + ...`，`DEVICE-CORE.yml` 的 `Restore Downloads` `restore-keys` 同步为 `${{steps.device-cache.outputs.prefix}}-dl-v2-`（首次即干净抛弃 3.54 GB 历史滚雪球缓存，直接生成 ~800 MB 精简缓存；同时 `roll-device-cache.py` 兼容清理遗留的 `-dl-` 与新 `-dl-v2-`）。
  - 在 `DEVICE-CORE.yml` 的 `Download Packages` 步骤前检查 `./dl` 占用空间（默认阈值 `DL_CACHE_MAX_MB=2048`）：若 `du -sm ./dl` 超过 2048 MB，自动打印提示并清空 `./dl`（保留空目录），随后执行 `make CARGO_HOME="$CARGO_HOME" download -j8` 精准回填当前版本 tarball，并标记 `dl_changed=true`。
- **僵尸 CI 缓存清理**：
  - 提取纯函数/脚本 `.github/scripts/prune_ci_caches.py`（或扩展 `roll-device-cache.py`）：按命名空间前缀（`ci-test-cache-v1-`、`ci-integration-cargo-`、`ci-rustup-`、`ci-ucode-`）列出缓存，每个前缀按 `createdAt` 倒序仅保留最新 1 条（对 `ci-rustup-` 按 `<profile>` 分组各留最新 1 条），删除更旧条目。
  - 同时在 `roll-device-cache.py` 中将 `dl` 清理匹配范围覆盖 `f"{prefix}-dl-"`（已自然覆盖 `-dl-` 与 `-dl-v2-`），并在 `Auto-Clean.yml`（补充 `actions: write` 权限）每日定时执行 `prune_ci_caches.py`（遵循同样的 `--apply` / 预览开关）。

#### 3.4 方案 A1：刷新绿锁 + 清理旧版 feed-Rust 兼容 + `Refresh-Locks.yml` 自动触发
- **刷新绿锁**：使用 `#52552093134` 产物更新 `Profiles/sources.lock.json`（`immortalwrt@b84931d5...`、`packages@2ae29a3b...`、`luci@d350e7c5...`）、`Profiles/packages.lock.json` 与 `Profiles/openclash-core.lock.json`（`mihomo v1.19.36`）。
- **移除旧版 feed-Rust 兼容代码**：
  - 删除 `.github/scripts/rust-prebuilt.mk`。
  - `DEVICE-CORE.yml` `Resolve Rust Version` 仅读取 `./wrt/include/rust-values.mk` 的 `RUST_VERSION:=` 并校验语义版本号。
  - `prepare-rust.sh` 仅读取 `include/rust-values.mk`（删除 `feeds/packages/lang/rust` 分支与 `ci-prebuilt.mk` 注入逻辑）。
  - `upstream-canary.py` 的 `check_source_anchors()` 必检 `include/rust-values.mk` 与 `tools/rust/Makefile`（不再把 404 当旧分支放行）；`check_packages_feed_anchors()` 仅检 `lang/python/python3/Makefile`。
  - 同步更新 `test_rust_toolchain_setup.py`、`test_upstream_canary.py` 与 `docs/TOOLCHAIN-CACHE.md`。
- **`Refresh-Locks.yml` 全自动推进**（**设计决策**）：
  - 增加 `workflow_run` 触发器：`workflows: ["AP3000M"]`、`types: [completed]`、`branches: [main]`，保留现有 `workflow_dispatch`。
  - Job 条件：`github.event_name == 'workflow_dispatch' || github.event.workflow_run.conclusion == 'success'`。
  - 在 `workflow_run` 自动模式下额外做两层静默过滤（不匹配时打印 `::notice::` 并退出 0，不误报红；手动 `workflow_dispatch` 仍保持严格报错）：
    1. 仅在本次 `AP3000M` 的 `publish` job（`Publish verified device artifact`）实际成功时才自动刷锁，自动跳过 `TEST=true` 配置预览与 `BUILD_ONLY=true` 实验性试编；
    2. 在调用 `refresh-locks.py` 时传入 `--skip-mismatched-source`（仅 `workflow_run` 启用）：若该次构建使用了非默认上游（如手动切到 `openwrt/openwrt@main`），输出 `::notice::` 正常跳过，不误红。
  - 通过过滤后照常调用 `refresh-locks.py --from-run "$RUN_ID"`、跑契约校验并自动创建/更新 `chore/refresh-locks` PR。

#### 3.5 修复 `package-size-report.py` 的 `.manifest` 筛选
- 在 `build_report()` 中筛选固件 manifest 时，排除名为 `Packages.manifest` 或位于 `packages/` 子目录下的仓库索引文件，优先匹配与 `sysupgrade` 镜像同级目录的 `*.manifest`。
- 在 `test_package_size_report.py` 补回归测试：同时存在 `bin/targets/mediatek/filogic/packages/Packages.manifest` 与 `bin/targets/mediatek/filogic/zwrt-snapshot-...manifest` 时必须选中后者。

---

### 第二批（Batch 2）：插件文件自动展开校验 + 移除闲置 `SDK-IB-CORE`

#### 3.6 `required_plugin_roots` 自动展开（单一真源）
- 在 `device_assets.py` 新增共享函数 `expand_plugin_root_files(tree, spec)` 与 `resolve_required_files(profile, tree=None)`：
  - 输入 `spec`：`{"key": "...", "build_root": "package/...", "menu_path": "/usr/share/luci/menu.d/....json", "luci_view_entry": "admin/...", "executable_paths": [...] (可选), "exclude_paths": [...] (可选)}`。
  - 目录映射规则（完全匹配 OpenWrt `luci.mk` 与 ZWRT 插件 `Makefile` 安装布局）：
    - `<build_root>/root/<rel>` → `/<rel>`
    - `<build_root>/htdocs/<rel>` → `/www/<rel>`
    - `<build_root>/ucode/<rel>` → `/usr/share/ucode/luci/<rel>`
  - 可执行位判定：满足以下任一条件则 `executable: True`：① 源文件具有 `+x` 权限（`st_mode & 0o111`）；② 目标路径位于 `/etc/init.d/`、`/etc/uci-defaults/`、`/usr/bin/`、`/usr/sbin/`、`/www/cgi-bin/`；③ 显式列在 `spec["executable_paths"]`。注：`exclude_paths` / `non_executable_paths` 支持极个别特例，且仅扫描普通文件（跳过 `.git`、隐藏临时文件、`__pycache__`）。
  - 自动挂载 LuCI 视图门禁：若 `spec` 声明了 `menu_path` + `luci_view_entry`，自动绑定到该 `menu.d` 文件并设置 `luci_view_build_root = "<build_root>/htdocs/luci-static/resources/view"`。
- **双端统一复用（含 `FAST-REPACK.yml` 完整校验契约，设计决策）**：
  - **`DEVICE-CORE.yml`（`device_image.py` `verify_payload()`）**：当 `tree is not None` 时调用 `resolve_required_files(data, tree=tree)`，自动展开 13 个插件的全部 `root/`、`htdocs/`、`ucode/` 文件并与显式 `required_files` 合并去重，逐字节核对 100% 安装文件与全部 `menu.d` LuCI 视图。
  - **`FAST-REPACK.yml`（`device-repack.py` `stage` + `verify`）**：
    1. `stage_external_plugin()` 优先按 `required_plugin_roots` 中匹配 `key == lock_key` 的 spec 展开并铺设到 overlay，同时把本次实际同步插件的展开条目清单（含 `path`、`executable`、`luci_view_entry`）写入 `repack-plugins.json`（`staged_entries`）；
    2. `verify_repacked_image()` 接收 `--plugins-meta repack-plugins.json`（兼容未传时的回退行为）：
       - 对本次**已同步插件**（`mode != "base"`）：以 overlay 目录为源，逐字节核对 `staged_entries` 中的全部文件与 LuCI 视图（等价 100% 字节校验）；
       - 对未同步插件（如 `zwrt-fm350` 或 `mode == "base"`）：不额外联网 clone（保持 `mode=base` 零网络依赖且 100% 兼容现有 `#52552093134` ImageBuilder Artifact），继续校验 `required_packages` 全部在 `.manifest` 中、`fm350d` 的 ELF 183 校验，以及 `required_plugin_roots` 中全部 13 个插件的 `menu_path` 存在性与 `luci_view_entry` 对应视图 JS 文件在 squashfs 中真实存在且非空！
  - **`device-build.py`**：`ZWRT_REQUIRED_FILES` 精简为每个插件的核心结构锚点（`Makefile`、`menu.d`、`rpcd/ucode` 入口，以及 `fm350` 的 `rust/Cargo.toml` + `Cargo.lock`、`fancontrol` 的 `airpi-gpio-fan/Makefile` + `src/airpi-gpio-fan.c`），继续保留 `Package/.../install` 单转义 `$$` 静态检查。
- **显式 `required_files` 精简保留范围**：
  - 全部 `Devices/AP3000M/files/` 下的设备文件（`source:` 项，供 `device_assets.py` 投放）；
  - OpenClash 专属文件（含 `clash_meta` ELF 183 校验）、`ucitrack`、`fm350d`（ELF 183 校验）、`config_generate`、`dhcp`、`mac80211.uc` 以及 `rc.d` 启动软链（`S80ucitrack`、`S90turboacc`、`S92zwrt-behav`、`S94ap3000m-fm350-prepare`、`S94zwrt-pbr`、`S96zwrt-fix`、`S99zwrt-ota-boot`）。
- **迁移前必须校验的零遗漏门禁**：编写自动化迁移验证（对照当前 `AP3000M.json` 与 13 个真实插件目录），确保展开后的文件路径集合 **100% 覆盖** 原先手写的每一个文件且无多余非安装文件混入（例如检查每个插件的 `Makefile` 确认 `root/`、`htdocs/`、`ucode/` 中不存在未安装文件）。

#### 3.7 移除 0 机型使用的 `SDK-IB-CORE` 轨道
- 删除文件：
  - `.github/workflows/SDK-IB-CORE.yml`
  - `.github/scripts/sdk-ib-build.py`
  - `.github/scripts/test_sdk_ib_build.py`
- 同步更新引用：
  - 契约测试：`test_pipeline_contracts.py`、`test_release_drafts.py`、`test_release_recovery.py`、`test_multi_device_framework.py`（仅移除 `SDK-IB-CORE.yml` 列表项，保留 `DEVICE-CORE.yml`、`RELEASE-EXISTING.yml`、`FAST-REPACK.yml` 全部隔离与发布校验）。
  - 文档：`AGENTS.md`、`README.md`、`Scripts/README.md`、`docs/BUILD-PIPELINE.md`、`docs/OTA-DESIGN.md`（同步为双轨道说明：`DEVICE-CORE.yml` 源码轨道 + `FAST-REPACK.yml` 快速重打包轨道）。

---

## 4. 验证策略

- **Batch 1 验证**：
  1. 严格 TDD（所有新行为先 RED 后 GREEN），本地跑通全量可运行单元测试与 `check-shell-syntax.py`；
  2. 推送 `main` 后确认 `Build logic checks`（含 `actionlint` + 离线快测 + `test_toolchain_upstream.py` 等全部集成测试）100% 绿灯；
  3. 触发 `Upstream Canary`（`FAIL_ON_DRIFT=true`）确认 100% 绿灯；
  4. 触发一次 `AP3000M` 构建（默认使用 `BUILD_ONLY=true` 仅校验产物与缓存封存，不向路由器 OTA 渠道重复推送同日 Release；**设计决策**），实测核对：`Seal Installed Toolchain Cache` 绿灯入库 `wrt-v3-toolchain-*`、`dl-v2` 瘦身至 ~1 GB、`tools/rust` 未编译、`package-sizes.md` 正常输出 Top-20 包体积。
- **Batch 2 验证**：
  1. 实测 13 个真实插件仓库的 `expand_plugin_root_files()` 输出与原 `AP3000M.json` 差异为 0 遗漏、0 误报；
  2. 跑通 `Build logic checks`（含 `test_device_repack.py`、`test_pipeline_contracts.py` 及所有 `test_zwrt_*_integration.py`）100% 绿灯；
  3. 触发一次 `FAST-REPACK.yml`（`BUILD_ONLY=true`）实测 2–3 分钟内通过自动展开后的全量 `verify_payload()` 校验。

---

## 5. 留给实现者决定的细节
- `prune_ci_caches.py` 具体放在独立模块还是合并进 `roll-device-cache.py` 复用（只要有完整单测且同时供 `device-cache-rollover` 与 `Auto-Clean.yml` 调用即可）。
- `test_zwrt_*_integration.py` 中原本直接查 `profile["required_files"]` 的测试断言，在 Batch 2 改为调用统一的 `resolve_required_files()` 或校验 `required_plugin_roots` 条目。
