# ZWRT 全插件社区最佳实践打磨 — Wave 1 设计规范

> **日期**: 2026-12-27（已通过独立 Builder Spec 审校并修订全部 13 项工程与安全细节）  
> **所属计划**: 方案 A（13 仓库 4 波次闭环打磨）— **Wave 1：高危 Bug / 安全 / 闪存磨损止血 + 网络引擎共存基座**  
> **涵盖仓库与目标版本**:
> 1. `AA9skillz-BN/luci-app-zwrt-turboacc`: `v1.7.0` → `v1.8.0`
> 2. `AA9skillz-BN/luci-app-zwrt-pbr`: `v1.1.0` → `v1.2.0`
> 3. `AA9skillz-BN/luci-app-zwrt-behav`: `v1.1.0` → `v1.2.0`
> 4. `AA9skillz-BN/luci-app-zwrt-files`: `v1.1.0` → `v1.2.0`

---

## 1. 意图与背景（Intent & Why）

在完成全系统纯 SVG 可视化升级后，对全部 13 个 ZWRT OpenWrt / ImmortalWrt 仓库执行了源码级审计，并对标 2025–2026 年高星社区生态（`chenmozhijin/turboacc`、`stangri/pbr`、`luci-app-bandix`、`luci-app-eqosplus`、`luci-app-timecontrol`、`luci-app-fileassistant`、`luci-app-diskman`、`ksmbd`）。

审计在 4 个核心网络与文件插件中确认了**会直接引发生产故障、安全越权或闪存损耗的高危缺陷**，同时存在多出口/代理/限速共用的 32-bit `fwmark` 位掩码冲突、IPv6 双栈盲区与常用运维能力缺口：

- **`zwrt-turboacc`**：`reheal_proxy_forward_rules()` 调用未定义函数 `find_bin()`/`run_cmd()`（活跃 `openbox-tun` 下 `apply()` 直接崩溃）；旁路规则过宽（未限定 `meta l4proto { tcp, udp }`，且未适配不同 `fw4` 模板顺序）；多 PPE 芯片只读第一个节点；编号型 `/etc/modules.d/50-mt7915e` 导致 WED 持久化静默失效；热插拔脚本无 `flock` 锁。
- **`zwrt-pbr`**：直接覆盖整 32-bit `meta mark`/`ct mark`（低 12 位 `0x65..0x74`），与 OpenClash / Nikki / mwan3 / WireGuard / `zwrt-behav` 直接踩踏；完全缺乏 IPv6 策略路由（跳过 `wan6`、无 `ip -6 rule` / `ipv6_addr` nftset）；硬编码 `iifname "br-lan"` 漏掉 VLAN / 访客网 / VPN；回程流量缺少入站守卫与路由表回程路由；缺少 `dnsmasq` `nftset` 能力探测（在普通 `dnsmasq` 上可能引发 DNS 启动失败）；热插拔无锁；`trace` 不支持逗号分隔 MAC、IPv6、取反与实时 `nftset` 命中查询。
- **`zwrt-behav`**：每分钟 `cron tick` 重写 `/etc/zwrt-behav-usage.state`（**1,440 次/天/设备**，严重磨损 Overlay 闪存），且即便规则未变也每分钟拆建 `nft` 表与 `tc qdisc`（制造每分钟抖动丢包并清空计数器）；下载限速标记放在 `postrouting` 导致位于 `forward` 链的 `fw4` 流分载与 `proxy_bypass` 无法感知、且 `inet postrouting` 的 `ether daddr` 对三层转发无效；仅解析 IPv4 导致 IPv6 绕过限速与阻断；未在封禁/限速变化时刷新 `fw4` 流表与 `conntrack`；覆盖整 32-bit `fwmark` 并无条件 `tc qdisc del root` 误伤 SQM；单设备仅支持 1 个时间槽。
- **`zwrt-files`**：`zwrt-files-io` CGI 的 `GET` 仅规范化父目录未解析目标文件符号链接（沙箱内软链可越权读取 `/etc/shadow`）；`POST` 无大小与剩余空间上限且将未转义路径拼入 JSON；文本编辑器缺少二进制/NUL 检测；现有 `resolveSandboxed` 会穿透叶节点软链；缺少安全解压/压缩、复制/移动、非空目录二次确认删除、批量操作、权限修改及外置 USB 块设备挂载/安全弹出/可选 SMART 健康查看。

Wave 1 优先完成这 4 个仓库的止血与架构加固，为后续 Wave 2–4 建立稳固的内核网络共存基座（统一 32-bit `fwmark` 位域注册表）与安全文件通道。

---

## 2. 目标、非目标与反目标

### 目标（Goals）
1. **建立全系统统一的 32-bit `fwmark` / `ct mark` 无冲突位域分配规范**，使 `zwrt-pbr`、`zwrt-behav`、`zwrt-turboacc` 与 OpenClash / Nikki / HomeProxy / PassWall / mwan3 / WireGuard 长期和平共存，且 `zwrt-behav` 的标记在 `fw4 forward` 之前即刻可见。
2. **修复上述全部已确认的运行时崩溃、安全逃逸、闪存高频写入、每分钟断流抖动与并发竞态缺陷**。
3. **补齐社区一线刚需能力**：TurboACC 多格式旁路目标（IPv6/MAC/DSCP/接口）与安全代理自愈；PBR 双栈 IPv6 + `wan`/`wan6` 自动合并 + 可配置入站接口 + `!` 取反 + `dnsmasq` 探测 + 增强 Trace；Behav 零闪存磨损 RAM 态 + 状态差跳过重建 + 多时间槽/家长模板 + IPv6 管控 + SQM 不误伤；Files 安全压/解压 + 软链安全删除/改名/移动/复制/chmod + 批量操作 + 仅限外置 USB 的挂载/安全弹出与可选 SMART。
4. **保持全架构纯轻量化标准**：所有 4 个包保持 `PKGARCH:=all`、零常驻守护进程、零第三方前端库、100% 离线/CI 自动化回归测试通过。

### 非目标（Non-Goals）
- 不引入内核态自定义模块或闭源二进制（如 `kmod-oaf`、`bandix` 独立 Rust 守护进程）。
- 不在本波次修改 Wave 2–4 的 9 个仓库（`wizard`、`store`、`ota`、`fix`、`fm350`、`fancontrol`、`dash`、`ai`、`theme`）。
- 不操作用户实机路由器 `192.168.88.1`。

