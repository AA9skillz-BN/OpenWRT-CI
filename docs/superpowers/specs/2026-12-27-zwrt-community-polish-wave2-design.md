# ZWRT 全插件社区最佳实践打磨 — Wave 2 设计规格书（Builder 复核修订版）

- **日期**：2026-12-27
- **范围（Wave 2 · 运维与生命周期 4 插件）**：
  1. `AA9skillz-BN/luci-app-zwrt-wizard`（`v1.1.0` → `v1.2.0`）
  2. `AA9skillz-BN/luci-app-zwrt-store`（`v1.1.0` → `v1.2.0`）
  3. `AA9skillz-BN/luci-app-zwrt-ota`（`v2.0.0` → `v2.1.0`）
  4. `AA9skillz-BN/luci-app-zwrt-fix`（`v1.1.0` → `v1.2.0`）
- **基线提交（`origin/main`）**：
  - `luci-app-zwrt-wizard`: `79002af3adf37c115a52470927a448719de0e257`
  - `luci-app-zwrt-store`: `77e06bd570b4897518c7bbc40cab951813fe54c5`
  - `luci-app-zwrt-ota`: `e67b07ee7a4c43288d82325e4e702e6ca43b5ee8`
  - `luci-app-zwrt-fix`: `9f2f57bb7fa9eedc9d502ae5bd1044fe58b3375a`

---

## 1. 背景与目标（Intent & Why）

Wave 2 聚焦系统运维与生命周期闭环的 4 个核心插件，目标同时修复**已确认的生产级缺陷**与补齐**2025–2026 高星社区最佳实践**：

1. **`zwrt-wizard`（快速向导）**：
   - 修复实测竞态缺陷：`modal.js` 在 `ui.changes.apply(true)` 启动前即触发 `opts.onComplete()`（`window.location.reload()`），直接中断 LuCI 原生 90 秒回滚确认流程。
   - 新增主路由（`main`）/ 旁路由（`bypass`）/ 无线 AP（`ap`）3 模式拓扑向导、IPv6 一键策略、`wan.dns` 接通、关闭 LAN DHCP 时自动关闭 `odhcpd`（RA/DHCPv6/NDP）防止劫持局域网、以及 Wi-Fi 加密方式与射频国家码/信道/频宽调优。
2. **`zwrt-store`（应用商店与热更中心）**：
   - 修复 OpenWrt 25.12+ `apk` 带连字符与日期哈希版本号（如 `netifd-2024-12-17-ea01ed41-r1`、`sing-box-1.11.4-20250301-r1`、`luci-app-openclash-0.46.079-beta-r1`）解析缺陷。
   - 新增 `downloads.openwrt.org` 双发行版软件源重写、一键升级全部可升级包（自动跳过 ABI 不匹配的 `kmod-*`）、安装/卸载依赖预演（`apk --simulate` / `opkg --noaction`）、已装包清单导出与一键恢复、`hot-check` `ETag` 条件缓存与可选 GitHub PAT（脱离 UCI 存放在独立 `0600` 私密文件），并加固 `zwrt-store-upload` CGI（`LC_ALL=C` + `%00` 拦截 + 16 MB tmpfs 余量 `507`）。
3. **`zwrt-ota`（在线固件升级）**：
   - 打破 `.bin` 单后缀限制，支持 `sysupgrade*.bin`、`sysupgrade*.itb`、`sysupgrade*.tar`、`sysupgrade*.img.gz`、`combined-efi.img.gz`、`combined.img.gz`（x86_64 同 Release 共存 EFI/BIOS 镜像时依据 `/sys/firmware/efi` 自动消歧）。
   - 新增刷前用户附加软件包审计（`pkg-audit`）与重装清单导出/命令复制（自动排除核心基础包与 `kmod-*`），并纳入 `preflight` 第 9 项。
   - 新增 `ETag` 条件缓存（HTTP `304` 零额度复用）与独立 `0600` 私密文件存储的可选 GitHub PAT（`curl -K` 传参，缓解 5G CGNAT 限流）。
