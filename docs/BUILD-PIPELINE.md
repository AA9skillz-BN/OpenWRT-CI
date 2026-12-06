# AP3000M 构建流程

入口工作流 [AP3000M.yml](../.github/workflows/AP3000M.yml) 调用独立可复用的 [DEVICE-CORE.yml](../.github/workflows/DEVICE-CORE.yml)（原 TR3000 512MB 已退役，完整代码归档于标签 `archive/tr3000-512-final`）。README 不作为构建配置来源。

## 构建入口总览

| 工作流 | 适用场景 | 典型耗时 | 发布门禁 |
| --- | --- | --- | --- |
| [AP3000M.yml](../.github/workflows/AP3000M.yml) | 完整源码编译（内核 / 包清单 / 插件更新 / 源码补丁） | 暖缓存 ~15–25 分钟 | `prepare-release` 预检 + 独立 `publish` job（`release-evidence.py`） |
| [AP3000M-Fast-Repack.yml](../.github/workflows/AP3000M-Fast-Repack.yml) | 仅改 `Profiles/AP3000M.json` 带 `source` 键的运行时脚本、LuCI OTA 或包增删 | ~1–3 分钟 | `actions_evidence` 校验基线 + `fwtool` + `required_packages` + 独立 `publish` job |
| [RELEASE-EXISTING.yml](../.github/workflows/RELEASE-EXISTING.yml) | 将已验收的 `BUILD_ONLY` Artifact 晋升为正式 Release | ~30 秒 | `actions_evidence` + `release-evidence.py` |
| [Refresh-Locks.yml](../.github/workflows/Refresh-Locks.yml) | 从绿灯 `AP3000M.yml` 构建的 `firmware` Artifact 自动提 PR 刷新版本锁 | ~1 分钟 | `actions_evidence` + 锁契约测试 + PR 合并后自动触发完整 `BUILD-CHECKS.yml` |
| [BUILD-CHECKS.yml](../.github/workflows/BUILD-CHECKS.yml) | 双层回归门禁（Fast Offline Gate + 按路径触发的带缓存 Integration Suite） | 常规 ~30 秒 / 含集成 ~2 分钟 | 每次 push `main` 均须通过，作为所有发布路径的前置门禁 |

## 完整构建阶段与失败条件