### 反目标（Anti-Goals）
- **绝不能在 nftables 中使用仅限 Linux 6.13+ 的动态双寄存器位运算**（如 `meta mark set meta mark | ct mark`），必须保证 Linux 5.15 / 6.6 / 6.12 / 6.18 全系列 `nft -c` 100% 合法。
- **绝不能使用 32-bit 最高位（bit 31 = `0x80000000`）作为 mark**，避免 32 位路由器（MIPS/ARM32）BusyBox `ash` 或 `strtol` 符号位溢出。
- **绝不能在 `zwrt-files` 中对叶节点符号链接跟随执行 `rm -rf` / `chmod` / 解压穿透**，也绝不允许 `disk_mount` / `disk_eject` 触碰系统盘（`/`、`/overlay`、`/rom`、`/boot`、`/tmp`）或给只读角色 `luci-app-zwrt-files-disk` 提权。
- **绝不能破坏现有可视化组件**（TurboACC 流向图、PBR Sankey、Behav 24h 甘特图与配额环、Files Treemap 与上传 Sparkline）及现有暗/亮双主题与无障碍契约。

---

## 3. 架构约束（Constraints）

- **运行时环境**：OpenWrt / ImmortalWrt 23.05 / 24.10 / 25.12+（`firewall4`、`nftables`、`ucode`、BusyBox `ash`、`ip-full`、`tc-tiny`、可选 `dnsmasq-full` / `unzip` / `smartctl` / `conntrack`）。
- **OpenWrt `ucode` 语法红线**：禁止 `/\x00/` 正则字面量（允许字符串 `"\x00"`）；禁止 PCRE `(?:`；`fp.read('line')` 以 `&& length(line) > 0` 判 EOF；`lstat().dev` 通过标量 `devKey()` 比较；`json()` 必须先判断 `type(x) == 'object'`/`'array'`；`int()`/`hex()` 做 `n == n` NaN 保护。
- **POSIX `sh` / BusyBox `ash` 红线**：禁止在双引号内写 `"${var:-{\"ok\":false}}"`；后台子进程必须关闭 `flock` 文件描述符 `9>&-`；`set -u` 下 `EXIT` trap 仅引用全局或 `${var:-}` 变量；所有 32-bit 整数运算保持 `<= 2147483647`；Makefile 中禁止 `$$f`。
- **测试覆盖**：每个仓库必须同时具备 Shell / Node / Python 本地可执行回归测试 + Linux 真实 `ucode` CI 测试（GitHub Actions 全绿后才打 Tag 发布）。

---

## 4. 方案对比与选型（Approaches）

在开始本轮全面打磨前，评估了三条路线：
1. **方案 A（4 波次全量闭环打磨 — 已选定）**：按“高危止血与网络共存基座 → 运维与向导 → 硬件与仪表盘 → AI 与极光主题”分 4 波推进，每波独立 Spec → Builder 审校 → TDD 实施 → 跨仓 Final Review → 真实 CI 验证 → Release → `OpenWRT-CI` lock 同步。权衡：单波改动边界清晰、跨仓 `fwmark` 协调可一次性闭环验收、风险完全隔离。
2. **方案 B（仅修 4 个高危 Bug，不做社区功能打磨）**：交付快但未能解决 IPv6 PBR、多时间槽管控、文件压/解压与 USB 管理等社区核心体验缺口。
3. **方案 C（13 仓库一次性大改合并发布）**：上下文与回归面过大，易遗漏跨仓库回归且排障困难。

用户已明确选定 **方案 A**。本文档定义 **Wave 1** 的完整设计与验收标准。

---

## 5. 跨仓库基座：ZWRT 统一 32-bit `fwmark` / `ct mark` 位域注册表

Wave 1 的三个网络仓库（`zwrt-turboacc`、`zwrt-pbr`、`zwrt-behav`）共同遵守以下 32-bit 位域约定：

| Bit 位范围 | 十六进制掩码 | 归属模块 | 数值范围与语义 |
| :--- | :--- | :--- | :--- |
| `bits 0–19` | `0x000fffff` | 第三方透明代理与上游组件 | OpenClash (`0x162`/`0x1ed`)、Nikki/Mihomo (`0x80`/`0xfe`)、PassWall、HomeProxy、`mwan3` (`0x3f00`)、WireGuard (`0xca6c`/`0x51820`)。**ZWRT 永不读取覆盖或清零此 20 位。** |
| `bits 20–23` | `0x00f00000` | **`luci-app-zwrt-pbr`** | 4 位槽位 `1..15`（`0x00100000`–`0x00f00000`，对应路由表 `101..115`）。反掩码 `0xff0fffff`。 |
| `bits 24–30` | `0x7f000000` | **`luci-app-zwrt-behav`** | 7 位槽位：`1..126`（`0x01000000`–`0x7e000000`，对应 `tc classid 1:11..1:136` 下载 HTB 类别）；**槽位 `127`（`0x7f000000`）保留为 `NO_OFFLOAD_ONLY`**（标记仅限上行或有流量配额的设备跳过流分载，不进入 `tc` 限速子类）。反掩码 `0x80ffffff`。 |
| `bit 31` | `0x80000000` | 保留恒 `0` | 规避 32 位 MIPS/ARM32 平台有符号 32-bit 整数溢出。 |

**核心内核兼容性与 Hook 时序设计（Linux 5.15 / 6.6 / 6.12 / 6.18 通用）**：
1. **`prerouting`（`priority mangle - 5`）— `zwrt-pbr`**：
   - 写标记：`meta mark set meta mark & 0xff0fffff | 0x00100000 ct mark set ct mark & 0xff0fffff | 0x00100000 counter return`（常量 RHS，单条 `nft_bitwise` 指令）。
   - 已建连接回填（**严格带入站接口守卫**，仅针对 LAN→WAN 去程，绝不标记 WAN→LAN 回程；每个 UP 出口生成 1 条常量规则）：
     `${in_cond} ct state established,related ct mark & 0x00f00000 == 0x00100000 meta mark set meta mark & 0xff0fffff | 0x00100000 return`
   - 路由策略：`ip -4/-6 rule add fwmark 0x00100000/0x00f00000 lookup 101 pref 20100`。
2. **`forward`（`priority filter - 5`，严格早于 `fw4 forward` 的 `priority 0`）— `zwrt-behav`**：
   - 下载限速设备在 `forward` 链直接打标（此时路由已完成，`oifname "$LAN_DEV"` 与 `ip daddr`/`ip6 daddr` 均已知）：
     `oifname "${LAN_DEV}" ip daddr ${ip} meta mark set meta mark & 0x80ffffff | 0x01000000 ct mark set ct mark & 0x80ffffff | 0x01000000`
   - 仅限上行或开启配额的设备在 `forward` 链打 `0x7f000000`（`NO_OFFLOAD_ONLY`），避免 `fw4` 流分载绕过上行限速与配额计数器。
   - 标记沿 `forward` → `postrouting` → `$LAN_DEV` egress 传递至 `tc filter add dev "$LAN_DEV" parent 1: protocol all prio 1 handle 0x01000000/0x7f000000 fw flowid 1:11`（同一 `prio 1` 链共享统一 `TCA_FW_MASK=0x7f000000`）。