4. **`zwrt-fix`（补丁与自愈中心）**：
   - 修复 `net_flush` 未刷新 `nft flush flowtable inet fw4 ft` 导致卸载流表残留的问题。
   - `service-audit` 与前端拓扑对齐全部 11 个白名单服务（补齐 `network`、`cron`、`zwrt-ledsched`）。
   - 新增「一键配置语法体检」（`fw4 check`、`dnsmasq --test -C /var/etc/dnsmasq.conf.*`、`/etc/config/*` UCI 语法、crontab 校验）与「一键导出脱敏诊断包」（严格脱敏凭证、PPPoE 账号、公网 IP、MAC 主机段）。

---

## 2. 边界、非目标与反目标（Non-Goals & Anti-Goals）

- **绝不操作在线路由器 `192.168.88.1`**。
- **非目标**：
  - `zwrt-wizard` 旁路由/AP 模式不清空或重写 `firewall` zone 规则，仅写已有 ACL 授权的 `network`、`wireless`、`dhcp`、`zwrt_wizard`，确保 100% 走 LuCI 90 秒回滚保护。
  - `zwrt-ota` 不在 `sysupgrade` stage2 联网装包，仅提供刷前清单审计与导出，由用户刷机后通过 `zwrt-store` 一键恢复。
  - `zwrt-fix` 诊断包绝不读取 `/etc/shadow`、SSH/uHTTPd 私钥或代理订阅明文。
- **反目标**：
  - 零常驻进程、零 Flash 轮询写入、零第三方 JS/UI 库、保持 `PKGARCH:=all`。
  - 严禁将 GitHub PAT 存入受 `acl.d` `read.uci` 暴露的 `/etc/config/*` 文件，严禁通过 `curl` 命令行 argv 传递 Token。

---

## 3. 全局实现约束（Constraints）

1. **OpenWrt `ucode` C 运行时**：禁 `/\x00/`、禁 PCRE `(?:`/`+?`/`*?`/`??`、禁 `[...]` 内 `\s`/`\d`/`\w`、禁 JS 字符串原型方法（`.toUpperCase()` 等，须用 `uc()`/`lc()`/`index()`）、`json()` 与 `int()` 结果必做类型与 `NaN` 校验。
2. **BusyBox `ash` / POSIX `sh` / `awk` / `jq --without-oniguruma`**：
   - `jq` 仅用纯字符串与数组函数，禁 `test()`/`match()`/`sub()`/`gsub()`。
   - `awk` 不依赖 `{m,n}` 区间量词（显式展开如 `[0-9][0-9][0-9][0-9]`），字节/脱敏管线一律 `LC_ALL=C awk`。
   - 禁双引号内嵌套带引号默认展开；`set -u` 下 trap 变量一律 `${var:-}`；后台子进程按需关 `9>&-`；32 位算术严禁超 `2147483647`（空间余量在 KB 级计算并钳位后再转字节）。
   - `curl -K` 配置写入前必须转义 `\` 与 `"` 并剔除 `\r\n`（兼容 GitHub 弱 ETag `W/"..."`），解析响应头时大小写不敏感且只取**最后一段 HTTP 响应头**（跳过代理/重定向中间头）。
3. **Makefile 与前端**：禁 `$$f`；同步更新 `PKG_VERSION` 与静态资源 `?v=`；暗黑/浅色严格遵循极光主题 CSS 变量，禁 `backdrop-filter` 与 `#333`/`#e6e6e6`。

---

## 4. 方案比选（Approaches）

| 方案 | 思路 | 权衡 | 结论 |
| :--- | :--- | :--- | :--- |
| **方案 A（采用）** | 在各插件现有 CLI + `rpcd ucode` + LuCI JS 架构上做向后兼容的定向加固与功能补齐，保持零常驻、双后端（`apk`/`opkg`）与读写 ACL 严格隔离 | 改动内聚、沿用 4 套单测与实机 `ucode` CI、零新增依赖、支持单插件独立热更新 | **采用** |
| 方案 B（否决） | 新增统一运维守护进程 + SQLite 状态库整合 store/ota/fix | 增加内存与 Flash 磨损，破坏独立安装/热更边界 | 否决 |
| 方案 C（否决） | 仅做 UI 润色不改底层引擎 | 无法解决 Track A 竞态、`apk` 版本误切、多格式固件、CGNAT 限流与 flowtable 残留 | 否决 |

---

## 5. 跨插件协同接口（Shared Interfaces）