1. **前置门禁与不可变标签（`prepare-release`）**：正式发布模式下先核对同 SHA 的 `Build logic checks` 通过，再生成统一时间戳与标签并预留指向当前 `HEAD` 的 Git tag；编译失败且无对应 Release 时由 `cleanup-build-tag` 自动回收。
2. **宿主环境准备**：固定 `ubuntu-24.04`；`TEST=true` 仅安装 `gawk libncurses-dev llvm` 并跳过 LLVM BPF 编译冒烟（保持 `.config` 与完整构建完全一致以支持 `PREVIEW_RUN_ID` 复现）；完整构建安装精简后的 `.github/scripts/build-host-packages.txt`。
3. **主源码与精简 feeds**：默认 `SOURCE_MODE=latest`，可选 `locked` 按 `Profiles/sources.lock.json` 校验完整 SHA；`device-sources.py` 自动排除未启用的 `video`、`pon_drivers`、`pon_userspace`、`routing`、`telephony` feeds。
4. **插件并行拉取与适配预检**：按 `Profiles/AP3000M.json` 与 `Profiles/packages.lock.json`（其中 `viking` 按 `subdirectories` 仅提取 4 个实际使用的包）并行解析/拉取插件；`PLUGIN_MODE=auto` 在隔离临时目录验证适配钩子，单插件不兼容时自动回退绿锁并记录 `compatibility.txt`。`Scripts/Handles.sh` 以 fail-fast 幂等方式应用公共上游修复。
5. **机型钩子与单一真源投放**：独立 bash 进程执行 `Scripts/AP3000M/private.sh`（OpenClash 静态内核、TurboACC、系统默认值、单机型 ImageBuilder 补丁、风扇/FM350 结构锚点补丁，再调用 `.github/scripts/ap3000m_assets.py stage-base-files` 统一投放运行时文件、rc.d 软链、构建标签、`sysupgrade.conf` 保留项与 `luci-app-ap3000m-dash`；ZWRT 主题 `luci-theme-zwrt` 与通用 OTA `luci-app-zwrt-ota` 均通过 `Profiles/packages.lock.json` 独立拉取并预检）。
6. **配置合并与 Kconfig 闸门**：`device-build.py merge` 统一合并 `Config/BASE.txt`、`Config/Features/*.txt`、`Config/AP3000M.txt`、可选 `Config/PRIVATE.txt` 及手动 `WRT_PACKAGE`；`Settings.sh` 配置默认 IP/主机名/主题与 `wifi-defaults.py`；`prepare-build-host.sh` 配置宿主 Go/Python/LLVM；`defconfig` 同时校验退出码、Kconfig 日志错误、单设备选择与全部 `required_packages`。
7. **缓存恢复、下载与编译**：恢复 Rust 工具链、下载缓存（`./wrt/dl`）、`.ccache`、Cargo crate 缓存与精确 Toolchain v4 缓存，刷新 Rust 链接与 `ccache`（1.5 GiB），执行 `make download -j8` 与并行编译（失败保留 30 分钟串行 `V=sc` 日志）。仅在有实际变更时保存 `dl` 与 `.ccache`。
8. **镜像与载荷验收**：校验唯一 `sysupgrade.bin`、匹配 manifest 及全部 `required_packages`、`fwtool -i` 设备与 `mediatek/filogic` 目标标识、FIT 默认 DTB `compatible`、实际 squashfs 中的全部 `required_files`（含字节一致性、权限、ELF 架构、菜单指向的 LuCI 视图、构建标签及 `forbidden_files` 禁止残留）。
9. **分层产物与独立发布**：
   * Release 附件（`wrt/upload/`）精简为固件 `.bin`、`Config-*.txt`、manifest、`sha256sums`、`zwrt-ota` + `zwrt-ota-update.json`（从编译期拉取的 `luci-app-zwrt-ota` 提取并校验 `runtime-abi`）及核心锁/来源文件。
   * 大型诊断 JSON（`build-inputs.json`、`toolchain-inputs.json`、`verified-payload.json`、`config-resolution.json` 等）保留在 `build-reports-*` Artifact（7 天）；独立 ImageBuilder 归档（含 `source-lock.json`）保留在 `imagebuilder-*` Artifact（14 天）。
   * 独立 `publish` job 以 `contents: write` 权限核对 `BUILD-CHECKS`、本地校验和、标签、无同名 Release 后创建带流水线归属标记的 draft，逐项核对远端附件大小和 SHA-256 后公开；失败自动清理本次草稿。

## 配置与插件维护

* `Config/BASE.txt`、`Config/Features/*.txt`、`Config/AP3000M.txt` 保持零重复声明；已移除与 AP3000M 硬件无关的 PCIe SATA/NVMe、原始 NAND、USB 音频栈及冗余 `kmod-fs-ksmbd` 包。
* `excluded_feed_packages` 仅排除上游存在 Kconfig 递归依赖的 `luci-app-fwknopd` 与 `squeezelite`。
* `UPSTREAM-CANARY.yml` 每日巡检主源码锚点、`feeds/packages` 的 Python/Rust 宿主工具锚点、受适配插件最新分支以及 `MetaCubeX/mihomo` 最新正式版，漂移时维护去重 Issue 提醒。
* `Auto-Clean.yml` 每天香港时间 05:21 保留每渠道最近 3 个 Release 并附带 `--cleanup-tag` 清理旧 tag，同时回收失败超 24 小时的流水线草稿。

## 缓存策略摘要

详细设计见 [工具链与构建缓存设计](TOOLCHAIN-CACHE.md)：
* **Toolchain v4**：精准收窄宿主包种子与活跃内核分支输入，单次指纹计算，按 target 保留当前 + 最新 2 代。
* **Downloads `dl`**：`make download -j8`，仅在新增 tarball 时保存新缓存。
* **`.ccache`（上限 1.5 GiB）**：统一使用 OpenWrt 宿主 `ccache`，仅在 `cache_miss > 0` 时保存。
* **Rust 工具链 & Cargo**：按 feed Rust 版本缓存 `~/.rustup/toolchains/...`，按 `Cargo.lock` 摘要缓存 crate。

## 本地验证

```sh
python3 .github/scripts/check-shell-syntax.py
node --check Scripts/AP3000M/luci-app-ap3000m-dash/htdocs/luci-static/resources/view/ap3000m-dash/overview.js
python3 .github/scripts/run-build-tests.py --tier fast
python3 .github/scripts/run-build-tests.py --tier integration
```
