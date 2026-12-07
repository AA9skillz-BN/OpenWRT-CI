# ZWRT · OpenWRT-CI

面向多机型的声明式 **ZWRT**（基于 ImmortalWrt / OpenWrt）固件自动化构建仓库（保留仓库名 `AA9skillz-BN/OpenWRT-CI` 以兼容已部署设备的 OTA 升级渠道）。当前在线维护机型为 **AirPi AP3000M**（原 Cudy TR3000 512MB 已退役，完整代码归档于标签 `archive/tr3000-512-final`，已有 Release 保持冻结不自动删除）。

[下载固件](https://github.com/AA9skillz-BN/OpenWRT-CI/releases) · [运行构建](https://github.com/AA9skillz-BN/OpenWRT-CI/actions) · [构建与多机型架构](docs/BUILD-PIPELINE.md) · [在线升级设计](docs/OTA-DESIGN.md) · [工具链缓存](docs/TOOLCHAIN-CACHE.md)

本页描述当前 `main` 的构建能力。已有 Release 不会随代码更新而改变；`BUILD_ONLY` 生成的测试固件在对应 Actions 运行的 Artifact 中，验收后才另行发布。

## ZWRT 独立插件生态（全部由 `Profiles/packages.lock.json` 锁定与预检）

| 插件 | 独立仓库 | 作用 |
| --- | --- | --- |
| `zwrt` | [AA9skillz-BN/luci-theme-zwrt](https://github.com/AA9skillz-BN/luci-theme-zwrt) | ZWRT 极光玻璃默认主题（内置 `系统 → ZWRT 主题设置`、壁纸与明暗双色适配） |
| `zwrt-dash` | [AA9skillz-BN/luci-app-zwrt-dash](https://github.com/AA9skillz-BN/luci-app-zwrt-dash) | ZWRT 通用多机型硬件仪表盘（按设备能力自动裁剪 5G/风扇/OTA/加速卡片） |
| `zwrt-ota` | [AA9skillz-BN/luci-app-zwrt-ota](https://github.com/AA9skillz-BN/luci-app-zwrt-ota) | ZWRT 通用一键在线升级系统（可视化界面、自定义保留、刷前检查、更新后脚本与离线回滚） |
| `zwrt-fancontrol` | [AA9skillz-BN/luci-app-zwrt-fancontrol](https://github.com/AA9skillz-BN/luci-app-zwrt-fancontrol) | ZWRT 通用多源智能风扇温控（纯 ucode + 可选 `kmod-airpi-gpio-fan` 内核驱动与曲线编辑器） |
| `zwrt-turboacc` | [AA9skillz-BN/luci-app-zwrt-turboacc](https://github.com/AA9skillz-BN/luci-app-zwrt-turboacc) | ZWRT 通用网络加速中心（原生适配 ImmortalWrt `fw4`/nftables、FullCone、WED、BBR、Packet Steering） |

## 机型与默认设置

| 机型 | 构建入口 | 构建轨道 | 默认源码 / 分支 | 默认后台 | Wi-Fi / 密码 | 详细说明 |
| --- | --- | --- | --- | --- | --- | --- |
| AirPi AP3000M | [AP3000M](.github/workflows/AP3000M.yml) | L3 源码（`DEVICE-CORE.yml`） | [immortalwrt/immortalwrt](https://github.com/immortalwrt/immortalwrt) / `master` | `192.168.10.1` | `AP3000M` / `12345678` | [AP3000M](docs/AP3000M.md) |

新建无线配置时，国家码默认为 `CN`，2.4 GHz 使用 `HE20` + WPA2-PSK / CCMP，5 GHz 使用 `HE80` + WPA2/WPA3 混合模式（`sae-mixed`、`uapsd=0`）；默认搭载完整 ZWRT 独立套件（`luci-theme-zwrt` + `luci-app-zwrt-dash` + `luci-app-zwrt-ota` + `luci-app-zwrt-fancontrol` + `luci-app-zwrt-turboacc`，并保留官方 `Aurora` 主题备用）。保留配置升级时，后台地址和 Wi-Fi 等以恢复的用户配置为准。

## 三层构建轨道与使用方法

### 1. L1 统一极速重打包（`FAST-REPACK.yml`，1–3 分钟）

仅修改 `Devices/<DEVICE>/files/` 运行时脚本、外置 ZWRT 纯数据插件（`zwrt` / `zwrt-dash` / `zwrt-ota` / `zwrt-fancontrol` / `zwrt-turboacc`）或包增删时，无需重跑源码编译：
进入 **Actions → FAST-REPACK → Run workflow**，选择 `DEVICE`（如 `AP3000M`），填入最近一次 `main` 绿灯构建的 `BASE_RUN_ID`（14 天内含 `imagebuilder-<DEVICE>-*` Artifact），通过 `ZWRT_PLUGINS_MODE`（默认 `auto`，亦可用 `PLUGIN_OVERRIDES` 如 `zwrt=locked,zwrt-dash=base` 单独覆写）同步 5 个 ZWRT 独立插件，经 `required_packages`、`fwtool -i` 及 FIT/DTB/squashfs 校验后出包；勾选 `PUBLISH=true` 时走完整 `release-evidence.py` 隔离门禁发布。

> 注：修改内核、C/Rust 二进制或源码补丁（`system-defaults.py`、`wifi-defaults.py`、`kmod-*`、`fm350d`）时需运行对应机型的完整构建工作流。

### 2. L2 官方 SDK + ImageBuilder 轨道（`SDK-IB-CORE.yml`，5–8 分钟）

适用于未来新增的**上游已收录稳定分支机型**（如 ImmortalWrt / OpenWrt 稳定版 x86_64 软路由或常见 ARM 路由，无需改内核）：工作流从上游官方镜像拉取并按 `sha256sums` 精确核验官方 SDK 与 ImageBuilder，仅用 SDK 编译外置/ZWRT 插件（`.ipk`/`.apk`），再用官方 ImageBuilder 合成固件并复用与 `DEVICE-CORE.yml` 完全一致的隔离发布门禁与 `RELEASE-EXISTING.yml` 晋升链。

### 3. L3 完整源码编译（`DEVICE-CORE.yml`，如 `AP3000M.yml`）

适用于主线跟踪、需要源码补丁或非上游机型（通过 `Devices/<DEVICE>/target-patches/*.patch` 自动有序打补丁）。进入 **Actions → AP3000M → Run workflow**：

| 参数 | 默认值 | 作用 |
| --- | --- | --- |
| `SOURCE` | `immortalwrt/immortalwrt` | 源码仓库，格式为 `owner/repo` |
| `BRANCH` | `master` | 源码分支（OpenWrt 上游主线填 `main`） |
| `SOURCE_MODE` | `latest` | 跟随所选源码和 feeds 上游；可选 `locked` 使用源码版本锁 |
| `PLUGIN_MODE` | `auto` | 优先跟随各插件分支，已覆盖的适配检查不兼容时逐插件回退；可选严格的 `latest` 或固定 `locked` |
| `PACKAGE` | 空 | 临时追加配置，例如 `CONFIG_PACKAGE_包名=y`；多项用字面量 `\n` 分隔 |
| `TEST` | `false` | 生成并校验配置，上传配置预览，不编译固件 |
| `PREVIEW_RUN_ID` | 空 | 完整构建可复用同机型、同分支、同 CI 提交的成功配置预览 |
| `BUILD_ONLY` | `false` | 设为 `true` 时，完整编译、校验并仅上传固件 Artifact |

推荐验证顺序：

| 模式 | `TEST` | `BUILD_ONLY` | 结果 |
| --- | --- | --- | --- |
| 配置预览 | `true` | 任意 | 检查 Kconfig、单设备及必需包，上传 `config-*` Artifact（保留 7 天） |
| 完整验证 | `false` | `true` | 编译并检查实际镜像，上传 `firmware-*` 与 `imagebuilder-*` Artifact |
| 编译并发布 | `false` | `false` | 验证通过后，由独立发布 job 创建 Release |

`SOURCE_MODE` 与 `PLUGIN_MODE` 独立，默认分别为 `latest` 与 `auto`：

| `SOURCE_MODE` | `PLUGIN_MODE` | 主源码 / feeds | 单独拉取的第三方插件 |
| --- | --- | --- | --- |
| `locked` | `locked` | 使用源码版本锁 | 使用插件版本锁 |
| `locked` | `latest` | 使用源码版本锁 | 跟随插件分支 |
| `latest` | `locked` | 跟随所选源码和 feeds | 使用插件版本锁 |
| `latest` | `latest` | 跟随所选源码和 feeds | 严格跟随插件分支 |
| `latest` / `locked` | `auto` | 按源码模式处理 | 逐插件预检，遇适配不兼容时回退到锁提交 |

* `SOURCE_MODE=locked` 要求 `SOURCE` / `BRANCH` 与 [sources.lock.json](Profiles/sources.lock.json) 一致；未启用的 `video` / `pon_*` / `routing` / `telephony` feeds 默认排除。
* 需要把一次绿灯完整编译的版本更新回锁文件时，运行 [Refresh-Locks.yml](.github/workflows/Refresh-Locks.yml) 自动提交 PR，合并到 `main` 后自动触发完整 `Build logic checks`。

## 构建流程与校验

```text
<DEVICE>.yml（薄入口）
  → prepare-release：校验同 SHA 的 Build logic checks，生成不可变构建标签并在发布模式预先固定 tag
  → core（只读权限）：
      ├─ 按 SOURCE_MODE 拉取主源码与精简 feeds（packages / luci）
      ├─ 按 Profiles/<DEVICE>.json 与 PLUGIN_MODE 并行拉取并预检插件（含 5 个 ZWRT 独立套件）
      ├─ apply-target-patches.py（非上游机型自动有序打 Devices/<DEVICE>/target-patches/*.patch）
      ├─ 执行 Devices/<DEVICE>/hooks/private.sh 或自动调用 device_assets.py stage-base-files
      ├─ device-build.py merge（合并片段/Devices/<DEVICE>/config.txt/PRIVATE/WRT_PACKAGE）→ Settings.sh → defconfig 校验
      ├─ 恢复 Rust / dl / ccache / Cargo / 精确 Toolchain v4 缓存 → 并行下载(-j8)与编译
      ├─ 校验 sysupgrade、manifest、fwtool 元数据、实际 FIT/DTB 和 squashfs
      └─ 上传精简固件 Artifact、构建诊断报告 Artifact 与独立 ImageBuilder Artifact
  → publish（独立写权限，sparse-checkout .github/scripts + Profiles）：
      复核逻辑门禁与校验和 → 创建带归属标记 draft → 校验远端摘要 → 公开 Release
```

## AP3000M 核心功能

* **蜂窝与散热**：[FM350-GL 管理](https://github.com/LianXia233/luci-app-fm350)（统一结构锚点 PDP/DNS 与 `RSTRIP` 打包修复、冷启动 S94 PDP 准备、首启 AT 口/APN/CID 纠偏、可选 USB 2.0 兼容）、[ZWRT 智能风扇温控](https://github.com/AA9skillz-BN/luci-app-zwrt-fancontrol)。
* **数据面与加速**：`ap3000m-net-tune`（USB 3.0 U0 满速防休眠、`xhci-hcd` CPU1 硬中断分离、RPS/XPS/RFS 双核分摊、GRO 20µs 聚合、双栈 MTU 实测）、[ZWRT TurboACC 加速中心](https://github.com/AA9skillz-BN/luci-app-zwrt-turboacc)、OpenClash + 经摘要核对的官方静态 Mihomo 内核（支持 ARM64 / AMD64 / ARMv7）、ttyd Web 终端。
* **界面与仪表盘**：[ZWRT 极光玻璃主题](https://github.com/AA9skillz-BN/luci-theme-zwrt) + [ZWRT 通用硬件仪表盘](https://github.com/AA9skillz-BN/luci-app-zwrt-dash)（自动探测硬件能力并支持多机型自适应展示）。
* **交互式运维工具箱（`ap` / `ap3000m`）** 与 **ZWRT 通用一键 OTA（`zwrt-ota`，兼容 `ap3000m-ota` 软链）**，详见 [AP3000M 文档](docs/AP3000M.md)。

```sh
zwrt-ota check                        # 检查正式版更新（兼容 ap3000m-ota 软链）
zwrt-ota preflight --mode custom      # 执行刷前检查
zwrt-ota upgrade                      # 按自定义保存配置升级到最新
zwrt-ota upgrade --mode full          # 保存整份系统配置升级
zwrt-ota upgrade --tag <TAG>          # 指定版本 / 离线回退
zwrt-ota self-update                  # 从兼容的正式 Release 更新 CLI（当前 runtime-abi=2）
```

## 仓库结构与自动化维护

| 位置 | 用途 |
| --- | --- |
| `.github/workflows/DEVICE-CORE.yml`、`SDK-IB-CORE.yml` | L3 源码编译与 L2 官方 SDK+ImageBuilder 公共可复用核心（构建与发布权限严格隔离） |
| `.github/workflows/FAST-REPACK.yml` | L1 统一多机型极速重打包工作流（`DEVICE` 下拉选择 + 声明式同步全部 ZWRT 外置插件） |
| `.github/workflows/AP3000M.yml` | AP3000M 薄入口工作流（新增机型仅需新增对应薄入口与 `Profiles/` + `Devices/` 目录） |
| `.github/workflows/Refresh-Locks.yml`、`RELEASE-EXISTING.yml` | 自动提 PR 刷新版本锁 & 将 `BUILD_ONLY` Artifact 晋升为正式 Release（支持全部声明机型） |
| `.github/workflows/BUILD-CHECKS.yml`、`UPSTREAM-CANARY.yml`、`Auto-Clean.yml` | 双层回归门禁、每日上游锚点/插件巡检、按机型/渠道保留最近 3 版并回收失败草稿 |
| `Profiles/<DEVICE>.json`、`Profiles/*.lock.json` | 声明式机型清单（平台/目标/必需包/外置插件/重打包插件/保留路径/软链）与版本锁 |
| `Devices/<DEVICE>/` | 自包含机型目录：`config.txt`、`files/`（运行时脚本与 `zwrt-ota.env`）、`hooks/`（构建钩子）、`target-patches/`（非上游机型补丁） |
| `Config/BASE.txt`、`Config/Features/`、`Scripts/` | 跨机型共享基础配置片段与公共上游修复脚本（`Settings.sh`、`Handles.sh`） |
| `.github/scripts/` | `profile_registry.py`、`device_assets.py`、`device-build.py`、`device-repack.py`、`sdk-ib-build.py`、`apply-target-patches.py`、`openclash-core.py` 及双层测试套件 |

## 刷机前核对

* 下载与机型一致的 `sysupgrade.bin`，按附件 `sha256sums` 核对摘要，刷写前执行 `sysupgrade -T`（勿用 `-F` 绕过）。
* 平台无 A/B 分区，刷写期间请勿断电；离线回退依赖 `/root/ota` 内的镜像与 `<TAG>.bin.json` 校验记录。

## 致谢

* [VIKINGYFY/OpenWRT-CI](https://github.com/VIKINGYFY/OpenWRT-CI)：原始 CI 框架参考。
* [immortalwrt/immortalwrt](https://github.com/immortalwrt/immortalwrt)：固件主线源码。
* [LianXia233/luci-app-fm350](https://github.com/LianXia233/luci-app-fm350)、[LianXia233/luci-app-airpi3000m-fancontrol](https://github.com/LianXia233/luci-app-airpi3000m-fancontrol)。
* [ZWRT Theme](https://github.com/AA9skillz-BN/luci-theme-zwrt)、[ZWRT Dash](https://github.com/AA9skillz-BN/luci-app-zwrt-dash)、[ZWRT OTA](https://github.com/AA9skillz-BN/luci-app-zwrt-ota)、[ZWRT Fancontrol](https://github.com/AA9skillz-BN/luci-app-zwrt-fancontrol)、[ZWRT TurboACC](https://github.com/AA9skillz-BN/luci-app-zwrt-turboacc)、[OpenClash](https://github.com/vernesong/OpenClash)、[Arthur TurboACC](https://github.com/Arthur97172/luci-app-turboacc)、[Aurora](https://github.com/eamonxg/luci-theme-aurora)。
