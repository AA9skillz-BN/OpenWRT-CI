# ZWRT Wave 3 社区最佳实践与硬件感知深度打磨设计规范

> **状态**：已通过独立 `pro` Builder 复核并吸收全部 10 项裁定，待用户最终确认  
> **日期**：2026-12-27  
> **涵盖仓库（3 个）**：
> 1. `AA9skillz-BN/luci-app-zwrt-fm350`（`v1.4.0` → `v1.5.0`，基线 `d760e23`）
> 2. `AA9skillz-BN/luci-app-zwrt-fancontrol`（`v1.4.0` → `v1.5.0`，基线 `a00e02a`）
> 3. `AA9skillz-BN/luci-app-zwrt-dash`（`v2.7.0` → `v2.8.0`，基线 `3cd8ccf`）
> **同步目标**：`AA9skillz-BN/OpenWRT-CI/Profiles/packages.lock.json`

---

## 1. 背景与目标（Intent & Why）

Wave 1（网络与共享 4 插件）与 Wave 2（运维与生命周期 4 插件）均已发布并同步锁文件。Wave 3 聚焦 ZWRT 硬件感知与主控台 3 大核心插件（5G 蜂窝 `zwrt-fm350`、通用温控风扇 `zwrt-fancontrol`、硬件拓扑仪表盘 `zwrt-dash`）。

代码审计发现了一批高影响现网隐患：
1. **`zwrt-fm350`**：Rust `fm350d` 的 AT 看门狗使用墙钟 `SystemTime`（无 RTC 路由器首次 NTP 校时可误触发 USB 重置或下溢 `panic="abort"`）；长短信 UDH 切片缺边界校验且 GSM-7 重复跳字节导致分片短信必乱码/可崩守护；IMEI 写保护可被 `;` 链式 AT 命令绕过；5G 高速下 `5 MiB` 落盘阈值每 2–10 秒写 Flash；`zwrt-wan-failover` 切换时不删旧 metric 路由、未清 flowtable、网关 `awk` 误抓 IPv6/子网且与 Rust `route_guard` 互相打架；`acl.d` 只读角色误授予 `task_submit`/`task_cancel` 与 `/usr/sbin/fm350d` exec；前端 `diag.js`/`sms.js`/`overview.js` 存在配置键名与定时器泄漏缺陷。
2. **`zwrt-fancontrol`**：高温锁定 `crit_latched` 在传感器偶发空读时会误解除；低占空比 `selftest` 优先级高于 `crit_guard`；`ramp_step` 覆盖启转脉冲导致停转；冬季 `<1°C` 触发 100% 故障保护；多传感器同名 ID 冲突；前端 `||` 逻辑导致用户无法保存 `0` 值；拖拽曲线与 3 秒轮询销毁活动 DOM；Webhook 令牌暴露在 `curl` 命令行参数并同步阻塞温控主循环 10–20 秒。
3. **`zwrt-dash`**：4 项现网核心交互失效（Wi-Fi 踢下线、5G 生态胶囊、5G 抽屉 404 链接、5G 重拨 `reconnect`）；`zwrt-ledsched` 早晨恢复破坏 `netdev` 灯效且每次 `zwrt_dash` UCI 提交都重写 Flash 上的 `/etc/crontabs/root`；BusyBox `sed` BRE 破坏 Wi-Fi 噪声采集；`overview.css` 残留 4 处 `backdrop-filter`；尚未打通 Wave 2 的 `zwrt-fix`/`zwrt-wizard`/`zwrt-ota`/`zwrt-behav` 联动与客户端 IPv6 双栈连接归因。

Wave 3 目标是**根治上述全部 P0/P1 安全、稳定与交互缺陷**，同时吸收 `QModem`/`3ginfo-lite`/`luci-app-fancontrol`/`luci-mod-dashboard` 等 2025–2026 高星社区实践，让三大硬件与主控插件达到长期无人值守生产标准。

---

## 2. 目标、非目标与反目标（Goals / Non-Goals / Anti-Goals）

### Goals
- 全部 3 个插件通过严格 RED→GREEN TDD（含本地 `cargo test --locked`、Python `unittest`、Node.js UI 行为测试）与 GitHub Actions 真实 Linux `ucode` + `aarch64-unknown-linux-musl` CI。
- 修复所有 P0/P1 安全漏洞、守护 `panic`/卡死、Flash 磨损风暴、热控失效与前端断链。
- 补齐 2025–2026 高星社区核心能力：完整长短信分片重组/发送、防抖+流表刷新多出口、5G SA `C5GREG`、可配置探针、可选 `v6_lan_relay`、异步安全 `curl -K` Webhook（含飞书 HMAC 与恢复通知）、`pwm_invert`/`min_spin_duty`/CSV 导出、Wave 2 全生态联动与 IPv6 双栈终端归因。