1. **GitHub PAT 安全私密存储（脱离 UCI，Builder 复核裁定）**：
   - `zwrt-ota` 存储路径：`${SR}/etc/zwrt-ota/github_token`（目录 `0700`，文件 `0600`，纯单行 Token，加入 `luci-app-zwrt-ota` `keep.d` 及 `build_custom_backup_tar` 保留清单）。
   - `zwrt-store` 存储路径：`${SR}/etc/zwrt-store/github_token`（目录 `0700`，文件 `0600`，加入 `luci-app-zwrt-store` `keep.d`）；若自身文件不存在或为空，只读回退读取 `${SR}/etc/zwrt-ota/github_token`。
   - **安全收益**：完全绕开 `acl.d` 既有的 `read.uci: ["zwrt_ota"]` / `["zwrt_store"]`（无需破坏 `test_zwrt_ota.py` 现有 ACL 契约），任何 LuCI 会话或前端 XSS 均无法通过 `ubus call uci get` 窃取明文 Token；两端 RPC 仅返回布尔字段 `has_github_token`。
2. **统一软件包清单 Schema（`zwrt-ota` ↔ `zwrt-store`，Builder 复核裁定）**：
   - `zwrt-store manifest-export` 输出：
     ```json
     {
       "ok": true, "schema": 1, "backend": "apk|opkg", "arch": "...", "kernel": "...",
       "exported_at": 1700000000, "rom_baseline_available": true,
       "packages": ["pkg1", "pkg2"],
       "explicit": ["..."], "user_added": ["..."],
       "installed": [{ "name": "pkg1", "version": "1.0-r1" }]
     }
     ```
     其中 `packages` 在存在 `/rom` 基线时等于 `user_added`（已排除核心保护包），无 `/rom` 基线时等于过滤核心保护包后的 `explicit`。
   - `zwrt-ota pkg-audit` 输出：
     ```json
     {
       "ok": true, "schema": 1, "backend": "apk|opkg", "rom_baseline_available": true,
       "total_installed": 120, "user_installed_count": 3,
       "packages": ["pkg1", "pkg2"],
       "user_packages": [{ "name": "pkg1", "version": "1.0-r1" }],
       "kmod_excluded": ["kmod-foo"],
       "reinstall_cmd": "apk update && apk add pkg1 pkg2"
     }
     ```
     `packages` 与 `reinstall_cmd` 均自动排除受保护核心包与 `kmod-*`（`kmod-*` 单独在 `kmod_excluded` 提示，避免跨内核 ABI 失败）。
   - `zwrt-store` 前端导入解析器统一兼容：纯文本（每行一包或空格/逗号分隔，忽略 `#` 注释）、JSON 字符串数组 `["a","b"]`、以及 JSON 对象（按优先级取 `.packages` → `.user_added` → `.explicit` → `.user_packages[].name` → `.installed[]`）。
3. **`/etc/apk/world` 统一解析规范（`zwrt-store` 与 `zwrt-ota` 共用）**：
   - 忽略空行、`#` 注释行、取反条目 `!pkg` 与纯 `@tag` 行；剥离版本约束（`=`/`<`/`>`/`~` 及其右侧）与仓库后缀 `@tag`（`foo@testing` → `foo`），再以 `valid_pkg_name` 校验并去重排序。
4. **服务清单一致性（`zwrt-fix`）**：
   - `service-audit`、`VALID_SERVICES`、`SERVICE_META` 三处统一维护全部 11 个白名单服务。

---

## 6. 逐插件详细设计

### 6.1 `luci-app-zwrt-wizard`（`v1.1.0` → `v1.2.0`）

#### A. 修复 Track A 90 秒回滚竞态与原子回滚一致（Builder 复核裁定）
- **核心问题**：LuCI 原生 `ui.changes.apply(true)` 是异步管理 90 秒确认/回滚模态框的，不会返回一个持续 pending 到确认结束的 Promise；同步/微任务立即调用 `opts.onComplete()`（`window.location.reload()`）会直接中止回滚确认。
- **修复**：
  1. 当 `plan.netOps.length === 0`（仅 Track B）：`callApplySafe(plan.safePayload)`（含 `mark_done: true`）成功后直接 `self.close()`、弹成功 Toast、调用 `opts.onComplete()`。
  2. 当 `plan.netOps.length > 0`（含 Track A）：
     - `safePayload.mark_done = false`；将 `zwrt_wizard.main.role` 与 `zwrt_wizard.main.completed='1'` 纳入 Track A `netOps`（`acl.d` 已有 `write.uci: ["zwrt_wizard"]` 授权），使角色与完成标记随 90 秒回滚**原子一致**（回滚时不会残留脏 `role` 或误标 `completed`）。
     - `uci.save()` resolve 后，先 `self.close()` 移除向导遮罩避免遮挡 LuCI 原生倒计时弹窗。
     - 若存在 `document` 与 `opts.onComplete`，先挂载一次性 `uci-applied` 与 `uci-rollback` DOM 事件监听：
       - 仅当 LuCI 确认成功并派发 `uci-applied` 时移除监听并调用 `opts.onComplete()`；
       - 若收到 `uci-rollback` 则移除监听并提示「网络更改未确认，已自动回滚」，绝不刷新中断。
     - 调用 `ui.changes.apply(true)`（若其同步抛错或返回 rejected Promise，清理监听并提示错误）。

