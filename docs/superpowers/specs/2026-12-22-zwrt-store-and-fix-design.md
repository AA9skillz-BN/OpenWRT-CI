# ZWRT 商店（`luci-app-zwrt-store`）、补丁与修复（`luci-app-zwrt-fix`）及一键 OTA 瘦身（`v2.0.0`）设计规格

- **日期**：2026-12-22
- **状态**：已通过独立审阅并补齐工程边界（Ready for Approval）
- **决策方案**：方案 1（双独立仓库 + `OpenWRT-CI/Patches/` 托管热补丁清单 + `zwrt-ota v2.0.0` 专注整机系统更新）

---

## 1. 背景与目标（Intent & Why）

目前 ZWRT 生态已包含主题、仪表盘、OTA、FM350 5G、风扇温控、TurboACC 与 B1–B5 进阶套件，共 10 个自研纯脚本组件。现有两个体验痛点：
1. **原生「系统 → 软件包」体验原始**：仅提供裸列表，缺乏场景分类、中文用途说明、国内软件源一键切换、空间/内核 ABI 风险提示与非阻塞任务日志；
2. **「一键 OTA」职责混杂且缺少系统级热修能力**：`luci-app-zwrt-ota` 同时承担“整机固件升级”和“10 个纯脚本插件热更新”；对于固件已发布后的底层小故障，缺少独立于整机刷机的原子热补丁与失联自回滚机制。

本次改造的目标是将**系统更新、软件与插件管理、热修与自愈**解耦为三条零重叠的职责线：
- **`luci-app-zwrt-ota` (`v2.0.0`)**：只做整机系统固件在线 OTA（版本检测、7 项刷前体检、配置快照、镜像校验、刷写与重启守护、本地镜像回滚）。
- **`luci-app-zwrt-store` (`v1.0.0`)**：完全替代系统自带 `luci-app-package-manager`，承接全部「应用商店 + 12 组件在线热更新 + 已安装管理 + 国内镜像源与本地包上传」。
- **`luci-app-zwrt-fix` (`v1.0.0`)**：独立的「系统 → 补丁与修复」中心，提供声明式原子热补丁（带 SHA-256 校验、断电恢复、90 秒 LuCI 健康看门狗自动回滚、审计日志与一键撤销）以及离线一键自愈工具箱。

### 非目标与反目标（Non-Goals & Anti-Goals）
- **100% 原创开源（MIT）**：严禁复制、提取、移植任何闭源/专有固件的源码或中文字典数据；所有代码、UI、分类目录和脚本均从零原创编写。
- **零常驻守护进程**：不使用常驻 taskd/Python/SQLite 守护；后台任务使用 `flock` + 落盘日志按需运行，看门狗仅在应用补丁后执行一次性 90 秒窗口探测，健康即退出。
- **不引入远程任意代码执行（RCE）**：热补丁禁止 `curl | sh` 或在清单中下发任意 shell 命令，只允许声明式文件替换/新增（带严格路径白名单 + SHA-256 + 语法预检）与白名单服务重载。
- **不强装 ABI 不匹配的内核模块**：对 `kmod-*` 包执行本机内核版本检查，不匹配时拦截并引导走固件编译。

---

## 2. 备选方案对比（Approaches）

| 维度 | 方案 1（已选）：双独立仓库（`zwrt-store` + `zwrt-fix`） | 方案 2（弃用）：单仓合并（`zwrt-store` 内含补丁页） |
| :--- | :--- | :--- |
| 故障隔离 | 商店 UI/索引改动绝不影响补丁中心开机回滚脚本与看门狗 | 两者打包在一起，商店改动可能波及补丁恢复链路 |
| 热更新与维护 | 与 B1–B5 保持一插件一仓，各自独立 CI/Release/热更新 | 单仓体积与测试耦合度偏高 |
| 补丁托管源 | 默认托管在 `OpenWRT-CI/Patches/manifest.json`（UCI 可自定义仓库/分支），零额外仓库成本且复用已有 GitHub 镜像加速 | 同左 |

---

## 3. 模块一：`AA9skillz-BN/luci-app-zwrt-store` (`v1.0.0`)