### Non-Goals
- 不触碰在线路由器 `192.168.88.1`。
- 不在 `fm350d` 的 `rust/Cargo.toml` 中引入任何新第三方 crate（严守 `--locked` 零新增依赖、单静态二进制约束）。
- 不新增常驻后台守护进程（`zwrt-dash` / `zwrt-ledsched` / `zwrt-wan-failover` 维持零常驻）。
- 不修改内核模块 `airpi-gpio-fan.c` 的 ABI 或破坏旧内核（6.0–6.19）编译兼容性（仅做安全的参数边界与零占空比定时优化）。
- 不做 Wave 4 插件（`zwrt-ai`、`luci-theme-zwrt`）。

### Anti-Goals
- 绝不在 `ucode` 中引入 `/\x00/`、PCRE `(?:`/`+?`/`*?`/`??`、`[...\s\d\w...]` 或 JS 原型方法（`.toUpperCase()` 等）。
- 绝不在 BusyBox `ash`/`awk`/`sed` 中引入 GNU 扩展（`sed` 无 `-E` 下的 `\?`/`\+`、`awk` `{m,n}`、`sort FILE -o FILE`）。
- 绝不在前端 CSS 中引入或残留 `backdrop-filter` 与硬编码 `#333`/`#e6e6e6`。
- 绝不在 `curl` argv、未脱敏 RPC 响应或全局可读临时文件中暴露 Webhook 密钥/URL 令牌或拨号密码。

---

## 3. 全局硬约束（Constraints）

- **Rust `fm350d` 约束**：仅使用现有 `Cargo.lock` 依赖（`serialport`、`serde`、`serde_json`、`libc`、`tokio`）；`Cargo.toml` 与 `Cargo.lock` 同步更新至 `1.5.0`，确保 `cargo test --locked` 与 `cargo build --release --locked --target aarch64-unknown-linux-musl` 100% 通过。
- **零 Flash 磨损**：运行时状态/缓存/历史仅写 `/tmp`；持久统计（`fm350-traffic.json`）与 crontab（`/etc/crontabs/root`）严格做时间/阈值节流与 `cmp -s` 差异检测。
- **跨插件数据契约**：
  1. `zwrt-fm350` ↔ `zwrt-dash`：`zwrt-dash` 零 fork 读 `/tmp/fm350.cache.status`，5G 路由统一为 `admin/modem/fm350/overview`，重拨调用 `luci.fm350 dial`，快捷生态条读取 `fm.available` / `fm.active`。
  2. `zwrt-fm350` ↔ `zwrt-fancontrol`：`zwrt-fancontrol` 优先读 `/tmp/zwrt-fm350-temp`，次选零 fork 读 `/tmp/fm350.cache.status`（注意该文件首行为 epoch 时间戳、其余为 JSON，温度路径为 `.status.temperature.peak` / `.status.temperature.modem`），仅在系统存在 `/etc/init.d/modem_ctrl` 时才调用 `ubus call modem_ctrl info`。
  3. `zwrt-fancontrol` ↔ `zwrt-dash`：`zwrt-dash` 优先零 fork 读 `/tmp/zwrt-fan/state.json`，统一将 `override` 模式显示为「临时覆写」（与 `airpi-fanctl` 一致）。
  4. Wave 2 ↔ `zwrt-dash`：`zwrt-dash` 读取 `/tmp/zwrt-fix-cache.json`（`critical_count > 0` 触发 Hero Health 告警，跳转 `admin/system/zwrt-fix`）、读取 `zwrt_wizard.main.completed`/`role`（路由 `admin/system/zwrt-wizard`，角色映射 `main→主路由`、`bypass→旁路由`、`ap→纯无线 AP`，未完成时展示引导按钮）、读取 `/tmp/zwrt-ota-check.json` 的 `update` 与 `latest` 字段在右侧生态卡同步展示，并在客户端抽屉提供 `admin/network/zwrt-behav` 一键跳转。
- **零新增外部硬依赖（Builder 复核裁定）**：不为 `fm350`/`fancontrol`/`dash` 新增 `+jq`/`+conntrack`/`+curl`/`+openssl-util` 硬依赖（仅 `zwrt-dash` 补齐核心 ucode 模块 `+ucode-mod-fs +ucode-mod-uci +ucode-mod-ubus`）；所有可选工具均有纯 BusyBox/`awk` 降级或显式缺失提示。
- **向后兼容**：保留既有 UCI 配置节名与键名（新增选项全部提供安全默认值，升级零人工干预）；`luci-app-zwrt-dash` 保留 `luci.ap3000m_dash` 兼容 ubus 对象。

---

## 4. 方案比选（Approaches Considered）

