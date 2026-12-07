# Scripts & Devices 目录与多机型扩展指南

本仓库已重构为 **ZWRT 声明式多机型固件框架**（原 Cudy TR3000 512MB 已归档于 `archive/tr3000-512-final`），全部 5 个 ZWRT 通用插件（主题、仪表盘、OTA、风扇温控、TurboACC）均已抽离为独立仓库并通过 `Profiles/packages.lock.json` 统一锁定与预检。完整构建阶段与发布规则以 [构建流程](../docs/BUILD-PIPELINE.md) 为准。

## 目录职责分工

| 内容 | 位置 |
| --- | --- |
| 机型元数据、平台/架构、必需包、外置与重打包插件、保留路径与镜像校验规则 | `Profiles/<DEVICE>.json` |
| 机型自包含配置、运行时叠加文件、构建钩子与非上游补丁 | `Devices/<DEVICE>/`（`config.txt`、`files/`、`hooks/`、`target-patches/`） |
| 跨机型共享基础与功能 Kconfig 片段 | `Config/BASE.txt`、`Config/Features/*.txt` |
| 跨机型公共配置与上游修复脚本 | `Scripts/Settings.sh`、`Scripts/Handles.sh`（fail-fast） |
| 独立 ZWRT 生态插件（5 仓库） | `AA9skillz-BN/luci-theme-zwrt`、`luci-app-zwrt-dash`、`luci-app-zwrt-ota`、`luci-app-zwrt-fancontrol`、`luci-app-zwrt-turboacc` |
| 构建入口与三层可复用核心 | `.github/workflows/<DEVICE>.yml`、`DEVICE-CORE.yml`、`SDK-IB-CORE.yml`、`FAST-REPACK.yml` |
| 机型发现、单一真源投放、多架构 OpenClash、非上游补丁与重打包引擎 | `.github/scripts/profile_registry.py`、`device_assets.py`、`device-build.py`、`device-repack.py`、`sdk-ib-build.py`、`apply-target-patches.py`、`openclash-core.py` |
| 源码、插件与 Mihomo 内核锁 | `Profiles/sources.lock.json`、`Profiles/packages.lock.json`、`Profiles/openclash-core.lock.json` |

## 如何接入新机型（3 步零侵入）

1. **创建声明文件 `Profiles/<NEW_DEVICE>.json`**：声明 `title`、`model_id`、`workflow`、`build_mode`（`sdk-ib` 或 `source`）、`target`、`subtarget`、`arch`、`openclash_arch`、`image_device`、`supported_device`、`required_packages`、`packages`、`repack_plugins`、`sysupgrade_keep`、`rc_symlinks` 等；所有核心脚本（`actions_evidence.py`、`release-cleanup.py`、`refresh-locks.py`、`upstream-canary.py`）会自动发现该机型，无需改核心代码。
2. **创建自包含目录 `Devices/<NEW_DEVICE>/`**：
   * `config.txt`（L3 源码模式必填）
   * `files/zwrt-ota.env` 及机型运行时脚本
   * `hooks/private.sh`（可选；若无钩子，`DEVICE-CORE.yml` 会自动直接调用 `device_assets.py stage-base-files`）
   * `target-patches/0001-*.patch`（仅非上游机型需要；`apply-target-patches.py` 会自动按字典序检验并应用）
3. **新增薄入口 `.github/workflows/<NEW_DEVICE>.yml`**（调用 `SDK-IB-CORE.yml` 或 `DEVICE-CORE.yml`），并在 `.github/workflows/FAST-REPACK.yml` 的 `DEVICE` 下拉列表中加入机型名即可。

## 清理与自动触发

* `Auto-Clean.yml` 通过 `profile_registry.py` 自动发现全部机型，按机型与正式/测试渠道保留最近 3 个 Release 并同步清理对应旧 Git tag（`--cleanup-tag`），同时回收已核实归属、失败且超 24 小时的流水线草稿（覆盖各机型入口、`FAST-REPACK.yml`、`RELEASE-EXISTING.yml` 及历史 `AP3000M-Fast-Repack.yml`）。
* `Cache-Clean.yml` 仅保留手动触发，用于紧急清空全部缓存，不用于日常轮换。