3. **`forward`（`priority filter = 0`）— `zwrt-turboacc` `proxy_bypass`**：
   - 因 `zwrt-pbr`（`prerouting`）与 `zwrt-behav`（`forward priority -5`）均在 `fw4 forward`（`priority 0`）之前写入 `meta mark`/`ct mark`，`proxy_bypass` 的 `ct mark != 0` / `meta mark != 0` 能够真实感知并保护透明代理、PBR 策略路由与 Behav 限速/配额流不被 `flow offload @ft` 绕过。

---

## 6. 各仓库详细技术设计

### 6.1 `luci-app-zwrt-turboacc` (`v1.7.0` → `v1.8.0`)

#### A. 修复 `reheal_proxy_forward_rules()` 运行时崩溃 + 无误报多代理自愈 + 防重入冷却
- **文件**：`root/usr/share/ucode/zwrt_turboacc/core.uc`
- **根因**：原第 1354–1357 行调用未定义函数 `find_bin('nft')` 与 `run_cmd(...)`。
- **修复与增强**：
  1. 导出 `export function reheal_proxy_forward_rules(fwd_override, tables_override)` 以便直接单测。
  2. 使用 `nft_bin()` 与 `run_out(...)` 替换未定义调用。
  3. **防重载循环冷却**：使用 `/tmp/zwrt-turboacc-reheal.ts` 实施 **30 秒防重入冷却**（若距上次自愈 `< 30s` 直接跳过，测试中传 `fwd_override != null` 时绕过冷却或在独立 sysroot 验证）。
  4. **零误报判定策略**（仅在代理依赖 `inet fw4` 且放行规则确实丢失时恢复，绝不对独立 nft 表的健康代理误重启）：
     - `openbox`：`/etc/init.d/openbox` 存在 + `/sys/class/net/openbox-tun` 存在 + `index(fwd, 'openbox-tun') < 0` → `/etc/init.d/openbox restart >/dev/null 2>&1`。
     - 其他 TUN 代理（`openclash`→`utun`、`nikki`→`Meta`/`mihomo`、`homeproxy`→`singtun`/`tun-proxy`）：**同时满足全部 4 条件**才触发轻量化 `/etc/init.d/<svc> reload`：
       (a) `/etc/init.d/<svc>` 存在；
       (b) 对应 TUN 网卡存在于 `/sys/class/net/`；
       (c) `fwd` 中不含该网卡名且不含该代理名；
       (d) `nft list tables` 中**也不存在**该代理自己的独立表（如 `openclash`/`nikki`/`homeproxy`），证明其依赖 `inet fw4` 且确实缺失。
  5. 每个服务单次最多触发一次，返回 `{ healed: [ ...svc_names ], skipped_cooldown: bool }`。

#### B. 模板感知的旁路规则放置 + 精准 `tcp/udp` 作用域 + 扩展旁路目标格式
- **文件**：`root/usr/share/ucode/zwrt_turboacc/core.uc`
- **安全且兼容上游 `fw4` 的放置策略**（解决上游 `fw4` 中 `chain-prepend` 位于 `flow offload @ft` 之后的事实）：
  1. 在 `fw4_caps()` 中读取 `/usr/share/firewall4/templates/ruleset.uc`（若存在），定位 `chain forward {` 区块并精确比较 `chain-prepend`（针对 `forward`）与 `flow offload @ft` 的字符位置，导出布尔值 `chain_pre_before_offload`。
  2. **当 `caps.chain_pre_before_offload == true`**（定制版 `fw4` 模板）：将**裸规则**写入 `/usr/share/nftables.d/chain-pre/forward/90-zwrt-turboacc-proxy-bypass.nft`，并清理旧 `/usr/share/nftables.d/ruleset-post/90-zwrt-turboacc-proxy-bypass.nft`。
  3. **当 `caps.chain_pre_before_offload == false`**（上游标准 OpenWrt / ImmortalWrt `fw4`，其 `flow offload @ft` 在 `forward` 链第 0 行）：继续写入 `/usr/share/nftables.d/ruleset-post/90-zwrt-turboacc-proxy-bypass.nft`（并清理旧 `chain-pre/forward` 文件），确保规则严格位于 `flow offload @ft` 之前（`inspect_nftables()` 的 `bypass_idx < offload_idx` 保持为真）；同时：
     - 所有规则统一收窄为 **`ct state established,related meta l4proto { tcp, udp } ... counter accept`**（仅覆盖 `flow offload @ft` 实际拦截的已建 TCP/UDP 流，绝不短路 `new`/`invalid` 连接或 ICMP/GRE/ESP 等协议）；
     - 在 `ruleset-post` 下逆序输出 `insert rule`（先插自定义目标、后插代理标记规则），使链内最终自上而下顺序与用户配置一致。
  4. `stop()` 同时清理两处文件；`status()` 中 `proxy_bypass_file` 任一存在即为真，并新增 `proxy_bypass_mode: 'chain_pre' | 'ruleset_post' | null`。
- **扩展 `parse_bypass_targets(raw, bare_mode)`（上限 24 项，所有规则带 `counter`）**：
  - `bare_mode == true` 生成裸规则；`bare_mode == false`（默认）加 `insert rule inet fw4 forward ` 前缀；非 `tcp:`/`udp:` 规则均带 `meta l4proto { tcp, udp }` 限定。
  - 支持 6 类目标：
    1. **IPv4 / IPv4 CIDR**（原有）：`192.168.1.50`、`10.0.0.0/24` → `ip saddr` + `ip daddr`
    2. **MAC 地址**（新增）：`^([0-9a-f]{2}:){5}[0-9a-f]{2}$` → `ether saddr <mac>`（6 组 2 位十六进制，与 IPv6 数学互斥）
    3. **IPv6 / IPv6 CIDR**（新增）：严格校验 IPv6（含压缩 `::` 最多 1 次、每组 1–4 位 hex、无 `::` 时必须恰好 8 组、有 `::` 时总组数 `< 8`、前缀 `1..128`）→ `ip6 saddr <tok>` + `ip6 daddr <tok>`
    4. **DSCP 标记**（新增）：`dscp:<name|0-63>`（支持 `ef`, `cs0`..`cs7`, `af11`..`af43`, `be` **规范化映射为 `cs0`** 以兼容 `nftables` 语法，或整数 `0..63`）→ `ip dscp <v>` + `ip6 dscp <v>`
    5. **接口名**（新增）：`iface:<dev>` 或 `dev:<dev>`（`^[a-z0-9_.-]{1,15}$`）→ `iifname "<dev>"` + `oifname "<dev>"`
    6. **端口/范围**（原有）：`tcp:443`、`udp:8000-8090` 或裸端口 `51820`