| 方案 | 说明 | 权衡 | 决策 |
| :--- | :--- | :--- | :--- |
| **方案 A（已选定）** | **全栈深度打磨（Rust `fm350d` + `ucode`/Shell + LuCI 全闭环）**：同步修复全部 P0/P1 缺陷并落地 2025–2026 社区核心特性，补齐 `zwrt-fm350` CI 中的真实 Linux `ucode` 验证。 | 改动最完整，需同时过本地 `cargo test` + CI `aarch64-musl` + `ucode` 门禁，彻底消除底层隐患并达成社区一流体验。 | **采用** |
| **方案 B** | 仅修 P0/P1 Bug 与安全漏洞，不新增社区功能。 | 改动小但无法补齐长短信、IPv6 双栈、PWM 反转/启转校准与 Wave 2 生态联动。 | 否决 |
| **方案 C** | 冻结 Rust `fm350d`，仅改脚本与前端。 | 遗留 NTP 误重置/panic、长短信 panic/乱码、IMEI `;` 绕过与 5G Flash 磨损 4 个严重底层缺陷。 | 否决 |

---

## 5. 各插件详细设计

### 5.1 `luci-app-zwrt-fm350`（`v1.4.0` → `v1.5.0`）

#### A. 版本、CI 与打包契约
- `Makefile` `PKG_VERSION:=1.5.0`、`rust/Cargo.toml` + `rust/Cargo.lock`（当前为 `1.2.0`）同步更新至 `version = "1.5.0"`、`htdocs/luci-static/resources/zwrt-fm350/api.js` `ZWRT_FM350_VER = '1.5.0'`。
- `.github/workflows/ci.yml` 的 `package-contracts` 任务增加缓存编译固定版本 `ucode`（`aabdeb4f5060c91c5929bf6d7af745c6aabf5ec5`）+ `fs.so`，使 `ucode -c` 与 `fm350.uc` 契约测试在 CI 真实执行。
- `root/lib/upgrade/keep.d/luci-app-zwrt-fm350` 增加 `/etc/fm350/` 与 `/usr/share/fm350/sms_archive`。
- `Makefile` `prerm` 同步清理 `/etc/crontabs/root` 中的 `# zwrt-wan-failover` 行并执行 `zwrt-usbnic detach`（若存在）；`init.d/zwrt-multiwan` 补齐 `stop_service()`。

#### B. Rust `fm350d` 关键修复与社区升级
1. **单调时钟 AT 看门狗（`rust/src/at/worker.rs`）**：
   - 用基于 `OnceLock<Instant>` 单调基准的相对毫秒（`monotonic_ms()`）替换 `SystemTime::now()`，并使用 `saturating_sub` 计算经过时间，彻底免疫无 RTC 路由器的 NTP 正向/逆向跳变误触发 USB 重置与下溢 `abort`。
2. **IMEI 链式命令拦截（`rust/src/at/guard.rs`）**：
   - 将 AT 命令按 `\r`/`\n` 及**引号外 `;`** 拆分（去除前导 `AT` 前缀），对每一段子命令独立执行 `IMEI_FAMILIES` 校验，拦截 `AT+CSQ;+EGMREXT=...` 等 V.250 链式绕过。
3. **完整长短信 PDU 引擎（`rust/src/sms/pdu.rs`、`sms/mod.rs`、`sms/archive.rs`、`sms/webhook.rs`、`api/route.rs`）**：
   - **安全边界**：所有字节切片（SMSC、OA/DA 地址长度、UDH 长度、UDL）全部使用受检索引/饱和减法，杜绝畸形 PDU 触发 `panic="abort"`。
   - **GSM-7 UDH 修正**：记录 UDH 占用的 8-bit 字节数 `udh_octets`，计算填充比特 `fill_bits = (7 - (udh_octets * 8) % 7) % 7` 与跳过 septet 数 `udh_septets = (udh_octets * 8 + 6) / 7`，从正确比特位对齐解包剩余 `udl.saturating_sub(udh_septets)` 个 septet，恢复完整首段文本。
   - **UCS2 UDH 修正**：按 `udl.saturating_sub(udh_octets)` 截断有效载荷；**字母发件人**：当 `(addr_type & 0x70) == 0x50` 时按 GSM-7 解码发件人；**MO 已发 PDU**：识别 `status >= 2`（SMS-SUBMIT）偏移格式。
   - **长短信分片重组与分片发送**：解析 UDH IEI `0x00`（8-bit ref）与 `0x08`（16-bit ref），填充 `concat: { ref_id, total, seq }`；在 `sms/mod.rs` 列表输出中自动按 `(sender, ref_id, total)` 合并连续分片为一条完整短信（保留 `parts` 索引数组供一键整条删除）；Webhook 转发对不完整分片在内存缓冲最多 **60 秒**，齐片即合并推送，超时未齐则附带 `[部分分片缺失 x/N]` 标记冲刷推送（绝不静默丢弃告警）；发送端（`encode_submit_pdus`）在 GSM-7 `>160` 字符或 UCS2 `>70` 字符时自动拆分带 `0x00` UDH 头的多条 PDU（单条上限 153 GSM-7 / 67 UCS2）顺序发送。
   - **归档稳定性与智能增强**：`sms/archive.rs` 将 `DefaultHasher` 替换为纯 Rust 确定性 **FNV-1a 64-bit** 哈希；`record_sent` 传入实际发送时间戳使重复发送相同内容（如每日查话费）不被去重吞掉，`store_drop` 同步兼容匹配新版 FNV-1a 哈希与旧版 `time=None`/`DefaultHasher` 归档条目以保证升级后旧记录仍可删除；`webhook.rs` 改用 `t.peak.or(t.modem)` 触发高温告警、用 FIFO `VecDeque` 替代 `BTreeSet` 字典序淘汰历史指纹、纯 Rust 实现 SHA-256 + HMAC-SHA256 + Base64 支持 Feishu 签名及 WeCom/Bark 密钥透传；优化 `extract_otp()`（优先匹配「验证码/校验码/动态码/code/OTP」邻近的 4–8 位数字，避免误抓 `10086`/`2026`）；新增 `sms_auto_prune`（默认 `0` 关闭，开启后 SIM 存储 `>=90%` 自动清理最旧已读短信）。