### 3.1 包定义与菜单路由
- **Makefile 契约**：`PKG_NAME:=luci-app-zwrt-store`、`PKG_VERSION:=1.0.0`、`PKGARCH:=all`、`DEPENDS:=+luci-base +rpcd-mod-ucode +jq +flock +curl +ca-bundle`、`PROVIDES:=luci-app-package-manager`、`CONFLICTS:=luci-app-package-manager luci-app-opkg`；禁止 `$$f` shell 循环变量。
- **OpenWRT-CI 替换策略（已拍板解决 `luci` 元包硬依赖）**：
  - `Devices/AP3000M/config.txt` 显式启用 `CONFIG_PACKAGE_luci-app-zwrt-store=y` 并设 `CONFIG_PACKAGE_luci-app-package-manager=n`、`CONFIG_PACKAGE_luci-app-opkg=n`；
  - `Scripts/Settings.sh` 在检测到 `.config` 含 `CONFIG_PACKAGE_luci-app-zwrt-store=y` 时，从 `./feeds/luci/collections/*/Makefile` 移除 `luci-app-package-manager` 与 `luci-app-opkg`（沿用第 8 行移除 `attendedsysupgrade` 的成熟模式，不影响未启用商店的其他机型），防止 `CONFIG_PACKAGE_luci=y` 在 `make defconfig` 阶段将其拉回导致安装冲突；
  - `Profiles/AP3000M.json` 的 `forbidden_files` 新增 `/usr/share/luci/menu.d/luci-app-package-manager.json` 与 `/www/luci-static/resources/view/package-manager.js`，确保构建门禁验证原生软件包页已彻底替换；
  - `device-repack.py` 的 `packages_from_manifest()` 在 manifest 含 `luci-app-zwrt-store` 时自动排除默认列表中的 `-luci-app-package-manager` / `-luci-app-opkg`。
- **菜单注册（`root/usr/share/luci/menu.d/luci-app-zwrt-store.json`）**：
  - `admin/zwrt-store`：一级菜单，标题 `ZWRT 商店`，`order: 25`，视图 `zwrt-store/overview`，ACL `luci-app-zwrt-store`。
  - `admin/system/package-manager`：保留同视图路由（兼容入口），确保旧书签、LuCI 内置链接与第三方插件指向「软件包」时无缝进入 ZWRT 商店。

### 3.2 文件清单与权限
- `htdocs/luci-static/resources/view/zwrt-store/overview.js` (`0644`)
- `htdocs/luci-static/resources/view/zwrt-store/overview.css` (`0644`)
- `root/usr/sbin/zwrt-store` (`0755`，统一软件包 + 12 组件热更新 CLI 引擎)
- `root/www/cgi-bin/zwrt-store-upload` (`0755`，原始字节流 `.apk`/`.ipk` 上传 CGI)
- `root/usr/share/zwrt-store/catalog.json` (`0644`，100% 原创精选中文分类目录与 LuCI 入口映射)
- `root/etc/uci-defaults/99-zwrt-store` (`0755`，按 UCI `auto_check` 注册每日 `04:30` 轻量 `zwrt-store hot-check --cache` 定时检查)
- `root/usr/share/luci/menu.d/luci-app-zwrt-store.json` (`0644`)
- `root/usr/share/rpcd/acl.d/luci-app-zwrt-store.json` (`0644`)
- `root/usr/share/rpcd/ucode/zwrt-store.uc` (`0644`，导出 `luci.zwrt_store`)
- `root/etc/config/zwrt_store` (`0600`，`conffiles` 声明，含 `auto_check`、`min_free_kb`、`use_mirror`、`mirror_preset`)
- `root/lib/upgrade/keep.d/luci-app-zwrt-store` (`0644`，仅保留 `/etc/config/zwrt_store`，绝不跨固件保留热更新目录)

### 3.3 后端核心能力设计