#### C. 修复 MediaTek 多 PPE 汇总 + 编号型 `/etc/modules.d/*-<mod>` WED 持久化
- **`read_mtk_ppe()`**：
  - 优先检查 `/sys/kernel/debug/mtk_ppe/entries`；若不存在则依次扫描 `/sys/kernel/debug/ppe0/entries`..`/sys/kernel/debug/ppe3/entries`，累加全部存在文件的 `bound` 与 `total`。
  - 返回 `{ available, path, paths, ppe_count, bound, total }`（保持旧字段向后兼容）。
- **`find_wed_info()` & `persist_wed_module_conf()`**：
  - 扫描排序后的 `/etc/modules.d/` 按优先级定位：
    1. 精确文件名 `<mod>`（如 `mt7915e`）
    2. 编号前缀 `/^[0-9]+-<mod>$/`（如 `50-mt7915e`、`70-mt7996e`）
    3. 内容扫描：首个含 `^\s*<mod>(\s|$)` 的文件
    4. 均不存在且 `/etc/modules.d` 目录存在时回退 `/etc/modules.d/<mod>`
  - `persist_wed_module_conf()` 仅原地更新匹配 `<mod>` 的行，完整保留同文件内其他模块行。

#### D. 修复 `91-zwrt-turboacc-ft` 热插拔防竞态
- **文件**：`root/etc/hotplug.d/iface/91-zwrt-turboacc-ft`
- 使用 `flock`（`/var/lock/zwrt-turboacc-ft.lock`，缺失回退原子 `mkdir` 锁目录）保护 15 秒防抖时间戳读写。
- 后台 `sleep 2` 延迟重载关闭锁 FD `9>&-`，重载前二次确认 `$DEVICE` 仍不在 `nft list flowtable inet fw4 ft` 内，并用独立锁 `/var/lock/zwrt-turboacc-ft-reload.lock` 串行化 `/etc/init.d/firewall reload`。

#### E. 版本与前端微调
- `PKG_VERSION:=1.8.0`，`core.uc` `VERSION = '1.8.0'`，`overview.js` CSS `?v=1.8.0`。
- 更新旁路输入框占位提示，展示 `IPv4/CIDR、IPv6/CIDR、MAC、端口、dscp:ef、iface:wg0`。
- 多 PPE（`ppe_count > 1`）时在硬件堆栈胶囊显示 `MTK PPE (Nx) 硬件流`。

---

### 6.2 `luci-app-zwrt-pbr` (`v1.1.0` → `v1.2.0`)

#### A. 位掩码安全 `fwmark` + 双栈 IPv6 + 精准出口分类 + 回程路由保护 + `dnsmasq` 探测
- **文件**：`root/usr/sbin/zwrt-pbr`
- **位域常量**：`MARK_MASK="0x00f00000"`、`MARK_INV="0xff0fffff"`、严格 15 槽上限 `slot=1..15`（路由表 `101..115`，`tid > 115` 停止，`mark_hex = printf '0x%08x' $(( slot * 1048576 ))`）。
- **精准出口发现与 `wan`/`wan6` 自动双栈合并 (`discover_uplinks`)**：
  1. **过滤内部接口（防止 VLAN / Guest / IoT 污染出口列表与 `src_ifaces=auto`）**：
     - 解析 `/etc/config/firewall`：识别属于 `lan` / `guest` / `iot` / `dmz` 等非 WAN 区域（无 `masq '1'` 且无 `masq6 '1'` 且区域名非 `wan*`）的接口并排除；识别属于 `wan*` 或带 `masq`/`masq6` 区域的接口优先纳入。
     - 对未在防火墙声明的接口：仅当其 `ubus` 状态含默认路由（`0.0.0.0/0` 或 `::/0`）或接口名符合外网惯例（`wan*`/`wwan*`/`fm350*`/`modem*`/`usbwan*`/`lte*`/`5g*`/`wg*` 且非 `lan`/`loopback`/`guest*`/`iot*`/`dmz*`）时纳入。
  2. **结构化解析**：优先用 OpenWrt 原生 `jsonfilter` 解析 `ubus call network.interface.<iface> status`，无 `jsonfilter` 时回退 `awk`/`sed`；同步提取 `ip4`/`gw4` 与 `ip6`/`gw6`（跳过 `fe80::` 链路本地与 `::`）。
  3. **`wan`/`wan6` 双栈自动合并**：当发现 `<base>6`（如 `wan6`、`fm350_6`）且父接口 `<base>` 已存在，并且两者共享同一 `l3_device`（或 UCI `device` 指向 `@<base>`）时，将其 `ip6`/`gw6` 合并入 `<base>` 槽位（且只要 IPv4 或 IPv6 任一 `up=1` 该双栈槽位即 `up=1`）；若 `wan6` 使用独立 L3 设备（如 `6in4-wan6` 隧道）则保留为独立槽位。
  4. 输出 9 列 TSV：`iface \t up \t dev \t gw4 \t ip4 \t tid \t mark_hex \t gw6 \t ip6`（向后兼容旧 7 列 mock 文件）。
  5. **完整回程路由表填充**：为每个 UP 出口的自定义表 `$tid` 复制除 `default` 外的全部主表活跃路由（`ip -4 route show | awk '$1 != "default" && $1 != "unreachable" && $1 != "blackhole"'` 及 `ip -6 route show | awk '$1 != "default" && $1 != "unreachable" && $1 != "blackhole" && $1 != "prohibit"'`），再写入该出口的 IPv4/IPv6 `default` 路由与 `ip -4/-6 rule add fwmark "${mark_hex}/0x00f00000" lookup "$tid" pref "$pref"`；`clear_ip_rules()` 同步清理 `ip -4` 与 `ip -6` 规则及表 `101..115`。
