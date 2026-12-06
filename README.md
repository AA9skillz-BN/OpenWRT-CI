# OpenWRT-CI

自用 ImmortalWrt 固件编译仓库，通过 GitHub Actions 构建 **AirPi AP3000M**（原 Cudy TR3000 512MB 已退役，完整代码归档于标签 `archive/tr3000-512-final`，已有 Release 保持冻结不自动删除）。

[下载固件](https://github.com/AA9skillz-BN/OpenWRT-CI/releases) · [运行构建](https://github.com/AA9skillz-BN/OpenWRT-CI/actions) · [构建与维护说明](docs/BUILD-PIPELINE.md) · [在线升级设计](docs/OTA-DESIGN.md) · [工具链缓存](docs/TOOLCHAIN-CACHE.md)

本页描述当前 `main` 的构建能力。已有 Release 不会随代码更新而改变；`BUILD_ONLY` 生成的测试固件在对应 Actions 运行的 Artifact 中，验收后才另行发布。

## 机型与默认设置

| 机型 | 构建入口 | 默认源码 / 分支 | 默认后台 | Wi-Fi / 密码 | 详细说明 |
| --- | --- | --- | --- | --- | --- |
| AirPi AP3000M | [AP3000M](.github/workflows/AP3000M.yml) | [immortalwrt/immortalwrt](https://github.com/immortalwrt/immortalwrt) / `master` | `192.168.10.1` | `AP3000M` / `12345678` | [AP3000M](docs/AP3000M.md) |

新建无线配置时，国家码默认为 `CN`，2.4 GHz 使用 `HE20` + WPA2-PSK / CCMP，5 GHz 使用 `HE80` + WPA2/WPA3 混合模式（`sae-mixed`、`uapsd=0`）；`AP3000M` 默认搭载原创 `ZWRT` 极光玻璃主题（`luci-theme-zwrt`，保留官方 `Aurora` 备用，并内置独立 5G 硬件仪表盘 `luci-app-ap3000m-dash`），其他机型默认使用官方 `Aurora` 主题。保留配置升级时，后台地址和 Wi-Fi 等以恢复的用户配置为准。

## 如何构建

### 1. 完整编译（`AP3000M.yml`）

进入 **Actions → AP3000M → Run workflow**（推送或 PR 自动触发双层 `Build logic checks`）：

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
* `PLUGIN_MODE=latest` / `auto` 每次构建只解析一次分支并拉取确切 SHA，不会改写仓库内锁文件；需要把一次绿灯完整编译的版本更新回锁文件时，运行 [Refresh-Locks.yml](.github/workflows/Refresh-Locks.yml) 自动提交 PR，合并到 `main` 后即自动触发完整 `Build logic checks`。

### 2. 极速重打包（`AP3000M-Fast-Repack.yml`，1–3 分钟）

仅修改 `Profiles/AP3000M.json` 中带 `source` 键的仓库运行时脚本、外置纯数据插件（`ZWRT_THEME_MODE` / `ZWRT_OTA_MODE` / `ZWRT_FAN_MODE` / `ZWRT_TURBOACC_MODE`）或包增删时，无需重跑源码编译：进入 **Actions → AP3000M-Fast-Repack → Run workflow**，填入最近一次 `main` 绿灯完整编译的 `BASE_RUN_ID`（14 天内含 `imagebuilder-AP3000M-*` Artifact），即可基于其 ImageBuilder 叠加最新脚本与插件，经 `required_packages`、`fwtool -i` 及 FIT/DTB/squashfs 校验后出包；勾选 `PUBLISH=true` 时同样走完整 `release-evidence.py` 门禁发布。

> 注：修改内核、C/Rust 二进制或源码补丁（`system-defaults.py`、`wifi-defaults.py`、`kmod-airpi-gpio-fan`、`fm350d`）时需运行完整 `AP3000M.yml`。

## 构建流程与校验

```text
AP3000M.yml
  → prepare-release：校验同 SHA 的 Build logic checks，生成统一构建标识并在发布模式预先固定标签
  → core（只读权限）：
      ├─ 按 SOURCE_MODE 拉取主源码与精简 feeds（packages / luci）
      ├─ 按 Profiles/AP3000M.json 与 PLUGIN_MODE 并行拉取并预检插件
      ├─ bash Scripts/AP3000M/private.sh（源码补丁 + ap3000m_assets.py 单一真源投放）
      ├─ device-build.py merge（合并片段/机型/PRIVATE/WRT_PACKAGE）→ Settings.sh → defconfig 校验
      ├─ 恢复 Rust / dl / ccache / Cargo / 精确 Toolchain v4 缓存 → 并行下载(-j8)与编译
      ├─ 校验 sysupgrade、manifest、fwtool 元数据、实际 FIT/DTB 和 squashfs
      └─ 上传精简固件 Artifact、构建诊断报告 Artifact 与独立 ImageBuilder Artifact
  → publish（独立写权限）：复核逻辑门禁与校验和 → 创建带归属标记 draft → 校验远端摘要 → 公开 Release
```

主要校验与发布特性：
* **Release 附件精简**：GitHub Release 只附固件 `.bin`、`Config-*.txt`、manifest、`sha256sums`、`zwrt-ota` + `zwrt-ota-update.json` 与核心版本记录（`source-lock.json`、`packages.lock.json`、`openclash-core.json`、`plugin-resolution.json`、`feeds.buildinfo`、`ci-commit.txt`、`source-commit.txt`），大幅减轻路由端 OTA 拉取列表开销；大型诊断 JSON（`build-inputs.json`、`toolchain-inputs.json` 等）保存在 Actions 的 `build-reports-*` Artifact。
* **晋升已验收产物**：运行 [Publish existing device artifact](.github/workflows/RELEASE-EXISTING.yml) 可将已验收的 `BUILD_ONLY` Artifact 按原构建提交晋升为正式 Release。

## AP3000M 核心功能

* **蜂窝与散热**：[FM350-GL 管理](https://github.com/LianXia233/luci-app-fm350)（统一结构锚点 PDP/DNS 与 `RSTRIP` 打包修复、冷启动 S94 PDP 准备、首启 AT 口/APN/CID 纠偏、可选 USB 2.0 兼容）、[ZWRT 智能风扇温控](https://github.com/AA9skillz-BN/luci-app-zwrt-fancontrol)（纯 ucode 通用多源温控 + 可选 `kmod-airpi-gpio-fan` 内核驱动与曲线编辑器）。
* **数据面与加速**：`ap3000m-net-tune`（USB 3.0 U0 满速防休眠、`xhci-hcd` CPU1 硬中断分离、RPS/XPS/RFS 双核分摊、GRO 20µs 聚合、双栈 MTU 实测）、[ZWRT TurboACC 加速中心](https://github.com/AA9skillz-BN/luci-app-zwrt-turboacc)（原生适配 ImmortalWrt `fw4`/nftables、软/硬件卸载真实状态与回退检测、透明代理/SQM 冲突护栏、FullCone NAT、MediaTek WED 持久化、BBR 与 Packet Steering/RFS）、OpenClash + 经摘要核对的官方 ARM64 静态 Mihomo 内核、ttyd Web 终端。
* **RNDIS 诊断与兜底**：日常开机与运行期自愈统一由 `fm350d` 内置守卫（`data_guard` / `net_guard` / `route_guard` / `unbound_policy`）负责，升级时自动清理旧版每 5 分钟 cron；保留 `ap3000m-rdnis-guard --check` / `--force` 供手工排查与兜底复位。
* **交互式运维工具箱（`ap` / `ap3000m`）**：SSH / ttyd 输入 `ap` 打开 1–6 数字菜单（亦支持 `ap apply` / `revert` / `status`），一键应用或还原 Open-Box 配套网络优化（FM350 纯 IPv4、关 LAN RA、FakeIP DNS、纯软件卸载）、细项开关、实时射频/网络体检与 OTA 检查。
* **ZWRT 通用一键 OTA（独立插件 [AA9skillz-BN/luci-app-zwrt-ota](https://github.com/AA9skillz-BN/luci-app-zwrt-ota)，LuCI「系统 → ZWRT 在线升级」与 `zwrt-ota`）**：
  * **多机型与可视化界面**：支持通过 `/etc/zwrt-ota.env` 或网页在线配置仓库/标签前缀/多机型匹配串；提供状态横幅、版本对比卡（点击复制 SHA-256）、四步流水线、本地离线回滚列表与偏好开关。
  * **自定义保存配置**：动态扫描已安装插件（含基础网络、ZWRT 主题与壁纸等）及各自配置文件路径/体积，支持「全选已装 / 取消全选」「反选」「仅留插件(重置系统)」按精确 `sysupgrade -f` 打包保留，或二次确认切换为「保存整份系统配置」。
  * **更新后自动执行脚本（`/etc/zwrt-ota-post.sh`）**：升级成功后首次开机由 `S99zwrt-ota-boot` 一次性执行并记录日志；提供真实 `sh -n` 语法/高危静态检查与隔离 10 秒沙箱模拟运行（拦截变更命令不改真实系统）。
  * **刷前检查门禁（`preflight`）**：升级前自动检查工具链、互斥锁、镜像 SHA-256 + `sysupgrade -T`、存储余量、内存与备份体积 OOM 防护、保留策略、更新后脚本语法及包管理器状态，阻断项在前端与 CLI 双侧拦截。

```sh
zwrt-ota check                        # 检查正式版更新（兼容 ap3000m-ota 软链）
zwrt-ota preflight --mode custom      # 执行刷前检查
zwrt-ota download                     # 下载并校验到 /root/ota
zwrt-ota upgrade                      # 按自定义保存配置升级到最新
zwrt-ota upgrade --mode full          # 保存整份系统配置升级
zwrt-ota upgrade --wipe --yes         # 清空配置升级
zwrt-ota upgrade --tag <TAG>          # 指定版本 / 离线回退
zwrt-ota self-update                  # 从兼容的正式 Release 更新 CLI（当前 runtime-abi=2）
```

详细配置与排障见 [AP3000M 文档](docs/AP3000M.md)。

## 仓库结构与自动化维护

| 位置 | 用途 |
| --- | --- |
| `.github/workflows/AP3000M.yml`、`DEVICE-CORE.yml` | AP3000M 完整构建入口与公共构建/校验/发布核心 |
| `.github/workflows/AP3000M-Fast-Repack.yml` | 基于 ImageBuilder 的 1–3 分钟快速重打包与门禁发布 |
| `.github/workflows/Refresh-Locks.yml` | 从绿灯完整构建的 `firmware` Artifact 自动提 PR 刷新版本锁 |
| `.github/workflows/BUILD-CHECKS.yml` | 双层逻辑检查（每次 push 跑 ~30s 快速离线门禁；锁/适配改动或 PR 触发带缓存集成测试） |
| `.github/workflows/UPSTREAM-CANARY.yml` | 每日巡检主源码、packages feed（Python/Rust 锚点）、受适配插件及 Mihomo 最新正式版 |
| `.github/workflows/Auto-Clean.yml` | 每天香港时间 05:21 按渠道保留最近 3 版 Release（并同步清理旧 Git tag），回收超 24h 的失败流水线草稿 |
| `Profiles/AP3000M.json`、`Profiles/*.lock.json` | 机型清单、源码/feeds 锁、插件锁（`viking` 按 `subdirectories` 精准抽取）及 Mihomo 内核锁 |
| `Config/BASE.txt`、`Config/Features/`、`Config/AP3000M.txt` | 无重复的基础、功能与 AP3000M 专属配置（已移除 SATA/NVMe/NAND/音频/ksmbd 等无关包） |
| `Scripts/AP3000M/` | AP3000M 运行时脚本、5G 硬件仪表盘与 `zwrt-ota.env` 渠道声明（主题与 OTA 已独立至 `AA9skillz-BN/luci-theme-zwrt` & `luci-app-zwrt-ota`） |
| `.github/scripts/` | `ap3000m_assets.py` 单一真源投放、构建校验、Toolchain v4 缓存、发布证据链及双层测试套件 |

## 刷机前核对

* 下载与机型一致的 `sysupgrade.bin`，按附件 `sha256sums` 核对摘要，刷写前执行 `sysupgrade -T`（勿用 `-F` 绕过）。
* 平台无 A/B 分区，刷写期间请勿断电；离线回退依赖 `/root/ota` 内的镜像与 `<TAG>.bin.json` 校验记录。

## 致谢

* [VIKINGYFY/OpenWRT-CI](https://github.com/VIKINGYFY/OpenWRT-CI)：原始 CI 框架参考。
* [immortalwrt/immortalwrt](https://github.com/immortalwrt/immortalwrt)：固件主线源码。
* [LianXia233/luci-app-fm350](https://github.com/LianXia233/luci-app-fm350)、[LianXia233/luci-app-airpi3000m-fancontrol](https://github.com/LianXia233/luci-app-airpi3000m-fancontrol)。
* [ZWRT Theme](https://github.com/AA9skillz-BN/luci-theme-zwrt)、[ZWRT OTA](https://github.com/AA9skillz-BN/luci-app-zwrt-ota)、[ZWRT Fancontrol](https://github.com/AA9skillz-BN/luci-app-zwrt-fancontrol)、[ZWRT TurboACC](https://github.com/AA9skillz-BN/luci-app-zwrt-turboacc)、[OpenClash](https://github.com/vernesong/OpenClash)、[Arthur TurboACC](https://github.com/Arthur97172/luci-app-turboacc)（上游 TurboACC 灵感与基础）、[Aurora](https://github.com/eamonxg/luci-theme-aurora)。