4. **流量防 Flash 磨损与并发采样去抖（`rust/src/daemon/traffic.rs`）**：
   - 将脏字节落盘阈值从 `5 MiB` 提高到 `512 MiB`（时间兜底维持 300s、跨月/跨日立即落盘），5G 满速下 Flash 写入频率下降 >100×；当两次 `sample()` 间隔 `< 500ms` 时复用上次速率与快照，消除 `overview.js` 并发调用 `status()` + `traffic()` 导致的速率抖动。
5. **5G SA `C5GREG`、可配置探针、`route_guard` 协同、USB 重绑修复与 `v6_lan_relay`**：
   - `modem/signal.rs` & `modem/pdp.rs`：当 `CEREG` 未注册时补查 `AT+C5GREG?` 以准确识别纯 5G SA 注册态。
   - `net/probe.rs` & `config.rs`：新增 UCI 选项 `net_guard_probes`（逗号分隔 IPv4/IPv6，默认 `223.5.5.5,119.29.29.29,2400:3200::1,2402:4e00::`），同时驱动 `net_health` 与 `data_health(dev, true)`（首个有效 IPv4 探针替换硬编码 `223.5.5.5`），允许海外/禁 ICMP 运营商自定义探针，并对 `DataGuard::escalate()` 增加连续重启上限（每小时最多 3 次硬件重启，之后退避至 30 分钟冷却，避免无限重启循环）。
   - `net/heal.rs`：`route_guard` 检测 `/etc/config/fm350` 的 `multiwan.failover_enable == '1'` 时主动让权给 `zwrt-wan-failover`，避免双端互抢默认路由 metric；`reset_usb_data_dev` 改在重绑后先调用 `detect_dev(cfg)` 再检查驱动就绪，避免新旧网口名变化导致 12s 假失败。
   - `net/v6.rs` & `config.rs`：新增可选 `v6_lan_relay`（默认 `0`），开启时为 `dhcp.lan` 自动配置 `ra/dhcpv6/ndp='relay'`、设置 `dhcp.fm350v6.master='1'` 并写入 `/etc/fm350/v6_relay.applied` 标记；当 `v6_lan_relay` 从 `1` 关闭回 `0` 且标记存在（且当前为 `relay`）时，自动回滚 `dhcp.lan.{ra,dhcpv6}='server'`、删除 `dhcp.lan.ndp` 与 `dhcp.fm350v6.master` 并重载 `odhcpd`（不破坏用户自行设置的 `disabled` 旁路由策略）；同时修复 `config.rs` 白名单校验（移除 `_ => Ok(())` 兜底、修正 `uci set fm350.main=main` 保持节类型不变）与 `rpc/mod.rs` 超长行返回 `TooLong` 错误。
   - **配置密钥脱敏与实际保存链路（Builder 复核裁定，`api/route.rs` + `/api/set` + `dial.js`/`sms.js`）**：`GET /api/config` 不再回传明文 `password`/`webhook_secret`，改为返回空字符串 + `has_password`/`has_webhook_secret` 布尔位；实际保存入口 **`/api/set`**（`api.setBatch` 调用路径）收到空 `password`/`webhook_secret` 且批次中不含 `clear_password='1'`/`clear_webhook_secret='1'` 时保留原 UCI 密钥，显式传入 `clear_*='1'` 时清空；`dial.js`/`sms.js` 增加占位提示与「清除已保存密码/密钥」复选框，避免修改其他配置时误清空凭证。