#### B. 3 模式拓扑向导（`main` / `bypass` / `ap`）、IPv6、`wan.dns` 与 `odhcpd` 协同
- **`zwrt-wizard.uc` `collectStatus()` 扩展**（`version: '1.2.0'`）：
  - `lan`：`ipaddr`、`netmask`、`dhcp_enabled`、`gateway`、`dns`（兼容 UCI string/list 规范化为空格串）、`ra`、`dhcpv6`、`ndp`。
  - `wan`：`proto`、`username`、`has_password`、`ipaddr`、`netmask`、`gateway`、`dns`（兼容 string/list）、`peerdns`（`!= '0'`）。
  - `ipv6`：`{ has_wan6, wan6_proto, wan6_disabled, mode ('auto'|'relay'|'disabled') }`。
  - `radios`：`[{ device, band, band_key ('2g'|'5g'|'6g'), country, channel, htmode }]`。
  - `role`：依据实际网络状态推断（`!lan.dhcp_enabled && length(lan.gateway) > 0` 时若 `zwrt_wizard.main.role == 'ap'` 则 `'ap'` 否则 `'bypass'`；否则 `'main'`）。
- **`netOps` 支持 `action: 'set' | 'unset'`**（默认 `'set'`）：
  - **主路由 `main`**：
    - 支持 `wan_proto`（`dhcp`/`pppoe`/`static`）+ 自定义 `wan_dns`（1–3 个合法 IPv4/IPv6，空格或逗号分隔）：
      - `dhcp`/`pppoe` 下非空时写 `network.wan.dns = [tokens]` + `network.wan.peerdns = '0'`；清空原自定义 DNS 时 `unset network.wan.dns` + `set network.wan.peerdns = '1'`。
      - `static` 下非空写 `network.wan.dns = [tokens]`，清空则 `unset network.wan.dns`。
    - 若从 `bypass`/`ap` 切回 `main` 且原 `lan.gateway`/`lan.dns` 非空，自动 `unset network.lan.gateway` 与 `unset network.lan.dns`。
    - **IPv6 策略（`main` 且 `lan_dhcp == true`）**：
      - `auto`：`dhcp.lan.ra='server'`、`dhcp.lan.dhcpv6='server'`、`unset dhcp.lan.ndp`；若 `has_wan6` 则 `network.wan6.disabled='0'`、`network.wan6.proto='dhcpv6'`。
      - `relay`：`dhcp.lan.ra='relay'`、`dhcp.lan.dhcpv6='relay'`、`dhcp.lan.ndp='relay'`；若 `has_wan6` 则 `network.wan6.disabled='0'`。
      - `disabled`：`dhcp.lan.ra='disabled'`、`dhcp.lan.dhcpv6='disabled'`、`dhcp.lan.ndp='disabled'`；若 `has_wan6` 则 `network.wan6.disabled='1'`。
  - **旁路由 `bypass` 与无线 AP `ap`**：
    - 第 3 步切换为「上级主路由网关」：校验必填合法 `lan_gateway`（IPv4 且 `!== lan_ip`）与可选 `lan_dns`（1–3 个合法 IP；清空原值时显式 `unset network.lan.dns`）。
    - 自动联动关闭 LAN DHCP（`lan_dhcp = false`）并写入：`dhcp.lan.ignore='1'`、`dhcp.lan.ra='disabled'`、`dhcp.lan.dhcpv6='disabled'`、`dhcp.lan.ndp='disabled'`；若 `orig.ipv6.has_wan6` 同时写入 `network.wan6.disabled='1'`。
  - **通用 `odhcpd` 协同守卫**：任何模式只要最终 `draft.lan_dhcp === false`，均强制保证 `dhcp.lan.ra='disabled'`、`dhcp.lan.dhcpv6='disabled'`、`dhcp.lan.ndp='disabled'`。