#### A. 双包管理器抽象层（`apk` + `opkg`）
运行时通过 `detect_backend()` 自动判定（并支持 `ZWRT_STORE_BACKEND` / `ZWRT_STORE_ROOT` 供单测注入）：
- **`apk`（ImmortalWrt `master` / 25.12+）**：
  - 索引：`apk update`；列表：`apk list` / `apk list -I` / `apk list -u`；安装：`apk add <pkg>`（本地未签名包需前端显式传 `allow_untrusted=true` 才加 `--allow-untrusted`）；卸载：`apk del <pkg>`；缓存清理：`apk cache clean`。
  - 源配置：`/etc/apk/repositories.d/distfeeds.list`（切换前备份 `.zwrt-bak`）。
- **`opkg`（ImmortalWrt `24.10` 及兼容机型）**：
  - 索引：`opkg update`；列表：`opkg list` / `opkg list-installed` / `opkg list-upgradable`；安装：`opkg install <pkg>`；卸载：`opkg remove <pkg>`；缓存清理：清理 `/tmp/opkg-lists/`。
  - 源配置：`/etc/opkg/distfeeds.conf`（切换前备份 `.zwrt-bak`）。

#### B. 异步非阻塞任务队列与安全护栏
- 所有写操作（`update_lists`、`pkg_install`、`pkg_remove`、`pkg_upgrade`、`pkg_install_local`、`hot_apply`、`hot_apply_all`、`hot_rollback`）使用 `flock` 锁（`/tmp/zwrt-store.lock`）在后台子进程运行，写入：
  - `/tmp/zwrt-store-task.json`：`{id, action, target, state: "running"|"done"|"failed", rc, started_at, finished_at, summary, need_reload}`
  - `/tmp/zwrt-store-task.log`：实时输出，前端通过 `task_status(offset)` 按字节偏移增量拉取（单次上限 16KB），实现伪终端流式日志。
- **输入安全**：包名严格匹配 `^[A-Za-z0-9][A-Za-z0-9._+-]{0,95}$`，杜绝参数注入。
- **三大安全守卫**：
  1. **Overlay 空间闸门**：安装/升级前检查 `/overlay`（无 `/overlay` 则查 `/`）可用空间，低于 UCI 配置阈值（默认 `15360 KB`）直接拒绝并返回明确建议（清理缓存或卸载大包）。
  2. **内核模块（`kmod-*`）ABI 守卫**：安装 `kmod-*` 时提取本机 `uname -r`（或 `kernel` 包版本）并与候选包版本/依赖比对；若不匹配，默认拦截并提示需在 `OpenWRT-CI` 中随固件一起编译。
  3. **核心系统包防误删列表**：拒绝通过商店卸载核心包（`base-files`、`busybox`、`libc`、`libgcc1`、`kernel`、`procd`、`ubus`、`uci`、`rpcd`、`rpcd-mod-ucode`、`uhttpd`、`luci-base`、`firewall4`、`nftables-json`、`netifd`、`dnsmasq-full`、`luci-theme-zwrt`、`luci-app-zwrt-store`、`luci-app-zwrt-ota`、`luci-app-zwrt-fix`）。

#### C. 原生字节流本地包上传 CGI（`/www/cgi-bin/zwrt-store-upload`）
- 复用 `zwrt-files-io` 已验证的安全模型：
  - 从 HTTP Header `X-LuCI-Session` 或 Query `sid` 提取 32 位 hex session id，调用 `ubus call session access '{"ubus_rpc_session":...,"scope":"ubus","object":"luci.zwrt_store","function":"upload_pkg"}'` 强制鉴权；
  - 限制单文件大小 `<= 64 MB`，文件名仅允许 `[A-Za-z0-9._+-]+\.(apk|ipk)` 且校验后缀与当前系统后端匹配（`apk` 系统拒收 `.ipk`，`opkg` 系统拒收 `.apk`），写入 `/tmp/zwrt-store-uploads/<safe_name>` 并返回文件路径与 SHA-256 供用户确认后执行 `pkg_install_local`。