#### C. `acl.d`、`fm350.uc`、多出口脚本与前端修复
- **`acl.d/luci-app-zwrt-fm350.json`（Builder 复核裁定）**：从 `read.ubus["luci.fm350"]` 移除 `task_submit`/`task_cancel`，移除 `read.file["/usr/sbin/fm350d"]`；新增只读 ubus 方法 `luci.fm350.sms.sms_read`（白名单仅限 `['list','capacity','get_smsc','store_stats','store_read']`），将 `read.ubus["luci.fm350.sms"]` 收紧为 `["list","sms_read"]`，把可写聚合入口 `"sms"` 与可改存储的 `"storage"` 严格限定在 `write.ubus["luci.fm350.sms"]`，并让前端只读调用走 `sms_read`（保留 `write` 侧 `sms` 兼容）。
- **`fm350.uc`**：
  - `probe_host`/`probe_host2` 正则收紧为 `/^[A-Za-z0-9][A-Za-z0-9.-]{2,63}$/`（拒绝前导 `-`）。
  - `daemon_alive()` 不再只依赖 `/var/run/fm350d.pid`，改为依次探测 `/var/run/fm350d.pid`、`/var/run/fm350d.lock` 持锁进程或本地 TCP 端口监听状态（修复 `toHexUpper` 固定 4 位十六进制补零并兼容大小端）。
  - `cache_put` 临时文件加入递增序号 `ridSeq` 防同秒碰撞；`sms`/`sms_read` 代理透传 `smsc`/`mem`/`enable` 并为 `sms list` 给予独立 25s 读取预算；后台 `popen` 补 `</dev/null`。
- **`zwrt-wan-failover` & `zwrt-usbnic` & `init.d/fm350-usb-compat`（Builder 复核裁定）**：
  - `zwrt-wan-failover`：**保持状态文件路径为 `/tmp/zwrt-multiwan.json`**（零破坏兼容 `fm350.uc` 与现有测试）并改用临时文件原子 `mv` 写入；**不引入 `jq` 硬依赖**，改用纯 POSIX `LC_ALL=C awk` 精确解析 `ubus` JSON 中 `"route"` 内 `target=="0.0.0.0"` 且 `mask==0` 的默认路由并兼容 PPPoE/P2P 零网关（`ip route replace default dev "$dev" metric "$m"`），同步用 `awk` 安全转义输出 JSON；加 `flock` 锁防并发；`ping` 加 `--` 并支持 2 次连续探测 + 失败/恢复 2 次防抖计数（`fail_streak`/`ok_streak` 持久化在 `/tmp/zwrt-multiwan.json` 中）；切换 metric 时先删除该接口旧 metric 默认路由再添加新 metric，并紧跟可选执行 `nft flush flowtable inet fw4 ft` 与 `conntrack -F`（`command -v` 守卫）。
  - `zwrt-usbnic`：幂等化 `attach_dev`（已绑定同一 `$dev` 且接口 UP 时跳过 `uci commit` 与 `network reload`）与 `detach_dev`（仅在 `zwrt_usbwan` 实际存在时才修改 UCI 与重载防火墙），彻底消除重载风暴与 Flash 磨损。
  - `init.d/fm350-usb-compat`（修正守卫方向）：`usb2_compat='1'` 时**必须正向检测到 FM350 设备**（`fm350_vid_pid_ok "$dev"`）才禁用 `usb2-port1`（保护空插槽与其他 USB 外设）；仅当用户显式配置 `usb2_compat='force'`（应对 USB3 枚举失败未出现 `idVendor` 的主板）且未检测到非 FM350 设备时才允许在空 `idVendor` 下禁用。
- **LuCI 前端（`overview.js` / `dial.js` / `sms.js` / `diag.js` / `fm350.css`）**：
  - 修复 `diag.js` `sshfwd_fwd_port` 读写键名并移除不支持的 USB 模式 `18`；修复 `sms.js` 读取 `sum.summary.operator_name` 高亮当前运营商并修复 `isGsm7()` 扩展字符计费；修复 `overview.js` `huntTimer` 泄漏（随 `document.hidden` 暂停、加 `inFlight` 锁并在视图销毁/DOM 脱离时自动清除）、邻区表外包 `overflow-x:auto` 防止移动端截断锁小区按钮；`dial.js` 补齐 `cid` 默认值 `1`、Multi-WAN 实时各出口健康/metric 状态表、`v6_lan_relay` 与 `net_guard_probes` 配置项，以及脱敏密码/密钥占位提示。

---

### 5.2 `luci-app-zwrt-fancontrol`（`v1.4.0` → `v1.5.0`）