#### C. Wi-Fi 加密方式与射频参数
- 每个 `wifi-iface` 卡片增加加密方式下拉（`sae-mixed` / `psk2` / `sae` / `none` + 保留原非预设值）：
  - 选 `none` 时禁用密码输入并生成 `unset wireless.<sec>.key`；选加密模式且 `!has_key && !new_key` 时校验拦截。
- 每个 `wifi-device` 提供射频调优条（国家码 `CN`/`US`/`JP`/`00`、信道 `auto` 及频段常用信道、频宽按 2.4G/5G/6G 提供有效选项并保留原始 `htmode`），仅在值变更时写入 `netOps`。
- 实时 SVG 拓扑预览同步反映当前角色（`主路由` / `旁路由网关` / `无线 AP`）、上级网关节点、IPv6 状态与 Wi-Fi 频宽/加密摘要。

---

### 6.2 `luci-app-zwrt-store`（`v1.1.0` → `v1.2.0`）

#### A. 修复 `apk` 版本号切分（含 OpenWrt `YYYY-MM-DD-<hex>-rN`）
- `list_installed_tsv()` 在 `apk` 模式下：当 `${SR}/lib/apk/db/installed` 或 `${SR}/usr/lib/apk/db/installed` 可读时，直接读取精确的 `P:`/`V:` 字段（零歧义）；否则回退 `apk list -I` 并走 `apk_split_nv_awk()`。
- 统一 `apk_split_nv_awk()`（用于 `apk list`、`apk list -u` 及 `apk list -I` 回退）采用三档匹配（无 `{m,n}` 量词，兼容 BusyBox `awk`）：
  1. **Git 日期型**：`/-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9](-[0-9A-Za-z._~-]+)?(-r[0-9]+)?$/`（准确切分 `netifd-2024-12-17-ea01ed41-r1`、`procd-2025-01-20-1a2b3c4d-r1`）。
  2. **点分主版本型**：`/-[0-9]+\.[0-9][0-9A-Za-z._~-]*(-r[0-9]+)?$/`（准确切分 `sing-box-1.11.4-20250301-r1`、`luci-app-openclash-0.46.079-beta-r1`、`libfoo-2-1.2.3-r1`、`kmod-mt7915e-6.12.74.2025.02.18~abcdef-r1`）。
  3. **纯数字/紧凑日期回退型**：`/-[0-9][0-9A-Za-z._~]*(-[A-Za-z][0-9A-Za-z._~]*)*(-r[0-9]+)?$/`（准确切分 `ca-bundle-20241223-r1`、`6in4-28-r1`、`foo-20250101-beta-r1`）。

#### B. 双发行版软件源镜像重写（`immortalwrt` + `openwrt`）
- `cmd_mirrors_set()` 按行保留原 URL 的发行版路径（`immortalwrt` 或 `openwrt`），同时重写 `downloads.immortalwrt.org` 与 `downloads.openwrt.org`（及对应 USTC / TUNA / Tencent 镜像前缀）。
- `detect_current_mirror()` 兼容两种发行版路径识别当前镜像源。

#### C. 一键升级全部（`upgrade-all` / `pkg_upgrade_all`）
- CLI：`zwrt-store upgrade-all [--background]`；RPC：`luci.zwrt_store.pkg_upgrade_all`（写入 ACL）。
- 先执行 `check_overlay_guard`；拉取 `list_upgradable_tsv`；逐个通过 `is_kmod_abi_safe` 过滤不兼容 `kmod-*`（记录到 `skipped_kmods` 并在任务日志首行打印）；剩余包为空时返回明确错误 JSON；非空时通过 `run_pkg_task upgrade_all "<N> 个软件包" "$bg"` 执行批量 `apk upgrade` / `opkg upgrade`。
- `run_pkg_task` 的 `luci-indexcache` 清理与 `need_reload` 判定扩展至 `install|remove|upgrade|upgrade_all|install_local|manifest_restore`（批量操作扫描全部传入参数，任一含 `luci-*` 即设 `need_reload=true`）。