- **双栈 nftables 生成与防德摩根错误**：
  1. **入站接口可配置 (`src_ifaces`)**：读取全局 `option src_ifaces`（默认 `'br-lan'`）；当为 `'auto'` 或 `'*'` 时，基于已识别的真实出口 L3 网卡生成 `iifname != { "lo", <uplink_devs...> }`（因内部 VLAN/Guest/VPN 不再被误判为出口，能够准确覆盖全部内网与 VPN 源流量）；自定义列表则生成 `iifname "..."` 或 `iifname { ... }`。
  2. **`prerouting` 头部**：
     - 为每个 UP 出口输出**带入站守卫**的常量位掩码 `ct mark` 回填规则：
       `${in_cond} ct state established,related ct mark & 0x00f00000 == ${u_mark} meta mark set meta mark & 0xff0fffff | ${u_mark} return`（彻底避免 WAN→LAN 回包误入出口路由表）。
     - 放行双栈私有/链路本地/组播目标地址：
       `ip daddr { 10.0.0.0/8, 127.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4 } return`
       `ip6 daddr { ::1/128, fc00::/7, fe80::/10, ff00::/8 } return`
  3. **逐 Token 分类 + 德摩根安全的 `!` 取反**：
     - `src_addr` / `dst_addr` / `dst_port` 支持前置单个 `!` 取反。
     - **取反类型单一性约束**：带 `!` 的 `src_addr` 或 `dst_addr` 仅允许单一地址类型（全 MAC、全 IPv4 或全 IPv6，禁止在取反字段中混写 MAC+IPv4 或 IPv4+IPv6，防止拆条导致 `(!A) OR (!B)` 恒真漏洞）；单一族取反仅作用于该族（`!MAC` 同时覆盖 v4+v6；`!IPv4` 作用于 IPv4 流；`!IPv6` 作用于 IPv6 流）。
     - 正向匹配支持 MAC / IPv4 / IPv6 混合，按协议族安全拆分成多条共享 `comment "pbr:${sec}"` 的规则（`ip` 与 `ip6` 绝不混于同一条规则）。
  4. **`dnsmasq` `nftset` 能力探测（防破坏普通 `dnsmasq`）**：
     - 写入 `/tmp/dnsmasq.d/95-zwrt-pbr.conf` 前探测 `dnsmasq --version 2>/dev/null | grep -q 'nftset'`（`$SR` 测试模式可通过 `${SR}/tmp/mock-dnsmasq-ver` 模拟，缺省视为支持），结果写入 `${SR}/tmp/zwrt-pbr-dnsmasq-cap`（`1` 或 `0`）。
     - 支持时生成 `dom_${safe_sec}` (`ipv4_addr`) + `dom6_${safe_sec}` (`ipv6_addr`) 及单行双栈 `nftset=/${d}/4#inet#zwrt_pbr#dom_${safe_sec},6#inet#zwrt_pbr#dom6_${safe_sec}`。
     - 不支持时**拒绝写入 `95-zwrt-pbr.conf`**（并清理残留文件，避免 `dnsmasq` 启动失败拖垮局域网 DNS/DHCP），跳过域名集合规则并在日志与 `state` RPC 中返回 `dnsmasq_nftset_supported: false` 提示安装 `dnsmasq-full`。
- **并发加锁 (`flock`)**：
  - 在 `/usr/sbin/zwrt-pbr` 的 `apply`/`stop`/`flush` 入口使用 `/var/lock/zwrt-pbr.lock` 串行加锁（无 `flock` 回退 `mkdir` 锁），调用外部服务时关闭 FD `9>&-`；`92-zwrt-pbr` 增加 1 秒防抖合并并发接口事件。

#### B. 升级 RPC 与 Trace 诊断引擎 (`zwrt-pbr.uc`)
- `save_rule` 校验 IPv6 地址/CIDR、前置 `!` 取反、拒绝中间 `!`、拒绝取反字段混合类型（`negated_mixed_types_unsupported`）、拒绝纯 IPv4 源配纯 IPv6 目标等跨族矛盾（`family_mismatch`）。
- `save_global` 增加可选 `src_ifaces` 参数并白名单校验。
- `state` 返回 `global.src_ifaces`、`dnsmasq_nftset_supported`，Uplink 对象新增 `gateway6`、`ip6`、`mark_mask: '0x00f00000'`。
- `trace` 支持：多 MAC 列表精确匹配、完整 IPv6/CIDR（`::` 展开 + `/1..128`）匹配、`!` 取反逻辑、读取实时 `nft -j` 中 `dom_<sec>` / `dom6_<sec>` 集合元素（支持以 IP 反查域名规则命中）并返回 `family`。

#### C. 版本与 UI 更新
- `PKG_VERSION:=1.2.0`，`version: '1.2.0'`，CSS `?v=1.2.0`。
- Uplink 卡片展示双栈 IPv6 信息与 `0x00100000/0x00f00000` 标记；全局栏增加入站接口模式选择（`仅 br-lan` / `自动覆盖全内网与 VPN (auto)` / 自定义）；未检测到 `dnsmasq-full` `nftset` 支持且存在域名规则时显示明确提示条。

---

### 6.3 `luci-app-zwrt-behav` (`v1.1.0` → `v1.2.0`)

#### A. 消除 1,440×/天闪存磨损 + 零抖动状态差跳过重建 + 严格计数提交顺序
- **文件**：`root/usr/sbin/zwrt-behav`、`root/usr/share/rpcd/ucode/zwrt-behav.uc`
- **双层状态存储**：
  - 热态（tmpfs 零磨损）：`USAGE_RAM="${SR}/tmp/zwrt-behav-usage.state"`；冷态（Overlay）：`USAGE_PERSIST="${SR}/etc/zwrt-behav-usage.state"`。
  - 冷启动时若 `USAGE_RAM` 不存在且 `USAGE_PERSIST` 存在，先复制初始化 `USAGE_RAM`。
  - **受控刷盘 (`persist_usage_if_due`)**：仅在 `stop`/`reset-quota`/`flush-usage`、跨天/跨月周期切换、或距上次刷盘（`${SR}/tmp/zwrt-behav-persist.ts`）满 **3600 秒**，且 `USAGE_RAM` 与 `USAGE_PERSIST` 内容确有差异时原子落盘。
  - `zwrt-behav.uc` `readRuntimeState()` 优先读 `/tmp/zwrt-behav-state` 与 `/tmp/zwrt-behav-usage.state`，回退 `/etc/zwrt-behav-usage.state`。
- **先建后比、后提交 `USAGE_RAM`（零抖动 & 零重复计数）**：
  1. 在设备循环内仅收集新字节数到临时表 `$usage_keep`（保留 `last_nft = cur_nft`）与 `$usage_reset`（预备 `last_nft = 0`），**绝不在 `nft -f` 之前改写 `$USAGE_RAM`**。
  2. 生成候选 `$nft_next` 与 `$tc_next`。
  3. 若 `mode == tick` 且 `cmp -s "$nft_next" "$NFT_DUMP_OUT"` 且 `cmp -s "$tc_next" "$TC_LOG_OUT"` 且（非 `$SR`）`nft list table inet zwrt_behav` 存在：
     - **完全跳过 `nft -f` 与 `tc` 操作**，提交 `$usage_keep` → `$USAGE_RAM`（计数器连续累积不归零、零断流抖动）。
  4. 若需要应用 `nft -f`：
     - 若 `nft -f` 返回 `0`（或 `$SR` 模拟模式）：更新 `$NFT_DUMP_OUT` 并提交 `$usage_reset` → `$USAGE_RAM`（精确对齐新表 0 起点）；
     - 若 `nft -f` 失败：提交 `$usage_keep` → `$USAGE_RAM` 并记录日志（绝不因重置 `last_nft=0` 导致下次翻倍重复计数）。
  5. 全脚本入口使用 `/var/lock/zwrt-behav.lock`（`flock` 回退 `mkdir` 锁）防 cron 与 RPC 并发竞态。