#### A. P0 热控安全与算法修复（`core.uc`、`zwrt-fand`、`init.d/zwrt-fancontrol`、`airpi-gpio-fan.c`）
1. **`crit_latched` 防空读复位（`core.uc:1345-1355`）**：当 `ctrl.crit_latched == true` 且 `crit_t == null`（传感器瞬态空读）时，**保持 `crit_latched = true` 并维持 255 全速**，仅当读取到有效温度 `crit_t != null && crit_t <= release_t` 时才解除锁定。
2. **`crit_guard` 优先级严格高于 `selftest`（`core.uc:1317-1355`）**：将步骤 2（`crit_guard`）移至步骤 1（`selftest`）之前，高温过热时任何低占空比自检立即被 100% 强制全速抢占。
3. **启转脉冲与软爬坡解耦（`core.uc:1482-1500`）**：当 `need_kickstart == true`（从 0 启转）时，跳过本 tick 的 `ramp_step` 向下钳位（直接进入目标 `target_duty` 或至少 `min_spin_duty`），确保启转脉冲后风扇不会因 `ramp_step` 跌回死区停转。
4. **防抖堵转判定（`zwrt-fand`）**：`stall_streak` 仅在正常周期 tick 且距上次从 0 启动已超过 `max(kickstart_sec + 3, 5)` 秒时才累计，彻底消除 `forced` UI 唤醒误报堵转。
5. **严寒温度支持与多传感器唯一 ID（`core.uc`）**：
   - `validate_temp_reading` 允许 `-40.0°C .. 150.0°C`（排除恰好为 `0.0` 的未校准/断开传感器，不再误杀 `< 1.0°C` 严寒环境）。
   - 多传感器 ID 引入设备索引（如 `hwmon:hwmon2:nvme:temp1` / `tz:thermal_zone1:acpitz`），同时保留向后兼容匹配（若旧 `disabled_sensors` 含无索引短名则仍兼容识别）。
   - `read_modem_temp_live()` 优先级：`/tmp/zwrt-fm350-temp` → 零 fork 读取 `/tmp/fm350.cache.status`（跳过首行时间戳，解析 `.status.temperature.peak` / `.status.temperature.modem`）→ 仅当存在 `/etc/init.d/modem_ctrl` 时才调用 `ubus call modem_ctrl info`。
6. **低开销守护与硬件关闭保护（`zwrt-fand`、`init.d/zwrt-fancontrol`、`core.uc`）**：
   - `zwrt-fand` 内存缓存 UCI 配置，仅在启动或 `cmd.seq` 变化时重新调用 `core.load_config()`；`init.d/zwrt-fancontrol` 改用原子临时文件 + `mv` 写入 `cmd.seq`（附带单调递增序号避免同秒碰撞）。
   - `pwmchip` 严格遵循 `period → duty_cycle → enable` 写入顺序，并在 `init.d` 的 `apply_stop_duty_all` 中补齐 `pwmchip` 与用户 `driver_path` 支持。
   - `zwrt-fanctl` 的 `mode`/`preset` 命令同步调用 `core.clear_temp_override(true)`，并在 `zwrt-fanctl status` 输出 `override` 与 `daily_stats`；`airpi-fanctl` 正确映射 `override` 为 `"临时覆写"`。
   - `airpi-gpio-fan.c`：为 `cycle`/`period` 模块参数补充安全回调校验（拒绝 `<=0` 或非法值），并确保 `init()`/`fanen_set(1)` 在 `duty == 0 || duty >= cycle` 时与既有 `duty_set` 一致直接驱动静电平不启动 17 kHz `hrtimer`。

#### B. 新社区特性与安全加固
1. **PWM 反转（`pwm_invert`）与启转下限校准（`min_spin_duty`，Builder 复核裁定语义）**：
   - UCI 新增 `option pwm_invert '0'`（支持低电平有效反相主板：写硬件前映射为 `255 - duty`，状态展示仍为语义 0–100% 转速百分比）与 `option min_spin_duty '0'`（`0` 关闭，`1..200` 启用）。
   - **`min_spin_duty` 死区迟滞语义（仅作用于 `auto` 自动曲线；`manual`/`override`/`selftest`/`crit_guard`/`fail_duty` 不受限以保留低速自检与兜底能力）**：当 `0 < target_duty < min_spin_duty` 时，若风扇当前停转（`last_written_duty == 0`）则保持 `0` 直至 `target_duty >= min_spin_duty`（避免死区嗡鸣）；若风扇已在转动（`last_written_duty > 0`）则向下钳位维持 `min_spin_duty` 直至曲线目标归零（或 `< min_spin_duty * 0.6`），彻底杜绝死区抖动；前端启转自检完成后可一键写入 `min_spin_duty`。
2. **异步安全 `curl -K` Webhook + 恢复通知（Builder 复核裁定密钥与依赖）**：
   - 废除 `curl` 命令行传密钥/URL 与固定 `/tmp/zwrt-fan/wh_payload.json`，改在子 shell（`umask 077` + `trap` 清理）通过临时 `0600` `curl -K` 配置文件与独立 PID/seq 载荷文件发送；缺失 `curl` 时自动回退 `uclient-fetch`（记录降级日志，且不强行传递不支持的自定义 Header）。
   - `zwrt-fand` 告警改为后台非阻塞派发（`&` + 独立防重入锁），零阻塞温控主循环。
   - 支持飞书 `secret` HMAC-SHA256 签名（通过 `openssl dgst -sha256` 若已安装；若配置了飞书 `webhook_secret` 但缺少 `openssl`，显式报错 `"飞书加签需要安装 openssl-util"` 而非静默发未签名报文），并新增**恢复通知**事件（`fan_overheat_resolved`、`fan_stall_resolved`）。
   - **保留既有字段兼容**：`build_status`/`export_config` 保持 `webhook_secret_set` 字段名不变，新增 `webhook_url_set` + `webhook_url_masked`（隐藏路径/查询中的令牌段）并将返回中的 `webhook_url`/`webhook_secret` 置空；`set_config` 收到空 `webhook_url`/`webhook_secret` 时默认保留原 UCI 值，仅当显式传入 `clear_webhook_url`/`clear_webhook_secret` 时清空；`overview.js` 同步适配占位显示与清除复选框。
