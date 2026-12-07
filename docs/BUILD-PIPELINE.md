# ZWRT 多机型构建流程与三层轨道

本仓库采用 **声明式多机型 + 三层构建轨道** 架构：薄机型入口（如 [AP3000M.yml](../.github/workflows/AP3000M.yml)）调用隔离权限的可复用核心 [DEVICE-CORE.yml](../.github/workflows/DEVICE-CORE.yml) 或 [SDK-IB-CORE.yml](../.github/workflows/SDK-IB-CORE.yml)，所有已声明机型共享统一的 [FAST-REPACK.yml](../.github/workflows/FAST-REPACK.yml) 重打包、发布证据门禁、绿锁刷新与自动清理。README 不作为构建配置来源。

## 构建入口与三层轨道总览

| 工作流 | 层级 / 适用场景 | 典型耗时 | 发布门禁 |
| --- | --- | --- | --- |
| [FAST-REPACK.yml](../.github/workflows/FAST-REPACK.yml) | **L1 统一极速重打包**：更新 `Devices/<DEVICE>/files/` 运行时脚本、5 个 ZWRT 外置插件（`ZWRT_PLUGINS_MODE` + `PLUGIN_OVERRIDES`）或包增删 | ~1–3 分钟 | `actions_evidence` 校验基线 + `fwtool` + `required_packages` + 独立 `publish` job |
| [SDK-IB-CORE.yml](../.github/workflows/SDK-IB-CORE.yml) | **L2 官方 SDK + ImageBuilder 轨道**：上游已收录、不改内核的稳定分支机型（下载并按 `sha256sums` 校验官方 SDK/IB，仅编外置插件） | ~5–8 分钟 | `prepare-release` 预检 + 独立 `publish` job（`release-evidence.py`） |
| [DEVICE-CORE.yml](../.github/workflows/DEVICE-CORE.yml)（经 [AP3000M.yml](../.github/workflows/AP3000M.yml) 等薄入口调用） | **L3 完整源码编译**：主线跟踪、源码补丁或非上游硬件（自动应用 `Devices/<DEVICE>/target-patches/*.patch`） | 暖缓存 ~15–25 分钟 | `prepare-release` 预检 + 独立 `publish` job（`release-evidence.py`） |
| [RELEASE-EXISTING.yml](../.github/workflows/RELEASE-EXISTING.yml) | 将已验收的 `BUILD_ONLY` Artifact 按原提交晋升为正式 Release（支持 L2 & L3 全部机型） | ~30 秒 | `actions_evidence` + `release-evidence.py` |
| [Refresh-Locks.yml](../.github/workflows/Refresh-Locks.yml) | 从任意机型绿灯构建的 `firmware` Artifact 自动提 PR 刷新版本锁 | ~1 分钟 | `actions_evidence` + 锁契约测试 + PR 合并后自动触发完整 `BUILD-CHECKS.yml` |
| [BUILD-CHECKS.yml](../.github/workflows/BUILD-CHECKS.yml) | 双层回归门禁（Fast Offline Gate + 按路径触发的带缓存 Integration Suite） | 常规 ~30 秒 / 含集成 ~2 分钟 | 每次 push `main` 均须通过，作为所有发布路径的前置门禁 |

## L3 完整构建阶段与失败条件（`DEVICE-CORE.yml`）