#### D. 迁移并升级的 12 组件 ZWRT 热更新引擎
- 从 `luci-app-zwrt-ota` 完整迁入纯脚本热更新引擎，注册全部 **12 个 ZWRT 纯脚本组件**：
  1. `zwrt`（`luci-theme-zwrt`）
  2. `zwrt-dash`（`luci-app-zwrt-dash`）
  3. `zwrt-ota`（`luci-app-zwrt-ota`）
  4. `zwrt-fancontrol`（`luci-app-zwrt-fancontrol`，子目录 `luci-app-zwrt-fancontrol`）
  5. `zwrt-turboacc`（`luci-app-zwrt-turboacc`）
  6. `zwrt-wizard`（`luci-app-zwrt-wizard`）
  7. `zwrt-behav`（`luci-app-zwrt-behav`）
  8. `zwrt-files`（`luci-app-zwrt-files`，支持 `www/cgi-bin/*` `0755`）
  9. `zwrt-pbr`（`luci-app-zwrt-pbr`，支持 `zwrt-pbr` 重载）
  10. `zwrt-ai`（`luci-app-zwrt-ai`）
  11. `zwrt-store`（`luci-app-zwrt-store`，自身热更新，支持 `www/cgi-bin/*` `0755`）
  12. `zwrt-fix`（`luci-app-zwrt-fix`，支持 `zwrt-fix` 重载）
- **状态目录平滑迁移**：使用 `/etc/zwrt-store-hotplug` 作为状态与备份目录；若检测到旧版 `/etc/zwrt-ota-hotplug` 存在且新目录为空，首次启动/读取时自动迁移已有状态与备份，不丢失旧热更新记录。
- **缓存协同与定时检查**：`zwrt-store hot-check --cache`（由 `/etc/uci-defaults/99-zwrt-store` 按 UCI `auto_check=1` 每日 04:30 执行，零常驻进程）与前端手动检查均由 CLI 直接原子写入 `/tmp/zwrt-store-hotlist-cache.json`，供 `zwrt-dash` 零 fork 主动点亮 `+N 组件可更新` 红点角标。
- **保留所有安全特性**：GitHub Release / Main 双通道、多镜像加速与最快镜像记忆、归档路径穿越拦截、Makefile `PKG_NAME` 核验、`ucode -c` / `-cmodule -o /dev/null` / `sh -n` / `jq empty` 全量语法预检、`/etc/config/*` 永不覆盖、备份回滚、延迟 `rpcd` 重载 + `uhttpd` 卡死自愈探测。

#### E. 国内软件源一键切换
内置 4 组 ImmortalWrt 软件源预设（按本机 `/etc/openwrt_release` 与现有 `distfeeds` 自动替换域名部分，保留精准分支与架构路径）：
- `official`：`https://downloads.immortalwrt.org`
- `ustc`：`https://mirrors.ustc.edu.cn/immortalwrt`
- `tuna`：`https://mirrors.tuna.tsinghua.edu.cn/immortalwrt`
- `tencent`：`https://mirrors.cloud.tencent.com/immortalwrt`
另支持 `restore` 恢复原始 `.zwrt-bak` 源配置。

### 3.4 前端 4-Tab UI 与 RPCD 接口（`luci.zwrt_store`）
- **RPCD 方法**：
  - 只读：`status`（后端类型/架构/内核/Overlay 空间/镜像源/组件更新数）、`catalog`（精选目录 + 已安装与可用状态合并）、`search`（分页搜索全仓库 `q, category, filter, page, page_size`）、`installed`（已安装包详情与核心保护标记）、`task_status`（`offset` 增量日志）、`hot_list`、`hot_check`、`mirrors_get`。
  - 写入：`update_lists`、`pkg_install`、`pkg_remove`、`pkg_upgrade`、`pkg_install_local`、`cache_clean`、`mirrors_set`、`hot_apply`、`hot_apply_all`、`hot_rollback`、`upload_pkg`（ACL 占位权限，供上传 CGI 鉴权）。
- **4 个主 Tab**（支持 URL Hash `#market` / `#hot` / `#installed` / `#sources` 深链）：
  1. **精选与市场**：分类胶囊 + 即时搜索 + 卡片网格（含已装直接「打开」入口、核心标签、大小显示）+ 展开切换「全库检索」；
  2. **ZWRT 组件热更新**：12 组件卡片、Release/Main 通道切换、「检查全部」「一键更新全部」、Markdown 变更日志弹窗、单组件升级与一键回滚；
  3. **已安装管理**：按「用户安装 / 固件内置 / 可升级」筛选，标注受保护核心包，提供批量升级与安全卸载；
  4. **软件源与本地安装**：4 组国内镜像一键切换 + 测速、本地 `.apk`/`.ipk` 拖拽上传安装区（含未签名包明确警告确认）、缓存清理。
