# 在线升级设计与后续机型接入

用户维护偏好：后续编译和新增机型时，主动评估并优先复用当前在线升级能力。
当前实现覆盖 AP3000M（已退役的 TR3000-512 归档于 `archive/tr3000-512-final`），同时保留 `Scripts/ota/common.sh.in` + `.github/scripts/render-ota.py` 共享模板层以便后续接入第二款路由器。
是否接入以及具体刷写方式，需要依据目标机型适配，不能仅替换设备名称。

## 当前实现入口

| 职责 | 文件 |
| --- | --- |
| 跨机型共享 OTA 模板函数 | [common.sh.in](../Scripts/ota/common.sh.in) + [render-ota.py](../.github/scripts/render-ota.py) |
| AP3000M CLI 模板与生成产物（下载/校验/自定义保留/刷前检查/脚本沙箱/回退/自更新） | [ap3000m-ota.in](../Scripts/AP3000M/ota/ap3000m-ota.in) → [ap3000m-ota](../Scripts/AP3000M/ota/ap3000m-ota) |
| 固件内 OTA 兼容版本声明（当前 `2`） | [runtime-abi](../Scripts/AP3000M/ota/runtime-abi) |
| LuCI 页面与 rpcd ucode 后端 | [luci-app-ap3000m-ota](../Scripts/AP3000M/luci-app-ap3000m-ota) |
| 单一真源投放、软链、`sysupgrade.conf` 与 OTA 附件打包 | [ap3000m_assets.py](../.github/scripts/ap3000m_assets.py) + [private.sh](../Scripts/AP3000M/private.sh) |
| 必需包和最终镜像文件校验要求 | [AP3000M.json](../Profiles/AP3000M.json) |
| 独立发布与快速重打包门禁 | [DEVICE-CORE.yml](../.github/workflows/DEVICE-CORE.yml)、[AP3000M-Fast-Repack.yml](../.github/workflows/AP3000M-Fast-Repack.yml) |

设备使用说明见 [AP3000M 文档](AP3000M.md)；构建阶段与验证要求见 [构建流程](BUILD-PIPELINE.md)。

## 必须保留的行为

1. **渠道隔离。** 构建期写入设备版本标签；按机型和源码渠道查找 Release，过滤 draft 和 prerelease，按发布时间选择目标，不把仓库全局 latest 当作所有机型的最新版。页面启动下载/升级时固定标签，避免检查与刷写期间目标漂移。
2. **可信元数据与文件校验。** 元数据从 GitHub API 获取；镜像站只传输文件。下载前验证目标、文件名、大小和 SHA-256，下载后重新计算；发布 Artifact 转交后也核对校验和。缺少有效元数据或校验失败时，禁止刷写。
3. **刷前检查与机型升级验证。** 刷写前在 UI 与 CLI 双侧执行 `preflight`（工具链、互斥锁、镜像 SHA-256 + `sysupgrade -T`、存储空间、内存与配置体积 OOM 守卫、保留策略、更新后脚本 `sh -n` 语法、包管理器状态），存在 `block` 项时禁止刷写。新机型必须适配各自的升级校验与写入入口。
4. **自定义保留配置、更新后脚本与结果回写。** 支持手动按模块勾选保留（精确 `sysupgrade -f`）、二次确认保存整份系统配置或清空配置；升级前自动备份（保留最近 3 份）。写入待验证标签，重启后由开机服务核对实际运行标签并记录结果，升级成功后一次性执行更新后脚本并记录日志。
5. **离线回退。** 下载时保存仓库、渠道、标签、文件名、大小和摘要。已下载镜像离线使用前重新核对这些记录、文件摘要和 `sysupgrade -T`。
6. **操作互斥。** 下载、升级和 CLI 自更新共用内核文件锁（`flock`）；后台操作提供状态及失败详情。自动检查和网页开关每次执行读取，允许用户关闭；不默认自动刷写固件。
7. **受控 CLI 自更新与兼容版本（ABI）。** 独立 `self-update` 只取当前渠道正式 Release 的 CLI 与兼容元数据附件，不从 `main` 分支直接更新；核对 API 摘要、标签、文件大小/摘要、固件 `runtime-abi` 和命令依赖并做 `sh -n` 语法检查后，在同一文件系统原子替换并保留 `.bak`。变更 UCI/RPC/UI 契约或不兼容运行依赖时必须递增 `runtime-abi`（`02a789c` 扩展自定义保留配置、刷前检查与更新后脚本后已递增至 `2`）。

## 新机型接入时需要确定的内容

* **设备与发布**：机型标识、允许的源码渠道、Release 标签前缀、设备版本文件、镜像附件规则，并在 `render-ota.py` 的 `DEVICES` 中注册新机型。
* **刷写与存储**：镜像格式、实际升级检查/写入入口、分区及槽位（eMMC、NAND/UBI 布局、A/B 槽位均须按硬件独立验证，不可沿用他机假设）、镜像大小限制、下载空间、配置备份/恢复方式。
* **运行接口**：CLI、RPC、LuCI、UCI 和 init/cron 的名称及协议，必需命令/包、ABI、锁和状态文件。

## 验证与交付边界

* 各机型 OTA 主进程保留 `set -u`；读取镜像列表时在独立子 shell 内关闭 nounset，再调用 OpenWrt 的 `config_load` / `config_list_foreach`。回归测试使用锁定源码的真实配置库和 BusyBox ash，覆盖镜像顺序、直连回退、调用方状态隔离及摘要拒绝。
* 行为测试覆盖渠道过滤、指定版本、损坏/缺失摘要、离线记录、互斥、后台错误、自定义保留配置、刷前检查阻断、脚本检查/沙箱模拟运行、ABI/依赖拒绝及自更新失败保留旧脚本。
* 完整构建与快速重打包均核对 `render-ota.py --check`、必需包、`fwtool` 元数据及实际 FIT/DTB/squashfs 字节。