1. **前置门禁与不可变标签（`prepare-release`）**：正式发布模式下先核对同 SHA 的 `Build logic checks` 通过，再生成统一时间戳与标签并预留指向当前 `HEAD` 的 Git tag；编译失败且无对应 Release 时由 `cleanup-build-tag` 自动回收。
2. **宿主环境准备**：固定 `ubuntu-24.04`；`TEST=true` 仅安装 `gawk libncurses-dev llvm` 保持与完整构建一致的 `.config` 快照；完整构建安装精简后的 `.github/scripts/build-host-packages.txt`。
3. **主源码与精简 feeds**：默认 `SOURCE_MODE=latest`，可选 `locked` 按 `Profiles/sources.lock.json`（支持 `source_channel` 复用与机型键回退）校验完整 SHA；`device-sources.py` 自动排除未启用的 `video`、`pon_drivers`、`pon_userspace`、`routing`、`telephony` feeds。
4. **插件并行拉取与适配预检**：按 `Profiles/<DEVICE>.json` 与 `Profiles/packages.lock.json` 并行解析/拉取全部 5 个 ZWRT 独立套件（`zwrt`、`zwrt-dash`、`zwrt-ota`、`zwrt-fancontrol`、`zwrt-turboacc`）及其他第三方插件；`PLUGIN_MODE=auto` 在隔离临时目录执行结构与 `plugin_hooks` 预检，单插件不兼容时自动回退绿锁并记录 `compatibility.txt`。
5. **非上游补丁与机型钩子**：
   * 先运行 `.github/scripts/apply-target-patches.py`，按字典序检验并应用 `Devices/<DEVICE>/target-patches/*.patch`（上游已收录机型自动跳过），记录 SHA-256 到 `target-patches.json`。
   * 再解析并执行 `Devices/<DEVICE>/hooks/private.sh`（如 AP3000M 的多架构 `openclash-core.py`、`system-defaults.py`、`device-repack.py patch-ib`、FM350 锚点修复及 `device_assets.py stage-base-files`）；未提供钩子的机型由核心直接调用 `device_assets.py stage-base-files`。
6. **配置合并与 Kconfig 闸门**：`device-build.py merge` 统一合并 `Config/BASE.txt`、`Config/Features/*.txt`、`Devices/<DEVICE>/config.txt`、可选 `Config/PRIVATE.txt` 及手动 `WRT_PACKAGE`；`Settings.sh` 按机型声明配置默认 IP/主机名/主题与 `wifi-defaults.py`；`defconfig` 校验退出码、Kconfig 日志错误、单设备选择、目标平台符号与全部 `required_packages`。
7. **缓存恢复、下载与编译**：恢复按机型隔离的 Rust 工具链、下载缓存（`./wrt/dl`）、`.ccache`（1.5 GiB）、Cargo crate 缓存与精确 Toolchain v4 缓存，执行 `make download -j8` 与并行编译（失败保留 30 分钟串行 `V=sc` 日志）。
8. **镜像与载荷验收**：按 `Profiles/<DEVICE>.json` 声明的 `target/subtarget`、`image_format`、`supported_device`、`required_packages`、`required_files`、`forbidden_files` 验收最终产物、`fwtool -i` 元数据、FIT/DTB 与实际 squashfs 字节。
9. **分层产物与独立发布**：
   * Release 附件（`wrt/upload/`）精简为固件、`Config-*.txt`、manifest、`sha256sums`、`zwrt-ota` + `zwrt-ota-update.json` 及核心版本记录（含 `target-patches.json`）。
   * 独立 `publish` job 以 `contents: write` 权限并 `sparse-checkout` `.github/scripts` 与 `Profiles` 核对 `BUILD-CHECKS`、本地校验和、标签后创建带归属标记 draft，逐项核对远端附件大小和 SHA-256 后公开；失败自动清理本次草稿。

## 缓存策略摘要

详细设计见 [工具链与构建缓存设计](TOOLCHAIN-CACHE.md)：
* **Toolchain v4**：精准收窄宿主包种子与活跃内核分支输入，单次指纹计算，按 target 保留当前 + 最新 2 代。
* **Downloads `dl`**：`make download -j8`，仅在新增 tarball 时保存新缓存。
* **`.ccache`（上限 1.5 GiB）**：统一使用 OpenWrt 宿主 `ccache`，仅在 `cache_miss > 0` 时保存。
* **Rust 工具链 & Cargo**：按机型与 feed Rust 版本缓存 `~/.rustup/toolchains/...`，按 `Cargo.lock` 摘要缓存 crate。
* **L2 官方 SDK + ImageBuilder 缓存**：按官方 `sha256sums` 精确摘要缓存归档，命中后跳过上游下载。

## 本地验证

```sh
python3 .github/scripts/check-shell-syntax.py
python3 .github/scripts/run-build-tests.py --tier fast
python3 .github/scripts/run-build-tests.py --tier integration
```