- **底部/抽屉任务面板**：任何后台操作执行时，展示实时增量日志终端与完成状态，支持收起与复开。

---

## 4. 模块二：`AA9skillz-BN/luci-app-zwrt-fix` (`v1.0.0`)

### 4.1 包定义、菜单与文件清单
- **Makefile 契约**：`PKG_NAME:=luci-app-zwrt-fix`、`PKG_VERSION:=1.0.0`、`PKGARCH:=all`、`DEPENDS:=+luci-base +rpcd-mod-ucode +jq +flock +curl +ca-bundle`。
- **菜单**：`admin/system/zwrt-fix`，标题 `补丁与修复`，`order: 72`，视图 `zwrt-fix/overview`，ACL `luci-app-zwrt-fix`。
- **安装文件**：
  - `htdocs/luci-static/resources/view/zwrt-fix/overview.js` (`0644`)
  - `htdocs/luci-static/resources/view/zwrt-fix/overview.css` (`0644`)
  - `root/usr/sbin/zwrt-fix` (`0755`，补丁事务引擎 + 看门狗 + 离线自愈 CLI)
  - `root/etc/init.d/zwrt-fix` (`0755`，`START=96`，开机断电恢复 / 跨固件清理 / 重启后看门狗验证)
  - `root/etc/uci-defaults/99-zwrt-fix` (`0755`，按 UCI `auto_check` 注册每日 `04:45` 轻量 `zwrt-fix check --cache` 定时检查)
  - `root/usr/share/luci/menu.d/luci-app-zwrt-fix.json` (`0644`)
  - `root/usr/share/rpcd/acl.d/luci-app-zwrt-fix.json` (`0644`)
  - `root/usr/share/rpcd/ucode/zwrt-fix.uc` (`0644`，导出 `luci.zwrt_fix`)
  - `root/etc/config/zwrt_fix` (`0600`，`conffiles` 声明，含 `repo`、`branch`、`use_mirror`、`auto_check`)
  - `root/lib/upgrade/keep.d/luci-app-zwrt-fix` (`0644`，**仅保留 `/etc/config/zwrt_fix` 与 `/etc/zwrt-fix/audit.jsonl`**，严禁保留 `applied/`、`backups/`、`pending.json`、`reboot-watch.json`)

### 4.2 声明式热补丁清单协议（`OpenWRT-CI/Patches/manifest.json`）
在 `OpenWRT-CI` 新增 `Patches/manifest.json`（默认空列表，后续有紧急修复时按此 Schema 追加文件与记录），并配套离线 Schema 校验单元测试 `test_patches_manifest.py`：

```json
{
  "schema": 1,
  "updated_at": "2026-12-22T00:00:00Z",
  "patches": [
    {
      "id": "fix-20261222-example",
      "title": "示例补丁标题",
      "summary": "修复说明与影响范围",
      "severity": "critical|recommended|optional",
      "models": ["ap3000m", "all"],
      "min_build": "20261201",
      "max_build": "20261231",
      "reboot_required": false,
      "reload_services": ["rpcd"],
      "files": [
        {
          "src": "Patches/files/fix-20261222-example/example.sh",
          "dst": "/usr/sbin/example-script",
          "mode": "0755",
          "sha256": "<64-hex>"
        }
      ]
    }
  ]
}
```

**版本与机型匹配规则（确定性规范）**：
- `min_build` / `max_build`：统一采用 **8 位日期串 `YYYYMMDD`**（空串 `""` 表示无边界）。`zwrt-fix` 从 `/etc/ap3000m-build.tag` 或 `/etc/zwrt-build.tag` 解析构建日期（同时兼容 `20261222` 与 `26.12.22` → `20261222`），自动忽略 `preview-`、`AP3000M-immortalwrt-master-`、`-repack-` 等前后缀；当补丁设置了非空边界而本机无法解析出有效日期时，**默认拒绝（fail-closed）** 以防误打到不兼容固件。
- `models`：小写短机型标识（如 `ap3000m`、`tr3000`、`x86-64` 或 `all`）。优先读取 `/etc/zwrt-ota.env` 中的 `ZWRT_OTA_MODEL`，缺省则取 `/tmp/sysinfo/board_name` 逗号后半段并转小写（如 `airpi,ap3000m` → `ap3000m`，同时也匹配完整 `board_name`）。