#### D. 依赖与破坏性预演（`simulate` / `pkg_simulate`）
- CLI：`zwrt-store simulate <install|remove|upgrade> <pkg>`；RPC：`luci.zwrt_store.pkg_simulate`（只读 ACL）。
- `remove` 且命中 `is_protected_pkg` 时直接返回 `{ ok: true, safe: false, blocked: true, protected_hits: [pkg], ... }`。
- 执行 `apk add|del|upgrade --simulate "$pkg"` 或 `opkg --noaction install|remove|upgrade "$pkg"`，输出截断至 `<= 16384` 字节。
- `remove` 时精确提取被卸载包名（`apk` 解析 `Purging`/`Deleting` 行的 `<pkg>-<ver>` 经 `apk_split_nv_awk()` 提取精确包名；`opkg` 解析 `Removing package <pkg>`），**绝不做裸子串匹配**，避免把 `luci-base` 误判为 `uci`。
- **严格 `safe` 契约（Builder 复核裁定）**：`safe = (rc == 0) && (protected_hits == []) && !blocked`。任何非零 `rc` 或受保护包命中均置 `safe: false`，前端确认弹窗高亮告警并禁用确认执行按钮。

#### E. 清单导出与恢复（`manifest-export` / `manifest-restore`）
- `manifest-export`（只读 RPC `pkg_manifest_export`）：按 §5.2 统一 Schema 输出（含 `/etc/apk/world` 与 `/rom` 差分或 `opkg` `user installed` 差分）。
- `manifest-restore`（写入 RPC `pkg_manifest_restore`，参数 `{ packages: [] }`）：`zwrt-store.uc` 逐项 `validPkg()` 校验（上限 200 项）并通过 `umask 077` 临时文件（`--file <tmp>`）传给 CLI 避免超长命令行；过滤已装包与 ABI 不匹配 `kmod-*`；若待装为空返回 `{ ok: true, started: false, noop: true, ... }`；否则校验 `check_overlay_guard` 并后台批量安装。

#### F. `hot-check` `ETag` 条件缓存 + 独立私密 PAT + `zwrt-store-upload` 加固
- `hot_fetch_remote_meta()` 支持 `prev_etag` 与 `store_github_token()`（优先 `${SR}/etc/zwrt-store/github_token`，回退 `${SR}/etc/zwrt-ota/github_token`），所有敏感头经 `umask 077` 临时文件 `curl -K` 传入（转义 `\`/`"` 并去 `\r\n`）。
- HTTP `304` 零额度复用原缓存条目并保留 `etag`，通过临时计数文件统计 `etag_hits`（避免管道子 Shell 丢失计数）；HTTP `403`/`429` 且最终响应头 `X-RateLimit-Remaining: 0` 时保留旧缓存并标明 `rate_limited: true` 与友好中文提示。
- 新增 `zwrt-store set-token`（通过 stdin 读取 Token，不走 argv）与写入 RPC `luci.zwrt_store.set_token`（`{ token, clear }`），写入 `${SR}/etc/zwrt-store/github_token`（`0600`）；`cmd_status` 仅返回 `has_github_token: true|false`。
- `zwrt-store-upload` CGI：`urldecode` 改 `LC_ALL=C awk` 并拒绝 `%00`；在 KB 级计算 `df -Pk "$DEST_DIR"` 剩余空间扣除 16384 KB 保底并钳位至 `<= 65536` KB 再转字节（杜绝 32 位溢出），空间不足返回 `507 Insufficient Storage`。

---

### 6.3 `luci-app-zwrt-ota`（`v2.0.0` → `v2.1.0`）

#### A. 多格式 OpenWrt/ImmortalWrt 固件与 x86_64 EFI/BIOS 自动消歧
- `parse_tag()` 与 `validate_metadata()` 统一放行：
  - 含 `sysupgrade` 且以 `.bin` / `.itb` / `.tar` / `.img.gz` 结尾；
  - 或以 `combined-efi.img.gz` / `combined.img.gz` 结尾。
- **x86_64 EFI/BIOS 自动消歧（Builder 复核裁定）**：
  - 优先要求匹配资产数 `== 1`；
  - 当匹配数恰好为 `2`，且一个以 `combined-efi.img.gz` 结尾、另一个以 `combined.img.gz` 结尾、且把 `-efi` 去掉后两者文件名完全一致时，按 `[ -d "${ZWRT_OTA_EFI_DIR:-/sys/firmware/efi}" ]` 自动选择 EFI 或 BIOS 镜像；其他多资产冲突仍严格拒绝（保持多机型防误刷保护）。
