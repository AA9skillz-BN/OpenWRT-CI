# Scripts 目录与机型扩展

本仓库当前维护单机型 **AirPi AP3000M**（已退役的 Cudy TR3000 512MB 完整代码已归档在标签 `archive/tr3000-512-final`），在线升级系统已抽离为独立通用插件 [AA9skillz-BN/luci-app-zwrt-ota](https://github.com/AA9skillz-BN/luci-app-zwrt-ota) 供多机型复用。完整构建阶段、版本锁和发布规则以 [构建流程](../docs/BUILD-PIPELINE.md) 为准。

## 当前流程

```text
AP3000M.yml
  → DEVICE-CORE.yml
  → bash Scripts/AP3000M/private.sh
      └─ 源码补丁 + python3 .github/scripts/ap3000m_assets.py stage-base-files
```

每次只执行当前机型的钩子，使用独立 bash 进程；失败立即中止。运行时文件、启动软链、`sysupgrade.conf` 保留清单与 OTA 更新元数据的投放由 `.github/scripts/ap3000m_assets.py` 和 `Profiles/AP3000M.json` 作为单一真源，完整构建与 `AP3000M-Fast-Repack.yml` 共用同一份定义。

插件由 `Profiles/<机型>.json` 选择，按 `Profiles/packages.lock.json`（及 `PLUGIN_MODE`）并行拉取并安装一次。
源码和 feeds 由 `SOURCE_MODE` 与 `Profiles/sources.lock.json` 控制（默认排除 `video` / `pon_*` / `routing` / `telephony`）。
配置在 `device-build.py merge` 中按「基础及功能片段 → 机型配置 → 可选 `Config/PRIVATE.txt` → 手动 `WRT_PACKAGE`」顺序统一合并。

## 维护位置

| 内容 | 位置 |
| --- | --- |
| 设备选择与专属软件包 | `Config/<机型>.txt` |
| 配置片段、插件选择、必需包和镜像校验要求 | `Profiles/<机型>.json` |
| 机型补丁及投放入口 | `Scripts/<机型>/private.sh` + `.github/scripts/ap3000m_assets.py` |
| 要放进固件的运行时文件与仪表盘 | `Scripts/<机型>/`（含 `zwrt-ota.env` 渠道声明、共享 FM350 函数库 `fm350/fm350-common.sh`、5G 硬件仪表盘 `luci-app-ap3000m-dash`） |
| 独立 ZWRT 生态插件（主题 & 通用 OTA） | `AA9skillz-BN/luci-theme-zwrt`、`AA9skillz-BN/luci-app-zwrt-ota`（通过 `Profiles/packages.lock.json` 锁定与预检） |
| 公共配置 / 上游修复脚本 | `Scripts/Settings.sh`、`Scripts/Handles.sh`（fail-fast） |
| 构建入口和默认参数 | `.github/workflows/<机型入口>.yml` |
| 插件、源码与内核锁 | `Profiles/packages.lock.json`、`Profiles/sources.lock.json`、`Profiles/openclash-core.lock.json` |

## 清理与自动触发

* `Auto-Clean.yml` 按可识别机型和正式 / 测试渠道分别保留最近三个 Release 并同步清理对应旧 Git tag（`--cleanup-tag`），同时回收已核实归属、失败且超 24 小时的流水线草稿（覆盖 `AP3000M.yml`、`AP3000M-Fast-Repack.yml`、`RELEASE-EXISTING.yml`）。
* `Cache-Clean.yml` 仅保留手动触发，用于紧急清空全部缓存，不用于日常轮换。