**信任边界与安全护栏（杜绝镜像投毒与 RCE）**：
- **权威清单直连官方 GitHub**：`manifest.json`（承载所有目标文件的权威 `sha256`）**严禁经第三方国内镜像拉取**，仅直连官方 GitHub（`https://api.github.com/repos/<repo>/contents/Patches/manifest.json?ref=<branch>` 或回退 `https://raw.githubusercontent.com/<repo>/<branch>/Patches/manifest.json`）；国内镜像加速（`use_mirror=1`）**只用于加速下载 `files[].src` 载荷文件**，且下载后必须严格通过权威 `sha256` 校验（与 `zwrt-ota` 固件签名信任模型完全一致）。
- `id` 仅允许 `^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$`；
- `dst` 必须以 `/usr/`、`/www/`、`/lib/`、`/etc/init.d/`、`/etc/hotplug.d/`、`/etc/sysctl.d/` 或 `/etc/uci-defaults/` 开头，**严格禁止** `..`、符号链接穿越、`/etc/passwd`、`/etc/shadow`、`/etc/dropbear/`、`/etc/config/*`；
- `reload_services` 仅允许白名单枚举：`rpcd`、`uhttpd`、`dnsmasq`、`firewall`、`network`、`fm350d`、`zwrt-fancontrol`、`zwrt-behav`、`zwrt-pbr`、`zwrt-ledsched`、`cron`；
- 每个文件下载后强制校验 `sha256`，并按后缀执行预检（`.json` → `jq empty`、`.uc` → `ucode -c/-cmodule -o /dev/null`、`/bin/sh` 脚本 → `sh -n`）。

### 4.3 原子事务、跨固件防毒化、重启看门狗与覆盖冲突保护
- **状态目录**：`/etc/zwrt-fix/`，包含：
  - `applied/<id>.json`（含 `build_tag`、应用时间、`files[{dst, post_sha256, existed}]`）
  - `backups/<id>.tar.gz`（受覆盖原文件权限保留备份）
  - `pending.json`（含 `id`、`build_tag`，仅在写盘过程中短暂存在，提交完成即删除）
  - `reboot-watch.json`（仅在 `reboot_required: true` 补丁应用后写入，供下次开机启动 90 秒看门狗验证）
  - `audit.jsonl`（最多保留最近 100 条结构化审计记录）
- **跨 `sysupgrade` 状态清理 + 开机断电恢复（`zwrt-fix boot`）**：
  1. 首先比对 `applied/` / `pending.json` / `reboot-watch.json` 记录的 `build_tag` 与当前系统 `build_tag`：若不一致（说明已刷入新固件，即使在全量 `/etc` 备份模式下被带入），立即清空过期的 `applied/`、`backups/`、`pending.json`、`reboot-watch.json` 并写入 `sysupgrade_state_reset` 审计记录，**杜绝旧固件备份覆盖新固件文件**；
  2. 若同版本下仍残留 `pending.json`（说明上次写入中途断电），立即按对应备份自动回滚并记录 `boot_auto_rollback`；
  3. 若存在 `reboot-watch.json`（说明上次应用了 `reboot_required: true` 补丁并刚完成重启），立刻在开机后拉起 90 秒 LuCI 健康看门狗验证并在通过后清除该标记。
- **90 秒一次性 LuCI 健康看门狗（`zwrt-fix watch <id>`）**：
  - 对 `reboot_required: false` 补丁在服务重载后立即拉起，对 `reboot_required: true` 补丁在重启开机后拉起；
  - 最多运行 90 秒，每 15 秒探测本地 `uhttpd` HTTP 端口 + `ubus call system board`；连续 2 次健康即标记 `verified=true` 并**立刻退出**（零常驻）；连续失败 ≥ 3 次自动触发 `zwrt-fix undo <id> --force --reason watchdog_rollback` 并重启 `rpcd` + `uhttpd`。