#### B. `forward` 链提前打标（真兼容流分载旁路）+ IPv6 管控 + 防抖流表驱逐
- **全部逻辑统一收敛至 `chain forward`（`priority filter - 5`，严格早于 `fw4 forward` 的 `priority 0`）**：
  - **彻底移除无效的 `inet postrouting` 与 `ether daddr` 规则**（在三层转发 `postrouting` 中出向以太头尚未封装，`ether daddr` 无法匹配 WAN→LAN 下载）。
  - **IPv6 邻接解析 (`resolve_mac_ips6`)**：合并 `ip -6 neigh show`（`$SR` 读 `${SR}/tmp/mock-ip6-neigh`）与 `${SR}/tmp/hosts/odhcpd`，过滤 `fe80::` 与 `FAILED`，单设备最多取 8 个去重地址。
  - **`chain forward` 规则顺序**：
    1. 双向封禁：`ether saddr @blocked_macs counter drop`、`ip daddr @blocked_ips4 counter drop`、`ip6 daddr @blocked_ips6 counter drop`。
    2. 流量计数：`ether saddr ${mac} counter name cnt_${hex}`、`ip daddr ${ip} counter name cnt_${hex}`、`ip6 daddr { ${ips6} } counter name cnt_${hex}`。
    3. 上行限速：`iifname "${LAN_DEV}" ether saddr ${mac} limit rate over ${up_kB} kbytes/second burst ${burst} kbytes drop`（`burst = clamp(up_kB * 2, 32, 4096)` kbytes，避免 TCP 慢启动过度丢包）。
    4. **下载 HTB 打标（槽位 `1..126`，`0x01000000`..`0x7e000000`）**：
       - `oifname "${LAN_DEV}" ip daddr ${ip} meta mark set meta mark & 0x80ffffff | ${mark_hex} ct mark set ct mark & 0x80ffffff | ${mark_hex}`
       - `oifname "${LAN_DEV}" ip6 daddr { ${ips6} } meta mark set meta mark & 0x80ffffff | ${mark_hex} ct mark set ct mark & 0x80ffffff | ${mark_hex}`
    5. **仅限上行/配额设备的流分载防绕过标记（保留槽位 `127` = `0x7f000000`）**：对未阻断且 `down_kbps == 0` 但 `up_kbps > 0 || quota_mb > 0` 的设备，在 `forward` 中为 `ether saddr ${mac}` / `ip daddr ${ip}` / `ip6 daddr` 打 `0x7f000000`（不配 `tc filter`，走全速默认类 `1:999`，但能被 `TurboACC proxy_bypass` 识别并跳过 `flow offload @ft`）。
  - **`tc filter`**：`tc filter add dev "$LAN_DEV" parent 1: protocol all prio 1 handle "${mark_hex}/0x7f000000" fw flowid "1:${cid}"`。
- **防抖动流表/Conntrack 驱逐（拒绝因 IPv6 隐私地址轮换误刷全路由流表）**：
  - 维护独立策略签名文件 `${SR}/tmp/zwrt-behav-policy.sig`（仅记录各设备 `mac|reason|down_kbps|up_kbps`，**不含**瞬态 IPv6 邻接地址）。
  - **仅当**：某设备状态从 `none → blocked`（新阻断），或策略签名发生变化（有效限速/阻断变更）时，才执行 `nft flush flowtable inet fw4 ft`（`$SR` 写入 `${SR}/tmp/zwrt-behav-flushed`）；仅对新进入阻断态的设备 IPv4/IPv6 调用 `conntrack -D -s/-d`（若已装 `conntrack`）。被动 IPv6 隐私地址更新仅原子刷新 `zwrt_behav` 表，绝不打断其他终端硬件加速。

#### C. 严格非破坏性 SQM/QoS 保护
- **所有权与冲突规则（明确裁决：绝不静默覆盖用户 SQM/QoS）**：
  - 使用 `${SR}/tmp/zwrt-behav-tc-owned` 标记本插件是否创建了 `$LAN_DEV` 根队列。
  - 当 `has_dl_limit == 1` 且 `zwrt-behav-tc-owned` **不存在**时，检查 `tc qdisc show dev "$LAN_DEV"`（`$SR` 下可由 `${SR}/tmp/mock-tc-qdisc` 模拟）：
    - 若根队列已是外部主动 QoS 队列（匹配 `qdisc (cake|htb|hfsc|tbf) `）：**跳过安装 HTB，绝不覆盖用户队列**，写入告警 `${SR}/tmp/zwrt-behav-tc-warn`（`foreign_qdisc:<qdisc>:<dev>`）并在 `overview` RPC 返回 `tc_warning` 提示用户（`nft` 阻断/配额/上行限速照常生效）；
    - 否则（系统默认 `noqueue`/`pfifo_fast`/`fq_codel 0:`/`mq` 等，或已拥有 `zwrt-behav-tc-owned`）：清理旧告警、应用 HTB 树并写入 `zwrt-behav-tc-owned`。
  - 当 `has_dl_limit == 0` 或 `stop` 时：**仅当 `zwrt-behav-tc-owned` 存在**时才执行 `tc qdisc del dev "$LAN_DEV" root` 并移除标记。

#### D. 多时间槽日程 + 家长/访客快速模板 + 甘特图防数据丢失
- **向后兼容 UCI Schema**：保留 `sched_enabled` / `sched_start` / `sched_end` / `sched_days`（Slot 1）；新增可选 `option sched_slots`（分号分隔，最多 4 槽，`HH:MM-HH:MM@1,2,3,4,5;23:30-08:00@6,7`）。引擎与 RPC 严格校验起止合法且 `start != end`、星期 `1..7`，同步写回 Slot 1。
- **甘特图交互安全规则**：
  - 0 或 1 槽设备：点击小时格保持 v1.1.0 原地快捷切换行为。
  - **2–4 槽设备**：行内显示 `多时段 (N)` 徽章，按今日 `dow` 并集渲染全部生效槽位；点击该行直接打开 `openEditModal(d)` 编辑全部时间槽，**绝不触发单槽 `toggleScheduleHour` 以防止静默擦除 Slot 2–4**。
- **UI 模板 & 版本**：弹窗新增 `儿童学习`、`访客限速`、`夜间睡眠`、`工作日专注` 一键模板；顶部展示 `tc_warning` 提示条（若有）。`PKG_VERSION:=1.2.0`，`version: '1.2.0'`，CSS `?v=1.2.0`。

---

### 6.4 `luci-app-zwrt-files` (`v1.1.0` → `v1.2.0`)