3. **LuCI 前端零破坏重绘与 CSV 导出（`overview.js`）**：
   - 替换所有 `parseInt(...) || default` 为严格 `Number.isFinite` 辅助函数 `numOr(v, def)`，确保 `0`（夜间停转 `night_max_duty=0`、`stop_duty=0` 等）可正确保存与回显。
   - 拖拽曲线点时就地更新 `<circle>` / `<polyline>` 属性，不再每次 `pointermove` 清空 `curveCanvas.innerHTML`，并监听 `pointercancel` 防监听泄漏；3 秒轮询跳过正在聚焦/编辑的表单区，增加 `document.hidden` 暂停与 `inFlight` 锁；将保存条提升至页面级，确保 Tab 3 修改（含 `log_level`）同样有明确脏状态与保存入口。
   - 修复 `s.category === 'modem'` 过滤、`tSegs` 单点 `null` 保护、`webhookSecretDirty` 复位与自定义 `ramp_step`/`ema_alpha` 回显；增加「导出温控历史 CSV」一键 Blob 下载按钮；静态资源版本升至 `?v=1.5.0`。

---

### 5.3 `luci-app-zwrt-dash`（`v2.7.0` → `v2.8.0`）

#### A. 修复 5 项现网失效与硬件/脚本缺陷
1. **4 处前端/RPC 现网断链全修**：
   - `drawer.js:146-147`：`c.iface` → `c.ifname`，恢复客户端抽屉「✕ 踢下线」按钮。
   - `overview.js:1098-1109`：`fm.present`/`fm.online` → `fm.available`/`fm.active`，恢复快捷生态条「FM350 5G」胶囊。
   - `drawer.js:317`：`admin/network/fm350` → `admin/modem/fm350/overview`，修复 5G 抽屉 404 链接。
   - `zwrt-dash.uc:2257`：`ubus call luci.fm350 reconnect` → `ubus call luci.fm350 dial`（若不可用再回退 `ifup fm350`），恢复一键 5G 重拨。
2. **后端 `ucode` 与 `Makefile` 加固**：
   - `Makefile`：`PKG_VERSION:=2.8.0`，补全显式 `DEPENDS:=+luci-base +rpcd-mod-ucode +ucode-mod-fs +ucode-mod-uci +ucode-mod-ubus` 与 `prerm`（卸载时清理 `# zwrt-ledsched` 定时任务并恢复 LED）。
   - `zwrt-dash.uc`：
     - L961 Wi-Fi 噪声提取从 GNU `sed` `\?`/`\+` 改为严格 BusyBox POSIX `sed -n 's/.*Noise:[[:space:]]*\(-\{0,1\}[0-9][0-9]*\).*/\1/p'` 或 `awk` 解析（零 GNU 扩展）。
     - `ubusCall` shell 回退支持透传 JSON `params`（`ubus call obj method '<json>'`），确保无 `ucode-mod-ubus` 时 `kick_client` 仍生效。
     - `ip_check` 的 `uclient-fetch` 回退显式加 `-4`，消除双栈路由器将 IPv4/IPv6 误判为「国内外分流生效」的假阳性；修复 `int("")` `NaN` 守卫与 `0 + avgStr` 字符串拼接 Bug（改用 `numVal()` + `NaN` 检查）。
     - 风扇读取优先零 fork 解析 `/tmp/zwrt-fan/state.json`（仅缺失时回退 `zwrt-fanctl`），并将 `override` 映射为 `"临时覆写"`；多 `hwmon` 传感器支持遍历 `temp*_input` 并在 `cpu_thermal` 为 `0°C` 时避免错配非 CPU 区域。
3. **`zwrt-ledsched` 可靠性与零 Flash 磨损**：
   - `apply_restore` 恢复完基础亮度后，若系统存在 `/etc/init.d/led` 则调用 `/etc/init.d/led restart` 还原所有 `netdev`/`timer` 扩展属性（解决早晨恢复后 WAN/LAN/Wi-Fi 指示灯永久熄灭）。
   - `sync_cron` 先生成临时 crontab 并用 `cmp -s` 对比 `/etc/crontabs/root`，仅在有实际变更时才 `mv` 落盘并重载 `crond`（消除修改仪表盘偏好/设备别名时的无谓 Flash 写入）。
   - `do_apply` 夜间每分钟检查若当前状态已为 `dark` 则直接跳过 sysfs 重复写入。