- **撤销冲突保护（防覆盖更新文件）**：
  - `zwrt-fix undo <id>` 默认逐个校验目标文件的当前 SHA-256 是否与 `applied/<id>.json` 中记录的 `post_sha256` 一致；若该文件随后被更新的补丁或 `zwrt-store` 热更新修改过，默认拒绝静默覆盖并返回冲突文件清单（仅显式 `--force` 或看门狗回滚可强制还原）。
- **定时缓存与仪表盘联动**：每日 04:45 轻量执行 `zwrt-fix check --cache` 写入 `/tmp/zwrt-fix-cache.json`（含 `pending_count`、`critical_count`、`checked_at`），供 `zwrt-dash` 零 fork 提示高危待修补丁。

### 4.4 离线一键自愈工具箱（Self-Heal）
无需外网即可执行，每项返回结构化结果并写入审计日志：
1. `luci_cache`：清理 `/tmp/luci-indexcache*` 与 `/tmp/luci-modulecache/`，安全重载 `rpcd` 并探测 `uhttpd`；
2. `net_flush`：清理 `firewall4` / TurboACC 流表（若存在）并重载 `dnsmasq` 缓存；
3. `ntp_sync`：触发 `sysntpd` / `ntpd -n -q` 立即校时并回报校正前后时间；
4. `space_clean`：清理 `apk`/`opkg` 过期缓存与孤立 `/tmp/zwrt-*` 临时目录，汇报释放空间；
5. `service_audit`：一键巡检关键系统与 ZWRT 服务（`uhttpd`、`rpcd`、`dnsmasq`、`firewall`、`fm350d`、`zwrt-fancontrol`、`zwrt-behav`、`zwrt-pbr`），展示健康矩阵并支持一键重启异常服务。

---

## 5. 模块三：`luci-app-zwrt-ota` (`v2.0.0`) 瘦身与存量平滑过渡方案

- **前端瘦身（`overview.js` / `overview.css`）**：
  - 移除「组件热更新」Tab 及相关 DOM/RPC（`callHotList`/`callHotCheck`/`callHotApply`/`callHotApplyAll`/`callHotRollback`、`HOT_PLUGIN_ICONS`）；
  - 页面顶栏始终展示清晰的迁移提示条：
    - 当本机已安装 `luci-app-zwrt-store`（后端 `ui-status` 返回 `has_store: true`）时：显示直达按钮 `插件热更新已迁至 ZWRT 商店 →`（跳转 `admin/zwrt-store#hot`）；
    - 当存量旧机尚未安装 `zwrt-store` 时：明确提示「插件热更新已迁至独立应用 ZWRT 商店，请升级新版固件获取完整商店体验」，避免用户热更到 `v2.0.0` 后找不到入口。
- **后端瘦身（`zwrt-ota` & `zwrt-ota.uc` & `acl.d`）**：
  - 移除 `ZWRT_HOT_PLUGINS` 完整实现与 `luci.zwrt_ota.hot_*` RPCD 方法（削减约 1000 行脚本），让 `zwrt-ota` 回归纯粹的「整机固件升级引擎」；
  - CLI 保留 6 行轻薄转发兼容层：`zwrt-ota hot-*` 若检测到 `/usr/sbin/zwrt-store` 存在则直接 `exec /usr/sbin/zwrt-store "$@"`，否则返回结构化 JSON 迁移提示；
  - `check --cache` 定时任务仅检查固件更新，不再拉取插件 GitHub API。
- **工具箱同步**：更新 `OpenWRT-CI/Devices/AP3000M/files/toolbox/ap3000m`（`submenu_ota`），插件热更检查优先调用 `/usr/sbin/zwrt-store hot-check`（兼容回退 `zwrt-ota`），并新增 `zwrt-fix status` 补丁状态查看入口。
- **单测同步**：清理 `test_zwrt_ota.py` 中的 `hot_*` 完整引擎用例（全部迁移并扩展到 `luci-app-zwrt-store/tests/test_store.py`），在 `test_zwrt_ota.py` 保留 CLI 兼容转发测试。

