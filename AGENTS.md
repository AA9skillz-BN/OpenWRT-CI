# 项目维护约定

## 多机型与 ZWRT 独立套件

本仓库采用声明式多机型架构（仓库名保持 `AA9skillz-BN/OpenWRT-CI` 以兼容已部署设备 OTA 渠道）：
* 5 个 ZWRT 通用套件均已独立维护并由 `Profiles/packages.lock.json` 锁定与预检：
  `luci-theme-zwrt`、`luci-app-zwrt-dash`、`luci-app-zwrt-ota`、`luci-app-zwrt-fancontrol`、`luci-app-zwrt-turboacc`。
* 每个机型由 `Profiles/<DEVICE>.json` + 自包含目录 `Devices/<DEVICE>/`（`config.txt`、`files/`、`hooks/`、`target-patches/`）+ 薄入口 `.github/workflows/<DEVICE>.yml` 定义；核心脚本（`profile_registry.py`、`device-build.py`、`device_assets.py`、`device-repack.py`、`sdk-ib-build.py`、`apply-target-patches.py`、`openclash-core.py`）禁止写死单机型常量。
* 后续新增机型优先按需选择轨道：上游已收录且无需改内核选 L2 `SDK-IB-CORE.yml`（5–8 分钟）；需跟踪主线/源码补丁或非上游硬件选 L3 `DEVICE-CORE.yml`（非上游硬件将 DTS/Makefile 补丁放入 `Devices/<DEVICE>/target-patches/*.patch`）。

## 在线升级

用户希望保留当前 ZWRT 在线升级设计，后续编译或新增其他机型固件时，主动评估并优先复用这套能力。
设计与接入要求见 [docs/OTA-DESIGN.md](docs/OTA-DESIGN.md)。接入前核对机型渠道、镜像格式、分区和升级入口、配置保留及运行依赖；保留下载校验、刷前检查、互斥、兼容版本和最终镜像验证。无法确认适配时保留明确的限制，不以直接复制脚本或绕过校验交付。

ZWRT 通用在线升级插件独立发布于 `AA9skillz-BN/luci-app-zwrt-ota`（由 `Profiles/packages.lock.json` 的 `zwrt-ota` 锁定），本仓库通过每机型 `/etc/zwrt-ota.env`（如 `Devices/AP3000M/files/zwrt-ota.env`）声明机型渠道与匹配规则。

## 构建验收

先看同一 CI 提交的 `Build logic checks`。用 `TEST` 保存配置和输入快照，完整构建可填写 `PREVIEW_RUN_ID`。
验收固件时核对 Artifact 摘要、实际配置、必需包、FIT DTB 和 squashfs。有发布授权时可晋升同一 `BUILD_ONLY` Artifact。具体流程见 [构建说明](docs/BUILD-PIPELINE.md)。