#### A. 修复 CGI 3 项高危安全与稳定性漏洞 (`root/www/cgi-bin/zwrt-files-io`)
1. **符号链接沙箱逃逸修复（CRITICAL）**：
   - 新增便携函数 `canonical_existing_path()`：优先 `realpath "$1"`，回退 `readlink -f "$1"`；若均不可用且 `[ -L "$1" ]` 直接拒绝。
   - `GET` 下载：必须解析**目标文件本身** `REAL_FULL`，校验 `[ -f "$REAL_FULL" ]` 且 `in_authorized_root "$REAL_FULL"` 后才输出。
   - `POST` 上传：校验父目录 `REAL_DIR` 在沙箱内且拒绝覆盖已有符号链接（`[ ! -L "${REAL_DIR}/${FILE_NAME}" ]`，否则 `403 symlink_denied`）。
2. **防 OOM 上传上限 & 剩余空间守卫（32-bit 安全 + BusyBox 兼容）**：
   - 从 `/etc/config/zwrt_files` 读取 `option max_upload_mb`（默认 `512`，安全上限 **`1..2047` MiB**，保证 `MAX_BYTES <= 2146435072 < 2^31 - 1`，彻底杜绝 32 位 MIPS/ARM32 整数溢出）。
   - 用 `df -kP "$REAL_DIR"` 读取可用 `AVAIL_KB`，保留 `16384 KB` 安全余量（测试可通过 `ZWRT_FILES_RESERVE_KB` 覆盖）。
   - `CONTENT_LENGTH` 存在时先验超限（`413 upload_too_large` / `507 insufficient_space`），零字节落盘。
   - 流式落盘时探测 `head -c` 是否可用：可用时用 `head -c "$((MAX_BYTES + 1))"` 截断探测防无 `Content-Length` 分块打爆内存；不可用（极简 BusyBox）且缺失 `CONTENT_LENGTH` 时直接返回 `411 Length Required`（已校验 `CONTENT_LENGTH <= MAX_BYTES` 时再执行 `cat`）。
3. **原始查询参数预检 + 完整 JSON 转义**：
   - 在 `urldecode` **之前**检查原始 `QUERY_STRING` 的 `path` 值，直接拦截 `%00`、`%0[0-9a-fA-F]`、`%1[0-9a-fA-F]`、`%5[cC]`（彻底堵死 `%0a` 被 `$(...)` 吃掉尾换行以及 `%5c`/`%00` 被 `xargs printf '%b'` 误解析的问题）。
   - 将 `urldecode()` 改用纯 `awk` 十六进制解码（不解释 `\` 转义、不吞尾换行），并在 `json_escape()` 中转义 `\`、`"`、`\r`、`\n`、`\t` 及全部 `< 0x20` 控制字节。

#### B. 文本编辑器二进制保护 + 新建文件 (`zwrt-files.uc` & `overview.js`)
- `read_text` 新增 `isBinaryContent(content)`：检测字符串含 `"\x00"` 或前 4096 字节非打印控制字符占比 `> 10%`，命中返回 `{ ok: false, error: 'binary_file' }`。
- 文件浏览页新增 `+ 新建文件` 按钮。