- 扩展名与路径管理：
  - `asset_ext()` 提取 `.img.gz` / `.bin` / `.itb` / `.tar`；本地存储为 `$(work_dir)/${TAG}${EXT}` + `.json` 元数据。
  - `find_local_image_for_tag()` 统一查找 4 种后缀；`DL_TAG_FILE` 扩展第 3 列保存实际下载文件名（如 `${TAG}${EXT}`），修复 `cmd_ui_status()` 原先硬编码 `$dl_tag.bin.part` 导致 `.img.gz`/`.itb`/`.tar` 下载进度条为 0 的隐患。
  - `cmd_upgrade --image <FILE>` 改用 `strip_img_ext()` 兼容 4 种扩展名。

#### B. 刷前附加软件包审计（`pkg-audit`）与 `preflight` 第 9 项
- CLI：`zwrt-ota pkg-audit`；RPC：`luci.zwrt_ota.pkg_audit`（只读 ACL）。
- 按 §5.2 与 §5.3 实现 `apk`/`opkg` 双后端审计（支持 `ZWRT_OTA_SYSROOT` 测试隔离），内置与 `zwrt-store` 对齐的 20 个受保护核心包清单并分离 `kmod_excluded`。
- 纳入 `cmd_preflight` 第 9 项 `user_pkgs`（`0` 个为 `pass`，`>0` 个为 `warn` 并列前 8 个包名，不阻塞刷写）；前端展示「刷前用户附加包清单」区，支持「导出重装清单 (.txt)」与「复制重装命令」。

#### C. `ETag` 条件缓存 + 独立私密 PAT
- 列表 ETag 缓存：`/tmp/zwrt-ota-api-list.etag` + `.json` + `.repo`（仓库变更或 `set_source` 自动作废）。
- `fetch_api()` 全部改用 `curl -K`（`umask 077` 临时配置），列表第 1 页附带 `If-None-Match`：HTTP `304` 零额度复用缓存；HTTP `403`/`429`（`X-RateLimit-Remaining: 0`）返回明确中文限流引导。
- `set_source` 扩展 `{ github_token: '', clear_token: false }`：校验 `^[A-Za-z0-9_.-]{1,256}$`，写入/删除 `${SR}/etc/zwrt-ota/github_token`（`0600`），不写进 UCI `/etc/config/zwrt_ota`；`cmd_ui_status` 仅返回 `has_github_token: true|false`。

---

### 6.4 `luci-app-zwrt-fix`（`v1.1.0` → `v1.2.0`）

#### A. 修复 `net_flush` 补充刷新 `nftables` Flowtable
- `cmd_heal net_flush` 依次执行：
  1. `nft flush flowtable inet fw4 ft >/dev/null 2>&1`（`flowtable_flushed`）
  2. `conntrack -F >/dev/null 2>&1`（`conntrack_flushed`）
  3. `/etc/init.d/dnsmasq reload >/dev/null 2>&1`（`dnsmasq_reloaded`）
- 返回明细布尔字段并记入审计日志。

#### B. 完整 11 服务巡检与 3 层前端拓扑
- `cmd_service_audit()` 覆盖全部 11 个白名单服务：`uhttpd rpcd cron dnsmasq firewall network fm350d zwrt-fancontrol zwrt-behav zwrt-pbr zwrt-ledsched`。
- 新增 3 项探测：`network`（`pidof netifd` 或 `ubus call network.interface dump`）、`cron`（`pidof crond` 或 `/etc/init.d/cron running`）、`zwrt-ledsched`（`oneshot`，检测 init.d/bin 安装状态及 UCI `zwrt_dash.led.enabled=='1'` 或 crontab 含 `zwrt-ledsched`）；`cmd_service_restart` 对 `zwrt-ledsched` 支持无 init.d 时回退执行 `/usr/bin/zwrt-ledsched sync-cron && /usr/bin/zwrt-ledsched apply`。
- 前端 `SERVICE_META` 全量映射至 `control` / `network` / `modules` 3 层。