#### B. Wave 2 生态联动、IPv6 双栈归因与体验打磨
1. **Wave 2 全生态联动**：
   - `zwrt-dash.uc` 读取 `zwrt_wizard.main.completed` 与 `role`，在 `summary` 中返回 `wizard: { installed, completed, role }`；当已安装且未完成时，在顶部健康条/快捷区提供一键启动「快速设置向导」提示按钮。
   - `model.js` `evaluateHealth()` 检查 `data.fix && data.fix.critical_count > 0`，立即将 Hero Health 升级为 `attention` 并提示待修高危补丁数（可点击跳转 `admin/system/zwrt-fix`）。
   - `overview.js` 右侧生态卡同步显示 `ota.firmware_update` 与 `ota.latest` 标签（与顶部快捷条一致）。
   - `drawer.js` 在客户端抽屉中检测 `capabilities.behav`，提供一键跳转「终端管控限速」链接。
2. **IPv6 双栈遥测与终端连接归因**：
   - `zwrt-dash.uc` 探测 `network.interface.wan6`（输出 `wan6: { up, proto, ip6, prefix, dns6 }`，在拓扑与 WAN 抽屉展示双栈状态）。
   - 批量采集 `ip -6 neigh show` 与现有 `bridge fdb`/`arp`/`dhcp` 合并，为每个客户端挂接 `ipv6` 地址列表，并将 `/proc/net/nf_conntrack` 中的 IPv6 流按客户端 `ipv6` 地址归因计入 `c.conns`；同时纳入仅出现在 `arp` 表的静态 IP 有线主机。
3. **即时生效客户端断网 & 前端 CSS/交互净化（Builder 复核裁定 `fw4` 区域语义）**：
   - `block_client` 在 `fw4` 中始终保留 `src='lan'` 并为 `wan` 及动态发现的所有非 `lan` 转发目标出口区域创建 `zd_blk_<mac>` / `zd_blk_<mac>_<zone>` 转发 `REJECT` 规则（绝不省略 `dest` 以防变成 `INPUT` 规则阻断路由本机 DNS/DHCP/LuCI，也不用 `dest='*'` 破坏局域网互访），解锁时清理全部 `zd_blk_<mac>*`；同时在存在 `conntrack`/`nft` 时执行 `conntrack -D -s <ip>` 与 `nft flush flowtable inet fw4 ft`（可选降级）立即切断存量长连接。
   - 清除 `overview.css` 全部 4 处 `backdrop-filter: blur(...)`（并在 `test_dash.py` 新增 CI 断言防回归）。
   - 修正 `overview.js` 标题版本（`v2.8`）、静态资源 `?v=2.8.0`、补齐 `inFlight` 轮询锁与 5 分钟吞吐图 `lanesBusy` 悬停防闪烁、清理 `visibilitychange`/`keydown` 全局监听、为 Wi-Fi/LED 弹窗补充 `.catch()` 错误提示，并将中文 SSID 校验由 UTF-16 `.length` 改为与后端一致的 UTF-8 字节长度（`<= 32` 字节）。

---

## 6. 交给实现者的设计自由度（Left to the Builder）

- Rust 模块内部辅助函数拆分、测试 fixture 组织方式与 FNV-1a/SHA-256 内部封装细节。
- 前端弹窗/卡片的具体 CSS 类名、SVG 间距微调与 CSV 列头格式（严守零 `backdrop-filter` 与极光主题暗黑/浅色 CSS 变量）。
- `zwrt-wan-failover` 与 `zwrt-ledsched` 在 sysroot 单测中的环境变量注入命名约定。

---

## 7. 验收门禁（Acceptance Gate）

1. **`luci-app-zwrt-fm350 v1.5.0`**：本地 `cargo test --locked` + `python3 -B -m unittest discover -s tests -v` 全绿；GitHub Actions 全部 3 个任务（`rust-test`、`rust-aarch64-build`、含真实 Linux `ucode` 的 `package-contracts`）100% 绿。
2. **`luci-app-zwrt-fancontrol v1.5.0`**：本地 `node tests/fancontrol-ui-test.js` + `python3 -B -m unittest discover -s tests -v` 全绿；GitHub Actions 真实 Linux `ucode` CI 100% 绿。
3. **`luci-app-zwrt-dash v2.8.0`**：本地 `python3 -B -m unittest discover -s tests -p "test_*.py" -v` 全绿；GitHub Actions 真实 Linux `ucode` CI 100% 绿。
4. 独立 `pro` 跨仓库终审无未解 Critical/Important；发布 3 个 GitHub Releases（`zwrt-fm350 v1.5.0`、`zwrt-fancontrol v1.5.0`、`zwrt-dash v2.8.0`），同步 `OpenWRT-CI/Profiles/packages.lock.json` 且 `BUILD-CHECKS.yml` 100% 绿。