#### C. 软链安全的文件操作 + 抗 Zip-Slip/BusyBox 兼容压缩解压
- **新增叶节点不穿透助手 `resolveSandboxedLink(logicalPath)`**（仅对父目录调用 `realpath()` 并验沙箱，对叶节点只用 `lstat()`，绝不穿透叶节点软链）：
  - **`remove` (`{ path, recursive? }`)**：改用 `resolveSandboxedLink()`。
    - 禁止删除授权根目录自身。
    - 若 `lstat().type == 'link'`（含悬空软链或指向 `/etc/passwd` 的逃逸软链）：**永远只 `unlink(leaf)` 删除软链本身，绝不执行 `rm -rf`、绝不穿透目标**！
    - 普通目录：`recursive != true` 保持返回 `directory_not_empty`；`recursive == true` 经上述校验后执行 `system(['rm', '-rf', res.host])`。前端对非空目录弹二次危险确认框。
  - **`chmod` (`{ path, mode }`)**：改用 `resolveSandboxedLink()`；若 `lstat().type == 'link'` 直接拒绝（`cannot_chmod_symlink`）；校验 `/^[0-7]{3,4}$/`，执行 `system(['chmod', mode, res.host])`。`list` 新增 `mode` 与 `is_link` 字段。
  - **`rename` & `move` (`{ src, dst_dir, new_name? }`)**：源路径改用 `resolveSandboxedLink()`（移动/改名软链本身不穿透），禁止移出/移入自身子目录、禁止移动根目录、禁止覆盖已存在目标；同文件系统优先 `rename()`，跨文件系统用 `system(['mv', src.host, dst.host])`。
  - **`copy` (`{ src, dst_dir, new_name? }`)**：源经 `resolveSandboxedLink()` 校验，若为符号链接直接拒绝或仅限沙箱内目标（为防递归复制携带指向沙箱外的软链，禁止复制符号链接本身 `cannot_copy_symlink`），普通文件/目录执行 `system(['cp', '-a', src.host, dst.host])`。
  - **`extract` (`{ path, dst_dir? }`)**（兼容 BusyBox `tar`/`unzip` + 抗 Zip-Slip/软链链/炸弹）：
    - 支持 `.tar.gz`/`.tgz`/`.tar`（系统内置 `tar`）与 `.zip`（运行时探测 `unzip`，缺省返回 `unzip_not_installed`）。
    - **解压前强制安全预检**：
      - `tar -tvzf` / `tar -tvf`：仅允许常规文件（`-`）与目录（`d`），**一律拒绝 `l`（软链）、`h`（硬链）、`b`/`c`/`p`（设备/管道）**，彻底免疫多步软链穿透攻击；同时拒绝任何以 `/` 开头、含 `..` 路径段或反斜杠的路径。
      - `unzip -l`（兼容 BusyBox 与 Info-ZIP）：解析条目数与总解压字节数，拒绝 `/`、`..`、`\`；若 Info-ZIP 支持 `unzip -Z -s`，同步拒绝 `l` 软链条目。
      - 强制条目数 `<= 2000` 且总解压字节数 `<= max_extract_mb`（默认 `256` MiB，且小于目标目录剩余空间减 `16` MiB）。
      - 预检目标路径 `dst_dir` 内所有已存在的祖先/目标路径组件均不得为符号链接（`lstat().type != 'link'`）。
    - 预检全部通过后执行解压（`tar -xzf`/`tar -xf`/`unzip -oq`）。
  - **`compress` (`{ paths, dst_dir, name, format? }`)**：
    - 校验 1..50 个同父目录沙箱路径，全部条目以 `'./' + basename` 传参（彻底杜绝 `-` 开头文件名触发选项注入，兼容 BusyBox 与 GNU `tar`/`zip`），支持 `tar.gz`（默认）与可选 `zip`。
  - **前端多选批量操作**：列表行新增复选框与批量工具栏（`批量压缩 .tar.gz`、`批量移动`、`批量删除`），单行补齐 `复制`/`移动`/`权限`/`解压`。

#### D. 仅限外置 USB 块设备发现、安全挂载/弹出与可选 SMART + ACL 最小权限
- **升级 `disks` RPC**（保留 `disks: [...]`，新增 `block_devices: [...]`）：
  - 解析 `block info 2>/dev/null`（`$SR` 读 `${SR}/tmp/mock-block-info`）与 `/proc/mounts`（`$SR` 读 `${SR}/tmp/mock-proc-mounts`）。
  - 标记 `is_system_disk`（该分区所属整盘上存在挂载于 `/`、`/overlay`、`/rom`、`/boot`、`/boot/efi` 的分区）及 `removable`。
  - 可选 SMART：仅当 `/usr/sbin/smartctl` 可执行（或 `$SR` 存在 `${SR}/tmp/mock-smart-<disk>`）时以 `-n standby -H -A` 不唤醒休眠盘查询健康与温度；缺省静默返回 `smart: null`。
- **`disk_mount` (`{ device }`) 严格防系统盘暴露**：
  - 仅匹配带分区号的块设备 `/^\/dev\/(sd[a-z][0-9]+|nvme[0-9]+n[0-9]+p[0-9]+|mmcblk[0-9]+p[0-9]+)$/`（拒绝整盘 `/dev/sda`）。
  - 拒绝已挂载设备、**拒绝 `is_system_disk == true` 的任何分区**（如 AP3000M 的 `mmcblk0p*` 绝不允许挂入 `/mnt` 暴露 overlay/boot）、仅允许白名单文件系统（`ext4`/`ext3`/`ext2`/`exfat`/`vfat`/`ntfs`/`ntfs3`/`btrfs`/`xfs`/`f2fs`）。
  - 挂载到 `/mnt/<devname>`（自动创建目录）。
- **`disk_eject` (`{ mount }`)**：仅允许卸载严格位于 `/mnt/<sub...>` 或 `/opt/<sub...>` 且在 `/proc/mounts` 中确为挂载点的路径，执行 `sync` + `umount`，忙碌返回 `device_busy`。
- **最小权限 ACL（不给只读角色提权）**：
  - `luci-app-zwrt-files-disk` **保持纯只读**（仅 `disks`, `du`），不添加任何写权限。
  - `copy`、`move`、`chmod`、`extract`、`compress`、`disk_eject`、`disk_mount` 仅加入主角色 `luci-app-zwrt-files` 的 `write`。
- **UI & 版本**：Tab 3 挂载卡片对可安全弹出的非系统 `/mnt/*` 挂载点显示 `安全弹出` 按钮与可选 SMART 状态；未挂载的外置非系统分区显示 `挂载到 /mnt`。`PKG_VERSION:=1.2.0`，`version: '1.2.0'`，CSS `?v=1.2.0`。

---

## 7. Builder Spec 审校关键裁决记录（供确认时一并复核）

独立审校代理对初稿查出了 13 项工程与安全细节，已在上方正文中全部修正并做出如下明确裁决：

1. **TurboACC `fw4` 模板顺序**：上游 `fw4` 中 `chain-pre/forward` 位于 `flow offload @ft` 之后 → 改为检查 `/usr/share/firewall4/templates/ruleset.uc` 实际顺序，仅当定制模板确在 `flow offload @ft` 之前时用 `chain-pre/forward`，上游标准模板维持 `ruleset-post` 并收窄为 `meta l4proto { tcp, udp }` 且逆序插入保序。
2. **Behav 打标 Hook 前移**：由 `inet postrouting` 整体前移至 `chain forward (priority filter - 5)`，移除无效的 `ether daddr` 规则，使 `TurboACC proxy_bypass` 可真实看见限速/配额标记（新增保留槽 `0x7f000000` 专供上行/配额防流分载绕过）。
3. **PBR 出口发现、`wan`/`wan6` 合并与回程路由**：通过 `/etc/config/firewall` 区域过滤内部 VLAN/Guest，共享 L3 设备的 `wan`+`wan6` 自动合为双栈槽位，`ct mark` 回填规则加 `${in_cond}` 入站守卫，自定义路由表 `101..115` 复制全部非 `default` 主表双栈路由，写 `95-zwrt-pbr.conf` 前先探测 `dnsmasq` `nftset` 能力。
4. **PBR `!` 取反规则**：禁止在带 `!` 的字段内混合 MAC/IPv4/IPv6（杜绝拆条触发德摩根恒真漏洞）。
5. **Behav 与 SQM 冲突策略**：检测到 `$LAN_DEV` 上存在非本插件创建的 `cake`/`htb`/`hfsc`/`tbf` 根队列时，**不覆盖**用户队列，保留 `nft` 阻断/配额/上行限速并在 UI 展示明确冲突告警。
6. **Behav 流表驱逐与计数提交**：仅策略变化或 `none → blocked` 时刷新 `fw4 ft`（避免 IPv6 隐私地址轮换误刷全路由流表）；`USAGE_RAM` 在 `nft -f` 成功后才将 `last_nft` 归零。
7. **Behav 多时段甘特图**：2–4 个时间槽设备在甘特图行点击时直接弹出多槽编辑弹窗，禁止单槽点击防止误删 Slot 2–4。
8. **Files 叶节点符号链接与归档安全**：`remove`/`chmod`/`rename`/`move` 改用父目录 `realpath` + 叶节点 `lstat`（软链只删自身绝不 `rm -rf` 穿透）；`extract` 拒绝 tar 软/硬链/设备节点并兼容 BusyBox `unzip -l` 与解压大小上限；`compress` 统一用 `./<name>` 防选项注入。
9. **Files 外置盘挂载与 ACL**：`disk_mount` 严格排除包含系统分区（`/`、`/overlay`、`/rom`、`/boot`）的整盘，并保持 `luci-app-zwrt-files-disk` 只读不提权；CGI `max_upload_mb` 上限 2047 MiB（32-bit 安全），原始 query 预检控制字符并改用 `awk` 安全解码。
10. **TurboACC 代理自愈与 DSCP**：增加 30s 防重入冷却与独立 nft 表检查杜绝误重启；`dscp:be` 规范化为 `cs0`。

---

## 8. 交由实现阶段（Builder）决定的细节

- 新增 UI 控件（多选栏、多时间槽编辑器、USB 块设备卡片、入站接口选择）的具体 CSS 间距与响应式断点（沿用各插件既有暗/亮主题变量与 `prefers-reduced-motion` / `html[data-aurora-motion="off"]` 契约）。
- 单元测试 fixture 目录组织与用例划分粒度（须覆盖本规范全部安全、并发、双栈、跳重建与真实 `ucode` CI 契约）。
- `OpenWRT-CI/Profiles/packages.lock.json` 的统一 SHA 同步时机（在 4 个插件 CI 全绿并发布 Release 后统一执行）。