#### C. 一键配置语法体检（`config-audit` / `config_audit`）
- CLI：`zwrt-fix config-audit`（支持 `heal config_audit`）；RPC：`luci.zwrt_fix.config_audit`（只读 ACL），`VALID_HEAL` 新增 `config_audit`。
- 4 项只读语法检查：
  1. `fw4`：`fw4 check 2>&1`（无 `fw4` 时 `skip`）。
  2. `dnsmasq`（Builder 复核裁定）：优先检测 `${SR}/var/etc/dnsmasq.conf.*`（回退 `${SR}/tmp/etc/dnsmasq.conf.*`），逐一执行 `dnsmasq --test -C "$f" 2>&1`；仅当无 UCI 生成的运行时配置时回退执行裸 `dnsmasq --test 2>&1`。
  3. `uci`：遍历 `${SR}/etc/config/*` 普通文件（忽略隐藏文件与 `*-opkg`），逐一执行 `uci -c "${SR}/etc/config" show "$bn"` 定位语法错误文件。
  4. `cron`：校验 `${SR}/etc/crontabs/root` 非空非 `#` 行是否含 `>= 6` 个字段。

#### D. 一键导出脱敏诊断包（`diag-bundle` / `diag_bundle`）
- CLI：`zwrt-fix diag-bundle`；RPC：`luci.zwrt_fix.diag_bundle`（只读 ACL）。
- 所有采集命令均在 `set -u` 下防失败（`|| true`），网络地址优先 `ip -br addr` 并在 BusyBox `ip` 不支持 `-br` 时自动回退 `ip addr`。
- **脱敏管线 `redact_diag_text`（`LC_ALL=C awk`）**：
  1. **凭证/敏感字段**：大小写不敏感匹配 `password|passwd|pass|secret|key|token|psk|private_key|preshared_key|auth|cookie|authorization|github_token|api_key|imei|iccid|imsi|username`（含 PPPoE 宽带账号），值统一替换为 `[REDACTED]`。
  2. **HTTP/URL 凭据**：`Authorization: (Bearer|Basic) ...` 与 `://user:pass@` 脱敏为 `[REDACTED]`。
  3. **公网 IPv4**：仅保留 RFC1918（`10.*`/`172.16-31.*`/`192.168.*`）、回环（`127.*`）、CGNAT（`100.64-127.*`）、链路本地（`169.254.*`）、`0.0.0.0` 及 `255.*` 子网掩码；其余公网 IPv4 替换为 `[REDACTED_IP4]`。
  4. **公网 IPv6**：全局单播 `[23][0-9a-fA-F]{3}:...` 替换为 `[REDACTED_IP6]`；保留 `fe80:`、`fc`/`fd` ULA 与 `::1`。
  5. **MAC 地址主机段脱敏（Builder 复核裁定）**：保留前 3 字节 OUI 厂商前缀以便硬件排障，后 3 字节掩码为 `aa:bb:cc:XX:XX:XX`；Wi-Fi SSID 保留可读（非凭证）。
  6. **绝不读取** `/etc/shadow`、`/etc/dropbear/*key*`、`/etc/uhttpd.key`、`/etc/zwrt-ota/github_token`、`/etc/zwrt-store/github_token`、`/etc/openclash/config/*`。
- 总输出截断至 `<= 98304` 字节（96 KB），前端提供「下载 .txt 诊断包」（Blob 下载）与「复制脱敏文本」。

---

## 7. 交给实现者的设计自由度（Left to the Builder）

- 前端具体 CSS 类名、卡片布局与 Toast 细节（严守极光主题暗黑/浅色 CSS 变量规范）。
- 单元测试的具体 mock 文件布局与辅助函数拆分。
- 预演弹窗与诊断包预览弹窗的滚动高度上限。

---

## 8. 验收门禁（Acceptance Gate）

1. 4 个仓库本地 `python3 -B -m unittest discover -s tests -v` 与 `node --check` / `sh -n` 100% 通过。
2. 4 个仓库推送后 GitHub Actions 真实 Linux `ucode` CI 全部绿灯。
3. 经过一轮独立跨仓库 `pro` 最终代码审查，Critical 与 Important 零遗留。
4. 发布 4 个 GitHub Releases（`zwrt-wizard v1.2.0`、`zwrt-store v1.2.0`、`zwrt-ota v2.1.0`、`zwrt-fix v1.2.0`），并同步 `OpenWRT-CI/Profiles/packages.lock.json` 且 `BUILD-CHECKS.yml` 全绿。