---

## 6. 跨生态与 `OpenWRT-CI` 全链路集成

1. **`luci-theme-zwrt` (`v2.6.2`)**：
   - `⌘K` 命令面板：若已安装 `zwrt-store`，加入「打开 ZWRT 商店」与「检查 ZWRT 组件热更新（`#hot`）」；若已安装 `zwrt-fix`，加入「打开补丁与修复中心」；
   - `initProgressiveDisclosure` 白名单补齐 `[class*="zst-"]`、`[class*="zfx-"]` 及 `admin-zwrt-store`；
   - 重跑 `scripts/build_bundle.py` 刷新 `.gz`。
2. **`luci-app-zwrt-dash` (`v2.6.2`)**：
   - `zwrt-dash.uc` 探测 `capabilities.store`、`capabilities.fix`；零 fork 读取 `/tmp/zwrt-store-hotlist-cache.json`（兼容回退 `/tmp/zwrt-ota-hotlist-cache.json`）暴露 `store.hot_updates`，并零 fork 读取 `/tmp/zwrt-fix-cache.json` 暴露 `fix.{pending_count,critical_count}`；
   - `overview.js`：顶部快捷生态条中 `ZWRT OTA` 仅展示固件更新状态，新增 **ZWRT 商店** 胶囊（展示 `+N 组件可更新` 红点并直达 `#hot`）及高危待修补丁提示（存在 `critical_count > 0` 时高亮直达 `admin/system/zwrt-fix`），并在生态卡片加入 **补丁与修复** 入口。
3. **`OpenWRT-CI`**：
   - `Profiles/packages.lock.json`：新增 `zwrt-store`、`zwrt-fix` 锁条目（均带 `repack_prefix`），刷新 `zwrt`、`zwrt-dash`、`zwrt-ota` 提交；
   - `Scripts/Settings.sh` & `Devices/AP3000M/config.txt`：启用 `luci-app-zwrt-store` 与 `luci-app-zwrt-fix`，按条件从 `feeds/luci/collections/*/Makefile` 剥离 `luci-app-package-manager` / `luci-app-opkg` 并显式禁用；
   - `Profiles/AP3000M.json`：纳入 `packages`、`repack_plugins`（升级为 12 组件极速重打包）、`required_packages`、`rc_symlinks`（`["etc/rc.d/S96zwrt-fix", "../init.d/zwrt-fix"]`）、`required_files`（含 `luci_view_entry` 与精确 `executable` 权限）与 `forbidden_files`（原生 `luci-app-package-manager` 清单/视图）；
   - `Devices/AP3000M/files/toolbox/ap3000m`：接入 `zwrt-store hot-check` 与 `zwrt-fix status`；
   - `.github/scripts/device-build.py` & `device-repack.py`：向 `ZWRT_REQUIRED_FILES` 注册 `zwrt-store` 与 `zwrt-fix`，在 `packages_from_manifest` 自动处理 `luci-app-package-manager` 替换；
   - 新增 `Patches/manifest.json`（Schema v1 初始基线）与 `.github/scripts/test_zwrt_store_fix_integration.py`、`test_patches_manifest.py`；
   - 全仓库 GitHub Actions CI（新 2 仓 + 改 3 仓 + `OpenWRT-CI` `BUILD-CHECKS.yml` 双 Job）全绿后方视为完成。

---

## 7. 留给实施阶段自行决定的细节（Builder Discretion）
- `catalog.json` 首批精选插件的具体条目清单（建议覆盖网络代理、5G/USB、NAS/存储、诊断运维与 ZWRT 生态约 25–35 个常用包，分类清晰且全部带原创中文简介）；
- CSS 视觉细节与响应式断点（须严格复用 ZWRT 主题 CSS 变量并保证明暗双模与紧凑密度一致）；
- `zwrt-store` 与 `zwrt-fix` 各自的单元测试组织结构（须覆盖 `apk`/`opkg` 双 mock、`BuildPackage` install harness、`ucode` 真机编译/RPC、看门狗与断电回滚模拟）。
