# Scripts 目录与机型扩展

本仓库当前维护单机型 **AirPi AP3000M**（已退役的 Cudy TR3000 512MB 完整代码已归档在标签 `archive/tr3000-512-final`）。完整构建阶段、版本锁和发布规则以
[构建流程](../docs/BUILD-PIPELINE.md)为准。

后续机型优先评估复用当前在线升级能力，接入要求与实现入口见
[在线升级设计](../docs/OTA-DESIGN.md)。当前实现覆盖 AP3000M，其他机型需先适配升级路径。

## 当前流程

```text
AP3000M.yml
  → DEVICE-CORE.yml
  → bash Scripts/AP3000M/private.sh
```

每次只执行当前机型的脚本，使用独立 bash 进程。机型钩子负责源码补丁、文件投放、
启动链接及构建标签；失败立即中止，不共享 shell 状态。

插件由 `Profiles/<机型>.json` 选择，统一按 `Profiles/packages.lock.json`（及 `PLUGIN_MODE`）安装一次。
源码和 feeds 由 `SOURCE_MODE` 与 `Profiles/sources.lock.json` 控制。
配置按基础及功能片段、机型配置、可选 `Config/PRIVATE.txt`、手动 PACKAGE 的顺序合并。

维护位置：

| 内容 | 位置 |
| --- | --- |
| 设备选择与专属软件包 | `Config/<机型>.txt` |
| 配置片段、插件选择和镜像校验要求 | `Profiles/<机型>.json` |
| 机型补丁及投放入口 | `Scripts/<机型>/private.sh` |
| 要放进固件的文件 | `Scripts/<机型>/` 或 `Files/<机型>/`，由钩子投放 |
| 构建输入和默认参数 | `.github/workflows/<机型入口>.yml` |
| 插件、源码与 feeds 版本 | `Profiles/packages.lock.json`、`Profiles/sources.lock.json` |

公共脚本 `Scripts/Settings.sh` 与 `Scripts/Handles.sh` 仍由两款机型共用；修改公共逻辑后应同时验证两款机型。
改配置后先执行 TEST，再执行 BUILD_ONLY；发布前检查必需包、实际 FIT/DTB 和
squashfs 内容。独立发布 job 只处理本次 Artifact。

## 清理与自动触发

- `Auto-Clean.yml` 按可识别机型和正式 / 测试渠道分别保留最近三个 Release，保留 Git 标签。
- `Cache-Clean.yml` 已移除定时触发；仅在需要紧急清空全部缓存时手动触发，不用于日常构建后的轮换。
- 工作流是否被 GitHub 禁用属于仓库设置，应在 Actions 中核对，不能仅凭文件内容推断。
