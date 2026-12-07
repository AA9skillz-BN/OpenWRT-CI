# 在线升级设计与后续机型接入

用户维护偏好：后续编译和新增机型时，主动评估并优先复用当前在线升级能力。
当前 ZWRT 在线升级系统已独立发布为多机型通用插件 [AA9skillz-BN/luci-app-zwrt-ota](https://github.com/AA9skillz-BN/luci-app-zwrt-ota)（`PKGARCH:=all`），由 `Profiles/packages.lock.json` 的 `zwrt-ota` 锁定拉取；本仓库每个机型只需提供 5 行 `Devices/<DEVICE>/files/zwrt-ota.env` 声明仓库、标签前缀与多机型固件匹配串即可接入。
是否接入以及具体刷写方式，仍需依据目标机型硬件分区与 `sysupgrade` 机制独立验证，不能仅替换设备名称。

## 当前实现入口

| 职责 | 位置 |
| --- | --- |
| ZWRT 通用多机型 OTA 插件（`zwrt-ota` CLI、`runtime-abi=2`、开机回写钩子、`zwrt-ota.uc` RPC 与 LuCI 视图） | [AA9skillz-BN/luci-app-zwrt-ota](https://github.com/AA9skillz-BN/luci-app-zwrt-ota)（锁定于 [packages.lock.json](../Profiles/packages.lock.json)） |
| AP3000M 机型渠道默认值（仓库、标签前缀、`asset_match`、构建标签路径与机型标识） | [Devices/AP3000M/files/zwrt-ota.env](../Devices/AP3000M/files/zwrt-ota.env) |
| 多机型单一真源投放、软链、`sysupgrade.conf` 与 Release `zwrt-ota` 附件打包 | [device_assets.py](../.github/scripts/device_assets.py) + [private.sh](../Devices/AP3000M/hooks/private.sh) |
| 必需包、OTA 开关和最终镜像文件校验要求 | [AP3000M.json](../Profiles/AP3000M.json) |
| 独立发布与统一快速重打包门禁（支持 `ZWRT_PLUGINS_MODE` / `PLUGIN_OVERRIDES` 同步） | [DEVICE-CORE.yml](../.github/workflows/DEVICE-CORE.yml)、[SDK-IB-CORE.yml](../.github/workflows/SDK-IB-CORE.yml)、[FAST-REPACK.yml](../.github/workflows/FAST-REPACK.yml) |

设备使用说明见 [AP3000M 文档](AP3000M.md)；构建阶段与验证要求见 [构建流程](BUILD-PIPELINE.md)。

## 必须保留的行为

1. **渠道隔离。** 构建期写入设备版本标签；按机型和源码渠道查找 Release，过滤 draft 和 prerelease，按发布时间选择目标，不把仓库全局 latest 当作所有机型的最新版。页面启动下载/升级时固定标签，避免检查与刷写期间目标漂移。
2. **可信元数据与文件校验。** 元数据从 GitHub API 获取；镜像站只传输文件。下载前验证目标、文件名、大小和 SHA-256，下载后重新计算；发布 Artifact 转交后也核对校验和。缺少有效元数据或校验失败时，禁止刷写。
3. **刷前检查与机型升级验证。** 刷写前在 UI 与 CLI 双侧执行 `preflight`（工具链、互斥锁、镜像 SHA-256 + `sysupgrade -T`、存储空间、内存与配置体积 OOM 守卫、保留策略、更新后脚本 `sh -n` 语法、包管理器状态），存在 `block` 项时禁止刷写。新机型必须适配各自的升级校验与写入入口。
4. **自定义保留配置、更新后脚本与结果回写。** 支持手动按模块勾选保留（精确 `sysupgrade -f`）、二次确认保存整份系统配置或清空配置；升级前自动备份（保留最近 3 份）。写入待验证标签，重启后由开机服务核对实际运行标签并记录结果，升级成功后一次性执行更新后脚本并记录日志。
5. **离线回退。** 下载时保存仓库、渠道、标签、文件名、大小和摘要。已下载镜像离线使用前重新核对这些记录、文件摘要和 `sysupgrade -T`。
6. **操作互斥。** 下载、升级和 CLI 自更新共用内核文件锁（`flock`）；后台操作提供状态及失败详情。自动检查和网页开关每次执行读取，允许用户关闭；不默认自动刷写固件。
7. **受控 CLI 自更新与兼容版本（ABI）。** 独立 `self-update` 只取当前渠道正式 Release 的 CLI 与兼容元数据附件，不从 `main` 分支直接更新；核对 API 摘要、标签、文件大小/摘要、固件 `runtime-abi` 和命令依赖并做 `sh -n` 语法检查后，在同一文件系统原子替换并保留 `.bak`。变更 UCI/RPC/UI 契约或不兼容运行依赖时必须递增 `runtime-abi`（当前为 `2`）。

## 新机型接入时需要确定的内容

* **设备与发布**：机型标识、允许的源码渠道、Release 标签前缀、多机型匹配串（`ZWRT_OTA_ASSET_MATCH`）与设备版本文件，在新机型目录提供 `Devices/<DEVICE>/files/zwrt-ota.env` 并在 `Profiles/<DEVICE>.json` 中加入 `"zwrt-ota"` 插件及 `"ota": {"enabled": true}`。
* **刷写与存储**：镜像格式、实际升级检查/写入入口、分区及槽位（eMMC、NAND/UBI 布局、A/B 槽位均须按硬件独立验证，不可沿用他机假设）、镜像大小限制、下载空间、配置备份/恢复方式。
* **运行接口**：CLI、RPC、LuCI、UCI 和 init/cron 均由 `luci-app-zwrt-ota` 统一提供，确保必需命令/包（`jq`、`flock`、`curl`、`rpcd-mod-ucode`）完整选入。

## 验证与交付边界

* OTA 主进程保留 `set -u`；集成测试（`test_ota_mirrors.py`）拉取锁定版本的 `zwrt-ota` 与锁定 OpenWrt 配置库，在真实 BusyBox ash 下覆盖镜像顺序、直连回退、调用方状态隔离及摘要拒绝。
* 独立插件仓库 CI 覆盖多机型 `/etc/zwrt-ota.env`、渠道过滤、`asset_match`、损坏/缺失摘要、离线回滚、刷前预检、脚本沙箱模拟运行、旧版 `ap3000m_ota` 平滑迁移、`ucode` RPC 契约及自更新 ABI/依赖守卫。
* L1 快速重打包、L2 SDK+ImageBuilder 与 L3 完整源码构建均核对 `zwrt-ota` 适配校验、必需包与载荷字节。
